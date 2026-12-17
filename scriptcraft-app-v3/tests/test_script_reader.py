"""📖 Reader (user, 2026-12-17: "a 'reader' view for the script ... a white document full screen that I can easily read
and make notes on the right to have the refiner correct"): the pieces are on the page, and its code parses."""
import re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
tpl = (ROOT / "templates/index.html").read_text()
for need in ('onclick="openScriptReader()"', "function openScriptReader()", "function _readerInstructions()", "async function _readerSend()",
             "_pureScriptSplit(window.currentScript || '').text", "await refineMainScript()", "background:#ffffff", "NOTE FOR THE WHOLE SCRIPT",
             "Change only what a note asks for and leave every other line exactly as it is", "function _readerUndo()"):
    assert need in tpl, need
a, b = tpl.index("// ---- 📖 Reader"), tpl.index("// ---- Edit the script by hand")
with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
    f.write(tpl[a:b])
r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
assert r.returncode == 0, r.stderr[:600]
assert 'style="\' + ui' in tpl[a:b] and '"Segoe UI"' not in tpl[a:b], "no double quote inside a style attribute"
assert tpl == (ROOT.parent / "scriptcraft-app-v3-container" / "templates/index.html").read_text(), "the cloud copy differs"
print("PASS  script reader: a white page, notes beside passages, sent to the refiner in one go")
