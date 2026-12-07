"""Free 3D scenes: one small program per scene, written only for that sentence.

The user, 2026-12-06, of a video whose every scene is a 3D set built for its sentence: "How are they
producing this videos scenes that so closely resemble the script?" Our scene writer filled in a fixed scene
form (settings, kit kinds, library models on a line); a free scene is a program instead: the set, the things
in it, the numbers on plates and the camera, made for one beat. static/explainer/freescene.js is the kit a
program draws with and the small runtime that plays it.

This module is the part that keeps a program safe and honest before it is ever played:
  - lint(): what a program may not contain (the page's security policy is the real wall: it allows no
    network to any script; the lint catches a wrong program early and says why);
  - syntax_error(): where it does not parse;
  - check_scene(): the program runs in a headless Chrome with a throwaway profile and that same policy. A
    program that throws, never finishes, shows nothing or is too heavy is refused, with the reason in words
    a scene writer can act on. A program that passes comes back with stills of itself.
A program's text is the BODY of `function (S, THREE, Math) { ... }`; it may return `function (t) { ... }`.
"""
from __future__ import annotations

import asyncio
import io
import json
import re
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

ASSET_DIR = Path(__file__).resolve().parent / "static" / "explainer"
CODE_MAX = 24000            # characters of one program
TRI_MAX = 400_000           # triangles drawn in one frame (the render draws in software: more is minutes a scene)
FRAME_S_MAX = 4.0           # seconds to draw one still in the check: slower than this is too slow to render
BUILD_MS_MAX = 6000         # a program builds its set in this long, or it is too heavy for a render worker
CHECK_TIMEOUT = 75.0        # seconds for the whole check (a loop that never ends is stopped here)
BLANK_SPREAD = 2.0          # a still whose brightness varies less than this is one flat colour
EMPTY_TRIS = 4              # the sky and the ground alone are this many triangles: nothing else is in the picture
STAGE_W, STAGE_H = 1920, 1080
# Names a program gets as empty: it draws from the time alone, with the kit, and touches nothing else.
SHADOWED = ("Date", "performance", "window", "document", "globalThis", "self", "top", "parent", "frames",
            "fetch", "XMLHttpRequest", "WebSocket", "EventSource", "Worker", "SharedWorker", "navigator",
            "location", "history", "localStorage", "sessionStorage", "indexedDB", "caches", "setTimeout",
            "setInterval", "requestAnimationFrame", "queueMicrotask", "Function", "importScripts", "postMessage",
            "XVFree", "alert", "confirm", "prompt", "open", "close")
PARAMS = ("S", "THREE", "Math") + SHADOWED
CSP = "default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; font-src data:"

_BANNED = (
    (r"</\s*script", "it has a closing script tag in it"),
    (r"<!--", "it has an HTML comment in it"),
    (r"\bimport\s*\(|^\s*import\s|\brequire\s*\(", "it loads other code (import / require): everything it needs is S and THREE"),
    (r"\beval\s*\(|\bnew\s+Function\b|\bFunction\s*\(", "it builds code from text (eval / Function)"),
    (r"\.constructor\b|\[\s*['\"]constructor['\"]\s*\]|__proto__|\bprototype\b", "it reaches into constructors or prototypes"),
    (r"\bwhile\s*\(\s*(true|1)\s*\)|\bfor\s*\(\s*;\s*;\s*\)", "it has a loop with no end"),
    (r"\b(fetch|XMLHttpRequest|WebSocket|EventSource|navigator|localStorage|sessionStorage|indexedDB)\b",
     "it reaches for the network or the browser's storage: a scene has neither"),
    (r"\b(document|window|globalThis)\s*[.\[]", "it reaches for the page (document / window): a scene draws with S and THREE only"),
    (r"\b(setTimeout|setInterval|requestAnimationFrame)\s*\(", "it uses a timer: return function (t) { ... } and work from t"),
    (r"\bDate\s*[.(]|\bnew\s+Date\b|\bperformance\s*\.", "it reads the clock: every frame must come from t alone"),
)


def lint(code: str) -> list:
    """What is wrong with a program before it is run, in words for whoever wrote it. [] when nothing is."""
    code = str(code or "")
    out = []
    if not code.strip():
        return ["the program is empty"]
    if len(code) > CODE_MAX:
        out.append(f"it is {len(code):,} characters long (at most {CODE_MAX:,}): build the set with loops and S.rows, not line by line")
    bare = _without_strings(code)
    for pat, why in _BANNED:
        if re.search(pat, bare, flags=re.M | re.I if "script" in pat else re.M):
            out.append(why)
    return out


def _without_strings(code: str) -> str:
    """The program with its comments and the insides of its quoted strings blanked, so a word inside a
    label ("the window of risk") is not read as code. Template strings keep their ${...} parts."""
    out, i, n = [], 0, len(code)
    while i < n:
        c = code[i]
        two = code[i:i + 2]
        if two == "//":
            j = code.find("\n", i)
            i = n if j < 0 else j
        elif two == "/*":
            j = code.find("*/", i + 2)
            i = n if j < 0 else j + 2
            out.append(" ")
        elif c in "'\"":
            j = i + 1
            while j < n and code[j] != c:
                j += 2 if code[j] == "\\" else 1
            out.append(c + c)
            i = j + 1
        elif c == "`":
            j, depth, keep = i + 1, 0, []
            while j < n and (code[j] != "`" or depth):
                if code[j] == "\\":
                    j += 2
                    continue
                if code[j:j + 2] == "${":
                    depth += 1
                    j += 2
                    continue
                if code[j] == "}" and depth:
                    depth -= 1
                elif depth:
                    keep.append(code[j])
                j += 1
            out.append("`" + "".join(keep) + "`")
            i = j + 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def register_script(sid: str, code: str) -> str:
    """The program as its own script block: a program that does not parse stops only itself."""
    body = str(code or "").replace("</", "<\\/").replace("<!--", "<\\!--")
    return (f"<script>XVFree.register({json.dumps(str(sid))}, function ({', '.join(PARAMS)}) {{\n\"use strict\";\n"
            f"{body}\n}});</script>")


def syntax_error(code: str) -> str:
    """Where the program does not parse ("" when it does, or when there is no node to ask: the browser
    check finds it then, without the line)."""
    node = shutil.which("node")
    if not node:
        return ""
    with tempfile.TemporaryDirectory(prefix="free-syntax-") as d:
        f = Path(d) / "scene.js"
        f.write_text(f"(function ({', '.join(PARAMS)}) {{\n\"use strict\";\n{code}\n}});\n", encoding="utf-8")
        r = subprocess.run([node, "--check", str(f)], capture_output=True, text=True, timeout=30)
    if r.returncode == 0:
        return ""
    lines = [x for x in (r.stderr or "").splitlines() if x.strip()]
    where = re.search(r":(\d+)\s*$", lines[0]) if lines else None
    what = next((x.strip() for x in lines if x.strip().startswith("SyntaxError")), "SyntaxError")
    src = lines[1].strip()[:120] if len(lines) > 1 else ""
    line = max(1, int(where.group(1)) - 2) if where else 0
    return f"{what}" + (f" at line {line}" if line else "") + (f": {src}" if src else "")


def _inline(js: str) -> str:
    return js.replace("</script", "<\\/script")


def check_page(scenes: dict) -> str:
    """A page with nothing but the kit and these scenes ({sid: {"code", "data": {t0, t1, words, images}}}),
    played the way the video's own page is (window.__ready, window.__seek(t))."""
    three = (ASSET_DIR / "three.min.js").read_text(encoding="utf-8")
    kit = (ASSET_DIR / "freescene.js").read_text(encoding="utf-8")
    data = {str(sid): s.get("data") or {} for sid, s in scenes.items()}
    return ("<!doctype html><html><head><meta charset=\"utf-8\">"
            f"<meta http-equiv=\"Content-Security-Policy\" content=\"{CSP}\">"
            "<style>html,body{margin:0;background:#000;overflow:hidden}"
            f"#free3d{{position:absolute;left:0;top:0;width:{STAGE_W}px;height:{STAGE_H}px;display:none}}</style></head><body>"
            f"<canvas id=\"free3d\" width=\"{STAGE_W}\" height=\"{STAGE_H}\"></canvas>"
            f"<script>{_inline(three)}</script>\n<script>{_inline(kit)}</script>\n"
            "<script>window.__freeParse = []; window.addEventListener('error', function (e) { "
            "window.__freeParse.push(String(e.message || e)); });"
            f"XVFree.setData({json.dumps(data).replace('</', '<' + chr(92) + '/')}); "
            f"XVFree.mount(document.getElementById('free3d'), {STAGE_W}, {STAGE_H});</script>\n"
            + "\n".join(register_script(sid, s.get("code") or "") for sid, s in scenes.items())
            + "\n<script>window.__seek = function (t) { return XVFree.paint(t); }; window.__ready = Promise.resolve(true);</script>"
            "</body></html>")


def _spread(png: bytes) -> float:
    """How much a still's brightness varies (0: one flat colour)."""
    from PIL import Image, ImageStat
    im = Image.open(io.BytesIO(png)).convert("L").resize((96, 54))
    return float(ImageStat.Stat(im).stddev[0])


def check_scene(code: str, data: dict, *, sid: str = "scene", at: tuple = (0.06, 0.5, 0.96), scale: float = 0.5,
                timeout: float = CHECK_TIMEOUT, chrome: Optional[tuple] = None) -> dict:
    """Run one program the way the video would and say whether it may be played.

    {"ok": True, "stills": [png, ...], "stats": {tris, calls, buildMs, misses, dur}} or
    {"ok": False, "stage": "lint" | "syntax" | "run", "error": "..."}; "unchecked": True when there is no
    Chrome to run it in (it passed the lint and the syntax check only)."""
    problems = lint(code)
    if problems:
        return {"ok": False, "stage": "lint", "error": "The program was refused: " + "; ".join(problems) + "."}
    bad = syntax_error(code)
    if bad:
        return {"ok": False, "stage": "syntax", "error": "The program does not parse: " + bad}
    import explainer_video as xv
    chrome = chrome or xv.find_chrome()
    if not chrome:
        return {"ok": True, "unchecked": True, "stills": [], "stats": {}}
    t0, t1 = float(data.get("t0") or 0), float(data.get("t1") or 0)
    if t1 - t0 < 0.3:
        return {"ok": False, "stage": "run", "error": "The scene has no length."}
    work = Path(tempfile.mkdtemp(prefix="free-check-"))
    page = work / "scene.html"
    page.write_text(check_page({sid: {"code": code, "data": data}}), encoding="utf-8")
    times = [t0 + (t1 - t0) * f for f in at]

    async def go() -> dict:
        async with xv._Chrome(*chrome) as ch:
            await ch.open(page, scale)
            parse = json.loads(await ch.evaluate("JSON.stringify(window.__freeParse || [])"))
            if not await ch.evaluate(f"XVFree.has({json.dumps(sid)})"):
                return {"ok": False, "stage": "syntax", "error": "The program does not parse: " + (parse[0] if parse else "it did not load")}
            first = await ch.evaluate(f"XVFree.paint({times[0]:.4f})")
            err = json.loads(await ch.evaluate("JSON.stringify(XVFree.errors())"))
            if err.get(sid) or not first:
                return {"ok": False, "stage": "run", "error": "The program stopped: " + (err.get(sid) or "it drew nothing")}
            for _ in range(160):                         # its pictures (a capture on a screen) are in before the stills
                if not await ch.evaluate("XVFree.pending()"):
                    break
                await asyncio.sleep(0.05)
            stills, slowest = [], 0.0
            for t in times:
                began = time.monotonic()
                stills.append(await ch.frame(t))
                slowest = max(slowest, time.monotonic() - began)
                err = json.loads(await ch.evaluate("JSON.stringify(XVFree.errors())"))
                if err.get(sid):
                    return {"ok": False, "stage": "run", "error": f"The program stopped at {t - t0:.1f} s: {err[sid]}"}
            stats = json.loads(await ch.evaluate(f"JSON.stringify(XVFree.stats({json.dumps(sid)}))") or "null") or {}
            stats["frameS"] = round(slowest, 2)
            return {"ok": True, "stills": stills, "stats": stats}

    try:
        res = asyncio.run(asyncio.wait_for(go(), timeout))
    except asyncio.TimeoutError:
        return {"ok": False, "stage": "run", "error": f"The scene did not finish drawing in {timeout:.0f} s: a loop that "
                "never ends, or far too many things. Build big numbers of things with S.rows."}
    except Exception as e:  # noqa: BLE001 - the browser itself failed: say so, do not play the scene
        return {"ok": False, "stage": "run", "error": f"The scene could not be checked ({str(e)[:200]})."}
    finally:
        shutil.rmtree(work, ignore_errors=True)
    if not res.get("ok"):
        return res
    stats = res["stats"]
    if int(stats.get("tris") or 0) > TRI_MAX:
        return {"ok": False, "stage": "run", "error": f"The scene is too heavy: {int(stats['tris']):,} triangles in a frame "
                f"(at most {TRI_MAX:,}). Use simpler shapes or fewer copies."}
    if float(stats.get("frameS") or 0) > FRAME_S_MAX:
        return {"ok": False, "stage": "run", "error": f"The scene is too slow to draw ({stats['frameS']:.1f} s a frame): "
                "fewer or simpler things, and no shadows on the big rows (S.rows(..., {shadows: false}))."}
    if int(stats.get("buildMs") or 0) > BUILD_MS_MAX:
        return {"ok": False, "stage": "run", "error": f"The scene takes {int(stats['buildMs']) / 1000:.1f} s to build "
                f"(at most {BUILD_MS_MAX / 1000:.0f} s). Build fewer things, or with S.rows."}
    if int(stats.get("tris") or 0) <= EMPTY_TRIS or all(_spread(png) < BLANK_SPREAD for png in res["stills"]):
        return {"ok": False, "stage": "run", "error": "The scene shows nothing: only the sky and the ground are in the "
                "picture at its end. Put the things in front of the camera (S.shot) and light them."}
    return res


def scene_words(words: list, n0: float, n1: float) -> list:
    """The narration's words said in [n0, n1) as [[word, seconds from n0], ...] for a scene's S.at()."""
    out = []
    for w in words or []:
        t = float(w.get("start") or 0)
        if n0 - 1e-6 <= t < n1:
            out.append([str(w.get("text") or ""), round(t - n0, 3)])
    return out
