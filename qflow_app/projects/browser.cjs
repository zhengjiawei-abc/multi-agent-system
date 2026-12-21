// Only the trusted runner controls Electron. Project code runs in a sandboxed renderer.
const {app, BrowserWindow} = require("electron");
const fs = require("node:fs");
const [url, plan, report, profile] = JSON.parse(process.env.QF_BROWSER_JOB);
app.setPath("userData", profile);
app.disableHardwareAcceleration();
const wait = ms => new Promise(resolve => setTimeout(resolve, ms));
let index = 0, action = "load";
function finish(ok, message) {
  fs.writeFileSync(report, JSON.stringify({ok, index, action, message}));
  app.exit(ok ? 0 : 1);
}
function interact([op, selector, expected]) {
  const el = document.querySelector(selector);
  const visible = el && el.getClientRects().length && getComputedStyle(el).visibility !== "hidden";
  if (!visible) return false;
  if (op === "contains") return el.innerText.includes(expected);
  if (op === "absent") return !el.innerText.includes(expected);
  if (el.disabled) return false;
  if (op === "click") el.click();
  else if (op === "fill") {
    el.focus();
    el.value = expected;
    for (const type of ["input", "change"]) el.dispatchEvent(new Event(type, {bubbles:true}));
  } else throw Error("unknown action");
  return true;
}
app.whenReady().then(async () => {
  const win = new BrowserWindow({show:false,width:1280,height:900, webPreferences:{
    sandbox:true,contextIsolation:true,nodeIntegration:false,partition:"acceptance",backgroundThrottling:false
  }});
  const page = win.webContents;
  let scriptError = false;
  page.session.setPermissionRequestHandler((_w,_p,done) => done(false));
  page.session.on("will-download", e => e.preventDefault());
  page.session.webRequest.onBeforeRequest((r,done) => done({cancel:
    !r.url.startsWith(url) && !r.url.startsWith("data:") && !r.url.startsWith("blob:"+url)
  }));
  page.setWindowOpenHandler(() => ({action:"deny"}));
  page.on("console-message", (_e,d) => {
    if (d?.level === "error" && /Uncaught|SyntaxError|ReferenceError/.test(d.message)) scriptError = true;
  });
  const steps = JSON.parse(fs.readFileSync(plan,"utf8"));
  await win.loadURL(url);
  for (const step of steps) {
    index++;
    action = step[0];
    if (action === "reload") { await win.loadURL(url); continue; }
    let passed = false;
    for (let n = 0; n < 40; n++) {
      const code = "(" + interact.toString() + ")(" + JSON.stringify(step) + ")";
      if (await page.executeJavaScriptInIsolatedWorld(1001, [{code}])) {
        passed = true;
        break;
      }
      await wait(100);
    }
    if (!passed) return finish(false, "selector or expected state not reached");
    await wait(120);
  }
  finish(!scriptError, scriptError ? "uncaught script error" : "passed");
}).catch(() => finish(false,"page or selector error"));
