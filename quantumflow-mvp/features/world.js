import { flowState, openWorldRepos, workspaceTasks } from "./state.js";
import { els } from "./dom.js";
import { renderWorkspace, renderPublicChat, renderPublicWorldOnline, switchAdminPanel } from "./admin.js";
import { switchView } from "./navigation.js";
import { loadBotMessages, loadOutbox, loadPatchHistory, loadTaskLogs, loadIssues } from "./activity.js";
import { closeAllToolWindows } from "./connectors.js";
import { loadProjectRooms } from "./rooms.js";
import { openDeliveryRuntimeEnvironment } from "./preview.js";
import { submitQuickTask } from "./tools.js";

const get = id => document.getElementById(id);
const statuses = {active:"执行中", pending:"排队中", blocked:"阻塞",done:"已归档"};
let runs = [];
let focus = null;

function row(title, meta, action, value) {
  const item = document.createElement(action ? "button" : "article");
  item.className = "suite-row";
  if (action) item.dataset[action] = value;
  const label = document.createElement("strong");
  label.textContent = title;
  const detail = document.createElement("span");
  detail.textContent = meta;
  item.append(label,detail);
  return item;
}

function list(id, items, empty) {
  get(id)?.replaceChildren(...(items.length ? items : [row(empty,"")]));
}

export function renderCaptainVotes() {
  for (const id of ["captainVoteList","captainVoteInlineList"]) {
    const events = focus?.events.filter(e => /^(peer_|review_|revision|verification_|blocked|collab_done)/.test(e.type)) || [];
    list(id,events.map(e => row(focus.names.get(e.agent_id) || e.agent_id,e.message)), "此任务暂无审查和验证记录");
  }
  if (els.captainInlineName) els.captainInlineName.textContent = focus?.task?.title || "等待任务";
}

function renderHub() {
  const summary = task => row(task.title, "#" + task.id.slice(-7) + " · " + (statuses[task.status] || task.status) + " ↗","runId",task.id);
  list("adminRunList", runs.slice(0,4).map(summary), "暂无团队任务");
  if (flowState.currentView !== "openSourceWorld") return;
  list("hubRuns", runs.slice(0,12).map(summary), "暂无任务，提交需求后可在这里跟踪");
  list("hubRepos", openWorldRepos.map(r => row(r.name, (r.lang || "项目") + " · " + Object.keys(r.files || {}).length + " 个文件 ↗","hubRepo",r.id)), "没有仓库");
  list("hubIssues",flowState.externalIssues.map(i => row(i.title, i.status,"hub","issuesPanel")), "没有待处理议题");
  list("hubPackages", flowState.projectDeliveries.map(d => row(d.title, d.last_test_status || d.status,"package",d.id)), "暂无交付记录");
  list("hubAudit",runs.map(t => {
    const events = t.events || [];
    const files = events.filter(e => e.output).length;
    const warnings = events.filter(e => /blocked|skipped|unavailable|revision/.test(e.type)).length;
    return row(t.title,files + " 次产出 · " + warnings + " 条需关注 · 查看交接 ↗","auditId",t.id);
  }), "没有可复盘的任务");
}

export function bindHub() {
  document.addEventListener("teamtrace", event => {
    focus = event.detail;
    runs = focus.runs;
    workspaceTasks.splice(0,workspaceTasks.length,...runs);
    renderWorkspace();
    renderHub();
    renderCaptainVotes();
  });
  document.addEventListener("click",event => {
    const button = event.target.closest("[data-run-id],[data-audit-id]");
    if (!button) return;
    const picker = get("runChoice");
    picker.value = button.dataset.runId || button.dataset.auditId;
    if (!picker.value) return;
    picker.dispatchEvent(new Event("change"));
    switchView("warRoom");
    document.querySelector(button.dataset.auditId ? "[data-board=history]" : "[data-board=work]").click();
  });
  get("hubRequest").onsubmit = async event => {
    event.preventDefault();
    const form = event.currentTarget;
    const input = get("oswComposeInput");
    if (await submitQuickTask(input.value, {form})) {
      input.value = "";
      get("goBoard").click();
    } else form.querySelector("output").textContent = "提交失败，请检查需求和连接";
  };
}

export function handleOpenSourceClick(event) {
  const button = event.target.closest("button");
  if (!button) return;
  const data = button.dataset;
  if (data.oswPanelTarget) switchOpenSourcePanel(data.oswPanelTarget);
  if (data.hub) switchView("community",{worldPanel:data.hub});
  if (data.package) openDeliveryRuntimeEnvironment(data.package);
  if (data.hubRepo) {
    const repo = openWorldRepos.find(r => r.id === data.hubRepo);
    if (!repo) return;
    flowState.activeRepoId = repo.id;
    flowState.activeFileName = Object.keys(repo.files)[0];
    get("fileQuery").value = "";
    switchView("community",{worldPanel:"codePanel"});
  }
}

export function switchOpenWorldPanel(panelId) {
  closeAllToolWindows();
  document.querySelectorAll(".open-world-content-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === panelId);
  });
  document.querySelectorAll("[data-world-panel-target]").forEach((button) => {
    const active = button.dataset.worldPanelTarget === panelId;
    button.classList.toggle("active", active);
    button.setAttribute("aria-selected", active ? "true" : "false");
    if (active && button.closest(".open-world-actions")) {
      button.scrollIntoView({ block: "nearest", inline: "center" });
    }
  });
  if (panelId === "recordsPanel") loadPatchHistory();
  if (panelId === "taskLogsPanel") loadTaskLogs();
  if (panelId === "notificationsPanel") loadOutbox();
  if (panelId === "botPanel") loadBotMessages();
  if (panelId === "publicChatPanel") renderPublicChat();
  if (panelId === "governancePanel") renderCaptainVotes();
}

export function switchOpenSourcePanel(panelId = "oswDashboardPanel") {
  const target = document.getElementById(panelId) ? panelId : "oswDashboardPanel";
  document.querySelectorAll(".osw-page-panel").forEach((panel) => {
    panel.classList.toggle("active", panel.id === target);
  });
  document.querySelectorAll("[data-osw-panel-target]").forEach((button) => {
    button.classList.toggle("active", button.dataset.oswPanelTarget === target);
  });
  if (target === "oswChatPanel") renderPublicChat();
  renderPublicWorldOnline();
  if (target === "oswJoinProjectPanel") loadProjectRooms();
  if (target === "oswIssuesPanel") loadIssues().then(renderHub);
  renderHub();
}

export function openRuntimeFeature(button) {
  const targetView = button.dataset.runtimeOpenView || "warRoom";
  const worldPanel = button.dataset.runtimeWorldPanel;
  const oswPanel = button.dataset.runtimeOswPanel;
  const adminPanel = button.dataset.runtimeAdminPanel;
  switchView(targetView);
  window.setTimeout(() => {
    if (worldPanel) switchOpenWorldPanel(worldPanel);
    if (oswPanel) switchOpenSourcePanel(oswPanel);
    if (adminPanel) switchAdminPanel(adminPanel);
  }, 0);
}
