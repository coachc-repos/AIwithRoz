"""📸 The real post wherever a post is shown; chalk, captions, glass, groups of people, Tesla screens (2026-12-19)."""
import io, json, os, re, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
import threading
from PIL import Image
import explainer_postshots as ps, explainer_models3d as m3, explainer_toondraw as td, explainer_interviews as xi


class P:                                            # a project: a folder, data, a script
    def __init__(self, root, script):
        self.dir, self.data, self.lock, self._script = root, {}, threading.RLock(), script
        root.mkdir(parents=True, exist_ok=True)
    def read(self, name): return self._script if name == "script.txt" else ""
    def save(self): pass


script = ("[POST: https://x.com/elonmusk/status/11111]\nThe rest of his week leaned on one vote in Europe and that vote went his way.\n\n"
          "[POST: https://x.com/elonmusk/status/22222]\nCan a driver in the United Kingdom switch it on too? Not yet, he said.\n")
proj = P(tmp / "proj", script)
pages = {"11111": {"text": "Elon Musk\n@elonmusk\n·\nFollow\nThank you to the European Union", "links": []},
         "22222": {"text": "x", "links": []}}
import explainer_postvideos as xpv
_real_parse = xpv.parse_embed
xpv.parse_embed = lambda sid, page: {"text": "", "refs": ([{"id": "33333", "handle": "buyer", "url": "https://x.com/buyer/status/33333", "how": "reply"}] if sid == "22222" else [])}
posts = {"11111": ("Elon Musk", "Thank you to the European Union member countries who voted overwhelmingly to approve Tesla supervised FSD in Europe"),
         "22222": ("Elon Musk", "Probably approved in the UK by then"),
         "33333": ("Peter Buyer", "My car is due to be delivered late February or early March. Hoping for FSD in the UK")}
def capturer(url, dest):
    sid = url.rsplit("/", 1)[-1]
    dest.parent.mkdir(parents=True, exist_ok=True)
    Image.new("RGB", (1200, 900 if sid != "11111" else 1300), "#15202b").save(dest, "PNG")
    return {"ok": True, "post": {"name": posts[sid][0], "handle": "h" + sid, "text": posts[sid][1]}, "width": 1200,
            "height": 900 if sid != "11111" else 1300, "shot": "embed"}
got = ps.capture(proj, reader=lambda ids: pages, capturer=capturer)
xpv.parse_embed = _real_parse
assert got == {"posts": 2, "made": 3, "have": 3}, got
st = ps.shots(proj)
assert st["33333"]["how"] == "reply" and st["33333"]["of"] == "22222" and "United Kingdom" in st["33333"]["note"]
assert ps.capture(proj, reader=lambda ids: pages, capturer=lambda *a: 1 / 0)["made"] == 0          # (kept: no second shot)
# which post a stand-in shows: the words say whose
told = "Can a driver in the United Kingdom switch it on too? Not yet. That same day a buyer in Britain asked him."
assert ps.pick(st, told, "a buyer in Britain Buyer in Britain asks") == "33333"
assert ps.pick(st, told, "Elon's post | Probably approved in the UK") == "22222"
assert ps.pick(st, "", "Elon's post | voted overwhelmingly to approve Tesla supervised FSD in Europe") == "11111"
assert ps.pick(st, "Bananas are yellow.", "A fruit card") is None
# a placeholder post card on a slide becomes the screenshot; one with no post stays
html = ('<section id="s16" data-kind="slide"><div class="card" data-at="a buyer in Britain"><div class="skeleton xpost" style="margin-top:18px">'
        '<div class="sk-avatar"></div><div class="sk-line"></div></div><div class="body">Buyer in Britain asks</div></div></section>'
        '<section id="s17" data-kind="slide"><div class="skeleton xpost"><div class="sk-avatar"></div></div><div class="body">Fruit</div></section>')
out = ps.dress(html, proj, {"s16": told, "s17": "Bananas are yellow."})
assert 'class="skeleton xpost shot" data-post="33333"' in out and "background-image:url(data:image/jpeg;base64," in out and "aspect-ratio:760 / 400" in out
assert out.count("sk-avatar") == 1 and 'style="background-image' in out and "margin-top:18px" in out
assert ps.dress(html, P(tmp / "none", ""), {}) == html
# a quote slide whose quote is from a post shows that post, whole, in its left pane (user, 2026-12-20: "you need to show
# the X post image or simulation exactly and then have the quote large on the right -- I shouldn't have to find it copy
# it and upload that image"); a quote that is from no post keeps its empty photo spot; a photo the user adds wins (CSS)
qs = lambda sid, q: (f'<section id="{sid}" data-kind="slide"><div class="quote-split"><div class="qs-media"><div class="photo-spot"></div></div>'
                     f'<figure class="qs-quote"><blockquote data-at="Thank you">{q}</blockquote><figcaption>— Elon Musk, post on X, December 2026</figcaption></figure></div></section>')
qh = qs("s30", "Thank you to the European Union member countries who <em>voted overwhelmingly</em> to approve Tesla supervised FSD") \
    + qs("s31", "We will build a city on Mars before the decade ends, and nobody believes it")
qo = ps.dress(qh, proj, {})
# (this post is taller than its pane: it is shown at the pane's full width from its top, user 2026-12-21)
assert 'class="quote-split has-post tall-post"' in qo and qo.count("has-post") == 2 and 'class="photo-spot has-post" data-post="11111"' in qo
assert '<div class="post-fill tall"><img alt="" width="880" height="953" src="data:image/jpeg;base64,' in qo, qo[:600]
assert ".photo-spot > .post-fill.tall > img { width: 100%;" in (ROOT / "static/explainer/design.css").read_text()
assert qo.split('id="s31"')[1].count("post-fill") == 0 and '<div class="photo-spot"></div>' in qo.split('id="s31"')[1]
assert ps.dress(qo, proj, {}) == qo, "dressed once"
assert ps.quote_post(st, "Probably approved in the UK by then") == "22222" and ps.quote_post(st, "approved by then") is None
# the picture is the post's own card: the page's loading outline under it is cut off
from PIL import ImageDraw as _ID
_im = Image.new("RGB", (1200, 1000), "#000000"); _ID.Draw(_im).rectangle([0, 0, 1199, 699], fill="#15202b"); _ID.Draw(_im).rectangle([200, 760, 900, 790], fill="#1c2732")
_f = tmp / "embed.png"; _im.save(_f)
assert 700 <= ps.card_bottom(_f) <= 706, ps.card_bottom(_f)
assert ps.MAX_POSTS >= 30, "a weekly script links about 27 posts"
# 🚀 with a build the drawings, the b-roll, the posts' pictures, the animation and the 3D models are made by the
# app itself (user, 2026-12-21); the page only sends the switch (see test_auto_media.py for the server's part)
tpl = (ROOT / "templates/index.html").read_text()
for need in ("Object.assign({ auto_media: _xvAutoMediaOn(), voiceover: audio,", "_xvPost(_xvApi('/extend'), { auto_media: _xvAutoMediaOn() })",
             "_xvPost(_xvApi('/regenerate'), { auto_media: _xvAutoMediaOn(), start: start,", 'id="xvAutoMediaOn"',
             "function _xvAutoMediaOn() { return true; }"):
    assert need in tpl, need
assert "_xvAutoMedia()" not in tpl, "the page starts no paid run itself: the server does, once"
# 📸 the posts are read once a video when the dialog shows it, also when its script asks for the subscribe itself
# (user, 2026-12-20: "I still don't see the image of the X post showing up next to this quote")
gui = (ROOT / "web_gui.py").read_text()
for need in ('proj.data["posts_read"] = time.time()', 'if auto and (p.data.get("posts_read")', '"started": False', "auto = bool(data.get(\"auto\"))"):
    assert need in gui, need
for need in ("async function _xvPostsMaybe()", "_xvPost(_xvApi('/post-videos'), { auto: true })", "_xvPostsMaybe();"):
    assert need in tpl, need
css = (ROOT / "static/explainer/design.css").read_text()
assert ".photo-spot.has-photo > .post-fill { display: none; }" in css and ".quote-split.has-post .qs-media" in css
# a 3D page that is a post carries the screenshot
sc = ps.dress_scenes([{"id": "s20", "spec": {"objects": [{"kind": "sheet", "text": "Elon's post | voted overwhelmingly to approve Tesla supervised FSD in Europe", "label": "Elon's post"},
                                                          {"kind": "sheet", "text": "Supporting analyses | the evidence", "label": ""}]}}], proj, {})
ob = sc[0]["spec"]["objects"]
assert ob[0]["shot"].startswith("data:image/jpeg") and abs(ob[0]["shot_aspect"] - 1200 / 1300) < 0.01 and "shot" not in ob[1]
xvs = (ROOT / "explainer_video.py").read_text(); s3 = (ROOT / "static/explainer/scene3d.js").read_text()
css = (ROOT / "static/explainer/design.css").read_text(); gui = (ROOT / "web_gui.py").read_text()
assert "_pshots.dress(out[\"html\"]" in xvs and "_pshots.dress_scenes(" in xvs and '"said": said_by' in xvs and "if (o.shot) {" in s3
assert "_xps.capture(proj" in gui and ".skeleton.xpost.shot" in css and "_X_POST_SAID_RE" in xvs
# the real X logo (its outline), on the 3D post card and the slide post card
assert "M18.901 1.153h3.68" in s3 and "M18.901%201.153h3.68" in css and "gx.moveTo(CW - M - 70, 92)" not in s3
# 👥 a group of people is asked for as people, never as "one object, no people"
for name, grp in (("a small group of three engineers in black work jackets", True), ("a team of Tesla engineers", True),
                  ("three regulators at a desk", True), ("a stack of three boxes", False), ("a row of parked cars", False),
                  ("two robots", False), ("a software engineer in a green sweater", False)):
    assert m3.is_group(name) is grp, name
rp = m3.reference_prompt("a small group of three engineers in black work jackets")
assert "people standing close together" in rp and "Only this one object" not in rp
# 🚗 inside a Tesla the main screen shows the self-driving view
cast = []
inside = {"shot": "wide", "draw": "Inside the Tesla Model Y, the kid in the back seat looks at the dashboard.", "who": ""}
assert td.TESLA_SCREEN in td.shot_prompt(inside, cast, False) and td.TESLA_SCREEN not in td.shot_prompt({**inside, "draw": "A Tesla Model Y parked on a street."}, cast, False)
# ✏️ chalk: faster, rough and grainy; 3D captions with no frame; glassier corner graphics; request bars on top
ed = (ROOT / "static/explainer/edit.js").read_text(); rt = (ROOT / "static/explainer/runtime.js").read_text()
sty = (ROOT / "explainer_styles.py").read_text(); tpl = (ROOT / "templates/index.html").read_text()
assert "chalk: 0.34," in rt and "'Q' + cx.toFixed(1)" in ed and "Math.sin(f * 13" not in ed and "stroke-width: 12;" in css and "feTurbulence" in ed and "feDisplacementMap" in ed and "chalk-grain-" in ed
assert "#s3d-labels .s3d-pill { position: absolute; left: 0; top: 0; padding: 4px 8px; background: none; border: 0;" in sty
assert "background: #f7f3ea; border: 2px solid #d3c9b5" not in sty and "body.glass3d #s3d-gfx .gfx" in sty and "blur(9px) saturate(1.5) brightness(0.62)" in sty
# 𝕏 a phone about Elon's posts shows the X logo and his name; the AI model's balls are grey
assert "function xScreen(o)" in s3 and "mode === 'x'" in s3 and "'x: ' + (/\\b(elon|musk)/i.test(what) ? 'Elon Musk' : '')" in s3
assert "color: srgb(0x4f5967), roughness: 0.55" in s3
assert "The post is the LARGEST group on its slide" in xvs and "box-shadow: 0 27px 0 -3px #536373" in css
# the drawn post card's profile circle carries the person's own photo when the video has one
(proj.dir / "working").mkdir(exist_ok=True)
Image.new("RGB", (700, 816), "#888").save(proj.dir / "working" / "elon.jpg", "JPEG")
proj.data["photos"] = {"s09:0": {"file": "working/elon.jpg", "name": "Elon_Musk_Royal_Society.webp"}}
assert ps.avatar(proj, "Elon's post | something").startswith("data:image/jpeg") and ps.avatar(proj, "Sam's post") == ""
_none = P(tmp / "noshots", ""); (_none.dir / "working").mkdir(exist_ok=True)
Image.new("RGB", (300, 300), "#888").save(_none.dir / "working" / "elon.jpg", "JPEG"); _none.data["photos"] = dict(proj.data["photos"])
_sc = ps.dress_scenes([{"id": "s1", "spec": {"objects": [{"kind": "sheet", "text": "Elon's post | a line", "label": ""}]}}], _none, {})
assert _sc[0]["spec"]["objects"][0].get("avatar", "").startswith("data:image/jpeg") and "if (o.avatar) {" in s3
# 🎈 slide and 2D entrances ease with a little bounce; 🚗 a car in a Tesla video is a Tesla (cartoon and b-roll)
assert "bounce: function (p)" in rt and "pb = E.bounce(r)" in rt
_car = {"shot": "wide", "draw": "A rainy street and a white electric car parked at the curb.", "who": "", "said": "It steers itself.", "tesla": True}
assert "Tesla Model Y" in td.tesla_car(_car) and td.tesla_car({**_car, "tesla": False}) == "" and td.tesla_car({**_car, "draw": "A Tesla Cybercab at the curb."}) == ""
assert td.shot_key(_car, []) != td.shot_key({**_car, "tesla": False}, []) and "The car in this picture is a Tesla Model Y" in td.shot_prompt(_car, [], False)
assert td.TESLA_SCREEN in td.shot_prompt({**_car, "draw": "Inside the white electric car at night, seen from the back seat."}, [], False)
import explainer_broll as xb
assert "looks exactly like the real one" in xb.grok_prompt("A red Tesla Model Y parked alone by a river") and "looks exactly" not in xb.grok_prompt("A red bicycle by a river")
assert "padding: 46px 52px 44px;" in css and "padding: 26px 32px 30px;" in sty
# 🗓 Clips: "Last week", the default for a weekly episode
assert "[7, 'Last week']" in tpl and xi.WEEK_DAYS == 7 and "_xi.WEEK_DAYS if _elon_weekly.wants_weekly(" in gui
# One page, one post: a page that names its author shows only that author's posts, and a page with no words of its
# own keeps its picture through scenes that follow each other in one place (the creator, 2026-12-23)
import explainer_postshots as _ps1
class _P1:
    dir = Path("/nonexistent"); data = {}
_store1 = {"1": {"file": "a.png", "name": "Sam E", "handle": "SamE1311025", "text": "sell Grok Bot posts this week episode", "h": 10, "w": 10},
           "2": {"file": "b.png", "name": "Elon Musk", "handle": "elonmusk", "text": "All Teslas made in the last years can do this", "h": 10, "w": 10},
           "3": {"file": "c.png", "name": "Elon Musk", "handle": "elonmusk", "text": "Grok Bot usage limits break even revenue", "h": 10, "w": 10}}
_orig1 = (_ps1.shots, _ps1.uri, _ps1._size, _ps1.card_bottom, _ps1.avatar)
_ps1.shots = lambda project: _store1; _ps1.uri = lambda project, sid, *a, **k: "uri:" + sid; _ps1._size = lambda *a, **k: (100, 100)
_ps1.card_bottom = lambda path: 10; _ps1.avatar = lambda *a, **k: ""
try:
    _page = lambda: {"kind": "sheet", "key": "post", "text": "Elon Musk's post", "label": ""}
    _sc1 = [{"id": "a", "place": "week", "t0": 0, "t1": 2, "objects": [_page()]}, {"id": "b", "place": "week", "t0": 2, "t1": 4, "objects": [_page()]},
            {"id": "c", "place": "week", "t0": 4, "t1": 6, "objects": [_page()]}, {"id": "d", "place": "week", "t0": 60, "t1": 66, "objects": [_page()]}]
    _said1 = {"a": "All Teslas made in the last five years can do this", "b": "sell Grok Bot posts this week episode", "c": "Grok Bot usage limits break even revenue", "d": "Grok Bot usage limits break even revenue"}
    _got1 = [sc["objects"][0].get("shot") for sc in _ps1.dress_scenes(_sc1, _P1(), _said1)]
    assert _got1 == ["uri:2", "uri:2", "uri:2", "uri:3"], _got1          # (never Sam E's post on "Elon Musk's post"; d is a minute later: its own)
finally:
    _ps1.shots, _ps1.uri, _ps1._size, _ps1.card_bottom, _ps1.avatar = _orig1

# 🏷️ the post a commentary scene is about, in its corner (the creator, 2026-12-23)
_src_v = (ROOT / "explainer_video.py").read_text(encoding="utf-8"); _rt_v = (ROOT / "static/explainer/runtime.js").read_text(encoding="utf-8")
assert "def post_tags(project, compiled: dict, all_: bool = False) -> list:" in (ROOT / "explainer_postshots.py").read_text(encoding="utf-8")
assert '"post_tags": post_tags or [],' in _src_v and "function placePostTag(t)" in _rt_v and "CFG.post_tags" in _rt_v
assert "#xv-ptag {" in (ROOT / "explainer_styles.py").read_text(encoding="utf-8")
# (the preview builds its page by its own route: it must carry the same added parts as the renders' page)
_gui_v = (ROOT / "web_gui.py").read_text(encoding="utf-8")
assert "**_xv.page_extras(p, comp, _s3d_preview)," in _gui_v and "scenes3d=s3d_list, **extras," in _src_v and "def page_extras(" in _src_v

print("PASS  the real post wherever a post is shown (screenshots of the linked and answered posts on slide cards and 3D pages), the X logo, people groups, Tesla screens, chalk, frameless 3D captions, glass graphics, Last week")

# 🏷️ the user's corner for a scene's post tag (2026-12-23)
import explainer_postshots as _ps2
class _P2:
    import threading as _th
    lock = _th.Lock(); data = {}
    def save(self): pass
_p2 = _P2()
assert _ps2.set_tag_spot(_p2, "s31", "bl") == {"s31": "bl"} and _ps2.set_tag_spot(_p2, "s32", "off")["s32"] == "off"
assert _ps2.set_tag_spot(_p2, "s31", "auto") == {"s32": "off"} and _ps2.tag_spots({"post_tag_spots": {"a": "zz", "b": "tr"}}) == {"b": "tr"}
_tp = (ROOT / "templates/index.html").read_text(encoding="utf-8"); _gp = (ROOT / "web_gui.py").read_text(encoding="utf-8"); _rp = (ROOT / "static/explainer/runtime.js").read_text(encoding="utf-8")
assert "function _xvPostTagCell(m, running)" in _tp and "_xvPostTagCell(m, running), " in _tp and "JSON.stringify([s.post_tag_spots," in _tp
assert 'if "post_tag" in data:' in _gp and 'out["post_tag_spots"] = _spots' in _gp and "{ tr: 0, tl: 1, br: 2, bl: 3 }[p.corner]" in _rp
print("PASS  the post tag's corner can be picked for each scene")

assert _ps2.service_scene("Christian and I have spent more than forty years, between us, working at some of the largest software companies in the world. We don't have all the answers.")
assert _ps2.service_scene("If this is useful, please subscribe.") and not _ps2.service_scene("Dan O'Dowd is a software executive who paid for ad campaigns against Tesla's Full Self-Driving.")
print("PASS  a service message scene carries no post tag")

# Never the wrong post: words read out in quote marks must be in the post picked, or the scene gets none (user,
# 2026-12-23: "Jesse Peltan's post" showed an X Freeze post, because the script had more posts than were looked at).
_ws = {"1": {"file": "a.png", "name": "X Freeze", "handle": "XFreeze", "text": "Elon Musk warned about the coming electricity crunch years ago", "how": "quote", "of": "2", "note": "Elon shared a post from the account X Freeze about electricity"},
       "3": {"file": "c.png", "name": "Elon Musk", "handle": "elonmusk", "text": "Training on your data in the case of Grok Bot actually just means", "how": "own", "of": "", "note": "What does train on the data mean for a Grok Bot user"}}
assert ps.pick(_ws, 'On Monday, Elon shared a post from Jesse Peltan about electricity, who wrote: "1 joule of electricity replaces ~8 joules of gas. You could power every Cybercab entirely on diesel gens."', "Jesse Peltan's post") is None
assert ps.pick(_ws, 'Elon shared a post from the account X Freeze, who wrote: "Elon Musk warned about the coming electricity crunch years ago."', "X Freeze post") == "1"
assert ps.pick(_ws, 'What does "train on the data" mean for a Grok Bot user? Elon posted about it.', "Elon Musk's post") == "3"
assert ps.MAX_POSTS >= 120, "a weekly script with posts added later links more than fifty posts"
print("ok: a scene never shows a post whose words are not the ones read out")
