"""RowLedger 1.0.0. Python 3.10+, offline core."""
import argparse
import csv
import json
import platform
import shutil
import sqlite3
import tempfile
from collections import Counter
from pathlib import Path

import contract
from analysis import prepare, summarize
from inference import categorical_summary, group_test, run_ols
from report import render
from sources import database, dump, load, profile, project, read_json, reconcile, sha


def compute(rows, cfg):
    stats, checks, pairs = summarize(rows, cfg)
    categorical_fields = list(dict.fromkeys(
        list(cfg.get('categorical', [])) + ([cfg['group']] if cfg.get('group') else [])))
    categorical = categorical_summary(rows, categorical_fields)
    tests, models, errors = [], [], []
    for i, spec in enumerate(cfg.get('tests', []), 1):
        ident = f'T{i:04d}'
        try:
            field = spec['field']
            by = spec.get('by', cfg.get('group'))
            if not by:
                raise ValueError('Group test needs by or plan.group')
            result = group_test(rows, field, by, spec.get('method', 'auto'))
            result['id'] = ident
            tests.append(result)
        except Exception as exc:
            errors.append({'id': ident, 'kind': 'group_test', 'spec': spec,
                           'error': f'{type(exc).__name__}: {exc}'})
    for i, spec in enumerate(cfg.get('models', []), 1):
        ident = f'M{i:04d}'
        try:
            result = run_ols(rows, spec, cfg['numeric'])
            result['id'] = ident
            models.append(result)
        except Exception as exc:
            errors.append({'id': ident, 'kind': 'ols_regression', 'spec': spec,
                           'error': f'{type(exc).__name__}: {exc}'})
    return {'stats': stats, 'checks': checks, 'correlations': pairs,
            'categorical': categorical, 'tests': tests, 'models': models,
            'analysis_errors': errors}


def _apply_analysis(out, result):
    for key, filename in [('stats', 'stats.json'), ('checks', 'checks.json'),
                          ('correlations', 'correlations.json'),
                          ('categorical', 'categorical.json'),
                          ('tests', 'tests.json'), ('models', 'models.json'),
                          ('analysis_errors', 'analysis_errors.json')]:
        dump(out / filename, result[key])


def _build_result(cfg, state, meta, qc, result, artifact_hashes):
    uncertainty = [
        'Missing values are not imputed; per-variable valid n is reported.',
        'IQR flags are diagnostics, not automatic exclusions.',
        'Duplicate rows are not removed unless dedup=true with dedup_reason.',
        'Associations and tests do not establish causality or independence.',
        'Inference assumptions must be checked against the study design and diagnostics.',
    ]
    if state.get('mirror_error') or state.get('mirror_unresolved'):
        uncertainty.append('The mirror source was not fully reconciled; see run.json/reconciliation.json.')
    if result.get('analysis_errors'):
        uncertainty.append('One or more requested analyses failed; see analysis_errors.json.')
    for warning in state.get('warnings', []):
        if warning not in uncertainty:
            uncertainty.append(warning)
    return {
        'case_id': state.get('case_id', cfg.get('case_id', 'case')),
        'status': state['status'],
        'sources': {'primary': meta,
                    'mirror': state.get('mirror_meta'),
                    'source_snapshot': 'raw.json',
                    'rules': 'rules.json'},
        'quality': qc,
        'statistics': result['stats'],
        'categorical': result['categorical'],
        'correlations': result['correlations'],
        'tests': result['tests'],
        'models': result['models'],
        'analysis_errors': result['analysis_errors'],
        'warnings': state.get('warnings', []),
        'uncertainty': uncertainty,
        'change_record': 'changes.json',
        'artifacts': artifact_hashes,
        'reproduction': 'python run.py verify <output-directory>',
        'software': {'rowledger': state['version'], 'python': state['python'],
                     'sqlite': state['sqlite']},
    }


def run(plan, out):
    plan, out = Path(plan).resolve(), Path(out)
    out.mkdir(parents=True, exist_ok=True)
    if any(out.iterdir()):
        raise FileExistsError('Choose a new or empty output directory')
    state = dict(status='partial', version='1.0.0', python=platform.python_version(),
                 sqlite=sqlite3.sqlite_version, warnings=[], steps=[])
    warn = state['warnings'].append
    def step(stage):
        state['steps'].append(stage)
        dump(out / 'run.json', state)
    try:
        step('plan')
        cfg = read_json(plan)
        state['case_id'] = cfg.get('case_id', 'case')
        dump(out / 'rules.json', cfg)
        for file in ['run.py', 'report.py', 'sources.py', 'analysis.py',
                     'inference.py', 'contract.py']:
            shutil.copyfile(Path(__file__).with_name(file), out / file)
        step('import')
        raw, meta = load(cfg['source'], plan.parent)
        dump(out / 'raw.json', raw)
        dump(out / 'source.json', dict(meta, profile=profile(raw)))
        state['meta'] = meta
        step('normalize')
        missing = cfg.get('missing', [])
        rows, changes = project(raw, cfg['map'], cfg['numeric'], missing,
                                cfg.get('factors', {}))
        dump(out / 'changes.json', changes)
        state['change_counts'] = dict(Counter(r['reason'] for r in changes))
        if set(state['change_counts']) - {'normalize'}:
            warn('缺失或解析异常见 changes.json；按必填规则及每项有效 n 解释结果。')
        if 'mirror' in cfg:
            step('mirror')
            try:
                mirror = cfg['mirror']
                other, info = load(mirror, plan.parent)
                dump(out / 'mirror_raw.json', other)
                mapping = mirror.get('map', cfg['map'])
                if not set(mapping) <= set(cfg['map']):
                    raise ValueError('Unknown mirror fields')
                second, edits = project(other, mapping, cfg['numeric'], missing,
                                        mirror.get('factors', {}))
                diff = reconcile(rows, second, mapping)
                dump(out / 'reconciliation.json', dict(diff, source=info, changes=edits))
                state['mirror_meta'] = info
                if diff['differences'] or any(x['reason'] not in ('normalize', 'missing')
                                              for x in edits):
                    warn('镜像有差异或类型异常；检查 reconciliation.json，未合并来源。')
                    state['mirror_unresolved'] = True
            except (OSError, ValueError, KeyError, sqlite3.Error, csv.Error) as exc:
                state['mirror_error'] = f'{type(exc).__name__}: {exc}'
                warn('镜像核对失败；见 run.json。仅保留主源分析。')
        step('clean')
        clean, qc = prepare(rows, cfg)
        dump(out / 'quality.json', qc)
        if qc['duplicates_all'] or qc.get('repeated_key') or qc.get('missing_key'):
            warn('检测到映射后重复或键问题；核实独立性，参阅 quality.json 的敏感性对照。')
        with (out / 'clean.csv').open('w', newline='', encoding='utf-8') as f:
            writer = csv.DictWriter(f, fieldnames=list(clean[0]))
            writer.writeheader()
            writer.writerows(clean)
        step('statistics')
        result = compute(clean, cfg)
        _apply_analysis(out, result)
        if any(s['n'] < 2 for s in result['stats']):
            warn('部分有效样本不足 2，无法估计样本标准差。')
        if result['analysis_errors']:
            warn('部分请求的检验或回归无法计算；见 analysis_errors.json。')
        incomplete = (state.get('mirror_error') or state.get('mirror_unresolved')
                      or result['analysis_errors'] or any(not s['n'] for s in result['stats']))
        state['status'] = 'partial' if incomplete else 'success'
        step('report')
        render(out, {**cfg, '_status': state['status']}, qc, result['stats'],
               state['warnings'], result['categorical'], result['tests'],
               result['models'], result['correlations'], clean, state['case_id'])
        artifact_hashes = {p.name: sha(p) for p in sorted(out.iterdir())
                           if p.name not in {'run.json', 'result.json'}}
        final = _build_result(cfg, state, meta, qc, result, artifact_hashes)
        dump(out / 'result.json', final)
        step('result')
        state['artifacts'] = {p.name: sha(p) for p in sorted(out.iterdir())
                              if p.name != 'run.json'}
        step('finished')
    except Exception as exc:
        state.update(status='failed', error=f'{type(exc).__name__}: {exc}')
        if not (out / 'result.json').exists():
            partial = {'case_id': state.get('case_id', 'case'), 'status': 'failed',
                       'error': state['error'], 'warnings': state.get('warnings', []),
                       'uncertainty': 'Execution stopped before the requested analysis completed.',
                       'artifacts': {p.name: sha(p) for p in sorted(out.iterdir())
                                     if p.name not in {'run.json', 'result.json'}}}
            dump(out / 'result.json', partial)
        state['artifacts'] = {p.name: sha(p) for p in sorted(out.iterdir())
                              if p.name != 'run.json'}
        dump(out / 'run.json', state)
        raise
    return state


def verify(out):
    out = Path(out)
    state = read_json(out / 'run.json')
    for name, digest in state['artifacts'].items():
        if sha(out / name) != digest:
            raise ValueError('Changed artifact: ' + name)
    cfg = read_json(out / 'rules.json')
    with (out / 'clean.csv').open(encoding='utf-8', newline='') as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        row['_row'] = int(row['_row'])
        for key, value in list(row.items()):
            if not value and key != '_row':
                row[key] = None
            elif key in cfg['numeric']:
                row[key] = float(value)
    recomputed = compute(rows, cfg)
    for key, filename in [('stats', 'stats.json'), ('checks', 'checks.json'),
                          ('correlations', 'correlations.json'),
                          ('categorical', 'categorical.json'),
                          ('tests', 'tests.json'), ('models', 'models.json'),
                          ('analysis_errors', 'analysis_errors.json')]:
        if recomputed[key] != read_json(out / filename):
            raise ValueError('Recalculation differs: ' + filename)
    final = read_json(out / 'result.json')
    if final['status'] != state['status']:
        raise ValueError('Status differs between result.json and run.json')
    if final['statistics'] != recomputed['stats'] or final['tests'] != recomputed['tests']:
        raise ValueError('result.json differs from recomputed analysis')
    if final['models'] != recomputed['models'] or final['correlations'] != recomputed['correlations']:
        raise ValueError('result.json differs from recomputed analysis')
    qc = read_json(out / 'quality.json')
    if qc['n_clean'] != len(rows):
        raise ValueError('clean.csv row count differs from quality.json')
    with tempfile.TemporaryDirectory(prefix='rowledger-verify-') as tmp:
        render(Path(tmp), {**cfg, '_status': final['status']}, qc, recomputed['stats'],
               final.get('warnings', []), recomputed['categorical'],
               recomputed['tests'], recomputed['models'], recomputed['correlations'],
               rows, final['case_id'])
        for generated in sorted(Path(tmp).iterdir()):
            if generated.name not in {'report.md'} and not generated.name.endswith('.svg'):
                continue
            if generated.read_bytes() != (out / generated.name).read_bytes():
                raise ValueError('Rendered report or chart differs: ' + generated.name)
    return dict(verified=len(state['artifacts']), status=state['status'], rows=len(rows),
                analyses={'tests': len(recomputed['tests']), 'models': len(recomputed['models'])})


def inspect(path):
    path = Path(path).resolve()
    if path.suffix.lower() in {'.db', '.sqlite', '.sqlite3'} or \
            path.read_bytes()[:16] == b'SQLite format 3\x00':
        return database(path)
    raw, meta = load({'path': path.name}, path.parent)
    return dict(meta, profile=profile(raw), sample=raw[:5])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='mode', required=True)
    for kind in ('schema', 'profile', 'verify', 'run', 'inspect'):
        cmd = sub.add_parser(kind)
        cmd.add_argument('path', type=Path)
        if kind == 'run':
            cmd.add_argument('out', type=Path)
    args = parser.parse_args()
    if args.mode == 'run':
        result = run(args.path, args.out)
        result.pop('artifacts', None)
        result.pop('meta', None)
    elif args.mode == 'verify':
        result = verify(args.path)
    elif args.mode == 'schema':
        result = database(args.path)
    elif args.mode == 'inspect':
        result = inspect(args.path)
    else:
        raw, info = load(read_json(args.path)['source'], args.path.parent)
        result = dict(info, profile=profile(raw))
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
