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
assert done == {"sim_off": ["s64", "s70"], "clip_off": ["s65"], "placed": ["s64"], "post_video": [], "framed": []}, done
store, clips = p.data["app_demos"], {c["id"]: c for c in p.data["youtube"]["clips"]}
assert store["s64"]["on"] is False and store["s64"]["spec"] == SPEC, "kept, off"
assert clips["c1"]["slide"] == "s64" and clips["c1"]["place"] == "right-half"
assert clips["c2"]["slide"] == "" and store["s65"]["on"] is True
assert clips["c3"]["slide"] == "s70" and clips["c3"]["place"] == "left-half" and store["s70"]["on"] is False, "a clip that is not a recording stays"
assert set(ad.playing(p, comp)) == {"s65"}
saves = p.saves
assert ad.settle(p, comp) == {"sim_off": [], "clip_off": [], "placed": [], "post_video": [], "framed": []} and p.saves == saves, "settled once: nothing is written again"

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


# 6. a post with its own video: the video goes on the slide in place of a recording of the post's page, and the scene
#    is the video beside the post's words as the quote; a post with a demo beside it fills the left half; beside a clip
#    in a half the slide's contents take the whole other half (the user, 2026-12-21)
import explainer_postshots as ps, tempfile
from PIL import Image
tmp = Path(tempfile.mkdtemp())
(tmp / "posts").mkdir()
Image.new("RGB", (880, 600), (20, 30, 40)).save(tmp / "posts" / "111.png")
Image.new("RGB", (880, 600), (20, 30, 40)).save(tmp / "posts" / "222.png")
p6 = P({"post_shots": {"111": {"file": "posts/111.png", "w": 880, "h": 600, "name": "yaw.", "handle": "yabbanx", "text": "Tesla's tech is not from this planet bro pic.twitter.com/abc"},
                       "222": {"file": "posts/222.png", "w": 880, "h": 600, "name": "Elon Musk", "handle": "elonmusk", "text": "A post with a demo"}},
        "post_videos": {"added": [{"label": "@yabbanx: his video", "post": "111"}]},
        "youtube": {"clips": [clip("v1", "", 10.0, label="@yabbanx: his video", width=720, height=954),
                              clip("d1", "s64", 500.0, label="🤖 Demo s64", place="right-half"),
                              clip("d2", "s65", 500.0, label="🤖 Demo s65", place="right-half")]}})
p6.dir = tmp
html6 = ('<section id="s64" data-kind="scene"><div class="skeleton xpost shot" data-post="111"></div><p>old drawing</p></section>'
         '<section id="s65" data-kind="slide"><div class="skeleton xpost shot" data-post="222"></div><p>old cards</p></section>')
comp6 = {"html": html6, "slides": slides[:2], "host_windows": [], "spots": {"slides": {}, "cover": {}}, "said": {}}
done6 = ad.settle(p6, comp6)
assert done6["post_video"] == ["s64"], done6
c6 = {c["id"]: c for c in p6.data["youtube"]["clips"]}
assert (c6["v1"]["slide"], c6["v1"]["place"]) == ("s64", "left-panel") and c6["d1"]["slide"] == "", "the portrait video fills the left half's framed pane; the recording is kept, off the slide"
# (the user, 2026-12-21: "frame the video with rounded corners offset from the edges a bit")
assert xv.clip_pane("left-panel", 720, 954) == [56, 56, 884, 968] and xv.clip_pane_radius("left-panel") == xv.CLIP_PANE_RADIUS > 0 and xv.clip_fills("left-panel")
assert xv.clip_pane("right-panel") == [980, 56, 884, 968] and "left-panel" in xv.YT_PLACES
v1 = lambda: next(c for c in p6.data["youtube"]["clips"] if c["id"] == "v1")
v1()["place"] = "left-half"                           # one placed before the frame existed is framed too, once
assert ad.settle(p6, comp6)["framed"] == ["s64"] and v1()["place"] == "left-panel" and ad.settle(p6, comp6)["framed"] == []
laid = ps.media_scenes(comp6, p6)
assert laid == {"s64": "video", "s65": "demo"}, laid
h6 = comp6["html"]
assert 'class="quote-split post-quote"' in h6 and "<blockquote class=\"\">Tesla&#x27;s tech" not in h6 and "Tesla's tech is not from this planet bro</blockquote>" in h6
assert "— yaw. (@yabbanx), post on X" in h6 and "pic.twitter.com" not in h6 and "old drawing" not in h6
assert '<div class="post-pane" data-post="222"' in h6 and "old cards" not in h6
assert comp6["spots"]["slides"] == {"s64": "full", "s65": "full"}
assert xv.FOLLOW_MAX <= 1.6 and xv.FOLLOW_VERSION >= 3
src = (ROOT / "explainer_video.py").read_text(encoding="utf-8")
assert 'out["cover"][sid] = "fit"' in src and "SLIDE_COVER[s.el.id] === 'fit'" in (ROOT / "static/explainer/runtime.js").read_text(encoding="utf-8")
print("OK post scenes: the post's video and its quote, the post beside a demo, the whole half for the slide")
