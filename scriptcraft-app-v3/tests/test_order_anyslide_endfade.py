"""Four changes of 2026-12-06 (the user's words):

1. ↕️ Order: "allow me to change the order of the video slides (allow me to move them up or down in the scene
   order since they stand on their own". A video slide or a new slide moves one place earlier or later in the
   video: past another one after the same slide the two change places; past a slide of the narration it plays
   before that slide, or after the next one.
2. A suggested clip on any slide: "this says 's57' but I want to use this elsewhere -- allow me to put it on
   different slide muted or added anywhere". Each moment has a menu of the slides; the two buttons act on the
   one picked (a video slide can also play at the very beginning, or after another video slide).
3. A short clip fades out: "when a short clip is add muted to a scene when it is done playing have the clip
   fade out not just pause". A clip that ends before its slide does fades out over its last moments, in the
   preview and in the render; it used to stand on its last frame.
4. A demo clip made again has a new name: "it is still repeating the same clip name as the scene even if there
   is already a clip with that name -- it needs an updated clip name e.g. demo s22.1".

No network and no model. Chrome and ffmpeg draw a small render when they are installed.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_order_anyslide_endfade.py
"""
from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="ord-channel-"))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="ord-settings-")) / "settings.json")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv     # noqa: E402
import test_video_slides as tv   # noqa: E402

RAW3 = ('<section id="s01" data-at="Elon Musk said one" data-kind="slide"><h1 class="h1">The claim</h1></section>\n'
        '<section id="s02" data-at="so let me show" data-kind="slide"><h1 class="h1">The demo</h1></section>\n'
        '<section id="s03" data-at="then we test it" data-kind="slide"><h1 class="h1">The test</h1></section>')
NARR = {"s01", "s02", "s03"}
TALK = "Here is the part nobody shows you. The bot books the meeting for you."


def make(title: str = "Order test", step: float = 0.5):
    """Three slides of narration: s01 0-5.5 s, s02 5.5-8 s, s03 from 8 s."""
    folder = Path(tempfile.mkdtemp(prefix="ord-")) / "run" / "explainer" / xv.new_project_id()
    words, t = [], 0.0
    for w in tv.WORDS:
        words.append({"text": w, "start": round(t, 3), "end": round(t + step * 0.8, 3)})
        t += step
    folder.mkdir(parents=True, exist_ok=True)
    p = xv.open_project(folder)
    p.write("words.json", json.dumps(words))
    p.data.update(title=title, audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(RAW3), "build", "first")
    return p


def video_slide(p, after: str, cid: str, seconds: float = 2.0) -> str:
    clip = tv.add_clip(p, seconds=seconds, cid=cid)
    return xv.insert_add(p, after, clip["id"], known=NARR)["id"]


def new_slide(p, after: str) -> str:
    rec = xv.insert_add(p, after, kind="slide", text=TALK, known=NARR)
    src = tv.tone(Path(tempfile.mkdtemp(prefix="ord-talk-")) / "talk.wav", 660, 2.5)
    xv.insert_set_talk(p, rec["id"], src, TALK, voice="Roz")
    return rec["id"]


def order(p) -> list:
    return [m["id"] for m in p.compile()["slides"]]


def refused(fn, words: str) -> None:
    try:
        fn()
    except xv.InsertError as e:
        assert words in str(e), (words, str(e))
        return
    raise AssertionError("not refused: " + words)


def check_order() -> None:
    p = make()
    a, b, c = video_slide(p, "s01", "yc_a"), new_slide(p, "s01"), video_slide(p, "s02", "yc_c")
    assert order(p) == ["s01", a, b, "s02", c, "s03"], order(p)
    assert xv.insert_moves(p) == {i: {"up": True, "down": True} for i in (a, b, c)}, xv.insert_moves(p)
    # Earlier: past the video slide beside it, then past s01 to the very beginning, and no further.
    assert xv.insert_move(p, b, -1) == {"id": b, "after": "s01", "how": "before", "beside": a}
    assert order(p) == ["s01", b, a, "s02", c, "s03"], order(p)
    assert xv.insert_move(p, b, -1) == {"id": b, "after": xv.INSERT_START, "how": "end", "beside": ""}
    assert order(p) == [b, "s01", a, "s02", c, "s03"], order(p)
    assert xv.insert_moves(p)[b] == {"up": False, "down": True}
    refused(lambda: xv.insert_move(p, b, -1), "already the first thing in the video")
    # Later: past s01 (the first thing after it), past the video slide, past s02 (before the one that is there).
    assert xv.insert_move(p, b, 1)["how"] == "start" and order(p) == ["s01", b, a, "s02", c, "s03"], order(p)
    assert xv.insert_move(p, b, 1) == {"id": b, "after": "s01", "how": "behind", "beside": a}
    assert order(p) == ["s01", a, b, "s02", c, "s03"], order(p)
    assert xv.insert_move(p, b, 1)["after"] == "s02" and order(p) == ["s01", a, "s02", b, c, "s03"], order(p)
    # The last one: past s03 to the end, no further, and back before s03 (behind what is after s02).
    assert xv.insert_move(p, c, 1)["after"] == "s03" and order(p) == ["s01", a, "s02", b, "s03", c], order(p)
    assert xv.insert_moves(p)[c] == {"up": True, "down": False}
    refused(lambda: xv.insert_move(p, c, 1), "already the last thing in the video")
    assert xv.insert_move(p, c, -1) == {"id": c, "after": "s02", "how": "end", "beside": ""}
    assert order(p) == ["s01", a, "s02", b, c, "s03"], order(p)
    # Only the one moves: what was added after it stays, and no longer says it follows it.
    d = xv.insert_add(p, a, tv.add_clip(p, seconds=2.0, cid="yc_d")["id"], known=NARR)["id"]
    recs = {v["id"]: v for v in xv.inserts_of(p.data)}
    assert recs[d].get("follows") == a and recs[d]["after"] == "s01" and order(p) == ["s01", a, d, "s02", b, c, "s03"]
    assert xv.insert_move(p, a, 1)["how"] == "behind" and order(p) == ["s01", d, a, "s02", b, c, "s03"], order(p)
    recs = {v["id"]: v for v in xv.inserts_of(xv.open_project(p.dir).data)}
    assert "follows" not in recs[d] and "follows" not in recs[a], (recs[d], recs[a])
    # What cannot move says why: not in the video yet, gone, the subscribe ask (it has its own control).
    e = xv.insert_add(p, "s02", kind="slide", text="No voice yet.", known=NARR)["id"]
    assert e not in xv.insert_moves(p)
    refused(lambda: xv.insert_move(p, e, 1), "not in the video yet")
    refused(lambda: xv.insert_move(p, "vi_00000000", 1), "no longer there")

    def as_subscribe(items):
        next(v for v in items if v["id"] == b).update(role=xv.SUBSCRIBE_ROLE, auto=False)
    xv._inserts_mutate(p, as_subscribe)
    assert b not in xv.insert_moves(p)
    refused(lambda: xv.insert_move(p, b, 1), "The subscribe slide moves with")
    print("ok    a video slide or a new slide moves one place earlier or later: past the one beside it, past a slide of "
          "the narration, to the very beginning and to the end; only the one moves")


def check_order_route() -> None:
    import web_gui
    title = "Order route"
    p = make(title)
    a = video_slide(p, "s01", "yc_a")
    run = p.dir.parent.parent
    keep = web_gui._get_run_output_dir
    web_gui._get_run_output_dir = lambda script_title, create=True: run
    c = web_gui.app.test_client()

    def post(**body):
        r = c.post(f"/api/explainer/{p.id}/insert", json={"title": title, **body})
        return r.status_code, r.get_json()

    def row(d):
        return next(v for v in d["inserts"] if v["id"] == a)
    try:
        st = c.get(f"/api/explainer/{p.id}", query_string={"title": title}).get_json()
        assert (row(st)["up"], row(st)["down"]) == (True, True), row(st)
        code, d = post(action="move", id=a, step=1)
        assert code == 200 and d["moved"] == f"{a} now plays after s02." and row(d)["after"] == "s02", (code, d.get("moved"))
        assert [m["id"] for m in d["slides"]] == ["s01", "s02", a, "s03"]
        code, d = post(action="move", id=a, step=1)
        assert code == 200 and (row(d)["up"], row(d)["down"]) == (True, False) and [m["id"] for m in d["slides"]][-1] == a
        code, d = post(action="move", id=a, step=1)
        assert code == 400 and "already the last thing" in d["error"], (code, d)
        code, d = post(action="move", id=a, step=0)
        assert code == 400 and "which way" in d["error"], (code, d)
        for _ in range(3):
            code, d = post(action="move", id=a, step=-1)
            assert code == 200, d
        assert d["moved"] == f"{a} now plays at the very beginning." and (row(d)["up"], row(d)["down"]) == (False, True)
        assert [m["id"] for m in d["slides"]] == [a, "s01", "s02", "s03"]
    finally:
        web_gui._get_run_output_dir = keep
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("function _xvInsertMoveCell(v, running)", "async function xvInsertMove(id, step)",
                       "action: 'move', id: id, step: step", "btn(-1, v.up, '▲ Earlier'", "btn(1, v.down, '▼ Later'",
                       "+ _xvNewSlideHostCell(v, running) + _xvInsertMoveCell(v, running)",
                       "+ _xvInsertMoveCell(v, running)\n                + '<label onclick=\"event.stopPropagation()\">&nbsp;<span class=\"xv-sbox\"><button class=\"xv-btn small\" title=\"Remove this video slide\""):
            assert needle in html, (app, needle)
    print("ok    route and page: ↕️ Order ▲ Earlier / ▼ Later on a video slide's and a new slide's row; the ends are greyed")


def check_any_slide() -> None:
    import web_gui
    title = "Any slide"
    p = make(title)
    ns = new_slide(p, "s02")
    run = p.dir.parent.parent
    keep = (web_gui._get_run_output_dir, xv.yt_download)
    web_gui._get_run_output_dir = lambda script_title, create=True: run
    c = web_gui.app.test_client()
    got = []

    def fake_dl(url, dest, *, on_progress=None, video_id="", section=None, runner=None):
        got.append(section)
        secs = section[1] - section[0]
        tv.ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=%.2f" % secs,
                  "-f", "lavfi", "-i", "sine=frequency=500:sample_rate=48000:duration=%.2f" % secs,
                  "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(dest))
        info = xv.probe_video(dest)
        return {"title": "Altman on caution", "youtube_id": "altmanVID01", "seconds": info["seconds"],
                "width": info["w"], "height": info["h"], "has_audio": True}

    def post(**body):
        r = c.post(f"/api/explainer/{p.id}/interviews", json={"title": title, "action": "clip", "video": "altmanVID01",
                                                              "start": 8.0, "end": 12.0, "label": "Sam Altman", **body})
        return r.status_code, r.get_json()

    def clips():
        return xv.load_youtube(xv.open_project(p.dir).data)["clips"]

    def inserts():
        return [v for v in xv.inserts_of(xv.open_project(p.dir).data) if v.get("kind") != "slide"]
    xv.yt_download = fake_dl
    try:
        # Claude suggested s03; the user picks the very beginning: a video slide there.
        code, d = post(slide=xv.INSERT_START, mode="after")
        assert code == 200 and d["clip_state"] == "started", (code, d.get("error"))
        for _ in range(200):
            if inserts():
                break
            time.sleep(0.1)
        first = inserts()
        assert len(first) == 1 and first[0]["after"] == xv.INSERT_START, first
        # The same moment, muted, on another slide than the suggested one (no second download).
        code, d = post(slide="s01", mode="slide", place="left")
        assert code == 200 and d["clip_state"] == "placed" and len(got) == 1, (code, d.get("clip_state"), got)
        assert [x["place"] for x in clips() if x.get("slide") == "s01"] == ["left"]
        # After a video slide that is there: it follows that one. On one of the user's new slides: muted there.
        code, d = post(slide=first[0]["id"], mode="after")
        assert code == 200 and d["clip_state"] == "placed", (code, d)
        second = [v for v in inserts() if v["id"] != first[0]["id"]]
        assert len(second) == 1 and second[0].get("follows") == first[0]["id"] and second[0]["after"] == xv.INSERT_START, second
        code, d = post(slide=ns, mode="slide", place="left")
        assert code == 200 and d["clip_state"] == "placed" and any(x.get("slide") == ns for x in clips()), (code, d)
        # What cannot be: a muted clip on a video slide or "on" the very beginning; a slide that is not there.
        code, d = post(slide=first[0]["id"], mode="slide")
        assert code == 400 and "plays a video of its own" in d["error"], (code, d)
        code, d = post(slide=xv.INSERT_START, mode="slide")
        assert code == 400 and "not in this version" in d["error"], (code, d)
        code, d = post(slide="s99", mode="after")
        assert code == 400 and "Pick a slide" in d["error"], (code, d)
        assert len(got) == 1, "one download for all of it"
    finally:
        web_gui._get_run_output_dir, xv.yt_download = keep
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("function _xvIvSlide(k)", "function _xvIvTargets()", "function _xvIvSelect(k, m)", "function _xvIvButtons(k)",
                       "function xvIvPick(k, slide)", "const slide = _xvIvSlide(k);", "slide: slide, mode: mode,",
                       "{ id: _XV_START, text: '⏮ The very beginning', on: false }", "(o.id === fits ? ' (suggested)' : '')",
                       "x.disabled = on || x.dataset.ivoff === '1';", "' + _xvIvSelect(k, m)", "_xvIv.pick = {};",
                       "b.slide === _XV_START ? 'at the very beginning' : 'after ' + _xvNum(b.slide)"):
            assert needle in html, (app, needle)
        assert "🎬 Play after ' + _xvEsc(m.slide) + ' with its sound" not in html, "the buttons follow the menu, not only the suggestion"
    print("ok    a suggested clip goes on any slide: at the very beginning, after another video slide, muted on a "
          "different slide or on a new slide; a menu on each moment picks it")


def _avg(path: Path, t: float, box: tuple) -> float:
    x, y, w, h = box
    raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{t:.3f}", "-i", str(path), "-frames:v", "1", "-vf",
                          f"crop={w}:{h}:{x}:{y},scale=1:1:flags=area,format=rgb24", "-f", "rawvideo", "-"],
                         capture_output=True, check=True).stdout
    return sum(raw[:3]) / 3.0


def check_end_fade() -> None:
    f = xv.clip_end_fade
    slide = {"id": "s01", "t0": 10.0, "t1": 16.0, "kind": "slide"}
    assert (xv.CLIP_END_FADE, xv.CLIP_END_MIN) == (0.6, 0.75)
    assert f({"seconds": 2.0}, slide, "left") == 0.6 and f({"seconds": 0.8}, slide, "") == 0.4
    assert f({"seconds": 5.5}, slide, "left") == 0 and f({"seconds": 9.0}, slide, "left") == 0, "it lasts to the cut"
    assert f({"seconds": 2.0}, {**slide, "insert": True, "kind": "video"}, "") == 0, "a video slide is as long as its clip"
    assert f({"seconds": 2.0}, {**slide, "insert": True, "new_slide": True}, "left") == 0.6, "a clip on a new slide"
    assert f({"seconds": 2.0}, {**slide, "lead": 0.5}, "") == 0
    for place in ("mockup",) + tuple(xv.PIP_DEVICES):
        assert f({"seconds": 2.0}, slide, place) == 0, "a drawn screen keeps its picture"
    assert f({"seconds": 2.0}, slide, "left", True) == 0, "a recorded page ends on the passage it highlights"

    p = make("End fade")
    clip = tv.add_clip(p, seconds=2.0, cid="yc_short")
    xv.yt_assign(p, clip["id"], "s01", known=NARR)
    xv.yt_set_place(p, clip["id"], "left")
    comp = p.compile()
    s01 = next(m for m in comp["slides"] if m["id"] == "s01")
    t0 = float(s01["t0"])
    assert float(s01["t1"]) - t0 > 4.0, s01
    pay = next(r for r in xv.preview_clip_payloads(p, comp, lambda rel: rel) if r["id"] == clip["id"])
    assert pay["end_fade"] == 0.6 and pay["seconds"] == 2.0, pay
    plan = xv.clip_render_plan(p, 0.0, comp["end"])
    assert len(plan) == 1 and plan[0]["end_fade"] == 0.6, plan
    cmd = " ".join(xv.build_overlay_cmd(Path("base.mp4"), Path("out.mp4"), plan, 480, 270))
    assert "fade=t=out:st=1.400:d=0.600:alpha=1" in cmd, "the clip's last 0.6 s"
    assert "tpad=stop_mode=clone" in cmd, "(the fade stays at nothing to the slide's end)"
    # A render that starts while it plays keeps the rest of it; one that starts after it has gone lays nothing.
    part = xv.clip_render_plan(p, t0 + 1.0, comp["end"])
    assert len(part) == 1 and "fade=t=out:st=0.400:d=0.600:alpha=1" in " ".join(xv.build_overlay_cmd(Path("b.mp4"), Path("o.mp4"), part, 480, 270))
    assert xv.clip_render_plan(p, t0 + 2.2, comp["end"]) == []
    # A clip as long as its slide plays to the cut as before: no fade of its own.
    long = tv.add_clip(p, seconds=9.0, cid="yc_long")
    xv.yt_assign(p, long["id"], "s02", known=NARR)
    comp = p.compile()
    rows = {r["id"]: r for r in xv.preview_clip_payloads(p, comp, lambda rel: rel)}
    assert rows[long["id"]]["end_fade"] == 0 and rows[clip["id"]]["end_fade"] == 0.6
    plan = {c["path"].rsplit("/", 1)[-1]: c for c in xv.clip_render_plan(p, 0.0, comp["end"])}
    assert plan["yc_long.mp4"]["end_fade"] == 0 and plan["yc_short.mp4"]["end_fade"] == 0.6
    for app in APPS:
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "var ef = +c.end_fade || 0, secs = +c.seconds || 0;" in js, app
        assert "if (ef > 0.02 && secs > 0) o = Math.min(o, clamp((secs - (t - (+c.t0) - (+c.lead || 0))) / ef, 0, 1));" in js, app
    print("ok    a clip that ends before its slide does fades out over its last 0.6 s (the preview's number and the "
          "render's filter); a clip that lasts to the cut, a video slide and a drawn screen do not")
    chrome = xv.find_chrome()
    if not shutil.which("ffmpeg") or not chrome:
        print("skip  the fade in a real preview and a real render: no Chrome or no ffmpeg")
        return

    # The preview page: the clip's box is whole while it plays, half way through the fade, then gone.
    page = p.dir / "pages" / "fade_preview.html"
    page.parent.mkdir(parents=True, exist_ok=True)
    clips = xv.preview_clip_payloads(p, comp, lambda rel: (p.dir / rel).as_uri())
    page.write_text(xv.page_html(comp, mode="preview", title="t", clips=clips, words=xv.load_words(p)), encoding="utf-8")

    async def look():
        async with xv._Chrome(*chrome) as ch:
            await ch.open(page, 1.0)
            post = "window.postMessage({xv: 'seek', t: %.3f, playing: false, muted: true}, '*')"
            out = []
            for local in (1.0, 1.7, 2.6):
                await ch.evaluate(post % (t0 + local))
                await asyncio.sleep(0.5)
                await ch.evaluate(post % (t0 + local))
                await asyncio.sleep(0.3)
                out.append(await ch.evaluate("(function(){var v=document.querySelector('#stage video'); if(!v) return 'none';"
                                             "var m=v.parentNode, s=getComputedStyle(m); return s.visibility + ' ' + s.opacity;})()"))
            return out, await ch.evaluate("window.__err || ''")
    seen, err = asyncio.run(look())
    assert not err, err
    vis = [(x.split()[0], float(x.split()[1])) for x in seen]
    assert vis[0] == ("visible", 1.0) and vis[1][0] == "visible" and abs(vis[1][1] - 0.5) < 0.06 and vis[2][1] == 0.0, seen

    # The render: the clip's picture in its spot while it plays, fainter in the fade, the page after it.
    tv.tone(p.dir / "narration.wav", 440, float(p.data["audio_seconds"]))
    rpage = xv.write_page(p, comp, "render", "render.html")
    out = p.dir / "fade.mp4"
    xv.render_video(p, rpage, start=0.0, end=comp["end"], scale=0.25, crf=30, out=out, status=lambda *a, **k: None,
                    cancel=threading.Event(), label="test")
    short = next(c for c in xv.clip_render_plan(p, 0.0, comp["end"]) if c["path"].endswith("yc_short.mp4"))
    px, py, pw, ph = (int(v * 0.25) for v in short["pane"])
    box = (px + pw // 4, py + ph // 4, pw // 2, ph // 2)
    playing, fading, gone, later = (_avg(out, t0 + x, box) for x in (1.0, 1.72, 2.4, 4.0))
    assert playing > gone + 25 and abs(gone - later) < 4, (playing, fading, gone, later)
    assert gone + 6 < fading < playing - 6, (playing, fading, gone)
    print(f"ok    in the preview its box goes 1 → {vis[1][1]:.2f} → 0; in the render its spot goes from the clip "
          f"({playing:.0f}) through the fade ({fading:.0f}) to the page ({gone:.0f}) and stays there ({out})")


def check_demo_names() -> None:
    def named(*labels):
        return [{"label": x} for x in labels]
    f = xv.demo_clip_label
    assert f([], "s22") == "🤖 Demo s22"
    assert f(named("🤖 Demo s22"), "s22") == "🤖 Demo s22.1"
    assert f(named("🤖 Demo s22", "🤖 Demo s22.1"), "s22") == "🤖 Demo s22.2"
    assert f(named("🤖 Demo s22.9"), "s22") == "🤖 Demo s22.10"
    # The doubles told apart with " (1)" count as takes; another slide's clips do not (s2, s220).
    assert f(named("🤖 Demo s20", "🤖 Demo s20 (1)", "🤖 Demo s20 (2)"), "s20") == "🤖 Demo s20.3"
    assert f(named("🤖 Demo s220", "🤖 Demo s2", "Demo s22", "🤖 Demo s22 take"), "s22") == "🤖 Demo s22"
    # A retake: the clip before it is removed and the new one has the next name (still found by its start).
    p = make("Demo names")
    src = p.dir / "rec.mp4"
    tv.ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=1.5", "-c:v", "libx264", "-pix_fmt", "yuv420p", str(src))
    names = []
    for _ in range(3):
        before = list(xv.load_youtube(p.data)["clips"])
        label = xv.demo_clip_label(before, "s02")
        for c in before:
            if c.get("slide") == "s02" and str(c.get("label") or "").startswith(xv.DEMO_CLIP_LABEL):
                xv.yt_delete_clip(p, c["id"])
        clip = xv.yt_add_upload(p, src, label=label)
        xv.yt_assign(p, clip["id"], "s02", known=NARR)
        names.append(clip["label"])
    assert names == ["🤖 Demo s02", "🤖 Demo s02.1", "🤖 Demo s02.2"], names
    assert [c["label"] for c in xv.load_youtube(xv.open_project(p.dir).data)["clips"]] == ["🤖 Demo s02.2"]
    for app in APPS:
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        body = gui[gui.index("def _xv_demo_build("):gui.index("def _xv_demo_state(")]
        assert 'label = _xv.demo_clip_label(before, m["slide"])' in body and 'yt_add_upload(p, Path(m["path"]), label=label)' in body, app
        assert body.index("label = _xv.demo_clip_label(") < body.index("_xv.yt_delete_clip(p, c[\"id\"])"), "named before the old clip goes"
        assert 'label=f"🤖 Demo {m[\'slide\']}"' not in body, app
    print("ok    a demo clip made again has a new name: 🤖 Demo s02, 🤖 Demo s02.1, 🤖 Demo s02.2")


def check_files() -> None:
    for name in ("explainer_video.py", "web_gui.py", "templates/index.html", "static/explainer/runtime.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    both app folders carry the changes")


def main() -> None:
    check_order()
    check_order_route()
    check_any_slide()
    check_demo_names()
    check_end_fade()
    check_files()
    print("PASS  order of video slides, a suggested clip on any slide, a short clip fades out, a demo clip's new name")


if __name__ == "__main__":
    main()
