# 测试、签名与发布

只在构建、签名、安装验证或上架时读取本文件。

## 工具检查

先确认当前 `fnpack` 支持签名相关命令：

```bash
fnpack --help
fnpack cert --help
fnpack build --help
openssl version
```

文档示例使用支持签名的 `fnpack 1.3.3`，实际以本机帮助和开发者中心要求为准。macOS 若拦截下载的 `fnpack`，只对来自官方链接的二进制按系统设置允许运行，不要关闭全局安全检查。系统权限、Gatekeeper 与 FPK 签名是不同机制。

## 构建调试包

在应用目录中：

```bash
fnpack build --nosign
```

`--nosign` 只用于本地调试，不能提交上架。每次修改应用内容后重新构建。

安装测试方式：

```bash
appcenter-cli install-fpk ./myapp.fpk
appcenter-cli install-fpk ./myapp.fpk --env ./config.env
appcenter-cli list
appcenter-cli start <appname>
appcenter-cli stop <appname>
```

包含向导的应用可提供环境变量文件。没有 CLI 或开发环境不支持时，也可通过应用中心手动安装本地包；手动安装只用于测试，不是公开分发方式。

## 测试矩阵

按应用风险覆盖：

### 安装与入口

- 全新安装成功。
- 桌面入口、iframe、端口服务或网关地址可打开。
- 默认配置可生成，缺失或错误配置给出清晰错误。
- 不满足系统版本、架构或依赖条件时安装被正确阻止。

### 生命周期

- `start` 启动服务并返回 `0`。
- `status` 对运行和未运行分别返回 `0`、`3`。
- `stop` 停止正确进程或容器，不误伤其他应用。
- 重复 start、stop、status 不产生破坏性副作用。
- 脚本失败时用户可见日志能指出可处理的问题。

### 数据与升级

- 创建、读取、更新、删除核心数据。
- 服务重启后持久数据仍存在，配置没有被错误覆盖。
- 从受支持的上一版本升级，配置和数据迁移正确。
- 升级中断或重复执行后仍可恢复。
- 卸载遵循用户选择，保留或清理数据的边界正确。

### 权限与失败路径

- 未授权目录不可读写。
- 普通用户不能执行管理员操作。
- 路径穿越、符号链接逃逸和编码变体被拒绝。
- 依赖不可用、数据目录不可写、端口占用、外部服务超时和资源不足时有明确结果。
- 只测试真实支持的架构。`platform=all` 必须由 x86 与 ARM 设备的实际结果支撑。

## 生成签名包

### 首次准备

在项目之外保存签名材料：

```bash
openssl req -new -newkey rsa:2048 -nodes \
  -keyout developer.key \
  -out developer.csr \
  -subj "/CN=fnOS Development/O=fnOS/OU=P1"
chmod 600 developer.key
```

只向开发者中心上传 `developer.csr`。下载签发证书后：

```bash
fnpack cert import -key ./developer.key -crt ./developer.crt
fnpack cert status
```

只更新同一私钥对应的证书：

```bash
fnpack cert import -crt ./developer.crt
```

导入成功只代表本地格式、用途、有效期和公私钥匹配通过。证书是否有效、是否注销、是否属于当前账号和应用，仍以平台校验为准。

### 构建最终包

```bash
fnpack cert status
fnpack build
```

也可显式指定签名材料：

```bash
fnpack build --key /path/to/developer.key --cert /path/to/developer.crt
```

签名包包含 fnpack 自动生成的：

- `META-INF/signature.json`
- `META-INF/checksums.json`
- `META-INF/developer.crt`

不要手工修改这些文件。任何内容修改后重新构建签名包。

## 最终包复测

签名构建完成后重新安装 `.fpk`，不要沿用调试包的测试结论。至少验证：

- 最终包签名校验和手动安装提示符合预期。
- 安装、入口、核心流程、启停、升级和卸载。
- 数据持久化与清理策略。
- 目标 fnOS 版本和目标架构。

## 开发者中心发布

1. 确认开发者账号已激活，证书有效且属于当前账号。
2. 核对 `manifest` 中的应用名、版本、平台、系统范围和更新说明。
3. 上传最终签名包，等待解析完成。
4. 修正解析错误时重新构建和上传，不修改已签名包内部文件。
5. 提供真实截图、开发者信息和审核说明，提交审核。
6. 审核通过后仍需在开发者中心执行“发布上线”，否则不会正式公开。

发布前确认目标版本没有被其他发布覆盖。首次上架创建应用；后续更新进入现有应用的新版本流程，保持版本号单调递增。

私钥、`developer.key`、访问令牌和真实用户数据不得进入项目、日志、构建缓存或发布包。不得把证书私钥上传到任何地方。

## 发布授权

准备构建、测试报告和上传步骤属于开发工作。上传安装包、提交审核和发布上线会改变外部状态，只有在用户明确授权后才执行，并在每一步核对目标应用、版本、平台和证书。
