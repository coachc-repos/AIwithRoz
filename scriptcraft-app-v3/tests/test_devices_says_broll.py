"""2026-12-16: a thing named with filler words uses the library model already made; a screen picture goes on
the front of a device and on any device the user picks; simulated demos are told about each other; words over
the presenter paint on as spoken; a slide over b-roll leaves its drawings out."""
import asyncio, json, os, re, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
import explainer_video as xv, explainer_models3d as m3, explainer_scenes3d as s3, explainer_appdemo as ad, explainer_hostsay as hs

# ---- the library model already made wins over the same thing named with filler
lib = m3.library_dir(); lib.mkdir(parents=True, exist_ok=True)
def made(name):
    key = m3.key_of(name)
    m3._mesh_path(key).parent.mkdir(parents=True, exist_ok=True)
    m3._mesh_path(key).write_bytes(b"glb")
    (lib / f"{key}.json").write_text(json.dumps({"asked": name, "mesh": key}))
made("an open silver laptop"); made("a modern smartphone")
m3._NAMES_CACHE.clear()
assert m3.canonical("an open silver laptop computer") == "an open silver laptop"
assert m3.canonical("a modern smartphone device") == "a modern smartphone"
assert m3.canonical("an open silver laptop") == "an open silver laptop"
assert m3.canonical("an open red laptop") == "an open red laptop", "another thing is not swapped"
assert m3.canonical("a laptop") == "a laptop"
assert (m3.load("an open silver laptop computer") or {}).get("mesh") == m3.key_of("an open silver laptop")
made("an open silver laptop computer"); m3._NAMES_CACHE.clear()        # a worse copy made later: the first still wins
assert (m3.load("an open silver laptop computer") or {}).get("mesh") == m3.key_of("an open silver laptop")

# ---- a picture on any device of the scene
objs = [{"key": "pic", "kind": "picture"}, {"key": "lap", "kind": "model", "text": "an open silver laptop"},
        {"key": "tab", "kind": "model", "text": "a tablet computer on a small desk stand", "label": "Hers"},
        {"key": "ph", "kind": "model", "text": "a modern smartphone"}, {"key": "boy", "kind": "model", "text": "a boy holding a tablet"},
        {"key": "tbl", "kind": "model", "text": "a wooden kitchen table"}]
assert [(d["key"], d["name"]) for d in s3.devices_of(objs)] == [("lap", "laptop"), ("tab", "tablet"), ("ph", "phone")]
assert s3.picture_on_screen(objs, {"in3d": "screen"})[1] == "lap"
out, key = s3.picture_on_screen(objs, {"in3d": "screen:tab"})
assert key == "tab" and not any(o["kind"] == "picture" for o in out)
assert s3.picture_on_screen(objs, {"in3d": "screen:gone"})[1] == "lap", "a device taken out: the first one"
assert s3.picture_on_screen(objs, {"in3d": ""})[1] == "" and s3.picture_on_screen(objs, None)[1] == ""
out, key = s3.picture_on_screen([{"key": "pic", "kind": "picture"}], {"in3d": "screen"})
assert key == "pic" and out[0]["text"] == "laptop", "no device: a laptop where the easel stood"
js3 = (ROOT / "static/explainer/scene3d.js").read_text()
assert "clamp(nn.z, -1, 1) * 0.7" in js3 and "span * 0.006 + lift" in js3, "the screen is the front side, clear of its bumps"
assert "var inside = lifts.filter(" in js3 and "Math.min(span * 0.03, q(inside, 0.9))" in js3 and "polygonOffsetFactor: -6" in js3, \
    "the picture sits on the screen: only bumps inside the screen lift it, never the lid's rim"
assert "function screenShot(img)" in js3 and "if (screenShot(img)) {" in js3 and js3.count("Math.min(0, (H - h) * 0.12)") == 2, \
    "a screenshot uploaded as a logo, and a picture, fill the device's screen"
gui = (ROOT / "web_gui.py").read_text()
assert 'r"screen(:[A-Za-z0-9_-]{1,24})?"' in gui and '"scene_devices"' in gui
tpl = (ROOT / "templates/index.html").read_text()
assert "function _xvPic3dCell(" in tpl and "'screen:' + d.key" in tpl

# ---- simulated demos: each one its own slide's point
req = {"id": "s2", "dur": 9.0, "words": [["Physics", 0.2]], "before": "", "after": "", "note": "", "prev": None, "batch": 3,
       "others": [{"id": "s1", "idea": "The parent asks for the kids' status.", "typed": ["Status of the kids today?"]}]}
task = ad.task_text(req, notes="log in and open the Homeschool bot")
assert "THIS SLIDE'S OWN POINT" in task and "do NOT repeat them" in task and "Status of the kids today?" in task
assert "given once for 3 slides together" in task
assert "given once" not in ad.task_text({**req, "batch": 1}, notes="x")
assert ad._typed({"steps": [{"do": "type", "text": "Hello"}, {"do": "click"}]}) == ["Hello"]
assert "batch=sids" in gui

# ---- words over the presenter
class TL:
    toks = [("A", 10.2, 10.3), ("planner", 10.35, 10.7), ("you", 10.75, 10.9), ("own", 11.0, 11.4), ("wins.", 11.6, 12.0), ("Done", 13.0, 13.2)]
body = ('<div class="kicker" data-anim="pop" style="position: absolute; left: 120px; top: 170px; width: 380px; font-size: 56px">A planner you own wins</div>'
        '<div class="host-bubble right" style="left: 90px">Done <em>means</em> tested</div>'
        '<div class="card"><div class="body">Done = passes the test</div></div>'
        '<p class="lead">' + " ".join(["word"] * 20) + '</p>')
out = hs.paint(body, TL(), 10.0, 16.0)
assert out.count('class="host-say"') == 1 and 'class="host-bubble right"' in out and "kicker" not in out
say = out[:out.index("</div>") + 6]
assert "font-size" not in say and "width" not in say and "left: 120px" in say and "data-anim" not in say
times = [float(x) for x in re.findall(r'data-wr="([\d.]+)"', say)]
assert times == [0.2, 0.35, 0.75, 1.0, 1.6], times
assert say.count('class="hw key"') == 1 and '<span class="hw key" data-wr="0.350">planner' in say, "an unmarked line gets one key word"
assert '<span class="hw key"' in out[len(say):] and 'class="card"' in out and '<p class="lead">' in out, "a card and a long paragraph are left alone"
assert hs.word_times(["Not", "spoken", "here"], TL(), 10.0, 16.0, 11.0) == [11.1, 11.44, 11.78]
src = Path(xv.__file__).read_text()
assert 'if host == "full":' in src and "WORDS OVER THE PRESENTER" in src and "PLAYS OVER B-ROLL FOOTAGE" in src
css = (ROOT / "static/explainer/design.css").read_text()
assert ".host-say .hw.key::before" in css and ".host-bubble" in css

# ---- the page: words paint on by the clock; a slide over b-roll leaves its drawings out
page = tmp / "p.html"
rt = (ROOT / "static/explainer/runtime.js").read_text()
a = rt.index("    var HOSTSAY = null"); b = rt.index("    function placePunch(t) {")
c0 = rt.index("    var BROLL_ART = 110;"); c1 = rt.index("    BROLL_LIST.forEach(function (b) { thinBroll(")
page.write_text('<body><section id="s1" class="slide on" data-t0="10">' + out + '</section>'
                '<section id="s2" class="slide"><div class="kicker">Words</div>'
                '<div id="box"><svg id="art" width="400" height="300"><rect width="10" height="10" fill="#fff"/></svg></div>'
                '<svg id="strike" width="700" height="300"><line x1="0" y1="0" x2="9" y2="9" stroke="red"/></svg>'
                '<div id="card"><svg id="tick" width="70" height="70"><circle r="9" fill="#fff"/></svg><b>Kept</b></div>'
                '<img id="ico" class="sc-ico" src=""><div id="mixed"><svg id="art2" viewBox="0 0 300 300"><circle r="9" fill="#fff"/></svg><i>Still here</i></div></section>'
                '<script>function clamp(v,a,b){return Math.max(a,Math.min(b,v));}\n' + rt[a:b] + rt[c0:c1] +
                'thinBroll(document.getElementById("s2"));'
                'window.shown=function(){return ["art","box","strike","card","tick","ico","mixed","art2"].map(function(i){return document.getElementById(i).style.display!=="none"})};'
                'window.at=function(t){placeHostSay(t);return Array.prototype.map.call(document.querySelectorAll("#s1 .host-say .hw"),function(w){return (w.style.opacity==="0"?0:1)+"|"+(w.style.transform?1:0)})};</script></body>')


async def look():
    async with xv._Chrome(*xv.find_chrome()) as ch:
        await ch.call("Page.navigate", {"url": page.as_uri()}, page=True)
        await asyncio.sleep(0.6)
        return [await ch.evaluate(f"JSON.stringify(at({t}))") for t in (10.0, 10.4, 13.0, 10.4)] + [await ch.evaluate("JSON.stringify(shown())")]

r = [json.loads(x) for x in asyncio.run(look())]
assert r[0] == ["0|0"] * 5, r[0]
# (user, 2026-12-27: "each word should be popped on with a size animation": a word that is coming on is
# drawn at a size on its way to full, where it used to be wiped on from the left)
assert r[1][0][0] == "1" and r[1][1] == "1|1" and r[1][2] == "0|0", r[1]      # (the pop takes 0.34 s: the first word may still be settling)
assert r[2] == ["1|0"] * 5 and r[3] == r[1], "the same frame at the same time"
assert r[4] == [False, False, True, True, True, False, True, False], r[4]

for f in ("explainer_hostsay.py", "explainer_models3d.py", "explainer_scenes3d.py", "explainer_appdemo.py", "explainer_video.py",
          "static/explainer/runtime.js", "static/explainer/scene3d.js", "static/explainer/design.css", "templates/index.html", "web_gui.py"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  library model reuse, pictures on any device, demos that differ, painted presenter words, lean b-roll slides")
