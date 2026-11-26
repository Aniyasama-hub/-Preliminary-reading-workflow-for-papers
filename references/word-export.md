# Word 文献导读

从 `05.文献轮讲归档.md` 取内容，使用固定模板生成 Word。沿用 [writing-standard.md](writing-standard.md) 的表达与证据强度，措辞修订先在 05 完成。

在 `vault-config.yaml` 设置 `word_export.presenter`、`word_export.timezone` 和本地调试输出目录。汇报人未知时向用户询问，不从案例中推定。日期由生成脚本按配置时区取当天。

先检查 05 的正文、元数据和注释，删除页码、页码引用、段落定位、目录及快速导航，将对应定位保存到隐藏证据层。保留实验图号、参数、单位与关键数值。

先运行 `python <技能目录>/scripts/export_reading_doc.py <论文目录> --inspect`，取得正文段落 ID 和源文件 SHA-256。按语义把完整段落分配到模板的六个栏目，写入 `.paper-workflow/word-plan.json`。保留栏目内源段落顺序，每段恰好使用一次。归档缺少某个栏目的内容时，先在归档中依据已核验证据补全，不在 Word 阶段编造。

方案使用以下 JSON 结构；各数组填 `--inspect` 返回的实际 ID，不照抄示例编号：

```json
{
  "source_sha256": "<当前源文件 SHA-256>",
  "sections": {
    "scientific_question": ["P0001"],
    "design": ["P0002"],
    "innovation": ["P0003"],
    "evidence": ["P0004"],
    "reflection": ["P0005"],
    "authors": ["P0006"]
  }
}
```

运行 `python <技能目录>/scripts/export_reading_doc.py <论文目录>`，生成 `YYYYMMDD-文献导读-<汇报人>.docx` 和隐藏的 `word-export.json`。已有同名 Word 时先比较内容，保留人工修订；只有明确需要替换自动生成文件时使用 `--overwrite`。

用可用的 Word 或 LibreOffice 导出 PDF，转成逐页预览并检查所有页面。保持原始模板、字体和字号，调整孤立标题、截断、重叠、异常空页与分页；渲染结果和日志只放在隐藏工作目录。检查通过后在 `word-export.json` 写入 `checks.visual_audit: pass`、`renderer` 和 `reviewed_pages`。无法渲染时记录 `needs_review` 并告知用户，不把结构检查当成视觉通过。

逐页检查时同时确认正文、页眉、页脚、脚注与尾注没有页码；不插入 PAGE、NUMPAGES、SECTIONPAGES、PAGEREF、TOC 域、目录控件、内部跳转或返回顶部链接。导出脚本拒绝含这些内容的来源或模板，档案校验与交付再次检查。

最后运行档案校验并完成模型审计。修改正文时先改 Markdown，再重新分配和生成。
