import { CUSTOM_INTERNAL_REPOS_KEY, flowState, generatedCodeOverrides, manualIssues, openWorldRepos } from "./state.js";
import { els } from "./dom.js";
import { requireDeveloperLogin } from "./identity.js";
import { bestCodeTargetInRepo } from "./agents.js";
import { renderCaptainVotes, switchOpenWorldPanel } from "./world.js";
import { pushComment } from "./chat.js";
import { inferBusinessSpec } from "./requirements.js";
import { addLog, agentById } from "./dashboard.js";
import { taskDeliveryKey } from "./offline-workflow.js";
import { createTask } from "./queue.js";
import { realOnlineCollaboratorRows, renderSourceOnlineCollaborators } from "./admin.js";
import { switchView } from "./navigation.js";
import { executeIssue, rejectIssue } from "./activity.js";
import { closeToolWindow } from "./connectors.js";
import { escapeHtml } from "./desktop.js";

export function loadCustomInternalRepos() {
  try {
    const rows = JSON.parse(localStorage.getItem(CUSTOM_INTERNAL_REPOS_KEY) || "[]");
    if (!Array.isArray(rows)) return;
    rows
      .filter((repo) => repo && repo.id && repo.name && repo.files)
      .reverse()
      .forEach((repo) => {
        if (!openWorldRepos.some((item) => item.id === repo.id)) openWorldRepos.unshift({ ...repo, custom: true });
      });
  } catch {
    // Local repo cache is optional.
  }
}

export function saveCustomInternalRepos() {
  const customRepos = openWorldRepos.filter((repo) => repo.custom);
  localStorage.setItem(CUSTOM_INTERNAL_REPOS_KEY, JSON.stringify(customRepos));
}

export function normalizeInternalRepo(repo) {
  const files = {};
  Object.entries(repo.files || {}).forEach(([fileName, lines]) => {
    files[fileName] = Array.isArray(lines) ? lines.map((line) => String(line)) : String(lines || "").split("\n");
  });
  return {
    id: String(repo.id || repo.name || `repo-${Date.now().toString(36)}`),
    name: String(repo.name || repo.id || "workspace-repo"),
    desc: String(repo.desc || repo.path || "Workspace repository"),
    lang: String(repo.lang || "Code"),
    stars: Number(repo.stars || 0),
    workspace: Boolean(repo.workspace),
    custom: Boolean(repo.custom),
    path: repo.path || "",
    files,
  };
}

export function replaceWorkspaceRepos(repos = []) {
  const workspaceRepos = repos.map(normalizeInternalRepo).filter((repo) => Object.keys(repo.files).length);
  if (!workspaceRepos.length) return;
  const customRepos = openWorldRepos.filter((repo) => repo.custom);
  const customIds = new Set(customRepos.map((repo) => repo.id));
  const nextRepos = [...workspaceRepos.filter((repo) => !customIds.has(repo.id)), ...customRepos];
  openWorldRepos.splice(0, openWorldRepos.length, ...nextRepos);
  if (!openWorldRepos.some((repo) => repo.id === flowState.activeRepoId)) {
    flowState.activeRepoId = openWorldRepos[0]?.id || "";
    flowState.activeFileName = Object.keys(openWorldRepos[0]?.files || {})[0] || "";
  }
}

export async function loadWorkspaceInternalRepos() {
  if (location.protocol === "file:") return;
  try {
    const response = await fetch(`/api/internal-repos?t=${Date.now()}`);
    if (!response.ok) throw new Error(`internal repos HTTP ${response.status}`);
    const repos = await response.json();
    replaceWorkspaceRepos(Array.isArray(repos) ? repos : []);
    renderCommunity();
  } catch {
    // Keep built-in/demo repos when the backend is not available.
  }
}

let lastPreview;

export function renderCommunity() {
  if (!els.communityIssues || !els.repoList) return;
  const activeRepo = openWorldRepos.find((repo) => repo.id === flowState.activeRepoId) || openWorldRepos[0];
  const fileNames = Object.keys(activeRepo.files);
  if (!activeRepo.files[flowState.activeFileName]) flowState.activeFileName = fileNames[0];
  const repoCodeScrollTop = els.repoCodeView?.scrollTop || 0;
  const repoCodeShouldFollow = isRepoCodeNearBottom();

  const onlineRows = realOnlineCollaboratorRows();
  els.onlineCount.textContent = String(onlineRows.length);
  els.onlineMiniCount.textContent = String(onlineRows.length);
  els.worldTaskCount.textContent = String(flowState.tasks.filter((task) => task.status !== "done").length);

  const repoRows = openWorldRepos.filter((repo) => {
    const query = flowState.repoInlineQuery.trim().toLowerCase();
    if (!query) return true;
    return `${repo.name} ${repo.desc} ${repo.lang} ${Object.keys(repo.files || {}).join(" ")}`.toLowerCase().includes(query);
  });
  const repoMarkup = (repo) => `
      <button class="repo-list-item ${repo.id === flowState.activeRepoId ? "active" : ""}" data-repo="${escapeHtml(repo.id)}">
        <strong>${escapeHtml(repo.name)}</strong>
        <span>${escapeHtml(repo.desc)}</span>
        <em>${escapeHtml(repo.lang)} / ${Object.keys(repo.files || {}).length} files${repo.custom ? " / local" : ""}</em>
      </button>
    `;

  els.repoList.innerHTML = repoRows.length
    ? repoRows
    .map(
      (repo) => repoMarkup(repo),
    )
      .join("")
    : '<div class="profile-empty">没有匹配的内部仓库。</div>';

  if (els.repoWindowList) {
    els.repoWindowList.innerHTML = repoRows
      .map(
        (repo) => repoMarkup(repo),
      )
      .join("");
  }
  if (els.repoInlineList) {
    els.repoInlineList.innerHTML = repoRows.length
      ? repoRows
      .map(
        (repo) => repoMarkup(repo),
      )
          .join("")
      : '<div class="profile-empty">没有匹配的内部仓库。</div>';
  }
  renderRepoDetail(activeRepo);

  renderSourceOnlineCollaborators(onlineRows);

  els.activeRepoName.textContent = activeRepo.name;
  els.fileTree.innerHTML = fileNames
    .map(
      (file) => `
      <button class="file-item ${file === flowState.activeFileName ? "active" : ""}" data-file="${escapeHtml(file)}" title="${escapeHtml(file)}">
        <span>${file.includes(".") ? "FILE" : "DIR"}</span>
        <strong>${escapeHtml(file)}</strong>
      </button>
    `,
    )
    .join("");

  els.fileTree.dispatchEvent(new Event("filesupdated"));
  els.activeFileName.textContent = flowState.activeFileName;
  const codeLines = codeForActiveFile(activeRepo, flowState.activeFileName);
  const changedFile = els.repoCodeView.dataset.file !== codeKey();
  const content = codeLines.join("\n");
  if (changedFile || content !== lastPreview) {
    els.repoCodeView.dataset.file = codeKey();
    lastPreview = content;
    els.repoCodeView.innerHTML = renderCodeLines(codeLines, flowState.activeFileName);
    if (changedFile) els.repoCodeView.scrollTo(0,0);
    else restoreRepoCodeScroll(repoCodeScrollTop, repoCodeShouldFollow);
  }
  renderAutoAgentCodeTargets(activeRepo);

  const fallbackIssues = flowState.tasks
    .slice(-8)
    .reverse()
    .map((task) => ({
      title: task.title,
      status: task.status,
      source: task.source || "desktop",
      owner: agentById(task.owner)?.name || task.owner,
    }));
  const issueItems = [...manualIssues, ...flowState.externalIssues, ...fallbackIssues].slice(0, 16);

  els.communityIssues.innerHTML = issueItems.map(renderIssueItem).join("");

  if (els.issueWindowList) {
    els.issueWindowList.innerHTML = issueItems.map(renderIssueItem).join("");
  }
  if (els.issueInlineList) {
    els.issueInlineList.innerHTML = issueItems.map(renderIssueItem).join("");
  }

  renderCaptainVotes();

  document.querySelectorAll(".repo-list-item").forEach((button) => {
    button.addEventListener("click", () => {
      flowState.activeRepoId = button.dataset.repo;
      flowState.activeFileName = Object.keys(openWorldRepos.find((repo) => repo.id === flowState.activeRepoId).files)[0];
      closeToolWindow("repositoriesWindow");
      renderCommunity();
    });
  });

  document.querySelectorAll(".file-item").forEach((button) => {
    button.addEventListener("click", () => {
      flowState.activeFileName = button.dataset.file;
      renderCommunity();
    });
  });
  document.querySelectorAll("[data-repo-open-file]").forEach((button) => {
    button.addEventListener("click", () => {
      if (button.dataset.repoOpenId) flowState.activeRepoId = button.dataset.repoOpenId;
      flowState.activeFileName = button.dataset.repoOpenFile;
      switchOpenWorldPanel("codePanel");
      renderCommunity();
    });
  });
  document.querySelectorAll("[data-repo-new-file]").forEach((button) => {
    button.addEventListener("click", () => openInternalRepoFileCreateForm(button.dataset.repoNewFile));
  });
  document.querySelectorAll("[data-repo-clone]").forEach((button) => {
    button.addEventListener("click", () => {
      const repo = openWorldRepos.find((item) => item.id === button.dataset.repoClone);
      addLog(`已创建仓库拉取任务：${repo?.name || button.dataset.repoClone}`, "Git Bridge");
    });
  });
  bindIssueActions();
}

export function renderAutoAgentCodeTargets(repo) {
  if (!repo) return;
  document.querySelectorAll("[data-auto-agent]").forEach((button) => {
    const agentId = button.dataset.autoAgent;
    const target = bestCodeTargetInRepo(repo, agentId) || flowState.activeFileName;
    const label = agentId === "frontend" ? "界面" : agentId === "backend" ? "接口" : agentId === "tester" ? "验收" : "Review";
    const span = button.querySelector("span");
    if (span) span.textContent = `${label} / ${target}`;
    button.title = `在当前仓库打开 ${target}`;
  });
}

export function renderRepoDetail(repo) {
  if (!els.repoDetailPanel || !repo) return;
  const files = Object.keys(repo.files || {});
  const relatedTasks = flowState.tasks.filter((task) => task.repo === repo.id || task.owner === repo.id || String(task.title || "").toLowerCase().includes(repo.name.toLowerCase().split("-")[0]));
  els.repoDetailPanel.innerHTML = `
    <section class="repo-detail-hero">
      <div>
        <span>QuantumFlow / ${escapeHtml(repo.id)}</span>
        <h3>${escapeHtml(repo.name)}</h3>
        <p>${escapeHtml(repo.desc)}</p>
      </div>
      <div class="repo-detail-actions">
        <button type="button" data-world-panel-target="codePanel">打开代码</button>
        <button type="button" data-repo-new-file="${escapeHtml(repo.id)}">新建文件</button>
        <button type="button" data-repo-clone="${escapeHtml(repo.id)}">拉取</button>
      </div>
    </section>
    <div class="repo-detail-stats">
      <article><strong>${escapeHtml(repo.frontendLang || repo.lang || "-")}</strong><span>前端语言</span></article>
      <article><strong>${escapeHtml(repo.backendLang || "-")}</strong><span>后端语言</span></article>
      <article><strong>${escapeHtml(repo.database || "SQLite")}</strong><span>数据库</span></article>
      <article><strong>${files.length}</strong><span>文件</span></article>
    </div>
    <section class="repo-file-preview">
      <div class="qf-panel-head"><h3>仓库文件</h3><span>点击文件会切到代码区查看</span></div>
      <div class="repo-file-grid">
        ${files
          .map(
            (file) => `
          <button type="button" data-repo-open-file="${escapeHtml(file)}" data-repo-open-id="${escapeHtml(repo.id)}">
            <strong>${escapeHtml(file)}</strong>
            <span>${escapeHtml(summarizeFilePreview(repo.files[file], file))}</span>
          </button>
        `,
          )
          .join("")}
      </div>
    </section>
  `;
}

export function createInternalRepo(event) {
  event.preventDefault();
  const name = els.repoCreateName?.value.trim();
  if (!name) return;
  const id = name.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "") || `repo-${Date.now().toString(36)}`;
  const uniqueId = openWorldRepos.some((repo) => repo.id === id) ? `${id}-${Date.now().toString(36).slice(-4)}` : id;
  const desc = els.repoCreateDesc?.value.trim() || "QuantumFlow 内部协作仓库";
  const repoType = els.repoCreateType?.value || "fullstack";
  const frontendLang = els.repoCreateFrontendLang?.value || "Vue 3";
  const backendLang = els.repoCreateBackendLang?.value || "Python / FastAPI";
  const database = els.repoCreateDatabase?.value || "SQLite";
  const visibility = els.repoCreateVisibility?.value || "internal";
  const template = els.repoCreateTemplate?.value || "readme";
  const lang = [frontendLang !== "None" ? frontendLang : "", backendLang !== "None" ? backendLang : ""].filter(Boolean).join(" / ") || "Code";
  const repoConfig = { name, type: repoType, frontendLang, backendLang, database, visibility, template, createdBy: flowState.currentUser?.username || "local" };
  openWorldRepos.unshift({
    id: uniqueId,
    name,
    desc,
    lang,
    frontendLang,
    backendLang,
    database,
    repoType,
    visibility,
    stars: 0,
    custom: true,
    files: initialInternalRepoFiles(name, desc, repoConfig),
  });
  flowState.activeRepoId = uniqueId;
  flowState.activeFileName = "README.md";
  if (els.repoCreateName) els.repoCreateName.value = "";
  if (els.repoCreateDesc) els.repoCreateDesc.value = "";
  if (els.repoCreateType) els.repoCreateType.value = "fullstack";
  if (els.repoCreateFrontendLang) els.repoCreateFrontendLang.value = "Vue 3";
  if (els.repoCreateBackendLang) els.repoCreateBackendLang.value = "Python / FastAPI";
  if (els.repoCreateDatabase) els.repoCreateDatabase.value = "SQLite";
  if (els.repoCreateVisibility) els.repoCreateVisibility.value = "internal";
  if (els.repoCreateTemplate) els.repoCreateTemplate.value = "readme";
  addLog(`新建内部仓库：${name}`, flowState.currentUser?.display_name || "你");
  saveCustomInternalRepos();
  switchOpenWorldPanel("repositoriesPanel");
  renderCommunity();
}

export function initialInternalRepoFiles(name, desc, config) {
  const files = {
    "README.md": [
      `# ${name}`,
      "",
      desc,
      "",
      "## 技术栈",
      "",
      `- 仓库类型：${config.type}`,
      `- 前端语言：${config.frontendLang}`,
      `- 后端语言：${config.backendLang}`,
      `- 数据库：${config.database}`,
      `- 可见性：${config.visibility}`,
      "",
      "## 目录说明",
      "",
      "- `frontend/`：前端页面、组件和样式。",
      "- `backend/`：后端 API、服务和业务逻辑。",
      "- `database/`：数据库迁移、种子数据和连接说明。",
      "- `docs/`：需求、接口、验收和发布记录。",
    ],
    ".quantumflow/repo.json": [JSON.stringify(config, null, 2)],
    "docs/requirements.md": ["# 需求说明", "", "- 目标用户：", "- 核心功能：", "- 验收标准："],
  };
  if (["fullstack", "frontend"].includes(config.template)) {
    files["frontend/README.md"] = [`# ${config.frontendLang} 前端`, "", "这里放页面、组件、路由和样式。"];
  }
  if (["fullstack", "backend"].includes(config.template)) {
    files["backend/README.md"] = [`# ${config.backendLang} 后端`, "", "这里放 API、服务、鉴权和任务处理逻辑。"];
  }
  if (config.database !== "None") {
    files["database/README.md"] = [`# ${config.database} 数据库`, "", "默认使用当前 QuantumFlow 本地数据库方案。"];
  }
  if (config.template === "connector") {
    files["connector/webhook.md"] = ["# Connector / Webhook", "", "- 事件入口：", "- 签名校验：", "- 回调响应："];
  }
  return files;
}

export function slugForDeliveryRepo(value) {
  const ascii = String(value || "")
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-|-$/g, "")
    .slice(0, 42);
  return ascii || `task-${Date.now().toString(36)}`;
}

export function ensureAgentDeliveryRepo(task, plan = []) {
  const key = taskDeliveryKey(task) || Date.now().toString(36);
  const baseId = `agent-delivery-${slugForDeliveryRepo(`${task.title || task.workflowTitle || "task"}-${key}`)}`;
  const existing = task.deliveryRepoId ? openWorldRepos.find((repo) => repo.id === task.deliveryRepoId) : openWorldRepos.find((repo) => repo.id === baseId);
  if (existing) {
    task.deliveryRepoId = existing.id;
    const createdFiles = plan.filter((item) => ensureAgentDeliveryFile(existing, item.fileName, item.agent?.id || item.agentId || "master")).length;
    if (createdFiles) saveCustomInternalRepos();
    return existing;
  }
  const title = String(task.workflowTitle || task.title || "Agent 交付任务").trim();
  const repo = {
    id: openWorldRepos.some((item) => item.id === baseId) ? `${baseId}-${Date.now().toString(36).slice(-4)}` : baseId,
    name: `agent-delivery-${slugForDeliveryRepo(title)}`,
    desc: `自动编码任务交付仓库：${title}`,
    lang: inferBusinessSpec(title).framework === "vue3" ? "Vue 3" : "Agent Code",
    stars: 0,
    custom: true,
    delivery: true,
    taskKey: key,
    files: {
      ".quantumflow/task.json": [
        JSON.stringify(
          {
            task: title,
            taskKey: key,
            createdAt: new Date().toISOString(),
            mode: "auto-code",
          },
          null,
          2,
        ),
      ],
    },
  };
  plan.forEach((item) => ensureAgentDeliveryFile(repo, item.fileName, item.agent?.id || item.agentId || "master"));
  openWorldRepos.unshift(repo);
  task.deliveryRepoId = repo.id;
  saveCustomInternalRepos();
  addLog(`自动编码已创建新仓库：${repo.name}`, "Repository");
  pushComment("Repository", `已为任务《${title}》创建新仓库 ${repo.name}，接下来会先建文件再流式写代码。`, "suggestion", `${repo.id}/.quantumflow/task.json`);
  return repo;
}

export function ensureAgentDeliveryFile(repo, fileName, agentId = "master") {
  if (!repo || !fileName || repo.files[fileName]) return false;
  repo.files[fileName] = [`// ${agentById(agentId)?.name || agentId} 正在准备写入 ${fileName}`];
  pushComment("Repository", `已在 ${repo.name} 创建文件：${fileName}`, "suggestion", `${repo.id}/${fileName}`);
  return true;
}

export function openAutoCodeWorkspace(repoId, fileName) {
  if (repoId) flowState.activeRepoId = repoId;
  if (fileName) flowState.activeFileName = fileName;
  switchView("community");
  switchOpenWorldPanel("codePanel");
  renderCommunity();
}

export function templateForNewRepoFile(fileName, kind, purpose, agentId) {
  const agentName = agentById(agentId)?.name || agentId || "Agent";
  const note = purpose || "TODO: 描述这个文件的职责。";
  const ext = fileName.split(".").pop()?.toLowerCase() || "";
  if (kind === "doc" || ext === "md") {
    return [`# ${fileName}`, "", `> 负责人：${agentName}`, "", "## 用途", note, "", "## 待办", "- [ ] 补充详细说明", "- [ ] 关联任务或验收标准"];
  }
  if (kind === "test" || fileName.includes("test") || fileName.includes("spec")) {
    if (ext === "py") {
      return [`\"\"\"${note}\"\"\"`, "", "", "def test_placeholder():", "    assert True"];
    }
    return [`// ${note}`, `// Owner: ${agentName}`, "", "describe(\"new file\", () => {", "  it(\"has a placeholder test\", () => {", "    expect(true).toBe(true);", "  });", "});"];
  }
  if (kind === "config" || ["json", "yaml", "yml", "toml"].includes(ext)) {
    if (ext === "json") return ["{", `  \"owner\": \"${agentName}\",`, `  \"purpose\": \"${note.replace(/"/g, "\\\"")}\"`, "}"];
    return [`# Owner: ${agentName}`, `# Purpose: ${note}`, "enabled: true"];
  }
  if (ext === "py") {
    return [`\"\"\"${note}\"\"\"`, "", "", "def main():", "    pass", "", "", "if __name__ == \"__main__\":", "    main()"];
  }
  if (["js", "ts", "jsx", "tsx"].includes(ext)) {
    return [`// ${note}`, `// Owner: ${agentName}`, "", "export function run() {", "  return true;", "}"];
  }
  return [`// ${note}`, `// Owner: ${agentName}`, ""];
}

export function createInternalRepoFile(event) {
  event.preventDefault();
  const repo = openWorldRepos.find((item) => item.id === flowState.activeRepoId);
  if (!repo) return;
  const fileName = String(els.repoFileCreateName?.value || "").trim().replace(/\\/g, "/").replace(/^\/+/, "");
  if (!fileName || fileName.includes("..") || fileName.endsWith("/")) {
    addLog("新建文件失败：请填写有效文件路径。", "Repository");
    return;
  }
  if (repo.files[fileName]) {
    addLog(`新建文件失败：${fileName} 已存在。`, "Repository");
    return;
  }
  const kind = els.repoFileCreateKind?.value || "code";
  const agentId = els.repoFileCreateAgent?.value || flowState.selectedAgentId || "frontend";
  const purpose = els.repoFileCreatePurpose?.value.trim() || "";
  const shouldOpenCode = els.repoFileCreateOpen?.checked !== false;
  repo.files[fileName] = templateForNewRepoFile(fileName, kind, purpose, agentId);
  repo.custom = true;
  flowState.activeRepoId = repo.id;
  flowState.activeFileName = fileName;
  saveCustomInternalRepos();
  addLog(`仓库 ${repo.name} 新增文件：${fileName}，交给 ${agentById(agentId)?.name || agentId} 维护`, flowState.currentUser?.display_name || "你");
  els.repoFileCreateForm?.reset();
  if (els.repoFileCreateOpen) els.repoFileCreateOpen.checked = true;
  switchOpenWorldPanel(shouldOpenCode ? "codePanel" : "repositoriesPanel");
  renderCommunity();
}

export function isRepoCodeNearBottom(threshold = 80) {
  if (!els.repoCodeView) return false;
  const remaining = els.repoCodeView.scrollHeight - els.repoCodeView.clientHeight - els.repoCodeView.scrollTop;
  return remaining <= threshold;
}

export function restoreRepoCodeScroll(previousTop, shouldFollow) {
  if (!els.repoCodeView) return;
  if (shouldFollow) {
    els.repoCodeView.scrollTop = els.repoCodeView.scrollHeight;
    return;
  }
  const maxTop = Math.max(0, els.repoCodeView.scrollHeight - els.repoCodeView.clientHeight);
  els.repoCodeView.scrollTop = Math.min(previousTop, maxTop);
}

export function renderIssueItem(issue) {
  const status = issue.status || "open";
  const canDecide = issue.id && !["active", "queued"].includes(status);
  const actionLabel = ["done", "rejected"].includes(status) ? "再次执行" : "选择执行";
  return `
    <div class="issue-item issue-status-${status}">
      <div class="issue-main">
        <strong>${escapeHtml(issue.title || "未命名任务")}</strong>
        <span>${escapeHtml(issue.owner || issue.source || "desktop")} / ${escapeHtml(issue.source || "desktop")} / ${escapeHtml(status)}</span>
      </div>
      ${
        canDecide
          ? `<div class="issue-actions">
              <button type="button" data-issue-execute="${issue.id}">${actionLabel}</button>
              <button type="button" data-issue-reject="${issue.id}">拒绝执行</button>
            </div>`
          : status === "rejected"
            ? '<em>已驳回</em>'
            : '<em>已进入队列</em>'
      }
    </div>
  `;
}

export function describeIssueFromKeywords() {
  const keywords = els.issueKeywordInput?.value.trim() || "";
  const file = els.issueFileInput?.files?.[0];
  const owner = els.issueAgentSelect?.value || "master";
  const agentName = agentById(owner)?.name || "前端 Agent";
  const normalized = keywords || "补充当前系统功能";
  const fileText = file ? `\n关联文件：${file.name}，需要 Agent 阅读文件上下文后再执行。` : "";
  const description = [
    `任务目标：根据关键词「${normalized}」整理并实现需求。`,
    `执行 Agent：${agentName}。`,
    "执行要求：先判断前后端/测试/审查归属，再写入可运行代码；不能让当前页面报错。",
    "验收标准：功能可进入任务队列，Agent 执行后能在源文明代码区看到产物，并进入 Review。",
    fileText,
  ]
    .filter(Boolean)
    .join("\n");
  if (els.issueDescriptionInput) els.issueDescriptionInput.value = description;
  return description;
}

export async function submitManualIssue(event) {
  event.preventDefault();
  if (!requireDeveloperLogin()) return;
  const description = els.issueDescriptionInput?.value.trim() || describeIssueFromKeywords();
  const keywords = els.issueKeywordInput?.value.trim() || "手动任务";
  const owner = els.issueAgentSelect?.value || "master";
  const title = `${agentById(owner)?.id || owner} ${keywords}`.trim();
  const file = els.issueFileInput?.files?.[0];
  const finalTitle = file ? `${title} / file:${file.name}` : title;
  manualIssues.unshift({
    title: finalTitle,
    status: "queued",
    source: "manual",
    owner: agentById(owner)?.name || owner,
  });
  pushComment("任务生成器", description, "issue", "manual-issue");
  await createTask(description || finalTitle, owner);
  if (els.issueKeywordInput) els.issueKeywordInput.value = "";
  if (els.issueDescriptionInput) els.issueDescriptionInput.value = "";
  if (els.issueFileInput) els.issueFileInput.value = "";
  renderCommunity();
}

export function bindIssueActions() {
  document.querySelectorAll("[data-issue-execute]").forEach((button) => {
    button.addEventListener("click", () => executeIssue(Number(button.dataset.issueExecute), button));
  });
  document.querySelectorAll("[data-issue-reject]").forEach((button) => {
    button.addEventListener("click", () => rejectIssue(Number(button.dataset.issueReject)));
  });
}

export function codeKey(repoId = flowState.activeRepoId, fileName = flowState.activeFileName) {
  return `${repoId}/${fileName}`;
}

export function codeForActiveFile(repo, fileName) {
  const override = generatedCodeOverrides[codeKey(repo.id, fileName)];
  if (override) return override;

  const base = repo.files[fileName] || [];
  const taskLines = flowState.tasks
    .filter((task) => task.status !== "done")
    .slice(-4)
    .map((task) => `// task: ${task.title} | owner=${task.owner} | source=${task.source || "desktop"}`);

  if (!taskLines.length) return base;
  return [...base, "", "// 自动任务上下文", ...taskLines];
}

export function renderCodeLines(lines, fileName = "") {
  const language = fileName.endsWith(".py") ? "python" : fileName.endsWith(".js") ? "javascript" : "plain";
  const activeKey = codeKey(flowState.activeRepoId, flowState.activeFileName);
  return normalizeDisplayLines(lines, fileName)
    .map((line, index) => {
      const lineNumber = String(index + 1).padStart(2, "0");
      const streaming = flowState.streamingCodeKey === activeKey && flowState.streamingCodeLineIndex === index;
      return `<div class="code-line ${streaming ? "streaming" : ""}"><span class="code-line-number">${lineNumber}</span><span class="code-line-source">${highlightCode(line, language)}</span></div>`;
    })
    .join("");
}

export function highlightCode(line, language) {
  const text = normalizeDisplayText(line);
  if (!text) return "&nbsp;";
  const tokenPattern = /(\/\/.*|#.*|"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|\b\d+(?:\.\d+)?\b|\b[A-Za-z_][\w]*\b)/g;
  const pythonKeywords = new Set(["from", "import", "class", "def", "return", "with", "as", "if", "else", "elif", "for", "while", "try", "except", "None", "True", "False", "async", "await", "in", "and", "or", "not"]);
  const jsKeywords = new Set(["const", "let", "var", "function", "return", "if", "else", "for", "while", "await", "async", "import", "from", "export", "class", "new", "true", "false", "null"]);
  const keywords = language === "python" ? pythonKeywords : jsKeywords;
  const symbols = new Set(["self", "app", "runtime", "task", "owner", "status", "title", "source", "client", "response", "payload"]);
  let cursor = 0;
  let html = "";
  for (const match of text.matchAll(tokenPattern)) {
    const token = match[0];
    const index = match.index || 0;
    html += escapeHtml(text.slice(cursor, index));
    let className = "";
    if (token.startsWith("//") || token.startsWith("#")) className = "tok-comment";
    else if (token.startsWith("\"") || token.startsWith("'")) className = "tok-string";
    else if (/^\d/.test(token)) className = "tok-number";
    else if (keywords.has(token)) className = "tok-keyword";
    else if (symbols.has(token)) className = "tok-symbol";
    html += className ? `<span class="${className}">${escapeHtml(token)}</span>` : escapeHtml(token);
    cursor = index + token.length;
    if (className === "tok-comment") break;
  }
  html += escapeHtml(text.slice(cursor));
  return html || "&nbsp;";
}

export function summarizeFilePreview(lines, fileName = "") {
  const previewLines = normalizeDisplayLines(lines || [], fileName).filter((line) => String(line).trim()).slice(0, 2);
  return previewLines.join(" / ") || "空文件";
}

export function normalizeDisplayLines(lines, fileName = "") {
  const source = Array.isArray(lines) ? lines : String(lines || "").split("\n");
  return source.map((line) => normalizeDisplayText(line, fileName));
}

export function normalizeDisplayText(value, fileName = "") {
  const text = String(value ?? "");
  if (!text) return "";
  const repaired = repairLatin1Mojibake(text);
  if (!looksLikeBrokenEncoding(repaired)) return repaired;
  if (isMarkdownLikeFile(fileName) && countBrokenEncodingChars(repaired) >= 2) return encodingFallbackText(fileName);
  const cleaned = repaired.replace(/[\uFFFD\u25A1]+/g, "").replace(/\s{2,}/g, " ").trim();
  if (cleaned && !looksLikeBrokenEncoding(cleaned)) return cleaned;
  return encodingFallbackText(fileName);
}

export function looksLikeBrokenEncoding(text) {
  const value = String(text || "");
  if (!value) return false;
  const brokenChars = countBrokenEncodingChars(value);
  if (brokenChars >= 2) return true;
  return brokenChars > 0 && brokenChars / Math.max(value.length, 1) > 0.02;
}

export function countBrokenEncodingChars(text) {
  return (String(text || "").match(/[\uFFFD\u25A1]/g) || []).length;
}

export function isMarkdownLikeFile(fileName = "") {
  return /\.(md|markdown|txt)$/i.test(fileName);
}

export function encodingFallbackText(fileName = "") {
  return isMarkdownLikeFile(fileName)
    ? "中文内容编码异常，已隐藏乱码；请重新生成或保存为 UTF-8。"
    : "内容编码异常，已隐藏乱码。";
}

export function repairLatin1Mojibake(text) {
  const value = String(text || "");
  if (!/[ÃÂâ]/.test(value)) return value;
  try {
    const bytes = Uint8Array.from([...value].map((char) => char.charCodeAt(0) & 0xff));
    const decoded = new TextDecoder("utf-8", { fatal: false }).decode(bytes);
    return scoreBrokenEncoding(decoded) <= scoreBrokenEncoding(value) ? decoded : value;
  } catch {
    return value;
  }
}

export function scoreBrokenEncoding(text) {
  const value = String(text || "");
  return (value.match(/[\uFFFD\u25A1ÃÂâ]/g) || []).length;
}

export function openInternalRepoCreateForm() {
  if (!els.repoCreateForm) return;
  switchOpenWorldPanel("repoCreatePanel");
  els.repoCreateName?.focus();
}

export function syncRepoCreateTypeDefaults() {
  const type = els.repoCreateType?.value || "fullstack";
  if (type === "frontend" && els.repoCreateBackendLang) els.repoCreateBackendLang.value = "None";
  if (type === "backend" && els.repoCreateFrontendLang) els.repoCreateFrontendLang.value = "None";
  if (type === "connector" && els.repoCreateFrontendLang) els.repoCreateFrontendLang.value = "None";
  if (["fullstack", "plugin"].includes(type) && els.repoCreateFrontendLang?.value === "None") els.repoCreateFrontendLang.value = "Vue 3";
  if (["fullstack", "plugin", "connector"].includes(type) && els.repoCreateBackendLang?.value === "None") els.repoCreateBackendLang.value = "Python / FastAPI";
}

export function openInternalRepoFileCreateForm(repoId = flowState.activeRepoId) {
  const repo = openWorldRepos.find((item) => item.id === repoId) || openWorldRepos.find((item) => item.id === flowState.activeRepoId) || openWorldRepos[0];
  if (!repo || !els.repoFileCreateForm) return;
  flowState.activeRepoId = repo.id;
  if (els.repoFileCreateCrumb) els.repoFileCreateCrumb.textContent = `内部仓库 / ${repo.name} / 新建文件`;
  if (els.repoFileCreateRepoName) els.repoFileCreateRepoName.textContent = repo.name;
  if (els.repoFileCreateAgent) els.repoFileCreateAgent.value = flowState.selectedAgentId || "frontend";
  switchOpenWorldPanel("repoFileCreatePanel");
  els.repoFileCreateName?.focus();
}
