# MinerU 凭据与调用

## 首次配置

每次启动 skill，先运行 `python <技能目录>/scripts/mineru_api.py check`。只在对话中说明检查结果，不将输出重定向到文件，不写入报告、元数据、参考库、日志、Word 或归档中的审计记录。

缺少凭据、密钥无效、过期或已撤销时，在对话中引导用户：

1. 用浏览器访问 [MinerU 官网](https://mineru.net/)，自行注册并登录。
2. 打开 [API Token 管理](https://mineru.net/apiManage/token)，申请或创建短期 Token。选择 90 天有效期；可选期限和到期时间以官网实际显示为准。已有密钥泄露时先在此撤销旧密钥，再创建新密钥。
3. 在本机交互终端运行 `python <技能目录>/scripts/mineru_api.py configure`，在隐藏输入框粘贴完整 Token，不加 `Bearer`。官网显示到期时间时，按带时区的 ISO 8601 格式填写；未显示则留空。
4. 配置脚本在线检查通过后，再回到对话继续。密钥与登录验证码由用户在本机输入，不要求粘贴进对话，不回显或写入 skill、YAML、脚本、参考库、结果文件及 Git。

Windows 凭据保存到 `%LOCALAPPDATA%/paper-workflow/mineru.dpapi`，使用当前 Windows 用户的 DPAPI 加密。其他系统保存到 `~/.config/paper-workflow/mineru.json`，文件权限设为 600。凭据文件位于 skill 和论文目录之外，不参与交付或打包。托管环境可通过秘密管理功能注入 `MINERU_API_KEY`，可选注入 `MINERU_TOKEN_EXPIRES_AT`；不把真实密钥写入命令参数或示例。

## 有效性检查

每次启动均重新在线核验，不沿用上次成功结果。所有带 Token 的请求通过 `mineru_api.Client.request()` 发起：每次请求前检查已知到期时间，每次响应检查鉴权与业务状态。配置后重新运行的任务同样检查。

到期时间取官网填写时间与 JWT 中 `exp` 的较早值。JWT 解码只用于过期预检，不代表签名或权限已验证。Token 不含可读到期时间时，在线检查并在对话中说明到期日未知，不用“配置日期加 90 天”推定实际有效期。

在线预检使用官方 `POST https://mineru.net/api/v4/file-urls/batch`，请求头为 `Authorization: Bearer <运行时读取的 Token>` 和 `Content-Type: application/json`；正文由脚本固定生成：

```json
{"files":[{"name":"auth-check.pdf","data_id":"paper-workflow-auth-check"}],"model_version":"vlm"}
```

该请求只申请一个临时上传地址，不上传论文，不提交解析；地址按官方规则过期。仅在 HTTP 200、整数 `code: 0`，且返回非空 `data.batch_id` 与 `data.file_urls` 时，显示“鉴权与上传入口检查通过；实际解析以任务响应为准”。不显示或保存返回的签名地址、原始响应或请求头。不以官网可打开、HTTP 200、Token 可解码或任务不存在作为可用依据。

同时识别响应的 `code` 与 `msgCode`：`A0211` 表示过期；`A0202` 或 HTTP 401 表示鉴权失败；HTTP 429、`-60018`、`-60019` 表示限流或额度不足。超时、网络异常、HTTP 5xx、重定向、非 JSON 或其他异常均不能判为有效。停止远程解析，在对话中说明对应状态；修复后重跑检查，不自动反复创建预检任务。

## PDF 解析

PDF 使用通过检查的 MinerU 精准解析接口；不自动降级到免 Token 接口或本地解析。用户明确选择离线方案时，说明所用工具后执行。

通过 `read_credentials()` 创建 `Client`。预检后，使用 `Client.request('POST', '/file-urls/batch', payload)` 申请真实文件的上传地址，将主文和已转换命名的附录分别上传，再使用 `Client.request('GET', '/extract-results/batch/<batch_id>')` 查询结果。也可通过同一客户端使用官方单文件任务接口。已有适配器须接入同等的逐请求到期预检、响应鉴权检查和保密处理；无法检查时停在该步骤。

上传与下载使用返回的 HTTPS 签名地址，不附带 MinerU Token，不记录签名查询参数。解析请求中的 Token 只发往 `https://mineru.net/api/v4/`，禁止携带鉴权头跟随重定向。任务运行中遇到过期或鉴权失败，停止调用，引导更新凭据后恢复任务，不重复上传已成功接收的文件。

远程上传遵循用户对论文上传的授权。转换结果、工具名称和页码映射写入隐藏工作层；凭据、有效期检查结果和鉴权响应只留在对话中。

接口与错误码依据 [MinerU 官方 API 文档](https://mineru.net/apiManage/docs)。
