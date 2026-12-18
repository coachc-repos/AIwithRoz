"""🖍️ Drawn cartoon (user, 2026-12-17: "work until the fidelity is the same as the video I had you reference, use any
means necessary to add it as a style I would like to start with for the whole video or only parts"): a cartoon scene
as a shot list, a Grok drawing a shot (stubbed here: no paid call), one cast and one place look, the app's lettering."""
import io, json, os, re, sys, tempfile, threading
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
import explainer_video as xv, explainer_toons as tn, explainer_toondraw as td
from PIL import Image

# ---- the writers' rule: in the system prompt, and the whole-video rule has a drawn form
assert " ".join(tn.DRAWN_RULE.split()) in " ".join(xv.SYSTEM_PROMPT.split())
for need in ("ONE SHOT A SENTENCE", "data-shot", "wide", "close", "insert", "card", "data-draw", "data-who", "data-place", "toon-bubble", "toon-cap",
             "never ask for words, numbers or writing in the drawing", "never name a brand, a logo, or a real, named person"):
    assert need in tn.DRAWN_RULE, need
cast = [{"name": "Mom", "role": "", "toon": "woman", "shirt": "#a78bfa", "skin": "light", "hair": "grey", "look": "about seventy, round glasses"},
        {"name": "the narrator", "role": "", "toon": "woman", "shirt": "#f08fc0", "skin": "light", "hair": "black"}]
rule = tn.whole_video_rule("Host: hi", cast, drawn=True)
assert "THIS WHOLE VIDEO IS A DRAWN CARTOON" in rule and "shot list" in rule and "Mom" in rule and "data-toon people" in rule
assert "THIS WHOLE VIDEO IS A CARTOON (" in tn.whole_video_rule("Host: hi", cast), "the app-drawn cartoon keeps its own rule"

# ---- what the picture model is told: one house style, the cast by look, no lettering
assert "bean" in td.STYLE and "ink" in td.STYLE and "No text" in td.STYLE
line = td.person_line(cast[0])
assert line.startswith("Mom: a woman with grey hair") and "dusty violet bean body" in line and line.endswith("about seventy, round glasses")
sheet = td.sheet_prompt(cast)
assert "Character sheet" in sheet and "2 cartoon characters" in sheet and "Number 2 from the left, the narrator" in sheet
wide = {"shot": "wide", "draw": "A living room. Mom sits at the table.", "who": "Mom"}
pr = td.shot_prompt(wide, cast, True, True)
assert pr.startswith("Wide shot") and "Mom: a woman with grey hair" in pr and "the narrator:" not in pr and "exactly like the same characters in the reference" in pr
assert "this same place, drawn before" in pr and pr.endswith(td.STYLE)
ins = td.shot_prompt({"shot": "insert", "draw": "A phone on a table", "who": ""}, cast, True)
assert ins.startswith("Insert shot") and "only for its drawing style" in ins and "Mom:" not in ins
assert "Mom:" in td.shot_prompt({"shot": "close", "draw": "Mom frowns", "who": ""}, cast, False), "no data-who: the people its words name"
k = td.shot_key(wide, cast)
assert k == td.shot_key(dict(wide), cast) and k != td.shot_key({**wide, "take": 1}, cast) and k != td.shot_key(wide, [{**cast[0], "look": "red hat"}])
assert k == td.shot_key({**wide, "draw": "a living room.  mom sits at the table."}, cast), "spacing and case do not make a new drawing"

# ---- a drawn scene in a video: compiled, keyed, its lettering kept off the faces
p = xv.ensure_sample_project(tmp, "Drawn cartoon test")
p.data["cartoon_cast"] = cast; p.save()
raw = p.read(p.version_name(1))
m = re.search(r'<section id="([^"]+)"([^>]*)>', raw)
body = ('<div class="toon-shot" data-shot="wide" data-at="start" data-who="Mom" data-place="mom\'s living room" data-draw="A living room on Christmas Eve. Mom sits at the table.">'
        '<div class="toon-cap small" style="left:90px; top:500px" data-anim="pop" data-at="+0.4">Christmas Eve</div></div>'
        '<div class="toon-shot" data-shot="close" data-at="+2.0" data-who="Mom" data-place="mom\'s living room" data-move="push" data-draw="Mom raises an eyebrow">'
        '<div class="toon-bubble" style="left:1180px; top:620px" data-anim="pop" data-at="+2.3">Should I avoid it?</div></div>'
        '<div class="toon-shot" data-shot="card" data-at="+4.0">Well, it basically is</div>'
        '<div class="toon-shot" data-shot="zoomy" data-at="+5.5" data-move="spin" data-draw="A mail sorting room at night"></div>')
tag = m.group(0)
tag2 = (re.sub(r'data-kind="[^"]*"', 'data-kind="scene"', tag) if "data-kind" in tag else tag[:-1] + ' data-kind="scene">')[:-1] + ' data-style="cartoon">'
end = raw.index("</section>", m.end())
p.write(p.version_name(1), raw[:m.start()] + tag2 + body + raw[end:]); p._compiled = None
c = p.compile()
s0 = c["slides"][0]
assert s0["drawn"] and s0["cartoon"] and not any("words on screen" in w["msg"] for w in s0["warnings"]), s0["warnings"]
assert not c["slides"][1].get("drawn")
shots = c["toon_shots"]
assert [s["shot"] for s in shots] == ["wide", "close", "card", "wide"] and [bool(s.get("key")) for s in shots] == [True, True, False, True]
assert shots[0]["place"] == "mom's living room" and c["toon_dir"] == str(p.dir)
sec = re.search(r'<section[^>]*id="' + s0["id"] + r'"[^>]*>.*?</section>', c["html"], re.S).group(0)
assert 'data-hud="off"' in sec and 'data-transition="cut"' in sec and 'data-key="' + shots[0]["key"] + '"' in sec
assert 'data-move="push"' in sec and "spin" not in sec and 'class="toon-shot card"' in sec
assert "top:90px" in sec and "top:500px" not in sec, "a caption in the middle of the frame goes to a top corner"
assert "top:120px" in sec and "top:620px" not in sec, "a bubble low in the frame goes to the top band"
st = td.state(p, c)
assert (st["shots"], st["made"], st["missing"], st["pictures"]) == (3, 0, 3, 4) and st["slides"] == [s0["id"]] and st["high"] == round(4 * td.PRICE_HIGH, 2)
assert td.payload(c) == {} and '"toon_imgs": {}' in xv.page_html(c, mode="render")

# ---- drawing: the cast sheet first, a place's first wide shot before the shots that follow its look; nothing twice
calls = []
def fake_draw(prompt, refs=None, *, api_key, size=2816):
    assert api_key == "k"
    calls.append((prompt, len(refs or [])))
    if "mail sorting" in prompt and not fake_draw.failed:
        fake_draw.failed = True
        raise td.DrawError("Grok could not draw the picture: moderation")
    b = io.BytesIO(); Image.new("RGB", (64, 36), (30, 40, 90)).save(b, "JPEG"); return b.getvalue()
fake_draw.failed = False
td.draw = fake_draw
logs = []
res = td.make(p, c, api_key="k", cancel=threading.Event(), status=lambda **k: None, log=logs.append)
assert (res["made"], res["failed"]) == (2, 1), res
assert calls[0][0].startswith("Character sheet") and calls[0][1] == 0
assert calls[1][0].startswith("Wide shot") and "living room" in calls[1][0] and calls[1][1] == 1, "the place's first wide shot: the cast sheet alone"
close = next(x for x in calls if x[0].startswith("Close-up"))
assert close[1] == 2 and "this same place, drawn before" in close[0], "a later shot of the place gets the place's drawing too"
st = td.state(p, p.compile())
assert (st["made"], st["missing"]) == (2, 1) and st["errors"] and "moderation" in st["errors"][0]["msg"] and st["pictures"] == 1
n = len(calls)
assert td.make(p, p.compile(), api_key="k", log=logs.append) | {"redrawn": 0, "weak": []} == {"made": 1, "failed": 0, "redrawn": 0, "weak": []} and len(calls) == n + 1, "only the missing shot, no new cast sheet"
assert td.state(p, p.compile())["missing"] == 0 and not td.state(p, p.compile())["errors"]
assert td.make(p, p.compile(), api_key="k", log=logs.append) | {"redrawn": 0, "weak": []} == {"made": 0, "failed": 0, "redrawn": 0, "weak": []} and len(calls) == n + 1
try:
    td.make(p, p.compile(), api_key="", log=logs.append, again=True, slides=[s0["id"]]); raise SystemExit("no key must be refused")
except td.DrawError:
    pass

# ---- the page: local files in a render page, the preview's own addresses in the preview
pay = td.payload(p.compile())
assert len(pay) == 3 and all(v.startswith("file://") for v in pay.values())
page = xv.page_html(p.compile(), mode="render")
assert "img-src data: file:;" in page and shots[0]["key"] in page
prev = xv.page_html(p.compile(), mode="preview", toon_src=lambda rel: "/api/explainer/x/file?path=" + rel)
assert "img-src data: 'self';" in prev and "/api/explainer/x/file?path=toons/" + shots[0]["key"] + ".jpg" in prev
assert "img-src data:;" in xv.page_html(xv.ensure_sample_project(tmp / "plain", "Plain").compile(), mode="render"), "other videos keep the strict policy"

# ---- a new take draws again under a new name (the old drawing stays for undo); a changed look is a new cast sheet
p.data["toon_takes"] = {s0["id"]: 1}; p.save()
c2 = p.compile()
assert [s["key"] for s in c2["toon_shots"] if s.get("key")] != [s["key"] for s in shots if s.get("key")] and td.state(p, c2)["missing"] == 3
assert td.path_of(p.dir, shots[0]["key"]).is_file()
assert td.cast_key(cast) != td.cast_key([{**cast[0], "look": "a red hat"}, cast[1]])

# ---- whole video and parts: the flag, the rule in every writer's context, the page's menus, the routes
xv.set_cartoon_all(p, True, drawn=True)
assert p.data["cartoon_all"] and p.data["cartoon_draw"] and xv.project_look(p) == xv.FILM_LOOK_DEFAULT
ctx = "\n".join(b.get("text", "") for b in xv._context_blocks(p, p.timeline()) if b.get("type") == "text")
assert "THIS WHOLE VIDEO IS A DRAWN CARTOON" in ctx and "Mom" in ctx
xv.set_cartoon_all(p, True)
assert not p.data["cartoon_draw"], "the app-drawn cartoon is its own choice"
assert "draw" in xv.JOB_LANES
gui = (ROOT / "web_gui.py").read_text(); tpl = (ROOT / "templates/index.html").read_text()
js = (ROOT / "static/explainer/runtime.js").read_text(); css = (ROOT / "static/explainer/design.css").read_text()
for need in ('"/api/explainer/<pid>/toon-draw"', '"toons")', 'cartoon_draw = data.get("cartoon_all") == "drawn"', "toon_src=_clip_url", 'out["toon_draw"] =',
             'lane="draw"', "_xtd.xai_key = lambda: _saved_or_env_key"):
    assert need in gui, need
for need in ('<option value="flat-drawn">Cartoon · Stick & Ink</option>', "['flat-drawn', XV_TOON_STYLES.ink]", "look: Cartoon · Stick & Ink, the whole video",
             "Cartoon · Stick & Ink, the whole video (hand-drawn, stick arms)", "cartoon_all: drawn ? 'drawn' : true", 'id="xvDrawBar"', "function xvToonDraw(again)",
             "_xvApi('/toon-draw')", "'drawn': 'Make this a drawn cartoon scene:", "s.toon_draw && [s.toon_draw.v, s.toon_draw.made]"):
    assert need in tpl, need
for need in ("function toonShots(t)", "CFG.toon_imgs", "toon-drawn-full"):
    assert need in js, need
for need in (".toon-shot {", ".toon-cap {", ".toon-card-line {"):
    assert need in css, need
for f in ("explainer_toondraw.py", "explainer_toons.py", "explainer_video.py", "web_gui.py", "templates/index.html", "static/explainer/design.css", "static/explainer/runtime.js"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  drawn cartoon: a shot list a scene, a Grok drawing a shot with one cast and one place look, the app's lettering; whole video or parts")
