"""The YouTube publisher uploads tags and hashtags the way people search for them (user OK, 2026-12-08:
"ok for 1 and 2 above", 2 = fix how the publisher uploads tags). YouTube's own rules (Data API videos
resource, read 2026-12-08): tags may contain spaces; the whole list is at most 500 characters, counted before
YouTube's filtering, one for each separator, 2 more for a tag with a space; tags over 100 characters,
one-character tags and duplicates are dropped silently; a title or description may not contain < or >; a
description is at most 5,000 characters.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_youtube_publisher_tags.py
"""
from __future__ import annotations

import logging
import os
import sys
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scriptcraft-app-v3"))
import youtube_publisher as yp  # noqa: E402


def check_tags() -> None:
    tags = yp._parse_tags("Claude Code review, AI coding tools, claude-code-review, Claude_Code review, "
                          "\"Anthropic\", #ClaudeCode, x, <script>alert</script>, a tag that is longer than "
                          "thirty characters, " + "y" * 101)
    # Spaces kept (no hyphens); hyphen/underscore/space spellings of one tag are one tag; quotes, a hashtag
    # mark and angle brackets go; a one-letter tag and one over 100 characters are left out; nothing is cut.
    assert tags == ["Claude Code review", "AI coding tools", "Anthropic", "ClaudeCode", "scriptalert/script",
                    "a tag that is longer than thirty characters"], tags
    # A list on separate lines (bullets or numbers) is separate tags, not one long tag; a "Tags:" label goes.
    listed = yp._parse_tags("Tags: ai outage\n- forrester predictions 2027\n* ai written code\n2. global outage")
    assert listed == ["ai outage", "forrester predictions 2027", "ai written code", "global outage"], listed
    # The whole list stays within YouTube's 500, as YouTube counts it; a short tag after a long one that does
    # not fit still goes in.
    many = ", ".join([f"long search phrase number {i:02d}" for i in range(30)] + ["ai"])
    kept = yp._parse_tags(many)
    assert yp.tag_list_chars(kept) <= 500 and kept[-1] == "ai", (yp.tag_list_chars(kept), kept[-3:])
    assert yp.tag_list_chars(kept) + len("long search phrase number 99") + 3 > 500
    assert yp.tag_list_chars(["a b", "cd"]) == (3 + 2) + 2 + 1
    print(f"ok    tags keep their spaces, one spelling each, none cut; {len(kept)} tags fit YouTube's 500 "
          f"({yp.tag_list_chars(kept)} as YouTube counts them)")


def check_hashtags() -> None:
    m = yp.YouTubeMetadata(title="t", description="What the Forrester prediction says.\n\n#AIOutage #Forrester",
                           hashtags=["AIOutage", "forrester", "AI Coding"])
    d = m.composed_description()
    assert d.count("#AIOutage") == 1 and d.lower().count("#forrester") == 1, d
    assert d.endswith("#AIOutage #Forrester\n\n#AICoding"), d
    same = yp.YouTubeMetadata(title="t", description="Text.\n\n#AIOutage", hashtags=["AIOutage"]).composed_description()
    assert same == "Text.\n\n#AIOutage", same
    only = yp.YouTubeMetadata(title="t", description="", hashtags=["AIOutage"]).composed_description()
    assert only == "#AIOutage", only
    # From a details document: the hashtags the agent wrote in the description are not added a second time.
    md = ("## 🎬 VIDEO TITLE\nAI Outage: What Forrester Predicts for 2027\n\n## 📝 DESCRIPTION\n"
          "Forrester predicts an AI-written bug will cause a global outage in 2027.\n\n#AIOutage #Forrester #AICode\n\n"
          "## 🏷️ TAGS\nai outage, forrester predictions, ai written code\n")
    meta = yp.parse_youtube_details_markdown(md)
    body = meta.to_request_body()["snippet"]
    assert body["description"].count("#AIOutage") == 1 and body["description"].count("#AICode") == 1, body["description"]
    assert body["tags"] == ["ai outage", "forrester predictions", "ai written code"], body["tags"]
    print("ok    hashtags already in the description are not added again; only new ones go on a last line")


def check_angles_and_limits() -> None:
    m = yp.YouTubeMetadata(title="Agents -> outages <why> and a title that goes on and on well past what YouTube "
                                 "takes in a single title field today",
                           description="See <https://example.com/report>.\n> a quoted line\nrisk >= 10% => act\n#AI")
    sn = m.to_request_body()["snippet"]
    assert "<" not in sn["title"] + sn["description"] and ">" not in sn["title"] + sn["description"], sn
    assert sn["title"].startswith("Agents → outages ‹why›") and len(sn["title"]) <= 100, sn["title"]
    assert not sn["title"].endswith(("a", "single title fiel")) or sn["title"].endswith(" a"), sn["title"]
    assert "https://example.com/report" in sn["description"] and "\na quoted line" in sn["description"]
    assert "risk ≥ 10% ⇒ act" in sn["description"], sn["description"]
    # Over 5,000 characters: cut at a line break (never mid-word), the hashtag line kept, and logged.
    lines = [f"Line {i}: " + "word " * 18 for i in range(60)]
    seen = []
    handler = logging.Handler()
    handler.emit = lambda rec: seen.append(rec.getMessage())
    yp.logger.addHandler(handler)
    try:
        long = yp.YouTubeMetadata(title="t", description="\n".join(lines), hashtags=["AIOutage"]).composed_description()
    finally:
        yp.logger.removeHandler(handler)
    assert len(long) <= 5000 and long.endswith("\n\n#AIOutage"), (len(long), long[-40:])
    kept_body = long[: -len("\n\n#AIOutage")]
    assert kept_body.split("\n")[-1] in [ln.rstrip() for ln in lines], kept_body[-80:]
    assert any("left out" in s for s in seen), seen
    print(f"ok    no < or > reach YouTube (arrows drawn, links unwrapped); a long title is cut at a space; a "
          f"description over 5,000 characters ends at a whole line, hashtags kept, and says so ({len(long)} characters)")


if __name__ == "__main__":
    check_tags()
    check_hashtags()
    check_angles_and_limits()
    print("PASS  YouTube publisher: tags as people type them, hashtags once, within YouTube's limits")
