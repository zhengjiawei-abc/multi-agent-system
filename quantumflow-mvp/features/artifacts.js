// The desktop shell may reuse a service started before the detail route existed.
const endpoint = "/api/code-artifacts";
const states = {validated:"已校验", generated:"已生成", rejected:"未通过", superseded:"历史版本"};
const roles = {master:"团队负责人", frontend:"前端开发", backend:"后端开发", reviewer:"代码审查者", tester:"测试工程师"};

class PreviewError extends Error {}

export async function readArtifact({artifact:id, run, role, path}, signal, get = fetch) {
  if (!/^[1-9]\d*$/.test(id)) throw new PreviewError("文件编号无效，请重新选择任务。");
  const options = {signal, cache:"no-store"};
  let response = await get(endpoint + "/" + id, options);
  const compatible = response.status === 404 || response.status === 405;
  if (compatible) response = await get(endpoint + "?limit=200", options);
  if (!response.ok) {
    if ([401,403].includes(response.status)) throw new PreviewError("没有读取权限，请检查登录状态。");
    throw new PreviewError("服务暂时无法读取文件，请稍后重试。");
  }
  const data = await response.json();
  const file = compatible && Array.isArray(data) ? data.find(row => String(row?.id) === id) : data;
  if (!file || String(file.id) !== id) {
    throw new PreviewError("未找到该版本，可能已超出旧服务的最近 200 条记录。请重新选择任务，或在队列结束后重启后端。");
  }
  if ((run && file.task_id !== run) || (role && file.agent_id !== role) || (path && file.target_key !== path)) {
    throw new PreviewError("文件与所选任务不匹配，请刷新任务列表后重新选择。");
  }
  if (typeof file.code_text !== "string" || !file.target_key) {
    throw new PreviewError("文件内容不完整，请稍后重试。");
  }
  return {file, compatible};
}

export function bindArtifacts() {
  const by = id => document.getElementById("artifact" + id);
  const dialog = by("Dialog"), name = by("Name"), owner = by("Owner"), body = by("Body");
  const note = by("Notice"), retry = by("Retry"), copy = by("Copy"), wrap = by("Wrap");
  const pre = dialog.querySelector("pre");
  let request, selection;
  async function open() {
    request?.abort();
    const controller = request = new AbortController();
    const {signal} = controller;
    const timer = setTimeout(() => controller.abort(), 12000);
    const {artifact:id, run, path} = selection;
    name.textContent = path || "读取文件…";
    owner.textContent = [run, "产物 #" + id].filter(Boolean).join(" · ");
    body.textContent = "";
    note.textContent = "正在读取此版本…";
    copy.textContent = "复制代码";
    pre.hidden = retry.hidden = by("Tools").hidden = true;
    if (!dialog.open) dialog.showModal();
    try {
      const {file, compatible} = await readArtifact(selection, signal);
      if (request !== controller || !dialog.open) return;
      name.textContent = file.target_key;
      const lines = file.code_text ? file.code_text.split("\n").length - Number(file.code_text.endsWith("\n")) : 0;
      owner.textContent = [roles[file.agent_id] || file.agent_id, file.task_id, "产物 #" + id,
        states[file.status] || file.status, lines + " 行"].filter(Boolean).join(" · ");
      note.textContent = compatible ? "兼容模式 · 已从最近记录读取此版本。队列结束后重启后端可恢复完整历史。" : "";
      body.textContent = file.code_text;
      pre.hidden = by("Tools").hidden = false;
      pre.scrollTo(0,0);
    } catch (error) {
      if (request !== controller || !dialog.open) return;
      name.textContent = path || "暂时无法打开文件";
      note.textContent = signal.aborted ? "读取超时，请检查服务连接后重试。" :
        error instanceof PreviewError ? error.message : "无法连接到工作台服务，请检查后端是否正在运行。";
      retry.hidden = false;
    } finally {
      clearTimeout(timer);
    }
  }

  dialog.addEventListener("close", () => {
    if (dialog.open) return;
    request?.abort();
    request = null;
    body.textContent = "";
  });
  retry.onclick = open;
  wrap.onclick = () => {
    const active = pre.classList.toggle("wrapped");
    wrap.setAttribute("aria-pressed", String(active));
    wrap.textContent = active ? "取消换行" : "自动换行";
  };
  copy.onclick = async () => {
    const current = request;
    try {
      await navigator.clipboard.writeText(body.textContent);
      if (request === current) copy.textContent = "已复制";
    } catch {
      if (request !== current) return;
      window.getSelection().selectAllChildren(body);
      note.textContent = "已选中全文，请按 Ctrl+C 复制。";
    }
  };
  document.addEventListener("click", event => {
    const control = event.target.closest("[data-artifact]");
    if (!control) return;
    selection = {...control.dataset};
    open();
  });
}
