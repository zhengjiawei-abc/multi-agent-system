import { activeConnection } from "./access.js";
import { authHeaders } from "./identity.js";
import { activePolicy } from "./standards.js";
import { agents, deliveryTestStates, flowState } from "./state.js";
import { els } from "./dom.js";
import { closeAgentQuickPanel, directedOwnersText, focusAgentCodeTarget, openAgentQuickPanel, openReviewerDispatchPanel, renderAgents, statusLabel } from "./agents.js";
import { getActiveRuntimeDelivery, openDeliveryRuntimeEnvironment, openProjectDeliveryRuntime, renderRuntimeEnvironment } from "./preview.js";
import { renderCommunity } from "./repositories.js";
import { switchOpenWorldPanel } from "./world.js";
import { selectAutoAgent } from "./editor.js";
import { addLog, agentById } from "./dashboard.js";
import { applySnapshot } from "./snapshot.js";
import { runTask } from "./offline-workflow.js";
import { isAgentBusy } from "./handoff.js";
import { renderAll, switchView } from "./navigation.js";
import { escapeHtml } from "./desktop.js";

export function renderAgentStrip() {
  els.agentStrip.innerHTML = agents
    .map(
      (agent) => `
      <button class="agent-chip" data-agent="${agent.id}">
        <span class="chip-avatar" style="background:${agent.color}"></span>
        <span class="chip-text">
          <strong>${agent.name} / ${agent.role}</strong>
          <span>${statusLabel(agent.status)}${flowState.selectedAgentId === agent.id ? " / 当前选中" : ""}</span>
        </span>
      </button>
    `,
    )
    .join("");
  document.querySelectorAll(".agent-chip").forEach((node) => {
    node.addEventListener("click", () => {
      flowState.selectedAgentId = node.dataset.agent;
      renderAgents();
      renderAgentStrip();
    });
  });
}

export function renderTasks(refreshViews = true) {
  els.taskCount.textContent = String(flowState.tasks.length);
  if (!flowState.tasks.length) {
    els.taskList.innerHTML = `
      <div class="task-empty">
        <strong>暂无排队任务</strong>
        <span>提交需求后，这里会显示任务进度。</span>
      </div>
    `;
    bindProjectDeliveryActions();
    if (refreshViews) { renderRuntimeEnvironment(); renderCommunity(); }
    return;
  }
  els.taskList.innerHTML = flowState.tasks
    .map(
      (task, index) => `
      <div class="task-item ${task.status} ${index === flowState.currentTaskIndex ? "active" : ""}" data-task="${index}">
        <strong>${escapeHtml(task.title)}</strong>
        <div class="task-meta">
          <span>${agentById(task.owner).name} / ${escapeHtml(task.source || "desktop")}</span>
          <span>${escapeHtml(statusLabel(task.status) || task.status)}</span>
        </div>
        ${
          task.requirementDoc
            ? `<div class="task-requirement-chip"><span>${escapeHtml(task.requirementDoc.id)}</span><em>${escapeHtml(task.reviewerIntake ? `交给代码负责人 / ${directedOwnersText(task.suggestedOwners)}` : `按技术书执行 / ${agentById(task.owner)?.name || task.owner}`)}</em></div>`
            : ""
        }
        ${
          task.reviewerIntake && task.status === "pending"
            ? `<button class="task-inline-action" type="button" data-reviewer-quick-run="${escapeHtml(task.localWorkflowId || task.id)}">接收执行</button>`
            : ""
        }
      </div>
    `,
    )
    .join("");
  document.querySelectorAll(".task-item").forEach((node) => {
    node.addEventListener("click", () => openTaskFromQueue(Number(node.dataset.task)));
  });
  bindProjectDeliveryActions();
  if (refreshViews) { renderRuntimeEnvironment(); renderCommunity(); }
}

export function openTaskFromQueue(index) {
  const task = flowState.tasks[index];
  if (!task) return;
  if (task.backendId && !task.reviewerIntake) {
    const choice = document.getElementById("runChoice");
    if ([...choice.options].some(o => o.value === task.backendId)) {
      choice.value = task.backendId;
      choice.dispatchEvent(new Event("change"));
      document.getElementById("goBoard").click();
      return;
    }
  }
  const owner = agentById(task.owner);
  if (!owner) return;
  flowState.selectedAgentId = owner.id;
  if (task.reviewerIntake) {
    flowState.selectedReviewerIntakeKey = String(task.localWorkflowId || task.id);
    openReviewerDispatchPanel(agentById("reviewer"));
    return;
  }
  if (task.status === "assigned" || task.status === "pending") {
    focusAgentCodeTarget(owner.id, task.workflowTitle || task.title || "");
    switchView("community");
    switchOpenWorldPanel("codePanel");
    return;
  }
  if (task.status === "active" || task.status === "review") {
    focusAgentCodeTarget(owner.id, task.workflowTitle || task.title || "");
    switchView("community");
    switchOpenWorldPanel("codePanel");
    return;
  }
  openAgentQuickPanel(owner);
}

export function bindProjectDeliveryActions() {
  document.querySelectorAll("[data-test-delivery]").forEach((button) => {
    if (button.dataset.boundDeliveryAction === "1") return;
    button.dataset.boundDeliveryAction = "1";
    button.addEventListener("click", () => openDeliveryRuntimeEnvironment(button.dataset.testDelivery));
  });
  document.querySelectorAll("[data-open-delivery]").forEach((button) => {
    if (button.dataset.boundDeliveryAction === "1") return;
    button.dataset.boundDeliveryAction = "1";
    button.addEventListener("click", () => openProjectDeliveryRuntime(button.dataset.openDelivery));
  });
}

export function renderProjectDeliveryCards() {
  if (!flowState.projectDeliveries.length) return "";
  return `
    <div class="project-delivery-list">
      ${flowState.projectDeliveries
        .slice(0, 4)
        .map(
          (delivery) => {
            const testState = deliveryTestStates[delivery.id] || delivery.last_test_status || "";
            const testText = "Agent 测试";
            const testClass = testState ? ` ${testState}` : "";
            const testOutput = deliveryTestStates[`${delivery.id}:output`] || delivery.last_test_output || "";
            const runtimeUrl = deliveryTestStates[`${delivery.id}:url`] || delivery.runtime_url || "";
            return `
        <article class="project-delivery-card${String(delivery.id) === String(getActiveRuntimeDelivery()?.id || "") ? " active" : ""}">
          <div>
            <strong>${escapeHtml(delivery.title || "已完成项目")}</strong>
            <span>${escapeHtml(delivery.validation || "项目已通过基础校验")}</span>
            <em>${escapeHtml(runtimeUrl || (delivery.last_test_at ? `测试：${delivery.last_test_status} / ${delivery.last_test_at}` : delivery.created_at || ""))}</em>
            ${testOutput ? `<small>${escapeHtml(testOutput).slice(0, 180)}</small>` : ""}
          </div>
          <div class="project-delivery-actions">
            <button type="button" class="delivery-test-button${testClass}" data-test-delivery="${escapeHtml(delivery.id)}">${escapeHtml(testText)}</button>
            <button type="button" class="delivery-open-button" data-open-delivery="${escapeHtml(delivery.id)}">打开网页</button>
            ${delivery.status === "failed" || delivery.last_test_status === "failed" ? "<span>验证未通过</span>" : `<a href="${escapeHtml(delivery.download_url || `/api/project-deliveries/${delivery.id}/download`)}" download>下载项目安装包</a>`}
          </div>
        </article>
      `;
          },
        )
        .join("")}
    </div>
  `;
}

export function renderAutoAgentMonitor() {
  if (!els.autoAgentMonitor) return;
  const selected = els.autoCodeOwner?.value || "frontend";
  const monitorAgents = ["frontend", "backend", "tester", "reviewer"];
  els.autoAgentMonitor.innerHTML = monitorAgents
    .map((id) => {
      const agent = agentById(id);
      if (!agent) return "";
      const ownedTasks = flowState.tasks.filter((task) => task.owner === id && !["done", "delivery", "packaged", "delivered"].includes(task.status));
      const current = ownedTasks.find((task) => ["active", "blocked", "review"].includes(task.status)) || ownedTasks[0];
      const busy = isAgentBusy(id);
      return `
        <button class="auto-agent-load ${selected === id ? "selected" : ""} ${busy ? "busy" : "free"}" type="button" data-auto-agent-monitor="${id}">
          <span class="load-dot" style="--agent-color:${escapeHtml(agent.color)}"></span>
          <strong>${escapeHtml(agent.name)}</strong>
          <em>${escapeHtml(statusLabel(agent.status))} / ${ownedTasks.length} 个任务</em>
          <small>${escapeHtml(current?.workflowTitle || current?.title || "暂无当前任务")}</small>
        </button>
      `;
    })
    .join("");
  document.querySelectorAll("[data-auto-agent-monitor]").forEach((button) => {
    button.addEventListener("click", () => {
      const id = button.dataset.autoAgentMonitor;
      selectAutoAgent(id);
    });
  });
}

export function resetAll() {
  // Reset the viewport only. Never send a server reset for a view action.
  flowState.selectedAgentId = "master";
  document.getElementById("room")?.scrollTo(0, 0);
  closeAgentQuickPanel();
  renderAll();
}

export async function clearTaskQueue() {
  if (!flowState.tasks.length) return;
  if (flowState.tasks.some(t => t.status === "active")) {
    addLog("有任务正在执行，请等待完成后再清空队列。");
    return;
  }
  if (!window.confirm("清空待办与阻塞任务？已交付的项目会保留。")) return;
  els.clearTasksBtn.disabled = true;
  try {
    if (location.protocol === "file:") {
      flowState.tasks = [];
      renderAll();
      return;
    }
    const response = await fetch("/api/tasks/clear", {method:"POST"});
    if (!response.ok) throw new Error(response.status === 409 ? "任务已经开始执行" : "HTTP " + response.status);
    const data = await response.json();
    applySnapshot(data.snapshot);
    addLog("已清空 " + data.cleared + " 条任务，交付记录已保留。");
  } catch (error) {
    addLog("清空队列失败：" + error.message);
  } finally {
    els.clearTasksBtn.disabled = false;
  }
}

export async function createTask(title, ownerId, options = {}) {
  if (!title.trim()) return;

  if (flowState.backendConnected) {
    const response = await fetch("/api/tasks", {
      method: "POST",
      headers: { ...authHeaders(), "Content-Type": "application/json" },
      body: JSON.stringify({ title, owner_id: ownerId, source: options.source || "desktop" , connection: activeConnection(), review_policy: activePolicy() }),
    });
    if (!response.ok) {
      addLog((await response.json()).detail || "提交失败", "System");
      return;
    }
    if (!flowState.paused && flowState.socket) {
      flowState.socket.send(JSON.stringify({ command: "dispatch_next" }));
    }
    return;
  }

  const fallbackStation = {
    master: [745, 58],
    frontend: [260, 176],
    backend: [1230, 176],
    tester: [1230, 438],
    reviewer: [260, 438],
  }[ownerId];
  flowState.tasks.push({
    id: flowState.tasks.length + 1,
    title,
    owner: ownerId,
    station: fallbackStation,
    status: "pending",
    source: options.source || "local",
    requiresReview: Boolean(options.singleAgent),
  });
  addLog(`新增本地任务：${title}`, agentById(ownerId).name);
  renderAll();
  if (!flowState.paused && flowState.tasks.every((task) => task.status !== "active" && task.status !== "blocked")) {
    const pendingIndex = flowState.tasks.findIndex((task) => task.status === "pending");
    if (pendingIndex >= 0) {
      window.setTimeout(() => runTask(pendingIndex), 120);
    }
  }
}
