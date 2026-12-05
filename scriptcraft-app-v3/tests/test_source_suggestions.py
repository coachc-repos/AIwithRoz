"""💡 Suggested pages to record and articles to show (user, 2026-12-05: "For demos can there be
suggestions of website we should record - I added the AI Futures project website for this one ... same
with articles").

Checks: Claude is asked with web search, slide by slide, for real pages only, and told what is already
in use; its answer is cleaned (only http(s) links, each once, none already in use, slide ids that
exist, at most ten of each); every link is opened once and one that does not open is still listed,
marked; the result is kept with the video (and is not an undo step); the route and both tabs' lists
are in the app. Claude and the network are faked.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_source_suggestions.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="src-channel-"))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="src-settings-")) / "settings.json")
os.environ.setdefault("PORT", "0")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_subscribe_slide as ts  # noqa: E402
import web_gui  # noqa: E402

REPLY = {
    "sites": [
        {"url": "https://blog.example.org/p/q35-update", "title": "Q3.5 Timelines Update", "slides": ["s02", "s99"],
         "why": "The narration quotes its forecast.", "show": "Highlight the sentence that begins 'Now, all of us forecast'"},
        {"url": "https://blog.example.org/p/q35-update/", "title": "the same page again", "slides": [], "why": "", "show": ""},
        {"url": "https://used.example.com/start", "title": "already the demo's start page", "slides": [], "why": "", "show": ""},
        {"url": "javascript:alert(1)", "title": "not a link", "slides": [], "why": "", "show": ""},
    ],
    "articles": [
        {"url": "https://news.example.com/delay", "title": "Lab delays its next model", "publisher": "Example News",
         "date": "Dec 2, 2026", "slides": ["s04"], "why": "The coverage the narration cites.", "line": "The lab said it would wait six weeks."},
        {"url": "https://gone.example.com/x", "title": "A page that is gone", "publisher": "", "date": "", "slides": [], "why": "", "line": ""},
    ] + [{"url": f"https://many.example.com/{i}", "title": f"n{i}", "publisher": "", "date": "", "slides": [], "why": "", "line": ""}
         for i in range(14)],
}


def main() -> None:
    work = Path(tempfile.mkdtemp(prefix="src-"))
    p = ts.make_project(work / "proj")
    import explainer_demo as xd
    xd.save_plan(p.dir, {"start_url": "https://used.example.com/start", "steps": []})
    asked = {}

    def fake_claude(system, user, **kw):
        asked.update(system=system, user=user, kw=kw)
        return "Here is what I found.\n" + json.dumps(REPLY)
    keep = (web_gui._anthropic_complete, web_gui._check_link)
    web_gui._anthropic_complete = fake_claude
    web_gui._check_link = lambda url: "dead" if "gone." in url else "blocked" if "news." in url else "ok"
    saves = len(p.undo_list().get("steps") or []) if hasattr(p, "undo_list") else 0
    try:
        out = web_gui._xv_suggest_sources(p)
    finally:
        web_gui._anthropic_complete, web_gui._check_link = keep
    # What Claude is asked.
    assert asked["kw"].get("use_web_search") and asked["kw"].get("max_searches", 0) >= 6 and asked["kw"].get("output_schema")
    assert "Never invent or guess a URL" in asked["system"]
    assert "s01: " in asked["user"] and "https://used.example.com/start" in asked["user"] and "PAGES ALREADY IN USE" in asked["user"]
    # Its answer, cleaned.
    assert [r["url"] for r in out["sites"]] == ["https://blog.example.org/p/q35-update"], out["sites"]
    site = out["sites"][0]
    assert site["slides"] == ["s02"] and site["show"].startswith("Highlight the sentence") and site["link"] == "ok", site
    assert len(out["articles"]) == web_gui._XV_SUGGEST_MAX and out["articles"][0]["publisher"] == "Example News"
    # A link that did not open is still listed, and says so.
    assert out["articles"][0]["link"] == "blocked" and out["articles"][1]["link"] == "dead", out["articles"][:2]
    # Kept with the video, and not a step to undo.
    again = xv.open_project(p.dir)
    assert again.data["source_suggestions"]["sites"][0]["title"] == "Q3.5 Timelines Update"
    assert "source_suggestions" in xv.UNDO_SKIP
    assert web_gui._xv_state(again).get("sources", {}).get("articles")
    for app in APPS:
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        ui = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert '@app.route("/api/explainer/<pid>/sources", methods=["POST"])' in gui, app
        for needle in ("function _xvSourcesBlock(kind, dis)", "async function xvSourcesSuggest()", "function xvSourceUse(kind, i)",
                       "+ _xvSourcesBlock('sites', dis)", "+ _xvSourcesBlock('articles', dis)", "🎬 Record this page", "📰 Capture this article"):
            assert needle in ui, (app, needle)
    for name in ("web_gui.py", "templates/index.html", "explainer_video.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    Claude is asked with web search, slide by slide, for real pages; its answer is cleaned and each link opened "
          "once; a link that does not open is listed and marked; kept with the video; both tabs show the lists")
    print("PASS  suggested pages to record and articles to show")


if __name__ == "__main__":
    main()
