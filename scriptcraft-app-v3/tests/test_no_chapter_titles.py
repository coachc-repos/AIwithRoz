#!/usr/bin/env python3
"""No chapter titles on screen (the creator, 2026-12-11: "why is the explainer
putting chapter titles -- PLEASE STOP IT").

The planner is told never to show "Chapter N" or a chapter heading card, and the
compile step removes a chapter label from any slide, so a video built before the
rule loses it too. No network, no model call.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_no_chapter_titles.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scriptcraft-app-v3"))
import explainer_scenes3d as s3  # noqa: E402
import explainer_video as xv  # noqa: E402


def test_prompts():
    assert xv.SYSTEM_PROMPT.count("NO CHAPTER TITLES ON SCREEN") == 1
    assert "Hook card (data-kind" in xv.SYSTEM_PROMPT          # PR #32's rule still lands beside it
    src = (ROOT / "scriptcraft-app-v3" / "explainer_scenes3d.py").read_text(encoding="utf-8")
    assert 'Never the word "Chapter", a chapter number' in src


def test_labels_are_removed():
    body = ('<div class="kicker" data-anim="fade">Chapter 2</div>'
            '<h1 class="h2">The briefings cover <span class="gold">its targets</span></h1>'
            '<h2>CHAPTER 3: The rule</h2><span>Chapter two of seven</span>'
            '<p>In this chapter of history</p><p>Chapter 11 bankruptcy filings rose</p>')
    out = xv.strip_chapter_labels(body)
    assert "Chapter 2" not in out and "CHAPTER 3" not in out and "Chapter two" not in out
    assert '<h1 class="h2">The briefings cover <span class="gold">its targets</span></h1>' in out
    assert "<h2>The rule</h2>" in out
    assert "In this chapter of history" in out and "Chapter 11 bankruptcy filings rose" in out   # real words stay
    plain = '<h1>No label here</h1>'
    assert xv.strip_chapter_labels(plain) == plain
    assert xv.strip_chapter_prefix("Chapter 2 - The briefings") == "The briefings"
    assert xv.strip_chapter_prefix("CHAPTER 2") == "" and xv.strip_chapter_prefix("The claim") == "The claim"


def test_container_copy():
    for name in ("explainer_video.py", "explainer_scenes3d.py"):
        a = (ROOT / "scriptcraft-app-v3" / name).read_bytes()
        b = (ROOT / "scriptcraft-app-v3-container" / name).read_bytes()
        assert a == b, name


if __name__ == "__main__":
    test_prompts()
    test_labels_are_removed()
    test_container_copy()
    print("PASS  no chapter label or chapter title card on screen")
