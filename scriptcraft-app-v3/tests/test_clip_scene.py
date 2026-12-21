"""🎙️ A scene from a clip's own words (user, 2026-11-30): a clip with its sound on
(framed on a slide, or a whole video slide) can make the slide's scene from what
is said in it: the clip is transcribed (ElevenLabs Speech-to-Text) and the
slide's parts come in as the speaker says them, beside the clip.

No network, no model: ElevenLabs and Claude are stand-ins; ffmpeg makes the clips.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_clip_scene.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="cs-settings-")) / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="cs-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import explainer_clipscene as xc  # noqa: E402
import test_video_slides as tv  # noqa: E402

SPOKEN = [("agents", 0.20, 0.55), ("book", 0.60, 0.80), ("the", 0.82, 0.90), ("flights", 0.92, 1.30),
          ("then", 1.50, 1.70), ("they", 1.72, 1.85), ("pay", 1.90, 2.10), ("the", 2.12, 2.20), ("bills", 2.22, 2.60)]


class FakeEleven:
    """The newest model is missing on this account; the next one answers."""

    def __init__(self):
        self.calls = []

    def __call__(self, url, headers=None, data=None, files=None, timeout=None):
        assert url == xc.STT_URL and headers["xi-api-key"] == "sk_test_cs" and files["file"][2] == "audio/mpeg"
        assert data["timestamps_granularity"] == "word"
        self.calls.append(data["model_id"])
        if data["model_id"] == xc.STT_MODELS[0]:
            return SimpleNamespace(status_code=422, text='{"detail": "invalid model_id"}', json=lambda: {})
        words = []
        for i, (w, a, b) in enumerate(SPOKEN):
            words.append({"text": w, "start": a, "end": b, "type": "word"})
            words.append({"text": " ", "start": b, "end": b, "type": "spacing"})
        words.append({"text": "(laughs)", "start": 2.7, "end": 2.9, "type": "audio_event"})
        reply = {"language_code": "en", "text": " ".join(w for w, _a, _b in SPOKEN), "words": words}
        return SimpleNamespace(status_code=200, text="", json=lambda: reply)


def fake_claude_for(sid: str, seen: list):
    def call(client, blocks, **k):
        text = blocks[-1]["text"]
        seen.append(text)
        assert "TASK: A SCENE FROM A CLIP'S WORDS" in text and "[0:00.2] agents book the flights" in text, text[:600]
        return {"text": f'CHANGES: the bot books and pays.\n<section id="{sid}" data-at="wrong start" data-kind="scene">'
                        '<h1 class="h1" data-at="book the flights">Books flights</h1>'
                        '<div class="card" data-at="pay the bills">Pays bills</div></section>',
                "usage": {"input_tokens": 100, "output_tokens": 50}, "stop_reason": "end_turn"}
    return call


def cue_times(html: str, sid: str) -> dict:
    sec = html[html.index(f'id="{sid}"'):]
    sec = sec[:sec.index("</section>")]
    out = {}
    for m in re.finditer(r"<(h1|div)\b[^>]*>", sec):
        tag = m.group(0)
        t = re.search(r'data-t="([\d.]+)"', tag)
        label = "h1" if tag.startswith("<h1") else "card" if "card" in tag else ""
        if label and t:
            out[label] = float(t.group(1))
    return out


def check_pieces() -> None:
    reply = FakeEleven()(xc.STT_URL, {"xi-api-key": "sk_test_cs"}, {"model_id": "x", "timestamps_granularity": "word"},
                         {"file": ("a", None, "audio/mpeg")}).json()
    words = xc.words_from_reply(reply)
    assert [w["text"] for w in words] == [w for w, _a, _b in SPOKEN], "spacing and sound tags are left out"
    assert xc.transcript_lines(words, per=4).splitlines()[0] == "[0:00.2] agents book the flights"
    tl = xv.voice_timeline(words, 10.0)
    hit = tl.find("pay the bills")
    assert hit and abs(hit[0] - 11.9) < 1e-6, hit
    raw = xc._set_voice_attr('<section id="x" data-at="a b" data-voice="old" data-kind="slide"><p>x</p></section>', "s04", "keep me")
    assert raw.startswith('<section id="s04" data-kind="slide" data-at="keep me" data-voice="clip">'), raw
    print("ok    transcript words (no spacing or sound tags), [m:ss.s] lines for Claude, the clip's clock moved "
          "to the slide")


def check_slide_and_video() -> None:
    work = Path(tempfile.mkdtemp(prefix="cs-"))
    p = tv.make_project(work / "proj", "Clip scene test")
    clip = tv.add_clip(p, seconds=3.0, cid="yc_voice1")
    xv.yt_assign(p, clip["id"], "s01", known={"s01", "s02"})
    # Sound off: nothing to make a scene from.
    assert xc.clip_of(p, "s01") is None and xc.audio_on_slides(p) == {}
    xv.yt_set_audio(p, clip["id"], "clip")
    assert xc.clip_of(p, "s01")["kind"] == "slide" and xc.audio_on_slides(p) == {"s01": "slide"}

    eleven, seen = FakeEleven(), []
    keep = xv.claude_call
    status = lambda *a, **k: None      # noqa: E731
    try:
        xv.claude_call = fake_claude_for("s01", seen)
        out = xc.make_scene(p, object(), None, status, print, slide_id="s01", style="flat",
                            eleven_key="sk_test_cs", post=eleven)
        assert eleven.calls == list(xc.STT_MODELS[:2]), eleven.calls      # the missing model, then the next
        q = xv.open_project(p.dir)
        sec = next(s for s in xv.split_sections(q.composition()) if s["id"] == "s01")
        assert sec["attrs"].get("data-voice") == "clip" and sec["attrs"]["data-at"] == "Elon Musk said one", sec["attrs"]
        assert "Version" in out["message"] and q.data["versions"][-1]["kind"] == "clipscene"
        assert xv.clip_place(next(c for c in xv.load_youtube(q.data)["clips"] if c["id"] == clip["id"])) == "left-half"
        comp = q.compile()
        m = next(s for s in comp["slides"] if s["id"] == "s01")
        assert m["voice"] == "clip" and m["spoken"].startswith("agents book the flights"), m
        cues = cue_times(comp["html"], "s01")
        assert abs(cues["h1"] - (m["t0"] + 0.60)) < 0.02 and abs(cues["card"] - (m["t0"] + 1.90)) < 0.02, (cues, m["t0"])
        assert isinstance(comp["spots"]["slides"]["s01"], list), "the scene shrinks beside the clip"
        # Again: the transcript is cached (no second ElevenLabs call).
        xc.make_scene(q, object(), None, status, print, slide_id="s01", style="flat", eleven_key="sk_test_cs", post=eleven)
        assert len(eleven.calls) == 2, eleven.calls

        # A video slide with the clip's sound: its own scene, the clip beside it.
        clip2 = tv.add_clip(q, seconds=3.0, cid="yc_voice2")
        rec = xv.insert_add(xv.open_project(p.dir), "s01", clip2["id"], known={"s01", "s02"})
        q = xv.open_project(p.dir)
        assert xc.clip_of(q, rec["id"])["kind"] == "video"
        xv.claude_call = fake_claude_for(rec["id"], seen)
        xc.make_scene(q, object(), None, status, print, slide_id=rec["id"], style="flat", eleven_key="sk_test_cs", post=eleven)
        q = xv.open_project(p.dir)
        ins = next(v for v in xv.inserts_of(q.data) if v["id"] == rec["id"])
        assert ins["voice"] == "clip" and ins["place"] == "left-half" and "data-voice=\"clip\"" in ins["scene_html"]
        comp = q.compile()
        vm = next(s for s in comp["slides"] if s["id"] == rec["id"])
        assert vm["kind"] == "video" and vm["voice"] == "clip", vm
        play0 = vm["t0"] + float(vm.get("lead") or 0)          # the clip starts after the video slide's first beat
        cues = cue_times(comp["html"], rec["id"])
        assert abs(cues["h1"] - (play0 + 0.60)) < 0.05 and abs(cues["card"] - (play0 + 1.90)) < 0.05, (cues, play0)
        recs = xv._insert_clip_records(q)
        assert recs[0]["place"] == "left-half" and xv.clip_pane("left-half") == xv.spot_box("left-half"), \
            "the clip fills its half"
        # (2026-12-21: the scene's contents take the whole other half, not a 16:9 window in it)
        assert comp["spots"]["slides"][rec["id"]] == xv.spot_box("right-half") and comp["spots"]["cover"][rec["id"]] == "fit", comp["spots"]["slides"]
        assert len(eleven.calls) == 4, "the second clip was transcribed (again a missing model first)"
        # Off again: the clip large in the middle.
        xc.remove_scene(q, rec["id"])
        q = xv.open_project(p.dir)
        assert xv._insert_clip_records(q)[0]["place"] == xv.INSERT_PLACE
        assert not next(s for s in q.compile()["slides"] if s["id"] == rec["id"]).get("voice")
        # A talk track instead of the clip's sound: no scene from the clip.
        xv.insert_update(q, rec["id"], sound="talk")
        assert xc.clip_of(xv.open_project(p.dir), rec["id"]) is None
    finally:
        xv.claude_call = keep
    assert all("data-voice=\"clip\"" in t for t in seen) and "Keep that section data-at exactly" in seen[0]
    print("ok    on a slide: a new version whose parts come in on the clip's words (from where the clip starts), the "
          "clip moved to the left half and the scene beside it; transcript cached; on a video slide: its own scene "
          "after the first beat, the clip in the left half, the scene in the right; off again")
    check_3d(p, clip)


def check_3d(p, clip) -> None:
    q = xv.open_project(p.dir)
    with q.lock:
        q.data["film_look"] = "tabletop"
        q.save()
    keep = xv.claude_call
    try:
        xv.claude_call = fake_claude_for("s01", [])
        out = xc.make_scene(xv.open_project(p.dir), object(), None, lambda *a, **k: None, print, slide_id="s01",
                            style="3d", eleven_key="sk_test_cs", post=FakeEleven())
    finally:
        xv.claude_call = keep
    q = xv.open_project(p.dir)
    import explainer_scenes3d as s3d
    assert "Update 3D" in out["message"]
    assert s3d.picks_of(q).get("s01") == "scene" and q.data["slide_spots"].get("s01") == "full"
    assert xv.clip_place(next(c for c in xv.load_youtube(q.data)["clips"] if c["id"] == clip["id"])) == "lower-right"
    # Built as a 3D scene, it stays 3D while its clip plays (not a flat stretch).
    comp = q.compile()
    m = next(s for s in comp["slides"] if s["id"] == "s01")
    clips = xv.preview_clip_payloads(q, comp, lambda rel: "")
    page = xv.page_html(comp, mode="render", film_look="tabletop", clips=clips,
                        scenes3d=[{"id": "s01", "t0": m["t0"], "t1": m["t1"], "objects": []}])
    flat = json.loads(re.search(r'"flat": (\[[^\]]*\](?:, \[[^\]]*\])*\]|\[\])', page).group(1))
    assert not any(a <= m["t0"] + 0.5 and b >= m["t1"] - 0.5 for a, b in flat), flat
    page2 = xv.page_html(comp, mode="render", film_look="tabletop", clips=clips, scenes3d=[])
    flat2 = json.loads(re.search(r'"flat": (\[[^\]]*\](?:, \[[^\]]*\])*\]|\[\])', page2).group(1))
    assert any(a <= m["t0"] + 0.5 and b >= m["t1"] - 0.5 for a, b in flat2), "not built yet: flat as before"
    print("ok    3D: the slide is picked as a 3D scene, the clip goes to a small window, and once built the scene "
          "stays 3D while the clip plays")


def check_any_spot() -> None:
    """User 2026-11-30: "Make sure the clips that have their audio transcribed and have animation can be
    placed in any of the spots": a clip on a slide and a video slide's clip, each in all 11 spots."""
    import asyncio
    work = Path(tempfile.mkdtemp(prefix="cs-spots-"))
    p = tv.make_project(work / "proj", "Clip scene spots")
    clip = tv.add_clip(p, seconds=3.0, cid="yc_spots1")
    xv.yt_assign(p, clip["id"], "s01", known={"s01", "s02"})
    xv.yt_set_audio(p, clip["id"], "clip")
    clip2 = tv.add_clip(xv.open_project(p.dir), seconds=3.0, cid="yc_spots2")
    rec = xv.insert_add(xv.open_project(p.dir), "s02", clip2["id"], known={"s01", "s02"})
    vid = rec["id"]
    keep = xv.claude_call
    status = lambda *a, **k: None      # noqa: E731
    try:
        # A video slide's clip can take a spot before its scene is made (user 2026-11-30), and "" puts it back.
        xc.set_video_place(xv.open_project(p.dir), vid, "upper-left")
        assert xv._insert_clip_records(xv.open_project(p.dir))[0]["place"] == "upper-left"
        xc.set_video_place(xv.open_project(p.dir), vid, "")
        assert xv._insert_clip_records(xv.open_project(p.dir))[0]["place"] == xv.INSERT_PLACE
        try:
            xc.set_video_place(xv.open_project(p.dir), vid, "nowhere")
            raise AssertionError("unknown spot")
        except xc.ClipSceneError:
            pass
        xv.claude_call = fake_claude_for("s01", [])
        xc.make_scene(xv.open_project(p.dir), object(), None, status, print, slide_id="s01", eleven_key="sk_test_cs",
                      post=FakeEleven())
        xv.claude_call = fake_claude_for(vid, [])
        xc.make_scene(xv.open_project(p.dir), object(), None, status, print, slide_id=vid, eleven_key="sk_test_cs",
                      post=FakeEleven())
    finally:
        xv.claude_call = keep
    q = xv.open_project(p.dir)
    base = {sid: cue_times(q.compile()["html"], sid) for sid in ("s01", vid)}
    starts = {m["id"]: m["t0"] + float(m.get("lead") or 0) for m in q.compile()["slides"] if m["id"] in ("s01", vid)}
    for spot in xv.SPOTS:
        xv.yt_set_place(xv.open_project(p.dir), clip["id"], spot)
        xc.set_video_place(xv.open_project(p.dir), vid, spot)
        q = xv.open_project(p.dir)
        comp = q.compile()
        pay = {c["slide"]: c for c in xv.preview_clip_payloads(q, comp, lambda rel: "")}
        for sid, c in (("s01", clip), (vid, clip2)):
            want = xv.clip_pane(spot, c["width"], c["height"])
            assert pay[sid]["place"] == spot and pay[sid]["pane"] == want, (sid, spot, pay[sid])
            room = comp["spots"]["slides"].get(sid)
            if spot == "full":
                assert room is None, (sid, room)          # a full-screen clip covers the scene (your choice)
            else:
                # A clip filling a half leaves the scene the other half's pane (as a presenter there does).
                took = xv.spot_inner(spot) if spot in xv.CLIP_FILL_SPOTS else want
                if spot in ("left-half", "right-half"):      # (2026-12-21: the scene has the WHOLE other half)
                    assert room == xv.spot_box("right-half" if spot == "left-half" else "left-half") and comp["spots"]["cover"][sid] == "fit", (sid, spot, room)
                else:
                    assert room == (xv.free_slide_pane([took]) or "full"), (sid, spot, room)
            assert cue_times(comp["html"], sid) == base[sid], (sid, spot)   # the parts still come in on the words
        # The render lays each clip into the same pane (render items are found by their slide's start).
        at = {m["id"]: m["t0"] for m in comp["slides"]}
        plan = {round(c["t0"], 3): c for c in xv.clip_render_plan(q, 0, 999)}
        for sid in ("s01", vid):
            assert plan[round(at[sid], 3)]["pane"] == xv.clip_pane(spot, 320, 180), (sid, spot, plan[round(at[sid], 3)]["pane"])
    # A spot you chose stays when the scene is made again, flat or 3D.
    xv.yt_set_place(xv.open_project(p.dir), clip["id"], "right-tall")
    xc.set_video_place(xv.open_project(p.dir), vid, "upper-right")
    keep = xv.claude_call
    try:
        xv.claude_call = fake_claude_for("s01", [])
        xc.make_scene(xv.open_project(p.dir), object(), None, status, print, slide_id="s01", eleven_key="sk_test_cs",
                      post=FakeEleven())
        q = xv.open_project(p.dir)
        assert xv.clip_place(next(c for c in xv.load_youtube(q.data)["clips"] if c["id"] == clip["id"])) == "right-tall"
        xv.claude_call = fake_claude_for(vid, [])
        xc.make_scene(q, object(), None, status, print, slide_id=vid, eleven_key="sk_test_cs", post=FakeEleven())
        q = xv.open_project(p.dir)
        assert next(v for v in xv.inserts_of(q.data) if v["id"] == vid)["place"] == "upper-right"
    finally:
        xv.claude_call = keep
    # In the page: the clip's frame where its spot is, the scene beside it, for a few spots.
    if not xv.find_chrome():
        print("skip  page: no Chrome")
        return
    shots = []
    for spot in ("upper-right", "right-tall", "lower-left", "middle-left"):
        xv.yt_set_place(xv.open_project(p.dir), clip["id"], spot)
        xc.set_video_place(xv.open_project(p.dir), vid, spot)
        q = xv.open_project(p.dir)
        comp = q.compile()
        page = xv.write_page(q, comp, "render", f"spots_{spot}.html")
        for sid in ("s01", vid):
            m = next(x for x in comp["slides"] if x["id"] == sid)
            shots.append((spot, sid, page, (m["t0"] + m["t1"]) / 2, comp["spots"]["slides"][sid],
                          xv.clip_pane(spot, 320, 180)))

    async def go():
        exe, hn = xv.find_chrome()
        out = []
        async with xv._Chrome(exe, hn) as ch:
            for spot, sid, page, t, room, pane in shots:
                await ch.open(page, 1.0)
                await ch.frame(t)
                got = json.loads(await ch.evaluate("""JSON.stringify((() => {
                    const b = e => { const r = e.getBoundingClientRect(); return [r.left, r.top, r.width, r.height].map(Math.round); };
                    const panes = Array.from(document.querySelectorAll('#stage > div')).filter(d => d.style.zIndex === '799' && d.style.display === 'block');
                    return {slide: b(document.getElementById('%s')), pane: panes.length ? b(panes[0]) : null};
                })())""" % sid))
                out.append((spot, sid, room, pane, got))
        return out
    for spot, sid, room, pane, got in asyncio.run(go()):
        ring = 4
        assert got["pane"] and all(abs(a - b) <= 2 for a, b in zip(got["pane"], [pane[0] - ring, pane[1] - ring,
                                                                                 pane[2] + 2 * ring, pane[3] + 2 * ring])), (spot, sid, got)
        assert all(abs(a - b) <= 2 for a, b in zip(got["slide"], room)), (spot, sid, got, room)
    print("ok    any spot: a clip on a slide and a video slide's clip each play in all 11 spots, the scene takes the "
          "room left (full screen covers it), its parts still come in on the clip's words; a spot you chose stays "
          "when the scene is made again; checked in the page for four spots")


def check_route_and_ui() -> None:
    import web_gui
    root = Path(tempfile.mkdtemp(prefix="cs-gui-"))
    title = "Clip scene route"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, title)
    clip = tv.add_clip(p, seconds=3.0, cid="yc_voice3")
    xv.yt_assign(p, clip["id"], "s02", known={"s01", "s02"})
    c = web_gui.app.test_client()
    r = c.post(f"/api/explainer/{pid}/clip-scene", json={"title": title, "slide": "s02"})
    assert r.status_code == 400 and "sound on" in r.get_json()["error"]
    xv.yt_set_audio(xv.open_project(p.dir), clip["id"], "mix")
    st = c.get(f"/api/explainer/{pid}?title={title}").get_json()
    assert st["clip_voice"] == {"s02": "slide"}, st.get("clip_voice")
    web_gui._eleven_key = lambda: ""
    r = c.post(f"/api/explainer/{pid}/clip-scene", json={"title": title, "slide": "s02"})
    assert r.status_code == 400 and r.get_json().get("needs_key") and "ElevenLabs" in r.get_json()["error"]
    eleven, seen = FakeEleven(), []
    web_gui._eleven_key = lambda: "sk_test_cs"
    web_gui._get_anthropic_client = lambda timeout=None: object()
    keep_post, keep_claude = xc.transcribe.__kwdefaults__, xv.claude_call
    real = xc.transcribe
    xc.transcribe = lambda project, clip, key, post=None, status=None: real(project, clip, key, post=eleven, status=status)
    xv.claude_call = fake_claude_for("s02", seen)
    try:
        r = c.post(f"/api/explainer/{pid}/clip-scene", json={"title": title, "slide": "s02", "style": "flat"})
        assert r.status_code == 200 and r.get_json()["success"], r.get_json()
        for _ in range(200):
            if not xv.job_running(pid):
                break
            time.sleep(0.05)
        st = c.get(f"/api/explainer/{pid}?title={title}").get_json()
        m = next(s for s in st["slides"] if s["id"] == "s02")
        assert m["voice"] == "clip" and st["job"]["status"] == "done", (m.get("voice"), st["job"])
    finally:
        xc.transcribe, xv.claude_call = real, keep_claude
    r = c.post(f"/api/explainer/{pid}/clip-scene", json={"title": title, "slide": "s02", "action": "place", "place": "upper-left"})
    assert r.status_code == 400 and "video slide" in r.get_json()["error"], "a slide's clip moves with 📐 Arrange's clip row"
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert "function _xvClipSceneCell(" in html and "_xvApi('/clip-scene')" in html and "🎙️ Scene from clip" in html
        assert "_xvClipSelect(m.id, running), zoomCells, _xvClipSceneCell(m, running)" in html and "h += _xvClipSceneCell(m, running);" in html
        assert "function _xvVideoScene(" in html and "action: 'place', place: spot" in html
        assert "'<div class=\"xv-sctl\">' + _xvArrangeCell(m, running) + _xvInsertCells(m, running)" in html
        for rel in ("explainer_clipscene.py", "explainer_video.py", "explainer_scenes3d.py", "web_gui.py"):
            assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / app / rel).read_bytes(), (app, rel)
    print("ok    route: refused with the sound off or no ElevenLabs key; the job makes the scene; the slide row "
          "offers 🎙️ Scene from clip where the clip's sound plays")


if __name__ == "__main__":
    check_pieces()
    check_slide_and_video()
    check_any_spot()
    check_route_and_ui()
    print("PASS  scene from a clip's words")
