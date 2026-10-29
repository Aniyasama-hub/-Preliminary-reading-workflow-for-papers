# 正文摄取

先按 [input-preparation.md](input-preparation.md) 完成附录转换、核对与统一命名；使用处理后的 PDF 作为页码与证据来源。

PDF 优先使用可用的 MinerU 适配器。远程处理前确认用户已授权上传；本地工具可完成时直接使用。记录转换工具和版本。转换失败时使用已有本地解析工具；无法恢复的块标记 `needs_review`。Markdown 输入跳过转换。

保留标题、作者、单位、Abstract、Keywords、全部正文、完整 Methods 和图表注。参考文献列表不进入阅读正文；参考文献之后的 Methods 单独保留。基金、数据可用性、作者贡献和通讯标记保存在隐藏事实层。

移除页眉页脚、重复文本和 OCR 噪声；保留公式语义、单位、上下标和实验参数。不确定的化学式、基因名和数值保留原片段并标记复核。

每个原文段落附稳定锚点，例如 `<!-- id:P-R2-014 page:7 figs:Fig.3c,Fig.3d -->`。Abstract 使用 `P-A-xxx`，正文使用 `P-<section>-<index>`，图注使用 `L-Fxx`，表注使用 `L-Txx`；SI 加 `S-` 前缀。页码使用 PDF 内部页码，起点为 1；无可靠页码写 `null`。

`.paper-workflow/page-map.json` 以段落 ID 为键，每项保存 `source_file`、`pages` 和 `section`。源文件使用论文目录内相对路径；无页码写空数组。

转换中间产物保存到 `.paper-workflow/tmp/`。确认正文、哈希和页码映射完整后，只清理可再生缓存。
