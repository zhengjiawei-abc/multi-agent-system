from __future__ import annotations

import ast
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any, Dict

from patch_service import (
    validate_code_text,
)


def validate_project_delivery(project_path: Path) -> Dict[str, Any]:
    if (project_path / "package.json").exists():
        required = [
            project_path / "README.md",
            project_path / "package.json",
            project_path / "index.html",
            project_path / "src" / "main.js",
            project_path / "src" / "App.vue",
            project_path / "src" / "style.css",
        ]
        missing = [str(path.relative_to(project_path)) for path in required if not path.exists()]
        if missing:
            return {"ok": False, "reason": f"缺少文件：{', '.join(missing)}"}
        compat = validate_cross_language_compatibility(project_path)
        if not compat["ok"]:
            return {
                "ok": True,
                "reason": "Vue3 项目结构完整；静态语义提示不阻断运行验证：" + compat["reason"],
            }
        return {
            "ok": True,
            "reason": "Vue3 前端项目结构完整，跨语言/运行入口兼容门禁通过，可 npm install 后运行。",
        }
    required = [
        project_path / "README.md",
        project_path / "requirements.txt",
        project_path / "app" / "main.py",
        project_path / "app" / "static" / "index.html",
        project_path / "start.ps1",
    ]
    missing = [path.name for path in required if not path.exists()]
    if missing:
        return {"ok": False, "reason": f"缺少文件：{', '.join(missing)}"}
    try:
        ast.parse((project_path / "app" / "main.py").read_text(encoding="utf-8"))
    except SyntaxError as exc:
        return {"ok": False, "reason": f"app/main.py 语法错误 line {exc.lineno}"}
    compat = validate_cross_language_compatibility(project_path)
    if not compat["ok"]:
        return {
            "ok": True,
            "reason": "Python 项目结构完整；静态语义提示不阻断运行验证：" + compat["reason"],
        }
    return {"ok": True, "reason": "项目结构完整，Python 语法和跨语言接口兼容门禁通过，可解压后安装依赖运行。"}


def inspect_imported_project_runtime(project_path: Path) -> Dict[str, Any]:
    if (project_path / "package.json").exists():
        return {"ok": True, "reason": "检测到 package.json，将按 npm dev/start 脚本启动。"}
    if (project_path / "app" / "main.py").exists():
        return {"ok": True, "reason": "检测到 FastAPI app/main.py，将按 uvicorn 启动。"}
    if (project_path / "index.html").exists():
        return {"ok": True, "reason": "检测到 index.html，将按静态网页启动。"}
    return {"ok": False, "reason": "未检测到 package.json、index.html 或 app/main.py，暂不登记为可运行项目。"}


def validate_cross_language_compatibility(project_path: Path) -> Dict[str, Any]:
    if (project_path / "package.json").exists():
        package_text = (project_path / "package.json").read_text(encoding="utf-8", errors="ignore")
        html_text = (project_path / "index.html").read_text(encoding="utf-8", errors="ignore")
        main_text = (project_path / "src" / "main.js").read_text(encoding="utf-8", errors="ignore")
        test_text = (project_path / "tests" / "book.spec.js").read_text(encoding="utf-8", errors="ignore")
        checks = [
            ("package.json 缺少 test 脚本", '"test"' in package_text),
            ("index.html 缺少浏览器模块入口", 'type="module"' in html_text),
            ("src/main.js 缺少 Vue3 挂载入口", "createApp" in main_text),
            ("测试文件缺少兼容性断言", "assert" in test_text),
        ]
    else:
        backend_text = (project_path / "app" / "main.py").read_text(encoding="utf-8", errors="ignore")
        frontend_text = (project_path / "app" / "static" / "app.js").read_text(
            encoding="utf-8", errors="ignore"
        )
        test_text = (project_path / "tests" / "test_smoke.py").read_text(encoding="utf-8", errors="ignore")
        def module_text(folder, pattern):
            return "\n".join(file.read_text("utf8", errors="ignore")
                             for file in (project_path / folder).glob(pattern) if file.is_file() and not file.is_symlink())

        backend_text += "\n" + module_text("app/modules", "*.py")
        frontend_text += "\n" + module_text("app/static/modules", "*.js")
        test_text += "\n" + module_text("tests", "test_*.py")
        # Compare actual route prefixes rather than requiring a particular demo domain.
        def routes(text: str) -> set[str]:
            return set(re.findall(r"/api/([A-Za-z0-9_-]+)", text)) - {"health"}

        api = routes(backend_text)
        checks = [
            ("后端缺少 /api/health", "/api/health" in backend_text),
            ("未识别出业务 API", bool(api)),
            ("未识别出前后端共用的业务路径", bool(api & routes(frontend_text))),
            ("未识别出测试覆盖的业务路径", bool(api & routes(test_text))),
        ]
    failed = [reason for reason, ok in checks if not ok]
    if failed:
        return {
            "ok": False,
            "reason": "静态检查提示：" + "；".join(failed),
        }
    return {"ok": True, "reason": "跨语言兼容性门禁通过。"}


def validate_generated_code(target_key: str, code_text: str) -> Dict[str, Any]:
    if not code_text.strip():
        return {"ok": False, "reason": "产物为空，拒绝进入代码区。"}
    # A quote inside a JS regex is not a string delimiter. Prefer a syntax
    # parser to the generic bracket scanner; --check never executes the file.
    node = shutil.which("node") if target_key.endswith(".js") else None
    if node:
        try:
            checked = subprocess.run(
                [node, "--check", *(["--input-type=module"] if "/modules/" in target_key or "/src/" in target_key else []), "-"],
                input=code_text.encode("utf-8"),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=8,
            )
        except (OSError, subprocess.TimeoutExpired):
            return {"ok": False, "reason": "Node.js 语法校验不可用。"}
        return {
            "ok": checked.returncode == 0,
            "language": "javascript",
            "reason": "Node.js 语法校验通过。" if not checked.returncode else "JavaScript 语法错误。",
        }
    validation = validate_code_text(target_key, code_text)
    if not validation["ok"]:
        return validation
    language = validation.get("language", "text")
    return {"ok": True, "reason": f"{language} 兼容性校验通过，可进入 Review。", "language": language}


def is_legacy_stub_artifact(artifact: Dict[str, Any]) -> bool:
    code_text = str(artifact.get("code_text") or "")
    target_key = str(artifact.get("target_key") or "")
    return (
        "def task_api_task_" in code_text
        or "_summary_task_" in code_text
        or "quantumflow_generated_result" in code_text
        or "quantumflow_llm_plugin_candidate" in code_text
        or "quantumflowGeneratedResult" in code_text
        or (target_key == "runtime/server.py" and "ready_for_review" in code_text and "return {" in code_text)
    )


def check_team_file(path: str, body: str) -> dict:
    result = validate_generated_code(path, body)
    if not result["ok"]:
        return result

    def reject(reason: str) -> dict:
        return {"ok": False, "reason": reason}

    if path.endswith("review-checklist.md"):
        verdict, _, evidence = body.strip().partition("\n")
        if verdict.strip() not in {"PASS", "REVISE frontend", "REVISE backend", "REVISE tester"} or not evidence.strip():
            return reject("首行只能写 PASS 或 REVISE 加单个角色。PASS 后不附带角色。第二行必须给出依据。")
    if path.endswith(".py"):
        try:
            tree = ast.parse(body)
        except SyntaxError as exc:
            return reject(f"Python 第 {exc.lineno} 行：{exc.msg}")
        if any(isinstance(node, ast.Name) and node.id == "NotImplementedError" for node in ast.walk(tree)):
            return reject("仍有未实现的函数。")
        if path.endswith("test_smoke.py"):
            tests = [node for node in ast.walk(tree)
                     if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name.startswith("test_")]
            checks = [node for fn in tests for node in ast.walk(fn)
                      if isinstance(node, ast.Assert) and not isinstance(node.test, ast.Constant)]
            if len(checks) < 2 or not any(isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute)
                                         and n.func.attr in {"post", "put", "delete", "get", "patch", "request"}
                                         for n in ast.walk(tree)):
                return reject("需要真实 HTTP 请求及至少两个非空断言，检查业务结果和异常边界。")
    if path.endswith("book.spec.js") and not re.search(r"\bassert(?:\.\w+)?\s*\(", body):
        return reject("缺少 Node 可执行断言。")
    if path.endswith((".js", ".vue", ".py")) and re.search(
        r"(?im)^\s*(?://|#|/\*)\s*(?:TODO\b|FIXME\b|其余.*省略|此处省略)", body
    ):
        return reject("存在待实现或省略的代码。")
    return result
