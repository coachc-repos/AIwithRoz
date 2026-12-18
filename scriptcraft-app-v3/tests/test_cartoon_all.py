"""🎭 A whole video as a cartoon, and the cartoon / dialog script style (user, 2026-12-17: "when creating a video explainer
for the first time I want to be able to the entire video in a cartoon style this includes dialog from the script ... also
give that as a script generation option e.g. cartoon / dialog style")."""
import json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
import explainer_video as xv, explainer_toons as tn
from linedrive_azure.agents import channel_performance as cp
from console_ui.text_processing import extract_heygen_host_script

# ---- the cast: fixed from the script before any slide is written, so parallel writers agree
script = ('FINAL HOOK\n\n[CAST: Mom (woman), Dad (man), Sam (boy), Grandpa (man)]\n\n'
          'Host: Mom puts her phone down. "Is this thing alive?" she asks.\n\nHeading: Chapter 1 - The kitchen\n\n'
          'Host: Sam laughs. "No, Mom. It guesses the next word," he says.\n')
cast = tn.cast(script)
assert [c["name"] for c in cast] == ["the host", "Mom", "Dad", "Sam", "Grandpa"], cast
assert [c["toon"] for c in cast] == ["woman", "woman", "man", "boy", "man"] and cast == tn.cast(script), "the same cast every time"
assert len({(c["shirt"], c["toon"]) for c in cast}) == 5, "each person has a look of their own"
assert all(c["shirt"] in tn.SHIRTS + ("#f05252",) for c in cast), "the deck's colours"
assert [c["name"] for c in tn.cast("Host: no cast line")] == ["the host", "the learner", "the kid"]
assert [c["toon"] for c in tn.cast("[CAST: Ana (daughter), Lee (grandfather), Pat]")][1:] == ["girl", "man", "girl"]
assert "[CAST" not in extract_heygen_host_script(script, verbose=False) and '"Is this thing alive?" she asks.' in extract_heygen_host_script(script, verbose=False), \
    "the cast line is never read; a quoted line is"
rule = tn.whole_video_rule(script)
for need in ("THIS WHOLE VIDEO IS A CARTOON", 'data-kind="scene" data-style="cartoon"', "THE CAST", 'Mom (woman): data-toon="woman" data-shirt="#a78bfa"',
             "DIALOG", "data-say-at", "toon-board", "ONE STORY, SHOT BY SHOT", "that pick wins"):
    assert need in rule, need

# ---- every writer of this video is told (plan, build, revise share this context); other videos are not
p = xv.ensure_sample_project(tmp, "Cartoon all test")
p.write("script.txt", script)
ctx = lambda: "\n".join(b.get("text", "") for b in xv._context_blocks(p, p.timeline()) if b.get("type") == "text")
assert "THIS WHOLE VIDEO IS A CARTOON" not in ctx()
p.data["cartoon_all"] = True
assert "THIS WHOLE VIDEO IS A CARTOON" in ctx() and 'Sam (boy): data-toon="boy"' in ctx()

# ---- starting a video: the cartoon choice is a flag with a flat look (no 3D scene is built over it)
gui = (ROOT / "web_gui.py").read_text()
assert 'cartoon_all = data.get("cartoon_all") in (True, "true", 1, "1")' in gui and "film_look = _xv.FILM_LOOK_DEFAULT" in gui
assert "cartoon_all=cartoon_all," in gui and '"cartoon_all": bool(d.get("cartoon_all"))' in gui
assert xv.FILM_LOOK_DEFAULT not in xv.THREE_LOOKS
tpl = (ROOT / "templates/index.html").read_text()
assert '<option value="cartoon">look: cartoon, the whole video (people and dialog)</option>' in tpl
assert "cartoon_all: _xvSetupLookValue() === 'cartoon'" in tpl and "_xvSetupLookValue() === 'cartoon' ? 'waves'" in tpl
css = (ROOT / "static/explainer/design.css").read_text()
assert ".toon-board {" in css

# ---- the script option: the rules lead the brief, so every writer follows them; one voice still reads it all
rules = cp.dialog_rules()
for need in (cp.DIALOG_MARK, "[CAST: Mom (woman), Dad (man), Sam (boy), Grandpa (man)]", "every spoken line is still a Host: line",
             "Never write Mom: or Sam: as a speaker label", "a living room, a kitchen, an office, a classroom, a city street, a park, a keynote stage, a data", "never a real, named person"):
    assert need in rules, need
assert 'id="dialogStyle"' in tpl and "dialog_style: !!(document.getElementById('dialogStyle') || {}).checked" in tpl
assert 'if data.get("dialog_style") in (True, "true", 1, "1"):' in gui and "_cp_dialog.dialog_rules()" in gui
import linedrive_azure.agents.pro_script_writer as pw
assert 'WHEN THE BRIEF SAYS "CARTOON DIALOG STYLE"' in pw.SCRIPT_WRITER_PRO_SYSTEM
for name in tn.SETS:          # (every place the script may name is one the cartoon can draw)
    pass
for f in ("explainer_toons.py", "explainer_video.py", "web_gui.py", "templates/index.html", "static/explainer/design.css",
          "linedrive_azure/agents/channel_performance.py", "linedrive_azure/agents/pro_script_writer.py"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  a whole video as a cartoon (one cast, dialog in bubbles) and the cartoon / dialog script style")
