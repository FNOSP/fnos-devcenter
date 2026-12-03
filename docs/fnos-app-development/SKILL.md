---
name: fnos-app-development
description: "Build, test, sign, and publish native or Docker fnOS FPK apps. Use for manifests, lifecycle scripts, privileges, gateway/API integration, package icons, fnpack, appcenter-cli, and developer-center release."
---

# 飞牛 fnOS 应用开发

使用本技能完成飞牛 fnOS 应用从需求澄清、创建、开发、打包、测试、签名到上架的完整流程。始终依据实际系统版本、官方文档和测试结果作答，不假设未公开接口存在。

本 skill 的核心流程不依赖特定 agent。相对路径均以本 skill 目录为基准；需要执行命令时使用宿主提供的终端或等效工具。`agents/openai.yaml` 仅提供可选的宿主界面元数据，不是执行前置条件。

## 事实来源

先读取文档索引，再按任务查阅具体页面：

- 文档索引：https://developer.fnnas.com/llms.txt
- 完整文档：https://developer.fnnas.com/llms-full.txt
- 当前页面或开放 API 页面的“复制给 AI”内容可作为精确上下文。

涉及接口、权限、生命周期、环境变量、网关或发布规则时，优先使用索引中的页面。文档没有说明的能力必须标为待确认，不能凭经验补齐参数或行为。

## 端到端流程

1. **准备环境并定义交付约束**：准备专用的 fnOS 测试设备、管理员账号和可用存储。确认应用目标、测试设备 fnOS 版本、Native 或 Docker 运行方式、技术栈、CPU 架构、用户入口、需要的目录访问和外部服务。无法确认但可合理推断时，记录假设并在测试计划中验证。
2. **创建项目**：使用 `fnpack create <appname>`。服务类应用可加 `--without-ui true`，Docker 应用使用 `--template docker`，不要手写一套与模板冲突的目录结构。
3. **实现应用包**：完成 `manifest`、`config/privilege`、`config/resource`、`cmd/` 生命周期脚本、UI 入口和实际业务代码。Native 与 Docker 的分支细节读取 [build-and-lifecycle.md](references/build-and-lifecycle.md)。
4. **处理图标**：包根目录必须同时包含 `ICON.PNG` 和 `ICON_256.PNG`，两者都使用 **256 x 256 px**。这是本项目对文档中 `ICON.PNG` 64 x 64 px 规则的明确覆盖。不要生成替代图标，除非用户明确要求；若 `fnpack` 或目标系统实测拒绝该尺寸，报告冲突并等待用户确认，不要静默改尺寸。
5. **接入权限与服务**：默认以 `run-as=package` 运行。需要网关、WebSocket、用户身份、文件访问或开放 API 时，先读取 [security-and-integration.md](references/security-and-integration.md)。
6. **本地验证**：用 `fnpack build --nosign` 生成调试包，通过应用中心或 `appcenter-cli` 在测试 NAS 上验证安装、启动、入口、核心流程、停止、状态、升级、卸载和数据持久化。
7. **签名发布**：导入当前开发者的有效证书后执行 `fnpack build`，重新测试最终签名包，再上传开发者中心。签名、测试和发布门槛详见 [test-sign-release.md](references/test-sign-release.md)。
8. **保持版本不可变**：不覆盖已发布版本。更新时修改 `manifest.version` 和面向用户的 `changelog`，保留历史版本语义，重新构建并完成升级测试。

上传、提交审核和“发布上线”都是外部变更。除非用户明确要求，准备好构建产物和操作步骤即可，不要自行提交或上线。

## 不可省略的约束

- 使用 `TRIM_APPDEST`、`TRIM_PKGETC`、`TRIM_PKGVAR`、`TRIM_PKGTMP`、`TRIM_PKGHOME` 等运行时变量，不硬编码 `/var/apps/...`。
- `cmd/main` 必须处理 `start`、`stop`、`status`。成功返回 `0`，失败返回 `1`，`status` 表示未运行时返回 `3`。
- 安装、升级、配置和卸载脚本应可重复执行。用户可见的失败原因写入 `TRIM_TEMP_LOGFILE`，错误信息应简短、明确、可处理。
- `platform=all` 只在所有二进制、依赖和 Docker 镜像都真实支持 x86_64 与 arm64 时使用。
- 只声明实际需要的 `join-groups`、API scope、端口、目录授权和共享资源。长期运行或面向网络的进程不要使用 root。
- 统一网关确认的是登录状态，不是业务权限。使用 `X-Trim-Userid`、`X-Trim-Isadmin` 和 `X-Trim-Username` 作为可信身份上下文，同时执行应用自身的对象级鉴权。
- 不信任请求体、WebSocket 消息、向导变量或客户端传来的用户 ID。处理文件路径时规范化输入，拒绝目录穿越和越界访问，并校验真实权限。
- 私钥、证书私钥、令牌和真实用户数据不得写入仓库、日志或 `.fpk`。
- AI 生成的代码必须在 fnOS 测试设备上验证，重点检查文件权限、数据清理、生命周期脚本、失败路径和升级行为。

## AI 辅助开发

为用户准备可复用上下文时，使用 [ai-assisted-development.md](references/ai-assisted-development.md) 中的提问模板。明确要求 AI：

1. 先依据官方索引定位相关规范。
2. 只使用文档公开的接口、权限和生命周期规则。
3. 区分已核实内容、假设和缺失信息。
4. 给出设备验证步骤，而不是把静态代码检查当作完成标准。

## 参考文件路由

- 创建项目、编写 manifest、生命周期、Native/Docker 差异：读取 [build-and-lifecycle.md](references/build-and-lifecycle.md)。
- 设计权限、资源、入口、网关、WebSocket、文件访问或开放 API：读取 [security-and-integration.md](references/security-and-integration.md)。
- 选择构建方式、测试矩阵、签名、上传或发布：读取 [test-sign-release.md](references/test-sign-release.md)。
- 将任务交给其他 AI 助手，或审查 AI 生成结果：读取 [ai-assisted-development.md](references/ai-assisted-development.md)。

## 完成标准

只有同时满足以下条件才能称为可交付：

- 项目结构、manifest、权限和资源声明与目标 fnOS 版本一致。
- 包根目录的两个图标均为 256 x 256 px，且文件大小不超过 1024 KB。
- 无签名调试包和最终签名包都已按风险完成安装测试。
- 已验证启动、入口、核心流程、停止、状态、升级、卸载及数据清理策略。
- 发布说明与实际改动一致，且发布操作获得用户明确授权。
