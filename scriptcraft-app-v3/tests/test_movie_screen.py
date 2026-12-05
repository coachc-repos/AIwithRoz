"""🎦 The movie screen (user, 2026-12-04): "give the option to put the article, clip, presenter, or
image on a movie screen just off center with 3D elements around it like people watching. It should
be preset large so you can clearly see what is being shown." An indoor theatre, a drive-in with a
row of cars and a screen in a truss frame on the scene's own plate were each turned down ("The people
need to be more realistic, remove the cars ... only around 6 people standing and watching from the
sides a bit"; "the people are still not realistic enough and they aren't looking at the screen";
"use meshey to render the people as they don't look good"; "the movie screen looks like a monitor
and it should be more like those outdoor movie screens"). Then the user sent a picture: "for the
movie screen I want the scene to look like this but have the screen be a bit bigger": a black-framed
outdoor screen on a black shipping container, on a paved square between brick buildings, blue sky.

Checks: the screen is one more spot: 16:9, three quarters of the frame's width, a little right of
the middle, with room below it; a clip, the presenter, a picture or an article can go on it (the
slide itself cannot); a clip's pane there is the whole sheet, so 🔍 Zoom grows the clip over it; a
slide with a part on it is a cinema: its own content is not drawn and no 3D scene plays beside it;
the page gets the cinema's times, and the channel's Meshy watchers that are in the library
(explainer_models3d.AUDIENCE: six people, made once, only on the user's word); a real render in a
3D look: the picture's scene (sky, brick buildings, the container under the screen, the paved
square), six people on the square in front of the container (the Meshy ones where the library has
them), every head under the screen's bottom edge, nothing drawn over the screen; in a flat look the
screen in a truss frame on the video's own background with six drawn people. No network and no Claude.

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
import test_models3d as tm3  # noqa: E402
import explainer_models3d as m3d  # noqa: E402

xv, s3d = ts.xv, ts.s3d


def check_spot() -> None:
    x, y, w, h = xv.SPOT_BOXES["screen"]
    assert xv.SPOT_LABELS["screen"] == "Movie screen" and "screen" in xv.SPOTS
    assert abs(w / h - 16 / 9) < 0.01 and w >= 0.72 * xv.STAGE_W, ("large: three quarters of the frame's width", w, h)
    centre = x + w / 2
    assert 20 <= centre - xv.STAGE_W / 2 <= 140, ("just off centre, to the right", centre)
    assert xv.STAGE_H - (y + h) >= 180 and y >= 40, "room below the screen for the people, and above it for the valance"
    assert xv.clip_pane("screen", 1920, 1080) == [x, y, w, h], "a 16:9 clip takes the whole screen"
    # The picture is projected on the whole sheet (user, 2026-12-04: "the zoom is zooming into the video only in
    # the clip not the clips itself as this should begin to fill the movie screen"): a tall clip's pane is the
    # whole screen too. It shows whole in the middle, and 🔍 Zoom grows the clip itself across the sheet.
    assert xv.clip_pane("screen", 1080, 1920) == [x, y, w, h], "a tall clip has the whole sheet"
    assert not xv.clip_fills("screen") and xv.clip_pane_radius("screen") == 0, "square corners, like a sheet"
    whole = xv.clip_zoom_layout(1080, 1920, w, h, 1)
    assert whole["crop"] is None and whole["scale"][1] == h and whole["scale"][0] < 0.35 * w, ("whole, in the middle", whole)
    assert abs(whole["pad"][2] - (w - whole["scale"][0]) / 2) <= 2, whole
    closer = xv.clip_zoom_layout(1080, 1920, w, h, 2)
    assert closer["crop"][0] >= 1.9 * whole["scale"][0] and closer["crop"][1] == h, ("twice as wide on the sheet, cropped above and below", closer)
    most = xv.clip_zoom_layout(1080, 1920, w, h, xv.ZOOM_MAX)
    assert most["crop"][0] > 0.9 * w, ("at the strongest zoom it nearly fills the sheet's width", most["crop"], w)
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


def _project(spot="screen"):
    """s02 is a built 3D scene; its presenter is put on the movie screen (or on the living room's TV)."""
    raw = ts.RAW.replace('id="s02" data-at="the research bot gets" data-kind="scene"',
                         'id="s02" data-at="the research bot gets" data-kind="scene" data-host="%s"' % spot)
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


def check_watchers() -> None:
    """The six Meshy watchers: named people, a picture prompt of one whole person from the front,
    and only the ones in the library go into a page."""
    assert len(m3d.AUDIENCE) == 6 and len(m3d.AUDIENCE_HEIGHTS) == 6
    assert len({m3d.key_of(n) for n, _ in m3d.AUDIENCE}) == 6
    pr = m3d.audience_prompt(m3d.AUDIENCE[0][1])
    for word in ("full-body", "standing upright", "from the front", "white background", "Only this one person"):
        assert word in pr, word
    assert m3d.audience() == [] and m3d.audience_meshes() == {}, "none made: the page builds its own people"
    lib = m3d.library_dir()
    lib.mkdir(parents=True, exist_ok=True)
    mesh = m3d.glb_to_mesh(tm3.cube_glb(tm3.texture_png()))
    for n in (1, 4):                                   # two of the six are in the library
        m3d._mesh_path(m3d.key_of(m3d.AUDIENCE[n][0])).write_text(json.dumps(mesh), encoding="utf-8")
    got = m3d.audience()
    assert [a["n"] for a in got] == [1, 4] and got[0]["span"] == m3d.AUDIENCE_HEIGHTS[1], got
    assert sorted(m3d.audience_meshes()) == sorted(a["mesh"] for a in got)
    # Making them is a paid run: it asks Grok for one picture and Meshy for one model per missing person.
    calls = []
    keep = (m3d.reference_image, m3d.meshy_make)
    m3d.reference_image = lambda name, context="", key="", client=None, prompt="": calls.append(("pic", name, prompt[:30])) or b"png"
    m3d.meshy_make = lambda name, context="", key="", image=None, mode="", **kw: calls.append(("mesh", name, mode)) or {"meshy": {}}
    try:
        res = m3d.make_audience()
    finally:
        m3d.reference_image, m3d.meshy_make = keep
    assert [r["name"] for r in res] == [m3d.AUDIENCE[i][0] for i in (0, 2, 3, 5)] and all(r["ok"] for r in res), res
    assert sorted(c[0] for c in calls) == ["mesh"] * 4 + ["pic"] * 4 and all(c[2] == "image" for c in calls if c[0] == "mesh"), calls
    print("ok    the six watchers: one whole person per picture, from the front; a page gets only the ones in the "
          "library; making them asks Grok and Meshy once for each one that is missing")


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
                                  "box": xv.SPOT_BOXES["screen"], "kind": "square"}], cfg.get("cinema")
        if look:
            film = cfg.get("film") or {}
            assert not [x for x in film.get("scenes") or [] if x["id"] == "s02"], "no 3D scene plays under the cinema"
            # The library's watchers ride in the page, each mesh once.
            assert [a["n"] for a in film.get("audience") or []] == [1, 4], film.get("audience")
            assert all(a["mesh"] in (film.get("meshes") or {}) for a in film["audience"])
        folder = Path(tempfile.mkdtemp(prefix="screen-"))
        (folder / "page.html").write_text(html, encoding="utf-8")
        pages[look or "flat"] = folder / "page.html"
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    rt = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ("function cinemaAt(t)", "function buildCinema(box)",
                   "if (cin) { paintCinema(ctx, t, cin); window.__err = ''; return; }",
                   # The picture's scene: the camera at a watcher's eye with its lens shifted up (the container
                   # under the screen is whole, upright lines stay upright), daylight, sky, paving, brick, the container.
                   "var SCR_EYE = 1.92, SCR_FOV = 34;", "cam.setViewOffset(1920, FULL, 0, 0, 1920, 1080);",
                   "var RED = brick('#9a4a36', '#b9aa9c'), BROWN = brick('#6f4233', '#a3978c');",
                   "// The container: as wide as the screen, from the square up to the screen's frame, its sides corrugated.",
                   "var square = new T.Mesh(new T.PlaneGeometry(520, 520)",
                   # Six people on the square, turned to the screen: Meshy's where the library has them.
                   "var meshPerson = function (col, d, a) {", "var person = function (col, d, o) {",
                   "var look = -Math.atan2(cx - g.position.x, Math.max(0.3, Z - d));",
                   ".forEach(function (q, n) { if (!(AUD[n] && meshPerson(q[0], q[1], AUD[n]))) person(q[0], q[1], q[2]); });"):
        assert needle in js, needle
    assert "drape(" not in js and "Red curtains" not in js, "no indoor theatre any more"
    assert "LOT_EYE" not in js and "var seated = function" not in js and "tail lights" not in js, "no drive-in, no row of cars"
    assert "var truss = function" not in js and "cinemaSetting" not in js, "no truss frame on the scene's plate any more"
    for needle in ("function paintCinemaFlat(c, t)", "if (cin) { (cin.kind === 'living' ? paintLivingFlat : paintCinemaFlat)(cin, t); return; }",
                   "function scrPerson(x, foot, h, key, t, turn, long)", "var beam = function (ax, ay, len, across) {",
                   "slides.forEach(function (s) { if (CINEMA[s.el.id]) s.el.style.visibility = 'hidden'; });"):
        assert needle in rt, needle
    assert "lotCar" not in rt and "lotChair" not in rt, "no cars or folding chairs in the flat look either"
    for needle in ("'right-half', 'right-tall', 'upper-right', 'middle-right', 'lower-right', 'screen', 'tv'];",
                   "screen: 'Movie screen (large, with people watching)'", "_XV_SPOT_ORDER.filter(k => part !== 'slide' || !_XV_SCREEN_SPOTS[k])"):
        assert needle in ui, needle
    for name in ("explainer_video.py", "explainer_models3d.py", "static/explainer/scene3d.js", "static/explainer/runtime.js", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    if not xv.find_chrome():
        print("skip  movie screen render: no Chrome")
        return
    from PIL import Image, ImageStat
    t0, t1 = float(s02["t0"]), float(s02["t1"])
    t = t0 + min(2.0, (t1 - t0) / 2)

    async def shoot(page):
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            png = await ch.frame(t)
            get = ("JSON.stringify({err: window.__err || '', review: window.__review || {},"
                   " slide: getComputedStyle(document.getElementById('s02')).visibility})")
            info = json.loads(await ch.evaluate(get))
            return Image.open(io.BytesIO(png)).convert("RGB"), info
    x, y, w, h = xv.SPOT_BOXES["screen"]
    for name, page in pages.items():
        img, info = asyncio.run(shoot(page))
        rv = info["review"]
        assert not info["err"] and info["slide"] == "hidden", (name, info)
        # Nothing is drawn over the screen: its inside is one dark surface (the presenter's footage goes there).
        inside = img.crop((x + 12, y + 12, x + w - 12, y + h - 12))
        st = ImageStat.Stat(inside)
        # (in a 3D look her spot is cut out of the page, so the stage's dark colour shows there until her footage is laid in)
        assert max(st.mean) < 48 and max(st.stddev) < 8, (name, "the screen is clear: no head, roof or label over it", st.mean, st.stddev)
        skin_of = lambda im: sum(1 for yy in range(0, im.size[1], 2) for xx in range(0, im.size[0], 2)          # noqa: E731
                                 if im.getpixel((xx, yy))[0] > 120 and 70 < im.getpixel((xx, yy))[1] < 215
                                 and 40 < im.getpixel((xx, yy))[2] < 190 and im.getpixel((xx, yy))[0] - im.getpixel((xx, yy))[2] > 30)
        if name != "flat":
            assert rv.get("mode") == "cinema" and rv.get("people") == 6, (name, rv)
            assert rv.get("meshy") == 2, (name, "the library's two watchers stand in their spots, the built ones in the rest", rv)
            assert rv.get("inside") == 0 and rv.get("top") >= y + h, (name, "every head is under the screen's bottom edge", rv)
            assert y + h + 90 <= rv.get("foot") <= 1060, (name, "the container under the screen is whole, its foot on the square in the frame", rv)
            # The picture's scene. Sky beside the screen's top (blue, or a white cloud); brick lower down at
            # the left (more red than blue); the black container under the screen; the pale paved square.
            sky = ImageStat.Stat(img.crop((20, 60, x - 40, 300))).mean
            assert sky[2] > 150 and sky[2] >= sky[0] - 2, (name, "the sky beside the screen", sky)
            wall = ImageStat.Stat(img.crop((20, 480, x - 40, 740))).mean
            assert wall[0] > 1.25 * wall[2] and 70 < wall[0] < 230, (name, "the brick building at the left", wall)
            base = ImageStat.Stat(img.crop((x + 60, y + h + 40, x + w - 60, y + h + 100))).mean
            assert max(base) < 80, (name, "the black container under the screen", base)
            ground = ImageStat.Stat(img.crop((600, 1040, 1300, 1078))).mean
            assert min(ground) > 110 and max(ground) - min(ground) < 30, (name, "the paved square, grey", ground)
            # People on the square in front of the container, toward its two sides.
            people = img.crop((0, y + h, 1920, 1080))
            assert skin_of(people.crop((0, 0, 700, people.size[1]))) > 25 and skin_of(people.crop((1400, 0, 1920, people.size[1]))) > 15, \
                (name, "people stand on the square at both sides")
        else:
            top_left = ImageStat.Stat(img.crop((20, 70, x - 60, 250))).mean
            assert max(top_left) < 70, (name, "the video's own dark background beside the screen", top_left)
            for side, box in (("left", (0, 520, x - 14, 1080)), ("right", (x + w + 14, 520, 1920, 1080))):
                strip = img.crop(box)
                assert skin_of(strip) > 60 and max(ImageStat.Stat(strip).stddev) > 22, (name, side, "people stand at this side of the screen")
        # No row of cars: no lit tail lights under the screen.
        band = img.crop((x, y + h + 14, x + w, 1080))
        bp = band.load()
        red = sum(1 for yy in range(0, band.size[1], 2) for xx in range(0, band.size[0], 2)
                  if bp[xx, yy][0] > 215 and bp[xx, yy][1] < 80 and bp[xx, yy][2] < 70)
        assert red < 40, (name, "no row of cars under the screen", red)
    print("ok    the page gets the cinema's times, the library's watchers and no 3D scene under it; real renders: in a 3D "
          "look the picture's scene (sky, brick buildings, the screen on its container, the paved square) with six people "
          "in front of the container (Meshy's where the library has them), every head under the screen; in a flat look "
          "the screen in its truss frame on the video's own background; nothing over the screen")


def check_watchers_move() -> None:
    """The six watchers stand as people do, and not all alike (user, 2026-12-04: "can you make some of people turn
    slightly towards the screen on the movie screen scene (very subtle movements)"; "have some of the people move
    more then others"): some turn a few degrees toward the screen now and then and ease back; the child and two of
    the grown-ups are restless, two stand almost still."""
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("var WATCH_ACT = [1.0, 0.3, 1.6, 2.1, 0.3, 1.4];", "var turner = people.length % 3 !== 1;",
                   "more = smooth01(ph / (2.0 / cyc)) * (1 - smooth01((ph - 0.6) / (2.6 / cyc)));",
                   "if (q.x0 != null) q.g.position.x = q.x0 + 0.035 * Math.max(0, act - 1) * Math.sin(t * 0.13 + q.p * 1.7);"):
        assert needle in js, needle
    if not xv.find_chrome():
        print("skip  watchers: no Chrome")
        return
    p, comp = _project()
    lib = m3d.library_dir()
    lib.mkdir(parents=True, exist_ok=True)
    mesh = m3d.glb_to_mesh(tm3.cube_glb(tm3.texture_png()))
    for n in range(6):                                 # all six are in the library here
        m3d._mesh_path(m3d.key_of(m3d.AUDIENCE[n][0])).write_text(json.dumps(mesh), encoding="utf-8")
    html = xv.page_html(comp, mode="render", film_look="model-world", words=p.words, scenes3d=s3d.payload(p, comp))
    page = Path(tempfile.mkdtemp(prefix="watch-")) / "page.html"
    page.write_text(html, encoding="utf-8")
    s02 = next(m for m in comp["slides"] if m["id"] == "s02")
    t0 = float(s02["t0"]) + 0.3

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 0.5)
            # (the picture is a function of the time alone: the watchers at many moments of the scene, twice a second)
            times = [t0 + 0.5 * i for i in range(34)]
            rows = []
            for t in times:
                await ch.frame(min(t, float(s02["t1"]) - 0.05))
                rows.append(json.loads(await ch.evaluate("JSON.stringify(window.__s3dWatchers || [])")))
            return rows
    rows = asyncio.run(go())
    assert rows and len(rows[0]) == 6, rows[:1]
    acts = [q["act"] for q in rows[0]]
    assert acts == [1.0, 0.3, 1.6, 2.1, 0.3, 1.4] and [q["turner"] for q in rows[0]] == [True, False, True, True, False, True]
    span = lambda key, n: max(r[n][key] for r in rows) - min(r[n][key] for r in rows)        # noqa: E731
    yaw, lean, step = [span("yaw", n) for n in range(6)], [span("lean", n) for n in range(6)], [span("x", n) for n in range(6)]
    # The two who stand almost still move far less than the restless ones; nobody moves much.
    for still in (1, 4):
        assert yaw[still] < 0.02 and lean[still] < 0.012 and step[still] == 0, (still, yaw[still], lean[still], step[still])
    assert max(yaw[n] for n in (0, 2, 3, 5)) > 0.05, ("some turn toward the screen within the scene", yaw)
    assert lean[3] > 2.5 * max(lean[1], lean[4]) and step[3] > 0.01 and step[0] == 0, ("the child is the most restless", lean, step)
    assert max(yaw) < 0.45 and max(lean) < 0.08 and max(step) < 0.09, ("all of it subtle", yaw, lean, step)
    print("ok    the watchers: some turn a few degrees to the screen and back, the child and two others are restless, two "
          "stand almost still; every movement is small")


def check_living_room() -> None:
    """📺 The living room TV (user, 2026-12-04, with a picture of a large TV on a low console in a pale living room:
    "add a living room scene to put the clips on as well like this but the screen being larger"; then: "the TV
    should be a little farther away so you can see more furniture - the furniture should look realistic")."""
    x, y, w, h = xv.SPOT_BOXES["tv"]
    assert xv.SPOT_LABELS["tv"] == "Living room TV" and "tv" in xv.SPOTS and "tv" in xv.YT_PLACES
    assert abs(w / h - 16 / 9) < 0.01 and 0.58 * xv.STAGE_W <= w <= 0.62 * xv.STAGE_W, ("six tenths of the frame's width: the room shows around it", w, h)
    assert x + w / 2 == xv.STAGE_W / 2 and y >= 40 and xv.STAGE_H - (y + h) >= 340, "in the middle, a third of the frame below it for the console and the furniture"
    # The furniture: four pieces Meshy makes once for the channel; none yet.
    assert [f[1] for f in m3d.FURNITURE] == ["sofa", "chair", "table", "vase"] and len({m3d.key_of(f[0]) for f in m3d.FURNITURE}) == 4
    pr = m3d.furniture_prompt(m3d.FURNITURE[0][3])
    for word in ("photorealistic", "straight from the front", "white background", "Only this one piece", "boucle"):
        assert word in pr, word
    # A small thing that stands on furniture is drawn alone (Grok drew the vase on a bench when it was called furniture).
    vase = m3d.furniture_prompt(m3d.FURNITURE[3][3], True)
    assert m3d.FURNITURE_DECOR == ("vase",) and "it stands on nothing" in vase and "No table, no bench" in vase and "piece of furniture" not in vase
    assert m3d.furniture() == [] and m3d.furniture_meshes() == {}, "none made: the page builds the room from shapes"
    calls = []
    keep = (m3d.reference_image, m3d.meshy_make)
    m3d.reference_image = lambda name, context="", key="", client=None, prompt="": calls.append(("pic", name, prompt[:30])) or b"png"
    m3d.meshy_make = lambda name, context="", key="", image=None, mode="", **kw: calls.append(("mesh", name, mode)) or {"meshy": {}}
    try:
        res = m3d.make_furniture(only=["living room sofa", "living room vase"])
    finally:
        m3d.reference_image, m3d.meshy_make = keep
    assert [r["name"] for r in res] == ["living room sofa", "living room vase"] and all(r["ok"] for r in res), res
    assert sorted(c[0] for c in calls) == ["mesh", "mesh", "pic", "pic"] and all(c[2] == "image" for c in calls if c[0] == "mesh"), calls
    assert xv.clip_pane("tv", 1920, 1080) == [x, y, w, h] and xv.clip_pane("tv", 1080, 1920) == [x, y, w, h], "any clip has the whole TV"
    assert not xv.clip_fills("tv") and xv.clip_pane_radius("tv") == 0
    assert xv.HOST_LAYOUTS["tv"] == {"x": x, "y": y, "w": w, "h": h, "r": 0}, "the presenter fills the TV"
    # A part on the TV makes the slide a cinema of the living kind; the movie screen comes first when both are asked for.
    comp = {"host_on": True, "slides": [{"id": "a", "host": "tv"}, {"id": "b"}, {"id": "c", "host": "tv"}]}
    clips = [{"id": "yc_1", "slide": "b", "place": "tv", "status": "ready", "width": 1080, "height": 1920},
             {"id": "yc_2", "slide": "c", "place": "screen", "status": "ready", "width": 1920, "height": 1080}]
    out = xv.arrangement({}, comp, extra_clips=clips)
    assert out["cinema"]["a"] == {"box": [x, y, w, h], "parts": ["host"], "kind": "living"}, out["cinema"]
    assert out["cinema"]["b"] == {"box": [x, y, w, h], "parts": ["clip"], "kind": "living"}, out["cinema"]
    assert out["cinema"]["c"]["kind"] == "square" and out["cinema"]["c"]["parts"] == ["clip"], out["cinema"]
    for sid in "ab":
        assert out["slides"][sid] == "full" and sid not in out["boxes3d"] and out["hud"][sid] == ["left", "right"]
    try:
        xv.set_slide_spot(ts.FakeProject(ts.RAW), "s02", "tv")
    except Exception as e:  # noqa: BLE001 - a plain message
        assert "spots for the slide" in str(e)
    else:
        raise AssertionError("the slide itself does not go on the TV")
    p, comp = _project("tv")
    s02 = next(m for m in comp["slides"] if m["id"] == "s02")
    sc = s3d.payload(p, comp)
    pages = {}
    lib = m3d.library_dir()
    lib.mkdir(parents=True, exist_ok=True)
    cube = m3d.glb_to_mesh(tm3.cube_glb(tm3.texture_png()))
    for look in ("model-world", "meshy", ""):
        if look == "meshy":
            # Two of the four pieces are in the library now (stand-ins: a cube each, far taller than a real sofa or chair).
            for n in (0, 1):
                m3d._mesh_path(m3d.key_of(m3d.FURNITURE[n][0])).write_text(json.dumps(cube), encoding="utf-8")
            assert [(f["part"], f["span"]) for f in m3d.furniture()] == [("sofa", 2.0), ("chair", 0.8)]
        html = xv.page_html(comp, mode="render", film_look="model-world" if look else None, words=p.words, scenes3d=sc if look else None)
        cfg = json.loads(html.split("<script>window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0])
        assert cfg["cinema"] == [{"id": "s02", "t0": round(float(s02["t0"]), 3), "t1": round(float(s02["t1"]), 3),
                                  "box": [x, y, w, h], "kind": "living"}], cfg.get("cinema")
        if look:
            film = cfg.get("film") or {}
            assert not [q for q in film.get("scenes") or [] if q["id"] == "s02"], "no 3D scene plays under the TV"
            assert not film.get("audience"), "nobody stands in the living room: the watchers are not packed for it"
            if look == "meshy":
                assert [f["part"] for f in film.get("furniture") or []] == ["sofa", "chair"], film.get("furniture")
                assert all(f["mesh"] in (film.get("meshes") or {}) for f in film["furniture"])
            else:
                assert not film.get("furniture"), "no pieces in the library: none packed"
        folder = Path(tempfile.mkdtemp(prefix="tv-"))
        (folder / "page.html").write_text(html, encoding="utf-8")
        pages[look or "flat"] = folder / "page.html"
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    rt = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ("var TV_EYE = 0.95, TV_WIDE = 2.3;", "function roundBox(w, h, d, r, n) {", "function buildLiving(box) {",
                   "var key = c.box.join(',') + (c.kind === 'living' ? '|living' : '');",
                   "cine = c.kind === 'living' ? buildLiving(c.box) : buildCinema(c.box);",
                   # the room: the console under the TV, the sofa, the table, two chairs; what is in front is checked against the picture
                   "var WALL = -Z - 0.09;", "var seat = chair(0.92, -2.02, 0.2);",
                   # what stands on the floor keeps clear of its neighbour: measured where it stands, moved aside when too near
                   "clear(table, sofa, sofaSide ? 0.16 : 0.12, !sofaSide);", "clear(seat, table, 0.14);",
                   # Meshy's pieces where the library has them, each at its real size, its back to the camera; else shapes
                   "(film.furniture || []).forEach(function (f) { if (f && MESHES[f.mesh]) FURN[f.part] = f; });",
                   "var piece = function (part, x, y, z, turn) {", "var sofa = piece('sofa', -1.3, floor, -2.0, Math.PI / 2 - 0.12), sofaSide = !!sofa;",
                   "var g = piece('chair', x, floor, z, Math.PI + turn);", "if (!piece('vase', vx, cTop, vz, 0.4)) {",
                   # a piece that reaches into the picture is made smaller until it does not
                   "while (s.inside && tries++ < 26) { g.scale.multiplyScalar(0.94); shrunk++; s = seen(g); }",
                   "R0.readRenderTargetPixels(probe, 0, 0, PW, PH, buf);", "kind: cine.kind || 'square'"):
        assert needle in js, needle
    assert "function paintLivingFlat(c, t) {" in rt
    assert js.count("chair(") == 1, "one chair (a second one behind it showed only its arm pads: 'arm cushions on the right that shouldn't exist')"
    for needle in ("const _XV_SCREEN_SPOTS = { screen: '🎦', tv: '📺' };", "tv: 'Living room TV (large, in a living room)'",
                   "screen: [300, 62, 1440, 810], tv: [384, 72, 1152, 648] };",
                   "_XV_HOST_NAMES[k] = (_XV_SCREEN_SPOTS[k] || '📐') + ' ' + _XV_SPOT_LABELS[k];"):
        assert needle in ui, needle
    if not xv.find_chrome():
        print("skip  living room render: no Chrome")
        return
    from PIL import Image, ImageStat
    t = float(s02["t0"]) + min(2.0, (float(s02["t1"]) - float(s02["t0"])) / 2)

    async def shoot(page):
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            png = await ch.frame(t)
            get = ("JSON.stringify({err: window.__err || '', review: window.__review || {},"
                   " slide: getComputedStyle(document.getElementById('s02')).visibility})")
            return Image.open(io.BytesIO(png)).convert("RGB"), json.loads(await ch.evaluate(get))
    for name, page in pages.items():
        img, info = asyncio.run(shoot(page))
        rv = info["review"]
        assert not info["err"] and info["slide"] == "hidden", (name, info)
        st = ImageStat.Stat(img.crop((x + 12, y + 12, x + w - 12, y + h - 12)))
        assert max(st.mean) < 48 and max(st.stddev) < 8, (name, "the TV's picture is clear: nothing of the room over it", st.mean, st.stddev)
        if name != "flat":
            assert rv.get("mode") == "cinema" and rv.get("kind") == "living" and rv.get("people") == 0, (name, rv)
            assert rv.get("inside") == 0 and rv.get("top") >= y + h + 14, (name, "the sofa, the table and the chairs stay under the picture", rv)
            assert y + h + 40 <= rv.get("foot") <= 1040, (name, "the console's top is under the TV, in the frame", rv)
            # Meshy's sofa and its chair stand in the room when the library has them; a piece too tall
            # for its place (the stand-in cubes are) is made smaller until nothing of it is over the picture.
            assert rv.get("meshy") == (2 if name == "meshy" else 0), (name, rv)
            assert [q["part"] for q in rv.get("room") or []] == (["sofa", "chair"] if name == "meshy" else []), (name, rv.get("room"))
            # Nothing on the floor stands in its neighbour (user, 2026-12-04: "the chair left arm is going into the
            # table"): a hand's width at least between the table and the sofa, and between the chair and the table.
            assert all(g >= 0.11 for g in rv.get("gaps") or [0]), (name, "the pieces keep clear of each other", rv.get("gaps"))
            if name == "meshy":
                continue                               # (cubes: the colours below are the real room's)
        # A pale wall above and beside the TV; the console's pale top under it; a pale sofa at the lower left,
        # a brown leather chair at the lower right.
        wall = ImageStat.Stat(img.crop((300, 8, 1600, 48))).mean
        assert min(wall) > 170 and max(wall) - min(wall) < 40, (name, "the pale wall above the TV", wall)
        top = ImageStat.Stat(img.crop((1450, y + h + 34, 1590, y + h + 50))).mean
        assert min(top) > 125 and top[0] >= top[2], (name, "the console's top beside the TV's foot", top)
        sofa = ImageStat.Stat(img.crop((120, 1010, 420, 1066))).mean
        assert min(sofa) > 175 and sofa[0] >= sofa[2], (name, "the sofa's pale back at the lower left", sofa)
        chair = ImageStat.Stat(img.crop((1640, 1020, 1900, 1070))).mean
        assert chair[0] > 1.4 * chair[2] and 90 < chair[0] < 220, (name, "the leather chair at the lower right", chair)
    print("ok    the living room TV is a spot: 16:9, six tenths of the frame wide, in the middle; a part on it makes the "
          "slide a cinema of the living kind (the movie screen first when both are asked for), no watchers are packed; "
          "the furniture is four Meshy pieces (made on the user's word, packed when in the library, kept out of the picture); "
          "real renders: a pale wall, the console under the TV, the sofa and a leather chair below the picture, nothing over it")


if __name__ == "__main__":
    check_spot()
    check_arrangement()
    check_watchers()
    check_page_and_render()
    check_watchers_move()
    check_living_room()
    print("PASS  the movie screen")
