"""A script keeps its title through Shorten and a cloud load (user, 2026-11-29:
the shortened script came back from the cloud titled "FINAL HOOK", so the
voiceover and explainer, which are found by title, showed only with the older
long version, and a second explainer was built under "FINAL HOOK").

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_script_title.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="title-settings-")) / "settings.json")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import web_gui  # noqa: E402

TITLE = "Can AI Benchmarks Predict Your Real Life?"
BODY = ("Script Type: Video | Duration: medium\nAudience: everyday AI users\n\n# FINAL HOOK\n\n"
        "Host: Benchmarks say one thing.\n\n# Heading: Chapter 1 - The scoreboard\n\nHost: Here is why.\n")
SHORT = f"Script-ID: ld-da2db34ca1\nScript-Version: v-55b25f38ac\n\n**{TITLE}**\n\n" + BODY   # as Shorten saved it
LONG = f"Script-ID: ld-e6eacad6a3\nScript-Version: v-53a5ead4b7\n# {TITLE}\n" + BODY


def check_python() -> None:
    fix = web_gui._ensure_title_heading
    out = fix(SHORT, TITLE)
    assert f"\n# {TITLE}\n" in out and f"**{TITLE}**" not in out, out[:200]
    assert fix(LONG, TITLE) == LONG, "a heading already there stays"
    assert fix(f"Title: {TITLE}\n" + BODY, TITLE).startswith("Title:"), "a Title: line counts"
    added = fix(BODY, TITLE)
    assert added.startswith(f"# {TITLE}\n\n") and "# FINAL HOOK" in added, "missing: added on top"
    assert fix(f"# FINAL HOOK\n\n{BODY}", TITLE).startswith(f"# {TITLE}"), "a section heading is not the title"
    assert fix(BODY, "") == BODY and fix(BODY, "Untitled Script") == BODY
    # Then the ids go on as before, and the title is found again.
    stamped, sid, vid = web_gui._ensure_script_ids(out, script_id="ld-da2db34ca1", version_id="v-x")
    assert web_gui._parse_script_ids(stamped) == ("ld-da2db34ca1", "v-x")
    import inspect
    src = inspect.getsource(web_gui.process_existing_script)
    assert "cleaned_script = _ensure_title_heading(cleaned_script, script_title)" in src
    assert src.index("final_output = _ensure_title_heading(final_output, script_title)") < \
        src.index("final_output, script_id=proc_script_id")
    print("ok    processing keeps a '# Title' heading (bold title fixed, missing one added)")


def check_page() -> None:
    html = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    m = re.search(r"function _parseScriptTitleFromText\(text\) \{.*?\n        \}\n", html, re.S)
    assert m, "parser not found"
    cases = {"short": SHORT, "long": LONG, "titleline": f"Title: {TITLE}\n" + BODY,
             "nolabel": "Script-ID: ld-1\n\nJust a plain first line\n\n# FINAL HOOK\nHost: hi"}
    js = m.group(0) + "\nconst C = " + json.dumps(cases) + ";\nconst out = {};\n" \
        "for (const k in C) out[k] = _parseScriptTitleFromText(C[k]);\nconsole.log(JSON.stringify(out));"
    r = subprocess.run(["node", "-e", js], capture_output=True, text=True, check=True)
    got = json.loads(r.stdout)
    assert got == {"short": TITLE, "long": TITLE, "titleline": TITLE, "nolabel": "Just a plain first line"}, got
    # Loading from the cloud keeps the title saved with the script.
    assert "await displayLoadedScriptResult(text, m.script_title || '');" in html
    assert "const title = (knownTitle || '').trim() || _parseScriptTitleFromText(scriptText);" in html
    for app in APPS:
        for name in ("web_gui.py", "templates/index.html"):
            assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / app / name).read_bytes(), (app, name)
    print("ok    the page reads a bold first line as the title, never '# FINAL HOOK'; a cloud load keeps its saved title")


def check_section_heading_not_a_title() -> None:
    """2026-12-01: the user's benchmarks script (a version with no title line, starting at Script-ID) went
    through Process Script with the hook picker and came out titled "Supporting Research and Expert
    Perspectives", its trailing research section; the .docx and two cloud saves took that name. Now a
    section heading is never the title: the page's known title stands in, else the user is asked."""
    import threading
    import time
    body = ("Script-ID: ld-test\nScript-Version: v-1\nScript Type: Video | Duration: medium\nAudience: general\n"
            "## FINAL HOOK\n**Host:**\nSixty five is the top score.\n"
            "Heading: Chapter 1 - The Index\nHost:\nWords.\n"
            "## Supporting Research and Expert Perspectives\nNotes.\n## Final Packaging\nMore.\n")
    head = web_gui._head_of_script(body)
    assert "Chapter 1" not in head and "Supporting Research" not in head
    seen = []

    async def fake_process(session_id, script_content, *a, **k):
        seen.append(script_content)
        web_gui.progress_streams[session_id].send_update("done", 100)
    keep = web_gui.process_existing_script
    web_gui.process_existing_script = fake_process
    try:
        c = web_gui.app.test_client()
        r = c.post("/process-script", json={"script": body, "checkboxes": {"hook_summary": True}})
        assert r.status_code == 400 and r.get_json().get("needs_title"), "no title line, no known title: ask"
        r = c.post("/process-script", json={"script": body, "checkboxes": {"hook_summary": True},
                                            "known_title": "Can AI Benchmarks Predict Your Real Life?"})
        assert r.status_code == 200 and r.get_json()["success"], r.get_json()
        for _ in range(50):
            if seen:
                break
            time.sleep(0.05)
        assert seen and seen[0].startswith("# Can AI Benchmarks Predict Your Real Life?\n"), seen[:1]
        # A known title that is itself a section heading is not used.
        r = c.post("/process-script", json={"script": body, "known_title": "Supporting Research and Expert Perspectives"})
        assert r.status_code == 400 and r.get_json().get("needs_title")
        # A real title line wins over the page's title.
        seen.clear()
        r = c.post("/process-script", json={"script": "# My Real Title\n\n" + body, "known_title": "Other"})
        for _ in range(50):
            if seen:
                break
            time.sleep(0.05)
        assert seen and seen[0].startswith("# My Real Title\n"), seen[:1]
    finally:
        web_gui.process_existing_script = keep
    src = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    assert "known_title: window.currentScriptTitle || ''" in src
    py = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
    assert "re.finditer(r'^#+\\s+(.+)$', _head_of_script(script_content), re.MULTILINE)" in py
    print("ok    a section heading (Supporting Research, Final Packaging, FINAL HOOK) is never the title: the page's "
          "known title stands in for a missing title line, else the user is asked; a real title line wins")


def check_process_keeps_one_heading() -> None:
    """2026-12-02 (user: "The title is being inserted twice"): Process Script wrote its bold
    title line above a script that already opened on '# Title' (since Shorten keeps the heading),
    and the final title check turned the bold line into a second heading."""
    import asyncio
    title = "Which AI Benchmarks Matter for You? Explained in 5 Minutes"
    body = ("# " + title + "\n\nFINAL HOOK:\n**Host:**\nEvery new AI launch comes with a chart of scores.\n"
            "________\nTitle: " + title + "\nScript-ID: ld-x\nScript-Version: v-1\n________\n"
            "Heading: Chapter 1 - The Setup\nHost:\nScores are a guide. Read three of them.\n"
            "Heading: Chapter 2 - Coders\nHost:\nCoders read the coding scores first.\n")
    out = Path(tempfile.mkdtemp(prefix="title-proc-"))
    keep = (web_gui._get_run_output_dir, web_gui._persist_version_artifacts)
    web_gui._get_run_output_dir = lambda t, create=True: out
    web_gui._persist_version_artifacts = lambda *a, **k: None
    from linedrive_azure.agents import script_shorten_agent_client as sac
    keep_shorten = sac.ScriptShortenAgentClient

    class FakeShorten:
        def __init__(self, *a, **k):
            pass

        def shorten_to_target(self, script_content, **kw):
            return {"success": True, "response": script_content}
    sac.ScriptShortenAgentClient = FakeShorten
    try:
        for name, text in (("one heading in", body), ("two headings in", "# " + title + "\n\n" + body)):
            sid = "title-proc-" + name.replace(" ", "-")
            web_gui.progress_streams[sid] = web_gui.ProgressStreamer(sid)
            asyncio.run(web_gui.process_existing_script(sid, text, "general", "direct", "10 minutes",
                                                        {"shorten_script": True, "shorten_percent": "10"}, "", "", "", ""))
            res = web_gui.progress_streams[sid].result or {}
            lines = (res.get("enhanced_script") or "").split("\n")
            assert lines[0] == "# " + title and sum(1 for ln in lines if ln == "# " + title) == 1, (name, lines[:5])
            assert any(ln == "Title: " + title for ln in lines), "the metadata Title: line stays"
    finally:
        web_gui._get_run_output_dir, web_gui._persist_version_artifacts = keep
        sac.ScriptShortenAgentClient = keep_shorten
    assert web_gui._ensure_title_heading("# T\n\n# T\n\nBody", "T") == "# T\n\nBody"
    assert web_gui._ensure_title_heading("**T**\n\n# T\n\nBody", "T") == "# T\n\nBody"
    print("ok    Process Script (Shorten) keeps one '# Title' heading; a script that already had two comes out with one")


if __name__ == "__main__":
    check_python()
    check_page()
    check_section_heading_not_a_title()
    check_process_keeps_one_heading()
    print("PASS  script title survives Shorten and a cloud load")
