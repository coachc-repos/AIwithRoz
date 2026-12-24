"""🧭 The added posts of a weekly episode: each in its topic's chapter, by day; "The same day" never behind another day."""
import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import explainer_postorder as po  # noqa: E402
from linedrive_azure.agents import elon_weekly as ew  # noqa: E402

WEEK = (dt.date(2026, 12, 13), dt.date(2026, 12, 20))


def ins(i, text, after="s09", kind="slide", **kw):
    return {"id": i, "kind": kind, "after": after, "talk": {"text": text} if text else {}, **kw}


COMPILED = {"slides": [
    {"id": "s01", "section_key": "c1", "spoken": "This week."},
    {"id": "s02", "section_key": "c2", "spoken": "Grok Bot got three posts."},
    {"id": "s03", "section_key": "c2", "spoken": "More on it."},
    {"id": "s04", "section_key": "c3", "spoken": "Cybercab got two posts."},
    {"id": "s05", "section_key": "c3", "spoken": "The price."},
    {"id": "s09", "section_key": "c4", "spoken": "The last chapter's last scene."},
    {"id": "s10", "section_key": "c9", "spoken": "Thank you for watching."}]}
SUBJECTS = {"grok_bot_posts": ("s02", "Grok Bot"), "cybercab_posts": ("s04", "Cybercab")}
INSERTS = [
    ins("a", "On Monday, December 21, Elon shared a post from SpaceX."),
    ins("b", "On Thursday, December 24, Elon shared a post about Grok Bot."),
    ins("bv", "", kind="video"),
    ins("b2", "Elon added his own words."),
    ins("c", "The same day, Elon shared a post about the Cybercab.", follows="a"),
    ins("d", "On Tuesday, December 15, Elon shared a post about Grok Bot."),
    ins("e", "Also on Tuesday, December 15, Elon answered a post."),
    ins("r", "So, this week in short: Elon said a lot."),
]
HEADS = {"a", "b", "c", "d", "e"}
TOPICS = {"a": "other", "b": "grok_bot_posts", "c": "cybercab_posts", "d": "grok_bot_posts", "e": "other"}
KW = dict(compiled=COMPILED, inserts=INSERTS, heads=HEADS, week=WEEK, topics=TOPICS, subjects=SUBJECTS, is_recap=ew.is_recap)


class PostOrder(unittest.TestCase):
    def test_first_words(self):
        self.assertEqual(po.says("The same day, Elon shared"), "same")
        self.assertEqual(po.says("Also on Monday, December 21, Elon"), "also")
        self.assertEqual(po.says("On Monday, December 21, Elon"), "day")
        self.assertEqual(po.says("Elon added his own words"), "none")
        d = dt.date(2026, 12, 21)
        self.assertEqual(po.own_day_text("The same day, Elon shared a post.", d), "On Monday, December 21, Elon shared a post.")
        self.assertEqual(po.own_day_text("Also on Monday, December 21, Elon replied.", d), "On Monday, December 21, Elon replied.")
        self.assertEqual(po.own_day_text("On Monday, December 21, Elon replied.", d), "On Monday, December 21, Elon replied.")

    def test_units_and_days(self):
        us = {u["head"]: u for u in po.units(INSERTS, HEADS, week=WEEK, topics=TOPICS, is_recap=ew.is_recap)}
        self.assertEqual(us["b"]["ids"], ["b", "bv", "b2"])                       # its video and its second scene
        self.assertEqual(us["c"]["day"], dt.date(2026, 12, 21))                   # "The same day": the day of the post it was written behind
        self.assertNotIn("r", us)                                                # the recap is not a post

    def test_plan_puts_each_post_in_its_chapter_by_day(self):
        got = po.plan(**KW)
        self.assertEqual(got["after"]["b"], "s03")                               # Grok Bot's chapter ends on s03
        self.assertEqual(got["after"]["bv"], "s03")
        self.assertEqual(got["after"]["c"], "s05")
        self.assertEqual(got["after"]["a"], "s09")                               # no topic: after the last chapter
        self.assertEqual(got["order"], ["d", "b", "bv", "b2", "c", "e", "a"])    # chapters in order, days oldest first
        reads = {r["id"]: r["text"] for r in got["reads"]}
        self.assertEqual(reads["c"], "On Monday, December 21, Elon shared a post about the Cybercab.")      # alone in its chapter now
        self.assertEqual(reads["e"], "On Tuesday, December 15, Elon answered a post.")                     # "Also" with no post of that day before it
        self.assertEqual(set(reads), {"c", "e"})

    def test_review_says_what_is_wrong_and_nothing_when_right(self):
        said = " | ".join(x["what"] for x in po.review(**KW))
        self.assertIn("not in its chapter", said)
        self.assertIn("days go backwards", said)
        self.assertIn("“The same day”", said)
        good = [ins("d", "On Tuesday, December 15, Elon shared a post about Grok Bot.", after="s03"),
                ins("b", "On Thursday, December 24, Elon shared a post about Grok Bot.", after="s03"),
                ins("c", "On Monday, December 21, Elon shared a post about the Cybercab.", after="s05"),
                ins("e", "On Tuesday, December 15, Elon answered a post.", after="s09"),
                ins("a", "On Monday, December 21, Elon shared a post from SpaceX.", after="s09"),
                ins("a2", "The same day, Elon shared one more.", after="s09", follows="a"),
                ins("r", "And that was it for the week. So, this week in short: Elon said a lot.", after="s09")]
        self.assertEqual(po.review(**{**KW, "inserts": good, "heads": HEADS | {"a2"}, "topics": {**TOPICS, "a2": "other"}}), [])

    def test_hidden_post_is_no_anchor_for_same_day(self):
        items = [ins("a", "On Monday, December 21, Elon shared a post.", after="s09"),
                 ins("b", "On Tuesday, December 22, Elon shared a post.", after="s09"),
                 ins("c", "The same day, Elon shared another.", after="s09", follows="b")]
        kw = {**KW, "inserts": items, "heads": {"a", "b", "c"}, "topics": {}, "hidden": ["b"]}
        self.assertEqual([r["id"] for r in po.plan(**kw)["reads"]], ["c"])       # the post it leaned on is not in the video

    def test_recap_can_open_with_the_closing_line(self):
        self.assertTrue(ew.is_recap("And that was it for the week. So, this week in short: Elon said"))
        self.assertTrue(ew.is_recap("So, this week in short: Elon said"))
        self.assertFalse(ew.is_recap("On Monday, Elon said. And that was it for the week."))


if __name__ == "__main__":
    unittest.main()
