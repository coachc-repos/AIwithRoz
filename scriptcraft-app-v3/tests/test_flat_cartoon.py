"""2D scenes are true 2D with flat glass icons (no 3D model pictures); 🧑‍🎨 the Cartoon scene style draws
cartoon people; a 3D scene built before survives a flat redraw of its section (user, 2026-12-16)."""
import asyncio, os, re, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
import explainer_video as xv, explainer_icons2d as ico, explainer_toons as tn, explainer_scenes3d as s3

# ---- the icon kit
assert len(ico.names()) >= 60
for name in ico.names():
    doc = ico.svg(name)
    assert doc.startswith("<svg") and "url(#gl)" in doc and "<image" not in doc, name
    assert "#1b2233" in ico.svg(name, toon=True) and "url(#gl)" not in ico.svg(name, toon=True), name
for text, want in (("a stack of gold coins", "coins"), ("a wooden kitchen table", "table"), ("an open silver laptop", "laptop"),
                   ("an empty leather armchair", "chair"), ("Jane Doe: grey suit, short hair", "person"), ("laptop", "laptop"),
                   ("a red fox", None), ("", None)):
    assert ico.match(text) == want, (text, ico.match(text))
assert ico.uri("laptop") != ico.uri("laptop", "#ff0000") != ico.uri("laptop", toon=True)
assert ico.uri("nope") == ico.empty_uri()

# ---- the cartoon kit
syms = tn.symbols()
assert syms.count("<symbol") == len(tn.WHO) * len(tn.POSES) + 2 * len(tn.MOODS)
for who in tn.WHO:
    for pose in tn.POSES:
        assert f'id="sc-toon-{who}-{pose}"' in syms
assert "currentColor" in syms and "var(--skin" in syms and "var(--hair" in syms
assert set(tn.heads()) == {f"{w}-{p}" for w in tn.WHO for p in tn.POSES}
assert tn.heads()["girl-stand"][1] > tn.heads()["woman-stand"][1], "a child is shorter: the head is lower"

# ---- compile: a 2D scene and a cartoon scene
p = xv.ensure_sample_project(tmp, "Flat and cartoon test")
raw = p.read("versions/v001.html")
secs = list(re.finditer(r'<section id="([^"]+)"([^>]*)>', raw))
a, b = secs[0], secs[1]
flat = ('<div class="scene"><svg class="fill" viewBox="0 0 1920 1080">'
        '<image data-ico="laptop" x="100" y="300" width="300" height="300"/>'
        '<image data-model="an empty leather armchair" x="600" y="500" width="300" height="340"/>'
        '<image data-model="a red fox" x="0" y="0" width="100" height="100"/>'
        '<image href="https://example.com/x.png" x="0" y="0" width="10" height="10"/></svg></div>'
        '<img data-ico="coins" data-tint="#ff8800" style="position:absolute; left:900px; top:300px; height:300px">')
toon = ('<div class="scene"><svg class="fill" viewBox="0 0 1920 1080">'
        '<svg data-toon="girl" data-pose="cheer" data-mood="happy" x="300" y="300" width="360" height="600" data-flip="1"/>'
        '<svg data-toon="wizard" data-pose="fly" data-mood="odd" x="900" y="300" width="360" height="600"/>'
        '<image data-ico="laptop" x="1300" y="500" width="300" height="300"/></svg></div>'
        '<div class="toon-bubble" style="left:300px; top:120px">Hello</div>')
tag_a = re.sub(r'data-kind="[^"]*"', 'data-kind="scene"', a.group(0)) if "data-kind" in a.group(0) else a.group(0)[:-1] + ' data-kind="scene">'
tag_b = re.sub(r'data-kind="[^"]*"', 'data-kind="scene" data-style="cartoon"', b.group(0)) if "data-kind" in b.group(0) \
    else b.group(0)[:-1] + ' data-kind="scene" data-style="cartoon">'
raw = raw.replace(b.group(0), tag_b + toon, 1).replace(a.group(0), tag_a + flat, 1)
p.write("versions/v001.html", raw)
p._compiled = None
c = p.compile()
html = c["html"]
meta = {m["id"]: m for m in c["slides"]}
ida, idb = a.group(1), b.group(1)
assert meta[ida]["kind"] == "scene" and not meta[ida]["cartoon"] and meta[idb]["cartoon"], (meta[ida], meta[idb])
assert "data-model" not in html and c["models"] == {}, "no model picture and no model order in a 2D scene"
assert html.count(ico.uri("laptop")) == 1 and html.count(ico.uri("laptop", toon=True)) == 1, "glass in 2D, outlined in a cartoon scene"
assert ico.uri("chair") in html and ico.uri("coins", "#ff8800") in html and ico.empty_uri() in html
assert "example.com" not in html
assert f'kind-scene style-cartoon' in html and 'data-toon="girl" data-pose="cheer" data-mood="happy"' in html
assert 'data-toon="woman" data-pose="stand" data-mood="neutral"' in html, "unknown words fall back"
assert any("no 2D icon" in w["msg"] for w in meta[ida]["warnings"])

# ---- the page draws the people, the same at the same time
page_html = xv.page_html(c, mode="render")
assert '"toons": {' in page_html and 'id="sc-toon-girl-cheer"' in page_html
plain = xv.page_html({**c, "html": c["html"].replace("data-toon=", "data-tune=")}, mode="render")
assert '"toons": null' in plain
page = tmp / "page.html"
page.write_text(page_html)
t = (meta[idb]["t0"] + meta[idb]["t1"]) / 2
probe = ("(function(){var n=document.querySelectorAll('svg[data-toon]');var o=[];for(var i=0;i<n.length;i++){var s=n[i];"
         "o.push([s.getAttribute('viewBox'),s.querySelectorAll('path').length>8,!!s.__toon,"
         "s.style.color!=='',s.querySelector('g').getAttribute('transform')||'',"
         "s.__toon?s.__toon.g.getAttribute('transform'):'',s.__toon?s.__toon.open.style.display:''])}return JSON.stringify(o)})()")


async def look():
    async with xv._Chrome(*xv.find_chrome()) as ch:
        await ch.open(page, 0.5)
        await ch.evaluate(f"window.__seek({t:.3f})")
        one = await ch.evaluate(probe)
        await ch.evaluate(f"window.__seek({t + 1.7:.3f})")
        await ch.evaluate(f"window.__seek({t:.3f})")
        return one, await ch.evaluate(probe)

import json
one, two = asyncio.run(look())
assert one == two, "a frame is a pure function of the time"
rows = json.loads(one)
assert len(rows) == 2 and all(r[0] == "0 0 240 400" and r[1] and r[2] and r[3] for r in rows), rows
assert "scale(-1 1)" in rows[0][4] and "scale(-1 1)" not in rows[1][4], "data-flip mirrors one person"

# ---- the writer's rules and the menu
src = Path(xv.__file__).read_text()
assert "A 2D SCENE IS TRUE 2D, WITH A GLASS LOOK" in src and "CARTOON SCENE (only when the task asks" in src
assert "THINGS IN A SCENE ARE REAL MODEL PICTURES" not in src and "MODEL PICTURES THE APP HAS" not in src
assert "2D ICONS THE APP DRAWS" in src and "laptop" in xv._icon_rows()
tpl = (ROOT / "templates/index.html").read_text()
assert "['flat-cartoon', 'Cartoon scene']" in tpl and 'data-style=\\"cartoon\\"' in tpl.replace('data-style="cartoon"', 'data-style=\\"cartoon\\"')
css = (ROOT / "static/explainer/design.css").read_text()
assert ".kind-scene.style-cartoon .scene" in css and ".toon-bubble" in css and "img.sc-ico" in css

# ---- a 3D scene built before is kept through a flat redraw
now = s3.source_hashes(p)
p.data["scenes3d"] = {ida: {"src": now[ida], "made": 1, "spec": {}}, idb: {"src": "older", "made": 1, "spec": {}}}
p.save()
assert s3.fresh_ids(p) == {ida}
fresh = s3.fresh_ids(p)
p.write("versions/v001.html", p.read("versions/v001.html").replace('data-ico="laptop" x="100"', 'data-ico="tablet" x="100"'))
p._compiled = None
assert s3.source_hashes(p)[ida] != now[ida] and s3.fresh_ids(p) == set(), "the redraw made it stale"
assert s3.keep_built(p, [i for i in (ida, idb) if i in fresh]) == [ida]
assert s3.fresh_ids(p) == {ida} and p.data["scenes3d"][idb]["src"] == "older", "only the one that was up to date is kept"
gui = (ROOT / "web_gui.py").read_text()
assert "_s3d.fresh_ids(proj)" in gui and "_s3d.keep_built(proj" in gui

for f in ("explainer_icons2d.py", "explainer_toons.py", "explainer_scenes.py", "explainer_scenes3d.py", "explainer_video.py",
          "static/explainer/runtime.js", "static/explainer/design.css", "templates/index.html", "web_gui.py"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  true 2D glass icons, cartoon scenes and people, a built 3D scene kept through a flat redraw")
