"""🎛 Mixed look and ✂️ cut-out boards, 2026-12-18 (the user: "a mix of styles most often ... look more like it's
custom edited ... chalk-like drawing pointers to people ... B-roll in the actual slides themselves, and then angle
that ... randomize those yourself, and then I can override them later"). No paid call: Claude and Grok are stubs."""
import json, os, re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
import explainer_video as xv, explainer_mix as mix, explainer_edit as ed
from PIL import Image

tpl = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
rt = (ROOT / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
css = (ROOT / "static" / "explainer" / "design.css").read_text(encoding="utf-8")

# ---- 1. the deal: every style used, never the same twice in a row (but a cartoon's pair), the same seed the same deal
rows = [{"id": f"s{i:02d}", "kind": "scene" if i % 3 else "slide", "idea": "x", "host": "", "seconds": 8.0} for i in range(1, 41)]
plan = mix.assign(rows, ["slide", "2d", "3d", "board"], 11)
order = [plan[r["id"]] for r in rows]
assert set(order) == {"slide", "2d", "3d", "board"} and len(plan) == 40
assert all(a != b for a, b in zip(order, order[1:])), "never the same style twice in a row"
assert min(mix.counts(plan).values()) >= 6, mix.counts(plan)
assert plan == mix.assign(rows, ["slide", "2d", "3d", "board"], 11) and plan != mix.assign(rows, ["slide", "2d", "3d", "board"], 12)
flat = mix.assign(rows, ["slide", "2d", "3d", "board"], 11, can_3d=False)
assert "3d" not in flat.values() and len(flat) == 40
toon = mix.assign(rows, ["slide", "2d", "3d", "board", "puppet", "ink"], 5)
seq = [toon[r["id"]] for r in rows]
assert {"puppet", "ink"} & set(seq)
for a, b in zip(seq, seq[1:]):
    assert a != b or a in ("puppet", "ink"), "only a cartoon comes twice in a row"
# what the deal leaves alone: a demo, a quote, the presenter full frame, a quick cut
odd = [{"id": "a", "kind": "demo", "seconds": 9}, {"id": "b", "kind": "slide", "idea": "QUOTE: Sam says", "seconds": 9},
       {"id": "c", "kind": "scene", "host": "full", "seconds": 9}, {"id": "d", "kind": "slide", "seconds": 2.0},
       {"id": "e", "kind": "slide", "seconds": 9}]
assert list(mix.assign(odd, mix.DEFAULT_POOL, 3)) == ["e"]
# the user's own picks stay and count as neighbours
kept = mix.assign(rows[:6], ["slide", "board"], 4, keep={"s02": "board"})
assert "s02" not in kept and kept["s01"] == "slide" and kept["s03"] == "slide"
assert mix.clean_pool(["board"]) == list(mix.DEFAULT_POOL) and mix.clean_pool(["ink", "slide"]) == ["slide", "ink"]

# ---- 2. the prompt: the board rule, its animations, the mix rule and the STYLE lines
assert "CUT-OUT BOARD" in xv.SYSTEM_PROMPT and ed.BOARD_RULE in xv.SYSTEM_PROMPT and "| slap (" in xv.SYSTEM_PROMPT and "| chalk (" in xv.SYSTEM_PROMPT
assert {"slap", "chalk"} <= xv.ANIMS
p = xv.ensure_sample_project(tmp, "Mixed look")
tl = p.timeline()
ctx = "".join(b.get("text", "") for b in xv._context_blocks(p, tl))
assert "MIXES SCENE STYLES" not in ctx
windows = [({"id": m["id"], "kind": m["kind"], "idea": m["idea"], "section": m.get("section_key") or ""}, m["t0"], m["t1"])
           for m in p.compile()["slides"]]              # (the sample has no plan file: its slides stand in for one)
p.data["mix"] = {"on": True, "pool": ["slide", "2d", "board"], "seed": 9, "paper": "dark", "plan": {}}
p.save()
styles = mix.ensure(p, windows, can_3d=False)
assert styles and set(styles.values()) <= {"slide", "2d", "board"} and mix.plan_of(p.data) == styles
assert mix.ensure(p, windows, can_3d=False) == styles, "a second build keeps the deal"
ctx = "".join(b.get("text", "") for b in xv._context_blocks(p, tl))
assert "MIXES SCENE STYLES" in ctx
task = xv._build_task(tl, windows[:4], windows, styles=styles)
for e, _a, _b in windows[:4]:
    if e["id"] in styles:
        assert mix.NOTES[styles[e["id"]]] in task, e["id"]
assert "STYLE:" not in xv._build_task(tl, windows[:4], windows)
mix.set_style(p, windows[0][0]["id"], "board")
assert mix.ensure(p, windows, can_3d=False)[windows[0][0]["id"]] == "board", "a menu pick is kept by the next build"

# ---- 3. a board compiles: its class, its footage cut-out's box and angle, its chalk cues
raw = p.read(p.version_name(1))


def put(html, n, body, style="board"):
    ms = list(re.finditer(r'<section id="([^"]+)"([^>]*)>', html))
    m = ms[n]
    tag = m.group(0)
    tag = re.sub(r'data-kind="[^"]*"', 'data-kind="slide"', tag) if "data-kind" in tag else tag[:-1] + ' data-kind="slide">'
    tag = re.sub(r'\sdata-(?:style|set|host)="[^"]*"', "", tag)[:-1] + f' data-style="{style}">'
    end = html.index("</section>", m.end())
    return html[:m.start()] + tag + body + html[end:]


B1 = ('<div class="cut logo-tile" style="left:150px; top:210px; width:620px; height:340px; background:#c9775a; transform:rotate(-3deg)"><img class="logo" data-logo="claude" alt="Claude"></div>'
      '<div class="cut footage" data-broll="Close on a dark monitor as lines of code scroll, slow push in" data-anim="slap" data-at="+1.0" style="left:330px; top:600px; width:800px; height:400px; transform:rotate(1.5deg)"></div>'
      '<div class="cut note gold" style="left:1230px; top:590px; width:520px; height:300px; transform:rotate(-2deg)" data-anim="slap" data-at="+1.6"><div class="kicker">The catch</div><div class="h3">Only with two settings</div></div>'
      '<div class="chalk" style="left:820px; top:80px" data-point="760 300" data-anim="chalk" data-at="+2.2">the rival</div>')
B2 = ('<div class="photo-spot env"></div><div class="chalk" style="left:1180px; top:330px" data-point="person" data-anim="chalk" data-at="+0.9">The author</div>')
p.write(p.version_name(1), put(put(raw, 0, B1), 1, B2))
p._compiled = None
c = p.compile()
m0, m1 = c["slides"][0], c["slides"][1]
assert m0["board"] and m1["board"] and not c["slides"][2].get("board")
sec0 = re.search(r'<section[^>]*id="' + m0["id"] + r'"[^>]*>.*?</section>', c["html"], re.S).group(0)
assert "style-board" in sec0 and 'data-anim="chalk"' in sec0 and 'data-anim="slap"' in sec0
tiles = c["edit_tiles"]
assert len(tiles) == 1 and tiles[0]["box"] == [330, 600, 800, 400] and tiles[0]["tilt"] == 1.5 and tiles[0]["key"] == m0["id"] + ".0"
foot = re.search(r'<div class="cut footage"[^>]*>', sec0).group(0)
assert "data-at" not in foot and "data-anim" not in foot and f'data-tile="{tiles[0]["key"]}"' in foot, "footage is on the desk for the whole slide"
assert not any("unknown animation" in w["msg"] for w in c["warnings"])
assert ed.tile_of("s1", 0, {"class": "cut footage", "style": "left:10px; top:10px"}) is None

# ---- 4. the footage: filmed (stubs), fitted to the cut-out, and played as a clip in its box at its angle
assert ed.state(p, c)["todo"] == [tiles[0]["key"]] and xv._tile_clip_records(p, c) == []
calls = []


def fake_gen(shot, out, *, api_key="", cancel=None, seconds=6, image=None):
    calls.append((shot, seconds, bool(image)))
    subprocess.run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", "testsrc2=s=1280x720:r=30:d=3",
                    "-pix_fmt", "yuv420p", str(out)], check=True)


buf = __import__("io").BytesIO(); Image.new("RGB", (64, 36), (40, 90, 160)).save(buf, "JPEG")
res = ed.make_tiles(p, None, api_key="k", generator=fake_gen, stiller=lambda shot: buf.getvalue(),
                    checker=lambda shot, text, jpeg: {"score": 8, "ok": True, "why": ""})
assert res["made"] == [tiles[0]["key"]] and not res["failed"] and calls and calls[0][2], res
rec = ed.tiles_of(p.data)[tiles[0]["key"]]
need = m0["t1"] - m0["t0"]
assert (p.dir / rec["file"]).is_file() and abs(rec["seconds"] - (need + 0.3)) < 0.01 and (rec["w"], rec["h"]) == (1600, 800)
got = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p.dir / rec["file"])],
                           capture_output=True, text=True).stdout)
assert abs(got - (need + 0.3)) < 0.2, (got, need)                 # slowed and held: it lasts its slide
p._compiled = None
c = p.compile()
recs = xv._tile_clip_records(p, c)
assert len(recs) == 1 and recs[0]["box"] == [344, 614, 772, 372] and recs[0]["tilt"] == 1.5 and recs[0]["frame"] == "tilt"
pre = [x for x in xv.preview_clip_payloads(p, c, lambda rel: "/f/" + rel) if x["slide"] == m0["id"]]
assert len(pre) == 1 and pre[0]["pane"] == [344, 614, 772, 372] and pre[0]["tilt"] == 1.5 and pre[0]["fill"] and pre[0]["frame"] == "tilt"
plan_rows = [x for x in xv.clip_render_plan(p, m0["t0"], m0["t1"]) if x["path"].endswith(Path(rec["file"]).name)]
assert len(plan_rows) == 1 and plan_rows[0]["pane"] == [344, 614, 772, 372] and plan_rows[0]["tilt"] == 1.5 and plan_rows[0]["audio"] == "mute"
assert ed.state(p, c)["todo"] == [] and ed.state(p, c)["tiles"][0]["made"]
assert ed.remove_tile(p, tiles[0]["key"]) and xv._tile_clip_records(p, c) == []

# ---- 5. a person in their surroundings: two pictures and the head (when this computer can cut), in the page
person = Image.new("RGB", (640, 360), (70, 110, 150))
src = tmp / "person.jpg"; person.save(src)
info = ed.env_pictures(src, tmp / "back.jpg", tmp / "person.png")
back = Image.open(tmp / "back.jpg").convert("RGB")
assert info["w"] == 640 and back.size == (640, 360)
r, g, b = back.resize((1, 1)).getpixel((0, 0))
assert abs(r - g) <= 2 and b >= r, "the surroundings are black and white (a touch cool)"
assert ed.env_slides(c) == [m1["id"]]
xv.save_photo(p, m1["id"], 0, src, "person.jpg")
parts = xv.cutout_parts(p, c)
assert parts["@edit"]["paper"] == "dark" and m1["id"] in parts["@edit"]["pointers"]
html = xv.page_html(c, mode="render", cutouts=parts)
assert '"edit": {"paper": "dark"' in html and "window.XVEdit = {" in html and "font-family:Kalam" in html and '"@edit"' not in html
p.data["mix"] = {**p.data["mix"], "paper": "light"}
assert 'board-light' in xv.page_html(c, mode="render", cutouts=xv.cutout_parts(p, c)).split("<head>")[0]
plain = xv.page_html({**c, "html": c["html"].replace("style-board", "x").replace("photo-spot env", "photo-spot")}, mode="render", cutouts={})
assert "window.XVEdit = {" not in plain, "a video with no board carries no board code"

# ---- 6. the page: the runtime's two animations and the hook; the CSS; the menus
assert "case 'slap':" in rt and "case 'chalk':" in rt and "if (window.XVEdit) XVEdit.place(t);" in rt
assert "section.slide.style-board::before" in css and ".style-board .cut.footage" in css and "html.board-light" in css
# Torn paper (user, 2026-12-20: "This is what torn paper edges should look like"): the page tears every cut-out's edge,
# a photo and a footage cut-out lie on kraft paper with tape, and a footage clip's own frame is square with no shadow.
editjs = (ROOT / "static/explainer/edit.js").read_text()
for need in ("function tornPolygon(w, h, seed, amp)", "cut.classList.add('is-torn')", "'kraft'", "'torn tape'", "new ResizeObserver", "cut.__bw = parseFloat(cs.borderTopWidth)"):
    assert need in editjs, need
for need in (".style-board .cut.is-torn {", ".style-board .cut > i.torn.kraft {", ".style-board .cut > i.torn.tape {"):
    assert need in css, need
assert "fr === 'tilt' && c.place === 'tile'" in (ROOT / "static/explainer/runtime.js").read_text()
import explainer_edit as _xe_t
assert _xe_t.TILE_RADIUS == 3 and '"radius": TILE_RADIUS' in (ROOT / "explainer_edit.py").read_text()
for needle in ('id="xvSetupMixOn" checked', 'class="xvSetupMixStyle" value="board" checked', 'class="xvSetupMixStyle" value="ink">',
               "mix: _xvSetupMix()", 'id="xvMixRow"', "function xvMixDeal()", "function xvFootageMake(", "['flat-board', '✂️ Cut-out board']",
               '<option value="flat-board">✂️ Cut-out board</option>', "'board': 'Make this a cut-out board"):
    assert needle in tpl, needle
gui = (ROOT / "web_gui.py").read_text(encoding="utf-8")
for needle in ('"/api/explainer/<pid>/mix"', '"/api/explainer/<pid>/footage"', "**_xv_mix_state(p)", 'mix_in = data.get("mix")', "_mix.apply_picks(proj"):
    assert needle in gui, needle
print("PASS test_edit_mix")

# 🟦 The menu's "2D scene" is the flat animated scene (the user, 2026-12-21: "I'm trying to change the style of scene 101
# to a 2D scene and it keeps trying to turn it into a cartoon scene")
assert mix.STYLES["flat"]["label"] == "2D scene" and mix.STYLES["2d"]["label"] == "Drawn scene" and not mix.STYLES["flat"]["paid"]
assert "NO data-style" in mix.NOTES["flat"] and "No toon-shot" in mix.NOTES["flat"] and 'data-style="cartoon"' in mix.NOTES["2d"]
assert mix.style_of_meta({"kind": "scene"}) == "flat" and mix.style_of_meta({"kind": "scene", "cartoon": True, "drawn": True}) == "ink"
_tpl = (ROOT / "templates/index.html").read_text(encoding="utf-8") if "ROOT" in globals() else open(__file__.rsplit("/tests/", 1)[0] + "/templates/index.html", encoding="utf-8").read()
assert "'2d': 'Make this a FLAT 2D scene" in _tpl and "'2d': 'Make this a drawn 2D scene" not in _tpl
assert "{ cartoon: 'puppet', drawn: 'ink', '2d': 'flat' }[want]" in _tpl
print("ok    the Scene type menu's 2D scene is the flat animated scene; a drawn one is Stick & Ink")

# ✂️ A cut-out board ADDED to the video (a new slide, a missed post) has its footage cut-out listed too, so it
# can be filmed (user, 2026-12-24: "the broll was not added to s105 and s108", two added boards).
_sec = xv.compile_insert_section(p, {"id": "vi_test01", "kind": "slide", "talk": {"text": "Elon said it is awesome. He praises it here.", "seconds": 6.0},
                                     "html": '<section id="x" data-at="Elon said it" data-kind="slide" data-style="board">' + B1 + '</section>'},
                                 plan=p.plan(), logos={}, values={}, logo_choices={})
assert [t["key"] for t in _sec["edit_tiles"]] == ["vi_test01.0"] and _sec["edit_tiles"][0]["box"] == [330, 600, 800, 400], _sec.get("edit_tiles")
assert 'data-tile="vi_test01.0"' in _sec["html"]
print("OK edit mix: an added board's footage cut-out is listed")

# ✂️ The user's own shot for a cut-out is the one filmed, and the page is told what was filmed (to change it again).
calls.clear()
_k = tiles[0]["key"]
_res = ed.make_tiles(p, [_k], api_key="k", generator=fake_gen, stiller=lambda shot: buf.getvalue(),
                     checker=lambda shot, text, jpeg: {"score": 8, "ok": True, "why": ""}, again=True,
                     shots={_k: "Two podcast microphones on a kitchen table, slow push in"})
assert _res["made"] == [_k] and calls[0][0].startswith("Two podcast microphones"), (_res, calls)
p._compiled = None
_row = next(t for t in ed.state(p)["tiles"] if t["key"] == _k)
assert _row["made"] and _row["filmed"].startswith("Two podcast microphones") and _row["source"] == "grok", _row
_tpl2 = open(__file__.rsplit("/tests/", 1)[0] + "/templates/index.html", encoding="utf-8").read()
assert "function _xvFootageCell(m, running)" in _tpl2 and "_xvPostTagCell(m, running) + _xvFootageCell(m, running)" in _tpl2 and "🎥 needs footage" in _tpl2
print("OK edit mix: a cut-out is filmed with the user's own shot; its card has the footage control")
