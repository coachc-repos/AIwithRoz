"""No black or white flashes in renders (user, 2026-11-28: "white bars at the
end before the end clip" and flashing in the 4K render).

- Presenter joins: where one HeyGen clip ends and the next begins, every
  frame shows footage. (Times were added as seconds/TB, which setpts rounds
  down to the frame, while the overlay switched on at the exact time: at
  about half the joins one frame was black.) Swept over render start times,
  since each render chunk has its own frame grid.
- The last clip ends with the narration while its slide holds on: its last
  frame holds (up to HOST_TAIL_HOLD), not black.
- The warp into a clip (the end clip): the colour split runs before the lens
  bend; the other way round it scrambled the see-through corners into white
  vertical bars across the clip.
- Around a video slide the narration waits; the slides on either side stay
  up a beat. A presenter there holds the frame where the narration stopped
  (the preview does too) instead of the window going black.
- Intro / end clips: the page under them takes the colour of the clip's first
  frame (black under a dark end clip, white under a white intro), so the clip
  fades in over itself instead of over the page's bare white sheet.

    python scriptcraft-app-v3/tests/test_render_flashes.py
"""
from __future__ import annotations

import importlib.util
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")


def load(name: str, app: str):
    path = ROOT / app / "explainer_video.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _ff(*args) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def _lumas(path: Path) -> list:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vf",
                        "scale=16:9,signalstats,metadata=print:key=lavfi.signalstats.YAVG", "-f", "null", "-"],
                       capture_output=True, text=True)
    return [float(v) for v in re.findall(r"YAVG=([\d.]+)", r.stderr)]


def check_joins_and_hold(xv, work: Path) -> None:
    """Two touching clips (yellow, then cyan, 25 fps like HeyGen) and a slide
    that holds on 1.1 s after the footage ends."""
    a, b = work / "a.mp4", work / "b.mp4"
    _ff("-f", "lavfi", "-i", "color=c=yellow:s=320x180:r=25:d=2.2", "-pix_fmt", "yuv420p", str(a))
    _ff("-f", "lavfi", "-i", "color=c=cyan:s=320x180:r=25:d=1.8", "-pix_fmt", "yuv420p", str(b))
    segs = xv.host_segments({"parts": [
        {"file": str(a), "offset": 1.0, "seconds": 2.0, "w": 320, "h": 180},
        {"file": str(b), "offset": 2.9, "seconds": 1.6, "w": 320, "h": 180}]})
    assert [s["t0"] for s in segs] == [1.0, 3.0] and segs[1]["t1"] == 4.5, segs
    lag = 0.3713                                     # after an intro: not on the frame grid
    win = {"t0": 1.0 + lag, "t1": 5.6 + lag, "layout": "full", "narr_lag": lag}
    W, H = 240, 136
    plan = {"k": W / 1920, "W": W, "H": H, "focus": 0.5, "segments": segs, "windows": [win]}
    bad = []
    for k in range(8):                               # render chunks start anywhere on the grid
        a_t = 0.6 + k * 0.0041
        b_t = 6.6
        inputs, graph = xv._host_filter(plan, a_t, b_t)
        out = work / f"j{k}.mp4"
        subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i",
                        f"color=c=black@0.0:s={W}x{H}:r={xv.FPS}:d={b_t - a_t:.4f},format=rgba",
                        *inputs, "-filter_complex", graph, "-map", "[v]", "-c:v", "libx264", "-crf", "12",
                        "-pix_fmt", "yuv420p", str(out)], check=True)
        y = _lumas(out)
        for i, v in enumerate(y):
            t = a_t + i / xv.FPS                     # wall time of this frame
            inside = win["t0"] + 1e-6 <= t < win["t1"] - 1e-6
            if inside and v < 100:
                bad.append((k, round(t, 3), round(v)))
            if t >= win["t1"] + 0.04 and v > 40:
                bad.append((k, round(t, 3), round(v), "after the window"))
        held = [v for i, v in enumerate(y) if 4.5 + lag + 0.1 <= a_t + i / xv.FPS < win["t1"] - 0.05]
        assert held and min(held) > 100, ("the last frame holds to the slide's end", k, held[:5])
    assert not bad, f"black frames where the presenter shows: {bad[:8]}"
    print("ok    presenter joins have no black frame at 8 render start times; the last frame holds to the slide's end")


def check_still_windows(xv, work: Path) -> None:
    """Before a pause (a video slide, the intro) the presenter fades out over
    her last word and her area stays closed through the pause, so no footage
    runs past where the narration stops: not her next words (2026-11-28) and
    not a frozen frame. The page does the fade (runtime.js hostGapFade)."""
    clock = {"gaps": [{"kind": "video", "id": "vi_aaaaaa", "at": 2.0, "dur": 5.0, "wall0": 2.0, "wall1": 7.0,
                       "next0": 7.0, "run": 0.0}],
             "inserts": [{"id": "vi_aaaaaa", "wall0": 2.5, "wall1": 6.5, "dur": 4.0}], "intro": None}
    before = {"t0": 0.0, "t1": 2.0, "layout": "right", "frame": ""}
    assert xv.host_still_windows([before], clock) == []
    js = (Path(__file__).resolve().parents[1] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    assert "function hostGapFade(t)" in js and "o * (s.newSlide ? 1 : hostGapFade(t))" in js
    assert xv.HOST_FADE_OUT > 0.2
    print("ok    before a pause the presenter fades out on her last word; nothing of her runs on into it")


def check_warp(xv, work: Path) -> None:
    fx = xv._clip_fx_filters("warp", 1.0, 0.98, 0.0, 10.0)
    assert fx.index("rgbashift") < fx.index("lenscorrection"), fx
    # A dark full-frame clip warping in over a white page: no white bar
    # inside the bent picture (the bug put one near the middle).
    base, clip, out = work / "page.mp4", work / "dark.mp4", work / "warp.mp4"
    W, H = 480, 270
    _ff("-f", "lavfi", "-i", f"color=c=white:s={W}x{H}:r=30:d=2", "-pix_fmt", "yuv420p", str(base))
    _ff("-f", "lavfi", "-i", "testsrc2=s=640x360:r=30:d=3", "-vf", "eq=brightness=-0.35",
        "-pix_fmt", "yuv420p", str(clip))
    item = {"path": str(clip), "offset": 0.2, "show": 1.8, "seconds": 3.0, "src_skip": 0, "w": 640, "h": 360,
            "head_fade": 0.98, "tail": 0.0, "enter_style": "warp", "leave_style": "", "fx_amp": 1.0}
    subprocess.run(xv.build_overlay_cmd(base, out, [item], W, H, crf=12), check=True)
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "0.9", "-i", str(out), "-frames:v", "1",
                          "-vf", "format=gray", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
    row = raw[(H // 2) * W:(H // 2 + 1) * W]
    white = [x for x in range(int(W * 0.18), int(W * 0.82)) if row[x] > 225]
    assert not white, f"white bar across the clip at x={white[:6]}…"
    print("ok    warp into a clip: no white bars across the picture")


def check_bookend_cover(xv, app: str, work: Path) -> None:
    white, black = work / "intro.mp4", work / "end.mp4"
    _ff("-f", "lavfi", "-i", "color=c=0xfdfdfd:s=320x180:r=30:d=1", "-pix_fmt", "yuv420p", str(white))
    _ff("-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=1", "-pix_fmt", "yuv420p", str(black))
    cw, cb = xv.bookend_cover_color({"file": str(white)}), xv.bookend_cover_color({"file": str(black)})
    assert re.fullmatch(r"#[0-9a-f]{6}", cw) and int(cw[1:3], 16) > 230, cw
    assert int(cb[1:3], 16) < 20 and int(cb[5:7], 16) < 20, cb
    assert xv.bookend_cover_color({"file": str(work / "none.mp4")}) == ""
    comp = {"clock": {"end": {"wall0": 10.0, "wall1": 20.0, "dur": 10.0}}, "slides": [], "bookend_bg": {"end": cb}}
    assert xv._page_bookends(comp, {}, "render")["end"]["bg"] == cb
    comp.pop("bookend_bg")
    assert xv._page_bookends(comp, {}, "render")["end"]["bg"] == "#000000"
    js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    assert "function placeBookendCover(t)" in js and "placeBookendCover(t);" in js
    assert "z-index:819;" in js and "bookCover.style.background = on.bg || '#000';" in js
    src = (ROOT / app / "explainer_video.py").read_text(encoding="utf-8")
    assert 'out["bookend_bg"] = {k: bookend_cover_color(spec)' in src
    print(f"ok    intro / end clips fade in over their own first frame's colour ({app})")


def main() -> None:
    if not shutil.which("ffmpeg"):
        print("skip  render flashes: ffmpeg is not installed")
        return
    mods = [load("explainer_flash_" + app.replace("-", "_"), app) for app in APPS]
    work = Path(tempfile.mkdtemp(prefix="xv-flash-"))
    try:
        check_joins_and_hold(mods[0], work)
        check_still_windows(mods[0], work)
        check_warp(mods[0], work)
        for app, xv in zip(APPS, mods):
            check_bookend_cover(xv, app, work)
    finally:
        shutil.rmtree(work, ignore_errors=True)
    print("PASS  render flashes: presenter joins and slide ends, warp into the end clip, intro / end over their own colour")


if __name__ == "__main__":
    main()
