"""📅 The Elon weekly AI update (user, 2026-12-19): an item in the Idea Generator, a script that quotes the key line
of the posts he answered or gave a one hundred, and a close with no verdict and no call back. No network and no
paid call here: the search and X's pages are stand-ins."""
import json, os, re, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
from linedrive_azure.agents import elon_weekly as ew
from linedrive_azure.agents import pro_script_writer as pw

assert ew.wants_weekly("Elon on AI This Week: EU Approves Tesla FSD, Wheel Stays")
assert ew.wants_weekly("Some title", "A brief.\n" + ew.WEEKLY_MARK) and ew.wants_weekly("Title: Elon's AI Weekly: robots")
assert not ew.wants_weekly("Musk Will Win the AI Race", "a brief about Elon this week")
assert ew.is_agree("\U0001F4AF") and ew.is_agree(" \U0001F4AF\U0001F4AF ") and not ew.is_agree("\U0001F4AF agreed, this is big")

# ---- the rules: one opening host, the fixed lines, the answered post quoted, the close, the bans
for need in (ew.OPEN_LINE, "the only Host block before Chapter 1", "has two parts", "this week's highlights",
             "in the same Host block", "never copy its words or its numbers",
             "NOTHING OF YOURS BETWEEN THE HOOK AND THE FIRST CHAPTER", "no second Host block",
             "do not write it", ew.CLOSE_LINE, "THESE RULES WIN", "most significant line",
             "word for word and says who wrote it",
             "[QUOTE / RESOLVE]", "No Roz's verdict", "no call back to the hook",
             "no closing question", "[SRC: link]"):
    assert need in ew.WEEKLY_RULES, need
assert "we will see you next week" in ew.CLOSE_LINE.lower()
assert ew.WEEKLY_RULES.index(ew.OPEN_LINE) < ew.WEEKLY_RULES.index("in the same Host block")
assert ew.WEEKLY_RULES.index("in the same Host block") < ew.WEEKLY_RULES.index("NOTHING OF YOURS BETWEEN THE HOOK")
# the hook starts with what these episodes are, then this week's highlights; the hook picker gets the same form
assert "Elon Musk's eyes" in ew.OPEN_LINE
# no subscribe ask in the script: the explainer's subscribe slide, a quarter in, says the weekly words
assert ew.SUBSCRIBE_LINE not in ew.WEEKLY_RULES and "whose Host line is exactly" not in ew.WEEKLY_RULES
assert "never says \"subscribe\"" in ew.WEEKLY_RULES and "every week" in ew.SUBSCRIBE_LINE and "Subscribe" in ew.SUBSCRIBE_LINE
import explainer_video as _xv
_P = lambda t: type("P", (), {"data": {"title": t}})()
assert _xv.subscribe_series_text(_P("Elon on AI This Week: Robotaxi vs Owning a Car")) == ew.SUBSCRIBE_LINE
assert _xv.subscribe_series_text(_P("Why Chips Got Cheap")) == ""
assert ew.OPEN_LINE in ew.hook_rule() and "never in the first line" in ew.hook_rule()
from linedrive_azure.agents import hook_title_options as _hto
class _Msgs:
    def __init__(self): self.users = []
    def create(self, **kw):
        self.users.append(kw["messages"][0]["content"])
        return type("M", (), {"stop_reason": "end_turn", "usage": None, "content": [type("B", (), {"type": "text", "text": json.dumps({"hooks": [], "titles": []})})()]})()
_m = _Msgs(); _cl = type("C", (), {"beta": type("Bt", (), {"messages": _m})()})()
for _t in ("Elon on AI This Week: Robotaxi vs Owning a Car", "Why Chips Got Cheap"):
    try: _hto.make_options(_cl, "Host: words.", _t, "", before=False)
    except Exception: pass
assert len(_m.users) >= 2 and ew.OPEN_LINE in _m.users[0] and ew.OPEN_LINE not in _m.users[1], "weekly hook form to the picker only"

# ---- the search's reply is cleaned: only his own posts with a link and words
raw = json.dumps({"seen": 41, "posts": [
    {"url": "https://x.com/elonmusk/status/111111111111", "date": "2026-12-12", "text": "\U0001F4AF", "about_ai": True, "topic": "Cybercab",
     "kind": "reply", "to_handle": "@Barket", "to_url": "https://x.com/Barket/status/999000111222", "to_text": "old words"},
    {"url": "https://x.com/elonmusk/status/222222222222", "date": "2026-12-16", "text": "Grok Bot upgrades", "about_ai": True, "topic": "Grok Bot", "kind": "quote"},
    {"url": "https://x.com/elonmusk/status/222222222222", "text": "a second copy"},
    {"url": "https://example.com/not-a-post", "text": "no"}, {"url": "https://x.com/elonmusk/status/333333333333", "text": ""},
    {"url": "https://x.com/elonmusk/status/444444444444", "date": "2026-12-14", "text": "Nice rocket", "about_ai": False, "topic": "rockets"}]})
found = ew.clean_posts("Here you go:\n" + raw)
assert found["seen"] == 41 and [p["id"] for p in found["posts"]] == ["111111111111", "222222222222", "444444444444"], found
assert found["posts"][0]["to_handle"] == "Barket"

# ---- the posts he answered are read on X's pages: who, the link, the words
pages = {"111111111111": {"text": "Elon Musk\n@elonmusk\n·\nFollow\nReplying to @Barket\n\U0001F4AF\n3:21 PM · Dec 12, 2026",
                          "links": ["https://twitter.com/Barket/status/999000111222"]},
         "222222222222": {"text": "Elon Musk\n@elonmusk\n·\nFollow\nGrok Bot upgrades\n11:44 AM · Dec 16, 2026",
                          "links": ["https://x.com/mattyp/status/888000111222"]},
         "999000111222": {"text": "Dylan Barket\n@Barket\n·\nFollow\nA cat sat in front of the Cybercab for four minutes and it never moved. The car should honk.\n1:02 PM · Dec 10, 2026", "links": []},
         "888000111222": {"text": "matt palmer\n@mattyp\n·\nFollow\nWhat's new in Grok Bot: it now books reservations and cleans your inbox.\n9:00 AM · Dec 16, 2026", "links": []}}
posts = ew.read_answers(found["posts"], reader=lambda ids: {i: pages.get(i, {}) for i in ids})
assert posts[0]["to_text"].startswith("A cat sat in front of the Cybercab") and posts[0]["to_url"].endswith("/Barket/status/999000111222") and posts[0]["read"]
assert posts[1]["kind"] == "quote" and posts[1]["to_handle"] == "mattyp" and "books reservations" in posts[1]["to_text"]

sheet = ew.posts_sheet({"posts": posts, "seen": 41, "start": "2026-12-10", "end": "2026-12-17"})
for need in ("WEEK: 2026-12-10 to 2026-12-17 (say it as: December 10 to December 17, 2026)",
             "Posts of his seen from December 10 to December 17, 2026: 41. About AI: 2.",
             "1. Saturday, December 12 (2026-12-12) - topic: Cybercab", "(posted Thursday, December 10)", "He was answering @Barket, who wrote: \"A cat sat in front of the Cybercab",
             "(His whole answer is a one hundred: he agrees with that post.)", "He was showing (quoting) @mattyp", "[VERIFY BEFORE RENDER]",
             "https://x.com/elonmusk/status/111111111111"):
    assert need in sheet, need
assert "Nice rocket" not in sheet and ew.posts_sheet({"posts": []}) == ""

# ---- the brief a writer gets: the rules, then the sheet, then the brief (its mark said once)
brief = ew.weekly_brief("Elon on AI This Week: Cat Stops a Cybercab", ew.WEEKLY_MARK + "\nThe week's lead story is the cat.",
                        finder=lambda: {"posts": [dict(p) for p in found["posts"]], "seen": 41, "start": "2026-12-10", "end": "2026-12-17"},
                        reader=lambda ids: {i: pages.get(i, {}) for i in ids})
assert brief.startswith(ew.WEEKLY_MARK) and brief.count(ew.WEEKLY_MARK) == 1
assert brief.index("THE POSTS (read from X") < brief.index("The week's lead story is the cat.")
plain = ew.weekly_brief("Elon on AI This Week", "A brief.", finder=lambda: {"posts": [], "seen": 0, "error": "no Grok key"})
assert plain.startswith(ew.WEEKLY_MARK) and "THE POSTS" not in plain.split("A brief.")[0].replace(ew.WEEKLY_RULES, "") and plain.endswith("A brief.")

# ---- the Pro writer says the format once more, last; another script is left alone
msg = pw.build_pro_user_message("Elon on AI This Week: Cat Stops a Cybercab", brief)
assert "THIS SCRIPT IS THE ELON WEEKLY AI UPDATE" in msg and msg.index("THIS SCRIPT IS THE ELON WEEKLY AI UPDATE") > msg.index("THE POSTS (read from X")
assert "ONE Host block before Chapter 1" in msg and "no Weekly Update section" in msg and "no subscribe ask" in msg
assert "the Weekly Update line" not in msg
assert "ELON WEEKLY AI UPDATE" not in pw.build_pro_user_message("Musk Will Win the AI Race", "A brief about chips.")

# ---- the app: the lane, the brief format, the posts read before the script is written
gui = (ROOT / "web_gui.py").read_text(); tpl = (ROOT / "templates/index.html").read_text()
for need in ('"elon_weekly": _elon_weekly.idea_lane()', "_elon_weekly.brief_format(*weekly_week) + fmt_block",
             "lane_block = _elon_weekly.idea_lane(*week)", "text = _elon_weekly.set_week(text, *weekly_week)",
             '"/api/script/weekly-days"', "_elon_weekly.add_days_ask(script, found)", "_elon_weekly.weekly_brief, topic, description",
             'if lane_key == "elon_weekly" else'):
    assert need in gui, need
assert '<option value="elon_weekly">Elon\'s weekly AI update' in tpl
assert ew.TITLE_FORM in ew.IDEA_LANE and "no side, no verdict" in ew.IDEA_LANE
assert "_elon_weekly.shape_opening(" in gui
assert "def _shape_weekly_opening" in (ROOT / "linedrive_azure/agents/pro_script_writer.py").read_text()
for f in ("linedrive_azure/agents/elon_weekly.py", "linedrive_azure/agents/pro_script_writer.py", "web_gui.py", "templates/index.html", "explainer_postvideos.py"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"

# ---- 📅 the week and the dates (user, 2026-12-20: "we need to have a date range so I can track and we need to call
# out specific dates of specific posts"; "select the latest week from the idea generator"; "add to a script one or
# two additional days during script editing")
import datetime as dt
D = dt.date
assert ew.week_range(today="2026-12-20") == (D(2026, 12, 13), D(2026, 12, 20))                   # the latest week
assert ew.week_range("2026-12-01", "2026-12-08", today="2026-12-20") == (D(2026, 12, 1), D(2026, 12, 8))
assert ew.week_range("2026-12-18", "2026-12-30", today="2026-12-20")[1] == D(2026, 12, 20)       # never after today
assert ew.week_range("2026-10-01", "2026-12-20", today="2026-12-20")[0] == D(2026, 11, 29)       # at most three weeks
assert ew.week_line(D(2026, 12, 13), D(2026, 12, 20)) == "WEEK: 2026-12-13 to 2026-12-20"
assert ew.week_of("x\nWEEK: 2026-12-13 to 2026-12-20. Lead") == (D(2026, 12, 13), D(2026, 12, 20)) and ew.week_of("no week") is None
assert ew.week_words("2026-12-28", "2027-01-03") == "December 28, 2026 to January 3, 2027"
assert ew.day_words("2026-12-16") == "Wednesday, December 16"
assert ew.set_week(ew.WEEKLY_MARK + "\nLead.", "2026-12-13", "2026-12-20") == ew.WEEKLY_MARK + "\nWEEK: 2026-12-13 to 2026-12-20\nLead."
assert ew.set_week("WEEK: 2026-12-01 to 2026-12-08\nLead.", "2026-12-13", "2026-12-20").startswith("WEEK: 2026-12-13 to 2026-12-20\nLead")
for need in ("THE WEEK AND ITS DATES", "[PRODUCTION BEGIN] WEEK: YYYY-MM-DD to YYYY-MM-DD [PRODUCTION END]",
             "On Tuesday, December 16, Elon posted", "Never say a date the sheet does not give"):
    assert need in ew.WEEKLY_RULES, need
lane = ew.idea_lane("2026-12-13", "2026-12-20")
assert "the week of December 13 to December 20, 2026 (only those days)" in lane and 'starts with the line "WEEK: 2026-12-13 to 2026-12-20."' in lane
assert "{week" not in lane + ew.idea_lane() + ew.brief_format() and 'exactly as given: "WEEK: 2026-12-01 to 2026-12-08"' in ew.brief_format("2026-12-01", "2026-12-08")
# the brief's week reaches the search and the sheet; the brief's own WEEK line is not said twice
asked = []
b2 = ew.weekly_brief("Elon on AI This Week: Cat", ew.WEEKLY_MARK + "\nWEEK: 2026-12-10 to 2026-12-17\nThe lead.",
                     finder=lambda: asked.append(1) or {"posts": [dict(p) for p in found["posts"]], "seen": 41},
                     reader=lambda ids: {i: pages.get(i, {}) for i in ids})
assert b2.count("WEEK: 2026-12-10 to 2026-12-17") == 1 and "Posts of his seen from December 10 to December 17, 2026" in b2 and b2.rstrip().endswith("The lead.")
assert "WEEK: " in plain                                              # (no posts found: the week is still given)
# a post dated outside the week is left out; X's page gives the answered post's day
kept = ew.in_week({"posts": [{"id": "1", "date": "2026-12-09"}, {"id": "2", "date": "2026-12-12"}, {"id": "3", "date": ""}], "seen": 9}, "2026-12-10", "2026-12-17")
assert [p["id"] for p in kept["posts"]] == ["2", "3"] and kept["start"] == D(2026, 12, 10)
assert ew.embed_day(pages["999000111222"]) == "2026-12-10" and posts[0]["to_date"] == "2026-12-10"
# Add days: the days offered, the request for the refiner, nothing to add
old_script = ("# Elon on AI This Week: Cat\n[PRODUCTION BEGIN] WEEK: 2026-12-10 to 2026-12-17 [PRODUCTION END]\nHost: From December 10 to "
              "December 17...\n[PRODUCTION BEGIN] [SRC: https://x.com/elonmusk/status/111111111111] [PRODUCTION END]\n" + ew.CLOSE_LINE)
assert ew.more_days(old_script, today="2026-12-19") == (D(2026, 12, 18), D(2026, 12, 19))
assert ew.more_days("no line", today="2026-12-19") == (D(2026, 12, 18), D(2026, 12, 19))
extra = {"start": "2026-12-18", "end": "2026-12-19", "seen": 5, "posts": [
    {"id": "111111111111", "url": "https://x.com/elonmusk/status/111111111111", "date": "2026-12-18", "text": "old", "about_ai": True, "topic": "Cybercab"},
    {"id": "555555555555", "url": "https://x.com/elonmusk/status/555555555555", "date": "2026-12-19", "text": "Optimus v3 walks", "about_ai": True, "topic": "Optimus"}]}
ask, new = ew.add_days_ask(old_script, extra)
assert new == (D(2026, 12, 10), D(2026, 12, 19)), new
for need in ("ADD MORE DAYS TO THIS WEEKLY EPISODE", "[PRODUCTION BEGIN] WEEK: 2026-12-10 to 2026-12-19 [PRODUCTION END]", "From December 10 to December 19",
             "Saturday, December 19 (2026-12-19) - topic: Optimus", "Optimus v3 walks", "1 more posts seen, 1 about AI", ew.CLOSE_LINE):
    assert need in ask, need
assert "status/111111111111" not in ask                               # (a post the script already has is not added twice)
assert ew.add_days_ask(old_script, {**extra, "posts": extra["posts"][:1]})[0] == ""

# the app's job: the search, the refiner and the answer (stand-ins; no paid call)
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", str(tmp / "channel"))
import web_gui
got = web_gui._weekly_add_days(old_script, "Elon on AI This Week: Cat", "2026-12-18", "2026-12-19",
                               finder=lambda a, b: dict(extra), reader=lambda ids: {},
                               refiner=lambda script, ask, model="claude", title="": (script.replace("to 2026-12-17", "to 2026-12-19") + "\nHost: On Saturday, December 19, Elon posted: Optimus v3 walks", "stand-in", ""))
assert got["success"] and got["posts"] == 1 and got["week"] == ["2026-12-10", "2026-12-19"] and "On Saturday, December 19" in got["updated_script"] and not got["note"], got
none = web_gui._weekly_add_days(old_script, "t", "2026-12-18", "2026-12-19", finder=lambda a, b: {"posts": [], "seen": 0}, reader=lambda ids: {})
assert not none["success"] and "No new post about AI" in none["error"]
failed = web_gui._weekly_add_days(old_script, "t", "2026-12-18", "2026-12-19", finder=lambda a, b: {"posts": [], "error": "no Grok key"})
assert not failed["success"] and "unchanged" in failed["error"]
c = web_gui.app.test_client()
wk = c.post("/api/script/weekly-week", json={"script": old_script, "title": "Elon on AI This Week: Cat"}).get_json()
assert wk["weekly"] and wk["week"] == ["2026-12-10", "2026-12-17"] and wk["week_words"] == "December 10 to December 17, 2026"
assert c.post("/api/script/weekly-days", json={"script": "Host: hello", "title": "Another video", "from": "2026-12-18", "to": "2026-12-19"}).status_code == 400
assert c.post("/api/script/weekly-days", json={"script": old_script, "title": "x", "from": "", "to": ""}).status_code == 400
for need in ('id="ideaGenWeekFrom"', "function ideaWeekLatest()", "week_from: _ideaWeek().week_from", "..._ideaWeek(), ...ideaWeekDescribeExtra(), progress_id: barId",
             'id="weeklyDaysBtn"', "function weeklyAddDays()", "_weeklyWeekBadge(mainScript)", "'/api/script/weekly-days'"):
    assert need in tpl, need
# ---- one Host block before Chapter 1 (Christian, 2026-12-21): the series line, then this week's tease
def _hosts_before_chapter(script):
    cut = re.search(r"(?m)^[ \t]*(?:#{1,6}[ \t]+)?Heading:[ \t]*Chapter[ \t]+1\b", script)
    pre = script[:cut.start()] if cut else script
    return re.findall(r"(?m)^[ \t]*Host:[ \t]*", pre), pre

def _opening_spoken(script):
    hosts, pre = _hosts_before_chapter(script)
    assert len(hosts) == 1, pre
    m = re.search(r"(?m)^[ \t]*Host:[ \t]*(.*)$", pre)
    lines = [m.group(1).strip()] if m.group(1).strip() else []
    for line in pre[m.end():].splitlines():
        stripped = line.strip()
        if not stripped:
            if lines:
                break
            continue
        if stripped.startswith("[") or stripped.startswith("_") or stripped.startswith("Title:") or stripped.startswith("Heading:"):
            break
        lines.append(stripped)
    return " ".join(lines)

TWO_HOSTS = """FINAL HOOK:
Host:
From December thirteenth to December twentieth, twenty twenty-six, we found forty three Elon Musk posts.
The lead is Tesla Robotaxi versus owning a car.
[PRODUCTION BEGIN]
[VERIFY BEFORE RENDER] 43 posts, 12 about AI.
[PRODUCTION END]
________________________________________
Title: Elon on AI This Week: Tesla Robotaxi vs Owning a Car
Script-ID: ld-23d0562794
[PRODUCTION BEGIN]
WEEK: 2026-12-13 to 2026-12-20
[PRODUCTION END]
________________________________________
Heading: Weekly Update
Host:
This is our weekly update on Elon Musk and AI, and a new one comes out every week, so subscribe and you will get the next one.
Heading: Chapter 1 - Robotaxi
Host:
On Tuesday, December 16, Elon posted: the car drives itself.
Heading: Chapter 2 - Grok
Host:
On Wednesday, December 17, Elon posted: Grok reads the mail.
"""
shaped = ew.shape_opening(TWO_HOSTS)
hosts, pre = _hosts_before_chapter(shaped)
assert hosts == ["Host:"], pre
assert "Heading: Weekly Update" not in shaped and "Weekly Update" not in pre
spoken = _opening_spoken(shaped)
assert spoken.startswith(ew.OPEN_LINE), spoken
tease = spoken[len(ew.OPEN_LINE):].lstrip()
assert tease.startswith("From December thirteenth to December twentieth"), tease
assert "forty three" in tease and "Tesla Robotaxi versus owning a car" in tease
assert "subscribe" not in spoken.lower() and spoken.count(ew.OPEN_LINE) == 1
assert "WEEK: 2026-12-13 to 2026-12-20" in shaped and "Script-ID: ld-23d0562794" in shaped
assert "[VERIFY BEFORE RENDER] 43 posts, 12 about AI." in shaped
assert "On Tuesday, December 16, Elon posted: the car drives itself." in shaped
assert "On Wednesday, December 17, Elon posted: Grok reads the mail." in shaped
assert shaped.index("Heading: Chapter 1 - Robotaxi") < shaped.index("On Tuesday, December 16")
assert ew.shape_opening(shaped) == shaped
# a hook that already has the purpose still teases this week, still one host
already = ew.shape_opening(shaped)
assert _hosts_before_chapter(already)[0] == ["Host:"] and _opening_spoken(already).startswith(ew.OPEN_LINE)
# not a weekly script, or a weekly script with no Chapter 1 yet: left as written
other = "Title: Musk Will Win\nHost: One.\nHeading: Weekly Update\nHost: Two.\nHeading: Chapter 1 - X\nHost: Three.\n"
assert ew.shape_opening(other) == other
no_chapter = "Title: Elon on AI This Week: Cat\nHost: From December 10.\nHeading: Weekly Update\nHost: " + ew._OLD_UPDATE_LINE + "\n"
assert ew.shape_opening(no_chapter) == no_chapter
# the app's hosts passage, already sitting before Chapter 1, stays its own section
with_hosts = shaped.replace(
    "Heading: Chapter 1 - Robotaxi",
    "Heading: Who We Are\nHost:\nChristian and I have spent more than forty years, between us, working at some of the largest software companies in the world.\nHeading: Chapter 1 - Robotaxi")
kept_hosts = ew.shape_opening(with_hosts)
assert "Heading: Who We Are" in kept_hosts and "forty years" in kept_hosts.split("Heading: Chapter 1")[0]
assert kept_hosts.split("Heading: Who We Are")[0].count("\nHost:") == 1
assert "—" not in spoken and "by the end" not in spoken and "you will learn" not in spoken
wired = pw._shape_weekly_opening("Elon on AI This Week: Tesla Robotaxi vs Owning a Car", ew.WEEKLY_MARK, TWO_HOSTS)
assert _hosts_before_chapter(wired)[0] == ["Host:"] and _opening_spoken(wired).startswith(ew.OPEN_LINE)
assert pw._shape_weekly_opening("Musk Will Win the AI Race", "A brief about chips.", other) == other

print("PASS  Elon weekly update: the Idea Generator lane, the posts he answered read and quoted, the close with no verdict or call back; the week picked in the Idea Generator and carried to the brief and the script, each post said with its day, Add days on a script; one opening Host block before Chapter 1")

# Who wrote a post, what Elon did with it, and his stance (the creator, 2026-12-21: "add that 'elon replied to or
# forwarded or commented' on post that you are talking about as they aren't dont by him. It needs to be clear when he
# agrees with a '100' emoticon, an other emoticons who we know his stance")
for need in ("WHO WROTE IT, AND WHAT ELON DID WITH IT", "Never let a viewer think Elon wrote a post he did not write",
             "HIS STANCE, as its own short sentence", "a laughing face = he finds it funny (not the same as agreeing)",
             "He did not say if he agrees.", "never say only \"Elon posted\" for words another account wrote"):
    assert need in ew.WEEKLY_RULES, need
assert ew.stance("\U0001F4AF") == "a one hundred: he agrees with that post" and ew.stance("\U0001F3AF").startswith("a bullseye")
assert "funny" in ew.stance("\U0001F602\U0001F602") and "praises" in ew.stance("\U0001F525")
assert ew.stance("True") == "he agrees with that post" and ew.stance("Yes!") == "he agrees with that post" and "disagrees" in ew.stance("False")
assert "did not say whether he agrees" in ew.stance("Interesting") and "did not say whether he agrees" in ew.stance("!!")
assert ew.stance("Hey genius, we can't both lose money and get zero training data. Hello?") == "" and ew.stance("") == ""
_sheet = ew.posts_sheet({"start": "2026-12-13", "end": "2026-12-20", "seen": 2, "posts": [
    {"text": "\U0001F3AF", "url": "https://x.com/elonmusk/status/21", "date": "2026-12-16", "about_ai": True, "topic": "Grok", "kind": "reply",
     "to_handle": "dylan", "to_text": "Grok is now the top model on the leaderboard.", "to_url": "https://x.com/dylan/status/20"},
    {"text": "This is the way", "url": "https://x.com/elonmusk/status/23", "date": "2026-12-17", "about_ai": True, "topic": "Grok", "kind": "quote",
     "to_handle": "sam", "to_text": "Compute is the new oil.", "to_url": "https://x.com/sam/status/22"}]})
assert "(His whole answer is a bullseye: he says that post is exactly right.)" in _sheet, _sheet
assert "SAY WHO DID WHAT: @dylan wrote that post, not Elon. Elon replied to it." in _sheet
assert "SAY WHO DID WHAT: @sam wrote that post, not Elon. Elon shared it with his own words (a quote post)." in _sheet
print("OK weekly: who wrote a post, what Elon did with it, his stance")

# The script never talks about the search (the creator, 2026-12-21, of "Not found in our search" on a card)
assert "NEVER TALK ABOUT THE SEARCH" in ew.WEEKLY_RULES and "ask for NO card, placeholder or note for it" in ew.WEEKLY_RULES
_s2 = ew.posts_sheet({"start": "2026-12-13", "end": "2026-12-20", "seen": 1, "posts": [
    {"text": "There are also usage bugs that are being fixed", "url": "https://x.com/elonmusk/status/31", "date": "2026-12-19", "about_ai": True,
     "topic": "Grok Bot", "kind": "reply", "to_handle": "SystemsArthur", "to_text": "", "to_url": "https://x.com/SystemsArthur/status/30"}]})
assert "never tell the viewer it could not be read" in _s2 and "SAY WHO DID WHAT: @SystemsArthur wrote that post, not Elon. Elon replied to it." in _s2
import explainer_video as _xv
assert "NEVER SHOW HOW THE VIDEO WAS MADE" in _xv.SYSTEM_PROMPT
print("OK weekly: nothing about the search is said or shown")

# Four or five parts, the posts grouped, not one post after another (the creator, 2026-12-21)
for need in ("FOUR OR FIVE PARTS, NOT ONE POST AFTER ANOTHER", "never more than 5 and never one chapter a post",
             "OPEN it in one or two sentences", "say in a plain sentence what links one post to the next",
             "never three posts in a row in the same form", "facts only, no opinion, no verdict"):
    assert need in ew.WEEKLY_RULES, need
assert "one chapter a topic" not in ew.WEEKLY_RULES
assert "proposes the script's 4 or 5 PARTS" in ew.brief_format()
print("OK weekly: four or five parts with grouped posts")

# A very quick recap before the close (the creator, 2026-12-21: "so the ending isn't so abrupt")
for need in ("The Week in Short", "So, this week in short:", "three to five sentences in all and no more than about 60 words",
             "Nothing new, no quote read again in full, no opinion and no verdict", "Right after the recap the Host says exactly"):
    assert need in ew.WEEKLY_RULES, need
assert ew.WEEKLY_RULES.index("The Week in Short") < ew.WEEKLY_RULES.index(ew.CLOSE_LINE)
print("OK weekly: a quick recap before the close")
assert "Come back next week for the next update." in ew.CLOSE_LINE and "subscribe" not in ew.CLOSE_LINE.lower()
print("OK weekly: the close asks viewers back for next week's update")

# ➕ Posts an episode missed, added as scenes (the creator, 2026-12-21: "look at X, grab those posts, generate the
# script, and add them as scenes to the episode I'm working on")
_found = {"posts": [
    {"url": "https://x.com/elonmusk/status/2135000000000000011", "date": "2026-12-21", "text": "\U0001F4AF", "about_ai": True, "topic": "Grok",
     "kind": "reply", "to_handle": "dylan", "to_text": "Grok 4.8 is the best coding model now.", "to_url": "https://x.com/dylan/status/2135000000000000010"},
    {"url": "https://x.com/elonmusk/status/2135000000000000013", "date": "2026-12-21", "text": "Dinner was good", "about_ai": False},
    {"url": "https://x.com/elonmusk/status/2135000000000000012", "date": "2026-12-20", "text": "Optimus will do your dishes", "about_ai": True, "kind": "post"},
    {"url": "https://x.com/elonmusk/status/2134474287478452680", "date": "2026-12-19", "text": "in the script already", "about_ai": True}]}
_new = ew.late_new("[SRC: https://x.com/elonmusk/status/2134474287478452680]", _found)
assert [n["id"][-2:] for n in _new] == ["12", "11", "13"], "the ones the script has not, about AI first, by day"
assert _new[1]["day"] == "Monday, December 21" and _new[1]["stance"].startswith("a one hundred")
_sys, _user = ew.late_ask(_new[:2])
for need in ("more posts of the same week", "Never let a viewer think Elon wrote a post he did not write",
             "Never talk about a search", "Reply with JSON only", "NEVER say or hint that these posts came in late",
             "EVERY passage starts with its own post's day"):
    assert need in _sys, need
assert "@dylan wrote that post, not Elon." in _user and "(His whole answer is a one hundred: he agrees with that post.)" in _user
assert ew.late_ask(_new[:1], first=False)[0] == ew.late_ask(_new[:1], first=True)[0]        # (no "these came in late" opening: the creator, 2026-12-21)
_ps = ew.late_parse('sure: {"passages": [{"id": "2135000000000000011", "text": " On Monday,  Dylan wrote ... "}, {"id": "999", "text": "not asked for"}, {"id": "2135000000000000012", "text": ""}]}', _new[:2])
assert _ps == [{"id": "2135000000000000011", "url": "https://x.com/elonmusk/status/2135000000000000011", "text": "On Monday, Dylan wrote ...", "day": "Monday, December 21"}], _ps
assert ew.late_parse("no json", _new) == []
_blk = ew.late_script_block(_ps)
assert _blk.startswith("Heading: More Posts This Week\n") and "[SRC: https://x.com/elonmusk/status/2135000000000000011]" in _blk and "Host:\nOn Monday, Dylan wrote ..." in _blk
assert not ew.late_script_block(_ps, first=False).startswith("Heading:")
import pathlib as _pl
_root = _pl.Path(__file__).resolve().parents[1]
_gui, _tpl = (_root / "web_gui.py").read_text(encoding="utf-8"), (_root / "templates/index.html").read_text(encoding="utf-8")
for need in ('@app.route("/api/explainer/<pid>/late-posts", methods=["POST"])', 'lane="late"', "_elon_weekly.late_ask(posts, first)",
             '_xv.insert_add(proj, prev, "", known=base, kind="slide", text=part)', "_xv.insert_set_talk(proj, rec[\"id\"], f, part", "leak_guard(ps[\"text\"])"):
    assert need in _gui, need
for need in ('id="xvLateBox"', "function _xvRenderLate()", "async function xvLateFind()", "async function xvLateAdd()", "Posts this episode missed"):
    assert need in _tpl, need
print("OK weekly: posts an episode missed become scenes")

# An emoji is said as what he did, and shown as the emoji itself (user, 2026-12-22: "just say he 'laughed' or 'sighed'
# or whatever the emoticon represents but then show the EXACT emoticon on the screen don't also say the emoticon
# shape AND say what it means as well").
assert "SAY THE REACTION, NOT THE EMOJI" in ew.WEEKLY_RULES and "never says both the emoji and what it means" in ew.WEEKLY_RULES
assert "answered with only an emoji; (3)" not in ew.WEEKLY_RULES and "which means he agrees" not in ew.WEEKLY_RULES
_e = ew.emoji_said_fix('Schumer wrote: "Chalamet is 100% correct." Elon answered with only a laughing face emoji. He laughed at the post. Next.')
assert _e == 'Schumer wrote: "Chalamet is 100% correct." He laughed at the post. Next.', _e
assert ew.emoji_said_fix("Elon replied with a long post. He agrees.") == "Elon replied with a long post. He agrees."
assert ew.emoji_said_fix("Elon answered with a fire emoji. Tesla shipped it.") == "Elon answered with a fire emoji. Tesla shipped it."   # nothing else says what he did
import pathlib as _pl
_root = _pl.Path(__file__).resolve().parents[1]
assert "AN EMOJI ANSWER IS SHOWN AS THE EMOJI ITSELF" in (_root / "explainer_video.py").read_text(encoding="utf-8")
assert "emoji_said_fix(ps[\"text\"])" in (_root / "web_gui.py").read_text(encoding="utf-8")
print("OK weekly: an emoji answer is said as the reaction and shown as the emoji")

# The last post ends on "And that was it for the week.", then the recap, then the close (user, 2026-12-22).
assert ew.LAST_LINE == "And that was it for the week." and ew.LATE_LAST_LINE == ew.LAST_LINE
assert ew.WEEKLY_RULES.index(ew.LAST_LINE) < ew.WEEKLY_RULES.index("So, this week in short:") < ew.WEEKLY_RULES.index(ew.CLOSE_LINE)
assert "That is it for this week" not in ew.CLOSE_LINE
assert ew.with_last_line("He laughed.") == "He laughed. And that was it for the week." and ew.with_last_line(ew.with_last_line("A.")) == "A. And that was it for the week."
assert ew.without_last_line("He laughed. And that was it for the week.") == "He laughed." and ew.has_last_line("x and that was it for the week") and not ew.has_last_line("He laughed.")
_wg = (_root / "web_gui.py").read_text(encoding="utf-8")
assert 'passages[-1]["text"] = _elon_weekly.with_last_line(passages[-1]["text"])' in _wg and "without its closing line" in _wg
print("OK weekly: the last post ends on its line, and new posts move it to the new last scene")
assert ew.is_recap("So, this week in short: Elon said") and ew.is_recap("This week in short, he") and not ew.is_recap("On Monday, Elon")
assert "_elon_weekly.is_recap(" in _wg
print("OK weekly: posts added later stay ahead of the recap")

# The count up front after posts are added (user, 2026-12-22: "make sure ... that the count up front reflects that
# as well"; picked: AI posts only, fix only "of the fifteen", automatically).
import datetime as _d2
_sc = [("s07", "From December thirteenth to December twentieth,"), ("s08", "twenty twenty-six, we found forty three Elon Musk posts."),
       ("s09", "Fifteen were about AI, and"), ("s10", "the biggest claim had no price."), ("s11", "Grok Bot got five."),
       ("s16", "Grok Bot got five of the fifteen AI posts. Grok Bot is Elon's AI assistant.")]
assert ew.base_ai_count(_sc) == 15
_ed = {e["id"]: e["text"] for e in ew.count_edits(_sc, 24, _d2.date(2026, 12, 21))}
assert _ed == {"s07": "From December thirteenth to December twenty-first,",
               "s08": "twenty twenty-six, we cover twenty four Elon Musk posts about AI.",
               "s09": "All of them are in this episode, and",
               "s16": "Grok Bot got five of the AI posts. Grok Bot is Elon's AI assistant."}, _ed
_sc2 = [(i, _ed.get(i, t)) for i, t in _sc]
assert ew.count_edits(_sc2, 24, _d2.date(2026, 12, 21)) == []                      # nothing more to change
assert [e["id"] for e in ew.count_edits(_sc2, 27, None)] == ["s08"]                 # more posts later: only the number
assert ew.count_edits(_sc, 24, _d2.date(2026, 12, 19))[0]["id"] == "s08"            # an earlier day never moves the week's end back
assert ew.num_words(24) == "twenty four" and ew.num_words(112) == "one hundred twelve" and ew.words_num("forty three") == 43 and ew.words_num("posts") is None
assert ew.spoken_day(_d2.date(2026, 12, 21)) == "December twenty-first" and ew.spoken_day(_d2.date(2026, 1, 30)) == "January thirtieth"
assert "counts = _xv_hook_counts_update(proj, client, cancel, status, new_n=len(passages))" in _wg and 'if action == "counts":' in _wg
print("OK weekly: the count up front follows the posts that are added")

# A one-word answer is said as what he did; a 💯 is "gave it a one hundred" (the creator, 2026-12-23)
_t1 = 'That account wrote: "This is the battle. Truth." Elon replied with one word: "Yes." Elon agrees. The post is about Grok.'
assert ew.emoji_said_fix(_t1) == 'That account wrote: "This is the battle. Truth." Elon agrees. The post is about Grok.', ew.emoji_said_fix(_t1)
_t2 = 'He said: "Very impressive model production line!" Elon praises it.'
assert ew.emoji_said_fix(_t2) == _t2
assert "A ONE-WORD ANSWER IS SAID THE SAME WAY" in ew.WEEKLY_RULES and "Elon gave it a one hundred." in ew.WEEKLY_RULES
assert 'not \"a one "' not in ew.EMOJI_RULE and "the one exception is the" in ew.EMOJI_RULE
print("OK weekly: a one-word answer and a one hundred are said as what he did")
_t3 = 'demand. Elon shared it with one word, "Definitely." Elon agrees. The post is about energy.'
assert ew.emoji_said_fix(_t3) == 'demand. Elon agrees. The post is about energy.', ew.emoji_said_fix(_t3)
_t4 = 'generation. Elon answered with a one hundred symbol, which means he agrees. Elon agrees. The post is about energy.'
assert ew.emoji_said_fix(_t4) == 'generation. Elon gave it a one hundred. The post is about energy.', ew.emoji_said_fix(_t4)
_t5 = 'Elon replied, "Very impressive model production line!" Elon praises it.'
assert ew.emoji_said_fix(_t5) == _t5
print("OK weekly: shared with one word, and an explained one hundred")

# 🎬 a post added later is told in two to four scenes, cut at sentence ends (the creator, 2026-12-23)
_pp = ('On Monday, December 21, Elon shared a post from SpaceX. SpaceX wrote: "Our Starlink production facility in Bastrop, Texas is where we build '
       'kits with our partners and suppliers every single day. It is also where our future satellites will be built. Really." Elon added his own words: "K3 or bust!" He shared it to highlight the '
       'plan for building these satellites at the Texas facility.')
_ps = ew.split_passage(_pp)
assert " ".join(_ps) == _pp and len(_ps) == 4 and _ps[0].endswith("from SpaceX.") and _ps[1].startswith("SpaceX wrote:") and _ps[1].endswith('Really."'), _ps
assert _ps[2].startswith("Elon added") and _ps[3].startswith("He shared it to")
assert ew.split_passage("Elon posted a short line. It is short.") == ["Elon posted a short line. It is short."]
assert len(ew.split_passage("So, this week in short: " + "Elon said many things about many topics. " * 12)) == 1
assert "part 3 of 4" in ew.part_note(2, _ps) and "his exact reply text" in ew.part_note(2, _ps) and "what the post is about" in ew.part_note(3, _ps)
assert "who posted and when" in ew.part_note(0, _ps) and "quoted words" in ew.part_note(1, _ps) and ew.part_note(0, ["one"]) == ""
assert "_elon_weekly.split_passage(whole)" in _wg and "def _xv_talk_parts(" in _wg and "feedback=notes.get(iid) or \"\"" in _wg
print("OK weekly: a post added later is told in several scenes from one reading")
assert "ONE POST AT A TIME, IN THIS ORDER" in ew.WEEKLY_RULES and "never leave commentary that belongs to no post" in ew.WEEKLY_RULES
print("OK weekly: one post at a time: the post, its quoted line, the commentary on it, then the next post")
assert "KEEP EACH POST SHORT" in ew.WEEKLY_RULES and "AT MOST THREE SENTENCES" in ew.WEEKLY_RULES
print("OK weekly: the commentary on one post is short")
_k, _g = ew.with_their_post([{"id": "1", "kind": "post", "text": "a"}, {"id": "2", "kind": "reply", "to_handle": "x", "to_text": ""},
                             {"id": "3", "kind": "reply", "to_handle": "y", "to_text": "their words"}, {"id": "4", "to_url": "https://x.com/z/status/9"}])
assert [p["id"] for p in _k] == ["1", "3"] and [p["id"] for p in _g] == ["2", "4"]
assert "AN ANSWER IS TOLD ONLY WITH THE POST IT ANSWERS" in ew.WEEKLY_RULES and "_elon_weekly.with_their_post(found.get(\"posts\") or [])" in _wg
print("OK weekly: an answer whose post could not be read is left out")

# 📊 The topic chart totals the count the hook says: one bar for the posts added later; a post told in two scenes
# counts once and a hidden post is not counted (user, 2026-12-23: "the total says 32 posts ... this only totals 15").
import linedrive_azure.agents.elon_weekly as _ewc
_scr = "Heading: More Posts This Week\n[PRODUCTION BEGIN]\n[SRC: https://x.com/elonmusk/status/1]\n[PRODUCTION END]\nHost:\nOn Monday, December 14, Elon shared a post from Jesse Peltan, who wrote: \"1 joule.\" Elon added his own words: \"Almost no one.\"\n\n[PRODUCTION BEGIN]\n[SRC: https://x.com/elonmusk/status/2]\n[PRODUCTION END]\nHost:\nOn Tuesday, December 15, Elon shared a post from Andrew Curran.\n"
_late = [{"id": "vi_a", "talk": {"text": 'On Monday, December 14, Elon shared a post from Jesse Peltan, who wrote: "1 joule."'}},
         {"id": "vi_b", "talk": {"text": 'Elon added his own words: "Almost no one."'}},
         {"id": "vi_c", "talk": {"text": "On Tuesday, December 15, Elon shared a post from Andrew Curran."}}]
assert [v["id"] for v in _ewc.late_post_scenes(_scr, _late)] == ["vi_a", "vi_c"]
assert [v["id"] for v in _ewc.late_post_scenes(_scr, _late, hidden=["vi_c"])] == ["vi_a"]
assert [v["id"] for v in _ewc.late_post_scenes("no late part", _late)] == ["vi_a", "vi_b", "vi_c"]
_ch = ('<section id="s11"><span data-ph="grok_bot_posts">5</span></section><section id="s12"><span data-ph="grok_bot_posts">5</span>'
       '<span data-ph="cybercab_posts">3</span><span data-ph="fsd_posts">1</span></section>')
assert _ewc.topic_chart(_ch) == ("s12", False)
assert _ewc.topic_chart(_ch.replace('</section>', '<span data-ph="more_posts">9</span></section>')) == ("s12", True)
# The added posts are spread over the topics: the hook's lines, every chapter line and the chart say the new counts
# (user, 2026-12-23: "scene s033 says there is 3 posts for cybercab but there are 4 ... ALWAYS UPDATE THE TOTAL POST,
# their groups on the bar chart each week, and the scene that talk about the number of posts for the next group").
_tsc = [("s08", "we cover thirty eight Elon Musk posts about AI."), ("s11", "Grok Bot got five."), ("s12", "Grok models and Cybercab, three each."),
        ("s16", "Grok Bot got five of the AI posts. Grok Bot is Elon's AI assistant."), ("s33", "Cybercab got three posts, and one of them is the week's lead."),
        ("s50", "Grok models got three posts. On Monday"), ("s64", "Full Self-Driving got one post. On Thursday")]
_tk = ["cybercab_posts", "fsd_posts", "grok_bot_posts", "grok_models_posts"]
assert _ewc.topic_keys({"ai_posts": 1, "posts_found": 1, "more_posts": 1, "fsd_posts": 1, "price": 1}) == ["fsd_posts"]
_tsu = _ewc.topic_subjects(_tsc, _tk)
assert _tsu == {"grok_bot_posts": ("s16", "Grok Bot"), "cybercab_posts": ("s33", "Cybercab"), "grok_models_posts": ("s50", "Grok models"), "fsd_posts": ("s64", "Full Self-Driving")}, _tsu
_te = {e["id"]: e["text"] for e in _ewc.topic_edits(_tsc, _tsu, {"grok_bot_posts": 11, "cybercab_posts": 4, "grok_models_posts": 3, "fsd_posts": 2})}
assert _te == {"s11": "Grok Bot got eleven.", "s12": "Grok models got three and Cybercab four.",
               "s16": "Grok Bot got eleven of the AI posts. Grok Bot is Elon's AI assistant.",
               "s33": "Cybercab got four posts, and one of them is the week's lead.", "s64": "Full Self-Driving got two posts. On Thursday"}, _te
assert _ewc.topic_edits(_tsc, _tsu, {"grok_bot_posts": 5, "cybercab_posts": 3, "grok_models_posts": 3, "fsd_posts": 1}) == []
assert _ewc.topic_edits(_tsc, _tsu, {"grok_bot_posts": 5, "cybercab_posts": 4, "grok_models_posts": 4, "fsd_posts": 1})[0]["text"] == "Grok models and Cybercab, four each."
assert _ewc.topic_parse('ok {"vi_a": "cybercab_posts", "vi_b": "nope"}', ["vi_a", "vi_b", "vi_c"], _tk) == {"vi_a": "cybercab_posts", "vi_b": "other", "vi_c": "other"}
_tn = _ewc.topic_chart_note({"grok_bot_posts": 11, "cybercab_posts": 4}, _tsu, 9, 24)
assert 'data-ph="more_posts">9</span>' in _tn and "total 24" in _tn and 'Grok Bot 11 (data-ph="grok_bot_posts")' in _tn
assert "NO bar for other posts" in _ewc.topic_chart_note({"grok_bot_posts": 11}, _tsu, 0, 11)
print("OK weekly: the topic chart gets a bar for the added posts; one post counts once; hidden posts are not counted")

# 🎬 In a weekly episode the intro clip follows the opening's subscribe line (user, 2026-12-23).
import explainer_video as _xvw
class _WP:
    def __init__(self, title, script=""): self.data, self._s = {"title": title}, script
    def read(self, name): return self._s
_wsl = [{"id": "s05", "spoken": "and give you the context behind it,"}, {"id": "s06", "spoken": "so subscribe to get the next one."}, {"id": "s07", "spoken": "From December thirteenth"}]
assert _xvw.weekly_intro_after(_WP("Elon on AI This Week: Tesla Robotaxi vs Owning a Car"), _wsl) == "s06"
assert _xvw.weekly_intro_after(_WP("How transformers work"), _wsl) == ""
assert _xvw.weekly_intro_after(_WP("Elon on AI This Week: X"), _wsl[:1]) == ""
print("OK weekly: the intro clip follows the opening's subscribe line")

# 📅 The recap slide's date range runs to the last day the episode covers now (user, 2026-12-24).
import datetime as _rdt
from linedrive_azure.agents import elon_weekly as _rew
_rsec = ('<section id="vi_1"><div class="kicker">This week in short</div><h2>What Elon said</h2>'
         '<div class="chip" data-anim="pop">Dec 13 to 20, 2026</div><div>Elon\'s post, Dec 16</div></section>')
_rgot = _rew.recap_dates(_rsec, _rdt.date(2026, 12, 13), _rdt.date(2026, 12, 24))
assert ">Dec 13 to 24, 2026<" in _rgot and "Elon's post, Dec 16" in _rgot, _rgot
_roth = _rsec.replace("This week in short", "Posts by topic")
assert _rew.recap_dates(_roth, _rdt.date(2026, 12, 13), _rdt.date(2026, 12, 24)) == _roth
assert _rew.range_label(_rdt.date(2026, 12, 27), _rdt.date(2027, 1, 2)) == "Dec 27 to Jan 2, 2027"
assert ">Dec 13 to 24, 2026<" in _rew.recap_dates(_rsec.replace("Dec 13 to 20, 2026", "Dec 13 – Dec 20, 2026"), _rdt.date(2026, 12, 13), _rdt.date(2026, 12, 24))
print("OK weekly: the recap slide's date range runs to the last day covered")

# ---- Show his posts: rank each AI post, leave the unticked ones out, reuse the saved list (no second search)
os.environ["ELON_WEEKLY_CACHE"] = str(tmp / "elon_week_cache")
_LONG = ("Tesla will launch unsupervised Full Self-Driving in Austin on December 20. The price is $99 a month and the "
         "car drives itself with no one waiting in the seat. This announcement changes what owning a car means for "
         "anyone who has been waiting on a robotaxi.")
_QUOTE = "Grok will write the whole email and send it before you ask it to do that again today."
_HIGH = {"id": "777777777777", "url": "https://x.com/elonmusk/status/777777777777", "date": "2026-12-16",
         "text": _LONG, "about_ai": True, "topic": "Full Self-Driving", "kind": "post"}
_LOW = {"id": "666666666666", "url": "https://x.com/elonmusk/status/666666666666", "date": "2026-12-14",
        "text": "Yes", "about_ai": True, "topic": "Grok", "kind": "reply"}
_THIN = {"id": "666666666666", "url": "https://x.com/elonmusk/status/666666666666", "date": "2026-12-14",
         "text": "Yes", "about_ai": True, "topic": "Grok", "kind": "post"}
_AGREED = {"id": "555555555555", "url": "https://x.com/elonmusk/status/555555555555", "date": "2026-12-15",
           "text": "Yes", "about_ai": True, "topic": "Full Self-Driving", "kind": "reply", "to_text": _LONG}
_OTHER = {"id": "444444444444", "url": "https://x.com/elonmusk/status/444444444444", "date": "2026-12-13",
          "text": "Nice rocket", "about_ai": False, "topic": "rockets", "kind": "post"}
assert ew.score_post(_HIGH) == {"score": 100, "band": "High", "keep": True,
                                "why": "Own post · a long post, an announcement, a number"}
assert ew.score_post(_LOW)["score"] == 13 and ew.score_post(_LOW)["band"] == "Low" and ew.score_post(_LOW)["keep"] is False
assert ew.score_post(_THIN)["score"] == 30 and ew.score_post(_THIN)["keep"] is False
assert ew.score_post({"text": "\U0001F4AF", "kind": "reply"})["score"] == 13
assert ew.score_post(_AGREED)["score"] == 42 and ew.score_post(_AGREED)["keep"] is True and ew.score_post(_AGREED)["band"] == "Medium"
assert ew.score_post({"text": _QUOTE, "kind": "quote"})["score"] == 77
assert ew.score_post({**_LOW, "importance": 5})["score"] == 23 and ew.score_post({**_LOW, "importance": 5})["keep"] is False
assert ew.score_post({**_HIGH, "importance": 0})["score"] == 90
_ranked = ew.rank_posts([dict(_LOW), dict(_HIGH), {"id": "333333333333", "text": _QUOTE, "kind": "quote", "date": "2026-12-17"}])
assert [p["score"] for p in _ranked] == [100, 77, 13] and [p["keep"] for p in _ranked] == [True, True, False]
assert [p["band"] for p in _ranked] == ["High", "High", "Low"]
_reach = ew.rank_posts([{**_HIGH, "id": "100000000001", "date": "2026-12-12", "views": 100},
                        {**_HIGH, "id": "100000000002", "date": "2026-12-16", "views": 10000}])
assert [p["id"] for p in _reach] == ["100000000002", "100000000001"] and [p["score"] for p in _reach] == [100, 80]
assert "reach 50% of this week's top" in _reach[1]["why"] and "reach" not in ew.rank_posts([dict(_HIGH)])[0]["why"]
_same = ew.rank_posts([{**_HIGH, "id": "100000000001", "date": "2026-12-12"}, {**_HIGH, "id": "100000000002", "date": "2026-12-16"}])
assert [p["id"] for p in _same] == ["100000000002", "100000000001"] and [p["score"] for p in _same] == [100, 100]
_cleaned = ew.clean_posts(json.dumps({"seen": 1, "posts": [{
    "url": "https://x.com/elonmusk/status/777777777777", "date": "2026-12-16", "text": "Grok launched",
    "about_ai": True, "kind": "post", "views": "1.2M", "importance": 4}]}))
assert _cleaned["posts"][0]["views"] == 1_200_000 and _cleaned["posts"][0]["importance"] == 4
_bad = ew.clean_posts(json.dumps({"posts": [{"url": "https://x.com/elonmusk/status/777777777777", "text": "Grok launched",
                                            "views": "nope", "importance": 9}]}))
assert "views" not in _bad["posts"][0] and "importance" not in _bad["posts"][0]
assert "importance" in ew.find_posts.__doc__ or "views" in open(ew.__file__, encoding="utf-8").read().split("def find_posts")[1].split("def in_week")[0]

_src = ew.WEEKLY_MARK + "\nWEEK: 2026-12-10 to 2026-12-17\n2026 TOUCHPOINTS: a post.\n"
_stamped = ew.set_leave_out(_src, ["666666666666", "nope", "666666666666"])
assert _stamped.splitlines()[2] == "LEAVE OUT POSTS: 666666666666" and "2026 TOUCHPOINTS: a post." in _stamped
assert ew.leave_out_ids(_stamped) == {"666666666666"} and "LEAVE OUT" not in ew.set_leave_out(_stamped, [])
assert "2026 TOUCHPOINTS: a post." in ew.set_leave_out(_stamped, [])

def _sheet_of(text, posts, reader=None):
    got = {}
    def _reader(ids):
        got["ids"] = list(ids)
        return reader(ids) if reader else {}
    return ew.weekly_brief("Elon on AI This Week: Cat", text, finder=lambda: {"posts": [dict(p) for p in posts], "seen": len(posts)},
                           reader=_reader), got

_both, _ = _sheet_of(ew.WEEKLY_MARK + "\nWEEK: 2026-12-10 to 2026-12-17\nThe lead.", [_HIGH, _THIN])
assert "status/777777777777" in _both and "status/666666666666" in _both and "About AI: 2" in _both
_cut, _seen = _sheet_of(ew.WEEKLY_MARK + "\nWEEK: 2026-12-10 to 2026-12-17\nLEAVE OUT POSTS: 666666666666\nThe lead.", [_HIGH, _THIN])
assert "status/777777777777" in _cut and "status/666666666666" not in _cut
assert "Elon posted: \"Yes\"" not in _cut and "About AI: 1" in _cut
assert "Posts of his seen from December 10 to December 17, 2026: 1." in _cut
assert _cut.count("LEAVE OUT POSTS: 666666666666") == 1 and _cut.rstrip().endswith("The lead.")
assert _seen["ids"] == ["777777777777"]

_old_find = ew.find_posts
try:
    _n = {"n": 0}
    def _fake_find(days=ew.DAYS, model="", start=None, end=None):
        _n["n"] += 1
        return {"posts": [dict(_HIGH), dict(_THIN)], "seen": 2, "start": start, "end": end}
    ew.find_posts = _fake_find
    _week = ew.WEEKLY_MARK + "\nWEEK: 2026-12-02 to 2026-12-09\nThe lead."
    assert "status/777777777777" in ew.weekly_brief("Elon on AI This Week: Cat", _week, reader=lambda ids: {})
    assert _n["n"] == 1
    ew.weekly_brief("Elon on AI This Week: Cat", _week, reader=lambda ids: {})
    assert _n["n"] == 2, "a week the picker never opened is searched again, as before"
    ew.save_week_posts("2026-12-02", "2026-12-09", {"posts": [dict(_HIGH), dict(_THIN)], "seen": 2})
    _reused = ew.weekly_brief("Elon on AI This Week: Cat", ew.WEEKLY_MARK + "\nWEEK: 2026-12-02 to 2026-12-09\nLEAVE OUT POSTS: 666666666666\nThe lead.",
                              reader=lambda ids: {})
    assert _n["n"] == 2 and "status/777777777777" in _reused and "status/666666666666" not in _reused
    _picked = ew.posts_for_picker("2026-12-18", "2026-12-24", finder=lambda a, b: {"posts": [dict(_LOW), dict(_HIGH), dict(_OTHER)], "seen": 4})
    assert _picked["from_cache"] is False and _picked["other"] == 1 and [p["id"] for p in _picked["posts"]] == ["777777777777", "666666666666"]
    assert _picked["posts"][0]["keep"] is True and _picked["posts"][1]["keep"] is False
    _again = ew.posts_for_picker("2026-12-18", "2026-12-24", finder=lambda a, b: (_ for _ in ()).throw(AssertionError("searched again")))
    assert _again["from_cache"] is True and [p["id"] for p in _again["posts"]] == ["777777777777", "666666666666"]
    _fresh = ew.posts_for_picker("2026-12-18", "2026-12-24", refresh=True, finder=lambda a, b: {"posts": [dict(_HIGH)], "seen": 1})
    assert _fresh["from_cache"] is False and [p["id"] for p in _fresh["posts"]] == ["777777777777"]
    c = web_gui.app.test_client()
    _peek = c.post("/api/ideas/elon-posts", json={"peek": True, "week_from": "2026-12-04", "week_to": "2026-12-11"}).get_json()
    assert _peek["cached"] is False and _n["n"] == 2
    _first = c.post("/api/ideas/elon-posts", json={"week_from": "2026-12-04", "week_to": "2026-12-11"}).get_json()
    assert _first["success"] and _first["from_cache"] is False and _n["n"] == 3
    assert _first["posts"][0]["keep"] is True and _first["posts"][0]["score"] == 100
    assert _first["posts"][1]["id"] == "666666666666" and _first["posts"][1]["score"] == 30 and _first["posts"][1]["keep"] is False
    assert _first["posts"][0]["day"] and _first["posts"][0]["url"].endswith("/777777777777")
    _second = c.post("/api/ideas/elon-posts", json={"week_from": "2026-12-04", "week_to": "2026-12-11"}).get_json()
    assert _second["from_cache"] is True and _n["n"] == 3 and _second["posts"][0]["id"] == "777777777777"
    _force = c.post("/api/ideas/elon-posts", json={"week_from": "2026-12-04", "week_to": "2026-12-11", "refresh": True}).get_json()
    assert _force["from_cache"] is False and _n["n"] == 4
finally:
    ew.find_posts = _old_find

for _need in ('id="ideaWeekPostsBtn"', ">Show his posts<", "function ideaWeekPosts(", "function stampLeaveOut(",
              "ideaWeekDescribeExtra()", "'/api/ideas/elon-posts'", "ewp-row", "@media (max-width: 640px)",
              "A score under 40 starts unticked"):
    assert _need in tpl, _need
for _need in ('"/api/ideas/elon-posts"', "_elon_weekly.set_leave_out", "using his posts already read"):
    assert _need in gui, _need
print("OK weekly: the picker ranks posts, leaves unticked ones out of the sheet, and reuses the saved list")
