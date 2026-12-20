"""The change INTO the intro clip plays its effect (user, 2026-12-04: "the transition BEFORE the intro
clip (Roz intro) is still not playing").

The intro and the end clip have no slide section of their own, so the effect picked for the change into
one never started: the frame cut to the clip's cover and the clip faded in.

Checks: with an effect picked for the change into the intro, the page plays it: the slide before the
intro is the outgoing picture (still on screen early in the effect), the clip's cover is the incoming
one (hidden early, whole late), and nothing of the effect is left on the cover afterwards; the frame
early in the effect is the old slide, not the cover; the render brings the clip in around the effect's
swap; the code is the same in both apps. No network.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_bookend_transition.py
"""
from __future__ import annotations

import asyncio
import io
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

_CH = tempfile.mkdtemp(prefix="bookfx-channel-")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = _CH
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="bookfx-settings-")) / "settings.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_subscribe_slide as ts  # noqa: E402


def clip(path: Path, seconds: float) -> Path:
    # A plain blue clip: its cover is blue, nothing like the deck's dark slides.
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"color=c=0x2060ff:s=320x180:r=30:d={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=500:sample_rate=48000:duration={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def main() -> None:
    work = Path(tempfile.mkdtemp(prefix="bookfx-"))
    xv.save_channel_bookend("intro", clip(work / "intro.mp4", 4.0))
    p = ts.make_project(work / "proj")
    p.data["include_intro"] = True
    p.data["bookends"] = {"intro": {"source": "channel"}}
    p.data["film_look"] = "none"
    p.save()
    comp = p.compile()
    ids = [m["id"] for m in comp["slides"]]
    at = ids.index(xv.INTRO_ID)
    assert at > 0, ("the intro comes after the opening", ids)
    prev = comp["slides"][at - 1]
    p.data["gap_fx"] = {xv.boundary_key(prev["id"], xv.INTRO_ID): {"fx": "lightleak", "dur": "normal"}}
    p.save()
    comp = p.compile()
    intro = next(m for m in comp["slides"] if m["id"] == xv.INTRO_ID)
    t0, dur = float(intro["t0"]), float(intro["fx_dur"])
    assert intro["fx"] == "lightleak" and dur > 0.3, intro

    # The render: the clip is laid on around the effect's swap (not from the effect's first frame on).
    item = xv.bookend_overlay_items(comp, xv.resolve_bookend(p.data, "intro"), None)[0]
    assert item["head_swap"] and item["enter_style"] == "lightleak" and abs(item["head_fade"] - dur) < 1e-6, item
    graph = xv.build_overlay_cmd(Path("base.mp4"), Path("o.mp4"), [item], 480, 270)
    graph = graph[graph.index("-filter_complex") + 1]
    assert f"fade=t=in:st={dur * xv.BOOK_SWAP_AT:.3f}:d={dur * xv.BOOK_SWAP_SPAN:.3f}:alpha=1" in graph, graph
    plain = xv.build_overlay_cmd(Path("base.mp4"), Path("o.mp4"), [{**item, "head_swap": False}], 480, 270)
    assert f"fade=t=in:st=0:d={dur:.3f}:alpha=1" in plain[plain.index("-filter_complex") + 1]

    chrome = xv.find_chrome()
    if not chrome:
        print("skip  the page's part: no Chrome")
        return
    from PIL import Image, ImageChops, ImageStat
    page = xv.write_page(p, comp, "render", "bookfx.html")
    times = [t0 - 0.25, t0 + 0.2 * dur, t0 + 0.9 * dur, t0 + dur + 0.3]
    probe = """JSON.stringify((function () {
        var c = (window.XVFx || {}).current, cv = document.querySelector('.xv-bookend-cover');
        return { fx: c ? { book: !!c.book, style: c.style, out: (c.out && c.out.el && c.out.el.id) || '', p: +(+c.p).toFixed(3) } : null,
                 on: [].slice.call(document.querySelectorAll('#slides > section.slide.on')).map(function (e) { return e.id; }),
                 cover: cv ? { shown: cv.style.display !== 'none', o: cv.style.opacity, f: cv.style.filter || '', tf: cv.style.transform || '' } : null,
                 err: window.__err || '' };
    })())"""

    async def shoot():
        out = []
        async with xv._Chrome(*chrome) as ch:
            await ch.open(page, 1.0, transparent=False)
            for t in times:
                png = await ch.frame(t)
                out.append((Image.open(io.BytesIO(png)).convert("RGB"), json.loads(await ch.evaluate(probe))))
        return out
    (before, b), (early, e), (late, l), (after, a) = asyncio.run(shoot())
    for info in (b, e, l, a):
        assert not info["err"], info
    assert b["fx"] is None and not (b["cover"] or {}).get("shown"), b
    # Early in the effect: the slide before is still the picture; the cover (the incoming one) has not come in.
    assert e["fx"] and e["fx"]["book"] and e["fx"]["style"] == "lightleak" and e["fx"]["out"] == prev["id"], e
    assert prev["id"] in e["on"] and e["cover"]["shown"] and float(e["cover"]["o"] or 1) < 0.05, e
    # Late: the cover is whole.
    assert l["fx"] and l["fx"]["book"] and float(l["cover"]["o"] or 1) > 0.9, l
    # Afterwards: the clip's cover as before, with nothing of the effect left on it.
    assert a["fx"] is None and a["cover"]["shown"] and not a["cover"]["o"] and not a["cover"]["f"] and not a["cover"]["tf"], a

    def far(x, y):
        return ImageStat.Stat(ImageChops.difference(x.resize((320, 180)), y.resize((320, 180))).convert("L")).mean[0]
    assert far(early, after) > 20, ("early in the effect the frame is the old slide, not the clip's cover", far(early, after))
    assert far(early, before) < far(early, after), (far(early, before), far(early, after))
    for app in APPS:
        rt = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        for needle in ("var BOOK_IN = [];", "function bookFx(t) {", "XVFx.active(slides, t) || bookFx(t)"):
            assert needle in rt, (app, needle)
    for name in ("explainer_video.py", "static/explainer/runtime.js", "static/explainer/transitions.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print(f"ok    the change into the intro plays its effect: the slide before goes out, the clip's cover comes in "
          f"at the swap, nothing is left on it; the render brings the clip in at the swap ({work})")
    print("PASS  the transition into the intro clip")


if __name__ == "__main__":
    main()
