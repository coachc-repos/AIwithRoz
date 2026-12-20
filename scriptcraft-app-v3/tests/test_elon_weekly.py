"""📅 The Elon weekly AI update (user, 2026-12-19): an item in the Idea Generator, a script that quotes the key line
of the posts he answered or gave a one hundred, and a close with no verdict and no call back. No network and no
paid call here: the search and X's pages are stand-ins."""
import json, os, sys, tempfile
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

# ---- the rules: the count hook, the fixed lines, the answered post quoted, the close, the bans
for need in (ew.UPDATE_LINE, ew.CLOSE_LINE, "THESE RULES WIN", "most significant line", "word for word and says who wrote it",
             "a one hundred, which means he agrees", "[QUOTE / RESOLVE]", "No Roz's verdict", "no call back to the hook",
             "no closing question", "[SRC: link]"):
    assert need in ew.WEEKLY_RULES, need
assert "we will see you next week" in ew.CLOSE_LINE.lower()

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

sheet = ew.posts_sheet({"posts": posts, "seen": 41})
for need in ("Posts of his seen for the last 7 days: 41. About AI: 2.", "He was answering @Barket, who wrote: \"A cat sat in front of the Cybercab",
             "(His whole answer is a one hundred: he agrees with that post.)", "He was showing (quoting) @mattyp", "[VERIFY BEFORE RENDER]",
             "https://x.com/elonmusk/status/111111111111"):
    assert need in sheet, need
assert "Nice rocket" not in sheet and ew.posts_sheet({"posts": []}) == ""

# ---- the brief a writer gets: the rules, then the sheet, then the brief (its mark said once)
brief = ew.weekly_brief("Elon on AI This Week: Cat Stops a Cybercab", ew.WEEKLY_MARK + "\nThe week's lead story is the cat.",
                        finder=lambda: {"posts": [dict(p) for p in found["posts"]], "seen": 41},
                        reader=lambda ids: {i: pages.get(i, {}) for i in ids})
assert brief.startswith(ew.WEEKLY_MARK) and brief.count(ew.WEEKLY_MARK) == 1
assert brief.index("THE POSTS (read from X") < brief.index("The week's lead story is the cat.")
plain = ew.weekly_brief("Elon on AI This Week", "A brief.", finder=lambda: {"posts": [], "seen": 0, "error": "no Grok key"})
assert plain.startswith(ew.WEEKLY_MARK) and "THE POSTS" not in plain.split("A brief.")[0].replace(ew.WEEKLY_RULES, "") and plain.endswith("A brief.")

# ---- the Pro writer says the format once more, last; another script is left alone
msg = pw.build_pro_user_message("Elon on AI This Week: Cat Stops a Cybercab", brief)
assert "THIS SCRIPT IS THE ELON WEEKLY AI UPDATE" in msg and msg.index("THIS SCRIPT IS THE ELON WEEKLY AI UPDATE") > msg.index("THE POSTS (read from X")
assert "ELON WEEKLY AI UPDATE" not in pw.build_pro_user_message("Musk Will Win the AI Race", "A brief about chips.")

# ---- the app: the lane, the brief format, the posts read before the script is written
gui = (ROOT / "web_gui.py").read_text(); tpl = (ROOT / "templates/index.html").read_text()
for need in ('"elon_weekly": _elon_weekly.IDEA_LANE', "_elon_weekly.BRIEF_FORMAT + fmt_block", "_elon_weekly.weekly_brief, topic, description",
             'if lane_key == "elon_weekly" else'):
    assert need in gui, need
assert '<option value="elon_weekly">Elon\'s weekly AI update' in tpl
assert ew.TITLE_FORM in ew.IDEA_LANE and "no side, no verdict" in ew.IDEA_LANE
for f in ("linedrive_azure/agents/elon_weekly.py", "linedrive_azure/agents/pro_script_writer.py", "web_gui.py", "templates/index.html", "explainer_postvideos.py"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  Elon weekly update: the Idea Generator lane, the posts he answered read and quoted, the close with no verdict or call back")
