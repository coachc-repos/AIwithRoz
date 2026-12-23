"""✂️ Leave out days of an Elon weekly episode (user, 2026-12-22: "I also need a way to actually take out posts
from the beginning in case I'm late to publishing. I don't want to have the video be too long, and I don't want to
have to hide a bunch of the scenes up front. So I want to have an automatic trim where it goes by the posts and
goes by the dates ... I want to remove December 13th, December 14th posts. It will smartly trim those posts out").

The app reads each scene's narration, finds the day of the post it tells, and puts the scenes into post units:

- A post's unit is keyed by the day ELON posted, replied or shared. Another account's post that he answered on a
  later day belongs to his answer's day (cutting the post he answered and keeping his answer makes no sense).
- The scenes after a dated scene (the quote going on, what a word means, what it changes for a viewer) belong to
  that post, up to the next dated scene or the end of the chapter.
- A chapter whose posts are all left out goes whole (its opening line too).
- The hook's lines that count the week's posts or give its days, and a hook teaser of a post that is left out, go
  too: they would be wrong.
- A cut starts and ends at a sentence end, never in the middle of one.

Nothing is rewritten and nothing is paid: the scenes are deleted the way 🗑 Delete does it (out of the video and
out of the scene strip, the cut lands on a quiet moment), and "Put them back" or ↶ Undo brings them back. Lines
that stay but may now be wrong (a chapter line that counts its posts) are listed, so they can be read again from
the scene's Script box.
"""

import datetime as _dt
import re
from typing import Optional

_MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october",
           "november", "december"]
_ORD = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7, "eighth": 8, "ninth": 9,
        "tenth": 10, "eleventh": 11, "twelfth": 12, "thirteenth": 13, "fourteenth": 14, "fifteenth": 15, "sixteenth": 16,
        "seventeenth": 17, "eighteenth": 18, "nineteenth": 19, "twentieth": 20, "thirtieth": 30}
for _k, _v in list(_ORD.items())[:9]:
    _ORD["twenty-" + _k] = _ORD["twenty " + _k] = 20 + _v
_ORD["thirty-first"] = _ORD["thirty first"] = 31
_DATE_RE = re.compile(r"\b(" + "|".join(_MONTHS) + r")\s+(\d{1,2}(?:st|nd|rd|th)?|"
                      + "|".join(sorted((re.escape(k) for k in _ORD), key=len, reverse=True)) + r")\b", re.I)
_SENT_END_RE = re.compile(r"[.!?…][\"'”’)\]*_]*\s*$")
# Elon did something on that day (so the day is his post's own day).
_ELON_ACT_RE = re.compile(r"\b(?:elon|he|musk)\b[^.!?]{0,40}?\b(?:posted|replied|wrote|shared|answered|added|gave|said|reposted|"
                          r"quoted|called|announced)\b", re.I)
# The hook's count of the week's posts ("we found forty three Elon Musk posts", "Fifteen were about AI", "three each").
_COUNT_RE = re.compile(r"\b(?:posts?\b|about ai\b|\bgot (?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)\b|"
                       r"(?:one|two|three|four|five|six|seven|eight|nine|ten|\d+) each\b)", re.I)
_RANGE_RE = re.compile(r"\bfrom\b[^.!?]*\bto\b", re.I)
# A chapter line that counts its posts ("Grok Bot got five of the fifteen AI posts").
_CHAPTER_COUNT_RE = re.compile(r"\bgot (?:one|two|three|four|five|six|seven|eight|nine|ten|\d+)(?: of the [\w -]+?)? (?:AI )?posts?\b", re.I)
_BACK_RE = re.compile(r"(?:the post|that post|this post|neither post|the posts|he |she |it |that |this |they |his |the same|also )", re.I)
_WEEKDAYS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
_WEEKDAY_RE = re.compile(r"\b(" + "|".join(_WEEKDAYS) + r")\b(?=\s+(?:post|reply|tweet|thread)\b|['’]s\s+(?:post|reply|tweet))", re.I)


def _weekday_in(name: str, lo, hi) -> Optional[_dt.date]:
    """The one day of the week lo..hi that is that weekday, None when there is none or more than one."""
    if not lo or not hi:
        return None
    want = _WEEKDAYS.index(name.lower())
    hits = [lo + _dt.timedelta(days=k) for k in range((hi - lo).days + 1) if (lo + _dt.timedelta(days=k)).weekday() == want]
    return hits[0] if len(hits) == 1 else None


_NUMS = ["zero", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten"]
_GOT_RE = re.compile(r"(\bgot )(one|two|three|four|five|six|seven|eight|nine|ten|\d+)((?: of the [\w -]+?)? (?:AI )?)(posts?)\b", re.I)


def count_in(text: str) -> Optional[int]:
    """The number a chapter line gives for its posts ("Grok Bot got five of the AI posts" -> 5), None when it has none."""
    m = _GOT_RE.search(text or "")
    if not m:
        return None
    raw = m.group(2).lower()
    return int(raw) if raw.isdigit() else _NUMS.index(raw)


def fix_count_text(text: str, n: int) -> str:
    """The line with its count of posts set to `n` ("got five of the AI posts" -> "got three of the AI posts";
    "got three posts" -> "got one post"). Other words are not touched."""
    def put(m):
        word = _NUMS[n] if 0 <= n <= 10 else str(n)
        if m.group(2)[:1].isupper():
            word = word.capitalize()
        noun = m.group(4)
        if not m.group(3).strip():                  # ("got three posts": the noun follows the number)
            noun = "post" if n == 1 else "posts"
        return m.group(1) + word + m.group(3) + noun
    return _GOT_RE.sub(put, text or "", count=1)


LOOK_AHEAD = 4          # scenes: how far after another account's post his answer may come


def dates_in(text: str, year: int, lo: Optional[_dt.date] = None, hi: Optional[_dt.date] = None) -> list:
    """[(date, start, end)] of the days named in the words ("December thirteenth", "December 13"), in order.
    Only days from `lo` to `hi` when given (a "September third" from the research is no post day)."""
    out = []
    for m in _DATE_RE.finditer(text or ""):
        raw = m.group(2).lower()
        day = _ORD.get(raw) or int(re.sub(r"\D", "", raw) or 0)
        try:
            d = _dt.date(year, _MONTHS.index(m.group(1).lower()) + 1, day)
        except ValueError:
            continue
        if (lo and d < lo) or (hi and d > hi):
            continue
        out.append((d, m.start(), m.end()))
    return out


def _sentence_at(text: str, pos: int) -> str:
    a = max(text.rfind(".", 0, pos), text.rfind("!", 0, pos), text.rfind("?", 0, pos)) + 1
    ends = [i for i in (text.find(".", pos), text.find("!", pos), text.find("?", pos)) if i >= 0]
    return text[a:(min(ends) + 1) if ends else len(text)]


def _ends_sentence(text: str) -> bool:
    return bool(_SENT_END_RE.search((text or "").strip())) or not (text or "").strip()


def _label(d: _dt.date) -> str:
    return d.strftime("%A, %B ") + str(d.day)


def x_day(r: dict, pos: int):
    """The day named at `pos` in the scene's words."""
    return next((d for d, a, _b in r["dates"] if a == pos), None)


def analyse(slides: list, week: tuple, deleted=()) -> dict:
    """{"rows": [{id, section, hook, day (iso or ''), dates, seconds, spoken, kind}], "days": [iso, ...]}: every
    narration scene with the day of the post it belongs to ('' = no post's own scene: a chapter's opening line,
    the hook's series lines, the close)."""
    lo, hi = week
    year = lo.year
    rows = []
    added_day, added_head = None, ""
    for m in slides or []:
        if m.get("new_slide") and not m.get("role"):
            # A scene added later for one post (the creator, 2026-12-23, after leaving days out: "there are days
            # still in the timeline"): it is that post's whole unit, on the day its own words give. "The same day"
            # is the day of the added scene before it. Posts found later can be after the script's week.
            spoken = str(m.get("spoken") or "")
            found = dates_in(spoken, year, lo, None)
            day = None
            if found:
                acts = [d for d, a, _b in found if _ELON_ACT_RE.search(_sentence_at(spoken, a))]
                day = acts[0] if acts else found[0][0]
            elif re.match(r"\s*(?:also\s+)?(?:on\s+)?(?:the|that)\s+same\s+day\b", spoken, re.I):
                day = added_day
            # A post is told in two to four added scenes (who posted, its quote, what Elon did, what it is about): a
            # scene with no day of its own, right after one, goes on with that post. The week's recap is no post.
            goes_on = day is None and added_day is not None and added_head and rows and rows[-1].get("added") \
                and not re.match(r"\s*(?:so,?\s+)?this week in short\b", spoken, re.I)
            if goes_on:
                day = added_day
            else:
                added_head = str(m["id"]) if day is not None else ""
            added_day = day if day is not None else None
            rows.append({"id": str(m["id"]), "section": "added:" + (added_head or str(m["id"])), "hook": False, "dates": found, "spoken": spoken,
                         "seconds": round(float(m["t1"]) - float(m["t0"]), 2), "added": True,
                         "deleted": bool(m.get("deleted")) or bool(m.get("hidden")) or str(m["id"]) in set(deleted or ()),
                         "day": day.isoformat() if day else "", "kind": "post" if day else "",
                         **({"all": [day], "head": added_head or str(m["id"])} if day else {})})
            continue
        if m.get("insert") and m.get("kind") == "video" and str(m.get("id") or "").startswith("vi_") and rows and not rows[-1]["hook"]:
            # 🔊 A post's video plays as a scene of its own right after the scene that tells the post: it goes, and
            # comes back, with that post (its day is read off the scene before it, below). The post's telling may
            # go on after it (what Elon did, what it is about), so the added post is not closed here.
            rows.append({"id": str(m["id"]), "section": rows[-1]["section"], "hook": False, "dates": [], "spoken": "",
                         "seconds": round(float(m["t1"]) - float(m["t0"]), 2), "added": True, "clip_of": rows[-1]["id"],
                         "deleted": bool(m.get("deleted")) or bool(m.get("hidden")) or str(m["id"]) in set(deleted or ()),
                         "day": "", "kind": ""})
            continue
        added_day, added_head = None, ""
        if m.get("insert") or m.get("new_slide") or m.get("kind") in ("intro", "end", "video", "credibility"):
            continue
        spoken = str(m.get("spoken") or "")
        found = dates_in(spoken, year, lo, hi)
        rows.append({"id": str(m["id"]), "section": str(m.get("section") or ""), "hook": bool(m.get("hook")) or str(m.get("kind")) == "hook-card",
                     "dates": found, "spoken": spoken, "seconds": round(float(m["t1"]) - float(m["t0"]), 2),
                     "deleted": bool(m.get("deleted")) or str(m["id"]) in set(deleted or ()), "day": "", "kind": ""})
    if rows:                                   # everything in the first section is the opening (the hook)
        first = next((r["section"] for r in rows if not r.get("added")), "")
        for r in rows:
            if r.get("added"):
                continue
            if r["section"] != first:
                break
            r["hook"] = True
    # --- the body: post units, chapter by chapter
    cur, cur_sec, head = None, None, ""
    for i, r in enumerate(rows):
        if r["hook"] or r.get("added"):
            continue
        if r["section"] != cur_sec:
            cur, cur_sec = None, r["section"]
        if r["dates"]:
            last = None
            for d, a, _b in r["dates"]:
                elon = bool(_ELON_ACT_RE.search(_sentence_at(r["spoken"], a)))
                if not elon:
                    # Another account's post: it belongs to the day he answered it, when that comes soon after
                    # (later in this scene, or in the next few scenes of the chapter).
                    later = [x for x in r["dates"] if x[1] > a and _ELON_ACT_RE.search(_sentence_at(r["spoken"], x[1]))]
                    if later:
                        d = later[0][0]
                    else:
                        for nx in rows[i + 1:i + 1 + LOOK_AHEAD]:
                            if nx["section"] != r["section"] or nx["hook"]:
                                break
                            if not nx["dates"] and re.search(r"\b(?:the )?same day\b", nx["spoken"], re.I):
                                break                # he answered it that same day: the day stands
                            hit = [x for x in nx["dates"] if _ELON_ACT_RE.search(_sentence_at(nx["spoken"], x[1]))]
                            if hit:
                                nx.setdefault("answers", []).append(d)      # (his answer's scene knows the day of the post it answers)
                                d = hit[0][0]
                                r["lead_in"] = True      # (the post he answers: one post with his answer's scene)
                                break
                            if nx["dates"]:
                                break
                last = d
                r.setdefault("all", []).append(d)
                if d != x_day(r, a):
                    r.setdefault("with", []).append(x_day(r, a))
            # "he answered a Monday post from the account Whole Mars": the post he answers is of that weekday of the
            # week (the creator, 2026-12-23, of that post, dated December 14 on screen, after leaving out the 14th: "I
            # took out this date but it is still in the timeline").
            for wd in _WEEKDAY_RE.finditer(r["spoken"]):
                if _DATE_RE.match(r["spoken"], wd.end()) or re.match(r",?\s+(?:" + "|".join(_MONTHS) + r")\b", r["spoken"][wd.end():], re.I):
                    continue                             # (a weekday with its date: read above)
                day = _weekday_in(wd.group(1), lo, hi)
                if day is not None and day not in (r.get("all") or []):
                    r.setdefault("with", []).append(day)
            cur = last
            head = r["id"]
        if cur is not None:
            r["head"] = head
        if cur is not None:
            r["day"] = cur.isoformat()
            r["kind"] = "post"
    by_id = {r["id"]: r for r in rows}
    for r in rows:                              # 🔊 a post's video scene: the day and the post of the scene before it
        src = by_id.get(r.get("clip_of") or "")
        if src and src.get("day"):
            r.update(day=src["day"], kind="post", head=src.get("head") or src["id"])
    days = sorted({d.isoformat() for r in rows for d in r.get("all") or []})
    return {"rows": rows, "days": days}


def plan(slides: list, week: tuple, remove: list, deleted=(), lines: Optional[dict] = None) -> dict:
    """What leaving out the days `remove` (iso dates) takes out: {"cut": [ids], "groups": [{day, label, ids,
    seconds, first}], "warnings": [{id, text, why}], "seconds": cut seconds, "days": [{date, label, scenes,
    seconds}]}. Scenes already deleted are not cut again."""
    got = analyse(slides, week, deleted)
    rows = got["rows"]
    gone_days = {str(d) for d in remove or []}
    idx = {r["id"]: i for i, r in enumerate(rows)}
    cut = set()
    why = {}
    for r in rows:
        if r["hook"] or not r["day"]:
            continue
        mine = {d.isoformat() for d in r.get("all") or []} or {r["day"]}
        # The post he answers is part of his post: when ITS day is left out, his answer goes with it (the screen
        # shows that post with its date; the answer alone would make no sense).
        other = {d.isoformat() for d in (r.get("with") or []) + (r.get("answers") or []) if d is not None}
        # A scene that tells two posts stays unless both days go.
        follows = r.get("head") not in (None, r["id"]) and r.get("head") in cut        # (it goes with its post's first scene)
        if (mine <= gone_days or (other & gone_days) or follows) and (r.get("head") in (None, r["id"]) or r.get("head") in cut):
            cut.add(r["id"])                 # (a scene after its post's first scene goes only when that one goes)
            why[r["id"]] = r["day"]
    # A chapter with no post left goes whole.
    secs = {}
    for r in rows:
        if not r["hook"]:
            secs.setdefault(r["section"], []).append(r)
    for sec, rs in secs.items():
        posts = [r for r in rs if r["day"]]
        if posts and all(r["id"] in cut for r in posts):
            for r in rs:
                if r["id"] not in cut:
                    cut.add(r["id"])
                    why[r["id"]] = "chapter"
    # Sentences stay whole: a cut never starts or ends inside one.
    order = [r["id"] for r in rows]
    changed = True
    while changed:
        changed = False
        for i, rid in enumerate(order):
            if rid not in cut:
                continue
            prev = rows[i - 1] if i else None
            if prev and prev["id"] not in cut and not prev["hook"] and prev["section"] == rows[i]["section"] and not _ends_sentence(prev["spoken"]):
                cut.discard(rid)                 # the sentence began in a scene that stays: this one stays too
                why.pop(rid, None)
                changed = True
                continue
            nxt = rows[i + 1] if i + 1 < len(rows) else None
            if nxt and nxt["id"] not in cut and nxt["section"] == rows[i]["section"] and not _ends_sentence(rows[i]["spoken"]):
                cut.add(nxt["id"])               # the sentence runs on into the next scene: it goes too
                why[nxt["id"]] = why.get(rid, rows[i]["day"])
                changed = True
    # The hook: its count of the week and its days are wrong once a day goes; a teaser of a post that goes, too.
    hook = [r for r in rows if r["hook"]]
    if cut and hook:
        k = 0
        while k < len(hook):
            r = hook[k]
            if _RANGE_RE.search(r["spoken"]) and len(r["dates"]) >= 1 or (_COUNT_RE.search(r["spoken"]) and re.search(r"\bfound\b|\bwere about\b", r["spoken"], re.I)):
                j = k
                while j < len(hook) and (j == k or _COUNT_RE.search(hook[j]["spoken"]) or not _ends_sentence(hook[j - 1]["spoken"])):
                    cut.add(hook[j]["id"])
                    why[hook[j]["id"]] = "count"
                    j += 1
                k = j
                continue
            if len(r["dates"]) == 1 and r["dates"][0][0].isoformat() in gone_days and not _RANGE_RE.search(r["spoken"]):
                for q in hook[k:]:               # the teaser runs to the end of the hook
                    cut.add(q["id"])
                    why[q["id"]] = "teaser"
                break
            k += 1
    # --- the report
    todo = [rid for rid in order if rid in cut and not rows[idx[rid]]["deleted"]]
    groups, cur = [], None
    for rid in order:
        if rid not in cut:
            cur = None
            continue
        r = rows[idx[rid]]
        tag = why.get(rid) or r["day"]
        if cur is None or cur["tag"] != tag or cur["section"] != r["section"]:
            lab = {"chapter": "its chapter has no post left", "count": "the hook's count of the week", "teaser": "the hook's line about a post that goes"}.get(tag)
            if lab is None:
                try:
                    lab = _label(_dt.date.fromisoformat(tag))
                except ValueError:
                    lab = tag
            cur = {"tag": tag, "label": lab, "section": r["section"], "ids": [], "seconds": 0.0, "first": " ".join(r["spoken"].split())[:110]}
            groups.append(cur)
        cur["ids"].append(rid)
        cur["seconds"] = round(cur["seconds"] + r["seconds"], 1)
    # A chapter line that counts its posts is corrected, not left wrong (the creator, 2026-12-23, of the list of
    # lines that "may now be wrong": "why am I getting this message when I add or remove it should take care of
    # this??"). `fixes`: [{id, n0 (the count it had before any day went), n (the count it must say), now (what it
    # says)}]; the app reads the line again with the new number. `lines`: {id: {"n0"}} kept from earlier trims.
    # (A line that names the day ANOTHER account posted, of a post that stays, is right as it is: no longer listed.)
    warnings, fixes = [], []
    for r in rows:
        if r["id"] in cut or r["deleted"] or r["hook"] or r.get("added"):
            continue
        now_n = count_in(r["spoken"]) if _CHAPTER_COUNT_RE.search(r["spoken"]) else None
        if now_n is None:
            continue
        heads_gone = sum(1 for x in rows if x["section"] == r["section"] and x.get("head") == x["id"] and x["day"]
                         and not x.get("lead_in") and (x["id"] in cut or x["deleted"]))
        try:
            n0 = int(((lines or {}).get(r["id"]) or {}).get("n0") or now_n)
        except (TypeError, ValueError):
            n0 = now_n
        want = n0 - heads_gone
        if want == now_n:
            continue
        if want >= 1:
            fixes.append({"id": r["id"], "n0": n0, "n": want, "now": now_n, "text": " ".join(r["spoken"].split())[:140]})
        else:
            warnings.append({"id": r["id"], "text": " ".join(r["spoken"].split())[:140], "why": "it counts this chapter's posts and some of them go; the app could not work out the new count"})
    flagged = {w["id"] for w in warnings}
    for i, r in enumerate(rows):
        if i and r["id"] not in cut and not r["deleted"] and not r["hook"] and rows[i - 1]["id"] in cut and rows[i - 1]["section"] == r["section"] \
                and r["id"] not in flagged and _BACK_RE.match(r["spoken"].strip()):
            warnings.append({"id": r["id"], "text": " ".join(r["spoken"].split())[:140], "why": "its first words may point at a post that is gone"})
    per, also = {}, {}
    for r in rows:
        for d in r.get("with") or []:
            if d is not None and r["day"]:
                also.setdefault(r["day"], set()).add(d.isoformat())
    for r in rows:
        if r["day"] and not r["hook"]:
            p = per.setdefault(r["day"], {"scenes": 0, "seconds": 0.0})
            p["scenes"] += 1
            p["seconds"] = round(p["seconds"] + r["seconds"], 1)
    days = [{"date": d, "label": _label(_dt.date.fromisoformat(d)), **per[d],
             # (posts of other days that he answered on this day: they go and stay with it)
             "with": [_label(_dt.date.fromisoformat(x)) for x in sorted(also.get(d) or []) if x != d]} for d in sorted(per)]
    return {"cut": todo, "all": [rid for rid in order if rid in cut], "groups": [{k: v for k, v in g.items() if k != "tag"} for g in groups],
            "warnings": warnings, "fixes": fixes, "seconds": round(sum(rows[idx[i]]["seconds"] for i in todo), 1), "days": days}
