import { flowState, generatedCodeOverrides, openWorldRepos, patchTargetMap } from "./state.js";
import { escapeHtml } from "./desktop.js";
import { els } from "./dom.js";
import { codeForActiveFile, codeKey, renderCommunity } from "./repositories.js";
import { pushComment } from "./chat.js";
import { addLog } from "./dashboard.js";
import { loadPatchHistory } from "./activity.js";

export async function adoptLatestSuggestion() {
  const file = codeKey();
  const suggestion = flowState.liveComments
    .filter((comment) => comment.target_key === file && comment.kind === "suggestion" && comment.status !== "accepted")
    .sort((a, b) => b.votes - a.votes)[0];
  if (!suggestion) return;

  const activeRepo = openWorldRepos.find((repo) => repo.id === flowState.activeRepoId) || openWorldRepos[0];
  const targetKey = patchTargetMap[codeKey()] || `${flowState.activeRepoId}/${flowState.activeFileName}`;
  if (flowState.backendConnected) {
    try {
      const preview = await fetch("/api/patch/candidates", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          target_key: targetKey,
          suggestion: suggestion.text,
          task_id: "review-auto",
          reviewer_id: suggestion.name || "reviewer",
          vote_count: suggestion.votes,
          vote_weight: suggestion.name.includes("Reviewer") ? 2 : 1,
        }),
      });
      const previewData = await preview.json();
      if (codeKey() !== file) return;
      if (!preview.ok || !previewData.validation?.ok) {
        pushComment("Reviewer Agent", `拒绝写入：${previewData.detail?.reason || previewData.validation?.reason || "校验失败"}`);
        renderPatchPreview(previewData);
        return;
      }
      flowState.activePatchCandidate = { ...previewData, file, suggestionId: suggestion.id };
      renderPatchPreview(flowState.activePatchCandidate);
      pushComment("Reviewer Agent", `候选补丁 ${previewData.id} 已通过校验，等待队长确认应用。`);
      return;
    } catch (error) {
      addLog("补丁服务不可用，未修改文件。", "System");
      return;
    }
  }
  addLog("未连接补丁服务，未修改文件。", "System");
}

export function renderPatchPreview(candidate) {
  if (!els.patchPreviewPanel) return;
  if (!candidate) {
    els.patchPreviewPanel.innerHTML = '<div class="patch-preview-empty">暂无候选补丁。先给建议投票，再生成候选。</div>';
    return;
  }
  const ok = candidate.validation?.ok;
  els.patchPreviewPanel.innerHTML = `
    <div class="patch-preview-card ${ok ? "valid" : "invalid"}">
      <div class="patch-preview-head">
        <strong>${escapeHtml(candidate.id || "local-preview")} · ${escapeHtml(candidate.target_key || "")}</strong>
        <span>${ok ? "校验通过" : "校验失败"}</span>
      </div>
      <pre>${escapeHtml((candidate.preview_lines || []).join("\n"))}</pre>
      <div class="patch-preview-actions">
        <button id="confirmPatchApply" ${ok ? "" : "disabled"}>确认应用</button>
        <button id="discardPatchCandidate">丢弃</button>
      </div>
    </div>
  `;
  document.getElementById("confirmPatchApply")?.addEventListener("click", applyActivePatchCandidate);
  document.getElementById("discardPatchCandidate")?.addEventListener("click", () => {
    flowState.activePatchCandidate = null;
    renderPatchPreview(null);
  });
}

export async function applyActivePatchCandidate() {
  const candidate = flowState.activePatchCandidate;
  if (!candidate?.id || candidate.file !== codeKey() || !flowState.backendConnected || candidate.applying) return;
  const activeRepo = openWorldRepos.find(repo => repo.id === flowState.activeRepoId) || openWorldRepos[0];
  const original = codeForActiveFile(activeRepo, flowState.activeFileName);
  candidate.applying = true;
  try {
    const response = await fetch(`/api/patch/candidates/${encodeURIComponent(candidate.id)}/apply`, {method:"POST"});
    if (!response.ok) throw new Error("HTTP " + response.status);
    generatedCodeOverrides[candidate.file] = [...original, "", ...(candidate.preview_lines || [])];
    const item = flowState.liveComments.find(c => c.id === candidate.suggestionId && c.target_key === candidate.file);
    if (item) item.status = "accepted";
    if (flowState.activePatchCandidate === candidate) {
      flowState.activePatchCandidate = null;
      renderPatchPreview(null);
    }
    loadPatchHistory();
    renderCommunity();
  } catch (error) {
    addLog("应用补丁失败：" + error.message, "Reviewer");
  } finally {
    candidate.applying = false;
  }
}

export function validateGeneratedCode(lines) {
  const joined = lines.join("\n");
  if (/<template>[\s\S]*\{\{/.test(joined) || /v-for|v-model|@click|@submit/.test(joined)) {
    if (!joined.includes("<script setup>") && joined.includes("</template>")) {
      return { ok: false, reason: "Vue 单文件组件缺少 <script setup>。" };
    }
    return { ok: true };
  }
  const pairs = [
    ["(", ")"],
    ["{", "}"],
    ["[", "]"],
  ];
  for (const [open, close] of pairs) {
    const opens = (joined.match(new RegExp(`\\${open}`, "g")) || []).length;
    const closes = (joined.match(new RegExp(`\\${close}`, "g")) || []).length;
    if (opens !== closes) return { ok: false, reason: `括号不匹配：${open}${close}` };
  }
  if (joined.includes("syntax_error") || joined.includes("鎶ラ敊")) {
    return { ok: false, reason: "建议内容包含显式错误标记。" };
  }
  return { ok: true };
}

export function sanitizeCodeText(value) {
  return String(value || "")
    .replace(/\\/g, "\\\\")
    .replace(/"/g, '\\"')
    .replace(/\r?\n/g, " ");
}
