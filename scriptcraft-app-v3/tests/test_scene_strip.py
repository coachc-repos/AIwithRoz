"""🎞 The filmstrip under the viewer and the scene properties (user, 2026-12-08: "give me a scene gallery with
smaller thumbnail for each scene with a thumbnail image of the beginning of that scene where I can see scenes
as thumbnails that I can arrange, hide, etc much easier so do it more like a timeline right below the viewer
and have a properties window on the right where the original scene settings show as I select each thumbnail";
"be sure when I click on the timeline it selected the scene or when I select the scene it goes to that spot in
the timeline in the viewer").

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_scene_strip.py
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="scene-strip-"))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", str(_TMP / "channel"))
(_TMP / "out").mkdir()
(_TMP / "settings.json").write_text(json.dumps({"output_dir": str(_TMP / "out")}), encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_thumbs as th  # noqa: E402
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

TITLE = "Scene strip test"
CLIP = "yc_strip1"


SAID = ("In November Microsoft failed in several countries. No AI was involved at all. Forrester predicts a global "
        "outage next year. The bug comes from code written by AI. Testing cannot keep pace with that code. "
        "So here is what you can do.")
RAW = "\n".join(f'<section id="s0{k}" data-at="{at}" data-kind="slide"><h1 class="h1">{h}</h1></section>' for k, (at, h) in enumerate((
    ("In November Microsoft", "November"), ("No AI was", "No AI"), ("Forrester predicts a", "Prediction"),
    ("The bug comes", "A bug"), ("Testing cannot keep", "Testing"), ("So here is", "What to do")), 1))


def make(web_gui) -> tuple:
    root = _TMP / "gui"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    folder = root / "run" / "explainer" / pid
    words, t = [], 0.0
    for w in SAID.split():
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3 + (0.25 if w.endswith(".") else 0)
    folder.mkdir(parents=True)
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.data.update(title=TITLE, audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(RAW), "build", "first")
    tv.add_clip(xv.open_project(p.dir), seconds=3.0, cid=CLIP)
    known = {m["id"] for m in xv.open_project(p.dir).compile()["slides"]}
    vid = xv.insert_add(xv.open_project(p.dir), xv.INSERT_START, CLIP, known=known)["id"]
    return pid, p.dir, vid


def check_thumbs(web_gui, pid: str, pdir: Path, vid: str) -> None:
    p = xv.open_project(pdir)
    slides = p.compile()["slides"]
    ids = [m["id"] for m in slides]
    assert all(m["t0"] < th.thumb_time(m) < m["t1"] and th.thumb_time(m) - m["t0"] <= th.THUMB_LEAD for m in slides)
    # What a thumbnail shows, never when: moving the video slide or hiding a scene leaves the others' signatures.
    before = th.signatures(p, p.compile())
    assert set(before) == set(ids) and len(set(before.values())) == len(ids), before
    targets = [t["after"] for t in xv.insert_targets(p)]
    assert len(targets) >= 2, targets
    xv.insert_move_to(p, vid, targets[-1])
    moved = th.signatures(p, p.compile())
    assert [m["id"] for m in p.compile()["slides"]] != ids, "the video slide moved"
    assert moved == before, {k: (before[k], moved[k]) for k in before if before[k] != moved[k]}
    xv.insert_move_to(p, vid, targets[0])
    xv.yt_set_zoom(p, CLIP, zoom=2.0)
    zoomed = th.signatures(p, p.compile())
    assert [k for k in before if before[k] != zoomed[k]] == [vid], "only the video slide's picture changes with its zoom"
    # 🗑 Delete: out of the video like a hidden scene, kept to put back; never the last scene, never a video slide.
    narr = [m["id"] for m in p.compile()["slides"] if not m.get("insert")]
    assert xv.set_slides_deleted(p, [narr[1]]) == [narr[1]] and xv.hidden_slides_of(p.data) == [narr[1]]
    st = web_gui._xv_state(p)
    assert [g["id"] for g in st["deleted"]] == [narr[1]] and st["hidden"] == [narr[1]] and len(st["hidden_ranges"]) == 1
    assert next(m for m in st["slides"] if m["id"] == narr[1])["deleted"] is True
    for bad in ([vid], ["nope"], narr):
        try:
            xv.set_slides_deleted(p, bad)
            raise AssertionError(f"deleting {bad} must be refused")
        except ValueError:
            pass
    r = web_gui.app.test_client().post(f"/api/explainer/{pid}/delete", json={"title": TITLE, "slides": [narr[1]], "deleted": False}).get_json()
    assert r["success"] and r["deleted"] == [] and r["hidden"] == [], (r.get("deleted"), r.get("hidden"))
    if not xv.find_chrome():
        assert th.state(p)["pending"] == 0 and not th.state(p)["chrome"]
        print("skip  thumbnails: no Chrome (the strip shows plain tiles)")
        return
    # Nothing is drawn while a job runs for the video.
    keep = xv.job_status
    xv.job_status = lambda _pid: {"status": "running"}
    try:
        st = th.state(p)
        assert st["waiting"] and not st["working"] and st["pending"] == len(ids), st
    finally:
        xv.job_status = keep
    st = th.state(p, start=False)
    assert st["pending"] == len(ids) and all(not v["have"] and not v["ready"] for v in st["thumbs"].values()), st
    th._work(p, {"thread": None, "error": "", "failed": {}, "made": 0})
    st = th.state(p, start=False)
    assert st["pending"] == 0 and all(v["ready"] and v["have"] for v in st["thumbs"].values()), st
    from PIL import Image
    c = web_gui.app.test_client()
    got = c.get(f"/api/explainer/{pid}/thumbs?title={TITLE}").get_json()
    assert got["success"] and got["pending"] == 0 and set(got["thumbs"]) == set(ids), got
    sizes = set()
    for sid in ids:
        r = c.get(f"/api/explainer/{pid}/thumb?title={TITLE}&id={sid}&v={got['thumbs'][sid]['have']}")
        assert r.status_code == 200 and r.mimetype == "image/jpeg" and "max-age" in r.headers.get("Cache-Control", ""), sid
        im = Image.open(io.BytesIO(r.data))
        sizes.add(im.size)
        assert im.convert("L").getextrema()[1] > 40, f"{sid}: the picture is not blank"
    assert sizes == {(th.THUMB_W, th.THUMB_H)}, sizes
    assert c.get(f"/api/explainer/{pid}/thumb?title={TITLE}&id=../project").status_code == 404
    assert c.get(f"/api/explainer/{pid}/thumb?title={TITLE}&id=nope").status_code == 404
    # One scene changes: only its picture is drawn again, and the old one stays up until then.
    xv.yt_set_zoom(p, CLIP, zoom=1.5)
    st = th.state(p, start=False)
    assert st["pending"] == 1 and st["thumbs"][vid]["have"] and not st["thumbs"][vid]["ready"], st
    print(f"ok    {len(ids)} thumbnails ({th.THUMB_W}×{th.THUMB_H}), kept until a scene's own picture changes; "
          "none drawn while a job runs")


def check_page(web_gui, pid: str, pdir: Path, vid: str) -> None:
    if not xv.find_chrome():
        print("skip  page: no Chrome")
        return
    p = xv.open_project(pdir)
    th._work(p, {"thread": None, "error": "", "failed": {}, "made": 0})
    slides = p.compile()["slides"]
    ids = [m["id"] for m in slides]
    narr = [m["id"] for m in slides if not m.get("insert")]
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    out = {}

    async def wait_for(ch, expr: str, tries: int = 200, pause: float = 0.1):
        for _ in range(tries):
            if await ch.evaluate(expr):
                return True
            await asyncio.sleep(pause)
        raise AssertionError("waited for: " + expr)

    async def snap(ch) -> dict:
        return json.loads(await ch.evaluate("""JSON.stringify({
            sel: [...document.querySelectorAll('#xvStrip .xv-th.sel')].map(n => n.dataset.id),
            cur: [...document.querySelectorAll('#xvStrip .xv-th.cur')].map(n => n.dataset.id),
            ticks: [...document.querySelectorAll('#xvStrip .xv-th.tick')].map(n => n.dataset.id),
            hid: [...document.querySelectorAll('#xvStrip .xv-th.hid')].map(n => n.dataset.id),
            rows: [...document.querySelectorAll('#xvSlideList .xv-slide[data-id]')].map(n => n.dataset.id),
            head: document.getElementById('xvSceneHead').textContent, at: (_xvSlideAt(_xv.t) || {}).id, t: _xv.t,
            tab: (document.querySelector('#explainerModal .xv-tab.on') || {dataset: {}}).dataset.pane,
            order: (_xv.state.slides || []).map(m => m.id)})"""))

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Emulation.setDeviceMetricsOverride", {"width": 1500, "height": 1000, "deviceScaleFactor": 1,
                                                                 "mobile": False}, page=True)
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            await wait_for(ch, "document.readyState === 'complete' && typeof _xvRenderSlides === 'function'")
            await ch.evaluate(f"""(async () => {{
                document.getElementById('explainerModal').style.display = 'flex';
                _xv.pid = {json.dumps(pid)}; _xv.title = {json.dumps(TITLE)};
                _xvShow('work');
                await xvRefresh();
                return true; }})()""", await_promise=True)
            await wait_for(ch, "_xv.dur > 0 && document.querySelectorAll('#xvStrip .xv-th img').length === " + str(len(ids)))
            await wait_for(ch, "[...document.querySelectorAll('#xvStrip .xv-th img')].every(i => i.complete && i.naturalWidth === 320)")
            out["start"] = await snap(ch)
            out["strip"] = json.loads(await ch.evaluate("""JSON.stringify((() => {
                const el = document.getElementById('xvStrip'), fr = document.getElementById('xvFrame').getBoundingClientRect(), r = el.getBoundingClientRect();
                return {ids: [...el.querySelectorAll('.xv-th')].map(n => n.dataset.id), under: r.top >= fr.bottom, shown: r.height > 60 && r.width > 300,
                        mov: [...el.querySelectorAll('.xv-th.mov[draggable=true]')].map(n => n.dataset.id),
                        tile: el.querySelector('.xv-th .im').getBoundingClientRect().width}; })())"""))
            # A real click on a thumbnail: the scene is selected, the viewer goes to it, its settings show.
            target = narr[2]
            box = json.loads(await ch.evaluate(f"""JSON.stringify((() => {{ const n = document.querySelector('#xvStrip .xv-th[data-id="{target}"] .im');
                n.scrollIntoView({{inline: 'center', block: 'nearest'}}); const b = n.getBoundingClientRect(); return [b.left + b.width / 2, b.top + b.height / 2 + 10]; }})())"""))
            for kind in ("mousePressed", "mouseReleased"):
                await ch.call("Input.dispatchMouseEvent", {"type": kind, "x": box[0], "y": box[1], "button": "left",
                                                           "buttons": 1 if kind == "mousePressed" else 0, "clickCount": 1}, page=True)
            await asyncio.sleep(0.3)
            out["clicked"] = await snap(ch)
            # A click on the timeline (the seek bar): the scene there becomes the selected one.
            m4 = next(m for m in slides if m["id"] == narr[4])
            bar = json.loads(await ch.evaluate("JSON.stringify((() => { const b = document.getElementById('xvSeek').getBoundingClientRect(); return [b.left, b.top + b.height / 2, b.width, ..._xvSeekRange()]; })())"))
            x = bar[0] + ((m4["t0"] + m4["t1"]) / 2 - bar[3]) / (bar[4] - bar[3]) * bar[2]
            for kind in ("mousePressed", "mouseReleased"):
                await ch.call("Input.dispatchMouseEvent", {"type": kind, "x": x, "y": bar[1], "button": "left",
                                                           "buttons": 1 if kind == "mousePressed" else 0, "clickCount": 1}, page=True)
            await asyncio.sleep(0.3)
            out["seeked"] = await snap(ch)
            # ◀ in the properties head, then the keys on the strip.
            await ch.evaluate("xvSceneStep(-1)")
            out["stepped"] = await snap(ch)
            # While it plays the properties stay; paused, the scene on screen is the selected one.
            await ch.evaluate(f"(() => {{ _xv.playing = true; xvSeek({(slides[1]['t0'] + slides[1]['t1']) / 2}); return true; }})()")
            out["playing"] = await snap(ch)
            await ch.evaluate("(() => { xvPause(); return true; })()")
            out["paused"] = await snap(ch)
            # Shift+click ticks a range; 🙈 Hide takes the ticked scenes out, 👁 Show brings them back.
            await ch.evaluate(f"(() => {{ _xvSelect('{narr[1]}'); xvStripClick({{shiftKey: true}}, '{narr[3]}'); return true; }})()")
            out["ticked"] = await snap(ch)
            await ch.evaluate("xvStripHide(true)", await_promise=True)
            out["hidden"] = await snap(ch)
            await ch.evaluate("(async () => { await xvStripHide(false); xvSelectNone(); return true; })()", await_promise=True)
            out["shown"] = await snap(ch)
            # One scene's own 🙈 button on its thumbnail.
            await ch.evaluate(f"""(() => {{ document.querySelector('#xvStrip .xv-th[data-id="{narr[2]}"] .hb').click(); return true; }})()""")
            await wait_for(ch, f"((_xv.state.slides || []).find(m => m.id === '{narr[2]}') || {{}}).hidden === true")
            out["one_hidden"] = await snap(ch)
            await ch.evaluate(f"xvHideSlide('{narr[2]}', false)", await_promise=True)
            # Drag the video slide (it starts the video) and drop it on the right half of a later scene.
            out["after_rule"] = json.loads(await ch.evaluate(f"""JSON.stringify([
                _xvStripAfter(_xv.state.slides, '{narr[0]}', false, '{vid}'), _xvStripAfter(_xv.state.slides, '{narr[0]}', true, '{vid}'),
                _xvStripAfter(_xv.state.slides, '{vid}', true, '{vid}'), _xvStripAfter(_xv.state.slides, '{narr[3]}', false, '{vid}')])"""))
            last = narr[-1]
            await ch.evaluate(f"""(async () => {{
                const it = document.querySelector('#xvStrip .xv-th[data-id="{last}"]'); it.scrollIntoView({{inline: 'center'}});
                const r = it.getBoundingClientRect();
                const ev = {{target: it, clientX: r.right - 4, preventDefault() {{}}, dataTransfer: {{setData() {{}}}}}};
                xvStripDragStart(ev, '{vid}'); xvStripDragOver(ev);
                window.__mark = it.classList.contains('dropR');
                xvStripDrop(ev);
                return true; }})()""", await_promise=True)
            await wait_for(ch, f"(_xv.state.slides || []).map(m => m.id).indexOf('{vid}') > 0")
            await asyncio.sleep(0.3)
            out["dropped"] = await snap(ch)
            out["mark"] = await ch.evaluate("window.__mark")
            # 🗑 Delete: a scene of the narration leaves the strip and the video; the list above the strip puts it back.
            await ch.evaluate(f"(async () => {{ window.confirm = () => true; _xvSelect('{narr[4]}'); await xvStripDelete(); return true; }})()", await_promise=True)
            out["deleted"] = await snap(ch)
            out["deleted_state"] = json.loads(await ch.evaluate("JSON.stringify({gone: (_xv.state.deleted || []).map(g => g.id), ranges: (_xv.state.hidden_ranges || []).length, menu: document.getElementById('xvStripGone').options.length, strip: [...document.querySelectorAll('#xvStrip .xv-th')].map(n => n.dataset.id)})"))
            await ch.evaluate(f"xvStripRestore('{narr[4]}')", await_promise=True)
            out["restored"] = json.loads(await ch.evaluate("JSON.stringify({gone: (_xv.state.deleted || []).length, hid: _xv.state.hidden || [], strip: [...document.querySelectorAll('#xvStrip .xv-th')].map(n => n.dataset.id).length})"))
            # A deleted video slide is removed.
            await ch.evaluate(f"(async () => {{ await xvStripDelete(['{vid}']); return true; }})()", await_promise=True)
            await wait_for(ch, f"(_xv.state.slides || []).every(m => m.id !== '{vid}')")
            out["no_video"] = await snap(ch)
            await ch.evaluate("(async () => { await xvUndo(false); return true; })()", await_promise=True)
            await wait_for(ch, f"(_xv.state.slides || []).some(m => m.id === '{vid}')")
            await ch.evaluate(f"(() => {{ _xvSelect('{vid}'); xvGoSlide('{vid}'); return true; }})()")
            # ☰ All scenes: the long list is still there.
            await ch.evaluate("(() => { xvSceneMode(true); return true; })()")
            out["list"] = await snap(ch)
            await ch.evaluate("(() => { xvSceneMode(false); return true; })()")
            out["one"] = await snap(ch)

    asyncio.run(go())
    srv.shutdown()
    s = out["strip"]
    assert s["ids"] == ids and s["under"] and s["shown"] and s["mov"] == [vid] and s["tile"] < 140, s
    assert out["start"]["sel"] == [ids[0]] and out["start"]["rows"] == [ids[0]], out["start"]
    c = out["clicked"]
    assert c["sel"] == [narr[2]] and c["at"] == narr[2] and c["rows"] == [narr[2]] and c["tab"] == "slides", c
    assert "Scene properties" in c["head"] and narr[2] in c["head"], c["head"]
    k = out["seeked"]
    assert k["at"] == narr[4] and k["sel"] == [narr[4]] and k["rows"] == [narr[4]], k
    st = out["stepped"]
    assert st["sel"] == [narr[3]] and st["at"] == narr[3] and st["rows"] == [narr[3]], st
    assert out["playing"]["sel"] == [narr[3]] and out["playing"]["cur"] == [ids[1]] and out["playing"]["rows"] == [narr[3]], out["playing"]
    assert out["paused"]["sel"] == [ids[1]] and out["paused"]["rows"] == [ids[1]], out["paused"]
    assert out["ticked"]["ticks"] == narr[1:4], out["ticked"]
    assert out["hidden"]["hid"] == narr[1:4], out["hidden"]
    assert out["shown"]["hid"] == [] and out["shown"]["ticks"] == [], out["shown"]
    assert out["one_hidden"]["hid"] == [narr[2]], out["one_hidden"]
    assert out["after_rule"] == ["@start", narr[0], "@start", narr[2]], out["after_rule"]
    d = out["dropped"]
    assert out["mark"] is True and d["order"][0] != vid and d["order"].index(vid) > d["order"].index(narr[2]), d
    assert d["sel"] == [vid] and d["at"] == vid and d["rows"] == [vid], d
    g = out["deleted_state"]
    assert g["gone"] == [narr[4]] and narr[4] not in g["strip"] and len(g["strip"]) == len(ids) - 1 and g["ranges"] == 1 and g["menu"] == 2, g
    assert out["deleted"]["sel"] == [narr[5]] and out["deleted"]["at"] == narr[5], out["deleted"]
    assert out["restored"] == {"gone": 0, "hid": [], "strip": len(ids)}, out["restored"]
    assert vid not in out["no_video"]["order"], out["no_video"]
    assert [r for r in out["list"]["rows"]] == d["order"] and "All scenes" in out["list"]["head"], out["list"]
    assert out["one"]["rows"] == [vid], out["one"]
    print("ok    the strip is under the viewer; a click on a thumbnail or on the timeline selects the scene, moves "
          "the viewer and shows its settings; ticks hide and show; a dragged video slide moves")


def check_sync() -> None:
    for name in ("templates/index.html", "web_gui.py", "explainer_thumbs.py"):
        a, b = (ROOT / APPS[0] / name).read_bytes(), (ROOT / APPS[1] / name).read_bytes()
        assert a == b, f"{name} differs between the two apps"
    print("ok    both apps have the same page, routes and thumbnail maker")


if __name__ == "__main__":
    import web_gui
    pid, pdir, vid = make(web_gui)
    check_thumbs(web_gui, pid, pdir, vid)
    check_page(web_gui, pid, pdir, vid)
    check_sync()
    print("PASS  🎞 scene filmstrip: thumbnails, select, hide, move, properties")
