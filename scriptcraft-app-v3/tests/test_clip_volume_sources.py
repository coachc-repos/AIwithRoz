"""Clips found, downloaded and cut (user, 2026-11-30):
- "I need a way to vary the volume and trim down more if it wasn't trimmed at
  the right spot": a clip's own volume (cut again at that level, or as loud as
  the narration), and an interview moment widened (more before / after) so it
  can be trimmed either way, its clips staying on their words.
- "find and download clips based on the main topics of the script ... if there
  are videos specifically FROM them on youtube grab and trim relevant parts"
  (https://www.youtube.com/@ArtificialAnalysisAI): sources' own channels are
  searched on the script's topic, next to the people's interviews.

No network, no model: YouTube, transcripts, Claude and yt-dlp are stand-ins.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_clip_volume_sources.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="cvs-settings-")) / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="cvs-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import explainer_interviews as xi  # noqa: E402
import test_video_slides as tv  # noqa: E402


def lufs(path: Path) -> float:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True)
    return float(re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)[-1])


def section_video(path: Path, seconds: float, hz: int = 700) -> None:
    tv.ffmpeg("-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=30:duration={seconds:.2f}",
              "-f", "lavfi", "-i", f"sine=frequency={hz}:sample_rate=48000:duration={seconds:.2f}",
              "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(path))


def check_volume() -> None:
    work = Path(tempfile.mkdtemp(prefix="cvs-vol-"))
    p = tv.make_project(work / "proj", "Volume test")
    # A downloaded video and a clip from it.
    src = p.dir / "working" / "media" / "yt_vol.mp4"
    src.parent.mkdir(parents=True, exist_ok=True)
    section_video(src, 6.0)
    with p.lock:
        b = xv.load_youtube(p.data)
        b["videos"].append({"id": "yt_vol", "url": "https://www.youtube.com/watch?v=abcdefghijk", "file": str(src.relative_to(p.dir)),
                            "status": "ready", "seconds": 6.0, "width": 320, "height": 180, "has_audio": True})
        p.data["youtube"] = b
        p.save()
    clip = xv.yt_add_clip(p, "yt_vol", "1", "4", label="Tone")
    f = p.dir / clip["file"]
    base = lufs(f)
    assert "-af" not in xv.cut_clip_cmd(src, f, 1, 4) and xv.clip_volume({"volume_db": 30}) == 12.0
    xv.yt_update_clip(p, clip["id"], volume=-6)
    rec = next(c for c in xv.load_youtube(xv.open_project(p.dir).data)["clips"] if c["id"] == clip["id"])
    assert rec["volume_db"] == -6.0 and abs(lufs(f) - (base - 6)) < 0.6, (base, lufs(f))
    # A trim keeps the volume.
    xv.yt_update_clip(xv.open_project(p.dir), clip["id"], start="1.5", end="4")
    assert abs(lufs(f) - (base - 6)) < 0.6
    # As loud as the narration (-14 LUFS): the tone is louder or quieter, then set to about -14.
    xv.yt_match_volume(xv.open_project(p.dir), clip["id"])
    rec = next(c for c in xv.load_youtube(xv.open_project(p.dir).data)["clips"] if c["id"] == clip["id"])
    assert abs(lufs(f) - xv.BOOKEND_TARGET_LUFS) < 1.2, (rec["volume_db"], lufs(f))
    pub = next(c for c in xv.yt_public(xv.open_project(p.dir))["clips"] if c["id"] == clip["id"])
    assert pub["volume_db"] == rec["volume_db"]
    print(f"ok    a clip's volume: -6 dB cut again ({base:.1f} → {base - 6:.1f} LUFS), kept on a trim, and "
          f"⚖️ Match narration brings it to {lufs(f):.1f} LUFS ({rec['volume_db']:+.1f} dB)")


def check_widen_route() -> None:
    import web_gui
    root = Path(tempfile.mkdtemp(prefix="cvs-gui-"))
    title = "Widen test"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, title)
    url = "https://www.youtube.com/watch?v=abcdefghijk"
    rec, created = xv.yt_begin_section(p, url, 100.0, 108.0, "Moment")
    section_video(p.dir / rec["file"], 8.0)
    xv.yt_finish_video(p, rec["id"], {"title": "Moment", "seconds": 8.0, "width": 320, "height": 180, "has_audio": True})
    clip = xv.yt_add_clip(xv.open_project(p.dir), rec["id"], "1", "6", label="Moment")
    film = p.dir / "working" / "filmstrip" / xv.slug(rec["file"])[:40]
    film.mkdir(parents=True, exist_ok=True)
    (film / "f01.jpg").write_bytes(b"old")
    got = []

    def fake_dl(u, dest, *, on_progress=None, video_id="", section=None, runner=None):
        got.append((u, section))
        section_video(Path(dest), section[1] - section[0], hz=900)
        return {"title": "", "youtube_id": "abcdefghijk", "seconds": section[1] - section[0], "width": 320,
                "height": 180, "has_audio": True}
    keep = xv.yt_download
    xv.yt_download = fake_dl
    c = web_gui.app.test_client()
    try:
        r = c.post(f"/api/explainer/{pid}/youtube", json={"title": title, "action": "widen", "video": rec["id"],
                                                          "before": 5, "after": 3})
        assert r.status_code == 200 and r.get_json()["success"], r.get_json()
        for _ in range(200):
            v = next(x for x in xv.load_youtube(xv.open_project(p.dir).data)["videos"] if x["id"] == rec["id"])
            if v["status"] == "ready" and v.get("widened"):
                break
            time.sleep(0.05)
        # Widening a whole video is refused; a failure keeps the old stretch.
        r = c.post(f"/api/explainer/{pid}/youtube", json={"title": title, "action": "widen", "video": "nope", "before": 5})
        assert r.status_code == 400

        def bad_dl(*a, **k):
            raise RuntimeError("network down")
        xv.yt_download = bad_dl
        r = c.post(f"/api/explainer/{pid}/youtube", json={"title": title, "action": "widen", "video": rec["id"], "after": 5})
        assert r.status_code == 200
        for _ in range(100):
            v2 = next(x for x in xv.load_youtube(xv.open_project(p.dir).data)["videos"] if x["id"] == rec["id"])
            if v2["status"] == "ready" and v2.get("error"):
                break
            time.sleep(0.05)
    finally:
        xv.yt_download = keep
    q = xv.open_project(p.dir)
    v = next(x for x in xv.load_youtube(q.data)["videos"] if x["id"] == rec["id"])
    cl = next(x for x in xv.load_youtube(q.data)["clips"] if x["id"] == clip["id"])
    assert got == [(url, (95.0, 111.0))], got
    assert v["section"] == [95.0, 111.0] and abs(v["seconds"] - 16.0) < 0.2 and "Could not get more" in v["error"], v
    assert (cl["start"], cl["end"]) == (6.0, 11.0), "the clip keeps its words: 5 s were added before it"
    assert abs(xv.probe_video(p.dir / v["file"])["seconds"] - 16.0) < 0.2 and not film.exists(), "new file, fresh filmstrip"
    pub = next(x for x in xv.yt_public(q)["videos"] if x["id"] == rec["id"])
    assert pub["section"] == [95.0, 111.0] and pub["widened"]
    # Volume and level through the route.
    r = c.post(f"/api/explainer/{pid}/youtube", json={"title": title, "action": "volume", "id": clip["id"], "db": 4})
    assert r.status_code == 200 and next(x for x in r.get_json()["youtube"]["clips"] if x["id"] == clip["id"])["volume_db"] == 4.0
    r = c.post(f"/api/explainer/{pid}/youtube", json={"title": title, "action": "volume", "id": clip["id"], "db": "loud"})
    assert r.status_code == 400
    r = c.post(f"/api/explainer/{pid}/youtube", json={"title": title, "action": "level", "id": clip["id"]})
    assert r.status_code == 200, r.get_json()
    print("ok    an interview moment gets 5 s more before and 3 s after (one download of just 95–111 s); its clip "
          "moves by 5 s so it stays on its words; a failed download keeps the old stretch; volume and level by route")


def check_sources() -> None:
    assert xi.suggest_sources({"logos": {"aa": {"name": "Artificial Analysis"}, "x": {"name": "artificial analysis"},
                                         "e": {"name": "Epoch AI"}}}) == ["Artificial Analysis", "Epoch AI"]
    import web_gui
    calls = []

    def fake_data(resource, params):
        calls.append((resource, dict(params)))
        if resource == "channels":
            assert params["forHandle"] == "@ArtificialAnalysisAI"
            return {"items": [{"id": "UCaaaaaaaaaaaaaaaaaaaaaa"}]}
        if resource == "search" and params.get("type") == "channel":
            return {"items": [{"id": {"channelId": "UCbad"}, "snippet": {"channelTitle": "Epic Fails"}},
                              {"id": {"channelId": "UCepochepochepochepochep"}, "snippet": {"channelTitle": "Epoch AI"}}]}
        if resource == "search":
            ch = params["channelId"]
            if params.get("q"):
                return {"items": [{"id": {"videoId": f"{ch[:4]}topic01"}, "snippet": {"title": "How we benchmark &amp; why",
                                                                                     "channelTitle": "Artificial Analysis", "publishedAt": "2026-10-01T00:00:00Z"}}]}
            return {"items": [{"id": {"videoId": f"{ch[:4]}short01"}, "snippet": {"title": "A Short", "channelTitle": "AA"}},
                              {"id": {"videoId": f"{ch[:4]}topic01"}, "snippet": {"title": "dup", "channelTitle": "AA"}},
                              {"id": {"videoId": f"{ch[:4]}late001"}, "snippet": {"title": "Latest", "channelTitle": "AA",
                                                                                   "publishedAt": "2026-11-20T00:00:00Z"}}]}
        if resource == "videos":
            return {"items": [{"id": i, "contentDetails": {"duration": "PT45S" if "short" in i else "PT12M3S"}}
                              for i in params["id"].split(",")]}
        raise AssertionError(resource)
    keep = web_gui._yt_data
    web_gui._yt_data = fake_data
    try:
        vids = web_gui._xv_youtube_channel_videos(xi.channel_ref("https://www.youtube.com/@ArtificialAnalysisAI"),
                                                  "AI benchmarks", 365)
        assert [v["id"] for v in vids] == ["UCaatopic01", "UCaalate001"], vids          # the topic first, no Short, no dup
        assert vids[0]["title"] == "How we benchmark & why" and vids[0]["seconds"] == 723
        topic_call = next(c for r, c in calls if r == "search" and c.get("q"))
        assert topic_call["channelId"] == "UCaaaaaaaaaaaaaaaaaaaaaa" and topic_call["q"] == "AI benchmarks"
        vids = web_gui._xv_youtube_channel_videos(xi.channel_ref("Epoch AI"), "", 365)
        assert vids and vids[0]["id"].startswith("UCep"), "a name finds its channel (the closest title)"
        try:
            web_gui._xv_youtube_channel_videos(xi.channel_ref("Nobody Here"), "", 365)
            raise AssertionError("no channel")
        except RuntimeError as e:
            assert "no YouTube channel found" in str(e)
    finally:
        web_gui._yt_data = keep

    # A find with sources only (no people): the source's videos go to Claude, marked as a source.
    seen = {}

    class FakeClaude:
        def __init__(self):
            self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))

        def create(self, **kw):
            seen["user"] = kw["messages"][0]["content"]
            seen["system"] = kw["system"]
            moments = [{"video": "UCaatopic01", "start": 4.0, "end": 14.0, "slide": "s01", "speaker": "Artificial Analysis",
                        "quote": "we run every model on the same tasks", "why": "the method"}]
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"moments": moments}))],
                                   stop_reason="end_turn", usage=SimpleNamespace(input_tokens=1000, output_tokens=100))

    rows = [{"start": 0.0, "duration": 4.0, "text": "welcome"}, {"start": 4.0, "duration": 6.0, "text": "we run every model on"},
            {"start": 10.0, "duration": 5.0, "text": "the same tasks every week"}]
    work = Path(tempfile.mkdtemp(prefix="cvs-find-"))
    searched = []
    xi.start_find(work, search=lambda person, q, days: searched.append(person) or [], client=FakeClaude(), title="Benchmarks",
                  slides=[{"id": "s01", "spoken": "how the scores are made"}], people=[],
                  fetcher=lambda vid: rows, sources=["https://www.youtube.com/@ArtificialAnalysisAI"], topic="AI benchmarks",
                  channel_search=lambda ref, topic, days: [{"id": "UCaatopic01", "title": "How we benchmark", "channel": "Artificial Analysis",
                                                           "published": "2026-10-01", "seconds": 723}] if topic == "AI benchmarks" and days == 365 else [])
    for _ in range(100):
        st = xi.job_status(work)
        if st and st.get("state") != "running":
            break
        time.sleep(0.05)
    assert st["state"] == "done", st
    res = xi.load_result(work)
    assert searched == [] and res["sources"] == ["@ArtificialAnalysisAI"] and res["topic"] == "AI benchmarks"
    assert res["moments"][0]["video"] == "UCaatopic01" and res["videos"][0]["source"] == "@ArtificialAnalysisAI"
    assert 'source="@ArtificialAnalysisAI"' in seen["user"] and "videos from the sources the script cites" in seen["system"]
    try:
        xi.start_find(work, search=lambda *a: [], client=None, title="t", slides=[], people=[], sources=[],
                      channel_search=lambda *a: [])
        raise AssertionError("nothing to search")
    except xi.InterviewError:
        pass
    print("ok    sources: a channel link, an @handle or a name finds the channel; its videos on the topic come first "
          "(no Shorts); a find with only a source reads its videos and Claude picks their moments")


def check_update_in_place() -> None:
    """User 2026-11-30: "I should be able to just update the existing clip that may be in place on the
    timeline and not have to save a new clip if I trim it." The real dialog, in Chrome."""
    import asyncio
    import threading
    import web_gui
    if not xv.find_chrome():
        print("skip  update in place: no Chrome")
        return
    root = Path(tempfile.mkdtemp(prefix="cvs-upd-"))
    title = "Update in place"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, title)
    rec, _ = xv.yt_begin_section(p, "https://www.youtube.com/watch?v=abcdefghijk", 30.0, 48.0, "Paul Christiano")
    section_video(p.dir / rec["file"], 18.0)
    xv.yt_finish_video(p, rec["id"], {"title": "Paul Christiano", "seconds": 18.0, "width": 320, "height": 180, "has_audio": True})
    clip = xv.yt_add_clip(xv.open_project(p.dir), rec["id"], "0", "17.95", label="Paul Christiano")
    xv.yt_assign(xv.open_project(p.dir), clip["id"], "s02", known={"s01", "s02"})
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            for _ in range(200):
                if await ch.evaluate("document.readyState === 'complete' && typeof _xvRenderClips === 'function'"):
                    break
                await asyncio.sleep(0.1)
            await ch.evaluate(f"""(async () => {{ _xv.pid = {json.dumps(pid)}; _xv.title = {json.dumps(title)};
                document.getElementById('explainerModal').style.display = 'flex';
                _xv.state = await (await fetch('/api/explainer/' + _xv.pid + '?title=' + encodeURIComponent(_xv.title))).json();
                xvTab('clips'); _xvRenderClips(); return true; }})()""", await_promise=True)
            await asyncio.sleep(0.5)
            vid = rec["id"]
            first = json.loads(await ch.evaluate(f"""JSON.stringify({{e: _xvClipEdit({json.dumps(vid)}),
                btns: Array.from(document.querySelectorAll('.xv-vgroup[data-vid="{vid}"] .xv-cut button')).map(b => b.textContent.trim())}})"""))
            # Trim the end to 12.5 s (Exact time), then Update: the same clip, cut again in place.
            await ch.evaluate(f"""(() => {{ const g = document.querySelector('.xv-vgroup[data-vid="{vid}"]');
                const d = g.querySelector('details.xt'); if (d) d.open = true;
                const i = g.querySelector('[data-xb]'); i.value = '0:12.5'; i.dispatchEvent(new Event('change')); }})()""")
            await ch.evaluate(f"xvClipSave({json.dumps(vid)})")
            for _ in range(100):
                if await ch.evaluate(f"(_xvYtClips().find(c => c.id === {json.dumps(clip['id'])}) || {{}}).end === 12.5"):
                    break
                await asyncio.sleep(0.1)
            after = json.loads(await ch.evaluate(f"""JSON.stringify({{clips: _xvYtClips().filter(c => c.video === {json.dumps(vid)}).map(c => [c.id, c.start, c.end, c.slide]),
                e: _xvClipEdit({json.dumps(vid)}), msg: (document.getElementById('xvYtMsg-{vid}') || {{}}).textContent || ''}})"""))
            # ➕ New clip keeps that one and makes another; Cancel then goes back to making new clips.
            await ch.evaluate(f"""(() => {{ const e = _xvClipEdit({json.dumps(vid)}); e.a = 2; e.b = 6; }})()""")
            await ch.evaluate(f"xvClipCreate({json.dumps(vid)})")
            for _ in range(100):
                if await ch.evaluate(f"_xvYtClips().filter(c => c.video === {json.dumps(vid)}).length === 2"):
                    break
                await asyncio.sleep(0.1)
            await asyncio.sleep(0.3)
            made = json.loads(await ch.evaluate(f"JSON.stringify({{e: _xvClipEdit({json.dumps(vid)}), n: _xvYtClips().filter(c => c.video === {json.dumps(vid)}).length}})"))
            await ch.evaluate(f"xvClipCancel({json.dumps(vid)})")
            cancelled = json.loads(await ch.evaluate(f"""JSON.stringify({{e: _xvClipEdit({json.dumps(vid)}),
                btns: Array.from(document.querySelectorAll('.xv-vgroup[data-vid="{vid}"] .xv-cut button')).map(b => b.textContent.trim())}})"""))
            return first, after, made, cancelled
    try:
        first, after, made, cancelled = asyncio.run(go())
    finally:
        srv.shutdown()
    assert first["e"]["editing"] == clip["id"] and first["e"]["a"] == 0 and abs(first["e"]["b"] - 17.95) < 0.01, first
    assert first["btns"][:2] == ["💾 Update clip", "➕ New clip"], first["btns"]
    assert after["clips"] == [[clip["id"], 0, 12.5, "s02"]], after["clips"]         # same clip, still on s02
    assert after["e"]["editing"] == clip["id"] and "updated in place (on s02)" in after["msg"], after
    q = xv.open_project(p.dir)
    assert abs(xv.probe_video(p.dir / next(c for c in xv.load_youtube(q.data)["clips"] if c["id"] == clip["id"])["file"])["seconds"] - 12.5) < 0.1
    assert made["n"] == 2 and made["e"]["editing"] and made["e"]["editing"] != clip["id"], made
    assert cancelled["e"]["editing"] == "" and cancelled["btns"] == ["✂️ Create clip"], cancelled
    print("ok    the markers start on the clip that is on a slide: 💾 Update clip cuts it again in place (same clip, "
          "still on s02, 12.5 s); ➕ New clip makes another; Cancel goes back to making new clips")


def check_ui() -> None:
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ('class="xv-vol"', "xvClipVolume(", "⚖️ Match narration", "action: 'level'",
                       "⏪ 5 s before", "action: 'widen'", 'id="xvIvSources"', 'id="xvIvTopic"', "sources: sources, topic: topic",
                       "c.status, c.volume_db || 0]", "'|' + vol) + '\""):
            assert needle in html, (app, needle)
        for rel in ("explainer_video.py", "explainer_interviews.py", "web_gui.py"):
            assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / app / rel).read_bytes(), (app, rel)
    gui = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    assert "&v={stamp}" in gui, "the preview fetches a clip again after it is cut again"
    print("ok    Clips tab: 🔊 volume and ⚖️ Match narration on each clip; ⏪ ⏩ more of an interview moment; "
          "📺 Sources and 🏷️ Topic in the finder")


if __name__ == "__main__":
    check_volume()
    check_widen_route()
    check_sources()
    check_update_in_place()
    check_ui()
    print("PASS  clip volume, more of a moment, and sources' own channels")
