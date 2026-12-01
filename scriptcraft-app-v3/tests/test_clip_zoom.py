"""Clip editor zoom (user, 2026-11-30: "I need to be able to zoom in much more
for clip editing").

The Start / End marker player zooms in steps (×3) down to a quarter of a second
across the strip, ⌘/Ctrl + scroll (or a pinch) zooms where the pointer is,
sideways scroll moves along, dragging past an end moves the strip, and times
show to the hundredth of a second when zoomed in. The filmstrip places each
frame over its stretch, so a deep zoom never makes a huge strip.

The real xvPlayer code is cut out of index.html and run in headless Chrome on
a generated 60 s video.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_clip_zoom.py
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402

HTML = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")


def cut_function(name: str) -> str:
    i = HTML.index("function " + name + "(")
    j = HTML.index("{", i)
    depth = 0
    for k in range(j, len(HTML)):
        c = HTML[k]
        if c == "{":
            depth += 1
        elif c == "}":
            depth -= 1
            if depth == 0:
                return HTML[i:k + 1]
    raise AssertionError(name)


def cut_icons() -> str:
    i = HTML.index("const _XV_ICO = {")
    return HTML[i:HTML.index("\n        };", i) + 11]


def page(work: Path) -> Path:
    video = work / "v.mp4"
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                    "testsrc2=size=320x180:rate=30:duration=60", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(video)],
                   check=True)
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video), "-vf",
                    "fps=1/7.5,scale=160:90", "-frames:v", "8", str(work / "f%02d.jpg")], check=True)
    frames = [(work / f"f{i:02d}.jpg").as_uri() for i in range(1, 9)]
    lines = HTML.splitlines()
    rows = [i for i, line in enumerate(lines) if line.strip().startswith("#explainerModal .xv-pl")]
    end = rows[-1]
    while lines[end].count("{") > lines[end].count("}") or not lines[end].rstrip().endswith("}"):
        end += 1
    css = "\n".join(lines[rows[0]:end + 1])          # the player's styles, rules that run over two lines included
    assert "</style>" not in css and css.count("{") == css.count("}")
    js = "\n".join([cut_icons()] + [cut_function(n) for n in (
        "_xvFmt", "_xvFmtD", "_xvFmtC", "_xvParseTime", "_xvExactOpen", "_xvEsc", "xvPlayer")])
    film_url = "film://v"
    doc = f"""<!doctype html><html><head><meta charset="utf-8"><style>
body {{ margin:0; background:#0b1220; font-family:-apple-system,Segoe UI,sans-serif; }}
#explainerModal {{ width:980px; padding:16px; }}
{css}
</style></head><body><div id="explainerModal"><div id="h"></div></div><script>
function escapeHtml(s) {{ return String(s).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;').replace(/"/g,'&quot;'); }}
var _xv = {{ films: {{ {json.dumps(film_url)}: {{ frames: {json.dumps(frames)}, seconds: 60 }} }} }};
function xvPause() {{}}
{js}
window.S = {{ a: 20, b: 30, t: 20 }};
window.P = xvPlayer(document.getElementById('h'), {{ url: {json.dumps(video.as_uri())}, film: {json.dumps(film_url)},
    dur: 60, marks: true, muted: true, state: window.S }});
window.__ready = new Promise(ok => {{ const v = window.P.video;
    if (v.readyState >= 1) ok(true); else v.addEventListener('loadedmetadata', () => setTimeout(() => ok(true), 50)); }});
const q = s => document.querySelector('#h ' + s);
window.T = {{
  q: q,
  view: () => {{ const v = S.zoom && S.view; return v ? [v[0], v[1]] : [0, 60]; }},
  click: act => q('[data-act="' + act + '"]').click(),
  key: (k, o) => q('[data-trk]').dispatchEvent(new KeyboardEvent('keydown', Object.assign({{ key: k, bubbles: true, cancelable: true }}, o || {{}}))),
  wheel: (o) => q('[data-trk]').dispatchEvent(new WheelEvent('wheel', Object.assign({{ bubbles: true, cancelable: true }}, o))),
  box: s => {{ const r = q(s).getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; }},
  ptr: (type, el, x) => el.dispatchEvent(new PointerEvent(type, {{ bubbles: true, cancelable: true, clientX: x, clientY: 30, pointerId: 1, button: 0 }})),
  xAt: t => {{ const r = q('[data-trk]').getBoundingClientRect(), v = T.view(); return r.left + (t - v[0]) / (v[1] - v[0]) * r.width; }},
}};
</script></body></html>"""
    out = work / "zoom.html"
    out.write_text(doc, encoding="utf-8")
    return out


async def drive(path: Path, shot: Path) -> dict:
    exe, hn = xv.find_chrome()
    async with xv._Chrome(exe, hn) as ch:
        await ch.open(path, 1.0)
        ev = ch.evaluate
        out = {}
        out["start"] = await ev("[q('[data-act=\"whole\"]').textContent, q('[data-act=\"zoomOut\"]').disabled, q('[data-act=\"zoomIn\"]').disabled]")
        # 🔍+ from the whole video fits the clip first, then ×3 a step down to a quarter second.
        await ev("T.click('zoomIn')")
        out["fit"] = await ev("T.view()")
        widths = []
        for _ in range(8):
            if await ev("q('[data-act=\"zoomIn\"]').disabled"):
                break
            await ev("T.click('zoomIn')")
            widths.append(await ev("T.view()[1] - T.view()[0]"))
        out["widths"] = widths
        out["deep"] = await ev("""({ view: T.view(), label: q('[data-act="whole"]').textContent,
            ruler: Array.from(q('[data-ruler]').querySelectorAll('b')).map(b => b.textContent),
            imgs: Array.from(q('[data-film]').children).filter(i => i.style.display !== 'none').map(i => parseFloat(i.style.width)),
            tm: q('[data-tm]').textContent, len: q('[data-len]').textContent })""")
        # Dragging the Start marker at this zoom lands on the hundredth of a second.
        await ev("T.click('fit'); T.click('zoomIn'); T.click('zoomIn')")   # 22 s → 2.44 s around t
        v = await ev("T.view()")
        x = await ev(f"T.xAt({v[0] + (v[1] - v[0]) * 0.3})")
        await ev(f"""(() => {{ const g = q('[data-mk="a"] .grip'); T.ptr('pointerdown', g, {x}); T.ptr('pointermove', q('[data-trk]'), {x}); T.ptr('pointerup', q('[data-trk]'), {x}); }})()""")
        out["drag"] = await ev("({ a: S.a, flag: q('[data-fa]').textContent, input: q('[data-xa]').value, view: T.view() })")
        # ⌘/Ctrl + scroll zooms out around the pointer: the time under it stays put.
        v = await ev("T.view()")
        t_mid = v[0] + (v[1] - v[0]) * 0.25
        x = await ev(f"T.xAt({t_mid})")
        await ev(f"T.wheel({{ deltaY: 60, ctrlKey: true, clientX: {x}, clientY: 30 }})")
        v2 = await ev("T.view()")
        out["wheelzoom"] = {"before": v, "after": v2, "t": t_mid, "x": x, "x2": await ev(f"T.xAt({t_mid})")}
        # Sideways scroll moves along without zooming.
        await ev("T.wheel({ deltaX: 200, clientX: 300, clientY: 30 })")
        out["pan"] = {"before": v2, "after": await ev("T.view()")}
        # Plain vertical scroll is left to the page (it does not zoom or pan).
        r = await ev("(() => { const e = new WheelEvent('wheel', { deltaY: 100, bubbles: true, cancelable: true, clientX: 300 }); q('[data-trk]').dispatchEvent(e); return [e.defaultPrevented, T.view()]; })()")
        out["vscroll"] = r
        # Typing an End time outside the strip moves the strip to it, at the same zoom.
        await ev("(() => { const i = q('[data-xb]'); i.value = '0:45.37'; i.dispatchEvent(new Event('change')); })()")
        out["typed"] = await ev("({ b: S.b, view: T.view(), flag: q('[data-fb]').textContent })")
        # Dragging the End marker past the right end moves the strip along.
        v = await ev("T.view()")
        await ev("""(() => { const r = q('[data-trk]').getBoundingClientRect();
            T.ptr('pointerdown', q('[data-mk="b"] .grip'), T.xAt(S.b)); T.ptr('pointermove', q('[data-trk]'), r.right + 100); })()""")
        await asyncio.sleep(0.6)
        await ev("T.ptr('pointerup', q('[data-trk]'), 0)")
        out["edge"] = {"before": v, "after": await ev("T.view()"), "b": await ev("S.b")}
        # Arrow keys (Option/Alt: one frame) and the keyboard zoom.
        await ev("T.key('ArrowRight', { altKey: true })")
        out["frame"] = await ev("S.b")
        await ev("T.key('0')")
        out["whole"] = await ev("[S.zoom, T.view(), q('[data-act=\"whole\"]').textContent]")
        await ev("T.key('+'); T.key('+')")
        out["plus"] = await ev("T.view()")
        await ev("T.key('-')")
        out["minus"] = await ev("T.view()")
        # Playing while zoomed in: the strip pages along with the playhead.
        await ev("T.key('Escape'); T.click('fit'); S.t = 20; P.seek(20); T.click('zoomIn'); T.click('zoomIn'); T.click('zoomIn')")
        v = await ev("T.view()")
        await ev("T.click('play')")
        await asyncio.sleep(2.2)
        await ev("P.video.pause()")
        out["play"] = {"before": v, "after": await ev("T.view()"), "t": await ev("S.t")}
        # The picture for a look: zoomed in on the Start marker.
        await ev("T.key('Escape'); S.a = 20.5; S.t = 20.4; P.seek(20.4); T.click('fit'); T.click('zoomIn'); T.click('zoomIn'); T.click('zoomIn')")
        await asyncio.sleep(0.8)
        box = await ev("(() => { const r = document.getElementById('h').getBoundingClientRect(); return [r.left, r.top, r.width, r.height]; })()")
        r = await ch.call("Page.captureScreenshot", {"format": "png", "clip": {"x": box[0], "y": box[1], "width": box[2],
                                                                                "height": box[3], "scale": 1}}, page=True)
        shot.write_bytes(base64.b64decode(r["data"]))
        return out


def main() -> None:
    for app in APPS[1:]:
        assert (ROOT / app / "templates" / "index.html").read_bytes() == (ROOT / APPS[0] / "templates" / "index.html").read_bytes(), app
    assert "Zoom in (+)" in HTML and 'data-act="fit"' in HTML and "function _xvFmtC(" in HTML
    assert "editing: cid, view: null, zoom:" in HTML, "✏️ Trim fits the clip again"
    if not xv.find_chrome():
        print("skip  clip zoom: no Chrome")
        return
    work = Path(tempfile.mkdtemp(prefix="xv-zoom-"))
    shot = Path(os.environ.get("XV_ZOOM_SHOT") or work / "zoom.png")
    o = asyncio.run(drive(page(work), shot))
    close = lambda a, b, tol=0.02: abs(a - b) <= tol  # noqa: E731

    assert o["start"] == ["Whole video", True, False], o["start"]
    assert close(o["fit"][0], 14) and close(o["fit"][1], 36), o["fit"]
    assert [round(w, 3) for w in o["widths"]] == [7.333, 2.444, 0.815, 0.272, 0.25], o["widths"]
    d = o["deep"]
    assert close(d["view"][1] - d["view"][0], 0.25) and d["label"] == "0.25 s", d
    assert len(d["ruler"]) >= 3 and all(re.fullmatch(r"0:\d\d\.\d\d", x) for x in d["ruler"]), d["ruler"]
    assert d["imgs"] and max(d["imgs"]) <= 100.01, d["imgs"]
    assert re.fullmatch(r"0:\d\d\.\d\d / 1:00\.0", d["tm"]) and d["len"] == "Clip 10.00 s", d
    print("ok    🔍+ fits the clip, then ×3 a step down to 0.25 s; ruler, time and clip length to the hundredth; "
          "the filmstrip stays the strip's width")

    g = o["drag"]
    assert abs(g["a"] * 100 - round(g["a"] * 100)) < 1e-6 and g["flag"] == "Start " + g["input"], g
    assert re.fullmatch(r"0:\d\d\.\d\d", g["input"]) and g["view"][0] <= g["a"] <= g["view"][1], g
    w = o["wheelzoom"]
    assert (w["after"][1] - w["after"][0]) > (w["before"][1] - w["before"][0]) * 1.5, w
    assert abs(w["x2"] - w["x"]) < 1.0, "the time under the pointer stays put"
    p = o["pan"]
    assert close(p["after"][1] - p["after"][0], p["before"][1] - p["before"][0]) and p["after"][0] > p["before"][0] + 0.1, p
    assert o["vscroll"][0] is False and o["vscroll"][1] == p["after"], o["vscroll"]
    t = o["typed"]
    assert close(t["b"], 45.37, 1e-6) and t["view"][0] < 45.37 < t["view"][1] and t["flag"] == "End 0:45.37", t
    assert close(t["view"][1] - t["view"][0], p["after"][1] - p["after"][0]), "typing keeps the zoom"
    e = o["edge"]
    assert e["after"][0] > e["before"][0] + 0.2 and close(e["b"], e["after"][1], 0.011), e
    assert close(o["frame"] - e["b"], 1 / 30, 1e-3), o["frame"]
    print("ok    marker drags land on the hundredth; ⌘-scroll zooms where you point; sideways scroll moves along "
          "(plain scroll is left to the page); a typed time and a drag past the end move the strip; Option+→ is one frame")

    assert o["whole"] == [False, [0, 60], "Whole video"], o["whole"]
    pw = o["plus"][1] - o["plus"][0]
    assert pw < 60 and close(o["minus"][1] - o["minus"][0], pw * 3, 0.05), (o["plus"], o["minus"])
    pl = o["play"]
    assert pl["t"] > pl["before"][1] and pl["after"][0] <= pl["t"] <= pl["after"][1], pl
    print("ok    0 shows the whole video, + and − zoom; playing pages the strip along with the playhead")
    print(f"      screenshot: {shot}")
    print("PASS  clip zoom")


if __name__ == "__main__":
    main()
