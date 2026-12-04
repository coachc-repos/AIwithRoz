"""🎦 The movie screen (user, 2026-12-04): "give the option to put the article, clip, presenter, or
image on a movie screen just off center with 3D elements around it like people watching. It should
be preset large so you can clearly see what is being shown."

Checks: the screen is one more spot: 16:9, three quarters of the frame's width, a little right of
the middle, with room below it for the people; a clip, the presenter, a picture or an article can
go on it (the slide itself cannot); a slide with a part on it is a cinema: its own content is not
drawn and no 3D scene plays beside it; the page gets the cinema's times; a real render in a 3D look
and in a flat look: curtains beside the screen, rows of people below it, nothing drawn over the
screen. No network and no Claude.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_movie_screen.py
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="screen-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_scenes3d as ts  # noqa: E402
import test_model_world as tmw  # noqa: E402

xv, s3d = ts.xv, ts.s3d


def check_spot() -> None:
    x, y, w, h = xv.SPOT_BOXES["screen"]
    assert xv.SPOT_LABELS["screen"] == "Movie screen" and "screen" in xv.SPOTS
    assert abs(w / h - 16 / 9) < 0.01 and w >= 0.72 * xv.STAGE_W, ("large: three quarters of the frame's width", w, h)
    centre = x + w / 2
    assert 20 <= centre - xv.STAGE_W / 2 <= 140, ("just off centre, to the right", centre)
    assert xv.STAGE_H - (y + h) >= 180 and y >= 40, "room below the screen for the people, and above it for the valance"
    assert xv.clip_pane("screen", 1920, 1080) == [x, y, w, h], "a 16:9 clip takes the whole screen"
    px, py, pw, ph = xv.clip_pane("screen", 1080, 1920)
    assert ph == h and x <= px and px + pw <= x + w, "a tall clip shows whole, in the middle of the screen"
    assert not xv.clip_fills("screen") and xv.clip_pane_radius("screen") == xv.SCREEN_RADIUS
    assert xv.HOST_LAYOUTS["screen"] == {"x": x, "y": y, "w": w, "h": h, "r": 0}, "the presenter fills the screen"
    assert "screen" in xv.YT_PLACES
    print("ok    the movie screen is a spot: 16:9, three quarters of the frame wide, a little right of the middle, "
          "room for the people below; a clip or the presenter fills it, a tall picture shows whole")


def check_arrangement() -> None:
    comp = {"host_on": True, "slides": [{"id": "a", "host": "screen"}, {"id": "b"}, {"id": "c"}, {"id": "d"}, {"id": "e", "host": "right-half"}]}
    data = {"pictures": {"c": {"spot": "screen", "w": 1600, "h": 900, "file": "x.png"}},
            "articles": [{"id": "ar1", "slide": "d", "spot": "screen", "width": 1200, "height": 1500}]}
    clip = [{"id": "yc_1", "slide": "b", "place": "screen", "status": "ready", "width": 1920, "height": 1080}]
    out = xv.arrangement(data, comp, extra_clips=clip)
    assert {k: v["parts"] for k, v in out["cinema"].items()} == {"a": ["host"], "b": ["clip"], "c": ["picture"], "d": ["article"]}, out["cinema"]
    for sid in "abcd":
        assert out["cinema"][sid]["box"] == xv.SPOT_BOXES["screen"]
        assert out["slides"][sid] == "full" and sid not in out["boxes3d"], "the slide's own content is not drawn; no 3D scene beside the screen"
        assert out["hud"][sid] == ["left", "right"], "no section label over the theatre"
    assert "e" not in out["cinema"] and out["boxes3d"]["e"] == [0, 0, 960, 1080], "other spots are as before"
    try:
        xv.set_slide_spot(ts.FakeProject(ts.RAW), "s02", "screen")
    except Exception as e:  # noqa: BLE001 - a plain message
        assert "spots for the slide" in str(e)
    else:
        raise AssertionError("the slide itself does not go on the movie screen")
    print("ok    a clip, the presenter, a picture or an article on the screen makes the slide a cinema (its own "
          "content hidden, no 3D scene beside it); the slide itself cannot go on the screen")


def _project():
    """s02 is a built 3D scene; its presenter is put on the movie screen."""
    raw = ts.RAW.replace('id="s02" data-at="the research bot gets" data-kind="scene"',
                         'id="s02" data-at="the research bot gets" data-kind="scene" data-host="screen"')
    p = ts.FakeProject(raw)
    p.compile = lambda n=None: xv.compile_composition(raw, p.timeline(), duration=p.duration,
                                                      plan={"slides": [], "sections": []}, logos={}, values={},
                                                      logo_choices={}, host_on=True)
    p.data["scenes3d_pick"] = {"s02": "scene"}
    srcs = s3d.scene_sources(p)
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": s3d.clean_spec(tmw.SPEC)}}
    comp = p.compile()
    comp["spots"] = xv.arrangement(p.data, comp)
    return p, comp


def check_page_and_render() -> None:
    p, comp = _project()
    s02 = next(m for m in comp["slides"] if m["id"] == "s02")
    assert s02.get("host") == "screen" and comp["spots"]["cinema"]["s02"]["parts"] == ["host"]
    sc = s3d.payload(p, comp)
    pages = {}
    for look in ("model-world", ""):
        html = xv.page_html(comp, mode="render", film_look=look or None, words=p.words, scenes3d=sc if look else None)
        cfg = json.loads(html.split("<script>window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0])
        assert cfg["cinema"] == [{"id": "s02", "t0": round(float(s02["t0"]), 3), "t1": round(float(s02["t1"]), 3),
                                  "box": xv.SPOT_BOXES["screen"]}], cfg.get("cinema")
        if look:
            assert not [x for x in (cfg.get("film") or {}).get("scenes") or [] if x["id"] == "s02"], "no 3D scene plays under the cinema"
        folder = Path(tempfile.mkdtemp(prefix="screen-"))
        (folder / "page.html").write_text(html, encoding="utf-8")
        pages[look or "flat"] = folder / "page.html"
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    rt = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ("function cinemaAt(t)", "function buildCinema(box)", "if (cin) { paintCinema(ctx, t, cin); window.__err = ''; return; }"):
        assert needle in js, needle
    for needle in ("function paintCinemaFlat(c, t)", "if (cin) { paintCinemaFlat(cin, t); return; }",
                   "slides.forEach(function (s) { if (CINEMA[s.el.id]) s.el.style.visibility = 'hidden'; });"):
        assert needle in rt, needle
    for needle in ("'right-half', 'right-tall', 'upper-right', 'middle-right', 'lower-right', 'screen'];",
                   "screen: 'Movie screen (large, with people watching)'", "_XV_SPOT_ORDER.filter(k => part !== 'slide' || k !== 'screen')"):
        assert needle in ui, needle
    for name in ("explainer_video.py", "static/explainer/scene3d.js", "static/explainer/runtime.js", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    if not xv.find_chrome():
        print("skip  movie screen render: no Chrome")
        return
    from PIL import Image, ImageStat
    t = float(s02["t0"]) + min(2.0, (float(s02["t1"]) - float(s02["t0"])) / 2)

    async def shoot(page):
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            png = await ch.frame(t)
            info = json.loads(await ch.evaluate(
                "JSON.stringify({err: window.__err || '', mode: (window.__review || {}).mode || '', heads: (window.__review || {}).heads || 0,"
                " slide: getComputedStyle(document.getElementById('s02')).visibility})"))
            return Image.open(io.BytesIO(png)).convert("RGB"), info
    x, y, w, h = xv.SPOT_BOXES["screen"]
    for name, page in pages.items():
        img, info = asyncio.run(shoot(page))
        assert not info["err"] and info["slide"] == "hidden", (name, info)
        if name != "flat":
            assert info["mode"] == "cinema" and info["heads"] >= 20, (name, info)
        # Nothing is drawn over the screen: its inside is one dark surface (the presenter's footage goes there).
        inside = img.crop((x + 12, y + 12, x + w - 12, y + h - 12))
        st = ImageStat.Stat(inside)
        # (in a 3D look her spot is cut out of the page, so the stage's dark colour shows there until her footage is laid in)
        assert max(st.mean) < 48 and max(st.stddev) < 8, (name, "the screen is clear: no head, curtain or label over it", st.mean, st.stddev)
        # Red curtains beside it.
        for side in (img.crop((20, 200, x - 60, 800)), img.crop((x + w + 50, 200, 1900, 800))):
            r, g, b = ImageStat.Stat(side).mean
            assert r > 40 and r > 1.8 * g and r > 1.5 * b, (name, "a red curtain beside the screen", (r, g, b))
        # People below it: the band under the screen is busy (heads, shoulders, seats), not one colour.
        band = img.crop((0, y + h + 30, 1920, 1080))
        assert max(ImageStat.Stat(band).stddev) > 18 and len(set(band.resize((96, 12)).quantize(32).getdata())) >= 8, (name, "rows of people below the screen")
    print("ok    the page gets the cinema's times and no 3D scene under it; real renders in a 3D look and a flat look: "
          "red curtains beside the screen, rows of people below it, nothing over the screen; the slide's own content is hidden")


if __name__ == "__main__":
    check_spot()
    check_arrangement()
    check_page_and_render()
    print("PASS  the movie screen")
