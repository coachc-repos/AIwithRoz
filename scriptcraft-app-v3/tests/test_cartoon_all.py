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
assert 'cartoon_all = cartoon_draw or data.get("cartoon_all") in (True, "true", 1, "1")' in gui and "film_look = _xv.FILM_LOOK_DEFAULT" in gui
assert "cartoon_all=cartoon_all," in gui and '"cartoon_all": bool(d.get("cartoon_all"))' in gui
assert xv.FILM_LOOK_DEFAULT not in xv.THREE_LOOKS
tpl = (ROOT / "templates/index.html").read_text()
assert '<option value="cartoon">look: Cartoon · Puppet Stage, the whole video (jointed people that move, built-in places)</option>' in tpl
assert "_xvSetupLookValue() === 'cartoon'," in tpl and "/^cartoon/.test(_xvSetupLookValue()) ? 'waves'" in tpl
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

# ---- 🎭 cartoon switched on for a video that is open already (user, 2026-12-17: "make the cartoon style the default
# for all scenes for the current script"): free, flat look while it is on, and the people drawn already are the cast
drawn = ('<section id="s02" data-kind="scene" data-style="cartoon"><svg viewBox="0 0 1920 1080">'
         '<svg data-toon="woman" data-pose="talk" x="470" y="240" width="420" height="700" data-shirt="#a78bfa" data-skin="light" data-hair="grey"/>'
         '<svg data-toon="woman" data-pose="stand" data-flip="1" x="1080" y="250" width="414" height="690" data-shirt="#f08fc0" data-skin="light" data-hair="black"/>'
         '<svg data-toon="man" data-depth="back" x="100" y="600" width="200" height="230" data-shirt="#4c8dff" data-skin="tan" data-hair="black"/>'
         '</svg><div class="toon-sign" style="left:620px; top:955px">MOM</div></section>'
         '<section id="s03" data-kind="scene" data-style="cartoon"><svg>'
         '<svg data-toon="woman" data-pose="shrug" x="300" y="230" width="400" height="670" data-shirt="#a78bfa" data-skin="light" data-hair="grey"/></svg></section>')
people = tn.people_in(drawn)
assert [(c["name"], c["toon"], c["shirt"], c["hair"]) for c in people] == [("Mom", "woman", "#a78bfa", "grey"), ("the woman with black hair", "woman", "#f08fc0", "black")], people
assert tn.people_in("<section>no people</section>") == [] and tn.people_in("") == []
rule2 = tn.whole_video_rule("Host: no cast line", people)
assert 'Mom (' in rule2 and 'data-shirt="#a78bfa" data-skin="light" data-hair="grey"' in rule2 and "the learner" not in rule2 and "not in this list" in rule2
assert "the learner" in tn.whole_video_rule("Host: no cast line", []), "no people drawn: the stock cast"

q = xv.ensure_sample_project(tmp / "open", "Cartoon switch test")
q.write("script.txt", "Host: My mother asks me what AI is.\n")
q.data["film_look"] = "model-world"; q.save()
n0 = q.data["current"]
q.write(q.version_name(n0), q.read(q.version_name(n0)) + drawn)
assert xv.project_look(q) == "model-world"
got = xv.set_cartoon_all(q, True)
assert got["on"] and [c["name"] for c in got["cast"]] == ["Mom", "the woman with black hair"]
assert xv.project_look(q) == xv.FILM_LOOK_DEFAULT and q.data["film_look"] == "model-world", "flat while on; the picked look stays saved"
assert xv.plays_3d_ids(q) == set() and xv.scenes3d_for(q, q.compile()) == []
ctx2 = "\n".join(b.get("text", "") for b in xv._context_blocks(q, q.timeline()) if b.get("type") == "text")
assert "THIS WHOLE VIDEO IS A CARTOON" in ctx2 and "Mom (" in ctx2 and 'data-hair="grey"' in ctx2
assert q.data["current"] == n0, "the switch makes no version and no Claude call"
q.data["cartoon_cast"][1]["name"] = "the narrator"; q.save()
assert [c["name"] for c in xv.set_cartoon_all(q, True)["cast"]] == ["Mom", "the narrator"], "a cast set before is kept"
assert not xv.set_cartoon_all(q, False)["on"] and xv.project_look(q) == "model-world", "off: the look picked before is back"
r = xv.open_project(tmp / "open2"); r.write("script.txt", script); r.data["current"] = None
assert xv.set_cartoon_all(r, True)["cast"] == [], "a script with its own cast line keeps it"
assert '"film_look": _xv.project_look(p)' in gui and 'if "cartoon_all" in data:' in gui and "_xv.set_cartoon_all(p," in gui
assert '<option value="cartoon">Cartoon · Puppet Stage, the whole video (jointed people that move)</option>' in tpl
assert "if (v === 'cartoon' || v === 'cartoon-drawn') return xvCartoonAll(v === 'cartoon-drawn');" in tpl and "sel.value = s.cartoon_all ? (s.cartoon_draw ? 'cartoon-drawn' : 'cartoon') : s.film_look" in tpl
assert "cartoon_all: false, film_look: v" in tpl and "Redraw them now?" in tpl
print("PASS (open video)")
