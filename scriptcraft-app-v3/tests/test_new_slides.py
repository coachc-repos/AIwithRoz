"""New slides (user, 2026-11-28): add a slide after any slide, type its words,
your ElevenLabs voice reads them while the narration waits, and Claude makes
the slide from them (or it shows its first line until then).

Checks: the words' own clock; added without a clip, not in the video until
its voice is made; then placed in the pause after its slide with its parts
timed to its own words (moved to the video's clock) and no presenter; its
talk track in the mix, no clip; two inserts after one slide stay in order;
Claude's slide saved through the route's job (Claude and ElevenLabs faked);
the talk track cleaned up like the voiceover; a real render plays its voice in
the pause; the slide list's controls. No network.

    python scriptcraft-app-v3/tests/test_new_slides.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="ns-settings-")) / "settings.json")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

WORDS = "Here is the part nobody shows you. The bot books the meeting for you."


def with_voice(p, iid: str, seconds: float = 3.0, hz: int = 660) -> dict:
    src = tv.tone(Path(tempfile.mkdtemp(prefix="ns-talk-")) / "talk.wav", hz, seconds)
    return xv.insert_set_talk(p, iid, src, WORDS, voice="Roz")


def check_clock() -> None:
    tl = xv.talk_timeline(WORDS, 4.0)
    ws = tl.words
    assert len(ws) == len(WORDS.split()) and ws[0]["start"] < 0.2 and ws[-1]["end"] <= 4.0, ws[-1]
    assert all(a["end"] <= b["start"] + 1e-6 for a, b in zip(ws, ws[1:])), "in order, no overlap"
    gap = ws[7]["start"] - ws[6]["end"]          # after "you." a breath
    assert gap > ws[2]["start"] - ws[1]["end"], "a breath after a sentence"
    hit = tl.find("books the meeting")
    assert hit and 2.0 < hit[0] < 3.5, hit
    print("ok    a new slide's words get their own clock (spread by size, a breath after a sentence)")


def check_compile() -> None:
    root = Path(tempfile.mkdtemp(prefix="ns-"))
    p = tv.make_project(root / "run" / "explainer" / xv.new_project_id())
    rec = xv.insert_add(p, "s01", kind="slide", text=WORDS, known={"s01", "s02"})
    assert rec["kind"] == "slide" and rec["clip"] == "" and rec["sound"] == "talk" and rec["html"] == "", rec
    try:
        xv.insert_update(p, rec["id"], clip="yc_x")
        raise AssertionError("a new slide took a clip")
    except xv.InsertError:
        pass
    # No voice yet: not in the video.
    assert [s["id"] for s in p.compile()["slides"]] == ["s01", "s02"]
    with_voice(p, rec["id"], 3.0)
    comp = p.compile()
    ids = [s["id"] for s in comp["slides"]]
    assert ids == ["s01", rec["id"], "s02"], ids
    ns = comp["slides"][1]
    g = comp["clock"]["gaps"][0]
    assert ns["new_slide"] and ns["kind"] == "slide" and not ns["media"] and not ns["made"], ns
    # Voice to voice: a sentence break before and after its words, no video hold (2026-11-28).
    assert ns["t0"] == g["wall0"] and ns["t1"] == g["wall1"], g
    assert abs(g["dur"] - (3.0 + xv.INSERT_SLIDE_TAIL + xv.INSERT_SLIDE_BEAT_IN + xv.INSERT_SLIDE_BEAT_OUT)) < 0.02, g
    assert ns["lead"] == xv.INSERT_SLIDE_BEAT_IN and ns["trail"] == xv.INSERT_SLIDE_BEAT_OUT, ns
    html = comp["html"]
    assert html.index('id="s01"') < html.index(f'id="{rec["id"]}"') < html.index('id="s02"')
    sec = re.search(r'<section\b[^>]*id="' + rec["id"] + r'"[^>]*>[\s\S]*?</section>', html).group(0)
    assert f'data-t0="{g["wall0"]:.3f}"' in sec and f'data-t1="{g["wall1"]:.3f}"' in sec, sec[:300]
    assert "Here is the part nobody shows you." in sec, "its first line until Claude makes it"
    # Its talk track plays inside its beats; no clip for it.
    talks = xv.insert_audio_plan(p, comp, 0.0, comp["end"])
    assert len(talks) == 1 and abs(talks[0]["offset"] - (g["wall0"] + xv.INSERT_SLIDE_BEAT_IN)) < 1e-3, talks
    assert not [c for c in xv.clip_render_plan(p, 0.0, comp["end"]) if c["t0"] == ns["t0"]]
    # Claude's slide: its parts come in on its own words, moved to the video's clock; no presenter.
    made = (f'<section id="whatever" data-at="Here is the part nobody" data-kind="scene" data-host="right">'
            f'<h2 class="h1">The part nobody shows</h2>'
            f'<div class="card" data-anim="pop" data-at="books the meeting">Books the meeting</div></section>')
    xv.insert_set_html(p, rec["id"], made)
    comp = p.compile()
    ns = next(s for s in comp["slides"] if s["id"] == rec["id"])
    assert ns["made"] and ns["kind"] == "scene" and not ns.get("host"), ns
    sec = re.search(r'<section\b[^>]*id="' + rec["id"] + r'"[^>]*>[\s\S]*?</section>', comp["html"]).group(0)
    assert "data-host" not in sec and 'id="whatever"' not in comp["html"], sec[:200]
    tag = re.search(r'<div\b[^>]*\bcard\b[^>]*>', sec).group(0)
    t_card = float(re.search(r'data-t="([0-9.]+)"', tag).group(1))
    p0 = ns["t0"] + xv.INSERT_SLIDE_BEAT_IN
    word = xv.talk_timeline(WORDS, 3.0).find("books the meeting")[0]
    assert abs(t_card - (p0 + word)) < 0.05, (t_card, p0, word)
    # A video slide and a new slide after one slide: in the order they were added.
    clip = tv.add_clip(p, seconds=2.0)
    v2 = xv.insert_add(p, "s01", clip["id"], known={"s01", "s02"})
    comp = p.compile()
    assert [s["id"] for s in comp["slides"]] == ["s01", rec["id"], v2["id"], "s02"], [s["id"] for s in comp["slides"]]
    h = comp["html"]
    assert h.index(f'id="{rec["id"]}"') < h.index(f'id="{v2["id"]}"') < h.index('id="s02"')
    xv.insert_remove(p, v2["id"])
    print("ok    a new slide plays in the pause after its slide once its voice is made; its parts come in on its "
          "own words; no presenter, no clip; in order with other inserts")
    return p, rec


def check_drawn() -> None:
    """A new slide Claude wrote as a drawn cartoon scene has its shots drawn like any other scene's (the user,
    2026-12-18: "I added a slide with text and it rendered the voice but it didn't generate the slide as a
    cartoon scene")."""
    import explainer_toondraw as td
    root = Path(tempfile.mkdtemp(prefix="ns-drawn-"))
    p = tv.make_project(root / "run" / "explainer" / xv.new_project_id())
    rec = xv.insert_add(p, "s01", kind="slide", text=WORDS, known={"s01", "s02"})
    with_voice(p, rec["id"])
    xv.insert_set_html(p, rec["id"], (
        '<section id="x" data-at="Here is the part nobody" data-kind="scene" data-style="cartoon">'
        '<div class="toon-shot" data-shot="wide" data-at="start" data-who="Mom" data-place="kitchen" '
        'data-draw="Mom at the kitchen table with her phone."></div>'
        '<div class="toon-shot" data-shot="close" data-at="books the meeting" data-who="Mom" '
        'data-draw="Mom smiles at the phone."></div></section>'))
    comp = p.compile()
    shots = [s for s in comp["toon_shots"] if s["slide"] == rec["id"]]
    assert len(shots) == 2 and all(s.get("key") for s in shots), shots
    assert {s["key"] for s in shots} <= {s["key"] for s in td.shots_of(comp)}
    wins = [w for w in td.shot_windows(comp) if w["slide"] == rec["id"]]
    ns = next(s for s in comp["slides"] if s["id"] == rec["id"])
    assert len(wins) == 2 and abs(wins[0]["t0"] - ns["t0"]) < 0.01 and abs(wins[-1]["t1"] - ns["t1"]) < 0.01, (wins, ns["t0"], ns["t1"])
    assert td.state(p, comp)["missing"] >= 2
    print("ok    a new slide written as a drawn cartoon scene: its shots are in the drawing list, on the video's clock")


def check_route(p, rec) -> None:
    import web_gui
    title = "Video slide test"
    run = p.dir.parent.parent
    web_gui._get_run_output_dir = lambda script_title, create=True: run
    pid = p.id
    c = web_gui.app.test_client()
    calls = {"tts": 0, "sts": 0, "claude": 0}
    keep = (web_gui._eleven_key, web_gui._eleven_tts_part, web_gui._eleven_voice_settings, web_gui._eleven_revoice_bytes,
            web_gui._get_anthropic_client, xv.claude_call)
    s = web_gui._load_scriptcraft_settings()
    s.update(elevenlabs_voice_id="voiceABC123", elevenlabs_voice_name="Roz", elevenlabs_model_id="eleven_v4",
             elevenlabs_revoice=True)
    web_gui._save_scriptcraft_settings(s)
    tone = tv.tone(Path(tempfile.mkdtemp(prefix="ns-r-")) / "t.wav", 550, 2.5).read_bytes()

    def fake_tts(*a, **k):
        calls["tts"] += 1
        return tone, "r1"

    def fake_sts(audio, *a, **k):
        calls["sts"] += 1
        return audio

    def fake_claude(client, blocks, **k):
        calls["claude"] += 1
        text = blocks[-1]["text"]
        assert "TASK: WRITE ONE NEW SLIDE" in text and WORDS in text and "The slide before it (s02)" in text, text[:400]
        return {"text": 'CHANGES: a scene of the bot booking.\n<section id="' + rec["id"] + '" data-at="Here is the part '
                        'nobody" data-kind="slide"><h1 class="h1">Made by Claude</h1></section>',
                "usage": {"input_tokens": 10, "output_tokens": 10}, "stop_reason": "end_turn"}

    def wait():
        for _ in range(300):
            if not xv.job_running(pid):
                return
            time.sleep(0.1)
        raise AssertionError("job did not finish")

    try:
        web_gui._eleven_key = lambda: "sk_test_ns"
        web_gui._eleven_tts_part = fake_tts
        web_gui._eleven_voice_settings = lambda key, vid, sim, cs=None: {"stability": 0.5, "similarity_boost": sim}
        web_gui._eleven_revoice_bytes = fake_sts
        web_gui._get_anthropic_client = lambda timeout=None: object()
        xv.claude_call = fake_claude
        r = c.post(f"/api/explainer/{pid}/insert", json={"title": title, "action": "add", "kind": "slide", "after": "s02"})
        d = r.get_json()
        assert r.status_code == 200 and d["success"] and d["insert_id"].startswith("vi_"), str(d)[:300]
        d["id"] = d["insert_id"]
        new = next(v for v in d["inserts"] if v["id"] == d["id"])
        assert new["kind"] == "slide" and not new["ready"] and not new["made"], new
        r = c.post(f"/api/explainer/{pid}/insert", json={"title": title, "action": "make", "id": d["id"]})
        assert r.status_code == 400 and "words" in r.get_json()["error"]
        r = c.post(f"/api/explainer/{pid}/insert", json={"title": title, "action": "voice", "id": d["id"], "text": WORDS})
        assert r.status_code == 200, r.get_json()
        wait()
        assert calls == {"tts": 1, "sts": 1, "claude": 0}, calls          # read, then cleaned up like the voiceover
        r = c.post(f"/api/explainer/{pid}/insert", json={"title": title, "action": "make", "id": d["id"]})
        assert r.status_code == 200, r.get_json()
        wait()
        assert calls["claude"] == 1 and xv.job_status(pid).get("status") == "done", (calls, xv.job_status(pid))
        st = c.get(f"/api/explainer/{pid}", query_string={"title": title}).get_json()
        new = next(v for v in st["inserts"] if v["id"] == d["id"])
        assert new["ready"] and new["made"] and abs(new["talk_seconds"] - 2.5) < 0.1, new
        meta = next(m for m in st["slides"] if m["id"] == d["id"])
        assert meta["new_slide"] and meta["made"], meta
        r = c.post(f"/api/explainer/{pid}/insert", json={"title": title, "action": "remove", "id": d["id"]})
        assert r.status_code == 200 and not any(v["id"] == d["id"] for v in r.get_json()["inserts"])
    finally:
        (web_gui._eleven_key, web_gui._eleven_tts_part, web_gui._eleven_voice_settings, web_gui._eleven_revoice_bytes,
         web_gui._get_anthropic_client, xv.claude_call) = keep
    print("ok    route: add a new slide, its voice (read, then cleaned up), Claude makes it, remove")


def check_render(p, rec) -> None:
    tv.tone(p.dir / "narration.wav", 440, float(p.data["audio_seconds"]))
    comp = p.compile()
    g = next(x for x in comp["clock"]["gaps"] if x["id"] == rec["id"])
    page = xv.write_page(p, comp, "render", "render.html")
    out = p.dir / "out.mp4"
    xv.render_video(p, page, start=0.0, end=comp["end"], scale=0.25, crf=30, out=out,
                    status=lambda *a, **k: None, cancel=threading.Event(), label="test")
    p0 = g["wall0"] + xv.INSERT_SLIDE_BEAT_IN
    f = tv.freq(out, p0 + 0.3, p0 + 2.5)
    assert 630 < f < 690, f                                              # its voice (660 Hz)
    assert tv.level(out, g["wall0"] + 0.05, p0 - 0.1) < 30, "a quiet beat before it"
    print(f"ok    render: its voice plays in the pause ({out})")


def check_ui() -> None:
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for s in ("function _xvNewSlideCell(m, running)", "async function xvNewSlideAdd(after)", "async function xvNewSlideMake(id)",
                  "action: 'make', id: id", "action: 'add', kind: 'slide', after: after", "📝 New slide ' + (first ?",
                  "if (m.kind === 'video' || m.new_slide)", "function _xvTalkBox(v, running, isNew)",
                  "return h + _xvNewSlideCell(m, running);", "function _xvNewSlideHostCell(v, running)",
                  "action: 'host_make', id: id", "action: 'host', id: id, layout: layout",
                  "_xvClipSelect(m.id, running) + _xvClipPlaceSelect(m.id, running) + _xvNewSlideHostCell(v, running)"):
            assert s in html, s
    for name in ("explainer_video.py", "web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    slide list: 📝 New slide after any slide, its words box, 🎙️ voice, ✨ Make the slide, ✕ remove")


def _avg_rgb(path: Path, t: float, box: tuple) -> tuple:
    import subprocess
    x, y, w, h = box
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1", "-vf",
                          f"crop={w}:{h}:{x}:{y},scale=1:1:flags=area,format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    return tuple(raw[:3])


def check_clip_and_host() -> None:
    """A new slide takes a clip from the Clips tab, placed like on any slide,
    and a presenter: HeyGen speaks its voice (faked here), her clip lined up
    with its words on its own clock, shown in her area in the render; Claude is
    told to leave room for her."""
    root = Path(tempfile.mkdtemp(prefix="ns-host-"))
    p = tv.make_project(root / "run" / "explainer" / xv.new_project_id())
    tv.tone(p.dir / "narration.wav", 440, float(p.data["audio_seconds"]))
    # The video's own presenter (one short clip), so the page lays presenters out.
    narr_host = root / "host.mp4"
    tv.ffmpeg("-f", "lavfi", "-i", "color=c=blue:s=320x180:r=25:d=2", "-pix_fmt", "yuv420p", str(narr_host))
    p.data["host"] = {"parts": [{"file": str(narr_host), "orig": str(narr_host), "offset": 0.0, "seconds": 2.0,
                                 "w": 320, "h": 180}], "focus": 0.5}
    rec = xv.insert_add(p, "s01", kind="slide", text=WORDS, known={"s01", "s02"})
    with_voice(p, rec["id"], 3.0)
    # A clip from the Clips tab on the new slide, on the left half.
    clip = tv.add_clip(p, seconds=2.0)
    known = {m["id"] for m in p.compile()["slides"]}
    xv.yt_assign(p, clip["id"], rec["id"], known=known)
    xv.yt_set_place(p, clip["id"], "left")
    comp = p.compile()
    ns = next(m for m in comp["slides"] if m["id"] == rec["id"])
    plan = [c for c in xv.clip_render_plan(p, 0.0, comp["end"]) if c["t0"] == ns["t0"]]
    assert len(plan) == 1 and plan[0]["place"] == "left" and plan[0]["lead_left"] == ns["lead"], plan
    # (A clip on the left half shrinks the slide into the right half: off again for her test.)
    xv.yt_assign(p, clip["id"], "", known=known)
    # Her presenter: on the right; HeyGen gets its voice with silence around it.
    xv.insert_set_host(p, rec["id"], "right")
    audio = root / "voice.mp3"
    secs = xv.insert_host_audio(p, rec["id"], audio)
    assert abs(secs - (3.0 + xv.INSERT_HOST_PAD_IN + xv.INSERT_HOST_PAD_OUT)) < 0.1, secs
    assert not xv.insert_host_ready(p, xv.inserts_of(p.data)[0]), "no clip yet: no presenter on it"
    # Picked, her clip not made yet: her spot shows the stand-in panel and the slide leaves her room
    # (user, 2026-12-04: it "does not show the presenter placeholder when I select the presenter").
    assert xv.insert_host_waiting(p, xv.inserts_of(p.data)[0]) == {"layout": "right", "frame": ""}
    comp = p.compile()
    g = next(x for x in comp["clock"]["gaps"] if x["id"] == rec["id"])
    sec = re.search(r'<section\b[^>]*id="' + rec["id"] + r'"[^>]*>', comp["html"]).group(0)
    assert 'data-host="right"' in sec, sec
    span = [round(g["wall0"], 3), round(g["wall1"], 3)]
    assert comp["insert_host_waits"] == [{"id": rec["id"], "t0": span[0], "t1": span[1]}] and not comp["insert_hosts"], comp["insert_host_waits"]
    win = next(w for w in comp["host_windows"] if w.get("insert") == rec["id"])
    assert win["pending"] and win["layout"] == "right" and [win["t0"], win["t1"]] == span, win
    assert next(m for m in comp["slides"] if m["id"] == rec["id"])["insert_host"] == "right"
    ph = p.page_host(comp)
    assert ph["waits"] == [span] and tuple(span) in [tuple(m) for m in ph["missing"]], ph
    # (her spot is not footage the narration's presenter is missing, and no render part is planned for it)
    assert not [m for m in p.missing(comp, wall=True) if abs(m[0] - span[0]) < 0.01 and abs(m[1] - span[1]) < 0.01]
    assert not [w for w in (p.host_plan(comp, 0.25) or {}).get("windows") or [] if w.get("pending")]
    html = xv.page_html(comp, mode="preview", host=ph)
    cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert cfg["host"]["waits"] == [span], cfg["host"].get("waits")
    for app in APPS:
        rt = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "var waits = HOST.waits || [];" in rt, app
    made = root / "heygen_clip.mp4"
    tv.ffmpeg("-f", "lavfi", "-i", f"color=c=red:s=320x180:r=25:d={secs:.3f}", "-pix_fmt", "yuv420p", str(made))
    xv.insert_set_host_clip(p, rec["id"], made)
    comp = p.compile()
    ns = next(m for m in comp["slides"] if m["id"] == rec["id"])
    g = next(x for x in comp["clock"]["gaps"] if x["id"] == rec["id"])
    sec = __import__("re").search(r'<section\b[^>]*id="' + rec["id"] + r'"[^>]*>', comp["html"]).group(0)
    assert 'data-host="right"' in sec and 'data-newslide="1"' in sec, sec
    ih = comp["insert_hosts"]
    assert len(ih) == 1 and ih[0]["at"] == round(g["wall0"] + ns["lead"] - xv.INSERT_HOST_PAD_IN, 3), ih
    win = next(w for w in comp["host_windows"] if w.get("insert") == rec["id"])
    assert win["t0"] == g["wall0"] and win["t1"] == g["wall1"] and win["layout"] == "right", win
    hp = p.host_plan(comp, 0.25)
    assert any(sg["t0"] == xv.INSERT_HOST_BASE for sg in hp["segments"]), hp["segments"]
    # Her footage's own time 0 is INSERT_HOST_PAD_IN before her words.
    assert abs((g["wall0"] + ns["lead"]) - win["narr_lag"] - xv.INSERT_HOST_BASE - xv.INSERT_HOST_PAD_IN) < 1e-3
    assert not [m for m in p.missing(comp, wall=True) if m[0] >= g["wall0"] - 0.01 and m[1] <= g["wall1"] + 0.01]
    # The preview gets her clip; the narration's presenter is not faded over her slide.
    html = xv.page_html(comp, mode="preview", host={**p.page_host(comp), "insert_videos": {rec["id"]: "/x.mp4"}})
    cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0].replace("<\\/", "</"))
    assert cfg["host"]["inserts"] == [{"id": rec["id"], "t0": win["t0"], "t1": win["t1"], "at": ih[0]["at"], "src": "/x.mp4"}]
    # Rendered: red (her clip) in the right half while the slide plays; the clip's picture on the left.
    page = xv.write_page(p, comp, "render", "render.html")
    out = p.dir / "host.mp4"
    xv.render_video(p, page, start=0.0, end=comp["end"], scale=0.25, crf=30, out=out, status=lambda *a, **k: None,
                    cancel=threading.Event(), label="test", host=hp)
    mid = (g["wall0"] + g["wall1"]) / 2
    r, gg, b = _avg_rgb(out, mid, (300, 60, 140, 140))
    assert r > 120 and gg < 80 and b < 80, (r, gg, b)
    # Claude is told where she stands.
    calls = []
    keep = xv.claude_call
    try:
        xv.claude_call = lambda client, blocks, **k: calls.append(blocks[-1]["text"]) or {
            "text": f'<section id="{rec["id"]}" data-at="Here is the part nobody" data-kind="slide"><h1 class="h1">X</h1></section>',
            "usage": {"output_tokens": 1}, "stop_reason": "end_turn"}
        keep_ctx = xv._context_blocks
        xv._context_blocks = lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
        xv.write_insert_slide(p, None, None, lambda *a, **k: None, lambda *a, **k: None, iid=rec["id"])
    finally:
        xv.claude_call = keep
        xv._context_blocks = keep_ctx
    assert "The presenter stands on the right half of this slide" in calls[0], calls[0][:400]
    print(f"ok    a new slide takes a clip (left half) and a presenter (right): her HeyGen clip on its own clock, "
          f"in the render ({out})")


def check_3d() -> None:
    """A new slide is a 3D scene by default like every other section (user, 2026-12-04, of one added after
    the opening video: "creating the scene only creates the slide style and not 3D")."""
    import explainer_scenes3d as s3d
    root = Path(tempfile.mkdtemp(prefix="ns-3d-"))
    p = tv.make_project(root / "run" / "explainer" / xv.new_project_id())
    p.data["film_look"] = "model-world"
    p.save()
    rec = xv.insert_add(p, "s01", kind="slide", text=WORDS, known={"s01", "s02"})
    iid = rec["id"]
    assert s3d.insert_sections(p) == [], "no voice and no slide yet: nothing to build"
    with_voice(p, iid, 3.0)
    assert s3d.insert_sections(p) == [], "its slide is not made yet"
    xv.insert_set_html(p, iid, f'<section id="{iid}" data-at="Here is the part nobody" data-kind="slide">'
                               f'<h1 class="h1" data-at="The bot books">The bot books it</h1></section>')
    secs = s3d.insert_sections(p)
    assert [x["id"] for x in secs] == [iid] and secs[0]["insert"], secs
    rows = {r[0]["id"]: r for r in s3d._section_rows(p)}
    assert iid in rows and rows[iid][2], ("Claude builds it without being asked", rows.get(iid))
    assert iid in s3d.scene_sources(p)
    # Its things come in on its own words, in the pause where its voice plays (not on the narration's clock).
    spec = s3d.clean_spec({"title": "The bot books it", "objects": [
        {"key": "bot", "kind": "bot", "x": -1, "z": 0, "at": "the part nobody", "label": "Bot"},
        {"key": "cal", "kind": "calendar", "x": 1, "z": 0, "at": "books the meeting", "label": "Meeting"}]})
    p.data["scenes3d"] = {iid: {"src": s3d.scene_sources(p)[iid], "spec": spec}}
    p.data["scenes3d_pick"] = {iid: "scene"}
    comp = p.compile()
    ns = next(m for m in comp["slides"] if m["id"] == iid)
    sc = next(x for x in s3d.payload(p, comp) if x["id"] == iid)
    ts_ = [o["t"] for o in sc["objects"]]
    assert all(ns["t0"] <= t <= ns["t1"] for t in ts_) and ts_[0] < ts_[1], (ts_, ns["t0"], ns["t1"])
    # Its row offers the choice: Slide keeps the card Claude made.
    s3d.set_pick(p, iid, "slide")
    assert iid not in [x["id"] for x in s3d.payload(p, p.compile())], "set to Slide: its card plays, not a 3D scene"
    for app in APPS:
        ui = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("if (v.kind === 'slide') return _xv3dPickCell(m, running) + _xvClipSelect(m.id, running)",
                       "if (m.new_slide && !can3d) return surf + lookEnd;", "if (m.new_slide) return xv3dPick(id, 'slide');"):
            assert needle in ui, (app, needle)
    # Made by "Make the slide": the 3D scenes are built right after it, in the same job.
    for app in APPS:
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        at = gui.index("xv.write_insert_slide(")
        assert "_xv_3d_after_job(proj, client, status, cancel)" in gui[at:at + 900], app
    print("ok    a new slide with its voice and its slide is a 3D scene by default: in the 3D list, built after "
          "Make the slide, its things timed to its own words")


def main() -> None:
    check_clock()
    check_drawn()
    p, rec = check_compile()
    check_route(p, rec)
    check_render(p, rec)
    check_clip_and_host()
    check_3d()
    check_ui()
    print("PASS  new slides: your words, your voice, Claude's slide, in the pause after any slide")


if __name__ == "__main__":
    main()
