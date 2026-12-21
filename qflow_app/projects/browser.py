"""Local-only acceptance for generated web projects, in a clean working copy."""
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.request import build_opener, ProxyHandler

from quantumflow_core.verifier import VerificationStep
from .bundles import PLAN, parse_plan

RUNNER = Path(__file__).with_suffix(".cjs")


def check_browser(project):
    name = "browser.flow"
    installed = RUNNER.parents[2] / "desktop-electron/node_modules/electron/dist/electron.exe"
    binary = Path(os.getenv("QF_ELECTRON_BIN") or installed)
    if not binary.is_file() or not RUNNER.is_file():
        return VerificationStep(name, "blocked", reason="缺少 Electron，请配置 QF_ELECTRON_BIN")
    try:
        steps = parse_plan((project / PLAN).read_text("utf8"))
        with tempfile.TemporaryDirectory(prefix="qf-ui-") as tmp:
            root = Path(tmp)
            profile = root / "profile"
            profile.mkdir()
            plan, report = root / "steps.json", root / "result.json"
            plan.write_text(json.dumps(steps), "utf8")
            with socket.socket() as sock:
                sock.bind(("127.0.0.1", 0))
                port = str(sock.getsockname()[1])
            url = "http://127.0.0.1:" + port + "/"
            if (project / "package.json").exists():
                cwd = project / "dist"
                command = ["http.server", port, "--bind", "127.0.0.1"]
            else:
                cwd = root / "project"
                shutil.copytree(project / "app", cwd / "app", ignore=shutil.ignore_patterns(
                    "*.db*", "*.sqlite*", "__pycache__"))
                command = ["uvicorn", "app.main:app", "--host", "127.0.0.1", "--port", port]
            env = {k: v for k, v in os.environ.items() if k.upper() in {
                "SYSTEMROOT", "PATH", "TEMP", "TMP", "USERPROFILE", "APPDATA", "LOCALAPPDATA",
                "HOME", "WINDIR", "COMSPEC", "PATHEXT", "LANG"
            }}
            opts = dict(env=env, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            proc = subprocess.Popen([sys.executable, "-m", *command], cwd=cwd, **opts)
            try:
                opener = build_opener(ProxyHandler({}))
                for _ in range(80):
                    time.sleep(.15)
                    if proc.poll() is not None:
                        return VerificationStep(name, "failed", reason="预览服务启动失败")
                    try:
                        with opener.open(url, timeout=.6):
                            break
                    except OSError:
                        continue
                else:
                    return VerificationStep(name, "failed", reason="预览首页不可用")
                env["QF_BROWSER_JOB"] = json.dumps([url, str(plan), str(report), str(profile)])
                run = subprocess.run([str(binary.resolve()), str(RUNNER)], cwd=root, timeout=65, **opts)
                if not report.exists():
                    return VerificationStep(name, "blocked", reason="Electron 未返回验收报告")
                result = json.loads(report.read_text("utf8"))
                n = result["index"]
                ok = run.returncode == 0 and result["ok"] and n == len(steps)
                detail = f"浏览器 {n}/{len(steps)} 步：" + result["message"]
                if not ok and n:
                    detail += " " + json.dumps(steps[n-1], ensure_ascii=False)
                return VerificationStep(name, "passed" if ok else "failed", output=detail,
                                        reason="" if ok else detail)
            finally:
                if proc.poll() is None:
                    proc.terminate()
                proc.wait(timeout=8)
    except (OSError, ValueError, subprocess.TimeoutExpired) as exc:
        return VerificationStep(name, "blocked", reason=f"浏览器验收环境异常：{type(exc).__name__}")


def with_browser(report, project):
    if report.ok and (project / PLAN).is_file():
        step = check_browser(project)
        report.steps.append(step)
        report.ok = step.status == "passed"
        report.summary += " " + (step.reason or step.output)
    return report
