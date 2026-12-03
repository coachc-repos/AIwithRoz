"""Idea Generator: an Explainer / tutorial format (user, 2026-11-29: plain
explainers such as "go through the AI terms" or "explain each AI benchmark"
came back as hot takes, because every idea prompt demanded a side, a verdict,
and a news hook from the last 60 days, and the channel playbook said to
reframe explainers as a fight).

No model is called: Claude, Grok, and the YouTube trend fetch are stubbed and
the prompts they would have received are checked.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_explainer_ideas.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="ideas-settings-")) / "settings.json")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
os.chdir(ROOT / APPS[0])
import web_gui  # noqa: E402

CALLS: list = []
IDEAS = [{"title": f"Idea {i} AI", "angle": f"Angle {i}. Covers: A, B.",
          "sources": [{"title": "Source", "url": f"https://example.org/source-{i}"}]} for i in range(10)]


def fake_claude(system, user, **kw):
    CALLS.append(("claude", system, user, kw))
    if "===BRIEF===" in user:
        return "===BRIEF===\nA brief.\n\nTONE: clear\n===END==="
    return json.dumps(IDEAS)


def fake_grok(system, user, **kw):
    CALLS.append(("grok", system, user, kw))
    return json.dumps(IDEAS[:3])


def generate(client, fmt: str, request: str) -> tuple[str, str, dict]:
    CALLS.clear()
    r = client.post("/api/ideas/generate", json={"request": request, "lane": "auto", "idea_format": fmt})
    data = r.get_json()
    assert r.status_code == 200 and data["success"], data
    claude = next(c for c in CALLS if c[0] == "claude")
    grok = next(c for c in CALLS if c[0] == "grok")
    assert grok[1] == claude[1], "Grok gets the same system prompt"
    return claude[1], claude[2], data


def brief(client, fmt: str, batch_id: str) -> tuple[str, str]:
    CALLS.clear()
    r = client.post("/api/ideas/describe", json={"title": IDEAS[0]["title"], "angle": "a",
                                                 "request": "r", "batch_id": batch_id, "idea_format": fmt})
    assert r.status_code == 200 and r.get_json()["success"], r.get_json()
    return CALLS[0][1], CALLS[0][2]


def main() -> None:
    web_gui._IDEAS_HISTORY_PATH = Path(tempfile.mkdtemp(prefix="ideas-hist-")) / "idea_history.json"
    web_gui._anthropic_complete = fake_claude
    web_gui._grok_complete = fake_grok
    web_gui._fetch_top_youtube_ai_titles = lambda n=10: [{"title": "Trending AI video", "channel": "C"}]
    web_gui._yt_data = lambda resource, params: {"items": []}        # no YouTube in tests
    web_gui._check_link = lambda url: "ok"                             # no link checks over the network
    c = web_gui.app.test_client()
    playbook = web_gui._channel_playbook_block()

    # Explainer: teaching formats, no stance / verdict / news hook / playbook.
    req = "Go through each AI benchmark and explain what it measures"
    sys_x, user_x, data = generate(c, "explainer", req)
    for s in ("TEACHING videos", "The whole set", "The terms people keep hearing", "These are FORMATS, not titles",
              "WHAT HAS ACTUALLY PERFORMED ON THIS CHANNEL", "CHANNEL TITLE RULES", "the tension comes from what the viewer",
              "Explainers are evergreen", f"TODAY is {web_gui._today_words()}", "TOPIC LOCK",
              "explainer formats, and trending"):
        assert s in sys_x, s
    # (User 2026-12-02: every idea, explainers too, has Roz's verdict, so "takes a side" is in the rules now.)
    for s in ("provocative, opinionated", "CURRENCY RULES", "MODEL EPISODE",
              "CHANNEL PLAYBOOK", "Power Play", "breakout formats"):
        assert s not in sys_x, s
    for s in ("Every ___ Explained", "Explained in 5 Minutes'", "'Myths vs Facts'", "What Is the Difference?'",
              "'Step-by-Step Tutorial'", "FORMAT MIX"):
        assert s not in sys_x, s
    assert req in user_x and '"Covers:' in user_x and "Builds on:" not in user_x, user_x
    assert "one of the explainer formats" in user_x
    hist = json.loads(web_gui._IDEAS_HISTORY_PATH.read_text())
    assert hist[0]["id"] == data["batch_id"] and hist[0]["idea_format"] == "explainer"
    assert len(data["ideas"]) == 13

    # No topic typed: the trend list is a source of terms to explain, not hot takes.
    sys_n, user_n, _ = generate(c, "explainer", "")
    assert "would like explained plainly" in user_n and "ride these trends" not in user_n
    assert "TOPIC LOCK" not in sys_n

    # The default batch is unchanged: opinionated, news-built, playbook included.
    sys_a, user_a, data_a = generate(c, "auto", "OpenAI will lose the AI race - here is why")
    for s in ("provocative, opinionated", "CURRENCY RULES", "breakout formats", "Power Play",
              "'The Report Says Otherwise'", "FORMAT MIX", "At least 5 are breakdowns of a named report"):
        assert s in sys_a, s
    assert not playbook or playbook in sys_a
    assert "Builds on:" in user_a and '"Covers:' not in user_a
    # Lists / levels still add their requirement on top of the default prompt.
    sys_l, _, _ = generate(c, "list", "AI tools")
    assert "RANKED LIST / COUNTDOWN" in sys_l and "provocative, opinionated" in sys_l

    # The brief for an explainer teaches; the default brief still argues.
    bsys, buser = brief(c, "explainer", data["batch_id"])
    assert "TEACHING video" in bsys and "no verdict" in bsys and "provocative" not in bsys
    assert "CHANNEL PLAYBOOK" not in bsys and "CURRENCY RULES" not in bsys
    assert web_gui.IDEA_EXPLAINER_BRIEF_FORMAT in buser and "warm, clear, confident voice" in buser
    assert "states the side" not in buser and "TONE, CORE MESSAGE" in buser
    hist = json.loads(web_gui._IDEAS_HISTORY_PATH.read_text())
    saved = next(b for b in hist if b["id"] == data["batch_id"])
    assert any(i.get("brief_format") == "explainer" for i in saved["ideas"])
    asys, auser = brief(c, "auto", data_a["batch_id"])
    assert "provocative, opinionated" in asys and "states the side" in auser
    assert web_gui.IDEA_EXPLAINER_BRIEF_FORMAT not in auser

    # The picker offers it and a recalled batch brings its format back.
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert '<option value="explainer">Explainer / tutorial' in html
        assert "if (b.idea_format && _fmtSel" in html
    for name in ("web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    explainer ideas: teaching formats, evergreen, 'Covers:' angles, no playbook / verdict; "
          "briefs teach; the default batch is unchanged")
    print("PASS  Idea Generator explainer / tutorial format")


if __name__ == "__main__":
    main()
