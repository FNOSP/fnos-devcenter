---
name: fnos-devcenter
description: "Build, test, sign, and release fnOS FPK apps, then automate the developer center through its CLI. Use for manifests, lifecycle scripts, privileges, gateway/API integration, packaging, certificates, uploads, reviews, publishing, test devices, and developer account workflows."
metadata:
  short-description: "飞牛 fnOS 应用开发、测试、签名、发布与开发者中心自动化"
---

# 飞牛 fnOS DevCenter

使用本技能完成飞牛 fnOS 应用从需求澄清、创建、开发、打包、测试、签名、上传、审核到上线的完整流程，也可单独处理其中任一阶段。始终依据实际系统版本、官方文档和真实测试结果作答，不假设未公开接口存在。

本 skill 的核心流程不依赖特定 agent。相对路径均以本 skill 目录为基准；需要执行命令时使用宿主提供的终端或等效工具。`agents/openai.yaml` 仅提供可选的宿主界面元数据，不是执行前置条件。

## 事实来源与边界

先读取文档索引，再按任务查阅具体页面：

- 文档索引：https://developer.fnnas.com/llms.txt
- 完整文档：https://developer.fnnas.com/llms-full.txt
- 当前页面或开放 API 页面的“复制给 AI”内容可作为精确上下文。

涉及应用接口、权限、生命周期、环境变量、网关或发布规则时，优先使用索引中的页面。文档没有说明的能力必须标为待确认，不能凭经验补齐参数或行为。

开发者中心 CLI 使用控制台内部接口，不是官方承诺稳定的 Open API。只按 [developer-center-api.md](references/developer-center-api.md) 中已核对的路径操作；先用只读命令核对会话和状态。接口变化时重新核对当前控制台和真实响应。

## 端到端流程

1. **定义交付约束**：准备专用 fnOS 测试设备、管理员账号和可用存储。确认应用目标、测试设备 fnOS 版本、Native 或 Docker 运行方式、技术栈、CPU 架构、用户入口、目录访问和外部服务。无法确认但可合理推断时，记录假设并在测试计划中验证。
2. **创建项目**：使用 `fnpack create <appname>`。服务类应用可加 `--without-ui true`，Docker 应用使用 `--template docker`，不要手写一套与模板冲突的目录结构。
3. **实现应用包**：完成 `manifest`、`config/privilege`、`config/resource`、`cmd/` 生命周期脚本、UI 入口和实际业务代码。创建项目或编写 manifest/生命周期时读取 [build-and-lifecycle.md](references/build-and-lifecycle.md)。
4. **处理图标**：包根目录必须同时包含 `ICON.PNG` 和 `ICON_256.PNG`，两者都使用 **256 x 256 px**。这是本项目对文档中 `ICON.PNG` 64 x 64 px 规则的明确覆盖。不要生成替代图标，除非用户明确要求；若 `fnpack` 或目标系统实测拒绝该尺寸，报告冲突并等待用户确认，不要静默改尺寸。
5. **接入权限与服务**：默认以 `run-as=package` 运行。需要网关、WebSocket、用户身份、文件访问或开放 API 时，先读取 [security-and-integration.md](references/security-and-integration.md)。
6. **本地验证**：用 `fnpack build --nosign` 生成调试包，通过应用中心或 `appcenter-cli` 在测试 NAS 上验证安装、启动、入口、核心流程、停止、状态、升级、卸载和数据持久化。构建与测试矩阵见 [test-sign-release.md](references/test-sign-release.md)。
7. **生成并复测签名包**：导入当前开发者的有效证书后执行 `fnpack build`，重新安装并测试最终签名包，不能沿用调试包的测试结论。
8. **准备开发者中心记录**：确认开发者账号已激活，证书与应用归属、包名和版本一致，FPK 已签名并解析成功。需要创建应用、上传或发布时，使用 `scripts/fnos_dev_center.py`；协议细节读取 [developer-center-api.md](references/developer-center-api.md)。
9. **保持版本不可变**：不覆盖已发布版本。更新时修改 `manifest.version` 和面向用户的 `changelog`，保留历史版本语义，重新构建并完成升级测试。

创建应用、上传、提交审核、审核决定、发布上线、下线、撤销证书和账号安全操作都会改变外部状态。只有用户明确要求且每一步都核对目标应用、版本、平台和证书后才能执行。CLI 的 `--yes` 只是通过写操作保护，不等于获得用户授权。

## 开发者中心 CLI

脚本只使用 Python 3.9+ 标准库，路径相对于本 skill 目录。普通控制台命令需要已授权 Cookie；首次登录、注册或激活需要操作者提供邮箱/短信验证码和人机验证结果。

```bash
python3 scripts/fnos_dev_center.py --help
python3 scripts/fnos_dev_center.py whoami
python3 scripts/fnos_dev_center.py find-app --app-name com.example.app
```

`--cookie-file`、`--save-cookie-file`、`--base-url` 和 `--timeout` 是全局参数，必须放在子命令之前。Cookie 放在权限为 `0600` 的文件中，或在当前进程设置 `FNOS_DEV_COOKIE`。不得记录、提交或转发 Cookie、密码、验证码、CSR 内容或证书私钥。

默认 Cookie 文件是 `~/.config/fnos-dev-center/cookie.txt`。登录前先读取人机验证配置；新设备登录可能还需要 `auth verify` 提交邮件验证码：

```bash
python3 scripts/fnos_dev_center.py --cookie-file \
  ~/.config/fnos-dev-center/cookie.txt auth config
python3 scripts/fnos_dev_center.py --save-cookie-file \
  ~/.config/fnos-dev-center/cookie.txt auth login \
  --email dev@example.com --password "$FNOS_DEV_PASSWORD" \
  --captcha-file ./captcha.json --yes
```

密码通过受保护的环境变量或操作者的安全输入提供，不要直接写进命令历史、日志或 skill 文件。

常用写操作如下，执行前必须已有用户授权：

```bash
python3 scripts/fnos_dev_center.py apps create \
  --name "Example App" --app-name com.example.app --yes
python3 scripts/fnos_dev_center.py upload \
  --app-id app_xxx --fpk ./example-1.0.0.fpk --yes
python3 scripts/fnos_dev_center.py versions submit \
  --app-id app_xxx --version-id version_x64 \
  --review-note "首次提交" --yes
python3 scripts/fnos_dev_center.py versions publish \
  --app-id app_xxx --version-id version_x64 --yes
```

上传中断后用 `resume-upload --upload-id ... --fpk ... --yes`。`upload` 自动完成创建任务、排队轮询、分片续传、完成和结果轮询。分片上传可重试 `429`、`5xx`、`15004` 和临时网络错误；创建、删除、提交、审核、发布、下线、撤销证书和账号安全操作不得盲目自动重试。

应用存在 `submitted`、`reviewing`、`processing` 或 `approved` 版本时，上传默认停止；确认没有版本或状态冲突后才使用 `--ignore-open-versions`。会话失效通常返回 `10002`，此时停止并重新取得授权会话，不绕过登录或验证码。

当前控制台的命令组：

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

每个子命令都可用 `--help` 查看参数。UI 新增操作或专用命令尚未覆盖时，可用 `api --method ... --path ...` 透传；路径相对于 `/console/api/v1`，不接受换域名，非 GET 请求仍必须传 `--yes`。

`developer activation-info` 虽使用 `POST`，但语义是读取激活令牌信息，因此专用命令不要求 `--yes`；`api` 无法推断业务语义，除 `GET` 外的原始请求一律要求 `--yes`。

## 使用动作

当用户给出完整目标而不是单个命令时，先读取 [use-actions.md](references/use-actions.md)。该参考列出 16 个目标工作流和 69 个逐项操作，用于选择最接近的流程、前置检查、命令序列和成功条件。

重点是完成并验证完整结果，而不是只执行一个相似命令：

- 创建并上传应用时保留 `application_id`、`upload_id` 和 `version_id`。
- 更新应用前读取应用、版本和阻塞状态，不重复创建应用。
- 发布后重新读取版本，确认最终状态和是否真正上线。
- 证书或账号安全操作先只读核对，再执行单个高风险动作。

动作参考不是固定脚本；实际 ID、服务端状态和真实响应始终优先。可用 `scripts/evaluate_use_actions.py` 校验动作覆盖和写操作保护。

## 不可省略的约束

- 使用 `TRIM_APPDEST`、`TRIM_PKGETC`、`TRIM_PKGVAR`、`TRIM_PKGTMP`、`TRIM_PKGHOME` 等运行时变量，不硬编码 `/var/apps/...`。
- `cmd/main` 必须处理 `start`、`stop`、`status`。成功返回 `0`，失败返回 `1`，`status` 表示未运行时返回 `3`。
- 安装、升级、配置和卸载脚本应可重复执行。用户可见的失败原因写入 `TRIM_TEMP_LOGFILE`，错误信息应简短、明确、可处理。
- `platform=all` 只在所有二进制、依赖和 Docker 镜像都真实支持 x86_64 与 arm64 时使用。
- 只声明实际需要的 `join-groups`、API scope、端口、目录授权和共享资源。长期运行或面向网络的进程不要使用 root。
- 统一网关确认的是登录状态，不是业务权限。使用 `X-Trim-Userid`、`X-Trim-Isadmin` 和 `X-Trim-Username` 作为可信身份上下文，同时执行应用自身的对象级鉴权。
- 不信任请求体、WebSocket 消息、向导变量或客户端传来的用户 ID。处理文件路径时规范化输入，拒绝目录穿越和越界访问，并校验真实权限。
- 私钥、证书私钥、令牌、Cookie、验证码和真实用户数据不得写入仓库、日志或 `.fpk`。
- 发布前重新读取版本并要求状态为 `approved`；审核通过不等于已经上线。已发布的包名、平台和版本组合不可覆盖。
- AI 生成的代码必须在 fnOS 测试设备上验证，重点检查文件权限、数据清理、生命周期脚本、失败路径和升级行为。

## 参考文件路由

| 任务 | 读取 |
| --- | --- |
| 创建项目、编写 manifest、生命周期、Native/Docker 差异 | [build-and-lifecycle.md](references/build-and-lifecycle.md) |
| 设计权限、资源、入口、网关、WebSocket、文件访问或开放 API | [security-and-integration.md](references/security-and-integration.md) |
| 选择构建方式、测试矩阵、签名、上传或发布门槛 | [test-sign-release.md](references/test-sign-release.md) |
| 将完整用户目标映射为 CLI 动作和验收条件 | [use-actions.md](references/use-actions.md) |
| 操作开发者中心、排查上传/版本状态或修改 CLI 命令 | [developer-center-api.md](references/developer-center-api.md) |
| 将任务交给其他 AI 助手，或审查 AI 生成结果 | [ai-assisted-development.md](references/ai-assisted-development.md) |

## 完成标准

只有同时满足以下条件才能称为可交付：

- 项目结构、manifest、权限和资源声明与目标 fnOS 版本一致。
- 包根目录的两个图标均为 256 x 256 px，且文件大小不超过 1024 KB。
- 无签名调试包和最终签名包都已按风险完成安装测试。
- 已验证启动、入口、核心流程、停止、状态、升级、卸载及数据清理策略。
- 开发者中心操作报告实际执行到创建、上传、提交、审核、发布、下线还是账号变更，并保留 `application_id`、`upload_id`、`version_id` 和服务端原始状态。
- 发布说明与实际改动一致，且上传、提交和上线均获得用户明确授权。
