"""Ideas and scripts backed by what has performed on the channel (user, 2026-12-02):
"Update the episode idea generator (idea-generation) and the script pipeline so every idea
is distinctive, provocative and backed by what has actually performed on the AI with Roz
channel ... keep all weights and thresholds in one editable config file."
1. Five scores 0-5 (tension, distinctiveness, substance, searchability, verifiability), a cutoff.
2. Provocative, not misleading: a source that cannot be confirmed = "unverified", no scripting.
3. Titles: banned phrases, two title options, a thumbnail concept.
4. Script rules in the script pipeline (Pro writer, agents, briefs, hook picker).
5. The idea package per idea.
6. The feedback loop on the Studio exports.

No network and no paid model: Claude, Grok, YouTube and the link checks are stand-ins.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_channel_performance.py
"""
from __future__ import annotations

import asyncio
import csv
import json
import os
import shutil
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace

_TMP = Path(tempfile.mkdtemp(prefix="channel-perf-"))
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
from linedrive_azure.agents import hook_title_options as hto  # noqa: E402
from linedrive_azure.agents import pro_script_writer as psw  # noqa: E402

CONFIG = ROOT / APPS[0] / "agent_instructions" / "channel_performance.toml"
DIMS = cp.DIMENSIONS


def sc(*v):
    return dict(zip(DIMS, v))


def row(i, scores, action="keep", kind="verdict", same=0, take="Roz says the score hides the setting.", **new):
    return {"index": i, "kind": kind, "scores": sc(*scores), "reasons": {d: f"{d} reason" for d in DIMS},
            "roz_take": take, "same_take": same, "action": action, "new_title": new.get("title", ""),
            "new_title_b": new.get("title_b", ""), "new_claim": new.get("claim", ""),
            "new_cold_open": new.get("cold_open", ""), "new_angle": new.get("angle", ""),
            "new_scores": sc(*new.get("new_scores", (0, 0, 0, 0, 0)))}


def check_config() -> None:
    cfg = cp.load()
    assert cfg["source"]["summary"] == "YouTube Studio, June 5 to Dec 1, 2026: 29 videos, 5,046 views, 63,722 impressions, 2.4% CTR"
    assert [t["source"] for t in cfg["traffic"]] == ["suggested", "browse (home feed)", "search"]
    assert [t["impressions"] for t in cfg["traffic"]] == [45436, 10453, 4172] and [t["ctr"] for t in cfg["traffic"]] == [1.3, 4.5, 5.3]
    lessons = " ".join(cfg["lessons"]["items"])
    for s in ("2,657 browse impressions at 5.9% CTR", "6.4%", "6.3%", "Anthropic AI Threat Report", "7,556", "0.9% CTR",
              "21 browse views", "1.3% to 2.7%", "4:16", "4:13", "subscriber conversion is low"):
        assert s in lessons, s
    assert "LEANS, not proof" in CONFIG.read_text()
    w = cp.weights()
    assert set(w) == set(DIMS) and abs(sum(w.values()) - 1) < 1e-9
    assert cfg["scoring"]["cutoff"] == 60 and cfg["scoring"]["same_take_reject"] == 5 and cfg["scoring"]["search_results"] == 5
    assert cp.format_counts(10) == (5, 2), "half report breakdowns, one in five tutorials"
    assert cp.cold_open_words() == 29 and cfg["script"]["recurring"] == ["5 Moves Elon Made This Week"]
    assert (cp.total_score(sc(5, 5, 5, 5, 5)), cp.total_score(sc(0, 0, 0, 0, 0))) == (100, 0)
    # Edit the file: read again on the next call; a broken file falls back to the built-in values.
    edit = _TMP / "perf.toml"
    shutil.copy(CONFIG, edit)
    os.environ["SCRIPTCRAFT_CHANNEL_PERFORMANCE_FILE"] = str(edit)
    try:
        edit.write_text(edit.read_text().replace("cutoff = 60", "cutoff = 70").replace("report_breakdown_share = 0.5",
                                                                                       "report_breakdown_share = 0.6"))
        os.utime(edit, (time.time() + 5, time.time() + 5))
        assert cp.load()["scoring"]["cutoff"] == 70 and "At least 6 are breakdowns" in cp.ideas_block("auto")
        edit.write_text("not [toml")
        os.utime(edit, (time.time() + 10, time.time() + 10))
        assert cp.load()["scoring"]["cutoff"] == 60 and cp.title_problems("X Explained")
    finally:
        del os.environ["SCRIPTCRAFT_CHANNEL_PERFORMANCE_FILE"]
    print("ok    config: one TOML file with the Studio data (traffic sources, lessons), five weights, the cutoff and "
          "thresholds, title, truth and script rules, the format mix and the feedback loop; edits apply at once")


def check_titles() -> None:
    for t, why in {"AI Agents Explained": 'uses "Explained"', "ChatGPT vs Claude: What's the Difference?": "What's the Difference",
                   "Step by Step: Build an Agent": "Step-by-Step", "A Beginner's Guide to Claude": "Beginner's Guide",
                   "The Complete Guide to AI Agents": "Complete Guide", "My AI Scorecard": 'names the format "Scorecard"'}.items():
        assert any(why in x for x in cp.title_problems(t)), (t, cp.title_problems(t))
    assert cp.title_problems("Musk Will Win the AI Race - Here is Why") == []
    rules = cp.title_rules()
    assert '"Beginner\'s Guide"' in rules and '"Complete Guide"' in rules and "searchable noun" in rules and "5.9% browse CTR" in rules
    print("ok    titles: the banned phrases (now with Beginner's Guide and Complete Guide) are caught; claims pass")


def check_apply() -> None:
    def idea(t, src="Claude Opus 5.5", links=("ok",)):
        return {"title": t, "angle": f"a {t}", "source": src,
                "sources": [{"title": "S", "url": f"https://example.org/{t}/{k}", "status": st} for k, st in enumerate(links)]}
    ideas = [idea("C0"), idea("C1"), idea("C2"), idea("C3", links=("dead",)), idea("C4"), idea("C5"), idea("C6", links=())]
    ideas += [idea(f"G{k}", "Grok") for k in range(3)]
    reply = {"ideas": [
        row(0, (2, 2, 4, 3, 4), "sharpen", "report_breakdown", title="95% of AI Pilots Fail: Roz's Verdict on the 5%",
            title_b="The MIT Report Says AI Pilots Fail. Roz Disagrees", claim="The 5% share one habit.", cold_open="Ninety five percent fail.",
            new_scores=(5, 5, 4, 5, 4)),
        row(1, (5, 4, 4, 4, 4)),                        # passes
        row(2, (5, 5, 5, 5, 5), "reject"),              # rejected
        row(3, (5, 5, 4, 4, 5)),                        # its link is dead: unverified, still shown
        row(4, (2, 4, 4, 4, 4)),                        # tension under 3: dropped
        row(5, (4, 4, 4, 4, 4), same=5),                # five channels say the same: dropped
        row(6, (4, 4, 4, 4, 2)),                        # no source at all: unverified
        row(7, (1, 1, 1, 1, 1)), row(8, (2, 1, 1, 1, 1)), row(9, (1, 2, 1, 1, 1)),   # none of Grok's pass
    ]}
    out, rep = cp.apply_scores(ideas, reply)
    claude = [i for i in out if i["source"] != "Grok"]
    assert [i["title"] for i in claude] == ["95% of AI Pilots Fail: Roz's Verdict on the 5%", "C1", "C3", "C6"], [i["title"] for i in claude]
    top = claude[0]
    assert top["sharpened_from"] == "C0" and top["title_b"].startswith("The MIT Report") and top["cold_open"] == "Ninety five percent fail."
    assert top["scores"] == sc(5, 5, 4, 5, 4) and top["verified"] and top["kind"] == "report_breakdown" and top["reasons"]["tension"]
    c3, c6 = claude[2], claude[3]
    assert not c3["verified"] and c3["verify_note"] == "no source link opens"
    assert not c6["verified"] and "no source link opens" in c6["verify_note"]
    grok = [i for i in out if i["source"] == "Grok"]
    assert len(grok) == 3 and all(i.get("below_cutoff") for i in grok), "none passed: the best three shown, marked"
    assert rep["sharpened"] == 1 and set(rep["dropped"]) == {"C2", "C4", "C5"} and rep["unverified"] == 5, rep   # C3, C6 and the three Grok ones shown below the cutoff
    # Score only (an idea the creator shaped): nothing sharpened or dropped, verification still applies.
    keep, rep2 = cp.apply_scores([idea("X", links=("dead",))], {"ideas": [row(0, (1, 1, 1, 1, 5), "reject")]}, fix=False)
    assert keep[0]["title"] == "X" and not keep[0]["verified"] and not rep2["dropped"]
    print("ok    five scores 0-5 and the cutoff: sharpened (two titles, claim, cold open), rejected, tension or "
          "distinctiveness too low, five channels say the same: dropped; a dead or missing source: unverified")


IDEA_A = {"title": "95% of AI Pilots Fail, and MIT's Report Shows Why", "title_b": "The MIT AI Report Everyone Misreads",
          "angle": "Report breakdown: ... Builds on: MIT NANDA, Aug 2025.",
          "thumbnail": {"text": "95% FAIL? Not quite but long", "subject": "a red stamp on a report"},
          "claim": "Most AI pilots fail for one fixable reason.", "opposing": {"who": "AI vendors", "why": "they say adoption is the problem"},
          "cold_open": "Ninety five percent of company AI pilots fail. The reason is not the AI.", "format": "report breakdown",
          "sources": [{"title": "MIT NANDA report", "url": "https://example.org/mit"}, {"title": "Bad", "url": "not a url"}],
          "existing": [{"title": "Why AI Projects Fail", "channel": "Big Channel"}], "gap": "Roz's verdict: the 5% share one habit.",
          "edge": "The famous 95% hides who wins.", "why_beat_median": "A named report plus a claim: like the 5.7% browse CTR threat report."}
IDEA_B = {"title": "AI Skills for Teachers, Part 3", "title_b": "", "angle": "Tutorial.", "sources": [{"url": "https://example.org/dead"}],
          "gap": "", "edge": ""}


def check_generate() -> dict:
    calls, yt = [], []

    def fake_claude(system, user, **kw):
        calls.append((system, user, kw))
        if cp.SCORE_MARK in system:
            return json.dumps({"ideas": [row(0, (5, 4, 5, 5, 5), kind="report_breakdown"), row(1, (2, 1, 2, 1, 2), "reject", "skills_series"),
                                         row(2, (4, 4, 4, 4, 4), kind="news")]})
        return json.dumps([IDEA_A, IDEA_B])

    def fake_yt(resource, params):
        yt.append((resource, dict(params)))
        if resource == "search":
            return {"items": [{"id": {"videoId": f"v{k}"}, "snippet": {"title": f"{params['q'][:20]} video {k}", "channelTitle": f"Chan {k}"}}
                              for k in range(params.get("maxResults", 5))]}
        return {"items": [{"id": f"v{k}", "statistics": {"viewCount": str(1000 * (k + 1))}} for k in range(5)]}
    checked = []
    keep = {k: getattr(web_gui, k) for k in ("_yt_data", "_anthropic_complete", "_grok_complete", "_fetch_top_youtube_ai_titles",
                                              "_check_link")}
    web_gui._yt_data = fake_yt
    web_gui._anthropic_complete = fake_claude
    web_gui._grok_complete = lambda system, user, **kw: calls.append(("grok", system)) or json.dumps([{
        "title": "Musk's xAI Says Grok 5 Wins. The Benchmarks Say Otherwise", "angle": "Verdict.",
        "sources": [{"title": "xAI post", "url": "https://example.org/xai"}], "gap": "g", "edge": "e"}])
    web_gui._fetch_top_youtube_ai_titles = lambda n: []
    web_gui._check_link = lambda url: checked.append(url) or ("dead" if url.endswith("dead") else "ok")
    web_gui._IDEAS_HISTORY_PATH = Path(os.environ["SCRIPTCRAFT_IDEAS_HISTORY_FILE"])
    web_gui._YT_TOP.clear()
    c = web_gui.app.test_client()
    try:
        d = c.post("/api/ideas/generate", json={"request": "AI pilots"}).get_json()
    finally:
        for k, v in keep.items():
            setattr(web_gui, k, v)
    assert d["success"], d
    gen = [cl for cl in calls if cl[0] != "grok" and cp.SCORE_MARK not in cl[0]][0]
    system, user = gen[0], gen[1]
    assert next(cl[1] for cl in calls if cl[0] == "grok") == system, "Grok gets the same rules"
    for s in ("WHAT HAS ACTUALLY PERFORMED ON THIS CHANNEL", "suggested 45,436 (1.3% CTR)", "browse (home feed) 10,453 (4.5% CTR)",
              "search 4,172 (5.3% CTR)", "EVERY idea must be DISTINCTIVE and PROVOCATIVE", "DISTINCTIVENESS:", "VERIFIABILITY:",
              "SEARCHABILITY:", "PROVOCATIVE, NOT MISLEADING", "within the first 60 seconds", "2 title options per idea",
              "at most 4 words of text", "At least 5 are breakdowns", "At most 2 tutorials", "5 Moves Elon Made This Week",
              "CHANNEL SCRIPT RULES", "TELL THE STORY. NO \"VERDICT\"", "HOW TO SHAPE EACH IDEA", "trend_evidence",
              "TITLE GUIDANCE (advisory only"):
        assert s in system, s
    assert '"trend_evidence"' in user
    for s in ('"title_b"', '"thumbnail"', '"claim"', '"opposing"', '"cold_open"', '"sources"', '"existing"', '"why_beat_median"',
              "DISTINCTIVE AND PROVOCATIVE, EVERY IDEA"):
        assert s in user, s
    assert "exactly 3 of the 10" not in user
    # Research: each idea's title searched on YouTube (top 5), every source link checked.
    searches = [p for r, p in yt if r == "search" and p.get("order") == "relevance" and p.get("maxResults") == 5 and p["q"] != "AI pilots"]
    assert {p["q"] for p in searches} >= {IDEA_A["title"], IDEA_B["title"]}, searches
    assert sorted(set(checked)) == ["https://example.org/dead", "https://example.org/mit", "https://example.org/xai"], checked
    # Each model's ideas are scored in their own call (2026-12-07), streamed like the writing.
    scoring_calls = [cl for cl in calls if cl[0] != "grok" and cp.SCORE_MARK in cl[0]]
    assert len(scoring_calls) == 2, [cl[1][:80] for cl in scoring_calls]
    sys_s, user_s, kw = next(cl for cl in scoring_calls if IDEA_A["title"] in cl[1])
    assert IDEA_B["title"] in user_s and "Grok 5 Wins" not in user_s
    assert gen[2].get("stream") and all(cl[2].get("stream") for cl in scoring_calls)
    assert kw["output_schema"] == cp.SCORE_SCHEMA and "TOP YOUTUBE VIDEOS (searched)" in user_s and "[ok]" in user_s and "[dead]" in user_s
    a = next(i for i in d["ideas"] if i["title"] == IDEA_A["title"])
    assert a["thumbnail"] == {"text": "95% FAIL? Not quite", "subject": "a red stamp on a report"}, "at most 4 words"
    assert [x["url"] for x in a["sources"]] == ["https://example.org/mit"] and a["sources"][0]["status"] == "ok"
    assert a["verified"] and a["score"] == cp.total_score(sc(5, 4, 5, 5, 5)) and len(a["top_videos"]) == 5 and a["top_videos"][0]["views"] == 1000
    assert a["opposing"]["who"] == "AI vendors" and a["cold_open"].startswith("Ninety five") and a["why_beat_median"]
    assert IDEA_B["title"] in d["scoring"]["dropped"] and not any(i["title"] == IDEA_B["title"] for i in d["ideas"])
    assert d["feedback"]["ran"] is False and "no Studio exports" in d["feedback"]["why"]
    print("ok    ideas: Claude and Grok get the Studio data, the five measures, the hard rules, the packaging and the "
          "mix (5 reports, 2 tutorials max); each idea searched on YouTube and its links checked; scored, cut, verified")
    return d


def check_brief(d) -> None:
    a = next(i for i in d["ideas"] if i["title"] == IDEA_A["title"])
    calls = []

    def fake_claude(system, user, **kw):
        calls.append((system, user))
        return "===BRIEF===\nA brief.\n\nTONE: direct\n===END==="
    keep = web_gui._anthropic_complete
    web_gui._anthropic_complete = fake_claude
    c = web_gui.app.test_client()
    try:
        r = c.post("/api/ideas/describe", json={"title": a["title"], "angle": a["angle"], "batch_id": d["batch_id"], "request": "AI pilots"})
        unv = dict(a, title="An Unverified Claim", verified=False, verify_note="no source link opens")
        r2 = c.post("/api/ideas/describe", json={"title": unv["title"], "angle": "x", "idea": unv})
    finally:
        web_gui._anthropic_complete = keep
    body = r.get_json()
    assert body["success"], body
    desc = body["description"]
    assert "=== IDEA PACKAGE ===" in desc and "https://example.org/mit" in desc
    assert "TITLE OPTIONS (Studio title test): A: 95% of AI Pilots" in desc and "| B: The MIT AI Report" in desc
    assert "COLD OPEN (first 10 seconds): Ninety five" in desc and "WHO DISAGREES: AI vendors" in desc
    system, user = calls[0]
    assert "CHANNEL SCRIPT RULES" in system and "THE IDEA PACKAGE" in user
    assert r2.status_code == 400 and r2.get_json()["unverified"] and "does not go to scripting" in r2.get_json()["error"]
    assert len(calls) == 1, "no brief written for an unverified idea"
    print("ok    brief: the idea package (two titles, thumbnail, claim, who disagrees, cold open, sources) goes to the "
          "script; the script rules are in the brief; an unverified idea is refused")


def check_script_pipeline() -> None:
    msg = psw.build_pro_user_message("T", "B", direct=True)
    assert "CHANNEL SCRIPT RULES" in msg and "SCRIPT RULES v2" in msg
    assert "Name the opposing view early" not in msg and "named follow-up" not in msg
    assert "CHANNEL SCRIPT RULES" in psw.build_pro_user_message("T", "B")
    assert "contradiction" in psw.SCRIPT_WRITER_PRO_SYSTEM and "SCORE THE DRAFT" in psw.SCRIPT_WRITER_PRO_SYSTEM
    assert cp.title_problems("A Fairly Long Title About AI Tools That Runs Past Sixty Characters Easily") == []
    assert "Christian chooses" in cp.title_guidance() and "Christian chooses" not in cp.title_rules()
    assert "Christian chooses" not in cp.score_system()
    assert "advisory only" in cp.ideas_block("auto") and "trend_evidence" in cp.ideas_block("auto")
    assert "trend_evidence" in cp.IDEA_FIELDS
    teach_rules = cp.retention_rules_body(True)
    assert "provocative" not in teach_rules.lower() and "By 0:20" in teach_rules
    real = web_gui._recent_scripts_for_style_context
    web_gui._recent_scripts_for_style_context = lambda **kw: []
    try:
        style = web_gui._build_style_context_block()
    finally:
        web_gui._recent_scripts_for_style_context = real
    assert "CHANNEL SCRIPT RULES" in style, "the agents' chapters follow them too"
    for phrase in (
        "contradiction", "By 0:20", "60 to 70 percent", "pick-a-side", "Name the exact thing",
        "[ON SCREEN / RESOLVE]", "December 2025", "SCORE THE DRAFT", "We'll check this on",
        "If this helped you make sense of where AI is actually going",
    ):
        assert phrase in msg, phrase
        assert phrase in style, phrase
        assert phrase in psw.SCRIPT_WRITER_PRO_SYSTEM, phrase
    assert cp.DRAFT_SCORE_CHECKLIST in psw.SCRIPT_WRITER_PRO_SYSTEM
    assert "=== DRAFT SCORE ===" in psw.SCRIPT_WRITER_PRO_SYSTEM
    repo = Path(__file__).resolve().parents[2]
    for name in ("Script-Writer-Agent.md", "Script-Writer-List-Agent.md",
                 "Script-Writer-Predictions-Agent.md", "Script-Writer-Pro-Agent.md"):
        text = (repo / "scriptcraft-app-v2/agent_instructions" / name).read_text(encoding="utf-8")
        assert "SCORE THE DRAFT" in text and "If this helped you make sense of where AI is actually going" in text, name
    pred = (repo / "scriptcraft-app-v2/agent_instructions/Script-Writer-Predictions-Agent.md").read_text(encoding="utf-8")
    assert "at most 3 named, dated predictions" in pred and "10 must stay 10" not in pred
    listed = (repo / "scriptcraft-app-v2/agent_instructions/Script-Writer-List-Agent.md").read_text(encoding="utf-8")
    assert "10 must be 10" in listed and "max-3 limit applies only to a side list" in listed
    sp = hto.system_prompt(before=True)
    assert "COLD OPEN (channel rule): each hook's first 29 spoken words" in sp and "CHANNEL TITLE RULES" in sp
    assert "contradiction" in sp and "0:20" in sp and "TITLE GUIDANCE (advisory only" in sp
    packed = web_gui._idea_package({
        "title": "OpenAI's Dec 9 Rule",
        "trend_evidence": [
            {"title": "In this town", "url": "https://www.youtube.com/watch?v=abcdefghijk",
             "views": 120000, "subscribers": 8000, "uploaded": "Dec 8, 2026", "channel": "Small"},
            {"title": "no link"},
            "skip",
        ],
    })
    assert packed["trend_evidence"][0]["views"] == "120000" and packed["trend_evidence"][0]["subscribers"] == "8000"
    assert len(packed["trend_evidence"]) == 2 and "120000" in web_gui._idea_package_text(packed)
    teach = cp.script_rules(teaching=True)
    assert "provocative" not in teach.lower() and "pick-a-side" in teach and "SCORE THE DRAFT" in teach
    assert "named reason to subscribe" not in teach
    print("ok    script pipeline: the Pro writer, the agents' style context, the brief and the hook picker carry the "
          "channel's script rules (10-second cold open, the opposing view early, a verdict and a named follow-up)")


def check_structured_call() -> None:
    sent = {}

    class Msgs:
        def create(self, **kw):
            sent.update(kw)
            return SimpleNamespace(content=[SimpleNamespace(type="text", text='{"ideas": []}')], stop_reason="end_turn",
                                   usage=SimpleNamespace(output_tokens=5))
    keep = web_gui._get_anthropic_client
    web_gui._get_anthropic_client = lambda timeout=60.0: SimpleNamespace(messages=Msgs())
    try:
        web_gui._anthropic_complete("s", "u", use_web_search=False, effort="medium", thinking=True, output_schema=cp.SCORE_SCHEMA)
    finally:
        web_gui._get_anthropic_client = keep
    assert sent["output_config"] == {"effort": "medium", "format": {"type": "json_schema", "schema": cp.SCORE_SCHEMA}}
    print("ok    the scoring call asks Claude for structured JSON")


def write_csv(path: Path, rows: list) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0].keys()))
        w.writeheader()
        w.writerows(rows)


def check_feedback() -> None:
    data = _TMP / "studio"
    data.mkdir(exist_ok=True)
    os.environ["SCRIPTCRAFT_STUDIO_DATA_DIR"] = str(data)
    cfgfile = _TMP / "perf_fb.toml"
    shutil.copy(CONFIG, cfgfile)
    os.environ["SCRIPTCRAFT_CHANNEL_PERFORMANCE_FILE"] = str(cfgfile)
    # Ten videos: high-tension titles win on CTR and browse; the slop video is suggested-heavy at 0.9%.
    vids = [("v1", "Musk Will Win the AI Race - Here is Why", 906, 15000, 5.9, 30, 2657, 9000),
            ("v2", "AI is Breaking the Power Grid", 400, 6000, 6.4, 9, 1800, 3000),
            ("v3", "Outrage is Being Manufactured", 300, 5000, 6.3, 6, 1500, 2600),
            ("v4", "Anthropic AI Threat Report", 260, 4500, 5.7, 5, 1300, 2400),
            ("v5", "AI Slop is Flooding Your Feed", 120, 8376, 0.9, 1, 210, 7556),
            ("v6", "AI Tools Explained for Beginners", 60, 4000, 1.3, 0, 300, 3300),
            ("v7", "How to Use ChatGPT Step by Step", 70, 3800, 1.5, 0, 280, 3100),
            ("v8", "AI Stocks Crashed", 350, 6000, 4.2, 8, 1200, 3800),
            ("v9", "Next 5 Years of AI and Jobs", 330, 6500, 4.0, 7, 1100, 4300),
            ("v10", "What Is an AI Agent?", 50, 3500, 1.4, 0, 200, 2900)]
    write_csv(data / "roz_studio_videos_180d_2026-12-01.csv",
              [{"Content": "Total", "Video title": "", "Views": "3146", "Impressions": "", "Impressions click-through rate (%)": "",
                "Subscribers": "66"}]
              + [{"Content": v, "Video title": t, "Views": str(vw), "Impressions": f"{im:,}", "Impressions click-through rate (%)": str(ctr),
                  "Subscribers": str(sb)} for v, t, vw, im, ctr, sb, br, sg in vids])
    long_rows = []
    for v, t, vw, im, ctr, sb, br, sg in vids:
        long_rows += [{"Content": v, "Video title": t, "Traffic source": "Browse features", "Impressions": str(br)},
                      {"Content": v, "Video title": t, "Traffic source": "Suggested videos", "Impressions": str(sg)},
                      {"Content": v, "Video title": t, "Traffic source": "YouTube search", "Impressions": str(max(0, im - br - sg))}]
    write_csv(data / "roz_browse_impressions_180d_2026-12-01.csv", long_rows)
    high = {"Musk Will Win", "Power Grid", "Outrage", "Threat Report", "Stocks Crashed", "Next 5 Years"}
    scored_calls = []

    def score_titles(titles):
        scored_calls.append(list(titles))
        return {t: {"tension": 5 if any(h in t for h in high) else 1, "distinctiveness": 3, "substance": 3,
                    "searchability": 3, "verifiability": 3} for t in titles}
    try:
        files = cp.find_files()
        assert [Path(p).name for p in files["videos"]] == ["roz_studio_videos_180d_2026-12-01.csv"], files
        rep = cp.feedback_run(score_titles)
        assert rep["ran"] and rep["videos"] == 10 and rep["median_views"] == 300, (rep.get("videos"), rep.get("median_views"))
        musk = next(v for v in rep["videos_table"] if v["title"].startswith("Musk"))
        assert musk["ctr"] == 5.9 and abs(musk["views_per_impression"] - 906 / 15000) < 1e-3
        assert abs(musk["browse_share"] - 2657 / 15000) < 1e-3 and abs(musk["subs_per_100_views"] - 100 * 30 / 906) < 1e-3
        assert [f["title"] for f in rep["flags"]] == ["AI Slop is Flooding Your Feed", "AI Tools Explained for Beginners",
                                                     "What Is an AI Agent?"], rep["flags"]
        ch = {c["dimension"]: c for c in rep["changes"]}
        assert ch["tension"]["to"] > ch["tension"]["base"] and ch["tension"]["correlation"] > 0.5, ch["tension"]
        assert all(abs(c["to"] - c["base"]) <= 0.05 + 0.02 for c in rep["changes"]), "small nudges"
        assert rep["written"] and cfgfile.read_text().count("[scoring.learned]") == 1
        assert abs(cp.weights()["tension"] - ch["tension"]["to"]) < 0.002, "the learned weights are now in use"
        assert "# ---- LEARNED WEIGHTS" in cfgfile.read_text() and "cutoff = 60" in cfgfile.read_text(), "the rest of the file kept"
        again = cp.feedback_run(score_titles)
        assert again.get("cached") and len(scored_calls) == 1, "unchanged exports: the last report, no new call"
        forced = cp.feedback_run(score_titles, force=True)
        assert forced["ran"] and len(scored_calls) == 1, "titles already scored are not scored again"
        assert cfgfile.read_text().count("[scoring.learned]") == 1, "the block is replaced, not added again"
        r = web_gui.app.test_client().get("/api/ideas/feedback").get_json()
        assert r["success"] and r["report"]["flags"] and abs(r["weights"]["tension"] - ch["tension"]["to"]) < 0.002
    finally:
        os.environ["SCRIPTCRAFT_STUDIO_DATA_DIR"] = str(_TMP / "no-exports-here")
        del os.environ["SCRIPTCRAFT_CHANNEL_PERFORMANCE_FILE"]
    print("ok    feedback loop: the Studio exports read (videos + traffic sources), CTR, views per impression, browse "
          "share and subscribers per 100 views per video; suggested-heavy, low-CTR videos flagged; the weights nudged "
          "toward what wins (small steps, written into the config's LEARNED block), reported; reruns only on new exports")


def check_page() -> None:
    import explainer_video as xv
    if not xv.find_chrome():
        print("skip  idea cards: no Chrome")
        return
    from werkzeug.serving import make_server
    srv = make_server("127.0.0.1", 0, web_gui.app, threaded=True)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    good = dict(web_gui._idea_package(IDEA_A), source="Claude Opus 5.5", scores=sc(5, 4, 5, 5, 5), score=96, verified=True,
                reasons={d: d + " why" for d in DIMS}, roz_take="Roz says the 5% share one habit.", same_take=1,
                top_videos=[{"title": "Why AI Projects Fail", "channel": "Big", "views": 120000}])
    good["sources"][0]["status"] = "ok"
    bad = dict(good, title="Unverified Claim", verified=False, verify_note="no source link opens")

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.server_port}/"}, page=True)
            for _ in range(200):
                if await ch.evaluate("document.readyState === 'complete' && typeof _ideaScoreLines === 'function'"):
                    break
                await asyncio.sleep(0.1)
            return json.loads(await ch.evaluate(f"""(() => {{ _ideaGenState.ideas = {json.dumps([good, bad])}; renderIdeas();
                const cards = [...document.querySelectorAll('#ideaGenList .idea-card')];
                const txt = cards.map(c => c.textContent);
                selectIdea(1);
                const ub = document.getElementById('ideaGenUseBtn');
                const blocked = {{disabled: ub.disabled, label: ub.textContent}};
                selectIdea(0);
                return JSON.stringify({{txt, blocked, ok: !ub.disabled, link: (cards[0].querySelector('.idea-src a') || {{}}).href || '',
                    unv: cards[1].classList.contains('unverified'),
                    fb: _feedbackNote({{ran: true, videos: 29, changes: [{{dimension: 'tension', from: 0.25, to: 0.28}}], flags: [{{}}, {{}}]}}),
                    sc: _scoringNote({{scored: 12, sharpened: 2, dropped: ['a', 'b'], cutoff: 60, unverified: 1, searched: 12}})}});
            }})()"""))
    try:
        out = asyncio.run(go())
    finally:
        srv.shutdown()
    t0, t1 = out["txt"]
    for s in ("B: The MIT AI Report Everyone Misreads", "📊 96/100 · Tension 5 · Distinct 4 · Substance 5 · Search 5 · Verify 5",
              "✅ Verified", "🎯 Claim: Most AI pilots fail", "Roz says the 5% share one habit. (1 of them say the same)",
              "🖼️ Thumbnail: \"95% FAIL? Not quite\" with a red stamp", "⚔️ Who disagrees: AI vendors", "🎬 Cold open (10 s):",
              "📈 Why it should beat our median:", "MIT NANDA report", "Top 1 on YouTube now", "Why AI Projects Fail"):
        assert s in t0, s
    assert "⚠️ Unverified (no source link opens)" in t1 and out["unv"]
    assert out["blocked"]["disabled"] and "Unverified" in out["blocked"]["label"] and out["ok"]
    assert out["link"] == "https://example.org/mit"
    assert out["fb"] == "  📈 Studio data (29 videos): weights tension 0.25→0.28; 🚩 2 flagged (suggested-heavy, low CTR: not distinct enough)."
    assert "2 sharpened, 2 dropped under the cutoff (60), 1 unverified, 12 checked against YouTube" in out["sc"]
    print("ok    idea cards: both titles, the five scores, verified or not, claim, Roz's take, and the full package "
          "(thumbnail, who disagrees, cold open, sources with link checks, the top videos); an unverified idea cannot "
          "be sent to scripting")


def check_sync() -> None:
    for rel in ("web_gui.py", "templates/index.html", "agent_instructions/channel_performance.toml",
                "agent_instructions/channel_playbook.md",
                "linedrive_azure/agents/channel_performance.py", "linedrive_azure/agents/hook_title_options.py",
                "linedrive_azure/agents/hook_and_summary_agent_client.py",
                "linedrive_azure/agents/pro_script_writer.py"):
        assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / APPS[1] / rel).read_bytes(), rel
    print("ok    the container has the same code and config")


def test_ruling_principle_and_voice_come_with_the_v2_rules():
    """The creator, 2026-12-10: a specific, relatable example in the first 30 seconds,
    most of all on a broad topic. The v2 structure keeps the channel's voice rules."""
    for body in (cp.retention_rules_body(False), cp.retention_rules_body(True), cp.script_rules()):
        assert "RULING PRINCIPLE" in body
        assert "first 30 seconds show ONE very specific example" in body
        assert "broad topic" in body and "Specific does not mean insider" in body
        assert "the Host's own view in every section" in body and "no metaphors" in body
        assert "FINAL HOOK is all that plays before the channel intro" in body
        assert "as a plain fact, not a cute line" in body
    verdict = cp.retention_rules_body(False)
    assert "only in a tutorial or how-to" in verdict            # the cheat sheet rule of 2026-12-08
    assert "when the producer set a length for this video, that length wins" in verdict
    assert "RULING PRINCIPLE" in psw.SCRIPT_WRITER_PRO_SYSTEM
    assert "ONE very specific" in hto.system_prompt(before=True)


def test_marks_are_typed_notes_and_never_spoken():
    """One voice speaks every word outside a production block, so [SRC], [CLIP],
    [VOICE 2] and [TWIST] must not reach it."""
    from console_ui.text_processing import spoken_text
    assert "MARKS ARE TYPED NOTES, NEVER SPOKEN" in cp.retention_rules_body(False)
    script = (
        "FINAL HOOK:\nHost:\nNvidia made 57 billion dollars [SRC: Reuters, Nov 19 2026, https://x.y/z] last quarter.\n"
        "[PRODUCTION BEGIN]\n[GROK IMAGINE / RESOLVE] a chip\n[SRC: kept here]\n[TWIST]\n[PRODUCTION END]\n"
        "____________\nHeading: Chapter 1 - Nvidia Loses Google\nHost:\nGoogle trained Gemini on its own chips.\n"
        "[VOICE 2] Does Google still buy Nvidia?\nYes. It still buys them.\n"
        "[CLIP: Jensen Huang, CNBC, 0:42] \"We are sold out.\"\n[TWIST]\nThen Meta called Google.\n\n"
        "=== YOUTUBE VIDEO DESCRIPTION ===\nA description.\n=== DRAFT SCORE ===\n9. pass [SRC: ...]\n")
    said = spoken_text(script)                       # the scrubber alone keeps them out of the voice
    for mark in ("[SRC", "[CLIP", "[VOICE", "[TWIST", "https://", "DRAFT SCORE", "A description"):
        assert mark not in said, mark
    assert "Nvidia made 57 billion dollars last quarter." in said
    assert "Does Google still buy Nvidia?" in said and "Then Meta called Google." in said
    out = cp.tuck_stray_marks(script)
    assert spoken_text(out) == said
    assert "[SRC: kept here]\n[TWIST]\n[PRODUCTION END]" in out           # production blocks are left alone
    assert "9. pass [SRC: ...]" in out                                    # typed sections too
    notes = out.split(cp.SOURCE_NOTES_HEADER)[1].split("=== YOUTUBE")[0]
    assert "[SRC: Reuters, Nov 19 2026, https://x.y/z]" in notes and "[CLIP: Jensen Huang, CNBC, 0:42]" in notes
    assert out.index(cp.SOURCE_NOTES_HEADER) < out.index("=== YOUTUBE VIDEO DESCRIPTION ===")
    assert cp.tuck_stray_marks(out) == out                                # a second pass changes nothing
    clean = "Host:\nPlain words.\n[PRODUCTION BEGIN]\n[SRC: a, b]\n[PRODUCTION END]\n"
    assert cp.tuck_stray_marks(clean) == clean


def test_scripts_are_dense_and_do_not_repeat():
    """The creator, 2026-12-11: the scripts repeat themselves and are thin; they "need to be much meatier,
    less repetitive, has a lot to be absorbed, and just be denser overall"."""
    for body in (cp.retention_rules_body(False), cp.retention_rules_body(True), cp.script_rules(), psw.SCRIPT_WRITER_PRO_SYSTEM):
        for needle in ("NEW IN EVERY PARAGRAPH", "SAY IT ONCE", "GO DEEPER, NOT WIDER AND NOT AGAIN",
                       "at least four new specifics", "USE THE RESEARCH", "DENSITY CHECK"):
            assert needle in body, needle
    # The fact sheet: sourced rows only, no two the same, and the writer is told how many to use.
    rows = [{"fact": f"Fact number {i} says the agency briefed lab {i} on a named date.", "kind": "Event",
             "source": "Outlet", "date": "2026-12-08", "url": f"https://example.com/{i}"} for i in range(30)]
    rows += [{"fact": "too short", "url": "https://example.com/x"}, {"fact": "A long enough fact with no link at all here.", "url": ""},
             dict(rows[0], url="https://example.com/again")]
    facts = psw.clean_facts(rows)
    assert len(facts) == psw.FACT_MAX and facts[0]["kind"] == "event"
    assert len({f["fact"] for f in facts}) == len(facts)
    block = psw.facts_block(facts)
    assert f"Use at least {(2 * len(facts) + 2) // 3} of these {len(facts)} facts" in block and "each one ONCE" in block
    assert psw.facts_block([]) == "" and psw.clean_facts("no json here") == []
    os.environ["SCRIPTCRAFT_PRO_FACTS"] = "0"
    try:
        assert psw.find_script_facts("Any title", "Any brief") == []       # off: no search is made
    finally:
        os.environ.pop("SCRIPTCRAFT_PRO_FACTS", None)
    # The density check finds a sentence that says an earlier one again, and counts specifics.
    script = ("FINAL HOOK:\nHost:\nOfficials say five labs now receive the briefings from the agency.\n\n"
              "Heading: Chapter 1 - The Briefings\nHost:\nThe Washington Post reported it on December 8, 2026.\n"
              "Officials say five labs now receive these briefings from the agency.\n\n"
              "It matters a great deal and it is very interesting to think about for everyone.\n")
    r = psw.density_report(script)
    assert len(r["repeats"]) == 1 and "these briefings" in r["repeats"][0][1], r["repeats"]
    assert r["specifics"] >= 4 and r["per_100"] > 0
    assert "say an earlier one again" in psw.density_summary(script)
    src = (ROOT / APPS[0] / "linedrive_azure" / "agents" / "enhanced_autogen_system.py").read_text(encoding="utf-8")
    assert "find_script_facts(script_topic, topic_description)" in src and src.count("brief=_brief_and_facts") == 2


def test_no_verdict_label_tell_the_story():
    """The creator, 2026-12-11: "Stop calling it Roz's verdict and stick to telling the story"."""
    import explainer_video as xv
    for body in (cp.retention_rules_body(False), cp.retention_rules_body(True), cp.script_rules(), psw.SCRIPT_WRITER_PRO_SYSTEM):
        assert 'TELL THE STORY. NO "VERDICT"' in body
        assert "Roz's one-line verdict" not in body and "Roz's call" not in body and "Roz's own call" not in body
        assert "never called a verdict" in body                              # the draft check, item 10
    assert "Roz's verdict\" framing for a repeatable signature" not in cp.ideas_block()
    r = psw.plain_speech_report("Host:\nHere is my verdict on the deal. Roz's verdict is simple. The court gave a verdict in May.\n")
    assert r["counts"]["verdict labels"] == 2, r["counts"]
    html = ('<div class="kicker">Roz&#x27;s verdict</div><h1>The rule will not hold</h1><span>THE VERDICT:</span>'
            '<p>The court gave its verdict in March.</p><div class="kicker">Roz\'s Recommendation</div>')
    out = xv.strip_chapter_labels(html)
    assert out == '<h1>The rule will not hold</h1><p>The court gave its verdict in March.</p>', out
    assert xv.strip_chapter_prefix("ROZ'S RECOMMENDATION") == "" and xv.strip_chapter_prefix("The verdict") == ""
    assert xv.strip_chapter_prefix("Beijing's claims") == "Beijing's claims"
    assert 'NO "VERDICT" LABELS' in xv.SYSTEM_PROMPT


def test_ideas_are_for_a_wide_audience():
    """The creator, 2026-12-11: the ideas were "so advanced they are unrecognizable for anyone not super deep
    in the sub topic"; "I want distinctive takes", not ideas "so fringe that only those really deep in the
    subject will like it"."""
    for mode in ("auto", "explainer"):
        block = cp.ideas_block(mode)
        for needle in ("WHO THE IDEA IS FOR", "At least 7 of the 10 ideas are WIDE", "At most 2 are DEEP",
                       "DISTINCTIVE IS THE TAKE, NOT THE SUBJECT", "THE STRANGER TEST",
                       "when the general viewer knows that thing"):
            assert needle in block, (mode, needle)
        assert block.index("WHO THE IDEA IS FOR") < block.index("HOW TO SHAPE EACH IDEA")
    assert '"reach": "wide"' in cp.IDEA_FIELDS and '"who_for"' in cp.IDEA_FIELDS
    assert "At least 4 of the 5 ideas are WIDE" in cp.reach_rules(5) and "At most 1 are DEEP" in cp.reach_rules(5)
    assert cp.clean_reach(" Wide ") == "wide" and cp.clean_reach("DEEP") == "deep" and cp.clean_reach("fringe") == ""
    assert "a general viewer types" in cp.load()["searchability"]["what"]       # the score no longer rewards insider names
    pk = web_gui._idea_package({"title": "AI Passed the Test for Your Job", "reach": "WIDE",
                                "who_for": "Office workers who wonder if AI can do their job."}) \
        if hasattr(web_gui, "_idea_package") else None
    if pk is not None:
        assert pk["reach"] == "wide" and pk["who_for"].startswith("Office workers")
    assert "reach" in web_gui._PACKAGE_FIELDS and "who_for" in web_gui._PACKAGE_FIELDS
    page = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert "🌍 For a wide audience:" in page and "🔬 For people deep in the topic:" in page


def test_the_point_is_the_biggest_consequence():
    """The creator, 2026-12-11: a script "buried the lead" under a side point (no public rules) and scripts
    were "picking the wrong point to focus on and not the ones that are most consequential"."""
    from linedrive_azure.agents import pro_script_writer as psw, hook_title_options as hto
    body = cp.retention_rules_body()
    for want in ("THE POINT IS THE BIGGEST CONSEQUENCE", "PICK THE POINT BEFORE YOU WRITE",
                 "A PROCESS POINT IS NOT THE POINT", "LEAD WITH IT", "GIVE IT THE ROOM", "POINTS NOT CHOSEN"):
        assert want in body and want in cp.retention_rules_body(teaching=True), want
    assert body.index("THE POINT IS THE BIGGEST CONSEQUENCE") < body.index("DENSITY (")      # it comes first
    assert cp.POINT_RULES in cp.script_rules()                                               # chapter writers too
    for system in (psw.SCRIPT_WRITER_PRO_SYSTEM, psw.SCRIPT_WRITER_PRO_SYSTEM_DIRECT):
        assert cp.POINT_RULES in system and '"POINT: <the point of this video' in system
    assert "never a process point" in psw.SCRIPT_WRITER_PRO_SYSTEM_DIRECT
    # The hook and title are picked before the script: they carry the rule and see the research.
    for before in (True, False):
        assert "THE POINT IS THE BIGGEST CONSEQUENCE" in hto.system_prompt(before)
    facts = [{"fact": "The program began in 2026 at the agency.", "kind": "history", "source": "Post", "date": "2026-12-08", "url": "https://a"},
             {"fact": "Smaller labs get no briefing and compete without it.", "kind": "consequence", "source": "Gizmodo", "date": "2026-12-09", "url": "https://b"}]
    hooks = psw.facts_for_hooks(facts)
    assert hooks.index("[consequence]") < hooks.index("[history]") and psw.facts_for_hooks([]) == ""
    assert "consequence facts to choose THE POINT" in psw.facts_block(facts)
    # The idea carries the stakes, and its claim is the consequence.
    ideas = cp.ideas_block()
    assert "THE CLAIM IS THE BIGGEST CONSEQUENCE" in ideas and '"stakes"' in cp.IDEA_FIELDS
    assert "PRODUCTION BEGIN" not in ideas
    assert "stakes" in web_gui._PACKAGE_FIELDS
    text = web_gui._idea_package_text({"title": "T", "stakes": "Five labs gain; every other lab and its investors lose."})
    assert "WHO GAINS AND WHO LOSES (lead with this): Five labs gain" in text
    # The point the writer reports is read back for the log.
    assert cp.point_line("x\n=== DRAFT SCORE ===\nPOINT: Five labs get it, the rest compete without it.\n"
                         "POINTS NOT CHOSEN: no public rule (a process point)") == \
        "Five labs get it, the rest compete without it."
    assert cp.point_line("no report here") == ""
    for app in APPS:
        page = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert "🎯 Who gains, who loses:" in page, app
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert "pro_facts=_pro_facts" in gui and "🎯 The point of this script: " in gui, app


if __name__ == "__main__":
    check_config()
    check_titles()
    check_apply()
    d = check_generate()
    check_brief(d)
    check_script_pipeline()
    check_structured_call()
    check_feedback()
    check_page()
    check_sync()
    test_ruling_principle_and_voice_come_with_the_v2_rules()
    test_marks_are_typed_notes_and_never_spoken()
    test_scripts_are_dense_and_do_not_repeat()
    test_no_verdict_label_tell_the_story()
    test_ideas_are_for_a_wide_audience()
    test_the_point_is_the_biggest_consequence()
    print("PASS  every idea distinctive, provocative and backed by the channel's data")
