"""The channel intro carries forward (user, 2026-12-03: "I've updated the intro clip and will upload
it -- make sure the newly uploaded intro clip is the same one moving forward").

Checks: a clip uploaded for every video becomes the intro of every video on the channel clip (an
existing one too, at its own length); a video's own trim of the old clip does not cut the new
one, a trim made after the upload does; a trim-only change keeps the clip's stamp; the compiled
cut follows a new upload without any change to the video; the dialog names the two uploads
plainly. No network.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_channel_intro.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

_CH = tempfile.mkdtemp(prefix="intro-channel-")
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = _CH
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_subscribe_slide as ts  # noqa: E402


def clip(path: Path, seconds: float) -> Path:
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=30:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=500:sample_rate=48000:duration={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)
    return path


def main() -> None:
    work = Path(tempfile.mkdtemp(prefix="intro-files-"))
    old = xv.save_channel_bookend("intro", clip(work / "old.mp4", 6.0))
    assert old["stamp"] > 0 and abs(old["seconds"] - 6.0) < 0.2
    p = ts.make_project(work / "proj")
    # The video trimmed the old clip to 0-3 s (for the clip of then).
    p.data["include_intro"] = True
    p.data["bookends"] = {"intro": {"source": "channel", "start": 0, "end": 3.0, "for": old["stamp"]}}
    p.save()
    assert xv.bookend_duration(xv.resolve_bookend(p.data, "intro")) == 3.0, "its own trim of the clip it was made on"
    before = p.compile()
    intro0 = next(m for m in before["slides"] if m["id"] == xv.INTRO_ID)
    assert abs((intro0["t1"] - intro0["t0"]) - 3.0) < 0.05, intro0
    time.sleep(0.01)
    new = xv.save_channel_bookend("intro", clip(work / "new.mov.mp4", 9.0))
    assert new["stamp"] > old["stamp"]
    spec = xv.resolve_bookend(p.data, "intro")
    assert spec["file"] == str(Path(_CH) / "intro.mp4") and abs(xv.bookend_duration(spec) - 9.0) < 0.2, \
        ("the new clip, whole: the old trim does not cut it", spec)
    after = xv.open_project(p.dir).compile()
    intro1 = next(m for m in after["slides"] if m["id"] == xv.INTRO_ID)
    assert abs((intro1["t1"] - intro1["t0"]) - 9.0) < 0.25, ("the compiled cut follows the new upload", intro1)
    # A trim made after the upload counts; a trim-only change of the channel clip keeps its stamp.
    p.data["bookends"]["intro"].update(start=1.0, end=5.0, **{"for": new["stamp"]})
    assert xv.bookend_duration(xv.resolve_bookend(p.data, "intro")) == 4.0
    again = xv.save_channel_bookend("intro", None, start=0.5, end=8.0)
    assert again["stamp"] == new["stamp"] and xv.bookend_duration(xv.resolve_bookend(p.data, "intro")) == 4.0
    # A video set to its own file, or off, keeps that.
    assert xv.resolve_bookend({"bookends": {"intro": {"source": "off"}}}, "intro")["source"] == "off"
    gui = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    assert 'saved["for"] = _xv.load_channel_bookend(kind).get("stamp") or 0' in gui
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert "⬆️ Upload for every video" in ui and ">This video only<" in ui
    for name in ("explainer_video.py", "web_gui.py", "templates/index.html", "explainer_credibility.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    a new channel intro is every video's intro from then on, whole (an old trim does not cut it); "
          "a trim made after the upload counts; the cut follows the upload")
    print("PASS  the channel intro carries forward")


if __name__ == "__main__":
    main()
