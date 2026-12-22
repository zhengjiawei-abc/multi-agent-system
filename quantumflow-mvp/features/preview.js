import { deliveryTestStates, flowState, generatedCodeOverrides, openWorldRepos } from "./state.js";
import { els } from "./dom.js";
import { codeTargetForAgent, renderAgents } from "./agents.js";
import { renderAgentStrip, renderTasks } from "./queue.js";
import { codeKey, normalizeDisplayLines, renderCommunity } from "./repositories.js";
import { switchOpenWorldPanel } from "./world.js";
import { pushComment } from "./chat.js";
import { buildAgentArtifactLines } from "./offline-templates.js";
import { addLog } from "./dashboard.js";
import { applySnapshot } from "./snapshot.js";
import { switchView } from "./navigation.js";


export function getActiveRuntimeDelivery() {
  if (!flowState.projectDeliveries.length) return null;
  return flowState.projectDeliveries.find((delivery) => String(delivery.id) === String(flowState.activeRuntimeDeliveryId)) || flowState.projectDeliveries[0];
}

export function setActiveRuntimeDelivery(deliveryId) {
  if (!deliveryId) return;
  flowState.activeRuntimeDeliveryId = String(deliveryId);
  localStorage.setItem("qfActiveRuntimeDeliveryId", flowState.activeRuntimeDeliveryId);
}

const operations = new Map();
const fixNotices = new Map();
const previewErrors = new Map();
const queuedNotice = "修复任务已提交，可在协作看板跟进。";

export function renderRuntimeEnvironment() {
  const delivery = getActiveRuntimeDelivery();
  const chooser = document.getElementById("deliveryChoice");
  const items = flowState.projectDeliveries;
  const signature = JSON.stringify(items.map(d => [d.id, d.task_id, d.title]));
  if (chooser.dataset.signature !== signature) {
    chooser.dataset.signature = signature;
    chooser.replaceChildren(...items.map(d => new Option(
      (d.task_id || "#" + d.id) + " · " + (d.title || "未命名项目"), d.id
    )));
    if (!items.length) chooser.add(new Option("暂无交付项目", ""));
  }
  const key = String(delivery?.id ?? "");
  chooser.value = key;
  chooser.disabled = !items.length;
  chooser.onchange = () => {
    setActiveRuntimeDelivery(chooser.value);
    renderRuntimeEnvironment();
  };
  if (delivery) setActiveRuntimeDelivery(key);
  const busy = operations.get(key);
  const state = deliveryTestStates[key] || delivery?.last_test_status || delivery?.status;
  const failed = state === "failed" || delivery?.status === "failed";
  const passed = state === "passed";
  const previewError = !failed && (previewErrors.get(key) ||
    (delivery?.runtime_status === "unavailable" ? "服务未就绪，请稍后重试。" : ""));
  const frame = els.runtimeProjectFrame;
  const log = document.getElementById("deliveryLog");
  // Only a service belonging to this delivery may occupy the preview.
  const url = delivery?.runtime_status === "running" && !failed && !previewError && !busy ? delivery.runtime_url : "";
  if (frame.dataset.delivery !== key) {
    frame.removeAttribute("src");
    frame.dataset.delivery = key;
    log.open = false;
  }
  if (!url) frame.removeAttribute("src");
  else if (frame.getAttribute("src") !== url) frame.src = url;
  frame.hidden = !url;
  frame.parentElement.classList.toggle("live", Boolean(url));

  const status = !delivery ? "等待交付" : busy || (failed ? "验证未通过" : previewError ? "预览暂不可用" : url ? "服务运行中" : passed ? "验证通过" : "待验证");
  els.runtimeProjectStatus.textContent = status;
  els.runtimeProjectStatus.dataset.failed = String(Boolean((failed || previewError) && !busy));
  els.runtimeProjectTitle.textContent = delivery?.title || (delivery ? "未命名项目" : "还没有交付项目");
  document.getElementById("deliveryHint").textContent = !delivery ? "在协作看板发起任务，团队完成后可以在这里查看结果。"
    : busy ? "可以切换到其他项目，完成后结果会自动更新。"
    : failed ? fixNotices.get(key) || "可将失败日志交给 Agent 修复，或重新验证当前项目。"
    : previewError ? (passed ? "项目已通过验证。" : "") + String(previewError).slice(0, 100)
    : passed ? "可以启动本地预览，或下载项目在自己的环境中运行。"
    : "先验证项目能否运行，或直接启动本地预览。";
  const output = deliveryTestStates[key + ":output"] || delivery?.last_test_output || "";
  els.runtimeProjectOutput.textContent = [previewError, output].filter(Boolean).join("\n\n");
  log.hidden = !(output || previewError) || Boolean(busy);
  const link = document.getElementById("deliveryDownload");
  link.hidden = !delivery?.download_url || delivery.status !== "ready" || failed || Boolean(busy);
  if (link.hidden) link.removeAttribute("href");
  else link.href = delivery.download_url;
  els.runtimeProjectOpenBtn.textContent = previewError ? "重试预览" : "启动预览";
  els.runtimeProjectOpenBtn.hidden = !delivery || !!url || failed || !!busy;
  els.runtimePreviewRefreshBtn.hidden = !url;
  els.runtimeProjectFixBtn.hidden = !failed || !!busy || fixNotices.get(key) === queuedNotice;
  els.runtimeProjectTestBtn.hidden = !delivery || !!busy;
  els.runtimeProjectTestBtn.textContent = failed || passed || url ? "重新验证" : "验证项目";
}

export function testerFileForDelivery(delivery = {}) {
  const title = delivery.title || delivery.workflowTitle || "项目交付测试";
  return codeTargetForAgent("tester", title);
}

export function openTesterCodeForDelivery(delivery = {}) {
  const [repoId, fileName] = testerFileForDelivery(delivery);
  flowState.activeRepoId = repoId;
  flowState.activeFileName = fileName;
  flowState.selectedAgentId = "tester";
  renderAgents();
  renderAgentStrip();
  renderCommunity();
  switchView("community");
  switchOpenWorldPanel("codePanel");
}

export function mapDeliveryTestResultToTesterCode(deliveryId, result = {}) {
  const delivery = result.delivery || flowState.projectDeliveries.find((item) => String(item.id) === String(deliveryId)) || {};
  const title = delivery.title || result.title || "项目交付测试";
  const [repoId, fileName] = testerFileForDelivery({ ...delivery, title });
  const repo = openWorldRepos.find((item) => item.id === repoId);
  if (!repo) return;
  const key = codeKey(repoId, fileName);
  const baseLines = generatedCodeOverrides[key] || repo.files[fileName] || buildAgentArtifactLines("tester", { id: deliveryId, title }, fileName);
  const start = "# --- QuantumFlow Agent Test Result ---";
  const end = "# --- End QuantumFlow Agent Test Result ---";
  const jsStart = "// --- QuantumFlow Agent Test Result ---";
  const jsEnd = "// --- End QuantumFlow Agent Test Result ---";
  const markerStart = fileName.endsWith(".js") ? jsStart : start;
  const markerEnd = fileName.endsWith(".js") ? jsEnd : end;
  const cleaned = [];
  let skipping = false;
  for (const line of baseLines) {
    if (line === markerStart) {
      skipping = true;
      continue;
    }
    if (line === markerEnd) {
      skipping = false;
      continue;
    }
    if (!skipping) cleaned.push(line);
  }
  const mapped = {
    delivery_id: String(deliveryId),
    status: result.ok ? "passed" : "failed",
    runtime_url: result.runtime_url || delivery.runtime_url || deliveryTestStates[`${deliveryId}:url`] || "",
    output: result.output || delivery.last_test_output || deliveryTestStates[`${deliveryId}:output`] || "",
    mapped_at: new Date().toLocaleString("zh-CN", { hour12: false }),
  };
  const jsonLines = JSON.stringify(mapped, null, 2).split("\n");
  const block = fileName.endsWith(".js")
    ? [
        "",
        jsStart,
        `const TEST_RUN_RESULT = ${jsonLines[0]}`,
        ...jsonLines.slice(1, -1),
        `${jsonLines[jsonLines.length - 1]};`,
        "console.log(\"QuantumFlow Agent test mapped\", TEST_RUN_RESULT);",
        jsEnd,
      ]
    : [
        "",
        start,
        `TEST_RUN_RESULT = ${jsonLines[0]}`,
        ...jsonLines.slice(1),
        "",
        "def test_quantumflow_agent_test_result_mapped():",
        "    assert TEST_RUN_RESULT[\"delivery_id\"]",
        "    assert TEST_RUN_RESULT[\"status\"] in {\"passed\", \"failed\"}",
        end,
      ];
  generatedCodeOverrides[key] = [...cleaned, ...block];
  flowState.activeRepoId = repoId;
  flowState.activeFileName = fileName;
  flowState.selectedAgentId = "tester";
  pushComment("测试 Agent", `Agent 测试结果已映射到 ${fileName}：${mapped.status}`, mapped.status === "passed" ? "suggestion" : "issue", key);
  renderCommunity();
}

export async function testProjectDelivery(deliveryId) {
  const key = String(deliveryId);
  if (!deliveryId || operations.has(key)) return;
  operations.set(key, "正在验证");
  fixNotices.delete(key);
  previewErrors.delete(key);
  setActiveRuntimeDelivery(deliveryId);
  // Keep the selected delivery visible during revalidation.
  deliveryTestStates[deliveryId] = "testing";
  deliveryTestStates[`${deliveryId}:output`] = "正在启动测试环境并执行烟测...";

  renderTasks();
  renderRuntimeEnvironment();
  try {
    const response = await fetch(`/api/project-deliveries/${encodeURIComponent(deliveryId)}/test`, { method: "POST" });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || "测试失败");
    const delivery = data.delivery || {};
    delete deliveryTestStates[key];
    delete deliveryTestStates[key + ":output"];
    const result = {
      ...delivery,
      last_test_status: data.ok ? "passed" : "failed",
      last_test_output: data.output || delivery.last_test_output || "",
    };

    flowState.projectDeliveries = flowState.projectDeliveries.map((item) => (String(item.id) === String(deliveryId) ? { ...item, ...result } : item));

    addLog(data.ok ? "项目运行环境测试通过。" : "项目运行环境测试失败。", "Tester");
  } catch (error) {
    deliveryTestStates[deliveryId] = "failed";
    deliveryTestStates[`${deliveryId}:output`] = error.message || "测试失败";

    addLog(`项目运行环境测试失败：${error.message || "unknown"}`, "Tester");
  } finally {
    operations.delete(key);
    renderTasks();
    renderRuntimeEnvironment();
  }
}

export function openDeliveryRuntimeEnvironment(deliveryId) {
  if (deliveryId) setActiveRuntimeDelivery(deliveryId);
  renderRuntimeEnvironment();
  switchView("runtimeEnvironment");
}

export async function openProjectDeliveryRuntime(deliveryId, options = {}) {
  const key = String(deliveryId);
  if (!deliveryId || operations.has(key)) return;
  operations.set(key, "正在启动");
  fixNotices.delete(key);
  previewErrors.delete(key);
  setActiveRuntimeDelivery(deliveryId);
  renderRuntimeEnvironment();
  try {
    const response = await fetch(`/api/project-deliveries/${encodeURIComponent(deliveryId)}/run`, { method: "POST" });
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.detail || data.output || "启动项目失败");
    const delivery = data.delivery || {};
    const runtimeUrl = data.url || delivery.runtime_url || "";
    if (!runtimeUrl || (delivery.runtime_status && delivery.runtime_status !== "running")) {
      throw new Error("服务尚未就绪，请稍后重试。");
    }
    delete deliveryTestStates[key];
    delete deliveryTestStates[key + ":output"];
    flowState.projectDeliveries = flowState.projectDeliveries.map((item) => (String(item.id) === String(deliveryId) ? { ...item, ...delivery, runtime_url: runtimeUrl, runtime_status: delivery.runtime_status || data.status || "running" } : item));
    if (runtimeUrl && options.openExternal !== false) {
      if (window.quantumflowDesktop?.openExternal) {
        await window.quantumflowDesktop.openExternal(runtimeUrl);
      } else {
        window.open(runtimeUrl, "_blank", "noopener");
      }
    }
  } catch (error) {
    previewErrors.set(key, error.message || "启动项目失败");
    addLog(`项目 Web UI 启动失败：${error.message || "unknown"}`, "Tester");
  } finally {
    operations.delete(key);
    renderTasks();
    renderRuntimeEnvironment();
  }
}

export async function requestProjectDeliveryFix(deliveryId) {
  const key = String(deliveryId);
  if (!deliveryId || operations.has(key)) return;
  operations.set(key, "正在提交修复");
  renderRuntimeEnvironment();
  fixNotices.delete(key);
  previewErrors.delete(key);
  setActiveRuntimeDelivery(deliveryId);
  try {
    const response = await fetch(`/api/project-deliveries/${encodeURIComponent(deliveryId)}/fix`, { method: "POST" });
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.detail || "创建纠错任务失败");
    addLog("已把运行失败日志送回 Agent 纠错。", "Master");
    fixNotices.set(key, queuedNotice);
    if (data.snapshot) applySnapshot(data.snapshot);
  } catch (error) {
    fixNotices.set(key, "提交失败，请重试。");
    addLog(`创建纠错任务失败：${error.message || "unknown"}`, "Master");
  } finally {
    operations.delete(key);
    renderRuntimeEnvironment();
  }
}
