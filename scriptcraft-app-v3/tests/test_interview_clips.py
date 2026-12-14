"""Interview clips (user, 2026-11-29): list moments from recent interviews by
Elon Musk, Dwarkesh Patel, Dario Amodei and Sam Altman that fit the script's
slides, and cut one onto a slide or in as a video slide after it.

No network and no model: YouTube search, transcripts, Claude and yt-dlp are
stand-ins; ffmpeg makes the "downloaded" moment.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_interview_clips.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="iv-settings-")) / "settings.json")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_interviews as xi  # noqa: E402
import explainer_video as xv  # noqa: E402

ROWS = [(0.0, 4.0, "welcome back to the show"), (4.0, 5.0, "so Elon what happens to jobs"),
        (9.0, 6.0, "I think AI will be able to do any job a human can do"), (15.0, 5.0, "within five years probably"),
        (20.0, 6.0, "and the question is what we do with that abundance"), (26.0, 4.0, "it is a good problem to have")]
ROWS_B = [(0.0, 5.0, "today on the podcast"), (5.0, 6.0, "benchmarks are saturating faster than anyone expected"),
          (11.0, 6.0, "so you cannot trust a single score anymore")]


def fake_search(person, q, days):
    assert days == 90
    return {"Elon Musk": [{"id": "elonVID0001", "title": "Elon on AI and jobs", "channel": "Some Show",
                           "published": "2026-11-20T00:00:00Z", "seconds": 3600}],
            "Dwarkesh Patel": [{"id": "dwarkVID001", "title": "Benchmarks and RSI", "channel": "Dwarkesh Patel",
                                "published": "2026-11-24T00:00:00Z", "seconds": 5400},
                               {"id": "elonVID0001", "title": "dup", "channel": "", "published": "", "seconds": 0}]
            }.get(person, [])


def fake_fetch(video_id):
    return [{"start": a, "duration": d, "text": t} for a, d, t in {"elonVID0001": ROWS, "dwarkVID001": ROWS_B}.get(video_id, [])]


class FakeClaude:
    def __init__(self):
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))
        self.seen = ""

    def create(self, **kw):
        assert kw["model"] == "claude-opus-5-5" and kw["output_config"]["format"]["type"] == "json_schema"
        if kw["system"] == xi.PLAN_PROMPT:          # the search plan (no phrases here: the people's own searches only)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"phrases": [], "sources": []}))],
                                   stop_reason="end_turn", usage=SimpleNamespace(input_tokens=0, output_tokens=0))
        self.seen = kw["messages"][0]["content"]
        moments = [
            {"video": "elonVID0001", "start": 8.0, "end": 19.0, "slide": "s02", "speaker": "Elon Musk",
             "quote": "AI will be able to do any job a human can do within five years", "why": "backs the claim"},
            {"video": "dwarkVID001", "start": 4.0, "end": 16.0, "slide": "s01", "speaker": "Dwarkesh Patel",
             "quote": "benchmarks are saturating faster than anyone expected", "why": "the scoreboard"},
            {"video": "elonVID0001", "start": 20.0, "end": 30.0, "slide": "s02", "speaker": "Elon Musk",
             "quote": "robots will replace every doctor next year", "why": "misquote"},          # never said: dropped
            {"video": "elonVID0001", "start": 0.0, "end": 9.0, "slide": "s99", "speaker": "", "quote": "welcome back", "why": ""},
            {"video": "nope", "start": 0, "end": 9, "slide": "s01", "speaker": "", "quote": "x y z", "why": ""},
        ]
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"moments": moments}))],
                               stop_reason="end_turn", stop_details=None,
                               usage=SimpleNamespace(input_tokens=50000, output_tokens=2000))


def check_pieces() -> None:
    q = {x["person"]: x["q"] for x in xi.queries(["Elon Musk", "Dwarkesh Patel", " ", "Lex Fridman Podcast"])}
    assert q == {"Elon Musk": "Elon Musk interview", "Dwarkesh Patel": "Dwarkesh Podcast",
                 "Lex Fridman Podcast": "Lex Fridman Podcast"}, q
    text = xi.condensed(ROWS)
    assert text.startswith("[0:00] welcome back") and "[0:20]" in text, text
    assert xi.quote_found(ROWS, "I think AI will be able to do any job a human can do", 9, 15)
    assert xi.quote_found(ROWS, "AI will be able to do any job a human can do within five years", 8, 19)
    assert not xi.quote_found(ROWS, "robots will replace every doctor next year", 20, 30)
    assert not xi.quote_found(ROWS, "I think AI will be able to do any job", 40, 50), "said, but not at that time"
    cmd = xv.ytdlp_get_cmd("https://www.youtube.com/watch?v=elonVID0001", Path("/tmp/x.mp4"), (12, 30.5))
    i = cmd.index("--download-sections")
    assert cmd[i + 1] == "*12.00-30.50" and "--force-keyframes-at-cuts" in cmd
    assert "--download-sections" not in xv.ytdlp_get_cmd("https://youtu.be/abcdefghijk", Path("/tmp/x.mp4"))
    print("ok    searches, [mm:ss] transcripts, misquotes caught, and only the moment is downloaded")


def check_route() -> None:
    import web_gui
    # No ElevenLabs call from a test: the whole-sentences pass says it was not checked (tests/test_clip_sentences.py
    # covers the pass itself, with a stand-in for Speech-to-Text).
    web_gui._eleven_key = lambda: ""
    import test_video_slides as tv
    root = Path(tempfile.mkdtemp(prefix="iv-gui-"))
    title = "Interview route"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, title)
    fake = FakeClaude()
    web_gui._get_anthropic_client = lambda timeout=None: fake
    web_gui._xv_youtube_search = fake_search

    def big_channels(videos):            # (the channel rule has its own test: test_clip_channel_rule.py)
        for v in videos:
            v["channel_id"] = "UC" + v["id"]
        return {"UC" + v["id"]: {"title": v.get("channel") or "Show", "handle": "", "subs": 2_000_000, "hidden": False}
                for v in videos}
    web_gui._xv_channels_for = big_channels
    xi.fetch_transcript.__defaults__  # (module function patched below keeps its signature)
    real_fetch = xi.fetch_transcript
    xi.fetch_transcript = lambda vid, cache=None, fetcher=None, **kw: real_fetch(vid, cache, fake_fetch, shared=None)
    c = web_gui.app.test_client()

    def post(**body):
        r = c.post(f"/api/explainer/{pid}/interviews", json={"title": title, **body})
        d = r.get_json()
        assert r.status_code == 200 and d["success"], d
        return d
    d = post(action="state")["interviews"]
    assert d["defaults"] == ["Elon Musk", "Dwarkesh Patel", "Dario Amodei", "Sam Altman", "Lex Fridman", "All-In Podcast"] and d["result"] == {}
    assert d["people_suggested"] == d["defaults"]
    post(action="find", people="Elon Musk, Dwarkesh Patel", days=90)
    for _ in range(100):
        d = post(action="state")["interviews"]
        if d["job"]["state"] != "running":
            break
        time.sleep(0.1)
    assert d["job"]["state"] == "done", d["job"]
    res = d["result"]
    assert [v["id"] for v in res["videos"]] == ["elonVID0001", "dwarkVID001"] and all(v["transcript"] for v in res["videos"])
    assert [(m["video"], m["slide"]) for m in res["moments"]] == [("elonVID0001", "s02"), ("dwarkVID001", "s01")], res["moments"]
    m0 = res["moments"][0]
    assert m0["url"] == "https://www.youtube.com/watch?v=elonVID0001&t=8s" and m0["title"] == "Elon on AI and jobs"
    assert res["cost"] == round((50000 * 4 + 2000 * 20) / 1e6, 3)
    assert '<slide id="s01">' in fake.seen and "\nVIDEOS\n" in fake.seen and "[0:" not in fake.seen.split("\nVIDEOS\n")[0]
    assert (p.dir / "working" / "interviews" / "transcripts" / "elonVID0001.json").is_file(), "transcripts cached"

    # Cutting a moment in: only that stretch is downloaded (fake yt-dlp), then on the slide or after it.
    got = []

    def fake_dl(url, dest, *, on_progress=None, video_id="", section=None, runner=None):
        got.append((url, section))
        tv.ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=%.2f" % (section[1] - section[0]),
                  "-f", "lavfi", "-i", "sine=frequency=500:sample_rate=48000:duration=%.2f" % (section[1] - section[0]),
                  "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(dest))
        info = xv.probe_video(dest)
        return {"title": "Elon on AI and jobs", "youtube_id": "elonVID0001", "seconds": info["seconds"],
                "width": info["w"], "height": info["h"], "has_audio": True}
    keep = xv.yt_download
    xv.yt_download = fake_dl
    try:
        first = post(action="clip", video="elonVID0001", start=8.0, end=19.0, slide="s02", mode="slide", place="left",
                     label="Elon Musk: “AI will do any job”")
        assert first["clip_state"] == "started" and first["clip_replaced"] == "", first.get("clip_state")
        # The answer names the moment's own download, so the page shows its progress under the button that was
        # pressed (user, 2026-12-05: "doesn't work right away and if it is thinking I need a wait bar or cursor").
        mine = [v for v in first["youtube"]["videos"] if v["id"] == first["clip_video"]]
        assert len(mine) == 1 and mine[0]["status"] in ("downloading", "ready") and "progress" in mine[0], first.get("clip_video")
        post(action="clip", video="dwarkVID001", start=4.0, end=16.0, slide="s01", mode="after", label="Dwarkesh")
        again = post(action="clip", video="elonVID0001", start=8.0, end=19.0, slide="s02", mode="slide", place="left",
                     label="again")                             # same moment again: no second download
        assert again["clip_state"] in ("downloading", "there", "placed"), again.get("clip_state")
        assert again["clip_video"] == first["clip_video"], "the same moment is the same download"
        gaps, followed = [], 0
        for _ in range(400):
            # The page follows a moment until it is IN the video (2026-12-14: it stopped looking between the
            # download and the cut, and a placed clip showed "Cutting the clip…" for good): a downloaded moment
            # that is not placed yet is marked `placing`, and the mark is gone once it is in.
            qq = xv.open_project(p.dir)
            pub, ins_now = xv.yt_public(qq), xv.inserts_of(qq.data)
            for v in pub["videos"]:
                mine_c = [c2 for c2 in pub["clips"] if c2["video"] == v["id"]]
                in_video = any(c2.get("slide") for c2 in mine_c) or any(x.get("clip") == c2["id"] for c2 in mine_c for x in ins_now)
                if v["status"] == "ready" and not in_video:
                    followed += 1
                    if not v["placing"]:
                        gaps.append(v["id"])
            vids = xv.load_youtube(xv.open_project(p.dir).data)["videos"]
            if len(vids) == 2 and all(v["status"] in ("ready", "error") for v in vids) and \
                    len(xv.load_youtube(xv.open_project(p.dir).data)["clips"]) >= 2:
                break
            time.sleep(0.05)
        time.sleep(0.5)
        assert not gaps, f"a downloaded moment was not marked as being placed: {gaps}"
        assert not any(v["placing"] for v in xv.yt_public(xv.open_project(p.dir))["videos"]), "the placing mark stays on"
    finally:
        xv.yt_download = keep
        xi.fetch_transcript = real_fetch
    q = xv.open_project(p.dir)
    bundle = xv.load_youtube(q.data)
    # (with room around each moment: 8 s before it, as far as the interview's start, and 15 s after it, for the
    # whole-sentences pass; the clip is still the moment itself)
    assert [(u, s) for u, s in got] == [("https://www.youtube.com/watch?v=elonVID0001", (0.0, 34.0)),
                                        ("https://www.youtube.com/watch?v=dwarkVID001", (0.0, 31.0))], got
    assert sorted(v["section"] for v in bundle["videos"]) == [[0.0, 31.0], [0.0, 34.0]]
    assert sorted(v["want"] for v in bundle["videos"]) == [[4.0, 16.0], [8.0, 19.0]]
    on_slide = next(c2 for c2 in bundle["clips"] if c2.get("slide") == "s02")
    assert on_slide["status"] == "ready" and on_slide["place"] == "left" and abs(on_slide["seconds"] - 10.95) < 0.2, on_slide
    ins = xv.inserts_of(q.data)
    assert len(ins) == 1 and ins[0]["after"] == "s01" and ins[0]["sound"] == "clip", ins
    # The same moment once it is downloaded (user, 2026-12-04: "when I select 'put on slide X' it isn't adding
    # it to the slide ... If there is a clip already just replace it"): a click always does what it says.
    # Already where it was asked: said so, nothing doubled.
    d = post(action="clip", video="elonVID0001", start=8.0, end=19.0, slide="s02", mode="slide", place="left", label="Elon")
    assert d["clip_state"] == "there" and len(xv.load_youtube(xv.open_project(p.dir).data)["clips"]) == len(bundle["clips"])
    # Another moment onto a slide that has a clip: it takes that clip's place at once (no download), the
    # other clip stays in the list, and the video slide that plays the same moment keeps its own clip.
    d = post(action="clip", video="dwarkVID001", start=4.0, end=16.0, slide="s02", mode="slide", place="left", label="Dwarkesh")
    assert d["clip_state"] == "placed" and d["clip_replaced"] == on_slide["label"], (d["clip_state"], d["clip_replaced"])
    assert len(got) == 2, "nothing was downloaded again"
    b2 = xv.load_youtube(xv.open_project(p.dir).data)
    now = [c2 for c2 in b2["clips"] if c2.get("slide") == "s02"]
    dwark = next(v["id"] for v in b2["videos"] if v["section"] == [0.0, 31.0])
    assert len(now) == 1 and now[0]["video"] == dwark and now[0]["place"] == "left", now
    assert next(c2 for c2 in b2["clips"] if c2["id"] == on_slide["id"])["slide"] == "", "the clip it replaced is off the slide, still in the list"
    ins2 = xv.inserts_of(xv.open_project(p.dir).data)
    assert len(ins2) == 1 and ins2[0]["clip"] == ins[0]["clip"] and ins2[0]["clip"] != now[0]["id"], "the video slide keeps its own clip"
    # And back: the first moment again takes the slide back, with the clip that was cut before.
    d = post(action="clip", video="elonVID0001", start=8.0, end=19.0, slide="s02", mode="slide", place="left", label="Elon")
    # (the second clip cut from the Dwarkesh moment has the first one's name with a number: user, 2026-12-05,
    # "if there is a clip name that already existing there is a (1), (2) etc put after it")
    assert d["clip_state"] == "placed" and d["clip_replaced"] == "Dwarkesh (1)", d["clip_replaced"]
    assert sorted(c2["label"] for c2 in b2["clips"] if c2["video"] == dwark) == ["Dwarkesh", "Dwarkesh (1)"]
    b3 = xv.load_youtube(xv.open_project(p.dir).data)
    assert [c2["id"] for c2 in b3["clips"] if c2.get("slide") == "s02"] == [on_slide["id"]] and len(b3["clips"]) == len(b2["clips"])
    r = c.post(f"/api/explainer/{pid}/interviews", json={"title": title, "action": "clip", "video": "elonVID0001",
                                                         "start": 1, "end": 5, "slide": "s77"})
    assert r.status_code == 400
    r = c.post(f"/api/explainer/{pid}/interviews", json={"title": title, "action": "clip", "video": "../etc",
                                                         "start": 1, "end": 5, "slide": "s01"})
    assert r.status_code == 400
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert "🔎 Find interview clips" in html and "function xvIvClip(k, mode)" in html
        # The page says what the click did and follows the download, so the slide shows the clip when it is cut.
        for needle in ("r.clip_state === 'placed' ? '✅ In the video now: '", "r.clip_state === 'there'", "r.clip_state === 'downloading'",
                       "It takes the place of “' + r.clip_replaced + '” there.",
                       "if (downloading && !_xv.poll) _xv.poll = setInterval(xvRefresh, 2000);\n                else if (r.clip_state === 'placed') xvRefresh();"):
            assert needle in html, needle
        assert (ROOT / APPS[0] / "web_gui.py").read_bytes() == (ROOT / app / "web_gui.py").read_bytes()
        assert (ROOT / APPS[0] / "explainer_interviews.py").read_bytes() == (ROOT / app / "explainer_interviews.py").read_bytes()
    print("ok    route: find → 2 moments (misquote, unknown slide and video dropped) → cut onto s02 (left, muted) "
          "and in after s01 (with its sound); the same moment is not downloaded twice; a moment put on a slide "
          "that has a clip takes its place at once, and the page says so")


if __name__ == "__main__":
    check_pieces()
    check_route()
    print("PASS  interview clips")
