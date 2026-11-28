"""Clean up the sound: an Eleven v4 voiceover read again by the ElevenLabs
Voice Changer (same voice, older model) so it keeps v4's delivery without
its echo.

Checks: cuts in the quietest places with no part over the request limit;
every word keeps its time (the MP3 comes back the same length to the sample,
volume evened out); the request (model, settings, noise removal) and its
fallbacks (MP3 when the plan has no WAV, retry when busy); a part that comes
back a different length is refused; in place with the v4 reading kept for
Undo and the Explainer narration redone; once per voiceover; a fix's take on
a cleaned-up voiceover gets cleaned up too; new runs clean up after reading,
and keep the v4 MP3 when that fails; the dialog's checkbox and button. No
network: ElevenLabs is faked.

    python scriptcraft-app-v3/tests/test_revoice.py
"""
from __future__ import annotations

import json
import math
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="rv-settings-")) / "settings.json")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402
import web_gui  # noqa: E402

SR = 44100


def ffmpeg(*args) -> None:
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *args], check=True, capture_output=True)


def speech_like(path: Path, seconds: float, quiet=(264.0, 266.0)) -> None:
    """A 440 Hz 'voice' 6.3 s on, 0.7 s off, with one longer pause, as a 192k mono MP3."""
    q0, q1 = quiet
    ffmpeg("-f", "lavfi", "-i", f"sine=f=440:sample_rate={SR}:d={seconds}", "-af",
           f"volume='if(lt(mod(t,7),6.3),0.3,0)*if(between(t,{q0},{q1}),0,1)':eval=frame",
           "-ac", "1", "-c:a", "libmp3lame", "-b:a", "192k", str(path))


def pcm(path: Path) -> "list[float]":
    import array
    raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-ac", "1", "-ar", str(SR), "-f", "s16le", "-"],
                         capture_output=True, check=True).stdout
    a = array.array("h")
    a.frombytes(raw)
    return a


def onset(x, t: float) -> float:
    """The first sample at or after t (s) louder than a third of the peak, in seconds."""
    thr = max(abs(v) for v in x[:SR * 30]) / 3
    i = int(t * SR)
    while i < len(x) and abs(x[i]) < thr:
        i += 1
    return i / SR


class FakeSTS:
    """The Voice Changer: gives back what it was sent, 7 dB quieter (the real
    one comes back near -25 LUFS), plus `extra` seconds at the end."""

    def __init__(self, extra: float = 0.02):
        self.extra, self.calls = extra, []

    def __call__(self, key, voice_id, audio, voice_settings, noise=False):
        secs = web_gui._audio_seconds(Path(audio))
        self.calls.append({"voice_id": voice_id, "seconds": secs, "settings": dict(voice_settings), "noise": noise})
        out = Path(audio).with_name(Path(audio).stem + "_sts.wav")
        if self.extra >= 0:
            af = f"volume=-7dB,apad=pad_dur={self.extra}"
        else:
            af = f"volume=-7dB,atrim=end={secs + self.extra}"
        ffmpeg("-i", str(audio), "-af", af, "-c:a", "pcm_s16le", str(out))
        return out.read_bytes(), int(round(secs / 60 * 730))


def check_cuts() -> None:
    levels = []
    for k in range(70000):                       # 700 s of 10 ms levels
        t = k / 100
        speech = (t % 7) < 6.3 and not (264 <= t < 266)
        levels.append(-20.0 if speech else -70.0)
    cuts = web_gui._eleven_revoice_cuts(levels, 700.0)
    bounds = [0.0] + cuts + [700.0]
    assert len(cuts) == 2 and all(b - a <= 280.0 for a, b in zip(bounds, bounds[1:])), cuts
    assert 264.2 <= cuts[0] <= 265.8, cuts                   # the longest pause, in its middle
    for c in cuts:                                           # always in a pause
        assert levels[int(c * 100)] == -70.0 and levels[int(c * 100) - 15] == -70.0, c
    assert web_gui._eleven_revoice_cuts(levels[:20000], 200.0) == []
    flat = [-20.0] * 40000                                   # no pause at all: one cut, under the limit
    cuts = web_gui._eleven_revoice_cuts(flat, 400.0)
    assert len(cuts) == 1 and 220.0 <= cuts[0] <= 280.0, cuts


def check_file() -> None:
    d = Path(tempfile.mkdtemp(prefix="rv-file-"))
    src = d / "v4.mp3"
    speech_like(src, 600.0)
    fake = FakeSTS(0.02)
    keep = (web_gui._eleven_sts, web_gui._eleven_voice_settings)
    try:
        web_gui._eleven_sts = fake
        web_gui._eleven_voice_settings = lambda key, vid, sim, cs=None: {
            "stability": 0.5, "similarity_boost": sim, "style": 0.26, "use_speaker_boost": True,
            "speed": 0.94, "clone_strength": 1.0}
        seen = []
        out = d / "clean.mp3"
        info = web_gui._eleven_revoice_file(src, out, "sk_test", "voiceABC123", 1.0, True,
                                            progress=lambda k, n: seen.append((k, n)))
        assert info["pieces"] == 3 and seen == [(0, 3), (1, 3), (2, 3)], (info, seen)
        assert all(c["seconds"] <= 280.0 for c in fake.calls) and abs(sum(c["seconds"] for c in fake.calls) - 600) < 0.01
        assert 263.5 < fake.calls[0]["seconds"] < 266.5, fake.calls[0]       # cut in the long pause
        st = fake.calls[0]["settings"]
        assert st == {"stability": 0.5, "similarity_boost": 1.0, "style": 0.26, "use_speaker_boost": True}, st
        assert all(c["noise"] for c in fake.calls) and info["noise"] and info["drift_ms"] == 20
        # Same length; every 'word' starts where it did; the volume back at the voiceover level.
        a, b = pcm(src), pcm(out)
        assert abs(len(a) - len(b)) / SR < 0.03, (len(a) / SR, len(b) / SR)
        for t in (6.9, 139.9, 265.9, 412.9, 560.9):
            assert abs(onset(a, t) - onset(b, t)) < 0.01, (t, onset(a, t), onset(b, t))
        lufs = web_gui._eleven_fix_lufs(out)
        assert abs(lufs - web_gui.ELEVEN_TARGET_LUFS) < 1.0, lufs
        # A part that comes back a different length would move the words: refused.
        fake2 = FakeSTS(-0.6)
        web_gui._eleven_sts = fake2
        try:
            web_gui._eleven_revoice_file(src, d / "bad.mp3", "sk_test", "voiceABC123", 1.0)
            raise AssertionError("a part 0.6 s short was taken")
        except RuntimeError as e:
            assert "would move" in str(e) and len(fake2.calls) == 1, e
        assert not (d / "bad.mp3").exists()
    finally:
        web_gui._eleven_sts, web_gui._eleven_voice_settings = keep


def check_request() -> None:
    d = Path(tempfile.mkdtemp(prefix="rv-req-"))
    wav = d / "in.wav"
    ffmpeg("-f", "lavfi", "-i", f"sine=f=440:sample_rate={SR}:d=2", "-c:a", "pcm_s16le", str(wav))

    class R:
        def __init__(self, status, content=b"", body=None, headers=None):
            self.status_code, self.content, self._b = status, content, body
            self.headers, self.text = headers or {}, json.dumps(body) if body is not None else ""

        def json(self):
            return self._b

    posts, replies = [], []

    def fake_post(url, params=None, headers=None, files=None, data=None, timeout=None, **kw):
        posts.append({"url": url, "params": dict(params or {}), "data": dict(data or {}),
                      "file": files["audio"][0] if files else None, "key": (headers or {}).get("xi-api-key")})
        return replies.pop(0)

    keep = (web_gui.requests.post, web_gui.time.sleep)
    try:
        web_gui.requests.post = fake_post
        web_gui.time.sleep = lambda s: None
        vs = {"stability": 0.5, "similarity_boost": 0.9, "style": 0.2, "use_speaker_boost": True, "speed": 0.94,
              "clone_strength": 1.0}
        replies[:] = [R(200, b"RIFFdata", headers={"character-cost": "545"})]
        audio, cost = web_gui._eleven_sts("sk_test_rv", "voiceABC123", wav, vs, noise=False)
        p = posts[-1]
        assert audio == b"RIFFdata" and cost == 545 and p["url"].endswith("/v1/voice-changer/voiceABC123"), p
        assert p["params"] == {"output_format": "wav_44100"} and p["file"] == "in.wav" and p["key"] == "sk_test_rv"
        assert p["data"]["model_id"] == "eleven_multilingual_sts_v2" and p["data"]["remove_background_noise"] == "false"
        assert json.loads(p["data"]["voice_settings"]) == {"stability": 0.5, "similarity_boost": 0.9, "style": 0.2,
                                                           "use_speaker_boost": True}
        assert p["data"]["seed"] == "12345"
        # A plan without WAV output: MP3 instead. Busy: try again.
        posts.clear()
        replies[:] = [R(403, body={"detail": {"status": "output_format_not_allowed",
                                              "message": "This output format requires a Pro subscription tier."}}),
                      R(429, body={"detail": {"status": "too_many_concurrent_requests", "message": "busy"}}),
                      R(200, b"ID3mp3", headers={})]
        audio, cost = web_gui._eleven_sts("sk_test_rv", "voiceABC123", wav, vs, noise=True)
        assert audio == b"ID3mp3" and cost == 0 and len(posts) == 3, posts
        assert [q["params"]["output_format"] for q in posts] == ["wav_44100", "mp3_44100_192", "mp3_44100_192"]
        assert posts[0]["data"]["remove_background_noise"] == "true"
        # Missing permission: a plain message that names Voice Changer, without the key.
        replies[:] = [R(401, body={"detail": {"status": "missing_permissions",
                                              "message": "The API key sk_test_rv is missing speech_to_speech."}})]
        try:
            web_gui._eleven_sts("sk_test_rv", "voiceABC123", wav, vs)
            raise AssertionError("no error")
        except RuntimeError as e:
            assert "Voice Changer" in str(e) and "sk_test_rv" not in str(e), e
    finally:
        web_gui.requests.post, web_gui.time.sleep = keep


def wait_job(client, job_id: str, limit: float = 300.0) -> dict:
    t0 = time.time()
    while time.time() - t0 < limit:
        s = client.get(f"/api/elevenlabs/tts/{job_id}").get_json()
        if s.get("status") != "running":
            return s
        time.sleep(0.3)
    raise AssertionError("job did not finish")


def check_route() -> None:
    d = Path(tempfile.mkdtemp(prefix="rv-route-"))
    title, pid = "Revoice Test", "20261128_120000_0abc"
    vo = d / "out" / "voiceover"
    vo.mkdir(parents=True)
    name = "Revoice_Test_elevenlabs_Roz_20261128_100000.mp3"
    mp3 = vo / name
    speech_like(mp3, 330.0, quiet=(250.0, 252.0))
    original = mp3.read_bytes()
    dur = web_gui._audio_seconds(mp3)
    words, t = [], 0.0
    while t + 6.3 < dur:                                  # one 'sentence' per tone
        words += [{"text": "Hello", "start": round(t, 3), "end": round(t + 3.0, 3)},
                  {"text": "there.", "start": round(t + 3.2, 3), "end": round(t + 6.3, 3)}]
        t += 7.0
    mp3.with_suffix(".txt").write_text(" ".join(w["text"] for w in words), encoding="utf-8")
    mp3.with_name(mp3.stem + ".voice.json").write_text(json.dumps(
        {"voice_id": "voiceABC123", "model_id": "eleven_v4", "similarity": 0.9, "clone_strength": 1.0}))
    pdir = d / "out" / "explainer" / pid
    pdir.mkdir(parents=True)
    (pdir / "words.json").write_text(json.dumps(words))
    (pdir / "project.json").write_text(json.dumps({
        "title": title, "voiceover": name, "audio_seconds": dur, "timing": {"source": "elevenlabs"},
        "host": {"parts": [{"file": "/x/c1.mp4", "orig": "/x/clip_01.mp4", "offset": 10.0, "seconds": 20.0}]}}))
    fake = FakeSTS(0.0)
    tts_calls = []

    def fake_tts(key, voice_id, model_id, text, previous_ids, voice_settings=None, extra=None):
        tts_calls.append(text)
        take = d / "take.mp3"
        n = len(text.split())
        ffmpeg("-f", "lavfi", "-i", f"sine=f=660:sample_rate={SR}:d={0.2 + n * 3.1 + 0.3}", "-af",
               "volume='if(between(t,0.2," + str(0.2 + n * 3.1) + "),0.3,0)':eval=frame",
               "-ac", "1", "-c:a", "libmp3lame", "-b:a", "128k", str(take))
        return take.read_bytes(), "req1"

    keep = (web_gui._get_run_output_dir, web_gui._eleven_key, web_gui._eleven_voice_settings, web_gui._eleven_sts,
            web_gui._eleven_tts_part)
    try:
        web_gui._get_run_output_dir = lambda title_, create=True: d / "out"
        web_gui._eleven_key = lambda: "sk_test_rv"
        web_gui._eleven_voice_settings = lambda key, vid, sim, cs=None: {"stability": 0.5, "similarity_boost": sim}
        web_gui._eleven_sts = fake
        web_gui._eleven_tts_part = fake_tts
        c = web_gui.app.test_client()
        for bad in ("../x.mp3", "nope.mp3", ""):
            assert c.post("/api/elevenlabs/revoice", json={"title": title, "file": bad}).status_code == 400, bad
        # An Explainer job running on this MP3: wait.
        xv._job_set(pid, status="running")
        try:
            r = c.post("/api/elevenlabs/revoice", json={"title": title, "file": name})
            assert r.status_code == 409 and "Explainer" in r.get_json()["error"], r.get_json()
        finally:
            xv._job_set(pid, status="done")
        st = c.post("/api/elevenlabs/revoice", json={"title": title, "file": name, "noise": True}).get_json()
        assert st["success"] and 3800 < st["credits_estimate"] < 4200, st
        s = wait_job(c, st["job_id"])
        assert s["status"] == "done" and s["pieces"] == 2 and s["explainers"] == [pid], s
        assert [h["kind"] for h in s["history"]] == ["revoice"] and s["history"][0]["noise"] is True
        assert fake.calls[0]["voice_id"] == "voiceABC123" and fake.calls[0]["settings"]["similarity_boost"] == 0.9
        assert 249.5 < fake.calls[0]["seconds"] < 252.5, fake.calls[0]
        folder = vo / "fixes" / mp3.stem
        assert (folder / "before_fix_01.mp3").read_bytes() == original and mp3.read_bytes() != original
        assert not (folder / "revoice.part.mp3").exists()
        assert abs(web_gui._audio_seconds(mp3) - dur) < 0.03
        assert abs(xv.media_seconds(pdir / "narration.wav") - dur) < 0.05 and (pdir / "narration.m4a").is_file()
        # The preview sees the new copy's version, so an open preview loads it again.
        import inspect
        src = inspect.getsource(web_gui._xv_state)
        assert '"audio_v": audio_v' in src and 'narration.m4a").stat().st_mtime' in src
        f = c.get("/api/elevenlabs/fix/files?title=" + title).get_json()
        assert f["files"][0]["cleaned"] is True and f["files"][0]["fixes"] == 1, f
        ld = c.post("/api/elevenlabs/fix/load", json={"title": title, "file": name}).get_json()
        assert ld["success"] and ld["cleaned"] is True and ld["revoice_credits_per_min"] == 730, ld
        # Once per voiceover.
        r = c.post("/api/elevenlabs/revoice", json={"title": title, "file": name})
        assert r.status_code == 400 and "already cleaned up" in r.get_json()["error"]
        # A fix's take on a cleaned-up voiceover is cleaned up too (same noise setting).
        n0 = len(fake.calls)
        tk = c.post("/api/elevenlabs/fix/take", json={"title": title, "file": name, "first": 3, "last": 3,
                                                      "voice_id": "voiceABC123", "model_id": "eleven_v4",
                                                      "similarity": 0.9, "clone_strength": 1.0}).get_json()
        assert tk["success"] and tk["cleaned"] is True and len(fake.calls) == n0 + 1 and fake.calls[-1]["noise"], tk
        assert tts_calls == ["Hello there."] and list(folder.glob("take_*_raw.wav")), list(folder.iterdir())
        # Undo: the v4 reading back, the Explainer narration made from it, no presenter clip flagged.
        un = c.post("/api/elevenlabs/fix/undo", json={"title": title, "file": name}).get_json()
        assert un["success"] and un["history"] == [] and un["explainers"] == [pid] and un["clips"] == [], un
        assert mp3.read_bytes() == original
        assert c.post("/api/elevenlabs/fix/load", json={"title": title, "file": name}).get_json()["cleaned"] is False
        # A take on the v4 reading is not cleaned up.
        n0 = len(fake.calls)
        tk = c.post("/api/elevenlabs/fix/take", json={"title": title, "file": name, "first": 3, "last": 3,
                                                      "voice_id": "voiceABC123", "model_id": "eleven_v4",
                                                      "similarity": 0.9, "clone_strength": 1.0}).get_json()
        assert tk["success"] and tk["cleaned"] is False and len(fake.calls) == n0, tk
    finally:
        (web_gui._get_run_output_dir, web_gui._eleven_key, web_gui._eleven_voice_settings, web_gui._eleven_sts,
         web_gui._eleven_tts_part) = keep
        with xv._PROJECTS_LOCK:
            xv._PROJECTS.pop(str(pdir.resolve()), None)


def check_new_run() -> None:
    d = Path(tempfile.mkdtemp(prefix="rv-run-"))
    part = d / "part.mp3"
    speech_like(part, 40.0, quiet=(20.0, 21.0))
    keep = (web_gui._eleven_tts_part, web_gui._eleven_voice_settings, web_gui._eleven_sts)
    try:
        web_gui._eleven_tts_part = lambda *a, **k: (part.read_bytes(), "")
        web_gui._eleven_voice_settings = lambda key, vid, sim, cs=None: {"stability": 0.5, "similarity_boost": sim}
        fake = FakeSTS(0.0)
        web_gui._eleven_sts = fake
        out = d / "voiceover" / "Run_elevenlabs_Roz_20261128_120000.mp3"
        web_gui._eleven_run("rv-job-1", "sk_test", "voiceABC123", "Roz", "eleven_v4", ["One.", "Two."], out,
                            1.0, 1.0, True, False)
        job = web_gui._ELEVEN_JOBS["rv-job-1"]
        assert job["status"] == "done" and job["revoiced"]["pieces"] == 1 and not job["revoice_error"], job
        assert len(fake.calls) == 1 and abs(fake.calls[0]["seconds"] - 80.0) < 0.1, fake.calls
        hist = web_gui._eleven_fix_history(out)
        assert [h["kind"] for h in hist] == ["revoice"] and (out.parent / "fixes" / out.stem / "before_fix_01.mp3").is_file()
        assert abs(web_gui._audio_seconds(out) - 80.0) < 0.05
        # The clean-up fails: the v4 reading is saved as it was, with the reason.
        def broken(*a, **k):
            raise RuntimeError("ElevenLabs error 500: down")
        web_gui._eleven_sts = broken
        out2 = d / "voiceover" / "Run_elevenlabs_Roz_20261128_130000.mp3"
        web_gui._eleven_run("rv-job-2", "sk_test", "voiceABC123", "Roz", "eleven_v4", ["One."], out2,
                            1.0, 1.0, True, False)
        job = web_gui._ELEVEN_JOBS["rv-job-2"]
        assert job["status"] == "done" and job["revoiced"] is None and "down" in job["revoice_error"], job
        assert out2.is_file() and web_gui._eleven_fix_history(out2) == []
        # Off: no Voice Changer request.
        web_gui._eleven_sts = fake
        n0 = len(fake.calls)
        web_gui._eleven_run("rv-job-3", "sk_test", "voiceABC123", "Roz", "eleven_v4", ["One."],
                            d / "voiceover" / "Run3.mp3", 1.0, 1.0, False, False)
        assert web_gui._ELEVEN_JOBS["rv-job-3"]["status"] == "done" and len(fake.calls) == n0
    finally:
        web_gui._eleven_tts_part, web_gui._eleven_voice_settings, web_gui._eleven_sts = keep


def check_ui_and_copies() -> None:
    v = web_gui.app.test_client()
    html = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for s in ('id="elRevoice"', 'id="elRevoiceNoise"', 'id="elFixRevoiceBtn"', "/api/elevenlabs/revoice",
              "async function elFixRevoice(", "revoice: revoice, revoice_noise: revoiceNoise", "s.revoice_error",
              "last.kind === 'revoice'", "d.cleaned", "'&v=' + (s.audio_v || 0)",
              "(a.ended && narr >= a.duration - 0.5)", "if (inGap || inEnd || over) { if (!a.paused) a.pause(); }"):
        assert s in html, s
    del v
    for name in ("web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name


def main() -> None:
    check_cuts()
    print("ok    cuts: in the quietest place, no part over 280 s")
    check_request()
    print("ok    request: Voice Changer, Multilingual v2, voice settings only, MP3 fallback, retry, plain errors")
    check_file()
    print("ok    file: 3 parts for 10 min, each word within 10 ms, -18 LUFS; a part that drifts is refused")
    check_route()
    print("ok    in place: v4 reading kept, Explainer narration redone, once only, takes cleaned too, undo")
    check_new_run()
    print("ok    new runs: cleaned up after reading; kept as v4 when it fails; off = no request")
    check_ui_and_copies()
    print("PASS  clean up the sound: v4's delivery through the Voice Changer, same timing, Undo kept")


if __name__ == "__main__":
    main()
