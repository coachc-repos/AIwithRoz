"""Per-scene 2D surfaces.

A scene can wear its own surface. With none, it uses the surface of the whole video. The eight styles named on
2026-12-20 (chalkboard-investigative-doc, charcoal-mint-cyber-retention, gritty-redplate-news-doc,
noir-crt-sci-fi-wireframe, grunge-collage-macro-3d, glassmorphic-3d-tech, slate-cyan-dotgrid-hybrid,
paper-mint-splitscreen-saas) are the keys slate, lab, redplate, noir, grunge, glass, dotgrid and mint.

No paid API calls.

    python3 scriptcraft-app-v3/tests/test_slide_surfaces.py
"""
from __future__ import annotations

import json
import os
import re
import sys
import tempfile
import threading
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="slide-surf-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_scenes3d as ts  # noqa: E402

xv = ts.xv

# Christian's eight named styles, and the four that were already there.
NAMED = {
    "slate": "chalkboard-investigative-doc",
    "lab": "charcoal-mint-cyber-retention",
    "redplate": "gritty-redplate-news-doc",
    "noir": "noir-crt-sci-fi-wireframe",
    "grunge": "grunge-collage-macro-3d",
    "glass": "glassmorphic-3d-tech",
    "dotgrid": "slate-cyan-dotgrid-hybrid",
    "mint": "paper-mint-splitscreen-saas",
}
assert set(NAMED) <= set(xv.SURFACES)
assert xv.SURFACES == ("navy", "paper", "chalk", "slate", "lab", "film", "redplate", "noir", "grunge", "glass", "dotgrid", "mint")

# Inheritance: no override uses the whole video. An unknown stored value is ignored.
assert xv.slide_surface_name({}, "s01") == "navy"
assert xv.slide_surface_name({"surface": "lab"}, "s01") == "lab"
assert xv.slide_surface_name({"surface": "lab", "slide_surfaces": {"s01": "marble"}}, "s01") == "lab"
assert xv.slide_surface_name({"surface": "paper", "slide_surfaces": {"s02": "noir"}}, "s01") == "paper"
assert xv.slide_surface_name({"surface": "paper", "slide_surfaces": {"s02": "noir"}}, "s02") == "noir"
assert xv.slide_surfaces_of({"slide_surfaces": {"s01": "MINT", "s02": "nope", "": "slate"}}) == {"s01": "mint"}
print("ok    a scene with no override uses the video surface; a bad value is ignored")


class _Proj:
    def __init__(self, data=None):
        self.data = dict(data or {})
        self.lock = threading.RLock()
        self.saved = 0

    def save(self):
        self.saved += 1


p = _Proj({"surface": "navy"})
for name in xv.SURFACES:
    got = xv.set_slide_surfaces(p, ["s01"], name)
    assert got == {"s01": name} and p.data["slide_surfaces"] == {"s01": name}
assert p.saved == len(xv.SURFACES)
for token in ("", "default", "inherit", "video", None):
    assert xv.set_slide_surfaces(p, ["s01"], token) == {}
    assert "slide_surfaces" not in p.data
xv.set_slide_surfaces(p, ["s01", "s02", ""], "dotgrid")
assert p.data["slide_surfaces"] == {"s01": "dotgrid", "s02": "dotgrid"}
xv.set_slide_surfaces(p, ["s01"], "inherit")
assert p.data["slide_surfaces"] == {"s02": "dotgrid"}
try:
    xv.set_slide_surfaces(p, ["s02"], "chalkboard-investigative-doc")
    raise SystemExit("a style's long name is not a surface key")
except ValueError as e:
    assert "Unknown" in str(e)
assert p.data["slide_surfaces"] == {"s02": "dotgrid"}, "a rejected value is not saved"
print("ok    every surface, including the 8 named styles, saves; default, inherit and an unknown name clear or refuse")

# Undo keeps the scene style, the same way the other per-scene saves do.
folder = Path(tempfile.mkdtemp(prefix="slide-surf-undo-"))
(folder / "project.json").write_text(json.dumps({"surface": "slate", "current": 1}), encoding="utf-8")
proj = xv.Project(folder)
assert "slide_surfaces" not in xv.UNDO_SKIP and xv.UNDO_NAMES.get("slide_surfaces") == "scene style"
xv.set_slide_surfaces(proj, ["s03"], "grunge")
assert proj.data["slide_surfaces"]["s03"] == "grunge"
step = proj.undo()
assert "scene style" in (step.get("label") or "")
assert "slide_surfaces" not in proj.data
proj.undo(True)
assert proj.data["slide_surfaces"]["s03"] == "grunge"
print("ok    changing a scene's surface is one undo step, and redo puts it back")

# Markup: every scene type's section can carry the override, and a second stamp does not stack classes.
kinds = [
    "slide kind-slide",
    "slide kind-scene",
    "slide kind-slide style-board",
    "slide kind-scene style-cartoon",
    "slide kind-slide",
    "slide kind-scene style-cartoon",
    "slide kind-slide style-board",
    "slide kind-scene",
]
ids = [f"s{i:02d}" for i in range(1, len(xv.SURFACES) + 1)]
raw = "\n".join(
    f'<section class="{kinds[i % len(kinds)]}" id="{sid}" data-kind="slide"><div class="h1">{xv.SURFACES[i]}</div></section>'
    for i, sid in enumerate(ids)
) + '\n<section class="slide kind-slide" id="s99" data-kind="slide"><div class="h1">Inherit</div></section>'
surfaces = {sid: name for sid, name in zip(ids, xv.SURFACES)}
stamped = xv.stamp_slide_surfaces(raw, surfaces)
again = xv.stamp_slide_surfaces(stamped, surfaces)
assert again == stamped, "stamping twice stacks nothing"
for sid, name in surfaces.items():
    tag = re.search(rf'<section\b[^>]*\bid="{sid}"[^>]*>', stamped).group(0)
    assert f'data-surface="{name}"' in tag, tag
    assert f"surf-{name}" in tag.split("data-surface", 1)[0], tag
    assert tag.count("surf-") == 1, tag
tag99 = re.search(r'<section\b[^>]*\bid="s99"[^>]*>', stamped).group(0)
assert "data-surface" not in tag99 and "surf-" not in tag99
# s03 is index 2: kinds[2] is style-board, surface is SURFACES[2] which is chalk.
assert "style-board" in re.search(r'<section\b[^>]*\bid="s03"[^>]*>', stamped).group(0)
assert "style-cartoon" in re.search(r'<section\b[^>]*\bid="s04"[^>]*>', stamped).group(0)
assert xv.stamp_slide_surfaces(raw, {"s01": "not-a-surface"}) == raw
print("ok    each surface is stamped on the section, including board and cartoon; inherit and a bad name are not")

RAW = ('<section id="s01" data-at="one two three" data-kind="slide"><div class="col" style="position:absolute;left:120px;top:160px;width:1200px">'
       '<div class="kicker">Term</div><div class="h1">Break even</div></div></section>'
       '<section id="s02" data-at="four five six" data-kind="scene" class="kind-scene"><div class="scene"></div><div class="h1">Next</div></section>')
fake = ts.FakeProject(RAW)
fake.words = [{"text": w, "start": 0.4 + i * 0.5, "end": 0.7 + i * 0.5} for i, w in enumerate("one two three four five six".split())]
fake.duration = 4.0
comp = fake.compile()
assert {m["id"] for m in comp["slides"]} >= {"s01", "s02"}


def cfg(html):
    return json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0])


def tag_of(html, sid):
    return re.search(rf'<section\b[^>]*\bid="{sid}"[^>]*>', html).group(0)


# Whole video is navy. s02 wears dot grid. s01 inherits, so the page stays navy until that scene shows.
over = xv.page_html({**comp, "surface": "navy", "slide_surfaces": {"s02": "dotgrid"}}, mode="render", words=fake.words)
head = over.split("<head", 1)[0]
assert "surf-" not in head, head
assert "data-surface" not in tag_of(over, "s01")
assert 'data-surface="dotgrid"' in tag_of(over, "s02") and "surf-dotgrid" in tag_of(over, "s02")
assert cfg(over)["surface"] == "navy" and cfg(over)["slide_surfaces"] == {"s02": "dotgrid"}
assert cfg(over)["glass"] is True
assert "XVSurface.sync = sync" in over and "function sync(list, t)" in over
assert "s.el.getAttribute('data-surface')" in over
print("ok    a navy video keeps its face, and the one overridden scene is marked and the texture script can switch")

# Whole video is scrapbook. A scene with no override is not marked. A navy scene is, so the page can step off paper.
paper = xv.page_html({**comp, "surface": "paper"}, mode="render", words=fake.words)
assert "surf surf-paper" in paper.split("<head", 1)[0]
assert "data-surface" not in tag_of(paper, "s01") and "data-surface" not in tag_of(paper, "s02")
assert cfg(paper)["surface"] == "paper" and cfg(paper)["slide_surfaces"] == {}
navy_scene = xv.page_html({**comp, "surface": "paper", "slide_surfaces": {"s01": "navy"}}, mode="render", words=fake.words)
assert 'data-surface="navy"' in tag_of(navy_scene, "s01") and "data-surface" not in tag_of(navy_scene, "s02")
assert cfg(navy_scene)["slide_surfaces"] == {"s01": "navy"} and cfg(navy_scene)["glass"] is False
assert "XVSurface.sync = sync" in navy_scene
# The compiled page only has s01 and s02; each named style is checked on s01.
for name in NAMED:
    page = xv.page_html({**comp, "surface": "navy", "slide_surfaces": {"s01": name}}, mode="preview", words=fake.words)
    assert cfg(page)["slide_surfaces"] == {"s01": name}
    assert f'data-surface="{name}"' in tag_of(page, "s01")
    assert f"html.surf-{name}" in page or f"surf-{name}" in tag_of(page, "s01")
print("ok    inherit leaves the section unmarked; each of the 8 named styles is carried on the scene that asks for it")

rt = (ROOT / APPS[0] / "static/explainer/runtime.js").read_text()
css = (ROOT / APPS[0] / "static/explainer/design.css").read_text()
sj = (ROOT / APPS[0] / "static/explainer/surface.js").read_text()
assert "window.XVSurface.sync(slides, t)" in rt
assert "window.XVSurface.tick(t)" in rt
for name in NAMED:
    assert f"html.surf-{name}" in css
    assert f"        {name}: function () {{" in sj
tpl = (ROOT / APPS[0] / "templates/index.html").read_text()
gui = (ROOT / APPS[0] / "web_gui.py").read_text()
for label in ("Video default", "Navy", "Scrapbook", "Chalkboard", "Archive slate / Chalkboard doc",
              "Ultra modern / Charcoal mint", "Old film", "Red plate news", "Noir CRT", "Grunge collage",
              "Glass tech", "Dot grid", "Paper mint"):
    assert f"'{label}'" in tpl or f">{label}</option>" in tpl, label
assert 'id="xvSurfaceTicked"' in tpl and "function xvSurfaceTicked" in tpl and "function _xvSurfaceCell" in tpl
assert "function xvSlideSurface" in tpl and "/slide-surface" in tpl
assert "#xvSurfaceTicked { display: none" in tpl
assert "s.slide_grain, s.slide_surfaces, s.hidden" in tpl
assert '"slide_surfaces": _xv.slide_surfaces_of(d)' in gui
assert '/slide-surface' in gui and "set_slide_surfaces" in gui
# The style menu sits with the scene-type menu, and a video slide gets one too.
assert "return surf +" in tpl and "_xvSurfaceCell(m, running)" in tpl
print("ok    the scene menu, the ticked-scenes menu and the save route are wired; the phone hides only the bulk menu")

SAME = (
    "explainer_video.py",
    "explainer_thumbs.py",
    "web_gui.py",
    "templates/index.html",
    "static/explainer/surface.js",
    "static/explainer/runtime.js",
    "static/explainer/design.css",
)
for name in SAME:
    a, b = (ROOT / APPS[0] / name).read_bytes(), (ROOT / APPS[1] / name).read_bytes()
    assert a == b, name
print("ok    scriptcraft-app-v3 and scriptcraft-app-v3-container match")

if not xv.find_chrome():
    print("skip  the render: no Chrome")
else:
    import io
    from PIL import Image
    tmp = Path(tempfile.mkdtemp(prefix="slide-surf-shot-"))
    shots = {}
    for name, html in (
        ("navy", xv.page_html({**comp, "surface": "navy"}, mode="render", words=fake.words)),
        ("red", xv.page_html({**comp, "surface": "navy", "slide_surfaces": {"s01": "redplate"}}, mode="render", words=fake.words)),
    ):
        f = tmp / f"{name}.html"
        f.write_text(html, encoding="utf-8")
        shots[name] = Image.open(io.BytesIO(xv.render_stills(f, [1.2], 1.0)[0])).convert("RGB")
    def reds(im):
        return sum(1 for r, g, b in im.getdata() if r > 150 and g < 80 and b < 80)
    nr, rr = reds(shots["navy"]), reds(shots["red"])
    shots["red"].save(tmp / "redplate.png")
    assert rr > nr + 800, ("the overridden scene wears the red plate", nr, rr, tmp)
    print(f"ok    a real render: the scene on red plate is the red plate ({nr} -> {rr} red pixels)")

print("PASS  per-scene surfaces: a scene overrides the video, or inherits it")
