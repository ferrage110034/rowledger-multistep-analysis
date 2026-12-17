# 合成示例（仅演示接口，非正式答案）

`measure.csv` 是 6 行合成数据，列 `lot`、`reading`、`elapsed`：

- `reading` 有一个 `NA`；映射后第 2、3 行完全相同；
- 批次 `A` 有 3 行，`B` 有 3 行（但 `reading` 的有效值分别为 3 和 2）。

运行完整示例：

```bash
python ../run.py inspect measure.csv
python ../run.py run plan_full.json demo-output
python ../run.py verify demo-output
```

`plan_full.json` 包含说明性配置：按 `batch` 分组，做 Welch 检验、Student 检验、OLS `time ~ signal + batch`，并画散点趋势与柱状图。示例输出（实际运行后以生成文件为准）：

- 输入 6 行，清洗后 6 行；`signal` 有效 n=5，`time` 有效 n=6；`changes.json` 记录 1 个缺失值。
- 映射字段重复组为原始行 `[2,3]`；仅保留首条的敏感性 n=5（`quality.json` 仍保留原始 6 行分析，因为 `dedup=false`）。
- Welch 检验 `signal ~ batch`：A 均值 3.33333（n=3），B 均值 7（n=2）；均值差 -3.66667，t=-3.05085，Welch df=1.89888，p=0.09881，Cohen d=-2.93987。样本量很小，此 p 值仅说明示例计算。
- Student 检验 `time ~ batch`：均值差 -2.33333，t=-3.5，df=4，p=0.024896，Cohen d=-2.85774。
- OLS `time ~ signal + batch`：完整行 n=5（第 5 行因 `signal` 缺失排除），R²=0.968944，调整 R²=0.937888，RMSE=0.377964；系数见 `models.json`。结果不证明线性/独立/同方差/残差正态性。
- 若本机没有 SciPy，`assumptions.scipy_available` 为 `false`，示例显式指定了检验方法；若安装 SciPy，会额外记录 Shapiro/Levene 诊断 p 值。

**以上数字是合成示例的真实本地运行描述，不是正式案例结果，也不是平台得分。** 平台固定案例、基准 Agent 对照和正式评分由平台单独运行/生成。
