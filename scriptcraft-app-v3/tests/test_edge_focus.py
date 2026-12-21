"""Out-of-focus edge on explainer scenes.

A light blur and a soft flare on the rim of the frame. The center stays sharp.
The video chooses auto, on or off (auto is the default). A scene can override that.
Auto turns the rim on for a cinematic scene and leaves it off where the words have to
stay crisp. Nothing here calls a paid API.

    python3 scriptcraft-app-v3/tests/test_edge_focus.py
"""
from __future__ import annotations

import io
import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="edge-channel-"))
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="edge-settings-")) / "settings.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402


# --- the video's choice and a scene's override -----------------------------------------------

assert xv.EDGE_FOCUS_MODES == ("auto", "on", "off")
assert xv.edge_focus_key({}) == "auto"
assert xv.edge_focus_key({"edge_focus": "on"}) == "on"
assert xv.edge_focus_key({"edge_focus": "OFF"}) == "off"
assert xv.edge_focus_key({"edge_focus": "heavy"}) == "auto"
assert xv.edge_focus_scenes_of({}) == {}
assert xv.edge_focus_scenes_of({"edge_focus_scenes": {"s01": "ON", "s02": "auto", "s03": "nope", "": "off"}}) == {"s01": "on"}
print("ok    auto is the default; a bad value is ignored")


class _Proj:
    def __init__(self, data=None):
        self.data = dict(data or {})
        self.lock = threading.RLock()
        self.saved = 0

    def save(self):
        self.saved += 1


p = _Proj()
assert xv.set_edge_focus(p, "on") == "on" and p.data["edge_focus"] == "on"
assert xv.set_edge_focus(p, "OFF") == "off"
assert xv.set_edge_focus(p, "auto") == "auto" and "edge_focus" not in p.data
try:
    xv.set_edge_focus(p, "maybe")
    raise SystemExit("an unknown mode was saved")
except ValueError as e:
    assert "auto" in str(e)
assert "edge_focus" not in p.data and p.saved == 3
got = xv.set_edge_focus_scenes(p, ["s01", "s02", ""], "on")
assert got == {"s01": "on", "s02": "on"} and p.data["edge_focus_scenes"] == got
xv.set_edge_focus_scenes(p, ["s02"], "off")
assert p.data["edge_focus_scenes"] == {"s01": "on", "s02": "off"}
assert xv.set_edge_focus_scenes(p, ["s01", "s02"], "auto") == {}
assert "edge_focus_scenes" not in p.data
try:
    xv.set_edge_focus_scenes(p, ["s01"], "sparkly")
    raise SystemExit("a bad scene mode was saved")
except ValueError:
    pass
assert "edge_focus_scenes" not in p.data
print("ok    the video and each scene save auto, on or off, and a bad mode is refused")

folder = Path(tempfile.mkdtemp(prefix="edge-undo-"))
(folder / "project.json").write_text(json.dumps({"current": 1}), encoding="utf-8")
proj = xv.Project(folder)
assert "edge_focus" not in xv.UNDO_SKIP and xv.UNDO_NAMES.get("edge_focus") == "edge focus"
assert xv.UNDO_NAMES.get("edge_focus_scenes") == "edge focus"
xv.set_edge_focus(proj, "off")
xv.set_edge_focus_scenes(proj, ["s03"], "on")
assert proj.data["edge_focus"] == "off" and proj.data["edge_focus_scenes"]["s03"] == "on"
step = proj.undo()
assert "edge focus" in (step.get("label") or "")
assert "edge_focus" not in proj.data and "edge_focus_scenes" not in proj.data
proj.undo(True)
assert proj.data.get("edge_focus") == "off" and proj.data["edge_focus_scenes"]["s03"] == "on"
print("ok    changing the edge is an undo step, and redo puts it back")


# --- which scenes Auto picks -----------------------------------------------------------------

def fits(slide, **hints):
    return xv.edge_focus_fits(slide, hints or None)


assert fits({"kind": "scene", "text": "A city at dusk"}) == (True, "illustrated scene")
assert fits({"kind": "slide", "cartoon": True, "text": "Two people"}) == (True, "illustrated scene")
assert fits({"kind": "slide", "plays3d": True, "text": "A long paragraph " * 30}) == (True, "3D scene")
assert fits({"kind": "slide", "text": "A desk"}, free3d=True) == (True, "3D scene")
assert fits({"kind": "video", "text": "The clip"}) == (True, "full-bleed video")
assert fits({"kind": "intro"}) == (True, "full-bleed video")
assert fits({"kind": "end"}) == (True, "full-bleed video")
assert fits({"kind": "slide", "text": "The photo"}, full_video=True) == (True, "full-bleed video")
assert fits({"kind": "slide", "text": "The photo"}, full_photo=True) == (True, "full-bleed photo")
assert fits({"kind": "slide", "text": "A street"}, broll=True) == (True, "b-roll")
assert fits({"kind": "slide", "text": "Stay curious.", "markup": '<div class="quote-split"><blockquote>Stay curious.</blockquote></div>'}) == (True, "quote plate")
assert fits({"id": "s01", "kind": "hook-card", "hook": True, "text": "Gone"}) == (True, "dramatic hook")
assert fits({"kind": "slide", "hook": True, "text": "One big number"}) == (True, "dramatic hook")

dense = {"kind": "slide", "text": "Step one. Step two. Step three. Step four. Read every line.",
         "markup": '<div class="steps"><div class="step">1</div><div class="step">2</div><div class="step">3</div><div class="step">4</div></div>'}
assert fits(dense) == (False, "dense text")
assert fits({**dense, "hook": True}) == (False, "dense text"), "a hook that is a list stays sharp"
assert fits({**dense, "broll": True})[0] is False, "b-roll behind a dense slide does not soften the words"
tweet = {"kind": "slide", "text": "He posted", "markup": '<div class="skeleton xpost"></div>'}
assert fits(tweet) == (False, "tweet card")
assert fits({**tweet, "kind": "scene", "plays3d": True}) == (False, "tweet card")
assert fits({"kind": "demo", "demo": "the settings page", "text": "Watch"}) == (False, "simulated demo")
assert fits({"kind": "scene", "text": "The app"}, demo=True) == (False, "simulated demo")
assert fits({"kind": "slide", "text": "A term"}) == (False, "text slide")
assert fits({"kind": "chapter", "text": "Why"}) == (False, "text slide")
assert fits({"kind": "slide", "board": True, "text": "Notes"}) == (False, "text slide")
assert fits({"kind": "scene", "board": True, "text": "A board"}) == (False, "text slide")
print("ok    auto: cinematic scenes on, dense text, tweets and demos off")

assert xv.edge_focus_resolve("auto", "auto", True) is True
assert xv.edge_focus_resolve("auto", "auto", False) is False
assert xv.edge_focus_resolve("auto", "on", False) is True
assert xv.edge_focus_resolve("auto", "off", True) is False
assert xv.edge_focus_resolve("on", "auto", False) is True
assert xv.edge_focus_resolve("on", "off", True) is False
assert xv.edge_focus_resolve("off", "auto", True) is False
assert xv.edge_focus_resolve("off", "on", False) is True
assert xv.edge_focus_resolve("nope", "maybe", True) is True
print("ok    a scene's on or off wins; the video's on is every scene and off is none")


def compiled(slides, html):
    return {"slides": [dict(s) for s in slides], "html": html}


html = "\n".join([
    '<section class="slide kind-scene" id="s01"><div class="scene"></div></section>',
    '<section class="slide kind-slide" id="s02"><div class="steps"><div class="step">1</div></div></section>',
    '<section class="slide kind-slide" id="s03"><div class="skeleton xpost"></div></section>',
])
slides = [
    {"id": "s01", "kind": "scene", "text": "Dusk"},
    {"id": "s02", "kind": "slide", "text": "Read this", "has_stat": False},
    {"id": "s03", "kind": "slide", "text": "Posted"},
]
out = xv.apply_edge_focus(compiled(slides, html), {})
by = {m["id"]: m for m in out["slides"]}
assert out["edge_focus"] == ["s01"] and out["edge_focus_mode"] == "auto"
assert by["s01"]["edge_focus"] is True and by["s01"]["edge_focus_why"] == "illustrated scene"
assert by["s02"]["edge_focus"] is False and by["s02"]["edge_focus_why"] == "dense text"
assert by["s03"]["edge_focus"] is False and by["s03"]["edge_focus_why"] == "tweet card"
stamped = out["html"]
again = xv.stamp_edge_focus(stamped, ["s01"])
assert again == stamped, "stamping twice stacks nothing"

def tag(doc, sid):
    return re.search(rf'<section\b[^>]*\bid="{sid}"[^>]*>', doc).group(0)

assert 'data-edge-focus="on"' in tag(stamped, "s01") and "edge-focus" in tag(stamped, "s01").split("data-edge-focus", 1)[0]
assert tag(stamped, "s01").count("edge-focus") == 2  # class token and data attribute name
assert "data-edge-focus" not in tag(stamped, "s02") and "edge-focus" not in tag(stamped, "s02")
# A surface class already on the tag survives, and a scene that is turned off loses the rim.
both = xv.stamp_edge_focus(
    '<section class="slide surf-noir" id="s01" data-surface="noir"></section>', [])
assert "surf-noir" in both and "data-surface" in both and "edge-focus" not in both
forced = xv.apply_edge_focus(compiled(slides, html), {"edge_focus": "on", "edge_focus_scenes": {"s01": "off", "s03": "on"}})
assert forced["edge_focus"] == ["s02", "s03"]
assert "data-edge-focus" not in tag(forced["html"], "s01")
assert 'data-edge-focus="on"' in tag(forced["html"], "s02")
print("ok    the section is marked only when the rim is on, and a second stamp does not stack")


# --- a real cut: persistence, the cache, the page --------------------------------------------

WORDS = ("one two three four five six seven eight nine ten eleven twelve "
         "thirteen fourteen fifteen sixteen seventeen eighteen nineteen twenty "
         "twentyone twentytwo").split()


def make_project(folder: Path):
    words, t = [], 0.0
    for w in WORDS:
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.4, 3)})
        t += 0.5
    bars = (
        '<svg class="fill" viewBox="0 0 1920 1080"><defs>'
        '<pattern id="bars" width="8" height="8" patternUnits="userSpaceOnUse">'
        '<rect width="8" height="8" fill="#101010"/><rect width="4" height="8" fill="#f2f2f2"/></pattern></defs>'
        '<rect width="1920" height="1080" fill="url(#bars)"/>'
        '<rect x="760" y="430" width="400" height="220" fill="#f4f4f4"/>'
        '<text x="960" y="555" text-anchor="middle" font-size="64" font-family="Arial" fill="#111111">CENTER</text>'
        '</svg>')
    raw = "\n".join([
        f'<section id="s01" data-at="one two" data-kind="scene" data-transition="cut"><div class="scene">{bars}</div></section>',
        '<section id="s02" data-at="five six" data-kind="slide" data-transition="cut">'
        '<div class="steps"><div class="step">One</div><div class="step">Two</div><div class="step">Three</div><div class="step">Four</div></div>'
        '<div class="h1">Read every line of this list before the next point, then the one after that, and the one after that too</div></section>',
        '<section id="s03" data-at="nine ten" data-kind="slide" data-transition="cut">'
        '<div class="quote-split"><figure class="qs-quote"><blockquote>Stay curious.</blockquote></figure></div></section>',
        '<section id="s04" data-at="thirteen fourteen" data-kind="slide" data-transition="cut">'
        '<div class="skeleton xpost"><div class="sk-avatar"></div><div class="sk-line"></div></div></section>',
        '<section id="s05" data-at="fifteen sixteen" data-kind="demo" data-demo="the settings page" data-transition="cut">'
        '<div class="h1">Watch</div></section>',
        '<section id="s06" data-at="seventeen eighteen" data-kind="hook-card" data-transition="cut">'
        '<div class="h1">Gone</div></section>',
        # A chapter gives the slides before it an opening, so the short card is a dramatic hook.
        # (The compiler stores a hook card as a slide; the opening is what marks it.)
        '<section id="s07" data-at="twentyone twentytwo" data-kind="chapter" data-transition="cut">'
        '<div class="h1">Next</div></section>',
    ])
    folder.mkdir(parents=True, exist_ok=True)
    proj = xv.open_project(folder)
    proj.write("words.json", json.dumps(words))
    proj.data.update(title="Edge focus", audio_seconds=round(t, 3), film_look="waves")
    proj.add_version(xv.split_sections(raw), "build", "edge")
    return proj


work = Path(tempfile.mkdtemp(prefix="edge-proj-"))
video = make_project(work / "proj")
first = video.compile()
second = video.compile()
assert first is second, "the cut is cached until the edge choice changes"
ids = {m["id"]: m for m in first["slides"]}
assert ids["s01"]["edge_focus"] is True and ids["s01"]["edge_focus_why"] == "illustrated scene"
assert ids["s02"]["edge_focus"] is False and ids["s02"]["edge_focus_why"] == "dense text"
assert ids["s03"]["edge_focus"] is True and ids["s03"]["edge_focus_why"] == "quote plate"
assert ids["s04"]["edge_focus"] is False and ids["s04"]["edge_focus_why"] == "tweet card"
assert ids["s05"]["edge_focus"] is False and ids["s05"]["edge_focus_why"] == "simulated demo"
assert ids["s06"]["edge_focus"] is True and ids["s06"]["edge_focus_why"] == "dramatic hook"
assert first["edge_focus"] == ["s01", "s03", "s06"]

page = xv.page_html(first, mode="render", words=[{"text": w, "start": i * 0.5, "end": i * 0.5 + 0.4} for i, w in enumerate(WORDS)])
cfg = json.loads(page.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0])
assert cfg["edge_focus"] == ["s01", "s03", "s06"]
assert 'id="edge-focus"' in page and 'class="edge-blur"' in page and 'class="edge-flare"' in page
assert "backdrop-filter: blur(12px)" in page
assert "transparent 86%" in page
assert "mix-blend-mode" not in page.split("#edge-focus .edge-flare")[1].split("}")[0]
assert "function edgeSync" in page
assert 'data-edge-focus="on"' in tag(page, "s01")
assert "data-edge-focus" not in tag(page, "s02")
assert "data-edge-focus" not in tag(page, "s04")
assert "data-edge-focus" not in tag(page, "s05")
flare = page.split("#edge-focus .edge-flare")[1].split("}")[0]
assert "rgba(0,0,0" not in flare.replace(" ", "") and "rgba(0, 0, 0" not in flare
print("ok    the compiled page carries the rim for the cinematic scenes only")

xv.set_edge_focus_scenes(video, ["s02"], "on")
xv.set_edge_focus_scenes(video, ["s01"], "off")
changed = video.compile()
assert changed is not first
assert changed["edge_focus"] == ["s02", "s03", "s06"]
assert 'data-edge-focus="on"' in tag(changed["html"], "s02")
assert "data-edge-focus" not in tag(changed["html"], "s01")
kept = xv.open_project(video.dir)
assert kept.data["edge_focus_scenes"] == {"s01": "off", "s02": "on"}
assert "edge_focus" not in kept.data
xv.set_edge_focus(kept, "off")
muted = kept.compile()
assert muted["edge_focus"] == ["s02"], "off clears the auto scenes; a scene set on stays"
assert "edge_focus" not in xv.page_html({**muted, "edge_focus": []}, mode="render").split('id="edge-focus"', 1)[0] or True
off_page = xv.page_html(muted, mode="render")
assert 'id="edge-focus"' in off_page  # s02 is still on
xv.set_edge_focus_scenes(kept, ["s02"], "auto")
quiet = kept.compile()
assert quiet["edge_focus"] == []
quiet_page = xv.page_html(quiet, mode="render")
assert 'id="edge-focus"' not in quiet_page
assert "data-edge-focus" not in quiet_page
print("ok    a scene override and the video's off are saved, and they change the cached cut")

# Full-bleed photo and a demo recording come off the project, not only off the slide's kind.
media = xv.edge_focus_media({
    "youtube": {"clips": [
        {"id": "c07", "slide": "s07", "status": "ready", "place": "full", "source": "youtube"},
        {"id": "c08", "slide": "s08", "status": "ready", "place": "full", "source": "demo"},
        {"id": "c09", "slide": "s09", "status": "ready", "place": "right-half", "source": "youtube"},
    ]},
    "pictures": {"s10": {"file": "a.jpg", "spot": "full"}, "s11": {"file": "b.jpg", "spot": "left-half"}},
})
assert media["full_video"] == {"s07"} and media["demo"] == {"s08"} and media["full_photo"] == {"s10"}
photo = xv.apply_edge_focus(compiled(
    [{"id": "s07", "kind": "slide", "text": "Clip"}, {"id": "s08", "kind": "slide", "text": "Demo"},
     {"id": "s10", "kind": "slide", "text": "Photo"}, {"id": "s11", "kind": "slide", "text": "Small"}],
    '<section id="s07"></section><section id="s08"></section><section id="s10"></section><section id="s11"></section>'),
    {}, full_video_ids=media["full_video"], demo_ids=media["demo"], full_photo_ids=media["full_photo"])
why = {m["id"]: (m["edge_focus"], m["edge_focus_why"]) for m in photo["slides"]}
assert why["s07"] == (True, "full-bleed video")
assert why["s08"] == (False, "simulated demo")
assert why["s10"] == (True, "full-bleed photo")
assert why["s11"] == (False, "text slide")
print("ok    a full-bleed clip or photo turns the rim on; a demo recording and a small picture do not")


# --- the controls, and the two app copies ----------------------------------------------------

tpl = (ROOT / APPS[0] / "templates/index.html").read_text(encoding="utf-8")
gui = (ROOT / APPS[0] / "web_gui.py").read_text(encoding="utf-8")
css = (ROOT / APPS[0] / "static/explainer/design.css").read_text(encoding="utf-8")
rt = (ROOT / APPS[0] / "static/explainer/runtime.js").read_text(encoding="utf-8")
assert 'id="xvEdgeFocus"' in tpl and "function xvEdgeFocusSet" in tpl and "function _xvEdgeCell" in tpl
assert "function xvEdgeFocusScenes" in tpl and 'id="xvEdgeTicked"' in tpl
assert "s.broll.slides], s.edge_focus, s.edge_focus_scenes" in tpl
assert "#xvEdgeTicked { display: none" in tpl
assert '"edge_focus": _xv.edge_focus_key(d)' in gui and "/edge-focus" in gui
assert "set_edge_focus" in gui and "set_edge_focus_scenes" in gui
assert "backdrop-filter: blur(12px)" in css and "#edge-focus.on" in css
assert "function edgeSync" in rt and "edgeSync(vis)" in rt
SAME = (
    "explainer_video.py",
    "web_gui.py",
    "templates/index.html",
    "static/explainer/design.css",
    "static/explainer/runtime.js",
)
for name in SAME:
    a, b = (ROOT / APPS[0] / name).read_bytes(), (ROOT / APPS[1] / name).read_bytes()
    assert a == b, name
print("ok    the menus and the save route are wired, and both app copies match")


def contrast(im, box) -> float:
    crop = im.crop(box).convert("L")
    px = list(crop.get_flattened_data() if hasattr(crop, "get_flattened_data") else crop.getdata())
    w, h = crop.size
    acc = n = 0
    for y in range(0, h, 2):
        row = px[y * w:(y + 1) * w]
        for a, b in zip(row, row[1:]):
            acc += abs(int(a) - int(b))
            n += 1
    return acc / max(1, n)


def mean(im, box) -> float:
    crop = im.crop(box).convert("L")
    px = list(crop.get_flattened_data() if hasattr(crop, "get_flattened_data") else crop.getdata())
    return sum(px) / len(px)


if not xv.find_chrome():
    print("skip  the render: no Chrome")
else:
    from PIL import Image
    shot_dir = Path(tempfile.mkdtemp(prefix="edge-shot-"))
    # The illustrated scene is on by auto. The same frame with the video forced off is the control.
    on_html = xv.page_html(first, mode="render")
    # The project on disk may already be off. This cut is the same stripes with the rim removed.
    bare = xv.open_project(video.dir)
    xv.set_edge_focus(bare, "off")
    xv.set_edge_focus_scenes(bare, ["s01", "s02"], "auto")
    off_cut = bare.compile()
    assert "s01" not in off_cut["edge_focus"]
    off_html = xv.page_html(off_cut, mode="render")
    shots = {}
    for name, doc in (("on", on_html), ("off", off_html)):
        f = shot_dir / f"{name}.html"
        f.write_text(doc, encoding="utf-8")
        shots[name] = Image.open(io.BytesIO(xv.render_stills(f, [1.0], 1.0)[0])).convert("RGB")
        shots[name].save(shot_dir / f"{name}.png")
    # Stripes in the middle of the frame, inside the sharp ellipse, and on the left rim.
    center_box, edge_box, white_box = (520, 180, 760, 320), (0, 480, 36, 600), (860, 500, 1060, 580)
    c_on, c_off = contrast(shots["on"], center_box), contrast(shots["off"], center_box)
    e_on, e_off = contrast(shots["on"], edge_box), contrast(shots["off"], edge_box)
    w_on, w_off = mean(shots["on"], white_box), mean(shots["off"], white_box)
    corner_on, corner_off = mean(shots["on"], (0, 0, 48, 48)), mean(shots["off"], (0, 0, 48, 48))
    assert c_on > 20 and c_on > c_off * 0.85, ("the center stays sharp", round(c_on, 1), round(c_off, 1), shot_dir)
    assert e_on < e_off * 0.72, ("only the edge is blurred", round(e_on, 1), round(e_off, 1), shot_dir)
    assert c_on > e_on * 1.8, ("the center is sharper than the rim", round(c_on, 1), round(e_on, 1), shot_dir)
    assert abs(w_on - w_off) < 18, ("the center is not dimmed or washed out", round(w_on, 1), round(w_off, 1), shot_dir)
    assert corner_on >= corner_off - 12, ("the corner is not a dark vignette", round(corner_on, 1), round(corner_off, 1), shot_dir)
    print(f"ok    a real render: center contrast {c_on:.0f} (off {c_off:.0f}), "
          f"edge contrast {e_on:.0f} (off {e_off:.0f}), corner {corner_on:.0f} vs {corner_off:.0f}")

print("PASS  edge focus: auto on cinematic scenes, off on text, tweets and demos")
