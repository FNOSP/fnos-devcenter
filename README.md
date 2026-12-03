# fnos-devcenter

一套用于飞牛 fnOS 应用开发、FPK 打包测试、证书签名和开发者中心自动化的 Codex 技能，采用 GPL-3.0 许可证开源。

项目把应用包开发规范、生命周期约束、发布流程和无界面控制台 CLI 放在同一工作区，方便从创建项目一直做到上传、审核和发布。

> [!NOTE]
> 开发者中心 CLI 使用控制台内部接口，不是官方承诺稳定的 Open API。接口可能随控制台更新而变化，重要操作前应先用只读命令核对会话和远端状态。

## 能力

- 创建 Native 或 Docker 类型的 fnOS 应用，并遵循 `fnpack` 模板结构。
- 编写 `manifest`、权限、资源、桌面入口、统一网关和生命周期脚本。
- 按测试矩阵验证安装、启动、停止、升级、卸载、数据持久化和失败路径。
- 使用开发者证书生成签名 FPK，并在签名后重新测试最终包。
- 通过 CLI 管理应用、分片上传、版本、截图、审核、发布、商店评价、证书、Beta 设备和账号设置。
- 按 16 个目标工作流和 69 个逐项操作执行任务，并校验写操作的 `--yes` 保护。
- 在缺少专用命令时，通过受写操作保护的原始接口透传完成排查或临时扩展。

## 技能选择

| 技能 | 适用场景 | 包含内容 |
| --- | --- | --- |
| `fnos-devcenter` | 从一个想法完成开发、测试、签名、上传、审核和发布 | 聚合应用开发与开发者中心 CLI |
| `fnos-app-development` | 只需应用结构、生命周期、权限、网关、打包和签名指导 | 应用开发文档与参考资料 |
| `fnos-developer-center-api` | 只需无界面操作开发者中心 | CLI、协议参考和测试 |

通常优先使用 `fnos-devcenter`。需要缩小上下文时，再安装对应的独立技能。

## 快速开始

### 1. 安装技能

在线安装聚合技能（推荐）：

```bash
npx skills add XiGeMaX/fnos-devcenter \
  --skill fnos-devcenter \
  --global --agent codex --yes
```

安装后重新打开 Codex 会话。后续更新已安装技能：

```bash
npx skills update fnos-devcenter --global
```

只安装独立技能：

```bash
npx skills add XiGeMaX/fnos-devcenter \
  --skill fnos-app-development fnos-developer-center-api \
  --global --agent codex --yes
```

开发或调试本仓库时，也可以直接复制当前工作区中的技能：

```bash
mkdir -p "$HOME/.agents/skills"
cp -R docs/fnos-devcenter "$HOME/.agents/skills/"
```

重新打开 Codex 会话后，可直接在提示词中引用技能：

```text
使用 $fnos-devcenter 创建一个 Docker 版 fnOS 应用，并完成本地打包和测试。
```

```text
使用 $fnos-developer-center-api 查询我的应用列表和当前会话状态。
```

### 2. 验证 CLI

```bash
CLI="$HOME/.agents/skills/fnos-devcenter/scripts/fnos_dev_center.py"
python3 "$CLI" --help
python3 "$CLI" whoami
```

`whoami` 需要有效的开发者中心会话。CLI 默认读取 `~/.config/fnos-dev-center/cookie.txt`，也可以通过 `FNOS_DEV_COOKIE` 提供 Cookie：

```bash
export FNOS_DEV_COOKIE='name=value; name2=value2'
python3 "$CLI" whoami
```

Cookie 文件权限应设置为 `0600`。不要把 Cookie、密码、验证码或证书私钥写入命令日志、仓库或发布包。

### 3. 运行端到端流程

1. 明确测试设备、fnOS 版本、CPU 架构、Native 或 Docker 运行方式，以及所需目录和网络权限。
2. 使用 `fnpack create` 创建项目，并按模板补齐 `manifest`、`config/`、`cmd/` 和应用代码。
3. 用 `fnpack build --nosign` 构建调试包，在真实 fnOS 设备上完成安装和生命周期测试。
4. 导入当前开发者证书，执行 `fnpack build`，然后重新测试签名包。
5. 使用 CLI 的 `find-app`、`upload`、`versions submit` 和 `versions publish` 完成发布流程。

> [!WARNING]
> 上传 FPK、提交审核、审核决定、发布、下线和证书撤销都会改变外部状态。CLI 的 `--yes` 只是写操作保护，不代表已经获得操作授权。

## 常用 CLI

CLI 只使用 Python 标准库，要求 Python 3.9 或更高版本。全局参数必须放在子命令之前。

```bash
python3 "$CLI" find-app --app-name com.example.app
python3 "$CLI" apps list
python3 "$CLI" upload --app-id app_xxx --fpk ./example-1.0.0.fpk --yes
python3 "$CLI" versions get --app-id app_xxx --version-id version_xxx
python3 "$CLI" versions submit \
  --app-id app_xxx --version-id version_xxx \
  --review-note "首次提交" --yes
python3 "$CLI" versions publish \
  --app-id app_xxx --version-id version_xxx --yes
```

上传中断后使用 `resume-upload` 续传。发布前 CLI 会重新读取版本并要求状态为 `approved`；审核通过不等于已经上线。

查看完整命令和协议：

- [CLI 使用说明](docs/fnos-developer-center-api.md)
- [使用动作与评估](docs/fnos-developer-center-api/references/use-actions.md)
- [控制台接口参考](docs/fnos-developer-center-api/references/api.md)
- [聚合技能说明](docs/fnos-devcenter/SKILL.md)

### 使用动作

当请求是一个完整目标，例如“登录并保存会话”“创建并发布首个 FPK”或“更新已有应用”，先按 [use-actions.md](docs/fnos-developer-center-api/references/use-actions.md) 选择最接近的动作。

该文档提供 `UA01` 至 `UA16` 的适用请求、前置条件、命令序列和成功条件，并覆盖当前 CLI 的 69 个操作。执行时以真实 ID、服务端状态和只读复核结果为准，不要把动作参考当成固定脚本。

## 环境要求

- Codex 技能支持。
- 使用 `npx skills` 在线安装时需要 Node.js 和 npm；也可以从源码手动安装。
- Python 3.9 或更高版本，仅用于开发者中心 CLI。
- 可用的 fnOS 测试设备、管理员账号和存储空间。
- 支持签名的 `fnpack`；用 `fnpack --help` 和 `fnpack cert --help` 核对本机版本。
- 构建、安装和设备测试所需的 `appcenter-cli`，或可使用应用中心手动安装。
- Docker 应用需要可用的容器构建与运行环境。
- 开发者账号、有效证书和相应的应用归属权限。

## 项目结构

```text
.
├── docs/
│   ├── fnos-devcenter/               # 端到端聚合技能
│   ├── fnos-app-development/         # 应用开发技能
│   ├── fnos-developer-center-api/    # 开发者中心 CLI 技能
│   │   ├── references/use-actions.md
│   │   └── scripts/evaluate_use_actions.py
│   └── fnos-developer-center-api.md  # 独立 CLI 使用说明
├── LICENSE                           # GNU GPL v3.0
└── README.md
```

`docs/fnos-devcenter/` 内包含应用开发参考文档、接口协议、CLI 和测试；其中 CLI 与测试文件同独立 API 技能中的版本保持相同内容。

本地签名材料可放在 `certs/`，该目录已被 `.gitignore` 排除，不应提交。

## 安全默认值

- 默认以 `package` 用户运行应用，只声明实际需要的权限、端口、组和目录。
- 使用 `TRIM_APPDEST`、`TRIM_PKGETC`、`TRIM_PKGVAR`、`TRIM_PKGTMP` 和 `TRIM_PKGHOME`，不硬编码应用安装路径。
- `cmd/main` 必须实现 `start`、`stop` 和 `status`，并正确返回 `0`、`1` 或 `3`。
- 包根目录的 `ICON.PNG` 与 `ICON_256.PNG` 均使用 256 x 256 px，单文件不超过 1024 KB。
- 统一网关身份头只能作为已认证上下文，应用仍需执行对象级和业务级鉴权。
- 应用存在 `submitted`、`reviewing`、`processing` 或 `approved` 版本时，上传默认停止。
- 已发布版本不可覆盖；更新时递增版本、更新 `changelog`，并完成升级测试。
- 私钥、Cookie、令牌、验证码和真实用户数据不得进入仓库、日志或 FPK。

## 开发与测试

运行开发者中心 CLI 的本地测试：

```bash
python3 -m unittest discover \
  -s docs/fnos-developer-center-api/scripts \
  -p 'test_*.py' -v
```

运行动作覆盖和写保护评估：

```bash
python3 docs/fnos-developer-center-api/scripts/evaluate_use_actions.py
```

测试使用本地模拟控制台接口，不会访问真实开发者中心。静态测试和模拟测试通过，不能替代真实 fnOS 设备上的安装、生命周期、权限和升级验证。

## 已知限制

- 控制台内部接口可能变化；优先使用专用命令，并用只读请求核对结果。
- CLI 不求解人机验证，不绕过邮箱或短信验证码、频率限制和账号安全验证。
- 证书、账号和应用归属关系最终以开发者中心校验为准。
- 发布前必须在目标 fnOS 版本和架构上测试最终签名包。
