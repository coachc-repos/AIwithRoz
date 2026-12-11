"""Whose clips the Clips tab offers (user, 2026-12-07): "don't recommended video clips to download
and add to the video explainer from a podcast or youtube channel that is either not directly tied
to the brands mentioned e.g. forrestor or any regular youtuber with less then 1M subscribers".

A video is offered when its channel is a brand's own (a company the script names, like Forrester,
or a source in Sources) or has 1M+ subscribers. The Forrester video's list that day had 12 moments;
8 came from channels like Devin Mathis (42 subscribers) and AIM Network (386K).

1. The rule: a brand's own channel by its name or @handle (not a channel ABOUT the brand), 1M+.
2. A search looks every channel up once, before any transcript is read; each search then gives its
   first videos that pass (a person's top results from small channels no longer crowd out the big).
3. An earlier list is checked once when the tab opens: its other moments stay in the file, not shown.
4. 📥 Read the rest skips them too. The page names what was left out, and why each clip is there.

No network, no model: YouTube, transcripts and Claude are stand-ins.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_clip_channel_rule.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

_TMP = Path(tempfile.mkdtemp(prefix="clip-rule-"))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", str(_TMP / "channel"))
(_TMP / "out").mkdir()
(_TMP / "settings.json").write_text(json.dumps({"output_dir": str(_TMP / "out")}), encoding="utf-8")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_interviews as xi  # noqa: E402
import explainer_video as xv  # noqa: E402

# The channels of the Forrester video's search (2026-12-07), as YouTube gave them.
CHANNELS = {
    "UCdwarkesh": {"title": "Dwarkesh Patel", "handle": "@dwarkeshpatel", "subs": 1_490_000, "hidden": False},
    "UCbytebyte": {"title": "ByteByteGo", "handle": "@bytebytego", "subs": 1_440_000, "hidden": False},
    "UCforrestr": {"title": "Forrester", "handle": "@forrester", "subs": 8_120, "hidden": False},
    "UCcompweek": {"title": "Computer Weekly", "handle": "@computerweekly", "subs": 154, "hidden": False},
    "UCdevinmat": {"title": "Devin Mathis", "handle": "@cortalystai", "subs": 42, "hidden": False},
    "UCaimnetwk": {"title": "AIM Network", "handle": "@aimmediahouse", "subs": 386_000, "hidden": False},
    "UCa16zzzzz": {"title": "a16z", "handle": "@a16z", "subs": 320_000, "hidden": False},
    "UChiddennn": {"title": "Quiet Show", "handle": "@quietshow", "subs": None, "hidden": True},
    "UCcnbcxxxx": {"title": "CNBC", "handle": "@cnbc", "subs": 5_000_000, "hidden": False},
    "UCmine0000": {"title": "Small But Mine", "handle": "@smallbutmine", "subs": 500, "hidden": False},
}
BRANDS = ["Microsoft", "Computer Weekly", "Microsoft 365", "Forrester", "FutureCISO"]


def vid(i: str, ch: str, title: str = "") -> dict:
    return {"id": i, "title": title or i, "channel": CHANNELS[ch]["title"], "channel_id": ch,
            "published": "2026-11-20T00:00:00Z", "seconds": 3600}


def check_rule() -> None:
    assert [xi.fmt_subs(n) for n in (42, 1000, 8_120, 386_000, 1_000_000, 1_490_000, None)] == \
        ["42", "1K", "8.1K", "386K", "1M", "1.49M", "?"]
    own = xi.brand_channel
    assert own(CHANNELS["UCforrestr"], BRANDS) == "Forrester"
    assert own(CHANNELS["UCcompweek"], BRANDS) == "Computer Weekly"
    assert own({"title": "Forrester Research", "handle": "@forresterresearch"}, ["Forrester"]) == "Forrester"
    assert own({"title": "Microsoft Research", "handle": "@msftresearch"}, ["Microsoft"]) == "Microsoft"
    assert own({"title": "Artificial Analysis", "handle": "@ArtificialAnalysisAI"}, ["Artificial Analysis"])
    assert own({"title": "AA", "handle": "@ArtificialAnalysisAI"}, ["@ArtificialAnalysisAI"]) == "@ArtificialAnalysisAI"
    assert own({"title": "Tesla Daily", "handle": "@tesladaily"}, ["Tesla"]) == "", "a channel ABOUT a brand"
    assert own({"title": "Microsoft Tips and Tricks", "handle": "@mstips"}, ["Microsoft"]) == ""
    assert own(CHANNELS["UCdevinmat"], BRANDS) == "" and own({"title": "AI", "handle": "@ai"}, ["AI"]) == ""
    print("ok    a brand's own channel: its name or @handle (Forrester, Forrester Research, @ArtificialAnalysisAI);"
          " not a channel about it (Tesla Daily)")
    verdict = {}
    for cid in CHANNELS:
        v = vid("v_" + cid, cid)
        verdict[CHANNELS[cid]["title"]] = (xi.channel_verdict(v, CHANNELS, BRANDS), v.get("own", ""), v.get("subs"))
    assert verdict["Dwarkesh Patel"] == ("", "", 1_490_000) and verdict["CNBC"][0] == ""
    assert verdict["Forrester"] == ("", "Forrester", 8_120) and verdict["Computer Weekly"][:2] == ("", "Computer Weekly")
    assert verdict["Devin Mathis"][0] == "42 subscribers" and verdict["AIM Network"][0] == "386K subscribers"
    assert verdict["a16z"][0] == "320K subscribers" and verdict["Quiet Show"][0] == "subscribers hidden"
    assert verdict["Small But Mine"][0] == "500 subscribers"
    assert xi.channel_verdict({"id": "x", "channel_id": "UCnobodyyy"}, CHANNELS, BRANDS) == "its channel could not be looked up"
    assert xi.channel_verdict({**vid("t", "UCmine0000"), "typed": True}, CHANNELS, BRANDS) == "", "typed in Sources"
    rows = [xi._left_row({**vid("a", "UCdevinmat"), "subs": 42}, "42 subscribers"),
            xi._left_row({**vid("b", "UCdevinmat"), "subs": 42}, "42 subscribers"),
            xi._left_row({**vid("c", "UCaimnetwk"), "subs": 386_000}, "386K subscribers")]
    assert xi.left_out_text(rows) == "Devin Mathis (42), AIM Network (386K)", xi.left_out_text(rows)
    assert xi.left_out_text(rows, limit=1) == "Devin Mathis (42) and 1 more channel"
    print("ok    offered: a brand's own channel (Forrester, 8.1K), a channel typed in Sources, or 1M+ (Dwarkesh 1.49M);"
          " not: Devin Mathis (42), AIM Network (386K), a16z (320K), hidden counts, unknown channels")


class FakeClaude:
    """The search plan (one cited source) and the moments: one per video it is shown."""

    def __init__(self, sources=("Forrester",)):
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))
        self.sources, self.seen = list(sources), ""

    def create(self, **kw):
        if kw["system"] == xi.PLAN_PROMPT:
            text = json.dumps({"phrases": ["AI code outages"], "sources": self.sources})
        else:
            self.seen = kw["messages"][0]["content"]
            ids = [line.split('"')[1] for line in self.seen.splitlines() if line.startswith("<video id=")]
            text = json.dumps({"moments": [{"video": i, "start": 0.0, "end": 9.0, "slide": "s01", "speaker": "",
                                            "quote": "outages caused by AI written code", "why": "fits"} for i in ids]})
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=100))


def fetcher_for(asked: list):
    def fetcher(video_id):
        asked.append(video_id)
        return [{"start": 0.0, "duration": 9.0, "text": "outages caused by AI written code"}]
    return fetcher


def wait(work: Path) -> dict:
    for _ in range(300):
        st = xi.job_status(work)
        if st and st.get("state") != "running":
            return st
        time.sleep(0.05)
    raise AssertionError("still running")


def lookups(calls: list):
    """The channel lookup: each video's channel (looked up from its id when the search had none)."""
    by_vid = {}

    def channels(videos):
        calls.append([v["id"] for v in videos])
        for v in videos:
            v["channel_id"] = v.get("channel_id") or by_vid.get(v["id"], "")
        return {c: dict(CHANNELS[c]) for c in {v.get("channel_id") for v in videos} if c in CHANNELS}
    return channels, by_vid


def check_find() -> None:
    work = _TMP / "find"
    work.mkdir()
    # A person's search: its first five videos are from small channels, the last three from big ones.
    person = [vid("small01", "UCdevinmat"), vid("small02", "UCaimnetwk"), vid("small03", "UCa16zzzzz"),
              vid("small04", "UChiddennn"), vid("small05", "UCdevinmat"),
              vid("big0001", "UCdwarkesh"), vid("big0002", "UCcnbcxxxx"), vid("big0003", "UCbytebyte")]
    topic = [vid("small06", "UCaimnetwk"), vid("forr001", "UCforrestr"), vid("big0002", "UCcnbcxxxx")]

    def search(who, q, days):
        return person if who == "Elon Musk" and q == "Elon Musk interview" else topic if q == "AI code outages" else []

    def channel_search(ref, phrase, days):
        if ref["value"] == "Forrester":
            return [vid("forr002", "UCforrestr"), vid("forr003", "UCforrestr")]
        if ref["value"] == "@smallbutmine":
            return [vid("mine001", "UCmine0000")]
        return []
    calls, asked = [], []
    channels, _ = lookups(calls)
    claude = FakeClaude()
    xi.start_find(work, search=search, client=claude, title="Forrester: An AI-Written Bug", slides=[
                  {"id": "s01", "spoken": "an AI written bug will cause an outage"}], people=["Elon Musk"],
                  fetcher=fetcher_for(asked), sources=["@smallbutmine"], channel_search=channel_search,
                  plan_client=claude, channels=channels, brands=BRANDS)
    st = wait(work)
    assert st["state"] == "done", st
    res = xi.load_result(work)
    ids = [v["id"] for v in res["videos"]]
    assert ids == ["forr001", "big0002", "mine001", "forr002", "forr003", "big0001", "big0003"], ids
    assert sorted(asked) == sorted(ids), ("only offered videos have their transcripts read", asked)
    assert len(calls) == 1 and len(calls[0]) == len(set(calls[0])) == 13, calls
    gone = {r["id"]: r["why"] for r in res["left_out"]}
    assert gone == {"small01": "42 subscribers", "small02": "386K subscribers", "small03": "320K subscribers",
                    "small04": "subscribers hidden", "small05": "42 subscribers", "small06": "386K subscribers"}, gone
    assert res["vetted"] == xi.VETTED
    by = {v["id"]: v for v in res["videos"]}
    assert by["forr001"]["own"] == "Forrester" and by["forr001"]["subs"] == 8_120 and by["mine001"]["typed"]
    assert by["big0001"]["subs"] == 1_490_000 and not by["big0001"].get("own")
    moms = {m["video"]: m for m in res["moments"]}
    assert set(moms) == set(ids) and moms["forr002"]["own"] == "Forrester" and moms["big0002"]["subs"] == 5_000_000
    assert "small01" not in claude.seen and "Devin Mathis" not in claude.seen
    assert "Not offered: 6 videos from channels that are neither a brand's own nor 1M+ subscribers." in st["message"]
    print("ok    a search: 13 videos' channels looked up at once; the person's search gives its first 3 that pass "
          "(Dwarkesh, CNBC, ByteByteGo), not the 5 small ones above them; Forrester's own and a typed channel kept; "
          "6 left out and named; only kept videos are read")

    # Every channel small: an error that says so, and which channels they were.
    work2 = _TMP / "find-small"
    work2.mkdir()
    xi.start_find(work2, search=lambda who, q, days: person[:5], client=FakeClaude(sources=[]),
                  title="t", slides=[{"id": "s01", "spoken": "x"}], people=["Elon Musk"], fetcher=fetcher_for([]),
                  sources=[], channel_search=channel_search, plan_client=None, channels=lookups([])[0], brands=BRANDS)
    st = wait(work2)
    assert st["state"] == "error" and "none is from a brand's own channel or a channel with 1M+ subscribers" in st["error"]
    assert "Devin Mathis (42), AIM Network (386K), a16z (320K), Quiet Show" in st["error"], st["error"]

    # The lookup fails: nothing is offered, and the tab says why.
    work3 = _TMP / "find-down"
    work3.mkdir()

    def down(videos):
        raise RuntimeError("quotaExceeded")
    xi.start_find(work3, search=search, client=FakeClaude(), title="t", slides=[{"id": "s01", "spoken": "x"}],
                  people=["Elon Musk"], fetcher=fetcher_for([]), sources=[], channel_search=channel_search,
                  plan_client=None, channels=down, brands=BRANDS)
    st = wait(work3)
    assert st["state"] == "error" and "Could not look up the channels on YouTube" in st["error"] \
        and "quotaExceeded" in st["error"], st
    print("ok    all small: an error naming them; the lookup down: nothing offered, the reason shown")


def old_list(work: Path) -> None:
    """The Forrester list as it was saved on 2026-12-07 (no channel ids, not checked)."""
    vids = [("dw1", "UCdwarkesh"), ("dw2", "UCdwarkesh"), ("bb1", "UCbytebyte"), ("fo1", "UCforrestr"),
            ("dm1", "UCdevinmat"), ("ai1", "UCaimnetwk"), ("az1", "UCa16zzzzz"), ("cw1", "UCcompweek")]
    videos = [{"id": i, "title": "T " + i, "channel": CHANNELS[c]["title"], "published": "2026-11-20", "seconds": 600,
               "person": "", "transcript": i != "cw1"} for i, c in vids]
    moments = [{"video": i, "start": 1.0, "end": 9.0, "slide": "s01", "speaker": "", "quote": "q " + i, "why": "",
                "title": "T " + i, "channel": CHANNELS[c]["title"], "published": "2026-11-20", "url": "u"}
               for i, c in vids if i not in ("dw2", "cw1")] + [{"video": "dm1", "start": 20.0, "end": 29.0,
                                                                "slide": "s01", "quote": "q dm1 b", "channel": "Devin Mathis"}]
    p = xi.result_path(work)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"people": [], "sources": ["Forrester"], "phrases": ["x"], "videos": videos,
                             "moments": moments, "cost": 0.5}), encoding="utf-8")
    return {i: c for i, c in vids}


def check_old_list() -> None:
    work = _TMP / "old"
    work.mkdir()
    chan_of = old_list(work)
    calls = []
    channels, by_vid = lookups(calls)
    by_vid.update(chan_of)
    res = xi.vet_result(work, channels, BRANDS)
    marks = [(m["video"], m.get("left_out", "")) for m in res["moments"]]
    assert marks == [("dw1", ""), ("bb1", ""), ("fo1", ""), ("dm1", "Devin Mathis: 42 subscribers"),
                     ("ai1", "AIM Network: 386K subscribers"), ("az1", "a16z: 320K subscribers"),
                     ("dm1", "Devin Mathis: 42 subscribers")], marks
    assert [v["id"] for v in res["videos"]] == ["dw1", "dw2", "bb1", "fo1", "cw1"], "small ones leave the list"
    assert sorted(r["id"] for r in res["left_out"]) == ["ai1", "az1", "dm1"] and res["vetted"] == xi.VETTED
    assert res["moments"][2]["own"] == "Forrester" and res["moments"][0]["subs"] == 1_490_000
    saved = xi.load_result(work)
    assert saved["vetted"] == xi.VETTED and saved["moments"][3]["left_out"], "saved: checked once"
    assert xi.vet_result(work, channels, BRANDS)["vetted"] == xi.VETTED and len(calls) == 1, "not looked up again"
    print("ok    an earlier list, checked once: Devin Mathis, AIM Network and a16z moments marked (kept in the file, "
          "in place), their videos out of the list; Dwarkesh, ByteByteGo, Forrester kept")

    # 📥 Read the rest on an earlier list: the small channels' videos are not read.
    work2 = _TMP / "old-more"
    work2.mkdir()
    chan_of = old_list(work2)
    channels, by_vid = lookups([])
    by_vid.update(chan_of)
    asked = []
    xi.start_more(work2, client=FakeClaude(), title="t", slides=[{"id": "s01", "spoken": "x"}],
                  fetcher=fetcher_for(asked), channels=channels, brands=BRANDS)
    st = wait(work2)
    assert st["state"] == "done", st
    res = xi.load_result(work2)
    assert sorted(v["id"] for v in res["videos"]) == ["bb1", "cw1", "dw1", "dw2", "fo1"], res["videos"]
    assert not {"dm1", "ai1", "az1"} & set(asked) and res["vetted"] == xi.VETTED
    assert {m["video"] for m in res["moments"]} == {"bb1", "cw1", "dw1", "dw2", "fo1"}
    assert "Not offered: 3 videos" in st["message"], st["message"]
    print("ok    📥 Read the rest on an earlier list: small channels' videos are not read; Computer Weekly (154) "
          "stays as a brand's own")


def check_route_and_helpers() -> None:
    import web_gui
    import test_video_slides as tv
    real_channels_for = web_gui._xv_channels_for
    root = _TMP / "gui"
    title = "Forrester: An AI-Written Bug"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, title)
    with p.lock:
        p.data["logos"] = {"forrester": {"name": "Forrester"}, "msft": {"name": "Microsoft"}}
        p.save()
    chan_of = old_list(p.dir)
    calls = []
    channels, by_vid = lookups(calls)
    by_vid.update(chan_of)
    web_gui._xv_channels_for = channels
    c = web_gui.app.test_client()
    r = c.post(f"/api/explainer/{pid}/interviews", json={"title": title, "action": "state"}).get_json()
    iv = r["interviews"]
    assert r["success"] and iv["vet_error"] == "" and iv["min_subscribers"] == 1_000_000
    assert [m.get("left_out", "")[:12] for m in iv["result"]["moments"]] == \
        ["", "", "", "Devin Mathis", "AIM Network:", "a16z: 320K s", "Devin Mathis"], iv["result"]["moments"]
    r = c.post(f"/api/explainer/{pid}/interviews", json={"title": title, "action": "state"}).get_json()
    assert len(calls) == 1, "checked once"
    # A find passes the lookup and the script's brands on.
    got = {}
    keep = xi.start_find
    xi.start_find = lambda *a, **kw: got.update(kw) or {}
    web_gui._get_anthropic_client = lambda timeout=None: FakeClaude()
    try:
        r = c.post(f"/api/explainer/{pid}/interviews", json={"title": title, "action": "find", "people": "Elon Musk"})
    finally:
        xi.start_find = keep
    assert r.status_code == 200, r.get_json()
    assert got["channels"] is channels and got["brands"] == ["Forrester", "Microsoft"], got.get("brands")
    # The lookup down: the earlier list is shown as it was, with the reason.
    p2 = tv.make_project(root / "run" / "explainer" / (pid2 := xv.new_project_id()), title + " 2")
    old_list(p2.dir)

    def down(videos):
        raise RuntimeError("quotaExceeded")
    web_gui._xv_channels_for = down
    iv = c.post(f"/api/explainer/{pid2}/interviews", json={"title": title + " 2", "action": "state"}).get_json()["interviews"]
    assert "Could not check the channels" in iv["vet_error"] and "quotaExceeded" in iv["vet_error"]
    assert not any(m.get("left_out") for m in iv["result"]["moments"]) and not iv["result"].get("vetted")
    print("ok    the tab: an earlier list checked when it opens (once); a find gets the lookup and the script's "
          "brands (its logos); the lookup down: the list as it was, with the reason")

    # The YouTube helpers: each found video has its channel id; channels are looked up 50 at a time.
    seen = []

    def fake_data(resource, params):
        if params.get("part") != "contentDetails":
            seen.append((resource, params.get("id", "").count(",") + 1 if params.get("id") else 0))
        if resource == "search":
            return {"items": [{"id": {"videoId": "fv1"}, "snippet": {"title": "t", "channelTitle": "Forrester",
                                                                    "channelId": "UCforrestr"}}]}
        if resource == "videos" and params.get("part") == "snippet":
            return {"items": [{"id": i, "snippet": {"channelId": "UC" + i[-2:]}} for i in params["id"].split(",")]}
        if resource == "channels":
            return {"items": [{"id": cid, "snippet": {"title": "Chan &amp; Co " + cid, "customUrl": "@c" + cid.lower()},
                               "statistics": ({"hiddenSubscriberCount": True} if cid.endswith("07") else
                                              {"subscriberCount": str(1000 * int(cid[2:])), "hiddenSubscriberCount": False})}
                              for cid in params["id"].split(",")]}
        return {"items": []}
    keep = web_gui._yt_data
    web_gui._yt_data = fake_data
    web_gui._xv_channels_for = real_channels_for
    try:
        videos = [{"id": f"vid{n:05d}{n % 60:02d}"} for n in range(120)] + [{"id": "known", "channel_id": "UC99"}]
        info = web_gui._xv_channels_for(videos)
        found = web_gui._xv_youtube_channel_videos({"kind": "id", "value": "UCforrestr", "label": "x"}, "", 365)
    finally:
        web_gui._yt_data = keep
    assert [(v["id"], v["channel_id"]) for v in found] == [("fv1", "UCforrestr")], found
    assert [s for s in seen if s[0] == "videos"] == [("videos", 50), ("videos", 50), ("videos", 20)], seen
    assert [s for s in seen if s[0] == "channels"] == [("channels", 50), ("channels", 11)], seen
    assert videos[0]["channel_id"] == "UC00" and videos[-1]["channel_id"] == "UC99"
    assert info["UC59"] == {"title": "Chan & Co UC59", "handle": "@cuc59", "subs": 59_000, "hidden": False}
    assert info["UC07"]["hidden"] and info["UC07"]["subs"] is None
    print("ok    the lookup: channel ids from the videos' ids (50 a call), channels 50 a call, hidden counts kept "
          "as hidden")


def check_page() -> None:
    if not xv.find_chrome():
        print("skip  page: no Chrome")
        return
    import web_gui
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    st = {"job": {"state": "done", "message": "ok"}, "defaults": [], "days": 90, "vet_error": "", "result": {
        "videos": [{"id": "dw1", "title": "RSI debate", "channel": "Dwarkesh Patel", "subs": 1_490_000},
                   {"id": "fo1", "title": "2027 Predictions", "channel": "Forrester", "subs": 8_120, "own": "Forrester"}],
        "left_out": [{"id": "dm1", "channel": "Devin Mathis", "subs": 42, "why": "42 subscribers"},
                     {"id": "dm2", "channel": "Devin Mathis", "subs": 42, "why": "42 subscribers"},
                     {"id": "ai1", "channel": "AIM Network", "subs": 386_000, "why": "386K subscribers"}],
        "moments": [
            {"video": "dw1", "start": 1, "end": 9, "slide": "s01", "quote": "Dwarkesh words", "channel": "Dwarkesh Patel",
             "subs": 1_490_000, "url": "u"},
            {"video": "dm1", "start": 1, "end": 9, "slide": "s01", "quote": "Devin words", "channel": "Devin Mathis",
             "subs": 42, "url": "u", "left_out": "Devin Mathis: 42 subscribers"},
            {"video": "fo1", "start": 1, "end": 9, "slide": "s01", "quote": "Forrester words", "channel": "Forrester",
             "subs": 8_120, "own": "Forrester", "url": "u"}]}}

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            for _ in range(200):
                if await ch.evaluate("document.readyState === 'complete' && typeof _xvIvRender === 'function'"):
                    break
                await asyncio.sleep(0.1)
            return await ch.evaluate("(() => { _xvIv.st = " + json.dumps(st) + "; _xvIvRender(); "
                                     "const box = document.getElementById('xvIvBox'); return {html: box.innerHTML, "
                                     "text: box.textContent, ks: [...box.querySelectorAll('[data-ivmoment]')]"
                                     ".map(e => e.dataset.ivmoment)}; })()")
    try:
        got = asyncio.run(go())
    finally:
        srv.shutdown()
    text = got["text"]
    assert got["ks"] == ["0", "2"], got["ks"]
    assert "Devin words" not in text and "Dwarkesh words" in text and "Forrester words" in text
    assert "Moments that fit your slides · 2" in text, text[:400]
    assert "Dwarkesh Patel (1.49M subscribers)" in text and "Forrester (Forrester’s own channel)" in text, text
    assert ("🚫 Not offered (1 moment): 3 videos from channels that are neither a brand’s own nor 1M+ subscribers: "
            "Devin Mathis · 42, AIM Network · 386K") in text, text
    assert "Clips come only from a brand’s own channel" in text
    print("ok    page: the left-out moment hidden (the others keep their numbers 0 and 2), why each clip is offered "
          "(1.49M subscribers; Forrester's own channel), the left-out channels named")


def check_sync() -> None:
    for rel in ("web_gui.py", "explainer_interviews.py", "templates/index.html"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    print("ok    the container has the same code")


def test_all_in_podcast_is_searched_and_offered():
    """User, 2026-12-11: "the explainer is not pulling clips from the ALL in Podcast"."""
    import explainer_interviews as xi
    assert "All-In Podcast" in xi.DEFAULT_PEOPLE
    assert xi.queries(["All-In Podcast"])[0]["q"] == "All-In Podcast" and xi.queries(["all in"])[0]["q"] == "All-In Podcast"
    old = {"people": ["Elon Musk"], "defaults_seen": ["Elon Musk", "Dwarkesh Patel", "Dario Amodei", "Sam Altman", "Lex Fridman"]}
    assert xi.people_for(old) == ["Elon Musk", "All-In Podcast"]              # a video searched before today gets it
    v = {"channel_id": "c"}
    assert xi.channel_verdict(v, {"c": {"title": "All-In Podcast", "handle": "@allin", "subs": 900_000}}, []) == ""
    assert v["own"] == "All-In Podcast"                                        # its own channel, whatever its size
    fan = {"channel_id": "c"}
    assert xi.channel_verdict(fan, {"c": {"title": "All-In Fans Daily", "handle": "@allinfans", "subs": 900}}, []) != ""


if __name__ == "__main__":
    check_rule()
    test_all_in_podcast_is_searched_and_offered()
    check_find()
    check_old_list()
    check_route_and_helpers()
    check_page()
    check_sync()
    print("PASS  clips only from a brand's own channel or a channel with 1M+ subscribers")
