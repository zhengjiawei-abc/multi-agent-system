import { agents, flowState } from "./state.js";
import { els } from "./dom.js";
import { renderAgents } from "./agents.js";
import { renderAgentStrip } from "./queue.js";
import { escapeHtml } from "./desktop.js";

export function agentById(id) {
  return agents.find((agent) => agent.id === id);
}

export function setAgent(id, patch) {
  Object.assign(agentById(id), patch);
  renderAgents();
  renderAgentStrip();
}

export function addLog(message, who = "System", createdAt = Date.now()) {
  const time = new Date(createdAt).toLocaleTimeString("zh-CN", { hour12: false });
  const line = document.createElement("div");
  line.className = "log-line";
  line.innerHTML = `[${time}] <b>${escapeHtml(who)}</b> ${escapeHtml(message)}`;
  els.log.prepend(line);
}

export function renderPeerExchange() {
  const panel = document.querySelector(".peer-exchange");
  if (!panel) return;
  const labels = { checking: "互审中", pass: "初稿一致", revise: "初稿需修订", unavailable: "未获结论" };
  const notes = [];
  for (const role of ["frontend", "backend"]) {
    const sender = agentById(role);
    const feedback = sender?.peerFeedback;
    const link = document.querySelector(`.mesh-links [data-peer="${role}"]`);
    if (link) {
      link.classList.toggle("live", feedback?.state === "checking");
      link.style.stroke = sender?.color || "";
    }
    if (!feedback || !Object.hasOwn(labels, feedback.state)) continue;
    const target = agentById(feedback.target);
    if (!target) continue;
    notes.push(`<article class="peer-note ${feedback.state}" style="--peer-color:${escapeHtml(sender.color)}">
      <b>${labels[feedback.state]}</b>
      <strong>${escapeHtml(sender.name)} → ${escapeHtml(target.name)}</strong>
      <p>${escapeHtml(feedback.message)}</p>
    </article>`);
  }
  const content = notes.join("");
  if (panel.dataset.rendered !== content) {
    panel.innerHTML = content;
    panel.dataset.rendered = content;
  }
  panel.hidden = !notes.length;
}

export function renderTeamFlow() {
  const core = document.querySelector(".mesh-core");
  if (!core) return null;
  const busy = agents.filter((agent) => agent.status === "working");
  const active = flowState.tasks.find((task) => task.status === "active");
  const team = agents.filter((agent) => active && agent.currentTaskId === active.backendId && agent.activity);
  const blocked = !active && flowState.tasks.some((task) => task.status === "blocked");
  const delivered = !active && !blocked && agentById("master")?.status === "done" && agentById("master")?.activity && !flowState.tasks.length;
  const names = busy.map((agent) => agent.name).join(" + ");
  const checking = team.some((agent) => agent.peerFeedback?.state === "checking");
  core.querySelector("#meshBusy").textContent = `${busy.length} 执行中`;
  core.querySelector("strong").textContent = blocked ? "协作阻塞" : delivered ? "已验证交付" :
    checking ? "前后端互审" : busy.length > 1 ? "并行协作" : busy.length ? names : "等待分工";
  core.querySelector("p").textContent = blocked ? "查看事件流中的阻塞原因" :
    delivered ? agentById("reviewer").activity : checking ? "核对接口路径、参数和返回字段" : busy.length > 1 ? names :
    busy[0]?.activity || active?.title || "分工 → 开发 → 测试 → 审查 → 验证";
  document.querySelectorAll(".mesh-links [data-role]").forEach((link) => {
    const agent = agentById(link.dataset.role);
    const live = agent?.status === "working" && !checking;
    link.style.animationPlayState = live ? "running" : "paused";
    link.style.stroke = live ? agent.color : "";
    link.style.opacity = live ? "1" : "0.32";
    link.style.strokeWidth = live ? "3" : "1.5";
  });
  if (!team.length) return blocked ? 0 : null;
  const finished = team.filter((agent) => agent.status === "done" || agent.peerFeedback).length;
  const verifying = busy.some((agent) => agent.id === "master") && busy.some((agent) => agent.id === "tester");
  return Math.round(100 * (verifying ? 5 : finished) / 6);
}

export function updateMetrics() {
  renderPeerExchange();
  const done = Number(flowState.backendQueueStats.completed_total || flowState.tasks.filter((task) => task.status === "done").length);
  const active = flowState.tasks.filter((task) => task.status === "active").length;
  const blocked = flowState.tasks.filter((task) => task.status === "blocked").length;
  const runningTotal = Number(flowState.backendQueueStats.running_total ?? flowState.tasks.length);
  const visibleTotal = Math.max(runningTotal, flowState.tasks.length);
  const percent = renderTeamFlow() ?? (visibleTotal === 0 ? (done > 0 ? 100 : 0) : Math.round(active / visibleTotal * 100));

  els.taskMetric.textContent = String(visibleTotal);
  els.runningCount.textContent = String(agents.filter((agent) => agent.status === "working").length);
  els.blockedMetric.textContent = String(blocked);
  els.progressBar.style.width = `${percent}%`;
  els.progressText.textContent = `${percent}%`;
  els.queueBoard.textContent = `${flowState.backendQueueStats.pending ?? Math.max(flowState.tasks.length - active, 0)} pending`;
}
