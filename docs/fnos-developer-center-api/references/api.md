# 飞牛开发者中心自动化接口参考

> 核对日期：2026-12-03
>
> 来源：`https://developer.fnnas.com/console/apps` 控制台前端构建产物及静态调用链
> API 前缀：`https://developer.fnnas.com/console/api/v1`

这些接口来自开发者中心控制台内部实现，不是官方承诺稳定的 Open API。路径、字段和状态会随控制台版本变化。

本文覆盖当前控制台可执行的业务操作：

- 登录、注册、开发者申请与激活
- 应用创建、查看、删除和应用预检
- FPK 分片上传、续传和传统上传
- 版本元数据、设置、截图、提交、发布、下线、撤回和删除
- 商店评价、评价回复和反馈
- 审核队列与审核决定
- 开发者证书签发、撤销、事件和下载
- Beta 测试设备与 App 绑定
- 邮箱、应急手机号、密码和退出登录

静态协议页面和文档页面本身没有额外业务写接口。

## 基础约定

- 认证使用同源 Cookie 会话，前端请求设置 `withCredentials: true`。
- 当前前端未观察到显式 `Authorization` 请求头。
- JSON 请求默认使用 `Content-Type: application/json`。
- 二进制分片使用 `Content-Type: application/octet-stream`。
- 文件上传使用 `multipart/form-data`。
- 普通 JSON 响应外壳如下：

```json
{
  "code": 0,
  "message": "ok",
  "data": {}
}
```

只有 `code === 0` 才是业务成功。`10002` 表示会话失效，应停止并重新取得授权会话。

大多数写操作不是幂等操作。创建、删除、提交、审核、发布、下线、证书撤销和账号安全操作不应盲目自动重试。

## 登录、注册与激活

### 人机验证配置

```http
GET /console/api/v1/human-verification/config
```

无需已有 Cookie。前端从响应中读取 `region`、`provider`、`captcha_app_id` 和 `site_key`。

### 发送注册验证码

```http
POST /console/api/v1/verification-codes
Content-Type: application/json
```

```json
{
  "email": "dev@example.com",
  "purpose": "create_developer",
  "captcha": {}
}
```

### 开发者申请配置

```http
GET /console/api/v1/developer-applications/config
```

无需已有 Cookie，用于取得申请页的国家、协议和表单配置。

### 提交开发者申请

```http
POST /console/api/v1/developer-applications
Content-Type: application/json
```

```json
{
  "captcha": {},
  "name": "张三",
  "email": "dev@example.com",
  "code": "123456",
  "country": "CN",
  "description": "开发者申请说明",
  "agreed": true
}
```

### 查看激活令牌信息

```http
POST /console/api/v1/developer-activation/info
Content-Type: application/json
```

```json
{
  "token": "activation-token"
}
```

这是使用 `POST` 的只读查询，不改变远端业务状态。CLI 的专用命令不要求 `--yes`。

### 发送激活手机验证码

```http
POST /console/api/v1/developer-activation/phone/verification-codes
Content-Type: application/json
```

```json
{
  "token": "activation-token",
  "phone": "13800000000",
  "captcha": {}
}
```

### 完成开发者激活

```http
POST /console/api/v1/developer-activation
Content-Type: application/json
```

```json
{
  "captcha": {},
  "token": "activation-token",
  "password": "new-password",
  "confirm_password": "new-password",
  "phone": "13800000000",
  "code": "123456"
}
```

手机号和手机验证码是否必填取决于激活令牌中的流程状态。

### 发送登录验证码

```http
POST /console/api/v1/auth/email/login/verification-codes
Content-Type: application/json
```

```json
{
  "email": "dev@example.com",
  "captcha": {},
  "purpose": "login"
}
```

`purpose` 可根据当前登录流程省略。

### 密码登录

```http
POST /console/api/v1/auth/email/login
Content-Type: application/json
```

```json
{
  "email": "dev@example.com",
  "password": "password",
  "captcha": {}
}
```

响应字段 `verification_required` 为真时，需要继续验证新设备登录验证码。

### 验证新设备登录

```http
POST /console/api/v1/auth/email/login/verify
Content-Type: application/json
```

```json
{
  "email": "dev@example.com",
  "code": "123456",
  "captcha": {}
}
```

### 退出登录

```http
POST /console/api/v1/auth/logout
Content-Type: application/json
```

请求体为空对象。CLI 会在成功后丢弃内存中的 Cookie，但不会自动删除磁盘上的 Cookie 文件。

### captcha 字段

CLI 的 `--captcha-json` 或 `--captcha-file` 直接传递前端人机验证结果。当前前端观察到以下结构：

腾讯验证码：

```json
{
  "type": "tc",
  "tcTicket": "ticket",
  "tcRandStr": "randstr"
}
```

Cloudflare Turnstile：

```json
{
  "type": "cf",
  "cfToken": "token"
}
```

不需要验证时传 `{}`。脚本不会求解验证码、绕过频率限制或伪造验证结果。

## 账号设置

### 当前账号

```http
GET /console/api/v1/me
```

返回当前登录账号、开发者状态等信息。也用于验证 Cookie 会话。

### 应急手机号

发送验证码：

```http
POST /console/api/v1/me/phone/verification-codes
Content-Type: application/json
```

```json
{
  "phone": "13800000000"
}
```

修改手机号：

```http
POST /console/api/v1/me/phone
Content-Type: application/json
```

```json
{
  "phone": "13800000000",
  "code": "123456"
}
```

### 登录邮箱

发送验证码：

```http
POST /console/api/v1/me/email/verification-codes
Content-Type: application/json
```

```json
{
  "email": "new@example.com"
}
```

修改邮箱：

```http
POST /console/api/v1/me/email
Content-Type: application/json
```

```json
{
  "email": "new@example.com",
  "code": "123456"
}
```

CLI 在修改成功后会再次读取 `/me`，返回最新账号信息。

### 登录密码

发送密码修改验证码：

```http
POST /console/api/v1/me/password/verification-codes
Content-Type: application/json
```

请求体为空对象。

修改密码：

```http
POST /console/api/v1/me/password
Content-Type: application/json
```

```json
{
  "code": "123456",
  "password": "new-password",
  "confirm_password": "new-password"
}
```

## 应用

### 分页列出应用

```http
GET /console/api/v1/applications?keyword=&status=&page=1&page_size=100
```

查询参数：

| 参数 | 说明 |
|---|---|
| `keyword` | 可选搜索词 |
| `status` | 可选应用状态；前端通常省略 `all` |
| `page` | 从 1 开始 |
| `page_size` | 前端固定使用 100 并持续翻页 |

响应 `{ list, total }`。包名对应列表项的 `package_name`，应用 ID 对应 `id`。

### 创建前检查

```http
GET /console/api/v1/applications/creation-check
```

检查通过不代表最终创建一定成功，服务端仍可能返回额度、并发或包名错误。

### 创建应用

```http
POST /console/api/v1/applications
Content-Type: application/json
```

```json
{
  "name": "Example App",
  "appName": "com.example.app"
}
```

注意包名字段是 camelCase 的 `appName`。当前前端规则为 5 到 30 个字符，可使用字母、数字、句点和连字符。

创建不是幂等操作。应先检查创建前条件并查找是否已有相同包名，失败后重新读取列表确认，不要盲目重复创建。

### 获取应用详情

```http
GET /console/api/v1/applications/{appId}
```

应用详情中的 `versions` 用于检查上传冲突和版本状态。

### 删除应用

```http
DELETE /console/api/v1/applications/{appId}
```

不可恢复，CLI 要求显式 `--yes`。删除前应核对应用 ID、包名和当前版本。

## FPK 分片上传

### 前置条件

FPK 必须使用当前开发者证书签名，包名和版本信息必须与应用管理记录一致。构建、签名和安装规范以官方 `fnpack` 文档为准。

### 计算 fingerprint

固定指纹块大小为 512 KiB：

```text
BLOCK = 512 * 1024
state = 32 bytes of 0x00

for each 512 KiB block:
    chunk_hash = SHA256(block)
    state = SHA256(state || chunk_hash)

fingerprint = hex(state)
```

即使服务端下发的上传分片大于 512 KiB，fingerprint 仍按上述 512 KiB 子块链式计算。

### 列出应用的上传任务

```http
GET /console/api/v1/applications/uploads?application_id={appId}
```

### 创建上传任务

```http
POST /console/api/v1/applications/uploads
Content-Type: application/json
```

```json
{
  "filename": "example-app.fpk",
  "size": 123456789,
  "fingerprint": "64-character-lowercase-hex",
  "batch_id": "batch_xxx",
  "application_id": "app_xxx"
}
```

当前前端生成 `batch_<random>` 形式的批次 ID。响应中的重要字段：

| 字段 | 说明 |
|---|---|
| `upload_id` | 上传任务 ID |
| `chunk_size` | 服务端要求的分片字节数 |
| `total_chunks` | 总分片数 |
| `uploaded` | 已存在的分片索引 |
| `state` | `running`、`succeeded` 或其他终态 |
| `stage` | `upload_waiting`、`chunk_queued`、`chunk_receive` 等 |
| `queue_position` | 排队位置 |
| `developer_chunk_concurrency` | 推荐并发数 |
| `chunks_per_package` | 并发回退值 |
| `error_code` | 失败业务码 |
| `error_reason` | 失败原因 |

### 查询上传任务

```http
GET /console/api/v1/applications/uploads/{uploadId}
```

- `state === "succeeded"`：完成。
- `stage === "chunk_receive"`：开始上传缺少的分片。
- `upload_waiting` 或 `chunk_queued`：等待后继续轮询。
- `state` 不是 `running` 或 `succeeded`：停止并报告原始状态、错误码和原因。

### 校验分片配置

客户端必须验证：

```text
chunk_size >= 512 KiB
chunk_size <= 32 MiB
chunk_size % 512 KiB == 0
total_chunks == ceil(file_size / chunk_size)
```

`uploaded` 中已有的索引必须从待上传列表排除。

### 上传单个分片

```http
PUT /console/api/v1/applications/uploads/{uploadId}/chunks/{index}
Content-Type: application/octet-stream
X-Chunk-SHA256: <SHA-256 of this actual chunk>
```

`index` 从 0 开始，请求体为原始分片字节。

重试规则：

- HTTP `429` 或业务码 `15004`：等待后重试同一分片。
- HTTP `5xx` 或临时网络错误：最多额外重试 2 次。
- 其他 HTTP `4xx`：停止，避免无效重试。
- 单分片请求超时：120 秒。

并发数优先使用 `developer_chunk_concurrency`，其次 `chunks_per_package`，最后默认 2；限制在 1 到 64。

### 完成上传

```http
POST /console/api/v1/applications/uploads/{uploadId}/complete
Content-Type: application/json
```

```json
{}
```

随后继续轮询上传任务。成功时读取 `application_id` 和 `version_uid`，再读取版本详情：

```http
GET /console/api/v1/applications/{application_id}/versions/{version_uid}
```

### 取消上传

```http
DELETE /console/api/v1/applications/uploads/{uploadId}
```

### 传统 FPK 上传

```http
POST /console/api/v1/applications/versions/upload?batch_id={batchId}
Content-Type: multipart/form-data
```

multipart 字段：

| 字段 | 内容 |
|---|---|
| `package` | FPK 文件内容 |

`batch_id` 可以省略。当前 UI 在新上传流程不可用或兼容旧流程时可能使用该接口。

## 版本

### 获取版本详情

```http
GET /console/api/v1/applications/{appId}/versions/{versionId}
```

常用字段：

| 字段 | 说明 |
|---|---|
| `id` | 版本 ID |
| `application_id` | 应用 ID |
| `version` | 版本号 |
| `platform` | `x86`、`arm`、`all` 或页面识别的 `riscv-v` |
| `status` | 当前版本状态 |
| `package_file` | FPK 文件名 |
| `package_size` | 包大小展示值 |
| `is_beta` | 是否 Beta 版本 |
| `show_maintainer` | 是否显示维护者 |
| `poster_urls` | 按语言和尺寸组织的截图 URL |
| `poster_changes` | 是否存在待保存截图变更 |
| `review_note` | 审核说明 |

### 创建版本元数据

```http
POST /console/api/v1/applications/{appId}/versions
Content-Type: application/json
```

```json
{
  "display_name": "Example App",
  "platform": "x86",
  "version": "1.0.0",
  "package_file": "example-1.0.0.fpk",
  "package_size": 123456789,
  "min_os": "1.0.0",
  "description": "应用简介",
  "highlights": ["亮点一", "亮点二"],
  "change_log": ["更新内容一", "更新内容二"]
}
```

该接口在当前前端代码中称为 `submitVersion`，用于提交版本元数据。常规新流程优先使用分片上传，由服务端解析 FPK 并生成版本。

### 提交审核

```http
POST /console/api/v1/applications/{appId}/versions/{versionId}/submit
Content-Type: application/json
```

```json
{
  "review_note": "本次提交内容说明",
  "version_ids": ["version_x86", "version_arm"]
}
```

- `review_note` 必填，最多 500 个字符。
- `version_ids` 应包含同一上传批次中需要一起提交的草稿或拒绝版本。
- 提交前应确认每个版本的状态是 `draft` 或 `rejected`。
- `13100` 表示新版本包已变化，应刷新版本信息后重新提交，不要盲目重试。

### 更新版本设置

```http
PUT /console/api/v1/applications/{appId}/versions/{versionId}/settings
Content-Type: application/json
```

```json
{
  "is_beta": false,
  "show_maintainer": true,
  "poster_urls": {
    "zh-CN": {
      "large": ["https://example.com/large.png"],
      "small": ["https://example.com/small.png"]
    }
  },
  "poster_changes": true,
  "review_note": "审核说明"
}
```

CLI 在只修改部分布尔字段时会先读取现有版本并合并其余设置，避免忘记传入字段导致意外清空。

### 上传商店截图

```http
POST /console/api/v1/applications/{appId}/versions/{versionId}/posters/upload?language={language}&size={size}
Content-Type: multipart/form-data
```

multipart 字段：

| 字段 | 内容 |
|---|---|
| `poster` | JPEG 或 PNG 图片 |

当前 CLI 接受 `size=large|small|medium`。上传响应中的 URL 需要合并进完整的 `poster_urls`。

### 保存完整截图映射

```http
PUT /console/api/v1/applications/{appId}/versions/{versionId}/posters
Content-Type: application/json
```

```json
{
  "poster_urls": {
    "zh-CN": {
      "large": ["https://example.com/large.png"],
      "small": ["https://example.com/small.png"]
    }
  }
}
```

### 撤销截图变更

```http
POST /console/api/v1/applications/{appId}/versions/{versionId}/posters/revert
Content-Type: application/json
```

### 发布

```http
POST /console/api/v1/applications/{appId}/versions/{versionId}/publish
Content-Type: application/json
```

只允许发布状态为 `approved` 的版本。审核通过不等于已经上线，发布是独立操作。CLI 会在发布前重新读取版本并要求 `status === "approved"`。

### 下架

```http
POST /console/api/v1/applications/{appId}/versions/{versionId}/unpublish
Content-Type: application/json
```

### 撤回审核

```http
POST /console/api/v1/applications/{appId}/versions/{versionId}/withdraw
Content-Type: application/json
```

用于撤回已提交但尚不允许发布的版本。服务端仍会校验当前状态。

### 删除版本

```http
DELETE /console/api/v1/applications/{appId}/versions/{versionId}
```

不可恢复，CLI 要求显式 `--yes`。

## 已发布历史

### 列出版本历史

```http
GET /console/api/v1/applications/{appId}/history
```

响应中的 `list` 是已发布和已下线历史记录。

### 发送批量下线验证码

```http
POST /console/api/v1/applications/{appId}/history/verification-codes
Content-Type: application/json
```

```json
{
  "version_ids": ["version_x86", "version_arm"]
}
```

### 批量下线

```http
POST /console/api/v1/applications/{appId}/history/offline
Content-Type: application/json
```

```json
{
  "version_ids": ["version_x86", "version_arm"],
  "code": "123456"
}
```

CLI 会去重版本 ID，并始终把完整列表发送给服务端。

## 商店评价

### 列出评价

```http
GET /console/api/v1/reviews/list?app_name={packageName}&page=1&page_size=20&reply_filter=0
```

`reply_filter`：

| 值 | 含义 |
|---|---|
| `0` | 全部 |
| `1` | 待回复 |
| `2` | 已回复 |

### 回复评价

```http
POST /console/api/v1/reviews/reply
Content-Type: application/json
```

```json
{
  "app_name": "com.example.app",
  "review_id": "review_xxx",
  "content": "感谢反馈"
}
```

CLI 会拒绝空回复和超过 500 个字符的回复。

### 保存评价反馈

```http
POST /console/api/v1/reviews/feedback
Content-Type: application/json
```

```json
{
  "app_name": "com.example.app",
  "review_id": "review_xxx",
  "type": 1
}
```

`type` 是 JSON 标量，取值语义由当前前端反馈选项决定。

## 审核队列

### 列出待审核版本

```http
GET /console/api/v1/apps/review-queue
```

### 提交审核决定

```http
POST /console/api/v1/apps/{appId}/versions/{versionId}/review
Content-Type: application/json
```

```json
{
  "decision": "approve",
  "review_note": "审核说明"
}
```

`decision` 只能是 `approve` 或 `reject`。审核权限由当前账号在服务端的角色决定。

## 开发者证书

### 获取证书状态

```http
GET /console/api/v1/me/certificate
```

### 获取证书事件

```http
GET /console/api/v1/me/certificate/events
```

普通响应数据中的 `list` 是事件列表。CLI 默认直接返回该列表。

### 签发或续期证书

```http
POST /console/api/v1/me/certificate
Content-Type: multipart/form-data
```

multipart 字段：

| 字段 | 内容 |
|---|---|
| `csr` | PEM 或 DER 的 CSR 内容，文件扩展名应为 `.csr` |

CLI 只接收 CSR，不接受证书私钥。

### 撤销证书

```http
POST /console/api/v1/me/certificate/revoke
Content-Type: application/json
```

### 下载证书

```http
GET /console/api/v1/me/certificate/download
Accept: application/octet-stream
```

成功响应是二进制证书内容。CLI 使用 `--output` 写入文件，不把二进制打印到终端。若响应是 JSON，则按业务错误解析。

## Beta 测试设备

### 获取 Beta 组

```http
GET /console/api/v1/me/beta-group
```

### 添加设备

```http
POST /console/api/v1/me/beta-group/devices
Content-Type: application/json
```

```json
{
  "device_sn": "DEVICE-SN",
  "remark": "测试机"
}
```

### 修改设备备注

```http
PUT /console/api/v1/me/beta-group/devices/{deviceId}
Content-Type: application/json
```

```json
{
  "remark": "新备注"
}
```

### 删除设备

```http
DELETE /console/api/v1/me/beta-group/devices/{deviceId}
```

### 绑定 Beta App

```http
POST /console/api/v1/me/beta-group/apps
Content-Type: application/json
```

```json
{
  "app_name": "com.example.app"
}
```

### 解绑 Beta App

```http
DELETE /console/api/v1/me/beta-group/apps/{urlEncodedAppName}
```

包名必须进行 URL 段编码。

## 原始接口透传

CLI 的 `api` 命令用于前端新增接口尚未加入专用命令时的兜底：

```bash
python3 scripts/fnos_dev_center.py api \
  --method GET --path /me

python3 scripts/fnos_dev_center.py api \
  --method POST --path /future/ui/action \
  --json-file ./payload.json --yes
```

约束：

- `--path` 必须是相对于 `/console/api/v1` 的绝对路径。
- GET 不要求 `--yes`。
- POST、PUT、PATCH 和 DELETE 一律要求 `--yes`，即使个别旧接口的 `POST` 实际用于查询。
- 二进制响应使用 `--output`。
- 无初始 Cookie 的认证引导请求可使用 `--allow-empty-cookie`。

## 版本和上传状态

| 状态 | 含义 |
|---|---|
| `draft` | 草稿，可编辑或提交 |
| `submitted` | 已提交，等待审核 |
| `reviewing` | 审核中 |
| `processing` | 包或审核数据处理中 |
| `package_failed` | 包处理失败 |
| `approved` | 审核通过但未发布 |
| `online` | 已发布 |
| `offline` | 已下线 |
| `rejected` | 审核拒绝，可修改后重新提交 |

上传前默认检查应用是否存在 `submitted`、`reviewing`、`processing` 或 `approved` 版本。确认可以并行上传后才使用 `--ignore-open-versions`。

## 相关错误码

| 代码 | 含义 |
|---|---|
| `10000` | 服务繁忙 |
| `10001` | 请求参数无效 |
| `10002` | 登录会话失效 |
| `10003` | 请求过于频繁 |
| `11010` | 应用状态已变化，需刷新 |
| `13001` | 应用不属于当前开发者 |
| `13002` | 应用不存在 |
| `13003` | 包名已被使用 |
| `13004` | 版本不存在 |
| `13005` | 当前版本状态不允许该操作 |
| `13006` | 安装包不完整 |
| `13007` | 包存储服务不可用 |
| `13009` | 部分版本状态已变化 |
| `13017` | 包名已被使用 |
| `13018` | 包格式或签名无效 |
| `13019` | 包签名无法验证 |
| `13020` | 平台和版本号组合已存在 |
| `13021` | 后端已存在相同平台和版本号 |
| `13022` | 后端版本检查服务不可用 |
| `13100` | 新版本包已变化，需刷新并重新提交 |
| `15001` | 应用数量达到额度上限 |
| `15002` | 同时创建应用请求过多 |
| `15003` | 应用版本数量达到额度上限 |
| `15004` | 上传资源繁忙 |
| `15005` | 包上传过于频繁 |
| `15006` | 包超过上传大小限制 |
| `15010` | 额度检查服务不可用 |
| `15011` | 包超过处理限制 |
| `15012` | 包上传处理超时 |
| `15013` | 临时上传存储已满 |
| `15014` | 全局未完成上传任务达到上限 |
| `15015` | 上传队列超时 |
| `15016` | 当前账号未完成上传任务达到上限 |
| `15017` | 未发布应用达到上限 |

HTTP 413 在当前前端也映射为 `15006`。

## 安全约束

- 不读取、记录、提交或转发他人的 Cookie、密码、验证码、CSR 文件内容或证书私钥。
- 不绕过人机验证、频率限制和账号安全验证。
- 所有会改变远端状态的专用命令必须显式传 `--yes`。
- 创建、删除、提交、审核、发布、下线、撤销证书和账号安全操作不做盲目自动重试。
- 创建、上传、提交和发布前核对会话、应用归属、包名、平台、版本号和状态。
- 不把内部控制台接口描述为官方稳定 API。
