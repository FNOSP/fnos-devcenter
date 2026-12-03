# 项目结构与生命周期

只在创建应用、编辑 `manifest`、实现生命周期脚本或区分 Native/Docker 应用时读取本文件。

## 标准包结构

```text
myapp/
├── ICON.PNG
├── ICON_256.PNG
├── manifest
├── app/
│   └── ui/
├── cmd/
│   ├── install_init
│   ├── install_callback
│   ├── main
│   ├── upgrade_init
│   ├── upgrade_callback
│   ├── uninstall_init
│   ├── uninstall_callback
│   ├── config_init
│   └── config_callback
├── config/
│   ├── privilege
│   └── resource
└── wizard/
```

Docker 模板还会在 `app/docker/` 下提供 `docker-compose.yaml`。保留模板所需目录，不要仅为了目录整齐删减打包必需文件。

## 图标覆盖规则

包根目录必须包含两个文件：

- `ICON.PNG`：256 x 256 px
- `ICON_256.PNG`：256 x 256 px

这是本项目明确指定的尺寸规则，覆盖上游文档中 `ICON.PNG` 为 64 x 64 px 的示例。两个文件应使用一致的视觉识别，均满足：

- PNG 或 JPG；包内文件名为指定的两个 PNG。
- sRGB。
- 完整正方形画布。
- 单个文件不超过 1024 KB。
- 视觉主体使用圆角矩形风格，重要内容不贴近边缘，缩小后仍可辨认。

除非用户明确要求，不创建、重绘或替换图标。若目标系统实测不接受 256 x 256 的 `ICON.PNG`，停止并报告兼容性冲突。

应用入口图标若使用 `images/icon_{0}.png`，需确保 UI 目录中所有被引用的尺寸实际存在。不要把入口图标与本项目“两个包图标都用 256”的覆盖规则混为一谈。

## Manifest 要点

`manifest` 是根目录下无扩展名的 INI 风格文件。按应用能力设置字段：

- 基础信息：`appname`、`version`、`display_name`、`desc`。
- 第三方来源：`source=thirdparty`。
- 架构：`platform=x86`、`arm` 或 `all`。
- 开发者信息：`maintainer`、`maintainer_url`，必要时设置 `distributor` 和 `distributor_url`。
- 兼容范围：`os_min_version`，存在明确上限时再设置 `os_max_version`。
- 运行控制：`ctl_stop=true|false`。
- 安装：`install_type`、`install_dep_apps`。多个依赖使用 `:` 分隔，最低版本使用 `>`，例如 `database>2.2.2:cache`。
- 桌面入口：`desktop_uidir`、`desktop_applaunchname`。
- 服务端口：`service_port`、`checkport`。
- 授权设置：仅在应用不需要目录授权时设置 `disable_authorization_path=true`。
- 更新说明：`changelog`。

版本字段应反映真实发布版本，已发布版本不可覆盖。版本更新时同步更新面向用户的 `changelog`。

`service_port` 可声明多个端口。fnOS 1.2.1200 及以上支持逗号分隔的多个端口和向导变量；使用这些能力时设置对应最低系统版本。`checkport` 默认在启动前检查声明的端口；不监听固定端口的应用可省略 `service_port`，或在确实适合时设置 `checkport=false`。

## 运行时目录

安装后应用目录位于 `/var/apps/{appname}`，但脚本不得依赖这个硬编码前缀。

- `TRIM_APPDEST`：已安装程序和运行资源，即 `target`。
- `TRIM_PKGETC`：配置，即 `etc`。
- `TRIM_PKGVAR`：跨重启保留的运行数据，即 `var`。
- `TRIM_PKGTMP`：临时文件，即 `tmp`。
- `TRIM_PKGHOME`：应用用户数据，即 `home`。
- `TRIM_PKGMETA`：元数据。
- `TRIM_TEMP_LOGFILE`：生命周期脚本的用户可见错误输出。

其他常用上下文包括 `TRIM_APPNAME`、`TRIM_APPVER`、`TRIM_OLD_APPVER`、`TRIM_APP_STATUS`、`TRIM_SERVICE_PORT`、`TRIM_USERNAME`、`TRIM_GROUPNAME`、`TRIM_RUN_USERNAME`、`TRIM_SYS_VERSION` 和 `TRIM_SYS_ARCH`。向导变量不带 `TRIM_` 前缀；自定义变量也不要使用该前缀。

## 生命周期脚本

| 脚本 | 执行时机 | 主要职责 |
| --- | --- | --- |
| `install_init` | 安装文件前 | 前置检查、冲突检查 |
| `install_callback` | 安装文件后 | 首次初始化、生成配置 |
| `main` | 启动、停止或查询运行状态 | 管理服务进程 |
| `upgrade_init` | 升级前 | 备份、兼容性检查 |
| `upgrade_callback` | 升级后 | 数据与配置迁移 |
| `uninstall_init` | 卸载文件前 | 停止服务、读取保留数据选项 |
| `uninstall_callback` | 清理文件后 | 按策略清理数据 |
| `config_init` | 配置变更前 | 校验新配置 |
| `config_callback` | 配置变更后 | 写入配置、重启或通知服务 |

`main` 的协议：

```bash
#!/bin/bash

case "$1" in
  start)
    # Start the service.
    exit 0
    ;;
  stop)
    # Stop the service.
    exit 0
    ;;
  status)
    # Exit 0 when running, 3 when not running.
    exit 0
    ;;
  *)
    echo "Unsupported action: $1" > "$TRIM_TEMP_LOGFILE"
    exit 1
    ;;
esac
```

退出码统一为：

- `0`：成功；`status` 表示运行中。
- `1`：失败。
- `3`：`status` 表示未运行。

脚本可能因重试、恢复或升级被重复调用。创建目录、迁移文件、更新配置和清理操作都应幂等。失败前把可处理的错误写入 `TRIM_TEMP_LOGFILE`。

## Native 应用

Native 应用需要自行确保运行环境、进程管理和停止逻辑正确。打包运行时可通过 `install_dep_apps` 声明，例如 `python312`、`nodejs_v22` 或 `java-21-openjdk`。调用运行时前，在生命周期脚本中加入对应运行时的 bin 路径。

启动命令应：

- 使用 `TRIM_APPDEST` 定位程序。
- 使用 `TRIM_PKGETC`、`TRIM_PKGVAR` 和 `TRIM_PKGTMP` 分离配置、持久数据和临时数据。
- 在 `stop` 中只停止本应用进程，避免宽泛匹配误杀其他应用。
- 在 `status` 中检查真实进程或健康状态，不要只检查锁文件。
- 在启动失败时输出可操作的日志并返回 `1`。

## Docker 应用

从 `fnpack create <appname> --template docker` 起步，检查生成的 `docker-compose.yaml`、资源声明和生命周期脚本。

- 镜像必须使用固定、可追溯的版本，不使用含义漂移的 `latest`。
- 目录映射使用 fnOS 运行时路径，容器数据落在适合持久化的目录。
- 使用 `TRIM_APPDEST` 时考虑容器内外的路径差异。
- `main start|stop|status` 通过 Compose 管理容器，并返回正确状态码。
- 使用统一网关时，把 `${TRIM_APPDEST}` 挂载到容器内，使服务能在该目录创建 `gatewaySocket`。
- 处理镜像拉取失败、依赖不可用、数据目录不可写和端口冲突等失败路径。

## 升级与数据

- 升级脚本要识别旧版本，并能处理重复执行。
- 数据迁移前先备份到临时目录或版本化目录。
- 配置文件迁移保留用户现有值，不默认覆盖。
- 卸载时尊重用户数据。需要用户选择时，在 `wizard/uninstall` 收集选择并传入脚本。
- 不把临时目录、日志缓存或派生索引当作唯一数据源。
