"""The transitions of the user's spec (2026-12-20: "here are the transition types I want add these transitions and
make them default in additional to the others").

1. Registry: every style a slide change can have is known to the planner, has a length, a clip filter, a sound of
   its own kind (transition sounds stay off unless the video turns them on), a name in both menus of the dialog and
   a painter in transitions.js. The lengths are the ones the spec gives.
2. The automatic deal: the new styles are dealt without any pick; the same style never plays twice in a row; the
   heavy ones (burn flash, iris, the chevrons, the push through a panel) are at least HEAVY_GAP automatic
   transitions apart; the slow dissolve is dealt only between two slides that are mostly a picture; the Christmas
   style is never dealt; the opening still comes in on its slam and its cuts stay quick.
3. A hand pick wins (also a heavy one right after a heavy one, and with transitions off); the older names still
   play; an unknown name is "auto" to the planner and a plain change to the page.
4. In a real render every new style draws a transition: its frames at a quarter, a half and three quarters differ
   from both slides at rest and from each other, the same time drawn twice is the same picture to the pixel, and
   the slide is at rest right after it (no second entrance).
5. Zero dead frames: a post's screenshot, a picture in a spot of its own and a card's screenshot grow slowly while
   their slide is up (a function of the time alone), never past 5%. A "pop" runs past its size and settles.

No Claude and no network; Chrome is used when it is installed.

    python scriptcraft-app-v3/tests/test_transitions_new.py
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
APP = ROOT / "scriptcraft-app-v3"
sys.path.insert(0, str(APP))

NEW = ("whipy", "tear", "glitchcut", "flythrough", "titlepush", "chevron", "chevronl", "iris",
       "softcut", "flash", "radial", "vanish", "punch", "dissolve")
OLD = ("glitch", "paint", "warp", "pixel", "lightleak", "burn", "shatter", "cube", "curl", "zoom", "liquid",
       "lightspeed", "split", "slam", "lens", "shutter", "whip", "xmas")
HEAVY = ("flash", "iris", "chevron", "chevronl", "punch")
# seconds, from the spec (a whip pan: 250-350 ms of travel inside a slightly longer ease)
SPEC = {"whip": (0.25, 0.45), "whipy": (0.25, 0.45), "tear": (0.15, 0.3), "glitchcut": (0.08, 0.16), "flythrough": (0.7, 0.9),
        "titlepush": (0.4, 0.5), "chevron": (0.4, 0.5), "chevronl": (0.4, 0.5), "iris": (0.35, 0.55), "softcut": (0.15, 0.2),
        "flash": (0.28, 0.4), "radial": (0.1, 0.25), "vanish": (0.3, 0.4), "punch": (0.4, 0.6), "dissolve": (0.6, 0.8)}
LABELS = {"whipy": "Whip pan up", "tear": "Data tear", "glitchcut": "Glitch cut", "flythrough": "Fly-through",
          "titlepush": "Push into the lens", "chevron": "Chevron wipe", "chevronl": "Chevron wipe, to the left",
          "iris": "Two-colour iris", "softcut": "Soft cut", "flash": "Burn flash", "radial": "Zoom-blur cut",
          "vanish": "Pull back and vanish", "punch": "Push through a panel", "dissolve": "Slow dissolve"}


def load(name: str):
    spec = importlib.util.spec_from_file_location(name, APP / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


xv = load("explainer_video")
import explainer_fxsound as fxs  # noqa: E402  (the one explainer_video loaded)


def check_registry() -> None:
    assert set(NEW) | set(OLD) == set(xv.TRANSITION_STYLES), set(xv.TRANSITION_STYLES) ^ (set(NEW) | set(OLD))
    assert xv.SLIDE_FX_CHOICES == ("auto", "none") + xv.TRANSITION_STYLES
    assert set(xv.HEAVY_STYLES) == set(HEAVY) and xv.HEAVY_GAP >= 6
    tr = (APP / "static/explainer/transitions.js").read_text(encoding="utf-8")
    known = tr.split("var known = {", 1)[1].split("};", 1)[0]
    paint = tr.split("function paint(slide, fx) {", 1)[1].split("var SWAP_AT = {", 1)[0]
    swap = tr.split("var SWAP_AT = {", 1)[1].split("};", 1)[0]
    overlay = tr.split("overlay: function (fx) {", 1)[1]
    geometry = tr.split("function geometry(fx) {", 1)[1].split("// Filters set per frame", 1)[0]
    for st in xv.TRANSITION_STYLES:
        assert st in xv.TRANSITION_DURS, st
        # (the opening's slam has no clip filter: it comes in from black, before any clip)
        assert st == "slam" or xv._clip_fx_filters(st, 1.0, 0.5, 0, 3.0).startswith(","), f"{st}: a clip takes part"
        assert st in fxs.STYLE_SOUND and fxs.STYLE_SOUND[st] in fxs.KINDS, st
        assert re.search(r"\b%s: 1" % st, known), f"{st}: the page knows it"
        # a painter: how the two pictures are drawn (paint, or a mask shape in geometry), and where they swap
        assert ("fx.style === '%s'" % st) in paint or ("fx.style === '%s'" % st) in geometry, f"{st}: no painter"
        assert st in ("cube", "curl") or re.search(r"\b%s: [0-9.]+" % st, swap), f"{st}: no swap point"
    for st in NEW:
        lo, hi = SPEC[st]
        assert lo <= xv.TRANSITION_DURS[st] <= hi, (st, xv.TRANSITION_DURS[st])
        # each draws something of its own: on the pictures, or over them
        assert ("fx.style === '%s'" % st) in paint or ("fx.style === '%s'" % st) in overlay, st
    assert SPEC["whip"][0] <= xv.TRANSITION_DURS["whip"] <= SPEC["whip"][1], "the whip pan has the spec's length"
    # the whip pan's blur is a real directional one (a one-axis Gaussian inside the filter), across and up
    assert "function whipDef(which, vert)" in tr and "vert ? '0 ' + b : b + ' 0'" in tr
    assert "url(#xv-whipv-inn)" in tr and "url(#xv-whip-inn)" in tr
    # frames are a function of the time: nothing in the file asks the clock or a random number
    code = re.sub(r"//[^\n]*|/\*.*?\*/", "", tr, flags=re.S)
    for banned in ("Math.random", "Date.now", "new Date", "setTimeout", "setInterval", "requestAnimationFrame", "performance.now"):
        assert banned not in code, banned
    # sounds: one of its own kind for each new style; off unless the video turns them on
    assert fxs.page_map({}) is None and fxs.page_map({"fx_sfx": False}) is None
    assert fxs.page_map({"fx_sfx": True}) == fxs.STYLE_SOUND
    for kind in ("fx-swish", "fx-zap", "fx-riser", "fx-suck", "fx-pop", "fx-air"):
        x = xv.sfx_click(kind)
        assert kind in fxs.KINDS and len(x) > 1000 and max(abs(v) for v in x) > 0.03 and abs(x[-1]) < 0.01, kind
        assert x == xv.sfx_click(kind), f"{kind}: the same every time"
    assert {fxs.STYLE_SOUND[s] for s in ("whipy", "chevron", "chevronl")} == {"fx-swish"}
    assert {fxs.STYLE_SOUND[s] for s in ("tear", "glitchcut")} == {"fx-zap"}
    assert fxs.STYLE_SOUND["vanish"] == "fx-suck" and fxs.STYLE_SOUND["iris"] == "fx-pop" and fxs.STYLE_SOUND["flash"] == "fx-riser"
    # the dialog: both menus name every new style, and the pick's menu has a hint for each
    ui = (APP / "templates/index.html").read_text(encoding="utf-8")
    for st, label in LABELS.items():
        assert ("%s: '%s'" % (st, label)) in ui, f"{st}: not in the chip names"
        assert ("['%s', '%s']" % (st, label)) in ui, f"{st}: not in the pick's menu"
    hints = ui.split("const hints = {", 1)[1].split("};", 1)[0]
    for st in NEW + ("whip",):
        m = re.search(r"\b%s: '([^']{20,160})'" % st, hints)
        assert m, f"{st}: no hint"
    assert 'id="xvGapHint"' in ui and "document.getElementById('xvGapFx').onchange" in ui
    # the container's copy is the same file
    for rel in ("static/explainer/transitions.js", "static/explainer/runtime.js", "explainer_video.py", "explainer_fxsound.py"):
        twin = ROOT / "scriptcraft-app-v3-container" / rel
        if twin.is_file():
            assert twin.read_bytes() == (APP / rel).read_bytes(), f"{rel}: run sync-from-v3.sh"


def _deck(n: int, span: float = 6.0) -> list:
    return [{"id": f"s{i:02d}", "t0": i * span, "t1": i * span + span, "kind": ("slide", "scene", "chapter")[i % 3],
             "text": f"Step {i} scene", "section": "A", "section_key": "a"} for i in range(n)]


def _mixed(n: int, span: float = 6.0) -> list:
    """A deck with every reason for a transition: per 16 slides a chapter, two scene changes, a step, the
    presenter coming on, a clip coming on and going."""
    out = []
    for i in range(n):
        s = {"id": f"s{i:03d}", "t0": i * span, "t1": i * span + span, "kind": "slide", "text": f"Plain words {i}",
             "section": "A", "section_key": "a"}
        k = i % 16
        if k == 0:
            s.update(kind="chapter", text=f"Number {1 + i // 16}. Topic")
        elif k in (3, 15):
            s["scene_type"] = f"thing{i}"          # a different picture: a scene change, not a chapter
        elif k == 6:
            s["text"] = f"Step {i}: do it"
        elif k == 9:
            s["presenter"] = True
        elif k == 11:
            s["clip"] = "c"
        out.append(s)
    return out


def check_deal() -> None:
    slides = _mixed(320)
    ev = xv.plan_slide_transitions(slides, mode="full")
    fired = [e for e in ev if e["style"]]
    styles = [e["style"] for e in fired]
    assert len(fired) > 40, len(fired)
    assert all(e["origin"] == "auto" for e in fired)
    # the new styles are dealt without any pick
    dealt = set(styles) & set(NEW)
    assert dealt == set(NEW) - {"dissolve"}, f"not dealt: {sorted(set(NEW) - dealt)}"
    first = [e["style"] for e in fired[:40]]
    assert len(set(first) & set(NEW)) >= 8, f"a video of ordinary length sees them: {first}"
    assert {e["reason"] for e in fired} == {"chapter", "scene", "step", "presenter", "media-enter", "media-leave"}
    in_lists = {st for cyc in xv._STYLE_CYCLE.values() for st in cyc} | set(xv.HOOK_CYCLE)
    assert set(NEW) - {"dissolve"} <= in_lists, set(NEW) - in_lists
    assert "dissolve" not in in_lists, "the slow dissolve is dealt by its own rule only"
    assert "xmas" not in in_lists and "xmas" not in styles, "Christmas is a hand pick only"
    assert set(OLD) - {"xmas", "slam"} <= in_lists, "the older styles are still dealt"
    # never the same style twice in a row
    assert all(a != b for a, b in zip(styles, styles[1:])), [(a, b) for a, b in zip(styles, styles[1:]) if a == b]
    # the heavy ones: at least HEAVY_GAP automatic transitions apart, so at most about one in six
    at = [i for i, st in enumerate(styles) if st in HEAVY]
    assert at, "a heavy one does come round"
    assert all(b - a >= xv.HEAVY_GAP for a, b in zip(at, at[1:])), at
    assert len(at) <= len(styles) / xv.HEAVY_GAP + 1, (len(at), len(styles))
    # subtle keeps the quick cuts long enough to be seen; off plays nothing
    sub = [e for e in xv.plan_slide_transitions(slides, mode="subtle") if e["style"]]
    assert all(e["dur"] >= xv.TRANSITION_MIN_DUR.get(e["style"], 0) for e in sub)
    assert not [e for e in xv.plan_slide_transitions(slides, mode="off") if e["style"]]
    # the slow dissolve: only between two pictures, in place of a plain scene or step change
    assert "dissolve" not in styles
    pics = {s["id"] for s in slides if int(s["id"][1:]) in range(30, 90)}
    ev2 = xv.plan_slide_transitions(slides, mode="full", picture_ids=pics)
    dis = [e for e in ev2 if e["style"] == "dissolve"]
    assert dis, "between two pictures the dissolve is dealt"
    assert all(e["id"] in pics and e["frm"] in pics and e["reason"] in ("scene", "step") for e in dis), dis
    st2 = [e["style"] for e in ev2 if e["style"]]
    assert all(a != b for a, b in zip(st2, st2[1:]))
    # a slide's own markup says it is a picture too (a drawn shot, a post's screenshot)
    assert xv.slide_is_picture({"id": "x", "html": '<div class="toon-shot" data-n="1"></div>'})
    assert not xv.slide_is_picture({"id": "x", "html": '<div class="card"><h2>Words</h2></div>'})
    page = ('<section class="slide" id="p1" data-t0="0"><div class="photo-spot has-post"><div class="post-fill"><img></div></div></section>'
            '<section class="slide" id="p2" data-t0="1"><h1>Words</h1></section>')
    assert xv.picture_ids_of({"photos": {"p9:0": {"file": "a.jpg"}}, "pictures": {"p8": {"file": "b.png"}}}, page) == {"p1", "p8", "p9"}
    # the opening: the slam first, then quick cuts every other card, none of them a long move
    hook = [{"id": f"h{i}", "t0": i * 2.0, "t1": i * 2.0 + 2.0, "kind": "hook-card", "text": f"Card {i}", "section": "Hook",
             "section_key": "hook"} for i in range(26)]
    hev = xv.plan_slide_transitions(hook + [dict(s, t0=s["t0"] + 52, t1=s["t1"] + 52) for s in _deck(6)], mode="full")
    hfx = [e for e in hev if e["id"].startswith("h") and e["style"]]
    assert hfx[0]["style"] == "slam" and hfx[0]["reason"] == "hook-open"
    assert all(e["style"] in xv.HOOK_CYCLE for e in hfx[1:]) and all(a["style"] != b["style"] for a, b in zip(hfx, hfx[1:]))
    assert xv.HOOK_CYCLE[:8] == ("glitch", "shatter", "zoom", "lightspeed", "pixel", "split", "warp", "lightleak"), "the opening's cuts stay"
    assert not set(xv.HOOK_CYCLE) & set(HEAVY) and all(xv.TRANSITION_DURS[s] <= 1.0 for s in xv.HOOK_CYCLE)


def check_picks() -> None:
    slides = _deck(40)
    base = [e for e in xv.plan_slide_transitions(slides, mode="full")]
    first_heavy = next(e for e in base if e["style"] in HEAVY)
    nxt = slides[first_heavy["index"] + 1]["id"]
    # a hand pick wins: a heavy style right after a heavy one, and the same style as the one before
    for pick in ("iris", first_heavy["style"], "dissolve", "xmas", "glitchcut"):
        ev = xv.plan_slide_transitions(slides, mode="full", gaps={f'{first_heavy["id"]}>{nxt}': {"fx": pick, "dur": "normal"}})
        got = next(e for e in ev if e["id"] == nxt)
        assert got["style"] == pick and got["origin"] == "manual" and got["reason"] == "manual", (pick, got)
        assert next(e for e in ev if e["id"] == first_heavy["id"])["style"] == first_heavy["style"]
    # with transitions off a pick still plays, at full strength; "none" plays nothing
    ev = xv.plan_slide_transitions(slides, mode="off", gaps={"s04>s05": "chevron", "s07>s08": {"fx": "none"}})
    assert [(e["id"], e["style"]) for e in ev if e["style"]] == [("s05", "chevron")]
    assert next(e for e in ev if e["id"] == "s05")["amp"] == 1.0
    # short / normal / long on a pick; a quick cut never goes under what can be seen
    durs = {k: next(e for e in xv.plan_slide_transitions(slides, mode="full", gaps={"s04>s05": {"fx": "flythrough", "dur": k}})
                    if e["id"] == "s05")["dur"] for k in xv.GAP_DURS}
    assert durs["short"] < durs["normal"] < durs["long"], durs
    quick = next(e for e in xv.plan_slide_transitions(slides, mode="full", gaps={"s04>s05": {"fx": "glitchcut", "dur": "short"}})
                 if e["id"] == "s05")
    assert quick["dur"] >= 0.12, quick
    # the older names still play: saved videos keep theirs, by either way of saving a pick
    for st in OLD + NEW:
        ev = xv.plan_slide_transitions(slides[:4], mode="full", overrides={"s02": st})
        assert next(e for e in ev if e["id"] == "s02")["style"] == st, st
        assert xv.normalize_gaps({"s01>s02": st}) == {"s01>s02": {"fx": st, "dur": "normal"}}
        assert xv.slide_fx_key(st.upper()) == st
    # an unknown name is not an error: it is "auto"
    assert xv.slide_fx_key("wobble") == "auto" and xv.normalize_gaps({"s01>s02": "wobble"}) == {}
    assert xv.transition_duration("wobble", "full") == 0.5


# ---- the real page ---------------------------------------------------------------------------------------------

_PNG = ("data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAgAAAAICAIAAABLbSncAAAAFklEQVR4nGP8z8DAwMDAxMDAwMDAAAANHQEDasKb6QAAAABJRU5ErkJggg==")


def _card(sid, t0, t1, bg, panel, extra=""):
    return (f'<section class="slide kind-slide" id="{sid}" data-kind="slide" data-t0="{t0:.3f}" data-t1="{t1:.3f}" '
            f'data-sidx="0" data-slabel="" data-hud="on" data-transition="push" data-tracker="">'
            f'<div style="position:absolute;left:0;top:0;width:1920px;height:1080px;background:{panel}"></div>'
            f'<h1 class="h1" id="{sid}-h" style="position:absolute;left:200px;top:330px">Heading {sid}</h1>'
            f'<div class="card" style="position:absolute;left:1100px;top:300px;width:560px;height:560px;border-radius:40px;background:{bg}"></div>'
            f'{extra}</section>')


_COLS = [("#f5b83d", "#13213a"), ("#4c8dff", "#241a12"), ("#3cc878", "#1a2232"), ("#f05252", "#121824"), ("#c084fc", "#10261c")]


def _comp(styles: list, extra: dict = None, span: float = 3.0) -> dict:
    ids = [f"n{i:02d}" for i in range(len(styles) + 1)]
    times = [(i * span, i * span + span) for i in range(len(ids))]
    slides = [{"id": i, "t0": t0, "t1": t1, "kind": "slide", "section": "A", "section_key": "a", "text": i}
              for i, (t0, t1) in zip(ids, times)]
    html = "\n".join(_card(i, t0, t1, *_COLS[k % len(_COLS)], extra=(extra or {}).get(i, ""))
                     for k, (i, (t0, t1)) in enumerate(zip(ids, times)))
    comp = {"html": html, "slides": slides, "duration": times[-1][1], "start": 0.0, "end": times[-1][1], "sections": ["A"],
            "host_windows": [], "host_sections": []}
    xv.apply_transition_plan(comp, mode="full", overrides={i: st for i, st in zip(ids[1:], styles)})
    return comp


def _px(png: bytes):
    from PIL import Image
    return Image.open(io.BytesIO(png)).convert("RGB")


def _differ(a, b) -> float:
    """The share of the frame's pixels that are clearly not the same in the two pictures."""
    from PIL import ImageChops
    d = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > 14 else 0)
    return d.histogram()[255] / float(a.size[0] * a.size[1])


async def _frames(page: Path, times: list, probe: str = "") -> list:
    exe, new = xv.find_chrome()
    out = []
    async with xv._Chrome(exe, new) as ch:
        await ch.open(page, 0.25, transparent=False)
        for t in times:
            png = await ch.frame(t)
            out.append((_px(png), json.loads(await ch.evaluate(probe)) if probe else None))
        err = await ch.evaluate("window.__err || ''")
    assert not err, err
    return out


REST = """JSON.stringify((() => { const fx = window.XVFx.current; const all = Array.from(document.querySelectorAll('section.slide.on'));
    return {fx: fx ? fx.style : '', left: all.filter(e => e.style.transform || e.style.filter || (e.style.maskImage && e.style.maskImage !== 'none'))
        .map(e => e.id), zb: (document.getElementById('fx-zb') || {style: {display: 'none'}}).style.display,
        blur: all.map(e => Array.from(e.children).filter(c => /blur/.test(c.style.filter || '') || c.style.transform
            || (c.style.opacity !== '' && +c.style.opacity < 1)).length)}; })())"""


def check_render(folder: Path) -> None:
    if not xv.find_chrome():
        print("  (Chrome not installed: the page checks are skipped)")
        return
    comp = _comp(list(NEW) + ["lightleak", "wobble"])
    fx = {s["id"]: (s["fx"], s["fx_dur"], s["t0"]) for s in comp["slides"]}
    assert [fx[f"n{i + 1:02d}"][0] for i in range(len(NEW))] == list(NEW), fx
    assert fx[f"n{len(NEW) + 1:02d}"][0] == "lightleak", "an older name still plays"
    page = folder / "new_fx.html"
    html = xv.page_html(comp, mode="render")
    page.write_text(html, encoding="utf-8")
    for st in NEW:
        assert f'data-fx="{st}"' in html, st
    times, where = [], {}
    for k, st in enumerate(list(NEW) + ["lightleak"]):
        _, dur, t0 = fx[f"n{k + 1:02d}"]
        where[st] = len(times)
        # the old slide at rest, three moments of the effect, the half again, just after it, the new slide at rest
        times += [t0 - 0.4, t0 + 0.25 * dur, t0 + 0.5 * dur, t0 + 0.75 * dur, t0 + 0.5 * dur, t0 + dur + 0.02, t0 + dur + 1.2]
    got = asyncio.run(_frames(page, times, REST))
    for st in list(NEW) + ["lightleak"]:
        a = where[st]
        (before, _), (q1, p1), (q2, p2), (q3, _), (q2b, _), (just, pj), (after, pa) = got[a:a + 7]
        assert p1["fx"] == st and p2["fx"] == st, (st, p1, p2)
        for name, f in (("a quarter", q1), ("the half", q2), ("three quarters", q3)):
            assert _differ(f, before) > 0.004, f"{st}: at {name} the frame is the old slide"
            assert _differ(f, after) > 0.004, f"{st}: at {name} the frame is the new slide"
        assert _differ(q1, q2) > 0.004 and _differ(q2, q3) > 0.004 and _differ(q1, q3) > 0.004, f"{st}: it does not move"
        # (the older light leak is only checked to still play: its blur under a small scale is drawn a hair
        # differently after a different frame, which is how it was before this change)
        if st in NEW:
            assert q2.tobytes() == q2b.tobytes(), f"{st}: the same time drawn twice is not the same picture"
        else:
            assert _differ(q2, q2b) < 0.01, f"{st}: the same time drawn twice ({_differ(q2, q2b):.4f})"
        # at rest right after it: nothing left on a slide, no blur layer, and no second entrance of the pieces
        assert pj["fx"] == "" and pj["left"] == [] and pj["zb"] == "none", (st, pj)
        assert all(n == 0 for n in pj["blur"]), f"{st}: the slide's pieces came in again after it"
        # (the moving background and the progress bar are the only things that differ a second later)
        assert _differ(just, after) < 0.03, f"{st}: the slide jumps after the transition ({_differ(just, after):.4f})"
        assert pa["fx"] == "" and pa["left"] == [], (st, pa)
    # an unknown name on a slide: a plain change, and no error on the page
    odd = folder / "odd_fx.html"
    odd.write_text(xv.page_html(_comp(["chevron"]), mode="render").replace('data-fx="chevron"', 'data-fx="wobble"'), encoding="utf-8")
    ((_, po),) = asyncio.run(_frames(odd, [3.1], REST))
    assert po["fx"] == "", po
    # the chevrons and the iris are solid shapes in the deck's accent colours over the frame
    (ch, _), (chl, _), (ir, _) = [got[where[st] + 2] for st in ("chevron", "chevronl", "iris")]
    W, H = ch.size
    gold, blue = (245, 184, 61), (76, 141, 255)
    near = lambda c, ref: all(abs(c[i] - ref[i]) < 26 for i in range(3))          # noqa: E731
    share = lambda im, ref: sum(near(im.getpixel((x, y)), ref) for x in range(0, W, 4) for y in range(0, H, 4)) / ((W // 4) * (H // 4))  # noqa: E731
    assert share(ch, gold) > 0.12, f"the chevron is a wide band of the first accent ({share(ch, gold):.3f})"
    assert share(chl, blue) > 0.12, f"the chevron to the left is a wide band of the second accent ({share(chl, blue):.3f})"
    q_ir = got[where["iris"] + 1][0]
    assert share(q_ir, gold) > 0.05 and share(q_ir, blue) > 0.05, "the iris is two circles, one in each accent"


DRIFT = """JSON.stringify((() => { const s = e => e ? (e.style.transform || '') : null;
    const post = document.querySelector('#n00 .post-fill > img'), shot = document.querySelector('#n00 .skeleton.xpost.shot'),
          pop = document.getElementById('pop1'), head = document.getElementById('n00-h');
    return {post: s(post), shot: shot ? shot.style.backgroundSize : null, pop: s(pop), head: s(head)}; })())"""


def check_drift_and_pop(folder: Path) -> None:
    rt = (APP / "static/explainer/runtime.js").read_text(encoding="utf-8")
    for needle in ("function stillDrift(s, t)", "function driftOf(s, t)", "var DRIFT = 0.045;", "stillDrift(s, t);",
                   "var grow = driftOf(s, t);", "+ driftOf(s, t).toFixed(4) + ')';",
                   "s.trans === 'push' && !s.fx && t < s.t0 + inLen(s)"):
        assert needle in rt, needle
    # a pop runs past its size and comes back (the spec's spring, 0.5 -> 1.05 -> 1.0): the runtime's own bounce
    assert "case 'pop': o = clamp(r * 3, 0, 1); tf = 'scale(' + (0.5 + 0.5 * pb).toFixed(4) + ')'" in rt and "pb = E.bounce(r)" in rt
    if not xv.find_chrome():
        return
    extra = {"n00": (f'<div class="quote-split has-post" style="position:absolute;left:120px;top:560px;width:700px;height:420px">'
                     f'<div class="photo-spot has-post" style="width:300px;height:300px"><div class="post-fill"><img alt="" width="200" height="200" src="{_PNG}"></div></div></div>'
                     f'<div class="skeleton xpost shot" style="position:absolute;left:900px;top:80px;width:300px;background-image:url({_PNG});aspect-ratio:3 / 2"></div>'
                     f'<div id="pop1" data-anim="pop" data-t="1.0" style="position:absolute;left:520px;top:120px;width:160px;height:160px;background:#fff"></div>')}
    comp = _comp(["softcut"], extra=extra, span=6.0)
    page = folder / "drift.html"
    page.write_text(xv.page_html(comp, mode="render"), encoding="utf-8")
    ts = [0.3, 3.0, 5.9, 3.0] + [1.0 + k * 0.025 for k in range(1, 23)] + [2.2]
    got = [p for _, p in asyncio.run(_frames(page, ts, DRIFT))]
    scale = lambda v: float(re.search(r"scale\(([0-9.]+)\)", v).group(1))          # noqa: E731
    a, b, c, b2 = got[:4]
    assert 1.0 <= scale(a["post"]) < scale(b["post"]) < scale(c["post"]) <= 1.05, (a, b, c)
    assert abs((scale(b["post"]) - scale(a["post"])) / 2.7 - (scale(c["post"]) - scale(b["post"])) / 2.9) < 0.001, "a constant rate"
    assert b == b2, "a function of the time alone"
    size = lambda v: float(v.split("%")[0])          # noqa: E731
    assert 100.0 <= size(a["shot"]) < size(b["shot"]) < size(c["shot"]) <= 105.0, (a["shot"], c["shot"])
    assert a["head"] == "" and c["head"] == "", "words do not drift"
    pops = [scale(p["pop"]) for p in got[4:-1]]
    assert pops[0] < 0.9 and 1.02 < max(pops) < 1.12, f"the pop runs past its size: {max(pops):.3f}"
    assert 0.1 < (pops.index(max(pops)) + 1) * 0.025 < 0.3, "its peak is 100 to 300 ms in"
    assert abs(scale(got[-1]["pop"]) - 1.0) < 0.004 if got[-1]["pop"] else True, got[-1]


def main() -> None:
    with tempfile.TemporaryDirectory(prefix="xv-newfx-") as tmp:
        folder = Path(tmp)
        for name, fn in (("registry", check_registry), ("automatic deal", check_deal), ("picks and old names", check_picks),
                         ("real render", lambda: check_render(folder)), ("drift and pop", lambda: check_drift_and_pop(folder))):
            fn()
            print(f"  ok  {name}")
    print("PASS test_transitions_new")


if __name__ == "__main__":
    main()
