# 权限、网关与 API 集成

只在设计权限、应用入口、统一网关、文件访问或开放 API 时读取本文件。

## 最小权限

大多数应用使用专用包用户：

```json
{
  "defaults": {
    "run-as": "package"
  },
  "username": "myapp_user",
  "groupname": "myapp_group"
}
```

`join-groups` 只加入真实需要的系统组，例如硬件访问所需的 `video` 或 `render`。每增加一个组都会扩大可访问资源范围。

只有生命周期准备任务确实需要特权时才考虑 `run-as=root`，长期运行或面向网络的进程应在启动后切换到包用户。发布审核更关注长期 root 服务风险。不得使用 root 作为绕过权限设计问题的默认手段。

## 文件与共享资源

应用默认没有用户文件广泛访问权限。优先使用：

- 用户在应用设置中授权目录。
- 在 `config/resource` 中声明共享目录。
- `TRIM_DATA_ACCESSIBLE_PATHS` 获取用户授权路径。
- `TRIM_DATA_SHARE_PATHS` 获取共享资源路径。

只在没有目录需求时设置 `disable_authorization_path=true`。

处理文件路径时：

1. 将输入按目标平台规则规范化。
2. 解码所有预期编码后再次检查。
3. 拒绝 `..` 和任何逃逸根目录的路径。
4. 比较路径边界时不能只做字符串前缀判断，例如应确认目标位于允许目录下的真实边界内。
5. 检查符号链接、最终解析路径和当前用户的读、写、删除 ACL。
6. 文件操作结合当前用户执行，不能只依赖网关提供的登录状态。

不要使用 `st_dev + inode` 作为跨快照、升级或恢复后的永久文件身份。

## 应用入口

入口在 `app/ui/config` 的 `.url` 中声明。`desktop_uidir` 决定 UI 目录，`desktop_applaunchname` 应与其中一个入口 ID 一致。

应用入口可使用端口服务或统一网关。需要复用系统域名、NAS 登录上下文、API 或 WebSocket 时优先评估统一网关。

入口图标若有 `"icon": "images/icon_{0}.png"`，检查 fnOS 需要的每个尺寸文件都真实存在。项目包根目录仍遵守本技能的两枚 256 x 256 图标覆盖规则。

## 统一网关

网关入口示例：

```json
{
  ".url": {
    "myapp.main": {
      "title": "My App",
      "icon": "images/icon_{0}.png",
      "type": "iframe",
      "protocol": "",
      "gatewayPrefix": "/app/myapp",
      "gatewaySocket": "app.sock",
      "url": "/app/myapp",
      "allUsers": true
    }
  }
}
```

规则：

- `gatewayPrefix` 使用稳定的 `/app/{appname}` 或 `/app/{appname}/{customPath}`。
- `gatewaySocket` 只填写 Socket 文件名，不要写目录。
- Socket 放在已安装应用的 `TRIM_APPDEST` 下，通常是 `app.sock`。
- 网关入口忽略 `protocol` 和 `port`。
- HTTP 与 WebSocket 路由保持在声明的 `gatewayPrefix` 下。
- WebSocket 建议使用稳定子路径，例如 `/app/myapp/ws`。

网关会先校验 fnOS 用户会话，再转发：

- `X-Trim-Userid`
- `X-Trim-Isadmin`
- `X-Trim-Username`

这些 Header 可作为已认证身份上下文，但应用仍必须检查对象级和业务级权限。客户端请求体或 WebSocket 消息中的用户 ID 不可信。WebSocket 建立后应把连接绑定到网关 Header 中的用户。

## 业务鉴权

至少覆盖：

- 普通用户只能访问自己的记录和文件。
- 管理接口验证管理员身份。
- 高风险操作执行显式确认和权限检查。
- 记录 ID、文件路径、分享链接和资源 ID 都与当前用户关联。
- 未认证回调和健康检查只开放必要方法、路径和数据。

网关登录成功不代表用户对目标数据有权限。

## 开放 API

- 先查 https://developer.fnnas.com/llms.txt 定位准确页面。
- 只声明当前接口需要的 API scope。
- `TRIM_API_TOKEN` 由运行时提供，不得写死或回显。
- 使用文档规定的调用约定、错误码和页面能力。
- 缺少接口、字段、权限或返回结构说明时，明确列为待确认，不伪造接口。
- 前端能力通过文档中的 JS SDK 入口使用；需要 `micro_app=true` 时按官方说明设置 manifest。

## 网络面

- 只监听应用需要的地址与协议。
- 只开放必要端口，固定端口须与 `manifest.service_port` 一致。
- 不向网络暴露数据库、配置、私钥、内部日志或调试端点。
- 对上传大小、请求频率、超时和并发设置合理上限。
- 外部依赖不可用时返回可诊断错误，不无限重试或阻塞生命周期脚本。
