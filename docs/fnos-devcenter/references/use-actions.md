# 使用动作与评估

本文把用户目标映射为完整 CLI 动作。单个命令见主文档，接口字段见 [developer-center-api.md](developer-center-api.md)。

## 评估口径

每个动作按以下顺序判断是否完成：

1. 前置条件是否满足，尤其是 Cookie、应用归属、FPK 签名和当前版本状态。
2. 是否执行了正确的命令组，而不是只运行相似命令。
3. 服务端是否返回 `code === 0`。
4. 结果是否保留关键 ID 和服务端原始状态。
5. 写操作是否实际生效，例如上传完成、版本在线、证书状态变化或设备列表变化。
6. 是否没有泄漏 Cookie、密码、验证码、CSR 或私钥。

失败时报告实际停在哪一步。不要根据命令退出码推断审核、发布或账号状态。

## UA01 首次登录并保存会话

适用请求：

- “登录开发者中心并保存 Cookie。”
- “换一台机器后建立 CLI 会话。”

前置条件：

- 用户能提供账号密码、邮件验证码和人机验证结果。
- 人机验证结果保存为 JSON 文件，避免写进命令日志。

动作：

1. 运行 `auth config` 读取验证方式。
2. 运行 `auth login`，使用 `--save-cookie-file` 保存新会话。
3. 如果响应要求新设备验证，运行 `auth verify`。
4. 运行 `whoami` 确认会话可用。

成功条件：

- Cookie 文件权限为 `0600`。
- `whoami` 返回当前账号。
- 终端输出和日志中没有 Cookie。

## UA02 创建应用并发布首个 FPK

适用请求：

- “创建 `com.example.app` 并上传发布第一个版本。”
- “从零发布一个 FPK，不要打开网页。”

前置条件：

- 包名符合 5 到 30 个字符规则。
- FPK 已签名且包名匹配。
- 发布还需要审核通过。

动作：

1. 运行 `apps creation-check`。
2. 用 `find-app` 或 `apps list --keyword` 确认包名尚未使用。
3. 运行 `apps create --yes`，保存 `application_id`。
4. 运行 `upload --yes`，保存 `upload_id` 和 `version_id`。
5. 运行 `versions get` 核对包名、平台、版本号和状态。
6. 状态可提交时运行 `versions submit --yes`。
7. 审核通过后运行 `versions publish --yes`。
8. 再次运行 `versions get` 确认最终状态为 `online`。

成功条件：

- 应用存在且归属当前开发者。
- 上传任务成功并生成版本。
- 提交和发布分别有服务端成功响应。
- 最终版本状态经只读查询确认。

## UA03 更新已有应用的 FPK

适用请求：

- “给现有应用上传新版本。”
- “更新 FPK，不要重复创建应用。”

前置条件：

- 已知道包名或 `application_id`。
- 新 FPK 的平台和版本号不应与现有版本冲突。

动作：

1. 用 `find-app --app-name` 解析应用。
2. 运行 `apps get` 读取版本列表和阻塞状态。
3. 检查目标平台、版本号和 FPK 包装信息。
4. 运行 `upload --app-id ... --fpk ... --yes`。
5. 运行 `versions get` 核对服务端解析结果。

成功条件：

- 没有错误地新建第二个应用。
- 新版本 ID 与现有版本不同。
- 上传后的包信息与本地 FPK 一致。

如果存在 `submitted`、`reviewing`、`processing` 或 `approved` 版本，默认停止。只有用户明确要求并发上传且已核对冲突后才使用 `--ignore-open-versions`。

## UA04 续传中断的 FPK

适用请求：

- “这次上传断了，从已有 `upload_id` 继续。”

前置条件：

- 同一个 FPK 文件没有变化。
- 已知 `upload_id`。

动作：

1. 运行 `uploads status --upload-id`。
2. 运行 `resume-upload --upload-id ... --fpk ... --yes`。
3. 成功后运行 `versions get`。

成功条件：

- 只上传服务端缺少的分片。
- 文件 size、fingerprint 和分片配置通过校验。
- 最终任务状态为 `succeeded`。

FPK 内容发生变化时不要续传旧任务，应创建新上传。

## UA05 维护版本商店信息

适用请求：

- “设置 Beta、维护者和截图。”
- “上传商店截图但不要提交审核。”

前置条件：

- 已知应用、版本、语言和截图尺寸。
- 目标版本允许编辑。

动作：

1. 运行 `versions get` 读取当前设置和 `poster_urls`。
2. 用 `versions update-settings` 修改开关和审核说明。
3. 用 `versions upload-poster` 上传 JPEG 或 PNG。
4. 用 `versions save-posters` 保存完整 URL 映射。
5. 再次运行 `versions get` 确认设置。

成功条件：

- 未修改的布尔字段保持原值。
- `poster_urls` 是完整映射，不是只包含新上传项。
- `poster_changes` 与服务端最终状态一致。

## UA06 提交、发布、下架、撤回或删除版本

适用请求：

- “把这个版本提交审核。”
- “审核通过后发布。”
- “先下架旧版本。”
- “撤回提交。”

动作：

- 提交：`versions submit --app-id ... --version-id ... --review-note ... --yes`
- 发布：`versions publish --yes`，执行前确认 `status === "approved"`
- 下架：`versions unpublish --yes`
- 撤回：`versions withdraw --yes`
- 删除：`versions delete --yes`

成功条件：

- 每个动作后重新读取版本，确认服务端状态变化。
- 删除前确认目标版本没有仍在使用的线上依赖。
- 发布请求成功不等于商店已经可下载，最终以版本状态和只读查询为准。

## UA07 批量下线已发布历史

适用请求：

- “把多个旧版本一起下线。”

动作：

1. 运行 `history list` 确认目标版本。
2. 运行 `history send-offline-code --version-id ... --yes`。
3. 用户提供验证码后运行 `history offline --code ... --yes`。
4. 再次运行 `history list`。

成功条件：

- 版本 ID 去重后全部发送。
- 下线结果逐项确认。
- 不把验证码写入文件或日志。

## UA08 处理商店评价

适用请求：

- “查看所有待回复评价。”
- “回复指定评价，并保存反馈类型。”

动作：

1. 运行 `reviews list --reply-filter 1`。
2. 回复前核对评价 ID、应用包名和内容长度。
3. 运行 `reviews reply --yes`。
4. 必要时运行 `reviews feedback --yes`。

成功条件：

- 回复内容非空且不超过 500 字符。
- 回复和反馈都使用同一个应用包名与评价 ID。

## UA09 审核队列处理

适用请求：

- “查看待审核版本。”
- “批准或拒绝某个版本。”

动作：

1. 运行 `review-queue list`。
2. 核对当前账号权限和应用、版本 ID。
3. 运行 `review-queue review --decision approve|reject --yes`。

成功条件：

- 审核决定和说明完整发送。
- 不以审核操作代替发布操作。

## UA10 管理开发者证书

适用请求：

- “查看证书状态。”
- “用 CSR 续期证书。”
- “下载当前证书。”
- “撤销证书。”

动作：

1. 运行 `certificate get` 和 `certificate events`。
2. 续期时运行 `certificate issue --csr ... --yes`。
3. 下载时运行 `certificate download --output ...`。
4. 撤销前再次确认当前证书状态，再运行 `certificate revoke --yes`。

成功条件：

- CLI 只读取 CSR，不读取或输出证书私钥。
- 下载文件可被证书工具解析。
- 撤销前已明确告知影响。

## UA11 管理 Beta 测试设备

适用请求：

- “添加测试设备并绑定 Beta App。”
- “修改备注或移除设备。”

动作：

1. 运行 `beta get`。
2. 添加设备：`beta add-device --device-sn ... --yes`。
3. 修改备注：`beta update-device --yes`。
4. 绑定 App：`beta bind-app --app-name ... --yes`。
5. 解绑或删除：`beta unbind-app --yes` 或 `beta delete-device --yes`。
6. 再次运行 `beta get`。

成功条件：

- 设备 SN 和 App 包名准确。
- 删除设备和解绑 App 是独立操作。

## UA12 修改账号安全信息

适用请求：

- “修改登录邮箱。”
- “更换应急手机号。”
- “修改密码。”

动作：

1. 运行 `account get`。
2. 先发送对应验证码。
3. 用户提供验证码后执行 `change-email`、`change-phone` 或 `change-password --yes`。
4. 邮箱修改后读取 CLI 返回的最新账号；其他变更重新运行 `account get`。

成功条件：

- 密码和确认密码一致。
- 不自动重试安全操作。
- 验证码、密码和新邮箱不出现在日志中。

## UA13 原始接口兜底

适用请求：

- “控制台新增了一个操作，但 CLI 还没有专用命令。”

动作：

1. 用前端或只读响应确认请求方法、路径和字段。
2. GET 使用 `api --method GET`。
3. 写请求使用 `api --method ... --json-file ... --yes`。
4. 二进制响应用 `--output`。

成功条件：

- 路径仍属于 `/console/api/v1`。
- 不跨域发送 Cookie。
- 写请求有明确的目标和确认。

## UA14 注册、激活和退出

适用请求：

- “申请开发者账号并完成激活。”
- “退出当前 CLI 会话。”

动作：

1. 运行 `developer config`。
2. 运行 `auth send-register-code`。
3. 用 `developer apply --yes` 提交申请。
4. 用 `developer activation-info` 只读检查激活令牌。
5. 需要手机号时运行 `developer activation-phone-code --yes`。
6. 运行 `developer activate --yes`。
7. 登录验证码流程使用 `auth send-login-code`。
8. 结束会话时运行 `auth logout --yes`。

成功条件：

- 人机验证结果由用户提供，不由脚本求解。
- `activation-info` 是只读 POST，不要求 `--yes`。
- 退出只清除客户端会话，不把磁盘 Cookie 误报为已删除。

## UA15 底层上传排障

适用请求：

- “查询上传任务卡在哪个阶段。”
- “只重传服务端缺少的指定分片。”

动作：

1. 用 `uploads list` 查找任务。
2. 用 `uploads status` 读取服务端分片配置。
3. 必要时用 `uploads start` 新建任务。
4. 用 `uploads chunk --index ... --yes` 上传指定分片。
5. 用 `uploads complete --yes` 请求完成。
6. 用 `uploads cancel --yes` 放弃任务。

成功条件：

- `chunk_size`、`total_chunks`、文件大小、index 和分片 SHA-256 全部匹配。
- 服务端缺少的分片索引不会被重复上传。
- 完成和取消是两个不同终态，不根据本地命令成功直接宣布版本可用。

常规发布仍优先使用 `upload` 或 `resume-upload`，底层命令只用于排障或自定义调度。

## UA16 删除应用和兼容旧版本流程

适用请求：

- “删除测试应用。”
- “通过旧版版本元数据或 multipart 接口上传。”

动作：

- 删除应用：先用 `apps get` 核对，再运行 `apps delete --yes`。
- 创建版本元数据：运行 `versions create --yes`。
- 传统上传：运行 `versions legacy-upload --yes`。
- 旧版顶层别名：`create-app`、`submit` 和 `publish` 仍保留兼容。

成功条件：

- 删除应用前确认目标没有仍需保留的版本。
- 兼容接口返回的数据仍需通过 `versions get` 复核。
- 新发布优先使用分片 `upload` 和分组命令。

## 完整操作清单

以下是当前 CLI 的 69 个操作。每个 UI 目标必须落到对应动作；“写”为“是”时必须显式传 `--yes`。

### 会话与应用

| ID | 操作 | 命令 | 写 | 前置条件与完成判据 |
|---|---|---|---|---|
| `SESSION-01` | 验证当前会话 | `whoami` | 否 | Cookie 可用，返回当前账号；`10002` 时停止 |
| `APPS-01` | 列出应用 | `apps list` | 否 | 返回应用列表、包名和状态 |
| `APPS-02` | 创建前检查 | `apps creation-check` | 否 | 服务端允许创建；不替代创建结果 |
| `APPS-03` | 获取应用详情 | `apps get` | 否 | 核对应用归属、包名和版本列表 |
| `APPS-04` | 创建应用 | `apps create` | 是 | 包名未占用；返回 `application_id` |
| `APPS-05` | 删除应用 | `apps delete` | 是 | 已确认没有需保留版本；删除后重新查询确认 |

### 分片上传

| ID | 操作 | 命令 | 写 | 前置条件与完成判据 |
|---|---|---|---|---|
| `UPLOAD-01` | 列出上传任务 | `uploads list` | 否 | 已知 `application_id`，返回任务和状态 |
| `UPLOAD-02` | 创建上传任务 | `uploads start` | 是 | FPK 存在；返回 `upload_id` 和分片配置 |
| `UPLOAD-03` | 查询上传任务 | `uploads status` | 否 | 读取 `state`、`stage`、`uploaded` 和错误字段 |
| `UPLOAD-04` | 上传单个分片 | `uploads chunk` | 是 | index 合法，文件未变化，SHA-256 匹配 |
| `UPLOAD-05` | 完成上传任务 | `uploads complete` | 是 | 所有分片已上传；继续轮询到成功终态 |
| `UPLOAD-06` | 取消上传任务 | `uploads cancel` | 是 | 确认放弃任务；服务端进入取消或终止状态 |

### 版本

| ID | 操作 | 命令 | 写 | 前置条件与完成判据 |
|---|---|---|---|---|
| `VERSION-01` | 获取版本详情 | `versions get` | 否 | 返回平台、版本号、包信息和当前状态 |
| `VERSION-02` | 创建版本元数据 | `versions create` | 是 | 元数据完整；返回版本对象 |
| `VERSION-03` | 提交版本审核 | `versions submit` | 是 | 版本为 `draft` 或 `rejected`；返回新状态 |
| `VERSION-04` | 发布版本 | `versions publish` | 是 | 重新读取并确认 `approved`；最终查询为 `online` |
| `VERSION-05` | 更新版本设置 | `versions update-settings` | 是 | 先读现有值；保留未修改的布尔字段和海报 |
| `VERSION-06` | 上传商店截图 | `versions upload-poster` | 是 | JPEG/PNG、语言和尺寸正确；返回海报 URL |
| `VERSION-07` | 保存截图映射 | `versions save-posters` | 是 | 发送完整 `poster_urls`，不是单个覆盖项 |
| `VERSION-08` | 撤销截图变更 | `versions revert-posters` | 是 | 重新读取版本，确认海报恢复 |
| `VERSION-09` | 撤回审核 | `versions withdraw` | 是 | 版本允许撤回；重新读取新状态 |
| `VERSION-10` | 下架版本 | `versions unpublish` | 是 | 版本当前在线；重新读取为 `offline` |
| `VERSION-11` | 删除版本 | `versions delete` | 是 | 目标版本可删除且无保留要求；删除后查询不存在 |
| `VERSION-12` | 传统 multipart 上传 | `versions legacy-upload` | 是 | FPK 正确；兼容接口返回后读取版本复核 |

### 历史、评价与审核队列

| ID | 操作 | 命令 | 写 | 前置条件与完成判据 |
|---|---|---|---|---|
| `HISTORY-01` | 列出已发布历史 | `history list` | 否 | 返回历史版本列表和状态 |
| `HISTORY-02` | 发送批量下线验证码 | `history send-offline-code` | 是 | 至少一个版本 ID，重复 ID 已去重 |
| `HISTORY-03` | 批量下线 | `history offline` | 是 | 验证码有效；重新读取历史确认下线 |
| `REVIEWS-01` | 列出商店评价 | `reviews list` | 否 | 使用正确包名和 `reply_filter` |
| `REVIEWS-02` | 回复评价 | `reviews reply` | 是 | 评价 ID 存在，内容非空且不超过 500 字符 |
| `REVIEWS-03` | 保存评价反馈 | `reviews feedback` | 是 | 应用、评价 ID 和反馈类型一致 |
| `QUEUE-01` | 列出审核队列 | `review-queue list` | 否 | 返回待审核应用与版本 |
| `QUEUE-02` | 提交审核决定 | `review-queue review` | 是 | 权限有效；`decision` 为 `approve` 或 `reject` |

### 证书与 Beta

| ID | 操作 | 命令 | 写 | 前置条件与完成判据 |
|---|---|---|---|---|
| `CERT-01` | 获取证书状态 | `certificate get` | 否 | 返回当前证书和可签发状态 |
| `CERT-02` | 列取证书记录 | `certificate events` | 否 | 返回证书事件列表 |
| `CERT-03` | 签发或续期证书 | `certificate issue` | 是 | CSR 文件有效；不读取证书私钥 |
| `CERT-04` | 撤销证书 | `certificate revoke` | 是 | 已确认撤销影响；重新读取证书状态 |
| `CERT-05` | 下载证书 | `certificate download` | 否 | 输出路径可写；文件可被证书工具解析 |
| `BETA-01` | 获取 Beta 组 | `beta get` | 否 | 返回设备、App 和绑定状态 |
| `BETA-02` | 添加测试设备 | `beta add-device` | 是 | 设备 SN 有效；重新读取设备列表 |
| `BETA-03` | 修改设备备注 | `beta update-device` | 是 | 设备 ID 存在；重新读取备注 |
| `BETA-04` | 删除测试设备 | `beta delete-device` | 是 | 已确认设备可删除；重新读取列表 |
| `BETA-05` | 绑定 Beta App | `beta bind-app` | 是 | 包名有效且属于当前开发者 |
| `BETA-06` | 解绑 Beta App | `beta unbind-app` | 是 | 已确认绑定关系；重新读取列表 |

### 账号、认证与开发者申请

| ID | 操作 | 命令 | 写 | 前置条件与完成判据 |
|---|---|---|---|---|
| `ACCOUNT-01` | 获取当前账号 | `account get` | 否 | 返回当前账号和开发者状态 |
| `ACCOUNT-02` | 发送应急手机验证码 | `account send-phone-code` | 是 | 手机号格式有效；用户可收到验证码 |
| `ACCOUNT-03` | 修改应急手机 | `account change-phone` | 是 | 手机号和验证码有效；重新读取账号 |
| `ACCOUNT-04` | 发送新邮箱验证码 | `account send-email-code` | 是 | 新邮箱有效且可收信 |
| `ACCOUNT-05` | 修改登录邮箱 | `account change-email` | 是 | 邮箱和验证码有效；返回最新账号 |
| `ACCOUNT-06` | 发送密码修改验证码 | `account send-password-code` | 是 | 当前会话有效；用户可收到验证码 |
| `ACCOUNT-07` | 修改登录密码 | `account change-password` | 是 | 验证码有效，两次密码一致；不自动重试 |
| `AUTH-01` | 获取人机验证配置 | `auth config` | 否 | 返回 `provider`、`appId` 或 `siteKey` |
| `AUTH-02` | 发送注册验证码 | `auth send-register-code` | 是 | 邮箱有效；人机验证结果由用户提供 |
| `AUTH-03` | 发送登录验证码 | `auth send-login-code` | 是 | 邮箱有效；按服务端要求提供 `purpose` |
| `AUTH-04` | 密码登录 | `auth login` | 是 | 密码和人机验证结果有效；可保存新 Cookie |
| `AUTH-05` | 验证新设备登录 | `auth verify` | 是 | 登录响应要求验证，邮件验证码有效 |
| `AUTH-06` | 退出登录 | `auth logout` | 是 | 服务端成功退出；只清除内存 Cookie |
| `DEVELOPER-01` | 获取开发者申请配置 | `developer config` | 否 | 返回申请表单和协议配置 |
| `DEVELOPER-02` | 提交开发者申请 | `developer apply` | 是 | 验证码、邮箱和协议同意均有效 |
| `DEVELOPER-03` | 读取激活令牌信息 | `developer activation-info` | 否 | 只读 POST，不要求 `--yes` |
| `DEVELOPER-04` | 发送激活手机验证码 | `developer activation-phone-code` | 是 | 激活令牌、手机号和人机验证有效 |
| `DEVELOPER-05` | 完成开发者激活 | `developer activate` | 是 | 令牌、验证码、密码和确认密码正确 |

### 兜底与兼容命令

| ID | 操作 | 命令 | 写 | 前置条件与完成判据 |
|---|---|---|---|---|
| `API-01` | 调用未来接口 | `api` | 条件 | GET 可读；其他方法必须 `--yes`，二进制写 `--output` |
| `COMPAT-01` | 应用列表旧别名 | `list-apps` | 否 | 行为等同 `apps list` |
| `COMPAT-02` | 按包名查找应用 | `find-app` | 否 | 精确返回唯一应用；无匹配时停止 |
| `COMPAT-03` | 创建应用旧别名 | `create-app` | 是 | 行为等同 `apps create` |
| `COMPAT-04` | 上传旧别名 | `upload` | 是 | 自动完成分片上传并返回版本 |
| `COMPAT-05` | 续传旧别名 | `resume-upload` | 是 | 同一个 FPK 和已有 `upload_id` |
| `COMPAT-06` | 提交旧别名 | `submit` | 是 | 行为等同 `versions submit` |
| `COMPAT-07` | 发布旧别名 | `publish` | 是 | 发布前必须重新确认 `approved` |

## 自动评估

运行实现级回归：

```bash
python3 scripts/test_fnos_dev_center.py
```

运行动作覆盖和写保护评估：

```bash
python3 scripts/evaluate_use_actions.py
```

`evaluate_use_actions.py` 检查：

- `UA01` 到 `UA16` 目标动作可用。
- 69 个操作 ID 全部出现在本文。
- 69 个 CLI 命令全部映射到操作。
- 48 个写操作全部要求 `--yes`。
- `developer activation-info` 这一只读 POST 例外没有被误加 `--yes`。

这些检查不会访问真实开发者中心，也不会执行真实写操作。真实账号的写动作需要授权 Cookie、验证码和用户明确确认。
