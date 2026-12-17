"""Reproducible local benchmark: naive baseline vs RowLedger, same data.

This script is evidence for the "gain verifiability" point: it runs BOTH a naive
analysis (the kind a base agent writes ad hoc: NA cast to 0, no dedup warning,
pooled Student t) and the RowLedger pipeline on the exact same file, and records
both outputs side by side. It does NOT claim any platform score -- the platform
runs its own whiteboard comparison on the fixed cases. What it proves is that the
differences are real, deterministic and re-derivable.

Run from the Skill root:
    python resources/benchmark.py            # writes resources/benchmark_baseline.json
"""
import json
import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import analysis  # noqa: E402
import inference  # noqa: E402


def _load_measure():
    path = ROOT / 'example' / 'measure.csv'
    rows = []
    with path.open(encoding='utf-8-sig') as fh:
        header = fh.readline().strip().split(',')
        for i, line in enumerate(fh, 1):
            line = line.strip()
            if not line:
                continue
            rows.append(dict(zip(header, line.split(','))))
    return header, rows


def naive_baseline(rows):
    """What an ad-hoc script often does: NA->0, keep duplicates, pooled t."""
    readings = []
    for r in rows:
        v = r['reading']
        readings.append(0.0 if v in ('NA', '', '-999', None) else float(v))
    n = len(readings)
    mean = sum(readings) / n
    sd = math.sqrt(sum((x - mean) ** 2 for x in readings) / (n - 1))
    # pooled student t of reading by lot, NA as 0, duplicates kept
    groups = {}
    for r in rows:
        v = 0.0 if r['reading'] in ('NA', '', '-999', None) else float(r['reading'])
        groups.setdefault(r['lot'], []).append(v)
    labels = sorted(groups)
    x, y = groups[labels[0]], groups[labels[1]]
    n1, n2 = len(x), len(y)
    m1, m2 = sum(x) / n1, sum(y) / n2
    s1 = math.sqrt(sum((v - m1) ** 2 for v in x) / (n1 - 1))
    s2 = math.sqrt(sum((v - m2) ** 2 for v in y) / (n2 - 1))
    sp2 = ((n1 - 1) * s1 ** 2 + (n2 - 1) * s2 ** 2) / (n1 + n2 - 2)
    se = math.sqrt(sp2 * (1 / n1 + 1 / n2))
    t = (m1 - m2) / se
    df = n1 + n2 - 2
    p = inference.t_two_sided_p(t, df)
    return {
        'reading_n': n,
        'reading_mean_na_as_zero': mean,
        'reading_sd_na_as_zero': sd,
        'test_reading_by_lot': {'method': 'pooled_student_na_as_zero',
                                'n': [n1, n2], 'mean': [m1, m2],
                                't': t, 'df': df, 'p_value': p,
                                'effect_size': None},
    }


def rowledger(rows):
    cfg = {'map': {'batch': 'lot', 'signal': 'reading', 'time': 'elapsed'},
           'numeric': ['signal'], 'categorical': ['batch'], 'group': 'batch',
           'missing': ['NA'], 'dedup': False}
    prepared = [{'_row': i, 'batch': r['lot'],
                 'signal': None if r['reading'] in ('NA', '', '-999', None)
                 else float(r['reading']),
                 'time': float(r['elapsed'])} for i, r in enumerate(rows, 1)]
    kept, qc = analysis.prepare(prepared, cfg)
    stats = analysis.describe([r['signal'] for r in kept])
    test = inference.group_test(kept, 'signal', 'batch', 'welch')
    return {
        'reading_n_valid': stats['n'],
        'reading_missing': stats['missing'],
        'reading_mean': stats['mean'],
        'reading_sd': stats['sd'],
        'duplicates_all': qc['duplicates_all'],
        'sensitivity_first_only_n': qc['n_first_only'],
        'test_reading_by_lot': {
            'method': test['method'],
            'n': [g['n'] for g in test['groups']],
            'mean': [g['mean'] for g in test['groups']],
            't': test['t_statistic'], 'df': test['df'], 'p_value': test['p_value'],
            'effect_size': test['effect_size'],
            'effect_value': test['effect_value'],
            'mean_difference_ci95': test['mean_difference_ci95'],
        },
    }


def main():
    _header, rows = _load_measure()
    result = {
        'dataset': 'example/measure.csv (6 synthetic rows; reading has one NA; '
                   'mapped rows 2 and 3 are identical)',
        'note': ('Deterministic local reproduction of the difference between a naive '
                 'ad-hoc analysis and RowLedger on the SAME data. Not a platform score. '
                 'The platform runs its own base-vs-skill whiteboard on the fixed cases.'),
        'naive_baseline': naive_baseline(rows),
        'rowledger': rowledger(rows),
        'observed_differences': [
            'naive casts NA to 0 -> reading mean 4.0 with n=6; RowLedger excludes it '
            '-> mean 4.8 with valid n=5 (sample size and center both wrong in baseline).',
            'naive keeps the duplicated mapped row silently; RowLedger reports the '
            'duplicate group and a "first-only" sensitivity n=5 without deleting data.',
            'naive uses pooled Student t and reports no effect size / CI; RowLedger '
            'reports Welch t, Cohen d and a 95% CI for the mean difference.',
        ],
    }
    out = Path(__file__).resolve().parent / 'benchmark_baseline.json'
    out.write_text(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False)
                   + '\n', encoding='utf-8')
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))


if __name__ == '__main__':
    main()
