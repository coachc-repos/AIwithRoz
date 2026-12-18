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
assert 'lane="scene", label=label' in src and '"busy_scenes": sorted(_xv.busy_scenes(p.id))' in src and "_xv.is_lane(lane)" in src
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
assert "Mom walks in from the left and sits down." in td.act_prompt(shots[0]) and "mouth opens and closes" in td.act_prompt(shots[1])
assert "No text" in td.act_prompt(shots[0]) and td.clip_seconds(shots[0]) == td.CLIP_MIN and td.clip_seconds({"t0": 0, "t1": 7.2}) == 8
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
assert res == {"made": 2, "failed": 0} and len(asked) == 2 and all(a[2] == td.CLIP_MIN and a[1] > 500 for a in asked)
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
td.set_still(p2, [shots[0]["slide"]], True)
assert td.anim_state(p2, p2.compile())["moving"] == 0 and td.under(p2, p2.compile()) == [], "back to the stills; the clips are kept"
td.set_still(p2, [shots[0]["slide"]], False)
assert len(td.under(p2, p2.compile())) == 2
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
for need in ("function xvToonVoices()", "function xvToonVoiceApply()", "action: 'find'", "🗣️ Character voices…"):
    assert need in tpl, need
assert '@app.route("/api/explainer/<pid>/toon-voices"' in src and "_eleven_sts(key, voice_id, Path(path), settings[voice_id])" in src

# ---- the cloud copy is the same
for name in ("explainer_toons.py", "explainer_toondraw.py", "explainer_voices.py", "explainer_video.py", "static/explainer/runtime.js",
             "static/explainer/grain.js", "static/explainer/design.css", "templates/index.html"):
    other = ROOT.parent / "scriptcraft-app-v3-container" / name
    assert other.is_file() and other.read_bytes() == (ROOT / name).read_bytes(), f"cloud copy differs: {name}"
print("PASS  named cartoon styles, the place always drawn, people keep their sides, scenes rewritten beside the video, animated shots, character voices")
