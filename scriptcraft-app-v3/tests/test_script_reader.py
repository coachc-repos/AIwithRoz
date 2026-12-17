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
# 🔊 listen and 🎙️ speak (user, 2026-12-17: "a button to listen to the script and to provide notes using my voice. Do the
# same for the idea generator"): the browser's own speech, in the reader and beside both idea boxes.
for need in ("function voiceInto(elOrId, btn)", "window.SpeechRecognition || window.webkitSpeechRecognition", "function _readerListen()",
             "new SpeechSynthesisUtterance(", 'id="readerListen"', 'id="readerSpeakNote"', "function _readerSpeakNote(btn)", 'class="rd-mic"',
             """onclick="voiceInto('ideaGenRequest', this)\"""", """onclick="voiceInto('ideaRefineText', this)\"""", "el.dispatchEvent(new Event('input', { bubbles: true }))"):
    assert need in tpl, need
assert "@media (max-width: 900px) { #scriptReader .rd-grid { grid-template-columns:minmax(0, 1fr)" in tpl, "one column on a phone"
a, b = tpl.index("// ---- 📖 Reader"), tpl.index("// ---- Edit the script by hand")
with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False) as f:
    f.write(tpl[a:b])
r = subprocess.run(["node", "--check", f.name], capture_output=True, text=True)
assert r.returncode == 0, r.stderr[:600]
assert 'style="\' + ui' in tpl[a:b] and '"Segoe UI"' not in tpl[a:b], "no double quote inside a style attribute"
assert tpl == (ROOT.parent / "scriptcraft-app-v3-container" / "templates/index.html").read_text(), "the cloud copy differs"
print("PASS  script reader: a white page, notes beside passages, sent to the refiner in one go")
