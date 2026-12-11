"""Distinctive ideas and Lex Fridman (user, 2026-12-02):
- "during idea generation I want it to research the latest YouTube videos that may
  already cover that topic and come up with a distinctive take that could stand out
  as a few options and label that as 'distinctive' in the ideas list".
- "Add Lex Friedman to the list of interviews to auto search for video clips from."

No network, no model: YouTube, Claude and Grok are stand-ins. The ideas list runs in Chrome.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_distinctive_ideas.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="dist-settings-")) / "settings.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import web_gui  # noqa: E402
import explainer_interviews as xi  # noqa: E402

IDEAS = [
    {"title": "AI Benchmarks Explained for Everyone", "angle": "A plain walk through the charts.", "distinctive": False, "gap": "ignored"},
    {"title": "We Ran the Benchmarks on Your Real Tasks", "angle": "A test nobody ran.", "distinctive": True,
     "gap": "Every video reads the labs' charts; none tests the scores against a normal person's week."},
    {"title": "The Benchmark Nobody Talks About", "angle": "One overlooked test.", "distinctive": "true", "gap": "They all cover the same five."},
]


def check_generate() -> None:
    seen = {}

    def fake_yt(resource, params):
        seen.setdefault("yt", []).append((resource, dict(params)))
        if resource == "search":
            return {"items": [{"id": {"videoId": "vid00000001"}, "snippet": {"title": "AI Benchmarks EXPLAINED &amp; Ranked",
                               "channelTitle": "Tech Explainer", "publishedAt": "2026-11-20T00:00:00Z"}},
                              {"id": {"videoId": "vid00000002"}, "snippet": {"title": "Which AI is best? Benchmarks",
                               "channelTitle": "AI Daily", "publishedAt": "2026-11-28T00:00:00Z"}}]}
        if resource == "videos":
            return {"items": [{"id": "vid00000001", "statistics": {"viewCount": "1250000"}},
                              {"id": "vid00000002", "statistics": {"viewCount": "48000"}}]}
        raise AssertionError(resource)

    def fake_claude(system, user, **kw):
        if web_gui._cp.SCORE_MARK in system:   # the channel-performance scorer (its own test)
            return "[]"
        seen["claude_user"] = user
        return json.dumps(IDEAS)

    def fake_grok(system, user, **kw):
        seen["grok_user"] = user
        return json.dumps([{"title": "Grok idea", "angle": "x", "distinctive": True, "gap": "A gap Grok saw."}])
    keep = {k: getattr(web_gui, k) for k in ("_yt_data", "_anthropic_complete", "_grok_complete",
                                              "_fetch_top_youtube_ai_titles", "_save_idea_batch")}
    web_gui._yt_data = fake_yt
    web_gui._anthropic_complete = fake_claude
    web_gui._grok_complete = fake_grok
    web_gui._fetch_top_youtube_ai_titles = lambda n: []
    web_gui._save_idea_batch = lambda req, ideas, **kw: {"id": "test-batch-1234"}
    try:
        r = web_gui.app.test_client().post("/api/ideas/generate", json={"request": "AI benchmarks"})
        d = r.get_json()
    finally:
        for k, v in keep.items():
            setattr(web_gui, k, v)
    assert d["success"], d
    user = seen["claude_user"]
    assert "WHAT YOUTUBE ALREADY HAS ON THIS TOPIC" in user and '"AI Benchmarks EXPLAINED & Ranked" · Tech Explainer · 2026-11-20 · 1.2M views' in user, user[:800]
    # User 2026-12-02: every idea is distinctive and provocative (it was three distinctive takes).
    assert "DISTINCTIVE AND PROVOCATIVE, EVERY IDEA" in user and '"gap": what Roz says that those videos do not' in user
    assert "Also search the web for any newer YouTube videos" in user and seen["grok_user"] == user
    searches = [p for r_, p in seen["yt"] if r_ == "search"]
    assert searches[0]["q"] == "AI benchmarks" and {p["order"] for p in searches} == {"relevance", "viewCount"}
    ideas = d["ideas"]
    claude = [i for i in ideas if i["source"] != "Grok"]
    assert all(i["distinctive"] for i in claude), "every idea says what the existing videos miss"
    assert [i["gap"][:12] for i in claude] == ["ignored", "Every video ", "They all cov"], [i["gap"] for i in claude]
    assert ideas[-1]["source"] == "Grok" and ideas[-1]["distinctive"] and ideas[-1]["gap"] == "A gap Grok saw."
    assert d["topic_youtube"][0]["views"] == 1250000
    # Without YouTube access: the models are told to search for what is already out there.
    block = web_gui._distinctive_block([], True)
    assert block.startswith("Search the web for the newest YouTube videos on this topic first") and "EVERY IDEA" in block
    print("ok    ideas: the latest YouTube videos on the topic (relevance and most viewed, with views) go to Claude and "
          "Grok; every idea comes back with the gap it fills")


def check_page() -> None:
    import explainer_video as xv
    if not xv.find_chrome():
        print("skip  ideas list: no Chrome")
        return
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            for _ in range(200):
                if await ch.evaluate("document.readyState === 'complete' && typeof renderIdeas === 'function'"):
                    break
                await asyncio.sleep(0.1)
            ideas = [{"title": "Plain idea", "angle": "a", "source": "Claude Opus 5.5", "distinctive": False, "gap": ""},
                     {"title": "Bold idea", "angle": "b", "source": "Claude Opus 5.5", "distinctive": True, "gap": "Nobody tests it."}]
            return json.loads(await ch.evaluate(f"""(() => {{ _ideaGenState.ideas = {json.dumps(ideas)}; renderIdeas();
                const cards = Array.from(document.querySelectorAll('#ideaGenList .idea-card'));
                return JSON.stringify(cards.map(c => ({{d: c.classList.contains('distinctive'), t: c.querySelector('.idea-title').textContent,
                    gap: (c.querySelector('.idea-gap') || {{}}).textContent || ''}})));
            }})()"""))
    try:
        cards = asyncio.run(go())
    finally:
        srv.shutdown()
    assert cards[0] == {"d": False, "t": "Plain idea", "gap": ""}, cards
    assert cards[1]["d"] and cards[1]["t"] == "⭐ DISTINCTIVEBold idea" and cards[1]["gap"] == "Sets it apart: Nobody tests it.", cards
    page = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert page.count("angle: _ideaForBrief(idea)") == 2 and "(idea.gap ? ' What sets it apart: ' + idea.gap : '')" in page, "the brief keeps the take"
    print("ok    ideas list: a ⭐ DISTINCTIVE badge and what sets it apart; the brief is written with the take")


def check_lex() -> None:
    assert "Lex Fridman" in xi.DEFAULT_PEOPLE
    q = {x["person"]: x["q"] for x in xi.queries(["Lex Fridman", "Lex Friedman"])}
    assert q == {"Lex Fridman": "Lex Fridman Podcast", "Lex Friedman": "Lex Fridman Podcast"}, q
    old = {"people": ["Elon Musk", "Sam Altman"]}                                   # searched before Lex was added
    assert xi.people_for(old) == ["Elon Musk", "Sam Altman", "Lex Fridman", "All-In Podcast"]
    removed = {"people": ["Elon Musk"], "defaults_seen": list(xi.DEFAULT_PEOPLE)}  # the user took him out
    assert xi.people_for(removed) == ["Elon Musk"] and xi.people_for(None) == xi.DEFAULT_PEOPLE
    for app in APPS:
        src = (ROOT / app / "explainer_interviews.py").read_text(encoding="utf-8")
        assert '"Lex Fridman", "All-In Podcast"]' in src
    print("ok    Lex Fridman is searched for clips (as the Lex Fridman Podcast); a project searched before keeps its "
          "people and gains him; a person the user removed stays out")


if __name__ == "__main__":
    check_generate()
    check_page()
    check_lex()
    print("PASS  distinctive ideas and Lex Fridman")
