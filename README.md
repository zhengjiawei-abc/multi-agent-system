# QuantumFlow

一个在本机运行的多 Agent 开发工作台。提交需求后，可以查看任务分工、生成的文件、评审意见和验证结果。前端使用原生 ES 模块，桌面端使用 Electron，服务端为 FastAPI + SQLite。

> 这是共享本地工作区，不是多租户平台。不要将接口直接开放到公网。模型生成的代码和依赖可能执行本地命令，建议在隔离的开发环境中运行，不要挂载生产凭据。

## 快速启动（Windows PowerShell）

需要 Python 3.11+、Node.js 和 npm。在项目根目录运行：

~~~powershell
python -m venv .venv-qflow
.\.venv-qflow\Scripts\python.exe -m pip install -r requirements.txt
npm.cmd ci --prefix desktop-electron
.\qflow.ps1 desktop
~~~

只用浏览器时，运行 `.\qflow.ps1 server` 后打开 `http://127.0.0.1:8765/login`。桌面和浏览器共用同一个后端。更新后先关闭旧进程，再重新安装依赖并启动。

## 选择登录方式

| 入口 | 适用场景 | 说明 |
| --- | --- | --- |
| 使用 API Key 继续 | 直接试用模型开发 | 仅本机。向选定服务发送一次简短的验证请求，可能计费。通过后获得最长 8 小时的临时任务权限，不会登录已有用户，也不能代替协作房间的成员身份。 |
| 使用 Google 账号继续 | 需要固定身份 | 在系统浏览器授权，将一次性确认码输入工作台。Google 身份不包含模型额度。 |
| 使用本地账号登录或注册 | 本地开发与测试 | 验证码由开发服务直接返回，不代表真实邮箱或短信验证。 |

### 接入模型

选择 OpenAI 官方、Google Gemini 官方兼容接口，或填写自定义 HTTPS Base URL。输入该服务提供的模型 ID 和对应的 API Key。入口使用 **Chat Completions** 协议，自动在 Base URL 后追加 `/chat/completions`，不支持只提供 Responses 或原生 Messages 的端点。

- 在个人资料 → 配置模型链路中可以添加、切换或移除多个连接。切换只影响之后提交的开发任务；已有任务沿用入队时的配置。
- 只使用你信任的服务。任务需求、必要的上下文和代码会发送到所选地址。验证通过只表示该端点返回了可用结果，不保证第三方服务商身份或产物质量。
- 界面输入的 Key 仅在窗口和后端任务内存中使用。刷新或退出会清除窗口配置，已提交的任务仍可运行到结束。不要把凭据写进需求、评审规则、仓库或截图。
- Google / 本地账号也可使用服务端默认配置。按需在启动进程的环境中配置 `OPENAI_API_KEY`、`CODEX_MODEL`；只有确实要使用兼容服务时才配置配套的 `OPENAI_BASE_URL`。不要混用不同来源的地址和密钥。服务端辅助工具仍使用服务端配置。读取本机 CC Switch 配置默认关闭，需显式设置 `QF_USE_CC_SWITCH=1`。
- 不调用模型的界面演示可在启动前设置 `$env:QF_DISABLE_LLM="1"`（任务生成使用模板；不要选择会请求模型验证的 Key 登录）。

### 配置 Google 登录（可选）

1. 创建 Google OAuth **Web 应用**客户端，注册精确回调地址 `http://127.0.0.1:8765/api/auth/google/callback`。测试状态下给需要使用的账号授权。
2. 在本机服务端进程设置 `QF_GOOGLE_CLIENT_ID` 和 `QF_GOOGLE_CLIENT_SECRET`。使用其他端口时，同时修改已注册回调和 `QF_GOOGLE_REDIRECT_URI`。不要把客户端密钥写进前端或提交到 Git。
3. 重启单进程服务，在系统浏览器完成授权。五分钟内完成授权，两分钟内输入确认码，错误或过期后需重新开始。使用 Google 验证后的主体标识创建独立身份，不按邮箱合并账号。

## 从需求到交付

试着提交：**开发一个订单管理页面，支持新增、按状态筛选和取消订单。已取消的订单不能再次取消。请覆盖刷新后数据保留和重复取消两个场景。**

1. 在代码审查者的设置中选用或新增业务规范，例如「金额必须使用整数分」「订单状态变更必须记录时间」。规范按用户保存在当前浏览器，入队时锁定版本。
2. 主控规划任务，前端与后端并行实现，测试角色补充接口与界面用例。各角色使用有限轮次的候选方案比较和执行反馈，不是无限循环。
3. 仅代码审查者作出评审结论。查看每条规则的证据、运行验证结果及返工记录。代码区用于只读检查。
4. 在交付区查看生成项目、验证记录和可用的下载项。模型失败、模板回退或测试未通过不等于完成；请核对实际运行结果再使用。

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
