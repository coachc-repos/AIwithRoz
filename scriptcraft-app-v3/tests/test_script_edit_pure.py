"""Script editing shows the pure script (user, 2026-12-03: "When going into script editing mode only
show the pure script text NOT all of the Meta Data and production content. I will just be editing
the pure script.").

Runs the page's own _pureScriptSplit / _pureScriptMerge (from templates/index.html) in node on a
script shaped like the Pro writer's: the editor shows the hook, the chapter headings, the Host:
lines and the spoken words; production blocks, a [cue] line, the title line, the details block and
the === sections are hidden; saving puts every hidden part back beside the line it sat before, through
no change, a reworded line, a cut line, a new line and an edit at the very end. Plus the editor's
wiring (the Everything switch). No network.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_script_edit_pure.py
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")

SCRIPT = """# Robots Took the Night Shift

FINAL HOOK:
Host:
Three warehouses ran all night with no one on the floor. Here is what changed.
[PRODUCTION BEGIN]
[VERIFY BEFORE RENDER] Confirm the three warehouses and the dates.
[COLD OPEN / RESOLVE] 0:00 to 0:05. Night shots of an empty floor.
[PRODUCTION END]
________________________________________________________________________________
Title: Robots Took the Night Shift
Script-ID: ld-test
Script-Version: v-test
Duration: medium
Tone: matter of fact
________________________________________________________________________________

Heading: Chapter 1 - The Night Shift
Host:
[PRODUCTION BEGIN]
[GROK IMAGINE / RESOLVE] A dark warehouse aisle lit by robot lights.
[PRODUCTION END]
The first warehouse switched off its lights in March.
The robots kept picking orders until six in the morning.
[ON SCREEN: 3 warehouses]
Managers checked the numbers each morning.

Heading: Chapter 2 - What It Costs
Host:
Each robot costs about as much as a year of wages.
[PRODUCTION BEGIN]
[ON SCREEN / RESOLVE] A cost chart.
[PRODUCTION END]
That is the trade the owners made. Thank you for watching.
________________________________________________________________________________

=== SUPPORTING RESEARCH ===
- Source one.
=== YOUTUBE VIDEO DESCRIPTION ===
A description.
"""


def run_js(cases: list) -> list:
    html = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    a = html.index("            function _pureScriptSplit(full) {")
    b = html.index("            function startScriptEdit() {")
    js = html[a:b] + """
const cases = JSON.parse(require('fs').readFileSync(process.argv[2], 'utf8'));
const out = cases.map(c => {
  const sp = _pureScriptSplit(c.full);
  const edited = c.edit ? c.edit(sp.text) : sp.text;
  return { text: sp.text, hidden: sp.hidden, merged: _pureScriptMerge(sp, edited) };
});
console.log(JSON.stringify(out));
"""
    # The edits are plain string replacements, applied in JS.
    js = js.replace("c.edit ? c.edit(sp.text) : sp.text",
                    "c.edits ? c.edits.reduce((t, e) => e.kind === 'append' ? t + e.add : t.replace(e.from, e.to), sp.text) : sp.text")
    folder = Path(tempfile.mkdtemp(prefix="pure-edit-"))
    (folder / "t.js").write_text(js, encoding="utf-8")
    (folder / "cases.json").write_text(json.dumps(cases), encoding="utf-8")
    res = subprocess.run(["node", str(folder / "t.js"), str(folder / "cases.json")], capture_output=True, text=True)
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


def main() -> None:
    if not shutil.which("node"):
        print("skip  pure script editing: no node")
        return
    cases = [
        {"full": SCRIPT},
        {"full": SCRIPT, "edits": [{"from": "switched off its lights in March.", "to": "turned off its lights in early March."}]},
        {"full": SCRIPT, "edits": [{"from": "The robots kept picking orders until six in the morning.\n", "to": ""}]},
        {"full": SCRIPT, "edits": [{"from": "Each robot costs", "to": "Here is the bill.\nEach robot costs"}]},
        {"full": SCRIPT, "edits": [{"from": "Thank you for watching.", "to": "Thanks for watching."}]},
    ]
    same, reword, cut, add, end = run_js(cases)
    shown = same["text"]
    for gone in ("[PRODUCTION", "Script-ID", "Title: Robots", "# Robots", "===", "Source one", "[ON SCREEN", "____"):
        assert gone not in shown, (gone, shown)
    for kept in ("FINAL HOOK:", "Heading: Chapter 1 - The Night Shift", "Host:", "Three warehouses ran all night",
                 "Managers checked the numbers", "That is the trade the owners made."):
        assert kept in shown, kept
    assert shown.startswith("FINAL HOOK:"), shown[:40]
    assert same["merged"] == SCRIPT, "no change: the very same script"
    assert reword["merged"] == SCRIPT.replace("switched off its lights in March.", "turned off its lights in early March.")
    assert cut["merged"] == SCRIPT.replace("The robots kept picking orders until six in the morning.\n", ""), cut["merged"]
    assert add["merged"] == SCRIPT.replace("Each robot costs", "Here is the bill.\nEach robot costs")
    assert end["merged"] == SCRIPT.replace("Thank you for watching.", "Thanks for watching."), "the end sections stay after the last line"
    ui = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    for needle in ("const split = _pureScriptSplit(script);", "ta.value = split.text;",
                   "_pureScriptMerge(window._scriptEditSplit, ta.value)", 'id="scriptEditAll" onchange="toggleScriptEditAll(this.checked)"',
                   "Only the script. Production notes and the script’s details are hidden and kept as they are."):
        assert needle in ui, needle
    assert (ROOT / APPS[0] / "templates/index.html").read_bytes() == (ROOT / APPS[1] / "templates/index.html").read_bytes()
    print("ok    the editor shows only the script (hook, headings, Host:, the words); notes, details and the end "
          "sections are hidden and come back where they were through rewording, cutting and adding lines")
    print("PASS  pure script editing")


if __name__ == "__main__":
    main()
