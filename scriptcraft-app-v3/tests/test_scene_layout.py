"""Scenes laid out around their parts (user, 2026-12-03): "I should be able to position the
presenter, the clip, any image around any where on the slide frame whether it is set to slide or
3D ... I should be able to put the presenter in the corner over the top of a 3D scene with an
image on the left corner. If I put the presenter on the right half then the 3D scene should just
render on the left." And the hook cards "can't pivot to 3D".

Checks: a 3D scene's box (the content spot picked, else the half the other parts leave; small
and tall spots float on top); any kind of scene can be picked as 3D (Claude still builds only
plain slides and illustrated scenes on its own); a 3D scene stays 3D with a presenter or a clip on
its slide (only a full-frame video keeps it flat) and the camera does not dive into the slide
there; a real render: the scene in the left half, the stage colour on the right where her footage
goes. No network and no Claude.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_scene_layout.py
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
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="layout-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_scenes3d as ts  # noqa: E402
import test_model_world as tmw  # noqa: E402

xv, s3d = ts.xv, ts.s3d


def check_boxes() -> None:
    comp = {"host_on": True, "slides": [{"id": "a", "host": "right-half"}, {"id": "b", "host": "upper-right"},
                                        {"id": "c", "host": "left"}, {"id": "d"}, {"id": "e", "host": "right-half"},
                                        {"id": "f"}]}
    data = {"slide_spots": {"e": "full", "f": "right-tall"}}
    out = xv.arrangement(data, comp)["boxes3d"]
    assert out["a"] == [0, 0, 960, 1080], "presenter on the right half: the scene on the left"
    assert "b" not in out, "a corner presenter floats over a full-frame scene"
    assert out["c"] == [960, 0, 960, 1080], "the older left layout counts as the left half"
    assert "d" not in out and "e" not in out, "nothing beside it, or the content set to full: the whole frame"
    # (a tall spot in a half: the scene has that whole half since 2026-12-05, when the slide could be made tall
    # beside a presenter on the other half; a narrower box cut the scene's sides)
    assert out["f"] == xv.spot_box("right-half"), "the content spot the user picked"
    assert xv.spans_minus([[0, 10], [20, 30]], [[4, 6], [25, 40]]) == [[0, 4], [6, 10], [20, 25]]
    print("ok    a 3D scene's box: the half the presenter, a clip, a picture or an article leaves, or the "
          "content spot picked; small and tall spots float on top")


def check_kinds() -> None:
    raw = ('<section id="h1" data-at="markets moved by" data-kind="hook-card"><h1>A</h1></section>'
           '<section id="c1" data-at="the research bot" data-kind="chapter"><h1>B</h1></section>'
           '<section id="p1" data-at="then the index" data-kind="slide" data-host="right-half"><h1>C</h1></section>'
           '<section id="s1" data-at="fund paid" data-kind="slide"><h1>D</h1></section>')
    p = ts.FakeProject(raw)
    rows = {s["id"]: (kind, auto) for s, kind, auto in s3d._section_rows(p)}
    assert rows == {"h1": ("slide", False), "c1": ("slide", False), "p1": ("slide", False), "s1": ("slide", True)}, rows
    assert set(s3d.choosable(p)) == {"h1", "c1", "p1", "s1"} and set(s3d.scene_kinds(p)) == {"s1"}
    p.data["scenes3d_pick"] = {"h1": "scene", "p1": "scene"}
    assert set(s3d.scene_kinds(p)) == {"h1", "p1", "s1"}, "picked 3D: a hook card and a presenter slide build too"
    print("ok    any scene can be picked as 3D (a hook card, a chapter card, one with the presenter); Claude "
          "still builds only plain slides and illustrated scenes on its own")


def _project():
    raw = ts.RAW.replace('id="s02" data-at="the research bot gets" data-kind="scene"',
                         'id="s02" data-at="the research bot gets" data-kind="scene" data-host="right-half"')
    p = ts.FakeProject(raw)
    p.compile = lambda n=None: xv.compile_composition(raw, p.timeline(), duration=p.duration,
                                                      plan={"slides": [], "sections": []}, logos={}, values={},
                                                      logo_choices={}, host_on=True)
    srcs = s3d.scene_sources(p)
    p.data["scenes3d_pick"] = {"s02": "scene"}
    srcs = s3d.scene_sources(p)
    p.data["scenes3d"] = {"s02": {"src": srcs["s02"], "spec": s3d.clean_spec(tmw.SPEC)}}
    comp = p.compile()
    comp["spots"] = xv.arrangement(p.data, comp)
    return p, comp


def check_page() -> None:
    p, comp = _project()
    s02 = next(m for m in comp["slides"] if m["id"] == "s02")
    assert s02.get("host") == "right-half" and comp["host_windows"], (s02, comp.get("host_windows"))
    sc = s3d.payload(p, comp)
    html = xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc)
    cfg = json.loads(html.split("<script>window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0])
    film = (cfg or {}).get("film") or {}
    assert [x["id"] for x in film.get("scenes") or []] == ["s02"], "the scene stays 3D with her on its slide"
    assert film["scenes"][0]["box"] == [0, 0, 960, 1080], film["scenes"][0].get("box")
    t0, t1 = film["scenes"][0]["t0"], film["scenes"][0]["t1"]
    assert not any(a < t1 - 0.01 and b > t0 + 0.01 for a, b in film.get("flat") or []), \
        ("no dive into the slide while the scene plays", film.get("flat"))
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("function viewAt(cur)", "if (cur) dive *= 1 - smooth01(cur.w);", "pack.renderer.setScissorTest(true);",
                   "var x = VIEW[0] + (p.x + 1) / 2 * VIEW[2]"):
        assert needle in js, needle
    for name in ("explainer_video.py", "explainer_scenes3d.py", "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    a 3D scene stays 3D with the presenter on its slide, in its box, and the camera does not dive "
          "into the slide there")
    return html, film


def check_render(html: str, film: dict) -> None:
    if not xv.find_chrome():
        print("skip  layout render: no Chrome")
        return
    from PIL import Image
    folder = Path(tempfile.mkdtemp(prefix="layout-"))
    page = folder / "layout.html"
    page.write_text(html, encoding="utf-8")
    sc = film["scenes"][0]
    t = sc["t0"] + min(2.4, (sc["t1"] - sc["t0"]) * 0.6)

    async def shoot():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            png = await ch.frame(t)
            info = await ch.evaluate("JSON.stringify({err: window.__err || '', r: window.__review || {}})")
            return png, json.loads(info)
    png, info = asyncio.run(shoot())
    img = Image.open(io.BytesIO(png)).convert("RGB")
    img.save(folder / "layout.png")
    assert not info["err"] and info["r"].get("scene") == "s02" and info["r"].get("dive", 1) < 0.05, info

    def detail(box):
        small = img.crop(box).resize((96, 108)).convert("L")
        px = list(small.getdata())
        mean = sum(px) / len(px)
        return sum((v - mean) ** 2 for v in px) / len(px)
    left, right = detail((40, 80, 920, 1000)), detail((1000, 80, 1880, 1000))
    assert left > 120 and right < left / 4, ("the scene on the left, her half on the right", left, right)
    print(f"ok    a real render: the 3D scene in the left half, her half on the right left to her footage "
          f"(detail {left:.0f} vs {right:.0f}); no page error ({folder})")


def check_ui() -> None:
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ('onclick="xvTab(\'slides\')" title="Every scene of the video', '>Scenes <span id="xvSlidesCount">',
                   "🎬 Scene type", "async function xvSceneType(sel)", "[['flat-slide', 'Slide'], ['flat-scene', '2D scene']]",
                   "Claude redraws ' + id + ' as '",
                   # ▶ Go (user, 2026-12-03: "toggle scenes to 3D in several scenes before it renders -- it should
                   # wait to render when I say go"): a pick only marks the scene; one press builds them together.
                   "if (v === 'scene') return xv3dPick(id, 'scene');", 'id="xv3dGo"', "function _xv3dWaiting()",
                   "function _xv3dGoSync()", "async function xv3dGo()", "▶ Go: build ",
                   "{ title: _xv.title, slides: wait }", "            _xv3dGoSync();",
                   "feedback: fb, scope: 'slides', slides: [id]", "if (in3d) fd.append('spot', 'upper-left');",
                   "use each scene’s 🎬 Scene type menu in the Scenes list: Slide, 2D scene or 3D scene.",
                   # Times in Central, and the picker shows when a video was last edited (2026-12-03).
                   "const _XV_TZ = 'America/Chicago';", "_xvEsc(_xvProjectWhen(p) + ' · '",
                   "return _xvWhen(edited) + ' CT (made ' + madeAt + ')';"):
        assert needle in ui, needle
    assert (ROOT / APPS[0] / "templates/index.html").read_bytes() == (ROOT / APPS[1] / "templates/index.html").read_bytes()
    assert "is not built in 3D yet." not in ui, "setting a scene to 3D does not ask or build: Go does"
    print("ok    the Scenes tab: each scene's type (Slide, 2D scene, 3D scene); scenes set to 3D wait for ▶ Go; a "
          "picture on a 3D scene goes in a corner over it")


if __name__ == "__main__":
    check_ui()
    check_boxes()
    check_kinds()
    html, film = check_page()
    check_render(html, film)
    print("PASS  scenes laid out around their parts")
