"""🎬 The videos in the posts.

The user, 2026-12-19, of the Elon AI Weekly: "we also have to automatically, in the explainer, generate and pull the
video clips that he replies to or references in his weekly tweets for that week. If he replies or comments regarding
a specific video, we need to grab clips from that video and include it in the explainer by default."

How it works. Every post on X that the script links is read on X's own public embed page (the page the Articles tab
already takes its picture of a post from: no sign-in, no key). That page shows the post he replied to and the post he
quoted, with their links. Each of those posts, and his own, is asked for its video with the app's downloader
(yt-dlp, as in the Clips tab). The first twenty seconds of a video that is there are downloaded, a clip is cut from
its start, and the clip goes on the slide that talks about that post (when that slide has no clip yet). The clip is
an ordinary clip in the Clips tab from then on: trim it, move it, take it off.

Nothing here is paid. A post X does not serve on its embed page, and a post with no video, are listed and left alone.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from typing import Callable, Optional

MAX_POSTS = 16              # posts of a script that are read
MAX_VIDEOS = 6              # videos pulled into one video
SECTION_S = 20.0            # how much of a video is downloaded (its start)
CLIP_S = 14.0               # the clip that goes on the slide
LANE = "postvideos"
_STATUS_RE = re.compile(r"https?://(?:www\.|mobile\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/status(?:es)?/(\d{5,25})", re.I)
_WHEN_RE = re.compile(r"^\d{1,2}:\d{2}\s*[AP]M\s*·", re.I)

_EMBED_JS = """(() => {
  // (X draws an emoji as a picture: its character is put back, so a reply that is only a one hundred is read)
  document.querySelectorAll('img[alt]').forEach(i => { if (/emoji/.test(i.src || '') && i.alt && i.parentNode) i.parentNode.replaceChild(document.createTextNode(i.alt), i); });
  const links = Array.from(document.querySelectorAll('a[href]')).map(a => a.href).filter(h => /\\/status(es)?\\/\\d+/.test(h));
  return {text: (document.body.innerText || '').slice(0, 4000), links: Array.from(new Set(links)).slice(0, 30)};
})()"""


def script_posts(script: str) -> list:
    """[{id, url, pos}]: the posts on X the script links, each once, in the order of the LAST place each is named
    (a weekly script lists every post in its opening count and names it again in the chapter about it)."""
    last = {}
    for m in _STATUS_RE.finditer(script or ""):
        last[m.group(2)] = (m.start(), m.group(1))
    rows = sorted(last.items(), key=lambda kv: kv[1][0])
    return [{"id": sid, "url": f"https://x.com/{handle}/status/{sid}", "pos": pos} for sid, (pos, handle) in rows]


def near_words(script: str, pos: int, words: int = 10) -> str:
    """The first spoken words after the place `pos` of the script: the narration a production note belongs to."""
    for line in (script or "")[pos:].split("\n")[1:40]:
        line = line.strip()
        if not line or line.startswith("[") or line.endswith("]") or re.match(r"^(Host:|Heading:|Title:|[A-Z ]{4,}:)", line):
            continue
        got = line.split()
        if len(got) >= 6:
            return " ".join(got[:words])
    return ""


def parse_embed(status_id: str, page: Optional[dict]) -> dict:
    """{text, refs: [{id, url, handle, how}]} of a post, from its embed page's words and links. `how`: "reply"
    (the post it answers) or "quote" (the post it shows)."""
    text = str((page or {}).get("text") or "")
    replying = {h.lower() for h in re.findall(r"Replying to @([A-Za-z0-9_]{1,15})", text)}
    refs, seen = [], {str(status_id)}
    for href in (page or {}).get("links") or []:
        m = _STATUS_RE.search(str(href))
        if not m or m.group(2) in seen:
            continue
        seen.add(m.group(2))
        handle = m.group(1)
        refs.append({"id": m.group(2), "handle": handle, "url": f"https://x.com/{handle}/status/{m.group(2)}",
                     "how": "reply" if handle.lower() in replying else "quote"})
    lines = [ln.strip() for ln in text.split("\n")]
    if "Follow" in lines:
        lines = lines[lines.index("Follow") + 1:]
    body = []
    for ln in lines:
        if _WHEN_RE.match(ln):
            break
        if ln and not ln.startswith("Replying to @") and ln not in ("Watch on X", "Show more", "·"):
            body.append(ln)
    # His own words end where the post he shows begins (its writer's name, then @handle).
    for r in refs:
        tag = "@" + r["handle"].lower()
        at = next((k for k, ln in enumerate(body) if ln.lower() == tag), -1)
        if r["how"] == "quote" and at >= 1:
            body = body[:at - 1]
            break
    text = re.sub(r"\s*\b(?:Show more|Watch on X)\s*$", "", " ".join(body)).strip()
    return {"text": text[:1200], "refs": refs[:3], "served": bool(body) or bool(refs)}


def read_embeds(ids: list) -> dict:
    """{status id: the embed page's {text, links}} for the posts, read in one headless Chrome (the app's own)."""
    import explainer_articles as xa
    import explainer_video as xv
    found = xv.find_chrome()
    if not found:
        raise RuntimeError("Chrome was not found: it reads the posts' public pages.")

    async def run():
        out = {}
        async with xv._Chrome(*found) as c:
            for sid in ids:
                try:
                    await c.call("Page.navigate", {"url": xa.embed_url(sid)}, page=True)
                    page = {}
                    for _ in range(10):                      # (the post is drawn by the page's own script)
                        await asyncio.sleep(0.8)
                        page = await c.evaluate(_EMBED_JS) or {}
                        if "Follow" in str(page.get("text") or ""):
                            break
                    out[sid] = page
                except Exception:  # noqa: BLE001 - one post that does not load leaves the others
                    out[sid] = {}
        return out
    return asyncio.run(run())


def probe(url: str, runner=None) -> Optional[dict]:
    """{seconds, title} of the video in a post (or at a link), None when it has none."""
    import explainer_video as xv
    try:
        r = xv._run_ytdlp(xv.ytdlp_dump_cmd(url), timeout=90, runner=runner)
        if r.returncode != 0:
            return None
        data = json.loads(r.stdout or "{}")
    except Exception:  # noqa: BLE001 - no video, or the post is not public
        return None
    secs = float(data.get("duration") or 0)
    return {"seconds": round(secs, 2), "title": str(data.get("title") or "")[:120]} if secs > 0 else None


def find(script: str, *, reader: Optional[Callable] = None, prober: Optional[Callable] = None,
         cancel=None, status: Callable = lambda *a, **k: None, from_pos: Optional[int] = None) -> dict:
    """{"posts": how many posts were read, "found": [{post, url, how, handle, seconds, title, text, pos}],
    "unread": [post ids X did not serve]}: one video a post, the post he answers or shows before his own."""
    posts = script_posts(script)
    # `from_pos`: only the posts linked from there on (the passages added later, at the script's end).
    posts = ([p for p in posts if p["pos"] >= from_pos] if from_pos is not None else posts)[:MAX_POSTS]
    pages = (reader or read_embeds)([p["id"] for p in posts]) if posts else {}
    prober = prober or probe
    found, unread, seen = [], [], set()
    for k, p in enumerate(posts):
        if cancel is not None and cancel.is_set():
            break
        status(message=f"🎬 Post {k + 1} of {len(posts)}: looking for a video…", progress=0.1 + 0.4 * k / max(1, len(posts)))
        page = parse_embed(p["id"], pages.get(p["id"]))
        if not page["served"]:
            unread.append(p["id"])
            continue
        own = {"id": p["id"], "url": p["url"], "handle": p["url"].split("/")[3], "how": "own"}
        for ref in page["refs"] + [own]:
            if ref["url"] in seen:
                continue
            info = prober(ref["url"])
            if info:
                seen.add(ref["url"])
                found.append({"post": p["id"], "url": ref["url"], "how": ref["how"], "handle": ref["handle"],
                              "seconds": info["seconds"], "title": info["title"], "text": page["text"], "pos": p["pos"]})
                break
        if len(found) >= MAX_VIDEOS:
            break
    return {"posts": len(posts), "found": found, "unread": unread}


_STOP = frozenset("""the and for with that this from have has had was were are his her its their our your you not but
what when where which who how why new now out all one two get got just more most very into over about than then they them
will would could should can may here there been being also only some any each video videos post posts first minute drive
elon musk""".split())


def _keys(text: str) -> set:
    words = re.findall(r"[a-z0-9]+", re.sub(r"['\u2019]s\b", "", str(text or "").lower()))
    return {w[:-1] if len(w) > 4 and w.endswith("s") else w for w in words if len(w) >= 3 and w not in _STOP}


def keyword_slide(text: str, slides: list) -> str:
    """The first slide whose narration shares the most telling words with `text` (a video's title, a post's
    words): at least two of them. "" when none does."""
    want = _keys(text)
    best, top = "", 1
    for m in slides or []:
        hits = len(want & _keys(m.get("spoken") or ""))
        if hits > top:
            best, top = str(m.get("id") or ""), hits
    return best


def label_of(f: dict) -> str:
    how = {"reply": "the video he replied to", "quote": "the video he quoted", "own": "his video"}.get(f.get("how"), "video")
    who = str(f.get("handle") or "")
    return (how[0].upper() + how[1:] if who in ("", "i") else f"@{who}: {how}")[:60]


def place_for(f: dict, script: str, spoken: str, slides: list) -> str:
    """The slide about the post a video belongs to: the one that says the post's words, else the one whose
    narration shares the most words with the video's title and the post, else the narration by the post's note."""
    import explainer_articles as xa
    phrase = xa.key_phrase(f.get("text") or "", spoken)
    hit = xa._best_slide(xa._clean_phrase(phrase), slides) if phrase else None
    if hit is not None:
        return str(hit.get("id"))
    title = re.sub(r"^[^-]{0,40} - ", "", str(f.get("title") or ""))
    got = keyword_slide(title, slides) or keyword_slide(title + " " + str(f.get("text") or ""), slides)
    if got:
        return got
    phrase = near_words(script, f.get("pos") or 0)
    hit = xa._best_slide(xa._clean_phrase(phrase), slides) if phrase else None
    return str(hit.get("id")) if hit is not None else ""


def late_pos(script: str) -> Optional[int]:
    """Where the passages added later start in the script (their heading), None when it has none."""
    try:
        from linedrive_azure.agents import elon_weekly as _ew
        at = str(script or "").find(f"Heading: {_ew.LATE_HEADING}")
    except Exception:  # noqa: BLE001
        at = -1
    return at if at >= 0 else None


def late_slide(f: dict, script: str, slides: list) -> str:
    """The scene added later that tells the post a video belongs to: the one whose own words share the most words
    with the passage that follows the post's link."""
    want = _keys(near_words(script, f.get("pos") or 0, 90)) | _keys(f.get("text") or "")
    best, top = "", 3
    for m in slides or []:
        hits = len(want & _keys(m.get("spoken") or ""))
        if hits > top:
            best, top = str(m.get("id") or ""), hits
    return best


# 🔊 A post's video plays as its own scene, with its sound, while the script waits (the creator, 2026-12-23, of a post's
# video running muted beside a scene while the narration talked over it: "if you are going to pull the video from the
# post and show it you have to play it after the script talks about it, pause the script, and play the video with
# sound, then continue the script in the scene to completion"). The clip becomes a video slide right after the scene
# that tells the post: after the post's own words when the post is told in several scenes (before what Elon did with
# it), so the script goes on from there when the clip ends.
_POST_START_RE = re.compile(r"^\s*(?:also\s+)?(?:on\s+\w+day\b|(?:the|that)\s+same\s+day\b)", re.I)


def video_spot(slides: list, sid: str) -> str:
    """The scene a post's video plays after, for the scene `sid` that tells the post (the compiled slides, in
    playing order)."""
    ids = [str(m.get("id")) for m in slides or []]
    if sid not in ids:
        return sid
    try:
        from linedrive_azure.agents import elon_weekly as _ew
        later = lambda t: bool(_ew._SPLIT_REACT_RE.match(t) or _ew._SPLIT_ABOUT_RE.match(t))      # noqa: E731
    except Exception:  # noqa: BLE001
        later = lambda t: False                                                                   # noqa: E731
    i = ids.index(sid)
    if not slides[i].get("new_slide"):
        return sid
    said = lambda k: str(slides[k].get("spoken") or "")                                           # noqa: E731
    while i > 0 and slides[i - 1].get("new_slide") and not _POST_START_RE.match(said(i)):          # back to the post's first scene
        i -= 1
    while i + 1 < len(slides) and slides[i + 1].get("new_slide") and not slides[i + 1].get("role") \
            and not _POST_START_RE.match(said(i + 1)) and not later(said(i + 1)) \
            and not re.match(r"\s*(?:so,?\s+)?this week in short\b", said(i + 1), re.I):
        i += 1                                                                                     # on through the post's own words
    return ids[i]


def as_video_slide(project, clip_id: str, sid: str, slides: Optional[list] = None, log: Callable = lambda *a, **k: None) -> str:
    """Make the clip a video slide (its own sound, the script waits) after the scene that tells its post, and take it
    off the scene it sat beside. Returns the video slide's id, "" when it could not be placed."""
    import explainer_video as xv
    if slides is None:
        slides = project.compile().get("slides") or []
    if any(v.get("kind") == "video" and v.get("clip") == clip_id for v in xv.inserts_of(project.data)):
        return ""                                       # (it is a video slide already)
    spot = video_spot(slides, sid)
    known = {str(m["id"]) for m in slides if not m.get("insert")}
    try:
        rec = xv.insert_add(project, spot, clip_id, known=known, kind="video")
    except Exception as e:  # noqa: BLE001 - the clip stays in the Clips tab
        log(f"🎬 The post's video was not made a scene after {spot}: {str(e)[:140]}", "warning")
        return ""
    try:        # (after a scene added later: right behind THAT scene, not behind every scene added after it)
        if any(v.get("id") == spot for v in xv.inserts_of(project.data)):
            _narr, plays = xv._insert_order(project, project.compile())
            home = next((str(v.get("after") or "") for v in xv.inserts_of(project.data) if v.get("id") == spot), "")
            xv._insert_put(project, plays, str(rec["id"]), "behind", spot, home)
    except Exception as e:  # noqa: BLE001 - it plays after the scenes added there
        log(f"🎬 The post's video plays after the scenes added at that place, not right after {spot}: {str(e)[:120]}", "warning")
    try:
        if any(c.get("id") == clip_id and c.get("slide") for c in xv.load_youtube(project.data)["clips"]):
            xv.yt_assign(project, clip_id, "", known=known)
    except Exception:  # noqa: BLE001
        pass
    return str(rec["id"])


def to_video_slides(project, log: Callable = lambda *a, **k: None) -> list:
    """Every post's video that sits muted beside a scene becomes a video slide after that scene. [(clip label, scene)]."""
    import explainer_postshots as xps
    import explainer_video as xv
    if not project.data.get("current"):
        return []
    mine = {c.get("id") for c in xps.post_video_clips(project.data).values()}
    done = []
    for c in list(xv.load_youtube(project.data)["clips"]):
        sid = str(c.get("slide") or "")
        if c.get("id") in mine and sid and c.get("status") == "ready":
            slides = project.compile().get("slides") or []
            if sid in {str(m.get("id")) for m in slides} and as_video_slide(project, c["id"], sid, slides, log):
                done.append((str(c.get("label") or ""), video_spot(slides, sid)))
                log(f"🔊 {c.get('label')}: plays with its sound after {done[-1][1]}; the script waits for it")
    return done


def pull(project, *, cancel=None, status: Callable = lambda *a, **k: None, log: Callable = lambda *a, **k: None,
         reader: Optional[Callable] = None, prober: Optional[Callable] = None, downloader: Optional[Callable] = None,
         from_pos: Optional[int] = None) -> dict:
    """Find the videos in the script's posts, download the start of each, cut a clip and put it on the slide about
    that post. Returns {"posts", "added": [{slide, label, url}], "kept": how many were there already, "unread"}.
    `from_pos`: only the posts linked from that place of the script on, each on the scene ADDED for it (user,
    2026-12-23: "we HAVE to make sure if there are posts with videos we include the video and play it in a frame
    even if it is 3D"); what an earlier look found is kept."""
    import explainer_articles as xa
    import explainer_video as xv
    script = project.read("script.txt") or ""
    got = find(script, reader=reader, prober=prober, cancel=cancel, status=status, from_pos=from_pos)
    try:
        slides = project.compile().get("slides") or [] if project.data.get("current") else []
    except Exception:  # noqa: BLE001
        slides = []
    late = from_pos is not None
    if late:
        real = [m for m in slides if m.get("new_slide") and not m.get("role")]
    else:
        real = [m for m in slides if not m.get("insert") and m.get("kind") not in ("intro", "end", "video")]
    known = {m["id"] for m in real}
    spoken = (script + "\n" + (project.read("spoken.txt") or "")).strip()
    added, kept, errors = [], 0, []
    for k, f in enumerate(got["found"]):
        if cancel is not None and cancel.is_set():
            break
        url = xv.clean_video_url(f["url"])
        if any(v.get("url") == url and v.get("status") != "error" for v in xv.load_youtube(project.data)["videos"]):
            kept += 1
            continue
        label = label_of(f)
        status(message=f"🎬 Downloading {label} ({k + 1} of {len(got['found'])})…", progress=0.5 + 0.45 * k / max(1, len(got["found"])))
        end = round(min(SECTION_S, max(2.0, f["seconds"])), 2)
        try:
            rec, created = xv.yt_begin_section(project, url, 0.0, end, label)
            if created:
                info = (downloader or xv.yt_download)(rec["url"], project.dir / rec["file"], video_id=rec["id"], section=(0.0, end))
                info["title"] = label
                xv.yt_finish_video(project, rec["id"], info)
                have = max(1.0, float(info.get("seconds") or end))
                clip = xv.yt_add_clip(project, rec["id"], "0", f"{min(CLIP_S, have - 0.05):.3f}", label=label)
            else:
                kept += 1
                continue
        except Exception as e:  # noqa: BLE001 - one video that cannot be had leaves the others
            errors.append({"url": url, "msg": str(e)[:200]})
            log(f"⚠️ The video in {url} was not downloaded: {str(e)[:160]}", "warning")
            continue
        # The slide about that post: the one that says the post's words, else the narration by its note.
        slide = late_slide(f, script, real) if late else place_for(f, script, spoken, real)
        # 🔊 it plays as a video slide of its own after the scene about its post, with its sound; the script waits
        made = as_video_slide(project, clip["id"], slide, None, log) if slide and slide in known else ""
        if not made:
            slide = ""
        added.append({"slide": slide, "label": label, "url": url, "post": f["post"], **({"insert": made} if made else {})})
        log(f"🎬 {label}: a clip from {url}" + (f", played with its sound after the scene about it ({slide})" if slide else " (in the Clips tab: no scene picked)"))
    with project.lock:
        was = project.data.get("post_videos") if isinstance(project.data.get("post_videos"), dict) else {}
        if late:        # (the first look's finds stay: a post's own video is known by them)
            project.data["post_videos"] = {**was, "at": was.get("at") or time.time(), "added": list(was.get("added") or []) + added,
                                           "late": {"at": time.time(), "posts": got["posts"], "kept": kept, "errors": errors}}
        else:
            # (what an earlier look found stays in the list: a post's own video is known by it)
            seen = {a.get("url") for a in added}
            keep = [a for a in was.get("added") or [] if isinstance(a, dict) and a.get("url") not in seen]
            project.data["post_videos"] = {"at": time.time(), "posts": got["posts"], "added": added + keep, "kept": kept,
                                           "unread": got["unread"], "errors": errors,
                                           **({"late": was["late"]} if was.get("late") else {})}
    project.save()
    return {"posts": got["posts"], "added": added, "kept": kept, "unread": got["unread"], "errors": errors}
