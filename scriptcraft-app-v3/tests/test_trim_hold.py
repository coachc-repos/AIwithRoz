"""A trimmed clip's video slide holds the story for the clip's NEW length (user, 2026-12-27: "when trimming a clip and
putting it up front after moving it -- it will freeze at the end and keep going as if the clip is longer now before
the other scenes resume"). The compiled video is cached; the cache did not see a clip's length change. Offline."""
import json, os, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
import explainer_video as xv

p = xv.ensure_sample_project(tmp, "Trim hold")
rel = "working/media/yc_trim01.mp4"
(p.dir / "working" / "media").mkdir(parents=True, exist_ok=True)


def cut(seconds: float) -> None:
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=30:duration={seconds}",
                    "-f", "lavfi", "-i", f"sine=frequency=800:sample_rate=48000:duration={seconds}",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p.dir / rel)], check=True)


cut(8.0)
with p.lock:
    bundle = xv.load_youtube(p.data)
    bundle["clips"].append({"id": "yc_trim01", "video": "yt_x", "label": "Demo", "file": rel, "start": 0, "end": 8.0, "seconds": 8.0,
                            "width": 320, "height": 180, "has_audio": True, "audio": "mute", "slide": "", "status": "ready"})
    p.data["youtube"] = bundle
    p.save()
known = {m["id"] for m in p.compile()["slides"]}
rec = xv.insert_add(p, xv.INSERT_START, "yc_trim01", known=known)          # the clip opens the video


def hold() -> float:
    gap = next(g for g in p.compile()["clock"]["gaps"] if g.get("id") == rec["id"])
    return round(float(gap["wall1"]) - float(gap["wall0"]), 3)


first = hold()
assert 8.0 <= first <= 9.5, first
# the trim: the same clip id, the same file name, ready as before; shorter now
cut(3.0)
with p.lock:
    for c in p.data["youtube"]["clips"]:
        if c["id"] == "yc_trim01":
            c.update(start=2.0, end=5.0, seconds=3.0)
    p.save()
after = hold()
assert abs((first - after) - 5.0) < 0.05, (first, after)
slide = next(m for m in p.compile()["slides"] if m.get("id") == rec["id"])
assert abs((float(slide["t1"]) - float(slide["t0"])) - after) < 0.05, "the video slide is as long as its hold"
print(f"PASS  a trimmed clip's video slide holds for the clip's new length ({first} s, then {after} s)")
