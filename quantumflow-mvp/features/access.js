import { flowState } from "./state.js";
import { enterDefaultAfterAuth, setAuthStatus, storeAuthSession } from "./identity.js";

const by = id => document.getElementById(id);
const routes = new Map();
let selected = "";

export function activeConnection() {
  return routes.get(selected);
}

function drawSky() {
  const canvas = by("starField");
  const w = canvas.width = innerWidth, h = canvas.height = innerHeight;
  const ctx = canvas.getContext("2d");
  for (let row = 0; row < 42; row++) {
    for (let x = 0; x < w; x += 5) {
      const t = x / w, y = h * .86 + row * 3.7 +
        Math.sin(t * 11 - row * .04) * 24 + Math.sin(t * 17 + row * .02) * 13;
      ctx.fillStyle = "rgba(119,173,255," + (.04 + Math.random() * .19) * (1-row/42) + ")";
      ctx.fillRect(x,y,1.1,1.1);
    }
  }
}

async function google(action, body) {
  const res = await fetch("/api/auth/google/" + action, {
    method: "POST", headers: {"Content-Type":"application/json"}, body: JSON.stringify(body)
  });
  const data = await res.json();
  if (!res.ok) throw Error(data.detail || "Google 登录失败");
  return data;
}

export function setupAccess() {
  drawSky();
  window.addEventListener("resize", drawSky);
  const dialog = by("routeDialog"), list = by("routeList"), provider = by("providerType");
  const url = by("routeUrl"), key = by("routeKey"), model = by("routeModel");
  function render() {
    list.replaceChildren();
    if (!flowState.currentUser?.temporary) list.add(new Option("使用服务端默认配置", ""));
    routes.forEach(({url, model}, id) => list.add(new Option(new URL(url).host + " · " + model, id)));
    list.value = selected;
    by("routeRemove").disabled = !selected || (flowState.currentUser?.temporary && routes.size === 1);
    document.querySelectorAll("[data-routes]").forEach(button => {
      button.textContent = selected ? "链路 · " + list.selectedOptions[0].text : "配置模型链路";
    });
  }
  provider.onchange = () => {
    url.value = provider.value;
    url.readOnly = !!provider.value;
    model.value = key.value = by("routeError").textContent = "";
  };
  url.oninput = () => { key.value = ""; };
  const submit = by("routeSubmit");
  let signingIn = false;
  function open(login) {
    signingIn = login;
    by("keyNotice").hidden = !login;
    list.parentElement.hidden = login;
    submit.textContent = login ? "验证并进入工作台" : "添加并使用";
    render();
    provider.onchange();
    dialog.showModal();
  }
  by("keyStart").onclick = () => open(true);
  by("localStart").onclick = () => {
    by("localLogin").hidden = !by("localLogin").hidden;
    if (!by("localLogin").hidden) by("loginAccount").focus();
  };
  document.querySelectorAll("[data-routes]").forEach(button => {
    button.onclick = () => open(false);
  });
  list.onchange = () => { selected = list.value; render(); };
  by("routeClose").onclick = () => dialog.close();
  dialog.onclose = () => { key.value = ""; };
  by("routeRemove").onclick = () => { routes.delete(selected); selected = flowState.currentUser?.temporary ? routes.keys().next().value : ""; render(); };
  by("routeForm").onsubmit = async event => {
    event.preventDefault();
    try {
      const addr = new URL(url.value.trim());
      if (!window.isSecureContext || addr.protocol !== "https:" || addr.username || addr.password ||
          /[?#\\]/.test(url.value) || ![model.value,key.value].every(v => /^[!-~]{1,2048}$/.test(v.trim()))) {
        throw Error();
      }
      const config = {url:addr.href, model:model.value.trim(), key:key.value.trim()};
      let session;
      if (signingIn) {
        submit.disabled = true;
        submit.textContent = "正在验证…";
        const controller = new AbortController();
        dialog.addEventListener("close", () => controller.abort(), {once:true});
        try {
          const res = await fetch("/api/auth/key", {method:"POST", headers:{"Content-Type":"application/json"},
            body:JSON.stringify(config), signal:controller.signal});
          session = await res.json();
          if (!res.ok) {
            by("routeError").textContent = session.detail;
            return;
          }
          if (!dialog.open || controller.signal.aborted) return;
        } finally {
          submit.disabled = false;
          submit.textContent = "验证并进入工作台";
        }
      }
      selected = crypto.randomUUID();
      routes.set(selected, config);
      if (session) {
        storeAuthSession(session.token, session.user);
        enterDefaultAfterAuth();
      }
      provider.onchange();
      render();
      dialog.close();
    } catch (error) {
      by("routeError").textContent = error instanceof TypeError ? "无法连接，请检查服务和地址。" : "请在本机或 HTTPS 页面填写有效的 HTTPS 地址、模型和 Key。";
    }
  };
  const confirm = by("googleConfirm"), start = by("googleStart"), pin = by("googlePin");
  let ticket;
  function clearGoogle() {
    ticket = pin.value = "";
    confirm.hidden = true;
  }
  document.addEventListener("review-user", clearGoogle);
  document.addEventListener("clear-connections", () => {
    routes.clear();
    selected = "";
    provider.onchange();
    render();
    clearGoogle();
  });
  start.onclick = async () => {
    clearGoogle();
    start.disabled = true;
    try {
      const result = await google("start", {});
      if (!by("authShell").classList.contains("active")) return;
      ticket = result.ticket;
      window.open(result.url, "_blank", "noopener,noreferrer");
      confirm.hidden = false;
      setAuthStatus("在系统浏览器授权后，输入确认码。若未打开，请允许弹窗。");
    } catch (err) { setAuthStatus(err.message, "warn"); }
    finally { start.disabled = false; }
  };
  confirm.onsubmit = async event => {
    event.preventDefault();
    const current = ticket;
    try {
      const data = await google("finish", {ticket, pin:pin.value.trim()});
      if (current !== ticket) return;
      storeAuthSession(data.token, data.user);
      enterDefaultAfterAuth();
    } catch (err) { setAuthStatus(err.message, "warn"); }
    finally { clearGoogle(); }
  };
}
