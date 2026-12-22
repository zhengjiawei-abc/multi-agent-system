# QuantumFlow 配置指南

[返回项目首页](../README.md)

## 选择登录方式

**先体验界面**：选择「使用本地账号登录或注册」。已有账号可直接登录；新注册和找回密码需要先配置短信或邮件服务。可以先熟悉看板、配置评审规则，准备好模型后再提交开发需求。

**直接用模型**：选择「使用 API Key 继续」。仅限本机，验证时会发送一条简短的模型请求，可能计费。临时会话最长 8 小时。加入协作房间请改用本地账号或 Google 账号。

**用 Google 账号**：适合需要固定身份的用户。先完成下方 OAuth 配置，再在系统浏览器授权。Google 登录和模型用量分别管理。

## 注册与找回密码：真实验证码

已有账号登录不需要短信。新注册和找回密码不返回测试码。找回密码请使用已绑定的联系方式。

**中国大陆短信**：使用阿里云短信服务，准备已审核的签名和验证码模板，模板变量为 `${code}`，有效期文案请设置为 5 分钟。使用只授权发送短信的服务账号。安装项目依赖后为后端进程设置以下环境变量：

- `ALIBABA_CLOUD_ACCESS_KEY_ID`、`ALIBABA_CLOUD_ACCESS_KEY_SECRET`：短信服务凭据。请用本机密钥管理工具注入，不要写入前端、仓库或聊天记录。
- `QF_SMS_SIGN_NAME`：签名名称。`QF_SMS_TEMPLATE_CODE`：模板编号。
- 注册与重置使用不同模板时，分别设置 `QF_SMS_TEMPLATE_REGISTER`、`QF_SMS_TEMPLATE_RESET_PASSWORD`，优先于通用模板。

**邮箱（可选）**：设置 `QF_SMTP_HOST`、`QF_SMTP_USER`（发件邮箱）、`QF_SMTP_PASSWORD`（授权码），使用 SMTP SSL，`QF_SMTP_PORT` 默认为 465。

重启服务、刷新页面后，输入 11 位手机号或邮箱，点击发送。服务商受理不等于送达；未收到时请查询服务商发送记录，不要连续点击。实际发送可能计费。每个号码或邮箱 60 秒内仅可请求一次，每小时最多 5 次；连续输错 5 次后验证码失效。请勿在运行不受信任代码的环境中配置生产凭据。

## 接入模型

选择 OpenAI 官方、Google Gemini 官方兼容接口，或填写自定义 HTTPS Base URL。输入该服务提供的模型 ID 和对应的 API Key。入口使用 **Chat Completions** 协议，自动在 Base URL 后追加 `/chat/completions`，不支持只提供 Responses 或原生 Messages 的端点。

- 在个人资料 → 配置模型链路中可以添加、切换或移除多个连接。切换只影响之后提交的开发任务；已有任务沿用入队时的配置。
- 只使用你信任的服务。任务需求、必要的上下文和代码会发送到所选地址。验证通过只表示该端点返回了可用结果，不保证第三方服务商身份或产物质量。
- 界面输入的 Key 仅在窗口和后端任务内存中使用。刷新或退出会清除窗口配置，已提交的任务仍可运行到结束。不要把凭据写进需求、评审规则、仓库或截图。
- Google / 本地账号也可使用服务端默认配置。按需在启动进程的环境中配置 `OPENAI_API_KEY`、`CODEX_MODEL`；只有确实要使用兼容服务时才配置配套的 `OPENAI_BASE_URL`。不要混用不同来源的地址和密钥。服务端辅助工具仍使用服务端配置。读取本机 CC Switch 配置默认关闭，需显式设置 `QF_USE_CC_SWITCH=1`。
- 不调用模型的界面演示可在启动前设置 `$env:QF_DISABLE_LLM="1"`（任务生成使用模板；不要选择会请求模型验证的 Key 登录）。

## 配置 Google 登录（可选）

1. 创建 Google OAuth **Web 应用**客户端，注册精确回调地址 `http://127.0.0.1:8765/api/auth/google/callback`。测试状态下给需要使用的账号授权。
2. 在本机服务端进程设置 `QF_GOOGLE_CLIENT_ID` 和 `QF_GOOGLE_CLIENT_SECRET`。使用其他端口时，同时修改已注册回调和 `QF_GOOGLE_REDIRECT_URI`。不要把客户端密钥写进前端或提交到 Git。
3. 重启单进程服务，在系统浏览器完成授权。五分钟内完成授权，两分钟内输入确认码，错误或过期后需重新开始。使用 Google 验证后的主体标识创建独立身份，不按邮箱合并账号。

## 本地运行与更新

默认地址是 `http://127.0.0.1:8765`。桌面端和浏览器共用一个本地工作区，同一服务中的账号可以看到共享任务和记录。请保持仅本机访问，不要直接公开到互联网。

运行验证可能会在本机执行项目代码和依赖。首次尝试建议使用独立测试环境与示例数据，不要挂载生产凭据。

- **查看服务状态**：在项目目录运行 `.\qflow.cmd status`。
- **更新后仍然看到旧界面或出现 404**：先等任务队列结束并保存需要的文件。关闭桌面端，在原项目目录执行 `.\qflow.cmd stop`，然后重新启动。刷新浏览器不会更新已运行的后端进程。
- **手动安装或更新依赖**：在项目目录用 PowerShell 运行以下命令。如果已经使用 `.venv`，把下面的 `.venv-qflow` 换成 `.venv`，跳过创建步骤。

~~~powershell
python -m venv .venv-qflow
.\.venv-qflow\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci --prefix desktop-electron
.\qflow.cmd desktop
~~~

## 开发与测试

~~~powershell
$env:QF_ELECTRON_BIN = (Resolve-Path .\desktop-electron\node_modules\electron\dist\electron.exe).Path
.\.venv-qflow\Scripts\python.exe -m pytest -q -rs
node --test tests/trace.test.mjs
~~~

测试请使用独立工作副本。视觉能力依赖可选，未安装时相应测试会跳过。授权和模型接口的模拟测试不等同于线上服务验证。

| 路径 | 职责 |
| --- | --- |
| `server.py`、`qflow_app/api/` | 服务入口、任务、账号和授权 |
| `qflow_app/team.py`、`decisions.py`、`review_policy.py` | 角色协作、决策和审查规范 |
| `qflow_app/connections.py`、`LLM.py`、`Model.py` | 任务连接与服务端模型配置 |
| `qflow_app/projects/`、`quantumflow_core/` | 项目生成、运行和验证 |
| `quantumflow-mvp/`、`desktop-electron/` | 浏览器界面与桌面容器 |
