"""🖥️ One demo on a scene, in a spot of its own; a scene that shows a post is a Post (user, 2026-12-21: "it put a
simulated demo AND and regular demo in the same scene ... sim demos can be put anywhere -- same as regular demo but
not on both screens ... for scenes that are post the scene type should be 'post'"). No paid call."""
import sys, threading
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import explainer_appdemo as ad

SPEC = {"app": {"name": "Grok"}, "steps": [{"do": "screen"}]}


class P:
    def __init__(self, data): self.data, self.lock, self.saves = data, threading.RLock(), 0
    def save(self): self.saves += 1


def clip(cid, slide, created, label="🤖 Demo s64", **kw):
    return {"id": cid, "slide": slide, "status": "ready", "label": label, "created": created, **kw}


post_html = '<section id="s64" data-kind="slide"><div class="skeleton xpost"></div></section>'
plain_html = '<section id="s70" data-kind="slide"><h1>Plain</h1></section>'
slides = [{"id": "s64", "t0": 0.0, "t1": 8.0, "kind": "slide"}, {"id": "s65", "t0": 8.0, "t1": 16.0, "kind": "slide"},
          {"id": "s70", "t0": 16.0, "t1": 24.0, "kind": "slide"}]
comp = {"html": post_html + plain_html + '<section id="s65" data-kind="slide"><div class="skeleton xpost"></div></section>',
        "slides": slides, "host_windows": [], "spots": {}, "said": {}}

# 1. a recording made after the simulated demo: the clip plays, the simulated demo is kept, off; on a post the
#    recording goes to the right half. A simulated demo made after the recording: the recording comes off the slide.
p = P({"app_demos": {"s64": {"spec": SPEC, "on": True, "made": 100.0}, "s65": {"spec": SPEC, "on": True, "made": 900.0},
                     "s70": {"spec": SPEC, "on": True, "made": 100.0}},
       "youtube": {"clips": [clip("c1", "s64", 500.0), clip("c2", "s65", 500.0, label="🤖 Demo s65"),
                             clip("c3", "s70", 50.0, label="An interview", place="left-half")]}})
assert set(ad.playing(p, comp)) == set(), "a slide with a clip never also plays its simulated demo"
done = ad.settle(p, comp)
assert done == {"sim_off": ["s64", "s70"], "clip_off": ["s65"], "placed": ["s64"]}, done
store, clips = p.data["app_demos"], {c["id"]: c for c in p.data["youtube"]["clips"]}
assert store["s64"]["on"] is False and store["s64"]["spec"] == SPEC, "kept, off"
assert clips["c1"]["slide"] == "s64" and clips["c1"]["place"] == "right-half"
assert clips["c2"]["slide"] == "" and store["s65"]["on"] is True
assert clips["c3"]["slide"] == "s70" and clips["c3"]["place"] == "left-half" and store["s70"]["on"] is False, "a clip that is not a recording stays"
assert set(ad.playing(p, comp)) == {"s65"}
saves = p.saves
assert ad.settle(p, comp) == {"sim_off": [], "clip_off": [], "placed": []} and p.saves == saves, "settled once: nothing is written again"

# 2. its place: Auto on a post is the right half; a spot is that spot; full hides the slide again
m65 = slides[1]
assert ad.layout(comp, m65, p, ad.place_of(store["s65"]))["window"] == [980, 56, 884, 968]
assert ad.set_place(p, "s65", "left-tall") and ad.place_of(p.data["app_demos"]["s65"]) == "left-tall"
assert ad.layout(comp, m65, p, "left-tall") == {"window": [56, 56, 544, 968], "caption": None, "inset": True, "place": "left-tall"}
assert ad.set_place(p, "s65", "") and "place" not in p.data["app_demos"]["s65"]
assert not ad.set_place(p, "s99", "full")
try:
    ad.set_place(p, "s65", "screen"); raise SystemExit("the movie screen is not a demo spot")
except ValueError:
    pass
assert ad.layout(comp, m65, p, "").get("inset") is True, "the post under the demo is not hidden (test_demo_inset checks the page)"

# 3. the page and the routes
tpl = (ROOT / "templates/index.html").read_text(encoding="utf-8")
gui = (ROOT / "web_gui.py").read_text(encoding="utf-8")
for need in ("function _xvDemoCell(m, running)", "async function xvDemoPick(sel)", ".concat(isPost ? [['post', 'Post']] : [])",
             "sim: { icon: '🖥️', name: 'Demo', color: '#f43f5e' }", "action: 'place', place: spot }", "rows = rows + beforeDemo;"):
    assert need in tpl, need
assert "['sim', 'Simulated demo'" not in tpl, "a simulated demo is not a scene type"
for need in ('if action == "place":', "def _xv_demo_settle(p)", 'out["post_slides"] = demo_pub["post_slides"]',
             "the simulated demo plays, so the clip", "the clip plays, so its simulated demo is off"):
    assert need in gui, need
js = (ROOT / "static/explainer/appdemo.js").read_text(encoding="utf-8")
assert "var inset = d.window[2] * d.window[3] <= 1920 * 1080 * 0.25;" in js
print("OK one demo on a scene")

# 4. no brown written into a slide (the user, 2026-12-20: "STOP USING BROWN color palettes"; 12-21: a logo tile
#    came with background:#3b2f2a): it becomes the grey of the same lightness; gold, red and navy are kept
import explainer_video as xv
for c, w in (("#3b2f2a", True), ("#7a5c3e", True), ("#c8a97e", True), ("#d9c8a8", True), ("#f5b83d", False), ("#ffd23f", False),
             ("#e5484d", False), ("#1f2c48", False), ("#f7f3ea", False), ("#0e0f12", False), ("#6ce0e6", False)):
    assert xv.is_brown(c) == w, c
out = xv.no_brown('<div style="left:1px; background:#3b2f2a; color:#f5b83d">x</div><style>.a{color:#3b2f2a}</style>')
assert 'background:#' in out and "#3b2f2a; color" not in out and "color:#f5b83d" in out and ".a{color:#3b2f2a}" in out, out
assert not xv.is_brown(xv._HEX_RE.search(out).group(0))
assert "post_beside_demo(out, self.data)" in (ROOT / "explainer_video.py").read_text(encoding="utf-8")
print("OK no brown on a slide; the post keeps its pane beside a recorded demo")

# 5. beside a post a card quotes a whole sentence or says the point, never half of each (the user, 2026-12-21)
src = (ROOT / "explainer_video.py").read_text(encoding="utf-8")
for need in ("WORDS BESIDE A POST: QUOTE IT WHOLE OR SAY ITS POINT", "Never a fragment (two or three words of a longer sentence)",
             'Never label a card "Summary"', "At most one quote card beside a post"):
    assert need in src, need
print("OK the scene writer's rule for words beside a post")
