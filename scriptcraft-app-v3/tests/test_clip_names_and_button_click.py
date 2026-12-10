"""Four small things (user, 2026-12-05).

1. Clip names: "when clips are made make sure if there is a clip name that already existing there is a (1), (2)
   etc put after it to distinguish it" (the slide's Clip menu listed three clips all called "🤖 Demo s20").
2. The click of a button: "the clicks of the buttons don't sound like clips can you find and download them?"
   A button pressed in a video (the subscribe slide's Like and Subscribe) plays a recorded mouse click, from
   Kenney's "UI Audio" pack (Creative Commons Zero), not a made tone.
3. A new slide's presenter clip: "when I add a presenter to a 'new slide' ... it does not allow me to render the
   presenter clip as an option". The Presenter tab lists the new slides that show her, each with its button.

4. A clip's sound from the scene's own card: "allow me to take a clip on a scene that starts out mute to make it
   use sound which will mute the narration during the playing of the clip". The card has a Clip sound menu
   with the three choices the Clips tab has.

No network and no model.

    python3 scriptcraft-app-v3/tests/test_clip_names_and_button_click.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import wave
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import explainer_video as xv     # noqa: E402
import test_video_slides as tv   # noqa: E402


def check_names() -> None:
    def clip(cid, label, video="", status="ready"):
        return {"id": cid, "label": label, "video": video, "status": status, "slide": ""}
    bundle = {"videos": [{"id": "v1", "title": "Elon on AI and jobs"}],
              "clips": [clip("a", "🤖 Demo s20"), clip("b", "🤖 Demo s20"), clip("c", "Demo video", status="placeholder"),
                        clip("d", "Demo video", status="placeholder"), clip("e", "🤖 Demo s20"), clip("f", "", "v1"),
                        clip("g", "", "v1"), clip("h", "🤖 demo S20 (1)"), clip("i", "No clip", status=xv.CLIP_NONE)]}
    n = xv.distinct_clip_labels(bundle)
    got = {c["id"]: c["label"] for c in bundle["clips"]}
    # The first keeps its name; the next ones count on, past a name another clip already has; a clip shown under
    # its video's title is told apart the same way; empty slots keep their words.
    assert got == {"a": "🤖 Demo s20", "b": "🤖 Demo s20 (2)", "c": "Demo video", "d": "Demo video", "e": "🤖 Demo s20 (3)",
                   "f": "", "g": "Elon on AI and jobs (1)", "h": "🤖 demo S20 (1)", "i": "No clip"}, got
    assert n == 3 and xv.distinct_clip_labels(bundle) == 0, "done once, nothing more to rename"
    long = {"videos": [], "clips": [clip("a", "x" * 80), clip("b", "x" * 80)]}
    xv.distinct_clip_labels(long)
    assert long["clips"][1]["label"] == "x" * 76 + " (1)" and len(long["clips"][1]["label"]) == 80

    # On a real project: a clip made with a name that is taken, and a clip renamed onto one.
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="clip-names-")) / "p")
    src = p.dir / "rec.mp4"
    tv.ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=1.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src))
    made = [xv.yt_add_upload(p, src, label="🤖 Demo s01")["label"] for _ in range(3)]
    assert made == ["🤖 Demo s01", "🤖 Demo s01 (1)", "🤖 Demo s01 (2)"], made
    other = xv.yt_add_upload(p, src, label="Take")
    clips = xv.load_youtube(xv.open_project(p.dir).data)["clips"]
    assert [c["label"] for c in clips] == made + ["Take"]
    back = xv.yt_update_clip(p, other["id"], label="🤖 Demo s01")            # renamed onto a name that is taken
    assert back["label"] == "🤖 Demo s01 (3)", back["label"]
    # The demo recorder's clips are still found by their name's start (a retake replaces the slide's clip).
    assert all(str(c["label"]).startswith("🤖 Demo") for c in xv.load_youtube(xv.open_project(p.dir).data)["clips"])
    print("ok    clips with one name are told apart: 🤖 Demo s01, 🤖 Demo s01 (1), 🤖 Demo s01 (2); a rename onto a taken name too")


def check_button_click() -> None:
    k = xv.SFX_KINDS["click"]
    path = xv.SFX_DIR / k["file"]
    assert path.is_file() and path.name == "click.wav"
    with wave.open(str(path), "rb") as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, xv.SFX_SR)
        frames = w.getnframes()
    assert 0.08 < frames / xv.SFX_SR < 0.25, "a button going down and coming up: about an eighth of a second"
    x = xv.sfx_click("click")
    assert len(x) == frames and abs(max(abs(v) for v in x) - k["file_peak"]) < 1e-6, "the recording itself, at its set level"
    # Two taps: the button going down, then (after a quiet moment) coming up.
    sr = xv.SFX_SR
    loud = lambda a, b: max(abs(v) for v in x[int(a * sr):int(b * sr)])       # noqa: E731
    assert loud(0.0, 0.03) > 0.2 and loud(0.05, 0.085) < 0.05 and loud(0.09, 0.125) > 0.12, (loud(0.0, 0.03), loud(0.05, 0.085), loud(0.09, 0.125))
    assert x != xv.sfx_click("check") and xv.sfx_wav_bytes("click")[:4] == b"RIFF"
    # Without the file the made click plays, as before.
    keep = xv.SFX_DIR
    xv.SFX_DIR = Path(tempfile.mkdtemp(prefix="no-sfx-"))
    try:
        assert xv.sfx_click("click") == xv.sfx_click("check")
    finally:
        xv.SFX_DIR = keep
    # In a render's click track it is the sound at a button's press.
    out = Path(tempfile.mkdtemp(prefix="sfx-track-")) / "sfx.wav"
    assert xv.sfx_track([{"t": 1.0, "kind": "click"}], 0.0, 2.0, out, typing={}) == 1
    y = xv._wav_samples(out)
    assert max(abs(v) for v in y[:int(0.99 * sr)]) == 0 and abs(max(abs(v) for v in y[int(1.0 * sr):int(1.05 * sr)]) - k["file_peak"]) < 0.01
    readme = (xv.SFX_DIR / "README.txt").read_text(encoding="utf-8")
    assert "kenney.nl/assets/ui-audio" in readme and "Creative Commons Zero" in readme
    for app in APPS:
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "click: 1, check: 1," in js and "if (SFX_NAMED[named]) return named;" in js, app
        assert (ROOT / app / "static" / "explainer" / "sfx" / "click.wav").read_bytes() == path.read_bytes(), app
    # The subscribe slide's two presses are marked as clicks.
    html = xv.subscribe_section("vi_sub", "Please subscribe.", 6.0, "AI with Roz", "")
    assert html.count('data-sfx="click"') == 2, html.count('data-sfx="click"')
    print(f"ok    a pressed button plays a recorded mouse click ({frames / sr * 1000:.0f} ms, down then up), in the preview and the render; the made click without the file")


def check_new_slide_presenter() -> None:
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        panel = html[html.index("function _xvMakePanel(h, running)"):html.index("async function _xvMkLoad()")]
        for needle in ("const news = (s.inserts || []).filter(v => v.kind === 'slide' && v.host_layout);",
                       "📝 Your new slides with the presenter", 'onclick="xvNewSlideHostMake(this.dataset.id)"',
                       "still need", "make the slide’s voice first"):
            assert needle in panel, (app, needle)
        # The rows come before the line that says every stretch of the narration has a clip.
        assert panel.index("html += newsHtml;") < panel.index("Every stretch of the narration that shows the presenter has a clip")
    print("ok    the Presenter tab lists the new slides that show the presenter, each with 🎬 Make her clip")


def check_clip_sound_on_card() -> None:
    assert xv.YT_AUDIO_MODES == ("mute", "clip", "mix") and xv.YT_AUDIO_DEFAULT == "mute"
    # The choice is kept with the clip, and the page is told (it silences the narration while a "clip" one shows).
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="clip-sound-")) / "p")
    clip = tv.add_clip(p, cid="yc_snd1")
    xv.yt_assign(p, clip["id"], "s01", known={"s01", "s02"})
    assert xv.yt_set_audio(p, clip["id"], "clip")["audio"] == "clip"
    rows = xv.preview_clip_payloads(xv.open_project(p.dir), xv.open_project(p.dir).compile(), lambda rel: rel)
    assert [r["audio"] for r in rows if r["id"] == clip["id"]] == ["clip"], rows
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("function _xvClipSoundCell(c, running)", "['clip', '🔊 Its own sound: the narration is silent while it plays']",
                       'onchange="xvClipSound(this.dataset.id, this.value)"', "async function xvClipSound(id, mode)",
                       "_xvClipZoomSelect(zclip, running, m.id) + (vs0 ? '' : _xvClipSoundCell(zclip, running))"):
            assert needle in html, (app, needle)
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "mute: !!(shown && shown.audio === 'clip')" in js, app
    print("ok    the scene's card has 🔊 Clip sound: muted, quietly under the narration, or its own sound with the narration silent while it plays")


def main() -> None:
    check_names()
    check_button_click()
    check_new_slide_presenter()
    check_clip_sound_on_card()
    print("PASS  clip names told apart; a recorded click for buttons; a new slide's presenter clip in the Presenter tab; a clip's sound from its card")


if __name__ == "__main__":
    main()
