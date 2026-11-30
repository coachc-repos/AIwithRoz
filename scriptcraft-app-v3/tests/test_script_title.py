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


if __name__ == "__main__":
    check_python()
    check_page()
    print("PASS  script title survives Shorten and a cloud load")
