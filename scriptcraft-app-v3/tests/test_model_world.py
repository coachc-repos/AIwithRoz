"""Model world, a 3D look after JoshSullivanSpace's videos (user, 2026-12-02: "we need to do a
much better job with our 3D rendering ... they are building scenes with animation and objects
matching the script"; the user picked that channel's look first).

Checks: the look is registered (FILM_LOOKS, THREE_LOOKS, its dark plaque face, the pickers);
the stat plate is in the kit Claude builds from (not a prop); labels are white sign cards and
the caption a dark plaque; a real render: sand terrain, a red dashed site line, the plate,
the credit line and the chapter number, and no page error. No network and no Claude.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_model_world.py
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="mw-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_scenes3d as ts  # noqa: E402

xv, s3d = ts.xv, ts.s3d
import explainer_styles as st  # noqa: E402


def o(key, kind, x, z, size=1.0, color="", label="", text="", at="+0.2"):
    return {"key": key, "kind": kind, "x": x, "z": z, "lift": 0, "size": size, "turn": 0, "color": color,
            "label": label, "text": text, "logo": "", "shape": "", "at": at, "enter": "pop", "loop": "none"}


SPEC = {"kicker": "Texas Starbase", "title": "Ten ways to build faster",
        "objects": [o("ship", "rocket", -2.2, 0, 2.2, "#2b2f33", "Starship", at="+0.1"),
                    o("pads", "plate", 2.4, -0.8, 1.4, "", "", "10 | PLANNED PADS", at="+0.4")],
        "links": [], "camera": [{"at": "start", "focus": "all", "zoom": 1, "orbit": 0}]}


def check_registry() -> None:
    assert "model-world" in st.FILM_LOOKS and "model-world" in st.THREE_LOOKS
    assert st.STAGE_FACE["model-world"] == "#1f2328" and st.STAGE_SKIN["model-world"] == ""
    css = st.stage_scene_css(["s02"])
    assert "body.look-model-world #s3d-labels .s3d-pill" in css and "text-transform: uppercase" in css
    assert "body.look-model-world #s3d-cap { background: #23272c" in css
    assert "plate" in s3d.KINDS and "'125,000 | ACRES'" in s3d.KINDS["plate"] and "plate" not in s3d.PROP_KINDS
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    # (the setup picker starts on it since 2026-12-04: 3D by default)
    assert '<option value="model-world" selected>look: model world (3D)</option>' in ui
    assert '<option value="model-world">Model world (3D)</option>' in ui and "'model-world': 'Model world'" in ui
    assert "'crayon-world', 'model-world'];" in ui
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    assert "LOOK === 'model-world'" in js and "plate: function (o)" in js and "function statTex(" in js
    assert "var MUTE = LOOK === 'model-world';" in js and "MUTE = false;" in js
    for name in ("explainer_styles.py", "explainer_scenes3d.py", "templates/index.html", "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    Model world is a 3D look (registry, dark plaque face, both pickers); the stat plate is in the kit, "
          "not a prop; labels are sign cards, the caption a dark plaque")


def check_render() -> None:
    if not xv.find_chrome():
        print("skip  Model world render: no Chrome")
        return
    from PIL import Image
    raw = ts.RAW.replace('id="s03" data-at="then the index fund paid" data-kind="slide"',
                         'id="s03" data-at="then the index fund paid" data-kind="chapter"')
    p = ts.FakeProject(raw)
    srcs = s3d.scene_sources(p)
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": s3d.clean_spec(SPEC)}, "s01": {"src": srcs["s01"], "keep": True}}
    comp = p.compile()
    sc = [x for x in s3d.payload(p, comp)] or []
    # One scene rests alone unless forced: the user's pick shows it.
    p.data["scenes3d_pick"] = {"s02": "scene"}
    sc = s3d.payload(p, comp)
    assert [x["id"] for x in sc] == ["s02"], sc
    html = xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc)
    assert 'film-stage look-model-world' in html
    folder = Path(tempfile.mkdtemp(prefix="mw-"))
    page = folder / "mw.html"
    page.write_text(html, encoding="utf-8")
    s02 = sc[0]
    s03 = next(s for s in comp["slides"] if s["id"] == "s03")
    times = [max(0.5, s02["t0"] - 1.5), s02["t0"] + 1.8, s03["t0"] + 1.0]

    async def shoot():
        exe, hn = xv.find_chrome()
        out = []
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            for t in times:
                png = await ch.frame(t)
                info = await ch.evaluate("JSON.stringify({err: window.__err || '', look: (window.__review || {}).look, "
                                         "dive: (window.__review || {}).dive, "
                                         "scene: (window.__review || {}).scene, chap: (document.getElementById('mw-chap') || {}).textContent, "
                                         "chapA: +((document.getElementById('mw-chap') || {style: {}}).style.opacity || 0), "
                                         "credit: (document.getElementById('mw-credit') || {}).textContent})")
                out.append((Image.open(io.BytesIO(png)).convert("RGB"), __import__("json").loads(info)))
        return out
    (board, i0), (scene, i1), (after, i2) = asyncio.run(shoot())
    for info in (i0, i1, i2):
        assert not info["err"] and info["look"] == "model-world", info
    # No credit line in the corner (user, 2026-12-04, of "AI with Roz · original 3D animation · artist's concept":
    # "make sure this is removed").
    assert i1["scene"] == "s02" and not i1.get("credit"), i1
    # Not a tabletop (2026-12-03): a slide fills the frame (no world, no corner number over it);
    # the 3D scene is the world.
    assert i0["dive"] > 0.95 and i2["dive"] > 0.95 and i1["dive"] < 0.05, (i0, i1, i2)
    assert i0["chapA"] == 0 and i2["chap"] == "" and i2["chapA"] == 0, (i0, i2)      # (no chapter number: user, 2026-12-11)

    def count(img, test):
        return sum(1 for px in img.resize((480, 270)).getdata() if test(*px))

    def sand(r, g, b):          # warm, light, low saturation
        return 180 < r < 245 and 165 < g < 235 and 130 < b < 215 and r - b > 15
    def terracotta(r, g, b):    # the red dashed site line
        return r > 190 and 80 < g < 160 and b < 130 and r - g > 60
    def dark(r, g, b):          # the plate and the rocket's dark parts
        return r < 60 and g < 64 and b < 70
    assert count(board, sand) < 1500, ("the slide fills the frame: no sand world around it", count(board, sand))
    assert count(scene, sand) > 2500, count(scene, sand)        # the things fill more of the frame since 2026-12-03
    assert count(scene, terracotta) > 60, count(scene, terracotta)
    assert count(scene, dark) > 800, "the dark stat plate and the rocket"
    board.save(folder / "board.png")
    scene.save(folder / "scene.png")
    print(f"ok    a real render: a slide fills the frame (not a tabletop); the 3D scene is a sand world with the red "
          f"dashed site, the dark stat plate and no credit line; no page error ({folder})")


def check_backdrop() -> None:
    """Behind a flat slide in a pane the frame is the 3D world as the last scene left it, out of focus
    (user, 2026-12-04: "make sure we aren't just using flat grey but the background of the 3D scene")."""
    if not xv.find_chrome():
        print("skip  the world behind a slide in a pane: no Chrome")
        return
    import json
    from PIL import Image, ImageChops, ImageStat
    p = ts.FakeProject(ts.RAW)
    srcs = s3d.scene_sources(p)
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": s3d.clean_spec(SPEC)}, "s01": {"src": srcs["s01"], "keep": True}}
    p.data["scenes3d_pick"] = {"s02": "scene"}
    comp = p.compile()
    sc = s3d.payload(p, comp)
    assert [x["id"] for x in sc] == ["s02"], sc
    s03 = next(s for s in comp["slides"] if s["id"] == "s03")
    ta, tb = s03["t0"] + 0.8, min(s03["t0"] + 2.0, s03["t1"] - 0.2)
    folder = Path(tempfile.mkdtemp(prefix="mw-back-"))

    def shoot(name: str, spots: dict):
        comp["spots"] = xv.arrangement({**p.data, "slide_spots": spots}, comp)
        page = folder / f"{name}.html"
        page.write_text(xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc), encoding="utf-8")

        async def go():
            exe, hn = xv.find_chrome()
            out = []
            async with xv._Chrome(exe, hn) as ch:
                await ch.open(page, 1.0)
                for t in (ta, tb):
                    png = await ch.frame(t)
                    info = await ch.evaluate(
                        "JSON.stringify({err: window.__err || '', back: (window.__review || {}).backdrop || '', "
                        "deep: (window.__review || {}).backdropDeep, "
                        "scene: (window.__review || {}).scene, dive: (window.__review || {}).dive, "
                        "pills: [].slice.call(document.querySelectorAll('.s3d-pill')).filter(function (e) { return +(e.style.opacity || 0) > 0.01; }).length, "
                        "cap: +((document.getElementById('s3d-cap') || {style: {}}).style.opacity || 0), "
                        "pane: window.__xvSlidePane ? window.__xvSlidePane('s03') : 'none'})")
                    out.append((Image.open(io.BytesIO(png)).convert("RGB"), json.loads(info)))
            return out
        return asyncio.run(go())

    (flat, f0), _ = shoot("flat", {})
    (a, i0), (b, i1) = shoot("pane", {"s03": "left-half"})
    # A slide that fills the frame has the world behind it too, in place of the plain grey face (user, 2026-12-04:
    # "any background that are solid grey should get the faded scene background we used elsewhere"); its words lie
    # straight on the background, so that backdrop is the dark one.
    assert not f0["err"] and f0["back"] == "s02" and f0["deep"] is True and f0["pane"] is None and f0["dive"] > 0.95, f0
    for info in (i0, i1):
        assert not info["err"] and info["back"] == "s02" and info["deep"] is False and info["scene"] == "", info
        assert isinstance(info["pane"], list) and info["pane"][2] < 1000, info
        # A backdrop only: no labels and no caption of the scene it shows.
        assert info["pills"] == 0 and info["cap"] == 0, info
    # Beside the slide (the right half of the frame): the world, light; behind a slide that fills the frame it is
    # the same world, much darker (its words lie on it).
    box = (1010, 40, 1900, 1040)
    side, was = a.crop(box), flat.crop(box)
    differs = ImageStat.Stat(ImageChops.difference(side, was).convert("L")).mean[0]
    spread = ImageStat.Stat(side.convert("L")).stddev[0]
    light, dark = ImageStat.Stat(side.convert("L")).mean[0], ImageStat.Stat(was.convert("L")).mean[0]
    assert differs > 25 and spread > 6, ("the world shows beside the slide", differs, spread)
    assert light > dark + 40 and dark < 110, ("light beside a slide in a pane, dark behind bare words", light, dark)
    assert ImageStat.Stat(was.convert("L")).stddev[0] > 2, "not a plain face: the world is in it"
    # It stands still while the slide plays.
    moved = ImageStat.Stat(ImageChops.difference(side, b.crop(box)).convert("L")).mean[0]
    assert moved < 0.6, moved
    a.save(folder / "pane.png")
    for app in APPS:
        js = (ROOT / app / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
        rt = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "function backdropAt(t)" in js and "function backdropPicture(bg, back)" in js and "BACK_PULL" in js, app
        assert "window.__xvSlidePane = function (id)" in rt and "window.__xvBackdropFor = function (t)" in rt, app
        assert "!on.el.classList.contains('scene-back')" in rt, app
    print(f"ok    behind a flat slide: the world as the last 3D scene left it, out of focus and still, with no "
          f"labels or caption; light beside a slide in a pane, dark behind words that lie on the background ({folder})")


def check_quick_check_and_warm() -> None:
    """The layout check draws no picture and skips a slide that plays as a 3D scene (it held the preview
    for seconds after every reload: user, 2026-12-04, "it gets updated but freezes for a few seconds
    before continuing on"); the 3D scenes are drawn once each, off screen, while the preview is paused."""
    if not xv.find_chrome():
        print("skip  the quick layout check and the warm-up: no Chrome")
        return
    import json
    p = ts.FakeProject(ts.RAW)
    srcs = s3d.scene_sources(p)
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": s3d.clean_spec(SPEC)}, "s01": {"src": srcs["s01"], "keep": True}}
    p.data["scenes3d_pick"] = {"s02": "scene"}
    comp = p.compile()
    sc = s3d.payload(p, comp)
    s03 = next(s for s in comp["slides"] if s["id"] == "s03")
    folder = Path(tempfile.mkdtemp(prefix="mw-check-"))
    page = folder / "mw.html"
    page.write_text(xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc), encoding="utf-8")

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            await ch.frame(s03["t0"] + 1.0)
            return json.loads(await ch.evaluate("""JSON.stringify((function () {
                var paints = 0, seen = [], keep = XVBoard.paint, keepSeek = window.__seek;
                XVBoard.paint = function () { paints++; return keep.apply(this, arguments); };
                var issues = window.__check();
                var during = paints;
                XVBoard.paint = keep;
                var warm = [window.__s3dWarm(0), window.__s3dWarm(0)];
                window.__seek(%f);
                return { during: during, ids: issues.map(function (x) { return x.id; }), warm: warm,
                         t: (window.__review || {}).t, scene: (window.__review || {}).scene, err: window.__err || '',
                         pills: [].slice.call(document.querySelectorAll('.s3d-pill')).filter(function (e) { return +(e.style.opacity || 0) > 0.01; }).length };
            })())""" % (s03["t0"] + 1.0)))
    r = asyncio.run(go())
    assert not r["err"], r
    assert r["during"] == 0, ("the layout check draws no picture", r)
    assert "s02" not in r["ids"], ("a slide that plays as a 3D scene is not visited", r)
    # One scene to warm: drawn once, then nothing left; the live frame is back as it was (no labels of the warmed scene).
    assert r["warm"] == ["more", "done"], r
    assert abs(r["t"] - (s03["t0"] + 1.0)) < 1e-6 and r["scene"] == "" and r["pills"] == 0, r
    for app in APPS:
        rt = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        js = (ROOT / app / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
        for needle in ("if (CHECKING) return;", "if (SCENE3D[s.el.id] || CINEMA[s.el.id]) return;", "function warmLater() {",
                       "if (bookPlaying) return;"):
            assert needle in rt, (app, needle)
        assert "window.__s3dWarm = function (t) {" in js, app
    print("ok    the layout check draws nothing and skips 3D scenes; the paused warm-up draws each scene once, off screen, "
          "and leaves the live frame as it was")


if __name__ == "__main__":
    check_registry()
    check_render()
    check_backdrop()
    check_quick_check_and_warm()
    print("PASS  Model world 3D look")
