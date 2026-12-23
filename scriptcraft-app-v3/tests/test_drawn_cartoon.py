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
             "never ask for words, numbers or writing in the drawing", "never ask for a logo or a badge", "A REAL PRODUCT the sentence is about", "A REAL, NAMED PERSON the sentence is about", "ONLY words the narration quotes from them", "is drawn as a POST CARD"):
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
# ---- 🧑 real people are cast members drawn as likenesses; posts are post cards (user, 2026-12-19)
real = tn.real_people("Title: Elon on AI This Week\nElon posted two hundred ten times this week.", "")
assert [c["name"] for c in real] == ["Elon Musk"] and real[0]["real"] and real[0]["hair"] == "brown" and "bomber" in real[0]["look"]
assert tn.real_people("A script about mail and a mom.", "") == []
got = tn.real_people("", '<div class="toon-shot" data-real="Lisa Su: a woman with short black hair and glasses, in a dark blazer" data-who="Lisa Su"></div>')
assert got[0]["name"] == "Lisa Su" and got[0]["toon"] == "woman" and got[0]["hair"] == "black"
assert tn.real_people("Elon Musk", "", [{"name": "Elon Musk"}]) == []            # (already in the cast: once)
line = td.person_line(real[0])
assert "caricature of the real Elon Musk" in line and "bomber jacket" in line and "bean body" not in line
_cast = tn.cast("") + real
assert [c["name"] for c in td._named("Elon Musk holds a phone", "Elon, the host", _cast)] == ["the host", "Elon Musk"]
assert [c["name"] for c in td._named("Elon Musk holds a phone at the desk", "the host", _cast)] == ["the host", "Elon Musk"]
assert td._named("a pile of mail", "", _cast) == []
assert "caricature of the real Elon Musk" in td.shot_prompt({"shot": "wide", "draw": "Elon Musk holds a phone.", "who": "Elon Musk"}, _cast, True)
block = tn.real_block(_cast)
assert "Elon Musk (REAL PERSON" in block and "- the host\n" in block and tn.real_block([]) == ""
assert "Elon Musk (REAL PERSON" in tn.whole_video_rule("", None, drawn=True, real=real) and "REAL PERSON" not in tn.whole_video_rule("", None, drawn=False, real=real)
assert "post CARD" in td.CHECK_RULES and "caricature of a real person" in td.CHECK_RULES
_gui = (ROOT / "web_gui.py").read_text()
assert _gui.count("_xtd.voice_cast(") == 3              # (no voice and no made-up line for a real person)

# ---- 🚗 real products look like the real ones; a video's 3D models travel with it (user, 2026-12-19)
import explainer_models3d as m3
assert m3.real_things("Tesla Cybercab")[0][0] == "Tesla Cybercab" and m3.real_things("a white Tesla Model Y")[0][0] == "Tesla Model Y"
assert m3.real_things("a white Tesla car")[0][0] == "Tesla car" and m3.real_things("an orange tabby cat") == []
rp = m3.reference_prompt("a white Tesla Model Y")
assert "The real Tesla Model Y" in rp and "no grille" in rp and "in white" in rp and "not a generic lookalike" in rp
assert "butterfly doors" in m3.reference_prompt("Tesla Cybercab") and "The real" not in m3.reference_prompt("an orange tabby cat")
assert "The Tesla Cybercab is drawn as the real one" in td.shot_prompt({"shot": "wide", "draw": "A cat sits on a Tesla Cybercab.", "who": ""}, [], False)
_old = os.environ.get("SCRIPTCRAFT_CHANNEL_DIR")
with tempfile.TemporaryDirectory() as _t:
    _a, _b, _proj = Path(_t) / "a", Path(_t) / "b", Path(_t) / "proj"
    os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(_a)
    (_a / "models3d").mkdir(parents=True)
    (_a / "models3d" / "an-orange-tabby-cat.json").write_text(json.dumps({"mesh": "an orange tabby cat", "name": "cat"}))
    (_a / "models3d" / "an-orange-tabby-cat.mesh.json").write_text("{}")
    assert m3.pack(_proj, ["an orange tabby cat", "a thing never made"]) == 2 and m3.pack(_proj, ["an orange tabby cat"]) == 0
    os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(_b)             # (another computer: its library has no cat)
    assert m3.load("an orange tabby cat") is None
    assert m3.unpack(_proj) == 2 and m3.unpack(_proj) == 0 and m3.load("an orange tabby cat")["name"] == "cat"
if _old is None:
    os.environ.pop("SCRIPTCRAFT_CHANNEL_DIR", None)
else:
    os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = _old

# ---- 🔴 the script's own subscribe ask: no second subscribe slide, the red button on its slide (user, 2026-12-19)
class _P:
    def __init__(self, spoken, data=None): self.spoken, self.data = spoken, dict(data or {})
    def read(self, name): return self.spoken if name == "spoken.txt" else ""
assert xv.subscribe_out(_P("A new one comes out every week, so subscribe and you will get the next one."))
assert not xv.subscribe_out(_P("Nothing about that here.")) and xv.subscribe_out(_P("Nothing.", {"subscribe_off": True}))
assert not xv.subscribe_out(_P("so subscribe now", {"subscribe_keep": True}))          # (the user turned the slide on)
assert xv._SUB_KICKER_RE.sub(r'<div class="yt-sub"\1>Subscribe</div>', '<div class="kicker">Subscribe</div><div class="kicker">Weekly</div>') == '<div class="yt-sub">Subscribe</div><div class="kicker">Weekly</div>'
assert 'class="yt-sub"' in xv.SYSTEM_PROMPT and ".yt-sub {" in css and "in_script" in _gui

# ---- 🎙️ a video made on the beginning of the voiceover takes the whole voiceover (user, 2026-12-19)
class _Q:
    def __init__(self, words, secs, span=None): self.w, self.data, self._span = words, {"audio_seconds": secs}, span
    def read(self, name): return json.dumps(self.w) if name == "words.json" else ""
    def span(self): return self._span
_full = [{"text": f"w{k}.", "start": k * 0.5, "end": k * 0.5 + 0.4} for k in range(200)]
_off = xv.narration_is_start_of(_Q(_full[:60], 30.2), _full, 100.0)
assert _off and _off["have"] == 30.2 and _off["total"] == 100.0 and 29.9 <= _off["end"] <= 30.0, _off
assert xv.narration_is_start_of(_Q(_full[:60], 30.2, span=(0, 10)), _full, 100.0) is None            # (a test clip already)
assert xv.narration_is_start_of(_Q([dict(w, text="other") for w in _full[:60]], 30.2), _full, 100.0) is None
assert xv.narration_is_start_of(_Q(_full, 100.0), _full, 100.0) is None
assert '"/api/explainer/<pid>/full-narration"' in _gui and "xvFullNarration()" in tpl and '"full_voiceover"' in _gui
# ---- 👀 a post on X peeks up from the bottom; 3D pages look like what they are; one row a recording
import explainer_articles as xa
assert "peek" in xa.STYLES and 'item["style"] = "peek" if source == "x"' in (ROOT / "explainer_articles.py").read_text()
_rt = (ROOT / "static/explainer/runtime.js").read_text()
assert "if (a.peek) {" in _rt and "!B && !a.peek" in _rt and "['peek', 'Peeks up from the bottom']" in tpl
_s3 = (ROOT / "static/explainer/scene3d.js").read_text()
for need in ("variant === 'post'", "variant === 'article'", "variant === 'blog'"):
    assert need in _s3, need
assert "_file_md5(" in _gui and "f.copies > 1" in tpl

# ---- 🧑 the narration of a scene also decides its drawing: a real person it names, posts on X as post cards
_cast = tn.cast("") + [tn.real_person("Elon Musk", "", k=0)]
_old = {"slide": "s01", "shot": "wide", "who": "host, learner, kid", "take": "",
        "draw": "On the desk the paper stack towers into a pile of blank slips. Host stands left; learner gasps; kid stares up.",
        "act": "Blank slips keep fluttering down onto the pile."}
_new = dict(_old, said="Elon posted two hundred ten times this week,")
assert td.subjects(_old, _cast) == [] and not td.about_posts(_old)                 # (no narration: as before)
assert [c["name"] for c in td.subjects(_new, _cast)] == ["Elon Musk"] and td.about_posts(_new)
assert td.shot_key(_new, _cast) != td.shot_key(_old, _cast)
_same = dict(_old, said="The car drives itself now.")                              # (nothing to add: loose names only)
assert td.subjects(_same, _cast) == [] and not td.about_posts(_same)
_pr = td.shot_prompt(_new, _cast, True)
assert "caricature of the real Elon Musk" in _pr and "Elon Musk is the one this picture is about" in _pr
assert "stack of post cards" in _pr and "pile of post cards" in _pr and "blank slips" not in _pr and td.POST_CARDS in _pr
assert "Exactly 4 people are in this picture" in _pr and "the host: " in _pr, _pr[:600]
assert "Elon" not in td.shot_prompt(_old, _cast, True)
assert "Post cards keep fluttering" in td.act_prompt(_new) and "Blank slips" in td.act_prompt(_old)
assert td.subjects(dict(_new, shot="insert"), _cast) == []                         # (a thing's close-up stays a thing)
_xvs = (ROOT / "explainer_video.py").read_text()
assert 'rec["said"] = said' in _xvs and "_draw.path_of(toon[\"dir\"], rec[\"key\"]).is_file()" in _xvs
assert "Count the people" in td.CHECK_RULES
# (a real person keeps a whole body: no stick legs; the names of the drawings and the cast sheet stay)
_el = _cast[-1]
assert "stick legs as everyone else" in td.person_line(_el) and "Never thin stick legs" in td.look_line(_el)
assert "Never thin stick legs" in _pr and "stick legs as everyone else" not in _pr and "Never thin stick legs" in td.sheet_prompt(_cast)
assert td.look_line(_cast[0]) == td.person_line(_cast[0]) and "stick legs" in td.CHECK_RULES
# ---- 🔢 the count caption of a shot about posts sits on the pile (found in the finished drawing)
assert td.cap_on(_new, {"data-at": "two hundred ten times"}) == td.ON_PILE
assert td.cap_on(_new, {"data-at": "this week"}) == "" and td.cap_on(_old, {"data-at": "two hundred ten times"}) == ""
assert td.cap_on(_old, {"data-on": "the red car"}) == "the red car"
class _SpotClient:
    class messages:
        @staticmethod
        def create(**kw):
            class _B: text = '{"found": true, "x0": 0.2, "x1": 0.5, "y0": 0.1, "y1": 0.9}'
            class _M: content = [_B()]
            return _M()
_j = io.BytesIO(); Image.new("RGB", (320, 180), "#445").save(_j, "JPEG")
assert td.find_spot(_SpotClient, _j.getvalue(), td.ON_PILE) == {"x": 0.35, "y": 0.5, "w": 0.3, "h": 0.8}
assert '(toon.get("spots") or {})' in _xvs and '"spots": dict(self.data.get("toon_spots") or {})' in _xvs
assert ".toon-cap.on {" in (ROOT / "static/explainer/design.css").read_text() and "_xtd.find_spots(" in _gui
assert "head.parentNode.insertBefore(go, head)" in tpl          # (the request bars: first in the Scenes tab)

# ⭐ the star: a video about one real person (its title names them) shows that person in every drawn shot with people
# in it, named in the sentence or not (user, 2026-12-20: "the cartoon scene style change is STILL not always showing
# Elon in the scene"). A drawing made before keeps its name: `said` is only given to a shot with no drawing.
import explainer_toons as _st, explainer_toondraw as _sd
assert _st.star_of("Elon on AI This Week: Tesla Robotaxi vs Owning a Car") == "Elon Musk" and _st.star_of("Why Chips Got Cheap") == ""
_cast = _st.cast("Host: hello.") + [dict(_st.real_person("Elon Musk"), star=True)]
_shot = {"shot": "wide", "who": "the host, the learner, the kid", "draw": "Cartoon studio. The host points at the blank wall screen; the learner and the kid watch.",
         "said": "This is our weekly update to keep you caught up."}
assert [c["name"] for c in _sd.subjects(_shot, _cast)] == ["Elon Musk"]
assert "Elon Musk is the one this picture is about" in _sd.shot_prompt(_shot, _cast, False)
assert _sd.subjects({**_shot, "said": ""}, _cast) == [], "a shot that has its drawing keeps it"
assert _sd.subjects({**_shot, "shot": "close", "who": ""}, _cast) == [], "a close-up of a thing has no person added"
assert _sd.shot_key(_shot, _cast) != _sd.shot_key({**_shot, "said": ""}, _cast)
# a real person's mouth never moves on the narrator's words, and there is one of him only (user, 2026-12-20)
assert not _sd.mouth_ok(_shot, _cast) and _sd.mouth_ok({**_shot, "said": ""}, _st.cast("Host: hello."))
assert "exactly ONE Elon Musk" in _sd.shot_prompt(_shot, _cast, True) and "exactly ONCE" in _sd.CHECK_RULES
assert "THE STAR of this video is Elon Musk" in _st.real_block(_cast) and "THE STAR" not in _st.real_block(_st.cast("Host: hello."))

# the lettering of a drawn shot keeps clear of the frame's edges (user, 2026-12-20: "there should be enough padding on the right")
_rt = (ROOT / "static/explainer/runtime.js").read_text()
assert "function toonLetteringFit(sec)" in _rt and "toonLetteringFit(sec);" in _rt and "TOON_PAD_X = 160" in _rt and "e.__fitW === w0" in _rt

print("PASS  drawn cartoon: a shot list a scene, a Grok drawing a shot with one cast and one place look, the app's lettering; whole video or parts")

# 🚪 a car's doors stay closed in every drawing and clip (the user, 2026-12-21, of a scene drawn again and again:
# "it can't get the robotaxi's right with the doors - can we just keep the doors closed and have the car drive away?")
_brief = ("A busy downtown street at evening. Three Tesla Cybercab robotaxis wait in a row at the curb, doors open. Elon Musk "
          "stands on the sidewalk, watching two small riders step into the first Cybercab. Camera at street level, wide.")
_shot = {"shot": "wide", "draw": _brief, "who": "", "act": "The two riders climb into the first Cybercab and its door closes; Elon Musk nods."}
_b = td.brief_of(_shot)
assert "doors open" not in _b and "step into" not in _b and "wait in a row at the curb." in _b and "stand beside the first Cybercab" in _b, _b
_p = td.shot_prompt(_shot, [], False)
assert td.CAR_DOORS in _p and "Every car has all its doors closed" in _p
_a = td.act_prompt(_shot)
assert "door closes" not in _a and "climb into" not in _a and "pulls away from the curb and drives off" in _a and "Every car door stays closed for the whole clip" in _a, _a
assert td.doors_closed("A door in the hallway is open.") == "A door in the hallway is open.", "only a car's doors"
assert "lift" not in td.doors_closed("The Cybercab's doors lift up and a family climbs in.")
assert td.shot_key(_shot, []) == td.shot_key(dict(_shot), []), "the drawing's name is the brief as written: nothing is drawn again by itself"
_ins = {"shot": "insert", "draw": "A dim parking garage: a long line of parked private family sedans and minivans. On the hood of the nearest family sedan lie car keys.", "who": ""}
assert td.ORDINARY_CARS in td.shot_prompt(_ins, [], False) and "not a Cybercab" in td.ORDINARY_CARS
import explainer_toons as _tn
assert "A CAR KEEPS ITS DOORS CLOSED" in (ROOT / "explainer_toons.py").read_text(encoding="utf-8")
print("ok    a car's doors stay closed in drawings and clips; an everyday car is not drawn as the robotaxi")
# (an everyday car the brief names stays one in a Tesla video, and an insert with no cast has no people)
_ins2 = dict(_ins, tesla=True, said="Families who buy cars lose money on a Cybercab")
assert td.tesla_car(_ins2) == "" and "There are no people in this picture at all" in td.shot_prompt(_ins2, [], True)
assert td.tesla_car({"shot": "wide", "tesla": True, "said": "the Cybercab", "draw": "A white electric car waits at the curb."}) != ""
print("ok    a family sedan in a Tesla video is not the story's Tesla")

# 🧑 a real person's arms are normal arms, in the drawing request and in the picture check (the creator, 2026-12-23:
# "elon cartoon style keeps using thin arms for Elon!!")
import explainer_toondraw as _td2
_elon = {"name": "Elon Musk", "real": True, "look": "a tall man", "aka": ["Elon", "Musk"]}
_pr = _td2.shot_prompt({"shot": "close", "draw": "Elon Musk holds up a certificate", "who": "Elon Musk"}, [_elon], True)
assert "Elon Musk's ARMS ARE NORMAL ADULT ARMS" in _pr and "NEVER for Elon Musk" in _pr
assert "ARMS ARE NORMAL" not in _td2.shot_prompt({"shot": "wide", "draw": "Mom reads", "who": "Mom"}, [{"name": "Mom", "toon": "woman"}], True)
assert "A REAL person in THE CAST" in _td2.CHECK_RULES and "every arm of a PLAIN cartoon person" in _td2.CHECK_RULES and "Never mark a real person down for normal arms" in _td2.CHECK_RULES
assert "normal adult forearm" in _td2.shot_prompt({"shot": "insert", "draw": "A hand holds a certificate with a green tick"}, [], False)
print("ok    a real person's arms are normal arms, for the illustrator and for the check")
