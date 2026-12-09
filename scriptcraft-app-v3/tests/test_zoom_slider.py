"""🔍 The zoom slider (user, 2026-12-08: "I need a more custom zoom (slider) for the very first video clip
(first scene)"). Any zoom from 0.5× to 3.5× by hundredths; − and + go 0.05× at a time. The preview shows the
new zoom while the slider moves (a message to the preview page, which does not load again) and the zoom is
saved once, when the slider is let go.

The project is shaped like the user's: a tall phone video (9:16) on the 📺 living room TV in a video slide at
the very beginning, and a wide clip filling its pane on a later slide (a clip called "Demo" plays in the
drawn demo window, which it fills).

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_zoom_slider.py
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="zoom-slider-"))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", str(_TMP / "channel"))
(_TMP / "out").mkdir()
(_TMP / "settings.json").write_text(json.dumps({"output_dir": str(_TMP / "out")}), encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_clipscene as xc  # noqa: E402
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

TITLE = "Zoom slider test"
TALL, WIDE = "yc_tall1", "yc_wide1"


def portrait_clip(p, cid: str = TALL, seconds: float = 4.0) -> dict:
    """A tall phone video (9:16), like the user's first clip (720×1280), only smaller."""
    rel = f"working/media/{cid}.mp4"
    (p.dir / "working" / "media").mkdir(parents=True, exist_ok=True)
    tv.ffmpeg("-f", "lavfi", "-i", f"testsrc2=size=180x320:rate=30:duration={seconds}",
              "-c:v", "libx264", "-pix_fmt", "yuv420p", str(p.dir / rel))
    rec = {"id": cid, "video": "yt_tall", "label": "The office", "file": rel, "start": 0, "end": seconds,
           "seconds": seconds, "width": 180, "height": 320, "has_audio": False, "audio": "mute",
           "slide": "", "status": "ready"}
    with p.lock:
        bundle = xv.load_youtube(p.data)
        bundle["clips"].append(rec)
        p.data["youtube"] = bundle
        p.save()
    return rec


def make(web_gui) -> tuple:
    root = _TMP / "gui"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, TITLE)
    portrait_clip(xv.open_project(p.dir))
    tv.add_clip(xv.open_project(p.dir), seconds=3.0, cid=WIDE)
    known = {m["id"] for m in xv.open_project(p.dir).compile()["slides"]}
    vid = xv.insert_add(xv.open_project(p.dir), xv.INSERT_START, TALL, known=known)["id"]
    xc.set_video_place(xv.open_project(p.dir), vid, "tv")
    xv.yt_assign(xv.open_project(p.dir), WIDE, "s02", known=known)
    xv.yt_set_place(xv.open_project(p.dir), WIDE, "right-half")
    xv.yt_set_zoom(xv.open_project(p.dir), TALL, zoom=2.5)
    xv.yt_set_zoom(xv.open_project(p.dir), WIDE, zoom=1.5)     # set by hand: back at 1× the page loads again
    return pid, p.dir, vid


def saved(pdir: Path, cid: str) -> dict:
    return next(c for c in xv.load_youtube(xv.open_project(pdir).data)["clips"] if c["id"] == cid)


def check_payloads(web_gui, pid: str, pdir: Path, vid: str) -> None:
    p = xv.open_project(pdir)
    rows = {r["id"]: r for r in xv.preview_clip_payloads(p, p.compile(), lambda rel: rel)}
    # The video slide's entry has the slide's id; cid is the clip, so the slider finds it.
    assert rows[vid]["cid"] == TALL and rows[vid]["place"] == "tv" and rows[vid]["fill"] is False, rows[vid]
    assert rows[vid]["follow"] is False and rows[vid]["zoom"] == 2.5, rows[vid]
    assert rows[WIDE]["cid"] == WIDE and rows[WIDE]["fill"] is True and len(rows[WIDE]["fit"]) == 4, rows[WIDE]
    assert all(c["passages"] == 0 for c in xv.yt_public(p)["clips"])
    page = web_gui.app.test_client().get(f"/api/explainer/{pid}/preview?title={TITLE}").get_data(as_text=True)
    assert f'"cid": "{TALL}"' in page and '"follow": false' in page, "the page gets cid and follow"
    print("ok    each clip in the preview knows its clip (a video slide's too) and whether it plays a copy made for its spot")


def check_fill_math() -> None:
    """The page's own copy of the filled-pane layout gives the render's numbers (within 2 px of rounding)."""
    if not shutil.which("node"):
        print("skip  fill math: no node")
        return
    js = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    m = re.search(r"    function fillFit\(c, bw, bh, z, fx, fy\) \{.*?\n    \}\n", js, re.S)
    assert m, "fillFit is in runtime.js"
    cases = []
    for sw, sh in ((1920, 1080), (720, 1280), (1280, 720), (1000, 1000), (180, 320), (320, 180)):
        for bw, bh in ((960, 1080), (544, 968), (1440, 810), (884, 496), (1105, 1080)):
            for z in (0.5, 0.67, 0.8, 1.0, 1.01, 1.25, 1.37, 2.0, 3.16, 3.5):
                for fx, fy in ((0.5, 0.5), (0.25, 0.5), (0.5, 0.75), (0.1, 0.9), (1.0, 0.0)):
                    cases.append([sw, sh, bw, bh, z, fx, fy])
    prog = (m.group(0) + "const cases = " + json.dumps(cases) + ";\n"
            "console.log(JSON.stringify(cases.map(k => fillFit({w: k[0], h: k[1]}, k[2], k[3], k[4], k[5], k[6]))));\n")
    got = json.loads(subprocess.run(["node", "-e", prog], capture_output=True, text=True, check=True).stdout)
    worst = 0
    for k, rect in zip(cases, got):
        want = xv.clip_zoom_layout(k[0], k[1], k[2], k[3], k[4], (k[5], k[6]), True, None)["rect"]
        worst = max(worst, max(abs(a - b) for a, b in zip(rect, want)))
    assert worst <= 2, worst
    print(f"ok    a filled spot's picture moves live to the render's place ({len(cases)} cases, at most {worst} px apart)")


async def frame_eval(ch, expr: str):
    """Run `expr` in the preview iframe: its own target when Chrome runs it in a process of its own, else a
    frame of the page (an isolated world sees the same page)."""
    tg = await ch.call("Target.getTargets", {})
    ifr = [t for t in tg.get("targetInfos") or [] if t.get("type") == "iframe" and "/preview" in (t.get("url") or "")]
    if ifr:
        sid = (await ch.call("Target.attachToTarget", {"targetId": ifr[-1]["targetId"], "flatten": True}))["sessionId"]
        keep, ch.session = ch.session, sid
        try:
            r = await ch.call("Runtime.evaluate", {"expression": expr, "returnByValue": True}, page=True)
        finally:
            ch.session = keep
            await ch.call("Target.detachFromTarget", {"sessionId": sid})
    else:
        tree = await ch.call("Page.getFrameTree", {}, page=True)
        kids = [k["frame"] for k in tree["frameTree"].get("childFrames") or [] if "/preview" in k["frame"].get("url", "")]
        assert kids, "the preview frame is there"
        ctx = (await ch.call("Page.createIsolatedWorld", {"frameId": kids[-1]["id"], "worldName": "zoomtest"},
                             page=True))["executionContextId"]
        r = await ch.call("Runtime.evaluate", {"expression": expr, "contextId": ctx, "returnByValue": True}, page=True)
    return (r.get("result") or {}).get("value")


def clip_view_js(cid: str) -> str:
    """The clip's video in the preview: how it is drawn."""
    return ("JSON.stringify((() => { const v = [...document.querySelectorAll('video')].find(e => (e.getAttribute('src') || '')"
            ".indexOf(" + json.dumps(cid) + ") >= 0); if (!v) return null; const s = v.style; "
            "return {transform: s.transform, origin: s.transformOrigin, rect: [s.left, s.top, s.width, s.height], "
            "shown: v.parentElement.style.visibility !== 'hidden', "
            "opacity: +(+getComputedStyle(v.parentElement).opacity).toFixed(3)}; })())")


def check_dialog(web_gui, pid: str, pdir: Path, vid: str) -> None:
    if not xv.find_chrome():
        print("skip  dialog: no Chrome")
        return
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}/"
    out = {}

    async def wait_for(ch, expr: str, tries: int = 150, pause: float = 0.1):
        for _ in range(tries):
            if await ch.evaluate(expr):
                return True
            await asyncio.sleep(pause)
        raise AssertionError("waited for: " + expr)

    async def view(ch, cid: str) -> dict:
        return json.loads(await frame_eval(ch, clip_view_js(cid)) or "null") or {}

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Emulation.setDeviceMetricsOverride", {"width": 1500, "height": 1000, "deviceScaleFactor": 1,
                                                                 "mobile": False}, page=True)
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": url}, page=True)
            await wait_for(ch, "document.readyState === 'complete' && typeof _xvRenderSlides === 'function'", 200)
            await ch.evaluate(f"""(async () => {{
                window.__loads = 0; window.__posts = []; window.__readies = 0;
                document.getElementById('xvFrame').addEventListener('load', () => {{ window.__loads++; }});
                window.addEventListener('message', ev => {{ if ((ev.data || {{}}).xv === 'ready') window.__readies++; }});
                const f0 = window.fetch;
                window.fetch = function (u, o) {{
                    if (String(u).indexOf('/youtube') >= 0 && o && o.body) window.__posts.push(JSON.parse(o.body));
                    return f0.apply(this, arguments);
                }};
                document.getElementById('explainerModal').style.display = 'flex';
                _xv.pid = {json.dumps(pid)}; _xv.title = {json.dumps(TITLE)};
                _xv.sceneList = true;        // ☰ All scenes: every scene's row is drawn (the usual view shows the selected one)
                _xvShow('work');
                await xvRefresh();
                let e = document.getElementById('xvSlideList');             // the scene rows are on screen
                while (e) {{ if (getComputedStyle(e).display === 'none') e.style.display = 'block'; e = e.parentElement; }}
                return true; }})()""", await_promise=True)
            await wait_for(ch, "_xv.dur > 0 && window.__loads === 1", 300)
            await asyncio.sleep(0.5)
            sel = f'input.xv-zoomrange[data-id="{TALL}"][data-slide="{vid}"]'
            first = json.loads(await ch.evaluate(f"""JSON.stringify((() => {{
                const r = document.querySelector('{sel}');
                r.scrollIntoView({{block: 'center'}});
                const b = r.getBoundingClientRect();
                const cell = r.closest('.xv-zoomcell');
                return {{value: +r.value, min: +r.min, max: +r.max, step: r.step, box: [b.left, b.top, b.width, b.height], t: _xv.t,
                         text: cell.querySelector('.xv-zoomval').textContent, label: cell.tagName,
                         buttons: [...cell.querySelectorAll('button')].map(x => x.textContent),
                         ticks: [...document.querySelectorAll('#xvZoomTicks option')].map(o => o.value)}}; }})())"""))
            out["first"] = first
            out["view0"] = await view(ch, TALL)
            # A real drag on the slider, from 2.5× to where the tall clip fills the TV's width (about 3.16×).
            x0, y0, w, _h = first["box"]
            y = y0 + _h / 2
            thumb = 16.0

            def at(v: float) -> float:
                return x0 + thumb / 2 + (v - 0.5) / 3.0 * (w - thumb)

            await ch.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": at(2.5), "y": y, "button": "left",
                                                       "buttons": 1, "clickCount": 1}, page=True)
            for v in (2.6, 2.8, 3.0, 3.1, 3.16):
                await ch.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": at(v), "y": y, "button": "left",
                                                           "buttons": 1}, page=True)
                await asyncio.sleep(0.05)
            await asyncio.sleep(0.3)
            out["mid"] = json.loads(await ch.evaluate(f"""JSON.stringify((() => {{
                const r = document.querySelector('{sel}');
                _xvRenderSlides();                       // a redraw while the slider is held waits for the let go
                return {{value: +r.value, drag: _xvZoomUi().drag, still: r.isConnected, later: !!_xv.slidesLater, t: _xv.t,
                         text: r.closest('.xv-zoomcell').querySelector('.xv-zoomval').textContent,
                         posts: window.__posts.filter(b => b.action === 'zoom').length}}; }})())"""))
            out["view_mid"] = await view(ch, TALL)
            await ch.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": at(3.16), "y": y, "button": "left",
                                                       "buttons": 0, "clickCount": 1}, page=True)
            await wait_for(ch, "window.__posts.filter(b => b.action === 'zoom').length === 1 && !Object.keys(_xvZoomUi().want).length")
            await asyncio.sleep(0.4)
            out["after"] = json.loads(await ch.evaluate(f"""JSON.stringify({{
                value: +document.querySelector('{sel}').value, loads: window.__loads, drag: _xvZoomUi().drag,
                posts: window.__posts.filter(b => b.action === 'zoom'), later: !!_xv.slidesLater,
                text: document.querySelector('{sel}').closest('.xv-zoomcell').querySelector('.xv-zoomval').textContent}})"""))
            out["saved_after"] = saved(pdir, TALL)["zoom"]
            out["view_after"] = await view(ch, TALL)
            # + twice, quickly: 0.05× each on the grid, one save.
            await ch.evaluate(f"""(() => {{ const b = [...document.querySelector('{sel}').closest('.xv-zoomcell')
                .querySelectorAll('button')].find(x => x.textContent === '+'); b.click(); b.click(); return true; }})()""")
            await wait_for(ch, "window.__posts.filter(b => b.action === 'zoom').length === 2 && !Object.keys(_xvZoomUi().want).length")
            await asyncio.sleep(0.6)
            out["plus"] = json.loads(await ch.evaluate(f"""JSON.stringify({{
                value: +document.querySelector('{sel}').value, loads: window.__loads,
                posts: window.__posts.filter(b => b.action === 'zoom').map(b => b.zoom),
                text: document.querySelector('{sel}').closest('.xv-zoomcell').querySelector('.xv-zoomval').textContent}})"""))
            out["saved_plus"] = saved(pdir, TALL)["zoom"]
            out["view_plus"] = await view(ch, TALL)
            # ◎ Focus: Top. Saved, and the preview takes it without loading again.
            await ch.evaluate(f"""(() => {{ const s = document.querySelector('select[onchange^="xvYtFocus"][data-id="{TALL}"]');
                s.value = '0.50,0.25'; s.dispatchEvent(new Event('change', {{bubbles: true}})); return true; }})()""")
            await wait_for(ch, f"(_xvYtClips().find(c => c.id === '{TALL}') || {{}}).focus[1] === 0.25")
            await asyncio.sleep(0.5)
            out["focus"] = {"loads": await ch.evaluate("window.__loads"), "view": await view(ch, TALL)}
            # The wide clip filling its pane on s02 (its zoom was set by hand, 1.5×): its slider jumps the
            # preview to s02 and the picture takes the render's place for 2×; back at 1× the page loads again.
            wsel = f'input.xv-zoomrange[data-id="{WIDE}"][data-slide="s02"]'
            await ch.evaluate(f"""(() => {{ const r = document.querySelector('{wsel}');
                r.dispatchEvent(new PointerEvent('pointerdown', {{bubbles: true}}));
                r.value = '2'; r.dispatchEvent(new Event('input', {{bubbles: true}})); return true; }})()""")
            await asyncio.sleep(0.6)
            out["wide_live"] = {"t": await ch.evaluate("_xv.t"), "view": await view(ch, WIDE),
                                "posts": await ch.evaluate("window.__posts.filter(b => b.action === 'zoom').length")}
            await ch.evaluate(f"""(() => {{ const r = document.querySelector('{wsel}');
                r.dispatchEvent(new Event('change', {{bubbles: true}}));
                window.dispatchEvent(new PointerEvent('pointerup')); return true; }})()""")
            await wait_for(ch, "window.__posts.filter(b => b.action === 'zoom').length === 4 && !Object.keys(_xvZoomUi().want).length")
            await asyncio.sleep(0.4)
            out["wide_saved"] = {"loads": await ch.evaluate("window.__loads"), "zoom": saved(pdir, WIDE)["zoom"]}
            await ch.evaluate(f"""(() => {{ const r = document.querySelector('{wsel}');
                r.dispatchEvent(new PointerEvent('pointerdown', {{bubbles: true}}));
                r.value = '1.01'; r.dispatchEvent(new Event('input', {{bubbles: true}}));
                r.dispatchEvent(new Event('change', {{bubbles: true}}));
                window.dispatchEvent(new PointerEvent('pointerup')); return true; }})()""")
            await wait_for(ch, "window.__posts.filter(b => b.action === 'zoom').length === 5 && window.__loads === 2", 200)
            await wait_for(ch, "window.__readies === 2", 300)
            await asyncio.sleep(1.5)             # the new page is sent every zoom again: no-ops, no further reload
            out["wide_off"] = {"zoom": saved(pdir, WIDE)["zoom"], "loads": await ch.evaluate("window.__loads"),
                               "text": await ch.evaluate(f"document.querySelector('{wsel}').closest('.xv-zoomcell')"
                                                         ".querySelector('.xv-zoomval').textContent")}
    try:
        asyncio.run(go())
    finally:
        srv.shutdown()

    f = out["first"]
    assert f["value"] == 2.5 and f["min"] == 0.5 and f["max"] == 3.5 and f["step"] == "0.01", f
    assert f["text"] == "2.50×" and f["label"] == "DIV" and f["buttons"] == ["−", "+"] and f["ticks"] == ["1"], f
    assert out["view0"]["transform"] == "scale(2.5)" and out["view0"]["shown"], out["view0"]
    # At 0:00 the first scene's clip is still coming in (see-through): taking hold of its slider moves the
    # playhead to a moment the clip is fully on screen (1.2 s), so the zoom can be seen.
    assert f["t"] == 0 and out["view0"]["opacity"] < 0.05, (f["t"], out["view0"])
    # While it is held: the preview and the number follow, nothing is saved, the rows are not redrawn under it.
    mid = out["mid"]
    assert mid["drag"] == TALL and mid["still"] and mid["later"] and mid["posts"] == 0, mid
    assert 3.05 <= mid["value"] <= 3.25 and mid["text"] == f"{mid['value']:.2f}×", mid
    assert out["view_mid"]["transform"] == f"scale({mid['value']:g})", (out["view_mid"], mid)
    assert abs(mid["t"] - 1.2) < 1e-6 and out["view_mid"]["opacity"] == 1, (mid["t"], out["view_mid"])
    # Let go: saved once, with the value shown; the preview did not load again; the rows were redrawn.
    a = out["after"]
    assert a["loads"] == 1 and a["drag"] == "" and not a["later"], a
    assert len(a["posts"]) == 1 and a["posts"][0]["zoom"] == a["value"] == out["saved_after"], (a, out["saved_after"])
    assert out["view_after"]["transform"] == f"scale({a['value']:g})", out["view_after"]
    # + + : on the 0.05 grid (3.16 → 3.20 → 3.25), one save for both, no reload.
    pl = out["plus"]
    k = a["value"] / 0.05
    want = round((int(k + 1e-6) + 2) * 0.05, 2)
    assert pl["value"] == want == out["saved_plus"] and pl["posts"][-1] == want and len(pl["posts"]) == 2, (pl, want)
    assert pl["loads"] == 1 and pl["text"] == f"{want:.2f}×", pl
    assert out["view_plus"]["transform"] == f"scale({want:g})", out["view_plus"]
    # ◎ Focus Top: the tall picture (364.5 × 648 contained in the TV's 1152 × 648) holds its upper quarter still.
    fo = out["focus"]
    assert fo["loads"] == 1 and fo["view"]["origin"] == "576px 162px", fo
    # The wide clip: the preview went to s02, and the picture is where the render puts it at 2×.
    wl = out["wide_live"]
    s02 = next(m for m in xv.open_project(pdir).compile()["slides"] if m["id"] == "s02")
    assert s02["t0"] <= wl["t"] < s02["t1"] and wl["view"]["shown"] and wl["posts"] == 3, (wl, s02["t0"], s02["t1"])
    # (a clip called "Demo" plays in the drawn demo window, whose screen it fills: the pane the preview has)
    q = xv.open_project(pdir)
    pane = next(r for r in xv.preview_clip_payloads(q, q.compile(), lambda rel: rel) if r["id"] == WIDE)["pane"]
    rect = xv.clip_zoom_layout(320, 180, pane[2], pane[3], 2.0, (0.5, 0.5), True, None)["rect"]
    assert wl["view"]["rect"] == [f"{v}px" for v in rect], (wl["view"], rect)
    assert out["wide_saved"] == {"loads": 1, "zoom": 2.0}, out["wide_saved"]
    # Back at 1× (snapped from 1.01): a filled spot at 1× may be a recorded page's zoom to its text, which
    # only the server works out, so the page loads again once, after the save.
    assert out["wide_off"] == {"zoom": 1.0, "loads": 2, "text": "1× (off)"}, out["wide_off"]
    print(f"ok    dialog: dragging the first scene's slider moves the TV clip live (2.50× → {a['value']:.2f}×), saves "
          f"once on let go, no preview reload; + + → {want:.2f}× in one save; ◎ Focus live; a filled spot's clip "
          "moves live to the render's place, and back at 1× the preview loads again once")


def check_sync() -> None:
    for rel in ("explainer_video.py", "templates/index.html", "static/explainer/runtime.js"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    print("ok    the container has the same code")


if __name__ == "__main__":
    import web_gui
    pid, pdir, vid = make(web_gui)
    check_payloads(web_gui, pid, pdir, vid)
    check_fill_math()
    check_dialog(web_gui, pid, pdir, vid)
    check_sync()
    print("PASS  🔍 zoom slider: any zoom, live in the preview, saved on let go")
