"""Video slides: a whole slide after a slide that plays a clip large in the
middle while the narration waits, then the narration goes on.

The clip plays with its own sound, or (a demo) with a talk track the user
writes and their ElevenLabs voice reads; then the voice sets the length (the
video holds its last frame if shorter, is cut where the voice ends if
longer). No network: ElevenLabs is faked. The render checks need Chrome and
ffmpeg.

    python scriptcraft-app-v3/tests/test_video_slides.py
"""
from __future__ import annotations

import io
import json
import os
import re
import struct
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
import explainer_video as xv  # noqa: E402
import explainer_articles as xa  # noqa: E402
import explainer_scenes3d as s3d  # noqa: E402

WORDS = "Elon Musk said one founder can run a company with bots so let me show you then we test it step by step".split()
RAW = ('<section id="s01" data-at="Elon Musk said one" data-kind="slide"><h1 class="h1">The claim</h1></section>\n'
       '<section id="s02" data-at="then we test it" data-kind="slide"><h1 class="h1">The test</h1></section>')


def ffmpeg(*args) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True)


def tone(path: Path, hz: int, seconds: float) -> Path:
    ffmpeg("-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate=48000:duration={seconds}", "-ac", "2", str(path))
    return path


def make_project(folder: Path, title: str = "Video slide test"):
    words, t = [], 0.0
    for w in WORDS:
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3
    folder.mkdir(parents=True, exist_ok=True)
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.data.update(title=title, audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(RAW), "build", "first")
    return p


def add_clip(p, seconds: float = 2.0, hz: int = 1000, cid: str = "yc_demo1") -> dict:
    rel = f"working/media/{cid}.mp4"
    (p.dir / "working" / "media").mkdir(parents=True, exist_ok=True)
    ffmpeg("-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=30:duration={seconds}",
           "-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate=48000:duration={seconds}",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(p.dir / rel))
    rec = {"id": cid, "video": "yt_x", "label": "Demo", "file": rel, "start": 0, "end": seconds,
           "seconds": seconds, "width": 320, "height": 180, "has_audio": True, "audio": "mute",
           "slide": "", "status": "ready"}
    with p.lock:
        bundle = xv.load_youtube(p.data)
        bundle["clips"].append(rec)
        p.data["youtube"] = bundle
        p.save()
    return rec


def check_clock() -> None:
    c = xv.narration_clock(20.0, hook_end=4.0, intro_dur=3.0, end_dur=2.0,
                           gaps=[{"kind": "video", "id": "vi_aaaaaa", "at": 10.0, "dur": 5.0}])
    assert [p["kind"] for p in c["pieces"]] == ["narr", "intro", "narr", "video", "narr", "end"], c["pieces"]
    assert c["narr_covered"] == [(0.0, 4.0), (4.0, 10.0), (10.0, 20.0)], "every narration second once"
    assert [(g["id"], g["wall0"], g["wall1"]) for g in c["gaps"]] == [(xv.INTRO_ID, 4.0, 7.0), ("vi_aaaaaa", 13.0, 18.0)]
    assert c["gap_dur"] == 8.0 and c["picture_end"] == 28.0 and c["total"] == 30.0
    assert c["pieces"][4]["wall0"] == 18.0 and c["pieces"][5]["wall0"] == 28.0
    # Wall to narration: the gaps that ended before.
    assert xv.narr_lag(c, 2.0) == 0 and xv.narr_lag(c, 8.0) == 3.0 and xv.narr_lag(c, 19.0) == 8.0
    # The old intro-only clock still reads.
    assert xv.narr_lag({"intro_dur": 3.0, "hook_end": 4.0}, 8.0) == 3.0
    # Articles and 3D scenes: a slide after both gaps is behind the narration by both.
    assert xa.narration_lag(18.0, c) == 8.0 and xa.narration_lag(7.5, c) == 3.0 and xa.narration_lag(2.0, c) == 0.0
    assert s3d._shift_of({"t0": 18.0}, {"clock": c}) == 8.0
    sliced = xv._slice_clock(c, 12.0, 8.0)
    assert [p["kind"] for p in sliced["pieces"]][:2] == ["narr", "video"], sliced["pieces"]


def check_bookends() -> None:
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-vs-")))
    comp = json.loads(json.dumps(p.compile()))
    s1, s2 = comp["slides"]
    comp["host_windows"] = [{"t0": s1["t0"], "t1": s2["t1"], "layout": "pip"}]
    bi, bo = xv.INSERT_BEAT_IN, xv.INSERT_BEAT_OUT
    out = xv.apply_bookends(comp, inserts=[{"id": "vi_aaaaaa", "after": "s01", "dur": 4.0, "label": "🎬 Demo"},
                                           {"id": "vi_bbbbbb", "after": "s09", "dur": 3.0}])
    ids = [s["id"] for s in out["slides"]]
    assert ids == ["s01", "vi_aaaaaa", "s02"], ids
    vs = out["slides"][1]
    # The video slide comes up as the narration stops: in its first beat the video comes in, then
    # plays, and in its last beat it goes out; the next slide comes up as the narration goes on
    # (2026-11-28: the slide before, held for the beat, froze its presenter).
    assert vs["kind"] == "video" and vs["insert"] and vs["media"] and vs["t0"] == round(s1["t1"], 3), vs
    assert vs["lead"] == bi and vs["trail"] == bo, vs
    assert out["slides"][0]["t1"] == vs["t0"] and abs(vs["t1"] - vs["t0"] - (bi + 4.0 + bo)) < 1e-6
    assert out["slides"][2]["t0"] == vs["t1"], "the next slide comes up as the narration goes on"
    assert abs(out["slides"][2]["t1"] - (s2["t1"] + bi + 4.0 + bo)) < 1e-6
    g = out["clock"]["gaps"][0]
    assert g["at"] == round(s1["t1"], 3) and abs(g["dur"] - (bi + 4.0 + bo)) < 1e-6, g
    assert g["wall0"] == vs["t0"] and g["wall1"] == vs["t1"] == g["next0"], "the video slide covers the whole hold"
    html = out["html"]
    assert html.index('id="s01"') < html.index('id="vi_aaaaaa"') < html.index('id="s02"')
    assert 'data-kind="video"' in html and f'data-t0="{vs["t1"]:.3f}"' in html
    assert re.search(r'<section[^>]*id="s01"[^>]*data-t1="' + f"{vs['t0']:.3f}" + '"', html)
    ws = out["host_windows"]
    assert len(ws) == 2 and ws[0]["t1"] == round(s1["t1"], 3) and abs(ws[1]["narr_lag"] - (bi + 4.0 + bo)) < 1e-6, ws
    # Where the video plays (and its sound): inside the beats.
    assert out["clock"]["inserts"] == [{"id": "vi_aaaaaa", "wall0": round(vs["t0"] + bi, 3),
                                        "wall1": round(vs["t1"] - bo, 3), "dur": 4.0}], out["clock"]["inserts"]
    assert out["clock"]["intro"] is None and out["end"] == out["clock"]["total"]
    assert out["slides"][0]["narr_t1"] == round(s1["t1"], 3) and out["slides"][2]["narr_t1"] == round(s2["t1"], 3)
    assert xv.slide_narr_end(out["slides"][0], out["clock"]) == round(s1["t1"], 3)
    # With the intro after the same slide: the intro first, then the video slide
    # (no beat between them), then a beat before the narration goes on.
    comp2 = json.loads(json.dumps(p.compile()))
    out2 = xv.apply_bookends(comp2, intro={"source": "custom", "file": "/tmp/i.mp4", "seconds": 2.0}, after="s01",
                             inserts=[{"id": "vi_aaaaaa", "after": "s01", "dur": 4.0}])
    assert [s["id"] for s in out2["slides"]] == ["s01", xv.INTRO_ID, "vi_aaaaaa", "s02"]
    # A breath before the intro (user, 2026-12-14: "a slightly longer pause right before the intro video is
    # added after the hook"): the slide before it stays up through it, with no sound; the clip plays after it.
    ib = xv.INTRO_BEAT_IN
    assert ib == 0.5
    assert out2["slides"][0]["t1"] == out2["slides"][1]["t0"] == round(s1["t1"] + ib, 3)
    assert out2["clock"]["intro"] == {"wall0": round(s1["t1"] + ib, 3), "wall1": round(s1["t1"] + ib + 2.0, 3), "dur": 2.0}
    assert out2["slides"][2]["t0"] == out2["slides"][1]["t1"] and out2["slides"][3]["t0"] == out2["slides"][2]["t1"]
    assert abs(out2["slides"][3]["t0"] - (s2["t0"] + ib + 6 + bo)) < 1e-6
    assert len(out2["clock"]["gaps"]) == 2 and abs(out2["clock"]["gap_dur"] - (ib + 6.0 + bo)) < 1e-6
    # (the narration stops at the slide's last word and goes on after the clip: none of it plays in the breath)
    n = [x for x in out2["clock"]["pieces"] if x["kind"] == "narr"]
    assert n[0]["narr1"] == n[1]["narr0"] == round(s1["t1"], 3) and abs(n[1]["wall0"] - (s1["t1"] + ib + 6 + bo)) < 1e-6
    # The beats can be turned off: the old timing.
    comp3 = json.loads(json.dumps(p.compile()))
    out3 = xv.apply_bookends(comp3, inserts=[{"id": "vi_aaaaaa", "after": "s01", "dur": 4.0}], beat_in=0, beat_out=0)
    assert out3["slides"][1]["t0"] == round(s1["t1"], 3) and abs(out3["slides"][2]["t0"] - (s2["t0"] + 4.0)) < 1e-6
    # A video after the last slide: no beats, after the whole narration.
    comp4 = json.loads(json.dumps(p.compile()))
    out4 = xv.apply_bookends(comp4, inserts=[{"id": "vi_cccccc", "after": "s02", "dur": 2.0}], words=json.loads(p.read("words.json")))
    assert out4["slides"][-1]["id"] == "vi_cccccc" and out4["slides"][-1]["t0"] == round(s2["t1"], 3)
    # The 3D looks fill the frame for it.
    import explainer_styles as xs
    assert [vs["t0"], vs["t1"]] in [list(x) for x in xs.stage_flat(out, [], [])] or any(
        a <= vs["t0"] and b >= vs["t1"] for a, b in xs.stage_flat(out, [], []))


def check_start() -> None:
    """A video slide (or a new slide) at the very beginning (user, 2026-12-04: "I need to be able to
    add a slide at the very beginning, a video slide at the very beginning, or just any slide at the
    very beginning, but mostly a video at the very beginning, before the very first scene even
    starts"). It plays from 0:00 with no beat of silence before it; the narration and every slide
    start when it ends."""
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-vs-start-")))
    comp = json.loads(json.dumps(p.compile()))
    s1, s2 = comp["slides"]
    comp["host_windows"] = [{"t0": s1["t0"], "t1": s2["t1"], "layout": "pip"}]
    bo = xv.INSERT_BEAT_OUT
    out = xv.apply_bookends(comp, inserts=[{"id": "vi_start1", "after": xv.INSERT_START, "dur": 4.0, "label": "🎬 Cold open"}])
    assert [s["id"] for s in out["slides"]] == ["vi_start1", "s01", "s02"], [s["id"] for s in out["slides"]]
    vs, a, b = out["slides"]
    assert vs["kind"] == "video" and vs["insert"] and vs["media"], vs
    assert vs["t0"] == round(s1["t0"], 3) == 0.0 and vs["lead"] == 0.0 and vs["trail"] == bo, vs
    assert abs(vs["t1"] - (4.0 + bo)) < 1e-6 and a["t0"] == vs["t1"], "the first slide comes up as the narration starts"
    assert abs(a["t1"] - (s1["t1"] + 4.0 + bo)) < 1e-6 and abs(b["t0"] - (s2["t0"] + 4.0 + bo)) < 1e-6
    assert abs(b["t1"] - (s2["t1"] + 4.0 + bo)) < 1e-6, "every slide waits for it"
    g = out["clock"]["gaps"][0]
    assert g["at"] == 0.0 and g["wall0"] == 0.0 and abs(g["dur"] - (4.0 + bo)) < 1e-6 and g["wall1"] == vs["t1"] == g["next0"], g
    assert out["clock"]["inserts"] == [{"id": "vi_start1", "wall0": 0.0, "wall1": 4.0, "dur": 4.0}], out["clock"]["inserts"]
    assert out["end"] == out["clock"]["total"] and abs(out["end"] - (comp["end"] if False else s2["t1"] + 4.0 + bo)) < 0.5
    assert a["narr_t1"] == round(s1["t1"], 3) and xv.slide_narr_end(a, out["clock"]) == round(s1["t1"], 3)
    html = out["html"]
    assert html.index('id="vi_start1"') < html.index('id="s01"') < html.index('id="s02"'), "its section stands first"
    assert re.search(r'<section[^>]*id="vi_start1"[^>]*data-kind="video"', html) or \
        re.search(r'<section[^>]*data-kind="video"[^>]*id="vi_start1"', html)
    assert re.search(r'<section[^>]*id="s01"[^>]*data-t0="' + f"{vs['t1']:.3f}" + '"', html), "the first slide's section starts after it"
    (w,) = out["host_windows"]
    assert abs(w["t0"] - a["t0"]) < 1e-6 and abs(w["narr_lag"] - (4.0 + bo)) < 1e-6, ("the presenter keeps the narration's clock", w)
    # With a video after the first slide too, and the intro: each in its place.
    comp2 = json.loads(json.dumps(p.compile()))
    out2 = xv.apply_bookends(comp2, intro={"source": "custom", "file": "/tmp/i.mp4", "seconds": 2.0}, after="s01",
                             inserts=[{"id": "vi_aaaaaa", "after": "s01", "dur": 3.0},
                                      {"id": "vi_start1", "after": xv.INSERT_START, "dur": 4.0},
                                      {"id": "vi_start2", "after": xv.INSERT_START, "dur": 1.5}])
    ids2 = [s["id"] for s in out2["slides"]]
    assert ids2 == ["vi_start1", "vi_start2", "s01", xv.INTRO_ID, "vi_aaaaaa", "s02"], ids2
    for u, v in zip(out2["slides"], out2["slides"][1:]):
        assert abs(u["t1"] - v["t0"]) < 1e-6, ("back to back", u["id"], v["id"])
    assert out2["slides"][0]["t0"] == 0.0 and out2["slides"][0]["trail"] == 0.0 and out2["slides"][1]["trail"] == bo
    h2 = out2["html"]
    assert h2.index('id="vi_start1"') < h2.index('id="vi_start2"') < h2.index('id="s01"') < h2.index('id="vi_aaaaaa"') < h2.index('id="s02"')
    # A new slide there: its own section first.
    comp3 = json.loads(json.dumps(p.compile()))
    own = '<section id="vi_new001" data-at="Welcome" data-kind="slide"><h1 class="h1">Welcome</h1></section>'
    out3 = xv.apply_bookends(comp3, inserts=[{"id": "vi_new001", "after": xv.INSERT_START, "dur": 2.0, "kind": "slide",
                                              "section": {"html": own, "kind": "slide", "made": True},
                                              "talk": {"text": "Welcome to the channel."}}])
    first = out3["slides"][0]
    assert first["id"] == "vi_new001" and first["new_slide"] and first["kind"] == "slide" and first["t0"] == 0.0, first
    assert first["lead"] == 0.0 and first["trail"] == min(bo, xv.INSERT_SLIDE_BEAT_OUT)
    assert out3["html"].index('id="vi_new001"') < out3["html"].index('id="s01"') and 'data-newslide="1"' in out3["html"]
    # In the project: added, kept, played first; an unknown slide is still refused.
    clip = add_clip(p, seconds=2.0)
    known = {"s01", "s02"}
    rec = xv.insert_add(p, xv.INSERT_START, clip["id"], known=known)
    assert rec["after"] == xv.INSERT_START == "@start"
    try:
        xv.insert_add(p, "@nowhere", clip["id"], known=known)
        raise AssertionError("an unknown place is refused")
    except xv.InsertError:
        pass
    live = p.compile()
    assert [s["id"] for s in live["slides"]] == [rec["id"], "s01", "s02"] and live["slides"][0]["t0"] == 0.0
    pv = [c for c in xv.preview_clip_payloads(p, live, lambda rel: "/f/" + rel) if c["slide"] == rec["id"]]
    assert pv and pv[0]["place"] == xv.INSERT_PLACE and abs(pv[0]["t0"]) < 1e-6, pv
    # The 3D pattern counts it before the first slide.
    assert s3d._order(p)[0] == rec["id"] == s3d._order(p, compiled=live)[0], s3d._order(p)
    new = xv.insert_add(p, xv.INSERT_START, "", known=known, kind="slide")
    assert new["kind"] == "slide" and new["after"] == xv.INSERT_START
    # A slide AFTER that video (user, 2026-12-04: "I need to be able to add a slide after the video clip at the
    # very beginning so I can add a small script to comment about the video that just played and that will
    # allow me to also add the presenter there as well"): it takes the video's place in the video and stands
    # right behind it in the order they play in, also ahead of what was added at the beginning later.
    talk = xv.insert_add(p, rec["id"], "", known=known, kind="slide", text="That was the clip. Here is why it matters.")
    assert talk["kind"] == "slide" and talk["after"] == xv.INSERT_START and talk["follows"] == rec["id"], talk
    order = [v["id"] for v in xv.inserts_of(p.data)]
    assert order == [rec["id"], talk["id"], new["id"]], ("behind the video it follows, ahead of the later one", order)
    more = xv.insert_add(p, rec["id"], clip["id"], known=known)             # one more after the same video: behind the first follower
    assert [v["id"] for v in xv.inserts_of(p.data)] == [rec["id"], talk["id"], more["id"], new["id"]]
    chain = xv.insert_add(p, talk["id"], "", known=known, kind="slide")      # and one after the comment slide itself
    assert chain["follows"] == talk["id"] and chain["after"] == xv.INSERT_START
    assert [v["id"] for v in xv.inserts_of(p.data)] == [rec["id"], talk["id"], chain["id"], more["id"], new["id"]]
    # After a video slide that follows a real slide: the same slide's place.
    mid = xv.insert_add(p, "s01", clip["id"], known=known)
    after_mid = xv.insert_add(p, mid["id"], "", known=known, kind="slide")
    assert after_mid["after"] == "s01" and after_mid["follows"] == mid["id"]
    # Taking the video away leaves what followed it in its place (it follows nothing, or what the video followed).
    xv.insert_remove(p, talk["id"])
    left = {v["id"]: v for v in xv.inserts_of(p.data)}
    assert left[chain["id"]].get("follows") == rec["id"], "what followed the removed slide now follows what that one followed"
    xv.insert_remove(p, rec["id"])
    left = {v["id"]: v for v in xv.inserts_of(p.data)}
    assert "follows" not in left[chain["id"]] and "follows" not in left[more["id"]] and left[chain["id"]]["after"] == xv.INSERT_START
    ui = (ROOT / "scriptcraft-app-v3" / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ("_xvArrangeCell(m, running) + _xvInsertCells(m, running) + zoomCells\n                    + _xvInsertAddCell(m, running) + '</div>'",
                   "filter(v => (v.follows || v.after) === m.id && v.kind === 'slide' && !v.ready)",
                   "/^vi_/.test(after) ? 'after that slide'"):
        assert needle in ui, needle
    gui = (ROOT / "scriptcraft-app-v3" / "web_gui.py").read_text(encoding="utf-8")
    assert '"follows": rec.get("follows") or ""' in gui
    print("ok    a video slide or a new slide at the very beginning: it plays from 0:00, the narration and every slide start after it; "
          "a slide can be added after a video slide (or a new slide) and plays right behind it")


def check_speech_cut() -> None:
    """The narration stops after the slide's last word (2026-11-27: the video
    slide after s34 cut "accurate" off, then played it after the video). A
    slide ends LEAD before the next slide's first word; with a short breath that
    is inside the last word."""
    # The user's s34 -> s35: "... they are accurate." / "Number four."
    words = [{"text": "they", "start": 348.98, "end": 349.08}, {"text": "are", "start": 349.12, "end": 349.22},
             {"text": "accurate.", "start": 349.32, "end": 349.72}, {"text": "Number", "start": 349.90, "end": 350.10},
             {"text": "four.", "start": 350.28, "end": 350.60}]
    b = round(349.90 - xv.LEAD, 3)
    assert b < 349.72, "the boundary is inside the last word"
    cut = xv.speech_cut(words, b, 349.90)
    assert 349.72 < cut < 349.90 and cut == round(349.72 + xv.SPEECH_CUT_PAD, 3), cut
    assert xv.speech_cut(words, b) == cut, "no first-word time: boundary + LEAD"
    assert xv.speech_cut(None, b, 349.90) == b and xv.speech_cut([], b) == b
    # A very short breath: never past halfway to the next word.
    tight = [{"text": "a", "start": 1.0, "end": 1.96}, {"text": "b", "start": 2.0, "end": 2.3}]
    assert xv.speech_cut(tight, 2.0 - xv.LEAD, 2.0) == 1.98
    # A long breath: the boundary (already in the quiet) stays.
    calm = [{"text": "a", "start": 1.0, "end": 1.2}, {"text": "b", "start": 3.0, "end": 3.3}]
    assert xv.speech_cut(calm, 3.0 - xv.LEAD, 3.0) == round(3.0 - xv.LEAD, 3)
    # Kept inside the next slide.
    assert xv.speech_cut(words, b, 349.90, hi=349.70) == 349.65
    # Whole page: s01 -> video -> s02 with the test words (0.06 s breaths).
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-cut-")))
    wl = json.loads(p.read("words.json"))
    comp = json.loads(json.dumps(p.compile()))
    s1, s2 = comp["slides"]
    first = next(w for w in wl if w["text"] == "then")
    assert abs(s2["w0"] - first["start"]) < 1e-6, "a slide keeps its first word's time"
    spoken_end = max(w["end"] for w in wl if w["start"] < first["start"])
    assert s1["t1"] < spoken_end, "the boundary cuts the last word"
    # The presenter: one window on s01, one on s02 (from the slide boundary).
    comp["host_windows"] = [{"t0": s1["t0"], "t1": s1["t1"], "layout": "pip"}, {"t0": s2["t0"], "t1": s2["t1"], "layout": "pip"}]
    out = xv.apply_bookends(comp, inserts=[{"id": "vi_aaaaaa", "after": "s01", "dur": 3.0}], words=wl)
    g = out["clock"]["gaps"][0]
    assert spoken_end < g["at"] < first["start"], (g, spoken_end, first)
    narr = [pc for pc in out["clock"]["pieces"] if pc["kind"] == "narr"]
    assert narr[0]["narr1"] == g["at"] and narr[1]["narr0"] == g["at"], "every word once, none cut"
    a, vs, b2 = out["slides"]
    assert a["t1"] == vs["t0"] == round(g["wall0"], 3), "the slide goes as the narration stops"
    assert b2["t0"] == vs["t1"] == round(g["wall1"], 3), "the next comes up as it goes on"
    # The next slide is behind the narration by the whole hold
    # (article highlights and 3D scenes find their words with this).
    assert g["next0"] == b2["t0"]
    # The presenter does not run on into the pause (she fades out over her last word instead).
    assert g["run"] == 0.0, g
    assert xa.narration_lag(b2["t0"], out["clock"]) == round(g["dur"], 3) and xa.narration_lag(a["t0"], out["clock"]) == 0
    assert abs(s3d._shift_of(b2, out) - g["dur"]) < 1e-6 and s3d._shift_of(a, out) == 0
    w1, w2 = out["host_windows"]
    assert w1["t1"] == g["wall0"], "the presenter stays to the end of the last word"
    assert w2["t0"] == g["wall1"] and abs(w2["narr_lag"] - g["dur"]) < 1e-6, "and comes back with the narration"
    assert w2["t0"] - w2["narr_lag"] == g["at"], "its footage picks up where the narration does"
    # Through Project.compile (the word times are passed): same stop point.
    p2 = make_project(Path(tempfile.mkdtemp(prefix="xv-cut2-")))
    clip = add_clip(p2, seconds=2.0)
    xv.insert_add(p2, "s01", clip["id"], known={"s01", "s02"})
    c2 = p2.compile()
    g2 = c2["clock"]["gaps"][0]
    assert spoken_end < g2["at"] < first["start"], g2
    # Render: the narration's edges fade for a few ms where it stops and goes on (no click), nowhere else.
    cmd = xv.build_paused_mux_cmd(Path("v.mp4"), Path("n.wav"), Path("o.mp4"), c2["clock"], [])
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert graph.count("afade=t=out") == 1 and graph.count("afade=t=in") == 1, graph
    # Real ffmpeg: a "word" (tone) that ends at 2.0 s; the next starts at 2.2 s.
    work = Path(tempfile.mkdtemp(prefix="xv-cut-mux-"))
    ffmpeg("-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=2.0", "-f", "lavfi", "-i",
           "anullsrc=r=48000:cl=stereo:d=0.2", "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=48000:duration=1.8",
           "-filter_complex", "[0:a]aformat=channel_layouts=stereo[a];[2:a]aformat=channel_layouts=stereo[c];"
           "[a][1:a][c]concat=n=3:v=0:a=1[o]", "-map", "[o]", "-ar", "48000", str(work / "n.wav"))
    tw = [{"text": "word", "start": 1.5, "end": 2.0}, {"text": "next", "start": 2.2, "end": 2.6}]
    at = xv.speech_cut(tw, 2.2 - xv.LEAD, 2.2)
    assert 2.0 < at < 2.2, at
    clock = xv.narration_clock(4.0, hook_end=0, intro_dur=0, end_dur=0, gaps=[{"kind": "video", "id": "v", "at": at, "dur": 2.0}])
    ffmpeg("-f", "lavfi", "-i", f"color=c=black:s=160x90:r=30:d={clock['total']}", "-c:v", "libx264", "-pix_fmt",
           "yuv420p", str(work / "v.mp4"))
    subprocess.run(xv.build_paused_mux_cmd(work / "v.mp4", work / "n.wav", work / "o.mp4", clock, []), check=True)
    full = level(work / "o.mp4", 1.0, 1.5)
    assert full > 1500, full
    assert level(work / "o.mp4", 1.85, 1.95) > 0.8 * full, "the end of the word plays before the pause"
    assert level(work / "o.mp4", at + 0.1, at + 1.9) < 30, "quiet while the video plays"
    assert level(work / "o.mp4", at + 2.0 + (2.2 - at) + 0.1, at + 2.0 + (2.2 - at) + 0.5) > 0.8 * full, "then the next word"
    print("ok    the narration stops after the slide's last word, with a beat before and after the video")


def check_intro_exit() -> None:
    """Out of the intro into the next slide (2026-11-27: "set to pixel but no
    transition showed"). The intro ends on black before its 0.9 s change out:
    its last frame is held, and the hold must come before the effect and the
    fade, or the black stays opaque over the whole change. And in the page, a
    slide only counts as next to a 3D scene when it starts as that scene ends:
    the intro (no section of its own) sits between s03 and s04."""
    item = {"path": "/x/intro.mp4", "offset": 20.33, "show": 6.54, "seconds": 6.6, "tail": 0.9, "head_fade": 0.72,
            "enter_style": "glitch", "leave_style": "pixel", "fx_amp": 1.0, "w": 1920, "h": 1080, "audio": "clip"}
    cmd = xv.build_overlay_cmd(Path("b.mp4"), Path("o.mp4"), [item], 1920, 1080)
    graph = cmd[cmd.index("-filter_complex") + 1]
    chain = graph.split(";")[1]
    assert chain.index("tpad=stop_mode=clone") < chain.index("pixelize") < chain.index("fade=t=out"), chain
    js = (ROOT / APPS[0] / "static" / "explainer" / "transitions.js").read_text(encoding="utf-8")
    assert "var near = in3d[s.el.id] || (touching && in3d[prev.el.id]);" in js
    rt = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    assert "XVFx.styleMedia(v, { t0: +b.t0, t1: +b.t1 }, t, false);" in rt


def check_presenter_gaps() -> None:
    """The presenter's footage is on the narration's clock; its windows are on
    the video's, which runs ahead after the intro (and each video slide). A
    clip that starts where the window starts on the video's clock is late on
    the narration's: that stretch is missing (black), and the HeyGen clips to
    fill it are cut from the narration where it is spoken. (2026-11-27: every
    window after a 6.5 s intro opened on 4-6.5 s of black.)"""
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-vs-host-")))
    p.data["audio_seconds"] = 60.0
    # One clip, matched to narration 20.0-32.0 (made for the window's video-clock start).
    p.data["host"] = {"source": "heygen", "parts": [{"file": "/x.mp4", "orig": "/x.mp4", "offset": 20.0, "seconds": 12.0,
                                                      "w": 1920, "h": 1080}]}
    comp = {"host_windows": [{"t0": 20.0, "t1": 30.0, "layout": "pip", "narr_lag": 6.5},   # narration 13.5-23.5
                             {"t0": 2.0, "t1": 5.0, "layout": "left"}],                        # before the intro
            "slides": [{"id": "s01", "t0": 0.0, "t1": 10.0}, {"id": "s02", "t0": 16.5, "t1": 31.0}],
            "clock": {"gaps": [{"kind": "intro", "id": xv.INTRO_ID, "at": 10.0, "dur": 6.5, "wall0": 10.0, "wall1": 16.5}]}}
    assert p.missing(comp) == [(2.0, 5.0), (13.5, 20.0)], p.missing(comp)
    assert p.missing(comp, wall=True) == [(2.0, 5.0), (20.0, 26.5)], p.missing(comp, wall=True)
    host = p.page_host(comp)
    assert host["missing"] == [(2.0, 5.0), (20.0, 26.5)], "the page shows its placeholder on its own clock"
    need = next(x for x in p.outstanding({**comp, "logos": {}, "ph": {}, "warnings": []}) if x["type"] == "presenter")
    assert need["spans"] == [(2.0, 5.0), (20.0, 26.5)] and need["slides"] == ["s01", "s02"] and need["seconds"] == 9.5, need
    # Covered where it is spoken: nothing missing.
    p.data["host"]["parts"][0]["offset"] = 13.5
    assert p.missing(comp) == [(2.0, 5.0)] and p.missing(comp, wall=True) == [(2.0, 5.0)]


def check_data() -> None:
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-vs-data-")))
    clip = add_clip(p, seconds=2.0)
    known = {"s01", "s02"}
    for bad in (("s09", clip["id"]), ("s01", "yc_nope")):
        try:
            xv.insert_add(p, bad[0], bad[1], known=known)
            raise AssertionError(bad)
        except xv.InsertError:
            pass
    rec = xv.insert_add(p, "s01", clip["id"], known=known)
    assert rec["id"].startswith("vi_") and rec["sound"] == "clip"
    (v,) = xv.resolve_inserts(p)
    assert v["dur"] == 2.0 and v["sound"] == "clip" and v["talk"] is None
    comp = p.compile()
    assert [s["id"] for s in comp["slides"]] == ["s01", rec["id"], "s02"]
    pv = [c for c in xv.preview_clip_payloads(p, comp, lambda rel: "/f/" + rel) if c["slide"] == rec["id"]]
    assert pv and pv[0]["place"] == xv.INSERT_PLACE and pv[0]["audio"] == "clip" and pv[0]["src"].endswith(".mp4"), pv
    plan = [c for c in xv.clip_render_plan(p, 0, comp["end"]) if c["t0"] == pv[0]["t0"]]
    assert plan and plan[0]["pane"] == xv.clip_panes()[xv.INSERT_PLACE] and plan[0]["audio"] == "clip", plan
    # A talk track with no voice yet: the video plays muted, for its own length.
    xv.insert_update(p, rec["id"], sound="talk", text="Watch the bot fill in the form.")
    (v,) = xv.resolve_inserts(p)
    assert v["sound"] == "talk" and v["talk"] is None and v["dur"] == 2.0
    assert [c["audio"] for c in xv._insert_clip_records(p)] == ["mute"]
    # The voice: levelled like the narration; it sets the length.
    folder = Path(tempfile.mkdtemp(prefix="xv-talk-"))
    xv.insert_set_talk(p, rec["id"], tone(folder / "talk.mp3", 660, 3.0), "Watch the bot fill in the form.", voice="Roz")
    (v,) = xv.resolve_inserts(p)
    assert abs(v["dur"] - (3.0 + xv.INSERT_TAIL)) < 0.08 and v["talk"]["voice"] == "Roz", v
    first = dict(v["talk"])
    assert (p.dir / first["file"]).is_file() and (p.dir / first["preview"]).is_file()
    loud = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(p.dir / first["file"]), "-af",
                           "loudnorm=print_format=json", "-f", "null", "-"], capture_output=True, text=True).stderr
    found = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", loud)
    assert found and abs(float(json.loads(found[-1])["input_i"]) + 14) < 1.5, "as loud as the narration"
    comp = p.compile()
    talks = xv.insert_audio_plan(p, comp, 0, comp["end"])
    assert len(talks) == 1 and talks[0]["path"].endswith(".wav") and abs(talks[0]["show"] - v["dur"]) < 0.01
    # Made again: the old files go.
    xv.insert_set_talk(p, rec["id"], tone(folder / "talk2.mp3", 660, 1.0), "Shorter.", voice="Roz")
    assert not (p.dir / first["file"]).exists() and not (p.dir / first["preview"]).exists()
    # The clip deleted: the video slide is left out, still listed for fixing.
    with p.lock:
        bundle = xv.load_youtube(p.data)
        bundle["clips"] = []
        p.data["youtube"] = bundle
        p.save()
    assert xv.resolve_inserts(p) == [] and len(xv.inserts_of(p.data)) == 1
    assert [s["id"] for s in p.compile()["slides"]] == ["s01", "s02"]
    xv.insert_remove(p, rec["id"])
    assert xv.inserts_of(p.data) == []


def check_route() -> None:
    import web_gui
    root = Path(tempfile.mkdtemp(prefix="xv-vs-gui-"))
    title = "Video slide route"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = make_project(root / "run" / "explainer" / pid, title)
    clip = add_clip(p)
    client = web_gui.app.test_client()
    res = client.post(f"/api/explainer/{pid}/insert", json={"title": title, "action": "add", "after": "s01", "clip": clip["id"]})
    body = res.get_json()
    assert res.status_code == 200 and body["inserts"][0]["ready"] and body["inserts"][0]["dur"] == 2.0, body
    iid = body["inserts"][0]["id"]
    assert any(s["id"] == iid and s["kind"] == "video" for s in body["slides"])
    assert body["clock"]["inserts"][0]["id"] == iid
    res = client.post(f"/api/explainer/{pid}/insert", json={"title": title, "action": "add", "after": "s01", "clip": "nope"})
    assert res.status_code == 400
    saved = {}
    real = (web_gui._eleven_key, web_gui._load_scriptcraft_settings, web_gui._eleven_voice_settings,
            web_gui._eleven_tts_part, web_gui._xv.start_job)
    mp3 = tone(Path(tempfile.mkdtemp(prefix="xv-tts-")) / "say.mp3", 520, 2.5).read_bytes()
    try:
        web_gui._eleven_key = lambda: ""
        res = client.post(f"/api/explainer/{pid}/insert", json={"title": title, "action": "voice", "id": iid, "text": "Hi there."})
        assert res.status_code == 400 and res.get_json().get("needs_key")
        web_gui._eleven_key = lambda: "k"
        web_gui._load_scriptcraft_settings = lambda: {"elevenlabs_voice_id": "voice_123456", "elevenlabs_voice_name": "Roz",
                                                      "elevenlabs_model_id": "eleven_v4"}
        web_gui._eleven_voice_settings = lambda key, voice_id, similarity, clone=None: {}

        def tts(key, voice_id, model_id, text, previous_ids, vs=None, extra=None):
            saved.update(voice=voice_id, model=model_id, text=text)
            return mp3, "rid"
        web_gui._eleven_tts_part = tts

        def run_now(proj, kind, job, log):
            saved["kind"] = kind
            saved["result"] = job(proj, threading.Event(), lambda *a, **k: None)
            return True
        web_gui._xv.start_job = run_now
        res = client.post(f"/api/explainer/{pid}/insert", json={"title": title, "action": "voice", "id": iid,
                                                                 "text": "Watch it fill in the form."})
        assert res.status_code == 200, res.get_json()
        assert saved["kind"] == "talk" and saved["voice"] == "voice_123456" and saved["text"] == "Watch it fill in the form."
        assert "Talk track ready" in saved["result"]["message"] and "Roz" in saved["result"]["message"]
        state = client.get(f"/api/explainer/{pid}?title={title}").get_json()
        v = state["inserts"][0]
        assert v["sound"] == "talk" and abs(v["talk_seconds"] - 2.5) < 0.1 and v["voice"] == "Roz" and v["talk_preview"].endswith(".m4a")
        assert abs(v["dur"] - (v["talk_seconds"] + xv.INSERT_TAIL)) < 0.01
    finally:
        (web_gui._eleven_key, web_gui._load_scriptcraft_settings, web_gui._eleven_voice_settings,
         web_gui._eleven_tts_part, web_gui._xv.start_job) = real
    res = client.post(f"/api/explainer/{pid}/insert", json={"title": title, "action": "remove", "id": iid})
    assert res.status_code == 200 and res.get_json()["inserts"] == []


def freq(path: Path, a: float, b: float) -> float:
    """The main frequency of [a, b) of the file's audio, by zero crossings."""
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}",
                          "-i", str(path), "-ac", "1", "-ar", "48000", "-f", "s16le", "-"], capture_output=True).stdout
    n = len(raw) // 2
    if n < 100:
        return 0.0
    vals = struct.unpack(f"<{n}h", raw[:n * 2])
    if max(abs(v) for v in vals) < 300:
        return 0.0
    cross = sum(1 for i in range(1, n) if (vals[i - 1] < 0) != (vals[i] < 0))
    return cross / 2 / (n / 48000)


def level(path: Path, a: float, b: float) -> float:
    """Peak sample of [a, b) of the file's audio (0..32767)."""
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{a:.3f}", "-t", f"{b - a:.3f}",
                          "-i", str(path), "-ac", "1", "-ar", "48000", "-f", "s16le", "-"], capture_output=True).stdout
    n = len(raw) // 2
    return max((abs(v) for v in struct.unpack(f"<{n}h", raw[:n * 2])), default=0) if n else 0


def check_clip_sound_fade() -> None:
    """A clip's sound fades in and out (render and preview); the intro / end clips
    and talk tracks are not faded; a render that joins a clip part way does not
    fake a fade-in."""
    for app in APPS:
        src = (ROOT / app / "explainer_video.py").read_text(encoding="utf-8")
        assert "asetpts=PTS-STARTPTS{clip_sound_fades(c, play)}" in src and src.count("clip_sound_fades(c, play)") == 2
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "clipVid.volume = (c.audio === 'mix' ? 0.2 : 1) * soundFade(c, clipLocal);" in js
        assert "var SFADE_CLIP = CFG.clip_sound_fade || [0.4, 0.7];" in js
    clip = {"path": "c.mp4", "audio": "clip", "offset": 1.0, "show": 4.0, "seconds": 4.0, "src_skip": 0}
    f = xv.clip_sound_fades(clip, 4.0)
    assert f == f",afade=t=in:st=0:d={xv.CLIP_SOUND_FADE_IN:.3f},afade=t=out:st={4.0 - xv.CLIP_SOUND_FADE_OUT:.3f}:d={xv.CLIP_SOUND_FADE_OUT:.3f}", f
    assert "t=in" not in xv.clip_sound_fades(dict(clip, src_skip=1.5), 2.5)       # joined part way
    assert xv.clip_sound_fades(dict(clip, sound_fade=False), 4.0) == ""
    short = xv.clip_sound_fades(clip, 0.9)                                          # a short clip keeps a middle
    assert "d=0.300" in short, short
    for cmd in (xv.build_mux_cmd(Path("v.mp4"), Path("n.wav"), Path("o.mp4"), 0, 10, [clip]),
                xv.build_paused_mux_cmd(Path("v.mp4"), Path("n.wav"), Path("o.mp4"),
                                        {"total": 10, "pieces": [{"kind": "narr", "wall0": 0, "narr0": 0, "narr1": 10}]},
                                        [clip, dict(clip, path="intro.mp4", sound_fade=False)])):
        graph = cmd[cmd.index("-filter_complex") + 1]
        assert graph.count("afade=t=in") == 1 and graph.count("afade=t=out") == 1, graph
    # The intro / end items and the talk tracks say no.
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-sfade-")))
    comp = p.compile()
    for item in xv.bookend_overlay_items(comp, {"file": "intro.mp4", "audio": "clip", "start": 0},
                                         {"file": "end.mp4", "audio": "clip", "start": 0}):
        assert item["sound_fade"] is False
    src = (ROOT / APPS[0] / "explainer_video.py").read_text(encoding="utf-8")
    assert '"audio": "clip", "sound_fade": False,\n                    "offset": round(a - float(start), 3),' in src

    # Real ffmpeg: a tone clip at 1 s for 4 s over silent narration.
    work = Path(tempfile.mkdtemp(prefix="xv-sfade-"))
    ffmpeg("-f", "lavfi", "-i", "color=c=black:s=320x180:r=30:d=6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           str(work / "v.mp4"))
    ffmpeg("-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-t", "6", str(work / "n.wav"))
    tone(work / "c.wav", 1000, 4.0)
    item = dict(clip, path=str(work / "c.wav"))
    subprocess.run(xv.build_mux_cmd(work / "v.mp4", work / "n.wav", work / "o.mp4", 0, 6, [item]), check=True)
    full = level(work / "o.mp4", 2.4, 2.6)
    start = level(work / "o.mp4", 1.0, 1.08)
    end = level(work / "o.mp4", 4.93, 5.0)
    assert full > 1500, full          # the test sine plays at 1/8 of full scale
    assert start < 0.35 * full and end < 0.35 * full, (start, end, full)
    assert level(work / "o.mp4", 1.25, 1.35) > start and level(work / "o.mp4", 4.45, 4.55) > end


def check_render() -> None:
    if not xv.find_chrome():
        print("skip  video slide render: Chrome is not installed")
        return
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-vs-render-")))
    seconds = float(p.data["audio_seconds"])
    src = tone(p.dir / "n.wav", 440, seconds)
    xv.normalize_audio(src, p.dir / "narration.wav", p.dir / "narration.m4a")
    clip = add_clip(p, seconds=2.0, hz=1000)
    rec = xv.insert_add(p, "s01", clip["id"], known={"s01", "s02"})
    comp = p.compile()
    win = comp["clock"]["inserts"][0]
    page = xv.write_page(p, comp, "render", "render.html")
    out = p.dir / "out.mp4"
    xv.render_video(p, page, start=0.0, end=comp["end"], scale=0.25, crf=30, out=out,
                    status=lambda *a, **k: None, cancel=threading.Event(), label="test")
    assert abs(xv.media_seconds(out) - comp["end"]) < 0.25, (xv.media_seconds(out), comp["end"])
    hold = comp["clock"]["gaps"][0]          # the narration waits: a beat, the video, a beat
    assert abs(hold["wall0"] + xv.INSERT_BEAT_IN - win["wall0"]) < 0.01 and abs(win["wall1"] + xv.INSERT_BEAT_OUT - hold["wall1"]) < 0.01
    before, during, after = freq(out, 0.6, hold["wall0"] - 0.2), freq(out, win["wall0"] + 0.3, win["wall1"] - 0.3), \
        freq(out, hold["wall1"] + 0.2, hold["wall1"] + 1.4)
    assert level(out, hold["wall0"] + 0.1, win["wall0"] - 0.05) < 40, "a quiet beat before the video"
    assert abs(before - 440) < 40 and abs(after - 440) < 40, (before, after)
    assert abs(during - 1000) < 60, f"the clip's own sound plays while the narration waits ({during:.0f} Hz)"
    # The picture: the clip large in the middle (the test pattern's colours), the slide around it.
    frame = p.dir / "f.png"
    ffmpeg("-ss", f"{(win['wall0'] + win['wall1']) / 2:.3f}", "-i", str(out), "-frames:v", "1", str(frame))
    from PIL import Image
    im = Image.open(frame).convert("RGB")
    W, H = im.size
    x, y, w, h = [v * W / 1920 for v in xv.clip_panes()[xv.INSERT_PLACE]]
    inside = [im.getpixel((int(x + w * fx), int(y + h * fy))) for fx in (0.2, 0.5, 0.8) for fy in (0.3, 0.7)]
    assert len({(r // 40, g // 40, b // 40) for r, g, b in inside}) >= 3, inside
    assert max(im.getpixel((4, 4))) < 90, "the slide's dark background around the frame"
    # Talk track: the voice sets the length; the clip (2 s) holds its last frame under the 3 s voice.
    xv.insert_set_talk(p, rec["id"], tone(p.dir / "say.mp3", 660, 3.0), "Watch it.", voice="Roz")
    comp = p.compile()
    win = comp["clock"]["inserts"][0]
    assert abs(win["dur"] - (3.0 + xv.INSERT_TAIL)) < 0.08
    page = xv.write_page(p, comp, "render", "render2.html")
    out2 = p.dir / "out2.mp4"
    xv.render_video(p, page, start=0.0, end=comp["end"], scale=0.25, crf=30, out=out2,
                    status=lambda *a, **k: None, cancel=threading.Event(), label="test")
    during = freq(out2, win["wall0"] + 0.3, win["wall0"] + 2.7)
    assert abs(during - 660) < 50, f"the talk track plays, the clip is muted ({during:.0f} Hz)"
    hold2 = comp["clock"]["gaps"][0]
    assert abs(freq(out2, hold2["wall1"] + 0.2, hold2["wall1"] + 1.4) - 440) < 40
    shots = []
    for t in (win["wall0"] + 2.3, win["wall0"] + 3.0):
        f = p.dir / f"h{t:.1f}.png"
        ffmpeg("-ss", f"{t:.3f}", "-i", str(out2), "-frames:v", "1", str(f))
        shots.append(Image.open(f).convert("RGB").crop((int(x), int(y), int(x + w), int(y + h))))
    diff = sum(abs(a - b) for pa, pb in zip(shots[0].getdata(), shots[1].getdata()) for a, b in zip(pa, pb))
    assert diff / (shots[0].size[0] * shots[0].size[1] * 3) < 4, "the video holds its last frame"
    print(f"ok    video slide renders: narration waits, clip sound or talk track plays, clip in the middle ({p.dir})")


def _gray(path: Path, t: float, w: int = 192, h: int = 108) -> list:
    raw = subprocess.run(["ffmpeg", "-hide_banner", "-loglevel", "error", "-ss", f"{t:.3f}", "-i", str(path),
                          "-frames:v", "1", "-vf", f"scale={w}:{h}:flags=area,format=gray", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    return [list(raw[r * w:(r + 1) * w]) for r in range(h)]


def check_entrance() -> None:
    """A video coming in rises into place out of a blur, fading in; a video
    slide goes back into a blur and fades out in its last beat, and its first
    beat shows its first frame (user, 2026-11-28). Same curves in the render
    (ffmpeg) and the preview (runtime.js)."""
    p = make_project(Path(tempfile.mkdtemp(prefix="xv-enter-")))
    clip = add_clip(p, seconds=2.0)
    xv.insert_add(p, "s01", clip["id"], known={"s01", "s02"})
    comp = p.compile()
    vs = next(s for s in comp["slides"] if s.get("kind") == "video")
    bi, bo = xv.INSERT_BEAT_IN, xv.INSERT_BEAT_OUT
    plan = [c for c in xv.clip_render_plan(p, 0.0, comp["end"]) if c["t0"] == vs["t0"]]
    assert len(plan) == 1, plan
    c = plan[0]
    assert c["offset"] == round(vs["t0"], 3) and abs(c["show"] - (vs["t1"] - vs["t0"])) < 1e-3, c
    assert c["lead_left"] == bi and c["a_offset"] == round(vs["t0"] + bi, 3) and abs(c["a_show"] - 2.0) < 1e-3, c
    assert c["enter_at"] == c["offset"] and c["exit_at"] == round(vs["t1"] - bo, 3) and c["exit_dur"] == bo, c
    # The sound plays with the video (after the first beat), in both mux paths.
    for cmd in (xv.build_paused_mux_cmd(Path("v.mp4"), Path("n.wav"), Path("o.mp4"), comp["clock"], [c]),
                xv.build_mux_cmd(Path("v.mp4"), Path("n.wav"), Path("o.mp4"), 0.0, comp["end"], [c])):
        graph = cmd[cmd.index("-filter_complex") + 1]
        d = int(round(c["a_offset"] * 1000))
        assert f"adelay={d}|{d}" in graph and f"atrim=0.000:{min(c['a_show'], c['seconds']):.3f}" in graph, graph
    # The render's graph: first frame held for the beat, blur dissolve only in the entrance and exit,
    # fade in and out, rising into place.
    cmd = xv.build_overlay_cmd(Path("base.mp4"), Path("o.mp4"), [c], 480, 270)
    g = cmd[cmd.index("-filter_complex") + 1]
    e1 = round(xv.CLIP_ENTER, 3)
    assert f"tpad=start_mode=clone:start_duration={bi:.3f}" in g, g
    assert "gblur=sigma=" in g and "blend=all_expr=" in g and f"between(t,0.000,{e1:.3f})" in g, g
    assert f"fade=t=in:st=0:d={e1:.3f}:alpha=1" in g and f"fade=t=out:st={c['exit_at'] - c['offset']:.3f}" in g, g
    assert "eval=frame" in g and f"pow(1-clip((t-{c['offset']:.3f})/{e1:.3f},0,1),3)" in g, g
    # A clip on a laptop: no rise (the screen stays put), still the blur and fade.
    lap = {**c, "rise": 0, "exit_at": None, "lead_left": 0}
    g2 = xv.build_overlay_cmd(Path("base.mp4"), Path("o.mp4"), [lap], 480, 270)
    g2 = g2[g2.index("-filter_complex") + 1]
    assert "eval=frame" not in g2 and "gblur" in g2 and "tpad=start_mode" not in g2, g2
    # Real ffmpeg: a checkerboard clip over grey, entering at 1.0 s with a 0.5 s lead.
    work = Path(tempfile.mkdtemp(prefix="xv-enter-r-"))
    ffmpeg("-f", "lavfi", "-i", "color=c=gray:s=480x270:r=30:d=4", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           str(work / "base.mp4"))
    ffmpeg("-f", "lavfi", "-i", "nullsrc=s=320x180:r=30:d=2,geq=lum='if(mod(floor(X/16)+floor(Y/16),2),235,16)':cb=128:cr=128",
           "-c:v", "libx264", "-pix_fmt", "yuv420p", str(work / "check.mp4"))
    one = {"path": str(work / "check.mp4"), "audio": "mute", "place": "full", "pane": None, "radius": 0,
           "offset": 1.0, "show": 2.6, "src_skip": 0.0, "seconds": 1.6, "w": 320, "h": 180,
           "lead_left": 0.5, "enter_at": 1.0, "rise": xv.CLIP_ENTER_RISE, "exit_at": 3.1, "exit_dur": 0.5}
    subprocess.run(xv.build_overlay_cmd(work / "base.mp4", work / "o.mp4", [one], 480, 270), check=True)

    def contrast(t):     # how much checkerboard shows: mean |pixel - grey|
        rows = _gray(work / "o.mp4", t)
        vals = [abs(v - 128) for r in rows[20:88] for v in r[20:172]]
        return sum(vals) / len(vals)

    def edges(t):        # sharpness: neighbouring pixels apart
        rows = _gray(work / "o.mp4", t)
        return sum(abs(r[x + 1] - r[x]) for r in rows[30:78] for x in range(30, 160)) / (48 * 130)

    c0, c1, c2, c3 = contrast(0.9), contrast(1.1), contrast(2.0), contrast(3.55)
    assert c0 < 3 and c1 < 0.5 * c2 and c3 < 0.3 * c2, (c0, c1, c2, c3)      # in (fading), on, out
    assert edges(1.35) < 0.6 * edges(2.0), (edges(1.35), edges(2.0))          # out of focus, then sharp
    # It rose into place: 48 stage px (12 here) at the start, about 6 at 0.15 s in.
    top = lambda t: next(i for i, r in enumerate(_gray(work / "o.mp4", t, 480, 270))  # noqa: E731
                         if sum(abs(v - 128) for v in r) / len(r) > 5)
    assert top(1.15) >= top(2.0) + 4, (top(1.15), top(2.0))
    # The preview: the same curves (runtime.js clipAnim), and the first frame while it comes in.
    js = (ROOT / APPS[0] / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    i = js.index("    var ENTER = CFG.clip_enter")
    core = js[i:js.index("    function soundFade(c, local)", i)]
    prog = ("var CFG = {clip_enter: [0.7, 48, 18]}; var CDEV = {laptop: {}};"
            "function deviceOf(c) { return c && CDEV[c.place] ? CDEV[c.place] : null; }"
            "function clamp(v, a, b) { return v < a ? a : v > b ? b : v; }" + core +
            "var c = {t0: 10, t1: 20, lead: 0.5, trail: 0.5, place: 'center-large'};"
            "console.log(JSON.stringify([clipAnim(c, 10), clipAnim(c, 10.35), clipAnim(c, 11), clipAnim(c, 19.75),"
            " clipAnim({t0: 10, t1: 20, place: 'laptop'}, 10.2)]));")
    r = subprocess.run(["node", "-e", prog], capture_output=True, text=True, timeout=60)
    a0, a1, a2, a3, lp = json.loads(r.stdout)
    assert a0 == {"o": 0, "blur": 18, "dy": 48} and a2 == {"o": 1, "blur": 0, "dy": 0}, (a0, a2)
    assert 0 < a1["o"] < 1 and 0 < a1["blur"] < 18 and 0 < a1["dy"] < 48 and abs(a1["o"] - 0.5) < 0.01, a1
    assert 0.4 < a3["o"] < 0.6 and a3["blur"] > 0 and a3["dy"] == 0, a3
    assert lp["dy"] == 0 and lp["blur"] > 0, lp
    assert "clipLocal = Math.max(0, t - (+c.t0) - lead);" in js and "t < (+c.t1) - trail" in js
    print("ok    videos come in rising out of a blur and fading in; a video slide's first frame holds while it does, "
          "its sound starts after the beat, and it goes out in its last beat")


def check_host_hold(js: str) -> None:
    """The preview's presenter while the narration waits (a video slide): she
    plays on into the pause for the gap's "run" (up to just before her next
    word), then holds that frame; she never rocks back and forth (it played on
    and jumped back every 0.3 s), and after the video she picks up with the
    narration. runtime.js's narrAt and syncHost run in node with a stand-in
    <video>, frames at 60 fps."""
    i = js.index("    var GAPS = CFG.gaps || [];")
    core = js[i:js.index("    // Device frames", i)]
    prog = """
var CFG = {gaps: [{wall0: 7.02, wall1: 17.61, dur: 10.59, run: 0.2}], host_exit: 0.45};
function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }
var _ct = 6.0, back = 0, wall = 0;
var hostVid = {readyState: 4, duration: 15.96, paused: true,
  play: function () { this.paused = false; return {catch: function () {}}; }, pause: function () { this.paused = true; }};
Object.defineProperty(hostVid, 'currentTime', {get: function () { return _ct; },
  set: function (v) { if (v < _ct - 0.05 && wall < 17.6) back++; _ct = v; }});
""" + core + """
var run = [], hold = [], after = [];
for (var k = 0; k <= 720; k++) {
  var t = 6.0 + k / 60; wall = t;
  syncHost(t, true);
  if (!hostVid.paused) _ct += 1 / 60;
  if (t > 7.04 && t < 7.2) run.push(_ct);
  if (t > 7.26 && t < 7.97) hold.push(_ct);
  if (t > 17.7 && t < 17.9) after.push(_ct);
}
var moves = function (a) { return a.filter(function (v, n) { return n && v !== a[n - 1]; }).length; };
console.log(JSON.stringify({back: back, run_moves: moves(run), hold_moves: moves(hold), hold_at: hold[0],
  after0: after[0], after1: after[after.length - 1]}));
"""
    r = subprocess.run(["node", "-e", prog], capture_output=True, text=True, timeout=60)
    out = json.loads(r.stdout.strip() or "{}")
    assert out.get("back") == 0 and out.get("run_moves", 0) > 5 and out.get("hold_moves") == 0, out
    assert abs(out["hold_at"] - 7.22) < 0.04, out                       # held just before her next word
    assert abs(out["after0"] - (7.02 + 17.7 - 17.61)) < 0.06 and out["after1"] > out["after0"], out
    # She fades out over her last word (HOST_FADE_OUT, ending where the narration stops) and her
    # area stays closed through the pause: not her next words, not a frozen frame (2026-11-28).
    j = js.index("    var HOST_FADE = +CFG.host_fade_out")
    fcore = js[j:js.index("    function syncHost(", j)]
    prog2 = ("var CFG = {host_fade_out: 0.35}; var GAPS = [{wall0: 7.02, wall1: 17.61}];"
             "function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }" + fcore +
             "console.log(JSON.stringify([6.5, 6.67, 6.845, 7.0, 7.02, 12, 17.6, 17.61, 18].map(hostGapFade)));")
    r = subprocess.run(["node", "-e", prog2], capture_output=True, text=True, timeout=60)
    f = json.loads(r.stdout)
    assert f[0] == 1 and f[1] > 0.999 and abs(f[2] - 0.5) < 0.01 and f[3] < 0.07 and f[4:7] == [0, 0, 0] and f[7:] == [1, 1], f
    # (per slide: a new slide's own presenter speaks in the pause and is not faded)
    assert "if (s.host) holes[s.host] = Math.max(holes[s.host] || 0, o * (s.newSlide ? 1 : hostGapFade(t)));" in js


def check_ui() -> None:
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("function _xvInsertAddCell(m, running)", "function _xvInsertCells(m, running)",
                       "_xvPictureCell(m, running), _xvInsertAddCell(m, running)",
                       "if (m.kind === 'video' || m.new_slide) return '<div class=\"xv-sctl\">' + _xvArrangeCell(m, running) + _xvInsertCells(m, running)",
                       "async function xvInsertAdd(", "async function xvInsertVoice(", "async function xvInsertRemove(",
                       "_xvApi('/insert')", "function _xvGaps()", "function _xvTalkSound(t, playing)",
                       "_xvTalkSound(_xv.t, true);", "_xvTalkPrime();", "const inGap = _xvGaps().some(",
                       "s.slide_spots, s.slide_sfx_off, s.inserts, s.host", "slide: '🟦', video: '🎬'", "Talk track (your voice)",
                       "While the narration plays it keeps the clock",
                       "_xv.t = Math.max(from, Math.min(_xvWallEnd(), _xv.t + step));",
                       "🎬 Video slide ' + _xvWhere(v.after)", "typing.classList.contains('xv-talk-text')",
                       # ⏮ At the very beginning (user, 2026-12-04): the same two controls, above the first scene.
                       "const _XV_START = '@start';", "function _xvStartRow(running)",
                       "list.length ? _xvStartRow(running) + list.map((m, i) => {",
                       "_xvInsertAddCell({ id: _XV_START }, running)", "⏮ At the very beginning",
                       "function _xvWhere(after) { return after === _XV_START ? 'at the very beginning' : /^vi_/.test(after) ? 'after that slide' : 'after ' + _xvEsc(after); }"):
            assert needle in html, needle
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert '@app.route("/api/explainer/<pid>/insert", methods=["POST"])' in gui and '"inserts": _xv_inserts_public(p),' in gui
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "function narrAt(t)" in js and "t = narrAt(t);" in js
        assert "if (!ins && hostVid.duration && narrAt(t) > hostVid.duration - 0.03) { hostVid.style.visibility = 'hidden'; return; }" in js
        check_host_hold(js)
        # After the last word the ended narration file is not played again (it started over: crackle).
        assert "(a.ended && narr >= a.duration - 0.5)" in html and "if (inGap || inEnd || over) { if (!a.paused) a.pause(); }" in html
    for name in ("explainer_video.py", "explainer_scenes3d.py", "explainer_styles.py", "explainer_articles.py",
                 "web_gui.py", "templates/index.html", "static/explainer/runtime.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name


def main() -> None:
    check_clock()
    check_bookends()
    check_start()
    check_speech_cut()
    check_intro_exit()
    check_presenter_gaps()
    check_data()
    check_route()
    check_ui()
    check_clip_sound_fade()
    check_entrance()
    check_render()
    print("PASS  video slides: after any slide, the narration waits; the clip's sound or a talk track in your voice; "
          "presenter gaps on the narration's clock")


if __name__ == "__main__":
    main()
