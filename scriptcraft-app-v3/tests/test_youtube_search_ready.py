"""Search-ready upload details: Watch Next once, hashtags, and the light validators.

The Dec 11 description carried two Watch Next blocks. The old guard replaced only
the first "**WATCH NEXT:**" and treated the second one as the next bold header,
so the duplicate stayed. A plain "WATCH NEXT:" header did not match, so the
guard appended a second block beside it.

    python3 scriptcraft-app-v3/tests/test_youtube_search_ready.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import types
from datetime import date
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="yt-ready-"))
os.environ.setdefault("SCRIPTCRAFT_AGENT_BACKEND", "portal")
os.environ.setdefault("YOUTUBE_DETAILS_SKIP_LINK_CHECK", "1")

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scriptcraft-app-v3"))


def _stub_azure() -> None:
    if "azure.identity" in sys.modules:
        return

    def pack(name):
        mod = types.ModuleType(name)
        mod.__path__ = []
        return mod

    azure = pack("azure")
    identity = pack("azure.identity")
    identity.DefaultAzureCredential = lambda *a, **k: None
    ai = pack("azure.ai")
    projects = pack("azure.ai.projects")
    projects.AIProjectClient = object
    agents = pack("azure.ai.agents")
    agents.AgentsClient = object
    models = pack("azure.ai.agents.models")
    models.ListSortOrder = object
    azure.identity = identity
    azure.ai = ai
    ai.projects = projects
    ai.agents = agents
    agents.models = models
    for name, mod in (
        ("azure", azure), ("azure.identity", identity), ("azure.ai", ai),
        ("azure.ai.projects", projects), ("azure.ai.agents", agents),
        ("azure.ai.agents.models", models),
    ):
        sys.modules[name] = mod


_stub_azure()
import explainer_end_screen as es  # noqa: E402
import linedrive_azure.agents.youtube_search_ready as yr  # noqa: E402
import linedrive_azure.agents.youtube_upload_details_agent_client as yu  # noqa: E402

SAMPLE = """## DESCRIPTION

**HOOK:**
A short hook about tools.

**CALL TO ACTION:**
Like and subscribe.

**HASHTAGS:**
#ai

## END SCREEN RECOMMENDATIONS
- Slot 1 — Subscribe button (always required)
"""
TODAY = date(2026, 12, 13)
SCRIPT = (
    "Officials say the CIA is sharing intelligence with OpenAI, Anthropic, Google, Meta and xAI. "
    * 40
)


def _description(text: str) -> str:
    import re
    match = re.search(r"##[^\n]*description[^\n]*\n(.*?)(?=\n## |\Z)", text, re.I | re.S)
    assert match, text[:400]
    return match.group(1)


def check_watch_next_once() -> None:
    spec = es.resolve_watch_next("example")
    block = spec["block"]
    doubled = SAMPLE.replace(
        "**HASHTAGS:**\n#ai",
        "**WATCH NEXT:**\n- Best for you: Old - https://www.youtube.com/watch?v=OLDVIDEO1\n"
        "- Subscribe: AI with Roz - https://www.youtube.com/@AIwithRozChannel?sub_confirmation=1\n\n"
        "**WATCH NEXT:**\n- Best for you: Again - https://www.youtube.com/watch?v=AGAINVID1\n\n"
        "**HASHTAGS:**\n#ai",
    )
    fixed = es.ensure_description_watch_next(doubled, block)
    body = _description(fixed)
    assert es.watch_next_header_count(body) == 1, body
    assert body.count("**WATCH NEXT:**") == 1
    assert "OLDVIDEO1" not in fixed and "AGAINVID1" not in fixed
    assert "EXAMPLEVID1" in fixed
    again = es.ensure_description_watch_next(fixed, block)
    assert again == fixed, "a second pass changed the description"

    plain = SAMPLE.replace(
        "**HASHTAGS:**",
        "WATCH NEXT:\n- Best for you: Plain - https://www.youtube.com/watch?v=PLAINVID1\n\n**HASHTAGS:**",
    )
    plain_fixed = es.ensure_description_watch_next(plain, block)
    plain_body = _description(plain_fixed)
    assert es.watch_next_header_count(plain_body) == 1, plain_body
    assert "PLAINVID1" not in plain_fixed
    assert es.watch_next_header_count("Watch next week's video is the story.") == 0
    print("ok    Watch Next is inserted once; a second bold block and a plain header are removed")


def check_hashtags() -> None:
    phrase = "CIA briefing"
    exact = "The CIA is briefing AI labs.\n\n#CIABriefing #AIPolicy #OpenAI\n"
    kept = yr.normalize_hashtags(exact, phrase)
    assert kept["unique"] == 3 and not kept["changed"] and not kept["notes"], kept

    repeated = exact + "\n#CIABriefing #AIPolicy #OpenAI\n"
    collapsed = yr.normalize_hashtags(repeated, phrase)
    assert collapsed["repeated"] == 1
    assert collapsed["text"].count("#CIABriefing") == 1, collapsed["text"]
    assert collapsed["unique"] == 3

    six = "#CIABriefing #AIPolicy #OpenAI #Anthropic #Google #Meta\n"
    rejected = yr.normalize_hashtags(six, phrase)
    assert rejected["unique"] == 6
    assert any("rejected" in note for note in rejected["notes"]), rejected
    assert yr.normalize_hashtags(rejected["text"], phrase)["unique"] <= 3 or rejected["text"].count("#") == 3
    assert rejected["text"].count("#") == 3, rejected["text"]

    mashed = "#CIAAICompaniesChina #AIPolicy #OpenAI\n"
    lead = yr.normalize_hashtags(mashed, phrase)
    assert lead["lead_problem"]
    assert lead["text"].split()[0] == "#CIABriefing", lead["text"]

    doc = (
        "## 🔎 SEARCH KEYWORDS\nMain phrase: CIA briefing\nEvidence: no data\n\n"
        "## 📝 DESCRIPTION\nThe CIA is briefing AI labs on China, and officials named five companies.\n\n"
        + six +
        "\n## 🏷️ TAGS\n"
        + ", ".join(["CIA briefing"] + [f"tag {i}" for i in range(12)]) + "\n"
    )
    check = yu.check_search_metadata(doc, script_content=SCRIPT, estimated_seconds=600, today=TODAY)
    messages = [i["message"] for i in check["items"] if i["field"] == "Hashtags" and i["level"] == "error"]
    assert any("Rejected" in m and "6 unique" in m for m in messages), messages
    assert "#Meta" not in _description(check["text"])
    print("ok    hashtags: exactly 3, a repeated block is removed, more than 5 unique is rejected")


def check_title_description_tags() -> None:
    flags = yr.title_search_flags(
        "OpenAI, Google, and xAI Get CIA China Intel - Who Else?",
        script=SCRIPT,
        phrase="CIA briefing AI labs",
    )
    assert any("Intel" in flag for flag in flags), flags
    assert any("category noun" in flag for flag in flags), flags
    assert yr.title_search_flags("CIA Is Briefing AI Labs on China and Who Pays", script=SCRIPT, phrase="CIA briefing") == [] or all(
        "character" in flag for flag in yr.title_search_flags(
            "CIA Is Briefing AI Labs on China and Who Pays", script=SCRIPT, phrase="CIA briefing")
    )
    short = yr.title_search_flags("AI Tools Failed Me", phrase="ai tools")
    assert any("55" in flag for flag in short), short
    options = yr.suggested_titles("CIA briefing AI labs", SCRIPT)
    assert len(options) == 3
    assert all(55 <= len(option) <= 65 for option in options), options
    chosen = "OpenAI, Google, and xAI Get CIA China Intel - Who Else?"
    doc = (
        "## 🔎 SEARCH KEYWORDS\nMain phrase: CIA briefing AI labs\nEvidence: no data\n\n"
        "## 🎬 VIDEO TITLE\n" + chosen + "\n\n"
        "## 📝 DESCRIPTION\n```\nCIA give AI companies a China briefing and no rule says who qualifies.\n\n"
        "0:00 Start\n1:10 Report\n3:00 Contents\n5:00 Limits\n7:00 Left out\n9:00 Verdict\n\n"
        "#CIAAICompaniesChina #AIPolicy #OpenAI #Meta #Google #Anthropic\n\n"
        "## 🏷️ TAGS\nopenai, google\n"
    )
    check = yu.check_search_metadata(doc, script_content=SCRIPT, estimated_seconds=600, today=TODAY)
    title_line = yu._section_body(check["text"], "VIDEO TITLE").strip().splitlines()[0]
    assert title_line == chosen, title_line
    assert any(i["field"] == "Title" and "Intel" in i["message"] for i in check["items"])
    assert any(i["field"] == "Description" and "agree" in i["message"] for i in check["items"]), check["items"]
    assert "```" not in yu._section_body(check["text"], "DESCRIPTION")
    assert any(i["field"] == "Tags" and "12 to 15" in i["message"] for i in check["items"])
    assert check["suggestions"] and check["text"].count("Title options") == 1
    print("ok    title, description, and tag validators flag problems and leave the chosen title")


def check_prompts_sources_and_extras() -> None:
    cleaned, count = yr.drop_no_prompts_line(
        "Real prompt: give me a plan.\nNo AI prompts identified in this episode.\n")
    assert count == 1 and "No AI prompts" not in cleaned and "give me a plan" in cleaned

    home = yr.source_link_findings(
        "Fox News: https://www.foxnews.com/\n",
        fetch=lambda url: (_ for _ in ()).throw(AssertionError("home pages are not fetched")),
    )
    assert any("home page" in item["message"] for item in home), home

    calls = []

    def fetch(url):
        calls.append(url)
        return 404 if url.endswith("/story") else 200

    article = "https://www.washingtonpost.com/national-security/2026/story"
    mixed = yr.source_link_findings(
        f"Tool: https://cursor.com/\nStory: {article}\n",
        fetch=fetch,
    )
    assert calls == [article], calls
    assert any("HTTP 404" in item["message"] for item in mixed), mixed

    ok = yr.source_link_findings(article, fetch=lambda url: 200)
    assert ok == []

    # The series file's stand-in links never reach the details (the creator, 2026-12-24).
    block = ("**WATCH NEXT:**\n- Best for you: Best video for a new viewer - https://www.youtube.com/watch?v=EXAMPLEVID1\n"
             "- This series: Example series playlist - https://www.youtube.com/playlist?list=PLEXAMPLESERIESPLAYLIST01\n"
             "- Latest video: Most recent upload - https://www.youtube.com/@AIwithRozChannel/videos\n"
             "- Subscribe: AI with Roz - https://www.youtube.com/@AIwithRozChannel?sub_confirmation=1\n")
    kept, gone = yr.drop_placeholder_links(block)
    assert gone == 2 and "EXAMPLE" not in kept and "Latest video" in kept and "sub_confirmation=1" in kept, kept
    assert yr.drop_placeholder_links("- Best for you: Real - https://www.youtube.com/watch?v=abc123DEF45\n") == (
        "- Best for you: Real - https://www.youtube.com/watch?v=abc123DEF45\n", 0)
    from linedrive_azure.agents import youtube_upload_details_agent_client as _yc
    _checked = _yc.check_search_metadata("## 🎬 VIDEO TITLE\nA Title About AI Labs and Chips\n\n## 📝 DESCRIPTION\nText.\n\n" + block)
    assert "EXAMPLE" not in _checked["text"] and any("example video and playlist" in f for f in _checked["fixes"]), _checked["fixes"]

    stripped, removed = yr.strip_other_business(
        "See The Line Drive at https://thelinedrive.com/x and https://linedrive.com/y")
    assert removed and "Line Drive" not in stripped and "linedrive.com" not in stripped

    bare = "## 🎬 VIDEO TITLE\nCIA Is Briefing AI Labs on China: Who Pays Now\n\n## 📝 DESCRIPTION\nThe CIA is briefing AI labs.\n"
    filled, notes = yr.ensure_publish_extras(bare, "CIA briefing", "CIA Is Briefing AI Labs")
    assert notes and yr.publish_extra_findings(filled)
    assert all(item["level"] == "ok" for item in yr.publish_extra_findings(filled)), yr.publish_extra_findings(filled)
    again, notes2 = yr.ensure_publish_extras(filled, "CIA briefing", "CIA Is Briefing AI Labs")
    assert again == filled and notes2 == []
    print("ok    empty-prompt line, source URLs, other-business names, and the three extra outputs")


def main() -> None:
    check_watch_next_once()
    check_hashtags()
    check_title_description_tags()
    check_prompts_sources_and_extras()
    print("PASS  search-ready YouTube upload details")


if __name__ == "__main__":
    main()
