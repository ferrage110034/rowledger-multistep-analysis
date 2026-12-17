# RowLedger 配置与输出参考

`plan.json` 是一次分析的显式规则。命令：

```bash
python run.py inspect <数据文件>
python run.py schema <SQLite 数据库>
python run.py profile plan.json
python run.py run plan.json <新输出目录>
python run.py verify <输出目录>
```

输出目录必须不存在或为空；脚本不覆盖已有结果。

## 顶层配置

| 键 | 必需 | 说明 |
|---|---|---|
| `case_id` | 建议 | 任务的真实标识；会写入 `result.json`。 |
| `source` | 是 | 主数据源，见下表。路径相对于 `plan.json` 所在目录。 |
| `map` | 是 | `{规范字段: 原列名}`。规范字段名不得为 `_row`。 |
| `numeric` | 是 | 需要作为连续数值分析的规范字段，至少一个。 |
| `categorical` | 否 | 需要频数汇总的规范字段；`group` 会自动加入。 |
| `units` | 否 | `{规范字段: 单位字符串}`，只用于标注。 |
| `required` | 否 | 这些字段缺失时整行排除；默认只有空值/缺失编码视为缺失，不因可选字段缺失而排除。 |
| `group` | 否 | 描述统计的默认分组字段，也是未指定 `by` 的组间检验的分组字段。 |
| `key` | 否 | 业务主键字段列表；只报告重复/缺失键，不会擅自按主键合并。 |
| `missing` | 否 | 显式的缺失编码字符串；比较前会去掉首尾空格，区分大小写。空串无条件视为缺失。 |
| `factors` | 否 | `{数值规范字段: 乘数}`；只做乘性单位换算，必须来自有出处的规则。 |
| `dedup` | 否 | 默认 `false`。为 `true` 时必须同时给出非空 `dedup_reason`，按“全部映射字段完全相同”保留首条。 |
| `mirror` | 否 | 第二个来源，用于逐行对照，结构同 `source`，可覆盖 `map` 与 `factors`。 |
| `tests` | 否 | 组间检验列表，见下。 |
| `models` | 否 | OLS 回归列表，见下。 |
| `charts` | 否 | 额外图表列表，见下。 |
| `report_correlations` | 否 | `"all"`、`"auto"`（默认）或 `[[x,y], ...]`，控制报告展示哪些相关对。 |

## 数据源

| 键 | 说明 |
|---|---|
| `path` | CSV/TSV/JSON/JSONL/SQLite 文件路径。SQLite 必须有 `sql`。 |
| `sql` | 单个 `SELECT` 或 `WITH ... SELECT`；数据库以只读 URI 打开，事务设置为 `query_only`。 |
| `names` | 无表头 CSV 的列名列表。 |
| `header` | 与 `names` 同用时，是否先跳过一行原表头；默认 `false`。 |
| `delimiter` | 字符；默认 CSV 为逗号、TSV 为制表符。 |
| `encoding` | 读取编码，默认 `utf-8-sig`；文档编码不一致时显式指定。 |
| `keys` | JSON 对象中通向记录数组的键路径列表。 |

- JSON/JSONL 每条记录必须是对象；字段并集作为列，缺失键作为空值。
- 列名不能为空或重复；CSV 每行列数必须与表头一致；空表/空查询直接报错。
- SQLite 的表/视图/外键元数据进入 `source.json`，但源数据库不会被修改。
- 一个 SQL 查询可连接多张表；请在 SQL 中明确 JOIN 条件、字段别名和筛选行，并保留查询文本。工具不会猜测跨表主键。

## 组间检验 `tests`

每个元素：

```json
{"field": "numeric_field", "by": "group_field", "method": "welch"}
```

`by` 省略时用顶层 `group`。`method` 可为 `student`、`welch`、`anova`、`welch_anova`、`kruskal` 或 `auto`。

- `student`/`welch`：恰好两组，每组至少 2 个有效值。
- `anova`：两组或以上，每组至少 2 个有效值，默认组内方差可合并。
- `welch_anova`：组数至少两组，需要每组有正组内方差。
- `kruskal`：组数至少两组，可处理结；报告 tie correction 和 epsilon²。
- `auto`：有 SciPy 时用 Shapiro/Levene 诊断并分支，没有 SciPy 时明确改用 Welch（两组）或 ANOVA（多组），不假装做过检验；正式任务若指定检验方法，直接写方法名。
- 缺失分组或缺失测量值的行会被排除并在结果中列出原始行号；不把它们当成新的组均值。

## 回归 `models`

```json
{
  "y": "outcome_field",
  "predictors": ["x1", "x2"],
  "categorical": ["group_field"]
}
```

- `y` 与 `predictors` 必须属于 `numeric`；`categorical` 中的字段会以首水平为参考建立哑变量，首水平按字典序确定并记录。
- 使用完整案例（所有模型字段均有值）；排除行、字段在 `excluded` 中列出。
- 只实现带截距的 OLS。共线/奇异设计、完整行不足会报错并记入 `analysis_errors.json`，不会给出虚假的解。
- 输出系数、SE、t、双侧 p、系数 95% CI、R²、调整 R²、RMSE、F 检验、AIC/BIC、残差分母自由度。
- 线性、独立性、同方差和残差正态性不是 R² 能证明的；需要时另做诊断并记录。

## 图表 `charts`

```json
[
  {"kind": "scatter", "x": "x_field", "y": "y_field", "group": "group_field", "trend": true},
  {"kind": "bar", "field": "group_field"}
]
```

- 默认每个 `numeric` 字段生成一个 `distribution_*.svg`（全距、Q1–Q3、中位数、均值、n；不是置信区间）。
- `scatter` 使用完整成对观测；`trend: true` 用同一 OLS 代码添加简单线性拟合（仅用于图形提示，不作为模型结论的替代）。
- `bar` 要求字段已经出现在 `categorical` 中；所有类别都画出，若超过 30 类报告只列前 30 类并在 `categorical.json` 保留全部。
- 图中点/条数量、n 和标签来自 `clean.csv` 与统计 JSON；报告中的数字从同一对象渲染。

## 输出文件

| 文件 | 用途 |
|---|---|
| `result.json` | 通用主结果：`case_id`、`status`、来源、质量、统计、检验、模型、相关、警告、不确定性、哈希。最终输出合同不同则在此基础上适配。 |
| `raw.json` | 导入后的原始记录快照（列名和字符串/原始查询值）。 |
| `source.json` | 文件路径、SHA-256、列、行数、数据 profile；SQLite 还含只读元数据。 |
| `changes.json` | 每个规范化、缺失或非数值记录的原始行号、字段、原值和原因。 |
| `clean.csv` | 进入分析的行，含原始行号 `_row`；未填补缺失值。 |
| `quality.json` | 清洗前后描述统计、必填排除、重复组、仅保留首条的敏感性结果。 |
| `stats.json` | 所有总体/分组描述统计、有效行号、IQR 围栏和标记行。 |
| `checks.json` | 每个统计项的 SQLite 复算值。 |
| `correlations.json` | 全部数值对的 Pearson/Spearman r、p、Pearson 95% CI、有效行号。 |
| `tests.json` | 成功计算的组间检验；失败项在 `analysis_errors.json`。 |
| `models.json` | 成功计算的 OLS；失败项在 `analysis_errors.json`。 |
| `analysis_errors.json` | 请求了但无法计算的检验/回归及原因。 |
| `report.md`、`*.svg` | 由同一结果渲染的报告和可编辑矢量图。 |
| `rules.json`、`run.json`、运行脚本副本 | 规则、步骤/版本/错误、复现代码。 |

## 状态与错误

- `success`：导入、清洗、所有请求的分析和报告均完成，数值字段及每个分组至少有一个有效观测。
- `partial`：仍有已完成结果，但镜像未完全核对、某请求分析失败或某数值列没有任何有效值；警告和错误文件列出原因。
- `failed`：导入或基础处理未完成；仍尽量保留 `run.json`、部分产物和失败 `result.json`。
- `run.py verify` 会重新计算并逐字节对照生成文件；修改任何统计数字或报告后重跑，不要只手改文件。
