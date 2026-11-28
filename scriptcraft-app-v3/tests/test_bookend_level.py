"""Intro and end clips at the narration's loudness (user, 2026-11-28: the end
clip came out 7 dB quieter and had to be fixed in DaVinci), plus a volume
setting on top, with a limiter so a raised clip cannot clip; the preview
plays it at the same level.

    python scriptcraft-app-v3/tests/test_bookend_level.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402


def ff(*args) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def lufs(path: Path, a: float = 0.0, b: float = 0.0) -> float:
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{a:.3f}"] + (["-to", f"{b:.3f}"] if b else [])
    r = subprocess.run(cmd + ["-i", str(path), "-vn", "-af", "ebur128=peak=true", "-f", "null", "-"],
                       capture_output=True, text=True)
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)[-1])


def peak(path: Path, a: float, b: float) -> float:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{a:.3f}", "-to", f"{b:.3f}", "-i", str(path),
                        "-vn", "-af", "astats=measure_perchannel=none:measure_overall=Peak_level", "-f", "null", "-"],
                       capture_output=True, text=True)
    return float(re.findall(r"Peak level dB:\s*(-?[\d.]+)", r.stderr)[-1])


def main() -> None:
    work = Path(tempfile.mkdtemp(prefix="xv-booklvl-"))
    # Narration at the target (-14 LUFS), an end clip 7 dB quieter with a loud spike.
    src = work / "n_src.wav"
    ff("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=6", "-ac", "2", str(src))
    xv.normalize_audio(src, work / "narration.wav", work / "narration.m4a")
    end = work / "end.mp4"
    ff("-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=4", "-f", "lavfi", "-i",
       "sine=frequency=330:sample_rate=48000:duration=4", "-filter_complex",
       "[1:a]volume='if(between(t,1.0,1.05),8,1)':eval=frame,aformat=channel_layouts=stereo,"
       "loudnorm=I=-21:TP=-1:LRA=11[a]", "-map", "0:v", "-map", "[a]", "-c:v", "libx264", "-pix_fmt", "yuv420p",
       "-c:a", "aac", "-shortest", str(end))
    measured = xv.clip_loudness(end, 0.0, 4.0)
    assert measured is not None and -23.5 < measured < -18.5, measured
    side = end.with_name(end.name + ".loudness.json")
    assert side.is_file() and xv.clip_loudness(end, 0.0, 4.0) == measured, "kept next to the file"
    spec = {"source": "custom", "file": str(end), "seconds": 4.0, "start": 0.0, "end": None, "audio": "clip"}
    g = xv.bookend_gain_db(spec)
    plain = xv.BOOKEND_TARGET_LUFS - measured
    assert plain - 0.05 <= g <= plain + 3, (g, measured)       # plus what the limiter takes off its spike
    assert xv.bookend_gain_db({**spec, "volume": 3}) == round(g + 3, 1)
    assert xv.bookend_gain_db({**spec, "volume": 40}) == round(min(xv.BOOKEND_GAIN_RANGE[1], g + xv.BOOKEND_VOLUME_RANGE[1]), 1)
    assert xv.bookend_gain_db({**spec, "source": "off"}) == 0.0
    silent = work / "silent.mp4"
    ff("-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(silent))
    assert xv.bookend_gain_db({**spec, "file": str(silent), "seconds": 2.0}) == 0.0, "no sound: left alone"
    # The mux: narration 0-6 s, then the end clip at the narration's loudness, its spike limited.
    clock = xv.narration_clock(6.0, hook_end=0, intro_dur=0, end_dur=0, tail=0)
    clock["pieces"].append({"kind": "end", "wall0": 6.0, "dur": 4.0})
    clock["total"] = 10.0
    item = {"path": str(end), "audio": "clip", "sound_fade": False, "gain_db": g, "offset": 6.0, "show": 4.0,
            "src_skip": 0.0, "seconds": 4.0}
    cmd = xv.build_paused_mux_cmd(work / "v.mp4", work / "narration.wav", work / "o.mp4", clock, [item])
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert f"volume={10 ** (g / 20):.4f},alimiter=limit={xv.BOOKEND_PEAK_LIMIT}" in graph, graph
    ff("-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=10", "-c:v", "libx264", "-pix_fmt", "yuv420p",
       str(work / "v.mp4"))
    subprocess.run(cmd, check=True)
    n, e = lufs(work / "o.mp4", 0.5, 5.5), lufs(work / "o.mp4", 6.0, 10.0)
    assert abs(n - e) < 1.2, (n, e)
    assert peak(work / "o.mp4", 6.9, 7.2) < -0.5, peak(work / "o.mp4", 6.9, 7.2)
    # Turned down 6 dB from matched.
    item2 = {**item, "gain_db": xv.bookend_gain_db({**spec, "volume": -6})}
    subprocess.run(xv.build_paused_mux_cmd(work / "v.mp4", work / "narration.wav", work / "o2.mp4", clock, [item2]),
                   check=True)
    e2 = lufs(work / "o2.mp4", 6.0, 10.0)
    assert 3.5 < e - e2 < 7.5, (e, e2)           # less limiting at the lower level
    # Through bookend_overlay_items (what the render uses).
    comp = {"clock": {"end": {"wall0": 6.0, "wall1": 10.0, "dur": 4.0}}, "slides": []}
    items = xv.bookend_overlay_items(comp, None, spec)
    assert len(items) == 1 and items[0]["gain_db"] == g, items
    # The preview and the dialog.
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for s in ("function _xvBookLevel(el, lin)", "async function xvBookVolume(kind, db)",
                  "Math.pow(10, (+b.gain_db || 0) / 20)", "Math.pow(10, (+bk.gain_db || 0) / 20)",
                  "Matched to the narration"):
            assert s in html, s
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert '"volume": _xv.bookend_volume(spec), "lufs": lufs,' in gui and 'if "volume" in data:' in gui
    for name in ("explainer_video.py", "web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print(f"ok    end clip measured {measured:.1f} LUFS → {g:+.1f} dB: {e:.1f} vs narration {n:.1f} LUFS, spike limited; "
          f"-6 dB setting → {e2:.1f}")
    print("PASS  intro / end clips at the narration's loudness, with a volume setting and a limiter")


if __name__ == "__main__":
    main()
