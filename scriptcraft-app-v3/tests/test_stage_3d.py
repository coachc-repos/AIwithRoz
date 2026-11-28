"""The 3D looks draw a real video's own slides.

Before 2026-11-23 the four 3D looks (tilt-shift, island, tabletop, pop-up) drew
only the bundled demo lesson, so a real video could not use them. Now the
slides sit on a surface in the look's world (a screen in a miniature town, a
panel over a night island, a sheet on a desk, a card in a pop-up book). A CSS
matrix3d lays the slide on the surface's four projected corners. Where the
presenter, a clip or an intro/end video is on screen, the camera moves in until
the slide fills the frame, because those are laid on in frame coordinates.

No Claude and no network; Chrome is used when it is installed.

    python scriptcraft-app-v3/tests/test_stage_3d.py
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")


def load(name: str, app: str):
    sys.path.insert(0, str(ROOT / app))
    spec = importlib.util.spec_from_file_location(name, ROOT / app / "explainer_video.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


RAW = ('<section id="s01" data-at="Markets moved by more" data-kind="slide">'
       '<style>.box{position:absolute; left:160px; top:520px; width:900px; padding:30px; background:#121824; '
       'border:2px solid #2a3446; color:#F2F4F8;}</style>'
       '<h1 class="h1" id="head" style="position:absolute; left:160px; top:200px; width:1500px;">Markets <span class="gold">moved</span> today</h1>'
       '<div class="box">A card with gold words</div></section>'
       '<section id="s02" data-at="the index fund paid" data-kind="slide" data-host="pip">'
       '<h1 class="h1" id="head2" style="position:absolute; left:160px; top:200px; width:1000px;">The fund paid</h1></section>')


def compiled_of(xv):
    first = "Markets moved by more than anyone expected today across every sector we track".split()
    then = "Then the index fund paid for the drop and nobody saw it coming".split()
    words, t = [], 0.0
    for sentence in [first] * 4 + [then] * 4:
        for word in sentence:
            words.append({"text": word, "start": round(t, 3), "end": round(t + 0.28, 3)})
            t += 0.32
    duration = t + 2
    comp = xv.compile_composition(RAW, xv.Timeline(words, duration), duration=duration,
                                  plan={"slides": [], "sections": []}, logos={}, values={},
                                  logo_choices={}, host_on=True)
    return comp, words


def check_payload(xv) -> None:
    st = sys.modules["explainer_styles"]
    comp, words = compiled_of(xv)
    for look in st.THREE_LOOKS:
        film = st.film_payload(comp, words, look)
        assert film["mode"] == "stage" and film["look"] == look, film
        assert [b["id"] for b in film["beats"]] == [s["id"] for s in comp["slides"]]
        assert film["face"] == st.STAGE_FACE[look]
    assert st.film_payload(comp, words, "tilt")["paper"] == "" and st.film_payload(comp, words, "tabletop")["paper"] == "whiteboard"
    assert st.film_payload(comp, words, "popup")["ink"] == st.SKIN_COLORS["sketchnote"]["gold"]
    demo = st.demo_lesson()                                      # the bundled demo still draws its own scene
    assert st.film_payload(demo["compiled"], demo["words"], "island")["mode"] == "3d"
    assert "stage" not in st.film_payload(comp, words, "waves").get("mode", "")
    assert st.kept_fx({"fx": "glitch"}, "tilt") == "" and st.kept_fx({"fx": "glitch", "fx_origin": "manual"}, "tilt") == "glitch"


def check_flat(xv) -> None:
    st = sys.modules["explainer_styles"]
    comp = {"slides": [
        {"id": "a", "kind": "slide", "t0": 0, "t1": 10},
        {"id": "b", "kind": "slide", "t0": 10, "t1": 20},            # a clip
        {"id": "c", "kind": "slide", "t0": 20, "t1": 30},
        {"id": "d", "kind": "slide", "t0": 30, "t1": 40, "host": "pip"},
        {"id": "e", "kind": "slide", "t0": 40, "t1": 41},
        {"id": "f", "kind": "slide", "t0": 41, "t1": 50, "host": "left"},   # under 3 s after d: merged
        {"id": "x", "kind": "intro", "t0": 60, "t1": 66},
    ]}
    flat = st.stage_flat(comp, [{"slide": "b"}], [{"t0": 70, "t1": 75}])
    assert flat == [[10.0, 20.0], [30.0, 50.0], [60.0, 66.0], [70.0, 75.0]], flat
    assert st.stage_flat({"slides": []}) == []


def check_page(xv) -> dict:
    comp, words = compiled_of(xv)
    pages = {}
    for look in ("tilt", "tabletop", "popup"):
        html = xv.page_html(comp, mode="render", film_look=look, words=words, host={"focus": 0.45})
        body = html.split("<body", 1)[1][:200]
        assert f"film-stage look-{look}" in body and "film-board" in body and "film-skin" not in body, body
        assert '<div id="surface"><div id="slides">' in html
        cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
        assert cfg["film"]["mode"] == "stage" and cfg["film"]["beats"]
        slides = html.split('<div id="slides">', 1)[1].split('<div id="hud">', 1)[0]
        if look == "tilt":
            assert "#121824" in slides                              # the screen keeps the deck's colours
        else:
            assert "#121824" not in slides and "#2a3446" not in slides   # paper: recoloured like a board
        assert "body.film-stage #surface" in html
        pages[look] = html
    # The presenter slide (s02) is a flat stretch only when the page has a presenter.
    s02 = next(s for s in comp["slides"] if s["id"] == "s02")
    plain = xv.page_html(comp, mode="render", film_look="tilt", words=words)
    flat = json.loads(plain.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))["film"]["flat"]
    assert flat == [[round(s02["t0"], 3), round(s02["t1"], 3)]], (flat, s02)
    return {"comp": comp, "words": words, "pages": pages, "s02": s02}


def check_engine() -> None:
    for app in APPS:
        rt = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "var slidesTop = slidesEl.parentNode === stage ? slidesEl : slidesEl.parentNode;" in rt
        assert "stage.insertBefore(im, slidesTop);" in rt and "stage.insertBefore(paneSlide, slidesTop);" in rt
        assert "if (BOARD && XVBoard.unplace) XVBoard.unplace();" in rt
        assert "if (BOARD && XVBoard.place) XVBoard.place(t);" in rt
        assert "XVBoard.hold = true;" in rt and "XVBoard.hold = false;" in rt
        sc = (ROOT / app / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
        assert "var STAGE = film.mode === 'stage';" in sc and "function surfaceMatrix(" in sc
        assert "if (!pack) (STAGE ? buildStage : build)();" in sc
        for name in ("explainer_styles.py", "explainer_video.py", "static/explainer/scene3d.js",
                     "static/explainer/runtime.js", "static/explainer/design.css", "templates/index.html"):
            assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name


def check_render(xv, made: dict) -> None:
    if not xv.find_chrome():
        print("skip  3D render: Chrome is not installed")
        return
    from PIL import Image
    folder = Path(tempfile.mkdtemp(prefix="xv-stage-"))
    s01 = made["comp"]["slides"][0]
    s02 = made["s02"]
    probe = """JSON.stringify((() => {
        const s = document.getElementById('surface'), h = document.getElementById('head').getBoundingClientRect();
        const h2 = document.getElementById('head2').getBoundingClientRect();
        return {tf: s.style.transform, vis: s.style.visibility, r: window.__review || null, err: window.__err || '',
                head: [h.left, h.top, h.right, h.bottom], head2: [h2.left, h2.top],
                ink: !!s.querySelector('#emphasis-ink')};
    })())"""

    async def shoot(path, times):
        exe, headless_new = xv.find_chrome()
        out = []
        async with xv._Chrome(exe, headless_new) as ch:
            await ch.open(path, 1.0)
            for t in times:
                png = await ch.frame(t)
                info = await ch.evaluate(probe)
                out.append((Image.open(io.BytesIO(png)).convert("RGB"), json.loads(info)))
        return out
    t_on = min(s01["t1"] - 0.5, s01["t0"] + 4.0)
    t_flat = (s02["t0"] + s02["t1"]) / 2
    for look, face in (("tilt", (9, 12, 18)), ("tabletop", None)):
        page = folder / f"{look}.html"
        page.write_text(made["pages"][look], encoding="utf-8")
        (im, info), (im2, info2) = asyncio.run(shoot(page, [t_on, t_flat]))
        im.save(folder / f"{look}.png")
        im2.save(folder / f"{look}_flat.png")
        assert not info["err"], info["err"]
        assert info["ink"], "the spoken underlines ride on the surface"
        # On the surface: a perspective transform, a quad well inside the frame.
        assert info["tf"].startswith("matrix3d(") and info["vis"] == "", info
        quad = info["r"]["quad"]
        xs, ys = [q[0] for q in quad], [q[1] for q in quad]
        assert min(xs) > 0 and max(xs) < 1920 and min(ys) > 0 and max(ys) < 1080, quad
        w = max(xs) - min(xs)
        assert 0.45 * 1920 < w < 0.85 * 1920, w
        # The slide's heading is drawn on the surface (inside the quad), not in frame coordinates.
        hx0, hy0, hx1, hy1 = info["head"]
        assert min(xs) - 2 <= hx0 and hx1 <= max(xs) + 2 and min(ys) - 2 <= hy0 and hy1 <= max(ys) + 2, (info["head"], quad)
        assert hx0 > 160 + 20 or hy0 > 200 + 20, "the heading moved with the surface"
        # The world shows around the surface; the surface colour shows in its middle.
        corner = im.getpixel((8, 8))
        cx, cy = int(sum(xs) / 4), int(max(ys) - 0.1 * (max(ys) - min(ys)))
        mid = im.getpixel((cx, cy))
        if face:
            assert all(abs(a - b) < 14 for a, b in zip(mid, face)), (mid, face)
            assert corner != mid and sum(corner) > 150, corner          # tilt: blue sky or green ground
        else:
            assert sum(mid) > 600, mid                                   # tabletop: the paper is light
            assert sum(corner) < 600, corner                             # the desk is darker
        # The presenter's slide: the camera moved in, the slide fills the frame exactly.
        assert info2["r"]["dive"] == 1 and info2["tf"] == "", info2
        assert abs(info2["head2"][0] - 160) < 1 and abs(info2["head2"][1] - 200) < 1, info2["head2"]
    print(f"ok    3D looks lay the slides on their surface ({folder})")


def main() -> None:
    local = load("stage_v3", APPS[0])
    container = load("stage_v3c", APPS[1])
    check_payload(local)
    check_flat(local)
    made = check_page(local)
    check_page(container)
    check_engine()
    check_render(local, made)
    print("PASS  3D looks draw the video's own slides on a surface in their world; presenter and clips go full frame")


if __name__ == "__main__":
    main()
