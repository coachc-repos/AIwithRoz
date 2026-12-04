"""An article page on a slide that plays as a 3D scene (user, 2026-12-04, over a Model world desk
scene: "now the article is not on the desk, there is no highlighting and just floats there").

The flat article sheet lies on the slide board with the slides. Over a 3D scene the board is away
in the world, so the sheet hung off to one side, tilted and cut off, and was gone before its lines
were highlighted. Now:

- Model world, no spot picked: the page is a THING in the scene (kit kind "article"). It stands on
  the place like a printed sheet, stays through the place's next beats, its chosen lines get a
  highlighter band on the paper at their times, and the camera goes to it and stays, close on the
  lines, until it has been read.
- In a spot (📐 Arrange), or in another 3D look: the sheet lies flat in the frame, in its spot, in
  front of the 3D picture (not on the board).

No network. The render check needs Chrome.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_article_3d.py
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import math
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="art3d-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_story_scenes as st  # noqa: E402

xv, s3d = st.xv, st.s3d
import explainer_articles as xa  # noqa: E402
LINE_Y = (0.55, 0.575)          # two lines near each other, in the middle of the page


def page_uri() -> str:
    """A white page with grey lines of 'text' (no yellow anywhere on it)."""
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (1100, 1500), (255, 255, 255))
    d = ImageDraw.Draw(im)
    d.rectangle((120, 70, 760, 110), fill=(20, 24, 36))
    for i in range(48):
        y = 190 + i * 26
        d.rectangle((187, y, 187 + 640 + (i * 37) % 90, y + 7), fill=(70, 74, 86))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode("ascii")


def article(t0: float, own1: float, t1: float, cues: tuple, **more) -> dict:
    """What explainer_articles.article_runtime hands the page."""
    lines = [{"id": f"l{i}", "text": f"line {i}", "x": 0.17, "y": y, "w": 0.64, "h": 0.014, "t": round(t, 3)}
             for i, (y, t) in enumerate(zip(LINE_Y, cues))]
    return {"id": "ar1", "slide": "s02", "src": more.pop("src", "data:image/png;base64,AAAA"), "w": 1100, "h": 1500,
            "t0": t0, "t1": t1, "read1": more.pop("read1", t1), "own1": own1, "stroke": 1.15, "lines": lines,
            "accent": "#f5b83d", "spot": "", "box": None, **more}


def check_stand() -> None:
    thing = {"key": "report", "kind": "sheet", "x": 1.0, "z": 0.2, "t": 10.1}
    scenes = [{"id": "s02", "t0": 10.0, "t1": 13.0, "place": "desk", "objects": [dict(thing), {"key": "cal", "kind": "calendar", "x": 2.4, "z": 0, "t": 10.1}]},
              {"id": "s03", "t0": 13.0, "t1": 16.0, "place": "desk", "objects": [{**thing, "carry": 0, "t": 13.0}]},
              {"id": "s04", "t0": 16.0, "t1": 20.0, "place": "lab", "objects": []}]
    art = article(10.0, 13.0, 19.0, (10.9, 17.5), read1=18.5)
    before = json.dumps([scenes, art], sort_keys=True)
    out, arts = s3d.stand_articles(scenes, [art])
    assert json.dumps([scenes, art], sort_keys=True) == before, "what it was given is not changed"
    a, b, c = out
    page = a["objects"][-1]
    assert page["kind"] == s3d.ARTICLE_KIND == "article" and page["art"] == "ar1" and page["t"] == 10.0, page
    assert page["x"] > max(o["x"] for o in a["objects"][:-1]), "after the scene's own things in the line"
    assert len(a["objects"]) == 3 and [o["kind"] for o in a["objects"][:2]] == ["sheet", "calendar"], "the scene's own things stay"
    kept = b["objects"][-1]
    assert kept["kind"] == "article" and kept["carry"] == 2 and kept["t"] == 13.0, ("it stays through the place's next beat", kept)
    assert b["objects"][0]["carry"] == 0, "the other carries are untouched"
    assert not any(o.get("kind") == "article" for o in c["objects"]), "not into the next place"
    (r,) = arts
    assert r["in3d"] is True and not r.get("free"), r
    assert r["t1"] == 16.0 and r["read1"] == 16.0, ("read while its place is on screen", r["t1"], r["read1"])
    # A late line is drawn, and a pause after it, before the place is left (user, 2026-12-04: "the highlighting of the
    # second line barely finishes and the next scene is moving. We need to pause 1 or 2 seconds after the highlighting
    # is finished"): the last highlight is done 1.5 s before the page leaves.
    assert xa.HOLD_AFTER == 1.5 and [ln["t"] for ln in r["lines"]] == [10.9, round(16.0 - 1.15 - 1.5, 3)], r["lines"]
    # The same rule alone. A page with time enough keeps each highlight on its words; one that leaves sooner has them
    # sooner, in order; a very short one keeps them one after another and gives up part of the pause, a third at least.
    assert xa.fit_cues([18.9, 20.75, 22.6], 18.9, 30.0) == [18.9, 20.75, 22.6]
    assert xa.fit_cues([18.9, 20.75, 22.51], 18.9, 23.86) == [18.9, 20.055, 21.21], "done at 22.36: 1.5 s before 23.86"
    brief = xa.fit_cues([10.9, 14.0], 10.9, 13.2)
    assert brief == [10.9, 11.4] and 13.2 - (brief[-1] + 1.15) >= xa.HOLD_AFTER / 3
    assert xa.fit_cues([5.0], 0.9, 4.0) == [1.35] and xa.fit_cues([], 0.9, 4.0) == []
    # In a spot: flat in the frame, in its spot, in front of the 3D picture. No thing in the scene.
    spot = {**art, "spot": "right-half", "box": [1000, 60, 860, 960]}
    out2, (f,) = s3d.stand_articles(scenes, [spot])
    assert f["free"] is True and not f.get("in3d") and f["t1"] == 19.0
    assert not any(o.get("kind") == "article" for sc in out2 for o in sc["objects"])
    # Another 3D look: no line of things to stand in; flat in the frame.
    out3, (g,) = s3d.stand_articles(scenes, [art], False)
    assert g["free"] is True and not g.get("in3d") and not any(o.get("kind") == "article" for sc in out3 for o in sc["objects"])
    # On a slide that is not a 3D scene: untouched (it lies on the slide, as before).
    flat = {**art, "slide": "s09"}
    _, (h,) = s3d.stand_articles(scenes, [flat])
    assert h is flat
    print("ok    an article on a 3D scene's slide: a thing in the scene that stays through its place (Model world), "
          "or flat in its spot in front of the scene; one on a flat slide is untouched")


def _cfg(html: str) -> dict:
    return json.loads(html.split("<script>window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0])


def check_page() -> tuple:
    p = st._project()
    comp = p.compile()
    sc = s3d.payload(p, comp)
    t0, t1 = sc[0]["t0"], sc[0]["t1"]
    assert t1 - t0 > 10, "the test scene is long enough to read an article in"
    art = article(t0, t1, t1, (t0 + 3.2, t0 + 5.0), read1=round(t0 + 8.5, 3), src=page_uri())
    html = xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc, articles=[art])
    cfg = _cfg(html)
    objs = cfg["film"]["scenes"][0]["objects"]
    assert objs[-1]["kind"] == "article" and objs[-1]["art"] == "ar1", objs
    assert cfg["articles"][0]["in3d"] is True and cfg["articles"][0]["read1"] == round(t0 + 8.5, 3)
    assert not any(o.get("kind") == "article" for o in cfg["film"]["scenes"][1]["objects"]), "the next scene is another place"
    assert not any(o.get("kind") == "article" for s in sc for o in s["objects"]), "the scenes it was given are not changed"
    # In a spot, and in the tabletop look: free.
    spot = {**art, "spot": "right-half", "box": [1000, 60, 860, 960]}
    c2 = _cfg(xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=sc, articles=[spot]))
    assert c2["articles"][0].get("free") is True and not c2["articles"][0].get("in3d")
    c3 = _cfg(xv.page_html(comp, mode="render", film_look="tabletop", words=p.words, scenes3d=sc, articles=[art]))
    assert c3["articles"][0].get("free") is True and not any(o.get("kind") == "article" for s in c3["film"]["scenes"] for o in s["objects"])
    # No 3D look: nothing changes.
    c4 = _cfg(xv.page_html(comp, mode="render", film_look="waves", words=p.words, articles=[art]))
    assert not c4["articles"][0].get("free") and not c4["articles"][0].get("in3d")
    print("ok    the page: the article is handed to the scenes that play (a thing in Model world, free in a spot or another 3D look)")
    return html, sc, art, c2


def check_code() -> None:
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("var MW_PRINT = { sheet: 1, newspaper: 1, calendar: 1, whiteboard: 1, chart: 1, scoreboard: 1, article: 1 };",
                   "(CFG.articles || []).forEach(function (a) { if (a && a.in3d) ART3D[a.id] = a; });",
                   "        article: function (o) {", "function setMarks(made, t, top)", "blending: T.MultiplyBlending",
                   # The band eases in and out (user, 2026-12-04: "just animate it being highlighted as before just add easing to it").
                   "p = p < 0.5 ? 4 * p * p * p : 1 - Math.pow(-2 * p + 2, 3) / 2;",
                   # While the camera reads it the page is drawn over everything ("When an article is shown it should be on top").
                   "if (it.made.marks) setMarks(it.made, t, reading > 0.04);", "m.material.depthFunc = top ? T.AlwaysDepth : T.LessEqualDepth;",
                   "tops: [back, paper, face]", "function readHolds(first, segs)", "segs = readHolds(first, segs);",
                   "if (shot === 'read') {", "var READ_WIDE = 0.62, READ_NEAR = 0.2;", "function readShare(d, t)",
                   "Math.max(dive, cur ? readShare(cur.d, t) : 0)"):
        assert needle in js, needle
    # The bands are drawn before the carried-over branch returns: they do not blink off at a cut.
    assert js.index("if (it.made.marks) setMarks(it.made, t, reading > 0.04);") < js.index("// On its way over from the scene before, facing where it goes.")
    # No pen draws the band (the user asked for it to go), and nothing takes a new spot or glides past the camera.
    assert "makeHighlighter" not in js and "penAt" not in js
    assert "steps out in front of the line" not in js and "it glides up the line" not in js
    rt = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    for needle in ("if (!a.in3d && t >= +a.t0 && t < +a.t1) return a;", "function articleHome(free)", "articleHome(!!a.free);",
                   "if (free && artRoot.parentNode === surf) { artRoot.__lifted = true; stage.appendChild(artRoot); }"):
        assert needle in rt, needle
    py = (ROOT / APPS[0] / "explainer_video.py").read_text(encoding="utf-8")
    assert 'built3d, articles = _s3d.stand_articles(built3d, articles, look == "model-world")' in py
    for name in ("explainer_scenes3d.py", "explainer_video.py", "explainer_articles.py", "static/explainer/scene3d.js",
                 "static/explainer/runtime.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the code: the article kit thing, its highlighter bands, the reading shot, the flat sheet lifted off the board")


def _yellow(im, box) -> int:
    """Pixels of highlighted paper in a box: light, and clearly more red than blue."""
    x0, y0, x1, y1 = box
    n = 0
    px = im.load()
    for y in range(y0, y1, 2):
        for x in range(x0, x1, 2):
            r, g, b = px[x, y]
            if r > 215 and g > 185 and r - b > 30 and b > 110:
                n += 1
    return n


def _white(im, box, floor: int = 228) -> int:
    x0, y0, x1, y1 = box
    px = im.load()
    return sum(1 for y in range(y0, y1, 4) for x in range(x0, x1, 4) if min(px[x, y]) > floor)


def check_render(html: str, sc: list, art: dict, spot_cfg: dict) -> None:
    if not xv.find_chrome():
        print("skip  article render: no Chrome")
        return
    from PIL import Image
    folder = Path(tempfile.mkdtemp(prefix="art3d-"))
    page = folder / "article.html"
    page.write_text(html, encoding="utf-8")
    t0 = sc[0]["t0"]
    c1, c2 = [ln["t"] for ln in art["lines"]]
    # (the camera stands still on the page 1.5 s after the last band is drawn, then glides away: READ_STILL, CAM_SLOW)
    done = c2 + art["stroke"]
    times = {"before": c1 - 0.25, "first": c1 + 1.3, "both": c2 + 1.4, "drawn": done, "held": done + 1.45,
             "after": done + 1.5 + 3.0 + 3.3}

    async def go(pg, shots):
        exe, hn = xv.find_chrome()
        out = {}
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(pg, 1.0)
            await asyncio.sleep(1.0)
            for k, t in shots.items():
                png = await ch.frame(t)
                out[k] = Image.open(io.BytesIO(png)).convert("RGB")
                (folder / f"{pg.stem}_{k}.png").write_bytes(png)
                out[k + "_flat"] = await ch.evaluate(
                    "(function () { var e = document.getElementById('article-layer'); return e ? e.style.display + '|' + (e.parentNode.id || '') : 'none|'; })()")
                out[k + "_cam"] = json.loads(await ch.evaluate(f"JSON.stringify(window.__s3dCamera({t}))"))
            out["err"] = await ch.evaluate("window.__err || ''")
            out["layout"] = json.loads(await ch.evaluate("JSON.stringify(window.__s3dLayout ? window.__s3dLayout() : [])"))
            a, b = t0, done + 1.5 + 3.0 + 4.0
            out["path"] = json.loads(await ch.evaluate(
                f"JSON.stringify(Array.from({{length: {int((b - a) * 30)}}}, function (_, i) {{ return window.__s3dCamera({a} + i / 30); }}))"))
        return out
    got = asyncio.run(go(page, times))
    assert not got["err"], got["err"]
    desk = got["layout"][0]["things"]
    assert [th["kind"] for th in desk].count("article") == 1, ("the page is one of the desk's things, in its line", desk)
    W, H = got["both"].size
    mid = (int(W * 0.2), int(H * 0.25), int(W * 0.8), int(H * 0.75))
    for k in times:
        assert got[k + "_flat"].split("|")[0] == "none", f"no flat sheet floats over the scene ({k}: {got[k + '_flat']})"
    # Reading: the page fills the middle of the frame (white paper), close up.
    assert _white(got["both"], mid) > 0.45 * ((mid[2] - mid[0]) // 4) * ((mid[3] - mid[1]) // 4), "the page is large in the frame while it is read"
    assert _white(got["after"], mid) < 0.5 * _white(got["both"], mid), "then the camera goes on with the story"
    span = lambda c: math.dist(c[:3], c[3:])
    assert span(got["both_cam"]) < 0.75 * span(got["after_cam"]), ("the reading shot is close", span(got["both_cam"]), span(got["after_cam"]))
    # A pause after the highlighting (user, 2026-12-04: "the highlighting of the second line barely finishes and the next
    # scene is moving. We need to pause 1 or 2 seconds after the highlighting is finished"): from the moment the last
    # band is drawn the camera stands still on the page for a second and a half; only then does it begin to leave.
    still = math.dist(got["drawn_cam"][:3], got["held_cam"][:3]) + math.dist(got["drawn_cam"][3:], got["held_cam"][3:])
    left = math.dist(got["drawn_cam"][3:], got["after_cam"][3:])
    assert still < 0.03 and left > 1.0, ("still for 1.5 s after the last highlight, then on with the story", round(still, 4), round(left, 2))
    assert _white(got["held"], mid) > 0.9 * _white(got["drawn"], mid), "the page is as large in the frame at the pause's end"
    # The highlighter: nothing before the first line's time, one band after it, two after the second.
    y0, y1, y2 = _yellow(got["before"], mid), _yellow(got["first"], mid), _yellow(got["both"], mid)
    # (the camera glides slowly between the lines' shots now, so the second band is not yet as large in the
    # frame as the first was: more yellow than before is what counts)
    assert y1 > y0 + 150 and y2 > y1 + 150, ("each line is highlighted on the page at its time", y0, y1, y2)
    # The camera stays one smooth path through the reading shot (no jerks, user 2026-12-04).
    path = got["path"]
    step = [math.dist(u[:3], v[:3]) for u, v in zip(path, path[1:])]
    jolt = [abs(b - a) for a, b in zip(step, step[1:])]
    assert max(step) < 0.6 and max(jolt) < 0.035, ("one smooth path", round(max(step), 4), round(max(jolt), 4))
    # In a spot: the sheet lies in the frame (lifted off the slide board), where its spot is.
    page2 = folder / "spot.html"
    cfg2 = {**spot_cfg}
    html2 = html.split("<script>window.__EXPLAINER = ", 1)
    page2.write_text(html2[0] + "<script>window.__EXPLAINER = " + json.dumps(cfg2) + ";</script>" + html2[1].split(";</script>", 1)[1],
                     encoding="utf-8")
    got2 = asyncio.run(go(page2, {"spot": c2 + 1.4}))
    assert not got2["err"], got2["err"]
    assert got2["spot_flat"] == "block|stage", ("the sheet is in the frame, not on the board", got2["spot_flat"])
    bx = spot_cfg["articles"][0]["box"]
    k = W / 1920
    inside = (int((bx[0] + bx[2] * 0.3) * k), int((bx[1] + bx[3] * 0.2) * k), int((bx[0] + bx[2] * 0.7) * k), int((bx[1] + bx[3] * 0.8) * k))
    area = ((inside[2] - inside[0]) // 4) * ((inside[3] - inside[1]) // 4)
    # (the flat sheet dims the page a little around the line being highlighted)
    assert _white(got2["spot"], inside, 185) > 0.4 * area, ("the page shows in its spot", _white(got2["spot"], inside, 185), area)
    assert _yellow(got2["spot"], inside) > 40, ("with its highlights", _yellow(got2["spot"], inside))
    print(f"ok    rendered: the page stands on the desk, its lines are highlighted on it one after the other, the camera reads it "
          f"close and moves on smoothly; in a spot it lies flat in the frame ({folder})")


def main() -> None:
    check_stand()
    html, sc, art, spot_cfg = check_page()
    check_code()
    check_render(html, sc, art, spot_cfg)
    print("PASS  an article on a 3D scene: on the desk, highlighted, read")


if __name__ == "__main__":
    main()
