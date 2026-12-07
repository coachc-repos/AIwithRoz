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


# ---------------------------------------------------------------------------
# The scene writer: Claude writes one program for one beat (the kit's reference and the rules below are
# what it is given), the check runs it, a refused program goes back once with the reason, and only a
# program that plays is saved. One Claude call a scene, two when it needs the repair.
# ---------------------------------------------------------------------------
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["idea", "code"],
          "properties": {"idea": {"type": "string", "description": "One plain sentence: what the viewer sees."},
                         "code": {"type": "string", "description": "The program: the body of function (S, THREE, Math)."}}}
PICTURE_PX = 1600           # a capture on a screen is at most this wide in the page
PICTURES_MAX = 3
WRITE_MAX_TOKENS = 20000

KIT_DOC = """THE KIT (S). Units are metres, y is up. A thing's position `at: [x, y, z]` is the middle of its BASE: y 0 stands on the ground.
The camera sees with a 32 degree lens: at a distance d it sees about 1.0 x d metres across and 0.57 x d metres high.

The place
- S.sky(name) : 'day', 'noon', 'dusk', 'night', 'studio' (light and plain), 'dark', 'space', 'desert'; or S.sky(['#top', '#bottom']). S.sky(name, {haze: 300}) fades far things into the horizon.
- S.sun({from: [x, y, z], reach: 60, power: 2.1, shadows: true}) : where the light comes from; `reach` is how far from the middle shadows are drawn (cover your set).
- S.ground({color: '#cfd4da', size: 600, grid: 4, line: 'rgba(0,0,0,0.15)'}) : the floor; `grid` draws lines every so many metres.

Shapes (each returns a THREE.Mesh already in the scene; the colour is a CSS colour)
- S.box(w, h, d, color, at)   S.cyl(r, h, color, at, {top: r2, sides: 32})   S.cone(r, h, color, at)   S.ball(r, color, at)
- S.slab(w, d, color, at) : a flat mark on the ground (a road, a pad, a painted line).
- S.tube([[x, y, z], ...], r, color) : a pipe or a cable through points (here y is the real height).
- S.group(at) : an empty holder; pass {parent: group} as the last argument of a shape to build a thing from parts, then move the group.
- S.mat(color, {gloss: 0.6, metal: 0.8, glow: true, opacity: 0.5}) : a material you can pass in place of a colour.
- S.rows(mesh, {nx, nz, ny, dx, dz, dy, at, shadows, each}) : MANY copies of one mesh in a grid, drawn as one thing. Use it for anything you need more than about 20 of (racks, houses, panels, seats, trucks). `each(p, ix, iy, iz, i)` may change p.x, p.y, p.z, p.turn, p.scale or set p.skip = true for one copy.
- Anything else: THREE is three.js r149 (THREE.Mesh, THREE.Shape, THREE.ExtrudeGeometry, THREE.LatheGeometry ...). Add what you make to S.root.

Words and pictures (always through the kit: never build letters from shapes)
- S.plate({big: '770,000', small: 'chips by October', w: 5, at, face: true}) : a number on a dark plaque; `w` is its width, `at` its lower edge, `face: true` keeps it turned to the camera; {tone: 'light'} for a light plaque.
- S.hud({big, small, corner: 'tr' | 'tl' | 'br' | 'bl', size: 0.22}) : the same plaque fixed in a corner of the picture.
- S.setPlate(plate, big, small) : change its words.   S.count(plate, {from: 0, to: 770000, t0: 'words', t1: seconds}) : a number that runs.
- S.label('Colossus 2', {at, w: 4}) : a small name tag that faces the camera.
- S.floorText('TRAINING', {size: 4, at, turn: 0, color: '#16191d'}) : words painted flat on the ground.
- S.screen(key, {w: 6, at, turn: 0, frame: '#16191d'}) : one of THIS SCENE'S PICTURES (listed in the task) on a screen or a board; `at` is its lower edge. Use only the keys listed. S.screen(null, {...}) is a plain panel.

Time (t is seconds from the scene's start; S.dur is the scene's length)
- S.at('words from the narration') : the second those words are said in THIS scene (copy them exactly from the scene's words). S.at('words') + 0.4 is a little later.
- S.pop(thing, when, 0.6) : the thing comes up at that moment (`when` is seconds or words).   S.show(thing, from, until) : there only between two moments.
- S.move(thing, {to: [x, y, z], t0, t1, from})   S.spin(thing, turnsPerSecond, 'y')   S.fade(thing, {t0, t1, from: 0, to: 1})
- S.shot({t: 0, pos: [x, y, z], look: [x, y, z]}, {t: 'words', pos, look}, ...) : the camera; it eases from one key to the next. Always give a first key at t 0.
- For anything else: `return function (t) { ... }` at the end and set things from t (never add to them frame by frame).
- S.rand() is a random number that is the same every time (also S.rand.range(a, b), S.rand.pick(list), S.rand.int(a, b)). Math.random() is the same thing here.
- S.ease.out(p), S.ease.inout(p), S.ease.back(p), S.clamp(v, a, b), S.lerp(a, b, p)."""

RULES = """RULES
1. Show the thing the words are about, as itself: the place, the object, the number, the document. Use a comparison only when the narration itself makes one.
2. One idea a scene. A set that fills the picture: a floor, the thing itself large in the middle third, and enough around it that the picture is not empty. Build big numbers of things with S.rows.
3. Things come up when their words are said (S.pop with S.at). The first thing is there at t 0: never an empty picture.
4. Every number and every name on screen is in the scene's words or in its slide. Never make one up, never write a sentence on screen, never cut a phrase short. At most three plates and four labels.
5. Two to four camera keys. Keep what the words are about inside the picture at every moment, and plates clear of each other and of the things. Slow moves; end on a shot that holds for at least a second.
6. The program is plain JavaScript, the body of `function (S, THREE, Math)`. No import, no document or window, no timers, no clock, no network: draw everything from t. Do not write `function` wrappers around the whole program.
7. Keep it light: under 150,000 triangles, under 16,000 characters. S.rows(..., {shadows: false}) for very large grids."""

EXAMPLE_IDEA = "A year of weeks as floor tiles; the six weeks of the delay rise in amber, then the camera pulls back to the whole year."
EXAMPLE_WORDS = "It is an action with a date and a length. Six weeks alone does not move a forecast by a year."
EXAMPLE_CODE = """S.sky('studio');
S.sun({ from: [16, 34, 22], reach: 34 });
S.ground({ color: '#d7dce2', grid: 4 });
var COLS = 13, ROWS = 4, dx = 1.6, dz = 2.6;
function cell(i) { return [((i % COLS) - (COLS - 1) / 2) * dx, 0, (Math.floor(i / COLS) - (ROWS - 1) / 2) * dz]; }
S.rows(S.box(1.3, 0.14, 2.1, '#8f99a8'), { nx: COLS, nz: ROWS, dx: dx, dz: dz });          // the year: 52 tiles
var tLen = S.at('length');
for (var k = 0; k < 6; k++) {                                                              // the six weeks rise one by one
  var c = cell(k);
  S.pop(S.box(1.3, 1.5, 2.1, '#e8962a', [c[0], 0.14, c[2]]), tLen + k * 0.12, 0.5);
}
var mid = [(cell(0)[0] + cell(5)[0]) / 2, 0, cell(0)[2]];
S.pop(S.plate({ big: '6 weeks', w: 5.4, at: [mid[0], 2.3, mid[2] - 0.2], face: true }), S.at('Six weeks'), 0.6);
S.pop(S.plate({ big: '1 year', small: '52 weeks', w: 6.6, at: [5.4, 0.3, 7.4], face: true }), S.at('a year'), 0.7);
S.shot(
  { t: 0, pos: [mid[0] + 4.5, 3.6, mid[2] + 12.5], look: [mid[0], 0.9, mid[2]] },
  { t: S.at('does not move'), pos: [mid[0] + 2.5, 4.4, mid[2] + 13.5], look: [mid[0], 0.9, mid[2]] },
  { t: S.at('a year') + 1.3, pos: [1.5, 21, 25], look: [0.4, 0, 0.6] }
);"""


def guide() -> str:
    """What the scene writer is told every time: its job, the kit, the rules and one worked scene."""
    return ("TASK: WRITE ONE FREE 3D SCENE\n"
            "You write a small three.js program that draws ONE beat of a narrated explainer video: the set, the things in "
            "it, the numbers on plates and the camera, made only for these words. The app plays it under the narration, "
            "in the preview and in the 4K render. It runs the program in a locked browser first: a program that throws, "
            "never ends, shows nothing or is too heavy is refused and comes back to you with the reason.\n\n"
            + KIT_DOC + "\n\n" + RULES + "\n\n"
            "A WORKED SCENE\n"
            f"Words: {EXAMPLE_WORDS}\nIdea: {EXAMPLE_IDEA}\nProgram:\n{EXAMPLE_CODE}\n\n"
            "Answer with the idea (one plain sentence: what the viewer sees) and the program.")


def scenes_of(data: Optional[dict]) -> dict:
    """{slide id: {"code", "idea", "made", "stats", "notes", "cost"}} for the free scenes of a project."""
    raw = (data or {}).get("free_scenes") if isinstance(data, dict) else None
    return {str(k): dict(v) for k, v in (raw or {}).items() if isinstance(v, dict) and str(v.get("code") or "").strip()}


def save_scene(project, sid: str, rec: dict) -> dict:
    with project.lock:
        store = dict(project.data.get("free_scenes") or {})
        store[str(sid)] = rec
        project.data["free_scenes"] = store
        project.save()
    return rec


def remove_scene(project, sid: str) -> bool:
    with project.lock:
        store = dict(project.data.get("free_scenes") or {})
        had = store.pop(str(sid), None) is not None
        project.data["free_scenes"] = store
        if had:
            project.save()
    return had


def _picture_uri(path: Path) -> Optional[dict]:
    """A capture as the page gets it: a JPEG no wider than PICTURE_PX, as a data URI, with its size."""
    try:
        import base64
        from PIL import Image
        im = Image.open(path).convert("RGB")
        if im.width > PICTURE_PX:
            im = im.resize((PICTURE_PX, max(1, round(im.height * PICTURE_PX / im.width))), Image.LANCZOS)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=86)
        return {"src": "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii"), "w": im.width, "h": im.height}
    except Exception:  # noqa: BLE001 - a capture that cannot be read is not offered
        return None


def scene_pictures(project, sid: str) -> list:
    """The captures the user put on this slide (🗞️ Articles): [{"key", "name", "src", "w", "h"}]."""
    try:
        import explainer_articles as xa
        items = [x for x in xa._items(project) if (x.get("slide") or "") == sid]
    except Exception:  # noqa: BLE001
        return []
    out = []
    for item in items[:PICTURES_MAX]:
        pic = _picture_uri(project.dir / "articles" / Path(item.get("file") or "").name)
        if pic:
            out.append({"key": str(item.get("id")), "name": str(item.get("name") or "")[:120], **pic})
    return out


def scene_request(project, compiled: dict, sid: str) -> dict:
    """What the writer is told about one beat, and what the page gives its program:
    {"id", "kind", "dur", "spoken", "words", "before", "after", "markup", "pictures", "data"}."""
    import explainer_video as xv
    slides = list(compiled.get("slides") or [])
    k = next((i for i, m in enumerate(slides) if str(m.get("id")) == str(sid)), None)
    if k is None:
        raise ValueError("That slide is not in this version.")
    m = slides[k]
    if m.get("insert") and not m.get("new_slide"):
        raise ValueError(f"{sid} plays a video of its own: a free scene goes on a slide.")
    t0, t1 = float(m["t0"]), float(m["t1"])
    dur = round(t1 - t0, 3)
    if m.get("new_slide"):                      # its own words, read by the user's voice in the pause
        lead = float(m.get("lead") or 0)
        secs = max(0.5, dur - lead - float(m.get("trail") or 0))
        spoken = str(m.get("spoken") or "")
        words = [[w["text"], round(float(w["start"]) + lead, 3)] for w in xv.talk_timeline(spoken, secs).words]
    else:
        n0 = t0 - xv.narr_lag(compiled.get("clock"), t0)
        words = scene_words(xv.load_words(project), n0, n0 + dur)
        spoken = " ".join(w[0] for w in words)

    def said(meta) -> str:
        if not meta or meta.get("insert"):
            return ""
        a = float(meta["t0"]) - xv.narr_lag(compiled.get("clock"), float(meta["t0"]))
        return " ".join(w[0] for w in scene_words(xv.load_words(project), a, a + float(meta["t1"]) - float(meta["t0"])))
    before = next((said(x) for x in reversed(slides[:k]) if not x.get("insert")), "")
    after = next((said(x) for x in slides[k + 1:] if not x.get("insert")), "")
    try:
        markup = next((s["raw"] for s in xv.split_sections(project.composition()) if s["id"] == sid), "")
        if not markup and m.get("new_slide"):
            markup = next((str(v.get("html") or "") for v in xv.inserts_of(project.data) if v.get("id") == sid), "")
    except Exception:  # noqa: BLE001
        markup = ""
    pictures = scene_pictures(project, sid)
    data = {"t0": round(t0, 3), "t1": round(t1, 3), "words": words,
            "images": {p["key"]: {"src": p["src"], "w": p["w"], "h": p["h"]} for p in pictures}}
    return {"id": str(sid), "kind": m.get("kind") or "slide", "dur": dur, "spoken": spoken, "words": words,
            "before": before[-400:], "after": after[:400], "markup": markup[:6000], "pictures": pictures, "data": data}


def task_text(req: dict, *, notes: str = "", old: Optional[dict] = None, error: str = "") -> str:
    """The part of the request that is about this one scene."""
    words = " ".join(f"{w}[{t:.1f}]" for w, t in req["words"])
    parts = [f"THE SCENE: {req['id']}, {req['dur']:.1f} seconds.",
             "Its words, each with the second it is said (S.at finds them):", words or "(no words)", ""]
    if req.get("before"):
        parts += ["Said just before it (another scene shows that): " + req["before"], ""]
    if req.get("after"):
        parts += ["Said just after it (another scene shows that): " + req["after"], ""]
    if req.get("markup"):
        parts += ["The slide this scene takes the place of (its facts and numbers are checked; use them, not its layout):",
                  req["markup"], ""]
    pics = req.get("pictures") or []
    parts += ["THIS SCENE'S PICTURES (S.screen keys): " + ("; ".join(f"'{p['key']}': {p['name']} ({p['w']}x{p['h']})" for p in pics)
                                                          if pics else "none: do not use S.screen with a key."), ""]
    if old and (old.get("code") or "").strip():
        parts += ["THE PROGRAM AS IT IS NOW (" + (old.get("idea") or "no idea line") + "):", old["code"], ""]
    if error:
        parts += ["IT WAS REFUSED BY THE CHECK: " + error,
                  "Fix that and return the whole program again (keep what worked).", ""]
    if (notes or "").strip():
        parts += ["THE USER'S NOTES: " + notes.strip(), ""]
    if not old and not error:
        parts.append("Write the program for this scene.")
    return "\n".join(parts)


def write_scene(client, context: list, req: dict, *, notes: str = "", old: Optional[dict] = None, error: str = "",
                stills: Optional[list] = None, cancel=None, progress=None) -> dict:
    """One Claude call: {"idea", "code", "usage"}."""
    import base64
    import explainer_video as xv
    content = []
    for k, png in enumerate(stills or []):
        content.append({"type": "text", "text": f"Still {k + 1} of the program as it is now:"})
        content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                    "data": base64.b64encode(png).decode("ascii")}})
    content.append({"type": "text", "text": guide() + "\n\n" + task_text(req, notes=notes, old=old, error=error)})
    res = xv.claude_call(client, list(context) + content, max_tokens=WRITE_MAX_TOKENS, schema=SCHEMA,
                         progress=progress, cancel=cancel)
    if res.get("stop_reason") == "max_tokens":
        raise RuntimeError("Claude's scene was cut off at the token limit. Try again.")
    answer = json.loads(res["text"])
    return {"idea": str(answer.get("idea") or "").strip()[:300], "code": str(answer.get("code") or "").strip(),
            "usage": res.get("usage") or {}}


def make_scene(project, client, cancel, status, log, *, sid: str, notes: str = "", look: bool = False) -> dict:
    """Claude writes (or, with notes on a scene that is there, changes) the free scene of one slide. The
    program is checked before it is saved; a refused one goes back once with the reason. Nothing is
    saved unless a program plays. Returns {"message", "changed", "cost", "stills"}."""
    import explainer_video as xv
    if not xv.find_chrome():
        raise RuntimeError("Free scenes need Google Chrome on this computer: every new scene is run there first, "
                           "before it may play.")
    compiled = project.compile()
    req = scene_request(project, compiled, sid)
    old = scenes_of(project.data).get(str(sid)) if (notes or "").strip() else None
    context = xv._context_blocks(project, project.timeline())
    cost, tries = 0.0, []

    def prog(text):
        if str(text).startswith("__retry__"):
            status(message=f"{xv.MODEL_LABEL}: {str(text)[10:]}")

    # With notes on a scene that is there, Claude may be shown the stills of it (👀 "Let Claude see the slides").
    seen = []
    if look and old:
        for rel in (old.get("stills") or [])[:3]:
            try:
                seen.append((project.dir / rel).read_bytes())
            except OSError:
                pass
    status("freescene", f"{xv.MODEL_LABEL} is {'changing' if old else 'writing'} the scene for {sid}…", 0.15)
    got = write_scene(client, context, req, notes=notes, old=old, stills=seen, cancel=cancel, progress=prog)
    project.add_usage(got["usage"])
    cost += xv.usage_cost(got["usage"])
    status("freescene", f"Running {sid}'s scene in a locked browser before it may play…", 0.6)
    res = check_scene(got["code"], req["data"], sid=str(sid))
    if not res["ok"]:
        tries.append(res["error"])
        log(f"🧪 Free scene {sid}: the first program was refused ({res['error'][:200]}); asking once more")
        if cancel is not None and cancel.is_set():
            raise xv.Cancelled()
        status("freescene", f"{xv.MODEL_LABEL} is fixing {sid}'s scene…", 0.7)
        got = write_scene(client, context, req, notes=notes, old={"code": got["code"], "idea": got["idea"]},
                          error=res["error"], cancel=cancel, progress=prog)
        project.add_usage(got["usage"])
        cost += xv.usage_cost(got["usage"])
        status("freescene", f"Running {sid}'s fixed scene in the locked browser…", 0.9)
        res = check_scene(got["code"], req["data"], sid=str(sid))
        if not res["ok"]:
            raise RuntimeError(f"Claude's scene for {sid} could not be played, twice ({res['error']}). Nothing was "
                               f"changed. Try again, or give it a note (${cost:.2f} spent).")
    folder = project.dir / "working" / "free"
    folder.mkdir(parents=True, exist_ok=True)
    stills = []
    for k, png in enumerate(res.get("stills") or []):
        path = folder / f"{sid}_{k}.png"
        path.write_bytes(png)
        stills.append(str(path.relative_to(project.dir)))
    before = scenes_of(project.data).get(str(sid)) or {}
    rec = {"code": got["code"], "idea": got["idea"], "made": time.time(), "on": True, "stats": res.get("stats") or {},
           "cost": round(float(before.get("cost") or 0) + cost, 4), "stills": stills,
           "notes": (list(before.get("notes") or []) + ([notes.strip()[:300]] if (notes or "").strip() else []))[-8:]}
    save_scene(project, str(sid), rec)
    misses = (res.get("stats") or {}).get("misses") or []
    log(f"🎬 Free scene {sid} {'changed' if old else 'written'} (${cost:.2f}"
        + (", after one fix" if tries else "") + f"): {got['idea']}"
        + (f" (words not found in the scene: {', '.join(misses[:4])})" if misses else ""))
    return {"message": f"{sid}: {got['idea']}" + (" (fixed once after the check)" if tries else ""),
            "changed": [str(sid)], "cost": round(cost, 4), "stills": stills, "idea": got["idea"]}


# ---------------------------------------------------------------------------
# In the video: the free scenes that play, and what the page needs for them. A free scene is drawn into
# the page's own picture (the canvas the 3D world is drawn into too), in its slide's box, before the
# presenter's window is cut out of that picture; the slide's flat drawing is hidden while it plays.
# ---------------------------------------------------------------------------
def set_on(project, sid: str, on: bool) -> bool:
    """Play this slide's free scene, or not (its program is kept either way). True when one is there."""
    with project.lock:
        store = dict(project.data.get("free_scenes") or {})
        rec = store.get(str(sid))
        if not isinstance(rec, dict) or not str(rec.get("code") or "").strip():
            return False
        if bool(rec.get("on", True)) != bool(on):
            store[str(sid)] = {**rec, "on": bool(on)}
            project.data["free_scenes"] = store
            project.save()
    return True


def playing(project, compiled: dict) -> dict:
    """{slide id: its record} for the free scenes that play in this version: made, turned on, and on a
    slide that is there (not a video slide, not on a movie or TV screen)."""
    store = scenes_of(project.data)
    if not store:
        return {}
    cinema = ((compiled.get("spots") or {}).get("cinema") or {})
    out = {}
    for m in compiled.get("slides") or []:
        sid = str(m.get("id"))
        rec = store.get(sid)
        if not rec or not rec.get("on", True) or sid in cinema or (m.get("insert") and not m.get("new_slide")):
            continue
        if float(m["t1"]) - float(m["t0"]) < 0.3:
            continue
        out[sid] = rec
    return out


def page_parts(project, compiled: dict) -> dict:
    """What the video's page adds for its free scenes: {"free": [{id, t0, t1, box}], "scripts": "<script>..."}
    ({} when none plays). `box` is the part of the picture the scene is drawn in when a presenter, a clip or a
    picture has the other part (the arrangement's own box for a scene on that slide)."""
    live = playing(project, compiled)
    if not live:
        return {}
    boxes = ((compiled.get("spots") or {}).get("boxes3d") or {})
    data, listed, blocks = {}, [], []
    for sid, rec in live.items():
        try:
            req = scene_request(project, compiled, sid)
        except ValueError:
            continue
        d = dict(req["data"])
        box = boxes.get(sid)
        if isinstance(box, (list, tuple)) and len(box) == 4:
            d["box"] = [int(round(float(v))) for v in box]
        data[sid] = d
        listed.append({"id": sid, "t0": d["t0"], "t1": d["t1"], **({"box": d["box"]} if d.get("box") else {})})
        blocks.append(register_script(sid, rec["code"]))
    if not listed:
        return {}
    kit = (ASSET_DIR / "freescene.js").read_text(encoding="utf-8")
    payload = json.dumps(data).replace("</", "<" + chr(92) + "/")
    scripts = (f"<script>{_inline(kit)}</script>\n<script>XVFree.setData({payload});</script>\n" + "\n".join(blocks))
    return {"free": listed, "scripts": scripts, "three": _inline((ASSET_DIR / "three.min.js").read_text(encoding="utf-8"))}


def hide_css(ids: list) -> str:
    """The flat drawing of a slide whose free scene plays stays hidden (in every look)."""
    ids = [re.sub(r"[^A-Za-z0-9_-]", "", str(i or "")) for i in ids or []]
    ids = [i for i in ids if i]
    return (", ".join(f"#slides section#{i}" for i in ids) + " { opacity: 0 !important; }\n") if ids else ""
