"""📅 The Elon weekly AI update: a weekly episode of what Elon Musk posted about AI on X.

The creator, 2026-12-19:
- "the idea generator needs to have the Elon's weekly AI post as an item so I can generate a new episode when I want."
- "The weekly script shouldn't have the Roz's verdict or call back. After the last chapter just conclude that that is
  it for this's week's elon AI update we will see you next week".
- "for the script generation, it needs to look at the tweets, the most important ones. Grab the excerpt from the most
  important tweets that Elon is replying to ... or gives a 100, which means he agrees with that tweet. Take a look at
  that tweet and grab the most significant line and make sure you're reading that line in the script and quoting that
  line in the script that gets generated."

How it works. The Idea Generator has a content lane for it; its ideas are this week's episode, titled "Elon on AI
This Week: ...". When a script with such a title (or the mark below in its brief) is created, the app first reads
the week: Grok searches X for his posts of the last seven days, and each post is read on X's public embed page to
find the post he answered or quoted and its words (explainer_postvideos). That sheet and the format's rules go at
the top of the brief, so every writer (Pro classic and the hosted agents) follows them.
"""
from __future__ import annotations

import datetime as _dt
import json
import os
import re
from typing import Callable, Optional

WEEKLY_MARK = "ELON WEEKLY AI UPDATE"
TITLE_FORM = "Elon on AI This Week: "
UPDATE_LINE = ("This is our weekly update on Elon Musk and AI, and a new one comes out every week, so subscribe and "
               "you will get the next one.")
CLOSE_LINE = "That is it for this week's Elon AI update. We will see you next week."
DAYS = 7
MAX_POSTS = 40              # posts asked of the search
MAX_READ = 14               # posts read on X's embed page for the post they answer
_TITLE_RE = re.compile(r"^\s*(?:title:\s*)?elon(?:\s+musk)?(?:['’]s)?\s+(?:on\s+)?ai\s+(?:this\s+week|weekly)\b", re.I | re.M)
_AGREE_RE = re.compile(r"^[\s\U0001F4AF!.]*\U0001F4AF[\s\U0001F4AF!.]*$")


def wants_weekly(*texts) -> bool:
    """Is this the weekly Elon update: its title form, or the mark in the brief?"""
    text = "\n".join(str(t or "") for t in texts)
    return WEEKLY_MARK.lower() in text.lower() or bool(_TITLE_RE.search(text))


WEEKLY_RULES = (
    WEEKLY_MARK + " (the creator's format for this weekly series, 2026-12-19. Where the golden reference, the channel "
    "playbook or the channel script rules say something else, THESE RULES WIN):\n"
    "- WHAT IT IS: a report of what Elon Musk posted about AI on X this week. It tells the week. It does not argue a "
    "side, and it has no verdict.\n"
    f"- THE TITLE: \"{TITLE_FORM}\" and then the week's lead story in 4 to 7 words.\n"
    "- THE HOOK, the first spoken lines: the week's count: how many posts he made and how many of them were about AI, "
    "then the top AI topics with how many posts each got, then the one post that stands out. Say only the counts THE "
    "POSTS sheet gives, and put [VERIFY BEFORE RENDER] with those counts in the production notes.\n"
    "- Then a short section with the heading \"Weekly Update\" whose Host line is exactly: \"" + UPDATE_LINE + "\"\n"
    "- THE CHAPTERS: one chapter a topic, the topic with the most posts first. In each: what he posted (his own words, "
    "word for word, with the day), what it refers to, what changes for a normal viewer, and what the post does not "
    "say.\n"
    "- THE POST HE ANSWERED. When his post is a reply to another post, shows (quotes) another post, or is only a "
    "\U0001F4AF (a one hundred: he agrees with that post), the other post is the story. Read it in THE POSTS sheet, "
    "pick its most significant line (the claim or the number his answer turns on), and the Host SAYS that line word "
    "for word and says who wrote it (Dylan Barket wrote: \"...\"). Then the Host says what Elon answered (Elon "
    "replied: \"...\"; for a \U0001F4AF: Elon answered with a one hundred, which means he agrees). Do this for the "
    "most important answered posts of the week: at least one in every chapter that has one. Right before each, "
    "inside [PRODUCTION BEGIN] / [PRODUCTION END], put: [QUOTE / RESOLVE] Author - \"the exact line\" - post on X, "
    "date - link of that post. Never change a quoted word, and never quote a line that is not in THE POSTS sheet.\n"
    "- EVERY post the script names has its link in a production note: [SRC: link]. The explainer shows the real post "
    "from it and pulls the video the post answers.\n"
    "- THE CLOSE: right after the last chapter the Host says exactly: \"" + CLOSE_LINE + "\" and the script ends "
    "there. No Roz's verdict, no \"my call\", no prediction, no percentage bet, no call back to the hook, no closing "
    "question, no \"tell me in the comments\", and no heading named Verdict, Call Back, Prediction or "
    "Recommendation.\n")

IDEA_LANE = (
    "CONTENT LANE - " + WEEKLY_MARK + " (this lane wins over every rule here about taking a side, a verdict, a "
    "prediction or a breakout format): every idea is THIS WEEK'S episode of the channel's weekly series on what Elon "
    "Musk posted about AI on X. Search X first for the posts @elonmusk made in the last 7 days, and the web for what "
    "each one refers to. Each idea is the same weekly episode led by a different top story of his week, so the "
    "creator picks the lead. Every title starts \"" + TITLE_FORM + "\" and then names the lead story in 4 to 7 words "
    "(\"Elon on AI This Week: EU Approves Tesla FSD, Wheel Stays\"). The angle names the week's AI topics in order "
    "of how many posts each got, the post he answered or gave a \U0001F4AF that matters most, and the links of the "
    "posts. It reports the week: no side, no verdict, no prediction. Every post named is real, dated inside the last "
    "7 days, and carries its link.\n\n")

BRIEF_FORMAT = (
    "THIS BRIEF IS FOR THE " + WEEKLY_MARK + ". Its first line is exactly \"" + WEEKLY_MARK + "\". It reports what "
    "Elon Musk posted about AI on X this week: it takes no side and builds to no verdict (where the instructions "
    "above ask for a side, winners and losers or a verdict, leave that out). The opening paragraph names the week's "
    "lead story and the other AI topics of his week in order of how many posts each got. 2026 TOUCHPOINTS lists the "
    "posts, each with its day and its link, and for a reply, a quote or a \U0001F4AF the post it answers.\n\n")


def is_agree(text: str) -> bool:
    """Is the post only a \U0001F4AF (a one hundred: he agrees with the post he answers)?"""
    return bool(_AGREE_RE.match(str(text or "")))


def _grok_key() -> str:
    return (os.getenv("XAI_API_KEY") or os.getenv("GROK_API_KEY") or "").strip().strip('"').strip("'")


def find_posts(days: int = DAYS, model: str = "") -> dict:
    """{"posts": [{url, date, text, about_ai, topic, kind, to_handle, to_url, to_text}], "seen": how many of his
    posts the search showed}: his posts of the last `days` days, found by Grok searching X. One paid Grok call.
    {"posts": [], "seen": 0, "error": why} when Grok is not set up or the search fails."""
    key = _grok_key()
    if not key:
        return {"posts": [], "seen": 0, "error": "no Grok key"}
    try:
        import xai_sdk
        from xai_sdk.chat import system as _sys, user as _usr
        from xai_sdk.tools import x_search
    except ImportError as e:
        return {"posts": [], "seen": 0, "error": f"Grok search unavailable ({e})"}
    now = _dt.datetime.now()
    since = now - _dt.timedelta(days=days)
    ask = (f"Read the posts @elonmusk made on X from {since:%B %d, %Y} to {now:%B %d, %Y} (his own posts, his replies "
           "and the posts he quoted). Search several times so you see as many of them as you can.\n"
           "Return one JSON object: {\"seen\": the number of his posts from those days that you saw in search "
           f"results, \"posts\": [up to {MAX_POSTS} of them, every post about AI first (AI models, Grok, xAI, Tesla "
           "self-driving, robots, chips, compute, the AI race, other AI companies), newest first]}. Each post is an "
           "object with: url (the post's own link, https://x.com/elonmusk/status/...), date (YYYY-MM-DD), text (his "
           "exact words; a one hundred emoji stays an emoji), about_ai (true or false), topic (2 to 4 words; the same "
           "words for posts on the same subject), kind (\"post\", \"reply\" or \"quote\"), and for a reply or a "
           "quote: to_handle (who he answered, without @), to_url (that post's link) and to_text (that post's exact "
           "words, as far as you can read them). Only posts you saw in a search result, with their real links. "
           "Return only the JSON object.")
    try:
        client = xai_sdk.Client(api_key=key)
        chat = client.chat.create(model=model or os.getenv("IDEA_GROK_MODEL", "grok-4.5"), temperature=0.1,
                                  tools=[x_search(from_date=since, allowed_x_handles=["elonmusk"])], max_turns=8)
        chat.append(_sys("You read posts on X and report them exactly. You answer with one JSON object only."))
        chat.append(_usr(ask))
        text = (getattr(chat.sample(), "content", "") or "").strip()
    except Exception as e:  # noqa: BLE001 - the script is still written, from the brief alone
        return {"posts": [], "seen": 0, "error": str(e).replace(key, "***")[:160]}
    return clean_posts(text)


def clean_posts(text) -> dict:
    """The search's reply as {"posts", "seen"}: only posts with his own status link and some words."""
    m = re.search(r"\{.*\}", str(text or ""), re.S)
    try:
        raw = json.loads(m.group(0)) if m else {}
    except ValueError:
        raw = {}
    out, seen_ids = [], set()
    for p in (raw.get("posts") if isinstance(raw, dict) else None) or []:
        if not isinstance(p, dict):
            continue
        um = re.search(r"https?://(?:x|twitter)\.com/[A-Za-z0-9_]{1,15}/status/(\d{5,25})", str(p.get("url") or ""))
        words = re.sub(r"\s+", " ", str(p.get("text") or "")).strip()[:900]
        if not um or not words or um.group(1) in seen_ids:
            continue
        seen_ids.add(um.group(1))
        tm = re.search(r"https?://(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/status/(\d{5,25})", str(p.get("to_url") or ""))
        kind = str(p.get("kind") or "post").strip().lower()
        out.append({"id": um.group(1), "url": f"https://x.com/elonmusk/status/{um.group(1)}",
                    "date": str(p.get("date") or "")[:10], "text": words, "about_ai": bool(p.get("about_ai")),
                    "topic": re.sub(r"\s+", " ", str(p.get("topic") or "")).strip()[:40],
                    "kind": kind if kind in ("post", "reply", "quote") else "post",
                    "to_handle": (tm.group(1) if tm else str(p.get("to_handle") or "").lstrip("@"))[:15],
                    "to_url": f"https://x.com/{tm.group(1)}/status/{tm.group(2)}" if tm else "",
                    "to_text": re.sub(r"\s+", " ", str(p.get("to_text") or "")).strip()[:900]})
    try:
        seen = max(len(out), int((raw or {}).get("seen") or 0))
    except (TypeError, ValueError):
        seen = len(out)
    return {"posts": out[:MAX_POSTS], "seen": seen}


def read_answers(posts: list, reader: Optional[Callable] = None) -> list:
    """The posts with the post each one answers or shows read from X's own public embed pages (no key, no paid
    call): "to_handle", "to_url", "to_text" are filled in or corrected from what X shows. A post X does not show
    keeps what the search said. `reader(ids)` -> {id: {text, links}} stands in for the pages in tests."""
    try:
        import explainer_postvideos as pv
    except ImportError:                 # (loaded outside the app: the search's words stand)
        return posts
    want = [p for p in posts if p.get("about_ai")][:MAX_READ] or posts[:MAX_READ]
    reader = reader or pv.read_embeds
    try:
        pages = reader([p["id"] for p in want])
    except Exception:  # noqa: BLE001 - no Chrome (the cloud app): the search's words stand
        return posts
    refs = {}
    for p in want:
        got = pv.parse_embed(p["id"], pages.get(p["id"]))
        if got["served"] and got["text"] and not p.get("text"):
            p["text"] = got["text"][:900]
        if got["refs"]:
            refs[p["id"]] = got["refs"][0]
    if refs:
        try:
            pages2 = reader([r["id"] for r in refs.values()])
        except Exception:  # noqa: BLE001
            pages2 = {}
        for p in want:
            r = refs.get(p["id"])
            if not r:
                continue
            other = pv.parse_embed(r["id"], pages2.get(r["id"]))
            p.update(kind="reply" if r["how"] == "reply" else "quote", to_handle=r["handle"], to_url=r["url"])
            if other["served"] and other["text"]:
                p["to_text"] = other["text"][:900]
                p["read"] = True                # (its words were read on X just now)
    return posts


def posts_sheet(found: dict) -> str:
    """THE POSTS sheet a writer gets ('' when no post was found)."""
    posts = (found or {}).get("posts") or []
    if not posts:
        return ""
    ai = [p for p in posts if p.get("about_ai")]
    topics: dict = {}
    for p in ai:
        topics[p.get("topic") or "other"] = topics.get(p.get("topic") or "other", 0) + 1
    rows = []
    for k, p in enumerate(ai or posts, 1):
        row = f'{k}. {p.get("date") or "this week"} - topic: {p.get("topic") or "other"} - Elon posted: "{p["text"]}" - {p["url"]}'
        if p.get("to_url") or p.get("to_text"):
            how = "He was answering" if p.get("kind") == "reply" else "He was showing (quoting)"
            row += (f'\n   {how} @{p.get("to_handle") or "another account"}'
                    + (f', who wrote: "{p["to_text"]}"' if p.get("to_text") else " (its words could not be read: do not quote it)")
                    + (f' - {p["to_url"]}' if p.get("to_url") else ""))
            if is_agree(p["text"]):
                row += "\n   (His whole answer is a one hundred: he agrees with that post.)"
        rows.append(row)
    counts = ", ".join(f"{t} ({n})" for t, n in sorted(topics.items(), key=lambda kv: -kv[1]))
    return ("THE POSTS (read from X just now for this script; the only posts and the only words the script may quote)\n"
            f"Posts of his seen for the last {DAYS} days: {found.get('seen') or len(posts)}. About AI: {len(ai)}."
            + (f" AI topics by number of posts: {counts}." if counts else "")
            + " These are counts of the posts the search showed, not of every post he made: put them in a "
              "[VERIFY BEFORE RENDER] note.\n" + "\n".join(rows) + "\n")


def weekly_brief(title: str, brief: str, log: Callable = lambda m: None, finder: Optional[Callable] = None,
                 reader: Optional[Callable] = None) -> str:
    """The brief of a weekly episode with the format's rules and THE POSTS sheet in front. The search is paid (one
    Grok call); reading the answered posts is not."""
    found = (finder or find_posts)()
    if found.get("error"):
        log(f"⚠️ Elon weekly: his posts were not searched ({found['error']}); the script is written from the brief.")
    if found.get("posts"):
        log(f"\U0001F4C5 Elon weekly: {len(found['posts'])} of his posts found for the last {DAYS} days, "
            f"{sum(1 for p in found['posts'] if p.get('about_ai'))} about AI. Reading the posts he answered…")
        found["posts"] = read_answers(found["posts"], reader)
        n = sum(1 for p in found["posts"] if p.get("to_text"))
        log(f"\U0001F4C5 Elon weekly: {n} post(s) he answered or quoted were read; the script quotes their key lines.")
    sheet = posts_sheet(found)
    head = WEEKLY_RULES + ("\n" + sheet if sheet else "")
    body = str(brief or "")
    if WEEKLY_MARK.lower() in body.lower()[:400]:
        body = re.sub(re.escape(WEEKLY_MARK), "", body, count=1, flags=re.I).lstrip(" .:\n")
    return head + ("\n" + body if body else "")
