import { agents, codeSamples, flowState, openWorldRepos } from "./state.js";
import { openAutoCodeWorkspace, renderCommunity, saveCustomInternalRepos, templateForNewRepoFile } from "./repositories.js";
import { els } from "./dom.js";
import { renderAgentStrip } from "./queue.js";
import { switchOpenWorldPanel } from "./world.js";
import { pushComment } from "./chat.js";
import { analyzeRequirementText, inferBusinessSpec, isVue3FrontendSpec } from "./requirements.js";
import { addLog, agentById, setAgent } from "./dashboard.js";
import { writeTaskCompletionCode } from "./offline-workflow.js";
import { renderAll, switchView } from "./navigation.js";
import { escapeHtml } from "./desktop.js";

export function agentMarkup(agent) {
  const classes = ["agent", "agent-node", agent.status, flowState.selectedAgentId === agent.id ? "selected" : ""].join(" ");
  const activeTask = flowState.tasks.find((task) => task.backendId && task.backendId === agent.currentTaskId)
    || flowState.tasks.find((task) => task.owner === agent.id && ["active", "blocked", "assigned", "review", "pending"].includes(task.status));
  const activity = agent.activity || activeTask?.workflowTitle || activeTask?.title || "等待任务路由";
  const icons = { master: "M", frontend: "UI", backend: "API", reviewer: "RV", tester: "QA" };
  const tools = {
    master: ["PLAN", "ROUTE", "VERIFY"],
    frontend: ["UI", "DOM", "BUILD"],
    backend: ["API", "DB", "CLI"],
    reviewer: ["DIFF", "GATE", "RISK"],
    tester: ["TEST", "RUN", "TRACE"],
  }[agent.id] || ["TOOL"];
  return `
    <article class="${classes}" data-agent="${agent.id}" style="--x:${agent.x}px;--y:${agent.y}px;--agent-color:${escapeHtml(agent.color)}">
      <div class="agent-node-top">
        <span class="agent-node-icon">${icons[agent.id] || "AI"}</span>
        <div><strong>${escapeHtml(agent.name)}</strong><em>${escapeHtml(agent.role)}</em></div>
        <b class="agent-node-status">${escapeHtml(statusLabel(agent.status) || "待命")}</b>
      </div>
      <p class="agent-node-task" title="${escapeHtml(activity)}">${escapeHtml(activity)}</p>
      <div class="agent-node-tools">${agent.artifactId
        ? `<button type="button" data-artifact="${Number(agent.artifactId)}" data-run="${escapeHtml(agent.currentTaskId || "")}" data-role="${escapeHtml(agent.id)}">查看产物 ↗</button>`
        : tools.map((tool) => `<span>${tool}</span>`).join("")}</div>
      <i class="agent-node-signal"></i>
    </article>
  `;
}

export function statusLabel(status) {
  return {
    pending: "排队中",
    idle: "待命",
    walking: "移动中",
    working: "执行中",
    blocked: "阻塞",
    done: "完成",
    assigned: "待接受",
    review: "待审核",
    packaged: "已打包",
    delivery: "待交付",
    delivered: "已交付",
  }[status];
}

export function renderAgents() {
  els.agentLayer.innerHTML = agents.map(agentMarkup).join("");
  document.querySelectorAll(".agent").forEach((node) => {
    node.addEventListener("click", (event) => {
      if (event.target.closest("[data-artifact]")) return;
      flowState.selectedAgentId = node.dataset.agent;
      renderAgents();
      renderAgentStrip();
      openAgentQuickPanel(agentById(flowState.selectedAgentId));
    });
    node.addEventListener("dblclick", (event) => {
      if (event.target.closest("[data-artifact]")) return;
      event.preventDefault();
      event.stopPropagation();
      flowState.selectedAgentId = node.dataset.agent;
      renderAgents();
      renderAgentStrip();
      openAgentQuickPanel(agentById(flowState.selectedAgentId));
    });
  });
}

export function openAgentQuickPanel(agent) {
  if (!agent || !els.agentQuickPanel) return;
  if (agent.id === "reviewer") {
    openReviewerDispatchPanel(agent);
    return;
  }
  if (agent.id === "master") {
    const deliveryTask = flowState.tasks.find((item) => item.status === "delivery") || flowState.tasks.find((item) => item.status === "packaged");
    if (deliveryTask) {
      openMasterDeliveryPanel(agent, deliveryTask);
      return;
    }
    openMasterHistoryPanel(agent);
    return;
  }
  const task = flowState.tasks.find((item) => item.owner === agent.id && ["active", "blocked", "pending", "review"].includes(item.status));
  const lines = agent.artifactId ? [] : codeSamples[agent.id] || [];
  const panelWidth = 520;
  const panelHeight = 360;
  const x = Math.max(18, Math.min(agent.x + 72, 1280 - panelWidth));
  const y = Math.max(18, Math.min(agent.y - 86, 600 - panelHeight));

  els.agentQuickPanel.style.setProperty("--quick-x", `${x}px`);
  els.agentQuickPanel.style.setProperty("--quick-y", `${y}px`);
  els.agentQuickPanel.dataset.agentId = agent.id;
  els.agentQuickKicker.textContent = `${agent.role} / ${statusLabel(agent.status)}`;
  els.agentQuickTitle.textContent = `${agent.name} 的工作详情`;
  els.agentQuickCode.innerHTML = agent.artifactId ? `<button type="button" data-artifact="${Number(agent.artifactId)}" data-run="${escapeHtml(agent.currentTaskId || "")}" data-role="${escapeHtml(agent.id)}">查看本轮实际产物 ↗</button>` : lines
    .map(
      ([code, note], index) => `
        <div class="agent-quick-row">
          <span>${index + 1}</span>
          <code>${escapeHtml(code)}</code>
          <p>${escapeHtml(note)}</p>
        </div>
      `,
    )
    .join("");
  els.agentQuickExplain.innerHTML = `
    <strong>当前任务</strong>
    <p>${escapeHtml(task ? task.title : "暂无任务，等待调度。")}</p>
    <strong>工作状态</strong>
    <p>${escapeHtml(agent.activity || "待命")}</p>
    <p>${agent.artifactId ? "点击查看本轮已提交的文件。" : "左侧为角色示例，非本轮生成结果。"}</p>
    <strong>继续深入</strong>
    <p>在代码协作页查看产物并提交评审反馈。</p>
  `;
  els.agentQuickPanel.classList.add("active");
  els.agentQuickPanel.setAttribute("aria-hidden", "false");
  document.body.classList.add("agent-quick-open");
}

export function positionAgentQuickPanel(agent, width = 520, height = 360) {
  const x = Math.max(18, Math.min(agent.x + 72, 1280 - width));
  const y = Math.max(18, Math.min(agent.y - 86, 600 - height));
  els.agentQuickPanel.style.setProperty("--quick-x", `${x}px`);
  els.agentQuickPanel.style.setProperty("--quick-y", `${y}px`);
}

export function recordMasterTaskHistory(type, title, detail = "") {
  flowState.masterTaskHistory.unshift({
    id: `mh-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 5)}`,
    type,
    title,
    detail,
    time: new Date().toLocaleTimeString("zh-CN", { hour: "2-digit", minute: "2-digit" }),
  });
  flowState.masterTaskHistory = flowState.masterTaskHistory.slice(0, 12);
}

export function generateMasterRequirementDoc(title, ownerIds = []) {
  const activeRepo = openWorldRepos.find((repo) => repo.id === flowState.activeRepoId) || openWorldRepos[0];
  const ownerNames = ownerIds.map((id) => agentById(id)?.name || id).filter(Boolean);
  const requirementReview = flowState.pendingMasterHandoff?.requirementReview || analyzeRequirementText(title || "");
  const spec = requirementReview.spec || inferBusinessSpec(title || "");
  const repoName = activeRepo?.name || flowState.activeRepoId || "当前仓库";
  const targets = ownerIds
    .map((id) => {
      const file = bestCodeTargetInRepo(activeRepo, id, title) || flowState.activeFileName || "README.md";
      return `${agentById(id)?.name || id} -> ${repoName}/${file}`;
    })
    .join("；");
  return {
    id: `REQ-${Date.now().toString(36).toUpperCase()}`,
    title,
    repoId: activeRepo?.id || flowState.activeRepoId,
    repoName,
    owners: ownerIds,
    ownerNames,
    sourceText: requirementReview.rawText || title,
    requirementReview,
    summary: `团队负责人已接收任务，并把需求固化为技术书；代码负责人只能按这份技术书定向启动执行。`,
    scope: requirementReview.scope || `围绕“${title}”完成可运行、可验收的代码变更，不允许脱离当前仓库上下文。`,
    architecture: `当前仓库：${repoName}；领域识别：${spec.entityLabel || "通用业务"}；业务类型：${requirementReview.domainLabel || spec.domain}；前端/后端/测试/审查按职责拆分。`,
    acceptance: requirementReview.acceptance?.length
      ? requirementReview.acceptance
      : [
      "每个 Agent 只写入自己职责范围内的文件。",
      "生成结果必须能运行，不能只生成静态说明。",
      "测试 Agent 必须补充验收或烟测入口。",
      "Reviewer 审核通过后才能打包回团队负责人交付。",
    ],
    userStories: requirementReview.userStories || [],
    constraints: requirementReview.constraints || [],
    risks: requirementReview.risks || [],
    targets,
  };
}

export function renderRequirementDoc(doc) {
  if (!doc) return "暂无技术书。";
  return [
    `技术书编号：${doc.id}`,
    `任务：${doc.title}`,
    `目标仓库：${doc.repoName}`,
    `定向 Agent：${(doc.ownerNames || []).join("、") || "待定"}`,
    `职责文件：${doc.targets || "待代码负责人定位"}`,
    `范围：${doc.scope}`,
    `架构：${doc.architecture}`,
    ...(doc.userStories?.length ? ["用户/场景：", ...doc.userStories.map((item) => `- ${item}`)] : []),
    ...(doc.constraints?.length ? ["约束：", ...doc.constraints.map((item) => `- ${item}`)] : []),
    ...(doc.risks?.length ? ["风险：", ...doc.risks.map((item) => `- ${item}`)] : []),
    "验收标准：",
    ...(doc.acceptance || []).map((item) => `- ${item}`),
  ].join("\n");
}

export function prependRequirementContext(lines, taskLike = {}, agentName = "Agent", fileName = "") {
  if (!taskLike.requirementDoc) return lines;
  const lower = String(fileName || "").toLowerCase();
  const comment = (text) => {
    if (lower.endsWith(".py") || lower.endsWith(".yml") || lower.endsWith(".yaml") || lower.endsWith(".toml")) return `# ${text}`;
    if (lower.endsWith(".md")) return `> ${text}`;
    if (lower.endsWith(".html")) return `<!-- ${text} -->`;
    return `// ${text}`;
  };
  const header = [
    comment(`QuantumFlow 技术书：${taskLike.requirementDoc.id}`),
    comment(`执行 Agent：${agentName}`),
    comment(`目标文件：${fileName}`),
    comment(`任务范围：${taskLike.requirementDoc.scope}`),
    ...(taskLike.requirementDoc.userStories || []).slice(0, 3).map((item) => comment(`业务场景：${item}`)),
    ...(taskLike.requirementDoc.constraints || []).slice(0, 3).map((item) => comment(`约束：${item}`)),
    comment(`验收：${(taskLike.requirementDoc.acceptance || []).join("；")}`),
    "",
  ];
  return [...header, ...lines];
}

export function openMasterHistoryPanel(agent) {
  positionAgentQuickPanel(agent, 560, 370);
  els.agentQuickPanel.dataset.agentId = agent.id;
  const rows = flowState.masterTaskHistory.length
    ? flowState.masterTaskHistory
        .map(
          (item) => `
        <article class="master-history-item">
          <span>${escapeHtml(item.time)} / ${escapeHtml(item.type)}</span>
          <strong>${escapeHtml(item.title)}</strong>
          <p>${escapeHtml(item.detail || "已记录。")}</p>
        </article>
      `,
        )
        .join("")
    : '<div class="reviewer-task-empty">暂无过往任务记录；团队负责人接收、转交、交付后会自动记录在这里。</div>';
  els.agentQuickKicker.textContent = `${agent.role} / 任务记录`;
  els.agentQuickTitle.textContent = "团队负责人的任务记录台";
  els.agentQuickCode.innerHTML = `<div class="master-history-list">${rows}</div>`;
  els.agentQuickExplain.innerHTML = `
    <strong>当前任务</strong>
    <p>${escapeHtml(flowState.tasks.find((item) => item.owner === "master")?.title || "暂无团队负责人待处理任务。")}</p>
    <strong>记录范围</strong>
    <p>这里显示团队负责人接收任务、转交代码负责人、收到交付包和最终交付的过往记录。</p>
  `;
  els.agentQuickEditorBtn.textContent = "打开代码区";
  els.agentQuickPanel.classList.add("active", "master-history-mode");
  els.agentQuickPanel.setAttribute("aria-hidden", "false");
  document.body.classList.add("agent-quick-open");
}

export function openReviewerDispatchPanel() {
  closeAgentQuickPanel();
  document.dispatchEvent(new Event("review-settings"));
}

export function openMasterDeliveryPanel(agent, task) {
  positionAgentQuickPanel(agent, 540, 330);
  els.agentQuickPanel.dataset.agentId = agent.id;
  els.agentQuickKicker.textContent = `${agent.role} / 待交付`;
  els.agentQuickTitle.textContent = "团队负责人的交付台";
  els.agentQuickCode.innerHTML = `
    <div class="worker-accept-card master-delivery-card">
      <span>Reviewer 已审核并打包</span>
      <strong>${escapeHtml(task.title)}</strong>
      <p>代码负责人审核通过后已通知团队负责人，当前等待最终交付。</p>
    </div>
  `;
  els.agentQuickExplain.innerHTML = `
    <div class="worker-accept-actions">
      <strong>交付任务</strong>
      <p>团队负责人确认包内容后完成交付，任务从队列移除。</p>
      <button type="button" data-master-deliver-task="${escapeHtml(task.localWorkflowId || task.id)}">确认交付</button>
    </div>
  `;
  els.agentQuickEditorBtn.textContent = "查看交付代码";
  els.agentQuickPanel.classList.add("active", "master-delivery-mode");
  els.agentQuickPanel.setAttribute("aria-hidden", "false");
  document.body.classList.add("agent-quick-open");
}

export function closeAgentQuickPanel() {
  els.agentQuickPanel?.classList.remove("active");
  els.agentQuickPanel?.classList.remove("reviewer-dispatch-mode");
  els.agentQuickPanel?.classList.remove("master-delivery-mode");
  els.agentQuickPanel?.classList.remove("master-history-mode");
  els.agentQuickPanel?.setAttribute("aria-hidden", "true");
  if (els.agentQuickPanel) els.agentQuickPanel.dataset.agentId = "";
  if (els.agentQuickEditorBtn) els.agentQuickEditorBtn.textContent = "查看团队代码";
  document.body.classList.remove("agent-quick-open");
}

export function openSelectedAgentEditor() {
  const panelAgent = els.agentQuickPanel?.dataset.agentId || flowState.selectedAgentId;
  const agent = agentById(panelAgent) || agentById(flowState.selectedAgentId) || agentById("frontend");
  closeAgentQuickPanel();
  jumpAgentToCodeArea(agent);
}

export function selectedReviewerOwners() {
  return [...document.querySelectorAll("[data-reviewer-owner-toggle][aria-pressed='true']")].map((button) => button.dataset.reviewerOwnerToggle);
}

export function directedOwnersText(ownerIds = []) {
  const names = ownerIds.map((id) => agentById(id)?.name || id).filter(Boolean);
  return names.length ? names.join("、") : "暂无定向 Agent";
}

export function coreOwnersLabel(ownerIds = []) {
  const normalized = ownerIds.filter((id) => ["frontend", "backend", "tester"].includes(id));
  if (normalized.length === 3) return "默认全流程";
  return `定向 ${directedOwnersText(normalized)}`;
}

export function codeTargetForAgent(agentId, title = "") {
  const activeRepo = openWorldRepos.find((repo) => repo.id === flowState.activeRepoId) || openWorldRepos[0];
  if (agentId === "tester" && activeRepo) return [activeRepo.id, defaultCodeFileForAgent(activeRepo, "tester")];
  if (agentId === "reviewer" && activeRepo) return [activeRepo.id, defaultCodeFileForAgent(activeRepo, "reviewer")];
  const activeRepoTarget = bestCodeTargetInRepo(activeRepo, agentId, title);
  if (activeRepoTarget) return [activeRepo.id, activeRepoTarget];

  const spec = inferBusinessSpec(title || "");
  const vueTargets = {
    frontend: ["project", "src/App.vue"],
    backend: ["project", "docs/api-assumption.md"],
    tester: ["project", "tests/book.spec.js"],
    reviewer: ["project", "docs/review-checklist.md"],
  };
  const appTargets = {
    frontend: ["project", "app/static/app.js"],
    backend: ["project", "app/main.py"],
    tester: ["project", "tests/test_smoke.py"],
    reviewer: ["project", "docs/review-checklist.md"],
  };
  const fallback = (isVue3FrontendSpec(spec) ? vueTargets : appTargets)[agentId] || appTargets.frontend;
  const fallbackRepo = openWorldRepos.find((repo) => repo.id === fallback[0]);
  if (fallbackRepo) {
    const fallbackFile = bestCodeTargetInRepo(fallbackRepo, agentId, title) || fallback[1];
    return [fallbackRepo.id, fallbackFile];
  }
  return fallback;
}

export function bestCodeTargetInRepo(repo, agentId, title = "") {
  if (!repo?.files) return "";
  const files = Object.keys(repo.files);
  if (!files.length) return "";
  const lowerTitle = String(title || "").toLowerCase();
  const scoreFile = (file) => {
    const lower = file.toLowerCase();
    const ext = lower.split(".").pop() || "";
    let score = 0;
    if (/^(\.idea|\.git|node_modules|dist|build|__pycache__)\//.test(lower)) return -100;
    if (/^(\.gitignore|package-lock\.json|pnpm-lock\.yaml|yarn\.lock)$/.test(lower)) return -80;
    if (/connector_sender|allow_quantumflow|workspace\.xml|modules\.xml|inspectionprofiles/.test(lower)) return -70;
    if (/^(quantumflow-mvp|server\.py|storage\.py|codex_project_index)/.test(lower)) score -= 30;
    if (file === flowState.activeFileName) score += 1;
    if (lowerTitle && lowerTitle.split(/\s+|\/|,|，/).some((token) => token.length > 2 && lower.includes(token))) score += 3;
    if (agentId === "frontend") {
      if (["vue", "tsx", "jsx", "js", "ts", "html", "css"].includes(ext)) score += 4;
      if (lower.includes("frontend/") || lower.includes("ui/") || lower.includes("src/") || lower.includes("app.") || lower.includes("index.") || lower.includes("style")) score += 3;
      if (lower.includes("test") || lower.includes("spec") || lower.includes("api") || lower.includes("server")) score -= 4;
    } else if (agentId === "backend") {
      if (["py", "go", "rs", "java"].includes(ext)) score += 4;
      if (["ts", "js"].includes(ext)) score += lower.includes("backend/") || lower.includes("server") || lower.includes("api") ? 3 : 0;
      if (lower.includes("backend/") || lower.includes("server") || lower.includes("api") || lower.includes("route") || lower.includes("connector") || lower.endsWith("main.py")) score += 5;
      if (lower.includes("frontend/") || lower.includes("src/") || lower.includes("style") || lower.endsWith(".css") || lower.endsWith(".html") || lower.endsWith("main.js")) score -= 6;
    } else if (agentId === "tester") {
      if (lower.includes("tests/") || lower.includes("test") || lower.includes("spec") || lower.includes("__tests__")) score += 7;
      if (["py", "js", "ts"].includes(ext)) score += 2;
      if (lower.includes("readme") || lower.includes("review") || lower.endsWith("main.js")) score -= 5;
    } else if (agentId === "reviewer") {
      if (lower.includes("review") || lower.includes("checklist") || lower.includes("readme") || lower.includes("docs/") || lower.includes(".quantumflow/")) score += 6;
      if (["md", "txt"].includes(ext)) score += 2;
      if (lower.includes("test") || lower.includes("spec") || lower.endsWith("main.js")) score -= 4;
    }
    return score;
  };
  const best = files
    .map((file) => ({ file, score: scoreFile(file) }))
    .sort((a, b) => b.score - a.score || a.file.localeCompare(b.file))[0];
  const minimumScore = agentId === "frontend" ? 4 : agentId === "backend" ? 5 : 6;
  return best?.score >= minimumScore ? best.file : defaultCodeFileForAgent(repo, agentId);
}

export function defaultCodeFileForAgent(repo, agentId) {
  const files = Object.keys(repo?.files || {});
  const existing = (patterns) => files.find((file) => patterns.some((pattern) => pattern.test(file.toLowerCase())));
  if (agentId === "frontend") return existing([/app\/static\/app\.js$/, /frontend\//, /src\/.*\.(vue|js|ts|jsx|tsx|css)$/, /index\.html$/]) || "app/static/app.js";
  if (agentId === "backend") return existing([/app\/main\.py$/, /backend\//, /server\.(py|js|ts)$/, /api\//, /routes?\//]) || "app/main.py";
  if (agentId === "tester") return existing([/tests?\//, /(test|spec)\.(py|js|ts)$/]) || "tests/test_smoke.py";
  if (agentId === "reviewer") return existing([/review/, /checklist/, /docs\//]) || "docs/review-checklist.md";
  return files[0] || "README.md";
}

export function focusAgentCodeTarget(agentId, title = "") {
  const [repoId, fileName] = codeTargetForAgent(agentId, title);
  flowState.activeRepoId = repoId;
  flowState.activeFileName = fileName;
  ensureRepoFileForAgent(repoId, fileName, agentId, title);
  renderCommunity();
}

export function ensureRepoFileForAgent(repoId, fileName, agentId, title = "") {
  const repo = openWorldRepos.find((item) => item.id === repoId);
  if (!repo || repo.files[fileName]) return;
  const kind = agentId === "tester" ? "test" : agentId === "reviewer" ? "doc" : "code";
  repo.files[fileName] = templateForNewRepoFile(fileName, kind, title || `${agentById(agentId)?.name || agentId} 负责文件`, agentId);
  repo.custom = true;
  saveCustomInternalRepos();
}

export function stationForOwner(ownerId) {
  return {
    master: [745, 58],
    frontend: [260, 176],
    backend: [1230, 176],
    tester: [1230, 438],
    reviewer: [260, 438],
  }[ownerId] || [745, 58];
}

export function createReviewerAssignedTasks(title, ownerIds, requirementDoc = null) {
  const workflowId = `wf-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 6)}`;
  const createdTasks = [];
  ownerIds.forEach((ownerId) => {
    const owner = agentById(ownerId);
    if (!owner) return;
    const task = {
      id: `local-${flowState.localWorkflowTaskSeq++}`,
      localWorkflowId: `${workflowId}-${ownerId}`,
      workflowId,
      workflowTitle: title,
      title: `${title} / ${owner.name}`,
      owner: ownerId,
      station: stationForOwner(ownerId),
      status: "assigned",
      source: "reviewer_dispatch",
      requiresReview: true,
      requirementDoc,
    };
    flowState.tasks.push(task);
    createdTasks.push(task);
    setAgent(ownerId, { status: "idle" });
  });
  flowState.backendQueueStats = { ...flowState.backendQueueStats, pending: flowState.tasks.filter((task) => task.status === "pending" || task.status === "assigned").length, running_total: flowState.tasks.filter((task) => task.status !== "done" && task.status !== "delivered").length };
  renderAll();
  return createdTasks;
}

export function dispatchReviewerTask(taskKey = "") {
  const note = document.getElementById("reviewerDispatchNote");
  const intakeTask =
    findWorkflowTask(taskKey) ||
    flowState.tasks.find((task) => task.owner === "reviewer" && task.reviewerIntake && task.status === "pending");
  if (!intakeTask) {
    if (note) note.textContent = "暂无团队负责人定向发来的任务。";
    return;
  }
  const title = intakeTask.workflowTitle || intakeTask.title;
  const owners = (intakeTask.suggestedOwners || []).filter((id) => ["frontend", "backend", "tester"].includes(id));
  if (!owners.length) {
    if (note) note.textContent = "这条任务没有定向执行 Agent，请团队负责人重新发起。";
    return;
  }
  const createdTasks = createReviewerAssignedTasks(title, owners, intakeTask.requirementDoc || null);
  flowState.tasks = flowState.tasks.filter((task) => task !== intakeTask);
  setAgent("reviewer", { status: "done" });
  const ownerNames = owners.map((id) => agentById(id)?.name || id).join("、");
  addLog(`代码负责人已接收 ${intakeTask.requirementDoc?.id || "技术书"} 并一键执行 ${ownerNames}：${title}`, "代码审查者");
  pushComment("代码审查者", `已按团队负责人技术书一键启动 ${ownerNames}：${title}`);
  flowState.selectedReviewerIntakeKey = "";
  createdTasks.forEach((task, index) => {
    window.setTimeout(() => startWorkerTaskFromReviewer(task), index * 320);
  });
  if (note) note.textContent = `已一键启动 ${ownerNames}，正在写入各自职责文件。`;
  renderAll();
  window.setTimeout(() => openReviewerDispatchPanel(agentById("reviewer")), createdTasks.length * 360 + 80);
}

export function findWorkflowTask(taskKey) {
  return flowState.tasks.find((task) => String(task.localWorkflowId || task.id) === String(taskKey));
}

export function startWorkerTaskFromReviewer(task, options = {}) {
  const owner = agentById(task.owner);
  if (!owner) return;
  task.status = "active";
  flowState.selectedAgentId = owner.id;
  addLog(`${owner.name} 已由代码负责人启动：${task.workflowTitle || task.title}`, owner.name);
  pushComment(owner.name, `代码负责人已启动我，按技术书开始写入对应代码：${task.workflowTitle || task.title}`);
  if (options.openCode) closeAgentQuickPanel();
  focusAgentCodeTarget(owner.id, task.workflowTitle || task.title || "");
  const targetRepoId = flowState.activeRepoId;
  const targetFileName = flowState.activeFileName;
  if (options.openCode) {
    switchView("community");
    switchOpenWorldPanel("codePanel");
  }
  setAgent(owner.id, { status: "working", x: task.station?.[0] || owner.x, y: task.station?.[1] || owner.y });
  writeTaskCompletionCode(task, owner);
  renderAll();
  window.setTimeout(() => {
    if (task.status !== "active") return;
    task.status = "review";
    setAgent(owner.id, { status: "done", x: owner.home[0], y: owner.home[1] });
    setAgent("reviewer", { status: "idle", x: agentById("reviewer").home[0], y: agentById("reviewer").home[1] });
    addLog(`代码写入完成，等待 Reviewer 审核：${task.workflowTitle || task.title}`, owner.name);
    pushComment(owner.name, `代码已写入 ${targetRepoId}/${targetFileName}，提交给代码负责人审核。`);
    renderAll();
  }, 4200);
}

export function deliverMasterTask(taskKey) {
  const task = findWorkflowTask(taskKey);
  if (!task) return;
  const title = task.workflowTitle || task.title;
  flowState.tasks = flowState.tasks.filter((item) => item.workflowId !== task.workflowId && item.localWorkflowId !== task.localWorkflowId);
  setAgent("master", { status: "done", x: agentById("master").home[0], y: agentById("master").home[1] });
  recordMasterTaskHistory("最终交付", title, "团队负责人确认交付，任务从执行队列归档。");
  addLog(`团队负责人已交付任务：${title}`, "团队负责人");
  pushComment("团队负责人", `已完成最终交付：${title}`);
  closeAgentQuickPanel();
  renderAll();
}

export function jumpAgentToCodeArea(agent) {
  if (!agent) return;
  const activeTask = flowState.tasks.find((item) => item.owner === agent.id && ["active", "blocked", "pending", "assigned", "review", "done"].includes(item.status));
  flowState.selectedAgentId = agent.id;
  focusAgentCodeTarget(agent.id, activeTask?.workflowTitle || activeTask?.title || "");
  switchView("community", { worldPanel: "codePanel" });
  switchOpenWorldPanel("codePanel");
  openAutoCodeWorkspace(flowState.activeRepoId, flowState.activeFileName);
  pushComment(agent.name, `已打开 ${flowState.activeFileName} 的自动编码工作区，Agent 会基于当前任务继续生成代码。`);
}

export function openCoderStudio(agent) {
  if (!agent) return;
  const task = flowState.tasks.find((item) => item.owner === agent.id && ["active", "blocked", "pending"].includes(item.status));
  const lines = codeSamples[agent.id] || [];

  els.studioKicker.textContent = `${agent.role} / ${statusLabel(agent.status)}`;
  els.studioTitle.textContent = `${agent.name} 的可视化编程工作台`;
  els.studioCode.innerHTML = lines
    .map(
      ([code, note], index) => `
      <div class="studio-code-row">
        <span class="studio-line">${index + 1}</span>
        <code>${code}</code>
        <button title="解释这一行">?</button>
        <p>${note}</p>
      </div>
    `,
    )
    .join("");

  els.studioExplain.innerHTML = `
    <p><strong>当前任务</strong>${escapeHtml(task ? task.title : "暂无任务，等待调度。")}</p>
    <p><strong>自动化编程</strong>调度中枢会继续按后端任务状态移动、执行、完成；这个工作台负责展示它正在写什么，以及每行代码为什么这样写。</p>
    <p><strong>讲解模式</strong>点击角色后，这里会跟随角色身份解释代码意图。后续可接入真实 LLM，把实际生成的 patch 逐行解释给你。</p>
    <p><strong>消息反馈</strong>接入企业微信、飞书、微信客服、抖音后，外部消息会变成任务；执行完成后写入反馈队列，再自动回到对应会话。</p>
  `;
  els.coderStudio.classList.add("active");
  els.coderStudio.setAttribute("aria-hidden", "false");
}

export function closeCoderStudio() {
  els.coderStudio.classList.remove("active");
  els.coderStudio.setAttribute("aria-hidden", "true");
}
