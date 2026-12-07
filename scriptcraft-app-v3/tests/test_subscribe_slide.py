"""The subscribe ask (user, 2026-12-02): "make sure the explainer asks for viewers to
subscribe in between two of the slides about 25% into the video. Add that as its own
slide that I can edit the script for (give me a default script e.g. 'please be sure
to subscribe as it really helps the channel')."

Checks: the slide break nearest 25% (never in the hook opening or right after a chapter
card; a chapter break close by wins; none in a cut that stops short); the slide is added
with the default words, plays once its voice is made, in the pause after its slide, with
the built-in design (or Claude's); it follows the slides until the user moves it; off /
on / remove; the routes (added when the dialog opens a video, voiced once, the default
words saved without touching the other settings); the dialog's controls. No network:
ElevenLabs is a stand-in.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_subscribe_slide.py
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="sub-channel-"))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="sub-settings-")) / "settings.json")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

TOKENS = [f"w{chr(97 + i // 26)}{chr(97 + i % 26)}" for i in range(50)]
# (id, first word index, kind): a hook, chapter 1 (s03-s06), chapter 2 (s07-s10).
DECK = [("s01", 0, "hook-card"), ("s02", 4, "slide"), ("s03", 8, "chapter"), ("s04", 12, "slide"),
        ("s05", 16, "slide"), ("s06", 20, "slide"), ("s07", 24, "chapter"), ("s08", 30, "slide"),
        ("s09", 36, "slide"), ("s10", 42, "slide")]


def make_project(folder: Path, title: str = "Subscribe test"):
    words, t = [], 0.0
    for w in TOKENS:
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3
    folder.mkdir(parents=True, exist_ok=True)
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.data.update(title=title, audio_seconds=round(t, 3))          # 15.0 s: 25% is 3.75 s
    raw = "\n".join(f'<section id="{sid}" data-at="{" ".join(TOKENS[i:i + 3])}" data-kind="{kind}">'
                    f'<h1 class="h1">Slide {sid}</h1></section>' for sid, i, kind in DECK)
    p.add_version(xv.split_sections(raw), "build", "first")
    return p


def voice(p, iid: str, seconds: float = 3.0):
    src = tv.tone(Path(tempfile.mkdtemp(prefix="sub-talk-")) / "talk.wav", 620, seconds)
    return xv.insert_set_talk(p, iid, src, xv.SUBSCRIBE_DEFAULT_TEXT, voice="Roz")


def check_anchor() -> None:
    def deck(rows):
        return [{"id": sid, "t1": t1, "kind": kind} for sid, t1, kind in rows]
    base = [("s01", 2, "hook-card"), ("s02", 4, "slide"), ("s03", 6, "chapter"), ("s04", 18, "slide"),
            ("s05", 26, "slide"), ("s06", 40, "slide"), ("s07", 60, "chapter"), ("s08", 80, "slide"), ("s09", 100, "slide")]
    assert xv.subscribe_anchor(deck(base), 100) == "s05", "the break nearest 25 s (s04 ends at 18, s05 at 26)"
    # A chapter break within 6% wins over a nearer slide break.
    ch = [r if r[0] != "s06" else ("s06", 30, "slide") for r in base]
    ch = ch[:6] + [("s065", 31, "chapter")] + ch[6:]
    assert xv.subscribe_anchor(deck(ch), 100) == "s06", "the end of a chapter, 5 s past 25%"
    # Never in the hook opening, never right after a chapter card.
    early = [("s01", 10, "hook-card"), ("s02", 24, "slide"), ("s03", 26, "chapter"), ("s04", 50, "slide"), ("s05", 90, "slide")]
    assert xv.subscribe_anchor(deck(early), 100) == "", "s02 is the hook, s03 is a chapter card; s04 is too far"
    # A cut that stops before 25% (a test clip): not in this cut.
    assert xv.subscribe_anchor(deck(base[:3]), 100) == ""
    assert xv.subscribe_anchor([], 100) == "" and xv.subscribe_anchor(deck(base), 0) == ""
    print("ok    place: the slide break nearest 25% of the narration, a chapter's end close by wins, never in the hook "
          "or after a chapter card, none in a cut that stops short")


def check_compile():
    root = Path(tempfile.mkdtemp(prefix="sub-"))
    p = make_project(root / "run" / "explainer" / xv.new_project_id())
    base = p.compile()
    assert base["subscribe_after"] == "" and [m["id"] for m in base["slides"]] == [d[0] for d in DECK]
    rec = xv.subscribe_ensure(p)
    assert rec["role"] == "subscribe" and rec["auto"] and rec["talk"]["text"] == xv.SUBSCRIBE_DEFAULT_TEXT
    assert rec["talk"]["text"] == "Thank you for watching this far. If this is useful, please subscribe. It really helps the channel."
    assert xv.subscribe_ensure(p, "other words")["id"] == rec["id"], "one per video"
    comp = p.compile()
    assert comp["subscribe_after"] == "s04" and [m["id"] for m in comp["slides"]] == [d[0] for d in DECK], \
        "placed after s04 (4.8 s: s03 is a chapter card), not in the video until its voice is made"
    voice(p, rec["id"], 3.0)
    comp = p.compile()
    ids = [m["id"] for m in comp["slides"]]
    assert ids == ["s01", "s02", "s03", "s04", rec["id"], "s05", "s06", "s07", "s08", "s09", "s10"], ids
    meta = comp["slides"][4]
    assert meta["role"] == "subscribe" and meta["new_slide"] and not meta["made"], meta
    g = next(x for x in comp["clock"]["gaps"] if x["id"] == rec["id"])
    assert abs(g["dur"] - (3.0 + xv.INSERT_SLIDE_BEAT_IN + xv.INSERT_SLIDE_BEAT_OUT)) < 0.03, g
    assert abs(comp["slides"][5]["t0"] - g["wall1"]) < 1e-3, "the next slide comes up as the narration goes on"
    sec = re.search(r'<section\b[^>]*id="' + rec["id"] + r'"[^>]*>[\s\S]*?</section>', comp["html"]).group(0)
    for s in ("SUBSCRIBE", "✓ SUBSCRIBED", "AI with Roz", ">Thank you for watching this far.</h2>",
              ">If this is useful, please subscribe.</p>"):
        assert s in sec, s
    assert sec.count("data-t=") >= 4, "button, Subscribed, bell and cursor come in on its own clock"
    # The button is red, before and after the press (user, 2026-12-04: "the subscribe button should be red").
    assert "background: #ff0033" in sec and "background: #cc0029" in sec and "\n}" not in sec and "white-space: nowrap" in sec, \
        "every CSS rule survives"
    assert 'data-hud="off"' in sec and "left: 330px; top: 540px; width: 1260px" in sec, "centred until her clip is made"
    assert ">AR<" in sec and "@AIwithRozChannel" in sec and "</svg>Like</div>" in sec and "Bell on" in sec
    # One panel on the faded scene; a pointer presses Like, then Subscribe, each with a click.
    assert 'class="slide kind-slide scene-back"' in sec and 'class="sub-panel"' in sec, "its words are on its own panel: the scene shows around it"
    assert sec.count('data-sfx="click"') == 2 and "</svg>Liked</div>" in sec, "Like and Subscribe are both clicked, each with its sound"
    like_t = float(re.search(r'class="sub-chip sub-liked"[^>]*data-t="([0-9.]+)"', sec).group(1))
    sub_t = float(re.search(r'class="sub-btn sub-done"[^>]*data-t="([0-9.]+)"', sec).group(1))
    assert g["wall0"] < like_t < sub_t < g["wall1"], ("Like first, then Subscribe, both while the slide is up", like_t, sub_t, g)
    assert sec.count('data-anim="press"') == 2 and 'data-anim="glide"' in sec and 'data-anim="shift"' in sec and "data-move=" in sec
    assert not [w for w in meta.get("warnings") or [] if "data-anim" in (w.get("msg") or "")], meta.get("warnings")
    assert rec["host"] == {"layout": "right", "frame": ""}, "her place is the right half by default"
    talks = xv.insert_audio_plan(p, comp, 0.0, comp["end"])
    assert len(talks) == 1 and abs(talks[0]["offset"] - (g["wall0"] + xv.INSERT_SLIDE_BEAT_IN)) < 1e-3, talks
    print("ok    the subscribe slide: default words, after s04 (about 25% in), in the video once voiced, the narration "
          "waits for it; the built-in design (channel, words, Subscribe → Subscribed, bell)")
    return p, rec


def check_move_off(p, rec) -> None:
    slides = p.compile()["slides"]
    got = xv.subscribe_set(p, move="later", slides=slides)
    assert got["after"] == "s05" and got["auto"] is False
    assert p.compile()["subscribe_after"] == "s05" and [m["id"] for m in p.compile()["slides"]][5] == rec["id"]
    xv.subscribe_set(p, move="earlier", slides=p.compile()["slides"])
    xv.subscribe_set(p, move="earlier", slides=p.compile()["slides"])
    assert p.compile()["subscribe_after"] == "s03", "the user may put it anywhere"
    xv.subscribe_set(p, move="auto", slides=p.compile()["slides"])
    assert p.compile()["subscribe_after"] == "s04" and xv.subscribe_record(p.data)["auto"]
    try:
        xv.subscribe_set(p, move="earlier", slides=[{"id": "zz"}])
        raise AssertionError("moved outside the cut")
    except xv.InsertError:
        pass
    xv.subscribe_set(p, on=False)
    assert rec["id"] not in [m["id"] for m in p.compile()["slides"]] and p.compile()["subscribe_after"] == ""
    assert xv.subscribe_ensure(p) is None, "off stays off"
    xv.subscribe_set(p, on=True)
    assert rec["id"] in [m["id"] for m in p.compile()["slides"]], "on again, with its voice"
    # Claude's design replaces the built-in one; with a presenter on the right it sits on the left.
    xv.insert_set_html(p, rec["id"], f'<section id="x" data-at="Thank you for watching" data-kind="slide"><h1 class="h1">Made</h1></section>')
    sec = re.search(r'<section\b[^>]*id="' + rec["id"] + r'"[^>]*>[\s\S]*?</section>', p.compile()["html"]).group(0)
    assert ">Made<" in sec and "SUBSCRIBED" not in sec
    right = xv.subscribe_section("vi_abcdef12", xv.SUBSCRIBE_DEFAULT_TEXT, 3.0, "AI with Roz", host="right")
    assert "left:120px; top:540px; width:920px" in right, "on the left half"
    # Its panel ends where her panel begins (the panel's own edge stands between them; the gold rule is gone).
    assert ".sub-panel { position:absolute; left:76px; top:92px; width:1008px" in right and "left:1084px" not in right
    lefts = [int(x) for x in re.findall(r"left:(\d+)px", right)]
    assert max(lefts) <= 1084, "nothing in her half"
    full = xv.subscribe_section("vi_abcdef12", xv.SUBSCRIBE_DEFAULT_TEXT, 3.0, "AI with Roz", host="full")
    assert "top:800px" in full and "kicker" not in full and "Bell on" not in full, "the card alone, low, over a full-frame presenter"
    pip = xv.subscribe_section("vi_abcdef12", xv.SUBSCRIBE_DEFAULT_TEXT, 3.0, "AI with Roz", host="pip")
    assert max(int(x) for x in re.findall(r"left:(\d+)px", pip)) < 1296, "the corner window stays clear"
    # Her clip made from the slide's voice: the slide is laid out around her on the right.
    clip = p.dir / "working" / "media" / "host_sub.mp4"
    tv.ffmpeg("-f", "lavfi", "-i", "color=c=0x334466:size=320x180:rate=30:duration=3", "-c:v", "libx264",
              "-pix_fmt", "yuv420p", str(clip))

    def her(items):
        r = next(v for v in items if v["id"] == rec["id"])
        r["host"] = {"layout": "right", "frame": "", "file": "working/media/host_sub.mp4", "seconds": 3.0, "w": 320, "h": 180,
                     "voice_made": r["talk"]["made"]}
        r["html"] = ""                    # the built-in design again (not Claude's from above)
    xv._inserts_mutate(p, her)
    comp = p.compile()
    sec = re.search(r'<section\b[^>]*id="' + rec["id"] + r'"[^>]*>[\s\S]*?</section>', comp["html"]).group(0)
    assert 'data-host="right"' in sec and "left: 120px; top: 540px; width: 920px" in sec, sec[:400]
    assert any(w.get("insert") == rec["id"] and w["layout"] == "right" for w in comp["host_windows"]), "her footage window"
    # Rendered in a video with no presenter of its own: her clip (red) fills the right half.
    tv.ffmpeg("-f", "lavfi", "-i", "color=c=red:size=320x180:rate=30:duration=5", "-c:v", "libx264", "-pix_fmt", "yuv420p",
              "-y", str(clip))
    tv.tone(p.dir / "narration.wav", 440, float(p.data["audio_seconds"]))
    comp = p.compile()
    assert comp["host_on"] and p.page_host(comp) == {"focus": xv.HOST_FOCUS, "missing": [], "waits": []}
    g = next(x for x in comp["clock"]["gaps"] if x["id"] == rec["id"])
    out = p.dir / "sub_host.mp4"
    xv.render_video(p, xv.write_page(p, comp, "render", "render.html"), start=g["wall0"], end=g["wall1"], scale=0.25,
                    crf=30, out=out, status=lambda *a, **k: None, cancel=threading.Event(), label="test",
                    host=p.host_plan(comp, 0.25))
    raw = __import__("subprocess").run(["ffmpeg", "-loglevel", "error", "-ss", f"{(g['wall1'] - g['wall0']) / 2:.2f}", "-i", str(out),
                                        "-frames:v", "1", "-vf", "crop=140:140:310:60", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                       capture_output=True).stdout
    n = len(raw) // 3
    r, gg, b = (sum(raw[i::3]) / n for i in range(3))
    assert r > 150 and gg < 80 and b < 80, (r, gg, b)
    assert p.page_host({}) is None, "no presenter anywhere: no presenter layer"
    # Removing it turns it off for this video (it does not come back on its own).
    xv.insert_remove(p, rec["id"])
    assert xv.subscribe_is_off(p.data) and xv.subscribe_ensure(p) is None and xv.subscribe_record(p.data) is None
    print("ok    move it a slide earlier / later (then it stays), back near 25%, off / on, Claude's design; her clip on "
          "the right (the slide on the left, nothing in her half), left, corner and full frame; "
          "removing it turns it off for the video")


def check_routes() -> None:
    import web_gui
    root = Path(tempfile.mkdtemp(prefix="sub-r-"))
    p = make_project(root / "run" / "explainer" / xv.new_project_id())
    title = "Subscribe test"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    c = web_gui.app.test_client()
    calls = {"tts": 0}
    keep = (web_gui._eleven_key, web_gui._eleven_tts_part, web_gui._eleven_voice_settings, web_gui._eleven_revoice_bytes)
    s = web_gui._load_scriptcraft_settings()
    s.update(elevenlabs_voice_id="voiceABC123", elevenlabs_voice_name="Roz", elevenlabs_model_id="eleven_v4",
             elevenlabs_revoice=False, some_other_setting="kept")
    web_gui._save_scriptcraft_settings(s)
    tone = tv.tone(Path(tempfile.mkdtemp(prefix="sub-t-")) / "t.wav", 550, 2.5).read_bytes()

    def fake_tts(key, voice_id, model, text, *a, **k):
        calls["tts"] += 1
        calls["text"] = text
        if calls.get("fail"):
            raise RuntimeError("ElevenLabs is busy")
        return tone, "r1"

    def wait():
        for _ in range(300):
            if not xv.job_running(p.id):
                return
            time.sleep(0.1)
        raise AssertionError("job did not finish")

    def post(**body):
        return c.post(f"/api/explainer/{p.id}/insert", json={"title": title, **body})
    try:
        web_gui._eleven_key = lambda: "sk_test_sub"
        web_gui._eleven_tts_part = fake_tts
        web_gui._eleven_voice_settings = lambda key, vid, sim, cs=None: {"stability": 0.5, "similarity_boost": sim}
        web_gui._eleven_revoice_bytes = lambda audio, *a, **k: audio
        st = c.get(f"/api/explainer/{p.id}", query_string={"title": title}).get_json()
        assert st["subscribe"]["on"] and not st["subscribe"]["id"] and xv.subscribe_record(p.data) is None, "a GET changes nothing"
        # The dialog opens the video: the slide is added and its voice made (one request).
        d = post(action="subscribe").get_json()
        assert d["success"], d
        wait()
        assert calls["tts"] == 1 and calls["text"] == xv.SUBSCRIBE_DEFAULT_TEXT, calls
        st = c.get(f"/api/explainer/{p.id}", query_string={"title": title}).get_json()
        sb = st["subscribe"]
        assert sb["voiced"] and sb["after"] == "s04" and sb["auto"] and sb["target_pct"] == 25 and 20 <= sb["pct"] <= 40, sb
        ins = next(v for v in st["inserts"] if v["role"] == "subscribe")
        assert ins["ready"] and ins["after"] == "s04" and ins["kind"] == "slide", ins
        assert any(m.get("role") == "subscribe" for m in st["slides"])
        # Opening it again does not make the voice again.
        post(action="subscribe")
        wait()
        assert calls["tts"] == 1
        # Edit this video's words and make the voice again (the usual new-slide button).
        r = post(action="voice", id=ins["id"], text="Subscribe if this helped. It keeps the channel going.")
        assert r.status_code == 200
        wait()
        assert calls["tts"] == 2 and "It keeps the channel going." in json.dumps(xv.subscribe_record(p.data))
        # The words new videos start with: saved, every other setting kept.
        d = post(action="subscribe_set", default_text="  Hit subscribe,   it helps a lot. ").get_json()
        assert d["subscribe"]["default_text"] == "Hit subscribe, it helps a lot.", d["subscribe"]
        saved = web_gui._load_scriptcraft_settings()
        assert saved["explainer_subscribe_text"] == "Hit subscribe, it helps a lot." and saved["some_other_setting"] == "kept"
        assert saved["elevenlabs_voice_id"] == "voiceABC123"
        # Move, off, on.
        d = post(action="subscribe_set", move="later").get_json()
        assert d["subscribe"]["after"] == "s05" and not d["subscribe"]["auto"], d["subscribe"]
        d = post(action="subscribe_set", on=False).get_json()
        assert not d["subscribe"]["on"] and not any(v["role"] == "subscribe" for v in d["inserts"])
        assert not any(m.get("role") == "subscribe" for m in d["slides"])
        post(action="subscribe")
        assert xv.subscribe_is_off(p.data), "opening the video does not turn it back on"
        d = post(action="subscribe_set", on=True).get_json()
        assert d["subscribe"]["on"] and d["subscribe"]["voiced"]
        # A new build only adds it, with the saved default words: no server job spends ElevenLabs
        # credits on its own (a test that runs a build must not call ElevenLabs).
        p2 = make_project(root / "run" / "explainer" / xv.new_project_id(), title="Subscribe test 2")
        status = lambda *a, **k: None   # noqa: E731
        web_gui._xv_subscribe_after_job(p2, status)
        r2 = xv.subscribe_record(p2.data)
        assert r2["talk"]["text"] == "Hit subscribe, it helps a lot." and not xv._talk_ready(p2, r2) and calls["tts"] == 2
        # The dialog's request voices it; a failed voice is not retried on its own.
        st2 = web_gui._xv_subscribe_offer(p2)
        wait_for = lambda pp: [time.sleep(0.1) for _ in range(300) if xv.job_running(pp.id)]   # noqa: E731
        wait_for(p2)
        assert xv._talk_ready(p2, xv.subscribe_record(p2.data)) and calls["tts"] == 3 and st2["subscribe"]["id"]
        p3 = make_project(root / "run" / "explainer" / xv.new_project_id(), title="Subscribe test 3")
        calls["fail"] = True
        web_gui._xv_subscribe_offer(p3)
        wait_for(p3)
        web_gui._xv_subscribe_offer(p3)
        wait_for(p3)
        assert calls["tts"] == 4 and not xv._talk_ready(p3, xv.subscribe_record(p3.data)), "tried once"
        # No voice picked: added, not voiced, no request.
        s = web_gui._load_scriptcraft_settings()
        s.pop("elevenlabs_voice_id")
        web_gui._save_scriptcraft_settings(s)
        p4 = make_project(root / "run" / "explainer" / xv.new_project_id(), title="Subscribe test 4")
        web_gui._xv_subscribe_offer(p4)
        wait_for(p4)
        assert xv.subscribe_record(p4.data) and calls["tts"] == 4
    finally:
        (web_gui._eleven_key, web_gui._eleven_tts_part, web_gui._eleven_voice_settings, web_gui._eleven_revoice_bytes) = keep
    print("ok    routes: opening a video adds and voices it once (a GET changes nothing); its words edited and voiced "
          "again; the default words saved with the other settings kept; move / off / on; a new build only adds it "
          "(no ElevenLabs from a server job); the dialog's request voices it; a failed voice is not retried on its own")


def check_page() -> None:
    if not xv.find_chrome():
        print("skip  dialog: no Chrome")
        return
    import web_gui
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    state = {"id": "p1", "bookends": {}, "current": 1,
             "subscribe": {"on": True, "id": "vi_aaaa1111", "after": "s04", "auto": True, "at": 4.8, "pct": 27,
                           "voiced": False, "default_text": "Thank you for watching this far. If this is useful, please subscribe. It really helps the channel.",
                           "target_pct": 25, "host_layout": "right", "host_ready": False, "host_stale": False},
             "inserts": [{"id": "vi_aaaa1111", "role": "subscribe", "kind": "slide", "after": "s04", "ready": False,
                          "text": "Thank you for watching this far. If this is useful, please subscribe. It really helps the channel.", "talk_seconds": 0}]}

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            for _ in range(200):
                if await ch.evaluate("document.readyState === 'complete' && typeof xvSubscribeSet === 'function'"):
                    break
                await asyncio.sleep(0.1)
            return json.loads(await ch.evaluate(f"""(() => {{ _xv.state = {json.dumps(state)}; _xv.bookKey = '';
                _xvRenderBookends();
                const book = document.getElementById('xvBookends').textContent;
                const hostSel = (document.querySelector('#xvBookends select[data-id="vi_aaaa1111"]') || {{}}).value;
                _xv.state.subscribe.voiced = true; _xv.bookKey = ''; _xvRenderBookends();
                const book2 = document.getElementById('xvBookends').textContent;
                _xv.state.subscribe.host_ready = true; _xv.bookKey = ''; _xvRenderBookends();
                const book3 = document.getElementById('xvBookends').textContent;
                _xv.state.subscribe.voiced = false; _xv.state.subscribe.host_ready = false;
                const cell = _xvNewSlideCell({{id: 's04'}}, false);
                const v = _xv.state.inserts[0];
                const box = _xvTalkBox(v, false, true);
                _xv.state.subscribe.on = false; _xv.bookKey = ''; _xvRenderBookends();
                const off = document.getElementById('xvBookends').textContent;
                return JSON.stringify({{book, book2, book3, hostSel, cell, box, off,
                    def: (document.getElementById('xvSubDefault') || {{}}).value || ''}});
            }})()"""))
    try:
        out = asyncio.run(go())
    finally:
        srv.shutdown()
    assert "🔔 Subscribe ask · about 25% in" in out["book"] and "After s04 at" in out["book"] and "(27% in)" in out["book"], out["book"][-300:]
    assert "no voice yet" in out["book"] and "The words new videos start with" in out["book"]
    assert out["hostSel"] == "right" and "🧑‍💼 Presenter" in out["book"] and "Make the voice first, then her clip." in out["book"]
    assert "🎬 Make her clip" in out["book2"] and "the slide is centred until it is" in out["book2"]
    assert "✓ Her clip is made: she says the words on the right." in out["book3"] and "Make her clip again" in out["book3"]
    assert "🔔 Subscribe slide after s04 (about 25% in; not in the video until its voice is made)" in out["cell"]
    assert "Thank you for watching this far. If this is useful, please subscribe. It really helps the channel." in out["box"] and "✕ Turn off" in out["box"]
    assert "ask viewers to subscribe" in out["box"] and "🎙️ Make the voice" in out["box"]
    assert "Off for this video" in out["off"] and out["def"] == "Thank you for watching this far. If this is useful, please subscribe. It really helps the channel."
    print("ok    dialog: 🔔 Subscribe ask row (where it sits, its voice, the default words, off); its words box "
          "under its slide with 🎙️ Make the voice and ✕ Turn off")


def check_photo_and_clicks() -> None:
    """The channel's photo on the card, and the pointer pressing Like then Subscribe with a click each
    (user, 2026-12-04: "use this photo where the logo shows AR ... show animation of the subscribe
    button and like button being clicked with click sound")."""
    import asyncio
    import io
    from PIL import Image
    work = Path(tempfile.mkdtemp(prefix="sub-photo-"))
    xv.remove_channel_photo()
    assert xv.channel_photo_uri() == "", "no photo yet"
    src = work / "wide.png"
    Image.new("RGB", (300, 200), (20, 160, 90)).save(src)
    saved = xv.save_channel_photo(src)
    with Image.open(saved["file"]) as im:
        assert im.size == (xv.CHANNEL_PHOTO_PX, xv.CHANNEL_PHOTO_PX), ("its middle square, one size", im.size)
    uri = xv.channel_photo_uri()
    assert uri.startswith("data:image/jpeg;base64,") and len(uri) > 400
    try:
        xv.save_channel_photo(work / "missing.png")
        raise AssertionError("a file that is not a picture was taken")
    except ValueError:
        pass
    secs = 5.0
    html = xv.subscribe_section("sub1", xv.SUBSCRIBE_DEFAULT_TEXT, secs, channel="AI with Roz")
    comp = xv.compile_composition(html, xv.talk_timeline(xv.SUBSCRIBE_DEFAULT_TEXT, secs), duration=secs + 0.6,
                                  plan={"slides": [], "sections": []}, logos={}, values={}, logo_choices={}, host_on=False)
    page_src = xv.page_html(comp, mode="render")
    cfg = json.loads(page_src.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert cfg.get("channel_photo") == uri, "the page gets the photo for the channel card"
    plain = {**comp, "html": comp["html"].replace('class="sub-av"', 'class="sub-x"')}
    assert "channel_photo" not in xv.page_html(plain, mode="render").split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0], \
        "a video with no channel card does not carry it"
    if not xv.find_chrome():
        print("skip  the page's part of the photo and the clicks: no Chrome")
        xv.remove_channel_photo()
        return
    page = work / "sub.html"
    page.write_text(page_src, encoding="utf-8")
    sec = re.search(r'<section\b[^>]*id="sub1"[^>]*>[\s\S]*?</section>', comp["html"]).group(0)
    t_like = float(re.search(r'class="sub-chip sub-liked"[^>]*data-t="([0-9.]+)"', sec).group(1))
    t_sub = float(re.search(r'class="sub-btn sub-done"[^>]*data-t="([0-9.]+)"', sec).group(1))
    probe = """JSON.stringify((function () {
        function box(q) { var e = document.querySelector(q); if (!e) return null; var r = e.getBoundingClientRect();
            return { x: r.left + r.width / 2, y: r.top + r.height / 2, l: r.left, t: r.top, w: r.width, h: r.height, o: +getComputedStyle(e).opacity }; }
        var av = document.querySelector('.sub-av');
        return { av: av.classList.contains('has-photo') && /^url\\("data:image\\/jpeg/.test(av.style.backgroundImage),
                 cur: box('.sub-cur svg'), liked: box('.sub-liked'), like: box('.sub-chipbox'), done: box('.sub-done'), on: box('.sub-on'),
                 btn: box('.sub-btnbox'), press: (document.querySelector('.sub-btnbox').style.transform || ''),
                 sfx: window.__xvSfx(), err: window.__err || '' };
    })())"""

    async def shoot():
        out = []
        async with xv._Chrome(*xv.find_chrome()) as ch:
            await ch.open(page, 1.0, transparent=False)
            for t in (t_like - 0.6, t_like + 0.25, t_sub - 0.04, t_sub + 0.5):
                await ch.frame(t)
                out.append(json.loads(await ch.evaluate(probe)))
        return out
    before, liked, pressing, done = asyncio.run(shoot())
    for info in (before, liked, pressing, done):
        assert not info["err"] and info["av"], info
    # Two clicks, at the two presses.
    # (a press is the recorded mouse click, kind "click", since 2026-12-05; a checkmark keeps the made "check")
    clicks = [x["t"] for x in done["sfx"] if x["kind"] == "click"]
    assert len(clicks) == 2 and abs(clicks[0] - t_like) < 0.01 and abs(clicks[1] - t_sub) < 0.01, (clicks, t_like, t_sub)
    # Like: not yet, then on, with the pointer's tip on the chip.
    assert before["liked"]["o"] < 0.05 and liked["liked"]["o"] > 0.9, (before["liked"], liked["liked"])
    c, k = liked["cur"], liked["like"]
    assert k["l"] < c["l"] + 9 < k["l"] + k["w"] and k["t"] < c["t"] + 6 < k["t"] + k["h"], ("the pointer is on Like", c, k)
    # Subscribe: red and being pressed (it dips), then the tick; the pointer has gone on to it.
    assert pressing["on"]["o"] > 0.9 and "scale(0.9" in pressing["press"], pressing
    c, k = done["cur"], done["btn"]
    assert done["done"]["o"] > 0.9 and done["on"]["o"] < 0.05, done
    assert k["l"] < c["l"] + 9 < k["l"] + k["w"] and k["t"] < c["t"] + 6 < k["t"] + k["h"], ("the pointer is on Subscribe", c, k)
    xv.remove_channel_photo()
    assert xv.channel_photo_uri() == "" and "channel_photo" not in xv.page_html(comp, mode="render").split("window.__EXPLAINER = ", 1)[1][:400000].split(";</script>", 1)[0]
    for app in tv.APPS if hasattr(tv, "APPS") else ("scriptcraft-app-v3", "scriptcraft-app-v3-container"):
        root = Path(__file__).resolve().parents[2] / app
        gui = (root / "web_gui.py").read_text(encoding="utf-8")
        ui = (root / "templates" / "index.html").read_text(encoding="utf-8")
        assert '@app.route("/api/explainer/channel-photo", methods=["GET", "POST", "DELETE"])' in gui and '"photo": _xv_channel_photo_stamp()' in gui, app
        for needle in ("async function xvChannelPhoto(input)", "async function xvChannelPhotoRemove()", "(s.subscribe || {}).photo, s.slide_grain, s.hidden, s.free_scenes]"):
            assert needle in ui, (app, needle)
    print("ok    the channel's photo: its middle square kept for every video, on the card in place of the initials; "
          "the pointer presses Like, then Subscribe (it dips, shows the tick, stays red), a click at each")


def check_sync() -> None:
    for rel in ("explainer_video.py", "web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    print("ok    the container has the same code")


if __name__ == "__main__":
    check_anchor()
    p, rec = check_compile()
    check_move_off(p, rec)
    check_routes()
    check_page()
    check_photo_and_clicks()
    check_sync()
    print("PASS  the explainer asks viewers to subscribe about 25% in")
