

// Live session values shared across feature boundaries.
export const flowState = Object.create(null);
export const agents = [
  { id: "master", name: "团队负责人", role: "Master", color: "#ffc44d", x: 745, y: 58, home: [745, 58], status: "idle", crown: true },
  { id: "frontend", name: "前端开发", role: "UI Agent", color: "#7c5cff", x: 260, y: 176, home: [260, 176], status: "idle" },
  { id: "backend", name: "后端开发", role: "API Agent", color: "#22c7d8", x: 1230, y: 176, home: [1230, 176], status: "idle" },
  { id: "reviewer", name: "代码审查者", role: "Reviewer", color: "#ff515f", x: 260, y: 438, home: [260, 438], status: "idle" },
  { id: "tester", name: "全栈测试", role: "QA Agent", color: "#2fe098", x: 1230, y: 438, home: [1230, 438], status: "idle" },
];
flowState.tasks = [];
export const codeSamples = {
  master: [
    [
      `async def drain_pending_tasks(reason="task_received"):
    async with run_lock:
        task = runtime.dispatch_next()
        if task is None:
            return
        store.record_task_log(task.id, task.owner_id, "dispatch", task.title, reason)
        await execute_task(task)`,
      "Master pulls the next task from the queue, records the execution log, then dispatches it to the matched Agent.",
    ],
    [
      `def score_agent(title, agent):
    role_hit = keyword_score(title, agent.role)
    load_penalty = active_task_count(agent.id) * 0.2
    return role_hit + agent.priority - load_penalty`,
      "Tasks are assigned by role match, priority, and current load instead of random routing.",
    ],
    [
      `await broadcast({
    "kind": "snapshot",
    "data": runtime.snapshot()
})`,
      "After every dispatch, the latest war-room snapshot is broadcast to connected developers.",
    ],
  ],
  frontend: [
    [
      `function renderAgents() {
  els.agentLayer.innerHTML = agents.map(agentMarkup).join("");
  document.querySelectorAll(".agent").forEach((node) => {
    node.addEventListener("click", () => openAgentQuickPanel(agentById(node.dataset.agent)));
  });
}`,
      "The UI Agent renders characters in the war room and opens the code preview when a character is clicked.",
    ],
    [
      `.agent-quick-panel {
  position: absolute;
  left: var(--quick-x);
  top: var(--quick-y);
  grid-template-rows: 62px minmax(0, 1fr) 48px;
}`,
      "The quick panel follows the agent position so users can inspect code without switching to the full editor.",
    ],
  ],
  backend: [
    [
      `@app.post("/api/tasks")
async def create_task(payload: Dict[str, Any] = Body(...)):
    task = runtime.add_task(title, owner_id, x, y, source="desktop")
    store.record_task_log(task.id, owner_id, "task_created", title)
    schedule_auto_dispatch("desktop_task_created")
    return runtime.snapshot()`,
      "The API Agent turns external messages or manual input into real tasks and triggers dispatch immediately.",
    ],
    [
      `@app.websocket("/ws")
async def websocket_endpoint(websocket):
    await websocket.accept()
    clients.append(websocket)
    await websocket.send_json({"kind": "snapshot", "data": runtime.snapshot()})`,
      "Online collaboration uses WebSocket snapshots so every developer sees the same war-room state.",
    ],
    [
      `def record_collaboration_comment(author, text, kind, target_key):
    INSERT INTO collaboration_comment(...)
    return {"author": author, "text": text, "kind": kind}`,
      "Code comments and developer chat are persisted so collaboration history survives refreshes.",
    ],
  ],
  reviewer: [
    [
      `def validate_candidate(candidate):
    if candidate.target_key.endswith(".py"):
        ast.parse(candidate.code_text)
    if candidate.target_key.endswith(".js"):
        validate_js_shape(candidate.code_text)
    return "ready"`,
      "The Reviewer validates each patch candidate before it can be written into the repository.",
    ],
    [
      `winner = max(comments, key=lambda item: item["votes"] * item["weight"])
if winner["status"] == "open":
    candidate = build_candidate(winner)
    apply_candidate(candidate)`,
      "Suggestions are adopted by weighted votes and then converted into patch candidates.",
    ],
    [
      `store.record_adoption(
    task_id=task_id,
    reviewer_id="reviewer",
    option_text=winner["text"],
    vote_count=winner["votes"]
)`,
      "Every adoption is recorded for later review: who suggested it, who reviewed it, and why it merged.",
    ],
  ],
  tester: [
    [
      `async def smoke_test():
    assert GET("/api/app-version").status == 200
    assert GET("/admin/chat").status == 200
    assert websocket_recv("/ws").kind == "snapshot"`,
      "The QA Agent runs smoke checks across pages, APIs, and WebSocket connectivity.",
    ],
    [
      `def verify_artifact(artifact):
    result = validate_generated_code(artifact.code_text, artifact.target_key)
    store.record_task_log(artifact.task_id, "tester", "artifact_validation", result.reason)`,
      "Generated code is checked by the QA Agent and the result is written into task logs.",
    ],
    [
      `report = {
    "passed": passed_count,
    "failed": failed_count,
    "latency_ms": round(avg_latency)
}`,
      "QA metrics can later feed the observability dashboard for latency, pass rate, and failures.",
    ],
  ],
};
export const openWorldRepos = [
  {
    id: "runtime",
    name: "quantumflow-runtime",
    desc: "Multi-agent task scheduling, connector ingress, and WebSocket state streaming.",
    lang: "Python",
    stars: 128,
    files: {
      "server.py": [
        "app = FastAPI(title='QuantumFlow Runtime')",
        "runtime = default_runtime()",
        "POST /api/integrations/inbound",
        "await broadcast({'kind': 'snapshot'})",
      ],
      "Agent.py": [
        "class QuantumFlowRuntime:",
        "  def dispatch_next(self):",
        "    task.status = TaskStatus.ACTIVE",
        "    self.record('dispatch', agent.id, message)",
      ],
      "connectors.py": [
        "def normalize_feishu_message(payload):",
        "  event = payload.get('event')",
        "  return InboundTask(source='feishu')",
      ],
    },
  },
  {
    id: "desktop",
    name: "quantumflow-desktop",
    desc: "Desktop war room, movable Agents, and visual coding workspace.",
    lang: "HTML/CSS/JS",
    stars: 96,
    files: {
      "index.html": ["<section id='warRoomView'>", "<section id='communityView'>", "<section id='coderStudio'>"],
      "app.js": ["renderAgents()", "openCoderStudio(agent)", "connectBackend()", "renderCommunity()"],
      "styles.css": [".room { min-height: 540px }", ".coder-studio.active { display: grid }"],
    },
  },
  {
    id: "connectors",
    name: "app-connectors",
    desc: "Connectors for Feishu, WeCom, WeChat service, Douyin, and more.",
    lang: "Webhook",
    stars: 74,
    files: {
      "wecom.md": ["Verify URL", "Decrypt message", "Send app message", "Write execution result"],
      "feishu.md": ["challenge 校验", "事件订阅", "消息卡片", "任务反馈"],
      "douyin.md": ["私信/评论入口", "内容审核", "任务归档", "回复队列"],
    },
  },
  {
    id: "project",
    name: "agent-delivery-project",
    desc: "Agent-generated runnable projects. It can become a Vue3 frontend, FastAPI backend, tests, and review output according to the task.",
    lang: "Vue/Python/JS",
    stars: 42,
    files: {
      "README.md": ["# Agent 生成项目", "", "这里会显示负责人整合后的完整系统说明。"],
      "package.json": ["{\"type\":\"module\",\"scripts\":{\"dev\":\"vite --host 127.0.0.1\"}}"],
      "index.html": ["<div id=\"app\"></div>", "<script type=\"module\" src=\"/src/main.js\"></script>"],
      "src/main.js": ["import { createApp } from 'vue'", "import App from './App.vue'", "createApp(App).mount('#app')"],
      "src/App.vue": ["<script setup>", "const books = []", "</script>", "<template>图书管理前端</template>"],
      "src/style.css": [".library-shell { width: min(1180px, 100%); }"],
      "tests/book.spec.js": ["import assert from 'node:assert/strict'", "assert.match(main, /createApp/)"],
      "app/main.py": ["from fastapi import FastAPI", "app = FastAPI()", "GET /api/health", "GET/POST/PATCH /api/tasks"],
      "app/static/app.js": ["const state = { tasks: [] }", "loadTasks()", "render()", "更新任务状态"],
      "tests/test_smoke.py": ["from fastapi.testclient import TestClient", "def test_health_and_task_flow():"],
      "docs/review-checklist.md": ["# Reviewer 审查清单", "- 后端 API", "- 前端交互", "- 烟测覆盖"],
    },
  },
];
export const CUSTOM_INTERNAL_REPOS_KEY = "qfCustomInternalRepos";

export const people = [
  ["You", "Founder", "#21d6e7"],
  ["Master Agent", "Maintainer", "#ffc44d"],
  ["Frontend Agent", "UI contributor", "#7c5cff"],
  ["Backend Agent", "API contributor", "#22c7d8"],
  ["Reviewer Agent", "Code review", "#ff515f"],
  ["Feishu Bot", "Connector", "#2fe098"],
  ["WeCom Bot", "Connector", "#4e8cff"],
];
flowState.activeRepoId = "runtime";
flowState.activeFileName = "server.py";
flowState.repoInlineQuery = "";
export const generatedCodeOverrides = {};
export const streamingCodeTimers = new Map();
export const streamingCodeQueue = [];
flowState.streamingCodeActive = false;
flowState.streamingCodeKey = "";
flowState.streamingCodeLineIndex = -1;
flowState.activePatchCandidate = null;
flowState.currentView = "warRoom";
flowState.pendingAuthView = "";
flowState.pendingMasterHandoff = null;
flowState.selectedReviewerIntakeKey = "";
export const patchTargetMap = {
  "runtime/server.py": "runtime/server.py",
  "runtime/Agent.py": "runtime/Agent.py",
  "runtime/connectors.py": "runtime/connectors.py",
  "desktop/app.js": "desktop/app.js",
  "desktop/styles.css": "desktop/styles.css",
  "desktop/index.html": "desktop/index.html",
  "connectors/feishu.md": "runtime/connectors.py",
  "connectors/wecom.md": "runtime/connectors.py",
  "connectors/douyin.md": "runtime/connectors.py",
};
flowState.captainVotes = {
  master: 3,
  frontend: 1,
  backend: 2,
  reviewer: 1,
  tester: 0,
};
flowState.liveComments = [];
flowState.externalIssues = [];
export const manualIssues = [];
flowState.codedTaskKeys = new Set();
flowState.deliveredTaskKeys = new Set();
flowState.queuedCodeStreamKeys = new Set();
flowState.completedCodeStreamKeys = new Set();
flowState.codeArtifactKeys = new Set();
export const codeArtifactMeta = {};
export const agentTokenRefunds = {};
flowState.currentTaskIndex = -1;
flowState.paused = false;
flowState.selectedAgentId = "master";
flowState.socket = null;
flowState.backendConnected = false;
flowState.arbitrationTimer = null;
flowState.backendQueueStats = { pending: 0, active: 0, blocked: 0, running_total: 0, completed_total: 0 };
flowState.localWorkflowTaskSeq = 1;
flowState.masterTaskHistory = [];
flowState.projectDeliveries = [];
flowState.activeRuntimeDeliveryId = localStorage.getItem("qfActiveRuntimeDeliveryId") || "";
export const deliveryTestStates = {};
flowState.activeRuntimeRepoId = localStorage.getItem("qfActiveRuntimeRepoId") || "";
export const runtimeRepoTestStates = {};
flowState.adminChatTimer = null;
export const publicChatMessages = [];
export const adminChatMessageIds = new Set();
export const publicChatMessageIds = new Set();
flowState.publicWorldOnlinePeers = [];
flowState.remoteRelayUrl = localStorage.getItem("qfRemoteRelayUrl") || "";
export const collaboratorClientId =
  localStorage.getItem("qfClientId") ||
  (() => {
    const id = `client-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
    localStorage.setItem("qfClientId", id);
    return id;
  })();
flowState.collaboratorName =
  localStorage.getItem("qfDisplayName") ||
  (() => {
    const name = `开发者 ${collaboratorClientId.slice(-4).toUpperCase()}`;
    localStorage.setItem("qfDisplayName", name);
    return name;
  })();
flowState.authToken = "";
flowState.currentUser = null;
export const AUTH_SESSION_KEY = "qfAuthSession";
export const AUTH_REMEMBER_KEY = "qfRememberLogin";
flowState.adminLookupTimer = null;
flowState.selectedAdminUser = null;
export const adminChatMessages = [];
flowState.suppressRemoteCodexReplyUntil = 0;
export const codexAssistantPeer = {
  id: "codex-assistant",
  name: "Codex",
  role: "AI Assistant",
  kind: "assistant",
  source: "QuantumFlow / Codex",
  color: "#2fe098",
  status: "online",
};
export const codexAdminGreeting = {
  id: "local-codex-admin-greeting",
  name: "Codex",
  role: "AI Assistant",
  text: "我已加载 QuantumFlow 系统设计文档。你可以 @Codex 问架构、Agent 分工、RAG/Skill、自愈流程、接口链路或任务拆解，我会按这份设计文档来回答。",
};
export const codexKnowledgeProfile = {
  identity:
    "QuantumFlow 是基于多智能体协同的人机共存生产力调度系统，目标是把人类高阶创意和 AI 低成本逻辑执行结合起来，形成可视化、可审计、可自愈的生产力网络。",
  llm:
    "LLM 本质是基于 Token 的概率生成系统，依赖 Context Window、Transformer 和 Self-Attention。系统提示词定义行为边界，Skill 定义复杂任务 SOP，RAG 用召回和重排把外部知识注入上下文，而不是改模型权重。",
  architecture:
    "QuantumFlow 采用 Master-Slave 多智能体集群。Control Plane 由 Claude Code/Master 负责全局拆解、仲裁、分发和验收；Infrastructure 使用 K8s/KubeEdge 管理 Agent 生命周期，Pulsar 做异步消息中枢，Redis + Vector DB + Graph DB 分别承担瞬时状态、语义经验和长链路依赖；Execution Layer 由 Codex、Gemini、OpenCode 等 Slave Node 在隔离沙箱中并行执行。",
  codex:
    "Codex 在设计文档里承担后端、API、数据库事务、代码生成和沙箱执行侧的重要角色；在 API 与数据库事务任务中拥有 1.5x 权重。它应先澄清目标、入口文件、约束和验收标准，再给出可执行补丁或派发给合适 Agent。",
  workflow:
    "全链路交付遵循四步：1. Redis 物理环境锚定，统一状态真理源；2. Manager 将子任务推入 Pulsar 队列异步分发；3. OpenCode 写入前访问共享状态机，避免写写覆盖；4. 沙箱执行 npm test/jest 等审计，按 Checked Gap 和 Unchecked Gap 梯度纠偏，直至误差归零并 Git 交付。",
  quality:
    "质量保障把问题抽象为 Gap：Checked Gap 包括编译失败、语法报错和 StackTrace；Unchecked Gap 包括路由未挂载、前后端状态不同步、菜单权限缺失等业务断层。QuantumFlow 通过动态插桩、路由纠错和二次修复完成自愈。",
  api:
    "核心调用规范强调指令集、投票与仲裁：Codex 在 API/DB 上 1.5x，Gemini 在 UI 交互上 1.5x，OpenCode 在物理兼容性上 1.2x；平局时引入 Human-in-the-loop，Master 对重大安全问题拥有一票否决权。",
  vision:
    "长期愿景是成为类似 GitHub 的可视化开源代码管理与协作社区，让全球开发者和协同 Agent 在线交流创意、发布项目、可视化任务流、CoT 逻辑链和吞吐状态。",
};
export const workspaceTasks = [];
export const workspaceMessages = [];
export const workspaceCodeEvents = [];
flowState.projectRooms = [];
flowState.myProjectRooms = [];
flowState.lastCreatedProjectRoom = null;
flowState.activeProjectRoom = null;
flowState.activeProjectRoomMessages = [];
export const projectRoomDocs = {};
export const adminPanelRoutes = {
  adminOverviewPanel: "overview",
  adminApiPanel: "apis",
  adminPermissionPanel: "permissions",
  adminChatPanel: "chat",
};
flowState.appVersion = null;
flowState.appVersionNoticeShown = false;
