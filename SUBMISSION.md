# 提交说明：RowLedger 科学数据分析 Skill（统计分析与结果解读）

## 好任务

科研数据分析的失败点很少在“算不出一个数”，而在数字之外：缺失值当 0、整行删除却不说删了多少；异常值未识别就进均值；重复记录未去重让样本量凭空变大；正态性/方差齐性没检验就套参数方法；报告只有 p 值、没有效应量与置信区间，p=0.04 被写成“证明有效”；代码换台机器跑不动；数据库字段单位是 μg 还是 mg 全程没交代。结果是边界不清、过程不可复核、关键证据缺失。

本题由平台在 3 个固定案例上分别交给基础 Agent 与加载 Skill 的 Agent 运行，考察描述统计、推断统计、效应量、置信区间与结果解释的真实效果。本作品把“导入 → 映射 → 质量检查/敏感性 → 统计/检验/回归 → 作图 → 报告 → 回算”做成可复跑链条，适用于真实科研表格与只读 SQLite 数据。

## 好作品

### 一键按案例契约运行

在 Skill 目录（评测约定 `/skills/weekly-skill`）：

```bash
python run_case.py --case /input/case.json --out /app/output
```

它读取 `/input/case.json` 的 `output_contract`（不是写死的清单），自动定位数据文件、识别数值/分组列并生成 plan，跑完整分析链，然后把 `result.json` 按真实契约映射，并写 `contract_check.json`。**无法计算或无证据的字段写缺失、`all_present=false` 实算，绝不编造。**

### 精细控制

```bash
python run.py inspect <数据文件>
python run.py run plan.json /app/work/analysis_<case>
python run.py verify /app/work/analysis_<case>
```

`plan.json` 显式声明数据源、字段映射、数值/分类字段、缺失编码、分组、去重策略、检验/回归和图表。完整字段见 `resources/PLAN_REFERENCE.md`，公式与边界见 `resources/METHODS_AND_LIMITS.md`，七类必查点与误用清单见 `references/REFERENCES.md`。

### 关键流程与设计

1. **先读真实输入**：读 `case.json`、`task.md`、数据字典与实际文件；以列名、单位、主键、缺失编码和 `output_contract` 为边界，不从领域标签补造数据。
2. **原始证据保留**：`raw.json` 保导入行，`source.json` 记 SHA-256/列/行数/SQLite 只读元数据；每个统计项保存有效原始行号。
3. **不静默改数据**：缺失只在显式规则下转缺失、不插补；重复默认只检测并给“仅保留首条”的敏感性，只有 `dedup=true` 且写 `dedup_reason` 才删除；IQR 异常值只标记不自动排除。每项排除/规范化进 `changes.json`/`quality.json`。
4. **统计与图形同源**：描述统计、分组分布、相关、组间检验、OLS、分类频数写 JSON；报告、表格、SVG 从同一份结果渲染。`run.py verify` 从清洗表重算并逐字节核对报告/图，发现手改即报错。
5. **可解释的推断**：内置 Student/Welch t、ANOVA/Welch ANOVA、Kruskal–Wallis、效应量（Cohen d / eta² / epsilon²）、系数与置信区间和完整 OLS；可选 SciPy 做 Shapiro/Levene 诊断，缺失时明确降级。
6. **显式失败与部分结果**：空表、列缺失/重复、CSV 行宽错误、编码/解析错误、只读 SQLite 拒绝、模型共线、样本不足等都会显式报错或记入 `analysis_errors.json`，保留已完成产物与部分结果，不伪造数。

### 适用边界

适合结构化表格（CSV/TSV/JSON/JSONL）和只读 SQLite 查询；支持描述统计、相关、常见组间检验、带分类哑变量的 OLS、SVG 分布/散点/柱状图和可回算报告。不内置生存分析、时间序列、混合模型、逻辑回归、多重插补、加权抽样、近似实体匹配或事后多重比较；这些需 Agent 写可复跑补充脚本并记录方法、版本与诊断。详见 `resources/METHODS_AND_LIMITS.md`。

## 好效果

### 本地真实运行（非平台得分）

- **自测 16/16 通过**：`python -m unittest tests.test_core -v`，覆盖 t/F/χ² 尾概率对上标准表、描述统计、Welch/ANOVA 效应量、OLS 精确恢复系数、共线拒解、清洗不静默去重、契约不造假、`verify` 发现手改报告。
- **端到端**：`example/plan_full.json` 在 6 行合成数据上产出 2 个检验、1 个 OLS、分布/散点/柱状 SVG 和报告，并通过 `python run.py verify`（哈希 + 重算 + 重渲染逐字节一致）。
- **数据形态压力测试**：公开 Iris（150 行、3 物种、4 数值列，无表头）与 Wine（178 行、3 类、13 数值列）经 `run_case.py` 自动识别列并完成检验/分类/多图，`contract_coverage.all_present=true`。
- **对照/基线复算**：`python resources/benchmark.py` 在同一份 6 行数据上并排跑「朴素做法」与 RowLedger，结果落盘于 `resources/benchmark_baseline.json`。可复现的差异包括：朴素做法把 `NA` 当 0 → `reading` 均值 4.0、n=6；RowLedger 排除缺失 → 均值 4.8、有效 n=5；朴素做法静默保留重复行；RowLedger 报告重复组与“仅保留首条”敏感性 n=5 且不删数据；朴素做法用合并方差 t 且无效应量/CI；RowLedger 用 Welch t、Cohen d 与均值差 95% CI。

上述均为本地真实运行证据，**不是平台固定案例结果或平台得分**；平台会自己在固定案例上做“加载 vs 不加载”的公平白板对照。

### 与基础 Agent 的差异

基础 Agent 往往直接写一段临时统计脚本，结果难以追溯；本 Skill 把字段映射、清洗规则、有效行号、复算值、假设诊断、失败记录和产物哈希放在同一可加载包内，按键读取平台契约并用独立复算与重新渲染检查报告一致性。本提交不声称已取得任何平台分数或增益，也不提交编制好的正式答案。
