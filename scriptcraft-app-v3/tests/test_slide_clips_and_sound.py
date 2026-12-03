"""Two tools the user asked for on 2026-12-03.

🔊 Sound clip: "generate any sound clip using Eleven Labs where I can type or copy in the script
instead of needing to open a script ... directly from the toolbar and the script processing
dialog box." Checks: typed text is read (ElevenLabs stubbed), saved in the output folder's
"Sound clips" with its words, the saved voiceover voice is not changed, the list and the file
routes (no path tricks), and the toolbar button, the dialog's button and the modal.

⬇️ Slide clip: "download any slide as a video clip ... from the explainer slide view" (a new
slide with its own words and voice, a 3D scene, the presenter, or any mix). Checks: a new slide
with its talk track renders as an MP4 with its own voice, a plain slide as a ProRes MOV with the
narration; the slide cuts straight in (its entrance from the slide before is left out, the
cached compile untouched); the route's checks and the job's arguments; the row menu, the
download and the Files tab (no Play for ProRes). No network, no paid calls.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_slide_clips_and_sound.py
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="clip-channel-"))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="clip-settings-")) / "settings.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402
import test_subscribe_slide as ts  # noqa: E402


def probe(path: Path) -> dict:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "stream=codec_type,codec_name,width,height:format=duration",
                          "-of", "json", str(path)], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


# --- ⬇️ Slide clip ----------------------------------------------------------------------------

def check_compiled_copy() -> None:
    comp = {"start": 0, "end": 9, "slides": [{"id": "s01", "fx": "slam", "fx_dur": 0.5},
                                             {"id": "s02", "fx": "paint", "fx_dur": 1.1},
                                             {"id": "s03", "fx": "zoom", "fx_dur": 1.0}]}
    c2 = xv.slide_clip_compiled(comp, "s02")
    assert c2["slides"][1]["fx"] == "" and c2["slides"][1]["fx_dur"] == 0 and c2["slides"][2]["fx"] == "zoom"
    assert comp["slides"][1]["fx"] == "paint", "the cached compile is not touched"
    assert xv.slide_clip_compiled(comp, "s01")["slides"][0]["fx"] == "slam", "the hook's slam comes from black: kept"
    print("ok    a slide's clip cuts straight in (its entrance from the slide before left out); the hook's slam "
          "stays; the cached compile is untouched")


def check_render() -> None:
    folder = Path(tempfile.mkdtemp(prefix="slide-clip-"))
    p = ts.make_project(folder / "proj")
    tv.tone(p.dir / "narration.wav", 440, float(p.data["audio_seconds"]))
    rec = xv.insert_add(p, "s04", kind="slide", text=xv.SUBSCRIBE_DEFAULT_TEXT, known={m[0] for m in ts.DECK})
    ts.voice(p, rec["id"], 2.5)                                    # its own words: a 620 Hz talk track
    comp = p.compile()
    new = next(m for m in comp["slides"] if m["id"] == rec["id"])
    s02 = next(m for m in comp["slides"] if m["id"] == "s02")
    logs = []
    res = xv.render(p, "slide", threading.Event(), lambda *a, **k: None, lambda m, *a: logs.append(m),
                    slide=rec["id"], fmt="mp4", scale=1)
    f = res["render"]["files"][0]
    assert f["kind"] == "slide" and f["slide"] == rec["id"] and f["format"] == "mp4" and f["res"] == "1080p", f
    out = p.dir / f["path"]
    assert out.parent == p.dir / "renders" / "clips" and out.suffix == ".mp4" and out.is_file(), out
    info = probe(out)
    v = next(s for s in info["streams"] if s["codec_type"] == "video")
    assert (v["codec_name"], v["width"], v["height"]) == ("h264", 1920, 1080), v
    assert abs(float(info["format"]["duration"]) - (new["t1"] - new["t0"])) < 0.15, (info["format"], new)
    hz = tv.freq(out, xv.INSERT_SLIDE_BEAT_IN + 0.3, min(new["t1"] - new["t0"] - 0.2, xv.INSERT_SLIDE_BEAT_IN + 2.2))
    assert 590 < hz < 650, f"the new slide's own voice (620 Hz), got {hz}"
    # A plain slide as a ProRes MOV, with the narration under it.
    res = xv.render(p, "slide", threading.Event(), lambda *a, **k: None, lambda m, *a: logs.append(m),
                    slide="s02", fmt="mov", scale=1)
    f2 = res["render"]["files"][0]
    mov = p.dir / f2["path"]
    assert mov.suffix == ".mov" and f2["format"] == "mov" and mov.is_file() and not mov.with_suffix(".mp4").exists()
    info = probe(mov)
    codecs = {s["codec_type"]: s["codec_name"] for s in info["streams"]}
    assert codecs == {"video": "prores", "audio": "pcm_s16le"}, codecs
    assert abs(float(info["format"]["duration"]) - (s02["t1"] - s02["t0"])) < 0.15
    assert 410 < tv.freq(mov, 0.3, s02["t1"] - s02["t0"] - 0.2) < 470, "the narration (440 Hz)"
    kinds = [r["kind"] for r in p.data["renders"]]
    assert kinds == ["slide", "slide"] and any("Slide clip s02" in m and "ProRes" in m for m in logs), (kinds, logs)
    try:
        xv.render(p, "slide", threading.Event(), lambda *a, **k: None, lambda *a: None, slide="s99")
        raise AssertionError("an unknown slide must fail")
    except RuntimeError as e:
        assert "not in this version" in str(e)
    print(f"ok    a new slide renders as its own MP4 clip with its own voice; a slide as a ProRes MOV with the "
          f"narration; 1080p, the slide's length, in renders/clips ({out.parent})")


def check_route() -> None:
    import web_gui
    p = ts.make_project(Path(tempfile.mkdtemp(prefix="slide-route-")) / "proj")
    pid = p.dir.name
    calls = []
    keep = web_gui._xv_project, web_gui._xv.render, web_gui._xv.find_chrome
    web_gui._xv_project = lambda title, pid_: p
    web_gui._xv.render = lambda proj, kind, cancel, status, log, **kw: calls.append((kind, kw)) or {"message": "ok"}
    web_gui._xv.find_chrome = lambda: ("chrome", False)
    try:
        c = web_gui.app.test_client()
        r = c.post(f"/api/explainer/{pid}/render", json={"title": "T", "kind": "slide", "slide": "s02", "format": "gif"})
        assert r.status_code == 400 and "MP4 or MOV" in r.get_json()["error"]
        r = c.post(f"/api/explainer/{pid}/render", json={"title": "T", "kind": "slide", "slide": "nope", "format": "mp4"})
        assert r.status_code == 400 and "not in this version" in r.get_json()["error"]
        r = c.post(f"/api/explainer/{pid}/render", json={"title": "T", "kind": "slide", "slide": "s03", "format": "mov", "scale": 2})
        assert r.status_code == 200, r.get_json()
        for _ in range(50):
            if xv.job_status(pid).get("status") != "running":
                break
            time.sleep(0.05)
        assert calls == [("slide", {"slide": "s03", "fmt": "mov", "scale": 2})], calls
        assert xv.job_status(pid)["kind"] == "render-slide"
    finally:
        web_gui._xv_project, web_gui._xv.render, web_gui._xv.find_chrome = keep
    print("ok    the route: a slide clip needs a slide in this version and MP4 or MOV; the job gets the slide, the "
          "format and the size (no approval needed, like a sample)")


def check_clip_ui() -> None:
    html = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for s in ("function _xvClipMenu(m, running)", "+ _xvClipMenu(m, running);", "async function xvSlideClip(id, v)",
              "kind: 'slide', slide: id, format: format, scale: +scale", "function _xvClipDone(result)",
              "if (job.kind === 'render-slide') _xvClipDone(job.result);", "a.download = f.path.split('/').pop();",
              '<option value="mov:2">MOV (ProRes) · 4K</option>', "slide: '🎬 Slide clip'",
              "const noPlay = f.kind === 'asset' || f.format === 'mov';"):
        assert s in html, s
    print("ok    every slide row has ⬇️ Clip (MP4 or ProRes MOV, 1080p or 4K); the clip downloads when it is done "
          "and is listed in 📁 Files (no Play for ProRes)")


# --- 🔊 Sound clip ----------------------------------------------------------------------------

def check_sound_clip() -> None:
    import web_gui
    out_dir = Path(tempfile.mkdtemp(prefix="sound-out-"))
    mp3 = out_dir / "tone.mp3"
    subprocess.run(["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=500:sample_rate=44100:duration=1.5",
                    "-c:a", "libmp3lame", "-b:a", "128k", str(mp3)], check=True)
    audio = mp3.read_bytes()
    mp3.unlink()
    settings = Path(os.environ["SCRIPTCRAFT_SETTINGS_FILE"])
    settings.write_text(json.dumps({"elevenlabs_voice_id": "SavedVoice01", "elevenlabs_model_id": "eleven_v4"}))
    sent = []
    keep = (web_gui._eleven_key, web_gui._eleven_voice_settings, web_gui._eleven_tts_part, web_gui._get_output_parent_dir)
    web_gui._eleven_key = lambda: "test-key"
    web_gui._eleven_voice_settings = lambda *a, **k: {}
    web_gui._eleven_tts_part = lambda key, voice_id, model_id, text, *a, **k: sent.append((voice_id, model_id, text)) or (audio, "rid")
    web_gui._get_output_parent_dir = lambda: out_dir
    try:
        c = web_gui.app.test_client()
        r = c.post("/api/elevenlabs/tts", json={"clip": True, "text": "   ", "voice_id": "ClipVoice01"})
        assert r.status_code == 400 and "Type or paste" in r.get_json()["error"]
        words = "Thank you for watching this far.\n\nIf this is useful, please subscribe."
        r = c.post("/api/elevenlabs/tts", json={"clip": True, "text": words, "name": "Subscribe reminder",
                                                "voice_id": "ClipVoice01", "voice_name": "Roz", "model_id": "eleven_multilingual_v2",
                                                "revoice": False, "script": "**Host:** never read"})
        d = r.get_json()
        assert r.status_code == 200 and d["clip"] and d["source"] == "typed text", d
        for _ in range(200):
            st = c.get(f"/api/elevenlabs/tts/{d['job_id']}").get_json()
            if st["status"] != "running":
                break
            time.sleep(0.05)
        assert st["status"] == "done", st
        path = Path(st["path"])
        assert path.parent == out_dir / "Sound clips" and path.name.startswith("Subscribe_reminder_Roz_"), path
        assert sent == [("ClipVoice01", "eleven_multilingual_v2", words)], "the typed words, not the script"
        assert path.with_suffix(".txt").read_text(encoding="utf-8") == words
        assert json.loads(settings.read_text())["elevenlabs_voice_id"] == "SavedVoice01", \
            "a sound clip does not change the saved voiceover voice"
        lst = c.get("/api/elevenlabs/clips").get_json()
        assert [x["name"] for x in lst["clips"]] == [path.name] and lst["clips"][0]["text"] == words
        r = c.get("/api/elevenlabs/clip-file", query_string={"name": path.name})
        assert r.status_code == 200 and r.mimetype == "audio/mpeg" and r.data[:3] in (b"ID3", b"\xff\xfb", b"\xff\xf3")
        r = c.get("/api/elevenlabs/clip-file", query_string={"name": path.name, "download": "1"})
        assert "attachment" in r.headers.get("Content-Disposition", "")
        (out_dir / "secret.mp3").write_bytes(b"x")
        for bad in ("../secret.mp3", "Sound clips/x.mp3", "nope.mp3", ".hidden.mp3", path.with_suffix(".txt").name, ""):
            assert c.get("/api/elevenlabs/clip-file", query_string={"name": bad}).status_code == 404, bad
    finally:
        (web_gui._eleven_key, web_gui._eleven_voice_settings, web_gui._eleven_tts_part, web_gui._get_output_parent_dir) = keep
    print(f"ok    a sound clip reads the typed words (never the open script), saves an MP3 with its words in "
          f"Sound clips, keeps the saved voiceover voice; listed, played and downloaded; no path tricks ({path.parent})")


def check_sound_ui() -> None:
    html = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for s in ('<symbol id="tb-soundclip"', 'onclick="openSoundClipModal()" title="Sound clip:', '<span class="toolbar-text">Sound Clip</span>',
              'onclick="openSoundClipModal()" title="Type or paste any words', '🔊 Sound clip from any text',
              '<div id="soundClipModal"', 'id="scText"', 'id="scVoice"', 'id="scModel"', 'id="scRevoice"',
              "async function openSoundClipModal()", "async function startSoundClip()", "clip: true, text: text",
              "async function _scRecent()", "/api/elevenlabs/clip-file?name="):
        assert s in html, s
    z = lambda mid: int(html.split(f'id="{mid}"', 1)[1].split("z-index:", 1)[1].split(";", 1)[0])
    assert z("soundClipModal") > max(z("explainerModal"), z("elevenLabsModal"), z("scriptProcessingModal")), "above the other dialogs"
    sps = html.split('data-sps-body="elevenlabs"', 1)[1].split("</div>", 3)
    assert "openSoundClipModal()" in "".join(sps), "in the script processing dialog's ElevenLabs step"
    for name in ("web_gui.py", "templates/index.html", "explainer_video.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    🔊 Sound Clip is on the toolbar and in the script processing dialog; its dialog sits above the others")


if __name__ == "__main__":
    check_compiled_copy()
    check_sound_clip()
    check_sound_ui()
    check_route()
    check_clip_ui()
    check_render()
    print("PASS  sound clips from any text; any slide as its own video clip")
