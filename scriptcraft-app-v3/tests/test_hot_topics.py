"""Hot topics seed the Idea Generator, and one topic can start a script.

Loader: today and yesterday are fresh, older and future dates are not, a missing
file is a miss, both JSON shapes parse, and open/rising lead crowded.
Matching: rank is exact, headline is a fuzzy case-insensitive match.
The endpoint errors when the list is missing, stale, or has no such topic.

    python3 scriptcraft-app-v3/tests/test_hot_topics.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import time
from datetime import datetime, timezone
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="hot-topics-"))
os.environ["HOT_TOPICS_DISABLE_BLOB"] = "1"
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"] = str(_TMP / "idea_generator.json")
os.environ["SCRIPTCRAFT_CHANNEL_FEEDBACK_STATE"] = str(_TMP / "feedback.json")
os.environ["SCRIPTCRAFT_STUDIO_DATA_DIR"] = str(_TMP / "no-exports-here")
os.environ.pop("HOT_TOPICS_PATH", None)

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))

from zoneinfo import ZoneInfo  # noqa: E402

from linedrive_azure.hot_topics import (  # noqa: E402
    CHICAGO,
    attach_and_order,
    fetch_source,
    is_fresh,
    load,
    match_item,
    order_topics,
    parse_payload,
    script_brief,
)
import web_gui  # noqa: E402
from linedrive_azure.agents import channel_performance as cp  # noqa: E402

_REAL_WORKFLOW = web_gui._run_cancellable_workflow

NOW = datetime(2026, 12, 29, 15, 0, tzinfo=CHICAGO)  # Tuesday afternoon, Chicago


def item(rank, coverage, headline, **extra):
    row = {
        "rank": rank,
        "headline": headline,
        "broke_at": extra.get("broke_at", "2026-12-29T14:00:00Z"),
        "source_url": extra.get("source_url", f"https://example.com/{rank}"),
        "why_hot": extra.get("why_hot", "Viewers are asking what it changes for them."),
        "yt_coverage": coverage,
        "yt_evidence": extra.get("yt_evidence", "Two small channels, under 50k views."),
        "roz_title": extra.get("roz_title", f"What {headline} changes"),
        "roz_hook": extra.get("roz_hook", "A named person hits a wall."),
        "roz_format": extra.get("roz_format", "news"),
    }
    return row


def topics():
    return [
        item(1, "crowded", "Crowded Chip Story"),
        item(4, "open", "Open Labor Rule"),
        item(2, "rising", "Rising Power Bill"),
        item(3, "open", "Open School Pilot"),
    ]


def test_freshness():
    assert is_fresh(NOW.date(), NOW.date())
    assert is_fresh(datetime(2026, 12, 28, tzinfo=CHICAGO).date(), NOW.date())
    assert not is_fresh(datetime(2026, 12, 27, tzinfo=CHICAGO).date(), NOW.date())
    assert not is_fresh(datetime(2026, 12, 30, tzinfo=CHICAGO).date(), NOW.date())
    assert not is_fresh(None, NOW.date())
    print("ok    fresh is today or yesterday in Chicago, not older and not tomorrow")


def test_shapes_and_order():
    listed = parse_payload(json.dumps(topics()))
    assert listed and [t["rank"] for t in listed["topics"]] == [3, 4, 2, 1]
    assert [t["yt_coverage"] for t in listed["topics"]] == ["open", "open", "rising", "crowded"]
    # No date field: the newest broke_at, in Chicago, is the list date.
    assert listed["date"] == "2026-12-29" and listed["date_from"] == "broke_at"

    wrapped = parse_payload(json.dumps({
        "generated_at": "2026-12-28T23:30:00-06:00",
        "items": topics(),
    }))
    assert wrapped["date"] == "2026-12-28" and wrapped["date_from"] == "generated_at"
    dated = parse_payload(json.dumps({"date": "2026-12-29", "topics": topics()}))
    assert dated["date"] == "2026-12-29" and dated["date_from"] == "date"

    bare = parse_payload(json.dumps([
        {"rank": 1, "headline": "No clock", "yt_coverage": "open", "source_url": "https://example.com/x"},
    ]), blob_last_modified=datetime(2026, 12, 28, 18, 0, tzinfo=timezone.utc))
    assert bare["date"] == "2026-12-28" and bare["date_from"] == "blob_last_modified"
    assert parse_payload("{not json") is None
    assert parse_payload(json.dumps({"note": "no list"})) is None
    print("ok    both JSON shapes, date then broke_at then blob time, open and rising before crowded")


def test_load_readers():
    fresh = json.dumps({"date": "2026-12-29", "topics": topics()}).encode()
    stale = json.dumps({"date": "2026-12-01", "topics": topics()}).encode()
    bad = b"[]"

    def reader(raw, modified=None):
        return lambda: (raw, modified)

    missing = load(now=NOW, readers=[("blob", reader(None)), ("file", reader(None))])
    assert missing is None

    unreadable_then_fresh = load(now=NOW, readers=[
        ("blob", reader(b"{")),
        ("file", reader(fresh)),
    ])
    assert unreadable_then_fresh["fresh"] and unreadable_then_fresh["source"] == "file"

    stale_wins = load(now=NOW, readers=[
        ("blob", reader(stale)),
        ("file", reader(fresh)),
    ])
    assert stale_wins["source"] == "blob" and stale_wins["fresh"] is False

    yesterday = json.dumps({"date": "2026-12-28", "topics": topics()}).encode()
    assert load(now=NOW, readers=[("file", reader(yesterday))])["fresh"] is True
    print("ok    missing and unreadable fall through; a readable stale list does not")


def test_match_and_attach():
    rows = order_topics([item(n["rank"], n["yt_coverage"], n["headline"]) for n in topics()])
    assert match_item(rows, rank=3)["headline"] == "Open School Pilot"
    assert match_item(rows, rank="4")["headline"] == "Open Labor Rule"
    assert match_item(rows, rank=99) is None
    assert match_item(rows, headline="open school pilot")["rank"] == 3
    assert match_item(rows, headline="RISING power")["rank"] == 2
    assert match_item(rows, headline="nothing like this") is None
    assert match_item(rows, rank=1, headline="Open School Pilot")["rank"] == 1  # rank wins
    # "ai" is not a match just because it sits inside another word.
    assert match_item([item(1, "open", "OpenAI ships a model")], headline="ai") is None

    backwards = [
        {"title": "Crowded first", "hot_rank": 1, "angle": "Crowded Chip Story", "sources": []},
        {"title": "Open later", "hot_rank": 4, "angle": "Open Labor Rule", "sources": []},
        {"title": "Rising mid", "hot_rank": 2, "angle": "Rising Power Bill", "sources": []},
    ]
    ordered = attach_and_order(backwards, topics())
    assert [i["hot_rank"] for i in ordered] == [4, 2, 1]
    assert ordered[0]["yt_coverage"] == "open"
    assert ordered[0]["sources"][0]["url"].endswith("/4")

    unlabeled = [
        {"title": "A video about Open School Pilot", "angle": "", "sources": []},
        {"title": "A video about Rising Power Bill", "angle": "", "sources": []},
    ]
    stamped = attach_and_order(unlabeled, topics())
    assert {i["hot_rank"] for i in stamped} == {3, 2}
    print("ok    rank match, fuzzy headline, and open/rising/crowded order on the ideas")


def test_brief_reuses_rules():
    topic = item(3, "open", "Open School Pilot", source_url="https://example.com/school")
    text, note = fetch_source(topic["source_url"], getter=lambda url: "<p>The district started a pilot.</p>")
    assert note == "fetched" and "district started" in text
    brief = script_brief(topic, text, note)
    assert brief.find("https://example.com/school") < brief.find("EPISODE BRIEF")
    assert "The district started a pilot." in brief
    assert "What Open School Pilot changes" in brief
    assert "outside tech" in brief
    assert "NO MONEY ADVICE" in brief
    assert "by the end" in brief
    assert "forty years" in brief
    assert "one Host" in brief
    assert "VISUAL RULES" in brief
    assert "music intro is off" in brief
    assert "spoken AI disclosure is on" in brief
    empty, miss = fetch_source("https://example.com/down", getter=lambda url: (_ for _ in ()).throw(OSError("nope")))
    assert empty == "" and "could not fetch" in miss
    print("ok    the brief cites the source first and reuses the channel's script rules")


def _patch_models():
    seen = {}

    def complete(system, user, **kwargs):
        seen["system"] = system
        seen["user"] = user
        rows = [
            {"title": "Crowded title", "angle": "A take.", "hot_rank": 1, "claim": "c", "gap": "g", "edge": "e"},
            {"title": "Open title", "angle": "A take.", "hot_rank": 4, "claim": "c", "gap": "g", "edge": "e"},
            {"title": "Rising title", "angle": "A take.", "hot_rank": 2, "claim": "c", "gap": "g", "edge": "e"},
        ]
        return json.dumps(rows)

    web_gui._anthropic_complete = complete
    web_gui._grok_complete = complete
    web_gui._score_idea_batch = lambda ideas, topic="", mode="auto", fix=True: (ideas, {"scored": len(ideas)})
    web_gui._channel_feedback = lambda: {"ran": False}
    web_gui._fetch_top_youtube_ai_titles = lambda n=10: []
    web_gui._fetch_topic_youtube_videos = lambda *a, **k: []
    return seen


def test_idea_seed_and_fallback():
    from linedrive_azure import hot_topics as ht
    fresh = {"fresh": True, "date": "2026-12-29", "source": "blob", "topics": order_topics(topics()), "date_from": "date"}
    ht.load_fresh = lambda **k: fresh
    seen = _patch_models()
    payload, status = web_gui._ideas_generate_run({"request": "", "lane": "auto"}, None, "", "")
    assert status == 200 and payload["hot_topics"]["used"] and payload["hot_topics"]["date"] == "2026-12-29"
    assert "TODAY'S HOT TOPICS" in seen["user"]
    assert "what changes for someone outside tech" in seen["user"] or "outside tech" in seen["system"]
    claude = [i for i in payload["ideas"] if "Claude" in (i.get("source") or "")]
    assert [i["hot_rank"] for i in claude] == [4, 2, 1]
    assert claude[0]["yt_coverage"] == "open" and claude[0]["hot_source_url"].endswith("/4")

    seen.clear()
    payload, status = web_gui._ideas_generate_run({"request": "AI and the grocery bill"}, None, "", "")
    assert status == 200 and not payload.get("hot_topics")
    assert "TODAY'S HOT TOPICS" not in seen["user"]
    assert "grocery bill" in seen["user"]

    ht.load_fresh = lambda **k: None
    seen.clear()
    payload, status = web_gui._ideas_generate_run({"request": ""}, None, "", "")
    assert status == 200 and not payload.get("hot_topics")
    assert "TODAY'S HOT TOPICS" not in seen["user"]
    assert "Trending AI episode ideas" in seen["user"]
    print("ok    a fresh list seeds a blank run; a typed request and a missing list do not")


def test_endpoint_errors_and_match():
    from linedrive_azure import hot_topics as ht
    client = web_gui.app.test_client()
    launched = {}

    def fake_launch(**kwargs):
        launched.update(kwargs)
        return "sess-hot"

    web_gui._launch_script_creation = fake_launch
    ht.load = lambda **k: None
    res = client.post("/api/script/from-hot-topic", json={"rank": 3})
    assert res.status_code == 404 and b"fresh" in res.data.lower()

    ht.load = lambda **k: {"fresh": False, "date": "2026-12-01", "topics": topics()}
    res = client.post("/api/script/from-hot-topic", json={"headline": "Open School Pilot"})
    assert res.status_code == 404 and b"fresh" in res.data.lower()

    ht.load = lambda **k: {"fresh": True, "date": "2026-12-29", "topics": order_topics(topics())}
    res = client.post("/api/script/from-hot-topic", json={})
    assert res.status_code == 400 and b"rank" in res.data.lower()
    res = client.post("/api/script/from-hot-topic", json={"rank": 99})
    assert res.status_code == 404 and b"matches" in res.data.lower()
    res = client.post("/api/script/from-hot-topic", json={"headline": "not a topic we have"})
    assert res.status_code == 404 and b"matches" in res.data.lower()

    ht.fetch_source = lambda url, **k: ("The district started a pilot.", "fetched")
    res = client.post("/api/script/from-hot-topic", json={"rank": 3})
    body = res.get_json()
    assert res.status_code == 200 and body["session_id"] == "sess-hot" and body["rank"] == 3
    assert launched["video_format"] == "pro" and launched["checkboxes"] == {"script": True}
    assert "https://example.com/3" in launched["description"]
    assert "RULES (the channel" not in launched["description"]
    assert "ANCHOR SOURCE" not in launched["description"]
    assert "Open School Pilot" in launched["topic"] or "Open School Pilot" in launched["description"]

    launched.clear()
    res = client.post("/api/script/from-hot-topic", json={"headline": "rising POWER bill"})
    assert res.status_code == 200 and res.get_json()["rank"] == 2
    assert "Rising Power Bill" in launched["description"]

    status = client.get("/api/hot-topics/status")
    # status uses load_fresh, which this test does not set; the disabled blob means not fresh.
    ht.load_fresh = lambda **k: None
    status = client.get("/api/hot-topics/status")
    assert status.status_code == 200 and status.get_json()["fresh"] is False
    print("ok    the script endpoint errors clearly, and a rank or a headline starts the same pipeline")


def test_sync_plan():
    import importlib.util
    spec = importlib.util.spec_from_file_location("sync_hot_topics", ROOT / "tools" / "sync_hot_topics.py")
    sync = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sync)
    folder = _TMP / "box"
    folder.mkdir()
    (folder / "latest.json").write_text("[]", encoding="utf-8")
    (folder / "hot_topics_2026-12-29.json").write_text("[]", encoding="utf-8")
    (folder / "hot_topics_2026-12-01.json").write_text("[]", encoding="utf-8")
    today = datetime(2026, 12, 29, 8, 0, tzinfo=ZoneInfo("America/Chicago")).date()
    pairs = sync.files_to_upload(folder, today)
    assert [name for _, name in pairs] == [
        "hot_topics/latest.json",
        "hot_topics/hot_topics_2026-12-29.json",
    ]
    calls = []

    class Fake:
        def upload_blob(self, **kwargs):
            calls.append(kwargs)

    sync.upload_files(pairs, Fake())
    sync.upload_files(pairs, Fake())
    assert len(calls) == 4 and all(c["overwrite"] is True for c in calls)
    assert sync.main(["--dir", str(folder), "--dry-run"]) == 0
    assert sync.main(["--dir", str(_TMP / "empty"), "--dry-run"]) == 1
    print("ok    the sync uploads latest and today's file, twice, without secrets")


def test_date_wins_over_broke_at():
    """The canonical file is {"date", "topics"}. That date decides freshness."""
    stale = {
        "date": "2026-12-01",
        "topics": [item(1, "open", "A story", broke_at="2026-12-29T18:00:00Z")],
    }
    parsed = parse_payload(json.dumps(stale))
    assert parsed["date"] == "2026-12-01" and parsed["date_from"] == "date"
    loaded = load(now=NOW, readers=[("file", lambda: (json.dumps(stale).encode(), None))])
    assert loaded["fresh"] is False
    fresh = {
        "date": "2026-12-29",
        "topics": [item(1, "open", "Today", broke_at="2026-11-02T00:00:00Z")],
    }
    loaded = load(now=NOW, readers=[("file", lambda: (json.dumps(fresh).encode(), None))])
    assert loaded["fresh"] is True and loaded["date"] == "2026-12-29" and loaded["date_from"] == "date"
    print("ok    the top-level date decides freshness; broke_at is only a fallback")


def test_from_idea():
    from linedrive_azure.idea_take import script_description, validate_idea
    try:
        validate_idea({"hook": "PLACEHOLDER"})
        raise AssertionError("a hook alone is not an idea")
    except ValueError as exc:
        assert "title" in str(exc).lower()
    try:
        validate_idea({"title": "Only a title", "hook": "PLACEHOLDER"})
        raise AssertionError("a placeholder hook must not stand in for the angle")
    except ValueError as exc:
        assert "angle" in str(exc).lower() or "summary" in str(exc).lower()
    idea = validate_idea({
        "title": "The AI Tutor Your School Turned On",
        "summary": "A parent sees last night's homework in the school app.",
        "hook": "PLACEHOLDER",
        "who_wins": "the parent",
        "who_loses": "the teacher",
        "verdict": "The tutor is a window.",
        "source_url": "https://example.com/schools",
        "source_date": "2026-12-29",
        "format": "news",
    })
    assert idea["hook"] == "PLACEHOLDER"
    assert idea["angle"].startswith("A parent")
    brief = script_description(idea, "The episode follows that parent.", "The district started a pilot.", "fetched")
    assert brief.startswith("Episode format: news")
    assert "WHO WINS" not in brief and "ANCHOR SOURCE" not in brief and "RULES (the channel" not in brief
    notes = __import__("linedrive_azure.idea_take", fromlist=["take_notes_markdown"]).take_notes_markdown(
        idea, "The district started a pilot.", "fetched")
    for needle in ("the parent", "the teacher", "The tutor is a window.", "2026-12-29",
                   "PLACEHOLDER", "https://example.com/schools", "The district started a pilot."):
        assert needle in notes, needle
    package = web_gui._idea_package_text(idea)
    assert "WHO WINS: the parent" in package and "PLACEHOLDER" in package

    calls = {"ideas": 0, "brief": 0, "script": 0}

    def no_ideas(*_a, **_k):
        calls["ideas"] += 1
        raise AssertionError("idea generation must not run")

    def fake_brief(taken):
        calls["brief"] += 1
        assert taken.get("hook") == "PLACEHOLDER"
        if calls["brief"] == 1:
            assert taken.get("who_wins") == "the parent"
        return "CREATIVE BRIEF TEXT about the parent"

    def fake_workflow(session_id, _factory):
        calls["script"] += 1
        web_gui.progress_streams[session_id].result = {
            "success": True, "script_id": "ld_test", "script_version": "v1",
            "script_title": "The AI Tutor Your School Turned On", "enhanced_script": "Host:\nHello.\n",
        }
        web_gui.progress_streams[session_id].send_update("✅ Script creation complete!", 100)

    web_gui._ideas_generate_run = no_ideas
    web_gui._creative_brief_for_idea = fake_brief
    web_gui._run_cancellable_workflow = fake_workflow
    from linedrive_azure import hot_topics as ht
    ht.fetch_source = lambda url, **_k: ("The district started a pilot.", "fetched")
    client = web_gui.app.test_client()
    missing = client.post("/api/script/from-idea", json={"idea": {"hook": "PLACEHOLDER"}})
    assert missing.status_code == 400 and "title" in missing.get_json()["error"].lower()
    no_angle = client.post("/api/script/from-idea", json={"idea": {"title": "Only a title", "hook": ""}})
    assert no_angle.status_code == 400
    started = client.post("/api/script/from-idea", json={"idea": {
        "title": "The AI Tutor Your School Turned On",
        "summary": "A parent sees last night's homework in the school app.",
        "hook": "PLACEHOLDER",
        "who_wins": "the parent",
        "who_loses": "the teacher",
        "verdict": "The tutor is a window.",
        "source_url": "https://example.com/schools",
        "source_date": "2026-12-29",
    }})
    assert started.status_code == 200 and started.get_json()["job"]
    for _ in range(40):
        if calls["script"]:
            break
        time.sleep(0.05)
    assert calls == {"ideas": 0, "brief": 1, "script": 1}, calls
    only = client.post("/api/script/from-idea", json={
        "brief_only": True,
        "idea": {"title": "The AI Tutor Your School Turned On", "angle": "A parent opens the app.", "hook": "PLACEHOLDER"},
    })
    job = only.get_json()["session_id"]
    result = None
    for _ in range(40):
        result = web_gui.progress_streams[job].result
        if result:
            break
        time.sleep(0.05)
    assert result and result.get("brief_only") and "CREATIVE BRIEF TEXT" in result["description"]
    assert calls["script"] == 1 and calls["ideas"] == 0 and calls["brief"] == 2
    print("ok    a take needs a title and an angle; a placeholder hook does not block; ideas are not generated")


_SAMPLE_BEFORE = """ANCHOR SOURCE (cite this first)
URL: https://example.com/schools
Session 3324d1f1-3efb-4fc9-b37b-bafbd1cbef95
Word count: 1800
WHO WINS: the parent
Episode format: Power Play

FINAL HOOK:
Host:
They built code that could take the count, and they hid it.

Title: The Count They Hid
Heading: Chapter 1 - The file
Host:
The file was in the repo.
[PRODUCTION BEGIN]
[GROK IMAGINE / RESOLVE] a folder on a desk
[PRODUCTION END]
"""

_SAMPLE_SCRIPT = """# The Count They Hid

FINAL HOOK:
Host:
They built code that could take the count, and they hid it.

Title: The Count They Hid
Heading: Chapter 1 - The file
Host:
The file was in the repo.
[PRODUCTION BEGIN]
[GROK IMAGINE / RESOLVE] a folder on a desk
[PRODUCTION END]
"""


def test_script_shape_and_host_lines():
    from linedrive_azure.idea_take import host_only_text, house_script_text
    cleaned = house_script_text(_SAMPLE_BEFORE)
    assert cleaned.startswith("FINAL HOOK:")
    assert "ANCHOR SOURCE" not in cleaned and "Session 3324" not in cleaned and "WHO WINS" not in cleaned
    assert "Word count" not in cleaned
    assert house_script_text(_SAMPLE_SCRIPT).startswith("# The Count They Hid") or house_script_text(_SAMPLE_SCRIPT).startswith("FINAL HOOK:")
    host = host_only_text(_SAMPLE_SCRIPT)
    assert host.startswith("The Count They Hid")
    assert "They built code that could take the count" in host
    assert "The file was in the repo." in host
    assert "GROK IMAGINE" not in host and "PRODUCTION" not in host and "Heading:" not in host
    web_gui._remember_script("ld-shape", "v1", _SAMPLE_SCRIPT, "The Count They Hid")
    res = web_gui.app.test_client().get("/api/script/ld-shape/host-text")
    body = res.get_json()
    assert res.status_code == 200 and "GROK IMAGINE" not in body["host_text"]
    assert "They built code" in body["host_text"]
    print("ok    a saved script opens on the hook, and host-only text is spoken lines")


def test_length_autopick_and_hedges():
    assert cp.wants_primer("Teach AI to my mother who does not understand it")
    brief = "Episode format: Power Play\n\nExplain this power play to people who do not understand AI."
    assert not cp.wants_primer("The Count They Hid", brief)
    assert not cp.wants_primer("The Count They Hid", "explain this to people", format="Power Play")
    spoken = ("Host:\nI think they hid it, because the count was never live.\n"
              "It seems the lab was careful.\nThe count might be live.\n")
    flags = cp.hedge_flags(spoken, format="Power Play")
    patterns = {hit["pattern"] for hit in flags}
    assert "I think" in patterns and "it seems" in patterns and "might be" in patterns
    assert cp.hedge_flags(spoken, format="tutorial") == []
    assert cp.hedge_flags(spoken, format="explainer") == []
    doubt = ("Host:\nGive them the benefit of the doubt. Say the count never came from a live session.\n"
             "Let's give Anthropic the benefit of the doubt.\nTo be fair to Anthropic, the notes stayed inside.\n")
    doubt_hits = {hit["pattern"] for hit in cp.hedge_flags(doubt, format="Power Play")}
    assert "benefit of the doubt" in doubt_hits and "to be fair" in doubt_hits
    asked = ("Host:\nShould we give them the benefit of the doubt?\nNo. The trust is already broken.\n"
             "Should we give Anthropic the benefit of the doubt and say no live session ever took all 136?\n"
             "It doesn't matter. They built code that could take it, and they hid it.\n")
    assert cp.hedge_flags(asked, format="Power Play") == []
    assert cp.hedge_flags(doubt, format="tutorial") == []
    assert "Should we give them the benefit of the doubt? No." in cp.script_rules()
    assert "Give them the benefit of the doubt. Say" not in cp.script_rules()
    assert "NO HEDGING" in cp.script_rules()
    assert "NO HEDGING" not in cp.script_rules(teaching=True)

    seen = {}

    async def fake_process(*args, **kwargs):
        seen["video_length"] = args[4]
        seen["checkboxes"] = args[8]
        web_gui.progress_streams[args[0]].result = {
            "success": True, "script_id": "ld-len", "script_version": "v1",
            "enhanced_script": _SAMPLE_SCRIPT, "script_title": "The Count They Hid",
        }
        web_gui.progress_streams[args[0]].send_update("done", 100)

    web_gui._creative_brief_for_idea = lambda idea: "State the verdict. They hid the code."
    web_gui.process_script_creation = fake_process
    web_gui._run_cancellable_workflow = _REAL_WORKFLOW
    waited = {"n": 0}

    def no_wait(*_a, **_k):
        waited["n"] += 1
        return None

    web_gui._wait_for_pick = no_wait
    client = web_gui.app.test_client()
    res = client.post("/api/script/from-idea", json={
        "idea": {"title": "The Count They Hid", "angle": "They hid code that could take a live count.",
                 "format": "Power Play", "hook": "PLACEHOLDER"},
        "target_minutes": 5,
        "auto_pick": True,
        "shorten": True,
        "shorten_percent": "25",
    })
    assert res.status_code == 200
    for _ in range(50):
        if seen:
            break
        time.sleep(0.05)
    assert seen.get("video_length") == "5 minutes", seen
    assert seen["checkboxes"]["pick_hook_title"] is False
    assert seen["checkboxes"]["shorten_script"] is True
    assert waited["n"] == 0
    print("ok    five minutes and auto-pick pass through, and a Power Play is not a primer")


def test_script_from_idea_cli():
    import importlib.util
    spec = importlib.util.spec_from_file_location("script_from_idea", ROOT / "tools" / "script_from_idea.py")
    cli = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(cli)
    path = _TMP / "take.json"
    path.write_text(json.dumps({"idea": {"title": "T", "angle": "A take.", "hook": "PLACEHOLDER"}}), encoding="utf-8")
    assert cli.load_idea_file(path)["title"] == "T"
    path.write_text(json.dumps({"title": "Direct", "summary": "A summary."}), encoding="utf-8")
    assert cli.load_idea_file(path)["summary"] == "A summary."
    assert "X-App-Token" not in cli.request_headers("")
    sent = cli.request_headers("not-printed")
    assert sent["X-App-Token"] == "not-printed"
    print("ok    the CLI reads an idea file and sends the app token only as a header")


def test_copies_match():
    for rel in ("web_gui.py", "templates/index.html", "linedrive_azure/hot_topics.py", "linedrive_azure/idea_take.py"):
        a = (ROOT / APPS[0] / rel).read_bytes()
        b = (ROOT / APPS[1] / rel).read_bytes()
        assert a == b, rel
    print("ok    both ScriptCraft copies have the same hot-topics code")


if __name__ == "__main__":
    test_freshness()
    test_shapes_and_order()
    test_load_readers()
    test_match_and_attach()
    test_brief_reuses_rules()
    test_idea_seed_and_fallback()
    test_endpoint_errors_and_match()
    test_sync_plan()
    test_date_wins_over_broke_at()
    test_from_idea()
    test_script_shape_and_host_lines()
    test_length_autopick_and_hedges()
    test_script_from_idea_cli()
    test_copies_match()
    print("PASS  hot topics")
