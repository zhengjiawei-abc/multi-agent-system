"""Bounded full snapshots: each role owns its module namespace."""
import json
import re

from .validation import check_team_file

PLAN = "tests/browser.json"
MARKER = re.compile(r"^@@file[ \t]+([^\r\n]+)\r?$", re.M)


def instructions(role, target):
    main = target.removeprefix("project/")
    vue = main.startswith("src/") or main.endswith(".spec.js")
    extra = {
        "frontend": ("src/components/*.vue、src/modules/*.js、src/style.css" if vue else
                     "app/static/modules/*.js、app/static/styles.css。主脚本是普通 JS，用 import('/static/modules/xxx.js') 加载模块"),
        "backend": "app/modules/*.py，绝对导入 app.modules.xxx",
        "tester": ("tests/browser.json 必须提供；" + ("" if vue else "可另加 tests/test_*.py。") +
                   '按实际 DOM 编写浏览器验收 JSON 数组，每步为字符串数组，例：'
                   '[["fill","#title","验收样例"],["click","button.save"],["contains","#list","验收样例"]]'
                   '。还可使用 ["reload"]、["absent","选择器","文本"]。'
                   '至少一次点击及之后的可见业务结果断言，不能仅检查静态标题。'),
    }
    if role not in extra or main.endswith(".md"):
        return ""
    return (f"\n本轮按文件组输出，取代单文件格式。主文件 {main} 必须包含。"
            f"可用路径：{extra[role]}。文件名仅英文数字下划线短横线。"
            "根据功能自主拆分，复杂逻辑必须分模块，入口实际引用各模块。"
            "每个文件以独占一行 @@file 相对路径 开始，下一行起为完整源码，无围栏或结束标记。"
            "最多 8 个文件；返工时重发全部保留文件，未列出的扩展文件将被移除。")


def allowed(role, main, path):
    if path == main:
        return True
    patterns = {
        "frontend": (r"src/(?:components/[\w-]+\.vue|modules/[\w-]+\.js|style\.css)"
                     if main.startswith("src/") else r"app/static/(?:modules/[\w-]+\.js|styles\.css)"),
        "backend": r"app/modules/[\w-]+\.py" if main.endswith(".py") else r"(?!)",
        "tester": r"tests/test_[\w-]+\.py" if main.endswith(".py") else r"(?!)",
    }
    return (role == "tester" and path == PLAN) or bool(
        re.fullmatch(patterns.get(role, r"(?!)"), path, re.ASCII)
        and not re.fullmatch(r"(?i:con|prn|aux|nul|com[0-9]|lpt[0-9])", path.split("/")[-1].split(".")[0])
        and not path.split("/")[-1].startswith("__") and len(path) <= 110
    )


def parse_plan(text):
    steps = json.loads(text)
    if not isinstance(steps, list) or not 2 <= len(steps) <= 24:
        raise ValueError("浏览器计划需要 2–24 步")
    clicked = asserted = False
    for step in steps:
        if (not isinstance(step, list) or not step or
                not all(isinstance(s, str) and s.strip() and len(s) <= 250 for s in step)
                or len(step) != {"click": 2, "fill": 3, "contains": 3, "absent": 3, "reload": 1}.get(step[0])):
            raise ValueError("浏览器操作格式错误")
        clicked |= step[0] == "click"
        asserted |= clicked and step[0] in ("contains", "absent")
    if not asserted:
        raise ValueError("需要点击后断言业务结果")
    return steps


def unpack(role, target, text):
    main = target.removeprefix("project/")
    try:
        marks = list(MARKER.finditer(text))
        if len(marks) > 8 or len(text) > 48000 or (marks and text[:marks[0].start()].strip()):
            raise ValueError("文件数量、总长度或首行格式错误")
        files = {} if marks else {main: text}
        for i, mark in enumerate(marks):
            path = mark[1].strip().removeprefix("project/")
            if path.casefold() in {key.casefold() for key in files} or not allowed(role, main, path):
                raise ValueError("重复或越权路径：" + path[:110])
            end = marks[i+1].start() if i+1 < len(marks) else len(text)
            files[path] = text[mark.end():end].strip("\r\n")
        if main not in files or (role == "tester" and PLAN not in files):
            raise ValueError("缺少主文件或 tests/browser.json")
        for path, body in files.items():
            if not body.strip():
                raise ValueError(path + " 不能为空")
            if path.startswith("app/modules/") and not path.split("/")[-1][:-3].isidentifier():
                raise ValueError("Python 模块名不是有效标识符")
            if path == PLAN:
                parse_plan(body)
                continue
            result = check_team_file("project/" + path, body)
            if not result["ok"]:
                raise ValueError(path + "：" + result["reason"])
        return {"ok": True, "reason": f"{len(files)} 个文件校验通过",
                "files": {"project/" + k: v for k, v in files.items()}}
    except (ValueError, RecursionError) as error:
        return {"ok": False, "reason": str(error)[:320]}
