import { flowState } from "./state.js";
import { els } from "./dom.js";
import { generateMasterRequirementDoc, openReviewerDispatchPanel, recordMasterTaskHistory, stationForOwner, statusLabel } from "./agents.js";
import { pushComment } from "./chat.js";
import { analyzeRequirementText, renderRequirementReview } from "./requirements.js";
import { addLog, agentById, setAgent } from "./dashboard.js";
import { renderAll } from "./navigation.js";
import { escapeHtml } from "./desktop.js";

export function isAgentBusy(agentId) {
  const agent = agentById(agentId);
  const busyAgentState = ["walking", "working", "blocked"].includes(agent?.status);
  const busyTaskState = flowState.tasks.some((task) => task.owner === agentId && ["active", "blocked", "assigned", "pending", "review"].includes(task.status));
  return busyAgentState || busyTaskState;
}

export function agentLoadCount(agentId) {
  return flowState.tasks.filter((task) => task.owner === agentId && !["done", "delivery", "packaged"].includes(task.status)).length;
}

export function masterHandoffSnapshot(preferredOwner = "master") {
  const coreOwners = ["frontend", "backend", "tester"];
  const rows = coreOwners.map((id) => {
    const agent = agentById(id);
    const busy = isAgentBusy(id);
    return {
      id,
      name: agent?.name || id,
      role: agent?.role || "Agent",
      status: agent?.status || "idle",
      busy,
      load: agentLoadCount(id),
    };
  });
  const freeRows = rows.filter((item) => !item.busy);
  const requestedOwners = coreOwners.includes(preferredOwner) ? [preferredOwner] : coreOwners;
  const targetRows = rows.filter((item) => requestedOwners.includes(item.id) && !item.busy);
  const reviewerBusy = isAgentBusy("reviewer");
  return {
    rows,
    freeRows,
    reviewerBusy,
    requestedOwners,
    targetRows,
    canAccept: targetRows.length > 0 && !reviewerBusy,
    targetOwners: targetRows.map((item) => item.id),
    targetOwner: "reviewer",
  };
}

export function requestMasterTaskHandoff(title, preferredOwner = "master", requirementReview = null) {
  const cleanTitle = title.trim();
  if (!cleanTitle) return;
  const snapshot = masterHandoffSnapshot(preferredOwner);
  flowState.pendingMasterHandoff = {
    id: `handoff-${Date.now().toString(36)}`,
    title: cleanTitle,
    requirementReview,
    preferredOwner,
    targetOwner: "reviewer",
    targetOwners: snapshot.targetOwners,
    canAccept: snapshot.canAccept,
  };
  renderMasterHandoffDialog();
}

export function currentMasterHandoffSnapshot() {
  const snapshot = masterHandoffSnapshot(flowState.pendingMasterHandoff?.preferredOwner || "master");
  if (!flowState.pendingMasterHandoff) return snapshot;
  const selectedOwners = Array.isArray(flowState.pendingMasterHandoff.targetOwners) && flowState.pendingMasterHandoff.targetOwners.length
    ? flowState.pendingMasterHandoff.targetOwners.filter((id) => snapshot.freeRows.some((item) => item.id === id))
    : snapshot.targetOwners;
  snapshot.selectedOwners = selectedOwners;
  snapshot.selectedRows = snapshot.rows.filter((item) => selectedOwners.includes(item.id));
  snapshot.canAcceptSelection = selectedOwners.length > 0 && !snapshot.reviewerBusy;
  return snapshot;
}

export function renderMasterHandoffDialog(snapshot = currentMasterHandoffSnapshot()) {
  let dialog = document.getElementById("masterHandoffDialog");
  if (!dialog) {
    dialog = document.createElement("section");
    dialog.id = "masterHandoffDialog";
    dialog.className = "master-handoff-dialog";
    dialog.setAttribute("aria-hidden", "true");
    document.body.appendChild(dialog);
  }
  const handoff = flowState.pendingMasterHandoff;
  if (!handoff) return;
  flowState.pendingMasterHandoff.targetOwner = "reviewer";
  flowState.pendingMasterHandoff.targetOwners = snapshot.selectedOwners || snapshot.targetOwners;
  const canSubmit = snapshot.canAcceptSelection ?? snapshot.canAccept;
  const targetName = canSubmit ? "代码审查者" : snapshot.reviewerBusy ? "代码审查者忙碌" : "定向 Agent 忙碌";
  const availableCount = snapshot.freeRows.length;
  const busyCount = snapshot.rows.length - availableCount;
  const selectedIds = new Set(snapshot.selectedOwners || snapshot.targetOwners);
  const selectedNames = (snapshot.selectedRows || snapshot.freeRows).map((item) => item.name).join("、") || "无";
  const review = handoff.requirementReview;
  const commandPreview = canSubmit
    ? `任务交接：${handoff.title}；团队负责人接收后生成需求书/技术书，交给代码负责人按定向目标启动：${selectedNames}。`
    : `任务交接：${handoff.title}；${snapshot.reviewerBusy ? "代码审查者正在处理任务" : "定向执行 Agent 正忙"}，暂不接收。`;
  dialog.innerHTML = `
    <div class="master-handoff-card" role="dialog" aria-modal="true" aria-label="团队负责人任务接收确认">
      <header class="master-handoff-head">
        <div><span>Master 权限确认</span><h3>是否允许团队负责人接收任务、生成技术书，并交给代码负责人？</h3></div>
        <button type="button" data-master-handoff-close title="关闭">×</button>
      </header>
      <div class="master-handoff-body">
        <main class="master-handoff-main">
          <div class="master-command-preview">
            <code>${escapeHtml(commandPreview)}</code>
            <button type="button" title="展开任务详情">展开</button>
          </div>
          ${
            review
              ? `<section class="master-requirement-review">
                  <strong>需求理解审查</strong>
                  <span>置信度 ${escapeHtml(String(review.confidence))}% / ${escapeHtml(review.summary)}</span>
                  <p>${escapeHtml(review.scope)}</p>
                  <ul>${[...review.features, ...review.risks].map((item) => `<li>${escapeHtml(item)}</li>`).join("")}</ul>
                </section>`
              : ""
          }
          <section class="master-load-grid">
            ${snapshot.rows
              .map(
                (item) => {
                  const selected = selectedIds.has(item.id);
                  return `
              <button type="button" class="${item.busy ? "busy" : `free ${selected ? "selected" : ""}`}" data-master-handoff-worker="${escapeHtml(item.id)}" ${item.busy ? "disabled" : ""} aria-pressed="${selected ? "true" : "false"}">
                <strong>${escapeHtml(item.name)}</strong>
                <span>${escapeHtml(item.role)} / ${escapeHtml(statusLabel(item.status))}</span>
                <em>${item.busy ? `忙碌 · ${item.load} 个任务` : selected ? "已选中" : "点击选择"}</em>
              </button>
            `;
                },
              )
              .join("")}
          </section>
          <div class="master-handoff-all">
            <strong>定向执行范围</strong>
            <span>${escapeHtml(selectedNames)}</span>
            <em>可单选、复选或一键全选；代码负责人按当前选择启动执行。</em>
          </div>
          <div class="master-permission-options">
            <button class="selected" type="button" data-master-handoff-accept ${canSubmit ? "" : "disabled"}>
              <span>1.</span><strong>是，团队负责人接收并交给 ${escapeHtml(targetName)}</strong><b>↑↓</b>
            </button>
            <button type="button" data-master-handoff-close>
              <span>2.</span><strong>否，暂不接收这条任务</strong>
            </button>
          </div>
        </main>
      </div>
      <footer class="master-handoff-actions">
        <button type="button" data-master-handoff-close>跳过</button>
        <button type="button" data-master-handoff-accept ${canSubmit ? "" : "disabled"}>${canSubmit ? "提交" : "请选择 Agent"}</button>
      </footer>
    </div>
  `;
  dialog.classList.add("active");
  dialog.setAttribute("aria-hidden", "false");
}

export function renderHandoffPortrait(agent, options = {}) {
  if (!agent) return "";
  const stateText = options.stateText || statusLabel(agent.status) || "待命";
  const classes = ["handoff-portrait", options.featured ? "featured" : "", options.busy ? "busy" : "free"].join(" ");
  return `
    <figure class="${classes}">
      <div class="handoff-avatar" style="--agent-color:${escapeHtml(agent.color)}">
        ${agent.crown ? '<i class="handoff-crown"></i>' : ""}
        <i class="handoff-hair"></i>
        <i class="handoff-head"></i>
        <i class="handoff-eye left"></i>
        <i class="handoff-eye right"></i>
        <i class="handoff-body"></i>
        <i class="handoff-arm left"></i>
        <i class="handoff-arm right"></i>
        <i class="handoff-leg left"></i>
        <i class="handoff-leg right"></i>
      </div>
      <figcaption>
        <strong>${escapeHtml(agent.name)}</strong>
        <span>${escapeHtml(stateText)}</span>
      </figcaption>
    </figure>
  `;
}

export function closeMasterHandoffDialog() {
  const dialog = document.getElementById("masterHandoffDialog");
  dialog?.classList.remove("active");
  dialog?.setAttribute("aria-hidden", "true");
  flowState.pendingMasterHandoff = null;
}

export function selectMasterHandoffOwner(ownerId) {
  if (!flowState.pendingMasterHandoff) return;
  const snapshot = masterHandoffSnapshot(flowState.pendingMasterHandoff.preferredOwner || "master");
  flowState.pendingMasterHandoff.targetOwner = "reviewer";
  const row = snapshot.freeRows.find((item) => item.id === ownerId);
  if (!row) {
    renderMasterHandoffDialog(currentMasterHandoffSnapshot());
    return;
  }
  flowState.pendingMasterHandoff.targetOwners = [ownerId];
  renderMasterHandoffDialog();
}

export function toggleMasterHandoffWorker(workerId) {
  if (!flowState.pendingMasterHandoff) return;
  const snapshot = masterHandoffSnapshot(flowState.pendingMasterHandoff.preferredOwner || "master");
  if (!snapshot.freeRows.some((item) => item.id === workerId)) return;
  const current = new Set((flowState.pendingMasterHandoff.targetOwners || []).filter((id) => snapshot.freeRows.some((item) => item.id === id)));
  if (current.has(workerId) && current.size > 1) current.delete(workerId);
  else if (current.has(workerId) && current.size === 1) current.clear();
  else current.add(workerId);
  flowState.pendingMasterHandoff.targetOwners = [...current];
  renderMasterHandoffDialog();
}

export function openRequirementDrawer() {
  els.requirementDrawer?.classList.add("active");
  els.requirementDrawer?.setAttribute("aria-hidden", "false");
  window.setTimeout(() => els.requirementReaderInput?.focus(), 0);
}

export function closeRequirementDrawer() {
  els.requirementDrawer?.classList.remove("active");
  els.requirementDrawer?.setAttribute("aria-hidden", "true");
}

export async function readRequirementFile(event) {
  const file = event.target.files?.[0];
  if (!file) return;
  if (els.requirementReaderState) els.requirementReaderState.textContent = "读取中";
  openRequirementDrawer();
  try {
    const text = await file.text();
    if (els.requirementReaderInput) els.requirementReaderInput.value = text;
    const review = analyzeRequirementText(text);
    renderRequirementReview(review);
    if (els.requirementReaderState) els.requirementReaderState.textContent = "已读取";
  } catch (error) {
    if (els.requirementReaderState) els.requirementReaderState.textContent = "读取失败";
    if (els.requirementReaderOutput) els.requirementReaderOutput.textContent = `读取失败：${error.message || "unknown"}`;
  }
}

export function submitRequirementReader() {
  const text = els.requirementReaderInput?.value.trim() || "";
  if (!text) {
    if (els.requirementReaderState) els.requirementReaderState.textContent = "缺少文本";
    if (els.requirementReaderOutput) els.requirementReaderOutput.textContent = "请先粘贴或读取需求文本。";
    return;
  }
  const review = analyzeRequirementText(text);
  renderRequirementReview(review);
  if (els.requirementReaderState) els.requirementReaderState.textContent = "已审查";
  if (els.quickTaskInput) els.quickTaskInput.value = review.title;
  addLog(`需求读取插件已完成理解审查：${review.title}`, "Master");
  pushComment("需求读取插件", `已提取需求并准备技术书：${review.summary}`, "suggestion", "requirements/reader");
  closeRequirementDrawer();
  requestMasterTaskHandoff(review.title, "reviewer", review);
}

export async function acceptMasterHandoff() {
  if (!flowState.pendingMasterHandoff) return;
  const snapshot = currentMasterHandoffSnapshot();
  if (!snapshot.canAcceptSelection) {
    renderMasterHandoffDialog(snapshot);
    return;
  }
  const title = flowState.pendingMasterHandoff.title;
  const selectedOwners = snapshot.selectedOwners;
  const requirementDoc = generateMasterRequirementDoc(title, selectedOwners);
  flowState.tasks.push({
    id: `local-${flowState.localWorkflowTaskSeq++}`,
    localWorkflowId: `reviewer-intake-${Date.now().toString(36)}`,
    workflowId: `wf-${Date.now().toString(36)}`,
    workflowTitle: title,
    title,
    owner: "reviewer",
    station: stationForOwner("reviewer"),
    status: "pending",
    source: "master_handoff",
    reviewerIntake: true,
    suggestedOwners: selectedOwners,
    requirementDoc,
  });
  setAgent("master", { status: "done" });
  setAgent("reviewer", { status: "idle" });
  const ownerNames = selectedOwners.map((id) => agentById(id)?.name || id).join("、");
  recordMasterTaskHistory("生成技术书并转交", title, `${requirementDoc.id} 已交给代码负责人；定向执行 Agent：${ownerNames}`);
  addLog(`团队负责人已生成技术书 ${requirementDoc.id} 并通知代码负责人：${title}`, "团队负责人");
  pushComment("团队负责人", `已生成需求书/技术书 ${requirementDoc.id}，交给代码负责人；定向 Agent：${ownerNames}`);
  closeMasterHandoffDialog();
  renderAll();
  flowState.selectedReviewerIntakeKey = String(flowState.tasks[flowState.tasks.length - 1]?.localWorkflowId || "");
  window.setTimeout(() => openReviewerDispatchPanel(agentById("reviewer")), 80);
}
