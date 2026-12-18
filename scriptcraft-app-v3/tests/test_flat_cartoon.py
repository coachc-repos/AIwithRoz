"""2D scenes are true 2D with flat glass icons (no 3D model pictures); 🧑‍🎨 the Cartoon scene style draws
cartoon people; a 3D scene built before survives a flat redraw of its section (user, 2026-12-16)."""
import asyncio, json, os, re, sys, tempfile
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

# ---- the cartoon kit: a table for the page; the figures are built and moved there
cfg = json.loads(tn.config())
assert cfg["who"] == list(tn.WHO) and "talk" in cfg["poses"] and "walk" in cfg["poses"] and cfg["ink"] == "#f2f4f8"
css_all = (ROOT / "static/explainer/design.css").read_text()
for colour in cfg["shirts"]:
    assert colour.lower() in (css_all + Path(xv.__file__).read_text()).lower(), colour + ": a deck colour"
assert not hasattr(tn, "symbols") and "sc-toon-" not in __import__("explainer_scenes").sprite("cinematic")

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
        '<svg data-toon="girl" data-pose="cheer" data-mood="happy" x="300" y="300" width="360" height="600" data-flip="1" data-anim="pop" data-enter="left" data-say-at="start"/>'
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
assert html.count(ico.uri("laptop")) == 2, "the same glass icon in a 2D scene and in a cartoon scene: one palette"
assert ico.uri("chair") in html and ico.uri("coins", "#ff8800") in html and ico.empty_uri() in html
assert "example.com" not in html
assert f'kind-scene style-cartoon' in html and 'data-toon="girl" data-pose="cheer" data-mood="happy"' in html
# 🎭 The place: named on the section, else picked from the scene's words (user, 2026-12-17: backgrounds and depth).
sec_b = re.search(r'<section[^>]*id="' + idb + r'"[^>]*>', html).group(0)
assert re.search(r'data-set="(%s)"' % "|".join(tn.SETS), sec_b), sec_b
assert tn.pick_set("my mom asked about it at christmas") == "home" and tn.pick_set("gpus in a data center") == "servers" and tn.pick_set("") == "office"
rt = (ROOT / "static/explainer/runtime.js").read_text()
assert all((name + ": function (st)") in rt for name in tn.SETS), "every place has a drawing"
assert all(name in src_rule for name in tn.SETS) if (src_rule := Path(xv.__file__).read_text()) else False, "the writer is told every place"
girl = re.search(r'<svg[^>]*data-toon="girl"[^>]*>', html).group(0)
assert 'data-enter="left"' in girl and 'data-say-r="0.000"' in girl and "data-anim" not in girl, girl
assert 'data-toon="woman" data-pose="stand" data-mood="neutral"' in html, "unknown words fall back"
assert any("no 2D icon" in w["msg"] for w in meta[ida]["warnings"])

# ---- the page builds the people and moves them; a frame is the same at the same time
page_html = xv.page_html(c, mode="render")
assert '"toons": {' in page_html
plain = xv.page_html({**c, "html": c["html"].replace("data-toon=", "data-tune=")}, mode="render")
assert '"toons": null' in plain
page = tmp / "page.html"
page.write_text(page_html)
t = meta[idb]["t0"] + 2.0
probe = ("(function(){var n=document.querySelectorAll('svg[data-toon]');var o=[];for(var i=0;i<n.length;i++){var s=n[i],m=s.__toon;"
         "o.push(m?[s.getAttribute('viewBox'),s.querySelectorAll('path').length,m.flipped,m.arms[1].g2.getAttribute('transform'),"
         "m.arms[1].g1.getAttribute('transform'),m.root.getAttribute('transform'),m.face.talk.style.display,m.body.getAttribute('transform'),"
         "s.querySelectorAll('[stroke=\"#f2f4f8\"]').length]:null)}return JSON.stringify(o)})()")


async def look():
    async with xv._Chrome(*xv.find_chrome()) as ch:
        await ch.open(page, 0.5)
        out = []
        for at in (t, t + 0.21, t, meta[idb]["t0"] + 0.3):
            await ch.evaluate(f"window.__seek({at:.3f})")
            out.append(await ch.evaluate(probe))
        sets = await ch.evaluate("(function(){var s=document.querySelector('section.style-cartoon .scene');var q=function(c){return s.querySelectorAll(c).length};"
                                 "var b=s.querySelector('svg.ts-back');return JSON.stringify([q('svg.ts-back'),q('svg.ts-fore'),q('svg.ts-light'),b?b.querySelectorAll('g[transform]').length:0,"
                                 "b?b.querySelectorAll('*').length:0,s.firstElementChild===b])})()")
        return out + [sets]

*frames, sets = asyncio.run(look())
one, moved, two, early = frames
n_back, n_fore, n_light, n_moving, n_shapes, first = json.loads(sets)
assert (n_back, n_fore, n_light) == (1, 1, 1) and first, "the place: layers behind the people, a close layer and light in front"
assert n_moving >= 2 and n_shapes > 150, ("the layers slide against each other; the place is drawn in detail", n_moving, n_shapes)
assert one == two, "a frame is a pure function of the time"
rows, later, first = json.loads(one), json.loads(moved), json.loads(early)
assert len(rows) == 2 and all(r and r[0] == "0 0 240 400" and r[1] >= 12 for r in rows), rows
assert rows[0][2] is True and rows[1][2] is False, "data-flip mirrors one person"
assert all(r[1] >= 20 and r[8] == 0 for r in rows), "drawn as shaded shapes (limbs, hands, shoes, hair), with no outline"
assert rows[0][3] != later[0][3] and rows[0][7] != later[0][7], "a cheering person's arms and body move"
assert rows[1][4] != later[1][4], "a standing person shifts too"
assert first[0][5] != "translate(0.0 0)" and rows[0][5] == "translate(0.0 0)", "data-enter walks them in"
assert first[0][6] == "" and rows[0][6] == "", "the mouth moves while they speak"

# ---- the writer's rules and the menu
src = Path(xv.__file__).read_text()
assert "A 2D SCENE IS TRUE 2D, WITH A GLASS LOOK" in src and "CARTOON SCENE (only when the task asks" in src
assert "THINGS IN A SCENE ARE REAL MODEL PICTURES" not in src and "MODEL PICTURES THE APP HAS" not in src
assert "2D ICONS THE APP DRAWS" in src and "laptop" in xv._icon_rows()
tpl = (ROOT / "templates/index.html").read_text()
assert "['flat-cartoon', XV_TOON_STYLES.puppet]" in tpl and 'data-style=\\"cartoon\\"' in tpl.replace('data-style="cartoon"', 'data-style=\\"cartoon\\"')
css = (ROOT / "static/explainer/design.css").read_text()
assert ".kind-scene.style-cartoon .scene" in css and ".toon-bubble" in css and "img.sc-ico" in css
cartoon_css = css[css.index("/* 🧑‍🎨 Cartoon scenes"):css.index("/* 🖌️ Words over the presenter")]
assert "var(--navy)" in cartoon_css and "var(--gold)" in cartoon_css and "#fdf3e1" not in css, "the deck's colours, no cream paper"
assert "function xvStyleTicked(sel)" in tpl and "agents: true" in tpl and 'id="xvStyleTicked"' in tpl

# ---- agents: one Claude call a slide, several at a time, one new version
import threading
calls, lock = [], threading.Lock()
ids3 = [m.group(1) for m in secs[2:5]]
def fake(client, blocks, **kw):
    text = blocks[-1]["text"]
    sid = re.findall(r"=== (\S+) ", text)
    with lock:
        calls.append(sid)
    if sid == [ids3[1]]:
        raise RuntimeError("boom")
    return {"text": "CHANGES: did " + sid[0] + '\n<section id="' + sid[0] + '" data-at="start" data-kind="slide"><h1>New ' + sid[0] + "</h1></section>",
            "usage": {"input_tokens": 10, "output_tokens": 10}}
keep_call = xv.claude_call
xv.claude_call = fake
try:
    before = p.data.get("current")
    n, changed, summary = xv.revise(p, object(), threading.Event(), lambda *a, **k: None, lambda *a, **k: None,
                                    feedback="Make this a slide", slide_ids=ids3, warnings={}, agents=True)
finally:
    xv.claude_call = keep_call
assert sorted(calls) == sorted([[i] for i in ids3]), calls
assert n == before + 1 and sorted(changed) == sorted([ids3[0], ids3[2]]) and ids3[1] in summary, (n, changed, summary)
now_html = p.read(f"versions/v{n:03d}.html")
assert "New " + ids3[0] in now_html and "New " + ids3[2] in now_html and "New " + ids3[1] not in now_html
gui2 = (ROOT / "web_gui.py").read_text()
assert 'agents=bool(data.get("agents"))' in gui2

# ---- a 3D scene built before is kept through a flat redraw
now = s3.source_hashes(p)
p.data["scenes3d"] = {ida: {"src": now[ida], "made": 1, "spec": {}}, idb: {"src": "older", "made": 1, "spec": {}}}
p.save()
assert s3.fresh_ids(p) == {ida}
fresh = s3.fresh_ids(p)
vfile = f"versions/v{p.data['current']:03d}.html"
p.write(vfile, p.read(vfile).replace('data-ico="laptop" x="100"', 'data-ico="tablet" x="100"'))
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
