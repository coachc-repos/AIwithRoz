"""🎥 B-roll backgrounds (user, 2026-12-09: "generate a realistic video that looks like b-roll ... used as
background for some of the scenes using 'slide' style so the graphics and some text go on top of the video
similar to what you see in a documentary"; "an intelligent mix of scenes that are 2D, 3D, and slides with live
video and text graphics already as the default which I can turn off").

The app proposes the slides; nothing is made until the user asks. A slide's video lies under its graphics,
in the preview and the render. No paid call here: a made test clip stands in for Grok's.

    python scriptcraft-app-v3/tests/test_broll_backgrounds.py
"""
from __future__ import annotations

import os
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
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_broll as xb  # noqa: E402
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

RAW = ('<section id="s01" data-at="Elon Musk said one" data-kind="slide"><h1 class="h1">The claim</h1>'
       '<div class="card" data-anim="left" data-at="+1.0">A card</div></section>\n')


def slide(i, kind="slide", secs=8.0, **kw):
    return {"id": f"s{i:02d}", "kind": kind, "t0": i * 10.0, "t1": i * 10.0 + secs, **kw}


def check_picks() -> None:
    # Which slides can take a video: a flat slide of 4 s or more, with no presenter, clip, recording or video.
    assert xb.eligible(slide(1)) and xb.eligible(slide(1, "chapter"))
    for bad in (slide(1, plays3d=True), slide(1, "scene"), slide(1, "hook-card"), slide(1, "intro"), slide(1, secs=3.0),
                slide(1, host="left"), slide(1, host="full"), slide(1, insert=True), slide(1, media=True), slide(1, demo="x")):
        assert not xb.eligible(bad), bad
    assert not xb.eligible(slide(1), {"s01"})
    # A slide drawn as a slide that plays in 3D may be given one (it then plays as a slide); a story scene or
    # an opening card may not.
    assert xb.can_take(slide(1, plays3d=True)) and not xb.can_take(slide(1, "scene", plays3d=True))
    assert not xb.can_take(slide(1, plays3d=True, hook=True)) and not xb.can_take(slide(1, plays3d=True, host="left"))
    # The app's picks: about one slide in six, spread over the video, never two in a row, none hidden,
    # none that has one already; the same every time.
    slides = [slide(i, plays3d=(i % 3 == 0)) for i in range(36)]
    got = xb.picks({}, slides)
    assert len(got) == 6 and got == xb.picks({}, slides), got
    idx = [int(s[1:]) for s in got]
    assert all(b - a >= 2 for a, b in zip(idx, idx[1:])) and idx[0] < 6 and idx[-1] >= 30, idx
    assert not any(i % 3 == 0 for i in idx), idx                       # flat slides win over 3D ones nearby
    hidden = xb.picks({"hidden_slides": got[:2]}, slides)
    assert not set(hidden) & set(got[:2]) and len(hidden) == 6
    have = {"broll": {got[0]: {"file": "working/media/x.mp4", "seconds": 9}}}
    rest = xb.picks(have, slides)
    assert got[0] not in rest and len(rest) == 5, rest
    i0 = int(got[0][1:])
    assert f"s{i0 - 1:02d}" not in rest and f"s{i0 + 1:02d}" not in rest      # not next to one that has a video
    assert xb.picks({}, [slide(i, "scene", plays3d=True) for i in range(12)]) == []
    assert xb.picks({}, slides[:2]) == []                               # a very short video: none
    print("ok    the app proposes about one slide in six: flat slides, spread out, never two in a row")


def check_project() -> None:
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="xv-broll-")))
    p.add_version(xv.split_sections(RAW), "build", "one slide")
    comp = p.compile()
    assert comp["broll"] == [] and xb.broll_on(p.data)
    m = comp["slides"][0]
    need = m["t1"] - m["t0"]
    assert need >= xb.MIN_SECONDS, m
    # A 2 second clip becomes the slide's background: the whole frame, as long as the slide and a little
    # more, with no sound; the clip forward then backward, so the file has no jump.
    src = p.dir / "clip.mp4"
    tv.ffmpeg("-f", "lavfi", "-i", "testsrc2=size=640x360:rate=24:duration=2", "-f", "lavfi", "-i",
              "sine=frequency=440:duration=2", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(src))
    rec = xb.build_background(p, "s01", src, need=need, prompt="a server hall", source="upload")
    info = xv.probe_video(p.dir / rec["file"])
    assert (info["w"], info["h"]) == (1920, 1080) and not info["audio"] and abs(info["fps"] - 30) < 0.01, info
    assert need + xb.TAIL - 0.2 <= info["seconds"] <= need + xb.TAIL + 0.3, (info, need)
    cmd = " ".join(xb.background_cmd(src, Path("o.mp4"), 640, 360, 2.0, 12.0))
    assert "reverse" in cmd and "concat=n=2" in cmd and f"setpts={xb.SLOW_MAX:.4f}*PTS" in cmd and " -an " in cmd, cmd      # (a 2 s clip for 12 s: as slow as it goes, then back)
    try:
        xb.build_background(p, "s01", p.dir / "words.json", need=need)
        raise AssertionError("a file that is not a video was taken")
    except xb.BrollError:
        pass
    # The compile lists it; the page is see-through there and knows the slide; the render plan lays the file
    # under the page from the slide's start.
    comp = p.compile()
    assert comp["broll"] == [{"slide": "s01", "t0": m["t0"], "t1": m["t1"], "file": rec["file"], "seconds": rec["seconds"]}], comp["broll"]
    html = xv.page_html(comp, mode="preview", broll_src={"s01": "/x/br.mp4"})
    assert " under-on" in html and '"src": "/x/br.mp4"' in html and "media-src 'self'" in html
    page = xv.write_page(p, comp, "render", "render.html")
    assert " under-on" in page.read_text(encoding="utf-8")
    plan = p.host_plan(comp, 0.25)
    assert plan and plan["windows"] == [] and len(plan["under"]) == 1 and plan["under"][0]["file"].endswith(rec["file"]), plan
    cmd = xv._x264_cmd(Path("o.mp4"), 30, plan, 0.0, 4.0)
    g = cmd[cmd.index("-filter_complex") + 1]
    assert str(p.dir / rec["file"]) in cmd and "[b0][p0]overlay=0:0" in g and "format=yuva444p[pg]" in g, g
    assert "-filter_complex" not in xv._x264_cmd(Path("o.mp4"), 30, plan, m["t1"] + 5, m["t1"] + 9)     # off the slide: no graph
    # In a real render the video shows through the slide; with b-roll off the same frame is the plain slide.
    tv.tone(p.dir / "narration.wav", 220, float(p.data["audio_seconds"]))
    quiet = dict(status=lambda *a, **k: None, cancel=threading.Event(), label="test")

    def green(out: Path) -> float:
        """The test picture is full of colour; the slide's own background is near black."""
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", "2.5", "-i", str(out), "-frames:v", "1", "-vf",
                              "crop=200:60:20:200,scale=1:1", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                             capture_output=True, check=True).stdout
        return sum(raw[:3]) / 3

    on = p.dir / "on.mp4"
    xv.render_video(p, page, start=0.0, end=4.0, scale=0.25, crf=30, out=on, host=plan, **quiet)
    xb.set_on(p, False)
    comp2 = p.compile()
    assert comp2["broll"] == [] and p.host_plan(comp2, 0.25) is None
    page2 = xv.write_page(p, comp2, "render", "render2.html")
    assert " under-on" not in page2.read_text(encoding="utf-8")
    off = p.dir / "off.mp4"
    xv.render_video(p, page2, start=0.0, end=4.0, scale=0.25, crf=30, out=off, **quiet)
    a, b = green(on), green(off)
    assert a > b + 12 and b < 40, (a, b)
    xb.set_on(p, True)
    # A slide with a clip on it keeps its frame for the clip.
    tv.add_clip(p)
    with p.lock:
        bundle = xv.load_youtube(p.data)
        bundle["clips"][-1]["slide"] = "s01"
        p.data["youtube"] = bundle
    assert p.compile()["broll"] == []
    with p.lock:
        bundle = xv.load_youtube(p.data)
        bundle["clips"][-1]["slide"] = ""
        p.data["youtube"] = bundle
    assert len(p.compile()["broll"]) == 1
    # Removed: gone from the video.
    assert xb.remove(p, "s01") and p.compile()["broll"] == [] and not xb.remove(p, "s01")
    print("ok    a slide's video lies under its graphics: background file, compile, page, render plan, a real render; off and removed")
    return p, src


def check_make(p, src: Path) -> None:
    # Make: the shot the user typed, or Claude's for the slides with none; one clip each; a failure is told.
    calls, asked = [], []

    def gen(shot, out, *, api_key, cancel=None):
        calls.append((shot, api_key))
        if "fail" in shot:
            raise xb.BrollError("Grok could not make the clip: no credits")
        out.write_bytes(src.read_bytes())
        return out

    def writer(items):
        asked.extend(items)
        return {"shots": {it["slide"]: "engineers in a control room at night, slow push in" for it in items}}

    res = xb.make(p, ["s01", "nope"], writer=writer, api_key="k", generator=gen)
    assert res == {"made": ["s01"], "failed": {}, "checks": {}} and len(calls) == 1 and calls[0][1] == "k", res
    assert asked and asked[0]["slide"] == "s01" and "Elon Musk" in asked[0]["text"], asked
    assert xb.broll_of(p.data)["s01"]["source"] == "grok" and xb.prompts_of(p.data)["s01"].startswith("engineers")
    assert "Photorealistic" in xb.grok_prompt("a port") and "No text" in xb.grok_prompt("a port.")
    asked.clear()
    res = xb.make(p, ["s01"], shots={"s01": "a shot that will fail"}, writer=writer, api_key="k", generator=gen)
    assert res["made"] == [] and "no credits" in res["failed"]["s01"] and not asked, res       # typed: Claude is not asked
    assert xb.broll_of(p.data)["s01"]["source"] == "grok"                                      # the old one stays
    try:
        xb.make(p, ["s01"], shots={}, writer=None, api_key="k", generator=gen)
    except xb.BrollError:
        raise AssertionError("a saved shot was not used")
    with p.lock:
        p.data["broll_prompts"] = {}
    try:
        xb.make(p, ["s01"], writer=None, api_key="k", generator=gen)
        raise AssertionError("no shot and no writer went through")
    except xb.BrollError:
        pass
    try:
        xb.generate("a port", p.dir / "x.mp4", api_key="")
        raise AssertionError("no key went through")
    except xb.BrollError:
        pass
    # Claude's shots: read from its structured reply, one per slide.
    class Msg:
        content = [type("B", (), {"type": "text", "text": '{"shots": [{"n": 1, "shot": "a  port at dawn"}, {"n": 9, "shot": "x"}]}'})()]
        usage = type("U", (), {"input_tokens": 10, "output_tokens": 5})()

    class Client:
        class messages:
            @staticmethod
            def create(**kw):
                assert kw["model"] == xb.SHOT_MODEL and kw["output_config"]["format"]["type"] == "json_schema"
                return Msg()

    got = xb.write_shots(Client(), title="T", items=[{"slide": "s01", "text": "ships"}])
    assert got["shots"] == {"s01": "a port at dawn"} and got["usage"]["input_tokens"] == 10, got
    assert got["safe"] == {}, got
    # Picture first (user, 2026-12-14: "half of the initial generations are not very close to the correct scene or
    # there are hallucinations in them"): a still of the shot is drawn and checked; a failed one is drawn again,
    # then the simpler shot is tried; the clip is made FROM the best still; the verdict is kept with the background.
    drawn, filmed, notes = [], [], []

    def stiller(shot):
        drawn.append(shot)
        return b"jpeg-" + str(len(drawn)).encode()

    def checker(shot, text, jpeg):
        assert "Elon Musk" in text, text            # (the check sees the narration)
        return {"score": 8, "ok": True, "why": "fine"} if shot.startswith("a rack") else {"score": 3, "ok": False, "why": "an invented building"}

    def gen2(shot, out, *, api_key, cancel=None, seconds=0, image=None):
        filmed.append((shot, image))
        out.write_bytes(src.read_bytes())
        return out

    def writer3(items):
        return {"shots": {it["slide"]: "the headquarters of a lab, slow push in" for it in items},
                "safe": {it["slide"]: "a rack of servers, close, slow tilt up" for it in items}}

    res = xb.make(p, ["s01"], writer=writer3, api_key="k", generator=gen2, stiller=stiller, checker=checker,
                  rewrite=True, log=notes.append)
    assert res["made"] == ["s01"] and res["checks"]["s01"] == {"score": 8, "why": "fine", "tries": 3, "safe": True}, res
    assert drawn == ["the headquarters of a lab, slow push in"] * 2 + ["a rack of servers, close, slow tilt up"], drawn
    assert filmed == [("a rack of servers, close, slow tilt up", b"jpeg-3")], filmed        # the clip starts on the checked still
    rec = xb.broll_of(p.data)["s01"]
    assert rec["check"]["score"] == 8 and rec["prompt"].startswith("a rack") and xb.prompts_of(p.data)["s01"].startswith("a rack"), rec
    assert len(notes) == 3 and "3/10" in notes[0] and "invented building" in notes[0], notes
    # A good first still: one picture, no second try. No picture at all: the clip is made from the words, as before.
    drawn.clear(); filmed.clear()
    res = xb.make(p, ["s01"], shots={"s01": "a rack of GPU servers in a cage"}, api_key="k", generator=gen2, stiller=stiller, checker=checker)
    assert len(drawn) == 1 and res["checks"]["s01"]["tries"] == 1 and not res["checks"]["s01"]["safe"] and filmed[0][1] == b"jpeg-1", (drawn, res)

    def no_still(shot):
        raise xb.BrollError("Grok could not draw the picture: moderation")
    filmed.clear()
    res = xb.make(p, ["s01"], shots={"s01": "a rack of GPU servers in a cage"}, api_key="k", generator=gen2, stiller=no_still, checker=checker)
    assert res["made"] == ["s01"] and res["checks"] == {} and filmed[0][1] is None, (res, filmed)
    best = xb.pick_still("a", "", "t", stiller=stiller, checker=lambda *a: {"score": 2, "ok": False, "why": "bad"})
    assert best["tries"] == 2 and best["score"] == 2, best                                  # (no simpler shot: two tries, the best is kept)
    # Two failed stills: Claude rewrites the shot from the check's words (before the simpler shot); a best still
    # under STILL_MIN makes NO clip (a 3/10 picture of an invented office was filmed anyway, 2026-12-14); a shot
    # the user typed is not judged against the narration.
    fixes, seen = [], []

    def fixer(shot, text, why):
        fixes.append((shot, text, why))
        return "a rack of servers, no signs"

    def checker2(shot, text, jpeg):
        seen.append(text)
        return checker(shot, text or "Elon Musk", jpeg)
    drawn.clear(); filmed.clear()
    res = xb.make(p, ["s01"], shots={"s01": "the office of a lab"}, api_key="k", generator=gen2, stiller=stiller, checker=checker2, fixer=fixer)
    assert res["made"] == ["s01"] and drawn[-1] == "a rack of servers, no signs" and filmed[0][0] == "a rack of servers, no signs", (res, drawn)
    assert fixes == [("the office of a lab", "", "an invented building")] and seen == ["", "", ""], (fixes, seen)
    filmed.clear()
    res = xb.make(p, ["s01"], shots={"s01": "the office of a lab"}, api_key="k", generator=gen2, stiller=stiller, checker=checker2,
                  fixer=lambda *a: "the office of another lab")
    assert res["made"] == [] and not filmed and "No video was made" in res["failed"]["s01"] and "invented building" in res["failed"]["s01"], res
    assert xb.STILL_MIN < xb.STILL_PASS and "do not judge its fit" in xb.CHECK_PROMPT and "fixer=" in (ROOT / "scriptcraft-app-v3" / "web_gui.py").read_text()
    # The rules behind it: no real building by name unless the whole world knows its shape; a simpler second shot;
    # the clip only brings the still to life; the check's reply is read (and no reply never blocks a clip).
    assert "NEVER name any other real building" in xb.SHOT_PROMPT and '"safe"' in xb.SHOT_PROMPT and "At most two people" in xb.SHOT_PROMPT
    assert "safe" in xb.SHOT_SCHEMA["properties"]["shots"]["items"]["required"]
    assert "nothing new appears" in xb.MOVE and "invented building" in xb.CHECK_PROMPT.lower()

    class CMsg:
        content = [type("B", (), {"type": "text", "text": '{"score": 4, "why": "the  dome is the wrong shape"}'})()]

    class CClient:
        class messages:
            @staticmethod
            def create(**kw):
                part = kw["messages"][0]["content"]
                assert part[0]["type"] == "image" and part[0]["source"]["media_type"] == "image/jpeg" and "SHOT: a dome" in part[1]["text"]
                return CMsg()
    v = xb.check_still(CClient(), shot="a dome", text="words", jpeg=b"x")
    assert v == {"score": 4, "ok": False, "why": "the dome is the wrong shape"}, v
    CMsg.content = [type("B", (), {"type": "text", "text": "not json"})()]
    assert xb.check_still(CClient(), shot="a dome", text="words", jpeg=b"x")["ok"] is True
    import inspect
    assert "image_url" in inspect.getsource(xb.generate) and "checker=checker" in (ROOT / "scriptcraft-app-v3" / "web_gui.py").read_text()
    print("ok    Make: typed or written shots, a checked still first (again, then the simpler shot), the clip from the still, failures reported, nothing without a key")


def check_3d_slide() -> None:
    # A slide that plays as a 3D scene: with a video it plays as a slide; taking the video off gives 3D back.
    class P:
        def __init__(self):
            self.dir = Path(tempfile.mkdtemp(prefix="xv-broll3d-"))
            self.lock = threading.RLock()
            self.data = {"scenes3d_pick": {"s02": "scene"}}
            self.saved = 0

        def save(self):
            self.saved += 1

        def discard(self, path):
            Path(path).unlink(missing_ok=True)

    p = P()
    src = p.dir / "clip.mp4"
    tv.ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=24:duration=1", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src))
    real = xv.plays_3d_ids
    xv.plays_3d_ids = lambda proj: {"s01", "s02"}
    try:
        xb.build_background(p, "s01", src, need=5)
        xb.build_background(p, "s02", src, need=5)
        assert p.data["scenes3d_pick"] == {"s01": "slide", "s02": "slide"}, p.data["scenes3d_pick"]
        xb.build_background(p, "s01", src, need=5)                    # made again: still remembers it was 3D
        assert p.data["broll"]["s01"]["was_pick"] == "auto" and p.data["broll"]["s02"]["was_pick"] == "scene"
    finally:
        xv.plays_3d_ids = real
    f1 = p.dir / p.data["broll"]["s01"]["file"]
    assert xb.remove(p, "s01") and xb.remove(p, "s02") and not f1.exists()
    assert p.data["scenes3d_pick"] == {"s02": "scene"} and p.data["broll"] == {}, p.data
    print("ok    a 3D slide given a video plays as a slide; removing the video gives its 3D scene back")


def check_wiring() -> None:
    for app in APPS:
        base = ROOT / app
        assert (base / "explainer_broll.py").read_text(encoding="utf-8") == (ROOT / APPS[0] / "explainer_broll.py").read_text(encoding="utf-8")
        js = (base / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        for needle in ("function punchUnder(u) {", "punchUnder(underNow);", "function syncBroll(t, playing) {",
                       "syncBroll(lastT, !!d.playing);", "|| on.host === 'full' || BROLL[on.el.id]) return null;",
                       "if (BROLL[s.el.id] && (!underNow || o > underNow.o)) underNow = { o: o, deep: slideBare(s) };"):
            assert needle in js, (app, needle)
        css = (base / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
        assert "html.under-on, html.under-on body, .under-on #stage { background: transparent; }" in css, app
        py = (base / "explainer_video.py").read_text(encoding="utf-8")
        for needle in ('for u in plan.get("under") or []:', '"broll": "b-roll background"', "broll_src: Optional[dict] = None"):
            assert needle in py, (app, needle)
        gui = (base / "web_gui.py").read_text(encoding="utf-8")
        for needle in ('@app.route("/api/explainer/<pid>/broll", methods=["POST"])', '"broll": _xv_broll_state(p),',
                       'broll_src={r["slide"]: _clip_url(r["file"]) for r in comp.get("broll") or []},',
                       'if not _xv.start_job(p, "broll", job, _xv_log):'):
            assert needle in gui, (app, needle)
        html = (base / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ('id="xvBrollOn" checked onchange="xvBrollToggle(this.checked)"', 'id="xvBrollMake"', "function _xvBrollCell(m, running)",
                       "_xvScriptCell(m, running), _xvBrollCell(m, running),", "<option value=\"off\">Off for this scene</option>", "action: 'off', slide: id, off: what === 'off'", "function xvBrollRefit(id)", "Stop the hop: play it once, slower (free)", "background:#ef4444; box-shadow", "bar(m.t0, m.t1, '#ef4444')", "New video: Claude picks a new shot (' + secs + ' s)…", "{ action: 'make', slides: [id], rewrite: true }", "Paid: per slide one Grok video",
                       "async function xvBrollMakeAll()", "function xvBrollUpload(input)"):
            assert needle in html, (app, needle)
    print("ok    b-roll is wired in both apps: page, styles, render, route, controls")


def check_long_and_off(p, src: Path) -> None:
    """User, 2026-12-11: "for broll the longer scenes needs a longer broll video and I need to be able to
    disable the broll for that scene"."""
    # A longer scene asks Grok for a longer clip: enough to cover it at the slower speed, up to 15 s.
    assert xb.clip_seconds(4) == 6 and xb.clip_seconds(8) == 8 and xb.clip_seconds(12) == 12 and xb.clip_seconds(40) == 15
    assert xb.GROK_MAX_SECONDS == 15
    asked = []

    def gen(shot, out, *, api_key, cancel=None, seconds=0):
        asked.append(seconds)
        out.write_bytes(src.read_bytes())
        return out

    m = next(x for x in p.compile()["slides"] if x["id"] == "s01")
    res = xb.make(p, ["s01"], shots={"s01": "a server hall, slow push in"}, api_key="k", generator=gen)
    assert res["made"] == ["s01"] and asked == [xb.clip_seconds(m["t1"] - m["t0"])], (res, asked)
    rec = xb.broll_of(p.data)["s01"]
    assert rec["shot_seconds"] > 0
    assert xb.loops({"shot_seconds": 6.0}, 20.0) and not xb.loops({"shot_seconds": 15.0}, 16.0) and xb.loops({}, 5.0) is False
    assert xb.loops({"file": "x.mp4"}, 12.0) and not xb.loops({"file": "x.mp4"}, 7.0)      # one made before today: 6 s, 1.25x
    # A long clip is used whole for a long slide (it was cut to 12 s before).
    cmd = " ".join(xb.background_cmd(Path("a.mp4"), Path("b.mp4"), 1280, 720, 15.0, 20.0))
    assert "trim=duration=15.000" in cmd and "reverse" not in cmd and "setpts=1.3333*PTS" in cmd, cmd
    # "most of a broll clips are too short and just hop back and forth": a short clip is slowed (up to 3x) so
    # that it plays ONCE through its slide; it turns back only when even that is too short.
    once = " ".join(xb.background_cmd(Path("a.mp4"), Path("b.mp4"), 1280, 720, 6.0, 14.0))
    assert "reverse" not in once and "setpts=2.3333*PTS" in once, once
    far = " ".join(xb.background_cmd(Path("a.mp4"), Path("b.mp4"), 1280, 720, 6.0, 30.0))
    assert "reverse" in far and "setpts=3.0000*PTS" in far
    assert xb.slow_for(6, 14) == 14 / 6 and xb.slow_for(15, 10) == xb.SLOW and xb.slow_for(6, 60) == xb.SLOW_MAX
    assert xb.loops({"shot_seconds": 6.0, "slow": 2.4}, 14.0) is False and xb.loops({"shot_seconds": 6.0, "slow": 3.0}, 30.0)
    assert "trim=duration=12.000" in " ".join(xb.background_cmd(Path("a.mp4"), Path("b.mp4"), 1280, 720, 30.0, 8.0))
    # Off for one scene: its video is kept and does not play; the app does not propose that scene; on again plays it.
    slides = p.compile()["slides"]
    assert [r["slide"] for r in xb.rows(p.data, slides)] == ["s01"]
    assert xb.set_off(p, "s01") and not xb.set_off(p, "s01")
    assert xb.rows(p.data, slides) == [] and "s01" in xb.broll_of(p.data) and (p.dir / rec["file"]).is_file()
    st = xb.public_state(p)
    assert st["off"] == ["s01"] and st["slides"]["s01"]["off"] is True and "s01" in st["clip_seconds"]
    assert xb.cache_key(p.data)[1] == ["s01"]
    many = [slide(i) for i in range(36)]
    base = xb.picks({}, many)
    assert base[0] not in xb.picks({"broll_off": [base[0]]}, many)
    assert xb.set_off(p, "s01", False) and [r["slide"] for r in xb.rows(p.data, slides)] == ["s01"]
    # A new video for a scene that was off turns it on.
    xb.set_off(p, "s01")
    xb.make(p, ["s01"], shots={"s01": "a server hall, slow push in"}, api_key="k", generator=gen)
    assert xb.off_ids(p.data) == set()
    # The route.
    import web_gui
    keep = web_gui._xv_project
    web_gui._xv_project = lambda title, pid: p if pid == p.id else None
    try:
        c = web_gui.app.test_client()
        r = c.post(f"/api/explainer/{p.id}/broll", json={"title": "t", "action": "off", "slide": "s01"})
        assert r.status_code == 200 and r.get_json()["broll"]["off"] == ["s01"], r.get_json()
        r = c.post(f"/api/explainer/{p.id}/broll", json={"title": "t", "action": "off", "slide": "s01", "off": False})
        assert r.get_json()["broll"]["off"] == []
        assert c.post(f"/api/explainer/{p.id}/broll", json={"title": "t", "action": "off", "slide": "zz"}).status_code == 400
    finally:
        web_gui._xv_project = keep
    # "the broll is way too generic" (2026-12-11): the shot writer gets the whole story and the words around the
    # slide, must name this story's own places and things, and fails a stock shot.
    for want in ("could ONLY belong to this story", "THE STOCK TEST", "a manila folder on a desk", "REAL PLACES",
                 "Do not ask for a logo", "never ask for a named real person's face"):
        assert want in xb.SHOT_PROMPT, want
    items = xb.slide_texts(p.compile(), ["s01"])
    assert set(items[0]) == {"slide", "text", "before", "after"}
    items[0]["after"] = items[0]["after"] or "then we test it"
    sent = {}

    class _Msgs:
        def create(self, **kw):
            sent.update(kw)
            import types
            return types.SimpleNamespace(content=[types.SimpleNamespace(type="text", text='{"shots": [{"n": 1, "shot": "The C I A headquarters in Langley at dawn, slow push in."}]}')],
                                         usage=types.SimpleNamespace(input_tokens=10, output_tokens=5))
    import types as _t
    got = xb.write_shots(_t.SimpleNamespace(messages=_Msgs()), title="T", items=items, story="The C I A briefs five labs.",
                         taken=["an old shot of a folder"])
    user = sent["messages"][0]["content"]
    assert got["shots"] == {"s01": "The C I A headquarters in Langley at dawn, slow push in."}
    assert "THE WHOLE STORY (the narration):" in user and "The C I A briefs five labs." in user
    assert "SHOTS THE VIDEO ALREADY HAS" in user and "an old shot of a folder" in user and "(said just after it:" in user
    assert sent["output_config"]["effort"] == "medium"
    # "I also need a way to regenerate the broll for a specific scene": a rewrite does not reuse the saved shot.
    wrote = []

    def writer2(its):
        wrote.extend(its)
        return {"shots": {it["slide"]: "the Capitol dome from the Mall at dusk, slow tilt up" for it in its}}
    assert xb.prompts_of(p.data).get("s01")
    res = xb.make(p, ["s01"], writer=writer2, api_key="k", generator=gen, rewrite=True)
    assert res["made"] == ["s01"] and [w["slide"] for w in wrote] == ["s01"]
    assert xb.broll_of(p.data)["s01"]["prompt"].startswith("the Capitol dome") and xb.prompts_of(p.data)["s01"].startswith("the Capitol dome")
    wrote.clear()
    xb.make(p, ["s01"], writer=writer2, api_key="k", generator=gen)            # (without it, the saved shot is used)
    assert wrote == []
    print("ok    a longer scene gets a longer clip (up to 15 s, used whole); b-roll can be turned off for one scene")


def main() -> None:
    check_picks()
    p, src = check_project()
    check_make(p, src)
    check_long_and_off(p, src)
    check_3d_slide()
    check_wiring()
    print("PASS  b-roll backgrounds")


if __name__ == "__main__":
    main()
