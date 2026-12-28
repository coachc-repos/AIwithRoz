"""Interview clips (user, 2026-11-29): list moments from recent interviews by
Elon Musk, Dwarkesh Patel, Dario Amodei and Sam Altman that fit the script's
slides, and cut one onto a slide or in as a video slide after it.

Who is offered (user, 2026-12-27): "we need to revamp the download picks section -- I only when
specific people who are speaking in those clips from the list I provided: Elon Musk, Dwarkesh
Patel, Dario Amodei, Sam Altman, Lex Fridman, All-In Podcast" and "I dont' want clips of other
people speaking!" Asked, the user chose "Anyone on those three shows" (hosts and guests of the
Dwarkesh Podcast, the Lex Fridman Podcast and the All-In Podcast, on the show's own channel) and
"Remove both" (the search for anyone on the topic, and the search of the sources' channels).

1. A guest on a listed show is offered.
2. The interviewer or another guest in a listed PERSON's interview is not.
3. A video from a channel that is not the show's own is not offered for a show entry.
4. No topic-only search and no source search is made (the search is passed in: its calls are counted).
5. A result saved before is checked again: its other-people moments are marked left out, in place.
6. Names: Musk / Elon Musk / Sam Altman (CEO) are the listed person; Kimbal Musk is not.

The scene a moment is picked for (user, 2026-12-27): "the slide number that the clip downloader is
recommending is way off at times.  I need to be able to find clips but just create a cut of them without
first putting them into the scenes yet and work them into the scene with a clip or video scene later."
7. Claude is shown each scene's own words (they were read on the finished video's clock, so with an intro
   or a video slide before it a scene was shown with the words of another one).
8. A list saved before that is put on the scenes it was picked for; a moment follows its scene's words when
   scenes are split or numbered again, and says so when no scene says them any more.
9. The page names scenes by the number it shows everywhere, never by their id.
10. "Just cut it": the clip is cut and in no scene; placing it later needs no second download.

No network and no model: YouTube search, transcripts, Claude and yt-dlp are
stand-ins; ffmpeg makes the "downloaded" moment.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_interview_clips.py
"""
from __future__ import annotations

import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from types import SimpleNamespace

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="iv-settings-")) / "settings.json")
_TMP = Path(tempfile.mkdtemp(prefix="iv-"))        # (a project also reads the transcripts saved beside it: one folder a run)

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_interviews as xi  # noqa: E402
import explainer_video as xv  # noqa: E402

ROWS = [(0.0, 4.0, "welcome back to the show"), (4.0, 5.0, "so Elon what happens to jobs"),
        (9.0, 6.0, "I think AI will be able to do any job a human can do"), (15.0, 5.0, "within five years probably"),
        (20.0, 6.0, "and the question is what we do with that abundance"), (26.0, 4.0, "it is a good problem to have")]
ROWS_B = [(0.0, 5.0, "today on the podcast"), (5.0, 6.0, "benchmarks are saturating faster than anyone expected"),
          (11.0, 6.0, "so you cannot trust a single score anymore")]


def fake_search(person, q, days):
    assert days == 90
    return {"Elon Musk": [{"id": "elonVID0001", "title": "Elon on AI and jobs", "channel": "Some Show",
                           "published": "2026-11-20T00:00:00Z", "seconds": 3600}],
            "Dwarkesh Patel": [{"id": "dwarkVID001", "title": "Benchmarks and RSI", "channel": "Dwarkesh Patel",
                                "published": "2026-11-24T00:00:00Z", "seconds": 5400},
                               {"id": "elonVID0001", "title": "dup", "channel": "", "published": "", "seconds": 0}]
            }.get(person, [])


def fake_fetch(video_id):
    return [{"start": a, "duration": d, "text": t} for a, d, t in {"elonVID0001": ROWS, "dwarkVID001": ROWS_B}.get(video_id, [])]


class FakeClaude:
    def __init__(self):
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))
        self.seen = ""

    def create(self, **kw):
        assert kw["model"] == "claude-opus-5-5" and kw["output_config"]["format"]["type"] == "json_schema"
        if kw["system"] == xi.PLAN_PROMPT:          # the search plan (no phrases here: the people's own searches only)
            assert kw["output_config"]["format"]["schema"]["required"] == ["phrases"], "the plan asks for no sources"
            return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"phrases": []}))],
                                   stop_reason="end_turn", usage=SimpleNamespace(input_tokens=0, output_tokens=0))
        assert kw["system"].startswith(xi.PROMPT) and "WHO MAY SPEAK" in kw["system"], "Claude is told the rule"
        self.seen = kw["messages"][0]["content"]
        moments = [
            {"video": "elonVID0001", "start": 8.0, "end": 19.0, "slide": "s02", "speaker": "Elon Musk",
             "quote": "AI will be able to do any job a human can do within five years", "why": "backs the claim"},
            {"video": "dwarkVID001", "start": 4.0, "end": 16.0, "slide": "s01", "speaker": "Dwarkesh Patel",
             "quote": "benchmarks are saturating faster than anyone expected", "why": "the scoreboard"},
            {"video": "elonVID0001", "start": 20.0, "end": 30.0, "slide": "s02", "speaker": "Elon Musk",
             "quote": "robots will replace every doctor next year", "why": "misquote"},          # never said: dropped
            {"video": "elonVID0001", "start": 0.0, "end": 9.0, "slide": "s99", "speaker": "", "quote": "welcome back", "why": ""},
            {"video": "nope", "start": 0, "end": 9, "slide": "s01", "speaker": "", "quote": "x y z", "why": ""},
        ]
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=json.dumps({"moments": moments}))],
                               stop_reason="end_turn", stop_details=None,
                               usage=SimpleNamespace(input_tokens=50000, output_tokens=2000))


def check_pieces() -> None:
    q = {x["person"]: x["q"] for x in xi.queries(["Elon Musk", "Dwarkesh Patel", " ", "Lex Fridman Podcast"])}
    assert q == {"Elon Musk": "Elon Musk interview", "Dwarkesh Patel": "Dwarkesh Podcast",
                 "Lex Fridman Podcast": "Lex Fridman Podcast"}, q
    text = xi.condensed(ROWS)
    assert text.startswith("[0:00] welcome back") and "[0:20]" in text, text
    assert xi.quote_found(ROWS, "I think AI will be able to do any job a human can do", 9, 15)
    assert xi.quote_found(ROWS, "AI will be able to do any job a human can do within five years", 8, 19)
    assert not xi.quote_found(ROWS, "robots will replace every doctor next year", 20, 30)
    assert not xi.quote_found(ROWS, "I think AI will be able to do any job", 40, 50), "said, but not at that time"
    cmd = xv.ytdlp_get_cmd("https://www.youtube.com/watch?v=elonVID0001", Path("/tmp/x.mp4"), (12, 30.5))
    i = cmd.index("--download-sections")
    assert cmd[i + 1] == "*12.00-30.50" and "--force-keyframes-at-cuts" in cmd
    assert "--download-sections" not in xv.ytdlp_get_cmd("https://youtu.be/abcdefghijk", Path("/tmp/x.mp4"))
    print("ok    searches, [mm:ss] transcripts, misquotes caught, and only the moment is downloaded")


# ---- Who is offered (user, 2026-12-27): only people on the list ----
LIST = list(xi.DEFAULT_PEOPLE)                              # Elon Musk, Dwarkesh Patel, Dario Amodei, Sam Altman, Lex Fridman, All-In Podcast
ONLY = ["Elon Musk", "Dario Amodei", "Sam Altman"]          # its people; the other three are shows
ROWS_ALLIN = [(0.0, 5.0, "welcome to the all in podcast"), (5.0, 6.0, "the jobs data is clearly softening this quarter"),
              (11.0, 6.0, "I would not bet against the labor market yet")]
ROWS_SAM = [(0.0, 5.0, "thanks for joining us Sam"), (5.0, 6.0, "do you think the models will take the jobs"),
            (11.0, 6.0, "I think most jobs will change and few will go away")]
CHANNELS = {            # what YouTube says of each channel
    "UCsomeshow": {"title": "Some Show", "handle": "@someshow", "subs": 2_000_000, "hidden": False},
    "UCallin000": {"title": "All-In Podcast", "handle": "@allin", "subs": 900_000, "hidden": False},
    "UCcnbc0000": {"title": "CNBC", "handle": "@cnbc", "subs": 5_000_000, "hidden": False},
    "UCfans0000": {"title": "All-In Fans Daily", "handle": "@allinfans", "subs": 900, "hidden": False},
    "UCdwarkesh": {"title": "Dwarkesh Patel", "handle": "@DwarkeshPatel", "subs": 1_490_000, "hidden": False},
    "UCbignews0": {"title": "Big News", "handle": "@bignews", "subs": 3_000_000, "hidden": False},
    "UCtiny0000": {"title": "Tiny Talk", "handle": "@tinytalk", "subs": 500, "hidden": False},
}
SLIDES = [{"id": "s01", "spoken": "the scoreboard is breaking"}, {"id": "s02", "spoken": "what happens to jobs"}]


def vid(i: str, ch: str) -> dict:
    return {"id": i, "title": "T " + i, "channel": CHANNELS[ch]["title"], "channel_id": ch,
            "published": "2026-11-20T00:00:00Z", "seconds": 3600}


def mom(video: str, a: float, b: float, slide: str, speaker: str, quote: str) -> dict:
    return {"video": video, "start": a, "end": b, "slide": slide, "speaker": speaker, "quote": quote, "why": "fits"}


# What YouTube gives each search. A search for a show also returns other channels (CNBC, a fan channel).
FOUND = {
    "Sam Altman AI jobs": [vid("samVID00001", "UCbignews0")],
    "Elon Musk interview": [vid("tinyVID0001", "UCtiny0000"), vid("elonVID0001", "UCsomeshow")],
    "Dwarkesh Podcast": [vid("dwarkVID001", "UCdwarkesh")],
    "All-In Podcast": [vid("cnbcVID0001", "UCcnbc0000"), vid("fansVID0001", "UCfans0000"), vid("allinVID001", "UCallin000")],
}
TRANSCRIPTS = {"elonVID0001": ROWS, "dwarkVID001": ROWS_B, "allinVID001": ROWS_ALLIN, "samVID00001": ROWS_SAM,
               "cnbcVID0001": ROWS_ALLIN, "fansVID0001": ROWS_ALLIN, "tinyVID0001": ROWS}
PICKED = [
    mom("allinVID001", 4, 12, "s02", "Chamath Palihapitiya", "the jobs data is clearly softening this quarter"),   # a host of a listed show
    mom("allinVID001", 10, 18, "s02", "Brad Gerstner", "I would not bet against the labor market yet"),            # (1) a guest there
    mom("elonVID0001", 8, 19, "s02", "Musk", "AI will be able to do any job a human can do within five years"),    # the listed person
    mom("elonVID0001", 3, 9, "s02", "Joe Host", "so Elon what happens to jobs"),                                    # (2) the interviewer
    mom("elonVID0001", 19, 27, "s02", "Kimbal Musk", "the question is what we do with that abundance"),            # (2) another guest
    mom("elonVID0001", 25, 31, "s02", "", "it is a good problem to have"),                                          # nobody named
    mom("samVID00001", 10, 18, "s02", "Sam Altman (CEO)", "I think most jobs will change and few will go away"),
    mom("samVID00001", 4, 12, "s02", "Interviewer", "do you think the models will take the jobs"),                  # (2)
    mom("dwarkVID001", 4, 12, "s01", "Dwarkesh Patel", "benchmarks are saturating faster than anyone expected"),
    mom("cnbcVID0001", 4, 12, "s02", "Chamath Palihapitiya", "the jobs data is clearly softening this quarter"),   # (3) not the show's channel
]


class PickClaude:
    """The search plan (two phrases) and the moments above, whatever it is shown."""

    def __init__(self, moments=PICKED):
        self.beta = SimpleNamespace(messages=SimpleNamespace(create=self.create))
        self.moments, self.seen, self.system = moments, "", ""

    def create(self, **kw):
        if kw["system"] == xi.PLAN_PROMPT:
            text = json.dumps({"phrases": ["AI jobs", "future of work"]})
        else:
            self.seen, self.system = kw["messages"][0]["content"], kw["system"]
            text = json.dumps({"moments": self.moments})
        return SimpleNamespace(content=[SimpleNamespace(type="text", text=text)], stop_reason="end_turn",
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=100))


def wait(work: Path) -> dict:
    for _ in range(300):
        st = xi.job_status(work)
        if st and st.get("state") != "running":
            return st
        time.sleep(0.05)
    raise AssertionError("still running")


def look_up(calls: list):
    def channels(videos):
        calls.append([v["id"] for v in videos])
        return {c: dict(CHANNELS[c]) for c in {v.get("channel_id") for v in videos} if c in CHANNELS}
    return channels


def check_names() -> None:
    """(6) A speaker is a listed person when the names are the same person."""
    kinds = {e["name"]: e["kind"] for e in xi.entries_of(LIST + ["Hard Fork podcast", "Jensen Huang", "elon musk"])}
    assert kinds == {"Elon Musk": "person", "Dwarkesh Patel": "show", "Dario Amodei": "person", "Sam Altman": "person",
                     "Lex Fridman": "show", "All-In Podcast": "show", "Hard Fork podcast": "show",
                     "Jensen Huang": "person"}, kinds
    same = xi.same_person
    for said in ("Elon Musk", "Musk", "elon musk", "ELON MUSK", "Elon Reeve Musk", "Elon R. Musk", "Mr. Musk", "Mr Elon Musk",
                 "Elon Musk (CEO)", "Elon Musk, CEO of Tesla", "Elon Musk - Tesla CEO", "Tesla CEO Elon Musk", "Élon Musk"):
        assert same(said, "Elon Musk"), said
    for said in ("Kimbal Musk", "Maye Musk", "Elon", "Elon Musk and Lex Fridman", "Elon Musk, Lex Fridman", "Elon or Kimbal Musk",
                 "Elon Musk's brother Kimbal Musk", "Interviewer", "Host", "Lex Fridman", ""):
        assert not same(said, "Elon Musk"), said
    assert same("Sam Altman (CEO)", "Sam Altman") and same("Sam Altman, OpenAI CEO", "Sam Altman") and same("SAM ALTMAN", "Sam Altman")
    assert same("Darío Amodei", "Dario Amodei") and not same("Daniela Amodei", "Dario Amodei")
    assert xi.listed_people("Musk", ONLY) == ["Elon Musk"] and xi.listed_people("Kimbal Musk", ONLY) == []
    assert xi.listed_people("Elon Musk and Sam Altman", ONLY) == ["Elon Musk", "Sam Altman"], "both are on the list"
    assert xi.listed_people("Sam Altman and Lex Fridman", ONLY) == [], "one of the two is not a listed person"
    print("ok    names: Musk, Elon Reeve Musk, Mr. Musk, Élon Musk and Sam Altman (CEO) are the listed person; "
          "Kimbal Musk, the interviewer and two names with a stranger are not")

    # Who may speak, video by video.
    entries = xi.entries_of(LIST)
    show = {"id": "a", "channel": "All-In Podcast"}
    talk = {"id": "e", "channel": "Some Show", "person": "Elon Musk"}
    assert xi.who_speaks("Brad Gerstner", show, entries) == ("", "Brad Gerstner"), "(1) a guest on a listed show"
    assert xi.who_speaks("", show, entries) == ("", ""), "anyone on the show"
    assert xi.who_speaks("Musk", talk, entries) == ("", "Elon Musk")
    assert xi.who_speaks("Joe Host", talk, entries) == (xi.WHY_OTHER, "Joe Host"), "(2) the interviewer"
    assert xi.who_speaks("Lex Fridman", talk, entries)[0] == xi.WHY_OTHER, "a show's host on another channel is the interviewer"
    for said in ("", "Unknown speaker", "Speaker 2", "Elon Musk?", "Elon Musk (probably)"):
        assert xi.who_speaks(said, talk, entries)[0] == xi.WHY_UNCLEAR, said
    # (3) The show's own channel: its name there, or its @handle. A channel that only sounds like it is not the show.
    assert xi.show_channel({"title": "All-In Podcast", "handle": "@allin"}, entries) == "All-In Podcast"
    assert xi.show_channel({"title": "Renamed", "handle": "@allin"}, entries) == "All-In Podcast"
    assert xi.show_channel({"title": "Lex Clips", "handle": "@LexClips"}, entries) == "Lex Fridman Podcast"
    assert xi.show_channel({"title": "Dwarkesh Patel", "handle": "@DwarkeshPatel"}, entries) == "Dwarkesh Podcast"
    for other in ("All-In Fans Daily", "All In", "CNBC", "Lex Fridman Fan Clips", "Elon Musk"):
        assert xi.show_channel({"title": other, "handle": "@other"}, entries) == "", other
    assert xi.show_channel({"title": "Hard Fork"}, xi.entries_of(["Hard Fork podcast"])) == "Hard Fork podcast"
    assert xi.show_channel({"title": "All-In Podcast"}, xi.entries_of(ONLY)) == "", "a show that is not on the list"
    # clean_moments drops what breaks the rule, whatever Claude answered; without a list (the Shorts picker) no rule.
    videos = [{"id": "elonVID0001", "channel": "Some Show", "person": "Elon Musk"},
              {"id": "cnbcVID0001", "channel": "CNBC", "person": "All-In Podcast"},
              {"id": "allinVID001", "channel": "All-In Podcast", "person": "All-In Podcast"}]
    gone: dict = {}
    kept = xi.clean_moments(PICKED, SLIDES, videos, TRANSCRIPTS, people=LIST, not_offered=gone)
    assert [(m["video"], m["speaker"]) for m in kept] == [("allinVID001", "Chamath Palihapitiya"), ("allinVID001", "Brad Gerstner"),
                                                          ("elonVID0001", "Elon Musk")], kept
    assert gone == {xi.WHY_OTHER: 3, xi.WHY_UNCLEAR: 1}, gone          # Joe Host, Kimbal Musk, the same words on CNBC; nobody named
    assert len(xi.clean_moments(PICKED, SLIDES, videos, TRANSCRIPTS)) == 7, "no list: every real quote of these videos"
    print("ok    who may speak: anyone on a listed show's own channel (host or guest); in a person's interview only "
          "that person, not the interviewer, another guest or a voice with no name; CNBC is not the All-In Podcast")


def check_rule() -> None:
    """(1) to (4), through a whole search."""
    work = _TMP / "rule"
    work.mkdir()
    asked, searches, calls = [], [], []

    def search(person, q, days):
        searches.append((person, q))
        return [dict(v) for v in FOUND.get(q, [])]

    def fetcher(video_id):
        asked.append(video_id)
        return [{"start": a, "duration": d, "text": t} for a, d, t in TRANSCRIPTS[video_id]]
    claude = PickClaude()
    xi.start_find(work, search=search, client=claude, title="Jobs", slides=SLIDES, people=None, fetcher=fetcher,
                  plan_client=claude, channels=look_up(calls), brands=["Tesla"])
    st = wait(work)
    assert st["state"] == "done", st
    res = xi.load_result(work)
    # (4) Only the list is searched: each entry on the script's topic, then each entry's interviews.
    assert searches == [(n, f"{n} AI jobs") for n in LIST] + [
        ("Elon Musk", "Elon Musk interview"), ("Dwarkesh Patel", "Dwarkesh Podcast"), ("Dario Amodei", "Dario Amodei interview"),
        ("Sam Altman", "Sam Altman interview"), ("Lex Fridman", "Lex Fridman Podcast"), ("All-In Podcast", "All-In Podcast")], searches
    assert all(person in LIST and q not in ("AI jobs", "future of work") for person, q in searches), "no topic on its own"
    gone = {"sources", "channel_search", "source_days"}
    assert not gone & set(inspect.signature(xi.start_find).parameters), "no source search can be asked for"
    assert not hasattr(xi, "suggest_sources") and not hasattr(xi, "channel_ref") and "sources" not in res
    assert res["people"] == LIST and res["phrases"] == ["AI jobs", "future of work"] and res["vetted"] == xi.VETTED == 2
    # (3) What is read: a show's own channel (All-In at 900K), a person's interviews on big channels. Not CNBC or a
    # fan channel from the show's search, and not a small channel from a person's search.
    assert [v["id"] for v in res["videos"]] == ["samVID00001", "elonVID0001", "dwarkVID001", "allinVID001"], res["videos"]
    assert sorted(asked) == sorted(v["id"] for v in res["videos"]), ("only those are read", asked)
    assert len(calls) == 1 and len(calls[0]) == 7, calls
    by = {v["id"]: v for v in res["videos"]}
    assert by["allinVID001"]["show"] == "All-In Podcast" and by["dwarkVID001"]["show"] == "Dwarkesh Podcast"
    assert "show" not in by["elonVID0001"] and "show" not in by["samVID00001"]
    assert [(r["id"], r["why"], r.get("rule", "")) for r in res["left_out"]] == [
        ("tinyVID0001", "500 subscribers", ""), ("cnbcVID0001", "not All-In Podcast's own channel", "show"),
        ("fansVID0001", "not All-In Podcast's own channel", "show")], res["left_out"]
    # Claude is told who may speak in each video, and sees nothing else.
    assert '<video id="allinVID001" person="All-In Podcast" channel="All-In Podcast" show="All-In Podcast" ' in claude.seen
    assert '<video id="dwarkVID001" person="Dwarkesh Patel" channel="Dwarkesh Patel" show="Dwarkesh Podcast" ' in claude.seen
    assert '<video id="elonVID0001" person="Elon Musk" channel="Some Show" only="Elon Musk, Dario Amodei, Sam Altman" ' in claude.seen
    assert not any(x in claude.seen for x in ("cnbcVID0001", "fansVID0001", "tinyVID0001", "CNBC", "Tiny Talk"))
    assert claude.system.startswith(xi.PROMPT) and "WHO MAY SPEAK. The user's list: " + ", ".join(LIST) + "." in claude.system
    assert "source" not in claude.system.lower() and "anyone" in claude.system.lower()
    # (1) (2) What is offered: the code drops the rest, whatever Claude answered.
    assert [(m["video"], m["speaker"]) for m in res["moments"]] == [
        ("allinVID001", "Chamath Palihapitiya"), ("allinVID001", "Brad Gerstner"), ("elonVID0001", "Elon Musk"),
        ("samVID00001", "Sam Altman"), ("dwarkVID001", "Dwarkesh Patel")], res["moments"]
    assert res["not_offered"] == {xi.WHY_OTHER: 3, xi.WHY_UNCLEAR: 1}, res["not_offered"]
    assert xi.not_offered_lines(res) == [
        "3 moments are not offered: someone who is not on your list is speaking.",
        "1 moment is not offered: it is not clear who is speaking.",
        "2 videos are not read: not on the show's own channel. From: CNBC (5M), All-In Fans Daily (900).",
        "1 video is not read: the channel is small (under 1M subscribers, and not a company's own). From: Tiny Talk (500)."], \
        xi.not_offered_lines(res)
    assert st["message"] == "5 moments from 4 of 4 videos with transcripts.", st["message"]
    print("ok    a search: 12 searches, all for the list (each entry on the topic, each entry's interviews); a guest on "
          "the All-In Podcast and the host of the Dwarkesh Podcast are offered, Musk and Sam Altman (CEO) too; the "
          "interviewer, Kimbal Musk and a voice with no name are not; CNBC and a fan channel are not read")

    # A show's search that finds only other channels: an error that says why. An empty list: asked for one.
    work2 = _TMP / "rule-other-channels"
    work2.mkdir()
    xi.start_find(work2, search=lambda person, q, days: [dict(v) for v in FOUND["All-In Podcast"][:2]], client=PickClaude(),
                  title="Jobs", slides=SLIDES, people=["All-In Podcast"], fetcher=fetcher, channels=look_up([]))
    st = wait(work2)
    assert st["state"] == "error" and st["error"].startswith(
        "YouTube found 2 videos, but none can be offered. 2 videos are not read: not on the show's own channel. "
        "From: CNBC (5M), All-In Fans Daily (900)."), st
    try:
        xi.start_find(work2, search=lambda *a: [], client=None, title="t", slides=[], people=[])
        raise AssertionError("nobody to search")
    except xi.InterviewError as e:
        assert "Name at least one person or show" in str(e)
    print("ok    a show found only on other channels: nothing is offered, and the reason is said; an empty list is asked for")


OLD_MARKS = ["", xi.WHY_OTHER, "", xi.WHY_OTHER, "", xi.WHY_OTHER, xi.WHY_UNCLEAR, "Devin Mathis: 42 subscribers", xi.WHY_OTHER]
OLD_LINES = [
    "4 moments are not offered: someone who is not on your list is speaking.",
    "1 moment is not offered: it is not clear who is speaking.",
    "1 moment is not offered: the channel is small (under 1M subscribers, and not a company's own).",
    "1 video is not read: not on the show's own channel. From: CNBC (5M).",
    "1 video is not read: not found for a person or a show on your list. From: Artificial Analysis (8.1K).",
    "1 video is not read: the channel is small (under 1M subscribers, and not a company's own). From: Devin Mathis (42)."]


def old_result(work: Path, vetted=1) -> None:
    """A list as it was saved before 2026-12-27: found for people, for the topic on its own (Big News), in a
    source's own channel (Artificial Analysis) and by a show's search on another channel (CNBC)."""
    def video(i, ch, person, subs, **more):
        return {"id": i, "title": "T " + i, "channel": ch, "subs": subs, "person": person, "published": "2026-11-20",
                "seconds": 3600, "transcript": True, **more}

    def said(i, speaker, ch):
        return {"video": i, "start": 1.0, "end": 9.0, "slide": "s01", "speaker": speaker, "quote": f"words of {speaker or 'nobody'} in {i}",
                "why": "", "title": "T " + i, "channel": ch, "published": "2026-11-20", "url": "u"}
    videos = [video("eVID0000001", "Some Show", "Elon Musk", 2_000_000, channel_id="UCsomeshow"),
              video("aVID0000001", "All-In Podcast", "All-In Podcast", 900_000, channel_id="UCallin000", own="All-In Podcast"),
              video("tVID0000001", "Big News", "Big News", 3_000_000, channel_id="UCbignews0", why="AI jobs"),
              video("sVID0000001", "Artificial Analysis", "Artificial Analysis", 8_120, own="Artificial Analysis",
                    source="Artificial Analysis"),
              video("xVID0000001", "CNBC", "All-In Podcast", 5_000_000, channel_id="UCcnbc0000")]
    moments = [said("eVID0000001", "Elon Musk", "Some Show"), said("eVID0000001", "Lex Fridman", "Some Show"),
               said("aVID0000001", "Jason Calacanis", "All-In Podcast"), said("tVID0000001", "Yann LeCun", "Big News"),
               said("tVID0000001", "Sam Altman", "Big News"), said("sVID0000001", "Artificial Analysis", "Artificial Analysis"),
               said("eVID0000001", "", "Some Show"),
               {**said("dVID0000001", "Devin Mathis", "Devin Mathis"), "left_out": "Devin Mathis: 42 subscribers"},
               said("xVID0000001", "Becky Quick", "CNBC")]
    path = xi.result_path(work)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({
        "people": LIST, "defaults_seen": LIST, "sources": ["Artificial Analysis"], "phrases": ["AI jobs"], "topic": "", "days": 90,
        "videos": videos, "moments": moments, "cost": 0.4,
        "left_out": [{"id": "dVID0000001", "title": "", "channel": "Devin Mathis", "subs": 42, "why": "42 subscribers"}],
        **({"vetted": vetted} if vetted else {})}), encoding="utf-8")


def check_old_result() -> None:
    """(5) A result saved before follows the rule the next time it is loaded."""
    def never(videos):
        raise AssertionError("a list that was checked on 2026-12-07 needs no lookup")
    work, work2, work3, work4 = (_TMP / f"old{n}" for n in (1, 2, 3, 4))
    old_result(work)
    res = xi.vet_result(work, never, [])
    assert [m.get("left_out", "") for m in res["moments"]] == OLD_MARKS, [m.get("left_out", "") for m in res["moments"]]
    assert [m["quote"] for m in res["moments"]][1] == "words of Lex Fridman in eVID0000001", "each moment keeps its number"
    # The videos that stay: found for a listed person, a listed show's own channel, or with a listed person
    # speaking (Sam Altman, in a video the topic search found). 📥 Read the rest skips the others.
    assert [v["id"] for v in res["videos"]] == ["eVID0000001", "aVID0000001", "tVID0000001"], res["videos"]
    assert [(r["id"], r.get("rule", "")) for r in res["left_out"]] == [("dVID0000001", ""), ("sVID0000001", "list"),
                                                                       ("xVID0000001", "show")], res["left_out"]
    assert xi.not_offered_lines(res) == OLD_LINES, xi.not_offered_lines(res)
    saved = xi.load_result(work)
    assert saved["vetted"] == xi.VETTED and [m.get("left_out", "") for m in saved["moments"]] == OLD_MARKS, "saved: checked once"
    assert xi.vet_result(work, never, []) == saved
    # A list from before the channel rule too: its channels are looked up once, then who speaks is checked.
    old_result(work2, vetted=None)
    calls = []
    res = xi.vet_result(work2, look_up(calls), [])
    assert len(calls) == 1 and res["vetted"] == xi.VETTED
    assert [m.get("left_out", "") for m in res["moments"]][:5] == OLD_MARKS[:5]
    assert res["moments"][5]["left_out"] == "Artificial Analysis: its channel could not be looked up"
    # YouTube cannot be asked: who speaks is still checked from what the list saved (nothing is saved as checked).
    old_result(work3, vetted=None)

    def down(videos):
        raise RuntimeError("quotaExceeded")
    try:
        xi.vet_result(work3, down, [])
        raise AssertionError("the lookup failed")
    except RuntimeError:
        pass
    assert [m.get("left_out", "") for m in xi.recheck(xi.load_result(work3))["moments"]] == OLD_MARKS
    assert "vetted" not in xi.load_result(work3) and not any(m.get("left_out") == xi.WHY_OTHER for m in xi.load_result(work3)["moments"])
    # 📥 Read the rest on an earlier list: only the videos that count are read, and Claude picks under the rule.
    old_result(work4)
    asked = []

    def fetcher(video_id):
        asked.append(video_id)
        return [{"start": 0.0, "duration": 9.0, "text": "I would not bet against the labor market yet"}]
    again = PickClaude([mom(i, 0, 9, "s01", who, "I would not bet against the labor market yet")
                        for i, who in (("eVID0000001", "Elon Musk"), ("eVID0000001", "Lex Fridman"), ("aVID0000001", "David Sacks"),
                                       ("tVID0000001", "Yann LeCun"), ("sVID0000001", "Artificial Analysis"))])
    xi.start_more(work4, client=again, title="Jobs", slides=SLIDES, fetcher=fetcher, channels=never, brands=[])
    st = wait(work4)
    assert st["state"] == "done", st
    res = xi.load_result(work4)
    assert sorted(asked) == ["aVID0000001", "eVID0000001", "tVID0000001"], asked
    assert "sVID0000001" not in again.seen and "xVID0000001" not in again.seen and "WHO MAY SPEAK" in again.system
    assert [(m["video"], m["speaker"]) for m in res["moments"]] == [("eVID0000001", "Elon Musk"), ("aVID0000001", "David Sacks")]
    assert res["not_offered"] == {xi.WHY_OTHER: 2} and res["vetted"] == xi.VETTED and res["people"] == LIST
    print("ok    a list saved before: Lex Fridman (the interviewer), Yann LeCun, Artificial Analysis and CNBC's host are "
          "marked left out, in place; Elon Musk, a host of the All-In Podcast and Sam Altman stay; checked once and "
          "saved; with YouTube down who speaks is checked all the same; 📥 Read the rest reads only what counts")


def check_route() -> None:
    import web_gui
    # No ElevenLabs call from a test: the whole-sentences pass says it was not checked (tests/test_clip_sentences.py
    # covers the pass itself, with a stand-in for Speech-to-Text).
    web_gui._eleven_key = lambda: ""
    import test_video_slides as tv
    root = Path(tempfile.mkdtemp(prefix="iv-gui-"))
    title = "Interview route"
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, title)
    fake = FakeClaude()
    web_gui._get_anthropic_client = lambda timeout=None: fake
    web_gui._xv_youtube_search = fake_search

    def big_channels(videos):            # (the channel rule has its own test: test_clip_channel_rule.py)
        for v in videos:
            v["channel_id"] = "UC" + v["id"]
        return {"UC" + v["id"]: {"title": v.get("channel") or "Show", "handle": "", "subs": 2_000_000, "hidden": False}
                for v in videos}
    web_gui._xv_channels_for = big_channels
    xi.fetch_transcript.__defaults__  # (module function patched below keeps its signature)
    real_fetch = xi.fetch_transcript
    xi.fetch_transcript = lambda vid, cache=None, fetcher=None, **kw: real_fetch(vid, cache, fake_fetch, shared=None)
    c = web_gui.app.test_client()

    def post(**body):
        r = c.post(f"/api/explainer/{pid}/interviews", json={"title": title, **body})
        d = r.get_json()
        assert r.status_code == 200 and d["success"], d
        return d
    d = post(action="state")["interviews"]
    assert d["defaults"] == ["Elon Musk", "Dwarkesh Patel", "Dario Amodei", "Sam Altman", "Lex Fridman", "All-In Podcast"] and d["result"] == {}
    assert d["people_suggested"] == d["defaults"]
    assert "sources" not in d and d["not_offered"] == [], "no Sources box to fill"
    post(action="find", people="Elon Musk, Dwarkesh Patel", days=90)
    for _ in range(100):
        d = post(action="state")["interviews"]
        if d["job"]["state"] != "running":
            break
        time.sleep(0.1)
    assert d["job"]["state"] == "done", d["job"]
    res = d["result"]
    assert [v["id"] for v in res["videos"]] == ["elonVID0001", "dwarkVID001"] and all(v["transcript"] for v in res["videos"])
    assert [(m["video"], m["slide"]) for m in res["moments"]] == [("elonVID0001", "s02"), ("dwarkVID001", "s01")], res["moments"]
    # Elon Musk in his interview (a person of the list), Dwarkesh Patel on his own show (a show of the list).
    assert [m["speaker"] for m in res["moments"]] == ["Elon Musk", "Dwarkesh Patel"] and res["vetted"] == xi.VETTED
    assert res["videos"][1]["show"] == "Dwarkesh Podcast" and "show" not in res["videos"][0]
    assert res["not_offered"] == {} and d["not_offered"] == [] and "sources" not in res
    assert 'only="Elon Musk"' in fake.seen and 'show="Dwarkesh Podcast"' in fake.seen
    m0 = res["moments"][0]
    assert m0["url"] == "https://www.youtube.com/watch?v=elonVID0001&t=8s" and m0["title"] == "Elon on AI and jobs"
    assert res["cost"] == round((50000 * 4 + 2000 * 20) / 1e6, 3)
    assert '<slide id="s01">' in fake.seen and "\nVIDEOS\n" in fake.seen and "[0:" not in fake.seen.split("\nVIDEOS\n")[0]
    assert (p.dir / "working" / "interviews" / "transcripts" / "elonVID0001.json").is_file(), "transcripts cached"

    # Cutting a moment in: only that stretch is downloaded (fake yt-dlp), then on the slide or after it.
    got = []

    def fake_dl(url, dest, *, on_progress=None, video_id="", section=None, runner=None):
        got.append((url, section))
        tv.ffmpeg("-f", "lavfi", "-i", "testsrc2=size=320x180:rate=30:duration=%.2f" % (section[1] - section[0]),
                  "-f", "lavfi", "-i", "sine=frequency=500:sample_rate=48000:duration=%.2f" % (section[1] - section[0]),
                  "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", str(dest))
        info = xv.probe_video(dest)
        return {"title": "Elon on AI and jobs", "youtube_id": "elonVID0001", "seconds": info["seconds"],
                "width": info["w"], "height": info["h"], "has_audio": True}
    keep = xv.yt_download
    xv.yt_download = fake_dl
    try:
        first = post(action="clip", video="elonVID0001", start=8.0, end=19.0, slide="s02", mode="slide", place="left",
                     label="Elon Musk: “AI will do any job”")
        assert first["clip_state"] == "started" and first["clip_replaced"] == "", first.get("clip_state")
        # The answer names the moment's own download, so the page shows its progress under the button that was
        # pressed (user, 2026-12-05: "doesn't work right away and if it is thinking I need a wait bar or cursor").
        mine = [v for v in first["youtube"]["videos"] if v["id"] == first["clip_video"]]
        assert len(mine) == 1 and mine[0]["status"] in ("downloading", "ready") and "progress" in mine[0], first.get("clip_video")
        post(action="clip", video="dwarkVID001", start=4.0, end=16.0, slide="s01", mode="after", label="Dwarkesh")
        again = post(action="clip", video="elonVID0001", start=8.0, end=19.0, slide="s02", mode="slide", place="left",
                     label="again")                             # same moment again: no second download
        assert again["clip_state"] in ("downloading", "there", "placed"), again.get("clip_state")
        assert again["clip_video"] == first["clip_video"], "the same moment is the same download"
        gaps, followed = [], 0
        for _ in range(400):
            # The page follows a moment until it is IN the video (2026-12-14: it stopped looking between the
            # download and the cut, and a placed clip showed "Cutting the clip…" for good): a downloaded moment
            # that is not placed yet is marked `placing`, and the mark is gone once it is in.
            qq = xv.open_project(p.dir)
            pub, ins_now = xv.yt_public(qq), xv.inserts_of(qq.data)
            for v in pub["videos"]:
                mine_c = [c2 for c2 in pub["clips"] if c2["video"] == v["id"]]
                in_video = any(c2.get("slide") for c2 in mine_c) or any(x.get("clip") == c2["id"] for c2 in mine_c for x in ins_now)
                if v["status"] == "ready" and not in_video:
                    followed += 1
                    if not v["placing"]:
                        gaps.append(v["id"])
            vids = xv.load_youtube(xv.open_project(p.dir).data)["videos"]
            if len(vids) == 2 and all(v["status"] in ("ready", "error") for v in vids) and \
                    len(xv.load_youtube(xv.open_project(p.dir).data)["clips"]) >= 2:
                break
            time.sleep(0.05)
        time.sleep(0.5)
        assert not gaps, f"a downloaded moment was not marked as being placed: {gaps}"
        assert not any(v["placing"] for v in xv.yt_public(xv.open_project(p.dir))["videos"]), "the placing mark stays on"
    finally:
        xv.yt_download = keep
        xi.fetch_transcript = real_fetch
    q = xv.open_project(p.dir)
    bundle = xv.load_youtube(q.data)
    # (with room around each moment: 8 s before it, as far as the interview's start, and 15 s after it, for the
    # whole-sentences pass; the clip is still the moment itself)
    assert [(u, s) for u, s in got] == [("https://www.youtube.com/watch?v=elonVID0001", (0.0, 34.0)),
                                        ("https://www.youtube.com/watch?v=dwarkVID001", (0.0, 31.0))], got
    assert sorted(v["section"] for v in bundle["videos"]) == [[0.0, 31.0], [0.0, 34.0]]
    assert sorted(v["want"] for v in bundle["videos"]) == [[4.0, 16.0], [8.0, 19.0]]
    on_slide = next(c2 for c2 in bundle["clips"] if c2.get("slide") == "s02")
    assert on_slide["status"] == "ready" and on_slide["place"] == "left" and abs(on_slide["seconds"] - 10.95) < 0.2, on_slide
    ins = xv.inserts_of(q.data)
    assert len(ins) == 1 and ins[0]["after"] == "s01" and ins[0]["sound"] == "clip", ins
    # The same moment once it is downloaded (user, 2026-12-04: "when I select 'put on slide X' it isn't adding
    # it to the slide ... If there is a clip already just replace it"): a click always does what it says.
    # Already where it was asked: said so, nothing doubled.
    d = post(action="clip", video="elonVID0001", start=8.0, end=19.0, slide="s02", mode="slide", place="left", label="Elon")
    assert d["clip_state"] == "there" and len(xv.load_youtube(xv.open_project(p.dir).data)["clips"]) == len(bundle["clips"])
    # Another moment onto a slide that has a clip: it takes that clip's place at once (no download), the
    # other clip stays in the list, and the video slide that plays the same moment keeps its own clip.
    d = post(action="clip", video="dwarkVID001", start=4.0, end=16.0, slide="s02", mode="slide", place="left", label="Dwarkesh")
    assert d["clip_state"] == "placed" and d["clip_replaced"] == on_slide["label"], (d["clip_state"], d["clip_replaced"])
    assert len(got) == 2, "nothing was downloaded again"
    b2 = xv.load_youtube(xv.open_project(p.dir).data)
    now = [c2 for c2 in b2["clips"] if c2.get("slide") == "s02"]
    dwark = next(v["id"] for v in b2["videos"] if v["section"] == [0.0, 31.0])
    assert len(now) == 1 and now[0]["video"] == dwark and now[0]["place"] == "left", now
    assert next(c2 for c2 in b2["clips"] if c2["id"] == on_slide["id"])["slide"] == "", "the clip it replaced is off the slide, still in the list"
    ins2 = xv.inserts_of(xv.open_project(p.dir).data)
    assert len(ins2) == 1 and ins2[0]["clip"] == ins[0]["clip"] and ins2[0]["clip"] != now[0]["id"], "the video slide keeps its own clip"
    # And back: the first moment again takes the slide back, with the clip that was cut before.
    d = post(action="clip", video="elonVID0001", start=8.0, end=19.0, slide="s02", mode="slide", place="left", label="Elon")
    # (the second clip cut from the Dwarkesh moment has the first one's name with a number: user, 2026-12-05,
    # "if there is a clip name that already existing there is a (1), (2) etc put after it")
    assert d["clip_state"] == "placed" and d["clip_replaced"] == "Dwarkesh (1)", d["clip_replaced"]
    assert sorted(c2["label"] for c2 in b2["clips"] if c2["video"] == dwark) == ["Dwarkesh", "Dwarkesh (1)"]
    b3 = xv.load_youtube(xv.open_project(p.dir).data)
    assert [c2["id"] for c2 in b3["clips"] if c2.get("slide") == "s02"] == [on_slide["id"]] and len(b3["clips"]) == len(b2["clips"])
    r = c.post(f"/api/explainer/{pid}/interviews", json={"title": title, "action": "clip", "video": "elonVID0001",
                                                         "start": 1, "end": 5, "slide": "s77"})
    assert r.status_code == 400
    r = c.post(f"/api/explainer/{pid}/interviews", json={"title": title, "action": "clip", "video": "../etc",
                                                         "start": 1, "end": 5, "slide": "s01"})
    assert r.status_code == 400

    # (5) A list saved before 2026-12-27, when its tab opens: the other people's moments are marked left out
    # (each keeps its number), nothing is looked up, and the page is told why in plain words.
    def never(videos):
        raise AssertionError("a list that was checked on 2026-12-07 needs no lookup")
    web_gui._xv_channels_for = never
    pid2 = xv.new_project_id()
    p2 = tv.make_project(root / "run" / "explainer" / pid2, title + " 2")
    old_result(p2.dir)
    r = c.post(f"/api/explainer/{pid2}/interviews", json={"title": title + " 2", "action": "state"}).get_json()
    iv = r["interviews"]
    assert r["success"] and [m.get("left_out", "") for m in iv["result"]["moments"]] == OLD_MARKS, iv["result"]["moments"]
    assert iv["not_offered"] == OLD_LINES and iv["vet_error"] == "" and xi.load_result(p2.dir)["vetted"] == xi.VETTED
    # YouTube down, for a list from before the channel rule: who speaks is checked all the same (not saved).

    def down(videos):
        raise RuntimeError("quotaExceeded")
    web_gui._xv_channels_for = down
    pid3 = xv.new_project_id()
    p3 = tv.make_project(root / "run" / "explainer" / pid3, title + " 3")
    old_result(p3.dir, vetted=None)
    iv3 = c.post(f"/api/explainer/{pid3}/interviews", json={"title": title + " 3", "action": "state"}).get_json()["interviews"]
    assert "quotaExceeded" in iv3["vet_error"] and [m.get("left_out", "") for m in iv3["result"]["moments"]] == OLD_MARKS
    assert iv3["not_offered"][0] == OLD_LINES[0] and "vetted" not in xi.load_result(p3.dir)
    # (4) A find hands on the list, the topic and the channel lookup. Nothing about sources, even from an old page.
    got = {}
    keep_find = xi.start_find
    xi.start_find = lambda *a, **kw: got.update(kw) or {}
    try:
        r = c.post(f"/api/explainer/{pid}/interviews", json={"title": title, "action": "find", "people": "Elon Musk, All-In Podcast",
                                                             "sources": "@ArtificialAnalysisAI", "topic": "AI jobs"})
    finally:
        xi.start_find = keep_find
    assert r.status_code == 200 and got["people"] == ["Elon Musk", "All-In Podcast"] and got["topic"] == "AI jobs", got
    assert got["channels"] is down and not {"sources", "channel_search", "source_days"} & set(got), sorted(got)
    check_page(iv)
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert "🔎 Find interview clips" in html and "function xvIvClip(k, mode)" in html
        # The rule, said on the page in plain words; no Sources box, and no sources in the request.
        for needle in ("🎙️ Interview clips: only the people on your list",
                       "A clip is offered only when someone on your list is speaking; nobody else is.",
                       "that is anyone on the show’s own channel, the host or a guest.",
                       "that is only that person.",
                       "_xvIvCall({ action: 'find', people: people, days: days, topic: topic })",
                       "const gone = d.not_offered || [];"):
            assert needle in html, needle
        assert "xvIvSources" not in html and "Interview and source clips" not in html and "_xvIv.sources" not in html
        # The page says what the click did and follows the download, so the slide shows the clip when it is cut.
        for needle in ("r.clip_state === 'placed' ? '✅ In the video now: '", "r.clip_state === 'there'", "r.clip_state === 'downloading'",
                       "It takes the place of “' + r.clip_replaced + '” there.",
                       "if (downloading && !_xv.poll) _xv.poll = setInterval(xvRefresh, 2000);\n                else if (r.clip_state === 'placed') xvRefresh();"):
            assert needle in html, needle
        assert (ROOT / APPS[0] / "web_gui.py").read_bytes() == (ROOT / app / "web_gui.py").read_bytes()
        assert (ROOT / APPS[0] / "explainer_interviews.py").read_bytes() == (ROOT / app / "explainer_interviews.py").read_bytes()
    print("ok    route: find → 2 moments (misquote, unknown slide and video dropped) → cut onto s02 (left, muted) "
          "and in after s01 (with its sound); the same moment is not downloaded twice; a moment put on a slide "
          "that has a clip takes its place at once, and the page says so; a list saved before is checked when its "
          "tab opens; a find hands on no sources")


def check_page(iv: dict) -> None:
    """The section of the page, drawn (in node, with a stand-in for the document) from what the route
    answered for a list saved before: the rule in plain words, no Sources box, only the moments that
    follow the rule (each with its own number), and why the others are not offered."""
    node = shutil.which("node")
    if not node:
        print("skip  page: no node")
        return
    html = (ROOT / APPS[0] / "templates" / "index.html").read_text(encoding="utf-8")
    block = html[html.index("        // ---- 🎙️ Interview clips: moments where someone on your list is speaking ----"):
                 html.index("        // 🎬 The videos in the script's posts")]
    prog = """
const els = { xvIvBox: { innerHTML: '' } };
const document = { getElementById: id => els[id] || null, querySelectorAll: () => [], querySelector: () => null };
const _xv = { pid: 'p', state: { slides: [{ id: 's01', t0: 0, text: 'one' }, { id: 's02', t0: 5, text: 'two' }], youtube: {}, inserts: [] } };
const _XV_START = '@start';
const _xvEsc = v => String(v === undefined || v === null ? '' : v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const _xvFmt = s => { s = Math.max(0, Math.round(s || 0)); return Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0'); };
const _xvNum = id => ({ s01: 's031', s02: 's060' })[id] || id;
const _xvGone = () => new Set();
const _xvRenderClips = () => {};
""" + block + """
_xvIv.st = """ + json.dumps(iv) + """;
_xvIvRender();
console.log(JSON.stringify(els.xvIvBox.innerHTML));
"""
    out = subprocess.run([node, "-e", prog], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-600:]
    page = json.loads(out.stdout)
    text = re.sub(r"<[^>]+>", " ", page)
    assert "Interview clips: only the people on your list" in text
    assert "A clip is offered only when someone on your list is speaking; nobody else is." in text
    assert 'id="xvIvPeople"' in page and 'id="xvIvTopic"' in page and 'id="xvIvDays"' in page
    assert "xvIvSources" not in page and "Sources" not in text, "no Sources box"
    assert 'value="' + ", ".join(LIST) + '"' in page, "the list, in its box"
    # Only the moments that follow the rule, each with its own number (its buttons use it).
    assert re.findall(r'data-ivmoment="(\d+)"', page) == ["0", "2", "4"], re.findall(r'data-ivmoment="(\d+)"', page)
    assert "Moments that fit your scenes · 3" in text
    # The page's own numbers, with the time and the scene's words; an id is never shown.
    assert "Fits s0" in re.sub(r"\s+", " ", text) and not re.search(r"\bs0[12]\b", text), text[:3000]
    assert "🎬 Play after s060 with its sound" in text or "🎬 Play after s031 with its sound" in text
    for who in ("Lex Fridman", "Yann LeCun", "Artificial Analysis", "nobody", "Devin Mathis", "Becky Quick"):
        assert f"words of {who} in" not in text, who
    for who in ("Elon Musk", "Jason Calacanis", "Sam Altman"):
        assert f"words of {who} in" in text and f'font-weight:600;">{who}</span>' in page, who
    assert page.count("xvIvClip(") == 9 and page.count("✂️ Just cut it, place it later") == 3, "three buttons for each offered moment"
    for line in OLD_LINES:
        assert "🚫 " + line in text, line
    assert "All 3 videos found" in text and "All-In Podcast’s own channel" in text
    print("ok    page: the rule in three plain sentences, no Sources box, 3 of 9 moments shown with their own numbers "
          "(0, 2, 4), and why the other 6 are not offered")


def check_scene_words() -> None:
    """7 and 8: whose words Claude is shown, and where a saved moment goes when the scenes change."""
    import web_gui
    import test_video_slides as tv
    root = Path(tempfile.mkdtemp(prefix="iv-words-"))
    title = "Clocks"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, title)
    keep = web_gui._get_run_output_dir
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    try:
        before = {s["id"]: s["spoken"] for s in web_gui._xv_demo_slides(p)}
        ids = [s["id"] for s in web_gui._xv_demo_slides(p)]
        last = ids[-1]
        assert len(ids) >= 2 and all(before.values()), before
        # A video slide after the first scene: everything after it plays later; the narration does not move.
        clip = tv.add_clip(p, seconds=4.0)
        ins = xv.insert_add(p, ids[0], clip["id"], known=set(ids))
        p = xv.open_project(p.dir)
        meta = {m["id"]: m for m in p.compile()["slides"]}
        rows = {s["id"]: s for s in web_gui._xv_demo_slides(p)}
        assert meta[last]["t0"] - rows[last]["n0"] > 3.9, "the video slide pushed the last scene later"
        assert {k: v["spoken"] for k, v in rows.items() if k in before} == before, "each scene still has its own words"
        wrong = p.timeline().window_text(meta[last]["t0"], meta[last]["t1"])
        assert wrong != before[last], "(the reading that was used before gives other words)"
        # A demo's cues are found on the narration's clock too.
        import explainer_demo as xd
        say = " ".join(before[last].split()[-3:])
        got = xd.slide_targets([{"say": say}], rows[last], p.timeline().find)
        hit = p.timeline().find(say, floor=rows[last]["n0"], limit=rows[last]["n1"])
        assert hit and abs(got[0] - min(rows[last]["t1"] - rows[last]["t0"] - 0.3, max(0.3, hit[0] - rows[last]["n0"] + xd.LAND))) < 0.02, (got, hit)
        # What the finder is given: only scenes that speak, not the video slide, not a hidden one.
        assert [s["id"] for s in web_gui._xv_iv_slides(p)] == ids
        xv.set_slides_hidden(p, [ids[0]], True)
        assert [s["id"] for s in web_gui._xv_iv_slides(p)] == ids[1:]
        xv.set_slides_hidden(p, [ids[0]], False)
        # Revise with Claude reads the scene's own words the same way.
        src = inspect.getsource(xv.revise) + inspect.getsource(xv.fit_picture)
        assert src.count("spoken_of(timeline,") == 2 and "timeline.window_text(t0, t1)" not in src
        seen, real = [], (xv.claude_call, xv._context_blocks)

        class Enough(Exception):
            pass

        def look(client, content, *a, **kw):
            seen.append("\n".join(x.get("text") or "" for x in content if isinstance(x, dict)))
            raise Enough()
        xv.claude_call, xv._context_blocks = look, lambda project, timeline: [{"type": "text", "text": "CONTEXT"}]
        try:
            xv.revise(p, object(), None, lambda *a, **k: None, lambda *a, **k: None, feedback="Shorter.", slide_ids=[last], warnings={})
        except Exception:  # noqa: BLE001 - the stand-in stops it once the request is made
            pass
        finally:
            xv.claude_call, xv._context_blocks = real
        assert seen and f"Spoken: {before[last]}" in seen[0], seen[:1]
        # A list saved before: what Claude was shown under each id is the words the moment was picked for.
        m = {"video": "elonVID0001", "start": 1.0, "end": 9.0, "speaker": "Elon Musk", "quote": "q", "why": "w"}
        first_words = {s["id"]: s["spoken"] for s in web_gui._xv_iv_slides(p)}
        res = {"moments": [dict(m, slide=ids[0])]}
        assert xi.locate(res, web_gui._xv_iv_slides(p), lambda sid: first_words[last]) and res["moments"][0]["slide"] == last
        work = xi.result_path(p.dir)
        work.parent.mkdir(parents=True, exist_ok=True)
        work.write_text(json.dumps({"moments": [dict(m, slide=last)], "videos": [], "people": ["Elon Musk"], "vetted": xi.VETTED}))
        c = web_gui.app.test_client()
        d = c.post(f"/api/explainer/{pid}/interviews", json={"title": title, "action": "state"}).get_json()
        got = d["interviews"]["result"]["moments"][0]
        want = xi.scene_of(wrong or before[last], web_gui._xv_iv_slides(p), last)
        assert got["slide"] == (want or last) and got["said"] and xi.load_result(p.dir)["moments"][0]["said"] == got["said"], got
    finally:
        web_gui._get_run_output_dir = keep
    # The scenes change: numbered again, split, and gone.
    said = "Hugging Face had to trace about seventeen thousand actions to work out what they did"
    rows = [{"id": "s01", "spoken": "Number six is the AI that broke out."}, {"id": "s02", "spoken": said},
            {"id": "s03", "spoken": "The targets paid in time and cleanup."}]
    assert xi.scene_of(said, rows, "s02") == "s02" and xi.scene_of(said, rows, "s03") == "s02"
    split = [rows[0], {"id": "s02", "spoken": "Hugging Face had to trace"}, rows[2],
             {"id": "s104", "spoken": "about seventeen thousand actions to work out what they did"}]
    assert xi.scene_of(said, split, "s02") == "s104", "the part with most of its words"
    assert xi.scene_of(said, [rows[0], rows[2]], "s03") == "", "no scene says it"
    res = {"moments": [{"slide": "s02", "said": said}]}
    assert xi.locate(res, [rows[0], rows[2]]) and res["moments"][0]["lost"] is True and res["moments"][0]["said"] == said
    assert xi.locate(res, rows) and res["moments"][0]["lost"] is False, "back when the scene is back (↶ Undo)"
    assert not xi.locate(res, rows), "nothing moved: nothing is saved"
    print("ok    the scenes' own words: each scene is shown to Claude with what it says, also after an intro or a video "
          "slide; a list saved before is put on the scenes it was picked for; split, renumbered and gone scenes")


def check_cut_only() -> None:
    """10: a moment is cut and in no scene; later it goes after a scene or on one, with no second download."""
    import web_gui
    import test_video_slides as tv
    root = Path(tempfile.mkdtemp(prefix="iv-cut-"))
    title = "Cut only"
    pid = xv.new_project_id()
    p = tv.make_project(root / "run" / "explainer" / pid, title)
    keep = web_gui._get_run_output_dir, xv.yt_download, web_gui._eleven_key
    web_gui._get_run_output_dir = lambda script_title, create=True: root / "run"
    web_gui._eleven_key = lambda: ""
    got = []

    def fake_dl(url, dest, *, on_progress=None, video_id="", section=None, runner=None):
        got.append(section)
        secs = section[1] - section[0]
        tv.ffmpeg("-f", "lavfi", "-i", f"testsrc2=size=320x180:rate=30:duration={secs:.2f}", "-f", "lavfi", "-i",
                  f"sine=frequency=500:sample_rate=48000:duration={secs:.2f}", "-c:v", "libx264", "-pix_fmt", "yuv420p",
                  "-c:a", "aac", "-shortest", str(dest))
        info = xv.probe_video(dest)
        return {"title": "t", "youtube_id": "elonVID0001", "seconds": info["seconds"], "width": info["w"],
                "height": info["h"], "has_audio": True}
    xv.yt_download = fake_dl
    c = web_gui.app.test_client()

    def post(**body):
        d = c.post(f"/api/explainer/{pid}/interviews",
                   json={"title": title, "action": "clip", "video": "elonVID0001", "start": 9.0, "end": 17.0, "label": "Elon", **body}).get_json()
        assert d["success"], d
        return d
    try:
        d = post(mode="cut", slide="s99")              # (a scene that is not there does not matter: it goes in none)
        assert d["clip_state"] == "started" and d["clip_video"]
        for _ in range(400):
            pub = xv.yt_public(xv.open_project(p.dir))
            if pub["videos"][0]["status"] == "ready" and not pub["videos"][0]["placing"] and any(x["status"] == "ready" for x in pub["clips"]):
                break
            time.sleep(0.05)
        q = xv.open_project(p.dir)
        clips = [x for x in xv.load_youtube(q.data)["clips"] if x["status"] != "placeholder"]      # (the script's own video cue)
        assert len(clips) == 1 and clips[0]["status"] == "ready" and not clips[0].get("slide") and not xv.inserts_of(q.data), clips
        assert abs(clips[0]["seconds"] - 8.0) < 0.2 and pub["videos"][0]["moment"] == ["elonVID0001", 9.0, 17.0]
        d = post(mode="cut")
        assert d["clip_state"] == "there" and d["clip_id"] == clips[0]["id"] and len(got) == 1, "cut once"
        # Later: a video scene after a scene, from the finder; the same clip, no download. Then on a scene too: a second clip.
        d = post(mode="after", slide="s01")
        q = xv.open_project(p.dir)
        assert d["clip_state"] == "placed" and [v["clip"] for v in xv.inserts_of(q.data)] == [clips[0]["id"]] and len(got) == 1
        d = post(mode="slide", slide="s02", place="left")
        q = xv.open_project(p.dir)
        now = [x for x in xv.load_youtube(q.data)["clips"] if x["status"] != "placeholder"]
        assert d["clip_state"] == "placed" and len(now) == 2 and [x["slide"] for x in now] == ["", "s02"] and len(got) == 1
        # More of the moment was downloaded since (⏪ 5 s before): still the same moment.
        xv.yt_update_video(q, now[0]["video"], section=[0.0, 40.0], widened=5)
        assert post(mode="cut")["clip_state"] == "there" and len(got) == 1
    finally:
        web_gui._get_run_output_dir, xv.yt_download, web_gui._eleven_key = keep
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("✂️ Just cut it, place it later", "function _xvClipPlaceRow(c, dis)", "function xvClipPlace(id, mode)",
                       "(loose ? _xvClipPlaceRow(c, dis) : '')", "🗂 Not in the video yet.", "function _xvNumText(t)",
                       "function _xvIdText(t)", "feedback: _xvIdText(feedback)", "'after ' + _xvEsc(_xvNum(after))"):
            assert needle in html, (app, needle)
        for raw in ("'📍 On ' + _xvEsc(c.slide)", "const bits = [m.slide,", "'after ' + _xvEsc(after)", "_xvEsc(r.slides.join("):
            assert raw not in html, (app, "an id is shown", raw)
    print("ok    just cut it: cut and in no scene; asked again it is not cut twice; placed later after a scene and on a "
          "scene with no second download, also after more of it was downloaded")


if __name__ == "__main__":
    check_scene_words()
    check_cut_only()
    check_pieces()
    check_names()
    check_rule()
    check_old_result()
    check_route()
    print("PASS  interview clips")
