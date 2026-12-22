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
# The 15th stays, and the chapter's own opening line stays with it.
assert not ({"s07", "s13", "s14"} & cut)
# Another account's post he answered "the same day" keeps that day (not the next dated post's).
assert {"s15", "s16"} <= cut and not ({"s17", "s18"} & cut)
# A scene that tells two posts stays unless both go; the scenes after it stay with it (no cut inside a sentence).
assert not ({"s19", "s20", "s21", "s22"} & cut)
# A chapter with no post left goes whole.
assert {"s23", "s24"} <= cut
# The hook: the week's count and days go, and the teaser of the post that goes; the series line and the close stay.
assert {"s02", "s03", "s04", "s05", "s06"} <= cut and "s01" not in cut and "s25" not in cut
warn = {w["id"]: w["why"] for w in p["warnings"]}
assert "s07" in warn and "counts" in warn["s07"] and "s20" in warn and "s17" in warn, warn
days = {x["date"]: x for x in p["days"]}
assert "2026-12-14" in days and days["2026-12-14"]["with"] == ["Sunday, December 13"] and days["2026-12-13"]["scenes"] == 2
assert abs(p["seconds"] - 5.0 * len(cut)) < 0.01

# Only the 13th: the post he answered on the 14th stays (his answer stays), the chapter of the 13th goes.
q = td.plan(slides, WEEK, ["2026-12-13"])
assert set(q["cut"]) >= {"s23", "s24", "s02", "s03", "s04"} and not ({"s08", "s09", "s10", "s05", "s06"} & set(q["cut"])), q["cut"]
# Scenes already deleted are not cut again.
r = td.plan(slides, WEEK, ["2026-12-13", "2026-12-14"], deleted=["s08", "s09"])
assert "s08" not in r["cut"] and "s10" in r["cut"] and "s08" in r["all"]
# No day ticked: nothing goes.
assert td.plan(slides, WEEK, [])["cut"] == []

g = (ROOT / "web_gui.py").read_text(encoding="utf-8"); t = (ROOT / "templates/index.html").read_text(encoding="utf-8")
assert '@app.route("/api/explainer/<pid>/trim-days", methods=["POST"])' in g and "_xv.set_slides_deleted(p, got[\"cut\"], True)" in g
assert "function _xvRenderTrim()" in t and 'id="xvTrimBox"' in t and "async function xvTrimUndo()" in t
print("PASS  leave out days: post units by the day Elon posted, whole sentences, emptied chapters, the hook's count, warnings")
