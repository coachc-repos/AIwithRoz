"""✂️ Posts and article excerpts, 2026-12-18 (the user: "for things like tweets ... grab that tweet, screenshot it
for me", "take a screenshot of an article and clip some of the screenshots from that article"):
a post's picture is a screenshot of X's public embed (stubbed here: no network) or the drawn dark card; a post
shows sharp on black; an article shows as excerpt strips cut out of the page over the page blurred and dark."""
import json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
import explainer_video as xv, explainer_articles as xa, explainer_scenes3d as s3d
from PIL import Image, ImageDraw

tpl = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
rt = (ROOT / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
gui = (ROOT / "web_gui.py").read_text(encoding="utf-8")
URL = "https://x.com/adaexample/status/1234567890123456789"
TEXT = "Naturally unattended LLM use will be several magnitudes more than me prompting actively over a normal work day."
SYND = json.dumps({"text": TEXT, "created_at": "2026-05-08T04:32:00.000Z", "favorite_count": 284, "conversation_count": 22,
                   "user": {"name": "Ada Example", "screen_name": "adaexample", "is_blue_verified": True,
                            "profile_image_url_https": "https://pbs.twimg.com/profile_images/1/a_normal.jpg"}})
OEMBED = json.dumps({"html": f'<blockquote><p lang="en">{TEXT}</p></blockquote>', "author_name": "Ada Example",
                     "author_url": "https://x.com/adaexample"})


def fetcher(table):
    calls = []

    def fetch(url):
        calls.append(url)
        for needle, reply in table:
            if needle in url:
                return reply
        raise OSError("no route")
    return calls, fetch


# ---- 1. the post's data: more of it is kept, and a bare 403 from the syndication host goes on to oEmbed
got = xa._parse_syndication(200, SYND)["post"]
assert got["verified"] and got["likes"] == 284 and got["replies"] == 22 and got["avatar"].endswith("a_200x200.jpg")
assert xa._post_when(got) == "4:32 AM · May 8, 2026" and xa._count(28400) == "28.4K" and xa._count(0) == ""
calls, fetch = fetcher([("tweet-result", (403, '{"error":"Forbidden."}')), ("oembed", (200, OEMBED))])
out = xa.capture_url(URL, tmp / "refused.png", fetch=fetch)
assert out["ok"] and out["shot"] == "card" and len(calls) == 2 and out["post"]["name"] == "Ada Example", out
calls, fetch = fetcher([("tweet-result", (403, "")), ("oembed", (403, ""))])
assert xa.capture_url(URL, tmp / "private.png", fetch=fetch)["reason"] == "private"

# ---- 2. the drawn card follows X's dark layout, with the next reply's stand-in fading out under it
calls, fetch = fetcher([("tweet-result", (200, SYND))])
card = xa.capture_url(URL, tmp / "card.png", fetch=fetch)
assert card["ok"] and card["shot"] == "card" and len(calls) == 1, "a test's fetch never reaches Chrome or the avatar host"
im = Image.open(tmp / "card.png").convert("RGB")
assert im.size == (card["width"], card["height"]) and im.size[0] == xa.POST_W
assert im.getpixel((600, 20)) == xa.POST_CARD and im.getpixel((5, 5)) == xa.POST_BG
assert max(im.getpixel((300, im.size[1] - 3))) <= 3, "what follows the post has faded to the field at the bottom"
tail_top = im.size[1] - int(xa.POST_TAIL * 0.8)
assert any(max(im.getpixel((x, tail_top + 30))) > 20 for x in range(40, 600, 4)), "the reply's grey bars show under the post"
ids = xa.phrase_line_ids(card["lines"], "several magnitudes more")
assert ids and all(0 < ln["y"] < 1 and ln["y"] + ln["h"] < 1 - xa.POST_TAIL / im.size[1] for ln in card["lines"])
ln = next(l for l in card["lines"] if l["id"] == ids[0])
part = xa.phrase_part(ln, "several magnitudes more")
assert part["x"] >= ln["x"] and part["w"] < ln["w"] and part["x"] + part["w"] <= ln["x"] + ln["w"] + 1e-6
assert xa.phrase_part(ln, "words that are not there") == ln

# ---- 3. the screenshot of X's own embed: cut to the card, checked against the post's words, the stand-in added


def shooter(sid, dest):
    assert sid == "1234567890123456789"
    page = Image.new("RGB", (1200, 4800), (0, 0, 0))
    ImageDraw.Draw(page).rounded_rectangle((0, 0, 1099, 699), radius=24, fill=(21, 32, 43), outline=(56, 68, 77), width=2)
    page.save(dest)
    return True


seen = {"lines": [{"id": "l0", "text": "Ada Example @ X", "x": 0.1, "y": 0.05, "w": 0.3, "h": 0.05},
                  {"id": "l1", "text": "Naturally unattended LLM use will be several magnitudes more", "x": 0.03, "y": 0.2, "w": 0.9, "h": 0.06},
                  {"id": "l2", "text": "than me prompting actively over a normal work day.", "x": 0.03, "y": 0.3, "w": 0.8, "h": 0.06},
                  {"id": "l3", "text": "Read 22 replies", "x": 0.3, "y": 0.9, "w": 0.3, "h": 0.05}]}
calls, fetch = fetcher([("tweet-result", (200, SYND))])
shot = xa.capture_url(URL, tmp / "shot.png", fetch=fetch, shooter=shooter, reader=lambda path: seen)
assert shot["ok"] and shot["shot"] == "embed", shot
card_h = round(700 * 1200 / 1100)
assert shot["width"] == 1200 and abs(shot["height"] - (card_h + xa.POST_TAIL)) <= 2
assert [l["id"] for l in shot["lines"]] == ["l1", "l2"], "only the post's own words are lines (not the name or the buttons)"
assert abs(shot["lines"][0]["y"] - 0.2 * card_h / shot["height"]) < 0.002, "the lines moved with the picture's new height"
assert xa.embed_url("77").startswith("https://platform.twitter.com/embed/Tweet.html?id=77&theme=dark")
# no card on the page (X did not serve it there), or other words on it: the drawn card, and nothing is worked around
blank = lambda sid, dest: (Image.new("RGB", (1200, 4800), (0, 0, 0)).save(dest), True)[1]
calls, fetch = fetcher([("tweet-result", (200, SYND))])
assert xa.capture_url(URL, tmp / "blank.png", fetch=fetch, shooter=blank, reader=lambda p: seen)["shot"] == "card"
other = {"lines": [{"id": "l0", "text": "Something went wrong here today", "x": 0.1, "y": 0.1, "w": 0.5, "h": 0.05}]}
calls, fetch = fetcher([("tweet-result", (200, SYND))])
assert xa.capture_url(URL, tmp / "other.png", fetch=fetch, shooter=shooter, reader=lambda p: other)["shot"] == "card"
src = (ROOT / "explainer_articles.py").read_text(encoding="utf-8")
assert "user-agent=" not in src.lower() and "cookie" not in src.lower().replace("no key, no cookie", ""), "no disguise, no session"

# ---- 4. a project: a new page is shown as excerpts, a new post on black, one saved before as the sheet
p = xv.ensure_sample_project(tmp, "Excerpts")
c = p.compile()
slides = [m for m in c["slides"] if m["t1"] - m["t0"] >= 5][:3]
assert len(slides) == 3
(p.dir / "articles").mkdir(exist_ok=True)


def page_png(path):
    W, H = 1100, 1500
    im = Image.new("RGB", (W, H), (250, 249, 245))
    d = ImageDraw.Draw(im)
    body = xa._load_font(27)
    lines, y, n = [], 230, 0
    for para in range(5):
        for row in range(3):
            text = f"Paragraph {para} line {row} of the page says something plain about the subject here"
            d.text((70, y), text, fill=(28, 30, 36), font=body)
            box = d.textbbox((70, y), text, font=body)
            lines.append({"id": f"l{n}", "text": text, "x": round(box[0] / W, 4), "y": round(box[1] / H, 4),
                          "w": round((box[2] - box[0]) / W, 4), "h": round((box[3] - box[1]) / H, 4)})
            n += 1
            y += 40
        y += 34
    im.save(path)
    return W, H, lines


W, H, lines = page_png(p.dir / "articles" / "aaa.png")
art = xa._record(p, aid="aaa", name="aaa.png", label="page", source="upload", url="", width=W, height=H, lines=lines)
assert art["style"] == "clips"
xa.assign_article(p, "aaa", slides[0]["id"], c["slides"])
xa.set_chosen(p, "aaa", ["l3", "l4", "l7", "l14"])
card = xa.render_proof_card(got, p.dir / "articles" / "bbb.png")
xa._mark_key_lines(card["lines"], "several magnitudes more")
post = xa._record(p, aid="bbb", name="bbb.png", label="post", source="x", url=URL, width=card["width"], height=card["height"],
                  lines=card["lines"], key_phrase_text="several magnitudes more", post={**got, "id": "1"})
assert post["style"] == "post"
xa.assign_article(p, "bbb", slides[1]["id"], c["slides"])
xa.set_chosen(p, "bbb", xa.phrase_line_ids(card["lines"], "several magnitudes more"))
assert xa.style_of({}) == "sheet" and xa.style_of({"style": "nonsense"}) == "sheet"
try:
    xa.set_article_style(p, "aaa", "nonsense")
    raise SystemExit("an unknown style was taken")
except xa.ArticleError:
    pass
pub = {a["id"]: a["style"] for a in xa.public_articles(p, c["slides"])}
assert pub["aaa"] == "clips" and pub["bbb"] == "post" and all(v == "sheet" for k, v in pub.items() if k not in ("aaa", "bbb"))

# ---- 5. the strips: neighbouring chosen lines share one, with a little of their paragraph; at most three
p._compiled = None
c = p.compile()
arts, _em = xa.page_layers(p, c)
a, b = {x["id"]: x for x in arts}["aaa"], {x["id"]: x for x in arts}["bbb"]
assert a["style"] == "clips" and a["free"] and a["back"].startswith("data:image/jpeg") and (p.dir / "articles" / "aaa.back.jpg").is_file()
strips = a["strips"]
assert len(strips) == 3 and [[l["id"] for l in s["lines"]] for s in strips] == [["l3", "l4"], ["l7"], ["l14"]], strips
assert [len(s["ctx"]) for s in strips] == [1, 2, 2], "the rest of each paragraph comes along, greyed"
assert all(s["bg"] == "#faf9f5" and s["dark"] is False for s in strips) and strips[0]["t"] <= strips[1]["t"] <= strips[2]["t"]
for s in strips:
    for l in s["lines"] + s["ctx"]:
        assert s["x"] <= l["x"] and l["x"] + l["w"] <= s["x"] + s["w"] and s["y"] <= l["y"] and l["y"] + l["h"] <= s["y"] + s["h"]
many = xa.clip_strips(lines, [{"id": f"l{i}", "t": float(i), **{k: lines[i][k] for k in "xywh"}} for i in (0, 3, 6, 9, 12)])
assert len(many) == xa.STRIP_MAX and many[0]["t"] == 0.0
assert xa.clip_strips(lines, []) == []
assert b["style"] == "post" and b["free"] and "strips" not in b and b["lines"] and b["lines"][0]["w"] < card["lines"][2]["w"]
# nothing chosen: the whole page as before; in a 📐 Arrange spot: whole, in its spot
xa.set_chosen(p, "aaa", [])
p._compiled = None
assert "style" not in {x["id"]: x for x in xa.page_layers(p, p.compile())[0]}["aaa"]
xa.set_chosen(p, "aaa", ["l3", "l4", "l7", "l14"])
xa.set_article_spot(p, "aaa", "right-half")
p._compiled = None
spot = {x["id"]: x for x in xa.page_layers(p, p.compile())[0]}["aaa"]
assert spot["box"] and "style" not in spot
xa.set_article_spot(p, "aaa", "")
# the switch: back to the sheet, and to excerpts again
assert xa.set_article_style(p, "aaa", "sheet")["style"] == "sheet"
p._compiled = None
assert "style" not in {x["id"]: x for x in xa.page_layers(p, p.compile())[0]}["aaa"]
xa.set_article_style(p, "aaa", "clips")

# ---- 6. beside a 3D scene they stay flat in front (the sheet stands in the scene as a thing)
scene = [{"id": slides[0]["id"], "t0": slides[0]["t0"], "t1": slides[0]["t1"], "objects": []}]
sc, flat = s3d.stand_articles(scene, [a], True)
assert flat[0].get("free") and not flat[0].get("in3d") and not sc[0]["objects"]
sc, stood = s3d.stand_articles(scene, [{k: v for k, v in a.items() if k not in ("style", "free", "strips", "back")}], True)
assert stood[0].get("in3d") and sc[0]["objects"]

# ---- 7. the page: the excerpt script only where it is needed, drawn in place of the sheet
p._compiled = None
c = p.compile()
page = xv.write_page(p, c, "render", "excerpts.html")
html = page.read_text(encoding="utf-8")
assert "window.XVExcerpts" in html and "window.XVExcerpts.place(a, t, artRoot)" in rt and "if (a.style && !B)" in rt
plain = xv.page_html(c, mode="render", articles=[{k: v for k, v in a.items() if k not in ("style", "free", "strips", "back")}])
assert "window.XVExcerpts = " not in plain
assert "xvArticleStyle(" in tpl and "Excerpts cut out of the page" in tpl and "Post on black" in tpl and "a.lines.length, a.style]" in tpl
assert 'action == "style"' in gui and "_xa.set_article_style(" in gui
con = ROOT.parent / "scriptcraft-app-v3-container"

t_clip = strips[1]["t"] + 1.6
t_post = b["lines"][0]["t"] + 1.4
shots = xv.render_stills(page, [t_clip, t_post], 1.0)
frames = [Image.open(s).convert("RGB") if not isinstance(s, (bytes, bytearray)) else Image.open(__import__("io").BytesIO(s)).convert("RGB") for s in shots]
f = frames[0]
assert f.size == (1920, 1080)
lay_y = lambda px: sum(px) / 3
# the lit strip is paper white in the middle band; the page behind is dark at the edges
col = [lay_y(f.getpixel((960, y))) for y in range(100, 980, 4)]
assert max(col) > 225, "the lit strip is sharp and bright"
assert lay_y(f.getpixel((60, 540))) < 70 and lay_y(f.getpixel((1860, 300))) < 70, "the page behind is dark"
gold = sum(1 for x in range(330, 1590, 6) for y in range(100, 980, 6)
           if (lambda q: q[0] > 200 and 150 < q[1] < 235 and q[2] < 190 and q[0] - q[2] > 50)(f.getpixel((x, y))))
assert gold > 40, f"the spoken line is highlighted ({gold})"
g = frames[1]
assert max(g.getpixel((40, 40))) < 8 and max(g.getpixel((1880, 1000))) < 8, "a post lies on a black field"
assert any(g.getpixel((x, y)) == xa.POST_CARD or sum(abs(u - v) for u, v in zip(g.getpixel((x, y)), xa.POST_CARD)) < 12
           for x in range(500, 1400, 20) for y in range(120, 500, 20)), "the post's own card is in the middle"
warm = sum(1 for x in range(380, 1540, 5) for y in range(60, 1000, 5)
           if (lambda q: q[0] > 90 and q[0] - q[2] > 35 and q[1] > q[2])(g.getpixel((x, y))))
assert warm > 30, f"the cited words are highlighted on the post ({warm})"
print("PASS test_edit_cutouts")
