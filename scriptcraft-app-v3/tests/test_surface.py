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
assert xv.SURFACES == ("navy", "slate", "lab", "paper") and xv.surface_key({}) == "navy"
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
assert "window.XVSurface = { name: NAME, canvas: got.canvas }" in slate and cfg(slate)["surface"] == "slate" and cfg(slate)["glass"] is False
print("ok    a surface page carries its class and the texture script and no glass panels; a navy page carries none of it")

css = (ROOT / APPS[0] / "static/explainer/design.css").read_text()
for need in ("html.surf .scene { background: var(--surf-img)", "html.surf #stage::after", "html.surf-slate {", "html.surf-lab {", "html.surf-paper {",
             'html.surf-slate .kicker { display: inline-block', "html.surf-slate .photo-fill > img"):
    assert need in css, need
rt = (ROOT / APPS[0] / "static/explainer/runtime.js").read_text(); s3 = (ROOT / APPS[0] / "static/explainer/scene3d.js").read_text()
assert "if (SURF) ctx.drawImage(SURF, 0, 0, 1920, 1080);" in rt and "window.__review.backdrop = 'surface';" in s3
gui = (ROOT / APPS[0] / "web_gui.py").read_text(); tpl = (ROOT / APPS[0] / "templates/index.html").read_text()
assert '"surface": _xv.surface_key(d)' in gui and 'if "surface" in data:' in gui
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
