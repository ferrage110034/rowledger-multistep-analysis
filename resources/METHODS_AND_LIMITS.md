# 方法、公式与边界

本文件说明 `run.py` 内置分析的可核验口径。所有数值由标准库 Python 计算；SciPy 仅用于可选的假设诊断。

## 描述统计

- 有效值：显式 `missing` 编码/空串/空 JSON 值转为缺失；数值字段遇到非有限值或无法解析的字符也记录为缺失，原因写入 `changes.json`。**不插补。**
- 均值：算术平均。SD：样本标准差，分母 `n-1`；`n<2` 时不可估。
- 中位数：排序后中间值或中间两值平均。Q1/Q3：线性插值位置 `h=(n-1)p`，取相邻值加权。
- 偏度：Fisher-Pearson 校正 `G1`；超额峰度：样本校正 `G2`。`n` 不足或方差为 0 时为 `null`。
- IQR 异常标记：`n>=4` 且 `x < Q1-1.5IQR` 或 `x > Q3+1.5IQR`；它只是诊断标记，不自动排除，也不等于错误值。
- 每个统计项有一个 `Sxxxx` 编号，`rows` 记录有效原始行号（从 1 开始），`checks.json` 用内存 SQLite 复算 n/均值/min/max。

## 相关

- Pearson：对至少两个非恒定值计算；p 值用 `t = r sqrt((n-2)/(1-r²))` 与 `df=n-2` 的双侧 t 尾；95% CI 用 Fisher z 变换（`n>3`）。
- Spearman：平均秩处理结，再对秩计算 Pearson 与相同的 t 近似 p；仅作关联描述。
- 两两成对删除缺失，每对的 n 可能不同；完整行号在 `correlations.json`。
- 相关不意味着因果；独立同分布和线性等假设不由相关系数证明。

## 组间检验

两组：

- Student t：合并方差，`t=(m1-m2)/SE`，`df=n1+n2-2`。
- Welch t：`SE=sqrt(s1²/n1+s2²/n2)`，用 Welch–Satterthwaite 自由度；用于方差不齐或需要稳健均值比较时。
- 效应量 Cohen d：均值差除以合并 SD；同时报告均值差的 95% CI（用对应 t 临界值）。

多组：

- 单因素 ANOVA：`F=(SS_between/(k-1))/(SS_within/(N-k))`，效应量 eta²=`SS_between/SS_total`。
- Welch ANOVA：权重 `w_i=n_i/s_i²`；`F = [sum w_i(m_i-mw)²/(k-1)] / [1 + 2(k-2)/(k²-1) sum((1-w_i/W)²/(n_i-1))]`，df2 用 Welch–Satterthwaite 公式；报告描述性 eta²。
- Kruskal–Wallis：平均秩、结校正；`H` 与 `df=k-1`；效应量 epsilon²=`(H-k+1)/(N-k)`（下限 0）。

`auto` 的行为：

1. 若 SciPy 可用：逐组 Shapiro（3–5000 个值）与 Brown–Forsythe–Levene（中位数中心）。若 Shapiro 至少一个 `p<0.05` 或不可评估，选 Kruskal；否则若 Levene `p<0.05`，两组选 Welch、多组选 Welch ANOVA；否则两组选 Student、多组选 ANOVA。
2. 若 SciPy 不可用：明确记录降级，两组选 Welch，多组选 ANOVA；不声称做过 Shapiro/Levene。正式任务若要求特定检验、或设计假设需要判断，请在 `tests` 中显式写方法名并解释。

注意：这些是常见默认规则，不是自动证明“该用某方法”。p 值受样本量、离散/重复测量、独立性和异常值影响；小样本下 Shapiro/Levene 也可能没有足够功效。极小 p 值可能因浮点下溢在 JSON 中为 `0.0`，报告会显示为 `<1e-300`；这不表示精确概率为零。需要事后多重比较时，另写脚本并声明校正（如 Holm、Tukey HSD），不能只报告显著对。

## OLS 回归

- 带截距；数值预测变量按原值；分类变量以字典序首水平为参考生成哑变量。分类变量若有缺失也按完整案例排除。
- 解法：正规方程 + 带比例阈值的 Gauss–Jordan 求逆；检测到奇异/共线时返回错误。`df_residual=n-p`；`sigma²=SSE/df`；系数 SE=`sqrt(sigma² (X'X)^-1_ii)`；系数检验用 `t` 与双侧 p；CI 用 t 临界值。
- 拟合：R²=`1-SSE/SST`，调整 R²，RMSE=`sqrt(SSE/df_residual)`，整体 F 检验；AIC/BIC 以 SSR 的高斯似然形式记录（SSE>0 时）。
- 完整案例不插补；排除行在 `result.json` 的 models / `models.json` 中。缺失机制可能造成选择偏倚。

## 不覆盖的范围

- 预测建模/分类、逻辑/泊松回归、混合效应、纵向/重复测量、生存分析、时间序列、加权调查数据、删失数据、多重插补、因果识别（IV/倾向得分等）没有内置实现。需要时由 Agent 写可复跑的补充脚本并使用实际可用的软件；必须写公式、版本、输入行、缺失处理和诊断，不得伪装成本工具的结果。
- 单位只支持显式乘性 `factors`；加性偏移、温度、浓度/体积变换、时间解析等在适配脚本中完成，并保留原值与依据。
- 重复按所有映射字段的精确相等判断；近似匹配（大小写、空白、单位差、时间容差、主键冲突）需要显式数据适配与人工确认，工具不会擅自合并。
- 异常值/缺失值不会自动删除；`dedup=true` 是有条件且可追溯的显式策略，不是默认行为。
- 结论只适用于所提供行和测量设计；不能从描述统计推断总体或因果。

## 版本与依赖

- 核心：Python 3.10+ 标准库（csv/json/sqlite3/statistics/math/xml 等）。
- 可选：SciPy（仅 Shapiro、Brown–Forsythe–Levene 诊断；缺失时记录 `scipy_available: false`）。
- 输出为 UTF-8；`run.json` 记录 Python/SQLite/RowLedger 版本、步骤、警告和错误。
- `run.py verify` 通过哈希、重算和重新渲染验证产物；它不是对科学结论的外部同行评审。
