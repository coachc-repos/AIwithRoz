"""✂️ Leave out days of a weekly episode (user, 2026-12-22: "an automatic trim where it goes by the posts and goes
by the dates ... I want to remove December 13th, December 14th posts. It will smartly trim those posts out").
No network, no paid request."""
import datetime as dt
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import explainer_trimdays as td

WEEK = (dt.date(2026, 12, 13), dt.date(2026, 12, 20))


def S(i, sec, text, kind="slide", secs=5.0):
    return {"id": f"s{i:02d}", "section": sec, "kind": kind, "spoken": text, "t0": i * 10.0, "t1": i * 10.0 + secs}


slides = [
    S(1, "This week", "This is our weekly update on what Elon Musk said about AI.", "scene"),
    S(2, "This week", "From December thirteenth to December twentieth,", "hook-card"),
    S(3, "This week", "twenty twenty-six, we found forty three Elon Musk posts.", "hook-card"),
    S(4, "This week", "Fifteen were about AI.", "hook-card"),
    S(5, "This week", "On Monday, December fourteenth, he wrote", "scene"),
    S(6, "This week", "that owning a car will be a choice.", "scene"),
    S(7, "Cybercab", "Cybercab got three posts, and one of them is the week's lead."),
    S(8, "Cybercab", "On your phone is a post from Sunday, December thirteenth."),
    S(9, "Cybercab", 'Adam Lowisz wrote: "The cost per mile for the Cybercab is so affordable."'),
    S(10, "Cybercab", 'On Monday, December fourteenth, Elon replied: "Owning will be a choice."'),
    S(11, "Cybercab", "Fully loaded cost per mile counts every cost of a mile."),
    S(12, "Cybercab", "Paid rides started in Austin on September third, twenty twenty-five."),
    S(13, "Cybercab", "On Tuesday, December fifteenth, he answered a Monday post from the account Whole Mars."),
    S(14, "Cybercab", 'Elon replied: "Widescale Cybercab rollout must be breaking his brain."'),
    S(15, "Grok models", "Grok models got three posts. On Monday, December fourteenth, an X user named Elie Bakouch posted a result."),
    S(16, "Grok models", 'Elon replied the same day: "one point seven T is our best model so far."'),
    S(17, "Grok models", "The post does not say how Bakouch got his numbers. On Friday, December eighteenth, Elon posted a schedule."),
    S(18, "Grok models", 'He wrote: "Grok one point seven T releases next week."'),
    S(19, "Full Self-Driving", "Full Self-Driving got one post. On Thursday, December seventeenth, the account Yabban X wrote a post."),
    S(20, "Full Self-Driving", "On Sunday, December twentieth, Elon shared that post and wrote a line. On Monday, December fourteenth,"),
    S(21, "Full Self-Driving", 'he wrote: "All cars produced with A I four are capable of being a Robotaxi."'),
    S(22, "Full Self-Driving", "A I four is the self-driving computer in Tesla's current cars."),
    S(23, "Old news", "One more thing. On Sunday, December thirteenth, Elon posted a photo."),
    S(24, "Old news", "It shows a robot."),
    S(25, "Close", "We will see you next week."),
]

d = td.dates_in("On Monday, December fourteenth, and December 13 and September third", 2026, *WEEK)
assert [x[0].day for x in d] == [14, 13], d

p = td.plan(slides, WEEK, ["2026-12-13", "2026-12-14"])
cut = set(p["cut"])
# The post he answered on the 14th goes with his answer; its explanations too; "September third" is no post day.
assert {"s08", "s09", "s10", "s11", "s12"} <= cut, sorted(cut)
# His answer of the 15th to "a Monday post" goes with that post's day, the 14th (2026-12-23); with no post left,
# the chapter's own opening line goes too.
assert {"s07", "s13", "s14"} <= cut
# Another account's post he answered "the same day" keeps that day (not the next dated post's).
assert {"s15", "s16"} <= cut and not ({"s17", "s18"} & cut)
# A scene that tells two posts stays unless both go; the scenes after it stay with it (no cut inside a sentence).
assert not ({"s19", "s20", "s21", "s22"} & cut)
# A chapter with no post left goes whole.
assert {"s23", "s24"} <= cut
# The hook: the week's count and days go, and the teaser of the post that goes; the series line and the close stay.
assert {"s02", "s03", "s04", "s05", "s06"} <= cut and "s01" not in cut and "s25" not in cut
warn = {w["id"]: w["why"] for w in p["warnings"]}
# A chapter line that counts its posts is corrected by the app (2026-12-23), not listed as maybe wrong; a line that
# names the day another account posted, of a post that stays, is right and is not listed.
fixes = {f["id"]: f for f in p["fixes"]}
assert "s17" in warn and "s20" not in warn and "s07" not in warn, warn
assert fixes == {}, fixes
_p13 = td.plan(slides, WEEK, ["2026-12-13"])            # the post of the 13th goes with his answer of the 14th: one post of three
_f13 = {f["id"]: f for f in _p13["fixes"]}
assert {"s08", "s10"} <= set(_p13["cut"]) and "s13" not in _p13["cut"] and _f13["s07"]["n0"] == 3 and _f13["s07"]["n"] == 2, (_p13["cut"], _f13)
assert td.fix_count_text("Cybercab got three posts, and one of them is the week's lead.", 2) == "Cybercab got two posts, and one of them is the week's lead."
assert td.fix_count_text("Cybercab got three posts.", 1) == "Cybercab got one post."
assert td.fix_count_text("Grok Bot got five of the AI posts. It books hotels.", 4) == "Grok Bot got four of the AI posts. It books hotels."
# the count it had before any day went is kept: after the line says "two", putting the days back asks for "three" again
_again = [dict(x, spoken=td.fix_count_text(x["spoken"], 2)) if x["id"] == "s07" else x for x in slides]
assert td.plan(_again, WEEK, [], lines={"s07": {"n0": 3}})["fixes"][0]["n"] == 3
assert td.plan(_again, WEEK, ["2026-12-13"], lines={"s07": {"n0": 3}})["fixes"] == []
# 🆕 a scene added later for a post is that post's unit, on the day its own words give ("The same day": the added scene before it)
_more = slides + [dict(S(26, "c9", "On Tuesday, December 15, Elon shared a post from the account XFreeze."), id="vi_a", new_slide=True, insert=True),
                  dict(S(27, "c9", "The same day, Elon answered a post from Demis Hassabis."), id="vi_b", new_slide=True, insert=True),
                  dict(S(28, "c9", "On Wednesday, December 23, Elon posted about robots."), id="vi_c", new_slide=True, insert=True),
                  dict(S(29, "c9", "So, this week in short: Elon said many things."), id="vi_d", new_slide=True, insert=True)]
_p2 = td.plan(_more, WEEK, ["2026-12-15"])
assert {"vi_a", "vi_b"} <= set(_p2["cut"]) and not ({"vi_c", "vi_d"} & set(_p2["cut"])), _p2["cut"]
assert "2026-12-23" in {x["date"] for x in _p2["days"]}
# a post told in several added scenes: the scenes with no day of their own go with it; the recap does not
_parts = slides + [dict(S(26, "c9", "On Tuesday, December 15, Elon shared a post from the account XFreeze."), id="vi_a", new_slide=True, insert=True),
                   dict(S(27, "c9", 'That account wrote: "We need more electricity."'), id="vi_a2", new_slide=True, insert=True),
                   dict(S(28, "c9", "Elon agreed. The post is about energy for AI."), id="vi_a3", new_slide=True, insert=True),
                   dict(S(29, "c9", "On Wednesday, December 23, Elon posted about robots."), id="vi_c", new_slide=True, insert=True),
                   dict(S(30, "c9", "He is talking about machines."), id="vi_c2", new_slide=True, insert=True),
                   dict(S(31, "c9", "So, this week in short: Elon said many things."), id="vi_d", new_slide=True, insert=True)]
_p3 = td.plan(_parts, WEEK, ["2026-12-15"])
assert {"vi_a", "vi_a2", "vi_a3"} <= set(_p3["cut"]) and not ({"vi_c", "vi_c2", "vi_d"} & set(_p3["cut"])), _p3["cut"]
assert {"vi_c", "vi_c2"} <= set(td.plan(_parts, WEEK, ["2026-12-23"])["cut"])
# 🔊 a post's video scene goes with its post: between the parts of an added post, and after a narration scene
_vid = lambda i, sid: dict(S(i, "c9", ""), id=sid, kind="video", insert=True, spoken="")
_pv = _parts[:-4] + [_vid(40, "vi_v1")] + _parts[-4:]          # ... vi_a, vi_a2, [video], vi_a3, vi_c, vi_c2, vi_d
_p4 = td.plan(_pv, WEEK, ["2026-12-15"])
assert {"vi_a", "vi_a2", "vi_v1", "vi_a3"} <= set(_p4["cut"]) and not ({"vi_c", "vi_c2", "vi_d"} & set(_p4["cut"])), _p4["cut"]
_nv = slides[:14] + [_vid(41, "vi_v2")] + slides[14:]           # a video after s14 (his answer of the 15th to the Monday post)
assert "vi_v2" in td.plan(_nv, WEEK, ["2026-12-14"])["cut"] and "vi_v2" not in td.plan(_nv, WEEK, ["2026-12-18"])["cut"]
days = {x["date"]: x for x in p["days"]}
assert "2026-12-14" in days and days["2026-12-14"]["with"] == ["Sunday, December 13"] and days["2026-12-13"]["scenes"] == 2
assert abs(p["seconds"] - 5.0 * len(cut)) < 0.01

# Only the 13th: the post of the 13th and his answer to it on the 14th go together (2026-12-23); the chapter of the 13th goes.
q = td.plan(slides, WEEK, ["2026-12-13"])
assert set(q["cut"]) >= {"s23", "s24", "s02", "s03", "s04"} and {"s08", "s09", "s10"} <= set(q["cut"]) and not ({"s05", "s06", "s13"} & set(q["cut"])), q["cut"]
# Scenes already deleted are not cut again.
r = td.plan(slides, WEEK, ["2026-12-13", "2026-12-14"], deleted=["s08", "s09"])
assert "s08" not in r["cut"] and "s10" in r["cut"] and "s08" in r["all"]
# No day ticked: nothing goes.
assert td.plan(slides, WEEK, [])["cut"] == []

g = (ROOT / "web_gui.py").read_text(encoding="utf-8"); t = (ROOT / "templates/index.html").read_text(encoding="utf-8")
assert '@app.route("/api/explainer/<pid>/trim-days", methods=["POST"])' in g and "_xv.set_slides_deleted(p, narr, True)" in g and "_xv.set_slides_hidden(p, added, True)" in g and 'if action == "fix":' in g
assert "function _xvRenderTrim()" in t and 'id="xvTrimBox"' in t and "async function xvTrimUndo()" in t and "async function xvTrimFix()" in t
print("PASS  leave out days: post units by the day Elon posted, whole sentences, emptied chapters, the hook's count, warnings")
