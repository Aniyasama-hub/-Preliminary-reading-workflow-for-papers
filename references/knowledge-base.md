# 参考数据库

运行 `python <技能目录>/scripts/reference_database.py search --query <主题与方法关键词>`；已知论文类型时加 `--paper-type <类型>`。默认读取 3 篇相关样本的归档稿及当前需要的结果文档，按需查看对应英文原文。无合适样本时按交付规范生成。

只参考符合当前规范的信息取舍、连贯段落和清晰的学术表达，不沿用不合规范的标题、碎段、条目式表达、口语化措辞，以及组会稿中的页码、目录或快速导航。当前论文的结论、数值和作者资料从当前原文及可靠来源核验。

审计完成后，确认 `status.json` 中 `state: completed`、`checks.model_audit: pass` 且 `open_items` 为空，运行 `python <技能目录>/scripts/reference_database.py ingest <论文目录> --apply`。

数据库位于配置的 `reference_root`，默认 `references/database/`。保存五份 Markdown 全文、事实与证据、来源路径、哈希、论文类型和格式特征。按 DOI 优先、题目次之去重；相同内容不重复写入，修订另存快照。保留旧快照，检索使用最新快照。用户要求修改时，修订本地档案、审计后重新入库。固定模板不被论文样本覆盖。

# 额外资料

资料保存到配置的 `knowledge_root`，保留既有索引、卡片、原件路径和状态。

用户要求入库时运行 `python <技能目录>/scripts/prepare_knowledge.py --library <knowledge_root> --input <资料路径>` 预览；已授权保存时加 `--apply`。按 SHA-256 去重，新记录设为 `candidate`；原件按配置复制或引用。

需要跨论文比较时运行 `python <技能目录>/scripts/search_knowledge.py --library <knowledge_root> --query <关键词> --top 6 --chunks 2`，先读命中卡片，再查对应原文。结果标为外部语境。

需要保存可复用主张时运行 `python <技能目录>/scripts/export_knowledge_candidates.py <论文目录> --library <knowledge_root>` 预览；已授权保存时加 `--apply`。每项保留来源档案、主张、Evidence ID 和核验状态。核验通过后晋级，错误记录标记 `superseded` 并保留更正链。
