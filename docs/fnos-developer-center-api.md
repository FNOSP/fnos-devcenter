# 飞牛开发者中心无界面自动化

目标：不进入 `https://developer.fnnas.com/console/apps` 图形界面，通过命令行完成当前控制台支持的业务操作。

覆盖范围：

- 登录、注册、开发者申请与激活
- 应用创建、查询和删除
- FPK 分片上传、续传、完成和取消
- 版本设置、截图、提交、发布、下架、撤回和删除
- 已发布历史与批量下线
- 商店评价、审核队列
- 开发者证书
- Beta 测试设备
- 账号邮箱、手机号、密码和退出登录

接口来自开发者中心内部控制台，不是官方承诺稳定的 Open API，可能随控制台更新而变化。

## 文件

- 使用说明：本文件
- Agent skill：`docs/fnos-developer-center-api/SKILL.md`
- CLI：`docs/fnos-developer-center-api/scripts/fnos_dev_center.py`
- 测试：`docs/fnos-developer-center-api/scripts/test_fnos_dev_center.py`
- 完整使用动作与评估：`docs/fnos-developer-center-api/references/use-actions.md`
- 协议参考：`docs/fnos-developer-center-api/references/api.md`
- 安装后的 skill：`<host-skills-directory>/fnos-developer-center-api/`

原始 REA 取证包约 133 MiB，包含完整脚本源码和运行时数据，可能带有会话相关信息，不保留在仓库中。抓取、格式化和临时审计缓存也会在完成后删除。

## 前置条件

- Python 3.9 或更高版本，脚本只使用标准库。
- 普通控制台命令需要有效开发者中心 Cookie。
- FPK 已使用当前开发者证书签名，包名与应用记录一致。
- 首次注册、登录和激活需要操作者提供邮箱或短信验证码，以及人机验证结果。
- CLI 不求解验证码，不绕过登录验证、频率限制或账号安全验证。

## 安装位置

本文示例使用已安装的 skill：

```bash
SKILLS_DIR="${SKILLS_DIR:?set SKILLS_DIR to the host skills directory}"
CLI="$SKILLS_DIR/fnos-developer-center-api/scripts/fnos_dev_center.py"
```

如果直接在仓库内运行，可改为：

```bash
CLI="./docs/fnos-developer-center-api/scripts/fnos_dev_center.py"
```

全局参数必须放在子命令之前：

```text
--base-url
--cookie-file
--save-cookie-file
--timeout
```

`--yes` 是具体写操作子命令的参数，放在子命令之后。

## 会话配置

默认 Cookie 文件：

```text
~/.config/fnos-dev-center/cookie.txt
```

文件支持：

- Netscape Cookie jar。
- 单行 Cookie 请求头，例如 `name=value; name2=value2`。
- 可带 `Cookie:` 前缀。

也可以用环境变量提供：

```bash
export FNOS_DEV_COOKIE='name=value; name2=value2'
```

Cookie 文件应为 `0600`。CLI 不会读取浏览器 Cookie 数据库或钥匙串，也不会主动打印 Cookie。

## 快速开始

验证会话：

```bash
python3 "$CLI" whoami
```

查找现有应用：

```bash
python3 "$CLI" find-app --app-name com.example.app
```

检查创建条件并创建应用：

```bash
python3 "$CLI" apps creation-check
python3 "$CLI" apps create \
  --name "Example App" --app-name com.example.app --yes
```

上传已签名 FPK：

```bash
python3 "$CLI" upload \
  --app-id app_xxx --fpk ./example-1.0.0.fpk --yes
```

上传命令会自动计算 fingerprint、创建任务、排队轮询、上传缺失分片、完成上传并读取版本结果。

提交审核并发布：

```bash
python3 "$CLI" versions submit \
  --app-id app_xxx --version-id version_xxx \
  --review-note "首次提交" --yes

python3 "$CLI" versions publish \
  --app-id app_xxx --version-id version_xxx --yes
```

审核通过不等于已经发布。发布命令会先重新读取版本，并要求服务端状态为 `approved`。

## 全部命令

### 应用

| 命令 | 作用 | 远端写入 |
|---|---|---|
| `apps list` | 分页列出应用 | 否 |
| `apps creation-check` | 检查创建条件 | 否 |
| `apps get` | 获取应用详情 | 否 |
| `apps create` | 创建应用 | 是 |
| `apps delete` | 删除应用 | 是 |

示例：

```bash
python3 "$CLI" apps list --keyword Example
python3 "$CLI" apps get --app-id app_xxx
python3 "$CLI" apps delete --app-id app_xxx --yes
```

### 分片上传

| 命令 | 作用 | 远端写入 |
|---|---|---|
| `uploads list` | 列出应用的上传任务 | 否 |
| `uploads start` | 创建上传任务 | 是 |
| `uploads status` | 查询上传任务 | 否 |
| `uploads chunk` | 上传指定分片 | 是 |
| `uploads complete` | 请求完成上传 | 是 |
| `uploads cancel` | 取消上传任务 | 是 |

通常使用自动化的 `upload` 或 `resume-upload`。底层命令用于排查或接入自定义调度：

```bash
python3 "$CLI" uploads list --app-id app_xxx
python3 "$CLI" uploads start \
  --app-id app_xxx --fpk ./example.fpk --yes
python3 "$CLI" uploads status --upload-id upload_xxx
python3 "$CLI" uploads chunk \
  --upload-id upload_xxx --fpk ./example.fpk --index 0 --yes
python3 "$CLI" uploads complete --upload-id upload_xxx --yes
python3 "$CLI" uploads cancel --upload-id upload_xxx --yes
```

上传中断后续传：

```bash
python3 "$CLI" resume-upload \
  --upload-id upload_xxx --fpk ./example.fpk --yes
```

分片上传只重试缺少或失败的分片。创建、完成和取消任务不自动重试。

### 版本与商店页

| 命令 | 作用 | 远端写入 |
|---|---|---|
| `versions get` | 获取版本详情 | 否 |
| `versions create` | 创建版本元数据 | 是 |
| `versions submit` | 提交一个或多个版本审核 | 是 |
| `versions update-settings` | 修改 Beta、维护者、截图和审核设置 | 是 |
| `versions upload-poster` | 上传一张截图 | 是 |
| `versions save-posters` | 保存完整截图 URL 映射 | 是 |
| `versions revert-posters` | 撤销截图变更 | 是 |
| `versions publish` | 发布审核通过的版本 | 是 |
| `versions unpublish` | 下架已发布版本 | 是 |
| `versions withdraw` | 撤回已提交版本 | 是 |
| `versions delete` | 删除版本 | 是 |
| `versions legacy-upload` | 传统 multipart FPK 上传 | 是 |

多平台版本一起提交时重复传入 `--version-id`：

```bash
python3 "$CLI" versions submit \
  --app-id app_xxx \
  --version-id version_x86 \
  --version-id version_arm \
  --review-note "x86 和 arm 同步提交" --yes
```

更新设置：

```bash
python3 "$CLI" versions update-settings \
  --app-id app_xxx --version-id version_xxx \
  --is-beta --show-maintainer --no-poster-changes \
  --review-note "Beta 审核说明" --yes
```

也可以用 `--settings-json` 或 `--settings-file` 传入完整 JSON。只修改部分布尔字段时，CLI 会先读取现有版本，再合并为完整设置体。

上传截图需要指定语言和尺寸：

```bash
python3 "$CLI" versions upload-poster \
  --app-id app_xxx --version-id version_xxx \
  --poster-file ./poster.png --language zh-CN --size large --yes
```

保存完整截图映射：

```bash
python3 "$CLI" versions save-posters \
  --app-id app_xxx --version-id version_xxx \
  --poster-urls-file ./posters.json --yes

python3 "$CLI" versions revert-posters \
  --app-id app_xxx --version-id version_xxx --yes
```

版本生命周期：

```bash
python3 "$CLI" versions publish \
  --app-id app_xxx --version-id version_xxx --yes

python3 "$CLI" versions unpublish \
  --app-id app_xxx --version-id version_xxx --yes

python3 "$CLI" versions withdraw \
  --app-id app_xxx --version-id version_xxx --yes

python3 "$CLI" versions delete \
  --app-id app_xxx --version-id version_xxx --yes
```

`versions create` 和 `versions legacy-upload` 是兼容当前前端旧流程的入口。常规 FPK 发布优先使用自动分片 `upload`。

### 已发布历史

| 命令 | 作用 | 远端写入 |
|---|---|---|
| `history list` | 列出已发布历史 | 否 |
| `history send-offline-code` | 发送批量下线验证码 | 是 |
| `history offline` | 批量下线 | 是 |

```bash
python3 "$CLI" history list --app-id app_xxx

python3 "$CLI" history send-offline-code \
  --app-id app_xxx \
  --version-id version_x86 \
  --version-id version_arm --yes

python3 "$CLI" history offline \
  --app-id app_xxx \
  --version-id version_x86 \
  --version-id version_arm \
  --code 123456 --yes
```

重复的版本 ID 会自动去重。

### 商店评价

| 命令 | 作用 | 远端写入 |
|---|---|---|
| `reviews list` | 列出评价 | 否 |
| `reviews reply` | 回复评价 | 是 |
| `reviews feedback` | 保存评价反馈 | 是 |

```bash
python3 "$CLI" reviews list \
  --app-name com.example.app --page 1 --page-size 20 --reply-filter 1

python3 "$CLI" reviews reply \
  --app-name com.example.app --review-id review_xxx \
  --content "感谢反馈，我们会继续改进。" --yes

python3 "$CLI" reviews feedback \
  --app-name com.example.app --review-id review_xxx \
  --type 1 --yes
```

`--reply-filter`：`0` 全部，`1` 待回复，`2` 已回复。

### 审核队列

| 命令 | 作用 | 远端写入 |
|---|---|---|
| `review-queue list` | 列出待审核版本 | 否 |
| `review-queue review` | 批准或拒绝版本 | 是 |

```bash
python3 "$CLI" review-queue list

python3 "$CLI" review-queue review \
  --app-id app_xxx --version-id version_xxx \
  --decision approve --review-note "审核通过" --yes
```

`--decision` 只能是 `approve` 或 `reject`。当前账号必须具有相应审核权限。

### 开发者证书

| 命令 | 作用 | 远端写入 |
|---|---|---|
| `certificate get` | 获取证书状态 | 否 |
| `certificate events` | 获取证书事件 | 否 |
| `certificate issue` | 从 CSR 签发或续期证书 | 是 |
| `certificate revoke` | 撤销证书 | 是 |
| `certificate download` | 下载证书 | 否 |

```bash
python3 "$CLI" certificate get
python3 "$CLI" certificate events
python3 "$CLI" certificate issue --csr ./developer.csr --yes
python3 "$CLI" certificate download --output ./developer.crt
python3 "$CLI" certificate revoke --yes
```

CLI 只接收 CSR，不接受证书私钥。

### Beta 测试设备

| 命令 | 作用 | 远端写入 |
|---|---|---|
| `beta get` | 获取 Beta 组 | 否 |
| `beta add-device` | 添加测试设备 | 是 |
| `beta update-device` | 修改设备备注 | 是 |
| `beta delete-device` | 删除测试设备 | 是 |
| `beta bind-app` | 绑定 Beta App | 是 |
| `beta unbind-app` | 解绑 Beta App | 是 |

```bash
python3 "$CLI" beta get
python3 "$CLI" beta add-device \
  --device-sn DEVICE-SN --remark "测试机" --yes
python3 "$CLI" beta update-device \
  --device-id device_xxx --remark "新备注" --yes
python3 "$CLI" beta delete-device --device-id device_xxx --yes
python3 "$CLI" beta bind-app --app-name com.example.app --yes
python3 "$CLI" beta unbind-app --app-name com.example.app --yes
```

### 账号

| 命令 | 作用 | 远端写入 |
|---|---|---|
| `account get` | 获取当前账号 | 否 |
| `account send-phone-code` | 发送应急手机验证码 | 是 |
| `account change-phone` | 修改应急手机 | 是 |
| `account send-email-code` | 发送新邮箱验证码 | 是 |
| `account change-email` | 修改登录邮箱 | 是 |
| `account send-password-code` | 发送密码修改验证码 | 是 |
| `account change-password` | 修改登录密码 | 是 |

```bash
python3 "$CLI" account get
python3 "$CLI" account send-phone-code --phone 13800000000 --yes
python3 "$CLI" account change-phone \
  --phone 13800000000 --code 123456 --yes
python3 "$CLI" account send-email-code --email new@example.com --yes
python3 "$CLI" account change-email \
  --email new@example.com --code 123456 --yes
python3 "$CLI" account send-password-code --yes
python3 "$CLI" account change-password \
  --code 123456 --password 'new-password' \
  --confirm-password 'new-password' --yes
```

账号安全命令不会自动重试。密码和验证码不应写入 shell 历史或共享日志。

### 登录与注册

| 命令 | 作用 | 远端写入 |
|---|---|---|
| `auth config` | 获取人机验证配置 | 否 |
| `auth send-register-code` | 发送开发者申请验证码 | 是 |
| `auth send-login-code` | 发送登录验证码 | 是 |
| `auth login` | 密码登录 | 是 |
| `auth verify` | 验证新设备登录 | 是 |
| `auth logout` | 退出登录 | 是 |

登录前查看人机验证配置：

```bash
python3 "$CLI" auth config
```

登录并把服务端 Cookie 保存到权限为 `0600` 的文件：

```bash
python3 "$CLI" \
  --save-cookie-file "$HOME/.config/fnos-dev-center/cookie.txt" \
  auth login \
  --email dev@example.com \
  --password 'password' \
  --captcha-file ./captcha.json --yes
```

`--save-cookie-file` 必须在 `auth` 子命令之前。新设备登录需要：

```bash
python3 "$CLI" \
  --save-cookie-file "$HOME/.config/fnos-dev-center/cookie.txt" \
  auth verify \
  --email dev@example.com --code 123456 \
  --captcha-file ./captcha.json --yes
```

退出登录：

```bash
python3 "$CLI" auth logout --yes
```

CLI 退出成功后会清除内存 Cookie，但不会自动删除磁盘 Cookie 文件。

### 开发者申请与激活

| 命令 | 作用 | 远端写入 |
|---|---|---|
| `developer config` | 获取申请配置 | 否 |
| `developer apply` | 提交开发者申请 | 是 |
| `developer activation-info` | 读取激活令牌信息 | 否 |
| `developer activation-phone-code` | 发送激活手机验证码 | 是 |
| `developer activate` | 完成开发者激活 | 是 |

```bash
python3 "$CLI" developer config

python3 "$CLI" auth send-register-code \
  --email dev@example.com --captcha-file ./captcha.json --yes

python3 "$CLI" developer apply \
  --name "张三" --email dev@example.com --code 123456 \
  --country CN --description "开发者申请说明" --agreed \
  --captcha-file ./captcha.json --yes

python3 "$CLI" developer activation-info --token activation-token
python3 "$CLI" developer activation-phone-code \
  --token activation-token --phone 13800000000 \
  --captcha-file ./captcha.json --yes
python3 "$CLI" developer activate \
  --token activation-token \
  --password 'new-password' --confirm-password 'new-password' \
  --phone 13800000000 --code 123456 \
  --captcha-file ./captcha.json --yes
```

`developer activation-info` 虽使用 HTTP POST，但语义是读取激活信息，因此专用命令不要求 `--yes`。

## 原始接口透传

控制台新增接口或当前专用命令尚未覆盖时：

```bash
python3 "$CLI" api --method GET --path /me

python3 "$CLI" api --method POST \
  --path /future/ui/action \
  --json-file ./payload.json --yes
```

支持参数：

- `--query KEY=VALUE`
- `--header "NAME: VALUE"`
- `--json '{"key":"value"}'`
- `--json-file`
- `--data-file`
- `--content-type`
- `--accept`
- `--output`
- `--allow-empty-cookie`

路径相对于 `/console/api/v1`，不能切换到其他域名。GET 不要求 `--yes`；POST、PUT、PATCH 和 DELETE 一律要求 `--yes`。

## 输出与退出码

成功时 stdout：

```json
{
  "ok": true,
  "data": {}
}
```

失败时 stdout：

```json
{
  "ok": false,
  "error": {
    "message": "登录会话失效",
    "code": 10002,
    "http_status": 401
  }
}
```

退出码：

- `0`：成功
- `1`：API、网络、输入或会话错误
- `130`：用户中断

进度日志写入 stderr，最终 JSON 写入 stdout，便于 CI 捕获。

## 安全默认值

- 所有会改变远端状态的专用命令必须显式传 `--yes`。
- 原始透传的非 GET 请求一律必须传 `--yes`。
- 上传默认拒绝存在 `submitted`、`reviewing`、`processing` 或 `approved` 版本的应用。
- 分片上传可重试 `429`、`5xx`、`15004` 和临时网络错误。
- 创建、删除、提交、审核、发布、下架、证书撤销和账号安全操作不自动重试。
- 不记录、提交或转发 Cookie、密码、验证码、CSR 文件内容或证书私钥。
- 不绕过人机验证、频率限制或账号安全验证。
- 不把内部控制台接口描述为官方稳定 API。

## 已知限制

- 首次注册、登录和激活仍需要人工取得邮件或短信验证码，并完成人机验证。
- 上传成功不等于审核通过，审核通过也不等于已经发布。
- 内部接口字段变化时，先运行只读命令核对，再检查 `references/api.md` 和当前控制台前端。
