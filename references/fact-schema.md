# 事实与证据

`.paper-workflow/facts.json` 使用 `schema_version: "5.1"`，包含以下字段：

- `paper`：中英文题目、DOI、期刊、发表日期、论文类型、作者、通讯作者、机构、基金。
- `files`：每项保存 `original_path`、论文目录内的 `path`、`role`、`sha256`、`pages`；Markdown 页数为 null。
- `study`：问题、假设、对象、样本、模型、材料、干预、对照、终点、技术和统计设计。
- `claims`：每项含 `id`、`text`、`source_kind`、`evidence_ids`、`strength` 和 `boundary`。
- `figures`：图号、图注、对应问题、设计、正文报告的结果及关键性排序。
- `limitations`：分别保存 `author` 和 `workflow`。
- `external`：作者身份、履历、项目和指标；每项附来源 ID 和核验日期。

`evidence.json` 为数组。每项包含 `id`（E001 起）、`claim_ids`、`paragraph_ids`、`pages`、`source_file`、`figures`、`tables`、`quote`、`numbers`、`source_kind` 和 `confidence`；外部证据增加 `external_source_id`。列表允许为空，但每条证据必须有原文段落或可核验外部来源。

`source_kind` 使用：`reported_fact`（本文报告）、`author_interpretation`（作者解释）、`external_context`（外部语境）、`workflow_analysis`（局限与批判中的分析）、`unverified_lead`（待核验线索）。未核验线索不得支撑正式结论；每个核心主张至少关联一条本文证据。不同实验分别编号。

关键数值保留组别、单位、时间、样本量及统计语境。短引文只保留定位和消除歧义需要的片段。

`sources.json` 为数组，每项保存 `id`、`title`、`url`、`source_type`、`retrieved`、`full_text_viewed` 和 `used_for`，论文补充作者、期刊、年份和 DOI。搜索摘要标记为待核验线索。

`page-map.json` 的结构见 [ingestion.md](ingestion.md)。所有文件使用 UTF-8。
