"""📜 A scene's script: read it, change some words, have that part read again.

User, 2026-12-11: "add the feature of showing the script (check box) for the scene so i can
read the transcript for that scene AND let me change some of the words and allow me to
regenerate that audio and the video for that scene with that change."

- The card shows the scene's own words and, in grey, the rest of the sentence around them.
- A change reads the whole sentence again (a voice cannot read half a sentence well), in the
  narration's voice, and puts the reading in the narration at its own length.
- Everything after it moves by the difference: the words' times, the slides (placed by spoken
  phrase), the presenter clips (kept in seconds).
- The slide comes in on its new first words. Its 3D scene is still its scene.
- The scene is marked to be made again, with notes that say what it said and says now.
- ↶ Undo puts the old reading back (the narration's files too); ↷ Redo the new one.

No network: the ElevenLabs reading is a tone made here.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_scene_script.py
"""
from __future__ import annotations

import json
import math
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import wave
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="script-settings-")) / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="script-channel-"))
os.environ.setdefault("PORT", "0")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402
import explainer_reread as rr  # noqa: E402

SR = 48000
SENTENCES = ["Five labs get the briefings.", "Every other lab starts behind and the rest compete blind.",
             "Investors pay for it.", "That is the story."]
RAW = ('<section id="s01" data-at="Five labs get" data-kind="slide"><h1 class="h1">Five labs</h1></section>\n'
       '<section id="s02" data-at="the rest compete" data-kind="slide"><h1 class="h1">The rest</h1>'
       '<div data-anim="fade" data-at="compete blind">blind</div></section>\n'
       '<section id="s03" data-at="Investors pay" data-kind="slide"><h1 class="h1">Investors</h1></section>')


def tones(path: Path, segs: list, total: float, sr: int = SR, ch: int = 2) -> None:
    n = int(total * sr)
    buf = [0.0] * n
    for s, e, f, a in segs:
        i0, i1 = int(s * sr), min(n, int(e * sr))
        ramp = int(0.01 * sr)
        for i in range(i0, i1):
            g = min(1.0, (i - i0) / ramp, (i1 - i) / ramp)
            buf[i] += a * g * math.sin(2 * math.pi * f * (i - i0) / sr)
    with wave.open(str(path), "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(sr)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1, min(1, v)) * 32767)) * ch for v in buf))


def pcm(path: Path) -> tuple:
    r = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", str(path), "-f", "s16le", "-ac", "1", "-ar", str(SR), "-"],
                       capture_output=True, check=True)
    return struct.unpack(f"<{len(r.stdout) // 2}h", r.stdout)


def power(x: tuple, t: float, f: float, win: float = 0.1) -> float:
    i0 = int(t * SR)
    k = 2 * math.cos(2 * math.pi * f / SR)
    s1 = s2 = 0.0
    for v in x[i0:i0 + int(win * SR)]:
        s1, s2 = v + k * s1 - s2, s1
    return s1 * s1 + s2 * s2 - k * s1 * s2


def make_project(folder: Path):
    """Four sentences, each word a 0.3 s tone at 440 Hz, 0.6 s between sentences."""
    words, segs, t = [], [], 0.4
    for sent in SENTENCES:
        for w in sent.split():
            words.append({"text": w, "start": round(t, 3), "end": round(t + 0.3, 3)})
            segs.append((t, t + 0.3, 440, 0.3))
            t += 0.36
        t += 0.6
    total = round(t, 3)
    folder.mkdir(parents=True, exist_ok=True)
    tones(folder / "narration.wav", segs, total)
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(folder / "narration.wav"), "-c:a", "aac",
                    str(folder / "narration.m4a")], check=True)
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.write("spoken.txt", " ".join(SENTENCES))
    p.write("plan.json", json.dumps({"slides": [{"id": "s01", "at": "Five labs get"}, {"id": "s02", "at": "the rest compete"},
                                                 {"id": "s03", "at": "Investors pay"}]}))
    p.data.update(title="Script Test", audio_seconds=total, timing={"source": "elevenlabs", "words": len(words)},
                  host_picks={"s02": {"host": "right-tall", "at": "the rest compete"}},
                  scenes3d={"s02": {"src": "", "spec": {"objects": []}}})
    p.add_version(xv.split_sections(RAW), "build", "first")
    return p, words, total


def check_reading_the_script() -> None:
    p, words, _total = make_project(Path(tempfile.mkdtemp(prefix="script-")) / "p1")
    sc = rr.scene_script(p, "s02")
    assert sc["text"] == "the rest compete blind." and sc["before"] == "Every other lab starts behind and" and sc["after"] == "", sc
    assert rr.scene_script(p, "s01")["text"] == "Five labs get the briefings. Every other lab starts behind and"
    assert rr.scene_script(p, "s01")["after"] == "the rest compete blind."         # the sentence it stops in the middle of
    plan = rr.plan_reread(p, "s02", "  everyone   else competes without it. ")
    assert plan["read"] == "Every other lab starts behind and everyone else competes without it."
    assert plan["old_read"] == SENTENCES[1] and plan["previous_text"] == SENTENCES[0]
    assert plan["next_text"] == SENTENCES[2] + " " + SENTENCES[3]
    assert (plan["s0"], plan["s1"]) == (5, 15)
    for bad in ("", "the rest compete blind.", "x" * (rr.MAX_SCENE_CHARS + 1)):
        try:
            rr.plan_reread(p, "s02", bad)
            raise AssertionError(f"accepted {bad[:20]!r}")
        except rr.ScriptError:
            pass
    try:
        rr.scene_script(p, "s99")
        raise AssertionError("an unknown scene")
    except rr.ScriptError:
        pass
    # The pure parts.
    assert rr.sentence_range(words, 12, 15) == (5, 15) and rr.sentence_range(words, 0, 2) == (0, 5)
    host, off = rr.shift_host({"parts": [{"file": "a.mp4", "offset": 0.0, "seconds": 1.0},
                                         {"file": "b.mp4", "offset": 3.0, "seconds": 2.0},
                                         {"file": "c.mp4", "offset": 9.0, "seconds": 2.0}]}, 2.5, 6.0, 1.25)
    assert [q["offset"] for q in host["parts"]] == [0.0, 3.0, 10.25] and [c["name"] for c in off] == ["b.mp4"]
    assert rr.retag_section('<section id="s02" data-at="old words" data-kind="slide"><p data-at="x">a</p></section>', "new words here") \
        == '<section id="s02" data-at="new words here" data-kind="slide"><p data-at="x">a</p></section>'
    assert rr.opening_words("everyone else competes without it.", "the rest compete") == "everyone else competes"
    got = rr.take_words("one two", [{"text": "one", "start": 0.0, "end": 0.2}, {"text": "two", "start": 0.3, "end": 0.6}], 5.0, 0.7)
    assert got == [{"text": "one", "start": 5.0, "end": 5.2}, {"text": "two", "start": 5.3, "end": 5.6}]
    spread = rr.take_words("one two three", None, 5.0, 1.0)
    assert [w["text"] for w in spread] == ["one", "two", "three"] and 5.0 < spread[0]["start"] < spread[2]["end"] <= 6.0
    print("ok    the card's script: the scene's words, the rest of its sentence in grey; a change reads the whole sentence")


def check_a_change_is_read_again() -> None:
    import web_gui
    if not (shutil.which("ffmpeg") and shutil.which("ffprobe")):
        print("skip  no ffmpeg")
        return
    p, words, total = make_project(Path(tempfile.mkdtemp(prefix="script-")) / "p2")
    before = p.compile()
    t03 = next(m["t0"] for m in before["slides"] if m["id"] == "s03")
    sent = []
    take = Path(tempfile.mkdtemp(prefix="script-take-")) / "take.wav"
    tones(take, [(0.3, 3.3, 660, 0.25)], 3.8, sr=44100, ch=1)        # a 3.0 s reading with silence around it

    def tts(key, voice_id, model_id, text, previous, vs=None, extra=None):
        sent.append({"text": text, "extra": extra, "voice": voice_id, "model": model_id})
        return take.read_bytes(), "rid"

    keep = (web_gui._eleven_tts_part, web_gui._eleven_voice_settings, xv.align_words)
    web_gui._eleven_tts_part = tts
    web_gui._eleven_voice_settings = lambda *a, **k: {}
    xv.align_words = lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no network in a test"))
    try:
        plan = rr.plan_reread(p, "s02", "everyone else competes without it.")
        voice = {"voice_id": "voice123", "model_id": "eleven_v4", "similarity": 0.75, "clone_strength": None,
                 "cleaned": False, "noise": False}
        seen = []
        res = web_gui._xv_script_job(p, threading.Event(), lambda *a, **k: seen.append(a), plan=plan, key="k", voice=voice)
    finally:
        web_gui._eleven_tts_part, web_gui._eleven_voice_settings, xv.align_words = keep
    assert sent[0]["text"] == "Every other lab starts behind and everyone else competes without it."
    assert sent[0]["extra"] == {"previous_text": SENTENCES[0], "next_text": SENTENCES[2] + " " + SENTENCES[3]}, sent[0]
    old_len = words[14]["end"] - words[5]["start"]                    # the old sentence's speech
    delta = res["delta"]
    assert abs(delta - (3.0 - old_len)) < 0.15, (delta, old_len)      # the reading's own length, not the old one's
    assert abs(p.data["audio_seconds"] - (total + delta)) < 0.02 and p.data["narration_rev"] == 1
    assert abs(xv.media_seconds(p.dir / "narration.wav") - (total + delta)) < 0.02
    assert abs(xv.media_seconds(p.dir / "narration.m4a") - (total + delta)) < 0.1
    now = json.loads(p.read("words.json"))
    assert [w["text"] for w in now[:5]] == [w["text"] for w in words[:5]] and now[:5] == words[:5]
    assert " ".join(w["text"] for w in now[5:16]) == plan["read"]
    assert abs(now[5]["start"] - words[5]["start"]) < 0.12            # it starts where the old sentence started
    for a, b in zip(words[15:], now[16:]):
        assert a["text"] == b["text"] and abs(b["start"] - a["start"] - delta) < 0.002, (a, b)
    assert p.data["timing"]["words"] == len(now) and p.data["timing"]["edits"] == 1
    assert plan["read"] in p.read("spoken.txt") and SENTENCES[1] not in p.read("spoken.txt")
    # The sound: the new reading (660 Hz) where the old sentence was, the old words (440 Hz) after it, moved.
    x = pcm(p.dir / "narration.wav")
    mid = now[5]["start"] + 1.5
    assert power(x, mid, 660) > 50 * power(x, mid, 440)
    assert power(x, now[16]["start"] + 0.1, 440) > 50 * power(x, now[16]["start"] + 0.1, 660)
    assert power(x, words[0]["start"] + 0.1, 440) > 50 * power(x, words[0]["start"] + 0.1, 660)
    # The slide comes in on its new first words; the plan, the presenter pick and its 3D scene follow.
    raw = p.composition()
    assert 'id="s02" data-at="everyone else competes"' in raw and 'data-at="Five labs get"' in raw
    assert next(s["at"] for s in p.plan()["slides"] if s["id"] == "s02") == "everyone else competes"
    assert p.data["host_picks"]["s02"]["at"] == "everyone else competes"
    ver = p.data["versions"][-1]
    assert ver["kind"] == "script" and "s02" in ver["note"] and res["version"] == ver["n"] == p.data["current"]
    after = p.compile()
    s02 = next(m for m in after["slides"] if m["id"] == "s02")
    assert abs(s02["t0"] - now[10]["start"]) < 0.6 and "everyone else competes without it." in s02["spoken"], s02
    assert rr.scene_script(p, "s02")["text"] == "everyone else competes without it."
    assert rr.scene_script(p, "s02")["before"] == "Every other lab starts behind and"
    assert abs(next(m["t0"] for m in after["slides"] if m["id"] == "s03") - (t03 + delta)) < 0.05      # the next scene moved with it
    # It is marked to be made again, with notes that say what changed.
    st = rr.state(p)
    assert st["rebuild"] == ["s02"] and st["rev"] == 1 and st["edits"] == 1
    assert "the rest compete blind." in st["notes"]["s02"] and "everyone else competes without it." in st["notes"]["s02"]
    assert res["rebuild"] == {"slides": ["s02"], "feedback": st["notes"]["s02"]} and "↶ Undo" in res["message"]
    rr.rebuilt(p, ["s02"])
    assert rr.state(p)["rebuild"] == [] and rr.state(p)["notes"] == {}

    # ↶ Undo: the old reading is back, files and all. ↷ Redo: the new one.
    while p.data.get("narration_rev"):
        p.undo()
    assert abs(p.data["audio_seconds"] - total) < 0.02 and json.loads(p.read("words.json")) == words
    assert abs(xv.media_seconds(p.dir / "narration.wav") - total) < 0.02 and rr.files_rev(p) == 0
    y = pcm(p.dir / "narration.wav")
    assert power(y, words[12]["start"] + 0.1, 440) > 50 * power(y, words[12]["start"] + 0.1, 660)
    assert 'id="s02" data-at="the rest compete"' in p.composition() and p.read("spoken.txt") == " ".join(SENTENCES)
    assert next(s["at"] for s in p.plan()["slides"] if s["id"] == "s02") == "the rest compete"
    while not p.data.get("narration_rev"):
        p.undo(redo=True)
    assert abs(xv.media_seconds(p.dir / "narration.wav") - (total + delta)) < 0.02 and rr.files_rev(p) == 1
    assert json.loads(p.read("words.json")) == now
    print("ok    a change is read again at its own length: the words and scenes after it move, the slide comes in on "
          "its new words, the scene is marked to be made again; undo and redo move the narration too")


def check_the_page_and_the_routes() -> None:
    import web_gui
    p, _words, _total = make_project(Path(tempfile.mkdtemp(prefix="script-")) / "p3")
    keep = (web_gui._xv_project, web_gui._eleven_key)
    web_gui._xv_project = lambda title, pid: p if pid == p.id else None
    try:
        c = web_gui.app.test_client()
        r = c.post(f"/api/explainer/{p.id}/script", json={"title": "Script Test", "action": "get", "slide": "s02"})
        assert r.status_code == 200 and r.get_json()["script"]["text"] == "the rest compete blind."
        r = c.post(f"/api/explainer/{p.id}/script", json={"title": "Script Test", "action": "get", "slide": "nope"})
        assert r.status_code == 400 and "not a scene" in r.get_json()["error"]
        web_gui._eleven_key = lambda: ""
        r = c.post(f"/api/explainer/{p.id}/script", json={"title": "Script Test", "action": "reread", "slide": "s02", "text": "new words."})
        assert r.status_code == 400 and r.get_json().get("needs_key")
        web_gui._eleven_key = lambda: "k"
        r = c.post(f"/api/explainer/{p.id}/script", json={"title": "Script Test", "action": "reread", "slide": "s02",
                                                           "text": "the rest compete blind."})
        assert r.status_code == 400 and "same as before" in r.get_json()["error"]
        r = c.post(f"/api/explainer/{p.id}/script", json={"title": "Script Test", "action": "reread", "slide": "s02", "text": "new words."})
        assert r.status_code == 400 and "voice" in r.get_json()["error"]      # no voice on record and none sent: nothing is read
        assert web_gui._xv_state(p)["script"] == {"edits": 0, "rebuild": [], "notes": {}, "note": "", "rev": 0, "last": None,
                                                    "proxy_stale": False}
        # The presenter's preview copy lies on the narration's timeline: a script change makes it again
        # (2026-12-11: after two changes "the presentation clips ... flash on but don't play").
        made = []
        keep_prev = xv._host_preview
        xv._host_preview = lambda project, host, status: made.append(len(host["parts"]))
        try:
            assert rr.refresh_proxy(p) is False and made == []                      # no presenter: nothing to do
            p.data["host"] = {"parts": [{"file": "a.mp4", "offset": 3.0, "seconds": 2.0}], "proxy": "host/proxy.mp4", "created": 1.0}
            p.data["narration_rev"] = 2
            assert rr.proxy_stale(p) and rr.refresh_proxy(p) and made == [1]
            assert p.data["host"]["created"] > 1.0 and not rr.proxy_stale(p)
        finally:
            xv._host_preview = keep_prev
            p.data.pop("host", None)
            p.data["narration_rev"] = 0
        gui_src = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
        assert "_rr.refresh_proxy(proj, status)" in gui_src and 'if action == "proxy":' in gui_src
    finally:
        web_gui._xv_project, web_gui._eleven_key = keep
    for app in APPS:
        page = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for want in ("function _xvScriptCell(m, running)", "function _xvScriptPanel(m, running)", "xvScriptReread(this.dataset.id)",
                     "Read again and remake this scene", "if (job.kind === 'reread') _xvScriptDone(job.result);",
                     "_xvScriptCell(m, running),", "+ _xvScriptPanel(m, running);", "typing.classList.contains('xv-script-text')"):
            assert want in page, (app, want)
        for name in ("explainer_reread.py", "web_gui.py", "explainer_video.py"):
            assert (ROOT / app / name).read_bytes() == (ROOT / APPS[0] / name).read_bytes(), (app, name)
    gui = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    assert 'if p is not None and not p.data.get("narration_rev"):' in gui       # a fix of the MP3 does not write over it
    assert 'audio = p.dir / "narration.wav"' in gui                               # presenter clips are cut from its own narration
    # Nothing else may move (2026-12-11: "make sure the presentation clips nor any other scenes are not impacted").
    mk = lambda rows, wins=1: {"slides": [{"id": i, "t0": t, "t1": t + 1} for i, t in rows],        # noqa: E731
                               "host_windows": [{"t0": 0, "t1": 1, "layout": "full"}] * wins, "clock": {"gaps": []}}
    was = mk([("s01", 0.0), ("s02", 10.0), ("s03", 20.0), ("s04", 30.0)])
    assert rr.untouched_problems(was, mk([("s01", 0.0), ("s02", 10.0), ("s03", 22.5), ("s04", 32.5)]), 10.0, 14.0, 2.5) == []
    assert "s04" in rr.untouched_problems(was, mk([("s01", 0.0), ("s02", 10.0), ("s03", 22.5), ("s04", 39.0)]), 10.0, 14.0, 2.5)[0]
    assert "s01" in rr.untouched_problems(was, mk([("s01", 1.0), ("s02", 10.0), ("s03", 22.5), ("s04", 32.5)]), 10.0, 14.0, 2.5)[0]
    assert "same order" in rr.untouched_problems(was, mk([("s01", 0.0), ("s03", 10.0), ("s02", 22.5), ("s04", 32.5)]), 10.0, 14.0, 2.5)[0]
    assert "presenter" in rr.untouched_problems(was, mk([("s01", 0.0), ("s02", 10.0), ("s03", 22.5), ("s04", 32.5)], wins=2), 10.0, 14.0, 2.5)[0]
    assert rr.shift_sections({"sections": [{"t0": 2.0, "t1": 5.0, "layout": "full"}, {"t0": 20.0, "t1": 25.0, "layout": "left"}]}, 14.0, 2.5)["sections"] \
        == [{"t0": 2.0, "t1": 5.0, "layout": "full"}, {"t0": 22.5, "t1": 27.5, "layout": "left"}]
    assert "_rr.untouched_problems(before, proj.compile()" in gui_src and "proj.undo()" in gui_src
    print("ok    the routes refuse before anything is paid for; the page has the Script tick box, the box and the button")


if __name__ == "__main__":
    check_reading_the_script()
    check_a_change_is_read_again()
    check_the_page_and_the_routes()
    print("PASS  a scene's script can be read, changed and read again")
