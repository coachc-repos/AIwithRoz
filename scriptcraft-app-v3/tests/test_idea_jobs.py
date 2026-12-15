"""Idea runs that come back (user, 2026-12-07): "The container version of the idea
generator online is not returning. It's getting errors." and "the idea generator is not
returning in the local version now as well -- is there a bottleneck online".

The cause was ours: since the idea packages (2026-12-02) Claude's batch is about 12,000
tokens and takes 2 to 4 minutes, but each request was cut off at 2 minutes and tried again,
then again without web search (8 minutes, no Claude ideas). On top of that the cloud closes
any request at 4 minutes, so the page there never saw an answer.

1. Long Claude calls stream: the timeout counts only silence, not a long reply.
2. The page starts a batch as a background job and asks how it is going.
3. Each model's ideas are scored as soon as they are in (Grok's while Claude still writes).

No network and no paid model: Claude, Grok, YouTube and the link checks are stand-ins.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_idea_jobs.py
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

_TMP = Path(tempfile.mkdtemp(prefix="idea-jobs-"))
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"] = str(_TMP / "idea_generator.json")
os.environ["SCRIPTCRAFT_CHANNEL_FEEDBACK_STATE"] = str(_TMP / "feedback.json")
os.environ["SCRIPTCRAFT_STUDIO_DATA_DIR"] = str(_TMP / "no-exports-here")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import web_gui  # noqa: E402
from linedrive_azure.agents import channel_performance as cp  # noqa: E402

web_gui._IDEAS_HISTORY_PATH = Path(os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"])
DIMS = list(cp.DIMENSIONS)


def idea(title: str) -> dict:
    return {"title": title, "angle": "Verdict: a take. Builds on: a report, Dec 1, 2026.", "claim": "A claim.",
            "sources": [{"title": "A report", "url": "https://example.org/" + title.split()[0].lower()}],
            "gap": "Roz's verdict.", "edge": "A true edge."}


CLAUDE = [idea("Claude One"), idea("Claude Two"), idea("Claude Three")]
GROK = [idea("Grok One"), idea("Grok Two")]


def score_reply(n: int, fail_title: str = "") -> str:
    return json.dumps({"ideas": [{
        "index": k, "kind": "news", "scores": {d: 5 for d in DIMS}, "reasons": {d: "ok" for d in DIMS},
        "roz_take": "Roz says so.", "same_take": 0, "action": "keep", "new_title": "", "new_title_b": "",
        "new_claim": "", "new_cold_open": "", "new_angle": "", "new_scores": {d: 0 for d in DIMS}} for k in range(n)]})


class Stubs:
    """Stand-ins for Claude, Grok, YouTube and the link checks, put back afterwards."""
    NAMES = ("_anthropic_complete", "_grok_complete", "_yt_data", "_check_link", "_fetch_top_youtube_ai_titles")

    def __init__(self, **over):
        self.keep = {k: getattr(web_gui, k) for k in self.NAMES}
        self.over = over

    def __enter__(self):
        web_gui._yt_data = lambda resource, params: {"items": []}
        web_gui._check_link = lambda url: "ok"
        web_gui._fetch_top_youtube_ai_titles = lambda n: []
        web_gui._YT_TOP.clear()
        for k, v in self.over.items():
            setattr(web_gui, k, v)
        return self

    def __exit__(self, *exc):
        for k, v in self.keep.items():
            setattr(web_gui, k, v)
        return False


def wait_job(c, jid: str, stages: list, limit: float = 30.0) -> dict:
    t0 = time.time()
    while time.time() - t0 < limit:
        d = c.get(f"/api/ideas/generate/{jid}").get_json()
        if not d.get("running"):
            return d
        if d.get("stage") and (not stages or stages[-1] != d["stage"]):
            stages.append(d["stage"])
        time.sleep(0.03)
    raise AssertionError(f"the job did not finish; stages: {stages}")


def check_stream() -> None:
    sent = {}

    def reply(text):
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn",
                               usage=SimpleNamespace(output_tokens=3))

    class Stream:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def get_final_message(self):
            return reply("streamed")

    class Msgs:
        def stream(self, **kw):
            sent["stream"] = kw
            return Stream()

        def create(self, **kw):
            sent["create"] = kw
            return reply("whole")

    class CreateOnly:
        def create(self, **kw):
            sent["create_only"] = kw
            return reply("no stream here")
    keep = web_gui._get_anthropic_client
    timeouts = []
    web_gui._get_anthropic_client = lambda timeout=60.0: timeouts.append(timeout) or SimpleNamespace(messages=Msgs())
    try:
        a = web_gui._anthropic_complete("s", "u", use_web_search=True, max_searches=8, timeout=120.0, stream=True,
                                        effort="medium", thinking=True, output_schema=cp.SCORE_SCHEMA)
        b = web_gui._anthropic_complete("s", "u", use_web_search=False)
        web_gui._get_anthropic_client = lambda timeout=60.0: SimpleNamespace(messages=CreateOnly())
        c = web_gui._anthropic_complete("s", "u", use_web_search=False, stream=True)
    finally:
        web_gui._get_anthropic_client = keep
    assert a == "streamed" and b == "whole" and c == "no stream here", (a, b, c)
    s = sent["stream"]
    assert s["tools"] and s["thinking"] == {"type": "adaptive"} and s["output_config"]["effort"] == "medium"
    assert s["output_config"]["format"]["schema"] == cp.SCORE_SCHEMA and timeouts[0] == 120.0
    assert "tools" not in sent["create"], "the other callers are unchanged (no stream unless asked)"
    print("ok    a streamed Claude call sends the same request (search, effort, thinking, JSON shape); the timeout "
          "then counts only silence; callers that do not ask keep the plain call")


def check_job() -> dict:
    order, lock = [], threading.Lock()
    grok_scored = threading.Event()

    def note(s):
        with lock:
            order.append(s)

    def fake_claude(system, user, **kw):
        if cp.SCORE_MARK in system:
            who = "grok" if "Grok One" in user else "claude"
            note("score " + who)
            if who == "grok":
                grok_scored.set()
            return score_reply(3 if who == "claude" else 2)
        note("claude writing")
        overlapped = grok_scored.wait(10)
        time.sleep(0.6)                               # long enough for the page to see this stage
        note("claude done" if overlapped else "claude done (no overlap)")
        return json.dumps(CLAUDE)

    def fake_grok(system, user, **kw):
        time.sleep(0.3)
        note("grok done")
        return json.dumps(GROK)
    c = web_gui.app.test_client()
    stages = []
    with Stubs(_anthropic_complete=fake_claude, _grok_complete=fake_grok):
        r = c.post("/api/ideas/generate", json={"request": "AI 2027", "background": True})
        body = r.get_json()
        assert r.status_code == 200 and body["success"] and body["job"] and "ideas" not in body, body
        d = wait_job(c, body["job"], stages)
    assert d["success"] and d["running"] is False, d
    titles = [i["title"] for i in d["ideas"]]
    assert titles == ["Claude One", "Claude Two", "Claude Three", "Grok One", "Grok Two"], titles
    assert all(i.get("scores") and i.get("verified") for i in d["ideas"])
    assert order.index("score grok") < order.index("claude done"), order
    assert "claude done (no overlap)" not in order and order[-1] == "score claude", order
    sc = d["scoring"]
    assert sc["scored"] == 5 and sc["dropped"] == [] and sc["unverified"] == 0 and sc["cutoff"] and sc["searched"] == 0, sc
    assert any(s.startswith("Claude and Grok are each writing 10 ideas") for s in stages), stages
    assert "Grok wrote 2 ideas, scoring them; Claude is still writing…" in stages, stages
    hist = json.loads(Path(os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"]).read_text())
    assert any(b["id"] == d["batch_id"] for b in (hist.get("batches") if isinstance(hist, dict) else hist)), \
        "the batch is saved, so Recent has it even if the page was closed"
    print("ok    background job: the page gets a job id at once and asks how it is going (stages: "
          + " | ".join(stages[:4]) + "); Grok's ideas were scored while Claude was still writing; Claude's first, "
          "then Grok's; the batch saved")
    return d


def check_sync_mode() -> None:
    with Stubs(_anthropic_complete=lambda system, user, **kw: (score_reply(3) if cp.SCORE_MARK in system
                                                                 else json.dumps(CLAUDE)),
               _grok_complete=lambda system, user, **kw: json.dumps(GROK)):
        d = web_gui.app.test_client().post("/api/ideas/generate", json={"request": "AI 2027"}).get_json()
    assert d["success"] and len(d["ideas"]) == 5 and "job" not in d, d
    print("ok    without background the route still answers in one request (the tests and old pages)")


def check_failures() -> None:
    c = web_gui.app.test_client()

    def claude_down(system, user, **kw):
        if cp.SCORE_MARK in system:
            return score_reply(2)
        raise RuntimeError("Request timed out or interrupted.")
    with Stubs(_anthropic_complete=claude_down, _grok_complete=lambda system, user, **kw: json.dumps(GROK)):
        d = wait_job(c, c.post("/api/ideas/generate", json={"request": "x", "background": True}).get_json()["job"], [])
    assert d["success"] and [i["title"] for i in d["ideas"]] == ["Grok One", "Grok Two"], d
    assert any("Claude Opus 5.5 failed: Request timed out" in w for w in d["warnings"]), d["warnings"]

    def grok_scoring_down(system, user, **kw):
        if cp.SCORE_MARK in system:
            if "Grok One" in user:
                raise RuntimeError("overloaded")
            return score_reply(3)
        return json.dumps(CLAUDE)
    with Stubs(_anthropic_complete=grok_scoring_down, _grok_complete=lambda system, user, **kw: json.dumps(GROK)):
        d = wait_job(c, c.post("/api/ideas/generate", json={"request": "x", "background": True}).get_json()["job"], [])
    assert d["success"] and len(d["ideas"]) == 5 and d["scoring"]["scored"] == 3, d["scoring"]
    assert any(w.startswith("Grok's ideas were not scored (Scoring skipped: overloaded") for w in d["warnings"]), d["warnings"]

    def boom(n):
        raise ValueError("YouTube said no")
    with Stubs(_fetch_top_youtube_ai_titles=boom):
        d = wait_job(c, c.post("/api/ideas/generate", json={"request": "x", "background": True}).get_json()["job"], [])
    assert d["success"] is False and d["error"] == "Idea generation failed: YouTube said no", d
    with Stubs(_anthropic_complete=lambda *a, **k: "no json", _grok_complete=lambda *a, **k: "no json"):
        d = wait_job(c, c.post("/api/ideas/generate", json={"request": "x", "background": True}).get_json()["job"], [])
    assert d["success"] is False and "No parseable ideas" in d["error"], d
    r = c.get("/api/ideas/generate/nosuchjob")
    assert r.status_code == 404 and "under Recent" in r.get_json()["error"]
    print("ok    a model that fails or times out leaves the other's ideas and a warning; one model's scoring failing "
          "is named; a run that breaks or finds nothing says so; an unknown run points to Recent")


def check_merge() -> None:
    m = web_gui._merge_scoring([
        {"scored": 8, "sharpened": 2, "dropped": ["a"], "shown_below_cutoff": 0, "unverified": 1, "cutoff": 60, "searched": 8},
        {"scored": 6, "sharpened": 1, "dropped": ["b", "c"], "shown_below_cutoff": 3, "unverified": 2, "cutoff": 60, "searched": 0}])
    assert m == {"scored": 14, "sharpened": 3, "dropped": ["a", "b", "c"], "shown_below_cutoff": 3, "unverified": 3,
                 "cutoff": 60, "searched": 8}, m
    one = {"scored": 0, "error": "Scoring skipped: x"}
    assert web_gui._merge_scoring([one]) is one and web_gui._merge_scoring([]) == {}
    print("ok    the two scoring reports add up into one for the status line")


def check_page() -> None:
    import explainer_video as xv
    if not xv.find_chrome():
        print("skip  page: no Chrome")
        return
    from werkzeug.serving import make_server

    def slow_claude(system, user, **kw):
        if cp.SCORE_MARK in system:
            return score_reply(3 if "Claude One" in user else 2)
        time.sleep(4.0)                               # past the page's first check at 3 s
        return json.dumps(CLAUDE)
    with Stubs(_anthropic_complete=slow_claude, _grok_complete=lambda system, user, **kw: json.dumps(GROK)):
        srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
        threading.Thread(target=srv.serve_forever, daemon=True).start()

        async def go():
            exe, hn = xv.find_chrome()
            async with xv._Chrome(exe, hn) as ch:
                await ch.call("Page.enable", {}, page=True)
                await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
                for _ in range(200):
                    if await ch.evaluate("document.readyState === 'complete' && typeof generateIdeas === 'function'"):
                        break
                    await asyncio.sleep(0.1)
                await ch.evaluate("(() => { document.getElementById('ideaGenRequest').value = 'AI 2027'; "
                                  "window._run = generateIdeas(); return 1; })()")
                seen = []
                for _ in range(300):
                    t = await ch.evaluate("document.getElementById('ideaGenStatus').textContent")
                    if t and (not seen or seen[-1] != t):
                        seen.append(t)
                    if t.startswith("✨") or t.startswith("❌"):
                        break
                    await asyncio.sleep(0.1)
                cards = await ch.evaluate("document.querySelectorAll('#ideaGenList .idea-card').length")
                return seen, cards
        try:
            seen, cards = asyncio.run(go())
        finally:
            srv.shutdown()
    assert "brainstorming with Claude Opus 5.5 + Grok" in seen[0], seen       # (2026-12-15: the bar says how long)
    assert any(t.startswith("⏳ Grok wrote 2 ideas, scoring them; Claude is still writing") for t in seen), seen
    assert seen[-1].startswith("✨ 5 ideas") and "Scored on five channel measures" in seen[-1] and cards == 5, (seen, cards)
    print("ok    page: Generate starts the run, shows each stage (" + seen[1][:60].rstrip("…") + "…), then the 5 ideas")


def check_sync() -> None:
    for rel in ("web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    print("ok    the container has the same code")


if __name__ == "__main__":
    check_stream()
    check_job()
    check_sync_mode()
    check_failures()
    check_merge()
    check_page()
    check_sync()
    print("PASS  idea runs come back: streamed Claude calls, a background job the page checks on, scoring as each "
          "model finishes")
