"""Richer transitions (2026-11-25, "much more detailed and advanced").

1. Every ordinary slide change is a layered move: the slide's pieces leave and
   arrive one after another in depth with a little motion blur (depth, sweep,
   zoom-through into a chapter card, parallax into a scene, drop for the
   asset). "Transitions off" keeps the plain push.
2. In a 3D look an ordinary change moves the world (board flip or whip pan,
   panel spin, sheet slide or whip, card fold with a page turn); the slide
   cuts while it cannot be seen.
3. Six new styles: cube, curl, zoom, liquid, lightspeed, split.
4. The first seven styles carry extra layers, and every style lands with a
   punch, a colour fringe and a flare at the swap.

No Claude and no network; Chrome is used when it is installed.

    python scriptcraft-app-v3/tests/test_transitions_advanced.py
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import os
import re
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
NEW = ("cube", "curl", "zoom", "liquid", "lightspeed", "split")
OLD = ("glitch", "paint", "warp", "pixel", "lightleak", "burn", "shatter")


def load(name: str, app: str):
    spec = importlib.util.spec_from_file_location(name, ROOT / app / "explainer_video.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


xv = load("explainer_video", APPS[0])


def js(name: str) -> str:
    return (ROOT / APPS[0] / "static" / "explainer" / name).read_text(encoding="utf-8")


def check_registry() -> None:
    # "slam" (2026-12-02) is the opening's own cut, last in the registry.
    # (2026-12-18: the lens flip, the shutter snap and the whip pan follow it; tests/test_edit_transitions.py)
    # (2026-12-20: the styles of the user's transition spec are between them; tests/test_transitions_new.py checks
    # their lengths, which are the spec's: a glitch cut is 0.14 s)
    SPEC = ("whipy", "tear", "glitchcut", "flythrough", "titlepush", "chevron", "chevronl", "iris", "softcut", "flash",
            "radial", "vanish", "punch", "dissolve")
    assert xv.TRANSITION_STYLES == OLD + NEW + ("slam",) + SPEC + ("lens", "shutter", "whip", "xmas"), xv.TRANSITION_STYLES
    for st in xv.TRANSITION_STYLES:
        assert st in SPEC or 0.4 < xv.TRANSITION_DURS[st] < 1.4, st
        assert st in xv.SLIDE_FX_CHOICES
    used = {st for cyc in xv._STYLE_CYCLE.values() for st in cyc}
    assert "xmas" not in used, "the Christmas transition is only where it is picked"
    assert used <= set(xv.TRANSITION_STYLES) and set(NEW) <= used, "every new style is in the automatic rotation"
    for st in NEW:
        assert xv._clip_fx_filters(st, 1.0, 0.5, 0, 3.0).startswith(","), st
    tr = js("transitions.js")
    known = tr.split("var known = {", 1)[1].split("};", 1)[0]
    for st in xv.TRANSITION_STYLES:
        assert re.search(r"\b%s: 1" % st, known), st
    for fn in ("drawCube", "drawCurl", "drawZoom", "drawLightspeed", "drawLiquid", "drawSplit",
               "extraPixel", "extraGlitch", "extraInk", "extraLeak", "extraWarp", "extraBurn", "extraStrobe", "swapFlare"):
        assert f"function {fn}(" in tr, fn
    ui = (ROOT / APPS[0] / "templates/index.html").read_text(encoding="utf-8")
    for label in ("Cube turn", "Page curl", "Zoom-through", "Liquid morph", "Light speed", "Split panels"):
        assert ui.count(label) >= 2, label
    for name in ("runtime.js", "transitions.js", "scene3d.js"):
        assert (ROOT / APPS[0] / "static/explainer" / name).read_bytes() == \
            (ROOT / APPS[1] / "static/explainer" / name).read_bytes(), name
    for name in ("explainer_video.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name


def _card(sid, t0, t1, kind, kicker, title, bg):
    return (f'<section class="slide kind-{kind}" id="{sid}" data-kind="{kind}" data-t0="{t0:.3f}" data-t1="{t1:.3f}" '
            f'data-sidx="0" data-slabel="" data-hud="on" data-transition="push" data-tracker="">'
            f'<div class="kicker" id="{sid}-k" style="position:absolute;left:200px;top:260px">{kicker}</div>'
            f'<h1 class="h1" id="{sid}-h" style="position:absolute;left:200px;top:330px">{title}</h1>'
            f'<div id="{sid}-c" style="position:absolute;left:200px;top:560px;width:700px;height:200px;background:{bg};border-radius:20px"></div>'
            f'</section>')


PLAIN = {"b": "none", "c": "none"}     # no stylized effect on these changes (as a user can pick)


def _comp(mode="full", overrides=None, kinds=("slide", "slide", "chapter")):
    times = [(0.0, 3.0), (3.0, 6.0), (6.0, 9.0)]
    ids = ["a", "b", "c"]
    slides = [{"id": i, "t0": t0, "t1": t1, "kind": k, "section": "A", "section_key": "a", "text": i}
              for i, (t0, t1), k in zip(ids, times, kinds)]
    colors = {"a": "#f5b83d", "b": "#4c8dff", "c": "#3cc878"}
    html = [_card(i, t0, t1, k, "KICKER " + i, "Heading " + i, colors[i]) for i, (t0, t1), k in zip(ids, times, kinds)]
    comp = {"html": "\n".join(html), "slides": slides, "duration": 9.0, "start": 0.0, "end": 9.0,
            "sections": ["A"], "host_windows": [], "host_sections": []}
    xv.apply_transition_plan(comp, mode=mode, overrides=overrides or {})
    return comp


def check_layered_config() -> None:
    rt = js("runtime.js")
    for needle in ("var MOVES = CFG.moves !== false;", "function piecesOf(el)", "function layerSlide(s, t)",
                   "if (s.kind === 'chapter') return 'zoom';", "if (s.kind === 'scene') return 'parallax';",
                   "XVBoard.worldMoves[el.id] ? 'cut'", "s.el.__pane = true;"):
        assert needle in rt, needle
    on = _comp("full", PLAIN)
    assert on["transition_mode"] == "full" and not any(s.get("fx") for s in on["slides"] if not s.get("hook")), "ordinary changes: no stylized fx (the opening slams, 2026-12-02)"
    cfg = json.loads(xv.page_html(on, mode="render").split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert cfg["moves"] is True
    off = _comp("off")
    cfg = json.loads(xv.page_html(off, mode="render").split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert cfg["moves"] is False


def check_world_config() -> None:
    sc = js("scene3d.js")
    for needle in ("function worldMoveAt(t)", "window.XVBoard.worldMoves = wmap;", "function whipOf(t)",
                   "stage.board = tiltG;", "stage.sheet = sheetG;", "stage.page = pageG;", "stage.sparks = new T.Points("):
        assert needle in sc, needle


PROBE = """JSON.stringify((() => {
    const pick = id => { const e = document.getElementById(id); return e ? {tf: e.style.transform || '', f: e.style.filter || '', o: e.style.opacity} : null; };
    const s = document.getElementById('surface');
    return {err: window.__err || '', bh: pick('b-h'), bc: pick('b-c'), ah: pick('a-h'), ch: pick('c-h'), bs: pick('b'),
            wm: (window.XVBoard || {}).worldMoves || null, r: window.__review || null,
            sv: s ? s.style.visibility : null, sf: s ? s.style.filter : null};
})())"""


async def _probe(path: Path, times: list) -> list:
    exe, new = xv.find_chrome()
    out = []
    async with xv._Chrome(exe, new) as ch:
        await ch.open(path, 0.6, transparent=False)
        for t in times:
            png = await ch.frame(t)
            out.append((png, json.loads(await ch.evaluate(PROBE))))
    return out


def check_layered_render(folder: Path) -> None:
    page = folder / "moves.html"
    page.write_text(xv.page_html(_comp("full", PLAIN), mode="render"), encoding="utf-8")
    (_, mid), (_, late), (_, out_mid), (_, zoom) = asyncio.run(_probe(page, [3.12, 4.6, 3.1, 6.2]))
    assert not mid["err"], mid["err"]
    # Arriving: the heading is moving in with blur; the card after it is further behind (staggered).
    assert mid["bh"]["tf"] and "blur(" in mid["bh"]["f"], mid["bh"]
    bh_blur = float(re.search(r"blur\(([\d.]+)px\)", mid["bh"]["f"]).group(1))
    bc_blur = float(re.search(r"blur\(([\d.]+)px\)", mid["bc"]["f"]).group(1))
    assert bc_blur > bh_blur, (bh_blur, bc_blur)
    # Settled: no blur, no leftover move.
    assert late["bh"]["f"] == "" and late["bh"]["tf"] == "" and late["bc"]["f"] == "", late
    # Leaving: the old slide's pieces fade and blur on their way out.
    assert "blur(" in out_mid["ah"]["f"] and float(out_mid["ah"]["o"] or 1) < 1, out_mid["ah"]
    # Into a chapter card: the old slide zooms through the camera.
    assert "scale(" in zoom["bs"]["tf"] and "blur(" in zoom["bs"]["f"], zoom["bs"]
    assert zoom["ch"]["tf"], "the chapter card's pieces rise in"
    off = folder / "moves_off.html"
    off.write_text(xv.page_html(_comp("off"), mode="render"), encoding="utf-8")
    ((_, plain),) = asyncio.run(_probe(off, [3.12]))
    assert plain["bh"]["f"] == "" and plain["bh"]["tf"] == "", "transitions off keeps the plain push"


def check_world_render(folder: Path) -> None:
    comp = _comp("full", PLAIN)
    for look, kind in (("tilt", "flip"), ("island", "spin"), ("tabletop", "slide"), ("popup", "turn")):
        page = folder / f"world_{look}.html"
        page.write_text(xv.page_html(comp, mode="render", film_look=look), encoding="utf-8")
        (_, before), (_, at), (_, after) = asyncio.run(_probe(page, [2.7, 3.0, 4.2]))
        assert not at["err"], at["err"]
        assert at["wm"].get("b") == kind, (look, at["wm"])
        assert at["r"]["move"] == kind and before["r"]["move"] == kind and after["r"]["move"] == "", (look, at["r"])
        # The swap happens out of sight: hidden (edge-on, turned away, folded) or off the frame.
        quad = at["r"].get("quad") or []
        off_frame = quad and all(q[0] < 0 or q[0] > 1920 for q in quad)
        assert at["sv"] == "hidden" or off_frame, (look, at["sv"], quad)
        assert after["sv"] == "" and after["bh"]["f"] == "", (look, after)


def check_new_styles(folder: Path) -> None:
    from PIL import Image

    def diff(a, b):
        a, b = a.resize((160, 90)).convert("RGB"), b.resize((160, 90)).convert("RGB")
        return sum(abs(x - y) for x, y in zip(a.tobytes(), b.tobytes())) / (160 * 90 * 3)

    for st in NEW + ("pixel", "glitch"):
        comp = _comp("full", {"b": st})
        assert comp["slides"][1]["fx"] == st, comp["slides"][1]
        dur = comp["slides"][1]["fx_dur"]
        page = folder / f"fx_{st}.html"
        page.write_text(xv.page_html(comp, mode="render"), encoding="utf-8")
        shots = asyncio.run(_probe(page, [2.6, 3.0 + dur * 0.5, 3.0 + dur + 0.6]))
        for _, info in shots:
            assert not info["err"], (st, info["err"])
        before, mid, after = [Image.open(io.BytesIO(png)) for png, _ in shots]
        assert diff(before, mid) > 4 and diff(after, mid) > 4, (st, diff(before, mid), diff(after, mid))
        settled = shots[2][1]["bh"]
        assert settled["f"] == "" and "rotateY" not in settled["tf"], (st, settled)


def main() -> None:
    check_registry()
    check_layered_config()
    check_world_config()
    if not xv.find_chrome():
        print("skip  renders: Chrome is not installed")
    else:
        folder = Path(tempfile.mkdtemp(prefix="xv-moves-"))
        check_layered_render(folder)
        check_world_render(folder)
        check_new_styles(folder)
        print(f"ok    renders in {folder}")
    print("PASS  transitions: layered slide changes, world moves in the 3D looks, six new styles, richer originals")


if __name__ == "__main__":
    main()
