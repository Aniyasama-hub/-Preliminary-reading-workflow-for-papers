# Paper Workflow

将单篇本地论文整理为带证据定位的精读档案、固定版式的 Word 文献导读，以及规范命名的主文与附录 PDF。当前版本为 **v5.4.3**。

[下载完整 Skill](https://github.com/Aniyasama-hub/-Preliminary-reading-workflow-for-papers/raw/main/dist/paper-workflow-v5.4.3.zip) · [新版介绍](RELEASE_NOTES_v5.4.3.md)

## 交付内容

| 文件 | 内容 |
|---|---|
| `01.英文原文.md` | 规范化正文、完整 Methods、图表注及段落锚点 |
| `02.论文图片简析.md` | 依据正文与图注解读核心证据 |
| `03.摘要.md` | 研究问题、设计、关键发现与局限 |
| `04.术语表.md` | 术语、译名、本文语境及证据定位 |
| `05.文献轮讲归档.md` | 适合学术组会汇报的连续正文 |
| `YYYYMMDD-文献导读-姓名.docx` | 从 05 排版生成的 Word 导读 |
| 规范命名的主文及全部附录 PDF | 与报告放在同一交付目录，保留原文内容与来源关系 |

Markdown 文档连续编号 01—05。Word 和原文 PDF 不加文档序号。没有附录时交付主文 PDF；Markdown 主文保留原格式。文献总览在本地工作目录更新，事实、来源、页码和审计记录保存于 `.paper-workflow/`。

## 安装与配置

此 Skill 需要能够读取本地文件、执行 Python 脚本并检索来源的 AI 助手。将下载包中的完整 `paper-workflow/` 放入所用工具的技能目录，或让助手直接读取其中的 `SKILL.md`。保留脚本、参考规范与模板的相对位置。

也可克隆仓库到指定的技能目录：

```bash
git clone https://github.com/Aniyasama-hub/-Preliminary-reading-workflow-for-papers.git paper-workflow
cd paper-workflow
python -m pip install -r requirements.txt
```

使用 Python 3.11 或以上版本。编辑 `vault-config.yaml`，填写本地输出目录及 `word_export.presenter`。配置中的普通相对路径相对于配置文件，`reference_root` 相对于技能目录。

```yaml
vault_root: "../paper-workflow-debug"
word_export:
  enabled: true
  presenter: "你的姓名"
  timezone: "Asia/Shanghai"
```

Word 文献导读生成使用内置模板。非 PDF 附录的转换还需要本地工具：Windows 的 Office 文件使用相应的 Word、Excel 或 PowerPoint；其他系统使用 LibreOffice。Word 页面审阅需要可用的 Office 或 LibreOffice 渲染环境。PDF 使用 MinerU 精准解析接口。首次使用在浏览器登录 [MinerU](https://mineru.net/) 并在 [Token 管理](https://mineru.net/apiManage/token) 创建短期 Token（90 天，以官网实际期限为准）。在本机交互终端运行 `python scripts/mineru_api.py configure` 隐藏输入密钥；也可由秘密管理功能注入 `MINERU_API_KEY`。凭据保存在 skill 之外，不填入 YAML 或对话。每次运行执行 `python scripts/mineru_api.py check`，结果只显示在对话中。操作及错误处理见 [凭据规范](references/mineru-auth.md)。

## 使用

向助手提供主文和附录所在目录，并要求使用本 Skill。例如：

> 使用 paper-workflow 分析这篇论文，将结果保存到配置的本地输出目录。

05 与 Word 不显示页码、目录、快速导航和内部跳转，证据定位保存在隐藏工作层。

流程依次执行凭据检查、文件清点、附录转换、统一命名、正文摄取、证据分析、五份 Markdown 写作、Word 排版、审计与交付。默认在本地输出，不自动向 Obsidian 写入技能或档案。原始资料保留不变，复制后的主文 PDF 按哈希核对。

原文命名规则：

```text
期刊简称 年份 第一作者姓氏 中文关键词 正式英文题目.pdf
期刊简称 年份 第一作者姓氏 中文关键词 正式英文题目-SI.pdf
```

多份附录依次使用 `-SI-01.pdf`、`-SI-02.pdf` 等；非法文件名字符替换为空格，保留题目内容。

## 模板与参考数据库

内容写作规则已内置于 [writing-standard.md](references/writing-standard.md)，由 `anti-defensive-writing` 中适用于文献整理的规则提炼，无需单独安装。直接陈述观点、保留证据对应的限定，并删除冗余解释；01 保留原文，02—05 与 Word 按用途执行。

`references/fixed/` 保存每次调用读取的 Word 模板、样式参数及内容分配规范。模板采用 A4、中文宋体与英文 Times New Roman，正文 12 pt、1.5 倍行距，保留六个大栏目，栏目内使用完整自然段。

`references/database/` 保存使用过程中积累的五份 Markdown 和证据快照。每次调用检索相关样本，审计通过后自动保存新档案，按 DOI 或题目去重并保留修订。公开版本以空库开始；个人论文、分析档案及本机配置不随发布包提供。

## 验证与反馈

```bash
python -m unittest discover -s tests -v
python scripts/scan_release.py .
python scripts/validate_archive.py <论文目录>
python scripts/collect_deliverables.py <论文目录> --output <交付目录>
```

自动测试检查转换与命名、证据与来源、参考库快照、Word 内容分配及交付完整性。正式论文仍需执行内容审计和逐页 Word 审阅。问题和建议请提交至本仓库的 [Issues](https://github.com/Aniyasama-hub/-Preliminary-reading-workflow-for-papers/issues)。

许可证：[MIT](LICENSE)。
