"""A recorded web page goes in on the passage it makes its point with (user, 2026-12-04, of an article
shown whole and small beside a 3D scene: "the demo suggested for this clip needs to be clear and zoom
into the text we are trying to make a point with (we need to make sure zooms do this with demos moving
forward if it is a web site)").

Checks: the recorder has a highlight tool and tells Claude to use it for quoted words (never a hover, a
drag or Ctrl+F); its page script finds a passage across elements, scrolls it to the middle, marks it and
gives its box, and says so plainly when the words are not there; the clip keeps when and where its
passages are; the camera's own zoom stays out while a passage is read; for a spot, the view goes in
until the passage fills the spot's width and comes back, and a copy of the clip in the spot's own
shape is made once and used by the preview and the render alike; a zoom set by hand, or no passage,
leaves the clip as it was. No network, no Claude.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_demo_follow_zoom.py
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="follow-channel-"))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="follow-settings-")) / "settings.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_demo as xd  # noqa: E402
import explainer_video as xv  # noqa: E402
import test_clip_fill as tc  # noqa: E402

PAGE = """<!doctype html><html><body style="margin:0; font: 18px/1.5 Georgia, serif; background:#fff">
<div style="height:1500px"></div>
<p id="p" style="width:540px; margin:0 0 0 690px">Before it. Now, <a href="#">all of us forecast</a> that the Superhuman
AI Researcher will likely arrive at some point in 2027 (assuming no substantial deliberate slowdown).<sup><a href="#">3</a></sup> After it.</p>
<div style="height:1500px"></div></body></html>"""


def check_tool() -> None:
    names = [t["name"] for t in xd.TOOLS]
    assert "highlight" in names and names.index("highlight") < names.index("step_done")
    tool = next(t for t in xd.TOOLS if t["name"] == "highlight")
    assert set(tool["input_schema"]["required"]) == {"text", "note"}
    assert "use highlight with those exact words" in xd.AGENT_PROMPT and "Never point at a footnote number" in xd.AGENT_PROMPT
    assert "Highlight the sentence that begins" in xd.PLAN_PROMPT and "cannot hover, select text by dragging or press keyboard shortcuts" in xd.PLAN_PROMPT
    # While a passage is read the camera's own zoom stays out (the clip's zoom is made for its spot).
    rt = [i / 30 for i in range(240)]
    track = xd.zoom_track(rt, [{"t": 1.0, "kind": "click", "box": [900, 500, 100, 40]}, {"t": 4.0, "kind": "read", "box": [690, 500, 540, 60]}])
    assert track[60][0] > 1.2 and abs(track[-1][0] - 1.0) < 0.02, (track[60], track[-1])
    reads = xd.clip_reads([i / 30 + 2.0 for i in range(300)], [{"t": 4.0, "kind": "read", "box": [690, 500, 540, 60]},
                                                               {"t": 9.0, "kind": "nav"}], 10.0)
    assert reads == [{"t0": 2.0, "t1": 7.0, "box": [690.0, 500.0, 540.0, 60.0]}], reads
    print("ok    the recorder has a highlight tool and is told to use it for quoted words; the camera's own zoom stays out; "
          "the clip keeps when and where its passages are")


def check_page_script() -> None:
    chrome = xv.find_chrome()
    if not chrome:
        print("skip  the highlight script on a real page: no Chrome")
        return
    page = Path(tempfile.mkdtemp(prefix="follow-page-")) / "article.html"
    page.write_text(PAGE, encoding="utf-8")

    async def go():
        async with xv._Chrome(*chrome) as ch:
            await ch.call("Emulation.setDeviceMetricsOverride", {"width": 1920, "height": 1080, "deviceScaleFactor": 1, "mobile": False}, page=True)
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": page.as_uri()}, page=True)
            await asyncio.sleep(0.8)
            want = "Now, all of us forecast that the Superhuman AI Researcher will likely arrive at some point in 2027 (assuming no substantial deliberate slowdown)."
            got = await ch.evaluate(f"JSON.stringify(({xd.READ_JS})({json.dumps(want)}))")
            marked = await ch.evaluate("CSS.highlights.has('sc-read') && window.scrollY > 800")
            none = await ch.evaluate(f"JSON.stringify(({xd.READ_JS})('words that are not on this page at all'))")
            return json.loads(got), marked, json.loads(none)
    got, marked, none = asyncio.run(go())
    x, y, w, h = got["box"]
    assert got["text"].startswith("Now, all of us forecast") and got["text"].rstrip().endswith("slowdown).") and marked, (got, marked)
    assert 680 <= x <= 700 and 480 <= w <= 545 and 380 < y < 620 and 50 < h < 140, ("its box, in the middle of the window", got["box"])
    assert "not in the text of this page" in none.get("error", ""), none
    print(f"ok    the page script finds a passage across links, scrolls it to the middle, marks it and gives its box ({[round(v) for v in got['box']]})")


def check_view_and_copy() -> None:
    W, H = 1920, 1080
    base = [480.0, 0.0, 960.0, 1080.0]                       # a half spot: the middle half of the recording
    reads = [{"t0": 2.0, "t1": 4.0, "box": [690.0, 500.0, 540.0, 80.0]}]
    rects = xv.follow_rects(reads, W, H, 960, 1080, base, frames=180)
    assert rects[0][2] > 940 and abs(rects[30][2] - 960) < 12, "it starts on the view the clip always had"
    x, y, w, h = rects[110]                                  # well into the passage: it fills the spot's width
    s = 960 / w
    assert abs(w - 540 * xv.FOLLOW_PAD) < 14 and abs(s - 960 / (540 * xv.FOLLOW_PAD)) < 0.05, (rects[110], s)
    assert x <= 690 and x + w >= 690 + 540 and y <= 500 and y + h >= 580, "the whole passage is in the view"
    assert abs(w / h - 960 / 1080) < 1e-6, "always the spot's own shape"
    assert rects[-1][2] > 900, "and back out when the passage is done"
    tall = xv.follow_rects(reads, W, H, 544, 968, [568.0, -157.0, 784.0, 1395.0], frames=180)[110]
    assert 544 / tall[2] <= 544 / (540 * xv.FOLLOW_PAD) + 0.01, "a narrow spot cannot go in further than the passage's width"
    tiny = xv.follow_rects([{"t0": 0.5, "t1": 3.0, "box": [900.0, 500.0, 40.0, 16.0]}], W, H, 960, 1080, base, frames=120)[80]
    assert 960 / tiny[2] <= xv.FOLLOW_MAX + 1e-6, "never closer than FOLLOW_MAX"
    # The copy, on a real recording of a page.
    root = Path(tempfile.mkdtemp(prefix="follow-proj-"))
    p = tc.make_project(root / "run" / "explainer" / xv.new_project_id())
    page = tc.page_clip(p.dir / "working/media/page.mp4", 4.0)
    clip = {"id": "yc_page", "file": "working/media/page.mp4", "width": 1920, "height": 1080, "seconds": 4.0, "status": "ready",
            "slide": "s01", "place": "right-half", "reads": [{"t0": 1.2, "t1": 3.4, "box": [576, 400, 384, 90]}]}
    pane = xv.clip_pane("right-half", 1920, 1080)
    assert xv.clip_follow(p, {**clip, "reads": []}, "right-half", pane) is None, "no passage: the clip as it was"
    assert xv.clip_follow(p, {**clip, "zoom": 1.5}, "right-half", pane) is None, "a zoom set by hand wins"
    got = xv.clip_follow(p, clip, "right-half", pane)
    out = p.dir / got["rel"]
    info = xv.probe_video(out)
    assert out.is_file() and abs(got["w"] / got["h"] - pane[2] / pane[3]) < 0.01 and abs(float(info["seconds"]) - 4.0) < 0.2, (got, info)
    stamp = out.stat().st_mtime_ns
    assert xv.clip_follow(p, clip, "right-half", pane) == got and out.stat().st_mtime_ns == stamp, "made once and kept"

    def lines(t: float) -> int:
        """How many lines of text the picture shows down its left part (fewer, larger lines when it is in close)."""
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(out), "-frames:v", "1", "-vf", "scale=32:540",
                              "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
        col = [raw[r * 32 + 4] < 128 for r in range(540)]
        return sum(1 for r in range(1, 540) if col[r] and not col[r - 1])
    # While the passage is read the picture is in close: it shows far fewer, larger lines than before.
    assert lines(0.2) >= 12 and lines(2.8) <= lines(0.2) * 0.7, (lines(0.2), lines(2.8))
    # While the passage is read the rest of the page is soft and only the passage is sharp (user, 2026-12-05:
    # "can we use a blur mask on the rest of the demo and only have clarity of that section").
    foc = xv.follow_focus(clip["reads"], 120)
    assert foc[10] == (0.0, None) and foc[84][0] > 0.9 and foc[84][1][:2] == [576.0, 400.0] and foc[-1][0] < 0.35, (foc[10], foc[84], foc[-1])
    two = xv.follow_focus([{"t0": 1.0, "t1": 2.0, "box": [100, 100, 600, 60]}, {"t0": 2.0, "t1": 3.5, "box": [300, 120, 200, 30]}], 100)
    assert two[58][0] > 0.9 and two[62][0] > 0.9 and 200 < two[66][1][2] < 600 and abs(two[99][1][2] - 200) < 8, "it moves on to the next passage without letting go"
    from PIL import Image, ImageFilter, ImageStat

    def frame_at(t: float):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.2f}", "-i", str(out), "-frames:v", "1",
                              "-f", "rawvideo", "-pix_fmt", "gray", "-"], capture_output=True).stdout
        return Image.frombytes("L", (got["w"], got["h"]), raw)

    def crisp(img, box) -> float:          # how much fine detail a part of the picture has
        part = img.crop(tuple(int(v) for v in box))
        return ImageStat.Stat(part.filter(ImageFilter.FIND_EDGES)).mean[0]
    n = int(2.8 * xv.FPS)
    rx, ry, rw, rh = xv.follow_rects(clip["reads"], 1920, 1080, pane[2], pane[3], xv._follow_base(clip, "right-half", pane, xv.clip_auto_fit(page, 4.0)), 120)[n]
    kx, ky = got["w"] / rw, got["h"] / rh
    inside = [(576 - rx) * kx + 6, (400 - ry) * ky + 4, (576 + 384 - rx) * kx - 6, (400 + 90 - ry) * ky - 4]
    below = [inside[0], inside[3] + 90 * ky * 0.6, inside[2], inside[3] + 90 * ky * 1.6]
    reading, earlier = frame_at(2.8), frame_at(0.2)
    assert crisp(reading, inside) > 2.5 * crisp(reading, below), ("the passage is sharp, the lines under it are soft",
                                                                  crisp(reading, inside), crisp(reading, below))
    assert crisp(earlier, [0, got["h"] * 0.3, got["w"], got["h"] * 0.7]) > 2 * crisp(reading, below), "before the passage, the whole page is sharp"
    # The preview and the render both play the copy, covering the pane.
    xv._yt_mutate(p, lambda b: b["clips"].append(dict(clip)))
    comp = p.compile()
    pay = next(c for c in xv.preview_clip_payloads(p, comp, lambda rel: rel) if c["id"] == "yc_page")
    assert pay["src"] == got["rel"] and pay["fill"] and pay["w"] == got["w"] and pay["fit"][2] == pane[2], pay
    plan = next(c for c in xv.clip_render_plan(p, 0.0, comp["end"]) if c["path"].endswith(Path(got["rel"]).name))
    assert plan["fill"] and plan["auto"] is None and plan["w"] == got["w"], plan
    for name in ("explainer_video.py", "explainer_demo.py", "web_gui.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    assert '_xv.yt_set_reads(p, clip["id"], m.get("reads"))' in (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    print(f"ok    in a spot the view goes in until the passage fills its width, then back; the copy is made once in the spot's "
          f"shape and the preview and the render both play it ({out})")


if __name__ == "__main__":
    check_tool()
    check_page_script()
    check_view_and_copy()
    print("PASS  a recorded web page goes in on its highlighted passage")
