"""✂️ Clips on whole sentences, and a clip player that stops on its End marker (user, 2026-12-08):
"the video clips are sometimes ending mid sentence -- be much more diligent on what clip ranges are being
used -- do a second pass to make sure that clip doesn't cut mid sentence", and "make sure the player stops
when it hit the end of a clip that you marked - you have to hit play again to continue outside of it - when
making a clip I need to hear what word it ends on".

No network and no paid call: ElevenLabs Speech-to-Text and the YouTube download are stand-ins.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_clip_sentences.py
"""
from __future__ import annotations

import asyncio
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="clip-sentences-"))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", str(_TMP / "channel"))
(_TMP / "out").mkdir()
(_TMP / "settings.json").write_text(json.dumps({"output_dir": str(_TMP / "out")}), encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_clipscene as xc  # noqa: E402
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

TITLE = "Clip sentences test"
# What the interview says, one word every 0.4 s from 0 s of the stretch heard (seconds in the interview).
SPEECH = ("So that is the setup. We built a model that writes most of our code now. It failed in testing "
          "twice before launch. Then we changed the plan for the whole team. And it worked better than anyone "
          "expected. That is the lesson.")


def speech_words(t0: float = 0.0, text: str = SPEECH, step: float = 0.4) -> list:
    out, t = [], t0
    for w in text.split():
        out.append({"text": w, "start": round(t, 3), "end": round(t + 0.3, 3)})
        t += step + (0.3 if w.endswith(".") else 0)
    return out


def at(words: list, word: str, n: int = 0) -> dict:
    return [w for w in words if w["text"] == word][n]


def check_fit() -> None:
    w = speech_words()
    sents = xv.speech_sentences(w)
    assert [s["text"].split()[0] for s in sents] == ["So", "We", "It", "Then", "And", "That"], sents
    assert all(s["closed"] for s in sents)
    # Abbreviations and initials do not end a sentence.
    ab = xv.speech_sentences(speech_words(text="Dr. Amodei said the U.S. leads. It does."))
    assert [s["text"] for s in ab] == ["Dr. Amodei said the U.S. leads.", "It does."], ab
    # Starts inside "We built…" and stops inside "Then we changed…": back to "We", on to "team."
    a, b = at(w, "model")["start"], at(w, "changed")["end"]
    f = xv.fit_to_sentences(w, a, b, 120)
    assert f["ok"] and f["start"] < at(w, "We")["start"] and f["start"] > at(w, "setup.")["end"], f
    assert f["end"] > at(w, "team.")["end"] and f["end"] < at(w, "And")["start"], f
    assert f["first"].startswith("We built") and f["last"].endswith("whole team."), f
    assert f["moved_start"] < 0 and f["moved_end"] > 0
    # Finishing the sentence would make it too long: it ends where the sentence before ended.
    keep = xv.SENTENCE_MAX
    xv.SENTENCE_MAX = at(w, "team.")["end"] - at(w, "We")["start"] - 0.5
    try:
        g = xv.fit_to_sentences(w, a, b, 120)
    finally:
        xv.SENTENCE_MAX = keep
    assert g["ok"] and g["last"].endswith("before launch."), g
    # The last sentence runs on past what was heard: it ends on the last whole one.
    cut = [x for x in w if x["start"] < at(w, "expected.")["start"]]
    h = xv.fit_to_sentences(cut, a, at(w, "better")["end"], 120)
    assert h["ok"] and h["last"].endswith("whole team."), h
    # A first sentence that runs in from before what was heard is not taken (its start was not heard).
    i = xv.fit_to_sentences([x for x in w if x["start"] >= at(w, "that", 1)["start"]], at(w, "code")["start"],
                            at(w, "launch.")["end"], 120, heard_from=at(w, "that", 1)["start"] - 0.1)
    assert i["ok"] and i["first"].startswith("It failed"), i
    # No sentence ends heard at all: not checked, and why.
    j = xv.fit_to_sentences([dict(x, text=x["text"].strip(".")) for x in w], a, b, 120)
    assert not j["ok"] and "no sentence ends" in j["why"], j
    print("ok    a clip grows back to its first sentence's start and on to its last sentence's end (or the one "
          "before, when that is too long or not heard); abbreviations are not sentence ends")


def ffmpeg_av(path: Path, seconds: float) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"testsrc2=size=320x180:rate=30:duration={seconds}", "-f", "lavfi",
                    "-i", f"sine=frequency=700:sample_rate=48000:duration={seconds}", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path)], check=True)


def make_project(web_gui):
    root = _TMP / "gui"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, TITLE)
    return pid, xv.open_project(p.dir)


def add_section(p, vid: str, section: list, seconds: float) -> None:
    """An interview moment downloaded as a stretch of the interview (seconds in the interview)."""
    rel = f"working/media/{vid}.mp4"
    ffmpeg_av(p.dir / rel, seconds)
    with p.lock:
        bundle = xv.load_youtube(p.data)
        bundle["videos"].append({"id": vid, "url": "https://www.youtube.com/watch?v=abcdefghijk", "title": "Interview",
                                 "youtube_id": "abcdefghijk", "file": rel, "source": "youtube", "section": section,
                                 "seconds": seconds, "width": 320, "height": 180, "has_audio": True, "status": "ready"})
        p.data["youtube"] = bundle
        p.save()


def check_pass(web_gui) -> None:
    pid, p = make_project(web_gui)
    heard = []
    # The interview's speech starts 100 s in (its words in interview time).
    interview = speech_words(100.0)

    def fake_range(src, key, start, end, **kw):
        sec = next(v for v in xv.load_youtube(xv.open_project(p.dir).data)["videos"] if src.name.startswith(v["id"]))["section"]
        heard.append((round(start, 2), round(end, 2)))
        return [dict(x, start=round(x["start"] - sec[0], 3), end=round(x["end"] - sec[0], 3)) for x in interview
                if start <= x["start"] - sec[0] < end]
    xc.transcribe_range = fake_range
    web_gui._eleven_key = lambda: "test-key"
    # A clip with room around it: cut again on whole sentences, without a new download.
    add_section(p, "yt_room", [90.0, 150.0], 60.0)
    clip = xv.yt_add_clip(p, "yt_room", str(at(interview, "model")["start"] - 90), str(at(interview, "changed")["end"] - 90), label="Room")
    rec = web_gui._xv_sentence_fit(xv.open_project(p.dir), clip["id"])
    c = next(x for x in xv.load_youtube(xv.open_project(p.dir).data)["clips"] if x["id"] == clip["id"])
    s = c["sentences"]
    assert s["ok"] and s["first"].startswith("We built") and s["last"].endswith("whole team."), s
    assert abs(c["start"] - (at(interview, "We")["start"] - 90 - 0.12)) < 0.13 and c["end"] > at(interview, "team.")["end"] - 90, c
    got = float(xv.probe_video(xv.open_project(p.dir).dir / c["file"])["seconds"])
    assert abs(got - (c["end"] - c["start"])) < 0.2, (got, c)               # the file was cut again
    assert rec["sentences"]["ok"]
    print(f"ok    an existing clip is heard and cut again on whole sentences: {s['moved_start']:+.1f} s at the start, "
          f"{s['moved_end']:+.1f} s at the end ({got:.1f} s now)")

    # A moment cut tight to its download: more of the interview is fetched first (the clip keeps its words).
    sec = [round(at(interview, "model")["start"] - 0.5, 2), round(at(interview, "changed")["end"] + 0.5, 2)]
    add_section(xv.open_project(p.dir), "yt_tight", sec, round(sec[1] - sec[0], 2))
    tight = xv.yt_add_clip(xv.open_project(p.dir), "yt_tight", "0.5", f"{sec[1] - sec[0] - 0.5:.2f}", label="Tight")
    asked = []

    def fake_download(url, dest, *, on_progress=None, runner=None, video_id="", section=None):
        asked.append(section)
        ffmpeg_av(Path(dest), round(section[1] - section[0], 2))
        return {"seconds": round(section[1] - section[0], 2), "width": 320, "height": 180, "has_audio": True, "title": "Interview"}
    web_gui._xv.yt_download = fake_download
    web_gui._xv_sentence_fit(xv.open_project(p.dir), tight["id"])
    v = next(x for x in xv.load_youtube(xv.open_project(p.dir).data)["videos"] if x["id"] == "yt_tight")
    c = next(x for x in xv.load_youtube(xv.open_project(p.dir).data)["clips"] if x["id"] == tight["id"])
    assert asked and asked[0][0] < sec[0] - 5 and asked[0][1] > sec[1] + 10, (asked, sec)
    assert v["section"][0] < sec[0] and c["sentences"]["ok"] and c["sentences"]["last"].endswith("whole team."), (v["section"], c["sentences"])
    print(f"ok    a clip at the edge of its download: more of the interview is fetched ({sec[0]:.1f}–{sec[1]:.1f} → "
          f"{v['section'][0]:.1f}–{v['section'][1]:.1f} s), then it is cut on whole sentences")

    # No ElevenLabs key: not checked, and the clip says why.
    web_gui._eleven_key = lambda: ""
    r = web_gui._xv_sentence_fit(xv.open_project(p.dir), clip["id"])
    assert not r["sentences"]["ok"] and "ElevenLabs API key" in r["sentences"]["why"], r["sentences"]
    web_gui._eleven_key = lambda: "test-key"

    # A new interview moment from the finder: downloaded with room, cut on whole sentences, then put on its slide.
    asked.clear()
    a, b = at(interview, "model")["start"], at(interview, "changed")["end"]
    out = web_gui._xv_interview_clip(xv.open_project(p.dir), "zyxwvutsrqp", a, b, "s01", "slide", "right", "Moment",
                                     known={"s01", "s02"})
    assert out["state"] == "started", out
    for _ in range(200):
        y = xv.load_youtube(xv.open_project(p.dir).data)
        on = [x for x in y["clips"] if x.get("slide") == "s01"]
        if on and (on[0].get("sentences") or {}).get("ok"):
            break
        time.sleep(0.1)
    vrec = next(x for x in y["videos"] if x["id"] == out["video"])
    assert asked[0] == (round(a - xv.SENTENCE_PAD_HEAD, 2), round(b + xv.SENTENCE_PAD_TAIL, 2)), (asked, a, b)
    assert on and on[0]["sentences"]["last"].endswith("whole team."), on
    assert vrec.get("want") and vrec.get("fit") and abs(vrec["fit"][0] - on[0]["start"]) < 0.01, vrec
    print("ok    a new interview moment is downloaded with room around it, cut on whole sentences, then placed")

    # The routes: one clip, or every clip in the video that is not checked yet (in the background).
    c2 = web_gui.app.test_client()
    xv.yt_assign(xv.open_project(p.dir), clip["id"], "s02", known={"s01", "s02"})
    r = c2.post(f"/api/explainer/{pid}/youtube", json={"title": TITLE, "action": "sentences", "id": clip["id"]})
    assert r.status_code == 200 and r.get_json()["success"], r.get_json()
    for _ in range(100):
        st = next(x for x in xv.load_youtube(xv.open_project(p.dir).data)["clips"] if x["id"] == clip["id"])["sentences"]
        if st.get("state") != "working":
            break
        time.sleep(0.1)
    assert st.get("ok"), st
    r = c2.post(f"/api/explainer/{pid}/youtube", json={"title": TITLE, "action": "sentences_all"})
    assert r.status_code == 400 and "already" in r.get_json()["error"], r.get_json()
    pub = xv.yt_public(xv.open_project(p.dir))["clips"]
    assert any((x.get("sentences") or {}).get("ok") for x in pub)
    print("ok    ✂️ Whole sentences on one clip, or on all of the video's clips; the page gets what each one found")
    return pid, clip


def check_player(web_gui, pid: str) -> None:
    """The clip editor's player stops ON the End marker; play again goes on past it."""
    if not xv.find_chrome():
        print("skip  player: no Chrome")
        return
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            for _ in range(200):
                if await ch.evaluate("document.readyState === 'complete' && typeof xvPlayer === 'function'"):
                    break
                await asyncio.sleep(0.1)
            url = f"/api/explainer/{pid}/file?title={TITLE}&path=working/media/yt_room.mp4"
            await ch.evaluate(f"""(() => {{ _xv.pid = {json.dumps(pid)}; _xv.title = {json.dumps(TITLE)};
                const m = document.getElementById('explainerModal'); m.style.display = 'flex';
                const host = document.createElement('div'); host.id = 'tplay'; m.appendChild(host);
                window.__st = {{ a: 0.4, b: 1.6, t: 0 }};
                xvPlayer(host, {{ url: {json.dumps(url)}, dur: 60, marks: true, muted: true, state: window.__st }});
                return true; }})()""")
            for _ in range(100):
                if await ch.evaluate("document.querySelector('#tplay video').readyState >= 2"):
                    break
                await asyncio.sleep(0.1)
            await ch.evaluate("document.querySelector('#tplay [data-act=\"play\"]').click()")
            await asyncio.sleep(2.6)
            first = await ch.evaluate("({p: document.querySelector('#tplay video').paused, t: document.querySelector('#tplay video').currentTime, st: window.__st.t})")
            title = await ch.evaluate("document.querySelector('#tplay [data-act=\"play\"]').title")
            await ch.evaluate("document.querySelector('#tplay [data-act=\"play\"]').click()")
            await asyncio.sleep(1.2)
            second = await ch.evaluate("({p: document.querySelector('#tplay video').paused, t: document.querySelector('#tplay video').currentTime})")
            return first, second, title
    try:
        first, second, title = asyncio.run(go())
    finally:
        srv.shutdown()
    assert first["p"] and abs(first["t"] - 1.6) < 0.06 and abs(first["st"] - 1.6) < 0.06, first
    assert not second["p"] and second["t"] > 2.0, second
    assert "stops on the End marker" in title, title
    print(f"ok    player: playing stops on the End marker ({first['t']:.2f} s, End 1.60 s); play again goes on past it "
          f"({second['t']:.2f} s)")


def check_page_and_sync() -> None:
    html = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ("function _xvSentLine(c, dis)", "xvClipSentencesAll()", "action: 'sentences'", "function _xvClipWork(yt)",
                   "+ '<div class=\"where\">' + where + '</div>' + _xvSentLine(c, dis)", "let stopAt = null;"):
        assert needle in html, needle
    for rel in ("explainer_video.py", "explainer_clipscene.py", "web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    print("ok    the page shows each clip's whole-sentences line and a check-all button; the container has the same code")


if __name__ == "__main__":
    import web_gui
    check_fit()
    pid, _clip = check_pass(web_gui)
    check_player(web_gui, pid)
    check_page_and_sync()
    print("PASS  clips on whole sentences; the clip player stops on its End marker")
