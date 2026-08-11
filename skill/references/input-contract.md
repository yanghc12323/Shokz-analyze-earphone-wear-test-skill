# 输入与需求契约（v1.0）

## 支持的输入

首选一个 `.xlsx` 工作簿，也接受包含同名 CSV 的目录。标准数据由六张表构成：

| 表 | 用途 | 关键字段 |
|---|---|---|
| `study_config` | 项目和方案元数据 | `config_key`, `config_value` |
| `participants` | 匿名受试者与样本流 | `participant_id`, `group_id`, `included`, `completed`, `exclusion_reason` |
| `measurements` | 量化测量长表 | `measurement_id`, `participant_id`, `product_id`, `metric_id`, `value`, `scale_min`, `scale_max`, `scale_direction` |
| `events_feedback` | 事件、逐字反馈与编码 | `feedback_id`, `participant_id`, `product_id`, `timepoint_id`, `verbatim_text` |
| `photo_manifest` | 条件启用的照片授权与映射 | `photo_id`, `participant_id`, `file_name`, `side`, `timepoint_id`, `consent_confirmed`, `authorized_for_analysis` |
| `data_dictionary` | 字段、单位、类型和含义 | `sheet_name`, `field_name`, `data_type`, `required`, `description` |

可复制 `assets/earphone-wear-test-input.xlsx` 作为模板。字段名不完整或布局不同并不意味着立即失败；先做映射并保存映射证据。不得把姓名、邮箱、手机号、工号、设备账号等直接标识符带入分析产物。

## 必须主动披露的结构化配置

在运行统计之前，向同事展示以下配置清单，并把每项写入 `input_completeness.json`。状态只能是 `provided`、`inferred`、`required_missing`、`recommended_missing` 或 `optional`。

- 研究 ID、报告受众、决策问题和期望交付日期；
- 候选产品、参照产品、条件、时间点和比较方向；
- 主要、次要、探索性指标，以及量表范围、单位和高/低优方向；
- 独立、配对或重复测量设计；配对键与样本纳入/排除口径；
- 目标、基准、通过阈值、竞品均值各自的来源、版本、单位和适用指标；
- 原始样本数、完成数、纳入数、排除原因和数据缺失含义；
- 是否需要推断统计、照片分析、逐字反馈编码和分组分析；
- 照片授权、可见性、左右侧、时间点和匿名映射；
- 报告标题、项目/版本号、作者/复核角色及品牌或格式要求。

允许从输入材料推断非关键配置，但必须记录 `evidence_source`、`confidence` 和说明。不得推断身份、配对键、阈值、授权状态、排除原因或数据中零值的语义。

## 阻断问题规则

只在缺失信息会改变可执行范围、统计设计或正式判定时发问；一次只问一个阻断性问题。建议项缺失时继续工作并披露限制。以下情况至少阻断对应范围：

- 直接标识符未隔离、匿名主键重复或外键无法对应：阻断整个运行；
- 配对比较没有可核验配对键：阻断该比较；
- 指标方向、量表范围或值语义不明：阻断该指标；
- 要求通过/不通过但没有带来源和版本的阈值：阻断正式判定，不阻断证据型描述；
- 照片未授权、未同意或映射不全：只阻断照片分支；
- `0` 可能同时表示“未发生”与“立即发生”：阻断相应时间事件推断，直至语义澄清。

## 冻结产物

自然语言要求解析后必须生成 `resolved_request.yaml`；任何统计前必须生成 `input_completeness.json`、`data_quality_report.json` 和 `subject_flow.csv`。这些文件与源文件哈希共同构成后续计划的事实边界。需求变更时重新冻结，不得在报告写作阶段静默改口径。
