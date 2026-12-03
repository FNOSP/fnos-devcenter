# fnos-devcenter

一套用于飞牛 fnOS 应用开发、FPK 打包测试、证书签名和开发者中心自动化的 Agent Skills 技能包，覆盖从应用创建到上传、审核和发布的完整流程。

三个 skill 都以标准 `SKILL.md` 为入口，核心指令不依赖特定 agent。支持目录式 skill 的宿主可以直接加载；无法自动发现目录的宿主也可以由 agent 读取对应路径后执行。`agents/openai.yaml` 仅提供可选的宿主界面元数据，不是运行前置条件。

> [!NOTE]
> 开发者中心 CLI 使用控制台内部接口，不是官方承诺稳定的 Open API。接口可能随控制台更新而变化，重要操作前应先用只读命令核对会话和远端状态。

## 兼容性

- 适用于能够读取 `SKILL.md`、访问 skill 目录并执行终端命令的多数 agent。
- 宿主不支持自动发现 skill 时，可以直接要求 agent 读取对应 `SKILL.md`。
- 宿主不能执行命令时，仍可使用 skill 中的规范、检查清单和命令模板，但不得声称命令或设备测试已经执行。
- skill 的安装目录、自动发现方式和显式调用语法由宿主决定，具体以宿主文档为准。
- `agents/openai.yaml` 是可选的宿主扩展；删除它不影响 `SKILL.md` 的核心工作流。

## 技能选择

| 技能 | 适用场景 | 包含内容 |
| --- | --- | --- |
| `fnos-devcenter` | 从一个想法完成开发、测试、签名、上传、审核和发布 | 聚合应用开发、使用动作与开发者中心 CLI |
| `fnos-app-development` | 只需应用结构、生命周期、权限、网关、打包和签名指导 | 应用开发文档与参考资料 |
| `fnos-developer-center-api` | 只需无界面操作开发者中心 | CLI、使用动作、协议参考、评估和测试 |

通常优先使用 `fnos-devcenter`。需要缩小上下文或只处理单一阶段时，再使用对应的独立 skill。

## 项目结构

```text
.
├── README.md
├── certs/                         # 本地签名材料，禁止提交或上传
└── docs/
    ├── fnos-devcenter/               # 端到端聚合 skill
    ├── fnos-app-development/         # 应用开发 skill
    ├── fnos-developer-center-api/    # 开发者中心 CLI skill
    └── fnos-developer-center-api.md  # 独立 CLI 使用说明
```

`docs/fnos-devcenter/` 是自包含的合并版本，包含应用开发参考、开发者中心协议、使用动作、CLI、评估和测试，内容与两个独立 skill 中的对应文件保持同步。

## 安装

### 使用 skills CLI

下面的 `--agent` 值需要替换为宿主支持的值。例如 Codex 可使用 `codex`：

```bash
AGENT=codex
npx skills add XiGeMaX/fnos-devcenter \
  --skill fnos-devcenter \
  --global --agent "$AGENT" --yes
```

只安装两个独立 skill：

```bash
AGENT=codex
npx skills add XiGeMaX/fnos-devcenter \
  --skill fnos-app-development fnos-developer-center-api \
  --global --agent "$AGENT" --yes
```

宿主的安装位置和刷新方式不同，安装后按宿主要求重新加载 skill 列表。

### 手动安装

将需要的 skill 目录复制到宿主的 skills 目录：

```bash
SKILLS_DIR="${SKILLS_DIR:?set SKILLS_DIR to the host skills directory}"
cp -R docs/fnos-devcenter "$SKILLS_DIR/"
```

同时安装两个独立 skill：

```bash
SKILLS_DIR="${SKILLS_DIR:?set SKILLS_DIR to the host skills directory}"
cp -R docs/fnos-app-development docs/fnos-developer-center-api "$SKILLS_DIR/"
```

### 不安装直接使用

如果 agent 能访问当前仓库，可以直接指定 skill 路径：

```text
请读取 docs/fnos-devcenter/SKILL.md，并按其中的流程完成当前任务。
```

支持 `$skill-name` 显式调用语法的宿主也可以使用：

```text
使用 $fnos-devcenter 创建一个 Docker 版 fnOS 应用，并完成本地打包和测试。
```

```text
使用 $fnos-developer-center-api 查询我的应用列表和当前会话状态。
```

## 验证 CLI

在仓库内直接运行：

```bash
CLI="./docs/fnos-devcenter/scripts/fnos_dev_center.py"
python3 "$CLI" --help
python3 "$CLI" whoami
```

安装后改用实际安装路径：

```bash
SKILLS_DIR="${SKILLS_DIR:?set SKILLS_DIR to the host skills directory}"
CLI="$SKILLS_DIR/fnos-devcenter/scripts/fnos_dev_center.py"
python3 "$CLI" --help
```

`whoami` 需要有效的开发者中心会话。CLI 默认读取 `~/.config/fnos-dev-center/cookie.txt`，也可以通过 `FNOS_DEV_COOKIE` 提供 Cookie：

```bash
export FNOS_DEV_COOKIE='name=value; name2=value2'
python3 "$CLI" whoami
```

Cookie 文件权限应设置为 `0600`。不要把 Cookie、密码、验证码或证书私钥写入命令日志、仓库或发布包。

## 端到端流程

1. 明确测试设备、fnOS 版本、CPU 架构、Native 或 Docker 运行方式，以及所需目录和网络权限。
2. 使用 `fnpack create` 创建项目，并按模板补齐 `manifest`、`config/`、`cmd/` 和应用代码。
3. 用 `fnpack build --nosign` 构建调试包，在真实 fnOS 设备上完成安装和生命周期测试。
4. 导入当前开发者证书，执行 `fnpack build`，然后重新测试签名包。
5. 使用 CLI 的使用动作完成应用创建、上传、提交和发布，并在每一步保留真实 ID 与服务端状态。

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

## 使用动作

当请求是一个完整目标，例如“登录并保存会话”“创建并发布首个 FPK”或“更新已有应用”，先按 [use-actions.md](docs/fnos-devcenter/references/use-actions.md) 选择最接近的动作。

`use-actions` 是目标到 CLI 动作的路由和验收参考，不是需要逐字重放的可执行脚本。它按三种模式组织操作：

| 模式 | 标识 | 使用场景 | 输出 |
| --- | --- | --- | --- |
| 目标工作流 | `UA01` 至 `UA16` | 用户给出完整结果，例如登录、发布或更新应用 | 前置检查、命令组合、成功条件 |
| 逐项操作 | 69 个操作 ID，例如 `APPS-04`、`UPLOAD-05` | 只需要执行或确认一个原子操作 | 单条 CLI 命令、写操作属性和完成判据 |
| 原始接口兜底 | `API-01` | 控制台新增能力尚无专用命令 | 受限路径的原始 HTTP 请求 |

一次完整目标按以下方式运作：

```text
解析目标
  -> 匹配 UA 工作流和所需操作 ID
  -> 用只读命令核对会话、归属、状态和阻塞项
  -> 只执行完成目标所需的最小命令组
  -> 写操作显式传入 --yes
  -> 重新读取服务端状态并保存关键 ID
  -> 报告实际完成位置、失败点和最终验收结果
```

例如，“创建并发布首个 FPK”会对齐 `UA02`，依次使用创建检查、应用创建、分片上传、版本提交、版本发布和最终状态查询，而不是只执行 `upload` 后就宣称发布完成。

> [!IMPORTANT]
> `--yes` 只解除 CLI 的写操作保护，不替代用户授权。上传、提交审核、审核决定、发布、下线和证书撤销仍须有明确的执行授权。

每个动作都必须通过前置条件、正确命令组、`code === 0`、关键 ID、服务端实际状态和敏感信息检查。真实应用、上传、版本和证书 ID 始终优先；动作参考与实际响应冲突时，以只读复核结果为准。

更多资料：

- [独立 CLI 使用说明](docs/fnos-developer-center-api.md)
- [聚合 skill](docs/fnos-devcenter/SKILL.md)
- [使用动作与评估](docs/fnos-devcenter/references/use-actions.md)
- [控制台接口参考](docs/fnos-devcenter/references/developer-center-api.md)
- [应用开发 skill](docs/fnos-app-development/SKILL.md)

## 环境要求

- 支持目录式 `SKILL.md` 的 agent 或兼容 skill 宿主。
- 使用 `npx skills` 在线安装时需要 Node.js 和 npm；也可以从源码手动安装。
- Python 3.9 或更高版本，仅用于开发者中心 CLI。
- 可用的 fnOS 测试设备、管理员账号和存储空间。
- 支持签名的 `fnpack`；用 `fnpack --help` 和 `fnpack cert --help` 核对本机版本。
- 构建、安装和设备测试所需的 `appcenter-cli`，或可使用应用中心手动安装。
- Docker 应用需要可用的容器构建与运行环境。
- 开发者账号、有效证书和相应的应用归属权限。

## 安全默认值

- 默认以 `package` 用户运行应用，只声明实际需要的权限、端口、组和目录。
- 使用 `TRIM_APPDEST`、`TRIM_PKGETC`、`TRIM_PKGVAR`、`TRIM_PKGTMP` 和 `TRIM_PKGHOME`，不硬编码应用安装路径。
- `cmd/main` 必须实现 `start`、`stop` 和 `status`，并正确返回 `0`、`1` 或 `3`。
- 包根目录的 `ICON.PNG` 与 `ICON_256.PNG` 均使用 256 x 256 px，单文件不超过 1024 KB。
- 统一网关身份头只能作为已认证上下文，应用仍需执行对象级和业务级鉴权。
- 应用存在 `submitted`、`reviewing`、`processing` 或 `approved` 版本时，上传默认停止。
- 已发布版本不可覆盖；更新时递增版本、更新 `changelog`，并完成升级测试。
- `certs/` 仅用于本地签名材料，已被 `.gitignore` 和本机 `.git/info/exclude` 排除；不要使用 `git add -f`，也不要将其复制到 skill、归档、FPK 或上传任务。
- 私钥、Cookie、令牌、验证码和真实用户数据不得进入仓库、日志或 FPK。开发者中心只接收 CSR；`certs/` 本身不得上传。

## 开发与测试

运行两个 skill 中的 CLI 测试：

```bash
PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
  -s docs/fnos-developer-center-api/scripts \
  -p 'test_*.py' -v

PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover \
  -s docs/fnos-devcenter/scripts \
  -p 'test_*.py' -v
```

运行动作覆盖和写保护评估：

```bash
PYTHONDONTWRITEBYTECODE=1 \
  python3 docs/fnos-developer-center-api/scripts/evaluate_use_actions.py

PYTHONDONTWRITEBYTECODE=1 \
  python3 docs/fnos-devcenter/scripts/evaluate_use_actions.py
```

测试使用本地模拟控制台接口，不会访问真实开发者中心。静态测试和模拟测试通过，不能替代真实 fnOS 设备上的安装、生命周期、权限和升级验证。

## 已知限制

- 不同宿主的 skill 发现、安装和显式调用方式不同，应以宿主文档为准。
- 控制台内部接口可能变化；优先使用专用命令，并用只读请求核对结果。
- CLI 不求解人机验证，不绕过邮箱或短信验证码、频率限制和账号安全验证。
- 证书、账号和应用归属关系最终以开发者中心校验为准。
- 发布前必须在目标 fnOS 版本和架构上测试最终签名包。
