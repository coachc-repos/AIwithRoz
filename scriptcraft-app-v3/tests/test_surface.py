"""🧱 2D surfaces (user, 2026-12-20: "the 2D looks too much like a slide and not a scene ... we need more grit,
texture, and style", with four reference episodes). A video's slides and 2D scenes sit on one textured surface
(slate, dark lab, old paper) with its own type and colours; navy is the clean face as before. Picked per video in
the Look box; nothing is rebuilt and nothing is paid.

Checks: the choice is saved and read; a page with a surface carries its class, the texture script and no glass;
a navy page carries none of it; the background painters draw the surface; the look's rules are in the stylesheet;
the route sets it; a real render of a slide on slate is the worn charcoal board, not flat navy.

    python3 scriptcraft-app-v3/tests/test_surface.py
"""
from __future__ import annotations

import io
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="surf-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_scenes3d as ts  # noqa: E402

xv = ts.xv
assert xv.SURFACES == ("navy", "paper", "chalk", "slate", "lab", "film", "redplate", "noir", "grunge", "glass", "dotgrid", "mint") and xv.surface_key({}) == "navy"
# no brown anywhere (user, 2026-12-20: "STOP USING BROWN color palettes"): no kraft, tan, cream or sepia tone in the looks
_css = (ROOT / APPS[0] / "static/explainer/design.css").read_text(); _surf = _css[_css.index("2D surfaces (surface.js makes the textures"):]
_sj = (ROOT / APPS[0] / "static/explainer/surface.js").read_text()
import re as _re
def _brown(hexes):
    out = []
    for h in hexes:
        r, g, b = int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)
        if r > g > b and r - b >= 28 and g - b >= 10 and not (r > 200 and g < 140):      # (warm and dull: tan, kraft, cream, wood; a red or an orange is not)
            if not (r >= 240 and g >= 200):                                                  # (a clear yellow is not)
                out.append(h)
    return out
assert _brown(_re.findall(r"#[0-9a-fA-F]{6}\b", _surf)) in ([], ["#ff6b00"] * 0), _brown(_re.findall(r"#[0-9a-fA-F]{6}\b", _surf))
assert _brown(_re.findall(r"#[0-9a-fA-F]{6}\b", _sj)) == [], _brown(_re.findall(r"#[0-9a-fA-F]{6}\b", _sj))
assert "sepia(0.3" not in _surf.split("html.surf-film")[1][:900] and "#b99a72" not in _css
assert xv.surface_key({"surface": "slate"}) == "slate" and xv.surface_key({"surface": "marble"}) == "navy"

RAW = ('<section id="s01" data-at="one two three" data-kind="slide"><div class="col" style="position:absolute;left:120px;top:160px;width:1200px">'
       '<div class="kicker">Term</div><div class="h1">Break even</div><div class="lead">Money from a user covers its cost</div></div></section>')
p = ts.FakeProject(RAW)
p.words = [{"text": w, "start": 0.4 + i * 0.4, "end": 0.7 + i * 0.4} for i, w in enumerate("one two three four five six".split())]
p.duration = 4.0
comp = p.compile()
navy = xv.page_html(comp, mode="render", words=p.words)
cfg = lambda html: json.loads(html.split("window.__EXPLAINER = ", 1)[1].split(";</script>", 1)[0])
assert "surf-" not in navy.split("<head", 1)[0] and "window.XVSurface = {" not in navy and cfg(navy)["surface"] == "navy"
slate = xv.page_html({**comp, "surface": "slate"}, mode="render", words=p.words)
assert "surf surf-slate" in slate.split("<head", 1)[0], slate[:200]
assert "window.XVSurface = { name: NAME, canvas: got.canvas, tick: tick }" in slate and cfg(slate)["surface"] == "slate" and cfg(slate)["glass"] is False
print("ok    a surface page carries its class and the texture script and no glass panels; a navy page carries none of it")

css = (ROOT / APPS[0] / "static/explainer/design.css").read_text()
for need in ("html.surf .scene { background: var(--surf-img)", "html.surf #stage::after", "html.surf-slate {", "html.surf-lab {", "html.surf-paper {", "html.surf-chalk {", "html.surf-film {",
             "html.surf svg.pin-ink {", "section:has(> .sub-live-fx) .yt-sub {",
             'html.surf-slate .kicker { display: inline-block', "html.surf-slate .photo-fill > img"):
    assert need in css, need
rt = (ROOT / APPS[0] / "static/explainer/runtime.js").read_text(); s3 = (ROOT / APPS[0] / "static/explainer/scene3d.js").read_text()
# the grain moves with the frame's time (user, 2026-12-20: "this grainy look should be animated a bit")
assert "window.XVSurface.tick(t);" in rt and "background-position: var(--surf-gx, 0px) var(--surf-gy, 0px)" in css
assert "if (SURF) ctx.drawImage(SURF, 0, 0, 1920, 1080);" in rt and "window.__review.backdrop = 'surface';" in s3
gui = (ROOT / APPS[0] / "web_gui.py").read_text(); tpl = (ROOT / APPS[0] / "templates/index.html").read_text()
assert '"surface": _xv.surface_key(d)' in gui and 'if "surface" in data:' in gui
sj = (ROOT / APPS[0] / "static/explainer/surface.js").read_text()
for name in ("slate", "lab", "paper", "chalk", "film", "redplate", "noir", "grunge", "glass", "dotgrid", "mint"):
    assert f"        {name}: function () {{" in sj, name
assert "if (NAME === 'slate' || NAME === 'paper')" in sj and "function pin(sec, svg, n)" in sj, "drawings are pinned up on paper where there is paper"
for label in ("Scrapbook", "Chalkboard", "Archive slate", "Ultra modern", "Old film", "Red plate news", "Noir CRT", "Grunge collage", "Glass tech", "Dot grid (light)", "Paper mint (light)"):
    assert f">{label}</option>" in tpl, label
# 📌 a slide's drawing is a sheet of old paper pinned to the board, in ink; 🎉 a writer's subscribe slide is lively;
# 🚗 a car in a video about Tesla is a Tesla
import explainer_scenes as _sc
assert _sc.tesla_kind("the Cybercab robotaxi has no wheel") == "cybercab" and _sc.tesla_kind("Tesla FSD in Europe") == "tesla" and _sc.tesla_kind("a new phone") == ""
assert 'id="sc-car"' in _sc.sprite("cinematic", "cybercab") and "#c8a548" in _sc.sprite("cinematic", "cybercab") and "#c8a548" not in _sc.sprite("cinematic")
assert _sc.sprite("cinematic", "tesla").count('class="sc-wheel"') == _sc.sprite("cinematic").count('class="sc-wheel"'), "the wheels still turn"
_sub = xv.liven_subscribe('<section id="s06" data-kind="slide"><div class="yt-sub" data-anim="pop ring">Subscribe</div></section><section id="s07"><div class="h1">No</div></section>')
assert _sub.count("sub-live-fx") == 1 and _sub.count('class="sub-spark"') == 12 and "sub-live-like" in _sub and 'class="yt-sub" data-loop="pulse"' in _sub
assert xv.liven_subscribe(_sub) == _sub, "once"
for need in ('id="xvSurface"', "async function xvSurfaceSet(v)", "s.visual_style, s.surface, s.film_look"):
    assert need in tpl, need
for name in ("static/explainer/surface.js", "static/explainer/design.css", "static/explainer/runtime.js", "static/explainer/scene3d.js", "explainer_video.py"):
    assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
print("ok    the looks are in the stylesheet, the painters draw the surface, the Look box has the menu; the container has the same files")

if not xv.find_chrome():
    print("skip  the render: no Chrome")
else:
    from PIL import Image
    tmp = Path(tempfile.mkdtemp(prefix="surf-"))
    shots = {}
    for name, html in (("navy", navy), ("slate", slate)):
        f = tmp / f"{name}.html"; f.write_text(html, encoding="utf-8")
        shots[name] = Image.open(io.BytesIO(xv.render_stills(f, [2.5], 1.0)[0])).convert("RGB")
    def stats(im, box):
        px = list(im.crop(box).getdata()); n = len(px)
        mean = [sum(c[i] for c in px) / n for i in range(3)]
        var = sum((sum(c) / 3 - sum(mean) / 3) ** 2 for c in px) / n
        return mean, var
    (nm, nv), (sm, sv) = stats(shots["navy"], (1400, 700, 1800, 1000)), stats(shots["slate"], (1400, 700, 1800, 1000))
    assert sv > nv + 6 and abs(sm[0] - sm[2]) < 8 and sm[0] > 18, ("the empty corner is a worn grey board", nm, nv, sm, sv)
    red = sum(1 for r, g, b in shots["slate"].getdata() if r > 130 and g < 80 and b < 80)
    shots["slate"].save(tmp / "slate.png"); print("     ", tmp / "slate.png")
    assert red > 1500, ("the kicker is a red label block", red)
    print(f"ok    a real render: the slide sits on the worn charcoal board (variation {nv:.0f} -> {sv:.0f}) and its kicker is a red label block")
print("PASS  2D surfaces: slate, dark lab and old paper for the slides and 2D scenes of a video")
