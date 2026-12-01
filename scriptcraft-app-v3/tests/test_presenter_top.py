"""The corner presenter stays on top of everything, clips included.

The renderer lays a clip over the finished frames; where the corner presenter
is on screen at the same time, its corner (the plain rounded window, or the
whole laptop / computer with its outline) is laid back on top of the clip.
The preview lifts the presenter video and its device above the clip layer.

    python scriptcraft-app-v3/tests/test_presenter_top.py
"""
from __future__ import annotations

import importlib.util
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")


def load(name: str, app: str):
    path = ROOT / app / "explainer_video.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def check_patches(xv) -> None:
    plan = {"k": 0.5, "W": 960, "H": 540, "windows": [
        {"t0": 12.0, "t1": 18.0, "layout": "pip", "frame": ""},          # a clip covers 14-16
        {"t0": 20.0, "t1": 24.0, "layout": "pip", "frame": "laptop"},    # a clip covers 21-30
        {"t0": 30.0, "t1": 34.0, "layout": "pip", "frame": ""},          # no clip then: nothing to do
        {"t0": 14.0, "t1": 16.0, "layout": "full", "frame": ""},         # a full-frame presenter is not a corner
    ]}
    work = Path(tempfile.mkdtemp())
    busy = [(4.0, 6.0), (11.0, 20.0)]           # render time (the render starts at 10 s)
    tops = xv.presenter_top_patches(plan, 10.0, 40.0, busy, work)
    assert len(tops) == 2, tops
    plain, dev = tops
    box = xv._host_box("pip", 0.5)
    assert {k: plain[k] for k in ("x", "y", "w", "h")} == box and plain["t0"] == 2.0 and plain["t1"] == 8.0, plain
    assert plain["r"] == 9 and not plain["mask"]
    ox, oy, ow, oh = xv.PIP_FRAME_GEOM["laptop"]["outer"]
    even = lambda v: int(round(v * 0.5 / 2)) * 2      # noqa: E731
    assert (dev["x"], dev["y"], dev["w"], dev["h"]) == (even(ox), even(oy), even(ow), even(oh)), dev
    assert dev["t0"] == 10.0 and dev["t1"] == 14.0 and dev["frame"] == "laptop"
    mask = Image.open(dev["mask"])
    assert mask.mode == "L" and mask.size == (ow, oh)
    sx, sy, sw, sh = xv.PIP_FRAME_GEOM["laptop"]["screen"]
    assert mask.getpixel((sx - ox + sw // 2, sy - oy + sh // 2)) == 255       # the screen (the presenter) is kept
    assert mask.getpixel((sx - ox - 6, sy - oy + sh // 2)) > 200                # the lid around it too
    assert mask.getpixel((1, 1)) < 20 or mask.getpixel((ow - 2, 1)) < 20       # the corner beyond the device is not
    assert xv.presenter_top_patches(None, 0, 10, busy) == []
    shutil.rmtree(work, ignore_errors=True)


def _ff(*args) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def check_render(xv) -> None:
    """Real ffmpeg: a clip in the lower right under a corner presenter."""
    if not shutil.which("ffmpeg"):
        print("  (ffmpeg missing: render check skipped)")
        return
    k = 0.25
    W, H = 480, 270
    work = Path(tempfile.mkdtemp())
    base, clip, out = work / "base.mp4", work / "clip.mp4", work / "out.mp4"
    box = xv._host_box("pip", k)
    # The finished frames: a blue slide with the green presenter in its corner.
    _ff("-f", "lavfi", "-i", f"color=c=blue:s={W}x{H}:r=30:d=3",
        "-vf", f"drawbox=x={box['x']}:y={box['y']}:w={box['w']}:h={box['h']}:color=0x00ff00:t=fill",
        "-c:v", "libx264", "-pix_fmt", "yuv420p", str(base))
    _ff("-f", "lavfi", "-i", "color=c=red:s=640x360:r=30:d=3", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(clip))
    pane = xv.clip_panes()["right-lower"]
    item = {"path": str(clip), "place": "right-lower", "pane": pane, "radius": xv.CLIP_PANE_RADIUS,
            "offset": 0.0, "show": 3.0, "seconds": 3.0, "src_skip": 0, "w": 640, "h": 360}
    plan = {"k": k, "W": W, "H": H, "windows": [{"t0": 0.0, "t1": 3.0, "layout": "pip", "frame": ""}]}

    def frame_at(tops):
        subprocess.run(xv.build_overlay_cmd(base, out, [item], W, H, crf=18, tops=tops), check=True)
        png = work / "f.png"
        _ff("-ss", "1.5", "-i", str(out), "-frames:v", "1", str(png))
        return Image.open(png).convert("RGB")

    tops = xv.presenter_top_patches(plan, 0.0, 3.0, [(0.0, 3.0)], work)
    assert len(tops) == 1
    under = frame_at([])                     # before: the clip covered the presenter
    over = frame_at(tops)
    cx, cy = box["x"] + box["w"] // 2, box["y"] + box["h"] // 2
    red = lambda p: p[0] > 180 and p[1] < 80 and p[2] < 80        # noqa: E731
    green = lambda p: p[1] > 180 and p[0] < 80 and p[2] < 80      # noqa: E731
    assert red(under.getpixel((cx, cy))), under.getpixel((cx, cy))
    assert green(over.getpixel((cx, cy))), over.getpixel((cx, cy))
    # The clip still shows where the presenter is not.
    px, py = int(pane[0] * k) + 6, int(pane[1] * k) + 6
    assert red(over.getpixel((px, py))), over.getpixel((px, py))
    shutil.rmtree(work, ignore_errors=True)


def check_preview(app: str) -> None:
    js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    # The corner window, and (2026-11-30) a presenter in a small or tall spot: HOST.top lists them.
    assert "var top = !!HOST_TOP[best], zTop = top ? String(HOST_TOP_Z) : ''" in js
    assert "(HOST.top || ['pip']).forEach(" in js
    assert "st.zIndex = zTop; st.opacity = oTop;" in js and "ps.zIndex = zTop; ps.opacity = oTop;" in js
    assert "var HOST_TOP_Z = 835;" in js and "im.style.zIndex = on ? String(HOST_TOP_Z - 1) : '1';" in js
    # Above the clip (800), the intro / end clips (820) and the clip's device (798); under the HUD (1000).
    assert "z-index:800" in js and "z-index:820" in js and "z-index:798" in js
    src = (ROOT / app / "explainer_video.py").read_text(encoding="utf-8")
    assert "tops = presenter_top_patches(host, float(start), dur, busy, work)" in src


def main() -> None:
    mods = [load("explainer_top_" + app.replace("-", "_"), app) for app in APPS]
    for xv in mods:
        check_patches(xv)
    check_render(mods[0])
    for app in APPS:
        check_preview(app)
    print("PASS  the corner presenter stays on top of clips: laid back over them in renders, lifted in the preview")


if __name__ == "__main__":
    main()
