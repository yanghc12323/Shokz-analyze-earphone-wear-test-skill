# Shokz Earphone Wear-Test Analysis Skill

面向人因团队的本地 Agent Skill：接收耳机佩戴测试需求、XLSX/CSV 数据、逐字反馈和可选授权照片，自主完成数据质量门禁、统计方法决策、可复算分析、图表、待审核 DOCX 报告与可审计分析包。

首版宿主：

| 宿主 | 用户级发现路径 | 调用方式 |
|---|---|---|
| Codex 桌面端/CLI | ~/.agents/skills/analyze-earphone-wear-test | $analyze-earphone-wear-test 或自然语言触发 |
| Claude Code | ~/.claude/skills/analyze-earphone-wear-test | /analyze-earphone-wear-test 或自然语言触发 |
| Gemini CLI | ~/.gemini/skills/analyze-earphone-wear-test | 自然语言触发，使用 /skills list 核验 |

发现路径依据各宿主官方文档：[Codex Skills](https://developers.openai.com/codex/skills)、[Claude Code Skills](https://code.claude.com/docs/en/slash-commands)、[Gemini CLI Skills](https://geminicli.com/docs/cli/skills/)。

## 设计边界

- 默认 evidence_only；未提供带来源和版本的正式阈值时，不输出通过/不通过。
- 先主动披露结构化配置，再运行统计；一次只问一个真正阻断的问题。
- 运行、指标、比较和照片分支采用分级门禁，局部问题不无条件阻断全部分析。
- 统计方法由 Agent 根据实际数据决策，但必须先形成可验证的 analysis_plan.json，再由确定性引擎执行。
- 正式数字不得由 Agent 手算或估算；必须引用 analysis_results.json。
- 文本分析全自动；照片只有在请求、同意、授权和匿名映射均有效时启用。
- 自动报告固定为 report_pending_review.docx，状态固定停在 pending_human_factors_review。
- 只有具名人因工程师对同一 DOCX 和同一审计包哈希完成审核后，状态机才允许生成 report_released.docx。

## 同事如何使用

1. 安装或在项目中加载本 Skill。
2. 把测试需求、数据文件和可选照片目录交给 Agent，并明确要求使用 analyze-earphone-wear-test。
3. Agent 先展示结构化配置清单；补充它提出的单个阻断问题。
4. Agent 完成分析后交付待审核 DOCX、审计包路径、被阻断/降级范围和待复核解释。
5. 人因工程师审核并记录处置后，再运行发布状态转换。

优先使用 [标准输入模板](skill/assets/earphone-wear-test-input.xlsx)；自然语言需求会冻结为 resolved_request.yaml。详细工作流见 [SKILL.md](skill/SKILL.md)。

## 安装适配器

需要 Python 3.11 或 3.12。安装器默认只预览，不写入：

    python adapters/install_skill.py --platform codex
    python adapters/install_skill.py --platform claude-code
    python adapters/install_skill.py --platform gemini-cli

检查 dry-run 输出和环境报告后，显式加 --apply：

    python adapters/install_skill.py --platform codex --apply

安装器不会静默安装依赖、修改 shell profile 或覆盖内容不同的同名 Skill。每次实际安装都会写入文件哈希清单和只读环境预检报告。

## 确定性命令

Skill 内部使用统一命令做输入校验和统计执行：

    python skill/scripts/wear_report.py validate \
      --input <workbook.xlsx-or-csv-directory> \
      --request <resolved_request.yaml> \
      --output <analysis-workspace>

    python skill/scripts/wear_report.py analyze \
      --input <workbook.xlsx-or-csv-directory> \
      --request <resolved_request.yaml> \
      --plan <analysis_plan.json> \
      --output <analysis-workspace>

批准后的审计包才可发布：

    python skill/scripts/wear_report.py release --package <approved-audit-package>

## 强制分析产物

- resolved_request.yaml
- input_completeness.json
- data_quality_report.json
- subject_flow.csv
- analysis_plan.json
- analysis_results.json
- decision_trace.json
- chart_manifest.json（有图时）
- report_pending_review.docx
- run_manifest.json

## 开发与验证

依赖已使用哈希锁定：

    python -m pip install --require-hashes -r requirements.lock
    python -m pytest tests -q
    python -m ruff check skill adapters tools tests
    python -m mypy --strict skill/scripts adapters tools

仓库不包含历史报告、原始问卷、姓名、自由文本或照片。0408–0729 的回归文件只保存去标识化聚合结果和问题代码；0806 保留为冻结后的单次盲测样本。
