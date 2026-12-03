"""Provocative ideas and shaping one idea (user, 2026-12-02):
- "I want some of the idea to be very provocative so not just distinctive but ones that
  are edgy, controversial, or counter intuitive."
- "I want to be able to pick one idea and shape it so when I select one of the idea bring
  up a refinement edit box so I can change a few things" (their example: jobs are
  overdone; widen it to money, entertainment, the future of work, investments...).

No network, no model: Claude and Grok are stand-ins. The ideas list runs in Chrome.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_provocative_ideas.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
import threading
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="provocative-ideas-"))
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(_TMP / "settings.json")
os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"] = str(_TMP / "idea_generator.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import web_gui  # noqa: E402

JOBS = {"title": "What 5 AI Reports Say About Your Job (and Where They Split)",
        "angle": "Explainer: five reports, one question. Covers: Stanford, McKinsey, WEF.",
        "source": "Claude Opus 5.5", "distinctive": True, "gap": "Nobody puts the five side by side.",
        "provocative": False, "edge": ""}


def check_generate() -> None:
    seen = {}
    ideas = [
        {"title": "Plain", "angle": "a", "distinctive": False, "gap": "", "provocative": False, "edge": "ignored"},
        {"title": "Different", "angle": "b", "distinctive": True, "gap": "A gap.", "provocative": False, "edge": ""},
        {"title": "AI Made Your Rent Go Up", "angle": "c", "distinctive": False, "gap": "",
         "provocative": "true", "edge": "Data-centre power demand is in the utility filings."},
        {"title": "Both", "angle": "d", "distinctive": True, "gap": "Another gap.", "provocative": True, "edge": "A true edge."},
        {"title": "Not really", "angle": "e", "distinctive": False, "gap": "", "provocative": "false", "edge": "dropped"},
    ]

    def fake_claude(system, user, **kw):
        if web_gui._cp.SCORE_MARK in system:   # the channel-performance scorer (its own test)
            return "[]"
        seen["user"] = user
        return json.dumps(ideas)
    keep = {k: getattr(web_gui, k) for k in ("_yt_data", "_anthropic_complete", "_grok_complete",
                                              "_fetch_top_youtube_ai_titles", "_save_idea_batch")}
    web_gui._yt_data = lambda resource, params: {"items": []}
    web_gui._anthropic_complete = fake_claude
    web_gui._grok_complete = lambda system, user, **kw: "[]"
    web_gui._fetch_top_youtube_ai_titles = lambda n: []
    web_gui._save_idea_batch = lambda req, ideas, **kw: {"id": "test-batch"}
    try:
        d = web_gui.app.test_client().post("/api/ideas/generate", json={"request": "AI reports"}).get_json()
    finally:
        for k, v in keep.items():
            setattr(web_gui, k, v)
    assert d["success"], d
    user = seen["user"]
    # User 2026-12-02: every idea is provocative (it was at least three), and backed by a linked fact.
    assert "DISTINCTIVE AND PROVOCATIVE, EVERY IDEA" in user and '"edge": the provocative claim and the fact it stands on' in user
    assert "never invented" in user and '"sources"' in user
    assert "money, investments" in user and "AI taking your job" in user, "pull levers beyond jobs"
    got = {i["title"]: (i["provocative"], i["edge"]) for i in d["ideas"]}
    assert got["AI Made Your Rent Go Up"] == (True, "Data-centre power demand is in the utility filings.")
    assert got["Different"] == (False, "") and got["Plain"] == (True, "ignored"), "the flag follows the edge line"
    print("ok    ideas: every idea is asked to be provocative (edgy, controversial or counter-intuitive, and true), "
          "with its edge line kept")


def check_refine() -> None:
    hist = Path(os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"])
    web_gui._IDEAS_HISTORY_PATH = hist
    old = dict(JOBS, brief="An old brief", brief_format="explainer")
    hist.write_text(json.dumps([{"id": "b1", "request": "AI reports", "ideas": [old, {"title": "Other", "angle": "x"}]}]))
    seen = {}
    new = {"title": "5 AI Reports, 6 Ways Your Money and Life Change",
           "angle": "Explainer: beyond jobs. Covers: Stanford AI Index, IMF.", "distinctive": True,
           "gap": "Everyone covers jobs; nobody covers rent and repairs.", "provocative": True,
           "edge": "Robot maintenance pays more than the jobs it replaces, per BLS."}

    def fake_claude(system, user, **kw):
        if web_gui._cp.SCORE_MARK in system:   # the reshaped idea is scored (score only)
            seen["scored"] = (system, user)
            dims = web_gui._cp.DIMENSIONS
            return json.dumps({"ideas": [{"index": 0, "kind": "report_breakdown", "scores": dict(zip(dims, (5, 4, 3, 3, 4))),
                                          "reasons": {x: "why" for x in dims}, "roz_take": "Roz says the raise is real.",
                                          "same_take": 0, "action": "keep", "new_title": "", "new_title_b": "",
                                          "new_claim": "", "new_cold_open": "", "new_angle": "",
                                          "new_scores": {x: 0 for x in dims}}]})
        seen.update(system=system, user=user, kw=kw)
        return "```json\n" + json.dumps(new) + "\n```"
    keep = web_gui._anthropic_complete
    keep_yt = web_gui._yt_data
    web_gui._yt_data = lambda resource, params: {"items": []}        # no YouTube in tests
    web_gui._anthropic_complete = fake_claude
    c = web_gui.app.test_client()
    note = "Jobs are overdone. Widen it to money, entertainment, robot maintenance, slop editing, investments."
    try:
        r = c.post("/api/ideas/refine", json={"idea": JOBS, "instructions": note, "request": "AI reports", "batch_id": "b1"})
        d = r.get_json()
        assert c.post("/api/ideas/refine", json={"idea": JOBS, "instructions": "  "}).status_code == 400
        assert c.post("/api/ideas/refine", json={"idea": {}, "instructions": note}).status_code == 400
        web_gui._anthropic_complete = lambda *a, **k: "no json here"
        bad = c.post("/api/ideas/refine", json={"idea": JOBS, "instructions": note})
        assert bad.status_code == 500 and "Could not reshape" in bad.get_json()["error"]
    finally:
        web_gui._anthropic_complete = keep
        web_gui._yt_data = keep_yt
    assert d["success"] and d["saved"], d
    assert d["idea"]["title"] == new["title"] and d["idea"]["edge"].startswith("Robot") and d["idea"]["source"] == "Claude Opus 5.5"
    assert JOBS["title"] in seen["user"] and note in seen["user"] and "Nobody puts the five" in seen["user"]
    assert "Never invent a number" in seen["system"] and seen["kw"]["use_web_search"] and seen["kw"]["model"] == web_gui.IDEA_MODEL
    batch = json.loads(hist.read_text())[0]
    assert batch["ideas"][0]["title"] == new["title"] and "brief" not in batch["ideas"][0], "the old brief was for the old idea"
    assert batch["ideas"][0]["source"] == "Claude Opus 5.5" and batch["ideas"][1]["title"] == "Other"
    assert "SCORE ONLY" in seen["scored"][0] and new["title"] in seen["scored"][1], "scored, not rewritten"
    want = web_gui._cp.total_score(dict(zip(web_gui._cp.DIMENSIONS, (5, 4, 3, 3, 4))))
    assert d["idea"]["scores"]["tension"] == 5 and d["idea"]["score"] == want, d["idea"]
    assert batch["ideas"][0]["score"] == want and batch["ideas"][0]["roz_take"] == "Roz says the raise is real."
    assert d["idea"]["verified"] is False and d["idea"]["verify_note"] == "no source link opens", "no source: unverified"
    assert "CHANNEL TITLE RULES" in seen["system"]
    # ↺ Undo puts the old idea back, brief and all, without calling Claude.
    web_gui._anthropic_complete = lambda *a, **k: (_ for _ in ()).throw(AssertionError("no Claude call on Undo"))
    try:
        u = c.post("/api/ideas/refine", json={"idea": d["idea"], "restore": old, "batch_id": "b1"}).get_json()
    finally:
        web_gui._anthropic_complete = keep
    assert u["success"] and u["saved"]
    back = json.loads(hist.read_text())[0]["ideas"][0]
    assert back["title"] == JOBS["title"] and back["brief"] == "An old brief" and back["brief_format"] == "explainer", back
    print("ok    ✏️ shape an idea: Claude (web search on) rewrites it with your note, it is saved in place of the old one "
          "(old brief dropped); ↺ Undo puts the old idea and its brief back; an empty note or a bad reply says so")


def check_page() -> None:
    import explainer_video as xv
    if not xv.find_chrome():
        print("skip  ideas list: no Chrome")
        return
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    reshaped = {"title": "Your Money, Not Your Job", "angle": "new", "distinctive": False, "gap": "",
                "provocative": True, "edge": "A true edge."}

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            for _ in range(200):
                if await ch.evaluate("document.readyState === 'complete' && typeof refineSelectedIdea === 'function'"):
                    break
                await asyncio.sleep(0.1)
            ideas = [{"title": "Hot take", "angle": "h", "source": "Claude Opus 5.5", "provocative": True, "edge": "It stands on a fact."},
                     dict(JOBS, brief="old brief")]
            return json.loads(await ch.evaluate(f"""(async () => {{
                const out = {{}};
                const sent = [];
                window.fetch = async (url, opts) => {{ sent.push([url, JSON.parse(opts.body)]);
                    const b = JSON.parse(opts.body);
                    return {{ json: async () => b.restore ? {{success: true, idea: b.restore, saved: true}}
                                                          : {{success: true, idea: {json.dumps(reshaped)}, saved: true}} }}; }};
                _ideaGenState.ideas = {json.dumps(ideas)}; _ideaGenState.batchId = 'b1'; _ideaGenState.request = 'AI reports';
                renderIdeas();
                const c0 = document.querySelector('#ideaGenList .idea-card');
                out.hot = {{p: c0.classList.contains('provocative'), t: c0.querySelector('.idea-title').textContent,
                           edge: (c0.querySelector('.idea-edge') || {{}}).textContent || ''}};
                const box = document.getElementById('ideaRefineBox');
                out.boxBefore = box.style.display;
                selectIdea(1);
                out.boxAfter = box.style.display;
                out.undoBefore = document.getElementById('ideaRefineUndoBtn').style.display;
                out.placeholder = document.getElementById('ideaRefineText').placeholder;
                await refineSelectedIdea();
                out.emptyNote = document.getElementById('ideaRefineStatus').textContent;
                document.getElementById('ideaRefineText').value = 'Widen it beyond jobs.';
                await refineSelectedIdea();
                out.sent = sent[0][1];
                const c1 = document.querySelectorAll('#ideaGenList .idea-card')[1];
                out.after = {{t: c1.querySelector('.idea-title').textContent, sel: c1.classList.contains('selected'),
                             brief: _ideaGenState.ideas[1].brief || '', src: _ideaGenState.ideas[1].source,
                             label: document.getElementById('ideaGenUseLabel').textContent,
                             btn: document.getElementById('ideaGenUseBtn').textContent,
                             undo: document.getElementById('ideaRefineUndoBtn').style.display,
                             status: document.getElementById('ideaRefineStatus').textContent}};
                await undoRefineIdea();
                out.undoSent = sent[1][1];
                out.undone = {{t: _ideaGenState.ideas[1].title, brief: _ideaGenState.ideas[1].brief,
                              undo: document.getElementById('ideaRefineUndoBtn').style.display}};
                out.briefAngle = _ideaForBrief(_ideaGenState.ideas[0]);
                loadIdeaBatch && (_ideaGenState.batches = [{{id: 'b2', ideas: [], request: 'x'}}]);
                loadIdeaBatch('b2');
                out.boxReset = box.style.display;
                return JSON.stringify(out);
            }})()""", await_promise=True))
    try:
        out = asyncio.run(go())
    finally:
        srv.shutdown()
    assert out["hot"] == {"p": True, "t": "🔥 PROVOCATIVEHot take", "edge": "The edge: It stands on a fact."}, out["hot"]
    assert out["boxBefore"] == "none" and out["boxAfter"] == "block" and out["undoBefore"] == "none", out
    assert "money" in out["placeholder"] and out["emptyNote"] == "Say what to change first.", out
    s = out["sent"]
    assert s["instructions"] == "Widen it beyond jobs." and s["idea"]["title"] == JOBS["title"] and s["batch_id"] == "b1", s
    a = out["after"]
    assert a["t"] == "🔥 PROVOCATIVEYour Money, Not Your Job" and a["sel"] and a["brief"] == "" and a["src"] == "Claude Opus 5.5", a
    assert a["label"] == "Your Money, Not Your Job" and "Write brief" in a["btn"] and a["undo"] == "inline-block", a
    assert a["status"].startswith("✅ Reshaped and saved"), a
    assert out["undoSent"]["restore"]["title"] == JOBS["title"] and out["undoSent"]["idea"]["title"] == "Your Money, Not Your Job"
    assert out["undone"] == {"t": JOBS["title"], "brief": "old brief", "undo": "none"}, out["undone"]
    assert out["briefAngle"] == "h The edge: It stands on a fact.", out["briefAngle"]
    assert out["boxReset"] == "none", "a new list hides the box"
    page = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert page.count("angle: _ideaForBrief(idea)") == 2, "both brief calls carry the gap and the edge"
    print("ok    ideas list: a 🔥 PROVOCATIVE badge and its edge; selecting an idea opens ✏️ Shape this idea; the "
          "reshaped idea replaces the card (selected, old brief gone) and ↺ Undo brings the old one back")


if __name__ == "__main__":
    check_generate()
    check_refine()
    check_page()
    print("PASS  provocative ideas and shaping one idea")
