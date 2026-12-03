---
name: fnos-developer-center-api
description: "Automate the fnOS developer center without its graphical console: applications, FPK uploads, versions, submissions, publishing, reviews, certificates, test devices, account settings, login, registration, and activation. Use for non-interactive console operations against the internal API; do not present these paths as a stable public Open API."
metadata:
  short-description: "飞牛开发者中心全流程命令行自动化"
---

# 飞牛开发者中心无界面自动化

使用 `scripts/fnos_dev_center.py` 操作开发者中心，不启动浏览器。接口来自控制台内部实现，不是官方承诺稳定的 Open API；先用只读命令核对会话和状态。

本 skill 的核心流程不依赖特定 agent。相对路径均以本 skill 目录为基准；需要执行命令时使用宿主提供的终端或等效工具。`agents/openai.yaml` 仅提供可选的宿主界面元数据，不是执行前置条件。

## 前置条件

- Python 3.9 或更高版本，脚本只使用标准库。
- FPK 已用当前开发者证书和正确包名构建、签名及验证。
- 普通控制台命令需要已授权 Cookie。首次登录、注册或激活需要操作者提供邮箱/短信验证码和人机验证结果。
- Cookie 放在权限为 `0600` 的文件中，或在当前进程设置 `FNOS_DEV_COOKIE`。不得记录、提交或转发 Cookie。
- 不要把密码、验证码、CSR 文件内容或 Cookie 写进命令日志。CLI 只接收 CSR，不接受证书私钥。

## 核心工作流

脚本路径相对于本 skill 目录。`--cookie-file`、`--save-cookie-file`、`--base-url` 和 `--timeout` 是全局参数，必须放在子命令之前。

```bash
python3 scripts/fnos_dev_center.py --help
python3 scripts/fnos_dev_center.py whoami
python3 scripts/fnos_dev_center.py find-app --app-name com.example.app
python3 scripts/fnos_dev_center.py apps create \
  --name "Example App" --app-name com.example.app --yes
python3 scripts/fnos_dev_center.py upload \
  --app-id app_xxx --fpk ./example-1.0.0.fpk --yes
python3 scripts/fnos_dev_center.py versions submit \
  --app-id app_xxx --version-id version_x86 \
  --review-note "首次提交" --yes
python3 scripts/fnos_dev_center.py versions publish \
  --app-id app_xxx --version-id version_x86 --yes
```

上传中断后用 `resume-upload --upload-id ... --fpk ... --yes`。`upload` 自动完成创建任务、排队轮询、分片续传、完成和结果轮询。

## 全部界面能力

当前控制台的可操作 API 都有专用命令；业务接口变化时可使用最后的原始透传兜底。

- 应用：`apps list|creation-check|get|create|delete`
- 上传：`uploads list|start|status|chunk|complete|cancel`
- 版本：`versions get|create|submit|update-settings|upload-poster|save-posters|revert-posters|publish|unpublish|withdraw|delete|legacy-upload`
- 历史：`history list|send-offline-code|offline`
- 商店评价：`reviews list|reply|feedback`
- 评审管理：`review-queue list|review`
- 证书：`certificate get|events|issue|revoke|download`
- 测试设备与 Beta：`beta get|add-device|update-device|delete-device|bind-app|unbind-app`
- 账号：`account get|send-phone-code|change-phone|send-email-code|change-email|send-password-code|change-password`
- 登录与注册：`auth config|send-register-code|send-login-code|login|verify|logout`
- 开发者申请与激活：`developer config|apply|activation-info|activation-phone-code|activate`

每个子命令都可用 `--help` 查看参数。例如：

```bash
python3 scripts/fnos_dev_center.py versions upload-poster --help
python3 scripts/fnos_dev_center.py certificate issue --help
python3 scripts/fnos_dev_center.py beta add-device --help
```

## 使用动作

当用户给出目标而不是单个命令时，先读取 [references/use-actions.md](references/use-actions.md)。该参考同时列出 16 个目标工作流和 69 个逐项操作，选择最接近的动作并按其中的前置检查、命令序列和成功条件执行。

重点是完整结果，而不是只执行一个命令：

- “创建并上传新应用”要保留 `application_id`、`upload_id` 和 `version_id`。
- “更新已有应用”要先读取应用和版本状态，再上传新 FPK。
- “发布版本”要依次确认审核状态、发布状态和最终在线状态。
- “处理证书或账号安全”要先只读核对当前状态，再执行单个高风险动作。

不要把动作参考当成固定脚本；实际 ID、状态和服务端响应始终优先。

## 登录和 Cookie 持久化

登录前读取人机验证配置：

```bash
python3 scripts/fnos_dev_center.py auth config
python3 scripts/fnos_dev_center.py --save-cookie-file \
  ~/.config/fnos-dev-center/cookie.txt auth login \
  --email dev@example.com --password "$FNOS_DEV_PASSWORD" \
  --captcha-file ./captcha.json --yes
```

`--captcha-json` 或 `--captcha-file` 接收上游人机验证结果；具体结构见协议参考，不需要验证时传 `{}`。脚本不会求解验证码。新设备登录需要使用 `auth verify` 提交邮件验证码。

密码通过受保护的环境变量或操作者的安全输入提供，不要直接写进命令历史、日志或 skill 文件。

## 原始接口兜底

UI 新增操作或专用命令尚未覆盖时，可用无图形界面的原始透传。非 GET 请求仍必须传 `--yes`：

```bash
python3 scripts/fnos_dev_center.py api --method GET --path /me
python3 scripts/fnos_dev_center.py api --method POST \
  --path /future/ui/action --json-file ./payload.json --yes
```

路径相对于 `/console/api/v1`，不接受换域名。二进制响应使用 `--output`。

## 操作边界

- 所有会改变远端状态的命令都必须显式传 `--yes`。
- `developer activation-info` 虽使用 `POST`，但语义是读取激活令牌信息，因此不要求 `--yes`。`api` 无法推断业务语义，除 `GET` 外的原始请求仍一律要求 `--yes`。
- 发布前重新读取版本并要求状态为 `approved`；审核通过不等于已经上线。
- 不自动重试创建、删除、提交、审核、发布、下线、撤销证书或账号安全操作。分片上传可重试 `429`、`5xx`、`15004` 和临时网络错误。
- 应用存在 `submitted`、`reviewing`、`processing` 或 `approved` 版本时，上传默认停止；确认无冲突后才使用 `--ignore-open-versions`。
- 不绕过人机验证、验证码、频率限制或账号安全验证。
- 不把内部控制台路径描述为稳定公开 API；接口变化时重新核对当前前端和真实只读响应。

## 协议参考

修改命令或排查接口时读取 [references/api.md](references/api.md)。其中列出全部已核对路径、请求字段、上传状态机、证书下载、multipart 字段、评价筛选和错误码。

## 完成标准

- 输出保留 `application_id`、`upload_id`、`version_id` 和服务端原始状态。
- 会话失效时返回 `10002` 并停止，不尝试绕过登录或验证码。
- 明确报告实际执行到创建、上传、提交、审核、发布、下线还是账号变更，不把预期状态写成已发生事实。
- 输出和文件中不出现 Cookie、密码、验证码、证书私钥或无关账号数据。
