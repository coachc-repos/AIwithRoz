"""🧭 The order of the posts added to a weekly episode (user, 2026-12-24: "we need to really improve how we are
ordering these posts in the videos. Some of the dates don't line up or some scene out of place"; "MAKE SURE YOU
TRIPLE CHECK the order, the dates, the groups all line up correctly").

Posts added after the script was written each play as a scene of their own (a new slide with its own voice), with
the scenes that go on about the same post and the post's video behind it: one UNIT a post. They used to play in
one block at the end, in the order they were added. Here:

- a unit plays at the END OF ITS TOPIC'S CHAPTER (a Grok Bot post in the Grok Bot chapter, where "Grok Bot got
  eleven posts" is said), units of no topic after the last chapter, before the week's recap;
- inside a chapter the units play BY DAY, oldest first;
- a unit that says "The same day" (or "Also on ...") must follow a unit of that day: when it does not any more,
  its first words are changed to its own day ("On Monday, December 21, ...") and it is read again (the caller
  does the reading: one short ElevenLabs request a unit).

`review` lists what is wrong in a video as it is (days out of order, a "same day" that points at another day, a
post outside its chapter, an added scene with no day): [] when all lines up. Nothing here costs money.
"""
from __future__ import annotations

import datetime as _dt
import re
from typing import Optional

SAME_RE = re.compile(r"^\s*(?:the|that) same day,?\s+|^\s*(?:also|later) that day,?\s+|^\s*earlier that day,?\s+", re.I)
ALSO_RE = re.compile(r"^\s*also on (?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?[A-Z][a-z]+ [\w-]+(?:,)?\s+", re.I)
DAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
MONTHS = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October",
          "November", "December")


def day_lead(d: _dt.date) -> str:
    """How an added scene names its day: 'On Monday, December 21, '."""
    return f"On {DAYS[d.weekday()]}, {MONTHS[d.month - 1]} {d.day}, "


def says(text: str) -> str:
    """How a unit's first words place it: 'same' (it leans on the scene before it), 'also' (a day, and "also"),
    'day' (its own day) or 'none'."""
    t = " ".join(str(text or "").split())
    if SAME_RE.match(t):
        return "same"
    if ALSO_RE.match(t):
        return "also"
    return "day" if re.match(r"^\s*on (?:(?:mon|tues|wednes|thurs|fri|satur|sun)day,?\s+)?[A-Z][a-z]+ [\w-]+", t, re.I) else "none"


def own_day_text(text: str, d: _dt.date) -> str:
    """The unit's words with its own day in front, in place of "The same day," / "Also on <day>,"."""
    t = " ".join(str(text or "").split())
    for rx in (SAME_RE, ALSO_RE):
        m = rx.match(t)
        if m:
            return day_lead(d) + t[m.end():]
    return t


def _narration(compiled: dict) -> list:
    return [m for m in (compiled or {}).get("slides") or []
            if not m.get("insert") and not m.get("new_slide") and m.get("kind") not in ("intro", "end", "video", "credibility")]


def chapter_ends(compiled: dict, subjects: dict) -> dict:
    """{topic key: the last narration scene of that topic's chapter} (`subjects`: {key: (chapter line's scene, name)})."""
    rows = _narration(compiled)
    sec_of = {str(m.get("id")): str(m.get("section_key") or m.get("section") or "") for m in rows}
    out = {}
    for key, (sid, _name) in (subjects or {}).items():
        sec = sec_of.get(str(sid))
        if not sec:
            continue
        last = [str(m["id"]) for m in rows if sec_of[str(m["id"])] == sec]
        if last:
            out[key] = last[-1]
    return out


def units(inserts: list, heads: set, *, week: Optional[tuple], topics: dict, hidden=(), video_of: Optional[dict] = None,
          is_recap=None) -> list:
    """The added posts as units, in the order they play now: [{head, ids, day, says, topic, hidden, text, at}].
    `heads`: the scenes that start a post's passage; `topics`: {head: topic key or 'other'}; `video_of`:
    {a post scene: [video slides of that post]} when known. A scene or video between two heads belongs to the
    head before it (same place in the video)."""
    import explainer_trimdays as _td
    hidden = {str(x) for x in hidden or ()}
    by_id = {str(v.get("id")): v for v in inserts or []}
    out, cur = [], None
    for k, v in enumerate(inserts or []):
        iid = str(v.get("id"))
        text = ((v.get("talk") or {}).get("text") or "").strip()
        if v.get("kind") == "slide" and (v.get("role") or (is_recap and is_recap(text))):
            cur = None                                   # (the subscribe slide, the recap: not a post)
            continue
        if iid in heads:
            cur = {"head": iid, "ids": [iid], "text": text, "says": says(text), "topic": str((topics or {}).get(iid) or v.get("post_topic") or "other"),
                   "hidden": iid in hidden, "at": k, "after": str(v.get("after") or ""), "day": None, "follows": str(v.get("follows") or "")}
            out.append(cur)
        elif cur is not None and str(v.get("after") or "") == cur["after"]:
            cur["ids"].append(iid)
        else:
            cur = None
    # A post's video goes with its post, wherever it lies now.
    where = {i: u for u in out for i in u["ids"]}
    for slide, vids in (video_of or {}).items():
        home = where.get(str(slide))
        for vid in vids or []:
            vid = str(vid)
            now = where.get(vid)
            if home is None or vid not in by_id or now is home:
                continue
            if now is not None:
                now["ids"].remove(vid)
            at = home["ids"].index(str(slide)) + 1 if str(slide) in home["ids"] else len(home["ids"])
            home["ids"].insert(at, vid)
            where[vid] = home
    # The day: its own words; else the day kept with it; else the day of the unit it was written behind.
    lo = week[0] if week else None
    hi = (week[1] + _dt.timedelta(days=21)) if week else None
    year = week[1].year if week else _dt.date.today().year
    for u in out:
        kept = str((by_id[u["head"]].get("post_day") or "")).strip()
        got = [d for d, _a, _b in _td.dates_in(u["text"][:160], year, lo, hi)] if u["says"] in ("day", "also") else []
        if got:
            u["day"] = got[0]
        elif kept:
            try:
                u["day"] = _dt.date.fromisoformat(kept)
            except ValueError:
                pass
    for _pass in range(len(out)):
        moved = False
        for k, u in enumerate(out):
            if u["day"] is not None:
                continue
            src = where.get(u["follows"]) if u["follows"] else None
            if src is None and u["says"] == "same" and k:
                src = out[k - 1]
            if src is not None and src is not u and src["day"] is not None:
                u["day"], moved = src["day"], True
        if not moved:
            break
    return out


def plan(compiled: dict, inserts: list, heads: set, *, week: Optional[tuple], topics: dict, subjects: dict,
         hidden=(), video_of: Optional[dict] = None, is_recap=None, tail: str = "") -> dict:
    """Where every added post belongs: {"units", "order": [insert ids, the new list order of the moved ones],
    "after": {insert id: the scene it plays after}, "reads": [{id, was, text, day}] (first words to change),
    "moved": how many units change place, "no_day": [heads with no day]}. `tail`: the scene the posts of no topic
    play after (the last scene before the sign-off)."""
    us = units(inserts, heads, week=week, topics=topics, hidden=hidden, video_of=video_of, is_recap=is_recap)
    ends = chapter_ends(compiled, subjects)
    order_of = {str(m.get("id")): k for k, m in enumerate(_narration(compiled))}
    if not tail:
        rows = _narration(compiled)
        recap = next((v for v in inserts or [] if v.get("kind") == "slide" and is_recap
                      and is_recap(((v.get("talk") or {}).get("text") or "")) and str(v.get("after") or "") in order_of), None)
        if recap is not None:                            # (the recap stays where it is: the posts of no topic play before it)
            tail = str(recap["after"])
        elif rows:
            # the last scene before the sign-off (a last part of one or two scenes); else the video's last scene
            sec = lambda m: str(m.get("section_key") or m.get("section") or "")      # noqa: E731
            last = [m for m in rows if sec(m) == sec(rows[-1])]
            body = [m for m in rows if sec(m) != sec(rows[-1])]
            tail = str((body[-1] if body and len(last) <= 2 else rows[-1])["id"])
    far = _dt.date.max
    for u in us:
        u["to"] = ends.get(u["topic"]) or tail
    us_sorted = sorted(us, key=lambda u: (order_of.get(u["to"], 10 ** 6), u["day"] or far, 0 if u["says"] == "day" else 1, u["at"]))
    reads, prev = [], None
    for u in us_sorted:
        if u["hidden"]:
            continue
        leans = u["says"] in ("same", "also")
        ok = prev is not None and prev["to"] == u["to"] and prev["day"] is not None and prev["day"] == u["day"]
        if leans and not ok and u["day"] is not None:
            reads.append({"id": u["head"], "was": u["text"], "text": own_day_text(u["text"], u["day"]), "day": u["day"].isoformat()})
        prev = u
    order = [i for u in us_sorted for i in u["ids"]]
    now = [i for u in us for i in u["ids"]]
    return {"units": us_sorted, "order": order, "after": {i: u["to"] for u in us_sorted for i in u["ids"]},
            "reads": reads, "moved": sum(1 for a, b in zip(now, order) if a != b) + sum(1 for u in us if u["after"] != u["to"]),
            "no_day": [u["head"] for u in us if u["day"] is None], "tail": tail}


def apply(project, got: dict) -> int:
    """Put the added posts where `got` (plan) says. Their words are not changed here. Returns how many inserts moved."""
    import explainer_video as xv
    order, after = list(got["order"]), dict(got["after"])
    days = {u["head"]: u for u in got["units"]}
    pool = set(order)

    def edit(items):
        by = {str(v.get("id")): v for v in items}
        rest = [v for v in items if str(v.get("id")) not in pool]
        # (the recap and anything else that plays after the same scene stays behind the posts)
        tail_ids = {str(v.get("id")) for v in rest if v.get("kind") == "slide" and not v.get("role")
                    and str(v.get("after") or "") in set(after.values())}
        head_part = [v for v in rest if str(v.get("id")) not in tail_ids]
        moved, new, prev = 0, [], {}
        for iid in order:
            v = by.get(iid)
            if v is None:
                continue
            to = after[iid]
            if str(v.get("after") or "") != to:
                moved += 1
            v["after"] = to
            if prev.get(to):
                v["follows"] = prev[to]
            else:
                v.pop("follows", None)
            prev[to] = iid
            u = days.get(iid)
            if u is not None:                            # (kept with the scene: its day and topic no longer lean on its place)
                if u.get("day") is not None:
                    v["post_day"] = u["day"].isoformat()
                v["post_topic"] = u.get("topic") or "other"
            new.append(v)
        was = [str(v.get("id")) for v in items if str(v.get("id")) in pool]
        moved += sum(1 for a, b in zip(was, [str(v.get("id")) for v in new]) if a != b)
        items[:] = head_part + new + [v for v in rest if str(v.get("id")) in tail_ids]
        return moved
    return xv._inserts_mutate(project, edit)


def review(compiled: dict, inserts: list, heads: set, *, week: Optional[tuple], topics: dict, subjects: dict,
           hidden=(), video_of: Optional[dict] = None, is_recap=None, name=None) -> list:
    """What does not line up in the video as it is: [{"id", "what", "fix"}]; [] when the added posts are in their
    chapters, in day order, and every "same day" follows a scene of that day. `name`: scene id -> the name the page shows."""
    name = name or (lambda i: i)
    got = plan(compiled, inserts, heads, week=week, topics=topics, subjects=subjects, hidden=hidden,
               video_of=video_of, is_recap=is_recap)
    out = []
    for h in got["no_day"]:
        out.append({"id": h, "what": f"{name(h)} has no day: its words name none and it follows no post with one.", "fix": "words"})
    now = units(inserts, heads, week=week, topics=topics, hidden=hidden, video_of=video_of, is_recap=is_recap)
    ends = chapter_ends(compiled, subjects)
    for u in now:
        want = ends.get(u["topic"]) or got["tail"]
        if u["after"] != want:
            out.append({"id": u["head"], "what": f"{name(u['head'])} is a post of “{u['topic'].replace('_posts', '').replace('_', ' ')}” "
                        f"but plays after {name(u['after'])}, not in its chapter (after {name(want)}).", "fix": "order"})
    shown = [u for u in now if not u["hidden"]]
    for a, b in zip(shown, shown[1:]):
        if a["after"] != b["after"] or a["day"] is None or b["day"] is None:
            continue
        if b["day"] < a["day"]:
            out.append({"id": b["head"], "what": f"{name(b['head'])} ({b['day'].strftime('%b')} {b['day'].day}) plays after "
                        f"{name(a['head'])} ({a['day'].strftime('%b')} {a['day'].day}): the days go backwards.", "fix": "order"})
    prev = None
    for u in shown:
        if u["says"] in ("same", "also") and u["day"] is not None and not (
                prev is not None and prev["after"] == u["after"] and prev["day"] == u["day"]):
            lead = "“The same day”" if u["says"] == "same" else "“Also on …”"
            out.append({"id": u["head"], "what": f"{name(u['head'])} starts with {lead} but the scene before it is not of "
                        f"{u['day'].strftime('%b')} {u['day'].day}.", "fix": "words"})
        prev = u
    return out
