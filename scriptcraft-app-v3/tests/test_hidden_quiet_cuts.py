"""No sound of a hidden scene in the video (user, 2026-12-08: "when slides are hidden there is sometimes an audio
artifact that peaks through - make sure those are removed or faded out as I don't want them in final render").

A slide starts 0.35 s before its first word; the last word of the slide before it often runs about 0.1 s past
that point. So the end of a hidden stretch moves on to the first quiet moment (the end of the hidden scene's
last word is not heard), and in a render the visible scene's own last word ends over the join.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_hidden_quiet_cuts.py
"""
from __future__ import annotations

import array
import math
import os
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

TMP = Path(tempfile.mkdtemp(prefix="quiet-cuts-"))
# "Words": sound 0-1.10, 1.50-2.60 and 3.00-4.00 s. The slides change at 1.00 and 2.50, inside a word's end.
SOUND = ((0.0, 1.10), (1.50, 2.60), (3.00, 4.00))


def ffmpeg(*args) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def narration() -> Path:
    on = "+".join(f"between(t,{a},{b})" for a, b in SOUND)
    out = TMP / "narration.m4a"
    ffmpeg("-f", "lavfi", "-i", f"aevalsrc='0.25*sin(2*PI*220*t)*({on})':s=48000:d=4.0", "-ac", "2", "-c:a", "aac", "-b:a", "192k", str(out))
    return out


def level(path: Path, a: float, b: float) -> float:
    """dBFS of [a, b] of a file's sound."""
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}", "-ac", "1", "-ar", "16000",
                          "-f", "s16le", "-"], capture_output=True, check=True).stdout
    pcm = array.array("h")
    pcm.frombytes(raw[:len(raw) // 2 * 2])
    rms = math.sqrt(sum(x * x for x in pcm) / max(1, len(pcm))) / 32768
    return 20 * math.log10(max(rms, 1e-6))


def compiled_of(path: Path, gaps=()) -> dict:
    return {"slides": [{"id": "s01", "t0": 0.0, "t1": 1.0}, {"id": "s02", "t0": 1.0, "t1": 2.5}, {"id": "s03", "t0": 2.5, "t1": 4.0}],
            "start": 0.0, "end": 4.0, "narration_file": str(path), "clock": {"gaps": list(gaps), "narr_end": 4.0}}


def check_quiet(path: Path) -> None:
    assert 0.09 <= xv.quiet_after(str(path), 1.0) <= 0.14, xv.quiet_after(str(path), 1.0)      # the word ends 0.10 s on
    assert xv.quiet_after(str(path), 1.2) == 0, "quiet at the cut: nothing moves"
    assert xv.quiet_after(str(path), 1.6) == 0, "speech that runs on past the reach: nothing moves"
    assert xv.quiet_after(str(TMP / "none.m4a"), 1.0) == 0
    comp = compiled_of(path)
    (a, b), = xv.hidden_ranges(comp, ["s02"])
    assert a == 1.0 and 2.59 <= b <= 2.64, (a, b)            # the start stays; the end is past the hidden word
    assert xv.visible_spans(comp, ["s02"]) == [(0.0, 1.0), (b, 4.0)]
    # Without the narration file (an old compile), and beside a video slide: the slide's own times.
    assert xv.hidden_ranges({**comp, "narration_file": ""}, ["s02"]) == [(1.0, 2.5)]
    held = compiled_of(path, gaps=[{"kind": "video", "id": "vi_x", "wall0": 2.5, "wall1": 2.5, "dur": 0.0}])
    assert xv.hidden_ranges(held, ["s02"]) == [(1.0, 2.5)], xv.hidden_ranges(held, ["s02"])
    tails = xv.join_tails(comp, [(0.0, 1.0), (b, 4.0)], [1.0, round(4.0 - b, 3)])
    assert len(tails) == 1 and tails[0]["n"] == 1.0 and 0.09 <= tails[0]["d"] <= 0.14, tails
    assert xv.join_tails(comp, [(0.0, 1.2), (b, 4.0)], [1.2, 1.4]) == [None], "quiet where the part ends: no tail"
    print(f"ok    a hidden stretch ends where the hidden word has ended ({b:.2f} s, the slide ends at 2.50); "
          f"the word cut at its start goes on for {tails[0]['d']:.2f} s")
    return b, tails


def check_join(path: Path, b: float, tails: list) -> None:
    parts, secs = [], [1.0, round(round((4.0 - b) * 30) / 30, 4)]
    for k, (start, dur) in enumerate(((0.0, secs[0]), (b, secs[1]))):
        part = TMP / f"part_{k:02d}.mp4"
        ffmpeg("-f", "lavfi", "-i", f"testsrc2=size=160x90:rate=30:duration={dur}", "-ss", f"{start:.3f}", "-t", f"{dur:.3f}", "-i", str(path),
               "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(part))
        parts.append(part)
    plain = xv.build_join_cmd(parts, secs, TMP / "x.mp4", TMP / "parts.txt")
    assert "amix" not in " ".join(plain) and str(path) not in plain, "no tails: the join is as it was"
    cmd = " ".join(xv.build_join_cmd(parts, secs, TMP / "x.mp4", TMP / "parts.txt", tails, path))
    assert "amix=inputs=2:duration=first:normalize=0[aout]" in cmd and "adelay=988|988" in cmd and f"-i {path}" in cmd, cmd
    old = xv.join_parts(parts, secs, TMP / "old.mp4", crf=30)
    new = xv.join_parts(parts, secs, TMP / "new.mp4", crf=30, tails=tails, narration=path)
    # The joined file: 0-1.0 is the first scene, then the third (its word starts about 0.38 s later).
    assert level(old, 1.02, 1.08) < -45, "before: the first scene's last word stopped dead at the cut"
    assert level(new, 1.02, 1.08) > -25, level(new, 1.02, 1.08)               # now it ends over the join
    assert level(new, 1.16, 1.33) < -45, level(new, 1.16, 1.33)               # then quiet: nothing of the hidden scene
    assert level(new, 1.45, 1.9) > -25 and level(new, 0.5, 0.9) > -25
    assert abs(float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(new)],
                                    capture_output=True, text=True).stdout) - sum(secs)) < 0.08
    # The old cut, for the record: the hidden scene's last word was heard right after the join.
    raw = TMP / "raw_part.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30:duration=1.5", "-ss", "2.5", "-t", "1.5", "-i", str(path),
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(raw))
    leak = xv.join_parts([parts[0], raw], [1.0, 1.5], TMP / "leak.mp4", crf=30)
    assert level(leak, 1.02, 1.08) > -25, "the test's own check: cut at the slide's time, the hidden word is heard"
    print(f"ok    joined render: the last word ends over the join ({level(new, 1.02, 1.08):.0f} dB), then quiet "
          f"({level(new, 1.16, 1.33):.0f} dB) until the next scene speaks")




def check_end_pause(path: Path) -> None:
    """A breath before the end clip when the scenes before it are hidden (user, 2026-12-08: "make sure there is a
    pause right before the end clip so its a smoother transition in case I'm hiding slides")."""
    comp = {"clock": {"end": {"wall0": 10.0, "wall1": 14.0}}}
    assert xv.end_pause_joins(comp, [(0.0, 4.0), (6.0, 8.0), (10.0, 14.0)]) == [1]          # hidden: 8-10, then the end clip
    assert xv.end_pause_joins(comp, [(0.0, 4.0), (6.0, 14.0)]) == [], "nothing hidden before the end clip: no pause"
    assert xv.end_pause_joins(comp, [(0.0, 4.0), (10.0, 14.0)]) == [0]
    assert xv.end_pause_joins({"clock": {}}, [(0.0, 4.0), (10.0, 14.0)]) == [], "no end clip: no pause"
    part = TMP / "pp_00.mp4"
    ffmpeg("-f", "lavfi", "-i", "testsrc2=size=160x90:rate=30:duration=1.0", "-ss", "0", "-t", "1.0", "-i", str(path),
           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p", "-c:v", "libx264", "-preset", "faster", "-crf", "30",
           "-x264-params", "aq-mode=3:rc-lookahead=12", "-threads", "3", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-colorspace", "bt709", "-c:a", "aac", "-shortest", str(part))
    hold = xv.hold_part(part, 30, round(xv.END_PAUSE * 30) / 30)
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(hold)],
                               capture_output=True, text=True).stdout)
    assert abs(dur - xv.END_PAUSE) < 0.08 and level(hold, 0.1, xv.END_PAUSE - 0.1) < -80, dur
    assert xv._video_fingerprint(hold) == xv._video_fingerprint(part) != "", "the hold is copied into the join like any part"
    # The held picture is the part's last frame.
    def frame(src: Path, at: str) -> bytes:
        return subprocess.run(["ffmpeg", "-v", "error", *at.split(), "-i", str(src), "-frames:v", "1", "-f", "rawvideo", "-pix_fmt", "gray", "-"],
                              capture_output=True, check=True).stdout
    last, held, first = frame(part, "-sseof -0.04"), frame(hold, "-ss 0.4"), frame(part, "-ss 0")
    diff = lambda a, b: sum(abs(x - y) for x, y in zip(a, b)) / max(1, len(a))        # noqa: E731
    assert diff(last, held) < 4 < diff(first, held), (diff(last, held), diff(first, held))
    out = xv.join_parts([part, hold, part], [1.0, round(xv.END_PAUSE * 30) / 30, 1.0], TMP / "paused.mp4", crf=30)
    assert level(out, 1.1, 1.0 + xv.END_PAUSE - 0.1) < -60 and level(out, 1.0 + xv.END_PAUSE + 0.2, 1.0 + xv.END_PAUSE + 0.8) > -25
    print(f"ok    hidden scenes before the end clip: the last picture is held {xv.END_PAUSE} s in silence, then the end clip")


if __name__ == "__main__":
    src = narration()
    b, tails = check_quiet(src)
    check_join(src, b, tails)
    check_end_pause(src)
    for name in ("explainer_video.py",):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("PASS  hidden scenes: no sound of them in the video, and no word cut short beside them")
