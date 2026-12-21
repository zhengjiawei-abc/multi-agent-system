import { activeConnection } from "./access.js";
import { authHeaders } from "./identity.js";
import { activePolicy } from "./standards.js";
import { flowState } from "./state.js";
import { els } from "./dom.js";
import { addLog } from "./dashboard.js";
import { applySnapshot } from "./snapshot.js";
import { createTask } from "./queue.js";
import { closeAllToolWindows } from "./connectors.js";
import { escapeHtml } from "./desktop.js";

export function renderRuntimeToolOutput(title, payload) {
  if (!els.runtimeToolOutput) return;
  const body = typeof payload === "string" ? payload : JSON.stringify(payload, null, 2);
  els.runtimeToolOutput.textContent = `${title}\n${body}`;
}

export function setRuntimeToolBusy(form, busy, label = "") {
  const button = form?.querySelector('button[type="submit"]');
  if (!button) return;
  if (!button.dataset.idleLabel) button.dataset.idleLabel = button.textContent;
  button.disabled = busy;
  button.textContent = busy ? label || "运行中" : button.dataset.idleLabel;
}

export async function runtimeJsonRequest(path, payload, timeoutMs = 120000) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), timeoutMs);
  try {
    const response = await fetch(path, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
      signal: controller.signal,
    });
    const data = await response.json().catch(() => ({}));
    if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
    return data;
  } finally {
    window.clearTimeout(timer);
  }
}

export function readFileAsDataUrl(file) {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result || ""));
    reader.onerror = () => reject(reader.error || new Error("文件读取失败"));
    reader.readAsDataURL(file);
  });
}

export async function resolveRuntimeImagePath(fileInput, pathInput) {
  const file = fileInput?.files?.[0];
  if (!file) {
    const path = pathInput?.value.trim() || "";
    if (!path) throw new Error("请选择图片或填写工作区图片路径");
    return path;
  }
  renderRuntimeToolOutput("上传图片", `正在上传 ${file.name} ...`);
  const dataUrl = await readFileAsDataUrl(file);
  const uploaded = await runtimeJsonRequest(
    "/api/runtime/assets/upload",
    { filename: file.name, data_base64: dataUrl },
    60000,
  );
  if (pathInput) pathInput.value = uploaded.path;
  return uploaded.path;
}

export async function loadRuntimeCapabilities() {
  if (!els.runtimeCapabilityStrip) return;
  try {
    const response = await fetch("/api/runtime/capabilities");
    const data = await response.json();
    if (!response.ok) throw new Error(`HTTP ${response.status}`);
    const capability = (label, available, detail) =>
      `<span class="${available ? "ok" : "warn"}">${label}<b>${escapeHtml(detail)}</b></span>`;
    els.runtimeCapabilityStrip.innerHTML = [
      capability(
        data.llm?.provider_kind === "deepseek" ? "DeepSeek" : "LLM",
        Boolean(data.llm?.has_api_key),
        data.llm?.model || data.llm?.provider || "offline",
      ),
      capability("OpenCV", data.vision?.opencv?.available, data.vision?.opencv?.available ? "online" : "offline"),
      capability("YOLO", data.vision?.yolo?.available, data.vision?.yolo?.available ? "online" : "offline"),
      capability("OCR", data.vision?.ocr?.available, data.vision?.ocr?.available ? "online" : "offline"),
      capability("Shell", true, data.runtime?.policy?.allow_shell ? "enabled" : "safe mode"),
      `<span>Tools<b>${data.tools?.length || 0}</b></span>`,
    ].join("");
  } catch (error) {
    els.runtimeCapabilityStrip.innerHTML = `<span class="warn">Runtime<b>${escapeHtml(error.message || "offline")}</b></span>`;
  }
}

export function openRuntimeToolsWindow() {
  if (!els.runtimeToolsWindow) return;
  closeAllToolWindows();
  els.runtimeToolsWindow.classList.add("active");
  els.runtimeToolsWindow.setAttribute("aria-hidden", "false");
  loadRuntimeCapabilities();
}

export async function submitQuickTask(title, options = {}) {
  const cleanTitle = String(title || "").trim();
  if (!cleanTitle) return false;
  const submit = options.form?.querySelector('button[type="submit"]');
  if (submit) {
    submit.disabled = true;
    submit.textContent = "入队中";
  }
  addLog(`正在创建任务：${cleanTitle}`, "团队负责人");
  try {
    if (!flowState.backendConnected && location.protocol === "file:") {
      await createTask(cleanTitle, "master", { source: "desktop" });
      return true;
    }
    const response = await fetch("/api/tasks", {
      method: "POST",
      headers: { ...authHeaders(), "Content-Type": "application/json" },
      body: JSON.stringify({ title: cleanTitle, owner_id: "master", source: "desktop" , connection: activeConnection(), review_policy: activePolicy() }),
    });
    const data = await response.json();
    if (!response.ok) throw new Error(data.detail || `HTTP ${response.status}`);
    applySnapshot(data);
    document.dispatchEvent(new Event("followteam"));
    addLog(`任务已入队，Master 开始自动组队：${cleanTitle}`, "System");
    if (options.clearInput && els.quickTaskInput) els.quickTaskInput.value = "";
    return true;
  } catch (error) {
    addLog(`任务创建失败：${error.message}`, "System");
    return false;
  } finally {
    if (submit) {
      submit.disabled = false;
      submit.textContent = "创建并执行";
    }
  }
}

export async function runCliTool(event) {
  event?.preventDefault();
  const command = els.cliToolCommand?.value.trim() || "";
  const cwd = els.cliToolCwd?.value.trim() || ".";
  if (!command) return;
  setRuntimeToolBusy(els.cliToolForm, true, "执行中");
  renderRuntimeToolOutput("CLI 执行中", command);
  try {
    const result = await runtimeJsonRequest("/api/runtime/command", { command, cwd, agent_id: "runtime" }, 180000);
    renderRuntimeToolOutput("CLI 结果", result);
  } catch (error) {
    renderRuntimeToolOutput("CLI 失败", error.message || String(error));
  } finally {
    setRuntimeToolBusy(els.cliToolForm, false);
  }
}

export async function runVerifyTool(event) {
  event?.preventDefault();
  const projectPath = els.verifyToolPath?.value.trim() || "";
  if (!projectPath) return;
  setRuntimeToolBusy(els.verifyToolForm, true, "验证中");
  renderRuntimeToolOutput("项目验证中", projectPath);
  try {
    const result = await runtimeJsonRequest(
      "/api/runtime/verify",
      {
        project_path: projectPath,
        allow_install: Boolean(els.verifyToolInstall?.checked),
        agent_id: "tester",
      },
      300000,
    );
    renderRuntimeToolOutput("项目验证结果", result);
  } catch (error) {
    renderRuntimeToolOutput("项目验证失败", error.message || String(error));
  } finally {
    setRuntimeToolBusy(els.verifyToolForm, false);
  }
}

export async function runOcrTool(event) {
  event?.preventDefault();
  setRuntimeToolBusy(els.ocrToolForm, true, "识别中");
  try {
    const imagePath = await resolveRuntimeImagePath(els.ocrToolFile, els.ocrToolPath);
    renderRuntimeToolOutput("OCR 识别中", imagePath);
    const result = await runtimeJsonRequest(
      "/api/runtime/vision/ocr",
      { image_path: imagePath, min_confidence: 0.1, language: "auto", agent_id: "vision" },
      180000,
    );
    renderRuntimeToolOutput("OCR 结果", result);
  } catch (error) {
    renderRuntimeToolOutput("OCR 失败", error.message || String(error));
  } finally {
    setRuntimeToolBusy(els.ocrToolForm, false);
  }
}

export async function runYoloTool(event) {
  event?.preventDefault();
  setRuntimeToolBusy(els.yoloToolForm, true, "检测中");
  try {
    const imagePath = await resolveRuntimeImagePath(els.yoloToolFile, els.yoloToolPath);
    const modelPath = els.yoloToolModel?.value.trim() || "models/yolo11n.pt";
    renderRuntimeToolOutput("YOLO 检测中", imagePath);
    const result = await runtimeJsonRequest(
      "/api/runtime/vision/detect",
      {
        image_path: imagePath,
        model_path: modelPath,
        confidence: 0.25,
        save_annotated: true,
        agent_id: "vision",
      },
      180000,
    );
    renderRuntimeToolOutput("YOLO 结果", result);
  } catch (error) {
    renderRuntimeToolOutput("YOLO 失败", error.message || String(error));
  } finally {
    setRuntimeToolBusy(els.yoloToolForm, false);
  }
}
