"""🧑‍🎨 The cartoon styles, 2026-12-18 (the user's list): named styles; a cartoon scene always gets its place drawn;
people keep their sides from scene to scene; scenes are rewritten beside the video (other scenes stay free);
animated shots (a Grok clip a shot: stubbed here, no paid call); character voices (the ElevenLabs Voice Changer:
stubbed here); speckled grain; the page's menus."""
import array, json, math, os, re, subprocess, sys, tempfile, threading, time, wave
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
import explainer_video as xv, explainer_toons as tn, explainer_toondraw as td, explainer_voices as vo
from PIL import Image

tpl = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
rt = (ROOT / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")

# ---- 1. the styles have names, in the registry and in every menu
assert [s["name"] for s in tn.STYLES] == ["Puppet Stage", "Stick & Ink"] and [s["look"] for s in tn.STYLES] == ["cartoon", "cartoon-drawn"]
for s in tn.STYLES:
    assert tpl.count("Cartoon · " + s["name"]) >= 4, s["name"]          # new video, open video, ticked scenes, a scene's card
    assert f'<option value="{s["look"]}">look: Cartoon · {s["name"]}' in tpl and f'<option value="{s["scene"]}">Cartoon · {s["name"]}</option>' in tpl
assert "Look of the whole video" in tpl and "head.parentNode.insertBefore(look, head.nextSibling)" in tpl, "the Look menu is on top of the Scenes tab"

# ---- 2. any style change goes to every ticked scene
assert "if (_xv.selected.size > 1 && _xv.selected.has(id))" in tpl and "return xvStyleTicked({ value: v });" in tpl
assert "'🎬 Style of ' + ticks + ' ticked…'" in tpl and '<option value="sim">Simulated demo</option>' in tpl

# ---- 5 + 6. the clip menu is wide; the grain is separate specks
assert ".props .xv-clipsel { width:auto; max-width:none; min-width:15em; }" in tpl
grain = (ROOT / "static" / "explainer" / "grain.js").read_text(encoding="utf-8")
assert "var SPECK = 0.04;" in grain and "r() < SPECK ?" in grain

# ---- 9. a cartoon scene without its .scene box gets one, so its place is drawn
p = xv.ensure_sample_project(tmp, "Toon features")
raw = p.read(p.version_name(1))
secs = list(re.finditer(r'<section id="([^"]+)"([^>]*)>', raw))
assert len(secs) >= 3
MOM = 'data-toon="woman" data-shirt="#a78bfa" data-skin="light" data-hair="grey"'
ROZ = 'data-toon="woman" data-shirt="#f08fc0" data-skin="light" data-hair="black"'


def toon_body(left: str, right: str, boxed: bool) -> str:
    inner = ('<svg class="fill" viewBox="0 0 1920 1080">'
             f'<svg {left} data-pose="talk" data-mood="happy" x="300" y="220" width="420" height="700" data-at="start"/>'
             f'<svg {right} data-pose="think" data-mood="neutral" x="1210" y="220" width="420" height="700" data-flip="1"/></svg>'
             '<div class="toon-bubble" style="left:200px; top:130px" data-anim="pop" data-at="+0.3">Hello there</div>'
             '<div class="toon-sign" style="left:440px; top:940px">LEFT</div>')
    return ('<div class="scene">' + inner + '</div>') if boxed else inner


def put(html: str, n: int, body: str, extra: str = ' data-set="home"') -> str:
    ms = list(re.finditer(r'<section id="([^"]+)"([^>]*)>', html))
    m = ms[n]
    tag = m.group(0)
    tag = (re.sub(r'data-kind="[^"]*"', 'data-kind="scene"', tag) if "data-kind" in tag else tag[:-1] + ' data-kind="scene">')
    tag = re.sub(r'\sdata-(?:style|set|host)="[^"]*"', "", tag)[:-1] + ' data-style="cartoon"' + extra + ">"
    end = html.index("</section>", m.end())
    return html[:m.start()] + tag + body + html[end:]


html = put(raw, 0, toon_body(MOM, ROZ, False))                  # Mom left, no .scene box
html = put(html, 1, toon_body(ROZ, MOM, True), extra="")        # the next scene: mirrored, and no place named
p.write(p.version_name(1), html); p._compiled = None
c = p.compile()
ids = [m["id"] for m in c["slides"][:2]]
sec = {i: re.search(r'<section[^>]*id="' + i + r'"[^>]*>.*?</section>', c["html"], re.S).group(0) for i in ids}
assert 'class="scene"' in sec[ids[0]] and sec[ids[0]].count('class="scene"') == 1, "the place has a box to be drawn in"
assert sec[ids[1]].count('class="scene"') == 1, "a scene that has its box keeps one"
assert 'data-set="home"' in sec[ids[1]], "a cartoon scene with no place named is in the place of the one before it"

# ---- 7. the same people on the same sides in the next scene
st0, st1 = tn.stage_of(sec[ids[0]]), tn.stage_of(sec[ids[1]])
mom, roz = ("woman", "#a78bfa", "light", "grey"), ("woman", "#f08fc0", "light", "black")
assert st0[mom] < st0[roz] and st1[mom] < st1[roz], (st0, st1)
assert st1[mom] == st0[mom] and st1[roz] == st0[roz], "they took each other's places back"
moved = tn.keep_sides(toon_body(ROZ, MOM, True), st0)
assert re.search(r'data-hair="grey"[^>]*x="300"', moved) and re.search(r'data-hair="black"[^>]*x="1210"[^>]*data-flip="1"', moved), moved
assert "left:1110px" in moved and "left:1350px" in moved, "the bubble and the name plate went with their person"
assert tn.keep_sides(toon_body(MOM, ROZ, True), st0) == toon_body(MOM, ROZ, True), "a scene that agrees is not touched"
solo = '<svg ' + MOM + ' x="1300" y="220" width="420" height="700"/>'
assert tn.keep_sides(solo, st0) == solo, "one person alone is left where the writer put them"
assert "CONTINUITY" in tn.DRAWN_RULE and "data-act" in tn.DRAWN_RULE and " ".join(tn.DRAWN_RULE.split()) in " ".join(xv.SYSTEM_PROMPT.split())
places = [{"name": "moms dining room", "look": "A round table under a lamp. Mom sits on the left, the narrator on the right."}]
assert 'data-place="moms dining room"' in tn.whole_video_rule("Host: hi", [], drawn=True, places=places) and tn.places_block([]) == ""
pr = td.shot_prompt({"shot": "wide", "draw": "The dining room.", "who": ""}, [], False, True, places[0]["look"])
assert "The place, the same in every shot of it: A round table under a lamp" in pr and "same side and in the same seat" in pr
assert "The place, the same" not in td.shot_prompt({"shot": "insert", "draw": "A phone.", "who": ""}, [], False, False, places[0]["look"])


class _Msg:
    def __init__(self, text): self.content = [type("B", (), {"text": text})()]


class _Client:
    def __init__(self, text): self.text, self.calls = text, 0; self.messages = self
    def create(self, **kw): self.calls += 1; self.kw = kw; return _Msg(self.text)


cl = _Client(json.dumps([{"name": "Mom's Dining Room", "look": "A round table. Mom on the left."}, {"name": "", "look": "x"}]))
assert td.ensure_places(p, cl) == [{"name": "moms dining room", "look": "A round table. Mom on the left."}] and cl.calls == 1
assert td.ensure_places(p, cl) and cl.calls == 1, "planned once, then kept"

# ---- 8. scenes are rewritten beside the video: the edit lane stays free, another scene job runs too, and what
#         Claude wrote is merged into the video as it is THEN
log = lambda *a, **k: None
gate = threading.Event()


def wait(test, secs=5.0):
    end = time.time() + secs
    while time.time() < end:
        if test():
            return True
        time.sleep(0.02)
    return False


def hold(proj, cancel, status):
    while not gate.wait(0.02):
        if cancel.is_set():
            raise xv.Cancelled()
    return {"message": "done"}


assert xv.start_job(p, "revise", hold, log, lane="scene", label="Style change: 2", scenes=["s01", "s02"]) is True
assert xv.start_job(p, "revise", hold, log, lane="scene", label="Style change: 1", scenes=["s05"]) is True
assert wait(lambda: xv.busy_scenes(p.id) == {"s01", "s02", "s05"}), xv.busy_scenes(p.id)
assert not xv.job_running(p.id), "the edit lane is free: the video can be changed by hand"
rows = [j for j in xv.jobs_of(p.id) if j["lane"].startswith("scene.")]
assert len(rows) == 2 and all(xv.is_lane(j["lane"]) and j["status"] == "running" for j in rows) and sorted(sum((j["scenes"] for j in rows), [])) == ["s01", "s02", "s05"]
assert xv.cancel_job(p.id, rows[0]["lane"]) and wait(lambda: len(xv.busy_scenes(p.id)) < 3)
gate.set()
assert wait(lambda: not xv.busy_scenes(p.id))
assert not xv.is_lane("scene") and not xv.is_lane("nope") and xv.is_lane("anim") and xv.is_lane("voice")

# revise(): another scene is changed while "Claude" is away; both changes are in the version that is saved
cur = xv.split_sections(p.composition())
a_id, b_id = cur[2]["id"], cur[3]["id"]
real_call = xv.claude_call


def slow_call(client, content, **kw):
    # (while this call is out, the user changes another scene by hand)
    now = xv.split_sections(p.composition())
    now = [{**s, "raw": s["raw"].replace("</section>", "<!--hand edit--></section>")} if s["id"] == b_id else s for s in now]
    p.add_version(now, "edit", "hand edit of " + b_id)
    return {"text": f'CHANGES: redrawn.\n<section id="{a_id}" data-kind="slide"><h2>Claude wrote this</h2></section>', "usage": {}}


xv.claude_call = slow_call
try:
    n, changed, summary = xv.revise(p, None, threading.Event(), lambda *a, **k: None, log, feedback="redo", slide_ids=[a_id], warnings={})
finally:
    xv.claude_call = real_call
final = {s["id"]: s["raw"] for s in xv.split_sections(p.composition())}
assert changed == [a_id] and "Claude wrote this" in final[a_id], changed
assert "<!--hand edit-->" in final[b_id], "the hand edit made meanwhile is still there"
src = (ROOT / "web_gui.py").read_text(encoding="utf-8")
assert 'lane="scene", label=label' in src and "sorted(_xv.busy_scenes(p.id))" in src and '"busy_scenes": busy_now' in src and "_xv.is_lane(lane)" in src
assert "function _xvBusyMarks()" in tpl and "Claude is rewriting this scene. The other scenes are free to change." in tpl

# ---- 3. animated shots: a clip a drawn shot (stubbed), on the page and under a render
p2 = xv.ensure_sample_project(tmp / "anim", "Anim test")
raw2 = p2.read(p2.version_name(1))
body = ('<div class="toon-shot" data-shot="wide" data-at="start" data-who="" data-place="the kitchen" data-draw="A kitchen at night." data-act="Mom walks in from the left and sits down."></div>'
        '<div class="toon-shot" data-shot="close" data-at="+2.0" data-who="" data-place="the kitchen" data-draw="Mom frowns at her phone."></div>'
        '<div class="toon-shot" data-shot="card" data-at="+4.0">Well</div>')
p2.write(p2.version_name(1), put(raw2, 0, body, extra="")); p2._compiled = None
c2 = p2.compile()
shots = td.shots_of(c2)
assert len(shots) == 2 and shots[0]["act"].startswith("Mom walks in") and shots[0]["t1"] == shots[1]["t0"] and shots[0]["t1"] - shots[0]["t0"] == 2.0
wins = td.shot_windows(c2)
assert [w["key"] for w in wins[:2]] == [s["key"] for s in shots] and wins[0]["t1"] == wins[1]["t0"], "the page's own clock"
assert "Mom walks in from the left and sits down." in td.act_prompt(shots[0]) and "NOBODY TALKS" in td.act_prompt(shots[1])
assert "talks" not in td.act_prompt({"shot": "wide", "act": "Mom talks, her mouth moves, and she lifts her phone"}).split("Keep the drawing")[0], "mouths are the app's: no clip shows talking"
assert "No text" in td.act_prompt(shots[0]) and td.clip_seconds(shots[0]) == td.CLIP_MIN and td.clip_seconds({"t0": 0, "t1": 7.2}) == 8
# 🦾 a real person keeps real arms in a clip (user, 2026-12-27: "cartoon animations are still giving spagetti arms!":
# every clip was told that each person has thin noodle arms, also Elon, whose drawing has normal arms)
_cast = [{"name": "Elon Musk", "real": True, "aka": ["Elon", "Musk"], "look": "black jacket"}, {"name": "Mom", "toon": "woman", "hair": "grey"}]
_elon = td.act_prompt({"shot": "close", "who": "Elon Musk", "draw": "Close on Elon Musk at the table.", "act": "Elon Musk frowns and leans back."}, _cast)
assert "Elon Musk is drawn as a real person with NORMAL ADULT ARMS" in _elon and "never bends like a tube" in _elon
assert "tube arms of the drawing" not in _elon and "noodle arms" not in _elon, "a shot of a real person alone never asks for tube arms"
assert "Keep these arms and hands almost still" in _elon and "NOBODY TALKS" in _elon and "Elon Musk frowns and leans back." in _elon
_both = td.act_prompt({"shot": "wide", "who": "Elon Musk, Mom", "draw": "Elon Musk and Mom at a table.", "act": "They look at each other."}, _cast)
assert "Elon Musk is drawn as a real person" in _both and "The other people keep the plain bean bodies and the thin skin-tone tube arms" in _both
_mom = td.act_prompt({"shot": "close", "who": "Mom", "draw": "Mom frowns at her phone.", "act": "Mom frowns."}, _cast)
assert "They keep the plain bean bodies and the thin skin-tone tube arms" in _mom and "NORMAL ADULT ARMS" not in _mom
_two = td.act_prompt({"shot": "wide", "who": "Elon Musk, Sam Altman", "draw": "Elon Musk faces Sam Altman.", "act": "They turn."},
                     _cast + [{"name": "Sam Altman", "real": True, "aka": ["Sam", "Altman"]}])
assert "Elon Musk and Sam Altman are drawn as a real person" in _two and "tube arms of the drawing" not in _two
assert "never becomes a thin tube" in td.act_prompt({"shot": "insert", "draw": "A hand on a gavel.", "act": "The gavel comes down."}, _cast)
assert td.act_prompt(shots[0]) == td.ANIM.format(act=td.act_prompt(shots[0]).split("cartoon. ", 1)[1].split(" Keep the drawing as it is", 1)[0], people=td.ANIM_PEOPLE), "with no cast given the prompt is as it was"
assert td.anim_state(p2, c2)["can"] == 0, "a shot is animated from its drawing: no drawing, no clip"
for s in shots:
    td.path_of(p2.dir, s["key"]).parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (640, 360), (40, 60, 90)).save(td.path_of(p2.dir, s["key"]), "JPEG")
st = td.anim_state(p2, c2)
assert (st["can"], st["moving"], st["seconds"]) == (2, 0, 2 * td.CLIP_MIN) and st["low"] == round(st["seconds"] * td.CLIP_PRICE_LOW, 2)
asked = []


def filmer(prompt, image, out, *, api_key, seconds):
    asked.append((prompt, len(image), seconds))
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "lavfi", "-i", f"testsrc=s=320x180:r=24:d={seconds}", "-pix_fmt", "yuv420p", str(out)], check=True)
    return out


res = td.animate(p2, c2, filmer=filmer, log=log)
assert (res["made"], res["failed"]) == (2, 0) and len(asked) == 2 and all(a[2] == td.CLIP_MIN and a[1] > 500 for a in asked)
p2._compiled = None
c2 = p2.compile()
st = td.anim_state(p2, c2)
assert (st["can"], st["moving"]) == (0, 2)
pay = td.clip_payload(p2, c2, lambda rel: "/file?path=" + rel)
assert set(pay) == {s["key"] for s in shots} and all(v["src"].startswith("/file?path=toons/") and 2.5 < v["seconds"] < 3.5 for v in pay.values())
und = td.under(p2, c2)
assert len(und) == 2 and und[0]["t0"] == wins[0]["t0"] and und[0]["t1"] == wins[0]["t1"] and und[0]["rate"] == td.RATE_MAX, und
assert td.rate_for(6.0, 6.0) == 1.0 and td.rate_for(3.0, 6.0) == td.RATE_MIN and td.rate_for(9.0, 3.0) == td.RATE_MAX
plan = p2.host_plan(c2, 1)
assert plan and [u.get("rate") for u in plan["under"]] == [td.RATE_MAX, td.RATE_MAX], "a render lays the clips under its frames"
page = xv.write_page(p2, c2, "render", "render_v001.html").read_text(encoding="utf-8")
assert '"toon_under": true' in page and re.search(r'<html class="mode-render[^"]* under-on', page)
still = xv.write_page(p2, c2, "render", "stills.html").read_text(encoding="utf-8")
assert '"toon_under": false' in still, "a still or a thumbnail shows the drawing"
prev = xv.page_html(c2, mode="preview", toon_src=lambda rel: "/f?path=" + rel, toon_clips=pay)
assert "media-src 'self'" in prev and '"toon_clips": {"' in prev
# 🎞️ one shot by itself (user, 2026-12-27: "some parts of the animations are fine and I don't want to re-render
# those spots"): a new clip for that shot only; the scene's other shot keeps the clip it has
rows = st["shot_list"][shots[0]["slide"]]
assert [(r["n"], r["key"]) for r in rows] == [(1, shots[0]["key"]), (2, shots[1]["key"])] and rows[0]["t1"] == rows[1]["t0"]
assert all(r["drawn"] and r["moving"] and not r["spoken"] and not r["off"] for r in rows)
kept = td.clip_path(p2.dir, shots[0]["key"]).read_bytes()
os.utime(td.clip_path(p2.dir, shots[1]["key"]), (1, 1))
asked.clear()
res = td.animate(p2, c2, filmer=filmer, log=log, shots=[shots[1]["key"]])
assert (res["made"], res["failed"]) == (1, 0) and len(asked) == 1, (res, len(asked))
assert td.clip_path(p2.dir, shots[0]["key"]).read_bytes() == kept, "the other shot's clip is not touched"
assert td.clip_path(p2.dir, shots[1]["key"]).stat().st_mtime > 1000, "the picked shot has a new clip"
assert td.animate(p2, c2, filmer=filmer, log=log, shots=["no-such-shot"]) == {"made": 0, "failed": 0}
# 🔎 a clip the user asked for plays whatever the check says (user, 2026-12-27: "some i re-animate but nothing changes":
# the check refused the new clip twice, the drawing stayed, and a second clip was paid for). The check looks once,
# no second clip is made, and its words are on the shot's line. A run over the whole video keeps the old rule.
real_check, real_frames = td.check_picture, td._clip_frames
td._clip_frames = lambda path, secs: b"frames"
td.check_picture = lambda client, jpeg, shot, cast, clip=False: {"score": 4, "why": "The folder vanishes in the last frame.", "fix": "Keep the folder."}
try:
    with p2.lock:
        p2.data["toon_clip_off"] = [shots[1]["key"]]
    asked.clear()
    res = td.animate(p2, c2, filmer=filmer, log=log, shots=[shots[1]["key"]], client=object())
    assert (res["made"], res["kept_still"], res["remade"], res["noted"]) == (1, 0, 0, 1) and len(asked) == 1, (res, len(asked))
    assert p2.data["toon_clip_off"] == [] and shots[1]["key"] in td.clips_of(p2, c2), "the picked shot's new clip plays"
    row = td.anim_state(p2, c2)["shot_list"][shots[0]["slide"]][1]
    assert row["note"].startswith("4/10: The folder vanishes") and not row["off"] and row["moving"]
    asked.clear()
    with p2.lock:
        p2.data["toon_clip_off"] = [shots[0]["key"]]
    res = td.animate(p2, c2, filmer=filmer, log=log, shots=[shots[1]["key"]], client=object())
    assert p2.data["toon_clip_off"] == [shots[0]["key"]], "a shot set to its drawing keeps it when another shot is animated"
    asked.clear()
    res = td.animate(p2, c2, filmer=filmer, log=log, again=True, client=object(), auto=True)        # the build's own run: the old rule
    assert (res["made"], res["remade"], res["kept_still"]) == (2, 2, 2) and len(asked) == 4, (res, len(asked))
    assert sorted(p2.data["toon_clip_off"]) == sorted(s["key"] for s in shots) and td.clips_of(p2, c2) == {}
    assert all(r["off"] and r["note"] for r in td.anim_state(p2, c2)["shot_list"][shots[0]["slide"]])
    assert td.set_clip_on(p2, shots[0]["key"], True) and list(td.clips_of(p2, c2)) == [shots[0]["key"]], "▶ Play its clip: the user's choice stands over the check"
    assert td.set_clip_on(p2, shots[0]["key"], False) and td.clips_of(p2, c2) == {} and not td.set_clip_on(p2, "no-such-shot", True)
    td.check_picture = lambda client, jpeg, shot, cast, clip=False: {"score": 9, "why": "", "fix": ""}
    res = td.animate(p2, c2, filmer=filmer, log=log, again=True, client=object())
    assert res["kept_still"] == 0 and p2.data["toon_clip_off"] == [] and p2.data["toon_clip_checks"] == {}, "a clip that passes starts clean"
finally:
    td.check_picture, td._clip_frames = real_check, real_frames
# 🔎 the check of a clip knows what the clip was asked to do, and takes the first frame as the approved drawing
_asked = {}
_real_ask, _real_small = td._ask_json, td._small_jpeg
td._ask_json = lambda client, jpeg, text: (_asked.__setitem__("text", text), {"score": 9, "why": "", "fix": ""})[1]
td._small_jpeg = lambda data, width=1280: data
try:
    td.check_picture(object(), b"frames", {"shot": "insert", "draw": "A thick case folder lies on the bench.",
                                           "act": "The gavel strikes and the case folder slides off the edge and drops out of frame."}, [], clip=True)
    for want in ("The FIRST frame is the approved drawing", "nothing that is already in the first frame counts against the clip",
                 "THE ACTION the animator was asked for: The gavel strikes and the case folder slides off the edge", "What the action asks for is right",
                 "a real person's arms stay normal arms"):
        assert want in _asked["text"], want
    td.check_picture(object(), b"jpeg", {"shot": "wide", "draw": "A kitchen.", "act": "Mom walks in."}, [])
    assert "THE ACTION the animator" not in _asked["text"] and "FIRST frame" not in _asked["text"], "a drawing is checked as before"
finally:
    td._ask_json, td._small_jpeg = _real_ask, _real_small
p2._compiled = None
c2 = p2.compile()
src_gui = (ROOT / "web_gui.py").read_text(encoding="utf-8")
assert 'shot_keys = [str(x) for x in data.get("shots") or [] if str(x)]' in src_gui and "shots=shot_keys or None" in src_gui
assert "function _xvRenderToonShots()" in tpl and "async function xvToonAnimateShot(key, n)" in tpl and "{ animate: true, shots: [key] }" in tpl
assert 'if "clip_on" in data:' in src_gui and "_xtd.set_clip_on(p, str(data.get(\"shot\") or \"\"), bool(data.get(\"clip_on\")))" in src_gui
assert "async function xvToonClipOn(key, on, n)" in tpl and "{ shot: key, clip_on: !!on }" in tpl and "▶ Play its clip" in tpl
assert 'if data.get("split"):' in src_gui and "async function xvToonSplit(all)" in tpl and "✂️ Split this scene into " in tpl
td.set_still(p2, [shots[0]["slide"]], True)
assert td.anim_state(p2, p2.compile())["moving"] == 0 and td.under(p2, p2.compile()) == [], "back to the stills; the clips are kept"
td.set_still(p2, [shots[0]["slide"]], False)
assert len(td.under(p2, p2.compile())) == 2
# 👄 a line someone says: the drawing stays, the mouth follows the words (no clip); a clip never shows talking
talk_body = ('<div class="toon-shot" data-shot="close" data-at="start" data-who="" data-place="the kitchen" data-draw="Mom at the table." data-act="Mom talks.">'
             '<div class="toon-bubble" style="left:900px; top:100px" data-anim="pop" data-at="start">Hello there</div></div>'
             '<div class="toon-shot" data-shot="wide" data-at="+2.0" data-who="" data-place="the kitchen" data-draw="The kitchen."><div class="toon-bubble think" style="left:900px; top:100px" data-at="+2.1">Hmm</div></div>')
p4 = xv.ensure_sample_project(tmp / "talk", "Talk test")
p4.write(p4.version_name(1), put(p4.read(p4.version_name(1)), 0, talk_body, extra="")); p4._compiled = None
c4 = p4.compile()
s4 = td.shots_of(c4)
assert s4[0].get("talk") and not s4[1].get("talk"), "a spoken bubble talks; a thought does not"
m4 = re.search(r'data-talk="([^"]+)"', c4["html"]).group(1).split(";")
assert len(m4) >= 2 and all(len(x.split(",")) == 3 and float(x.split(",")[1]) > float(x.split(",")[0]) for x in m4), m4
for s in s4:
    td.path_of(p4.dir, s["key"]).parent.mkdir(parents=True, exist_ok=True)
    face = Image.new("RGB", (640, 360), (240, 200, 160))
    face.paste((20, 16, 14), (308, 213, 332, 219))            # a small dark mouth on skin, at (0.5, 0.6)
    face.save(td.path_of(p4.dir, s["key"]), "JPEG", quality=95)
mc = _Client('{"found": true, "x": 0.5, "y": 0.6, "w": 0.04, "eyes_y": 0.3}')
assert td.find_mouths(p4, c4, mc, log=log) == 1 and mc.calls == 2, "only the shot where a line is said: the whole drawing, then a close crop"
mouth = p4.data["toon_mouths"][s4[0]["key"]]
assert abs(mouth["x"] - 0.5) < 0.01 and abs(mouth["y"] - 0.6) < 0.012 and re.fullmatch(r"#[0-9a-f]{6}", mouth["skin"]), mouth
im4 = Image.open(td.path_of(p4.dir, s4[0]["key"])).convert("RGB")
assert td._check_mouth(im4, 0.5, 0.6, 0.04) and td._check_mouth(im4, 0.2, 0.3, 0.04) is None, "bare skin with no mark is not a mouth"
grey = Image.new("RGB", (640, 360), (150, 150, 160)); grey.paste((20, 16, 14), (308, 213, 332, 219))
assert td._check_mouth(grey, 0.5, 0.6, 0.04) is None, "a mark on hair or a wall is not a mouth"
assert td.find_mouth(_Client('{"found": true, "x": 0.5, "y": 0.6, "w": 0.04, "eyes_y": 0.58}'), td.path_of(p4.dir, s4[0]["key"]).read_bytes(), "Mom") is None, "a mouth is under the eyes"
p4._compiled = None
c4 = p4.compile()
assert 'data-mouth="0.' in c4["html"]
made4 = []
td.animate(p4, c4, filmer=lambda *a, **k: (made4.append(1), filmer(*a, **k))[1], log=log)
assert len(made4) == 1 and td.anim_state(p4, p4.compile())["spoken"] == 1, "the spoken shot gets no clip"
assert td.find_mouths(p4, c4, _Client('{"found": false}'), again=True, log=log) == 1 and not p4.data["toon_mouths"], "looked for again and not found: the mouth is taken off"
for need in ("toon-mouth", "S.mouth.words" if False else "ws[wi][2]", "data-talk"):
    assert need in rt, need
for need in ("toonUnderAt(s.el, t)", "veil: 0", "rec.vid.className = 'toon-vid'", "TOON_UNDER"):
    assert need in rt, need
assert "setpts=(PTS-STARTPTS)/" in (ROOT / "explainer_video.py").read_text(encoding="utf-8")
for need in ("function xvToonAnimate(picked)", "function xvToonStill()", "🎞️ Animate ' + ta.can + ' shot(s)"):
    assert need in tpl, need

# ---- 4. character voices: Claude's lines (stubbed), the Voice Changer (stubbed), the same length, one undo
p3 = xv.ensure_sample_project(tmp / "voice", "Voice test")
text = "Can you explain it to me? My mother will ask me that over dessert. I will give her the short answer first. No, she does not need to avoid it."
toks = text.split()
words = [{"text": w, "start": round(0.2 + i * 0.3, 3), "end": round(0.2 + i * 0.3 + 0.22, 3)} for i, w in enumerate(toks)]
total = words[-1]["end"] + 0.5
rate = 48000


def tone(freq, secs, amp=9000):
    n = int(secs * rate)
    a = array.array("h", [0]) * (n * 2)
    for i in range(n):
        v = int(amp * math.sin(2 * math.pi * freq * i / rate))
        a[2 * i] = a[2 * i + 1] = v
    return a.tobytes()


with wave.open(str(p3.dir / "narration.wav"), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(rate); w.writeframes(tone(220, total))
before = (p3.dir / "narration.wav").read_bytes()
p3.write("words.json", json.dumps(words))
p3.data["cartoon_cast"] = [{"name": "Mom", "toon": "woman", "shirt": "#a78bfa", "skin": "light", "hair": "grey"},
                           {"name": "the narrator", "toon": "woman", "shirt": "#f08fc0", "skin": "light", "hair": "black"}]
p3.save()
sents = vo.sentences(words)
assert len(sents) == 4 and sents[0]["text"] == "Can you explain it to me?" and sents[1]["w0"] == 6
vo.set_voices(p3, {"Mom": {"voice_id": "voiceMom123", "name": "Granny"}, "the narrator": {"voice_id": "", "name": ""}})
assert vo.voices_of(p3) == {"mom": {"voice_id": "voiceMom123", "name": "Granny"}}
cl = _Client(json.dumps([{"n": 1, "who": "Mom", "words": ""}, {"n": 4, "who": "mom", "words": "she does not need"},
                         {"n": 2, "who": "the narrator", "words": ""}, {"n": 99, "who": "Mom"}]))
lines = vo.find_lines(cl, words, td.cast_of(p3), vo.voices_of(p3))
assert [(l["who"], l["text"]) for l in lines] == [("Mom", "Can you explain it to me?"), ("Mom", "she does not need")], lines
assert "THE PEOPLE\n- Mom" in cl.kw["messages"][0]["content"] and "the narrator" not in cl.kw["messages"][0]["content"].split("THE NARRATION")[0]
vo.save_lines(p3, lines)
stv = vo.state(p3)
assert stv["found"] and stv["todo"] == 2 and stv["seconds"] > 2
sent = []


def changer(path, voice_id):
    with wave.open(str(path), "rb") as w:
        secs = w.getnframes() / w.getframerate()
    sent.append((voice_id, round(secs, 2)))
    out = tmp / f"sts_{len(sent)}.wav"
    with wave.open(str(out), "wb") as w:            # the "new voice": another tone, mono 44.1 kHz, a little short
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(44100)
        n = int((secs - 0.02) * 44100)
        w.writeframes(array.array("h", [int(3000 * math.sin(2 * math.pi * 880 * i / 44100)) for i in range(n)]).tobytes())
    return out.read_bytes(), 123


res = vo.apply(p3, [0], changer=changer, log=log)
assert res == {"made": 1, "failed": 0, "credits": 123} and sent[0][0] == "voiceMom123" and 1.5 < sent[0][1] < 2.2, (res, sent)
after = (p3.dir / "narration.wav").read_bytes()
assert len(after) == len(before), "the narration keeps its length: no scene moves"
with wave.open(str(p3.dir / "narration.wav"), "rb") as w:
    pcm = array.array("h"); pcm.frombytes(w.readframes(w.getnframes()))
old = array.array("h"); old.frombytes(before[44:44 + len(pcm) * 2])


def differs(t0, t1):
    a, b = int(t0 * rate) * 2, int(t1 * rate) * 2
    return sum(1 for i in range(a, b, 97) if abs(pcm[i] - old[i]) > 400)


assert differs(0.3, 1.8) > 50, "the line is in the new voice"
assert differs(2.3, total - 0.1) == 0, "nothing after the line changed"
mid = pcm[int(1.0 * rate) * 2: int(1.4 * rate) * 2]
assert 6000 < max(abs(v) for v in mid) < 12500, "as loud as the stretch it replaced"
assert p3.data["narration_rev"] == 1 and (p3.dir / "narration_edits" / "r000" / "narration.flac").is_file(), "the narration before is kept for Undo"
stv = vo.state(p3)
assert stv["todo"] == 1 and stv["lines"][0]["voice_id"] == "voiceMom123" and stv["lines"][0]["voice"] == "Granny"
p3.data["narration_rev"] = 0                       # (↶ Undo): the first narration comes back
import explainer_reread as rr
assert rr.sync_files(p3) and wave.open(str(p3.dir / "narration.wav"), "rb").getnframes() * 4 == len(before) - 44
try:
    vo.apply(p3, [5], changer=changer, log=log)
    raise AssertionError("no line: refused")
except vo.VoiceError:
    pass
# ---- 💬 a new line for a person: where it goes, the sound with it in, the lines list after it, suggestions
ideas = vo.suggest_lines(_Client(json.dumps([{"slide": "[s01]", "after": 1, "who": "mom", "text": "So it only guesses?", "why": "the viewer's own question"},
                                             {"slide": "s01", "after": 1, "who": "Mom", "text": "twice in one scene"}, {"slide": "s99", "who": "Mom", "text": "no such scene"},
                                             {"slide": "s02", "who": "Nobody", "text": "not in the cast"}])),
                         [{"id": "s01", "text": "One."}, {"id": "s02", "text": "Two."}], td.cast_of(p3))
assert ideas == [{"slide": "s01", "after": 1, "who": "Mom", "text": "So it only guesses?", "why": "the viewer's own question"}], ideas
p5 = xv.ensure_sample_project(tmp / "line", "Line test")
c5 = p5.compile()
sid5 = c5["slides"][1]["id"]
w5 = json.loads(p5.read("words.json"))
plan = vo.plan_line(p5, sid5, "Mom", "So it only guesses", 0, c5)
assert plan["line"] == "So it only guesses." and plan["s0"] == plan["s1"] == plan["w"] and plan["read"] == plan["old_read"] + " So it only guesses."
assert float(w5[plan["w"] - 1]["end"]) <= plan["at"] <= (float(w5[plan["w"]]["start"]) if plan["w"] < len(w5) else 1e9)
try:
    vo.plan_line(p5, sid5, "Mom", "   ", 0, c5); raise AssertionError("an empty line is refused")
except vo.VoiceError:
    pass
if (p5.dir / "narration.wav").is_file():
    take5 = tmp / "take5.wav"
    with wave.open(str(take5), "wb") as w:
        w.setnchannels(2); w.setsampwidth(2); w.setframerate(48000); w.writeframes(tone(660, 1.0))
    with wave.open(str(p5.dir / "narration.wav"), "rb") as w:
        len0 = w.getnframes() / w.getframerate()
    out5 = tmp / "with_line.wav"
    delta5 = vo.insert_audio(p5.dir / "narration.wav", take5, plan["at"], 0.0, out5)
    with wave.open(str(out5), "rb") as w:
        len1 = w.getnframes() / w.getframerate()
    assert abs(delta5 - (1.0 + vo.PAUSE_BEFORE + vo.PAUSE_AFTER)) < 0.01 and abs((len1 - len0) - delta5) < 0.02, (delta5, len1 - len0)
p5.data["toon_lines"] = [{"who": "Mom", "w0": plan["w"] + 3, "w1": plan["w"] + 5, "t0": 9.0, "t1": 10.0, "text": "later"}, {"who": "Mom", "w0": 0, "w1": 1, "t0": 0.1, "t1": 0.5, "text": "early"}]
vo.after_insert(p5, plan, 4, 1.68, 5.0, 6.0, {"voice_id": "voiceMom123", "name": "Granny"})
l5 = p5.data["toon_lines"]
assert [l["text"] for l in l5] == ["early", "So it only guesses.", "later"] and l5[2]["w0"] == plan["w"] + 7 and l5[2]["t0"] == 10.68 and l5[1]["added"] and l5[1]["voice"] == "Granny"
assert "toon-bubble" in vo.line_note(plan) and "So it only guesses." in vo.line_note(plan)
for need in ('if action == "add":', 'if action == "suggest":', "_xvo.insert_audio(narration, take48", "_xvo.line_note(plan)"):
    assert need in src, need
for need in ("function xvToonLineAdd(n)", "function xvToonLineSuggest()", "3. Add a line to a scene"):
    assert need in tpl, need
for need in ("function xvToonVoices()", "function xvToonVoiceApply()", "action: 'find'", "🗣️ Character voices…"):
    assert need in tpl, need
assert '@app.route("/api/explainer/<pid>/toon-voices"' in src and "_eleven_sts(key, voice_id, Path(path), settings[voice_id])" in src

# ---- 🔎 every new drawing is looked at, and drawn again with the correction when it is not right
p7 = xv.ensure_sample_project(tmp / "check", "Check test")
p7.write(p7.version_name(1), put(p7.read(p7.version_name(1)), 0, '<div class="toon-shot" data-shot="close" data-at="start" data-who="" data-place="the kitchen" data-draw="Mom holds her phone."></div>', extra="")); p7._compiled = None
c7 = p7.compile()
drawn7, marks = [], iter([3, 5, 9])


class _Checker:
    def __init__(self): self.messages = self; self.asked = []
    def create(self, **kw):
        self.asked.append(kw["messages"][0]["content"][-1]["text"])
        n = next(marks)
        return _Msg(json.dumps({"score": n, "why": "the phone is see-through" if n < 7 else "", "fix": "Draw the phone solid, its back to the camera." if n < 7 else ""}))


def fake_draw(prompt, refs=None, *, api_key, size=2816):
    drawn7.append(prompt)
    buf = __import__("io").BytesIO(); Image.new("RGB", (320, 180), (40 * len(drawn7), 90, 120)).save(buf, "JPEG"); return buf.getvalue()


real_draw, td.draw = td.draw, fake_draw
real_sheet, td.sheet = td.sheet, lambda *a, **k: None
real_group, td.group_by_claude = td.group_by_claude, lambda client, shots: {}
try:
    ck = _Checker()
    res7 = td.make(p7, c7, api_key="k", client=ck, log=log)
finally:
    td.draw, td.sheet, td.group_by_claude = real_draw, real_sheet, real_group
assert len(drawn7) == 3 and res7["made"] == 1 and res7["redrawn"] == 1 and res7["weak"] == [], res7
assert "a first drawing got this wrong: Draw the phone solid, its back to the camera." in drawn7[1] and "never see-through" in drawn7[0]
assert "THE BRIEF the illustrator got: Mom holds her phone." in ck.asked[0] and "faces its user" in ck.asked[0]
assert td.check_picture(_Client("no json"), Image.open(td.path_of(p7.dir, td.shots_of(c7)[0]["key"])).tobytes()[:0] or td.path_of(p7.dir, td.shots_of(c7)[0]["key"]).read_bytes(), td.shots_of(c7)[0], [])["score"] == td.CHECK_PASS, "no answer: the picture is used"
assert "frames of a short ANIMATED clip" in (lambda c: (td.check_picture(c, td.path_of(p7.dir, td.shots_of(c7)[0]["key"]).read_bytes(), td.shots_of(c7)[0], [], clip=True), c.kw["messages"][0]["content"][-1]["text"])[1])(_Client('{"score": 8}'))

# ---- 📱 📧 simulated demos that look like the real apps: a phone's message thread, an email app
import explainer_appdemo as adm
spec = adm.clean_spec({"app": {"name": "Messages", "theme": "dark", "accent": "#0a84ff"}, "steps": [
    {"t": 0, "do": "screen", "screen": {"kind": "phone", "title": "Family", "messages": [{"from": "them", "name": "Sis", "text": "Hi"}], "suggestions": ["I"]}},
    {"t": 0.5, "do": "type", "target": "input", "text": "Merry Christmas to "}, {"t": 2.0, "do": "suggest", "words": ["everyone", "all", "you", "extra"]},
    {"t": 2.6, "do": "click", "target": "sug1"}, {"t": 3.4, "do": "send"}]}, 6.0)
assert [x["do"] for x in spec["steps"]] == ["screen", "type", "suggest", "click", "send"] and spec["steps"][2]["words"] == ["everyone", "all", "you"]
assert spec["steps"][0]["screen"]["suggestions"] == ["I", "I", "The"][:1] + ["I", "The"] or len(spec["steps"][0]["screen"]["suggestions"]) == 3
mail = adm.clean_spec({"app": {"name": "Mail", "theme": "light"}, "steps": [
    {"t": 0, "do": "screen", "screen": {"kind": "mail", "folders": [{"id": "inbox", "label": "Inbox", "count": 3, "active": True}, {"id": "junk", "label": "Junk"}],
                                         "rows": [{"from": "Sis", "subject": "Flight", "preview": "We land at 4", "time": "9:12 AM", "unread": True}]}},
    {"t": 1.0, "do": "click", "target": "junk"}, {"t": 2.0, "do": "highlight", "target": "m1"}]}, 5.0)
assert mail["steps"][0]["screen"]["rows"][0]["id"] == "m1" and mail["steps"][0]["screen"]["heading"] == "Inbox"
for bad in ({"t": 1, "do": "suggest", "words": ["a"]}, {"t": 1, "do": "click", "target": "sug1"}):
    try:
        adm.clean_spec({"app": {"name": "X"}, "steps": [{"t": 0, "do": "screen", "screen": {"kind": "mail", "rows": []}}, bad]}, 5.0)
        raise AssertionError("a phone step on a mail screen is refused")
    except ValueError:
        pass
adjs = (ROOT / "static" / "explainer" / "appdemo.js").read_text(encoding="utf-8")
for need in ("function drawPhone(", "function drawMail(", "ad-ph-sug", "st.suggest"):
    assert need in adjs, need
# 🖍️ in a cartoon video the demo is drawn as a cartoon (ink outlines, flat colours, hand lettering)
p6 = xv.ensure_sample_project(tmp / "toondemo", "Toon demo")
sid6 = p6.compile()["slides"][0]["id"]
adm.set_spec(p6, sid6, spec, idea="test")
assert adm.page_parts(p6, p6.compile()) and '"toon": false' in adm.page_parts(p6, p6.compile())["scripts"]
p6.data["cartoon_all"] = True; p6._compiled = None
assert '"toon": true' in adm.page_parts(p6, p6.compile())["scripts"]
adcss = (ROOT / "static" / "explainer" / "appdemo.css").read_text(encoding="utf-8")
assert ".sc-appdemo.ad-toon .ad-phone" in adcss and ".sc-appdemo.ad-toon .ad-ml-row" in adcss and "light ad-toon" in adjs and "feDisplacementMap" in adjs
assert "LOOK LIKE THE REAL THING" in adm.GUIDE and '"kind":"phone"' in adm.GUIDE and '"kind":"mail"' in adm.GUIDE

# ---- the cloud copy is the same
for name in ("explainer_toons.py", "explainer_toondraw.py", "explainer_voices.py", "explainer_video.py", "static/explainer/runtime.js",
             "static/explainer/grain.js", "static/explainer/design.css", "templates/index.html", "explainer_appdemo.py",
             "static/explainer/appdemo.js", "static/explainer/appdemo.css", "web_gui.py"):
    other = ROOT.parent / "scriptcraft-app-v3-container" / name
    assert other.is_file() and other.read_bytes() == (ROOT / name).read_bytes(), f"cloud copy differs: {name}"
print("PASS  named cartoon styles, the place always drawn, people keep their sides, scenes rewritten beside the video, animated shots, character voices")

# ---- paused preview (the user, 2026-12-18: "when I click back to scenes the animation doesn't play it stay still and
# it is hard to debug to see which animations and images are working"): a paused shot loops its clip, and each
# shot says what it is; the label is never in a render and never while the video plays
_rt = (ROOT / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
_css = (ROOT / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
assert "V.loop = true;" in _rt and "(playing in a loop)" in _rt and "if (toonPlay) toonHold = true" in _rt and "'toon-dbg'" in _rt
assert "if (CFG.mode === 'preview') {\n            for (var q = 0; q < list.length; q++)" in _rt
assert ".toon-shot .toon-dbg { display: none;" in _css and "body.toon-paused .toon-shot .toon-dbg { display: block; }" in _css
print("PASS paused preview: clip loops, shots labelled")
