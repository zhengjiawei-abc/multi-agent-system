import { deliveryTestStates, flowState, generatedCodeOverrides, openWorldRepos, runtimeRepoTestStates } from "./state.js";
import { els } from "./dom.js";
import { codeTargetForAgent, renderAgents } from "./agents.js";
import { renderAgentStrip, renderTasks } from "./queue.js";
import { codeKey, looksLikeBrokenEncoding, normalizeDisplayLines, openAutoCodeWorkspace, renderCommunity } from "./repositories.js";
import { switchOpenWorldPanel } from "./world.js";
import { pushComment } from "./chat.js";
import { buildAgentArtifactLines } from "./offline-templates.js";
import { addLog } from "./dashboard.js";
import { applySnapshot } from "./snapshot.js";
import { switchView } from "./navigation.js";
import { escapeHtml } from "./desktop.js";

export function getActiveRuntimeDelivery() {
  if (!flowState.projectDeliveries.length) return null;
  return flowState.projectDeliveries.find((delivery) => String(delivery.id) === String(flowState.activeRuntimeDeliveryId)) || flowState.projectDeliveries[0];
}

export function setActiveRuntimeDelivery(deliveryId) {
  if (!deliveryId) return;
  flowState.activeRuntimeDeliveryId = String(deliveryId);
  localStorage.setItem("qfActiveRuntimeDeliveryId", flowState.activeRuntimeDeliveryId);
}

export function runtimeDeliveryStatus(delivery) {
  if (!delivery) return "等待项目交付";
  const state = deliveryTestStates[delivery.id] || delivery.last_test_status || delivery.runtime_status || "";
  if (state === "testing") return "测试中";
  if (state === "passed" || state === "running") return "环境可运行";
  if (state === "failed") return "需要纠错";
  return "待测试";
}

export function renderRuntimeEnvironment() {
  const delivery = getActiveRuntimeDelivery();
  const chooser = document.getElementById("deliveryChoice");
  const items = flowState.projectDeliveries;
  const signature = JSON.stringify(items.map(d => [d.id, d.title]));
  if (chooser.dataset.signature !== signature) {
    chooser.dataset.signature = signature;
    chooser.replaceChildren(...items.map(d => new Option("#" + String(d.task_id).slice(-7) + " · " + d.title, d.id)));
    if (!items.length) chooser.add(new Option("等待团队交付", ""));
  }
  chooser.value = delivery?.id ?? "";
  chooser.disabled = !items.length;
  const link = document.getElementById("deliveryDownload");
  link.hidden = !delivery?.download_url || delivery.status !== "ready" || delivery.last_test_status === "failed";
  if (link.hidden) link.removeAttribute("href");
  else link.href = delivery.download_url;
  document.getElementById("deliveryResult").textContent = delivery ? runtimeDeliveryStatus(delivery) : "暂无交付";
  chooser.onchange = () => {
    setActiveRuntimeDelivery(chooser.value);
    renderRuntimeEnvironment();
  };
  if (els.runtimeQueueMetric) {
    els.runtimeQueueMetric.textContent = `${flowState.backendQueueStats.pending || 0}/${flowState.backendQueueStats.active || 0}`;
  }
  const setPreview = (url = "") => {
    const hasUrl = Boolean(url);
    if (els.runtimePreviewAddress) els.runtimePreviewAddress.textContent = hasUrl ? url : "等待项目 Web UI 启动";
    if (els.runtimeProjectFrame) {
      if (hasUrl && els.runtimeProjectFrame.src !== url) els.runtimeProjectFrame.src = url;
      els.runtimeProjectFrame.classList.toggle("active", hasUrl);
    }
    els.runtimePreviewEmpty?.classList.toggle("hidden", hasUrl);
    els.runtimePreviewEmpty?.classList.toggle("is-hidden", hasUrl);
    if (els.runtimePreviewRefreshBtn) els.runtimePreviewRefreshBtn.disabled = !hasUrl;
  };
  if (!els.runtimeProjectTitle) {
    setPreview("");
    renderRuntimeRepoTester();
    return;
  }
  if (!delivery) {
    els.runtimeProjectTitle.textContent = "暂无可运行项目";
    els.runtimeProjectStatus.textContent = "等待项目交付";
    els.runtimeProjectOutput.textContent = "项目交付完成后，在这里启动测试环境；中间窗口会直接显示项目网页。";
    setPreview("");
    [els.runtimeProjectTestBtn, els.runtimeProjectOpenBtn, els.runtimeProjectFixBtn].forEach((button) => {
      if (button) button.disabled = true;
    });
    renderRuntimeRepoTester();
    return;
  }
  setActiveRuntimeDelivery(delivery.id);
  const output = deliveryTestStates[`${delivery.id}:output`] || delivery.last_test_output || "";
  const runtimeUrl = deliveryTestStates[`${delivery.id}:url`] || delivery.runtime_url || "";
  els.runtimeProjectTitle.textContent = delivery.title || "已完成项目";
  els.runtimeProjectStatus.textContent = runtimeDeliveryStatus(delivery);
  els.runtimeProjectOutput.textContent = runtimeUrl
    ? `网页地址：${runtimeUrl}${output ? `\n\n${output}` : ""}`
    : output || "还没有启动项目。点击“测试运行环境”会先做接口烟测，点击“打开项目网页”会启动本地 Web UI。";
  setPreview(runtimeUrl);
  if (els.runtimeProjectTestBtn) els.runtimeProjectTestBtn.disabled = deliveryTestStates[delivery.id] === "testing";
  if (els.runtimeProjectOpenBtn) els.runtimeProjectOpenBtn.disabled = false;
  if (els.runtimeProjectFixBtn) els.runtimeProjectFixBtn.disabled = false;
  renderRuntimeRepoTester();
}

export function getActiveRuntimeRepo() {
  return openWorldRepos.find((repo) => repo.id === flowState.activeRuntimeRepoId) || openWorldRepos.find((repo) => repo.id === flowState.activeRepoId) || openWorldRepos[0];
}

export function setActiveRuntimeRepo(repoId) {
  if (!repoId) return;
  flowState.activeRuntimeRepoId = String(repoId);
  localStorage.setItem("qfActiveRuntimeRepoId", flowState.activeRuntimeRepoId);
}

export function renderRuntimeRepoTester() {
  if (!els.runtimeRepoSelect || !els.runtimeRepoTestOutput) return;
  const repos = openWorldRepos.filter((repo) => repo && repo.files);
  const activeRepo = getActiveRuntimeRepo();
  els.runtimeRepoSelect.innerHTML = repos
    .map((repo) => `<option value="${escapeHtml(repo.id)}" ${repo.id === activeRepo?.id ? "selected" : ""}>${escapeHtml(repo.name)} / ${escapeHtml(repo.lang || "Code")}</option>`)
    .join("");
  if (activeRepo) setActiveRuntimeRepo(activeRepo.id);
  const state = activeRepo ? runtimeRepoTestStates[activeRepo.id] : null;
  if (!activeRepo) {
    els.runtimeRepoTestOutput.textContent = "暂无可测试仓库。";
    [els.runtimeRepoTestBtn, els.runtimeRepoPreviewBtn, els.runtimeRepoOpenCodeBtn].forEach((button) => {
      if (button) button.disabled = true;
    });
    return;
  }
  if (els.runtimeRepoTestBtn) els.runtimeRepoTestBtn.disabled = state?.status === "testing";
  if (els.runtimeRepoPreviewBtn) els.runtimeRepoPreviewBtn.disabled = false;
  if (els.runtimeRepoOpenCodeBtn) els.runtimeRepoOpenCodeBtn.disabled = false;
  els.runtimeRepoTestOutput.innerHTML = renderRuntimeRepoTestOutput(activeRepo, state);
}

export function renderRuntimeRepoTestOutput(repo, state) {
  if (!state) {
    return escapeHtml(`${repo.name} 已选中。点击“测试运行”检查入口文件、测试文件、README、编码和运行脚本。`);
  }
  const statusText = state.status === "passed" ? "通过" : state.status === "testing" ? "测试中" : "发现问题";
  const issueMarkup = state.issues?.length
    ? `<ul>${state.issues.map((issue) => `<li>${escapeHtml(issue)}</li>`).join("")}</ul>`
    : "<p>未发现阻塞运行的问题。</p>";
  return `
    <strong>${escapeHtml(repo.name)} / ${escapeHtml(statusText)}</strong>
    ${issueMarkup}
    <em>${escapeHtml(state.summary || "")}</em>
  `;
}

export function testRuntimeRepo(repoId = flowState.activeRuntimeRepoId) {
  const repo = openWorldRepos.find((item) => item.id === repoId) || getActiveRuntimeRepo();
  if (!repo) return;
  setActiveRuntimeRepo(repo.id);
  runtimeRepoTestStates[repo.id] = { status: "testing", summary: "正在检查仓库运行入口和测试问题...", issues: [] };
  renderRuntimeRepoTester();
  window.setTimeout(() => {
    const result = inspectRepoRuntimeIssues(repo);
    runtimeRepoTestStates[repo.id] = result;
    addLog(result.status === "passed" ? `仓库测试通过：${repo.name}` : `仓库测试发现问题：${repo.name}`, "Tester");
    pushComment("测试 Agent", result.summary, result.status === "passed" ? "suggestion" : "issue", `${repo.id}/runtime-test`);
    renderRuntimeRepoTester();
  }, 260);
}

export function inspectRepoRuntimeIssues(repo) {
  const files = Object.keys(repo.files || {});
  const joined = files.map((file) => `${file}\n${(repo.files[file] || []).join("\n")}`).join("\n\n");
  const lowerFiles = files.map((file) => file.toLowerCase());
  const issues = [];
  const hasPackageJson = lowerFiles.includes("package.json");
  const hasFrontendEntry = lowerFiles.some((file) => /(^|\/)(src\/main\.(js|ts)|src\/app\.vue|index\.html|app\/static\/app\.js)$/.test(file));
  const hasBackendEntry = lowerFiles.some((file) => /(^|\/)(app\/main\.py|main\.py|server\.py|runtime\/server\.py)$/.test(file));
  const hasTestFile = lowerFiles.some((file) => /(test|spec).*\.(js|ts|py)$/.test(file) || /tests?\//.test(file));
  const hasReadme = lowerFiles.some((file) => file === "readme.md");
  if (!hasFrontendEntry && !hasBackendEntry) issues.push("缺少可识别的前端或后端运行入口。");
  if (hasPackageJson && !/"scripts"\s*:\s*\{[\s\S]*"(dev|start|test)"/.test(joined)) issues.push("package.json 没有 dev/start/test 脚本。");
  if (!hasPackageJson && hasFrontendEntry && !hasBackendEntry && !lowerFiles.includes("app/static/app.js")) issues.push("前端项目缺少 package.json，无法判断如何启动。");
  if (!hasTestFile) issues.push("缺少测试文件，Tester 无法做自动验收。");
  if (!hasReadme) issues.push("缺少 README.md，运行方式和验收口径不清楚。");
  if (looksLikeBrokenEncoding(joined)) issues.push("检测到乱码或编码异常，需要重新保存为 UTF-8。");
  const status = issues.length ? "failed" : "passed";
  return {
    status,
    issues,
    summary: status === "passed"
      ? "运行门禁通过：入口文件、测试文件、README、脚本和编码检查可用。"
      : `运行门禁未通过：发现 ${issues.length} 个问题，建议先在代码区修复后再运行。`,
  };
}

export function openRuntimeRepoInCode() {
  const repo = getActiveRuntimeRepo();
  if (!repo) return;
  const firstFile = Object.keys(repo.files || {})[0] || "";
  openAutoCodeWorkspace(repo.id, firstFile);
}

export function previewRuntimeRepo(repoId = flowState.activeRuntimeRepoId) {
  const repo = openWorldRepos.find((item) => item.id === repoId) || getActiveRuntimeRepo();
  if (!repo || !els.runtimeProjectFrame) return;
  setActiveRuntimeRepo(repo.id);
  const check = inspectRepoRuntimeIssues(repo);
  const preview = buildRuntimeRepoPreview(repo);
  els.runtimeProjectFrame.removeAttribute("src");
  els.runtimeProjectFrame.srcdoc = preview.html;
  els.runtimeProjectFrame.classList.add("active");
  els.runtimePreviewEmpty?.classList.add("hidden", "is-hidden");
  if (els.runtimePreviewAddress) els.runtimePreviewAddress.textContent = `repo://${repo.name}/${preview.source}`;
  runtimeRepoTestStates[repo.id] = {
    status: check.status === "passed" ? "passed" : "preview",
    summary: `已启动仓库预览：${preview.source}。${check.issues.length ? `仍有 ${check.issues.length} 个非阻塞检查项。` : "入口检查通过。"}`,
    issues: check.issues,
  };
  renderRuntimeRepoTester();
}

export function buildRuntimeRepoPreview(repo) {
  const files = repo.files || {};
  const fileText = (name) => (files[name] || []).join("\n");
  if (files["index.html"]) {
    return {
      source: "index.html",
      html: ensureRuntimeHtmlDocument(fileText("index.html"), repo.name),
    };
  }
  if (files["src/App.vue"]) {
    const vue = fileText("src/App.vue");
    const template = vue.match(/<template[^>]*>([\s\S]*?)<\/template>/i)?.[1] || "<main><h1>Vue 项目预览</h1><p>未找到 template。</p></main>";
    const style = [
      vue.match(/<style[^>]*>([\s\S]*?)<\/style>/i)?.[1] || "",
      fileText("src/style.css"),
    ].filter(Boolean).join("\n");
    return {
      source: "src/App.vue",
      html: wrapRuntimePreviewHtml(repo.name, template, style),
    };
  }
  if (files["app/static/app.js"]) {
    return {
      source: "app/static/app.js",
      html: wrapRuntimePreviewHtml(
        repo.name,
        '<div id="app"></div>',
        runtimeBusinessPreviewStyle(),
        `<script>${fileText("app/static/app.js")}<\/script>`,
      ),
    };
  }
  const scriptEntry = findRuntimeScriptEntry(files);
  if (scriptEntry) {
    return {
      source: scriptEntry,
      html: buildRuntimeCodePreview(repo, scriptEntry),
    };
  }
  const readmeName = Object.keys(files).find((file) => file.toLowerCase() === "readme.md");
  if (readmeName) {
    return {
      source: readmeName,
      html: buildRuntimeDocumentPreview(repo, readmeName),
    };
  }
  const firstReadable = Object.keys(files).find((file) => /\.(md|txt|js|ts|py|json|html|css|vue)$/i.test(file));
  if (firstReadable) {
    return {
      source: firstReadable,
      html: buildRuntimeDocumentPreview(repo, firstReadable),
    };
  }
  return {
    source: "runtime-check",
    html: buildRuntimeEmptyPreview(repo),
  };
}

export function ensureRuntimeHtmlDocument(html = "", title = "项目预览") {
  if (/<!doctype|<html[\s>]/i.test(html)) return html;
  return wrapRuntimePreviewHtml(title, html || "<main></main>", "");
}

export function findRuntimeScriptEntry(files = {}) {
  const names = Object.keys(files);
  const preferred = [
    "src/main.js",
    "src/index.js",
    "renderer.js",
    "src/renderer.js",
    "main.js",
    "app.js",
    "runtime-check.js",
  ];
  return preferred.find((name) => files[name]) || names.find((name) => /(^|\/)(main|app|renderer|index)\.(js|ts)$/i.test(name));
}

export function runtimeFileContent(files = {}, name = "") {
  return normalizeDisplayLines(files[name] || [], name).join("\n");
}

export function buildRuntimeCodePreview(repo, entryName) {
  const files = repo.files || {};
  const related = [entryName, "README.md", "package.json"]
    .filter((name, index, list) => files[name] && list.indexOf(name) === index);
  const cards = related.map((name) => runtimeFilePreviewCard(name, runtimeFileContent(files, name))).join("");
  return wrapRuntimePreviewHtml(
    repo.name,
    `<main class="runtime-readable-preview">
      <section class="runtime-readable-hero">
        <span>Repository Preview</span>
        <h1>${escapeHtml(repo.name)}</h1>
        <p>没有发现可直接挂载的网页入口，已切换为代码可读预览。先看入口文件，再进入代码区继续补业务 UI。</p>
      </section>
      <section class="runtime-readable-grid">${cards}</section>
    </main>`,
    runtimeReadablePreviewStyle(),
  );
}

export function buildRuntimeDocumentPreview(repo, fileName) {
  const files = repo.files || {};
  const primary = runtimeFilePreviewCard(fileName, runtimeFileContent(files, fileName), true);
  const extras = Object.keys(files)
    .filter((name) => name !== fileName && /\.(js|ts|py|json|md|txt|html|css|vue)$/i.test(name))
    .slice(0, 4)
    .map((name) => runtimeFilePreviewCard(name, runtimeFileContent(files, name)))
    .join("");
  return wrapRuntimePreviewHtml(
    repo.name,
    `<main class="runtime-readable-preview">
      <section class="runtime-readable-hero">
        <span>Document Preview</span>
        <h1>${escapeHtml(repo.name)}</h1>
        <p>当前仓库暂未提供可直接运行的网页入口，先用 UTF-8 文本方式展示仓库内容，避免 Markdown/文档被当 HTML 解析成乱码。</p>
      </section>
      <section class="runtime-readable-grid">${primary}${extras}</section>
    </main>`,
    runtimeReadablePreviewStyle(),
  );
}

export function buildRuntimeEmptyPreview(repo) {
  const files = Object.keys(repo.files || {});
  const list = files.length ? files.slice(0, 8).map((file) => `<li>${escapeHtml(file)}</li>`).join("") : "<li>当前仓库还没有文件</li>";
  return wrapRuntimePreviewHtml(
    repo.name,
    `<main class="runtime-readable-preview">
      <section class="runtime-readable-hero">
        <span>Runtime Check</span>
        <h1>暂无可运行入口</h1>
        <p>请补充 index.html、src/App.vue、app/static/app.js，或至少添加 README/代码文件用于预览。</p>
      </section>
      <section class="runtime-readable-card"><h2>当前文件</h2><ul>${list}</ul></section>
    </main>`,
    runtimeReadablePreviewStyle(),
  );
}

export function runtimeFilePreviewCard(name, content, primary = false) {
  const safeContent = content.trim() || "这个文件目前没有内容。";
  return `<article class="runtime-readable-card ${primary ? "primary" : ""}">
    <div><span>${escapeHtml(name)}</span><strong>${escapeHtml(fileKindLabel(name))}</strong></div>
    <pre>${escapeHtml(safeContent)}</pre>
  </article>`;
}

export function fileKindLabel(name = "") {
  if (/readme|\.md$/i.test(name)) return "文档";
  if (/package\.json$/i.test(name)) return "配置";
  if (/\.(js|ts|vue)$/i.test(name)) return "前端 / 脚本";
  if (/\.py$/i.test(name)) return "后端 / 脚本";
  if (/\.css$/i.test(name)) return "样式";
  return "文件";
}

export function runtimeReadablePreviewStyle() {
  return `
    body { background: #eef2f7; color: #162033; }
    .runtime-readable-preview { display: grid; gap: 16px; width: min(1180px, calc(100% - 48px)); margin: 0 auto; padding: 28px 0 40px; }
    .runtime-readable-hero, .runtime-readable-card { border: 1px solid #ccd7e6; border-radius: 10px; background: #fff; box-shadow: 0 16px 34px rgba(31, 45, 70, .08); }
    .runtime-readable-hero { padding: 22px 24px; }
    .runtime-readable-hero span, .runtime-readable-card span { color: #0f8f72; font-size: 12px; font-weight: 900; text-transform: uppercase; }
    .runtime-readable-hero h1 { margin: 8px 0 8px; font-size: 30px; }
    .runtime-readable-hero p { margin: 0; color: #58657a; line-height: 1.7; }
    .runtime-readable-grid { display: grid; gap: 14px; }
    .runtime-readable-card { display: grid; gap: 12px; padding: 16px; }
    .runtime-readable-card.primary { border-color: #54bfa7; }
    .runtime-readable-card div { display: flex; align-items: center; justify-content: space-between; gap: 12px; }
    .runtime-readable-card strong { color: #53627a; font-size: 13px; }
    .runtime-readable-card pre { margin: 0; max-height: 360px; overflow: auto; border: 1px solid #d8e0eb; border-radius: 8px; background: #f8fafc; color: #162033; padding: 14px; font: 13px/1.65 Consolas, "SFMono-Regular", "Microsoft YaHei", monospace; white-space: pre-wrap; word-break: break-word; }
    .runtime-readable-card ul { margin: 0; padding-left: 20px; color: #58657a; line-height: 1.8; }
  `;
}

export function runtimeBusinessPreviewStyle() {
  return `
    .business-shell, .oa-shell { display: grid; grid-template-columns: 220px minmax(0, 1fr); min-height: 100vh; background: #eef3f8; color: #172033; }
    .business-shell aside, .oa-nav { background: #113451; color: #fff; padding: 18px 14px; display: grid; align-content: start; gap: 10px; }
    .business-shell aside strong, .oa-nav strong { font-size: 18px; margin-bottom: 8px; }
    .business-shell button, .oa-shell button { border: 1px solid #9db6ca; border-radius: 6px; background: #fff; color: #123; padding: 8px 10px; cursor: pointer; }
    .business-shell aside button, .oa-nav button { background: #17496f; color: #e9f7ff; border-color: rgba(255,255,255,.18); text-align: left; }
    .business-shell aside button.active, .oa-nav button.active { background: #1e88c8; }
    .business-shell section, .oa-workbench { padding: 18px 22px; }
    .business-shell header, .oa-workbench header { display: flex; justify-content: space-between; align-items: center; background: #fff; border: 1px solid #c7d6e2; padding: 14px 16px; margin-bottom: 14px; }
    .business-shell h1, .oa-workbench h1 { margin: 0; font-size: 24px; }
    .business-shell nav, .oa-status-tabs { display: flex; gap: 8px; margin-bottom: 14px; }
    .business-shell nav button.active, .oa-status-tabs button.active { background: #1e88c8; color: #fff; }
    .business-grid, .oa-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(240px, 1fr)); gap: 12px; }
    .business-grid article, .oa-grid article { background: #fff; border: 1px solid #c7d6e2; border-radius: 8px; padding: 14px; display: grid; gap: 8px; }
    .business-grid strong, .oa-grid strong { font-size: 18px; }
    .business-grid em, .oa-grid em { color: #0f7f5f; font-style: normal; font-weight: 800; }
  `;
}

export function wrapRuntimePreviewHtml(title, body, style = "", script = "") {
  return `<!doctype html>
<html lang="zh-CN">
  <head>
    <meta charset="utf-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1" />
    <title>${escapeHtml(title)}</title>
    <style>
      * { box-sizing: border-box; }
      body { margin: 0; min-height: 100vh; background: #f6f8fb; color: #172033; font-family: Inter, "Microsoft YaHei", Arial, sans-serif; }
      main, #app { min-height: 100vh; }
      ${style}
    </style>
  </head>
  <body>${body}${script}</body>
</html>`;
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
  if (!deliveryId) return;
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
    deliveryTestStates[deliveryId] = data.ok ? "passed" : "failed";
    deliveryTestStates[`${deliveryId}:output`] = data.output || delivery.last_test_output || "";
    if (data.runtime_url || delivery.runtime_url) deliveryTestStates[`${deliveryId}:url`] = data.runtime_url || delivery.runtime_url;
    flowState.projectDeliveries = flowState.projectDeliveries.map((item) => (String(item.id) === String(deliveryId) ? { ...item, ...delivery } : item));

    addLog(data.ok ? "项目运行环境测试通过。" : "项目运行环境测试失败。", "Tester");
  } catch (error) {
    deliveryTestStates[deliveryId] = "failed";
    deliveryTestStates[`${deliveryId}:output`] = error.message || "测试失败";

    addLog(`项目运行环境测试失败：${error.message || "unknown"}`, "Tester");
  }
  renderTasks();
  renderRuntimeEnvironment();
}

export function openDeliveryRuntimeEnvironment(deliveryId) {
  if (deliveryId) setActiveRuntimeDelivery(deliveryId);
  renderRuntimeEnvironment();
  switchView("runtimeEnvironment");
}

export async function openProjectDeliveryRuntime(deliveryId, options = {}) {
  if (!deliveryId) return;
  setActiveRuntimeDelivery(deliveryId);
  deliveryTestStates[`${deliveryId}:output`] = "正在启动项目 Web UI...";
  renderRuntimeEnvironment();
  try {
    const response = await fetch(`/api/project-deliveries/${encodeURIComponent(deliveryId)}/run`, { method: "POST" });
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.detail || data.output || "启动项目失败");
    const delivery = data.delivery || {};
    const runtimeUrl = data.url || delivery.runtime_url || "";
    if (runtimeUrl) deliveryTestStates[`${deliveryId}:url`] = runtimeUrl;
    deliveryTestStates[deliveryId] = data.status || "running";
    deliveryTestStates[`${deliveryId}:output`] = data.output || "项目 Web UI 已启动。";
    flowState.projectDeliveries = flowState.projectDeliveries.map((item) => (String(item.id) === String(deliveryId) ? { ...item, ...delivery, runtime_url: runtimeUrl } : item));
    renderTasks();
    renderRuntimeEnvironment();
    if (runtimeUrl && options.openExternal !== false) {
      if (window.quantumflowDesktop?.openExternal) {
        await window.quantumflowDesktop.openExternal(runtimeUrl);
      } else {
        window.open(runtimeUrl, "_blank", "noopener");
      }
    }
  } catch (error) {
    deliveryTestStates[deliveryId] = "failed";
    deliveryTestStates[`${deliveryId}:output`] = error.message || "启动项目失败";
    addLog(`项目 Web UI 启动失败：${error.message || "unknown"}`, "Tester");
    renderTasks();
    renderRuntimeEnvironment();
  }
}

export async function requestProjectDeliveryFix(deliveryId) {
  if (!deliveryId) return;
  setActiveRuntimeDelivery(deliveryId);
  try {
    const response = await fetch(`/api/project-deliveries/${encodeURIComponent(deliveryId)}/fix`, { method: "POST" });
    const data = await response.json();
    if (!response.ok || !data.ok) throw new Error(data.detail || "创建纠错任务失败");
    addLog("已把运行失败日志送回 Agent 纠错。", "Master");
    if (data.snapshot) applySnapshot(data.snapshot);
  } catch (error) {
    addLog(`创建纠错任务失败：${error.message || "unknown"}`, "Master");
  }
  renderRuntimeEnvironment();
}
