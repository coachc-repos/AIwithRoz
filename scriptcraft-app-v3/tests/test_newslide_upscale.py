"""⬆️ The new slides' presenter clips (the subscribe slide's) are upscaled to 4K with the others.

User, 2026-12-11: "the presenter clips in the scene for subscribe now never got upscaled to 4K".
The Topaz job only looked at the main presenter clips.

- The upscale's list and estimate include a new slide's clip that is not 4K yet.
- Its 4K copy goes on the slide after a check (same footage, same length); renders use the copy,
  the preview keeps the clip HeyGen made.
- A new clip for the slide drops the old clip and its 4K copy.
- A file that is not an upscale of the clip is refused.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_newslide_upscale.py
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(ROOT / APPS[0] / "tests"))
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

IID = "vi_0a1b2c3d"


def video(out: Path, size: str, src: str = "testsrc2", codec: str = "libx264") -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"{src}=size={size}:rate=30:duration=2",
                    "-c:v", codec, "-preset", "ultrafast", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


def project():
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="xv-newslide-up-")))
    clip = video(p.dir / "working" / "media" / f"newslide_host_{IID}_aaaaaa.mp4", "640x360")
    p.data["inserts"] = [{"id": IID, "after": "", "kind": "slide", "role": xv.SUBSCRIBE_ROLE,
                          "talk": {"text": "Thank you.", "made": 5.0},
                          "host": {"layout": "right", "frame": "", "file": clip.relative_to(p.dir).as_posix(),
                                   "seconds": 2.0, "w": 640, "h": 360, "voice_made": 5.0}}]
    p.save()
    return p, clip


def check_upscale() -> None:
    p, clip = project()
    todo = xv.insert_topaz_todo(p)
    assert [(t["insert"], t["h"], t["orig"]) for t in todo] == [(IID, 360, str(clip))], todo
    assert xv.insert_topaz_todo(p, ids=[]) == [] and xv.insert_topaz_todo(p, names=["other.mp4"]) == []
    assert xv.insert_host_clips(p)[0]["upscaled"] is False

    calls = []

    def fake(key, src, out, status, cancel, log, model, credit_retry=True):      # (no Topaz call)
        calls.append(Path(src).name)
        video(Path(out), "3840x2160")
        return {"out": str(out)}
    real, xv._topaz_tries = xv._topaz_tries, fake
    try:
        st = lambda *a, **k: None  # noqa: E731
        r = xv.presenter_topaz(p, "k", p.dir, st, threading.Event(), st)       # a video with no main clips
        assert r["upscaled"] == 1 and not r["failed"] and "1 of 1 clip(s) now 4K" in r["message"], r
        assert calls == [clip.name]
        rec = xv.inserts_of(p.data)[0]["host"]
        assert rec["orig"] == clip.relative_to(p.dir).as_posix() and rec["h"] == 2160 and rec["w"] == 3840, rec
        assert rec["file"].endswith("_starlight4k.mp4") and rec["voice_made"] == 5.0, rec
        ready = xv.insert_host_ready(p, xv.inserts_of(p.data)[0])
        assert ready["file"] == str(p.dir / rec["file"]) and ready["preview"] == str(clip), ready   # render / preview
        assert xv.insert_topaz_todo(p) == [] and xv.insert_host_clips(p)[0]["upscaled"] is True
        assert xv.presenter_topaz(p, "k", p.dir, st, threading.Event(), st)["upscaled"] == 0 and len(calls) == 1
        # A lesser model's copy is redone from the clip HeyGen made, with the better model.
        assert xv.insert_topaz_todo(p, "iris-2") == []
    finally:
        xv._topaz_tries = real
    print("ok    a new slide's presenter clip is upscaled; renders use the 4K copy, the preview the original")

    # A new clip for the slide drops the old clip and its 4K copy.
    up = p.dir / rec["file"]
    new = video(p.dir / "new.mp4", "640x360")
    xv.insert_set_host_clip(p, IID, new)
    h = xv.inserts_of(p.data)[0]["host"]
    assert "orig" not in h and h["h"] == 360 and not up.exists() and not clip.exists(), h
    assert len(xv.insert_topaz_todo(p)) == 1
    print("ok    a new clip replaces the old clip and its 4K copy, and is on the upscale list again")


def check_refused() -> None:
    p, clip = project()
    other = video(p.dir / "working" / "media" / "other_starlight4k.mp4", "3840x2160", src="smptebars")
    try:
        xv.insert_set_host_upscale(p, IID, other)
        raise AssertionError("another picture was taken as the upscale")
    except xv.InsertError:
        pass
    assert xv.inserts_of(p.data)[0]["host"]["h"] == 360
    print("ok    a file that is not an upscale of the clip is refused")


def check_wiring() -> None:
    for app in APPS:
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        for want in ("_xv.insert_topaz_todo(p, model)", '"new_slides": _xv.insert_host_clips(p)',
                     "insert_ids=ok_ids", 'x.get("preview") or x["file"]'):
            assert want in gui, (app, want)
        page = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert "h.parts.concat(h.new_slides || []).some(" in page and "'Subscribe slide'" in page, app
        assert (ROOT / app / "explainer_video.py").read_text(encoding="utf-8") == \
            (ROOT / APPS[0] / "explainer_video.py").read_text(encoding="utf-8"), app
    print("ok    the upscale button, its estimate and the make-clips run include the new slides' clips")


if __name__ == "__main__":
    check_upscale()
    check_refused()
    check_wiring()
    print("\nAll new-slide upscale checks passed.")
