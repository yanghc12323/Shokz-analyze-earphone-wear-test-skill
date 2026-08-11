---
name: analyze-earphone-wear-test
description: Analyze earphone/headphone wear-test XLSX or CSV data, raw feedback, requirements, and optional authorized photos for human-factors teams; autonomously choose defensible statistics and create a review-gated DOCX report plus an auditable analysis package. Use for 耳机佩戴测试、人因舒适性、不适发生/时间、稳定性、压力位置、竞品或方案比较、历史报告复现，以及报告审核发布。
---

# 耳机佩戴测试分析与报告

把自然语言需求和原始数据转成可复核的统计证据、待审核 DOCX 报告和不可静默覆盖的审计包。自主完成能由证据决定的工作；不替人因工程师发明业务标准，也不跳过最终人工门禁。

## 1. 建立运行边界

先确定本 Skill 根目录（本文件所在目录），所有脚本、引用和资产都从该目录解析。优先使用项目已经配置的 Python 3.11 或 3.12 环境；检查 `requirements.lock` 所列依赖。若依赖缺失，明确列出缺失项并请求安装许可，不要静默安装或换用近似算法。

始终先读 [输入与需求契约](references/input-contract.md)。支持标准 `.xlsx` 或六个同名 CSV 的目录。可向同事提供 [输入模板](assets/earphone-wear-test-input.xlsx) 和 [结构化需求示例](assets/resolved-request.example.yaml)，但保留源文件不变，在新的分析目录中工作。

在计算前主动向同事披露结构化配置：研究问题、产品/条件/时间点、指标角色与量表、研究设计与配对键、样本流、缺失含义、比较范围、标准来源、照片授权、报告元数据。用 `provided / inferred / required_missing / recommended_missing / optional` 标明状态。推断项必须写证据来源和置信度；身份、配对键、阈值、授权、排除原因以及模糊零值不得推断。

只在信息缺失会改变执行范围、统计设计或正式判定时发问；一次只问一个阻断性问题。其余信息作为限制披露并继续。把冻结后的要求保存为 `resolved_request.yaml`，把披露清单保存为 `input_completeness.json`。

## 2. 校验输入并执行分级门禁

先运行：

```text
python <skill-root>/scripts/wear_report.py validate \
  --input <workbook.xlsx-or-csv-directory> \
  --request <resolved_request.yaml> \
  --output <analysis-workspace>
```

检查 `data_quality_report.json` 和 `subject_flow.csv`，不要只看命令退出码。整个运行、单个指标、单个比较和照片分支分别受门禁控制；只阻断受影响范围。直接标识符、匿名主键冲突和无法解决的主表关系可阻断整个运行。照片问题不得阻断独立的量化范围。

保留机器可读的问题代码、证据行、影响范围和修复建议。若门禁阻断，禁止通过删行、改值、假定含义或绕开校验来继续。修复必须来自源证据，修复后重新运行并保留新旧决策记录。

## 3. 解析业务标准

当需求含“达标、通过、目标、基准、阈值、竞品均值、优效、非劣”等概念时，读 [基准与判定政策](references/benchmark-policy.md)。默认使用 `evidence_only`；没有带来源和版本的 `pass_threshold` 时，可以给描述性和推断性证据，但不得输出正式通过/不通过结论。不得自行发明标准或把竞品样本均值当成门槛。

## 4. 自主制定统计计划

任何推断统计前都读 [统计规划政策](references/statistical-policy.md)。根据实际数据而非报告惯例选择方法：先明确 estimand、指标类型与角色，再核对独立/配对/重复结构、组数、有效样本、缺失、异常值、分布形态、方差、删失和稀疏单元格。

满足推断条件时选择适当方法，并同时指定效应量、置信区间和多重比较策略。不满足时主动降级为描述性分析并说明理由。正态性检验 p 值不能作为唯一方法开关；不得凭外观、预期结果或“显著性更好”选方法。

为每个分析在 `analysis_plan.json` 记录：分析 ID、结局、角色、设计、组数、方法、推断资格、效应量、置信水平、多重性、配对/事件字段、选择理由、实际考虑的诊断，以及至少一个被拒绝的替代方法和理由。先让确定性计划校验通过，再运行：

```text
python <skill-root>/scripts/wear_report.py analyze \
  --input <workbook.xlsx-or-csv-directory> \
  --request <resolved_request.yaml> \
  --plan <analysis_plan.json> \
  --output <analysis-workspace>
```

正式数值只能引用脚本生成的 `analysis_results.json`，不得手算、估算或预测 p 值。把方法选择、门禁状态、被拒绝方案和执行结果追踪到 `decision_trace.json`。报告同时呈现样本量、描述统计、效应量、置信区间和适用的 p 值；“不显著”不等于“无差异”。

## 5. 处理文本与照片证据

有逐字反馈时读 [定性编码规范](references/qualitative-codebook.md)，执行去标识化、固定/开放编码、参与者数与提及次数分离、低置信度和反例披露。未经系统编码的单条引语不能代表普遍趋势。

照片分析仅在请求明确开启且每张照片的同意、授权、匿名映射、左右侧和时间点均有效时启用；启用时读 [照片证据政策](references/photo-policy.md)。只描述可见特征，不做医疗诊断、身份推断或未经验证的因果判断。照片门禁失败时关闭照片分支并继续已获授权的其他范围。

## 6. 生成证据图与 DOCX

图表必须由已冻结数据和计划生成，固定排序、随机种子、配色和文件名，并同时输出 PNG/SVG 与 `chart_manifest.json`。图题、坐标、单位、样本量和缺失口径必须自洽；只有同一次运行清单中授权且哈希匹配的图片才能进入报告。

生成 DOCX 前读 [报告样式与内容契约](references/report-style.md)，使用 [报告模板](assets/earphone-wear-report-template.docx)。报告采用答案优先结构，至少包含：结论摘要、研究问题与范围、方法与样本流、结果、定性/照片证据（若启用）、限制、工程建议和审计说明。

将陈述严格分为 `Evidence Fact`、`Evidence Inference`、`Engineering Interpretation` 和 `Evidence Recommendation`，每块带证据锚点。禁止把相关写成因果、把推测写成事实或隐去矛盾证据。自动生成文件固定为 `report_pending_review.docx`，状态固定为 `pending_human_factors_review`。渲染每一页做可视检查，修复截断、重叠、孤立标题、表格溢出和不可读图例。

## 7. 构建可审计分析包

最终包必须至少包含：

- `resolved_request.yaml`
- `input_completeness.json`
- `data_quality_report.json`
- `subject_flow.csv`
- `analysis_plan.json`
- `analysis_results.json`
- `decision_trace.json`
- `chart_manifest.json`（若有图）
- `report_pending_review.docx`
- `run_manifest.json`

清单记录源输入哈希（脱敏名称）、每个产物哈希、软件版本、Skill/Schema 版本、随机种子、门禁决定和分析 ID。使用 `scripts/earphone_wear/audit.py` 原子构建新目录，禁止覆盖已有运行。不得把直接标识符、未授权照片、临时文件或清单外素材放入包中。

## 8. 在人工复核处停止

完成分析和报告后必须停止于 `pending_human_factors_review`，向同事明确列出：已执行范围、被阻断/降级范围、关键假设、结构化缺口、需要复核的工程解释以及审计包路径。自动化系统不得自行批准报告。

仅在具名人因工程师对同一份 DOCX 和同一包哈希提交完整审核记录后，才可由状态机登记批准。发布必须另外运行：

```text
python <skill-root>/scripts/wear_report.py release --package <approved-audit-package>
```

任何文件、哈希或报告内容在批准后变化都会使批准失效，必须回到待审核状态。只有状态机成功生成的 `report_released.docx` 才可视为已发布版本。

## 9. 交付沟通

向同事首先说明结论是否可用于正式判定，再说明数据和方法限制；给出 DOCX 与审计包的绝对路径。不要仅交付一段聊天结论。若运行被阻断，仍交付已生成的完整性清单、质量报告、样本流和决策轨迹，使下一位同事能精确补充信息后重跑。
