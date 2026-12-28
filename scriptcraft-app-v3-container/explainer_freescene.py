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
CODE_MAX = 40000            # characters of one program (a detailed set is a few hundred lines)
TRI_MAX = 900_000           # triangles drawn in one frame (a library model is about 26,000; the slow-frame check still guards the render)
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
    data = with_models(data, code)                  # (the library models the program names)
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
    unknown = sorted({str(x)[6:] for x in stats.get("misses") or [] if str(x).startswith("model:")})
    if unknown:
        return {"ok": False, "stage": "run", "error": "The program asks for models that are not in the library: "
                + ", ".join(unknown[:6]) + ". Use only keys from THE MODEL LIBRARY, written exactly, or build that "
                "thing from the kit's shapes."}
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
WRITE_MAX_TOKENS = 40000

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
- S.pop(thing, when, 1.2) : the thing comes up at that moment (`when` is seconds or words) with a soft start and a slight bounce; about 1.2 seconds, never shorter.   S.show(thing, from, until) : there only between two moments.
- S.move(thing, {to: [x, y, z], t0, t1, from})   S.spin(thing, turnsPerSecond, 'y')   S.fade(thing, {t0, t1, from: 0, to: 1})
- S.shot({t: 0, pos: [x, y, z], look: [x, y, z]}, {t: 'words', pos, look}, ...) : the camera; it eases from one key to the next. Always give a first key at t 0.
- For anything else: `return function (t) { ... }` at the end and set things from t (never add to them frame by frame).
- S.rand() is a random number that is the same every time (also S.rand.range(a, b), S.rand.pick(list), S.rand.int(a, b)). Math.random() is the same thing here.
- S.ease.out(p), S.ease.inout(p), S.ease.back(p), S.clamp(v, a, b), S.lerp(a, b, p).

Finer things (use these: a set of plain boxes is not good enough)
- Glossy and metal things mirror a soft studio on their own: S.mat(color, {gloss: 0.8}) for paint, plastic and screens, S.mat(color, {metal: 0.9, gloss: 0.8}) for steel, chrome and gold, S.glass(color, {opacity: 0.35}) for glass.
- S.rbox(w, h, d, color, at, {r: 0.1}) : a box with rounded edges (a device, a car body, furniture, a block). Prefer it to S.box for anything a hand could touch.
- S.extrude([[x, z], ...], h, color, at, {bevel: 0.05}) : any outline raised into a solid (a country, an arrow, a floor plan, a logo-like mark).
- S.lathe([[radius, height], ...], color, at) : anything round, from the bottom up (a bottle, a tower, a dish, a post, a rocket).
- S.texture(function (g, w, h) { ... }, {w: 512, h: 512, repeat: [4, 4]}) : a surface you draw with a 2D canvas context g (fillRect, arc, lineTo, gradients): bricks, panels, vents, keys, dials, road marks, wood grain, circuit traces. Use it as S.mat(color, {map: tex}); {lights: tex2} makes the bright parts of a second drawing glow (windows, LEDs). Never draw words the viewer must read on it.
- S.building(w, h, d, color, at, {lit: 0.4, windows: '#9fc3e6', glow: '#ffe2a0'}) : a building with rows of windows, some lit. One mesh: S.rows(S.building(...), {...}) makes a city.
- S.model('key', {at: [x, y, z], turn: radians}) : a REAL textured 3D model from THE MODEL LIBRARY in the task (people, buildings, devices, documents, vehicles), standing on its base at its true size. {h: metres} sets its height, {size: metres} its longest side. Returns a group (S.pop, S.move, S.bob work on it). A model is about 26,000 triangles: at most 12 in a scene.
- S.crowd('key' or ['key', ...], [[x, z], ...] or {count: 60, box: [w, d], at: [x, 0, z]}) : a far crowd made of pictures of library models, one upright card each, always turned to the camera. Hundreds cost almost nothing. Use it for any group of more than about eight; put S.model people in front of it.
- S.hasModel('key') says whether the library has it.
- S.person([x, y, z], {h: 1.75, color: shirt, legs, skin, hair, turn: radians, pose: 'stand' | 'walk' | 'sit' | 'point'}) : a plain block figure. ONLY when the library has no person at all: it looks like a toy next to a real model.
- S.tree([x, y, z], {h: 5, kind: 'round' | 'pine', color})   S.rack([x, y, z], {h: 2.1, leds: '#39d98a'}) : a server rack with rows of small lights (S.rows makes a hall of them).
- S.arrow([x, y, z], [x, y, z], color, {r: 0.1}) : a thick arrow from one point to another (a flow, a direction). It comes up AFTER the thing it points at (S.pop it at least 0.5 s later).
- S.light(color, [x, y, z], {power: 40, reach: 18, bulb: 0.15}) : a lamp in the scene (a street light, a screen's glow, a doorway). At most six; `bulb` shows the lamp itself.
- S.particles({count: 400, box: [w, h, d], at, color, size: 0.06, drift: [x, y, z]}) : small things in the air (dust in a light, snow, sparks, data).
- S.bob(thing, 0.1, 3) floats it, S.pulse(thing, 0.04, 2) breathes it, S.blink(thing, 1) blinks its glow: small motions that keep a set alive."""

RULES = """RULES
1. Show the thing the words are about, as itself: the place, the object, the number, the document. Use a comparison only when the narration itself makes one.
2. One idea a scene, shown as a whole place: a floor with a surface, the thing itself large in the middle third, things near the camera and a far background. No part of the picture is empty or one flat colour. Build big numbers of things with S.rows.
3. Things come up when their words are said (S.pop with S.at). The first thing is there at t 0: never an empty picture.
4. Every number and every name on screen is in the scene's words or in its slide. Never make one up, never write a sentence on screen, never cut a phrase short. At most three plates and four labels.
5. Two to four camera keys. Keep what the words are about inside the picture at every moment, and plates clear of each other and of the things. Slow moves; end on a shot that holds for at least a second.
6. The program is plain JavaScript, the body of `function (S, THREE, Math)`. No import, no document or window, no timers, no clock, no network: draw everything from t. Do not write `function` wrappers around the whole program.
7. Its budget: under 600,000 triangles (a library model is about 26,000) and 32,000 characters, built with loops and small helper functions of your own. S.rows(..., {shadows: false}) for very large grids; at most six S.light.
THE BAR: A SET A FILM CREW BUILT, NOT A DIAGRAM (the creator, 2026-12-11: the free scenes need to be "MUCH more detailed with high fidelity and creativity")
- IDEA FIRST. Before you write, think of three different pictures for these words and take the one a viewer would remember: a real place with something happening in it, a surprising scale, a cut-away, a moment caught in the middle. The first idea that comes (a row of blocks, a bar chart in 3D, a logo on a pedestal) is the one every other video has. The picture still shows the real thing the words are about.
- BUILD THE HERO FROM PARTS. The thing the words are about is made of at least 25 parts with the right proportions: a server is a frame, drawers, handles, vents, lights and cables, not a box; a desk has legs, a monitor on a stand, a keyboard, a mug, a lamp. Use S.rbox, S.lathe, S.extrude and S.texture. Nothing a viewer looks at is a bare S.box.
- THREE DEPTHS. Something near the camera (a railing, a lamp post, a plant, a person's shoulder), the hero in the middle, and a far background that says where this is (a skyline, a hall of racks, hills, a wall with windows). Use {haze} on the sky so the far things fade.
- SURFACES. Every large surface has a drawn texture or a material with gloss or metal: paving, floor tiles, wall panels, screens with a drawn interface, window grids. No large flat single-colour faces.
- LIGHT WITH A MOOD. Pick the hour and the mood the words have (a low warm sun, a dusk city, a dark hall lit by screens) and light for it: S.sun from the side for long shadows, two to six S.light lamps where light would really be, glow on what is lit.
- REAL MODELS FIRST. Before you build a thing from shapes, look in THE MODEL LIBRARY: a person, a building, a device, a document or a vehicle that is there is ALWAYS stood as S.model (it is a real textured model; anything you build from boxes looks like a toy beside it). People are S.model for the few the story is about and S.crowd for a group; never S.person when the library has people. Build from shapes only what the library does not have (the ground, the architecture of the place, furniture, signs), and build it as carefully as the models beside it.
- TRUE SIZES, IN METRES. Everything is at its real size, measured against a person of 1.75 m: a door 2.1 high, a desk 0.75 high, a car 4.5 long and 1.5 high, one storey 3.2, a street lane 3.5 wide, a running lane 1.22 wide, a stadium stand 20 to 40 high, an office tower 100 to 200. A library model already has its true size: do not pass {h} or {size} unless the task says its size is not set. Nothing the story is about is smaller than a tenth of the picture's height in the shot that shows it; nobody is a giant or a doll next to the set.
- PEOPLE AND THE STORY. When the words are about people, companies, workers, viewers or customers, people are in the set doing the thing, turned to what they look at.
- COLOUR WITH DEPTH. Deep, saturated colours on the things the story is about and a darker or quieter set behind them, so they stand out. No pale pastel floors, no large near-white surfaces, no grey-on-grey: a night scene has black shadows and bright pools of light, a day scene a strong blue sky and warm sunlit sides. At most six S.light and none stronger than power 40, or the picture washes out.
- IT LIVES. Besides the things that come up on their words, at least three things move the whole time: lights blink, a fan spins, people walk (S.move), dust drifts, a screen changes, a crane turns. The camera always moves a little.
- A PALETTE. Two or three main colours and one accent that is kept for the thing the words are about.
- Use the room you have: a good scene is 150 to 400 lines."""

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


RICH_WORDS = "Five labs get the briefings. Every other lab starts behind and competes without it."
RICH_IDEA = ("Dusk outside a briefing hall: five real people (library models) stand at five lit doors, a crowd of real "
             "people waits behind a rope, the city's lit towers behind.")
RICH_CODE = """S.sky('dusk', { haze: 260 });
S.sun({ from: [-40, 26, 30], reach: 70, power: 1.7 });
var paving = S.texture(function (g, w, h) {
  g.fillStyle = '#585e68'; g.fillRect(0, 0, w, h);
  g.strokeStyle = 'rgba(0,0,0,0.28)'; g.lineWidth = 3;
  for (var i = 0; i <= 4; i++) { g.strokeRect(i * w / 4, 0, w / 4, h / 2); g.strokeRect(i * w / 4 - w / 8, h / 2, w / 4, h / 2); }
  for (var k = 0; k < 500; k++) { g.fillStyle = 'rgba(255,255,255,' + (0.02 + S.rand() * 0.04) + ')'; g.fillRect(S.rand() * w, S.rand() * h, 2, 2); }
}, { w: 512, h: 512, repeat: [90, 90] });
var floor = S.ground({ color: '#ffffff', size: 600, gloss: 0.35 });
floor.material.map = paving;
// The city behind: lit towers, far to near.
S.rows(S.building(9, 34, 9, '#59616e', null, { lit: 0.5 }), { nx: 9, nz: 3, dx: 15, dz: 16, at: [0, 0, -62],
  each: function (p, ix, iy, iz) { p.scale = 0.7 + S.rand() * 0.9; p.y = 17 * p.scale; p.x += S.rand.range(-2, 2); } });
// The briefing hall: a glass-fronted building with five lit doors.
var hall = S.group([0, 0, -10]);
S.rbox(34, 9, 12, S.mat('#2a3038', { gloss: 0.6, metal: 0.4 }), [0, 0, 0], { parent: hall, r: 0.5 });
S.box(30, 5.4, 0.3, S.glass('#9cc7e8', { opacity: 0.45 }), [0, 0.9, 6.1], { parent: hall });
S.rbox(36, 0.7, 14, '#1b1f25', [0, 9, 0], { parent: hall, r: 0.2 });
var names = ['A', 'B', 'C', 'D', 'E'];
for (var i = 0; i < 5; i++) {
  var x = (i - 2) * 5.6;
  S.rbox(2.6, 4.2, 0.4, S.mat('#ffd98a', { glow: '#ffc04d', glowPower: 1.5 }), [x, 0.9, 6.3], { parent: hall, r: 0.12 });
  S.light('#ffc56b', [x, 3, -2.2], { power: 30, reach: 14 });
  var HERO = ['a-lab-leader-in-a-dark-suit', 'an-investor-in-a-navy-suit-holding-a-leather-briefcase', 'a-researcher-in-a-white-lab-coat', 'a-manager-in-a-grey-suit-holding-a-tablet', 'an-analyst-in-a-blue-shirt'];
  var who = S.hasModel(HERO[i]) ? S.model(HERO[i], { at: [x, 0.9, 7.6], turn: Math.PI }) : S.person([x, 0.9, 7.6], { color: '#3f6fb5', turn: Math.PI });
  S.pop(who, 0.3 + i * 0.25, 0.5);
}
// The steps and the rope line.
for (var s = 0; s < 4; s++) S.rbox(38 - s * 1.2, 0.22, 1.1, '#8b919b', [0, s * 0.22, -3.2 - s * 1.0 + 3.4], { r: 0.05 });
for (var p = -5; p <= 5; p++) {
  S.lathe([[0.18, 0], [0.2, 0.05], [0.05, 0.1], [0.04, 1.0], [0.09, 1.05], [0.0, 1.12]], S.mat('#d2b25a', { metal: 0.9, gloss: 0.8 }), [p * 3.2, 0, 4.2]);
}
S.tube([[-16, 0.9, 4.2], [-8, 0.72, 4.2], [0, 0.9, 4.2], [8, 0.72, 4.2], [16, 0.9, 4.2]], 0.045, '#8c1f2c');
// The others: a crowd outside the rope (pictures of real models), three real people at the front.
var CROWD = ['screen-audience-1', 'screen-audience-2', 'screen-audience-3', 'screen-audience-5', 'screen-audience-6', 'a-software-engineer-in-a-green-sweater'].filter(S.hasModel);
if (CROWD.length) {
  S.crowd(CROWD, { count: 70, box: [36, 9], at: [0, 0, 12] });
  S.model(CROWD[0], { at: [-3, 0, 17.5], turn: Math.PI });
  S.model(CROWD[1 % CROWD.length], { at: [2.2, 0, 18.2], turn: Math.PI - 0.3 });
  S.model(CROWD[2 % CROWD.length], { at: [6, 0, 16.8], turn: Math.PI + 0.2 });
} else {
  for (var c = 0; c < 26; c++) S.person([S.rand.range(-17, 17), 0, S.rand.range(6.2, 14)], { color: '#7b828d', turn: Math.PI });
}
S.tree([-22, 0, 2], { h: 7 }); S.tree([23, 0, 3], { h: 6, kind: 'pine' }); S.tree([-26, 0, -4], { h: 8 });
for (var l = -2; l <= 2; l++) { S.cyl(0.07, 5, '#30343b', [l * 11, 0, 5.4], { sides: 12 }); S.light('#fff1d0', [l * 11, 5.1, 5.4], { power: 22, reach: 12, bulb: 0.16 }); }
S.particles({ count: 500, box: [50, 9, 28], at: [0, 0.3, 4], color: '#ffe9c0', size: 0.05, drift: [0.25, 0.1, 0], opacity: 0.5 });
S.pop(S.plate({ big: '5 labs', small: 'get the briefings', w: 6.4, at: [0, 10.6, -4], face: true }), S.at('Five labs'), 0.6);
S.pop(S.plate({ big: 'Everyone else', small: 'starts behind', w: 7.2, at: [9, 2.6, 12.5], face: true, tone: 'light' }), S.at('Every other'), 0.6);
S.shot(
  { t: 0, pos: [-10, 3.2, 30], look: [0, 3.5, -6] },
  { t: S.at('Every other'), pos: [6, 5.5, 31], look: [1, 2.2, 2] },
  { t: S.dur - 1.2, pos: [16, 11, 36], look: [0, 2.5, 0] }
);"""

# 👀 The look pass: Claude sees three stills of the scene it just wrote and makes it better (one more call).
LOOK_NOTES = ("LOOK AT YOUR SCENE. The three stills above are your program at its start, its middle and its end. "
              "Judge them as a director would, against THE BAR: is the idea one a viewer would remember; is the hero "
              "built from parts; are there three depths; do the surfaces have texture, gloss or metal; is the light a "
              "mood; do people give it scale; is anything empty, flat, too small, cut off, hidden behind a plate, too "
              "dark or washed out; are the people and things real library models where the library has them; is every thing at its true size next to a person; are the colours deep, with the story's things standing out from a quieter set; does the camera end on the thing the words are about. Then return the whole "
              "program again, clearly richer and better composed: add the detail that is missing, fix what the stills "
              "show is wrong, and keep what works. Do not make it simpler.")


def look_pass_on() -> bool:
    """The look pass runs unless SCRIPTCRAFT_FREE_LOOK=0."""
    import os
    return os.getenv("SCRIPTCRAFT_FREE_LOOK", "1").strip() != "0"


def guide() -> str:
    """What the scene writer is told every time: its job, the kit, the rules and one worked scene."""
    return ("TASK: WRITE ONE FREE 3D SCENE\n"
            "You write a small three.js program that draws ONE beat of a narrated explainer video: the set, the things in "
            "it, the numbers on plates and the camera, made only for these words. The app plays it under the narration, "
            "in the preview and in the 4K render. It runs the program in a locked browser first: a program that throws, "
            "never ends, shows nothing or is too heavy is refused and comes back to you with the reason.\n\n"
            + KIT_DOC + "\n\n" + RULES + "\n\n"
            "A WORKED SCENE\n"
            f"Words: {EXAMPLE_WORDS}\nIdea: {EXAMPLE_IDEA}\nProgram:\n{EXAMPLE_CODE}\n"
            "(That one shows how timing and the camera work. It is far too plain to be a finished scene.)\n\n"
            "A WORKED SCENE AT THE BAR (the least a finished scene has: a place, depth, surfaces, light, people, motion)\n"
            f"Words: {RICH_WORDS}\nIdea: {RICH_IDEA}\nProgram:\n{RICH_CODE}\n\n"
            "Answer with the idea (one plain sentence: what the viewer sees) and the program.")


# ---------------------------------------------------------------------------
# Real models in a free scene (user, 2026-12-11, of a scene of stick figures: "basic models of people (which
# makes no sense since we already had meshy models for people), the sizes are not right, the colors are washed
# out"). The channel's library of Meshy models (explainer_models3d: every one a textured mesh with its real
# size) is offered to the scene writer by key; the ones a program names are given to its page.
# ---------------------------------------------------------------------------
MODELS_LISTED = 140          # of the library named in the task
MODELS_PER_SCENE = 14        # different models one scene may stand (each is a few megabytes in the page)


def model_catalog() -> list:
    """[{key, name, person, meters}] of the library's models that have a mesh, people first."""
    try:
        import explainer_models3d as m3
        out = []
        for row in m3.library():
            if not row.get("mesh"):
                continue
            rec = m3.load(row["name"]) or {}
            key = str(rec.get("mesh") or row["key"])
            person = bool(rec.get("person")) or key.startswith("screen-audience")
            out.append({"key": key, "name": str(row.get("name") or key)[:110], "person": person,
                        "meters": float(m3.PERSON_METERS if person else (rec.get("meters") or 0) or 0)})
        return sorted(out, key=lambda r: (not r["person"], r["name"].lower()))[:MODELS_LISTED]
    except Exception:  # noqa: BLE001 - no library: scenes are built from the kit's own shapes
        return []


def used_models(code: str, catalog: Optional[list] = None) -> list:
    """The library keys a program names (as a quoted string), in the order of the catalog."""
    catalog = model_catalog() if catalog is None else catalog
    quoted = set(re.findall(r"""['"]([a-z0-9][a-z0-9-]{2,120})['"]""", str(code or "")))
    return [r["key"] for r in catalog if r["key"] in quoted][:MODELS_PER_SCENE]


def with_models(data: dict, code: str, catalog: Optional[list] = None) -> dict:
    """A scene's page data with the meshes of the models its program names."""
    catalog = model_catalog() if catalog is None else catalog
    keys = used_models(code, catalog)
    if not keys:
        return data
    import explainer_models3d as m3
    by = {r["key"]: r for r in catalog}
    models = {}
    for k in keys:
        mesh = m3.mesh_data(k)
        if mesh:
            models[k] = {**mesh, "person": by[k]["person"], "meters": by[k]["meters"] or None}
    return {**data, "models": models} if models else data


def catalog_text(catalog: list) -> str:
    if not catalog:
        return "THE MODEL LIBRARY: empty. Build everything from the kit's shapes."
    rows = []
    for r in catalog:
        size = f"{r['meters']:g} m" + (" tall" if r["person"] else "") if r["meters"] else "size not set: give {h} or {size}"
        rows.append(f"- '{r['key']}': {r['name']}" + (" [PERSON]" if r["person"] else "") + f" ({size})")
    return ("THE MODEL LIBRARY (S.model and S.crowd keys: real textured 3D models, each at its true size). "
            "Use the key exactly as written.\n" + "\n".join(rows))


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


# 🔥 The hook (the creator, 2026-12-27: "the hook scenes MUST be more exciting, more action, more advanced 3D
# scenes"). The opening's scenes were flat cards, and a free scene was told "slow moves". A scene of the hook is
# written to these rules, which win over rule 5.
HOOK_RULES = """THIS SCENE IS IN THE HOOK: the first seconds of the video, where a viewer decides to stay or leave. It must be the most exciting picture of the video. These rules win over rule 5 and over "slow moves":
- ACTION FROM THE FIRST FRAME. At t 0 something is already moving fast, and the thing the words are about DOES something a viewer feels: a price line plunges through the floor, a chip cracks apart, a tower of documents topples, robots pour through a broken door, a meter spins up. Never a thing that only stands there, never a logo on a stand.
- THE CAMERA NEVER STOPS. Four to seven S.shot keys: start close and low, sweep past something near the lens, push in fast, rise or swing round to what comes next on its word. Each move is finished in 0.4 to 1.2 seconds. Hold still only for the last 0.5 second.
- A HIT ON THE KEY WORD. On the word that carries the point, an impact: the thing slams down or bursts (S.move over 0.25 to 0.4 seconds, S.ease.back), S.particles fly from it (sparks, glass, paper, coins), a S.light flashes on, and the camera jolts a little on that word.
- SCALE. One thing far larger than a person beside it (a giant chip over a street, a bill the size of a building, a wall of screens), with people or cars small at its foot, and near things rushing past the lens.
- TEN THINGS MOVE. Besides the action, at least ten things move the whole time: lights sweep and blink, debris falls, screens change, a crowd shifts, vehicles pass, smoke or dust drifts.
- A DARK SET WITH HARD LIGHT. Night or a dark hall, strong coloured rim light on the hero, glow on what is lit, {haze} for depth. The deck's own colours; the accent only on the thing the words are about.
- A SHORT SCENE (under 3 seconds) is one action and one camera move, complete by two thirds of the scene.
Still true in the hook: every number and name on screen is in the scene's words or its slide; real library models for people, buildings, devices and vehicles; true sizes; the budget of rule 7."""


def hook_end(compiled: dict) -> float:
    """The second the hook ends: where the intro sting or the first chapter card starts; with neither, where the
    first section ends; with one section only, 30 seconds."""
    slides = list(compiled.get("slides") or [])
    for m in slides:
        if m.get("kind") in ("intro", "chapter"):
            return float(m["t0"])
    first = next((m.get("section") for m in slides if m.get("kind") != "credibility"), None)
    for m in slides:
        if m.get("kind") != "credibility" and m.get("section") != first:
            return float(m["t0"])
    return 30.0


def in_hook(compiled: dict, sid: str) -> bool:
    """Whether this slide is in the opening: a hook card, or any other scene that starts before the hook ends."""
    for m in compiled.get("slides") or []:
        if str(m.get("id")) != str(sid):
            continue
        kind = str(m.get("kind") or "")
        if kind in ("hook-card", "hook_card", "hookcard"):
            return True
        if kind in ("intro", "credibility", "chapter", "end", "demo", "video") or m.get("insert"):
            return False
        return float(m["t0"]) < hook_end(compiled) - 0.05
    return False


def hook_ids(compiled: dict) -> list:
    """The slides of the hook that can be a free scene, in time order."""
    return [str(m.get("id")) for m in (compiled.get("slides") or [])
            if not (m.get("insert") and not m.get("new_slide")) and in_hook(compiled, str(m.get("id")))]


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
        words = [[w["text"], round(float(w["start"]) + lead, 3)] for w in xv.talk_timeline(spoken, secs, m.get("talk_words")).words]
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
            "before": before[-400:], "after": after[:400], "markup": markup[:6000], "pictures": pictures, "data": data,
            "catalog": model_catalog(), "hook": in_hook(compiled, str(sid))}


def task_text(req: dict, *, notes: str = "", old: Optional[dict] = None, error: str = "") -> str:
    """The part of the request that is about this one scene."""
    words = " ".join(f"{w}[{t:.1f}]" for w, t in req["words"])
    parts = [f"THE SCENE: {req['id']}, {req['dur']:.1f} seconds.",
             "Its words, each with the second it is said (S.at finds them):", words or "(no words)", ""]
    if req.get("hook"):
        parts += [HOOK_RULES, ""]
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
    parts += [catalog_text(req.get("catalog") or []), ""]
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
    # 👀 The look pass (user, 2026-12-11: "MUCH more detailed with high fidelity and creativity"): Claude sees
    # the stills of what it wrote and returns a richer program. It is kept only when it plays; else the first stays.
    polished = False
    if look_pass_on() and not old and res.get("stills") and not (cancel is not None and cancel.is_set()):   # (a new scene; a note changes only what it asks)
        status("freescene", f"{xv.MODEL_LABEL} is looking at {sid}'s scene and adding detail…", 0.75)
        try:
            better = write_scene(client, context, req,
                                 notes=LOOK_NOTES + (" This is a hook scene: keep every action, the fast camera and the hit on "
                                                     "the key word, and add more motion, not less." if req.get("hook") else ""),
                                 old={"code": got["code"], "idea": got["idea"]}, stills=res["stills"], cancel=cancel, progress=prog)
            project.add_usage(better["usage"])
            cost += xv.usage_cost(better["usage"])
            status("freescene", f"Running {sid}'s richer scene in the locked browser…", 0.92)
            res2 = check_scene(better["code"], req["data"], sid=str(sid))
            if res2["ok"]:
                got, res, polished = better, res2, True
            else:
                log(f"🧪 Free scene {sid}: the richer program was refused ({res2['error'][:160]}); the first one is kept")
        except xv.Cancelled:
            raise
        except Exception as e:  # noqa: BLE001 - the first program plays: it is kept
            log(f"🧪 Free scene {sid}: the look pass failed ({str(e)[:160]}); the first program is kept")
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
        + (", after one fix" if tries else "") + (", made richer after a look at its stills" if polished else "")
        + f", {int((res.get('stats') or {}).get('tris') or 0):,} triangles): {got['idea']}"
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
        d = with_models(dict(req["data"]), rec.get("code") or "", req.get("catalog"))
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
