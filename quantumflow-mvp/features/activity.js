import { codeArtifactMeta, flowState, generatedCodeOverrides, openWorldRepos } from "./state.js";
import { els } from "./dom.js";
import { authHeaders } from "./identity.js";
import { codeKey, renderCommunity } from "./repositories.js";
import { isLegacyStubArtifact } from "./offline-templates.js";
import { addLog, agentById } from "./dashboard.js";
import { streamCodeLines } from "./offline-workflow.js";
import { switchView } from "./navigation.js";
import { deliveryProof, scrollBotChatToBottom } from "./connectors.js";
import { escapeHtml } from "./desktop.js";

export async function loadPatchHistory() {
  if (!flowState.backendConnected) {
    const empty = '<div class="history-empty">暂无真实采纳记录</div>';
    if (els.patchHistoryList) els.patchHistoryList.innerHTML = empty;
    if (els.patchHistoryInlineList) els.patchHistoryInlineList.innerHTML = empty;
    return;
  }
  try {
    const response = await fetch("/api/adoptions?limit=5");
    const history = await response.json();
    const markup = history.length
      ? history
          .map(
            (item) => `
            <div class="patch-history-item">
              <strong>${item.target_key || item.task_id}</strong>
              <span>${item.adopted_at} / ${item.reviewer_id} / ${item.vote_count} votes</span>
            </div>
          `,
          )
          .join("")
      : '<div class="history-empty">暂无真实采纳记录</div>';
    if (els.patchHistoryList) els.patchHistoryList.innerHTML = markup;
    if (els.patchHistoryInlineList) els.patchHistoryInlineList.innerHTML = markup;
  } catch {
    const failed = '<div class="history-empty">采纳记录读取失败</div>';
    if (els.patchHistoryList) els.patchHistoryList.innerHTML = failed;
    if (els.patchHistoryInlineList) els.patchHistoryInlineList.innerHTML = failed;
  }
}

export async function loadIssues() {
  if (!flowState.backendConnected) return;
  try {
    const response = await fetch("/api/issues?limit=12");
    flowState.externalIssues = await response.json();
    renderCommunity();
  } catch {
    flowState.externalIssues = [];
  }
}

export async function executeIssue(issueId, button = null) {
  if (!issueId) return;
  const originalText = button?.textContent || "";
  if (button) {
    button.disabled = true;
    button.textContent = "执行中";
  }
  try {
    const response = await fetch(`/api/issues/${issueId}/execute`, {
      method: "POST",
      headers: { "Content-Type": "application/json", ...authHeaders() },
      body: JSON.stringify({ rerun: true }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : JSON.stringify(result.detail || result));
    addLog(`Issue #${issueId} 已重新进入任务队列：${result.task?.id || "new task"}`, "Master");
    await loadIssues();
    switchView("warRoom");
  } catch (error) {
    addLog(`Issue #${issueId} 执行失败：${error.message}`, "System");
  } finally {
    if (button) {
      button.disabled = false;
      button.textContent = originalText || "再次执行";
    }
  }
}

export async function rejectIssue(issueId) {
  if (!flowState.backendConnected || !issueId) return;
  try {
    const response = await fetch(`/api/issues/${issueId}/reject`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ reason: "Human rejected from Issues panel." }),
    });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "reject issue failed");
    addLog(`Issue #${issueId} 已驳回。`, "Master");
    await loadIssues();
  } catch (error) {
    addLog(`Issue #${issueId} 驳回失败：${error.message}`, "System");
  }
}

export async function loadTaskLogs() {
  if (!els.taskLogInlineList) return;
  if (!flowState.backendConnected) {
    els.taskLogInlineList.innerHTML = '<div class="history-empty">后端未连接，暂无执行日志</div>';
    return;
  }
  try {
    const response = await fetch("/api/task-logs?limit=40");
    const logs = await response.json();
    els.taskLogInlineList.innerHTML = logs.length
      ? logs
          .map((item) => {
            const agent = agentById(item.agent_id);
            const actor = agent?.name || item.role || item.agent_id || "System";
            const status = item.status || "ok";
            return `
              <details class="task-log-item ${status}">
                <summary>
                  <div class="task-log-top">
                    <strong>${escapeHtml(item.action || "action")}</strong>
                    <span>${escapeHtml(item.created_at || "")}</span>
                  </div>
                  <div class="task-log-meta">
                    <span>${escapeHtml(actor)}</span>
                    <span>${escapeHtml(item.task_id || "system")}</span>
                    <span>${escapeHtml(status)}</span>
                  </div>
                </summary>
                <div class="task-log-detail">
                  <section><b>输入</b><p>${escapeHtml(item.input_text || "无输入摘要")}</p></section>
                  <section><b>输出</b><small>${escapeHtml(item.output_text || "无输出摘要")}</small></section>
                  <section class="task-log-json"><b>复盘</b><code>${escapeHtml(JSON.stringify({ action: item.action, agent_id: item.agent_id, role: item.role, task_id: item.task_id, status }, null, 2))}</code></section>
                </div>
              </details>
            `;
          })
          .join("")
      : '<div class="history-empty">暂无执行日志</div>';
  } catch {
    els.taskLogInlineList.innerHTML = '<div class="history-empty">执行日志读取失败</div>';
  }
}

export async function loadCodeArtifacts() {
  if (!flowState.backendConnected) return;
  try {
    const response = await fetch("/api/code-artifacts?limit=30");
    const artifacts = await response.json();
    artifacts
      .slice()
      .reverse()
      .forEach((artifact) => {
        if (flowState.codeArtifactKeys.has(artifact.id)) return;
        const targetKey = String(artifact.target_key || "");
        const codeText = String(artifact.code_text || "");
        if (isLegacyStubArtifact(codeText, targetKey)) {
          flowState.codeArtifactKeys.add(artifact.id);
          return;
        }
        const slashIndex = targetKey.indexOf("/");
        if (slashIndex <= 0) return;
        const repoId = targetKey.slice(0, slashIndex);
        const fileName = targetKey.slice(slashIndex + 1);
        const repo = openWorldRepos.find((item) => item.id === repoId);
        if (!repo || !repo.files[fileName]) return;
        const key = codeKey(repoId, fileName);
        const artifactLines = codeText.split("\n");
        codeArtifactMeta[key] = artifact;
        flowState.codeArtifactKeys.add(artifact.id);
        if (artifact.status === "manual_edit") {
          generatedCodeOverrides[key] = artifactLines;
        } else {
          streamCodeLines({
            repoId,
            fileName,
            lines: artifactLines,
            agentName: agentById(artifact.agent_id)?.name || artifact.agent_id || "Agent",
            taskTitle: artifact.task_id || "后端代码产物",
            taskId: artifact.id || artifact.task_id || "",
            replace: true,
          });
        }
      });
    renderCommunity();
  } catch {
    // Code artifacts are supplemental; keep the current view responsive.
  }
}

export async function loadOutbox() {
  if (!flowState.backendConnected) {
    const empty = '<div class="history-empty">暂无通知队列</div>';
    if (els.outboxList) els.outboxList.innerHTML = empty;
    if (els.outboxInlineList) els.outboxInlineList.innerHTML = empty;
    return;
  }
  try {
    const response = await fetch("/api/outbox?limit=5");
    const items = await response.json();
    const markup = items.length
      ? items
          .map(
            (item) => `
            <div class="patch-history-item">
              <strong>${escapeHtml(({feishu:"飞书",wecom:"企业微信"})[item.connector] || item.connector)} · ${escapeHtml(item.event_type)}</strong>
              <span>${escapeHtml(deliveryProof(item))}</span>
            </div>
          `,
          )
          .join("")
      : '<div class="history-empty">暂无通知队列</div>';
    if (els.outboxList) els.outboxList.innerHTML = markup;
    if (els.outboxInlineList) els.outboxInlineList.innerHTML = markup;
  } catch {
    const failed = '<div class="history-empty">通知队列读取失败</div>';
    if (els.outboxList) els.outboxList.innerHTML = failed;
    if (els.outboxInlineList) els.outboxInlineList.innerHTML = failed;
  }
}

export async function loadBotMessages() {
  if (!flowState.backendConnected) return;
  try {
    const response = await fetch("/api/bot/messages?limit=8");
    const messages = await response.json();
    const markup = messages
      .slice()
      .reverse()
          .map(
            (item) => `
        <div class="bot-chat-item ${item.direction}">
          <strong>${item.direction === "inbound" ? (item.connector === "local" ? "你 / 本地" : "飞书") : "QuantumFlow Bot"}</strong>
          <span>${escapeHtml(item.text)}</span>
        </div>
      `,
      )
      .join("");
    if (els.botChatList) els.botChatList.innerHTML = markup;
    if (els.botInlineList) els.botInlineList.innerHTML = markup;
    scrollBotChatToBottom();
  } catch {
    const failed = '<div class="history-empty">Bot 会话读取失败</div>';
    if (els.botChatList) els.botChatList.innerHTML = failed;
    if (els.botInlineList) els.botInlineList.innerHTML = failed;
  }
}
