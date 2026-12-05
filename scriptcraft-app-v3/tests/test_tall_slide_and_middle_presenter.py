"""📐 Arrange, two more places (user, 2026-12-05).

1. The slide itself TALL in a half ("when selecting Presenter on left half I should be able to make the right
   half tall for the slide or 2D scene"). The slide's two tall spots do not shrink it: the half shows the
   slide's own side at full size, top to bottom. The page finds where the slide's things are and shows that
   part; what is on the other side is cut off. Every other spot still shows the whole slide, shrunk.
2. The presenter large in the middle ("I want the presenter to have middle large option for placement"): the
   box a clip takes in "Middle, large", a window over the slide.

No network and no model. Chrome renders one page for the tall slide when it is installed.

    python3 scriptcraft-app-v3/tests/test_tall_slide_and_middle_presenter.py
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
sys.path.insert(0, str(ROOT / APPS[0]))

import explainer_video as xv     # noqa: E402


def _compiled(host: str = "", host_on: bool = True) -> dict:
    return {"host_on": host_on, "slides": [{"id": "s01", "host": host, "t0": 0.0, "t1": 6.0, "kind": "scene"},
                                           {"id": "s02", "host": "", "t0": 6.0, "t1": 12.0, "kind": "slide"}]}


def check_arrangement() -> None:
    assert xv.SLIDE_TALL == {"left-tall": "left-half", "right-tall": "right-half"}
    assert xv.slide_spot_box("right-tall") == [960, 0, 960, 1080] and xv.slide_spot_box("left-tall") == [0, 0, 960, 1080]
    half = xv.slide_spot_box("right-half")
    assert half == xv.spot_fit("right-half", 1920, 1080) and half[2] < 900 and abs(half[2] / half[3] - 16 / 9) < 0.02, half
    # The presenter in the left half, the slide tall in the right one.
    arr = xv.arrangement({"slide_spots": {"s01": "right-tall"}}, _compiled("left-half"))
    assert arr["slides"]["s01"] == [960, 0, 960, 1080] and arr["cover"] == {"s01": True}, (arr["slides"], arr["cover"])
    assert arr["boxes3d"]["s01"] == [960, 0, 960, 1080], "a 3D scene takes the same half"
    # In the half itself (not tall) the whole slide is shown, shrunk, as before.
    arr = xv.arrangement({"slide_spots": {"s01": "right-half"}}, _compiled("left-half"))
    assert arr["slides"]["s01"] == half and arr["cover"] == {}, arr["slides"]
    # On Auto it is beside her, whole and shrunk, as before.
    arr = xv.arrangement({}, _compiled("left-half"))
    assert isinstance(arr["slides"]["s01"], list) and arr["slides"]["s01"][2] < 960 and arr["cover"] == {}
    print("ok    the slide's tall spot is the whole half and is marked as not shrunk; a half and Auto still shrink the whole slide")


def _box_of(png: bytes, want) -> "tuple | None":
    from PIL import Image
    im = Image.open(io.BytesIO(png)).convert("RGB")
    xs, ys = [], []
    for y in range(0, im.height, 4):
        for x in range(0, im.width, 4):
            if want(*im.getpixel((x, y))):
                xs.append(x)
                ys.append(y)
    return (min(xs), min(ys), max(xs), max(ys)) if xs else None


def check_page() -> None:
    chrome = xv.find_chrome()
    if not chrome:
        print("skip  the tall slide on a real page: no Chrome")
        return
    red = '<div style="position:absolute; left:1000px; top:200px; width:700px; height:300px; background:#ff0000;"></div>'
    blue = '<div style="position:absolute; left:100px; top:600px; width:300px; height:300px; background:#0000ff;"></div>'
    line = '<div style="position:absolute; left:0; top:980px; width:1920px; height:6px; background:#00ff00;"></div>'   # edge to edge: not content

    def sec(sid, t0, t1):
        return (f'<section class="slide kind-slide" id="{sid}" data-kind="slide" data-t0="{t0}" data-t1="{t1}" data-sidx="0" '
                f'data-slabel="" data-hud="off" data-transition="cut" data-tracker="">{red}{blue}{line}</section>')
    slides = [{"id": "s1", "t0": 0, "t1": 4, "kind": "slide"}, {"id": "s2", "t0": 4, "t1": 8, "kind": "slide"},
              {"id": "s3", "t0": 8, "t1": 12, "kind": "slide"}]
    comp = {"html": sec("s1", 0, 4) + sec("s2", 4, 8) + sec("s3", 8, 12), "slides": slides, "duration": 12, "start": 0, "end": 12,
            "sections": [], "host_windows": [], "host_sections": [],
            "spots": {"slides": {"s1": xv.slide_spot_box("right-tall"), "s2": xv.slide_spot_box("right-half")},
                      "cover": {"s1": True}}}
    page = Path(tempfile.mkdtemp(prefix="tall-slide-")) / "page.html"
    page.write_text(xv.page_html(comp, mode="render", visual={"style": "classic"}), encoding="utf-8")

    async def shoot():
        async with xv._Chrome(*chrome) as ch:
            await ch.open(page, 1.0, transparent=False)
            a, b, c = await ch.frame(2.0), await ch.frame(6.0), await ch.frame(10.0)
            cover = await ch.evaluate("JSON.stringify([document.getElementById('s1').style.clipPath, document.getElementById('s3').style.clipPath])")
            return a, b, c, cover
    tall, shrunk, plain, cover = asyncio.run(shoot())
    is_red = lambda r, g, b: r > 200 and g < 60 and b < 60          # noqa: E731
    is_blue = lambda r, g, b: b > 200 and r < 60 and g < 60         # noqa: E731
    # Tall: the red card (the slide's main thing, on its right) is at FULL size, whole, in the right half ...
    box = _box_of(tall, is_red)
    assert box and abs((box[2] - box[0]) - 700) <= 8 and abs((box[3] - box[1]) - 300) <= 8, ("not shrunk", box)
    assert box[0] >= 960 + 60 and box[2] <= 1920 - 60 and abs(box[1] - 200) <= 8, ("whole, inside the half, with room on both sides", box)
    # ... and what is on the slide's other side is cut off: nothing of it lies over the left half.
    assert _box_of(tall, is_blue) is None, "the blue card is on the part of the slide that is not shown"
    left = _box_of(tall, lambda r, g, b: g > 200 and r < 60 and b < 60)
    assert left and left[0] >= 956, ("nothing of the slide is drawn left of its half", left)
    # A half that is not tall: the whole slide, shrunk (both cards show, smaller).
    small = _box_of(shrunk, is_red)
    assert small and 250 < small[2] - small[0] < 400 and _box_of(shrunk, is_blue), small
    # A slide with no spot is as it always was.
    full = _box_of(plain, is_red)
    assert full and abs(full[0] - 1000) <= 8 and abs(full[2] - 1700) <= 8 and _box_of(plain, is_blue), full
    assert "inset(" in cover and cover.endswith(',""]'), cover
    print(f"ok    on the page: tall, the slide's own side fills the half at full size ({box}), the other side is cut off; a half shrinks the whole slide ({small})")


def check_middle_presenter() -> None:
    L = xv.HOST_LAYOUTS["center-large"]
    pane = xv.clip_panes()["center-large"]
    assert [L["x"], L["y"], L["w"], L["h"]] == pane and L["r"] > 0, (L, pane)
    assert xv.HOST_CENTER == "center-large" and "center-large" in xv.HOST_TOP_LAYOUTS, "a window on top of the slide"
    assert xv.split_layout("center-large") == ("center-large", "") and "middle" in xv._WHERE["center-large"]
    # The slide under her keeps its full size, and her box counts as taken (a corner graphic keeps clear of it).
    arr = xv.arrangement({}, _compiled("center-large"))
    assert arr["slides"]["s01"] == "full" and arr["taken"]["s01"] == [pane] and "s01" not in arr["boxes3d"], arr
    # A slide can be given it (no Claude call): the section carries it.
    sec = {"id": "s01", "raw": '<section id="s01" data-at="a" data-kind="slide"><p>x</p></section>', "attrs": {}}
    assert 'data-host="center-large"' in xv._host_tag(sec, "center-large")["raw"]
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("'center-large': 'Middle, large'", "word('host', 'center-large', cur, 'Middle, large')",
                       "['center-large', 'Middle, large']", "const _XV_HOST_CENTER = [192, 108, 1536, 864];",
                       "const _XV_SLIDE_TALL = { 'left-tall': [0, 0, 960, 1080], 'right-tall': [960, 0, 960, 1080] };",
                       "function _xvSlideSpotBox(k)", "A tall spot does not shrink it"):
            assert needle in html, (app, needle)
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        for needle in ("var SLIDE_COVER = SPOTS.cover || {};", "function coverMeasure(s, win)", "s.el.style.clipPath = 'inset(0px '"):
            assert needle in js, (app, needle)
    for name in ("explainer_video.py", "static/explainer/runtime.js", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the presenter has Middle, large (the box a clip takes there), on top of the slide; in 📐 Arrange and on a new slide")


def main() -> None:
    check_arrangement()
    check_page()
    check_middle_presenter()
    print("PASS  the slide tall in a half; the presenter large in the middle")


if __name__ == "__main__":
    main()
