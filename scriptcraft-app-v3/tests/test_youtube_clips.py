"""YouTube clips for the explainer: times, checks, save, and assignment.

No network, yt-dlp, or ffmpeg process. Download and cut commands are built
and handed to a fake runner.

    python scriptcraft-app-v3/tests/test_youtube_clips.py
"""
from __future__ import annotations

import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
URL = "https://www.youtube.com/watch?v=abcdefghijk"


def load(name: str, app: str):
    path = ROOT / app / "explainer_video.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def check_times(xv) -> None:
    assert xv.parse_timecode("90") == 90
    assert xv.parse_timecode("90.5") == 90.5
    assert xv.parse_timecode(" 1:30 ") == 90
    assert xv.parse_timecode("01:05.25") == 65.25
    assert xv.parse_timecode("1:02:03") == 3723
    assert xv.parse_timecode("01:02:03.5") == 3723.5
    assert xv.parse_timecode("90:00") == 5400
    for bad in ("", "abc", "1:60", "1:60:00", "-3", "1:2:3:4"):
        try:
            xv.parse_timecode(bad)
        except xv.YoutubeError:
            pass
        else:
            raise AssertionError(bad)
    assert xv.validate_clip_range(1, 4.5, 30) == (1, 4.5)
    for start, end, dur in ((5, 5, 30), (6, 2, 30), (-1, 3, 30), (0, 0.1, 30), (0, 31, 30)):
        try:
            xv.validate_clip_range(start, end, dur)
        except xv.YoutubeError as e:
            assert str(e)
        else:
            raise AssertionError((start, end, dur))
    assert "past the video" in _raises(xv, lambda: xv.validate_clip_range(0, 31, 30))
    assert "after the start" in _raises(xv, lambda: xv.validate_clip_range(4, 4, 30))

    # A period typed for the colon: "6.41" next to "6:37" is 6:41 (the reported In 6:37 / Out 6.41).
    r = xv.parse_clip_range
    assert r("6:37", "6.41", 840) == (397, 401) and r("6.37", "6:41", 840) == (397, 401)
    assert r("6.37", "6.41", 840) == (397, 401)              # as seconds they make no clip; as m:ss they do
    assert r("10.25", "20.50", 840) == (10.25, 20.5)          # real seconds stay seconds
    assert r("1:05.25", "70.50", 840) == (65.25, 70.5)        # m:ss would pass the video's end
    assert r(None, "6.41", 840, start=397.0, end=400.0) == (397, 401)
    assert r("6:40", None, 840, start=397.0, end=410.0) == (400, 410)
    err = _raises(xv, lambda: r("6.41", "6.37", 840))
    assert "after the start" in err and "In reads as 0:06 (6.41 s)" in err and "colon" in err, err
    err = _raises(xv, lambda: r("6:41", "6:37", 840))
    assert "In reads as 6:41, Out as 6:37." in err and "colon" not in err, err
    assert "past the video" in _raises(xv, lambda: r("13:59", "14.05", 840))


def _raises(xv, fn) -> str:
    try:
        fn()
    except xv.YoutubeError as e:
        return str(e)
    raise AssertionError("expected YoutubeError")


def check_urls_and_errors(xv) -> None:
    assert xv.youtube_url_problem("") == xv.LINK_HINT and "x.com/name/status" in xv.LINK_HINT
    # Any other public web page (or a video file's own link) is fetched by yt-dlp's page reader.
    for ok in ("https://x.ai/bot", "https://example.com/watch?v=abcdefghijk",
               "https://media.x.ai/v1/website/grokbot_generalrelease_v21_1-b154efb9.mp4"):
        assert xv.youtube_url_problem(ok) is None and xv.video_source(ok) == "web", ok
        assert xv.clean_video_url(ok) == ok
    assert "web page" in xv.LINK_HINT
    for bad in ("ftp://example.com/v.mp4", "notalink", "file:///Users/me/v.mp4"):
        assert "youtube.com" in (xv.youtube_url_problem(bad) or ""), bad
        assert xv.video_source(bad) == "", bad
    # Never this computer or the local network.
    for local in ("http://localhost:8082/api/x", "http://127.0.0.1/v.mp4", "http://10.0.0.1/", "http://192.168.1.4/v",
                  "http://[::1]/v", "http://router.local/v", "http://169.254.169.254/latest", "http://intranet/v"):
        assert "local network" in (xv.youtube_url_problem(local) or ""), local
        assert xv.video_source(local) == "", local
    # An X (Twitter) post with a video.
    for ok in ("https://x.com/bot/status/2121320089920430181/video/1", "https://x.com/bot/status/2121320089920430181",
               "https://twitter.com/some_name/status/2121320089920430181?s=20&t=abc",
               "https://mobile.x.com/bot/status/2121320089920430181/video/2/", "https://x.com/i/web/status/2121320089920430181"):
        assert xv.youtube_url_problem(ok) is None, ok
        assert xv.video_source(ok) == "x", ok
    for bad in ("https://x.com/bot", "https://x.com/bot/status/abc", "https://x.com/home", "https://x.com/i/spaces/1abc"):
        assert "not a post" in (xv.youtube_url_problem(bad) or ""), bad
    assert xv.video_source(URL) == "youtube" and xv.video_source("https://example.com/v") == "web"
    assert xv.clean_video_url("https://twitter.com/some_name/status/2121320089920430181/video/1?s=20&t=abc") \
        == "https://x.com/some_name/status/2121320089920430181/video/1"
    assert xv.clean_video_url(URL) == URL
    assert "signed-in" in xv.classify_ytdlp_error("ERROR: [twitter] 1: NSFW tweet requires authentication. Use --cookies")
    assert "no video" in xv.classify_ytdlp_error("ERROR: [twitter] 2121: No video could be found in this tweet")
    assert "unavailable" in xv.classify_ytdlp_error("ERROR: [twitter] 2121: Requested tweet is unavailable")
    assert "too many requests" in xv.classify_ytdlp_error("ERROR: [twitter] Error(s) while querying API: Rate limit exceeded")
    assert xv.youtube_url_problem("https://youtu.be/short")
    assert xv.youtube_url_problem(URL) is None
    assert xv.youtube_url_problem("https://youtu.be/abcdefghijk") is None
    assert xv.youtube_url_problem("https://www.youtube.com/shorts/abcdefghijk") is None
    assert "private" in xv.classify_ytdlp_error("ERROR: Private video. Sign in if you've been granted access").lower()
    assert "age-restricted" in xv.classify_ytdlp_error("ERROR: Sign in to confirm your age. This video may be inappropriate")
    assert "not a bot" in xv.classify_ytdlp_error("ERROR: Sign in to confirm you're not a bot. Use --cookies-from-browser")
    assert "ffmpeg" in xv.classify_ytdlp_error("ERROR: You have requested merging of multiple formats but ffmpeg is not installed").lower()
    assert "x.com" in xv.classify_ytdlp_error("ERROR: Unsupported URL: https://example.com/v")
    assert "unavailable" in xv.classify_ytdlp_error("ERROR: Video unavailable").lower()
    real = xv.shutil.which
    xv.shutil.which = lambda name: None if name == "ffmpeg" else real(name)
    try:
        message = _raises(xv, xv.require_ffmpeg)
    finally:
        xv.shutil.which = real
    assert "ffmpeg is not installed" in message
    sw, sh, x, y = xv.fit_contain(1080, 1920, 1920, 1080)
    assert sh == 1080 and sw < 1920 and sw % 2 == 0 and x % 2 == 0 and x > 0
    assert xv.fit_contain(1920, 1080, 1920, 1080) == (1920, 1080, 0, 0)


def _runner(fail: str = ""):
    calls = []

    def runner(cmd, stream=False):
        calls.append(list(cmd))
        if "--dump-single-json" in cmd:
            if fail:
                return subprocess.CompletedProcess(cmd, 1, "", fail)
            body = json.dumps({"id": "abcdefghijk", "title": "CC demo", "duration": 20,
                               "width": 1920, "height": 1080, "availability": "public"})
            return subprocess.CompletedProcess(cmd, 0, body, "")
        dest = Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "mp4"))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"fake-mp4")
        return subprocess.CompletedProcess(cmd, 0, "[download] 100.0% of 1.00MiB\n", "")

    return calls, runner


def check_download_commands(xv) -> None:
    calls, runner = _runner()
    dest = Path(tempfile.mkdtemp()) / "yt_demo.mp4"
    info = xv.yt_download(URL, dest, runner=runner)
    assert info["title"] == "CC demo"
    assert info["seconds"] == 20
    assert dest.is_file()
    download = next(c for c in calls if "--merge-output-format" in c)
    assert "mp4" in download
    assert any("height<=1080" in part for part in download)
    assert "--no-playlist" in download
    joined = " ".join(download)
    assert "-f" in download and "bv*" in joined
    assert "local network" in _raises(xv, lambda: xv.yt_download("http://localhost/nope", dest, runner=runner))
    _calls, bad = _runner("ERROR: Private video. Sign in if you've been granted access")
    assert "private" in _raises(xv, lambda: xv.yt_download(URL, dest, runner=bad)).lower()
    _calls, age = _runner("ERROR: Sign in to confirm your age")
    assert "age-restricted" in _raises(xv, lambda: xv.yt_download(URL, dest, runner=age))
    # An X post: same download, its video picked by /video/N; the post's text is the title.
    xpost = "https://x.com/bot/status/2121320089920430181/video/1"
    calls, xrun = _runner()
    real = json.dumps
    xv_dump = {"id": "2121320089920430181", "title": "Grok Bot - One founder can now run\na company https://t.co/AbC123",
               "duration": 31.5, "width": 1280, "height": 720}

    def xrunner(cmd, stream=False):
        if "--dump-single-json" in cmd:
            calls.append(list(cmd))
            return subprocess.CompletedProcess(cmd, 0, real(xv_dump), "")
        return xrun(cmd, stream)
    xdest = Path(tempfile.mkdtemp()) / "yt_x.mp4"
    info = xv.yt_download(xpost, xdest, runner=xrunner)
    assert info["title"] == "Grok Bot - One founder can now run a company" and info["seconds"] == 31.5, info
    assert xdest.is_file() and all(c[-1] == xpost for c in calls), calls


def _cut_runner(calls):
    def run(cmd):
        calls.append(list(cmd))
        Path(cmd[-1]).parent.mkdir(parents=True, exist_ok=True)
        Path(cmd[-1]).write_bytes(b"clip")
        return subprocess.CompletedProcess(cmd, 0, "", "")
    return run


def _project(xv, seconds=30.0):
    folder = Path(tempfile.mkdtemp())
    (folder / "project.json").write_text(json.dumps({
        "title": "Old explainer", "audio_seconds": seconds, "current": 0}), encoding="utf-8")
    project = xv.Project(folder)
    assert "youtube" not in project.data
    assert xv.yt_public(project)["clips"] == []
    assert "youtube" not in json.loads((folder / "project.json").read_text(encoding="utf-8"))
    media = folder / "working" / "media"
    media.mkdir(parents=True)
    (media / "yt_demo.mp4").write_bytes(b"source")
    project.data["youtube"] = {"videos": [{
        "id": "yt_demo", "url": URL, "title": "CC demo", "file": "working/media/yt_demo.mp4",
        "seconds": seconds, "width": 1280, "height": 720, "has_audio": True, "status": "ready"}],
        "clips": []}
    project.save()
    return project


def check_persist_and_assign(xv) -> None:
    project = _project(xv, seconds=120)
    calls = []
    first = xv.yt_add_clip(project, "yt_demo", "1:00", "1:10.5", label="  opening  ", run=_cut_runner(calls))
    assert first["audio"] == "mute"
    assert first["label"] == "opening"
    assert first["start"] == 60 and first["end"] == 70.5
    assert first["slide"] == ""
    cut = calls[0]
    assert cut.index("-i") < cut.index("-ss")
    assert "libx264" in cut
    assert "-c:a" in cut
    assert _raises(xv, lambda: xv.yt_add_clip(project, "yt_demo", "2:00", "1:00", run=_cut_runner([])))
    assert len(xv.load_youtube(project.data)["clips"]) == 1
    second = xv.yt_add_clip(project, "yt_demo", 12, 18, run=_cut_runner([]))
    xv.yt_assign(project, first["id"], "s01", known={"s01", "s02"})
    xv.yt_assign(project, second["id"], "s01", known={"s01", "s02"})
    saved = xv.load_youtube(project.data)
    by_id = {c["id"]: c for c in saved["clips"]}
    assert by_id[first["id"]]["slide"] == ""
    assert by_id[second["id"]]["slide"] == "s01"
    assert "not in this version" in _raises(xv, lambda: xv.yt_assign(project, first["id"], "missing", known={"s01"}))
    xv.yt_set_audio(project, second["id"], "mix")
    assert _raises(xv, lambda: xv.yt_set_audio(project, second["id"], "loud"))
    # Where it plays: framed on the right by default, left, or full screen.
    assert first["place"] == "right" and second["place"] == "right"
    xv.yt_set_place(project, second["id"], "left")
    assert "in a computer or in a laptop" in _raises(xv, lambda: xv.yt_set_place(project, second["id"], "top"))
    assert xv.yt_set_place(project, first["id"], "laptop")["place"] == "laptop"
    for place in ("left-small", "right-small", "center-large", "center-medium",
                  "left-upper", "left-lower", "right-upper", "right-lower",
                  "left-tall", "right-tall"):
        assert xv.yt_set_place(project, first["id"], place)["place"] == place
    panes = xv.clip_panes()
    # Upper / lower: the side's small window in its top or bottom corner, the slide beside it.
    for side in ("left", "right"):
        mid, up, low = panes[side + "-small"], panes[side + "-upper"], panes[side + "-lower"]
        assert up[0] == mid[0] == low[0] and up[2:] == mid[2:] == low[2:], side
        assert up[1] == xv.CLIP_PANE_MARGIN and low[1] + low[3] == 1080 - xv.CLIP_PANE_MARGIN, (up, low)
        assert all(v % 2 == 0 for v in up + low), (up, low)
        assert panes["slide"][side + "-upper"] == panes["slide"][side + "-lower"] == panes["slide"][side + "-small"]
        x, y, w, h = panes["slide"][side + "-upper"]          # the slide does not sit under the clip
        assert x >= up[0] + up[2] or x + w <= up[0], side
    assert set(xv.YT_FRAMED) <= set(panes) and set(panes["slide"]) == set(xv.YT_FRAMED)
    for place in xv.YT_FRAMED:                    # on the stage; landscape spots stay 16:9
        x, y, w, h = panes[place]
        assert x >= 0 and y >= 0 and x + w <= 1920 and y + h <= 1080, place
        if place not in xv.YT_TALL:
            assert abs(w / h - 16 / 9) < 0.01, place
    xv.yt_set_place(project, first["id"], "right")
    assert xv.clip_place({}) == "right" and xv.clip_place({"place": "bogus"}) == "right" and xv.clip_place({"place": "full"}) == "full"
    again = xv.Project(project.dir)
    kept = {c["id"]: c for c in xv.load_youtube(again.data)["clips"]}
    assert kept[second["id"]]["audio"] == "mix"
    assert kept[second["id"]]["slide"] == "s01"
    assert kept[first["id"]]["audio"] == "mute"
    assert kept[second["id"]]["place"] == "left"
    public = xv.yt_public(again)
    assert {c["id"]: c["place"] for c in public["clips"]} == {first["id"]: "right", second["id"]: "left"}
    assert public["timing"] == xv.CLIP_TIMING_NOTE
    assert any(c["id"] == second["id"] and c["slide"] == "s01" for c in public["clips"])
    xv.yt_assign(project, second["id"], "", known={"s01", "s02"})
    assert xv.load_youtube(project.data)["clips"]
    xv.yt_delete_clip(project, first["id"])
    left = xv.load_youtube(xv.Project(project.dir).data)["clips"]
    assert [c["id"] for c in left] == [second["id"]]
    assert not (project.dir / first["file"]).exists()


def check_x_record(xv) -> None:
    """An X post is saved as an X video; the same post pasted again (tracking query or not) is one download."""
    project = _project(xv, seconds=30)
    rec, created = xv.yt_begin_video(project, "https://twitter.com/bot/status/2121320089920430181/video/1?s=20")
    assert created and rec["source"] == "x" and rec["url"] == "https://x.com/bot/status/2121320089920430181/video/1"
    again, created2 = xv.yt_begin_video(project, "https://x.com/bot/status/2121320089920430181/video/1")
    assert again["id"] == rec["id"] and not created2
    pub = [v for v in xv.yt_public(project)["videos"] if v["id"] == rec["id"]]
    assert pub and pub[0]["source"] == "x"


def check_web_page(xv) -> None:
    """A web page that plays a video (https://x.ai/bot): yt-dlp's page reader lists
    the page's <video>s; the first one is downloaded and its length read from the file."""
    page = "https://x.ai/bot"
    dump = xv.ytdlp_dump_cmd(page)
    get = xv.ytdlp_get_cmd(page, Path("v.mp4"))
    for cmd in (dump, get):
        assert cmd[-1] == page and "--playlist-items" in cmd and cmd[cmd.index("--playlist-items") + 1] == "1", cmd
    for cmd in (xv.ytdlp_dump_cmd(URL), xv.ytdlp_get_cmd(URL, Path("v.mp4"))):
        assert "--no-playlist" in cmd and "--playlist-items" not in cmd, cmd
    listed = {"_type": "playlist", "id": "bot", "title": "AI teammates that finish the work | Grok Bot",
              "playlist_count": 2, "requested_entries": [1], "extractor": "generic",
              "entries": [{"id": "bot-1", "title": "AI teammates that finish the work | Grok Bot (1)",
                           "duration": None, "ext": "mp4", "playlist_index": 1}]}
    meta = xv.yt_info_from_dump(listed, web=True)
    assert meta["title"] == "AI teammates that finish the work | Grok Bot" and meta["seconds"] == 0, meta
    assert "2 videos" in meta["note"] and "Copy video address" in meta["note"], meta
    one = dict(listed, playlist_count=1)
    assert "note" not in xv.yt_info_from_dump(one, web=True)
    # A YouTube video still needs its length up front; a page's video gets it from the file.
    assert "length" in _raises(xv, lambda: xv.yt_info_from_dump({"id": "a", "title": "t"}))
    assert xv.yt_info_from_dump({"id": "a", "title": "t"}, web=True)["seconds"] == 0
    assert "No video" in _raises(xv, lambda: xv.yt_info_from_dump({"_type": "playlist", "entries": []}, web=True))
    # Page messages, not YouTube ones.
    c = xv.classify_ytdlp_error
    assert "No video was found on that page" in c("ERROR: Unsupported URL: https://example.com/", "web")
    assert "403" in c("ERROR: unable to download video data: HTTP Error 403: Forbidden", "web")
    assert "404" in c("ERROR: HTTP Error 404: Not Found", "web")
    assert "Couldn't reach" in c("ERROR: Unable to download webpage: <urlopen error [Errno 8] nodename nor servname provided>", "web")
    assert "doesn't look like a video link" in c("ERROR: Unsupported URL: https://example.com/")
    assert "ffmpeg is not installed" in c("ERROR: ffmpeg not found. Please install", "web")

    # The download: page details, then the first video; ffprobe gives the length.
    calls: list = []

    def runner(cmd, stream=False):
        calls.append(list(cmd))
        if "--dump-single-json" in cmd:
            return subprocess.CompletedProcess(cmd, 0, json.dumps(listed), "")
        out = Path(cmd[cmd.index("-o") + 1].replace("%(ext)s", "mp4"))
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_bytes(b"page video")
        return subprocess.CompletedProcess(cmd, 0, "[download] 100% of 89.75MiB", "")
    dest = Path(tempfile.mkdtemp()) / "yt_web.mp4"
    real_probe = xv.probe_video
    xv.probe_video = lambda path: {"seconds": 64.2, "w": 1920, "h": 1080, "fps": 30.0, "audio": True}
    try:
        info = xv.yt_download(page, dest, runner=runner)
    finally:
        xv.probe_video = real_probe
    assert dest.is_file() and info["seconds"] == 64.2 and info["height"] == 1080 and info["has_audio"], info
    assert info["title"] == "AI teammates that finish the work | Grok Bot" and "2 videos" in info["note"], info
    assert all(cmd[-1] == page and "--playlist-items" in cmd for cmd in calls), calls
    # No readable video in the file: refused, not saved with no length.
    xv.probe_video = lambda path: None
    try:
        err = _raises(xv, lambda: xv.yt_download(page, Path(tempfile.mkdtemp()) / "yt_bad.mp4", runner=runner))
    finally:
        xv.probe_video = real_probe
    assert "not a video" in err, err

    # Saved as a web video with its note; the Clips tab shows both.
    project = _project(xv, seconds=30)
    rec, created = xv.yt_begin_video(project, page)
    assert created and rec["source"] == "web" and rec["url"] == page
    xv.yt_finish_video(project, rec["id"], info)
    pub = next(v for v in xv.yt_public(project)["videos"] if v["id"] == rec["id"])
    assert pub["source"] == "web" and "2 videos" in pub["note"] and pub["seconds"] == 64.2, pub


def check_panes(xv) -> None:
    """Two 16:9 panes side by side, even numbers, inside the stage, mirrored."""
    panes = xv.clip_panes()
    L, R = panes["left"], panes["right"]
    assert L[1:] == R[1:] and all(v % 2 == 0 for v in L + R), panes
    assert L[0] == xv.CLIP_PANE_MARGIN and R[0] + R[2] == xv.STAGE_W - xv.CLIP_PANE_MARGIN
    assert R[0] - (L[0] + L[2]) == xv.CLIP_PANE_GAP and abs(L[2] / L[3] - 16 / 9) < 0.01
    assert L[1] + L[3] / 2 == xv.STAGE_H / 2 and L[2] > 0.45 * xv.STAGE_W
    # Framed on the right at 4K (x2): fitted inside the pane, rounded, laid at the pane.
    framed = {"path": "c.mp4", "seconds": 4, "show": 4, "offset": 2, "src_skip": 0, "w": 1280, "h": 720,
              "place": "right", "pane": R}
    g = xv.build_overlay_cmd(Path("base.mp4"), Path("out.mp4"), [framed], 3840, 2160)
    g = g[g.index("-filter_complex") + 1]
    assert f"pad={R[2] * 2}:{R[3] * 2}:" in g and f"overlay={R[0] * 2}:{R[1] * 2}:" in g, g
    assert "alphamerge" in g and "geq=lum=" in g and "format=yuva420p" in g and f"clip({xv.CLIP_PANE_RADIUS * 2}+0.5-" in g
    # A 4:3 recording is letterboxed inside the pane, not stretched.
    sw, sh, x, y = xv.fit_contain(1024, 768, R[2], R[3])
    assert sh == R[3] and sw < R[2] and x > 0 and y == 0
    # On a device's screen: fitted into the screen, its own corner radius.
    sx, sy, sw, sh = xv.PIP_FRAME_GEOM["laptop"]["screen"]
    dev = dict(framed, place="laptop", pane=[sx, sy, sw, sh], radius=xv.SCREEN_RADIUS)
    g3 = xv.build_overlay_cmd(Path("base.mp4"), Path("out.mp4"), [dev], 3840, 2160)
    g3 = g3[g3.index("-filter_complex") + 1]
    assert f"pad={sw * 2}:{sh * 2}:" in g3 and f"overlay={sx * 2}:{sy * 2}:" in g3 and f"clip({xv.SCREEN_RADIUS * 2}+0.5-" in g3, g3
    full = dict(framed, place="full", pane=None)
    g2 = xv.build_overlay_cmd(Path("base.mp4"), Path("out.mp4"), [full], 1920, 1080)
    g2 = g2[g2.index("-filter_complex") + 1]
    assert "alphamerge" not in g2 and "overlay=0:0:" in g2 and "pad=1920:1080" in g2
    # Zoom off is the same chain. Zoom in crops inside the pane; the pad stays the pane.
    assert "crop=" not in g
    zoomed = dict(framed, zoom=1.5, focus=(0.5, 0.5))
    gz = xv.build_overlay_cmd(Path("base.mp4"), Path("out.mp4"), [zoomed], 3840, 2160)
    gz = gz[gz.index("-filter_complex") + 1]
    lay = xv.clip_zoom_layout(1280, 720, R[2] * 2, R[3] * 2, 1.5, (0.5, 0.5))
    assert lay["pad"][0] == R[2] * 2 and lay["pad"][1] == R[3] * 2, lay
    assert lay["scale"][0] > R[2] * 2 and lay["crop"] is not None, lay
    assert f"scale={lay['scale'][0]}:{lay['scale'][1]}" in gz and "crop=%d:%d:%d:%d" % lay["crop"] in gz, gz
    assert f"pad={R[2] * 2}:{R[3] * 2}:" in gz and f"overlay={R[0] * 2}:{R[1] * 2}:" in gz, gz
    off = dict(framed)          # an old plan item, no zoom key
    g_off = xv.build_overlay_cmd(Path("base.mp4"), Path("out.mp4"), [off], 3840, 2160)
    g_one = xv.build_overlay_cmd(Path("base.mp4"), Path("out.mp4"), [dict(framed, zoom=1, focus=(0.5, 0.5))], 3840, 2160)
    assert g_off[g_off.index("-filter_complex") + 1] == g_one[g_one.index("-filter_complex") + 1] == g


def check_graphs(xv) -> None:
    short = {"path": "c.mp4", "seconds": 2, "show": 5, "offset": 1, "src_skip": 0, "w": 1920, "h": 1080}
    cmd = xv.build_overlay_cmd(Path("base.mp4"), Path("out.mp4"), [short], 1920, 1080)
    graph = cmd[cmd.index("-filter_complex") + 1]
    assert "tpad=stop_mode=clone" in graph
    assert "scale=1920:1080" in graph
    assert "pad=1920:1080" in graph
    long = {"path": "c.mp4", "seconds": 8, "show": 3, "offset": 0, "src_skip": 0, "w": 1920, "h": 1080}
    graph2 = xv.build_overlay_cmd(Path("base.mp4"), Path("out.mp4"), [long], 1920, 1080)
    graph2 = graph2[graph2.index("-filter_complex") + 1]
    assert "tpad=stop_mode=clone" not in graph2
    assert "trim=duration=3.000" in graph2
    plain = xv.build_mux_cmd(Path("v.mp4"), Path("n.wav"), Path("o.mp4"), 0, 10, [])
    assert plain[plain.index("-map") + 1] == "0:v:0"
    assert "1:a:0" in plain
    assert "sidechaincompress" not in " ".join(plain)
    mix = {"path": "c.mp4", "audio": "mix", "offset": 1, "show": 3, "seconds": 3, "src_skip": 0}
    mixed = " ".join(xv.build_mux_cmd(Path("v.mp4"), Path("n.wav"), Path("o.mp4"), 4, 10, [mix]))
    assert "sidechaincompress" in mixed
    only = {"path": "c.mp4", "audio": "clip", "offset": 1, "show": 3, "seconds": 3, "src_skip": 0}
    replaced = " ".join(xv.build_mux_cmd(Path("v.mp4"), Path("n.wav"), Path("o.mp4"), 0, 10, [only]))
    assert "volume=0" in replaced
    assert "sidechaincompress" not in replaced
    muted = {"path": "c.mp4", "audio": "mute", "offset": 1, "show": 3, "seconds": 3, "src_skip": 0}
    same = xv.build_mux_cmd(Path("v.mp4"), Path("n.wav"), Path("o.mp4"), 0, 10, [muted])
    assert "sidechaincompress" not in " ".join(same)
    assert "1:a:0" in same


def check_page(xv) -> None:
    words, t = [], 0.0
    for word in "Markets moved by more than anyone expected today".split():
        words.append({"text": word, "start": round(t, 3), "end": round(t + 0.3, 3)})
        t += 0.4
    timeline = xv.Timeline(words, t + 2)
    raw = ('<section id="s01" data-at="Markets moved" data-kind="slide"><h1 class="h1">Markets</h1></section>')
    comp = xv.compile_composition(raw, timeline, duration=t + 2, plan={}, logos={}, values={}, logo_choices={})
    bare = json.loads(xv.page_html(comp).split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0])
    assert bare["clips"] == []
    html = xv.page_html(comp, clips=[{
        "id": "yc_1", "slide": "s01", "src": "/api/explainer/p/file?path=working/media/yc_1.mp4",
        "audio": "mute", "seconds": 4, "t0": 0, "t1": 5, "label": "Demo"}],
        media_origin="http://127.0.0.1:5000")
    cfg = json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0])
    assert cfg["clips"][0]["audio"] == "mute"
    assert cfg["clips"][0]["slide"] == "s01"
    assert "media-src 'self' http://127.0.0.1:5000" in html
    assert "holds its last frame" in html
    assert "object-fit:contain" in html


def check_ui(app: str) -> None:
    html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
    assert 'data-pane="clips"' in html
    assert 'id="xvYtUrl"' in html
    assert "holds the last frame" in html
    assert "an X post with a video" in html and "https://x.com/name/status/" in html and "v.source === 'x' ? '𝕏 '" in html
    assert "a web page that plays one" in html and "v.source === 'web' ? '🌐 '" in html and "if (v.note) h +=" in html
    assert "xvClipAssign" in html
    assert "window._xv = _xv" in html
    # Sound per clip: mute (narration only), under the narration, or clip sound only.
    assert "['mute', '🔇'" in html and "['mix', '🔉'" in html and "['clip', '🔊'" in html
    assert "['left-tall', '◀ Left half tall']" in html and "['right-tall', '▶ Right half tall']" in html
    # 🔍 Zoom is a slider (2026-12-08), 0.5× to 3.5× by hundredths, with a − and a + (0.05× each) beside it.
    assert "function _xvClipZoomSelect(cur, running, slideId)" in html and 'type="range" class="xv-zoomrange"' in html
    for needle in ("const _XV_ZOOM_MIN = 0.5, _XV_ZOOM_MAX = 3.5, _XV_ZOOM_NUDGE = 0.05;",
                   "step(-1, '−', 'Zoom out a little (0.05×): the picture is smaller in its spot, so more of it shows')",
                   "step(1, '+', 'Zoom in a little (0.05×)')",
                   # It is on the scene's own row for any clip there (a slide's clip, a video slide's clip), and in 📐 Arrange.
                   "const zoomCells = zclip ? _xvClipZoomSelect(zclip, running, m.id) + (vs0 ? '' : _xvClipSoundCell(zclip, running)) : '';",
                   "_xvArrangeCell(m, running) + _xvInsertCells(m, running) + zoomCells",
                   "_xvClipSelect(m.id, running), zoomCells, _xvClipSceneCell(m, running)",
                   "#explainerModal .xv-sctl .xv-zoomcell { grid-column:span 2; }",
                   # A new zoom or focus shows at once: the preview is told (no reload), except for a recorded
                   # page with highlighted passages, whose zoom is part of what makes the preview load again.
                   "...(_xvZoomLiveOK(c) ? ['live'] : [+c.zoom || 1, (c.focus || []).join(',')])]);",
                   "} else _xvZoomSync(s);"):
        assert needle in html, needle
    assert "async function xvYtZoom(" in html and "action: 'zoom'" in html
    assert "async function xvYtFocus(" in html and "◎ Focus" in html
    # Placement is chosen on the slide row, next to the presenter, not in the Clips tab.
    assert "function _xvClipPlaceSelect(" in html and "['right', '▶ Right half']" in html and "['full', '⛶ Full screen']" in html
    for place in ("left-small", "right-small", "center-large", "center-medium",
                  "left-upper", "left-lower", "right-upper", "right-lower"):
        assert "['" + place + "', " in html, place
    assert "'◤ Left, upper'" in html and "'▸ Right, middle'" in html and "'◢ Right, lower'" in html
    assert "Pick a clip first" in html                       # the spot menu shows beside the Clip menu before a pick
    assert "['monitor', '🖥️ Computer screen']" in html and "['laptop', '💻 Laptop']" in html
    assert 'class="xv-sctl"' in html and "ctlRow(m)" in html
    # Your own video, one group per video with its clips under it, a spinner while a clip is cut.
    assert "function xvVidUpload(" in html and "_xvApi('/video')" in html and "xhr.upload.onprogress" in html
    assert "function _xvVideoGroup(" in html and "✂️ Create clip" in html and "💾 Update clip" in html and "➕ New clip" in html and "function xvClipTrim(" in html
    assert "'Cutting ' + _xvFmtD(e.a)" in html and 'class="xv-spin"' in html
    assert ">Whole video</button>" not in html and "Set start here" not in html
    assert html.count("<summary>Exact time</summary>") == 1
    assert "_xvStatus('');            // an earlier clip error" in html
    # Clip errors show under the video group that was clicked.
    assert 'id="xvYtMsg"' in html and "'xvYtMsg-' + where" in html and "_xvYtMsg('❌ '" in html and "Clip added below" in html
    # Script video cues show on the slide row and in the Clips tab.
    assert "🎬 Video cue: " in html and "Video cues from the script" in html
    # A cue slide's Clip menu offers No clip next to Needs a clip…, and No clip sticks.
    sel = html[html.index("function _xvClipSelect("):html.index("function _xvClipPlaceSelect(")]
    assert "🎬 Needs a clip…</option><option value=\"none\"" in sel and "c.status === 'none'" in sel
    assign = html[html.index("async function xvClipAssign("):html.index("const _XV_AUDIO")]
    assert "clipId === 'none'" in assign and "action: 'no_clip', slide: slideId, on: true" in assign
    assert "action: 'no_clip', slide: slideId, on: false" in assign
    assert "c.status !== 'placeholder')" not in html.replace("c.video === id && c.status !== 'placeholder')", "")
    assert "To skip one, pick No clip there." in html
    # A clip row has a labelled Delete that asks first; removing a whole video asks too.
    assert "async function xvClipDelete(" in html and "🗑️ Delete</button>" in html
    for fn in ("async function xvClipDelete(", "async function xvYtRemoveVideo("):
        body = html[html.index(fn):html.index(fn) + 1200]
        assert "if (!confirm(" in body, fn
    assert 'title="Delete this clip"' not in html             # the old unlabelled clip ✕ is gone
    # Any running job keeps the page polling, however it was started. The look
    # test once started a job without a poll: the page showed it running
    # forever and every clip button stayed disabled.
    state = html[html.index("function _xvRenderState(prev)"):]
    state = state[:state.index("_xvRenderClips();")]
    assert "if ((running || fetching) && _xv.pid && !_xv.poll) _xv.poll = setInterval(xvRefresh, 2000);" in state
    assert "The clip buttons are paused while" in html
    assert "Still cutting the last clip" in html              # a click while a cut runs says so, not nothing
    js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    assert "holds its last frame" in js
    assert "object-fit:contain" in js
    assert "function applyClipZoom(" in js and "scale(' + z + ')'" in js
    assert "shown.audio === 'clip'" in js and "c.audio === 'mute'" in js
    gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
    assert 'elif action == "zoom":' in gui and "yt_set_zoom" in gui
    assert '"/api/explainer/<pid>/youtube"' in gui
    assert '"working"' in gui
    assert "yt_add_clip" in gui
    assert 'elif action == "no_clip":' in gui and "_xv.yt_no_clip(p, " in gui
    req = (ROOT / app / "requirements.txt").read_text(encoding="utf-8")
    assert "yt-dlp" in req


def check_tall_spots_and_zoom(xv) -> None:
    """Tall halves share a half's column and are portrait. Zoom off matches
    the old letterbox. Zoom in crops, and the spot's output size stays put.
    A saved clip with no zoom key still loads as off."""
    panes = xv.clip_panes()
    # Existing spots, locked to the geometry they had before the tall halves.
    expected = {
        "left": [56, 292, 884, 496], "right": [980, 292, 884, 496],
        "left-small": [56, 360, 640, 360], "right-small": [1224, 360, 640, 360],
        "center-large": [192, 108, 1536, 864], "center-medium": [384, 216, 1152, 648],
        "left-upper": [56, 56, 640, 360], "left-lower": [56, 664, 640, 360],
        "right-upper": [1224, 56, 640, 360], "right-lower": [1224, 664, 640, 360],
    }
    for name, box in expected.items():
        assert panes[name] == box, (name, panes[name])
    assert panes["slide"]["left"] == expected["right"] and panes["slide"]["right"] == expected["left"]
    assert panes["slide"]["center-large"] is None and panes["slide"]["center-medium"] is None
    left, right = panes["left-tall"], panes["right-tall"]
    assert left[0] == expected["left"][0] and left[2] == expected["left"][2], left
    assert right[0] == expected["right"][0] and right[2] == expected["right"][2], right
    assert left[1] == right[1] == xv.CLIP_PANE_MARGIN
    assert left[3] == right[3] and left[1] + left[3] == xv.STAGE_H - xv.CLIP_PANE_MARGIN
    assert left[3] > expected["left"][3] * 1.7 and left[3] > left[2], left     # portrait, much taller
    assert abs(left[2] / left[3] - right[2] / right[3]) < 1e-9
    assert all(v % 2 == 0 for v in left + right)
    # The slide text stays in the other half, the same box a normal half uses.
    assert panes["slide"]["left-tall"] == expected["right"]
    assert panes["slide"]["right-tall"] == expected["left"]

    def overlaps(a, b):
        return not (a[0] + a[2] <= b[0] or b[0] + b[2] <= a[0] or a[1] + a[3] <= b[1] or b[1] + b[3] <= a[1])
    assert not overlaps(left, panes["slide"]["left-tall"])
    assert not overlaps(right, panes["slide"]["right-tall"])

    sw, sh, x, y = xv.fit_contain(1280, 720, 884, 496)
    off = xv.clip_zoom_layout(1280, 720, 884, 496)
    off1 = xv.clip_zoom_layout(1280, 720, 884, 496, zoom=1, focus=(0.2, 0.8))
    assert off["crop"] is None and off1["crop"] is None
    assert off["scale"] == off1["scale"] == (sw, sh)
    assert off["pad"] == off1["pad"] == (884, 496, x, y)
    assert xv.clip_fit_filter(1280, 720, 884, 496) == xv.clip_fit_filter(1280, 720, 884, 496, 1, (0.5, 0.5))
    assert "crop=" not in xv.clip_fit_filter(1920, 1080, 1920, 1080)

    full = xv.clip_zoom_layout(1920, 1080, 1920, 1080, xv.ZOOM_IN, (0.5, 0.5))
    assert full["pad"][:2] == (1920, 1080) and full["crop"][:2] == (1920, 1080), full
    assert full["scale"] == (2880, 1620) and full["crop"] == (1920, 1080, 480, 270), full
    filt = xv.clip_fit_filter(1920, 1080, 1920, 1080, 1.5, (0.5, 0.5))
    assert "scale=2880:1620:flags=lanczos" in filt and "crop=1920:1080:480:270" in filt and "pad=1920:1080:0:0:black" in filt
    # A left anchor keeps the left of the picture; the spot is still 1920x1080.
    anchored = xv.clip_zoom_layout(1920, 1080, 1920, 1080, 1.5, (0.0, 0.5))
    assert anchored["crop"][2] < full["crop"][2] and anchored["pad"][:2] == (1920, 1080), anchored
    # A 16:9 recording in a tall spot: zoom grows it, the pad stays the tall box.
    tall = panes["left-tall"]
    contain = xv.clip_zoom_layout(1280, 720, tall[2], tall[3], 1)
    closer = xv.clip_zoom_layout(1280, 720, tall[2], tall[3], 1.5, (0.5, 0.5))
    assert contain["crop"] is None and closer["crop"] is not None
    assert closer["scale"][0] > contain["scale"][0] and closer["pad"][0] == tall[2] and closer["pad"][1] == tall[3]

    project = _project(xv, seconds=30)
    project.data["youtube"]["clips"] = [{
        "id": "yc_old", "video": "yt_demo", "label": "old", "start": 0, "end": 4,
        "file": "working/media/yc_old.mp4", "seconds": 4, "width": 1280, "height": 720,
        "has_audio": True, "audio": "mute", "place": "left", "slide": "s01", "status": "ready",
    }]
    project.save()
    raw = json.loads((project.dir / "project.json").read_text(encoding="utf-8"))
    assert "zoom" not in raw["youtube"]["clips"][0] and "focus" not in raw["youtube"]["clips"][0]
    again = xv.Project(project.dir)
    pub = xv.yt_public(again)["clips"][0]
    assert pub["place"] == "left" and pub["zoom"] == 1 and pub["focus"] == [0.5, 0.5], pub
    assert "zoom" not in json.loads((project.dir / "project.json").read_text(encoding="utf-8"))["youtube"]["clips"][0]
    assert xv.clip_zoom_level({}) == 1 and xv.clip_focus({}) == (0.5, 0.5)
    assert xv.clip_zoom_level({"zoom": "nope"}) == 1 and xv.clip_focus({"focus": "center"}) == (0.5, 0.5)
    saved = xv.yt_set_zoom(again, "yc_old", zoom=1.5)
    assert saved["zoom"] == 1.5 and saved["place"] == "left"
    kept = xv.load_youtube(xv.Project(project.dir).data)["clips"][0]
    assert kept["zoom"] == 1.5 and kept["place"] == "left" and "focus" not in kept
    xv.yt_set_zoom(again, "yc_old", focus=[0.25, 0.5])
    kept = xv.load_youtube(xv.Project(project.dir).data)["clips"][0]
    assert kept["zoom"] == 1.5 and kept["focus"] == [0.25, 0.5] and kept["place"] == "left"
    assert xv.yt_set_zoom(again, "yc_old", zoom="off")["zoom"] == 1
    assert "1 is off" in _raises(xv, lambda: xv.yt_set_zoom(again, "yc_old", zoom=4))
    # Out as well as in (user, 2026-12-04: "allow me to zoom in or out of any clip after being added to the
    # scene"): below 1, down to ZOOM_MIN, the picture is smaller in its spot.
    assert xv.ZOOM_MIN == 0.5 and xv.yt_set_zoom(again, "yc_old", zoom=0.8)["zoom"] == 0.8
    # In to 3.5 (user, 2026-12-04: "allow me to zoom into the clip 3 and 3.5 times"); a web page's own zoom keeps its old limit.
    assert xv.ZOOM_MAX == 3.5 and xv.AUTO_ZOOM_MAX == 3.0 and xv.yt_set_zoom(again, "yc_old", zoom=3.5)["zoom"] == 3.5
    assert xv.clip_zoom_level({"zoom": 0.8}) == 0.8 and xv.clip_zoom_level({"zoom": 0.2}) == 0.5 and xv.clip_zoom_level({"zoom": 0}) == 1
    assert "1 is off" in _raises(xv, lambda: xv.yt_set_zoom(again, "yc_old", zoom=0.3))
    # In a spot that shows the clip whole: the whole picture, smaller, in the middle; nothing is cropped.
    out = xv.clip_zoom_layout(1920, 1080, 960, 540, 0.5)
    assert out["zoom"] == 0.5 and out["scale"] == (480, 270) and out["crop"] is None, out
    assert out["pad"][:2] == (960, 540) and abs(out["pad"][2] - 240) <= 2 and abs(out["pad"][3] - 135) <= 2, out
    assert xv.clip_fit_filter(1920, 1080, 960, 540, 0.5).startswith("scale=480:270") and "crop=" not in xv.clip_fit_filter(1920, 1080, 960, 540, 0.5)
    # In a spot the clip covers (a tall one): more of the picture shows, the spot's dark above and below it.
    tall_out = xv.clip_zoom_layout(1920, 1080, 480, 1080, 0.8, (0.5, 0.5), fill=True)
    cover = xv.clip_zoom_layout(1920, 1080, 480, 1080, 1, (0.5, 0.5), fill=True)
    assert cover["scale"] == (1920, 1080) and tall_out["scale"] == (1536, 864), (cover["scale"], tall_out["scale"])
    assert tall_out["pad"] == (480, 1080, 0, 108) and tall_out["crop"][:2] == (480, 864), tall_out
    assert tall_out["crop"][0] / tall_out["scale"][0] > cover["crop"][0] / cover["scale"][0], "more of the picture's width shows"
    # A recorded web page keeps its own zoom to its text only while the zoom is off: by hand, in or out, it is by hand.
    auto = {"col": [0.3, 0.7], "bg": "#ffffff"}
    assert xv.clip_zoom_layout(1920, 1080, 960, 1080, 1, fill=True, auto=auto)["auto"] is True
    assert xv.clip_zoom_layout(1920, 1080, 960, 1080, 0.8, fill=True, auto=auto)["auto"] is False
    xv.yt_set_zoom(again, "yc_old", zoom="off")
    assert "no longer" in _raises(xv, lambda: xv.yt_set_zoom(again, "missing", zoom=1.5))


def check_video_cues(xv) -> None:
    """A [VIDEO CLIP / RESOLVE] note in the script becomes a Demo video slot on
    the slide where the words after it are spoken. It is never spoken itself."""
    script = (
        "FINAL HOOK:\nHost:\nYour AI tool can write a flyer.\n____\n"
        "Heading: Chapter 1 - Copilot drafts fast\nHost:\n[PRODUCTION BEGIN]\n"
        "[GROK IMAGINE / RESOLVE] a laptop\n"
        "[VIDEO CLIP / RESOLVE] Screen demo: pasting the list into Copilot, about 12 seconds\n"
        "[PRODUCTION END]\nWatch what happens when I paste the list in. It sorts the names.\n"
        "=== SUPPORTING RESEARCH ===\n")
    cues = xv.script_video_cues(script)
    assert cues == [{"note": "Screen demo: pasting the list into Copilot, about 12 seconds",
                     "after": "Watch what happens when I paste the list"}], cues
    project = _project(xv, seconds=20)
    (project.dir / "script.txt").write_text(script, encoding="utf-8")
    spoken = "Your AI tool can write a flyer. Watch what happens when I paste the list in. It sorts the names."
    words = [{"text": w, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, w in enumerate(spoken.split())]
    (project.dir / "words.json").write_text(json.dumps(words), encoding="utf-8")
    slides = [{"id": "s01", "t0": 0, "t1": 3.0, "spoken": "Your AI tool can write a flyer."},
              {"id": "s02", "t0": 3.0, "t1": 10.0, "spoken": "Watch what happens"}]
    assert xv.video_cue_slides(project, slides) == {"s02": cues[0]["note"]}
    assert xv.sync_demo_placeholders(project, slides) == 1
    ph = [c for c in xv.load_youtube(project.data)["clips"] if c.get("status") == "placeholder"]
    assert len(ph) == 1 and ph[0]["slide"] == "s02" and ph[0]["note"].startswith("Screen demo")
    # A second pass adds nothing.
    assert xv.sync_demo_placeholders(project, slides) == 0
    assert [d["slide"] for d in xv.demo_payloads({"slides": slides}, xv.load_youtube(project.data)["clips"], "preview")] == ["s02"]
    assert "s02" in xv.media_ids_of(project.data)

    # "No clip" drops the cue, and it stays dropped: the next sync does not
    # add it back, the preview draws no Demo video frame, and it is saved.
    known = {"s01", "s02"}
    xv.yt_no_clip(project, "s02", known=known)
    mine = [c for c in xv.load_youtube(project.data)["clips"] if c.get("slide") == "s02"]
    assert [c["status"] for c in mine] == [xv.CLIP_NONE] and mine[0]["note"].startswith("Screen demo"), mine
    assert xv.sync_demo_placeholders(project, slides) == 0
    assert xv.no_clip_ids(project.data) == {"s02"}
    assert xv.demo_payloads({"slides": slides}, xv.load_youtube(project.data)["clips"], "preview") == []
    assert "s02" not in xv.media_ids_of(project.data)
    assert xv.no_clip_ids(xv.Project(project.dir).data) == {"s02"}
    assert [c["status"] for c in xv.yt_public(project)["clips"]] == [xv.CLIP_NONE]
    # Picking it twice keeps one mark.
    xv.yt_no_clip(project, "s02", known=known)
    assert len(xv.load_youtube(project.data)["clips"]) == 1
    # "Needs a clip…" undoes it: the cue comes back on the next sync.
    xv.yt_no_clip(project, "s02", on=False, known=known)
    assert xv.no_clip_ids(project.data) == set()
    assert xv.sync_demo_placeholders(project, slides) == 1
    # No clip takes a real clip off the slide; picking a clip clears No clip.
    clip = xv.yt_add_clip(project, "yt_demo", 1, 4, run=_cut_runner([]))
    xv.yt_assign(project, clip["id"], "s02", known=known)
    assert [c["status"] for c in xv.load_youtube(project.data)["clips"] if c.get("slide") == "s02"] == ["ready"]
    xv.yt_no_clip(project, "s02", known=known)
    by_id = {c["id"]: c for c in xv.load_youtube(project.data)["clips"]}
    assert by_id[clip["id"]]["slide"] == "" and xv.no_clip_ids(project.data) == {"s02"}

    # The words after a note are found on the NARRATION clock. With slides and videos added before a
    # slide, its place on the video's clock is later than its words (user, 2026-12-24: a Demo video frame
    # on a slide 30 scenes early). The slide is found by its own narration span, and a frame left on
    # another slide by the old matching goes.
    late = _project(xv, seconds=40)
    (late.dir / "script.txt").write_text(script, encoding="utf-8")
    (late.dir / "words.json").write_text(json.dumps(words), encoding="utf-8")
    shifted = [{"id": "s01", "t0": 0, "t1": 3.0, "w0": 0.0, "narr_t1": 3.0, "spoken": "Your AI tool can write a flyer."},
               {"id": "vi_aa", "kind": "slide", "insert": True, "t0": 3.0, "t1": 23.0, "spoken": ""},
               {"id": "s02", "t0": 23.0, "t1": 30.0, "w0": 3.0, "narr_t1": 10.0, "spoken": "Watch what happens"}]
    assert xv.video_cue_slides(late, shifted) == {"s02": cues[0]["note"]}
    late.data["youtube"] = {"videos": [], "clips": [
        {"id": "yc_stale", "slide": "s01", "status": "placeholder", "source": "demo", "note": cues[0]["note"], "label": "Demo video"}]}
    assert xv.sync_demo_placeholders(late, shifted) == 1
    assert [c["slide"] for c in xv.load_youtube(late.data)["clips"]] == ["s02"]
    # A slide with a video slide added right after it has its video: no Demo video frame there.
    late.data["inserts"] = [{"id": "vi_bb", "kind": "video", "after": "s02"}]
    assert xv.sync_demo_placeholders(late, shifted) == 0
    assert xv.load_youtube(late.data)["clips"] == []
    xv.yt_assign(project, clip["id"], "s02", known=known)
    assert xv.no_clip_ids(project.data) == set()
    assert [c["id"] for c in xv.load_youtube(project.data)["clips"] if c.get("slide") == "s02"] == [clip["id"]]
    assert "not in this version" in _raises(xv, lambda: xv.yt_no_clip(project, "s09", known=known))


def main() -> None:
    mods = [load("explainer_youtube_" + app.replace("-", "_"), app) for app in APPS]
    for xv in mods:
        check_times(xv)
        check_urls_and_errors(xv)
        check_download_commands(xv)
        check_persist_and_assign(xv)
        check_x_record(xv)
        check_web_page(xv)
        check_graphs(xv)
        check_panes(xv)
        check_tall_spots_and_zoom(xv)
        check_page(xv)
        check_video_cues(xv)
    check_ui(APPS[0])
    check_ui(APPS[1])
    assert mods[0].CLIP_TIMING_NOTE == mods[1].CLIP_TIMING_NOTE
    assert mods[0].YT_FORMAT == mods[1].YT_FORMAT
    print("PASS  youtube clips: times, download command, save, assignment, mute by default")


if __name__ == "__main__":
    main()
