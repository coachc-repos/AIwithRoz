"""A render with hidden scenes (user, 2026-12-09, of a 4K final: 74 s with no sound, and "the transitions are
adding static and noisy artifacts"):
  1. a part that begins with a new slide's own voice, its narration coming in later from deep in the file,
     keeps its sound (ffmpeg wrote 0.03 s of it);
  2. the presenter stays under her slide while the scene after a hidden stretch comes in (the effect turned
     from a black frame, and its grain showed on the black as white specks).
Run: venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_render_join_sound_and_presenter.py
"""
import os
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import explainer_video as xv  # noqa: E402


def _dur(path, kind):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", kind, "-show_entries", "stream=duration",
                        "-of", "csv=p=0", str(path)], capture_output=True, text=True)
    return float(r.stdout.strip().splitlines()[0])


def _level(path, ss, t=1.0):
    r = subprocess.run(["ffmpeg", "-hide_banner", "-ss", str(ss), "-t", str(t), "-i", str(path), "-vn",
                        "-af", "volumedetect", "-f", "null", "-"], capture_output=True, text=True)
    for line in r.stderr.splitlines():
        if "mean_volume" in line:
            return float(line.split("mean_volume:")[1].split("dB")[0])
    return -999.0


def test_sound():
    work = Path(tempfile.mkdtemp(prefix="xv-joinsound-"))
    run = lambda *a: subprocess.run(["ffmpeg", "-y", "-v", "error", *a], check=True)  # noqa: E731
    run("-f", "lavfi", "-i", "sine=frequency=330:sample_rate=48000:duration=240", "-ac", "2", str(work / "narration.wav"))
    run("-f", "lavfi", "-i", "sine=frequency=660:sample_rate=48000:duration=5.5", "-ac", "2", str(work / "talk.wav"))
    run("-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=40", "-c:v", "libx264", "-preset", "ultrafast",
        "-pix_fmt", "yuv420p", str(work / "v.mp4"))
    # The part as _slice_clock gives it: the new slide's hold first, then the narration from 153 s in.
    clock = {"total": 40.0, "gap_dur": 5.93,
             "pieces": [{"kind": "video", "wall0": 0.0, "dur": 5.93},
                        {"kind": "narr", "narr0": 153.16, "narr1": 187.23, "wall0": 5.93}]}
    talk = {"path": str(work / "talk.wav"), "audio": "clip", "offset": 0.3, "show": 5.48, "src_skip": 0.0, "seconds": 5.48}
    cmd = xv.build_paused_mux_cmd(work / "v.mp4", work / "narration.wav", work / "o.mp4", clock, [talk])
    text = " ".join(cmd)
    assert "-ss 153.160 -i" in text, "the narration is read from where the part's first piece starts"
    assert "atrim=0.000:34.070" in text, text
    subprocess.run(cmd, check=True)
    assert abs(_dur(work / "o.mp4", "a:0") - 40.0) < 0.1, f"the part's sound is whole ({_dur(work / 'o.mp4', 'a:0')} s)"
    assert _level(work / "o.mp4", 2) > -40 and _level(work / "o.mp4", 20) > -40 and _level(work / "o.mp4", 38) > -40
    # A stretch from the start reads the narration from 0, as before.
    plain = " ".join(xv.build_paused_mux_cmd(work / "v.mp4", work / "narration.wav", work / "o2.mp4",
                                             {"total": 10.0, "pieces": [{"kind": "narr", "narr0": 0.0, "narr1": 10.0, "wall0": 0.0}]}, []))
    assert "-ss" not in plain and "atrim=0.000:10.000" in plain
    # Two pieces keep their distance from each other.
    two = " ".join(xv.build_paused_mux_cmd(work / "v.mp4", work / "narration.wav", work / "o3.mp4",
                                           {"total": 30.0, "pieces": [{"kind": "narr", "narr0": 50.0, "narr1": 60.0, "wall0": 0.0},
                                                                      {"kind": "video", "wall0": 10.0, "dur": 5.0},
                                                                      {"kind": "narr", "narr0": 60.0, "narr1": 75.0, "wall0": 15.0}]}, []))
    assert "-ss 50.000 -i" in two and "atrim=0.000:10.000" in two and "atrim=10.000:25.000" in two
    print("ok: a part that begins with a slide's own voice keeps its narration")


def test_presenter():
    comp = {"slides": [{"id": "s13", "t0": 133.016, "t1": 141.136, "fx_dur": 0.75},
                       {"id": "s16", "t0": 164.296, "t1": 170.636, "fx_dur": 1.33},
                       {"id": "s30", "t0": 294.486, "t1": 302.446, "fx_dur": 0.95},
                       {"id": "s32", "t0": 308.706, "t1": 315.046, "fx_dur": 1.61},
                       {"id": "s40", "t0": 400.0, "t1": 410.0, "fx_dur": 0.9}],
            "host_windows": [{"t0": 132.966, "t1": 141.586, "layout": "full", "narr_lag": 75.586},
                             {"t0": 294.436, "t1": 302.896, "layout": "full", "narr_lag": 81.516},
                             {"t0": 399.95, "t1": 410.45, "layout": "right", "narr_lag": 81.516},
                             {"t0": 500.0, "t1": 510.45, "layout": "right", "narr_lag": 81.516, "pending": True}]}
    cut = [(141.136, 164.296), (302.446, 308.726), (390.0, 400.0), (505.0, 520.0)]
    got = xv.join_host_windows(comp, cut)
    add = [w for w in got["host_windows"] if w.get("join")]
    assert len(add) == 2, add
    a, b = add
    assert a["t0"] == 164.296 and abs(a["t1"] - (164.296 + 1.33 + 0.1)) < 0.002 and a["layout"] == "full"
    # Her footage goes on from where it was cut: the same footage second at the start of the tail.
    assert abs(a["still"] - (141.136 - 75.586 - 1 / 30)) < 0.002, "her last frame before the cut, held"
    assert b["t0"] == 308.726 and abs(b["t1"] - (308.706 + 1.61 + 0.1)) < 0.002
    assert len(comp["host_windows"]) == 4, "the compiled video itself is not changed"
    assert xv.join_host_windows(comp, []) is comp and xv.join_host_windows({"slides": []}, cut)["slides"] == []
    src = (ROOT / "explainer_video.py").read_text(encoding="utf-8")
    assert "seen = join_host_windows(seen, cut)" in src
    assert src.count("host=project.host_plan(seen, ") == 3, "sample, review and final use the windows the page has"
    print("ok: the presenter stays under the effect after a hidden stretch")


def test_container_copy():
    twin = ROOT.parent / "scriptcraft-app-v3-container" / "explainer_video.py"
    assert twin.read_bytes() == (ROOT / "explainer_video.py").read_bytes()
    print("ok: the container copy matches")


def test_old_slide_stays():
    """After a hidden stretch the page keeps the slide before it under the next scene's effect (2026-12-09: a
    4K final showed three joins where the effect played over a bare backdrop or a dark frame, with static)."""
    here = Path(__file__).resolve().parent.parent
    py = (here / "explainer_video.py").read_text(encoding="utf-8")
    rt = (here / "static/explainer/runtime.js").read_text(encoding="utf-8")
    s3 = (here / "static/explainer/scene3d.js").read_text(encoding="utf-8")
    fx = (here / "static/explainer/transitions.js").read_text(encoding="utf-8")
    assert 'seen = {**seen, "joins": [list(x) for x in cut]}' in py, "the render tells the page the hidden stretches"
    assert '"joins": [[round(float(a), 3), round(float(b), 3)] for a, b in compiled.get("joins") or []]' in py
    assert "(CFG.joins || []).forEach" in rt and "s.jn = +j[1]" in rt, "the page marks the slide before a stretch"
    assert "fx && s === fx.out && s.jn != null && t >= s.jn - 0.06" in rt, "that slide shows as the effect's old side"
    assert "if (endsAt(slides[i], v.t0)) out = slides[i];" in rt, "the end clip's effect finds it too"
    assert "(s.newSlide || (s.jn != null && t >= s.jn - 0.06) ? 1 : hostGapFade(t))" in rt, "her area stays open"
    assert "(fx.out.jn != null ? fx.out.t1 : fx.inn.t0) - 0.002" in s3, "a 3D scene's still is from its own end"
    assert "box, 'dark');    // paper tooth" in fx and "function darkGrain()" in fx, "no light specks from the ink wipe"
    assert "deep: runDeep(on)" in rt and "function runDeep(on)" in rt, "one backdrop darkness per run of flat slides"
    print("ok: the slide before a hidden stretch stays under the next effect")


if __name__ == "__main__":
    test_sound()
    test_presenter()
    test_old_slide_stays()
    test_container_copy()
    print("ALL OK")
