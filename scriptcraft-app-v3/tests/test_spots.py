"""📐 Spots (user, 2026-11-30): "I need a better way of position each element
for each slide (presenter, clips, picture, slide content) ... upper left, middle
left, lower left, upper right, middle right, lower right, full left half, full
right half, full screen, middle left tall, middle right tall." And the article.

Each part of a slide goes in one of 11 spots, all on one slide if wanted. The
presenter fills hers (a small or tall one floats on top); a clip, a picture, an
article and the slide itself show whole, as large as fits. On Auto the slide
takes the room the other parts leave.

No network, no model. Chrome draws the page and the dialog.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_spots.py
"""
from __future__ import annotations

import asyncio
import base64
import io
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="spots-settings-")) / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="spots-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import explainer_articles as xa  # noqa: E402

WORDS = ("Here is the claim about agents and the scores they get on the board today "
         "then the test shows what really happens when you run them on your own work "
         "and last the numbers tell us which one to pick for the job").split()
RAW = ('<section id="s01" data-at="Here is the claim" data-kind="slide"><div class="kicker">The claim</div>'
       '<h1 class="h1" style="position:absolute;left:140px;top:300px">Agents score high</h1>'
       '<div class="card" style="position:absolute;left:140px;top:560px;width:1640px;height:300px"></div></section>\n'
       '<section id="s02" data-at="then the test shows" data-kind="slide"><h1 class="h1">The test</h1></section>\n'
       '<section id="s03" data-at="and last the numbers" data-kind="slide"><h1 class="h1">The numbers</h1></section>')
SHOTS = Path(os.environ.get("XV_SPOTS_SHOTS") or tempfile.mkdtemp(prefix="spots-shots-"))


def png(w: int, h: int, color=(40, 120, 220)) -> bytes:
    from PIL import Image, ImageDraw
    im = Image.new("RGB", (w, h), color)
    d = ImageDraw.Draw(im)
    for i in range(0, w, max(8, w // 12)):
        d.rectangle([i, 0, i + max(4, w // 24), h], fill=(245, 200, 60))
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def make_project(folder: Path, title: str):
    words, t = [], 0.0
    for w in WORDS:
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3
    folder.mkdir(parents=True, exist_ok=True)
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.data.update(title=title, audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(RAW), "build", "first")
    return p


def check_geometry() -> None:
    B = xv.SPOT_BOXES
    assert set(B) == set(xv.SPOT_LABELS) and len(B) == 13       # the eleven spots, 🎦 the movie screen and 📺 the living room TV (2026-12-04)
    for side, x in (("left", 56), ("right", 1320)):
        col = [B[f"{r}-{side}"] for r in ("upper", "middle", "lower")]
        assert all(b[0] == x and b[2:] == [544, 306] for b in col), col
        assert col[0][1] == 56 and col[2][1] + 306 == 1024 and col[0][1] + 306 < col[1][1] and col[1][1] + 306 < col[2][1]
        assert B[f"{side}-tall"] == [x, 56, 544, 968], "a tall spot is the column whole"
    assert B["left-half"] == [0, 0, 960, 1080] and B["right-half"] == [960, 0, 960, 1080] and B["full"] == [0, 0, 1920, 1080]
    # A clip in a half is where the older left / right panes were; older places are unchanged.
    assert xv.spot_fit("left-half", 1920, 1080) == xv.clip_panes()["left"]
    assert xv.spot_fit("right-half", 1920, 1080) == xv.clip_panes()["right"]
    for old in ("left", "right", "left-small", "right-upper", "center-large"):
        assert xv.clip_pane(old) == xv.clip_panes()[old], old
    assert xv.clip_pane("full") is None and xv.clip_pane("laptop") is None
    # A clip fills a tall or a half spot (user, 2026-12-03: "the window should be tall and the clip
    # will just zoom in to fill it"): the pane is the spot whole, whatever the clip's shape; a half
    # runs to the frame's edges. A small spot still takes the clip's own shape.
    assert xv.clip_pane("left-tall", 1080, 1920) == [56, 56, 544, 968]
    assert xv.clip_pane("right-tall", 1920, 1080) == [1320, 56, 544, 968]
    assert xv.clip_pane("right-half", 1920, 1080) == [960, 0, 960, 1080] and xv.clip_pane("left-half") == [0, 0, 960, 1080]
    assert xv.clip_pane("upper-right", 1080, 1920)[3] == 306 and xv.clip_pane("upper-right", 1080, 1920)[2] < 200
    # The presenter: every spot is a layout; small and tall ones float on top, rounded.
    for s in xv.SPOTS:
        L = xv.HOST_LAYOUTS[s]
        assert [L["x"], L["y"], L["w"], L["h"]] == B[s], s
        assert (L["r"] > 0) == (s in xv.SPOT_FLOATING) == (s in xv.HOST_TOP_LAYOUTS), s
    assert xv.split_layout("upper-left") == ("upper-left", "") and xv.split_layout("left-tall:laptop") == ("left-tall", "")
    assert "left-tall" in xv.HOST_FOCUS_LAYOUTS and "upper-left" not in xv.HOST_FOCUS_LAYOUTS
    assert set(xv.SPOTS) <= set(xv.YT_PLACES)
    # The slide beside the parts: the room between the two columns.
    assert xv.free_slide_pane([xv.spot_inner("left-tall")]) == [640, 196, 1224, 688]
    assert xv.free_slide_pane([xv.spot_inner("left-half")]) == xv.clip_panes()["right"]
    assert xv.free_slide_pane([[0, 0, 1920, 1080]]) is None
    print("ok    11 spots: three small windows and a tall one a side, two halves and full screen; "
          "a half is the older clip pane; every spot is a presenter layout and a clip place")


def check_arrangement() -> None:
    slides = [{"id": "s01", "host": "left-tall"}, {"id": "s02", "host": "left"}, {"id": "s03", "host": "upper-right"}]
    clips = [{"id": "c1", "slide": "s01", "status": "ready", "place": "upper-right", "width": 1920, "height": 1080},
             {"id": "c2", "slide": "s02", "status": "ready", "place": "left", "width": 1920, "height": 1080}]
    data = {"youtube": {"videos": [], "clips": clips},
            "pictures": {"s03": {"file": "x.png", "w": 1000, "h": 1500, "spot": "lower-left"}},
            "articles": [{"id": "a1", "slide": "s02", "spot": "right-tall", "width": 800, "height": 1200}]}
    arr = xv.arrangement(data, {"host_on": True, "slides": slides})
    # s01: presenter tall on the left, clip upper right: the slide between them.
    assert arr["slides"]["s01"] == [640, 360, 640, 360], arr["slides"]
    assert arr["hud"]["s01"] == ["left", "right"]
    # s02: the older left clip plus an article tall on the right leave under 480 px between them:
    # the slide stays full size (the panel then points out the overlap).
    assert xv.free_slide_pane([xv.clip_panes()["left"], xv.spot_fit("right-tall", 800, 1200)]) is None
    assert arr["slides"]["s02"] == "full"
    assert arr["articles"]["s02"] == {"spot": "right-tall", "box": xv.spot_fit("right-tall", 800, 1200)}
    # s03: a tall picture lower left, the presenter upper right.
    pic = next(x for x in arr["pictures"] if x["slide"] == "s03")
    assert pic["box"] == xv.spot_fit("lower-left", 1000, 1500) and pic["box"][3] == 306
    assert arr["hud"]["s03"] == ["right"]
    # Nothing in a spot: no entry, the older behaviour stands.
    arr2 = xv.arrangement({"youtube": {"clips": [clips[1]]}}, {"host_on": True, "slides": [{"id": "s02", "host": "left"}]})
    assert arr2["slides"] == {} and arr2["hud"] == {}
    # The user's own choice wins, including full size.
    data["slide_spots"] = {"s01": "right-half", "s03": "full", "s02": "nonsense"}
    arr3 = xv.arrangement(data, {"host_on": True, "slides": slides})
    assert arr3["slides"]["s01"] == xv.spot_fit("right-half", 1920, 1080) and arr3["slides"]["s03"] == "full"
    assert arr3["slides"]["s02"] == arr["slides"]["s02"], "an unknown spot is ignored (Auto)"
    # Without a presenter her spot does not count.
    arr4 = xv.arrangement({}, {"host_on": False, "slides": [{"id": "s01", "host": "left-tall"}]})
    assert arr4["slides"] == {}
    print("ok    Auto puts the slide in the room the spots leave (older places still count); "
          "your own slide spot wins; covered top corners hide their label")


def check_routes_and_page() -> None:
    import web_gui
    root = Path(tempfile.mkdtemp(prefix="spots-gui-"))
    title = "Spots test"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = make_project(root / "run" / "explainer" / pid, title)
    with p.lock:
        p.data["host"] = xv.planned_host()           # a planned presenter: the stand-in shows where she goes
        p.save()
    c = web_gui.app.test_client()

    def post(path, ok=True, **body):
        r = c.post(f"/api/explainer/{pid}/{path}", json={"title": title, **body})
        d = r.get_json()
        if ok:
            assert r.status_code == 200 and d["success"], (path, d)
        return r, d

    # The presenter in a spot (a new version, no Claude call).
    _r, d = post("layout", slide="s01", host="left-tall")
    assert next(m for m in d["slides"] if m["id"] == "s01")["host"] == "left-tall"
    # A clip in a spot.
    import test_video_slides as tv
    rec = tv.add_clip(xv.open_project(p.dir), seconds=3.0, cid="yc_spot1")
    r = c.post(f"/api/explainer/{pid}/youtube", json={"title": title, "action": "assign", "id": rec["id"], "slide": "s01"})
    assert r.status_code == 200 and r.get_json()["success"], r.get_json()
    r = c.post(f"/api/explainer/{pid}/youtube", json={"title": title, "action": "place", "id": rec["id"], "place": "upper-right"})
    assert r.status_code == 200 and r.get_json()["success"], r.get_json()
    # A picture straight into a spot: saved, no Claude call (no client is set up here).
    web_gui._get_anthropic_client = lambda timeout=None: (_ for _ in ()).throw(AssertionError("no Claude call"))
    r = c.post(f"/api/explainer/{pid}/picture", data={"title": title, "slide": "s02", "spot": "lower-left",
                                                      "file": (io.BytesIO(png(900, 1200)), "tall.png")},
               content_type="multipart/form-data")
    d = r.get_json()
    assert r.status_code == 200 and d["success"] and d["pictures"]["s02"]["spot"] == "lower-left", d
    _r, d = post("picture", slide="s02", action="spot", spot="middle-right")
    assert d["pictures"]["s02"]["spot"] == "middle-right"
    r, d = post("picture", ok=False, slide="s02", action="spot", spot="nowhere")
    assert r.status_code == 400
    # An article in a spot.
    q = xv.open_project(p.dir)
    item = xa.add_upload(q, png(800, 1100, (230, 230, 230)), "article.png", "upload")
    aid = (item or {}).get("id") or xa._items(xv.open_project(p.dir))[-1]["id"]
    xa.assign_article(xv.open_project(p.dir), aid, "s03", xv.open_project(p.dir).compile()["slides"])
    _r, d = post("article", action="spot", id=aid, spot="left-half")
    assert next(a for a in d["articles"] if a["id"] == aid)["spot"] == "left-half"
    # The slide itself.
    _r, d = post("slide-spot", slide="s03", spot="right-half")
    assert d["slide_spots"] == {"s03": "right-half"}
    r, _bad = post("slide-spot", ok=False, slide="s99", spot="full")
    assert r.status_code == 400
    arr = d["arrange"]
    assert arr["slides"]["s01"] == [640, 360, 640, 360] and arr["slides"]["s03"] == xv.spot_fit("right-half", 1920, 1080)
    assert arr["slides"]["s02"] == xv.free_slide_pane([xv.spot_fit("middle-right", 900, 1200)])
    assert d["spot_geom"]["boxes"]["left-tall"] == [56, 56, 544, 968]
    print("ok    routes: presenter, clip, picture (uploaded straight into a spot, no Claude), article and slide "
          "each take a spot; unknown spots and slides refused; the dialog gets the arrangement")
    page_checks(xv.open_project(p.dir))
    dialog_checks(web_gui, pid, title)


def page_checks(p) -> None:
    comp = p.compile()
    page = xv.write_page(p, comp, "render", "spots.html")
    if not xv.find_chrome():
        print("skip  page: no Chrome")
        return
    s01 = next(m for m in comp["slides"] if m["id"] == "s01")
    s02 = next(m for m in comp["slides"] if m["id"] == "s02")
    s03 = next(m for m in comp["slides"] if m["id"] == "s03")

    async def go():
        exe, hn = xv.find_chrome()
        out = {}
        async with xv._Chrome(exe, hn) as ch:
            await ch.open(page, 1.0)
            for m in (s01, s02, s03):
                t = (m["t0"] + m["t1"]) / 2
                png_ = await ch.frame(t)
                (SHOTS / f"{m['id']}.png").write_bytes(png_)
                out[m["id"]] = json.loads(await ch.evaluate("""JSON.stringify((() => {
                    const box = e => { if (!e) return null; const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(Math.round); };
                    const vis = e => e && getComputedStyle(e).display !== 'none' && getComputedStyle(e).visibility !== 'hidden';
                    const id = '%s', sec = document.getElementById(id);
                    const pic = Array.from(document.querySelectorAll('.spot-pic')).find(vis);
                    const art = document.querySelector('#article-layer');
                    const sheet = art && getComputedStyle(art).display !== 'none' ? art.querySelector('.sheet') : null;
                    const slidesTop = document.getElementById('slides').parentNode === document.getElementById('stage') ? document.getElementById('slides') : document.getElementById('slides').parentNode;
                    const ph = Array.from(document.querySelectorAll('#stage > div')).find(d => /Presenter/.test(d.textContent) && vis(d));
                    return {slide: box(sec), pic: vis(pic) ? box(pic) : null,
                            sheet: sheet ? [parseFloat(sheet.style.left), parseFloat(sheet.style.top), parseFloat(sheet.style.width), parseFloat(sheet.style.height)] : null,
                            hasArticle: sec.classList.contains('has-article'),
                            clip: slidesTop.style.clipPath || '', host: ph ? box(ph) : null, hostZ: ph ? ph.style.zIndex : '',
                            hud: document.getElementById('hud').className};
                })())""" % m["id"]))
        return out
    o = asyncio.run(go())
    close = lambda a, b, tol=3: a is not None and all(abs(x - y) <= tol for x, y in zip(a, b))  # noqa: E731
    # s01: the presenter's stand-in in the left tall spot, on top, the slide window cut for her;
    # the slide between her and the clip.
    a = o["s01"]
    assert close(a["host"], [56, 56, 544, 968]) and a["hostZ"] == "835", a
    assert a["clip"].startswith("path(evenodd") and "74 56 H 582" in " ".join(a["clip"].replace(",", " ").replace("M", "M ").replace("H", " H ").split()), a["clip"]
    assert close(a["slide"], [640, 360, 640, 360]), a
    assert "hide-left" in a["hud"] and "hide-right" in a["hud"], a["hud"]
    # s02: the picture whole in the middle right spot, framed (ring 4), the slide beside it.
    b = o["s02"]
    box = xv.spot_fit("middle-right", 900, 1200)
    assert close(b["pic"], [box[0] - 4, box[1] - 4, box[2] + 8, box[3] + 8]), (b, box)
    assert close(b["slide"], xv.free_slide_pane([box])), b
    # s03: the article whole in the left half, the slide in the right half (not hidden).
    c3 = o["s03"]
    abox = xv.spot_fit("left-half", 800, 1100)
    assert c3["sheet"] == abox and not c3["hasArticle"], c3
    assert close(c3["slide"], xv.spot_fit("right-half", 1920, 1080)), c3
    print(f"ok    page: presenter tall on the left (on top), picture and article whole in their spots, each slide "
          f"shrunk beside them; shots in {SHOTS}")


def dialog_checks(web_gui, pid: str, title: str) -> None:
    """The real dialog: 📐 Arrange opens a slide's spots; a click moves a part (saved by the server)."""
    if not xv.find_chrome():
        print("skip  dialog: no Chrome")
        return
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/"

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Emulation.setDeviceMetricsOverride", {"width": 1500, "height": 1000, "deviceScaleFactor": 1, "mobile": False}, page=True)
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": url}, page=True)
            for _ in range(200):
                if await ch.evaluate("document.readyState === 'complete' && typeof _xvRenderSlides === 'function'"):
                    break
                await asyncio.sleep(0.1)
            await ch.evaluate(f"""(async () => {{
                _xv.pid = {json.dumps(pid)}; _xv.title = {json.dumps(title)};
                document.getElementById('explainerModal').style.display = 'flex';
                const st = await (await fetch('/api/explainer/' + _xv.pid + '?title=' + encodeURIComponent(_xv.title))).json();
                _xv.state = st; _xvRenderSlides(); xvArrangeOpen('s01');
                let e = document.getElementById('xvSlideList');           // its tab is shown (for the picture)
                while (e) {{ if (getComputedStyle(e).display === 'none') e.style.display = 'block'; e = e.parentElement; }}
                return true; }})()""", await_promise=True)
            await asyncio.sleep(0.3)
            first = json.loads(await ch.evaluate("""JSON.stringify((() => {
                const panel = document.querySelector('.xv-arr');
                const rows = Array.from(document.querySelectorAll('.xv-arr .xv-arr-name')).map(e => e.textContent.trim());
                const on = Array.from(document.querySelectorAll('.xv-arr .xv-spot.on')).map(b => b.getAttribute('onclick').match(/'(\\w+)'/)[1] + ':' + b.dataset.v);
                return {panel: !!panel, rows: rows, on: on, cell: !!document.querySelector('.xv-arr-btn.on'),
                        map: document.querySelectorAll('.xv-arr-map svg rect').length};
            })())"""))
            # Move the slide itself to the right half and the clip to the lower right.
            await ch.evaluate("""document.querySelector(".xv-arr .xv-spot[onclick*=\\"'slide'\\"][data-v='right-half']").click()""")
            for _ in range(50):
                if await ch.evaluate("((_xv.state || {}).slide_spots || {}).s01 === 'right-half'"):
                    break
                await asyncio.sleep(0.1)
            await ch.evaluate("""document.querySelector(".xv-arr .xv-spot[onclick*=\\"'clip'\\"][data-v='lower-right']").click()""")
            for _ in range(50):
                if await ch.evaluate("_xvYtClips().some(c => c.slide === 's01' && c.place === 'lower-right')"):
                    break
                await asyncio.sleep(0.1)
            await asyncio.sleep(0.3)
            after = json.loads(await ch.evaluate("""JSON.stringify({spot: (_xv.state.slide_spots || {}).s01,
                place: (_xvYtClips().find(c => c.slide === 's01') || {}).place, open: _xv.arrangeOpen,
                clash: (document.querySelector('.xv-arr-clash') || {}).textContent || '',
                on: Array.from(document.querySelectorAll('.xv-arr .xv-spot.on')).map(b => b.getAttribute('onclick').match(/'(\\w+)'/)[1] + ':' + b.dataset.v)})"""))
            el = await ch.evaluate("(() => { const e = document.querySelector('.xv-slide[data-id=\"s01\"]'); e.scrollIntoView({block: 'start'}); const r = e.getBoundingClientRect(); return [r.left + scrollX, r.top + scrollY, r.width, r.height]; })()")
            await asyncio.sleep(0.2)
            shot = await ch.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True,
                                                            "clip": {"x": el[0], "y": el[1], "width": el[2], "height": el[3], "scale": 1}}, page=True)
            (SHOTS / "arrange_panel.png").write_bytes(base64.b64decode(shot["data"]))
            return first, after
    try:
        first, after = asyncio.run(go())
    finally:
        srv.shutdown()
    assert first["panel"] and first["cell"] and first["map"] >= 4, first
    assert [r.split(" ", 1)[-1] for r in first["rows"]] == ["Presenter", "Clip", "Picture", "Slide"], first["rows"]     # (the properties card shows them without icons)
    assert "host:left-tall" in first["on"] and "clip:upper-right" in first["on"] and "slide:" in first["on"], first["on"]
    assert after["spot"] == "right-half" and after["place"] == "lower-right" and after["open"] == "s01", after
    assert "slide:right-half" in after["on"] and "clip:lower-right" in after["on"], after["on"]
    assert "overlap" in after["clash"], "the clip in the right half's corner overlaps the slide there"
    print("ok    dialog: 📐 Arrange shows the slide's parts in place; a click moves the slide and the clip "
          "(saved, the panel stays open, an overlap is pointed out)")


def check_sources() -> None:
    html = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert "function _xvArrangePanel(" in html and "📐 Arrange" in html and "_xvApi('/slide-spot')" in html
    assert "_xvShownPictures(s)" in html and "function _xvLayoutCheck(" in html
    for rel in ("explainer_video.py", "explainer_articles.py", "web_gui.py", "templates/index.html",
                "static/explainer/runtime.js", "static/explainer/design.css"):
        for app in APPS[1:]:
            assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / app / rel).read_bytes(), (app, rel)
    print("ok    the container copy matches")


def check_map_names() -> None:
    """The scene editor's map: two parts in the same place have their names one under the other (user,
    2026-12-04: "the scene editor has two labels on top of each other": "Presenter" lay on "Slide")."""
    import shutil
    import subprocess
    src = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    a, b = src.index("        function _xvArrangeMap(m, w) {"), src.index("        // One spot as a small frame with the spot filled.")
    assert "Names that would" in src[a:b] and "touch are set one under the other" in src[a:b]
    if not shutil.which("node"):
        print("skip  the editor map's names: no node")
        return
    js = """
const _XV_PART = { host: {color: '#a78bfa', name: 'Presenter'}, slide: {color: '#f5b83d', name: 'Slide'}, clip: {color: '#4c8dff', name: 'Clip'} };
let PARTS = [];
function _xvArrangeParts(m) { return PARTS; }
""" + src[a:b] + """
const names = svg => [...svg.matchAll(/<text x="([\\d.]+)" y="([\\d.]+)"[^>]*font-size="([\\d.]+)"[^>]*>([^<]+)</g)].map(q => [q[4], +q[1], +q[2], +q[3]]);
const out = {};
PARTS = [{part: 'slide', box: [0, 0, 1920, 1080]}, {part: 'host', box: [0, 0, 1920, 1080]}];
out.same = names(_xvArrangeMap({}, 300));
PARTS = [{part: 'slide', box: [0, 0, 960, 1080]}, {part: 'host', box: [960, 0, 960, 1080]}, {part: 'clip', box: [1320, 56, 544, 306]}];
out.apart = names(_xvArrangeMap({}, 300));
out.small = _xvArrangeMap({}, 50).includes('<text');
console.log(JSON.stringify(out));
"""
    got = json.loads(subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60).stdout)
    (n1, x1, y1, f1), (n2, x2, y2, f2) = got["same"]
    assert {n1, n2} == {"Slide", "Presenter"} and x1 == x2 == 960 and abs(y2 - y1) >= max(f1, f2), ("one under the other", got["same"])
    assert abs((y1 + y2) / 2 - (540 + 0.35 * f1)) < 4, ("around the middle they share", got["same"])
    apart = {n: (x, y) for n, x, y, _f in got["apart"]}
    assert apart["Slide"][0] == 480 and apart["Presenter"][0] == 1440 and apart["Clip"][1] < 300, ("names apart stay in their own boxes", apart)
    assert got["small"] is False, "the small map on a row has no names"
    print("ok    the editor's map: names of parts in the same place stand one under the other; others stay in their boxes")


if __name__ == "__main__":
    check_geometry()
    check_arrangement()
    check_routes_and_page()
    check_sources()
    check_map_names()
    print("PASS  spots")
