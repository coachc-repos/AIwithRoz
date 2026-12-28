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
FILM_CODE_MAX = 60000       # ... of the hook's film: five places in one program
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


def lint(code: str, most: int = CODE_MAX) -> list:
    """What is wrong with a program before it is run, in words for whoever wrote it. [] when nothing is."""
    code = str(code or "")
    out = []
    if not code.strip():
        return ["the program is empty"]
    if len(code) > most:
        out.append(f"it is {len(code):,} characters long (at most {most:,}): build the set with loops and S.rows, not line by line")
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


def kit_js() -> str:
    """The kit's own files, in the order the page needs them: the graphite look, then the kit."""
    return "\n".join((ASSET_DIR / n).read_text(encoding="utf-8") for n in ("freelook.js", "freescene.js"))


def _inline(js: str) -> str:
    return js.replace("</script", "<\\/script")


def check_page(scenes: dict) -> str:
    """A page with nothing but the kit and these scenes ({sid: {"code", "data": {t0, t1, words, images}}}),
    played the way the video's own page is (window.__ready, window.__seek(t))."""
    three = (ASSET_DIR / "three.min.js").read_text(encoding="utf-8")
    kit = kit_js()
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
    look = int(data.get("look") or 1)
    problems = lint(code, FILM_CODE_MAX if data.get("parts") else CODE_MAX)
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
                took = time.monotonic() - began
                if look == 2 and took > FRAME_S_MAX / 4:     # (the first draw makes the shaders and the shadow maps: once a
                    began = time.monotonic()                 # scene, not once a frame; the frame after it is what a render costs)
                    await ch.frame(min(t + 1 / 30, t1 - 0.02))
                    took = min(took, time.monotonic() - began)
                slowest = max(slowest, took)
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
    if unknown and look == 2:
        return {"ok": False, "stage": "run", "error": "The program asks for library models or ready figures (S."
                + ", S.".join(unknown[:4]) + "). There are none in this look: build the thing the words are about from "
                "the kit's shapes and materials, or show what a person left behind (a coat, a chair, a print)."}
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
    if int(stats.get("tris") or 0) <= EMPTY_TRIS or stats.get("things") == 0 or all(_spread(png) < BLANK_SPREAD for png in res["stills"]):
        return {"ok": False, "stage": "run", "error": "The scene shows nothing: only the sky and the ground are in the "
                "picture at its end. Put the things in front of the camera (S.shot) and light them."}
    if look == 2:
        jump = camera_fault(stats.get("moves") or {})
        if jump:
            return {"ok": False, "stage": "run", "error": jump}
        res["faults"] = look_faults(res["stills"], stats)
    return res


# What the user refused in the hook's 3D (2026-12-27: "jump all over the place and are very random -- they are
# way too colorful way too bright and borderline obnoxious"), as numbers a program can be held to.
TURN_MAX = 45.0             # degrees a second the camera may turn
PACE_MAX = 1.5              # ... and move, as a share of its distance to what it looks at
SHOT_MIN = 3.5              # seconds between two cuts, on average
BRIGHT_MAX = 135.0          # a still's mean brightness (0 to 255)
COLOUR_MAX = 0.24           # ... and its mean colourfulness (0 grey, 1 pure colour)


def camera_fault(moves: dict) -> str:
    """Why this camera would be felt as jumping ("" when it is calm)."""
    n, lens = int(moves.get("shots") or 0), [float(x) for x in moves.get("lens") or []]
    if n > 1 and sum(lens) / n < SHOT_MIN:
        return (f"The camera cuts {n - 1} times in {sum(lens):.0f} s: that jumps. One unbroken move, or a cut at most every "
                f"{SHOT_MIN:.0f} s or so ({{cut: true}} on a key starts a new shot).")
    if float(moves.get("turn") or 0) > TURN_MAX:
        return (f"The camera swings round at {float(moves['turn']):.0f} degrees a second at {moves.get('turnAt')} s (at most "
                f"{TURN_MAX:.0f}): that jumps. Move it along the set and keep the way it looks nearly the same.")
    if float(moves.get("pace") or 0) > PACE_MAX:
        return (f"The camera rushes at {moves.get('paceAt')} s ({float(moves['pace']):.1f} times its distance to the hero a second, at "
                f"most {PACE_MAX}): put the things closer together, or give the move more time.")
    return ""


def look_faults(stills: list, stats: dict) -> list:
    """What a measure finds wrong with a program that plays: words the picture's edge cuts, a picture that is too
    bright or too coloured. They go to the writer with its stills."""
    from PIL import Image, ImageStat
    out = [f"the title \"{q.get('text')}\" {q.get('why')} at {q.get('t')} s" for q in (stats.get("signs") or [])[:8]]
    for k, png in enumerate(stills or []):
        im = Image.open(io.BytesIO(png)).convert("HSV").resize((96, 54))
        _h, s, v = ImageStat.Stat(im).mean
        px = list(im.getdata())
        colour = sum((p[1] / 255.0) * (p[2] / 255.0) for p in px) / max(1, len(px))
        if v > BRIGHT_MAX:
            out.append(f"still {k + 1} is too bright (it must stay a quiet grey)")
        if colour > COLOUR_MAX:
            out.append(f"still {k + 1} has too much colour (greys, and one accent on one small thing)")
    return out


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
FILM_MAX_TOKENS = 64000
WRITER_MODEL = "claude-opus-5-6"      # a graphite scene (the creator, 2026-12-27: Opus 5.6 from now on)
WRITER_LABEL = "Claude Opus 5.6"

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

KIT_DOC_2 = """THE KIT (S). Units are metres, y is up. A thing's position `at: [x, y, z]` is the middle of its BASE: y 0 stands on the ground.
The lens is 32 degrees high: at a distance d the camera sees about 1.0 x d metres across and 0.57 x d metres high ({fov: 36} on a key is a little wider).

The look is held by the kit: whatever colour you name becomes a grey with a breath of its hue, except 'accent', the video's one accent colour. Light is white. There is a film tone curve, soft contact shadows, bloom on lamps and the blur of a moving camera: you add none of that.
Greys by name, dark to light: S.tone.ink, coal, graphite, slate, stone, ash, bone, white. Use neighbours that differ, so parts stay apart; most of a set is graphite to stone.

Materials: S.mat(colour, {kind, rough, glow, glowPower, opacity, map, lights, two}). Give every large surface its real kind:
  'concrete', 'polished' (a poured, polished floor), 'asphalt', 'plaster', 'steel' (brushed), 'dark' (blackened metal), 'cast' (cast iron), 'paint', 'plastic', 'rubber', 'paper', 'wood', 'fabric', 'gravel', 'plain'.
  They have grain, wear and uneven gloss at true size. S.glass(colour, {opacity: 0.12}) is glass. {glow: 'accent', glowPower: 2} lights a small thing; {glow: '#ffffff', glowPower: 4} is a lamp's face.
- S.texture(function (g, w, h) { ... }, {w: 1024, h: 512}) : a surface you draw with a 2D canvas context: a printed page, a dial, a screen, a photograph's soft shapes. S.mat('#ffffff', {map: tex}); {lights: tex} also makes its bright parts shine.

Shapes (each returns a mesh already in the scene; options come last: {parent: group, r: bevel, turn, shadows: false})
- S.box(w, h, d, material, at, {r}) : its edges are turned over a little and catch the light. S.rbox(w, h, d, material, at, {r}) : round edges (cushions, housings).
- S.cyl(r, h, material, at, {top, sides})   S.cone   S.ball(r, material, at)   S.tube([[x, y, z], ...], r, material) : pipes and cables (y is the real height).
- S.lathe([[radius, height], ...], material, at, {sharp: true}) : anything turned. S.extrude([[x, z], ...], h, material, at, {bevel}) : any outline.
- S.panel(w, h, material, at) : a flat upright sheet. S.slab(w, d, material, at) : a mark on the ground. S.sheet(w, h, at, {lines, seed, mark: [3, 4]}) : a printed page with a little curl.
- S.group(at, {parent}) : an empty holder: build a thing from parts, then turn or move the holder (a door on its hinge, a wheel on its hub).
- S.rows(mesh, {nx, ny, nz, dx, dy, dz, at, each}) : MANY copies of one mesh as one thing (rivets, blades, bricks, seats). `each(p)` may set p.x, p.y, p.z, p.turn, p.scale, p.skip.
- THREE is three.js r149 for anything else (a torus, a custom shape). Add what you make to a group or to S.root.

The place
- S.stage('hall' | 'studio' | 'yard' | 'table', {...}) : a finished place with its floor, light and haze. hall = a long concrete hall with piers; studio = one dark floor and a pool of light; yard = asphalt under an even grey sky with plain buildings far off; table = a dark worktop, close up. Or build your own from S.sky('hall' | 'studio' | 'dark' | 'overcast' | 'dusk' | 'night', {haze: 60}), S.ground({kind, color, joints: 3.6, mirror: 1.5, rough: 0.24}) and boxes.
- S.sun({from: [x, y, z] (from the middle), at, reach, power, sky}) : the room's own soft light. power 0.6 to 1.6, sky 0.2 to 0.8.
- S.spot([x, y, z], [tx, ty, tz], {power: 1, angle: 26, shaft: 1}) : a lamp from above with its own shadow and its light seen in the air. At most six. S.light('accent' or '#ffffff', [x, y, z], {power: 3, reach: 2.5, parent}) : a small lamp close to a thing (inside a door, under a bar). At most six, power 1 to 6.
- S.lit(spot, 'word', 0.1) : that lamp comes on at the word. S.look.exposure = 1.3 lightens the whole film a little.

Words in the set
- S.title('HACKED', {small: 'real companies', w: 2.4, at: [x, y, z], turn: -0.4, align: 'left'}) : plain capitals standing in the set, the small line in the accent colour. `w` is the width of the whole sign (the letters fill it only when the words are long). Turn it towards the camera. S.label('name', {at, w}) : a small name that always faces the camera.

Time (t is seconds from the film's start; S.dur its length)
- S.at('words from the narration') : the second those words are said (copy them exactly; the first place they are said counts, so use enough words).
- S.rise(thing, when, 0.5) : it comes up with weight (titles fade in). S.show(thing, from, until), S.hide(thing, when). S.move(thing, {to, t0, t1}), S.fade, S.spin(thing, turnsPerSecond, 'z').
- S.drop(thing, 'word', {height: 3}) : a heavy thing falls and lands on the word; S.hit('word', 1) : the camera takes a blow. S.puff([x, y, z], 'word', {size: 1.5}) : dust thrown up. S.burst(mesh, 'word', {count: 40, from: [x, y, z], box: [w, h, d], out: 3, up: 3, drag: 2.2}) : pieces of one mesh fly out, fall and lie on the floor (drag 2.2 for paper, 0.3 for wood and metal).
- S.shot({t: 0, pos, look, fov}, {t, pos, look}, ...) : ONE smooth camera move through all its keys, without a stop at each. {cut: true} on a key starts a new shot.
- Everything else: `return function (t) { ... }` at the end, and set things from t alone (never add to them frame by frame). S.ease.inout(p), S.ease.out(p), S.clamp(v, a, b), S.lerp(a, b, p), S.rand()."""

RULES_2 = """RULES
1. CUSTOM, NOT A LIBRARY. Every thing is made here, for these words, from the kit's shapes. There are no library models, no ready figures, no people made of blocks, no logos on stands. When the words are about people, show what stands for them (a print on a wall, an empty chair, a coat, a desk with a mug).
2. SHOW THE THING ITSELF, DOING WHAT THE WORDS SAY. A real object that a person knows at once, at its true size, and one clear physical action that is the sentence: a strongroom door opens by itself (hacked), a ton of paper drops on a small desk (rules that hurt startups), a meter spins and prints a bill (you pay). Not a symbol, not a chart in 3D, not things floating or flying about.
3. ONE HERO AT A TIME, on its own, with quiet space round it. The hero is built with care from 25 parts or more: its frame, its edges, bolts, hinges, seams, feet. The rest of the set is plain: walls, floor, a pipe run, a row of lamps.
4. GREY, WITH ONE ACCENT. Concrete, steel, blackened metal, paper. 'accent' is only on the one small thing that matters now (a ring of lamps, a line on a page, a light behind a door), never on walls, never as a flood of light. No other colour. Nothing glows except lamps and that.
5. LIGHT. The room is dim and even; each hero has its own lamp from above (S.spot), and it comes on with its word (S.lit). Never a bright scene, never flashing.
6. A CALM CAMERA. The action is in the things; the camera glides. It keeps the way it looks nearly the same, it does not circle, whip, swing or push in and out. At most 45 degrees a second and at most 1.5 times its distance to the hero a second (both are measured; faster is refused).
7. WEIGHT. Things slide, turn, swing, drop and settle. Nothing pops, bounces, spins for show or pulses. When something heavy lands: S.hit, S.puff, S.burst, once.
8. WORDS ON SCREEN. A title of one to three words with a small line under it, where the wall is empty: clear of the hero, wholly inside the picture when it comes up, about a quarter to a third of the picture wide. Every word and number is in the narration or in the slides: never invent a name, a number or a claim; keep "critics say", "may" and other doubts.
9. The first picture is complete at t 0 and something is already in motion.
10. Plain JavaScript, the body of `function (S, THREE, Math)`: no import, document, window, timers, clock or network. Under 600,000 triangles. Built with loops and small helpers of your own."""

FILM_RULES = """THIS IS THE HOOK: ONE FILM, NOT SEVERAL SCENES. The opening of the video is one continuous picture that plays under all of its sentences. The creator refused the version with a new set for every phrase: "jump all over the place and are very random -- way too colorful way too bright and borderline obnoxious ... simpler but custom".
- ONE PLACE that holds the whole opening: a hall, a yard at dusk, a long bench, a loading dock, a control room, a street at night: choose the one that fits what THIS video is about, and make it different from the worked film's hall when the words suggest another place.
- ONE LINE THROUGH IT. The things the sentences name stand one after another along the way the camera goes, in the order they are said, each 3 to 6 metres from the next. The next one is already in sight, unlit, before its words come.
- ONE CAMERA MOVE from the first frame to the last (S.shot with a key or two for each thing, timed with S.at). Look along the set at an angle (about 25 degrees), not straight at a wall, so there is depth and the next thing waits further on. Come closer for the last one. A cut only when the words turn to another world, at most one in the whole hook.
- A BEAT FOR EACH THING THE WORDS NAME: its lamp comes on with its word, it does its one action, its title stands by it. The strongest action (something breaks, lands, opens) belongs to the strongest claim.
- END on the last thing, near and still, with the picture holding for the last second."""

LOOK_NOTES_2 = ("LOOK AT YOUR FILM. The stills above are your program at the moments named. Judge them as the director "
                "of photography of a serious documentary would: does it look like a real place with real materials; is each "
                "hero known at a glance and built from parts; is there one calm grey with one small accent; is every title "
                "whole, in the picture and clear of the hero; is anything black where something should be seen, burnt "
                "white, cut off, floating, passing through another thing, or empty; does the hero fill a third to a half of "
                "the picture on its words; is the next thing in sight. Fix what is wrong and make the weakest hero better "
                "(its parts, its proportions, its action). Do not add colour, speed or more things. Return the whole program.")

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


def film_example() -> str:
    """The worked film: the opening of the channel's AI scandals video, made by hand to the bar."""
    return (ASSET_DIR / "film_example.js").read_text(encoding="utf-8")


FILM_EXAMPLE_WORDS = ("You probably already heard about Nvidia and Jensen. However, you may have missed the AI agents that hacked real "
                      "companies, the chatbot that undressed real people in photos, and the Anthropic rules that critics say hurt "
                      "startups. And, you may be paying for number three on your electric bill.")
FILM_EXAMPLE_IDEA = ("One long concrete hall, one glide of the camera: a processor's lid lifts under a lamp; a strongroom door unlocks "
                     "itself and swings open; a scan bar runs down three prints and leaves them in blocks; a ton of paper drops "
                     "through a startup's desk; a meter spins and prints a bill with line three lit.")


def guide_2(film: bool = False) -> str:
    """What the writer of a graphite scene is told: its job, the kit, the rules, the worked film."""
    return (("TASK: WRITE THE HOOK'S FILM\nYou write one three.js program that draws the whole opening of a narrated explainer video as "
             "one continuous shot" if film else
             "TASK: WRITE ONE FREE 3D SCENE\nYou write a small three.js program that draws ONE beat of a narrated explainer video, made "
             "only for these words") +
            ". The app plays it under the narration, in the preview and in the 4K render. It runs the program in a locked browser first: a "
            "program that throws, never ends, shows nothing, is too heavy or moves the camera too fast is refused and comes back to you with "
            "the reason.\n\n" + KIT_DOC_2 + "\n\n" + RULES_2 + "\n\n" + (FILM_RULES + "\n\n" if film else "") +
            "A WORKED FILM AT THE BAR (the opening of another video of this channel, five things in one hall). Learn its care: how a hero "
            "is built from parts, how the light comes on with a word, how the camera is timed, how a thing breaks. Make your own place and "
            "your own things; copy none of its objects unless your words name them."
            + ("" if film else " A single scene has one place, one hero and one action: about a fifth of this.") + "\n"
            f"Words: {FILM_EXAMPLE_WORDS}\nIdea: {FILM_EXAMPLE_IDEA}\nProgram:\n{film_example()}\n\n"
            "Answer with the idea (one plain sentence: what the viewer sees) and the program.")


def guide(look: int = 1, film: bool = False) -> str:
    """What the scene writer is told every time: its job, the kit, the rules and one worked scene. A scene made
    before 2026-12-27 (look 1) is changed by the rules it was made with; every new one is a graphite scene."""
    if look == 2:
        return guide_2(film)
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
MODELS_LISTED = 160          # of the library named in the task, the ones the scene's words are about first
MODELS_PER_SCENE = 14        # different models one scene may stand (each is a few megabytes in the page)


def model_catalog() -> list:
    """[{key, name, person, meters}] of ALL the library's models that have a mesh, people first. Never cut here: it was,
    at 140 names in the order of the alphabet, so three new models in the library pushed a house out of a scene that
    was made before and its plain stand-in block showed (the user, 2026-12-27: "what happened to the house in this
    scene"). Only the list in the writer's task is cut (listed_models)."""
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
        return sorted(out, key=lambda r: (not r["person"], r["name"].lower()))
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


def listed_models(catalog: list, about: str = "") -> list:
    """The models named in the writer's task, in the catalog's order: every one, or with a larger library the
    MODELS_LISTED that fit `about` (the scene's words, its slide and the program it has) best."""
    if len(catalog) <= MODELS_LISTED:
        return catalog
    low = str(about or "").lower()
    said = {w.rstrip("s") for w in re.findall(r"[a-z0-9]{3,}", low)} - {"the", "and", "with", "for"}

    def fit(k):
        r = catalog[k]
        words = {w.rstrip("s") for w in re.findall(r"[a-z0-9]{3,}", r["name"].lower())}
        return (r["key"] not in low, -len(words & said), k)
    keep = set(sorted(range(len(catalog)), key=fit)[:MODELS_LISTED])
    return [r for k, r in enumerate(catalog) if k in keep]


def catalog_text(catalog: list, about: str = "") -> str:
    if not catalog:
        return "THE MODEL LIBRARY: empty. Build everything from the kit's shapes."
    catalog = listed_models(catalog, about)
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
        for one in rec.get("span") or []:       # (a film takes its slides over: their own scenes are kept, turned off)
            if isinstance(store.get(str(one)), dict):
                store[str(one)] = {**store[str(one)], "on": False}
        store[str(sid)] = rec
        project.data["free_scenes"] = store
        if rec.get("span"):                     # (and from the 3D world, in the same Undo step: a scene picked there before
            picks = dict(project.data.get("scenes3d_pick") or {})       # would be drawn over the film, or built for nothing)
            for one in rec["span"]:
                if str(one) in picks:
                    picks[str(one)] = "slide"
            project.data["scenes3d_pick"] = picks
        project.save()
    return rec


def on_slides(data: Optional[dict]) -> set:
    """The slides a free scene or the hook's film is turned on for: nothing of the 3D world is drawn there."""
    return {str(sid) for k, v in scenes_of(data).items() if v.get("on", True)
            for sid in (v["span"] if isinstance(v.get("span"), list) and v["span"] else [k])}


def remove_scene(project, sid: str) -> bool:
    with project.lock:
        store = dict(project.data.get("free_scenes") or {})
        had = store.pop(key_for(project.data, sid), None) is not None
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


# 🔥 The hook (the creator, 2026-12-27). Its scenes were first a 3D action set for every phrase: eight worlds in 18
# seconds, a camera that never stopped, strong coloured light, library models. The creator refused that the same
# day ("jump all over the place and are very random -- they are way too colorful way too bright and borderline
# obnoxious ... The meshy objects don't really belong in the free 3D world -- it looks like a cheap game"). The hook
# is now ONE film: one program, one place, one camera move, under all the hook's slides (its record names them).
FILM = "film-hook"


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


def films_of(data: Optional[dict]) -> dict:
    """{key: record} for the films of a project: a program that plays over several slides (record["span"])."""
    return {k: v for k, v in scenes_of(data).items() if isinstance(v.get("span"), list) and v["span"]}


def key_for(data: Optional[dict], sid: str) -> str:
    """The key of what plays on this slide as a free scene: the film it is part of (turned on or off), or its own."""
    return next((k for k, v in films_of(data).items() if str(sid) in map(str, v["span"])), str(sid))


def cards(data: Optional[dict]) -> dict:
    """{slide id: {"idea", "on", "made", ...}} for the scene cards: a film is on the card of every slide it plays on."""
    out = {}
    for k, v in scenes_of(data).items():
        for sid in (v.get("span") if isinstance(v.get("span"), list) else [k]):
            if v.get("span") or key_for(data, sid) == sid:
                out[str(sid)] = {"idea": v.get("idea") or "", "on": bool(v.get("on", True)), "made": v.get("made") or 0,
                                 "cost": v.get("cost") or 0, "notes": list(v.get("notes") or [])[-3:],
                                 "film": len(v["span"]) if v.get("span") else 0}
    return out


def board_look(project) -> dict:
    """The accent colour and the letters of the video's own board (design.css), for a scene in the graphite look:
    a 3D scene, a slide and a cartoon of one video share them. {"accent", "font"}."""
    import explainer_video as xv
    css = (ASSET_DIR / "design.css").read_text(encoding="utf-8")
    name = xv.surface_key(project.data)
    block = re.search(r"html\.surf-" + name + r" \{(.*?)\}", css, flags=re.S)
    root = re.search(r":root \{(.*?)\}", css, flags=re.S)
    accent = ""
    for body, key in ((block, "--surf-ink"), (root, "--gold")):
        got = re.search(re.escape(key) + r":\s*(#[0-9a-fA-F]{6})", body.group(1)) if body else None
        if got:
            accent = got.group(1)
            break
    font = ""
    for sel, fam in re.findall(r"([^{}]*html\.surf-" + name + r" [^{}]*)\{[^{}]*?font-family:\s*([^;}]+)[;}]", css):
        if re.search(r"html\.surf-" + name + r" (\.h1|\.chip)\b", sel):
            font = fam.strip()
            break
    return {"accent": accent or "#46c3cf", "font": font or 'Inter, "Helvetica Neue", Arial, sans-serif'}


def film_request(project, compiled: dict, ids: list) -> dict:
    """What the writer is told about a film over these slides, and what the page gives its program: like
    scene_request, with every slide's own time, words and markup ("beats") and the parts it plays in."""
    slides = {str(m.get("id")): m for m in compiled.get("slides") or []}
    ids = [str(i) for i in ids if str(i) in slides]
    reqs = [scene_request(project, compiled, i) for i in ids]
    if not reqs:
        raise ValueError("The hook has no scene a film can play on.")
    boxes = ((compiled.get("spots") or {}).get("boxes3d") or {})
    t0, t1 = reqs[0]["data"]["t0"], reqs[-1]["data"]["t1"]
    words, beats, parts, images, pictures = [], [], [], {}, []
    for q in reqs:
        off = q["data"]["t0"] - t0
        words += [[w, round(s + off, 3)] for w, s in q["words"]]
        beats.append({"id": q["id"], "t": round(off, 2), "dur": q["dur"], "spoken": q["spoken"], "markup": q["markup"][:2500]})
        box = boxes.get(q["id"])
        parts.append([q["data"]["t0"], q["data"]["t1"],
                      [int(round(float(v))) for v in box] if isinstance(box, (list, tuple)) and len(box) == 4 else None])
        images.update(q["data"]["images"])
        pictures += q["pictures"]
    data = {"t0": t0, "t1": t1, "words": words, "images": images, "parts": parts, "look": 2, **board_look(project)}
    return {"id": FILM, "kind": "film", "dur": round(t1 - t0, 3), "spoken": " ".join(b["spoken"] for b in beats), "words": words,
            "before": reqs[0]["before"], "after": reqs[-1]["after"], "markup": "", "beats": beats, "pictures": pictures[:PICTURES_MAX],
            "data": data, "catalog": [], "hook": True, "film": True, "slides": ids}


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
    """The part of the request that is about this one scene (or the hook's film)."""
    words = " ".join(f"{w}[{t:.1f}]" for w, t in req["words"])
    new_look = int((req.get("data") or {}).get("look") or 1) == 2
    parts = [f"THE {'FILM: the whole hook' if req.get('film') else 'SCENE: ' + req['id']}, {req['dur']:.1f} seconds.",
             "Its words, each with the second it is said (S.at finds them):", words or "(no words)", ""]
    for b in req.get("beats") or []:
        parts += [f"From {b['t']:.1f} s, {b['dur']:.1f} s long: \"{b['spoken']}\". The slide it takes the place of (its facts and "
                  "numbers are checked; use them, not its layout):", b["markup"], ""]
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
    if not new_look:
        about = " ".join([str(req.get("spoken") or ""), str(req.get("markup") or ""), str(notes or ""), str((old or {}).get("code") or "")])
        parts += [catalog_text(req.get("catalog") or [], about), ""]
    if old and (old.get("code") or "").strip():
        parts += ["THE PROGRAM AS IT IS NOW (" + (old.get("idea") or "no idea line") + "):", old["code"], ""]
    if error:
        parts += ["IT WAS REFUSED BY THE CHECK: " + error,
                  "Fix that and return the whole program again (keep what worked).", ""]
    if (notes or "").strip():
        parts += ["THE USER'S NOTES: " + notes.strip(), ""]
    if not old and not error:
        parts.append("Write the program for this " + ("film." if req.get("film") else "scene."))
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
    look = int((req.get("data") or {}).get("look") or 1)
    content.append({"type": "text", "text": guide(look, bool(req.get("film"))) + "\n\n" + task_text(req, notes=notes, old=old, error=error)})
    res = xv.claude_call(client, list(context) + content, max_tokens=FILM_MAX_TOKENS if req.get("film") else WRITE_MAX_TOKENS,
                         schema=SCHEMA, progress=progress, cancel=cancel, **({"model": WRITER_MODEL} if look == 2 else {}))
    if res.get("stop_reason") == "max_tokens":
        raise RuntimeError("Claude's scene was cut off at the token limit. Try again.")
    answer = json.loads(res["text"])
    return {"idea": str(answer.get("idea") or "").strip()[:300], "code": str(answer.get("code") or "").strip(),
            "usage": res.get("usage") or {}}


def film_ids(project, compiled: dict) -> list:
    """The hook's slides its film plays on: every one a free scene could be on."""
    cinema = ((compiled.get("spots") or {}).get("cinema") or {})
    return [i for i in hook_ids(compiled) if i not in cinema]


def film_stills_at(req: dict) -> tuple:
    """Where the film is looked at, as shares of its length: its first moments, then in each slide's part once its
    words have been said (at most ten stills)."""
    dur, out = max(0.1, float(req["dur"])), [0.4]
    for b in req.get("beats") or []:
        out.append(b["t"] + b["dur"] * 0.72)
    out.append(dur - 0.25)
    keep = []
    for x in sorted(out):
        if not keep or x - keep[-1] > 0.6:
            keep.append(x)
    while len(keep) > 10:
        gaps = [(keep[i + 1] - keep[i - 1], i) for i in range(1, len(keep) - 1)]
        keep.pop(min(gaps)[1])
    return tuple(round(x / dur, 4) for x in keep)


def make_scene(project, client, cancel, status, log, *, sid: str, notes: str = "", look: bool = False) -> dict:
    """Claude writes (or, with notes on a scene that is there, changes) the free scene of one slide. The
    program is checked before it is saved; a refused one goes back once with the reason. Nothing is
    saved unless a program plays. Returns {"message", "changed", "cost", "stills"}."""
    import explainer_video as xv
    if not xv.find_chrome():
        raise RuntimeError("Free scenes need Google Chrome on this computer: every new scene is run there first, "
                           "before it may play.")
    compiled = project.compile()
    there = scenes_of(project.data).get(str(sid))
    old = there if (notes or "").strip() else None
    film = str(sid) == FILM
    if film:
        req = film_request(project, compiled, film_ids(project, compiled))
    else:
        req = scene_request(project, compiled, sid)
        # (notes on a scene made before the graphite look change that scene, by the rules it was made with)
        if not old or int(old.get("look") or 1) == 2:
            req["data"].update({"look": 2, **board_look(project)})
    new_look = int(req["data"].get("look") or 1) == 2
    writer = WRITER_LABEL if new_look else xv.model_label()
    name = "the hook's film" if film else f"the scene for {sid}"
    at = film_stills_at(req) if film else (0.06, 0.5, 0.96)
    checks = {"at": at, "timeout": CHECK_TIMEOUT * (3 if film else 1.6 if new_look else 1)}
    context = xv._context_blocks(project, project.timeline())
    cost, tries = 0.0, []

    def prog(text):
        if str(text).startswith("__retry__"):
            status(message=f"{writer}: {str(text)[10:]}")

    # With notes on a scene that is there, Claude may be shown the stills of it (👀 "Let Claude see the slides").
    seen = []
    if look and old:
        for rel in (old.get("stills") or [])[:12 if film else 3]:
            try:
                seen.append((project.dir / rel).read_bytes())
            except OSError:
                pass
    status("freescene", f"{writer} is {'changing' if old else 'writing'} {name}…", 0.15)
    got = write_scene(client, context, req, notes=notes, old=old, stills=seen, cancel=cancel, progress=prog)
    project.add_usage(got["usage"])
    cost += xv.usage_cost(got["usage"])
    status("freescene", f"Running {name} in a locked browser before it may play…", 0.6)
    res = check_scene(got["code"], req["data"], sid=str(sid), **checks)
    if not res["ok"]:
        tries.append(res["error"])
        log(f"🧪 Free scene {sid}: the first program was refused ({res['error'][:200]}); asking once more")
        if cancel is not None and cancel.is_set():
            raise xv.Cancelled()
        status("freescene", f"{writer} is fixing {name}…", 0.7)
        got = write_scene(client, context, req, notes=notes, old={"code": got["code"], "idea": got["idea"]},
                          error=res["error"], cancel=cancel, progress=prog)
        project.add_usage(got["usage"])
        cost += xv.usage_cost(got["usage"])
        status("freescene", f"Running {name} again in the locked browser…", 0.9)
        res = check_scene(got["code"], req["data"], sid=str(sid), **checks)
        if not res["ok"]:
            raise RuntimeError(f"Claude's scene for {sid} could not be played, twice ({res['error']}). Nothing was "
                               f"changed. Try again, or give it a note (${cost:.2f} spent).")
    # 👀 The look pass (user, 2026-12-11: "MUCH more detailed with high fidelity and creativity"): Claude sees
    # the stills of what it wrote and returns a richer program. It is kept only when it plays; else the first stays.
    polished = False
    if look_pass_on() and not old and res.get("stills") and not (cancel is not None and cancel.is_set()):   # (a new scene; a note changes only what it asks)
        status("freescene", f"{writer} is looking at {name} and making it better…", 0.75)
        try:
            better = write_scene(client, context, req,
                                 notes=(LOOK_NOTES_2 + (" The stills are at " + ", ".join(f"{f * req['dur']:.1f} s" for f in at) + ".")
                                        + (" MEASURED FAULTS TO FIX: " + "; ".join(res.get("faults") or []) + "." if res.get("faults") else ""))
                                 if new_look else LOOK_NOTES,
                                 old={"code": got["code"], "idea": got["idea"]}, stills=res["stills"], cancel=cancel, progress=prog)
            project.add_usage(better["usage"])
            cost += xv.usage_cost(better["usage"])
            status("freescene", f"Running {sid}'s richer scene in the locked browser…", 0.92)
            res2 = check_scene(better["code"], req["data"], sid=str(sid), **checks)
            if res2["ok"] and len(res2.get("faults") or []) <= len(res.get("faults") or []):
                got, res, polished = better, res2, True
            elif res2["ok"]:
                log(f"🧪 Free scene {sid}: the richer program has new faults ({'; '.join(res2['faults'])[:160]}); the first one is kept")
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
           "notes": (list(before.get("notes") or []) + ([notes.strip()[:300]] if (notes or "").strip() else []))[-8:],
           **({"look": 2} if new_look else {}), **({"span": req["slides"]} if film else {}),
           **({"faults": res["faults"][:12]} if res.get("faults") else {})}
    save_scene(project, str(sid), rec)
    misses = (res.get("stats") or {}).get("misses") or []
    log(f"🎬 Free scene {sid} {'changed' if old else 'written'} (${cost:.2f}"
        + (", after one fix" if tries else "") + (", made richer after a look at its stills" if polished else "")
        + f", {int((res.get('stats') or {}).get('tris') or 0):,} triangles): {got['idea']}"
        + (f" (words not found in the scene: {', '.join(misses[:4])})" if misses else ""))
    return {"message": f"{'The hook' if film else sid}: {got['idea']}" + (" (fixed once after the check)" if tries else ""),
            "changed": list(req["slides"]) if film else [str(sid)], "cost": round(cost, 4), "stills": stills, "idea": got["idea"]}


# ---------------------------------------------------------------------------
# In the video: the free scenes that play, and what the page needs for them. A free scene is drawn into
# the page's own picture (the canvas the 3D world is drawn into too), in its slide's box, before the
# presenter's window is cut out of that picture; the slide's flat drawing is hidden while it plays.
# ---------------------------------------------------------------------------
def set_on(project, sid: str, on: bool) -> bool:
    """Play this slide's free scene, or not (its program is kept either way). True when one is there."""
    with project.lock:
        store = dict(project.data.get("free_scenes") or {})
        sid = key_for(project.data, sid)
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
    slide that is there (not a video slide, not on a movie or TV screen). A film's slides each have its record,
    with "film": its key."""
    store = scenes_of(project.data)
    if not store:
        return {}
    cinema = ((compiled.get("spots") or {}).get("cinema") or {})
    over = {str(s): k for k, v in films_of(project.data).items() if v.get("on", True) for s in v["span"]}
    out = {}
    for m in compiled.get("slides") or []:
        sid = str(m.get("id"))
        rec = {**store[over[sid]], "film": over[sid]} if sid in over else store.get(sid)
        if not rec or not rec.get("on", True) or sid in cinema or (m.get("insert") and not m.get("new_slide")):
            continue
        if float(m["t1"]) - float(m["t0"]) < 0.3:
            continue
        out[sid] = rec
    return out


def page_parts(project, compiled: dict) -> dict:
    """What the video's page adds for its free scenes: {"free": [{id, t0, t1, box; a film: slides}], "scripts": "<script>..."}
    ({} when none plays). `box` is the part of the picture the scene is drawn in when a presenter, a clip or a
    picture has the other part (the arrangement's own box for a scene on that slide)."""
    live = playing(project, compiled)
    if not live:
        return {}
    boxes = ((compiled.get("spots") or {}).get("boxes3d") or {})
    data, listed, blocks, films = {}, [], [], {}
    for sid, rec in live.items():
        if rec.get("film"):
            films.setdefault(rec["film"], []).append(sid)
            continue
        try:
            req = scene_request(project, compiled, sid)
        except ValueError:
            continue
        d = dict(req["data"], look=2, **board_look(project)) if int(rec.get("look") or 1) == 2 \
            else with_models(dict(req["data"]), rec.get("code") or "", req.get("catalog"))
        box = boxes.get(sid)
        if isinstance(box, (list, tuple)) and len(box) == 4:
            d["box"] = [int(round(float(v))) for v in box]
        data[sid] = d
        listed.append({"id": sid, "t0": d["t0"], "t1": d["t1"], **({"box": d["box"]} if d.get("box") else {})})
        blocks.append(register_script(sid, rec["code"]))
    for key, ids in films.items():
        try:
            d = film_request(project, compiled, ids)["data"]
        except ValueError:
            continue
        data[key] = d
        listed.append({"id": key, "t0": d["t0"], "t1": d["t1"], "slides": ids})
        blocks.append(register_script(key, live[ids[0]]["code"]))
    listed.sort(key=lambda f: f["t0"])
    if not listed:
        return {}
    kit = kit_js()
    payload = json.dumps(data).replace("</", "<" + chr(92) + "/")
    scripts = (f"<script>{_inline(kit)}</script>\n<script>XVFree.setData({payload});</script>\n" + "\n".join(blocks))
    return {"free": listed, "scripts": scripts, "three": _inline((ASSET_DIR / "three.min.js").read_text(encoding="utf-8"))}


def hide_css(ids: list) -> str:
    """The flat drawing of a slide whose free scene plays stays hidden (in every look)."""
    ids = [re.sub(r"[^A-Za-z0-9_-]", "", str(i or "")) for i in ids or []]
    ids = [i for i in ids if i]
    return (", ".join(f"#slides section#{i}" for i in ids) + " { opacity: 0 !important; }\n") if ids else ""
