# Statistical planning policy

本文件约束 Agent 生成的 `analysis_plan.json`。计划只有通过确定性校验后才能执行；
不得以临时计算、手工改数或绕过门禁的方式替代失败的计划。

## 决策顺序

1. 明确研究问题、结局、主要/次要/探索性角色和估计目标。
2. 识别结局类型、组数、独立/配对/重复结构及配对键。
3. 同时检查量表性质、有效样本量、缺失、分布形态、异常值和方差。
4. 判断是否具备推断条件；不具备时将 `inference_eligible` 设为 `false`，方法为
   `descriptive`，保留描述性证据。
5. 选择方法、效应量、置信区间和多重比较策略，并记录未采用替代方法的理由。

单次正态性检验的 p 值不得成为唯一方法开关。`diagnostics_considered` 必须记录实际
考虑的诊断维度；推断计划必须提供 `effect_size`、`confidence_level`、
`multiplicity_strategy` 和至少一个带理由的 `rejected_alternatives`。

## 首版方法矩阵

| 结局与设计 | 允许方法 |
|---|---|
| 两组独立连续/近似连续 | `welch_t`, `mann_whitney` |
| 两组配对连续/顺序 | `paired_t`, `wilcoxon` |
| 三组及以上独立 | `welch_anova`, `kruskal_wallis` |
| 重复条件/时间点 | `mixed_effects`, `friedman` |
| 独立二分类/分类 | `chi_square`, `fisher_exact` |
| 两组配对二分类 | `mcnemar` |
| 三条件及以上配对二分类 | `cochran_q`, `mixed_effects_logistic` |
| 独立组时间-事件 | `kaplan_meier_logrank` |

配对和重复测量计划必须提供与 `resolved_request.yaml` 一致且确实存在于分析数据中的
`pairing_key`。时间-事件计划必须同时提供持续时间字段与事件状态字段。任何运行、指标
或比较门禁被阻断时，相应计划不得执行。
