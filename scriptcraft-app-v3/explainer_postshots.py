"""📸 The real post, wherever a post is shown.

The user, 2026-12-19, with a screenshot of one of Elon's posts in X's dark look: "I want any representation of
the posts to look like this graphically and be the full actual screenshot of the post if you can get it."

A script links its posts on X. For each one, and for the post it replied to or quoted, the app keeps a real
screenshot (X's public embed page, the same picture the Articles tab makes; a drawn dark card when X shows
none). Then every stand-in for a post shows that picture:

  - a 3D page that is a post (the "sheet" of a 3D scene) carries the screenshot in place of the drawn card;
  - a placeholder post card on a slide (.skeleton.xpost) is the screenshot.

No paid call. It needs Chrome (the cloud app has none: the drawn stand-ins stay there). Which screenshot
belongs where is read from the words: the narration of the scene, the words on the card or the sheet, and the
narration that follows the post's link in the script.
"""
from __future__ import annotations

import base64
import io
import re
from pathlib import Path
from typing import Callable, Optional

DIR = "posts"
KEY = "post_shots"
MAX_POSTS = 160             # posts of the script that are looked at (a weekly script, and the posts added later)
MAX_SHOTS = 320             # screenshots kept for one video
CARD_W = 760                # a slide card's picture, in pixels
CARD_TOP = 400              # ... and how much of the post's height it shows (its head: the card stays small)
CARD_GROW_MIN = 60          # a post this much taller than the card's head may show more of itself on its slide
CARD_FULL_MAX = 1250        # ... up to this many pixels of its height (at CARD_W)
SHEET_W = 1000              # a 3D page's picture
NOTE_WORDS = 34             # narration words after a post's link that say what the post is about

_STOP = frozenset("the a an and or but of in on at to for from by with as is are was were be been it its this that "
                  "these those he she they we you i his her their our your not no so if then than there here what "
                  "when which who how why will would can could should has have had do does did just also more most "
                  "very into about over after before said says say post posts posted tweet reply replied".split())
_OTHER_RE = re.compile(r"\b(?:asks?|asked|wrote|writes|quoted|quotes|buyer|owner|user|driver|customer|fan|follower|"
                       r"someone|somebody|account|replied to|answered|answers|in reply)\b", re.I)
_OWN_RE = re.compile(r"\b(?:elon|musk)(?:'s|’s)?\s+(?:own\s+)?(?:post|tweet|reply|answer)\b|\bhis (?:post|reply|answer)\b", re.I)


def _keys(text: str) -> set:
    return {w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if len(w) > 2 and w not in _STOP}


_SAID_QUOTE_RE = re.compile(r'[“"]([^“”"]{6,})[”"]')


def _stems(text: str) -> set:
    """The words of a text, cut to their first five letters ("training" and "train" are one word)."""
    return {w[:5] for w in _keys(text)}


def shots(project) -> dict:
    """{status id: {file, w, h, name, handle, text, how: own|reply|quote, of, note}} with a picture on disk."""
    out = {}
    for sid, rec in (project.data.get(KEY) or {}).items():
        if isinstance(rec, dict) and rec.get("file") and (Path(project.dir) / rec["file"]).is_file():
            out[str(sid)] = rec
    return out


def stamp(project) -> list:
    """What the page depends on (the compile's cache key)."""
    return sorted((sid, rec.get("file"), rec.get("h")) for sid, rec in shots(project).items())


def capture(project, *, cancel=None, status: Callable = lambda *a, **k: None, log: Callable = lambda *a, **k: None,
            reader: Optional[Callable] = None, capturer: Optional[Callable] = None) -> dict:
    """Keep a screenshot of every post the script links and of the post each one answers or quotes.
    `reader(ids) -> {id: embed page}` and `capturer(url, dest) -> {ok, post, width, height}` are for tests.
    Returns {"posts", "made", "have"}."""
    import explainer_articles as xa
    import explainer_postvideos as xpv
    script = project.read("script.txt") or ""
    posts = xpv.script_posts(script)[:MAX_POSTS]
    store = dict(shots(project))
    if not posts:
        return {"posts": 0, "made": 0, "have": len(store)}
    try:
        pages = (reader or xpv.read_embeds)([p["id"] for p in posts])
    except Exception as e:  # noqa: BLE001 - the posts themselves are still pictured
        log(f"📸 The posts' pages were not read ({str(e)[:120]}): only the linked posts are pictured")
        pages = {}
    want = []
    for p in posts:
        note = xpv.near_words(script, p["pos"], NOTE_WORDS)
        want.append({"id": p["id"], "url": p["url"], "how": "own", "of": "", "note": note})
        for r in (xpv.parse_embed(p["id"], pages.get(p["id"])) or {}).get("refs") or []:
            if r.get("id") and r.get("url"):
                want.append({"id": str(r["id"]), "url": r["url"], "how": r.get("how") or "reply", "of": p["id"], "note": note})
    # (a post the Articles tab holds already is that same picture: no second screenshot)
    held = {}
    for item in xa._items(project):
        pid = str((item.get("post") or {}).get("id") or "")
        path = Path(project.dir) / "articles" / Path(item.get("file") or "").name
        if item.get("source") == "x" and pid and path.is_file():
            held[pid] = (item, path)
    made, seen = 0, set()
    for k, w in enumerate(want):
        if cancel is not None and cancel.is_set():
            break
        sid = w["id"]
        if sid in seen or len(store) >= MAX_SHOTS and sid not in store:
            continue
        seen.add(sid)
        if sid in store:
            store[sid] = {**store[sid], "how": store[sid].get("how") or w["how"], "of": store[sid].get("of") or w["of"],
                          "note": w["note"] or store[sid].get("note") or ""}
            continue
        status(message=f"📸 The post's screenshot ({k + 1} of {len(want)})…", progress=0.1 + 0.85 * k / max(1, len(want)))
        if sid in held:
            item, path = held[sid]
            post = item.get("post") or {}
            store[sid] = {"file": f"articles/{path.name}", "w": int(item.get("width") or 0), "h": int(item.get("height") or 0),
                          "name": post.get("name") or "", "handle": post.get("handle") or "",
                          "text": item.get("key_phrase") or "", **{x: w[x] for x in ("how", "of", "note")}}
            continue
        dest = Path(project.dir) / DIR / f"{sid}.png"
        try:
            got = (capturer or xa._capture_status)(w["url"], dest)
        except Exception as e:  # noqa: BLE001 - one post that cannot be had leaves the others
            got = {"ok": False, "error": str(e)[:160]}
        if not got.get("ok") or not dest.is_file():
            log(f"📸 No picture of {w['url']}: {got.get('error') or 'not captured'}")
            continue
        post = got.get("post") or {}
        store[sid] = {"file": f"{DIR}/{dest.name}", "w": int(got.get("width") or 0), "h": int(got.get("height") or 0),
                      "name": post.get("name") or "", "handle": post.get("handle") or "",
                      "text": " ".join(str(post.get("text") or got.get("text") or "").split())[:600],
                      "shot": got.get("shot") or "card", **{x: w[x] for x in ("how", "of", "note")}}
        made += 1
    with project.lock:
        project.data[KEY] = store
    project.save()
    return {"posts": len(posts), "made": made, "have": len(store)}


def known_pages(project, limit: int = MAX_SHOTS) -> list:
    """The posts on X this video already has an address for: [{url, who, text, how}]. The script links its
    posts, and the app has read the post each one answers or quotes. A demo plan is given these, so that it
    never asks the producer for a post's address the app holds (user, 2026-12-21, with "No steps for s64:
    Claude needs X (x.com): the yabbanx post ... (post URL)": "this doesn't make sense")."""
    import explainer_postvideos as xpv
    script = project.read("script.txt") or ""
    store = project.data.get(KEY) or {}
    out, seen = [], set()

    def add(sid, url, rec, note=""):
        if sid in seen or len(out) >= limit:
            return
        seen.add(sid)
        rec = rec if isinstance(rec, dict) else {}
        out.append({"url": url, "who": " ".join(x for x in (rec.get("name") or "", "@" + rec["handle"] if rec.get("handle") else "") if x),
                    "text": " ".join(str(rec.get("text") or "").split())[:220], "how": rec.get("how") or "own",
                    "note": " ".join(str(note or rec.get("note") or "").split())[:160]})

    for post in xpv.script_posts(script):
        add(post["id"], post["url"], store.get(post["id"]), xpv.near_words(script, post["pos"], NOTE_WORDS))
    for sid, rec in store.items():
        handle = re.sub(r"[^A-Za-z0-9_]", "", str((rec or {}).get("handle") or "")) if isinstance(rec, dict) else ""
        if handle and str(sid).isdigit():
            add(str(sid), f"https://x.com/{handle}/status/{sid}", rec)
    return out


def pick(store: dict, said: str, shown: str = "") -> Optional[str]:
    """The post a stand-in shows. `said`: the narration of its scene; `shown`: the words on or beside the stand-in
    (a card's caption, a sheet's title and marked line). First the post the words are about (its own words, its
    author, the narration after its link), then, of that post and the one it answers, whose it is: the other
    person's when the words speak of someone asking or being quoted, Elon's own otherwise."""
    if not store:
        return None
    want, near = _keys(said), _keys(shown)
    best, score = None, 0.0
    for sid, rec in store.items():
        own = _keys(rec.get("text")) | _keys(rec.get("name")) | _keys(rec.get("handle"))
        note = _keys(rec.get("note"))
        s = 2.0 * len(near & own) + 1.0 * len(want & own) + 1.5 * len(near & note) + 1.0 * len(want & note)
        if s > score:
            best, score = sid, s
    if best is None or score < 3.0:
        return None
    root = store[best].get("of") or best
    family = [sid for sid, rec in store.items() if sid == root or rec.get("of") == root]
    # Never the wrong post (user, 2026-12-23: scenes added later for a post the app had no picture of showed the
    # nearest-sounding post: "Jesse Peltan's post" was an X Freeze post). When the narration reads words out in
    # quote marks, one of those quotes must be in this post, the post it answers, or the narration kept with them.
    quotes = [_stems(q) for q in _SAID_QUOTE_RE.findall(str(said or ""))]
    quotes = [q for q in quotes if q]
    if quotes:
        have = set()
        for sid in set(family) | {best}:
            rec = store.get(sid) or {}
            have |= _stems(rec.get("text")) | _stems(rec.get("note"))
        if not any(len(q & have) * 2 >= len(q) for q in quotes):
            return None
    others = [sid for sid in family if sid != root]
    text = f"{shown} "
    if _OWN_RE.search(text) or not others:
        return root if root in store else best
    if _OTHER_RE.search(text):
        return max(others, key=lambda sid: len((near | want) & _keys(store[sid].get("text"))))
    return best


_URI_CACHE: dict = {}


_BOTTOM_CACHE: dict = {}


def card_bottom(path: Path) -> int:
    """The row where the post's own card ends in a screenshot of X's embed page (the page goes on below it with
    the grey outline of a reply that is still loading: not part of the post). The card is lighter than the page
    at its left edge, where the outline does not reach. The picture's height when no such edge is found."""
    key = (str(path), path.stat().st_mtime_ns)
    if key not in _BOTTOM_CACHE:
        from PIL import Image
        im = Image.open(path).convert("RGB")
        x, px, last = max(2, round(im.width * 0.03)), im.load(), -1
        for y in range(im.height):
            r, g, b = px[x, y]
            if b >= 34 and b > r + 8:                 # the card's dark blue (the page under it is black)
                last = y
        if len(_BOTTOM_CACHE) > 200:
            _BOTTOM_CACHE.clear()
        _BOTTOM_CACHE[key] = min(im.height, last + 4) if last > im.height * 0.25 else im.height
    return _BOTTOM_CACHE[key]


def uri(project, sid: str, width: int = CARD_W, top: int = 0, trim: bool = False) -> str:
    """A JPEG data URI of the screenshot, `width` wide. `top`: only its first `top` pixels of height, at that
    width (a card shows the head of a long post); 0 = whole."""
    rec = shots(project).get(str(sid))
    if not rec:
        return ""
    path = Path(project.dir) / rec["file"]
    key = (str(path), path.stat().st_mtime_ns, width, top, trim)
    if key in _URI_CACHE:
        return _URI_CACHE[key]
    from PIL import Image
    im = Image.open(path).convert("RGB")
    if trim:                                          # (only the post's own card)
        im = im.crop((0, 0, im.width, card_bottom(path)))
    if im.width != width:
        im = im.resize((width, max(2, round(im.height * width / im.width))), Image.LANCZOS)
    if top and im.height > top:
        im = im.crop((0, 0, im.width, top))
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=88)
    out = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    if len(_URI_CACHE) > 80:
        _URI_CACHE.clear()
    _URI_CACHE[key] = out
    return out


def _size(project, sid: str, width: int, top: int = 0) -> tuple:
    rec = shots(project)[str(sid)]
    w, h = max(1, int(rec.get("w") or 1)), max(1, int(rec.get("h") or 1))
    hh = round(h * width / w)
    return width, min(hh, top) if top else hh


def avatar(project, who: str) -> str:
    """The profile picture of a drawn post card with no screenshot (user, 2026-12-19: "you need a picture of elon
    or a cartoon head of Elon instead of a circle with E"): the video's own photo of that person (a picture whose
    file name holds their name), cut square from its top, as a small JPEG data URI. "" when there is none."""
    name = re.split(r"[\u2019']s\b|\|", str(who or ""), 1)[0]
    keys = [w for w in re.findall(r"[a-z]+", name.lower()) if len(w) > 2 and w not in _STOP]
    if not keys:
        return ""
    for rec in (project.data.get("photos") or {}).values():
        if not isinstance(rec, dict) or not rec.get("file"):
            continue
        label = str(rec.get("name") or "").lower()
        path = Path(project.dir) / rec["file"]
        if any(k in label for k in keys) and path.is_file():
            key = (str(path), path.stat().st_mtime_ns, "avatar")
            if key not in _URI_CACHE:
                from PIL import Image
                im = Image.open(path).convert("RGB")
                side = min(im.size)
                left = (im.width - side) // 2
                im = im.crop((left, 0, left + side, side)).resize((240, 240), Image.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=88)
                _URI_CACHE[key] = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
            return _URI_CACHE[key]
    return ""


_SEC_RE = re.compile(r'(<section\b[^>]*\bid="([^"]+)"[^>]*>)(.*?)(</section>)', re.S)
_SKEL_RE = re.compile(r'<div class="([^"]*\bskeleton\b[^"]*\bxpost\b[^"]*)"([^>]*)>((?:\s*<div class="sk-[^"]*"[^>]*>\s*</div>)*\s*)</div>')
_TAG_RE = re.compile(r"<[^>]+>")


_BQ_RE = re.compile(r"<blockquote\b[^>]*>(.*?)</blockquote>", re.S)
_SPOT_RE = re.compile(r'<div class="(photo-spot\b[^"]*)"([^>]*)>')
QUOTE_MATCH = 0.6           # share of a quote's own words that are in the post, for the post to be its source
QUOTE_W = 880               # the post's picture beside a quote
QUOTE_TALL = 780 / 884      # a post taller than the pane's own shape is "tall": shown from its top, at full width


def quote_post(store: dict, quote: str) -> Optional[str]:
    """The post a quoted line comes from: the one that holds most of the quote's own words (a quote is word for
    word). None when no post holds QUOTE_MATCH of them: a quote from an interview keeps its photo spot."""
    words = _keys(quote)
    if len(words) < 2:
        return None
    best, share = None, 0.0
    for sid, rec in store.items():
        got = len(words & _keys(rec.get("text"))) / len(words)
        if got > share:
            best, share = sid, got
    return best if share >= (QUOTE_MATCH if len(words) >= 3 else 1.0) else None      # (a two-word quote: both words)


def _quote_post(body: str, project, store: dict) -> str:
    """A quote slide whose quote is from a post shows that post, whole, in its left pane (user, 2026-12-20: "you
    need to show the X post image or simulation exactly and then have the quote large on the right -- I shouldn't
    have to find it copy it and upload that image"). The photo spot stays: a photo the user adds there wins."""
    if "quote-split" not in body or "photo-spot" not in body or "post-fill" in body:
        return body
    quote = _BQ_RE.search(body)
    got = quote_post(store, _TAG_RE.sub(" ", quote.group(1))) if quote else None
    if not got:
        return body
    rec = store[got]
    full = max(1, int(rec.get("h") or 1))
    w, h = _size(project, got, QUOTE_W)
    h = max(2, round(h * min(full, card_bottom(Path(project.dir) / rec["file"])) / full))
    # A long post (pictures, a quoted post under it) shown whole is too small to read (user, 2026-12-21: "the post
    # on the left is too long so you can't see the actual post -- it can be taller you just need to zoom into the
    # top half and make the image larger"): it fills the pane's width, the pane is the frame's height, and what
    # does not fit is cut off at the bottom.
    tall = h > w * QUOTE_TALL
    fill = (f'<div class="post-fill{" tall" if tall else ""}"><img alt="" width="{w}" height="{h}" src="{uri(project, got, QUOTE_W, trim=True)}"></div>')
    body = _SPOT_RE.sub(lambda k: f'<div class="{k.group(1)} has-post" data-post="{got}"{k.group(2)}>{fill}', body, count=1)
    return re.sub(r'class="quote-split\b', 'class="quote-split has-post' + (" tall-post" if tall else ""), body, count=1)


# 📌 A post with something beside it (the user, 2026-12-21, of a scene whose left half was the whole slide shrunk
# into a small window and whose right half was a recording of the post's page: "The left side shows a window that
# is a slide itself instead of placing the contents in the full half of the scene ... if the posts has a video in it
# it should show the video in its own window and take the post as a quote on the same scene"). The app lays these
# scenes out itself, with no Claude call:
#   - the post's own video is on the slide: the video plays in its window on one side and the post's words are the
#     large quote on the other, with who wrote it;
#   - a demo (a recording or a simulated one) is beside the post: the post's real screenshot fills the left half,
#     as large as fits (a long post from its top), and the demo has the right half.
# What Claude drew for the slide is not shown then: the post and its media are the scene.
POST_VIDEO_PLACE = "left"           # where the post's own video goes when the app puts it on the slide
_LEFT_PLACES = ("left", "left-half", "left-panel", "left-tall", "left-small", "left-upper", "left-lower", "upper-left", "middle-left", "lower-left")
_POST_ID_RE = re.compile(r'data-post="(\d+)"')
_PIC_LINK_RE = re.compile(r"\s*(?:pic\.twitter\.com|pic\.x\.com|https?://t\.co)/\S+", re.I)


def post_video_clips(data: dict) -> dict:
    """{post id: clip record} for the ready clips that are a post's own video (explainer_postvideos)."""
    labels = {str(a.get("label") or ""): str(a.get("post") or "") for a in ((data or {}).get("post_videos") or {}).get("added") or []
              if isinstance(a, dict) and a.get("post")}
    # A clip cut from a post's own address on X is that post's video even when the list of finds no longer names
    # it (2026-12-23: a second look dropped the first look's finds, and two slides lost their video-and-quote
    # layout, their words lying over the clip. The user: "why are you putting text in front of post images???!!").
    urls = {str(v.get("id") or ""): str(v.get("url") or "") for v in ((data or {}).get("youtube") or {}).get("videos") or [] if isinstance(v, dict)}
    out = {}
    for c in ((data or {}).get("youtube") or {}).get("clips") or []:
        pid = labels.get(str((c or {}).get("label") or ""))
        if not pid:
            m = re.search(r"(?:x|twitter)\.com/[A-Za-z0-9_]{1,15}/status(?:es)?/(\d{5,25})", urls.get(str((c or {}).get("video") or ""), ""))
            pid = m.group(1) if m else ""
        if pid and c.get("status") == "ready" and pid not in out:
            out[pid] = c
    return out


def _esc(text: str) -> str:
    return (str(text or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;"))


def media_scenes(compiled: dict, project) -> dict:
    """Lay out the post scenes that have a clip or a simulated demo beside the post (see above). Changes
    compiled["html"] and compiled["spots"]; returns {slide id: "video" | "demo"} for the scenes it laid out."""
    html = (compiled or {}).get("html") or ""
    data = getattr(project, "data", None) or {}
    store = shots(project)
    if not html or not store or "data-post=" not in html:
        return {}
    clips = {str(c["slide"]): c for c in (data.get("youtube") or {}).get("clips") or []
             if isinstance(c, dict) and c.get("slide") and c.get("status") == "ready"}
    sims = {str(k): v for k, v in (data.get("app_demos") or {}).items()
            if isinstance(v, dict) and isinstance(v.get("spec"), dict) and v.get("on", True)}
    own = {c.get("id"): pid for pid, c in post_video_clips(data).items()}
    chosen = data.get("slide_spots") if isinstance(data.get("slide_spots"), dict) else {}
    spots = compiled.setdefault("spots", {})
    done = {}

    def section(m):
        open_tag, sid, body, close = m.group(1), m.group(2), m.group(3), m.group(4)
        got = _POST_ID_RE.search(body)
        clip, sim = clips.get(sid), sims.get(sid)
        if not got or sid in chosen or sid in (spots.get("cinema") or {}) or not (clip or sim):
            return m.group(0)
        if clip and clip.get("id") in own:                      # the post's own video: the video and the quote
            rec = store.get(own[clip["id"]]) or store.get(got.group(1)) or {}
            text = _PIC_LINK_RE.sub("", " ".join(str(rec.get("text") or "").split())).strip()
            if not text:
                return m.group(0)
            who = " ".join(x for x in (rec.get("name") or "", f'(@{rec["handle"]})' if rec.get("handle") else "") if x) or "the post"
            flip = str(clip.get("place") or "") not in _LEFT_PLACES
            done[sid] = "video"
            return (open_tag + f'\n  <div class="quote-split post-quote{" flip" if flip else ""}"><figure class="qs-quote" data-anim="rise">'
                    f'<blockquote class="{"long" if len(text) > 120 else ""}">{_esc(text)}</blockquote>'
                    f'<figcaption>— {_esc(who)}, post on X</figcaption></figure></div>\n' + close)
        place = str((clip or {}).get("place") or "") if clip else str((sim or {}).get("place") or "right-half")
        if place != "right-half" or "quote-split has-post" in body:
            if place == "right-half":
                done[sid] = "demo"                              # (a quote slide with its post in the left pane: as it is)
            return m.group(0)
        pid = got.group(1)
        rec = store[pid] if pid in store else None
        if not rec:
            return m.group(0)
        full = max(1, int(rec.get("h") or 1))
        w, h = _size(project, pid, QUOTE_W)
        h = max(2, round(h * min(full, card_bottom(Path(project.dir) / rec["file"])) / full))
        tall = h > w * (968 / 884)
        done[sid] = "demo"
        return (open_tag + f'\n  <div class="post-pane{" tall" if tall else ""}" data-post="{pid}" data-anim="rise">'
                f'<img alt="" width="{w}" height="{h}" src="{uri(project, pid, QUOTE_W, trim=True)}"></div>\n' + close)

    compiled["html"] = _SEC_RE.sub(section, html)
    for sid in done:
        spots.setdefault("slides", {})[sid] = "full"            # (the slide is not shrunk beside its media)
    return done


_DEMO_KIND_RE = re.compile(r'\sdata-demo="[^"]*"')
_PROMOTE_CARD = (
    '<div class="card" style="position:absolute; left:140px; top:160px; width:1000px">'
    '<div class="skeleton xpost"><div class="sk-avatar"></div>'
    '<div class="sk-line"></div><div class="sk-line"></div><div class="sk-line"></div></div></div>'
)


def promote_tweet_scenes(html: str, project, said: dict) -> str:
    """A demo-only section whose words match a saved post becomes a tweet scene.

    The post card is the primary picture (data-kind="slide", not "demo"). A simulated demo, when one
    plays on that slide, is a corner inset the page draws over this picture. A section that does not
    match a post is left as a demo."""
    store = shots(project)
    if not html or 'data-kind="demo"' not in html:
        return html or ""

    def section(m):
        open_tag, sid, body, close = m.group(1), m.group(2), m.group(3), m.group(4)
        if 'data-kind="demo"' not in open_tag:
            return m.group(0)
        told = str((said or {}).get(sid) or "")
        shown = _TAG_RE.sub(" ", body)
        has_post = bool(re.search(r"\bxpost\b|post-fill|data-post=", body))
        # A card already on the slide is the post. Otherwise the saved screenshot has to match the words.
        if not has_post and not (store and pick(store, told, shown)):
            return m.group(0)
        open_tag = open_tag.replace('data-kind="demo"', 'data-kind="slide"', 1)
        open_tag = open_tag.replace("kind-demo", "kind-slide", 1)
        open_tag = _DEMO_KIND_RE.sub("", open_tag, count=1)
        if not has_post:
            body = _PROMOTE_CARD + body
        return open_tag + body + close

    return _SEC_RE.sub(section, html)


def sync_tweet_kinds(compiled: dict) -> None:
    """Sections dress() turned from a demo-only scene into a tweet scene are slides in the metadata too."""
    html = (compiled or {}).get("html") or ""
    if not html:
        return
    for m in compiled.get("slides") or []:
        sid = str((m or {}).get("id") or "")
        found = re.search(r'<section\b[^>]*\bid="' + re.escape(sid) + r'"[^>]*>.*?</section>', html, re.S)
        if not found:
            continue
        sec = found.group(0)
        opening = sec[:sec.find(">") + 1]
        if 'data-kind="demo"' in opening:
            continue
        if m.get("kind") == "demo" and re.search(r"\bxpost\b|post-fill|data-post=", sec):
            m["kind"] = "slide"
            m["demo"] = ""


def dress(html: str, project, said: dict) -> str:
    """The page with every placeholder post card on a slide (.skeleton.xpost) showing its post's screenshot.
    A demo-only section that matches a saved post is a tweet scene first, so the post stays the picture.
    `said`: {slide id: the narration during it}."""
    html = promote_tweet_scenes(html, project, said)
    store = shots(project)
    if not store or ("xpost" not in (html or "") and "quote-split" not in (html or "")):
        return html

    def section(m):
        sid, body = m.group(2), m.group(3)
        body = _quote_post(body, project, store)
        if "xpost" not in body:
            return m.group(1) + body + m.group(4)
        told = str((said or {}).get(sid) or "")

        def card(k):
            # (the words beside the placeholder: the rest of its card, and the words that bring the card in)
            before = body[max(0, k.start() - 260):k.start()]
            after = _TAG_RE.sub(" ", body[k.end():k.end() + 220].split("</div>", 1)[0])
            at = " ".join(re.findall(r'data-at="([^"]*)"', before)[-1:])
            got = pick(store, told, f"{at} {after}")
            if not got:
                return k.group(0)
            w, h = _size(project, got, CARD_W, CARD_TOP)
            # 🖼️ A post with a picture in it is taller than the card's head: the page gets more of it (down to the end
            # of the post's own card), and the slide lets the card grow into the room under it (runtime growPost; user,
            # 2026-12-23: "there is more room for more of the post image as this one has a graphic in it").
            top, more = CARD_TOP, ""
            try:
                rec = store[got]
                full_px = max(1, int(rec.get("h") or 1))
                whole = round(_size(project, got, CARD_W)[1] * min(full_px, card_bottom(Path(project.dir) / rec["file"])) / full_px)
                if whole > CARD_TOP + CARD_GROW_MIN:
                    top = min(whole, CARD_FULL_MAX)
                    more = f' data-full="{top}"'
            except Exception:  # noqa: BLE001 - the card shows the post's head
                top, more = CARD_TOP, ""
            style = (f'background-image:url({uri(project, got, CARD_W, top)}); aspect-ratio:{w} / {h};')
            attrs = k.group(2) + more
            if 'style="' in attrs:
                attrs = attrs.replace('style="', f'style="{style} ', 1)
            else:
                attrs += f' style="{style}"'
            return f'<div class="{k.group(1)} shot" data-post="{got}"{attrs}></div>'

        return m.group(1) + _SKEL_RE.sub(card, body) + m.group(4)

    return _SEC_RE.sub(section, html)


_SHEET_OWNER_RE = re.compile(r"\s*(?:the\s+)?(.{2,40}?)['’]s\s+(?:own\s+)?(?:post|tweet|reply|answer|thread)\b", re.I)
_SHEET_POST_RE = re.compile(r"\b(?:tweets?|posts?|posted|reposts?|thread)\b|@\w", re.I)


def dress_scenes(scenes: list, project, said: dict) -> list:
    """The 3D scenes with every page that is a post (a "sheet" whose title says post) carrying its screenshot:
    the object gets `shot` (a data URI) and `shot_aspect`. `said`: {slide id: the narration during it}."""
    store = shots(project)
    if not scenes or (not store and not (project.data.get("photos") or {})):
        return scenes

    # One page, one post (user, 2026-12-23, of the opening's quick 3D scenes, each with a page "Elon Musk's post" in
    # the same spot: "the posts on the 3D model starts with one post and flips to another right away - what is going
    # on??!!"). Each scene picked its picture by its own few words, so the same page showed a new post every two
    # seconds, and some were not the named person's posts at all. So: a page that names its author ("Elon Musk's
    # post") shows only that author's posts; and a page with no words of its own (no quoted line) that stands in the
    # same place through scenes that follow each other keeps the picture it had.
    held: dict = {}             # (place, page key, its words) -> (the post it shows, when the last scene with it ended)
    spot = {"t0": 0.0, "t1": 0.0, "place": ""}
    HOLD_GAP = 8.0              # seconds: a flat slide or two between two 3D scenes of one place does not change the page
                                # (the world stays behind a flat slide, and its page with it)

    def by_author(text: str) -> dict:
        m = _SHEET_OWNER_RE.match(str(text or ""))
        want = _keys(m.group(1)) if m else set()
        if not want:
            return store
        mine = {sid: rec for sid, rec in store.items() if want & (_keys(rec.get("name")) | _keys(rec.get("handle")) | _keys(re.sub(r"(?<=[a-z])(?=[A-Z])", " ", str(rec.get("handle") or ""))))}
        return mine or store

    def choose(node, told):
        text, label = str(node.get("text") or ""), str(node.get("label") or "")
        plain = "|" not in text and not label.strip()                      # (a page with no line of its own)
        key = (spot["place"], str(node.get("key") or ""), " ".join(text.split()).lower())
        was = held.get(key)
        if plain and was and spot["t0"] - was[1] <= HOLD_GAP and was[0] in store:
            held[key] = (was[0], spot["t1"])
            return was[0]
        pool = by_author(text)
        got = pick(pool, told, f"{text} {label}")
        if not got and pool is not store and plain:
            got = pick(pool, told + " " + " ".join(str(r.get("text") or "") for r in list(pool.values())[:1]), f"{text} {label}")
        if got and plain:
            held[key] = (got, spot["t1"])
        return got

    def walk(node, told):
        if isinstance(node, list):
            return [walk(x, told) for x in node]
        if not isinstance(node, dict):
            return node
        if node.get("kind") == "sheet" and _SHEET_POST_RE.search(f'{node.get("text") or ""} {node.get("label") or ""}'):
            got = choose(node, told)
            if got:
                # (only the post's own card: the page's loading outline under it is cut off, as beside a quote)
                rec = store[got]
                full = max(1, int(rec.get("h") or 1))
                w, h = _size(project, got, SHEET_W)
                h = min(1500, max(2, round(h * min(full, card_bottom(Path(project.dir) / rec["file"])) / full)))
                return {**node, "shot": uri(project, got, SHEET_W, h, trim=True), "shot_aspect": round(w / h, 4)}
            face = avatar(project, str(node.get("text") or node.get("label") or ""))
            return {**node, "avatar": face} if face else node
        return {k: walk(v, told) for k, v in node.items()}

    out = []
    for sc in scenes:
        try:
            spot.update(t0=float((sc or {}).get("t0") or 0), t1=float((sc or {}).get("t1") or 0), place=str((sc or {}).get("place") or ""))
        except (TypeError, ValueError):
            spot.update(t0=1e9, t1=1e9, place="")
        out.append(walk(sc, str((said or {}).get((sc or {}).get("id")) or "")))
    return out


# 🏷️ The post a commentary scene is about, in its corner (the creator, 2026-12-23: "WE NEED TO MAKE SURE WE LINK THE POST
# TO THE COMMENTARY OR THE VIEWER WILL GET LOST. We need a graphic in the corner of the commentary so the viewer knows
# which post it is commenting about ... it should be show the post, quote highlight, then commentary scene with a
# graphic in the scene of the associated post, then new post, and so on ... FOR EVERY ONE OF THESE WEEKLY REPORTS").
# A weekly episode tells post after post: the scene that shows the post and reads its line, then the scenes that say
# what it means. Each of those commentary scenes carries a small tag in a corner of the frame: the X logo, who posted,
# and the post's first words. The app adds it (no rebuild): which scenes belong to which post is read the way Leave
# out days reads it (explainer_trimdays.analyse), the post from the words of the post's own scene.
TAG_WORDS = 9
# The corner a scene's tag sits in is the user's to pick (user, 2026-12-23: "give me an option of what corner the X
# post glyph graphic can be placed (upper left, upper right, lower left, and lower right) for each scene that has
# one as sometimes it overlaps the other graphics"): project.json "post_tag_spots" {scene id: tl | tr | bl | br | off}.
# No pick: the app takes the first corner that is free on the scene.
TAG_SPOTS = ("tl", "tr", "bl", "br", "off")


def tag_spots(data: Optional[dict]) -> dict:
    raw = (data or {}).get("post_tag_spots") if isinstance(data, dict) else None
    return {str(k): v for k, v in (raw or {}).items() if v in TAG_SPOTS} if isinstance(raw, dict) else {}


def set_tag_spot(project, slide_id: str, spot: str) -> dict:
    """The user's corner for one scene's post tag ("" or "auto": the app picks again). Returns the picks."""
    with project.lock:
        spots = dict(tag_spots(project.data))
        if spot in TAG_SPOTS:
            spots[str(slide_id)] = spot
        else:
            spots.pop(str(slide_id), None)
        project.data["post_tag_spots"] = spots
    project.save()
    return spots


_SERVICE_RE = re.compile(r"\bsubscribe\b|thank you for watching|see you next week|this week in short|that was it for the week|"
                         r"\bwe don['’]t have all the answers\b|\bbetween us\b[^.]{0,80}\bsoftware compan", re.I)


def service_scene(spoken: str) -> bool:
    """A scene that is the channel's own message, not commentary on a post: the hosts' credibility passage, the
    subscribe ask, the recap, the close (user, 2026-12-23, of a post tag on the "40+ years between us" scene: it
    "should not have a x post glyph on it as it is a service message only")."""
    text = str(spoken or "")
    if _SERVICE_RE.search(text):
        return True
    try:
        import explainer_credibility as _cred
        mine = _keys(text)
        for line in [_cred.CREDIBILITY_DEFAULT_TEXT] + [str(v) for v in getattr(_cred, "CREDIBILITY_ALTERNATES", {}).values()]:
            want = _keys(line)
            if want and len(mine & want) >= max(4, 0.5 * len(want)):
                return True
    except Exception:  # noqa: BLE001
        pass
    return False


def post_tags(project, compiled: dict, all_: bool = False) -> list:
    """[{"id": scene, "t0", "t1", "who", "handle", "text", "side": "right" | "left"}] for the commentary scenes of a
    weekly episode: the scenes after a post's own scene, up to the next post. [] for any other video."""
    try:
        from linedrive_azure.agents import elon_weekly as _ew
        import explainer_trimdays as _td
        script = project.read("script.txt") or ""
        week = _ew.script_week(script)
        if not week:
            return []
        store = shots(project)
        if not store:
            return []
        slides = (compiled or {}).get("slides") or []
        said = (compiled or {}).get("said") or {}
        html = (compiled or {}).get("html") or ""
        rows = _td.analyse(slides, week)["rows"]
        meta = {str(m.get("id")): m for m in slides}
        by_head: dict = {}
        for r in rows:
            if r.get("kind") == "post" and r.get("head") and not r.get("clip_of"):
                by_head.setdefault(r["head"], []).append(r)
        out = []
        unit_post: dict = {}        # head scene -> its post
        by_sec: dict = {}           # chapter -> the posts told in it
        tagged = []                 # (row, the post of its unit)
        picks3d = (getattr(project, "data", None) or {}).get("scenes3d_pick") or {}
        for head, unit in by_head.items():
            # The post of this unit: the one its own scene shows, else the one the unit's words are about.
            sec = re.search(r'<section\b[^>]*\bid="%s"[^>]*>(.*?)</section>' % re.escape(head), html, re.S)
            shown = _POST_ID_RE.search(sec.group(1)) if sec else None
            pid = shown.group(1) if shown and shown.group(1) in store else None
            if not pid:
                told = " ".join(str(said.get(r["id"]) or r.get("spoken") or "") for r in unit[:3])
                pid = pick(store, told, "")
            if not pid or pid not in store:
                continue
            unit_post[head] = pid
            by_sec.setdefault(unit[0].get("section"), []).append(pid)
            for r in unit:
                tagged.append((r, pid, head))
        for r, unit_pid, head in tagged:
            # A commentary scene can go back to an earlier post of its chapter ("Elon's rule sets two options" after
            # another post was told): its own words say which post, when they say it clearly.
            mine = _keys(str(said.get(r["id"]) or r.get("spoken") or ""))
            sec_r = re.search(r'<section\b[^>]*\bid="%s"[^>]*>(.*?)</section>' % re.escape(r["id"]), html, re.S)
            if sec_r:               # (and the words the scene shows: its cards often quote the post it is about)
                mine |= _keys(_TAG_RE.sub(" ", re.sub(r'(?:src|href)="data:[^"]*"', "", sec_r.group(1))))
            def near(p_):
                rec_ = store.get(p_) or {}
                return len(mine & (_keys(rec_.get("text")) | _keys(rec_.get("note"))))
            pid = unit_pid
            best = max(by_sec.get(r.get("section")) or [unit_pid], key=near)
            if best != unit_pid and near(best) >= 3 and near(best) >= near(unit_pid) + 2:
                pid = best
            rec = store.get(pid or "") or {}
            text = _PIC_LINK_RE.sub("", " ".join(str(rec.get("text") or "").split())).strip()
            if not rec or not text:
                continue
            words = text.strip("\"“”'‘’ ").split()
            snippet = re.sub(r"[\"“”]", "", " ".join(words[:TAG_WORDS])).strip() + ("…" if len(words) > TAG_WORDS else "")
            for r in [r]:
                m = meta.get(r["id"]) or {}
                # (a post of the first build is tagged on its commentary scenes; a post ADDED later on its own scene
                # too: user, 2026-12-23, "any scenes we add no longer has the x post glyph and no way to change the
                # location")
                if (r["id"] == head and not r.get("added")) or m.get("kind") in ("video", "intro", "end") or not m:
                    continue
                if service_scene(str(said.get(r["id"]) or r.get("spoken") or m.get("spoken") or "")):
                    continue                    # (the channel's own message: not about a post)
                own = re.search(r'<section\b[^>]*\bid="%s"[^>]*>(.*?)</section>' % re.escape(r["id"]), html, re.S)
                in_3d = picks3d.get(r["id"]) == "scene"      # (its 3D scene plays, not the flat slide with the post card)
                # (a flat scene that shows a post itself needs no tag: it gets one only when the user picks a corner)
                card = bool(own and not in_3d and (_POST_ID_RE.search(own.group(1)) or "xpost" in own.group(1) or "post-pane" in own.group(1)))
                side = "left" if str(m.get("host") or "") in ("right", "full", "pip", "right-half", "right-panel") else "right"
                out.append({"id": r["id"], "t0": round(float(m["t0"]), 3), "t1": round(float(m["t1"]), 3),
                            # (the account's name without its flags and symbols, short: the line never runs past the tag)
                            "who": " ".join(re.sub(r"[^\w .,&'’-]", " ", str(rec.get("name") or "")).split())[:26].strip(),
                            "handle": str(rec.get("handle") or "")[:20],
                            "text": snippet[:90], "side": side, **({"card": True} if card else {})})
        picks = tag_spots(getattr(project, "data", None))
        if not all_:        # (off: none; a scene that shows its post: only in a corner the user picked)
            out = [t for t in out if picks.get(t["id"]) != "off" and (not t.get("card") or picks.get(t["id"]) in ("tl", "tr", "bl", "br"))]
        out = [{**t, "corner": picks[t["id"]]} if t["id"] in picks else t for t in out]
        return sorted(out, key=lambda x: x["t0"])
    except Exception as e:  # noqa: BLE001 - the video plays without the tags
        import sys
        print(f"Post tags left out: {e}", file=sys.stderr)
        return []
