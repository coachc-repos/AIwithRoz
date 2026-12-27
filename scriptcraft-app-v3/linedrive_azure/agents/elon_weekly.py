"""📅 The Elon weekly AI update: a weekly episode of what Elon Musk posted about AI on X.

The creator, 2026-12-19:
- "the idea generator needs to have the Elon's weekly AI post as an item so I can generate a new episode when I want."
- "The weekly script shouldn't have the Roz's verdict or call back. After the last chapter just conclude that that is
  it for this's week's elon AI update we will see you next week".
- 2026-12-20: "I don't see any dates in the script for the AI weekly elon episodes! we need to have a date range so I
  can track and we need to call out specific dates of specific posts", and "I'll need to select the latest week from
  the idea generator ... so I can at will generate OR simply add to a script one or two additional days during
  script editing". So: an episode has a WEEK (a first and a last day), picked in the Idea Generator and carried in
  the brief and the script as the line "WEEK: 2026-12-13 to 2026-12-20"; the Host says the range and the day of
  every post; and 📅 Add days on a weekly script reads the posts of more days and works them in (add_days_ask).
- "for the script generation, it needs to look at the tweets, the most important ones. Grab the excerpt from the most
  important tweets that Elon is replying to ... or gives a 100, which means he agrees with that tweet. Take a look at
  that tweet and grab the most significant line and make sure you're reading that line in the script and quoting that
  line in the script that gets generated."
- 2026-12-21: the opening is one Host block before Chapter 1. It starts with what these episodes are, then this
  week's highlights. There is no "Weekly Update" heading and no second Host block before Chapter 1. The subscribe
  line is not in the script: the video's subscribe slide, a quarter of the way in, says a report comes out every week.

How it works. The Idea Generator has a content lane for it; its ideas are this week's episode, titled "Elon on AI
This Week: ...". When a script with such a title (or the mark below in its brief) is created, the app first reads
the week: Grok searches X for his posts of the last seven days, and each post is read on X's public embed page to
find the post he answered or quoted and its words (explainer_postvideos). That sheet and the format's rules go at
the top of the brief, so every writer (Pro classic and the hosted agents) follows them.

Show his posts, on the week's date row, reads that week once and ranks the AI posts. Unticked posts travel with
the brief as "LEAVE OUT POSTS:" under the WEEK line and are dropped before THE POSTS sheet is built. Script
creation reuses the saved list, so it does not search X again. A week that was never opened is searched at script
creation, as before.
"""
from __future__ import annotations

import datetime as _dt
import json
import math
import os
import re
from pathlib import Path
from typing import Callable, Optional

WEEKLY_MARK = "ELON WEEKLY AI UPDATE"
TITLE_FORM = "Elon on AI This Week: "
# The hook's first spoken line: what these episodes are (the creator, 2026-12-20: the hook "needs to start with
# what we do in these episodes which is highlight everything in AI in Elon's eyes the last week").
OPEN_LINE = "Every week, we show you everything in AI through Elon Musk's eyes. Here is this week."
# The subscribe ask is not in the script (the creator, 2026-12-20: "get rid of this at the beginning of these
# script right before chapter 1 ... the call for subscribing at 25% as usual but a blurb about the weekly
# reports"): the explainer's own subscribe slide, a quarter of the way in, says these words in a weekly video.
SUBSCRIBE_LINE = ("Thank you for watching this far. We make one of these reports every week: everything Elon Musk "
                  "posted about AI in the last seven days. Subscribe and you will get the next one.")
HOOK_EXAMPLE = ("\"From December thirteenth to December twentieth, twenty twenty-six, we found forty three Elon Musk "
                "posts. Fifteen were about AI, and the biggest claim had no price. Grok Bot got five. Grok models and "
                "Cybercab, three each. On Monday, December fourteenth, he wrote that owning a car will be a choice. "
                "What does a ride cost?\"")
# The old opening's second Host block. A script that still has it is folded into the one hook, and this line is
# not spoken: the subscribe slide says the weekly words.
_OLD_UPDATE_LINE = ("This is our weekly update on Elon Musk and AI, and a new one comes out every week, so subscribe "
                    "and you will get the next one.")
# (the creator, 2026-12-21: "also make sure it encourage viewers to watch next week's update")
# (2026-12-22: its old first sentence, "That is it for this week's Elon AI update.", went when LAST_LINE came in:
# the same thing was said twice around the recap.)
CLOSE_LINE = ("Elon will post more about AI before next week is over, "
              "and we will go through all of it for you. Come back next week for the next update. "
              "We will see you next week.")
# The last post's passage ends on this line (the creator, 2026-12-22: "Always add 'and that was it for the week.'
# right after the last line of the last scene"). Then the recap, then CLOSE_LINE.
LAST_LINE = "And that was it for the week."
DAYS = 7
MAX_POSTS = 40              # posts asked of the search
MAX_READ = 14               # posts read on X's embed page for the post they answer
_TITLE_RE = re.compile(r"^\s*(?:title:\s*)?elon(?:\s+musk)?(?:['’]s)?\s+(?:on\s+)?ai\s+(?:this\s+week|weekly)\b", re.I | re.M)
_WEEK_RE = re.compile(r"\bWEEK:\s*(\d{4}-\d{2}-\d{2})\s*(?:to|-|–|until)\s*(\d{4}-\d{2}-\d{2})", re.I)
MAX_WEEK_DAYS = 21          # the longest stretch one search reads
_AGREE_RE = re.compile(r"^[\s\U0001F4AF!.]*\U0001F4AF[\s\U0001F4AF!.]*$")


def wants_weekly(*texts) -> bool:
    """Is this the weekly Elon update: its title form, or the mark in the brief?"""
    text = "\n".join(str(t or "") for t in texts)
    return WEEKLY_MARK.lower() in text.lower() or bool(_TITLE_RE.search(text))


def _day(value) -> Optional[_dt.date]:
    """A date from a date, a datetime or "YYYY-MM-DD" (None when it is none of those)."""
    if isinstance(value, _dt.datetime):
        return value.date()
    if isinstance(value, _dt.date):
        return value
    try:
        return _dt.date.fromisoformat(str(value or "").strip()[:10])
    except ValueError:
        return None


def week_range(start=None, end=None, today=None) -> tuple:
    """(first day, last day) of an episode's week. With nothing given: the latest week, the last 7 days up to
    today. The last day is never after today, the first never after the last, and the stretch is at most
    MAX_WEEK_DAYS days."""
    today = _day(today) or _dt.date.today()
    b = min(_day(end) or today, today)
    a = _day(start) or (b - _dt.timedelta(days=DAYS))
    a = min(a, b)
    return max(a, b - _dt.timedelta(days=MAX_WEEK_DAYS)), b


def week_of(*texts) -> Optional[tuple]:
    """The (first day, last day) a brief, an idea or a script carries in its "WEEK: ... to ..." line, or None."""
    for t in texts:
        m = _WEEK_RE.search(str(t or ""))
        if m and _day(m.group(1)) and _day(m.group(2)):
            a, b = _day(m.group(1)), _day(m.group(2))
            return (min(a, b), max(a, b))
    return None


def week_line(a, b) -> str:
    """The line that carries the week from the idea to the brief to the script: "WEEK: 2026-12-13 to 2026-12-20"."""
    return f"WEEK: {_day(a).isoformat()} to {_day(b).isoformat()}"


def day_words(d, year: bool = False) -> str:
    """A day as the Host says it: "Tuesday, December 16" ('' for no date)."""
    d = _day(d)
    return (f"{d:%A}, {d:%B} {d.day}" + (f", {d.year}" if year else "")) if d else ""


def week_words(a, b) -> str:
    """The week as the Host says it: "December 13 to December 20, 2026"."""
    a, b = _day(a), _day(b)
    return f"{a:%B} {a.day}" + (f", {a.year}" if a.year != b.year else "") + f" to {b:%B} {b.day}, {b.year}"


def set_week(text: str, a, b) -> str:
    """`text` (a brief or an idea's angle) with its WEEK line set to these days: the old line replaced, or the
    line put right after the series mark (or first when there is no mark)."""
    text, line = str(text or ""), week_line(a, b)
    if _WEEK_RE.search(text):
        return _WEEK_RE.sub(line, text, count=1)
    m = re.search(re.escape(WEEKLY_MARK) + r"[ .:]*\n?", text[:400], re.I)
    if m:
        return text[:m.end()].rstrip("\n") + "\n" + line + "\n" + text[m.end():]
    return line + ("\n" + text if text else "")


# Unticked posts from "Show his posts" (a status id each). The line sits under WEEK and is read back when the
# script is written, so those posts never reach THE POSTS sheet.
_LEAVE_LINE_RE = re.compile(r"(?m)^[ \t]*LEAVE OUT POSTS:[ \t]*[0-9][0-9, \t]*[ \t]*$")
_ID_RE = re.compile(r"\d{5,25}")


def _id_list(ids) -> list:
    """Status ids from a list, a comma-separated string, or one id. Anything else is dropped."""
    if ids is None:
        return []
    if isinstance(ids, str):
        return _ID_RE.findall(ids)
    out = []
    for i in ids:
        out.extend(_ID_RE.findall(str(i)))
    return out


def leave_out_line(ids) -> str:
    """`LEAVE OUT POSTS: 111,222` ('' when nothing is left out)."""
    clean, seen = [], set()
    for s in _id_list(ids):
        if s not in seen:
            seen.add(s)
            clean.append(s)
    return ("LEAVE OUT POSTS: " + ",".join(clean)) if clean else ""


def leave_out_ids(*texts) -> set:
    """The status ids a brief leaves out, from every LEAVE OUT POSTS line."""
    found = []
    for t in texts:
        for line in _LEAVE_LINE_RE.findall(str(t or "")):
            found.extend(_ID_RE.findall(line))
    return set(found)


def set_leave_out(text: str, ids) -> str:
    """`text` with its LEAVE OUT POSTS line set under the WEEK line. No ids removes the line."""
    text = _LEAVE_LINE_RE.sub("", str(text or ""))
    text = re.sub(r"\n{3,}", "\n\n", text)
    line = leave_out_line(ids)
    if not line:
        return text
    m = _WEEK_RE.search(text)
    if m:
        return text[:m.end()] + "\n" + line + text[m.end():]
    return line + ("\n" + text if text else "")


def without_posts(found: dict, ids) -> dict:
    """`found` with those status ids taken out of the posts, and `seen` lowered by how many went."""
    drop = set(_id_list(ids))
    if not drop:
        return found or {}
    posts = [p for p in ((found or {}).get("posts") or []) if str(p.get("id")) not in drop]
    removed = len((found or {}).get("posts") or []) - len(posts)
    try:
        seen = int((found or {}).get("seen") or 0)
    except (TypeError, ValueError):
        seen = len(posts) + removed
    if removed:
        seen = max(len(posts), seen - removed)
    return {**(found or {}), "posts": posts, "seen": seen}


EMOJI_RULE = (
    "- SAY THE REACTION, NOT THE EMOJI (the creator, 2026-12-22). When Elon's whole answer is an emoji, the Host says "
    "what he DID, in one short sentence with a plain verb: \"Elon laughed at it.\", \"Elon agreed.\", \"Elon applauded "
    "it.\", \"Elon sighed.\" The Host never names or describes the emoji (not \"a laughing face emoji\", not "
    "\"answered with only an emoji\"; the one exception is the \U0001F4AF, see the next rule) and never says both the emoji and what it means. One sentence, "
    "the reaction. The SCREEN shows the exact emoji character itself, as he posted it: in the production note for "
    "that post write the emoji character (for example \U0001F602 or \U0001F4AF) so the scene shows it, never a "
    "drawn face and never its name in words.\n"
    "- ONE POST AT A TIME, IN THIS ORDER (the creator, 2026-12-23: \"show the post, quote highlight, then commentary "
    "scene with a graphic in the scene of the associated post, then new post, and so on\"; a viewer who cannot tell "
    "which post a comment is about is lost). For every post: first the post itself (who posted, the day, the post on "
    "screen), then its key line quoted word for word, then the commentary on THAT post (what a word means, what it "
    "changes), and only then the next post. Never start commentary before its post is shown, never comment on two "
    "posts at once, and never leave commentary that belongs to no post between two posts. The first sentence of a "
    "post's part names the day, so every post's part starts on its own. The app puts a small tag of the post in the "
    "corner of each commentary scene.\n"
    "- KEEP EACH POST SHORT (the creator, 2026-12-23: \"there is a LOT of commentary scene for this one post -- make "
    "sure the script doesn't go in too much detail over one post as it will really make the overall video too "
    "long\"). After a post and its quoted line, the commentary on it is AT MOST THREE SENTENCES, about 40 spoken "
    "words: what one term means if a viewer needs it, and what the post changes for them. Only the week's lead post "
    "may have more, at most six sentences. No background history, no list of numbers from other sources, no second "
    "and third example, no walk through every reply. If a post needs more than that to make sense, say the one thing "
    "that matters and move on to the next post.\n"
    "- A \U0001F4AF IS SAID AS \"A ONE HUNDRED\" (the creator, 2026-12-23: say \"Elon gave a 100\" instead of saying \"he "
    "agrees\" over and over). When his whole answer is a \U0001F4AF, the Host says: \"Elon gave it a one hundred.\" "
    "(or \"Elon gave that post a one hundred.\"). Not \"Elon agreed\" and not \"Elon agrees\" for a \U0001F4AF, and no "
    "second sentence that explains it. Across the episode, do not end post after post on the same \"Elon agrees\": "
    "say what he did in the words that fit that answer.\n"
    "- A ONE-WORD ANSWER IS SAID THE SAME WAY (the creator, 2026-12-23: \"not say he replied 'yes' AND saying he "
    "agrees ... just say he agreed\"). When Elon's whole answer is a word or two (\"Yes\", \"True\", \"Exactly\", "
    "\"Wow\", \"Concerning\"), the Host says what he DID in one short sentence: \"Elon agreed.\", \"Elon disagreed.\" "
    "The Host does not read the word out and then say what it means (never: Elon replied with one word: \"Yes.\" Elon "
    "agrees.). The SCREEN shows his exact reply text as he posted it: write it in the production note for that post.\n"
)
WEEKLY_RULES = (
    WEEKLY_MARK + " (the creator's format for this weekly series, 2026-12-19. Where the golden reference, the channel "
    "playbook or the channel script rules say something else, THESE RULES WIN):\n"
    "- WHAT IT IS: a report of what Elon Musk posted about AI on X this week. It tells the week. It does not argue a "
    "side, and it has no verdict.\n"
    f"- THE TITLE: \"{TITLE_FORM}\" and then the week's lead story in 4 to 7 words.\n"
    "- THE WEEK AND ITS DATES (the creator, 2026-12-20: \"we need to have a date range so I can track and we need to "
    "call out specific dates of specific posts\"). THE POSTS sheet gives the week's first and last day. Right under "
    "the title, before the first heading, put this production note on its own, with the sheet's WEEK line copied "
    "exactly: [PRODUCTION BEGIN] WEEK: YYYY-MM-DD to YYYY-MM-DD [PRODUCTION END]. In the hook the Host says the week "
    "out loud (\"From December 13 to December 20, ...\"). Every post the Host names is named with its day, as the "
    "sheet gives it: \"On Tuesday, December 16, Elon posted: ...\". When the sheet gives the day of the post he "
    "answered, say it when it is a different day. Never say a date the sheet does not give, never \"earlier this "
    "week\" or \"a few days ago\" in place of the day, and no post from outside the week.\n"
    "- THE HOOK, the first spoken lines, is the only Host block before Chapter 1. It has two parts. FIRST the Host "
    "says what these episodes are, exactly: \""
    + OPEN_LINE + "\" THEN, in the same Host block, a quick run of this week's highlights, in this order: the week "
    "(its first and last day), how many posts he made and how many of them were about AI, the top AI topics with how "
    "many posts each got, then the one post that stands out, with its day, and the question it leaves open. Short "
    "sentences, counts first, no warm-up between the two parts. An example of the form (never copy its words or its "
    "numbers): "
    + HOOK_EXAMPLE + " Say only the counts THE POSTS sheet gives, and put [VERIFY BEFORE RENDER] with those counts "
    "in the production notes. The hook's length limit is for the highlights; the first line is on top of it. Say the "
    "dates and the counts the way they are spoken, with no contractions and no dashes. Do not promise what the viewer "
    "will learn or have by the end, and do not say \"by the end\", \"you will learn\" or \"you will know\".\n"
    "- NOTHING OF YOURS BETWEEN THE HOOK AND THE FIRST CHAPTER: no \"Weekly Update\" section, no second Host block, "
    "no line about the series, no subscribe ask. You write the first chapter right after the hook. (The app itself "
    "adds one short passage about the hosts there: do not write it.) The Title line, the metadata and the WEEK "
    "production note stay where they are and are not a Host block. No standalone intro bumper. The Host never says "
    "\"subscribe\" anywhere in the script: the video's own subscribe moment, a quarter of the way in, says that a "
    "report comes out every week.\n"
    "- FOUR OR FIVE PARTS, NOT ONE POST AFTER ANOTHER (the creator, 2026-12-21: \"make sure to break up the video a "
    "bit given it is one post after another (possibly grouping them) maybe in 4 or 5 parts\"). The body is 4 or 5 "
    "chapters, each a PART of the week with a story of its own, never more than 5 and never one chapter a post. "
    "Group the week's AI posts into those parts: the topic with the most posts is the first part; topics with one "
    "or two posts are put together with the topic they belong with (two products of one company, a claim and the "
    "post that answers it, the same question asked twice) or into one last part of the week's smaller posts. Each "
    "part's heading names what the part is about in the viewer's words. Each part is built like this: (1) OPEN it in "
    "one or two sentences that say what this part is about and how many posts are in it, before any post is read; "
    "(2) tell its posts as ONE story, in the order that makes the story clear (the claim, then the post that adds "
    "to it or answers it), and say in a plain sentence what links one post to the next (\"Two days later he went "
    "further.\", \"The same day a user pushed back.\"); never three posts in a row in the same form (\"On Monday "
    "he posted ... On Tuesday he posted ... On Wednesday he posted ...\"); (3) for each post: his own words, word "
    "for word, with the day, what it refers to, what changes for a normal viewer, and what the post does not say; "
    "a small post gets one or two sentences, the part's main post gets the room; (4) END the part with one sentence "
    "that states what its posts say when they are put side by side (facts only, no opinion, no verdict), then one "
    "short sentence that leads into the next part. The parts are about the same length, except that the first may "
    "be longer.\n"
    "- THE POST HE ANSWERED. When his post is a reply to another post, shows (quotes) another post, or is only a "
    "\U0001F4AF (a one hundred: he agrees with that post), the other post is the story. Read it in THE POSTS sheet, "
    "pick its most significant line (the claim or the number his answer turns on), and the Host SAYS that line word "
    "for word and says who wrote it (Dylan Barket wrote: \"...\"). Then the Host says what Elon answered (Elon "
    "replied: \"...\"; for a \U0001F4AF: Elon gave it a one hundred; see SAY THE REACTION, NOT THE EMOJI). Do this for the "
    "most important answered posts of the week: at least one in every part that has one. Right before each, "
    "inside [PRODUCTION BEGIN] / [PRODUCTION END], put: [QUOTE / RESOLVE] Author - \"the exact line\" - post on X, "
    "date - link of that post. Never change a quoted word, and never quote a line that is not in THE POSTS sheet.\n"
    "- WHO WROTE IT, AND WHAT ELON DID WITH IT (the creator, 2026-12-21: \"add that 'elon replied to or forwarded or "
    "commented' on post that you are talking about as they aren't done by him. It needs to be clear when he agrees "
    "... that is the whole point of the weekly reports\"). Many posts in this report were written by someone else. "
    "Never let a viewer think Elon wrote a post he did not write. EVERY time the Host talks about a post by another "
    "account, the Host says three things in plain words, in this order: (1) who wrote it (\"Dylan Barket wrote: "
    "...\"); (2) what Elon did with it, with the right verb from THE POSTS sheet: he replied to it, he shared it "
    "with his own words (a quote post), he reposted it, or he reacted to it with no words of his own; (3) HIS STANCE, as its own "
    "short sentence: \"Elon agrees.\", \"Elon praises it.\", \"Elon laughed at it.\", \"Elon disagrees: he "
    "wrote ...\", or, when his answer does not show it, \"He did not say if he agrees.\" Read the stance from "
    "his answer: a one hundred (say \"Elon gave it a one hundred.\", which is his stance: no \"Elon agrees.\" after it), a bullseye, a thumbs up, a check mark, \"Yes\", \"True\" or \"Exactly\" = he "
    "agrees; a fire or applause = he praises it; a laughing face = he finds it funny (not the same as agreeing); a "
    "thinking face, eyes, \"Interesting\" or \"Concerning\" = he points at it without saying he agrees; \"No\" "
    "or \"False\" = he disagrees. Where the sheet says what his whole answer means, use that. Never guess a stance "
    "the answer does not show, and never say only \"Elon posted\" for words another account wrote. The same holds "
    "on screen: a production note for such a post names the author and says \"Elon replied\" or \"Elon shared\".\n"
    + EMOJI_RULE +
    "- AN ANSWER IS TOLD ONLY WITH THE POST IT ANSWERS (the creator, 2026-12-23). The sheet lists only answers whose "
    "other post was read. If you still meet an answer of Elon's with no words of the post it answers, LEAVE IT OUT "
    "of the script: no passage, no card, no count for it.\n"
    "- NEVER TALK ABOUT THE SEARCH (the creator, 2026-12-21, of a card that read \"Not found in our search\" and a "
    "Host line \"Our search did not show what that post answered\": \"is that a script bug???\"). The viewer never "
    "hears or sees how this script was made. No spoken line and no production note says \"our search\", \"we "
    "found\" as a search result, \"did not load\", \"not found\", \"could not be read\" or anything like it "
    "(the hook's count of posts is the one exception). When THE POSTS sheet says the words of the post he answered "
    "could not be read, do this: say what Elon wrote and that it was a reply to that account (\"Elon replied to "
    "Systems Arthur: ...\"), quote nothing from the other post, ask for NO card, placeholder or note for it, and do "
    "not say why. If his reply cannot be understood without the missing post, leave that post out of the script.\n"
    "- EVERY post the script names has its link in a production note: [SRC: link]. The explainer shows the real post "
    "from it and pulls the video the post answers.\n"
    "- THE CLOSE (the creator, 2026-12-21: \"make sure there is a very quick summary so the ending isn't so "
    "abrupt\"; 2026-12-22: \"Always add 'and that was it for the week.' right after the last line of the last "
    "scene\" and \"a slide right before the thank you scene recaping what we went over as a whole very briefly\"). "
    "The very last sentence of the last part, right after the last post is told, is exactly: \"" + LAST_LINE + "\" "
    "It is said once in the script, there and nowhere else. "
    "After the last part comes a very quick recap, in its own short section headed \"The Week in Short\": "
    "the Host opens with \"So, this week in short:\" and then names the week's main points, one short sentence a "
    "part, three to five sentences in all and no more than about 60 words. Each sentence says what Elon posted or "
    "did, as a fact the script already told (\"He said Grok Bot users must pay enough or let Grok train on their "
    "data.\"). Nothing new, no quote read again in full, no opinion and no verdict. Right after the recap the Host "
    "says exactly: \"" + CLOSE_LINE + "\" and the script ends there. No Roz's verdict, no \"my call\", no prediction, no percentage bet, no call back to the hook, no closing "
    "question, no \"tell me in the comments\", and no heading named Verdict, Call Back, Prediction or "
    "Recommendation.\n")

def hook_rule() -> str:
    """The weekly hook's form, for a writer of hooks that does not see the weekly rules (the hook picker)."""
    return ("THIS VIDEO IS THE " + WEEKLY_MARK + ": a report of what Elon Musk posted about AI on X in one week. It "
            "takes no side. EVERY hook starts with this line, exactly: \"" + OPEN_LINE + "\" Then a quick run of this "
            "week's highlights: the week (its first and last day), how many posts he made and how many were about "
            "AI, the top AI topics with how many posts each got, then the one post that stands out, with its day, "
            "and the question it leaves open. The hooks differ in the post they end on and in the order of the "
            "topics, never in the first line. Use only the counts, days and posts the brief or the script gives. An "
            "example of the form (never copy its words or its numbers): " + HOOK_EXAMPLE + " The length limit is for "
            "the highlights; the first line is on top of it.")


IDEA_LANE = (
    "CONTENT LANE - " + WEEKLY_MARK + " (this lane wins over every rule here about taking a side, a verdict, a "
    "prediction or a breakout format): every idea is THE WEEK'S episode of the channel's weekly series on what Elon "
    "Musk posted about AI on X. Search X first for the posts @elonmusk made in {week} (only those days), and the web for what "
    "each one refers to. Each idea is the same weekly episode led by a different top story of his week, so the "
    "creator picks the lead. Every title starts \"" + TITLE_FORM + "\" and then names the lead story in 4 to 7 words "
    "(\"Elon on AI This Week: EU Approves Tesla FSD, Wheel Stays\"). Every angle starts with the line \"{week_line}.\" and then names the week's AI topics in order "
    "of how many posts each got, the post he answered or gave a \U0001F4AF that matters most, and the links of the "
    "posts. It reports the week: no side, no verdict, no prediction. Every post named is real, carries the day it was posted "
    "(inside that week) and its link.\n\n")


def idea_lane(start=None, end=None) -> str:
    """The Idea Generator's lane text for one week (the latest week when no days are given)."""
    a, b = week_range(start, end)
    return IDEA_LANE.replace("{week_line}", week_line(a, b)).replace("{week}", "the week of " + week_words(a, b))

BRIEF_FORMAT = (
    "THIS BRIEF IS FOR THE " + WEEKLY_MARK + ". Its first line is exactly \"" + WEEKLY_MARK + "\" and its second line is the week, exactly as given: \"{week_line}\" "
    "(" + "{week}). It reports what "
    "Elon Musk posted about AI on X this week: it takes no side and builds to no verdict (where the instructions "
    "above ask for a side, winners and losers or a verdict, leave that out). The opening paragraph names the week's "
    "lead story and the other AI topics of his week in order of how many posts each got. 2026 TOUCHPOINTS lists the "
    "posts of that week only, each with its day (weekday and date) and its link, and for a reply, a quote or a \U0001F4AF the post it answers. "
    "The brief also proposes the script's 4 or 5 PARTS: for each, a short name and the posts that go into it (small topics "
    "grouped with the topic they belong with, or into one last part of smaller posts), the biggest topic first.\n\n")


def brief_format(start=None, end=None) -> str:
    """The brief's format text for one week (the latest week when no days are given)."""
    a, b = week_range(start, end)
    return BRIEF_FORMAT.replace("{week_line}", week_line(a, b)).replace("{week}", week_words(a, b))


# What a short answer of his says about the post he answered (the creator, 2026-12-21: "It needs to be clear when
# he agrees with a '100' emoticon, an other emoticons who we know his stance on the posts that is the whole point
# of the weekly reports"). Only an answer that is nothing but the mark (and a few short words) is read this way:
# a longer answer says its own stance in its words.
_STANCE_MARKS = (
    ("\U0001F4AF", "a one hundred: he agrees with that post"),
    ("\U0001F3AF", "a bullseye: he says that post is exactly right"),
    ("\U0001F525", "a fire: he praises that post"),
    ("\U0001F44D", "a thumbs up: he agrees with that post"),
    ("\U0001F44F", "applause: he praises that post"),
    ("\u2705", "a check mark: he says that post is right"),
    ("\U0001F602", "a laughing face: he finds that post funny (say he laughed; do not say he agrees unless his words do)"),
    ("\U0001F923", "a laughing face: he finds that post funny (say he laughed; do not say he agrees unless his words do)"),
    ("\U0001F914", "a thinking face: he questions that post (say he did not say whether he agrees)"),
    ("\U0001F440", "a pair of eyes: he points at that post (say he did not say whether he agrees)"),
    ("\U0001F62C", "a grimace: that post worries him (say he did not say more)"),
    ("\u203C", "exclamation marks: a strong reaction (say he did not say whether he agrees)"),
)
_STANCE_WORDS = (
    (r"(?:yes|yeah|yup|yep|true|exactly|correct|right|absolutely|indeed|accurate|agreed|100%)", "he agrees with that post"),
    (r"(?:no|false|wrong|not true|nope|incorrect)", "he disagrees with that post"),
    (r"(?:wow|whoa|!+)", "a strong reaction (say he did not say whether he agrees)"),
    (r"(?:interesting|hmm+|concerning|troubling)", "he takes note of that post (say he did not say whether he agrees)"),
    (r"(?:cool|nice|great|awesome|congrats|congratulations|impressive|amazing|good|well said)", "he praises that post"),
)


# An emoji is said as what he did (user, 2026-12-22: "when talking about posts that elon using a emoticon just say he
# 'laughed' or 'sighed' or whatever the emoticon represents but then show the EXACT emoticon on the screen don't also
# say the emoticon shape AND say what it means as well").
_EMOJI_SAID_RE = re.compile(
    r"(?:(?<=[.!?\"”])\s+|(?<=Host:)\s*|^)(?:Elon|He|Musk|Elon Musk)\s+(?:answered|replied|responded|reacted)(?:\s+to\s+(?:it|that|the post))?\s+with\s+"
    r"(?:only\s+|just\s+)?(?:an?|one|two|three)\s+[\w' -]{0,40}?\b(?:emojis?|emoticons?)\b[^.!?]*[.!?]"
    r"(?=\s+(?:Elon|He)\s+(?:laugh|agree|prais|applaud|found|finds|cheer|sigh|disagree|did not say|likes|liked))", re.I | re.M)


# A one-word answer too (user, 2026-12-23: "elon is saying 'yes' and not say he replied 'yes' AND saying he agrees - it
# is the same with emoticon - we just need to show the emoticon or the actual reply text ... and just say he agreed").
_WORD_SAID_RE = re.compile(
    r"(?:(?<=[.!?\"”])\s+|(?<=Host:)\s*|^)(?:Elon|He|Musk|Elon Musk)\s+(?:answered|replied|responded|wrote back|wrote|said|shared\s+(?:it|that|the post))"
    r"(?:\s+to\s+(?:it|that|the post))?(?:\s+(?:with|in)\s+(?:only\s+|just\s+)?(?:one|a single|two|a|his own)\s+words?|\s+simply|\s+only|\s+just)?"
    r"\s*[:,]?\s*[\"“][^\"”\s]{1,24}[\"”]\.?"
    r"(?=\s+(?:Elon|He)\s+(?:laugh|agree|prais|applaud|found|finds|cheer|sigh|disagree|did not say|likes|liked))", re.I | re.M)
# A one hundred that is explained ("answered with a one hundred symbol, which means he agrees. Elon agrees.") is said
# as the creator asked: "Elon gave it a one hundred."
_HUNDRED_SAID_RE = re.compile(
    r"(?:Elon|He|Musk|Elon Musk)\s+(?:answered|replied|responded|reacted)(?:\s+to\s+(?:it|that|the post))?\s+with\s+(?:only\s+|just\s+)?"
    r"a\s+(?:one hundred|100|hundred points?)(?:\s+(?:symbol|emoji|emoticon|mark))?[^.!?]*[.!?](?:\s+(?:Elon|He)\s+agree[sd]?(?:\s+with\s+(?:it|that post|the post))?\.)?", re.I)


def emoji_said_fix(text: str) -> str:
    """Take out a sentence that names the emoji ("Elon answered with only a laughing face emoji.") or reads out a
    one-word answer ("Elon replied with one word: "Yes."") when the next sentence already says what he did ("He
    laughed at the post.", "Elon agrees."). Other text is not touched."""
    if not text:
        return text
    out = _HUNDRED_SAID_RE.sub("Elon gave it a one hundred.", str(text))
    return _WORD_SAID_RE.sub("", _EMOJI_SAID_RE.sub("", out)).lstrip()


def stance(text: str) -> str:
    """What a short answer says about the post it answers: "a one hundred: he agrees with that post", ... or ''
    (an answer with words of its own, or a mark this app does not know)."""
    raw = " ".join(str(text or "").split())
    if not raw or len(raw) > 40:
        return ""
    for mark, says in _STANCE_MARKS:
        if mark in raw and len(re.sub(r"[^A-Za-z]", "", raw)) <= 12:
            return says
    bare = re.sub(r"[\s.!]+$", "", raw).strip().lower()
    for words, says in _STANCE_WORDS:
        if re.fullmatch(words, bare) or re.fullmatch(words, raw.strip().lower()):
            return says
    return ""


def is_agree(text: str) -> bool:
    """Is the post only a \U0001F4AF (a one hundred: he agrees with the post he answers)?"""
    return bool(_AGREE_RE.match(str(text or "")))


def _grok_key() -> str:
    return (os.getenv("XAI_API_KEY") or os.getenv("GROK_API_KEY") or "").strip().strip('"').strip("'")


def find_posts(days: int = DAYS, model: str = "", start=None, end=None) -> dict:
    """{"posts": [{url, date, text, about_ai, topic, kind, to_handle, to_url, to_text}], "seen": how many of his
    posts the search showed}: his posts of the last `days` days (or from `start` to `end`, both days included), found by Grok searching X.
    "start"/"end" (dates) say which days were read. One paid Grok call.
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
    a, b = week_range(start, end) if (start or end) else week_range(_dt.date.today() - _dt.timedelta(days=days))
    since = _dt.datetime.combine(a, _dt.time.min)
    now = _dt.datetime.combine(b, _dt.time.max)
    ask = (f"Read the posts @elonmusk made on X from {since:%B %d, %Y} to {now:%B %d, %Y} (his own posts, his replies "
           "and the posts he quoted). Search several times so you see as many of them as you can.\n"
           "Return one JSON object: {\"seen\": the number of his posts from those days that you saw in search "
           f"results, \"posts\": [up to {MAX_POSTS} of them, every post about AI first (AI models, Grok, xAI, Tesla "
           "self-driving, robots, chips, compute, the AI race, other AI companies), newest first]}. "
           "Leave out every post made before or after those days. Each post is an "
           "object with: url (the post's own link, https://x.com/elonmusk/status/...), date (YYYY-MM-DD), text (his "
           "exact words; a one hundred emoji stays an emoji), about_ai (true or false), topic (2 to 4 words; the same "
           "words for posts on the same subject), kind (\"post\", \"reply\" or \"quote\"), views (the view count as a "
           "number when the search result shows one, otherwise leave it out), importance (a whole number from 0 to 5 "
           "for how much this post matters in a weekly AI report: 5 is a major claim, a number or an announcement, "
           "0 is a one-word or emoji reaction), and for a reply or a "
           "quote: to_handle (who he answered, without @), to_url (that post's link) and to_text (that post's exact "
           "words, as far as you can read them). Only posts you saw in a search result, with their real links. "
           "Return only the JSON object.")
    try:
        client = xai_sdk.Client(api_key=key)
        chat = client.chat.create(model=model or os.getenv("IDEA_GROK_MODEL", "grok-4.5"), temperature=0.1,
                                  tools=[x_search(from_date=since, to_date=now + _dt.timedelta(seconds=1),
                                                  allowed_x_handles=["elonmusk"])], max_turns=8)
        chat.append(_sys("You read posts on X and report them exactly. You answer with one JSON object only."))
        chat.append(_usr(ask))
        text = (getattr(chat.sample(), "content", "") or "").strip()
    except Exception as e:  # noqa: BLE001 - the script is still written, from the brief alone
        return {"posts": [], "seen": 0, "error": str(e).replace(key, "***")[:160], "start": a, "end": b}
    return in_week(clean_posts(text), a, b)


def in_week(found: dict, a, b) -> dict:
    """The search's posts with the week on them, and without the posts dated outside it (a post with no date
    stays: the search was asked for those days only)."""
    a, b = _day(a), _day(b)
    posts = [p for p in (found or {}).get("posts") or [] if not _day(p.get("date")) or a <= _day(p["date"]) <= b]
    return {**(found or {}), "posts": posts, "seen": max(len(posts), int((found or {}).get("seen") or 0)),
            "start": a, "end": b}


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
        row = {"id": um.group(1), "url": f"https://x.com/elonmusk/status/{um.group(1)}",
               "date": str(p.get("date") or "")[:10], "text": words, "about_ai": bool(p.get("about_ai")),
               "topic": re.sub(r"\s+", " ", str(p.get("topic") or "")).strip()[:40],
               "kind": kind if kind in ("post", "reply", "quote") else "post",
               "to_handle": (tm.group(1) if tm else str(p.get("to_handle") or "").lstrip("@"))[:15],
               "to_url": f"https://x.com/{tm.group(1)}/status/{tm.group(2)}" if tm else "",
               "to_text": re.sub(r"\s+", " ", str(p.get("to_text") or "")).strip()[:900]}
        views = _view_count(p.get("views"))
        if views is not None:
            row["views"] = views
        hint = _importance_hint(p.get("importance"))
        if hint is not None:
            row["importance"] = hint
        out.append(row)
    try:
        seen = max(len(out), int((raw or {}).get("seen") or 0))
    except (TypeError, ValueError):
        seen = len(out)
    return {"posts": out[:MAX_POSTS], "seen": seen}


def _view_count(value):
    """A view count from a number or "1.2M" / "8,400" (None when the search did not give one)."""
    if value is None or value is False or value == "" or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        n = int(value)
        return n if n >= 0 else None
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*([kKmM])?", str(value).strip().replace(",", ""))
    if not m:
        return None
    n = float(m.group(1))
    unit = (m.group(2) or "").lower()
    if unit == "k":
        n *= 1000
    elif unit == "m":
        n *= 1_000_000
    return int(n)


def _importance_hint(value):
    """Grok's 0-5 hint from the same search (None when it gave none, or a number outside 0-5)."""
    if value is None or value is False or value == "" or isinstance(value, bool):
        return None
    try:
        n = int(round(float(value)))
    except (TypeError, ValueError):
        return None
    return n if 0 <= n <= 5 else None


# Importance, with no extra search. Reach is 40% when the week has view counts (log scale against the top post).
# The search usually has no views: substance and kind are then rescaled to the whole score (35 and 25 out of 60).
# Substance is his words: length, plus a claim, a number, or an announcement. A reply or a quote can borrow a
# share of the post he answered, because that post is the story. Kind is his own post 1, a quote 0.8, a reply 0.6.
# Three words or fewer, or only an emoji, takes 15 off. A 0-5 hint from the same search nudges the score by a
# little when it is present; the score stands without it.
REACH_WEIGHT = 0.40
SUBSTANCE_WEIGHT = 0.35
KIND_WEIGHT = 0.25
THIN_PENALTY = 15
LOW_SCORE = 40          # under this, the picker starts the post unticked
HIGH_SCORE = 70
KIND_FACTOR = {"post": 1.0, "quote": 0.8, "reply": 0.6}
OTHER_SUBSTANCE = 0.55  # how much of the answered post's substance a reply or a quote may borrow
_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:['’][A-Za-z0-9]+)?")
_NUMBER_RE = re.compile(r"(?<![A-Za-z])(?:\$\s*)?\d[\d,]*(?:\.\d+)?%?")
_ANNOUNCE_RE = re.compile(
    r"\b(?:announc\w*|launch(?:e[ds]|ing)?|releas\w*|introduc\w*|unveil\w*|now available|shipping|"
    r"roll(?:ing|ed)? out|coming soon)\b", re.I)
_CLAIM_RE = re.compile(
    r"\b(?:will|won'?t|cannot|can'?t|must|should|means?|because|proves?|shows?|never|always|cheaper|faster|"
    r"worse|better)\b", re.I)


def word_count(text: str) -> int:
    """Words in his post (an emoji-only post has none)."""
    return len(_WORD_RE.findall(str(text or "")))


def is_thin(text: str) -> bool:
    """Three words or fewer, or nothing but emoji (\"Yes\", \"💯\")."""
    raw = str(text or "").strip()
    if not raw or word_count(raw) <= 3:
        return True
    return not re.search(r"[A-Za-z0-9]", raw)


def substance_score(text: str) -> float:
    """0 to 1 from length, and from a claim, a number, or an announcement."""
    raw = str(text or "")
    n = word_count(raw)
    if n <= 3 or not re.search(r"[A-Za-z0-9]", raw):
        base = 0.05
    elif n <= 12:
        base = 0.35
    elif n <= 40:
        base = 0.65
    else:
        base = 0.85
    bonus = 0.0
    if _NUMBER_RE.search(raw):
        bonus += 0.15
    if _ANNOUNCE_RE.search(raw):
        bonus += 0.20
    elif _CLAIM_RE.search(raw) and n >= 8:
        bonus += 0.10
    return min(1.0, base + bonus)


def _substance_phrase(text: str) -> str:
    """A short reason for the substance part of a score."""
    n = word_count(text)
    if n > 40:
        length = "a long post"
    elif n > 12:
        length = "a full post"
    elif n > 3:
        length = "a short post"
    else:
        length = "only a few words"
    extras = []
    if _ANNOUNCE_RE.search(str(text or "")):
        extras.append("an announcement")
    elif _CLAIM_RE.search(str(text or "")) and n >= 8:
        extras.append("a claim")
    if _NUMBER_RE.search(str(text or "")):
        extras.append("a number")
    return ", ".join([length, *extras])


def _clamp_score(raw: float) -> int:
    return max(0, min(100, int(math.floor(float(raw) + 0.5))))


def _hint_nudge(value):
    """(hint 0-5 or None, points to add). 0 takes 10 off, 5 adds 10, 2 or 3 stays near the rule."""
    hint = _importance_hint(value)
    if hint is None:
        return None, 0
    return hint, int(round((hint - 2.5) * 4))


def score_post(post: dict, reach=None) -> dict:
    """{score, band, why, keep} for one post. `reach` is 0-1 against the week's top views, or None when this
    week has no view counts (substance and kind are rescaled). `keep` is false under LOW_SCORE."""
    kind = str((post or {}).get("kind") or "post").strip().lower()
    if kind not in KIND_FACTOR:
        kind = "post"
    his = str((post or {}).get("text") or "")
    other = str((post or {}).get("to_text") or "")
    content = substance_score(his)
    borrowed = False
    if kind in ("reply", "quote") and other.strip():
        borrowed_sub = OTHER_SUBSTANCE * substance_score(other)
        if borrowed_sub > content:
            content = borrowed_sub
            borrowed = True
    thin = is_thin(his)
    factor = KIND_FACTOR[kind]
    if reach is None:
        raw = 100.0 * (content * SUBSTANCE_WEIGHT + factor * KIND_WEIGHT) / (SUBSTANCE_WEIGHT + KIND_WEIGHT)
    else:
        raw = 100.0 * (REACH_WEIGHT * float(reach) + SUBSTANCE_WEIGHT * content + KIND_WEIGHT * factor)
    if thin:
        raw -= THIN_PENALTY
    hint, nudge = _hint_nudge((post or {}).get("importance"))
    if hint is not None:
        raw += nudge
    score = _clamp_score(raw)
    band = "High" if score >= HIGH_SCORE else "Medium" if score >= LOW_SCORE else "Low"
    label = {"post": "Own post", "quote": "Quote", "reply": "Reply"}[kind]
    bits = [label]
    if thin:
        bits.append("three words or fewer, or only an emoji (−15)")
    else:
        bits.append(_substance_phrase(his))
    if borrowed:
        bits.append("the post he answered is " + _substance_phrase(other))
    if reach is not None:
        bits.append(f"reach {_clamp_score(float(reach) * 100)}% of this week's top")
    if hint is not None:
        bits.append(f"Grok hint {hint}/5 ({nudge:+d})")
    return {"score": score, "band": band, "why": " · ".join(bits), "keep": score >= LOW_SCORE}


def _reaches(posts: list) -> dict:
    """Index -> 0-1 reach, log of views against the top post. {} when fewer than half the posts have a view
    count, or every count is 0: the score is then rescaled without reach."""
    vals = []
    for p in posts:
        v = p.get("views")
        if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
            vals.append(v)
    if len(vals) < max(1, (len(posts) + 1) // 2) or not vals or max(vals) <= 0:
        return {}
    top = max(vals)
    out = {}
    for i, p in enumerate(posts):
        v = p.get("views")
        if isinstance(v, int) and not isinstance(v, bool) and v >= 0:
            out[i] = math.log1p(v) / math.log1p(top)
        else:
            out[i] = 0.0
    return out


def rank_posts(posts: list) -> list:
    """The posts with score, band, why and keep, highest score first (then the later day)."""
    rows = [dict(p) for p in (posts or []) if isinstance(p, dict)]
    reaches = _reaches(rows)
    scored = []
    for i, p in enumerate(rows):
        scored.append({**p, **score_post(p, reaches.get(i))})
    scored.sort(key=lambda p: (p["score"], str(p.get("date") or ""), str(p.get("id") or "")), reverse=True)
    return scored


def cache_dir() -> Path:
    """Where a week's posts are saved. ELON_WEEKLY_CACHE wins; otherwise next to the settings file."""
    env = (os.getenv("ELON_WEEKLY_CACHE") or "").strip()
    if env:
        return Path(env).expanduser()
    settings = (os.getenv("SCRIPTCRAFT_SETTINGS_FILE") or "").strip()
    base = Path(settings).expanduser().resolve().parent if settings else (Path.home() / ".scriptcraft")
    return base / "elon_week_cache"


def _cache_file(start, end) -> Path:
    a, b = week_range(start, end)
    return cache_dir() / f"{a.isoformat()}_{b.isoformat()}.json"


def save_week_posts(start, end, found: dict) -> None:
    """Save the search result for this week so script creation does not search again."""
    a, b = week_range(start, end)
    path = _cache_file(a, b)
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"start": a.isoformat(), "end": b.isoformat(),
               "seen": (found or {}).get("seen") or 0, "posts": (found or {}).get("posts") or []}
    path.write_text(json.dumps(payload), encoding="utf-8")


def load_week_posts(start, end):
    """The saved search for this week, or None."""
    path = _cache_file(start, end)
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(raw, dict) or not isinstance(raw.get("posts"), list):
        return None
    return raw


def posts_for_picker(start=None, end=None, refresh: bool = False, finder: Optional[Callable] = None) -> dict:
    """The week's AI posts, ranked for the picker. The saved list is used unless `refresh` (or there is none).
    `finder(start, end)` stands in for the paid search in tests. One search is saved; a later call for the same
    week does not search again."""
    a, b = week_range(start, end)
    cached = None if refresh else load_week_posts(a, b)
    from_cache = bool(cached and cached.get("posts") and not cached.get("error"))
    if from_cache:
        found = cached
    else:
        found = finder(a, b) if finder else find_posts(start=a, end=b)
        if (found or {}).get("posts") and not (found or {}).get("error"):
            save_week_posts(a, b, found)
        from_cache = False
    posts = [p for p in ((found or {}).get("posts") or []) if isinstance(p, dict)]
    ai = rank_posts([p for p in posts if p.get("about_ai")])
    return {"posts": ai, "seen": (found or {}).get("seen") or 0, "start": a, "end": b,
            "from_cache": from_cache, "error": (found or {}).get("error") or "",
            "other": len(posts) - len([p for p in posts if p.get("about_ai")])}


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
                p["to_date"] = embed_day(pages2.get(r["id"])) or p.get("to_date") or ""
                p["read"] = True                # (its words were read on X just now)
    return posts


def with_their_post(posts: list) -> "tuple[list, list]":
    """(the posts the episode can tell, the answers left out). An answer of Elon's is told only with the post it
    answers (the creator, 2026-12-23, of a card reading "What it answered: not in our search": "if search cannot find
    the post for one Elon is answering DO NOT INCLUDE it in the script OR video -- that doesn't make sense!!"). A
    reply or a quote whose other post has no words here goes: it is not in the sheet, not counted, not offered."""
    keep, gone = [], []
    for p in posts or []:
        answers = str(p.get("kind") or "").lower() in ("reply", "quote", "repost", "share") or p.get("to_handle") or p.get("to_url")
        (gone if answers and not str(p.get("to_text") or "").strip() else keep).append(p)
    return keep, gone


_EMBED_DAY_RE = re.compile(r"·\s*([A-Z][a-z]{2})[a-z]*\.?\s+(\d{1,2}),\s*(\d{4})")


def embed_day(page) -> str:
    """The day X's embed page shows for a post ("3:21 PM · Dec 12, 2026") as "2026-12-12" ('' when it shows none)."""
    m = _EMBED_DAY_RE.search(str((page or {}).get("text") or "") if isinstance(page, dict) else str(page or ""))
    if not m:
        return ""
    try:
        return _dt.datetime.strptime(f"{m.group(1)} {m.group(2)} {m.group(3)}", "%b %d %Y").date().isoformat()
    except ValueError:
        return ""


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
    a, b = week_range(found.get("start"), found.get("end"))
    for k, p in enumerate(ai or posts, 1):
        day = f'{day_words(p.get("date"))} ({p["date"]})' if _day(p.get("date")) else "day not known (do not say a date for it)"
        row = f'{k}. {day} - topic: {p.get("topic") or "other"} - Elon posted: "{p["text"]}" - {p["url"]}'
        if p.get("to_url") or p.get("to_text"):
            how = "He was answering" if p.get("kind") == "reply" else "He was showing (quoting)"
            row += (f'\n   {how} @{p.get("to_handle") or "another account"}'
                    + (f', who wrote: "{p["to_text"]}"' if p.get("to_text") else " (its words could not be read: do not quote it, ask for no card for it, and never tell the viewer it could not be read)")
                    + (f' (posted {day_words(p["to_date"])})' if _day(p.get("to_date")) else "")
                    + (f' - {p["to_url"]}' if p.get("to_url") else ""))
            if is_agree(p["text"]):
                row += "\n   (His whole answer is a one hundred: he agrees with that post.) (The Host says: Elon gave it a one hundred.)"
            elif stance(p["text"]):
                row += f"\n   (His whole answer is {stance(p['text'])}.)"
            row += ("\n   SAY WHO DID WHAT: @" + str(p.get("to_handle") or "another account") + " wrote that post, not Elon. Elon "
                    + ("replied to it" if p.get("kind") == "reply" else "shared it with his own words (a quote post)") + ".")
        rows.append(row)
    counts = ", ".join(f"{t} ({n})" for t, n in sorted(topics.items(), key=lambda kv: -kv[1]))
    leave = leave_out_line((found or {}).get("leave_out") or [])
    return ("THE POSTS (read from X just now for this script; the only posts and the only words the script may quote)\n"
            f"{week_line(a, b)} (say it as: {week_words(a, b)})\n"
            + (leave + "\n" if leave else "")
            + f"Posts of his seen from {week_words(a, b)}: {found.get('seen') or len(posts)}. About AI: {len(ai)}."
            + (f" AI topics by number of posts: {counts}." if counts else "")
            + " These are counts of the posts the search showed, not of every post he made: put them in a "
              "[VERIFY BEFORE RENDER] note.\n" + "\n".join(rows) + "\n")


def weekly_brief(title: str, brief: str, log: Callable = lambda m: None, finder: Optional[Callable] = None,
                 reader: Optional[Callable] = None) -> str:
    """The brief of a weekly episode with the format's rules and THE POSTS sheet in front. The search is paid (one
    Grok call) unless Show his posts already saved this week; reading the answered posts is not. Posts named in
    LEAVE OUT POSTS are dropped before the sheet, so the script and its counts never see them."""
    a, b = week_of(brief) or week_range()
    if finder:
        found = finder()
    else:
        cached = load_week_posts(a, b)
        if cached and cached.get("posts") and not cached.get("error"):
            found = cached
            log(f"\U0001F4C5 Elon weekly: reusing {len(cached['posts'])} posts already read for "
                f"{week_words(a, b)} (no new search).")
        else:
            found = find_posts(start=a, end=b)
    found = {**found, "start": found.get("start") or a, "end": found.get("end") or b}
    if found.get("error"):
        log(f"⚠️ Elon weekly: his posts were not searched ({found['error']}); the script is written from the brief.")
    left = leave_out_ids(brief)
    if left and found.get("posts"):
        before = len(found["posts"])
        found = without_posts(found, left)
        dropped = before - len(found["posts"])
        if dropped:
            log(f"\U0001F4C5 Elon weekly: {dropped} post(s) left out of the script (unticked for this week).")
    if found.get("posts"):
        log(f"\U0001F4C5 Elon weekly: {len(found['posts'])} of his posts found for {week_words(a, b)}, "
            f"{sum(1 for p in found['posts'] if p.get('about_ai'))} about AI. Reading the posts he answered…")
        found["posts"] = read_answers(found["posts"], reader)
        found["posts"], _gone = with_their_post(found["posts"])
        if _gone:
            log(f"\U0001F4C5 Elon weekly: {len(_gone)} answer(s) are left out: the post each one answers could not be read.")
        n = sum(1 for p in found["posts"] if p.get("to_text"))
        log(f"\U0001F4C5 Elon weekly: {n} post(s) he answered or quoted were read; the script quotes their key lines.")
    found = {**found, "leave_out": sorted(left)}
    sheet = posts_sheet(found)
    leave = leave_out_line(left)
    head = WEEKLY_RULES + "\n" + (sheet or (f"{week_line(a, b)} (say it as: {week_words(a, b)})\n"
                                            + (leave + "\n" if leave else "")))
    body = str(brief or "")
    if WEEKLY_MARK.lower() in body.lower()[:400]:
        body = re.sub(re.escape(WEEKLY_MARK), "", body, count=1, flags=re.I).lstrip(" .:\n")
    body = _WEEK_RE.sub("", body, count=1).lstrip(" .:\n")          # (the sheet has the week's line)
    body = _LEAVE_LINE_RE.sub("", body).lstrip("\n")                # (the sheet carries the same line)
    return head + ("\n" + body if body else "")


def script_week(script: str) -> Optional[tuple]:
    """The week a weekly script covers, from its WEEK line (None for a script written before the line existed)."""
    return week_of(script)


def more_days(script: str, today=None) -> tuple:
    """The days 📅 Add days offers first: from the day after the script's last day up to today (the last two
    days when the script has no WEEK line or already reaches today)."""
    today = _day(today) or _dt.date.today()
    wk = script_week(script)
    if wk and wk[1] < today:
        return max(wk[1] + _dt.timedelta(days=1), today - _dt.timedelta(days=MAX_WEEK_DAYS)), today
    return today - _dt.timedelta(days=1), today


def add_days_ask(script: str, found: dict) -> tuple:
    """(the change request for the script refiner, the script's new week) to work the posts of more days into a
    weekly script. `found` is find_posts' answer for those days, with the answered posts read. ('', week) when
    the days have no post about AI that the script does not already carry."""
    a, b = week_range(found.get("start"), found.get("end"))
    old = script_week(script)
    new = (min(old[0], a), max(old[1], b)) if old else (a, b)
    have = set(re.findall(r"/status/(\d{5,25})", str(script or "")))
    fresh = [p for p in (found.get("posts") or []) if p.get("id") not in have]
    ai = [p for p in fresh if p.get("about_ai")]
    if not ai:
        return "", new
    sheet = posts_sheet({**found, "posts": fresh, "seen": len(fresh)})
    line = week_line(*new)
    return (
        "ADD MORE DAYS TO THIS WEEKLY EPISODE. The script reports what Elon Musk posted about AI on X in one week. "
        f"Work in his posts from {week_words(a, b)}, which THE POSTS sheet below lists. Change nothing else.\n"
        f"1. THE WEEK. The episode now covers {week_words(*new)}. "
        + ("Change the production note with the WEEK line to: " if old else
           "Right under the title, before the first heading, add this production note: ")
        + f"[PRODUCTION BEGIN] {line} [PRODUCTION END]. In the hook the Host says the week as "
        f"\"From {week_words(*new).rsplit(',', 1)[0]}\"; correct every place the script says the week's days. The hook "
        f"stays the one Host block before Chapter 1. Its first line stays, or is added when it is not there: "
        f"\"{OPEN_LINE}\" When the script has a \"Weekly Update\" section or a second Host block before Chapter 1, "
        "take that section out. The Host does not say subscribe.\n"
        f"2. THE COUNTS. The sheet's counts are for the added days only ({len(fresh)} more posts seen, {len(ai)} "
        "about AI). Add them to the counts the hook says (posts in all, posts about AI, posts for each topic) and "
        "keep the [VERIFY BEFORE RENDER] note with the new counts. Put the topics in the hook in the new order "
        "when the order changes.\n"
        "3. THE POSTS. Each new post about AI goes into the part (chapter) its topic belongs to, where it fits the "
        "part's story, with a sentence that links it to the post before it. A topic that fits no part goes into the "
        "last part of smaller posts; only when the script has fewer than five parts may it get a new part right before the "
        "close. For each: the Host says its day (\"On Saturday, December 20, Elon posted: ...\"), his words word "
        "for word, what it refers to and what changes for a normal viewer. When he answered, quoted or gave a "
        "one hundred to another post, the Host first says that post's most significant line word for word and who "
        "wrote it, then what Elon did with it (replied to it, shared it, or, for an emoji, the reaction itself: he laughed, he agreed; never the emoji's name) and his stance in "
        "one short sentence (\"Elon agrees.\" / \"He did not say if he agrees.\"), with [QUOTE / RESOLVE] Author - \"the exact line\" - post on X, date - link in a production "
        "note right before it. Every new post has [SRC: its link] in a production note.\n"
        "4. DATES. Where a post already in the script is named without its day and its day is known from the "
        "script's own notes, add the day. Never say a date that is not in the script or in the sheet.\n"
        "5. Quote only words that are in the sheet. No verdict, no prediction, no side. The close stays the last "
        f"line, word for word: \"{CLOSE_LINE}\"\n\n" + sheet), new


# A Host label, with or without bold markers, and any words on that same line.
_HOST_LINE = re.compile(r"^\s*(?:\*\*|__)?\s*Host\s*(?:\*\*|__)?\s*:\s*(.*)$", re.I)
# The first chapter, or the hosts' passage the app inserts just before it. Everything above that is the opening.
_CHAPTER1 = re.compile(
    r"^(?:#{1,6}\s+)?(?:\*\*\s*)?Heading\s*:\s*Chapter\s+1\b|^(?:#{1,6}\s+)?Chapter\s+1\b",
    re.I,
)
_HOSTS_HEAD = re.compile(
    r"^(?:#{1,6}\s+)?(?:\*\*\s*)?Heading\s*:\s*Who We Are\b",
    re.I,
)
# The heading the old format put between the hook and Chapter 1. It is removed.
_WEEKLY_HEAD = re.compile(
    r"^(?:#{1,6}\s+)?(?:\*\*\s*)?Heading\s*:\s*Weekly\s+Update\s*\**\s*$",
    re.I,
)
# A line that ends the opening Host block: the title block, a rule, a heading, a trailing section.
_PREAMBLE_BOUNDARY = re.compile(
    r"^(?:_{5,}\s*$|={3,}|(?:#{1,6}\s+)\S|(?:\*\*\s*)?Heading\s*:|"
    r"(?:Title|Script-?ID|Script-?Version|Script\s*Type|Duration|Audience|Tone|Generated|FINAL\s+HOOK)\s*:)",
    re.I,
)


def _opening_cut(lines: list) -> Optional[int]:
    """The line where the opening ends: the hosts' passage if the app already added it, else Chapter 1.
    None when this script has neither, so a later chapter is not rewritten."""
    for i, line in enumerate(lines):
        stripped = line.strip()
        if _HOSTS_HEAD.match(stripped) or _CHAPTER1.match(stripped):
            return i
    return None


def _region_ends(line: str) -> bool:
    """Does this line start something that is not the rest of the current Host block?"""
    stripped = line.strip()
    return bool(_HOST_LINE.match(stripped) or _PREAMBLE_BOUNDARY.match(stripped))


def _region_parts(region: list) -> tuple:
    """(spoken words, production lines) of one Host block. The Host label itself is not returned."""
    spoken, kept, in_prod = [], [], False
    first = _HOST_LINE.match(region[0].strip()) if region else None
    if first and first.group(1).strip():
        spoken.append(first.group(1).strip())
    for line in region[1:]:
        stripped = line.strip()
        if in_prod:
            kept.append(line)
            if "[PRODUCTION END]" in stripped.upper():
                in_prod = False
            continue
        if not stripped:
            continue
        if "[PRODUCTION BEGIN]" in stripped.upper() or stripped.upper().startswith("[PRODUCTION"):
            in_prod = True
            kept.append(line)
            if "[PRODUCTION END]" in stripped.upper():
                in_prod = False
            continue
        if stripped.startswith("["):
            kept.append(line)
            continue
        spoken.append(stripped)
    return re.sub(r"\s+", " ", " ".join(spoken)).strip(), kept


def _sentence_lines(text: str) -> list:
    """Spoken text as one sentence a line (the house Host shape)."""
    return [p.strip() for p in re.split(r"(?<=[.!?])\s+", (text or "").strip()) if p.strip()]


def _compose_opening(spoken: str) -> str:
    """The series line, then this week's tease. A subscribe sentence is left out: the slide says that."""
    text = re.sub(r"\s+", " ", spoken or "").strip()
    for fixed in (OPEN_LINE, _OLD_UPDATE_LINE):
        text = text.replace(fixed, " ")
    kept = [sent for sent in _sentence_lines(text) if not re.search(r"\bsubscribe\b", sent, re.I)]
    text = re.sub(r"^(?:[.,;:]+\s*)+", "", " ".join(kept)).strip()
    return OPEN_LINE + (" " + text if text else "")


def shape_opening(script: str) -> str:
    """A weekly script whose opening is one Host block: the series line, then this week's tease. A second Host
    block before Chapter 1 (the old "Weekly Update" section, including its subscribe line) is folded in or dropped.
    Anything that is not a weekly script, or that has no Chapter 1 yet, is returned unchanged. Running it again
    changes nothing."""
    script = str(script or "")
    if not script.strip() or not (wants_weekly(script) or week_of(script)):
        return script
    lines = script.split("\n")
    cut = _opening_cut(lines)
    if cut is None:
        return script
    pre, post = lines[:cut], lines[cut:]
    regions = []
    i = 0
    while i < len(pre):
        if _HOST_LINE.match(pre[i].strip()):
            start = i
            i += 1
            while i < len(pre) and not _region_ends(pre[i]):
                i += 1
            regions.append((start, i))
        else:
            i += 1
    if not regions:
        return script
    spoken_parts, kept_first = [], []
    for n, (start, end) in enumerate(regions):
        spoken, kept = _region_parts(pre[start:end])
        if spoken:
            spoken_parts.append(spoken)
        if n == 0:
            kept_first = kept
        else:
            kept_first.extend(kept)
    while kept_first and not kept_first[0].strip():
        kept_first.pop(0)
    opening = _compose_opening(" ".join(spoken_parts))
    new_region = ["Host:"] + _sentence_lines(opening)
    if kept_first:
        new_region.append("")
        new_region.extend(kept_first)
    drop = set()
    for start, end in regions[1:]:
        drop.update(range(start, end))
    for n, line in enumerate(pre):
        if _WEEKLY_HEAD.match(line.strip()):
            drop.add(n)
    out = []
    i = 0
    while i < len(pre):
        if i == regions[0][0]:
            out.extend(new_region)
            i = regions[0][1]
            continue
        if i in drop:
            i += 1
            continue
        out.append(pre[i])
        i += 1
    # Collapse only the opening. Chapter text stays as the writer left it.
    pre_text = re.sub(r"\n{3,}", "\n\n", "\n".join(out)).rstrip("\n")
    text = pre_text + "\n" + "\n".join(post)
    if script.endswith("\n") and not text.endswith("\n"):
        text += "\n"
    elif not script.endswith("\n") and text.endswith("\n"):
        text = text[:-1]
    return text


# ---------------------------------------------------------------------------------------------
# ➕ Posts missed while the episode was being edited (the creator, 2026-12-21: "I'd like to be able to add the current
# posts that I missed that day that are not in the script as it take a while to edit sometimes so I want to look at
# X, grab those posts, generate the script, and add them as scenes to the episode I'm working on"). In the Explainer
# of a weekly episode: Grok reads his posts for the days asked for, the ones the script does not have are listed,
# and for each one picked Claude writes a short passage by the weekly rules. The app adds each passage to the video
# as a new scene with its own voice (the narration is not read again), so the rest of the episode stays as edited.
LATE_MAX = 8                    # passages added in one go
LATE_WORDS = (40, 90)           # spoken words a passage
LATE_HEADING = "More Posts This Week"
LATE_PAUSE = 1.0            # seconds of silence after the last new scene
# The last scene before the thank-you ends on this line (user, 2026-12-22: "Always add 'and that was it for the week.'
# right after the last line of the last scene. Make sure to add this to the last slide on new posts we add later and
# take it off the former last slide if it is there").
LATE_LAST_LINE = LAST_LINE
_LATE_LAST_RE = re.compile(r"\s*\bAnd that was it for the week[.!]?", re.I)


# A post added later is told in two or three scenes, not one long one (the creator, 2026-12-23: "you can see the drop
# off in animations and assets for slides at the end given they were added posts later. we need to fix that"; each
# added post was one scene of 25 to 35 seconds, against about 8 seconds a scene before). The passage is cut at
# sentence ends: the post and its quote; what Elon did with it; what it is about.
_SPLIT_REACT_RE = re.compile(r"^(?:Elon|He|Musk|Elon Musk)\b[^.!?\"“]{0,60}?\b(?:replied|answered|added|laughed|agreed|agrees|gave|praised|praises|"
                             r"applauded|disagree[ds]?|shared it|shared that|responded|reacted|wrote back|did not say)\b", re.I)
_SPLIT_ABOUT_RE = re.compile(r"^(?:The post|This post|That post|This is|That is|It is about|He is (?:talking|commenting|pointing|responding|"
                             r"confirming|encouraging|saying|warning)|He shared it to)\b", re.I)
SPLIT_MIN_WORDS = 45            # a passage shorter than this stays one scene
SPLIT_FIRST_MAX = 36            # words: a longer first part gives its opening sentence a scene of its own
SPLIT_PART_MIN = 8              # words: a shorter part joins the part beside it


def _sentences(text: str) -> list:
    """The passage's sentences; a sentence end inside a quotation does not end the sentence."""
    out, cur, deep = [], "", False
    t = " ".join(str(text or "").split())
    for i, ch in enumerate(t):
        cur += ch
        if ch in "“":
            deep = True
        elif ch in "”":
            deep = False
        elif ch == '"':
            deep = not deep
        nxt = t[i + 1:i + 2]
        if not deep and nxt in ("", " ") and (ch in ".!?" or (ch in '"”' and cur.rstrip('"”')[-1:] in ".!?")):
            if cur.strip():
                out.append(cur.strip())
            cur = ""
    if cur.strip():
        out.append(cur.strip())
    return out


def split_passage(text: str) -> list:
    """The passage as the scenes it is told in: [text, ...] (one item when it is short or has no clear parts).
    Joined with spaces, the parts are the passage, word for word."""
    whole = " ".join(str(text or "").split())
    sents = _sentences(whole)
    if len(whole.split()) < SPLIT_MIN_WORDS or len(sents) < 3 or is_recap(whole):
        return [whole] if whole else []
    react = next((i for i, x in enumerate(sents) if i >= 1 and _SPLIT_REACT_RE.match(x)), None)
    about = next((i for i, x in enumerate(sents) if i >= 1 and (react is None or i > react) and _SPLIT_ABOUT_RE.match(x)), None)
    cuts = {i for i in (react, about) if i}
    first_end = min(cuts) if cuts else len(sents)
    # (the post's own part is long when its quote is: who posted and when is a scene, the quoted words the next)
    if first_end >= 2 and len(" ".join(sents[:first_end]).split()) > SPLIT_FIRST_MAX and len(sents[0].split()) >= SPLIT_PART_MIN:
        cuts.add(1)
    cuts = sorted(cuts)
    parts = [" ".join(sents[a:b]) for a, b in zip([0] + cuts, cuts + [len(sents)])]
    k = 0
    while len(parts) > 1 and k < len(parts):             # a part too short to be a scene joins its neighbour
        if len(parts[k].split()) < SPLIT_PART_MIN:
            if k + 1 < len(parts):
                parts[k:k + 2] = [parts[k] + " " + parts[k + 1]]
            else:
                parts[k - 1:k + 1] = [parts[k - 1] + " " + parts[k]]
                k -= 1
            continue
        k += 1
    return parts


def part_note(k: int, parts: list) -> str:
    """What Claude is told when it makes the scene of part `k`: its place in the post's telling."""
    if len(parts) < 2:
        return ""
    whole = " ".join(parts)
    mine = parts[k]
    if _SPLIT_ABOUT_RE.match(mine):
        role = "this part says what the post is about, for a viewer new to it: show that subject (a thing, a logo, a figure), not the post card again."
    elif _SPLIT_REACT_RE.match(mine):
        role = "this part is what Elon did with the post: his exact reply text or emoji, large, is the picture; the post may stay small beside it."
    elif k == 0 and len(parts) > 1 and not re.search(r"[\"“]", mine):
        role = "this part says who posted and when: show the person or the account and the day (a calendar), and the post coming up."
    else:
        role = "this part is the post's quoted words: the post itself is the picture, large."
    return (f"This scene is part {k + 1} of {len(parts)} scenes that tell ONE post, back to back. The whole telling is: \"{whole[:1400]}\" "
            "Show ONLY what this part's words say, and make it a different picture from the other parts: " + role)


def is_recap(text: str) -> bool:
    """Is this the week's quick recap ("So, this week in short: ...")?"""
    # (it can open with the week's closing line, when a post's video is the last thing before it: explainer_postorder)
    return bool(re.match(r"\s*(?:and that was it for the week[.!]?\s*)?(?:so,?\s+)?this week in short\b", str(text or ""), re.I))


_MON3 = ("Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec")
_RANGE_RE = re.compile(r"(>\s*)((?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? \d{1,2}(?:, \d{4})?"
                       r"\s*(?:to|through|–|—|-|&ndash;|&mdash;)\s*"
                       r"(?:(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]*\.? )?\d{1,2}(?:, \d{4})?)(\s*<)", re.I)
_RECAP_KICKER_RE = re.compile(r">\s*this week in short\s*<", re.I)


def range_label(a, b) -> str:
    """'Dec 13 to 24, 2026' (one month) or 'Dec 27 to Jan 2, 2027'."""
    if (a.year, a.month) == (b.year, b.month):
        return f"{_MON3[a.month - 1]} {a.day} to {b.day}, {b.year}"
    return f"{_MON3[a.month - 1]} {a.day} to {_MON3[b.month - 1]} {b.day}, {b.year}"


def recap_dates(section: str, a, b) -> str:
    """The recap slide ("This week in short") with its date range set to the days the episode covers now (user,
    2026-12-24: "the date range on the top right must be correct this one stops at Dec 20 and we went to Dec 24th":
    posts of later days were added after the slide was made). Any other section comes back as it is."""
    if not a or not b or not _RECAP_KICKER_RE.search(section or ""):
        return section
    return _RANGE_RE.sub(lambda m: m.group(1) + range_label(a, b) + m.group(3), section, count=1)


def without_last_line(text: str) -> str:
    return _LATE_LAST_RE.sub("", str(text or "")).strip()


def with_last_line(text: str) -> str:
    return (without_last_line(text) + " " + LATE_LAST_LINE).strip()


def has_last_line(text: str) -> bool:
    return bool(_LATE_LAST_RE.search(str(text or "")))          # (never "late": the creator does not want the posts called late)


def late_new(script: str, found: dict) -> list:
    """His posts in `found` that the script does not carry (by their status id), the ones about AI first, each
    with `day` (as the Host says it)."""
    have = set(re.findall(r"/status/(\d{5,25})", str(script or "")))
    out = []
    for post in (found or {}).get("posts") or []:
        pid = str(post.get("id") or "")
        if not pid:
            m = re.search(r"/status/(\d{5,25})", str(post.get("url") or ""))
            pid = m.group(1) if m else ""
        if not pid or pid in have or any(o["id"] == pid for o in out):
            continue
        out.append({**post, "id": pid, "day": day_words(post.get("date")), "stance": stance(post.get("text"))})
    out.sort(key=lambda o: (not o.get("about_ai"), str(o.get("date") or "")))
    return out


def late_ask(posts: list, first: bool = True) -> tuple:
    """(system, user) for the passages of these posts: one passage a post, as JSON."""
    system = (
        "You write short passages for a narrated weekly YouTube report of what Elon Musk posted about AI on X. "
        "These are more posts of the same week, for the same report. For EACH post in THE POSTS sheet "
        f"write one passage the Host says, {LATE_WORDS[0]} to {LATE_WORDS[1]} spoken words, in plain short "
        "sentences a general viewer follows, with no metaphor and no opinion. Rules for every passage:\n"
        "- Say the post's day as the sheet gives it (\"On Sunday, December 20, ...\"). Never a date the sheet does "
        "not give.\n"
        "- His own words are quoted word for word. Numbers and dates are written the way they are said.\n"
        "- When the post answers or shares another account's post: say who wrote that post and its key line word for "
        "word, then what Elon did with it (he replied to it, he shared it with his own words, or, when his whole answer "
        "is an emoji, the reaction itself in one verb: \"Elon laughed at it.\", \"Elon applauded it.\"; for a \U0001F4AF: \"Elon gave it a one hundred.\" (not \"Elon agrees\"); for a one-word answer such as \"Yes\": \"Elon agreed.\", without reading the word out; never the emoji's "
        "name or shape, and never both the emoji and what it means), then his stance as its own short sentence (\"Elon agrees.\", \"Elon praises it.\", \"He "
        "did not say if he agrees.\"). Use what the sheet says his answer means. Never let a viewer think Elon "
        "wrote a post he did not write.\n"
        "- Then one sentence on what it refers to or what changes for a normal viewer. No verdict, no prediction.\n"
        "- Never talk about a search, a tool, or a post that could not be read. When the sheet says the answered "
        "post's words could not be read, say only that Elon replied to that account and what he wrote.\n"
        # (the creator, 2026-12-21: "I don't want this": no sentence that says the posts came in late or were added)
        "- The passages play one after another inside the episode, like its other posts. NEVER say or hint that "
        "these posts came in late, were added, were missed or came after the report was put together: no \"a few "
        "more posts came in\", no \"one more\", no \"late\", no \"update\". EVERY passage starts with "
        "its own post's day, weekday and date (\"On Monday, December 21, Elon ...\"; for a second post of a day "
        "\"Also on Monday, December 21, ...\"). Never \"The same day\", \"That day\", \"Later\" or \"He also "
        "posted\" in place of the day: the app puts each post in its topic's part of the episode, so the passage "
        "before it there can be about another day.\n"
        "Reply with JSON only: {\"passages\": [{\"id\": the post's id from the sheet, \"text\": the passage}]}, "
        "one entry for every post, in the sheet's order.")
    rows = []
    for k, post in enumerate(posts, 1):
        row = (f'{k}. id {post["id"]} - {post.get("day") or "day not known (say no date)"} - topic: {post.get("topic") or "other"} - '
               f'Elon posted: "{post.get("text") or ""}" - {post.get("url") or ""}')
        if post.get("to_url") or post.get("to_text") or post.get("to_handle"):
            how = "He was answering" if post.get("kind") == "reply" else "He was showing (quoting)"
            row += (f'\n   {how} @{post.get("to_handle") or "another account"}'
                    + (f', who wrote: "{post["to_text"]}"' if post.get("to_text") else " (its words could not be read: do not quote it and do not say so)")
                    + f'\n   @{post.get("to_handle") or "another account"} wrote that post, not Elon.')
            if post.get("stance"):
                row += f"\n   (His whole answer is {post['stance']}.)"
        rows.append(row)
    return system, "THE POSTS\n" + "\n".join(rows)


def late_parse(reply: str, posts: list) -> list:
    """[{id, url, text}] from Claude's reply, in the posts' order: only the posts asked for, each once, with words."""
    m = re.search(r"\{.*\}", str(reply or ""), re.S)
    try:
        data = json.loads(m.group(0)) if m else {}
    except ValueError:
        data = {}
    by = {}
    for row in data.get("passages") or []:
        if isinstance(row, dict) and str(row.get("id") or "") and str(row.get("text") or "").strip():
            by.setdefault(str(row["id"]), " ".join(str(row["text"]).split()))
    return [{"id": post["id"], "url": post.get("url") or "", "text": by[post["id"]], "day": post.get("day") or ""}
            for post in posts if post["id"] in by]


def late_script_block(passages: list, first: bool = True) -> str:
    """The passages as a part of the script (each with its post's link in a production note), to be kept with the
    video's script so the app reads and shows these posts."""
    rule = "_" * 60
    out = [f"Heading: {LATE_HEADING}"] if first else []
    for ps in passages:
        out += ["[PRODUCTION BEGIN]", f"[SRC: {ps['url']}]", "[ON SCREEN / RESOLVE] The post itself, large, with its day.",
                "[PRODUCTION END]", "Host:", ps["text"], ""]
    return "\n".join(out).rstrip() + "\n" + rule + "\n"


# ---------------------------------------------------------------------------
# The count up front, after posts are added (user, 2026-12-22: "make sure when we're adding posts and adding
# scenes because of those posts that the count up front reflects that as well"). Asked how, the user picked:
# the hook counts the AI posts the episode covers ("we cover twenty four Elon Musk posts about AI"; the "found"
# total goes, since no true total is known after adding), the week's last day moves to the last added post's
# day, and the chapter line "five of the fifteen AI posts" loses its total. The chapter counts stay.
_ONES = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
_TENS = ["", "", "twenty", "thirty", "forty", "fifty", "sixty", "seventy", "eighty", "ninety"]
_ORD_ONES = ["", "first", "second", "third", "fourth", "fifth", "sixth", "seventh", "eighth", "ninth", "tenth", "eleventh",
             "twelfth", "thirteenth", "fourteenth", "fifteenth", "sixteenth", "seventeenth", "eighteenth", "nineteenth"]
_MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
                "November", "December"]


def num_words(n: int) -> str:
    """24 -> "twenty four" (0 to 999), the way the weekly scripts spell a count."""
    n = int(n)
    if n < 20:
        return _ONES[n]
    if n < 100:
        return _TENS[n // 10] + ("" if n % 10 == 0 else " " + _ONES[n % 10])
    return _ONES[n // 100] + " hundred" + ("" if n % 100 == 0 else " " + num_words(n % 100))


def words_num(text: str) -> Optional[int]:
    """"twenty four" / "twenty-four" / "24" -> 24; None when the words are no count."""
    t = str(text or "").strip().lower().replace("-", " ")
    if re.fullmatch(r"\d{1,3}", t):
        return int(t)
    total = 0
    for w in t.split():
        if w == "and":
            continue
        if w == "hundred":
            total = (total or 1) * 100
        elif w in _ONES:
            total += _ONES.index(w)
        elif w in _TENS and w:
            total += _TENS.index(w) * 10
        else:
            return None
    return total if t else None


def spoken_day(d) -> str:
    """date -> "December twenty-first", as the Host says a day."""
    n = d.day
    if n < 20:
        o = _ORD_ONES[n]
    elif n % 10 == 0:
        o = {20: "twentieth", 30: "thirtieth"}[n]
    else:
        o = ("twenty-" if n < 30 else "thirty-") + _ORD_ONES[n % 10]
    return f"{_MONTH_NAMES[d.month - 1]} {o}"


_CNT = r"([A-Za-z]+(?:[ -][A-Za-z]+){0,3}|\d{1,3})"
_FOUND_RE = re.compile(r"\bwe found " + _CNT + r" Elon Musk posts\b", re.I)
_COVER_RE = re.compile(r"\bwe cover " + _CNT + r" Elon Musk posts about AI\b", re.I)
_ABOUT_RE = re.compile(r"^\s*" + _CNT + r" were about AI\b(.*)$", re.I | re.S)      # (what follows it in the scene is kept: ", and")
_OF_THE_RE = re.compile(r"\bof the " + _CNT + r" AI posts\b", re.I)
_RANGE_END_RE = re.compile(r"(\bFrom [A-Z][a-z]+ [\w-]+ to )([A-Z][a-z]+ [\w-]+)", re.I)
ALL_IN_LINE = "All of them are in this episode"


MORE_KEY = "more_posts"          # the value the topic chart's bar for the added posts shows
_TOPIC_PH_RE = re.compile(r'data-ph="([a-z0-9_]+_posts)"')


def late_post_scenes(script: str, late: list, hidden=()) -> list:
    """Of the scenes added from later posts, one per POST that is in the episode: a post told in two or more scenes
    counts once (the scene that starts its passage), and a post whose first scene is hidden is left out."""
    hidden = {str(x) for x in hidden or ()}
    norm = lambda t: " ".join(str(t or "").split()).lower()[:48]            # noqa: E731
    block = str(script or "").split(f"Heading: {LATE_HEADING}", 1)
    starts = {norm(m.group(1)) for m in re.finditer(r"^Host:\s*\n(.+)$", block[1], re.M)} if len(block) > 1 else set()
    starts.discard("")
    out = []
    for v in late or []:
        if str(v.get("id")) in hidden:
            continue
        if starts and norm((v.get("talk") or {}).get("text")) not in starts:
            continue
        out.append(v)
    return out


def topic_chart(html: str) -> Optional[tuple]:
    """(the scene that holds the chart of posts by topic, True when it has the bar for the added posts already), or
    None. The chart is the hook's scene with the most topic counts (three or more)."""
    best = None
    for m in re.finditer(r'<section\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</section>', html or "", re.S):
        keys = set(_TOPIC_PH_RE.findall(m.group(2)))
        n = len(keys - {MORE_KEY, "ai_posts"})
        if n >= 3 and (best is None or n > best[2]):
            best = (m.group(1), MORE_KEY in keys, n)
    return (best[0], best[1]) if best else None


# ---------------------------------------------------------------------------
# 📊 The posts by topic, after posts are added (user, 2026-12-23: "spread the categories and update the scene that
# mean the numbers e.g. scene s033 says there is 3 posts for cybercab but there are 4. YOU NEED TO ALWAYS UPDATE THE
# TOTAL POST, their groups on the bar chart each week, and the scene that talk about the number of posts for the next
# group about to be shown"). Every added post is given one of the script's topics (or none: "other"); a topic's
# count is the count the script was written with plus its added posts; the hook's lines and every chapter line say
# the new counts, and the chart's bars show them.
_NUM_WORDS = (r"(?:(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[ -](?:one|two|three|four|five|six|seven|eight|nine))?"
              r"|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|\d{1,3})")
_NUM_WORD_RE = re.compile(r"\b" + _NUM_WORDS + r"\b", re.I)
_TOPIC_LINE_RE = re.compile(r"^\s*((?:[A-Z][\w'’.-]*)(?: [\w'’.-]+){0,4}?) got (" + _NUM_WORDS + r")((?: of the [\w -]+?)? (?:AI )?)(posts?)\b", re.I)
TOPIC_OTHER = "other"


def topic_keys(values: dict) -> list:
    """The values that are a topic's count of posts ("grok_bot_posts"), in the order they are kept."""
    return [k for k in (values or {}) if str(k).endswith("_posts") and k not in ("ai_posts", "posts_found", MORE_KEY)]


def _topic_words(text: str) -> list:
    return [w for w in re.findall(r"[a-z0-9]+", str(text or "").lower()) if w not in ("the", "of", "posts", "post")]


def topic_subjects(scenes: list, keys: list) -> dict:
    """{key: (the scene of its chapter line, the name the script calls the topic)} from the chapter lines ("Cybercab
    got three posts" -> cybercab_posts). A key with no chapter line is left out."""
    out = {}
    for sid, text in scenes or []:
        m = _TOPIC_LINE_RE.match(" ".join(str(text or "").split()))
        if not m or words_num(m.group(2)) is None:
            continue
        subj = m.group(1).strip()
        sw = _topic_words(subj)
        for k in keys or []:
            kw = _topic_words(str(k)[:-len("_posts")].replace("_", " "))
            initials = "".join(w[0] for w in re.findall(r"[a-z0-9]+", subj.lower().replace("-", " ")))
            if k not in out and kw and (all(w in sw for w in kw) or "".join(kw) == initials):
                out[k] = (str(sid), subj)
                break
    return out


def topic_ask(subjects: dict, keys: list, posts: list) -> tuple:
    """(system, user) for one short request: which topic each added post belongs to. `posts`: [(id, its passage)]."""
    names = "\n".join(f"- {k}: {(subjects.get(k) or ('', str(k)[:-6].replace('_', ' ')))[1]}" for k in keys)
    system = ("You sort posts into the topics of a weekly video. Reply with ONLY a JSON object {\"<post id>\": \"<topic key>\"}, "
              f"one entry for every post. Use a topic's key only when the post is clearly about that topic; otherwise use \"{TOPIC_OTHER}\".")
    user = f"The topics (key: name):\n{names}\n\nThe posts:\n" + "\n".join(f"[{pid}] {' '.join(str(t).split())[:420]}" for pid, t in posts)
    return system, user


def topic_parse(reply: str, ids: list, keys: list) -> dict:
    """{post id: topic key or "other"} from Claude's reply; a post the reply leaves out or gives an unknown key is "other"."""
    m = re.search(r"\{.*\}", str(reply or ""), re.S)
    try:
        got = json.loads(m.group(0)) if m else {}
    except (ValueError, TypeError):
        got = {}
    got = got if isinstance(got, dict) else {}
    return {str(i): (str(got.get(str(i))) if str(got.get(str(i))) in set(keys or []) else TOPIC_OTHER) for i in ids or []}


def topic_edits(scenes: list, subjects: dict, counts: dict) -> list:
    """[{"id", "text"}]: the scenes whose words change so each topic's count is right. A chapter line ("Cybercab got
    three posts") gets its topic's count; a line of the hook that names topics with counts and no "posts" ("Grok Bot
    got five." / "Grok models and Cybercab, three each.") is said again with the counts of the topics it names."""
    out = []
    by_scene = {sid: k for k, (sid, _s) in (subjects or {}).items()}
    first_chapter = min((i for i, (sid, _t) in enumerate(scenes or []) if sid in by_scene), default=len(scenes or []))
    for i, (sid, text) in enumerate(scenes or []):
        old = " ".join(str(text or "").split())
        new = old
        if sid in by_scene and by_scene[sid] in (counts or {}):
            n = int(counts[by_scene[sid]])

            def put(m, n=n):
                word = num_words(n)
                word = word.capitalize() if m.group(2)[:1].isupper() else word
                noun = m.group(4) if m.group(3).strip() else ("post" if n == 1 else "posts")
                return f"{m.group(1)} got {word}{m.group(3)}{noun}"
            new = _TOPIC_LINE_RE.sub(put, old, count=1)
        elif i < first_chapter and len(old) <= 90 and not re.search(r"\bposts?\b", old, re.I) and _NUM_WORD_RE.search(old):
            named = sorted(((old.lower().find(subj.lower()), k, subj) for k, (_sid, subj) in (subjects or {}).items()
                            if subj.lower() in old.lower() and k in (counts or {})), key=lambda x: x[0])
            # (a longer name that holds a shorter one, "Grok Bot" in "Grok Bot models": the longer wins its place)
            named = [x for x in named if not any(y is not x and x[0] >= y[0] and x[0] + len(x[2]) <= y[0] + len(y[2]) and len(y[2]) > len(x[2]) for y in named)]
            if named:
                ns = [int(counts[k]) for _p, k, _s in named]
                names = [s_ for _p, _k, s_ in named]
                if len(named) == 1:
                    new = f"{names[0]} got {num_words(ns[0])}."
                elif len(set(ns)) == 1:
                    new = f"{', '.join(names[:-1])} and {names[-1]}, {num_words(ns[0])} each."
                else:
                    parts = [f"{names[0]} got {num_words(ns[0])}"] + [f"{nm} {num_words(n_)}" for nm, n_ in zip(names[1:], ns[1:])]
                    new = (", ".join(parts[:-1]) + " and " + parts[-1] + ".") if len(parts) > 1 else parts[0] + "."
        if new != old:
            out.append({"id": sid, "text": new})
    return out


def topic_chart_note(counts: dict, subjects: dict, other: int, covered: int) -> str:
    """What Claude is told when it draws the chart of posts by topic again."""
    rows = ", ".join(f"{(subjects.get(k) or ('', str(k)[:-6].replace('_', ' ')))[1]} {n} (data-ph=\"{k}\")" for k, n in counts.items())
    last = (f"After the last topic there is ONE bar for the posts on other topics: label \"Other topics\", its number written exactly as "
            f"<span data-ph=\"{MORE_KEY}\">{other}</span>, in a muted colour. " if other > 0 else
            f"There is NO bar for other posts: take out any bar whose number is data-ph=\"{MORE_KEY}\". ")
    return (f"The counts of posts by topic changed, because posts were added to the episode. The bars must total {covered}. "
            f"The counts now: {rows}. {last}"
            f"Draw EVERY bar's height in proportion to its number on ONE scale (the tallest bar about 480px, a bar of 1 still clearly "
            f"visible), with its number above the bar and clear of it, and its label under the base line. Order the bars from the "
            f"largest count to the smallest, with the other-topics bar last. Use the slide's width: all bars and labels fit inside "
            f"the slide with even gaps and nothing overlaps; the chart sits in the middle of the slide's height, not in its top half. "
            f"Every number stays a <span data-ph=\"...\"> with the keys given here (the app keeps the numbers right). Keep the "
            f"title, the logos over their bars and the cues: a bar comes in when its topic is named, the rest on the last words.")


def base_ai_count(scenes: list) -> Optional[int]:
    """How many AI posts the script counted when it was written ("Fifteen were about AI"), or None."""
    for _sid, text in scenes or []:
        m = _ABOUT_RE.match(str(text or ""))
        if m and words_num(m.group(1)) is not None:
            return words_num(m.group(1))
    return None


def count_edits(scenes: list, covered: int, last_day=None) -> list:
    """[{"id", "text"}]: the scenes whose words change so the count up front is right. `scenes` is [(id, spoken)]
    in order; `covered` the AI posts the episode tells now; `last_day` the last day it covers (a date) or None."""
    out = []
    for sid, text in scenes or []:
        old = " ".join(str(text or "").split())
        new = old
        if last_day is not None:
            m = _RANGE_END_RE.search(new)
            if m and m.group(2).lower() != spoken_day(last_day).lower():
                import explainer_trimdays as _td
                got = _td.dates_in(m.group(2), last_day.year)
                if got and got[0][0] < last_day:
                    new = new[:m.start(2)] + spoken_day(last_day) + new[m.end(2):]
        new = _FOUND_RE.sub(f"we cover {num_words(covered)} Elon Musk posts about AI", new)
        new = _COVER_RE.sub(f"we cover {num_words(covered)} Elon Musk posts about AI", new)
        m = _ABOUT_RE.match(new)
        if m:
            new = ALL_IN_LINE + (m.group(2) or "").rstrip()
        new = _OF_THE_RE.sub("of the AI posts", new)
        if new != old:
            out.append({"id": sid, "text": new})
    return out
