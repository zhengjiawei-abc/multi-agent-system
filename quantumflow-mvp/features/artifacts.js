// Read only the artifact identified by the server snapshot. Never synthesize a preview.
export function bindArtifacts() {
  const dialog = document.getElementById("artifactDialog");
  const name = document.getElementById("artifactName");
  const owner = document.getElementById("artifactOwner");
  const body = document.getElementById("artifactBody");
  let request;
  dialog.addEventListener("close", () => request?.abort());
  document.addEventListener("click", async event => {
    const control = event.target.closest("[data-artifact]");
    if (!control) return;
    request?.abort();
    request = new AbortController();
    const {signal} = request;
    name.textContent = "读取产物…";
    owner.textContent = "";
    body.textContent = "";
    dialog.showModal();
    try {
      const response = await fetch("/api/code-artifacts/" + encodeURIComponent(control.dataset.artifact), {signal});
      if (!response.ok) throw new Error("HTTP " + response.status);
      const artifact = await response.json();
      if (control.dataset.run && artifact.task_id !== control.dataset.run) throw new Error("产物不属于此任务");
      if (signal.aborted) return;
      name.textContent = artifact.target_key;
      owner.textContent = [artifact.task_id, artifact.agent_id, artifact.status].join(" · ");
      body.textContent = artifact.code_text;
      dialog.querySelector("pre").scrollTop = 0;
    } catch (error) {
      if (signal.aborted) return;
      name.textContent = "无法读取产物";
      body.textContent = error.message;
    }
  });
}
