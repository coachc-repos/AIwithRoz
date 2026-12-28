"""Interview clips for the explainer: moments from recent interviews where
someone on the user's list is speaking, that fit the script's slides.

Who is offered (user, 2026-12-27: "I only when specific people who are speaking
in those clips from the list I provided: Elon Musk, Dwarkesh Patel, Dario
Amodei, Sam Altman, Lex Fridman, All-In Podcast" and "I dont' want clips of
other people speaking!"). The list is the People box; each entry is a show or
a person (entries_of):
- a show (the Dwarkesh Podcast, the Lex Fridman Podcast, the All-In Podcast, or
  a name that says podcast or show): only videos on the show's OWN channel
  count, and anyone speaking there may be offered, the host or a guest;
- a person (Elon Musk, Dario Amodei, Sam Altman): a moment is offered only when
  that person is the one speaking.
Nothing else is searched, read, sent to Claude or offered.

YouTube is searched for each entry's recent interviews (and for each entry on
the script's topic), their transcripts are read (with times), and Claude picks
moments that back up a slide's narration: the exact words, who says them, and
where they start and end. A moment's words are checked against the transcript
at those times, so a misquote is dropped, and a moment whose speaker is not on
the list is dropped too (who_speaks). A person's interviews are read only from
a brand's own channel or a channel with 1M+ subscribers (MIN_SUBSCRIBERS).

The search itself is passed in (the desktop app searches with the channel's
YouTube sign-in when the Google key has no YouTube access). Only the standard
library loads with the module; the transcript library and anthropic load on use.
"""
from __future__ import annotations

import difflib
import json
import os
import re
import threading
import time
import unicodedata
from pathlib import Path
from typing import Callable, Optional

MODEL = "claude-opus-5-5"
EFFORT = "medium"
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# Lex: user 2026-12-02. All-In: user 2026-12-11 ("the explainer is not pulling clips from the ALL in Podcast":
# no search ever asked YouTube for it).
DEFAULT_PEOPLE = ["Elon Musk", "Dwarkesh Patel", "Dario Amodei", "Sam Altman", "Lex Fridman", "All-In Podcast"]
# The shows searched by name: a clip from the show's own channel is offered whatever its size.
TRUSTED_SHOWS = ["All-In Podcast", "All-In", "Dwarkesh Patel", "Dwarkesh Podcast", "Lex Fridman", "Lex Clips"]
_FIRST_DEFAULTS = ["Elon Musk", "Dwarkesh Patel", "Dario Amodei", "Sam Altman"]                # before 2026-12-02
DEFAULT_DAYS = 90
WEEK_DAYS = 7               # "Last week": the default for a weekly episode (user, 2026-12-19)
PER_PERSON = 3                  # videos read per person or show
TRANSCRIPT_PAUSE = 0.6          # seconds between new transcript requests (a burst gets the computer blocked)
TRANSCRIPT_CHARS = 28000        # of each transcript sent to Claude (the start of a long interview)
LINE_SECONDS = 15.0             # transcript lines are grouped into ~15 s rows with a [mm:ss] time
MOMENT_MIN, MOMENT_MAX = 4.0, 60.0
QUOTE_MATCH = 0.62              # how close a moment's words must be to the transcript there
PRICE_IN, PRICE_OUT = 4.0, 20.0


class InterviewError(RuntimeError):
    pass


def _squash(s) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(s or "").lower())


# The list (user, 2026-12-27: "I only when specific people who are speaking in those clips from the list
# I provided: Elon Musk, Dwarkesh Patel, Dario Amodei, Sam Altman, Lex Fridman, All-In Podcast"). Asked
# whose words a clip from the three shows may have, the user chose "Anyone on those three shows". So an
# entry is a SHOW when it names one of them (or says podcast or show), and any other entry is a PERSON.
# A show is searched by its name, and only its OWN channel counts: its name there, or its @handle.
_SHOWS = (
    {"show": "Dwarkesh Podcast", "named": re.compile(r"dwarkesh"),
     "titles": ("Dwarkesh Patel", "Dwarkesh Podcast"), "handles": ("dwarkeshpatel",)},
    {"show": "Lex Fridman Podcast", "named": re.compile(r"fridman|friedman|\blex clips\b"),      # his guests are the interviews
     "titles": ("Lex Fridman", "Lex Clips", "Lex Fridman Podcast"), "handles": ("lexfridman", "lexclips")},
    {"show": "All-In Podcast", "named": re.compile(r"\ball[\s-]?in\b"),                        # the besties and their guests
     "titles": ("All-In Podcast",), "handles": ("allin",)},
)


def entries_of(people: list) -> list:
    """The list, entry by entry: {name, kind, q} and, for a show, {show, titles, handles}
    (its own channel's names and @handles, squashed); for a person, {who} (the name a
    speaker must have). `q` is the entry's YouTube search: a show by its name, a person's
    interviews."""
    out, seen = [], set()
    for p in people or []:
        name = re.sub(r"\s+", " ", str(p or "")).strip()[:60]
        low = name.lower()
        if not name or low in seen:
            continue
        seen.add(low)
        known = next((s for s in _SHOWS if s["named"].search(low)), None)
        if known:
            out.append({"name": name, "kind": "show", "show": known["show"], "q": known["show"],
                        "titles": {_squash(t) for t in known["titles"]}, "handles": set(known["handles"])})
        elif re.search(r"\b(podcast|show)\b", low):
            core = _squash(re.sub(r"\b(the|podcast|show)\b", " ", low))
            own = {_squash(name)} | ({pre + core + post for pre in ("", "the") for post in ("", "podcast", "show", "clips")}
                                     if len(core) >= 4 else set())
            out.append({"name": name, "kind": "show", "show": name, "q": name, "titles": own, "handles": own})
        else:
            said = re.search(r"\binterviews?\b", low)
            who = re.sub(r"\s*\binterviews?\b\s*", " ", name, flags=re.I).strip() if said else name
            out.append({"name": name, "kind": "person", "who": who or name, "q": name if said else f"{name} interview"})
    return out


def queries(people: list) -> list:
    """One YouTube search per entry of the list: a person's interviews, or a show by name."""
    return [{"person": e["name"], "q": e["q"]} for e in entries_of(people)]


def show_channel(info: Optional[dict], entries: list) -> str:
    """The show on the list whose OWN channel this is (by the channel's name or @handle), or "".
    A search for "All-In Podcast" also returns other channels: those are not the show."""
    title = _squash((info or {}).get("title"))
    handle = _squash(str((info or {}).get("handle") or "").lstrip("@"))
    for e in entries or []:
        if e["kind"] == "show" and ((title and title in e["titles"]) or (handle and handle in e["handles"])):
            return e["show"]
    return ""


def note_show(v: dict, entries: list, channels: Optional[dict] = None) -> str:
    """Marks a video on a listed show's own channel (v["show"], and v["own"] for the page) and
    returns the show, or "". `channels` is the lookup of the videos' channels; without it the
    channel's name from the search is used."""
    info = (channels or {}).get(v.get("channel_id") or "") or {"title": v.get("channel") or ""}
    show = show_channel(info, entries)
    if show:
        v["show"] = v["own"] = show
    else:
        v.pop("show", None)
    return show


# Who is speaking (user, 2026-12-27: "I dont' want clips of other people speaking!"). Claude names each
# moment's speaker; the name is checked here. It is a listed person's when the names are the same
# person: capitals, accents, a middle name, "Mr" and a role after the name ("(CEO)", ", CEO of OpenAI")
# do not count, and the family name alone is enough ("Musk" is Elon Musk). "Kimbal Musk" is another
# person. Two names ("Elon Musk and Lex Fridman") pass only when every one of them is on the list.
WHY_OTHER = "someone who is not on your list is speaking"
WHY_UNCLEAR = "it is not clear who is speaking"
_TITLES = {"mr", "mrs", "ms", "miss", "mister", "dr", "doctor", "prof", "professor", "sir", "dame", "lord"}
_AFTER = {"jr", "sr", "ii", "iii", "iv", "phd", "md"}
_ROLES = {"ceo", "cto", "cfo", "coo", "chief", "founder", "cofounder", "president", "chairman", "chairwoman", "chair",
          "executive", "officer", "head", "director", "owner", "boss"}
_ABOUT_THEM = re.compile(r"\b(?:" + "|".join(sorted(_ROLES)) + r"|co-founder|guest|host|interviewee|interviewed)\b")
_NOT_A_NAME = {"or", "not", "aka", "the", "of", "for", "to", "as", "is", "brother", "sister", "wife", "son", "father", "mother"}
_JOIN = re.compile(r"&|/|;|\+|\band\b|\bwith\b|\bvs\b|\bversus\b|\bthen\b")
_DOUBT = re.compile(r"\?|\b(?:unknown|unclear|unidentified|unnamed|uncertain|unsure|anonymous|someone|somebody|probably|"
                    r"possibly|presumably|likely|maybe|perhaps|apparently|n/a)\b|\bnot (?:clear|sure|certain|known|named)\b|"
                    r"^(?:the )?(?:speaker|voice|man|woman|person)(?: ?#?\d+)?$")


def _plain(text) -> str:
    s = unicodedata.normalize("NFKD", re.sub(r"\s+", " ", str(text or "")).strip())
    return "".join(c for c in s if not unicodedata.combining(c)).lower().replace("’", "'")


def _name_words(name) -> list:
    words = re.findall(r"[a-z0-9]+", _plain(name).replace("'", ""))
    while words and words[0] in _TITLES:
        words.pop(0)
    while words and words[-1] in _AFTER:
        words.pop()
    return words


def _speakers(speaker) -> list:
    """The people a moment's speaker names, each as plain text. A role in brackets or after
    the name is not a person ("Sam Altman (CEO)", "Sam Altman, CEO of OpenAI")."""
    s = re.sub(r"\([^)]*\)|\[[^\]]*\]", " ", _plain(speaker))
    head, *tail = re.split(r",|\s[-–—|]\s", s, maxsplit=1)
    if tail and _ABOUT_THEM.search(tail[0]) and not _JOIN.search(tail[0]):
        s = head
    return [p.strip() for p in re.split(_JOIN.pattern + r"|,|\s[-–—|]\s", s) if p.strip()]


def _same(said: str, listed: str) -> bool:
    s, name = _name_words(said), _name_words(listed)
    if not s or not name:
        return False
    if s == name:
        return True
    if len(name) < 2:
        return False
    if len(s) == 1:
        return s[0] == name[-1]                             # "Musk" alone is Elon Musk
    if s[0] == name[0] and s[-1] == name[-1] and abs(len(s) - len(name)) <= 2 and not set(s[1:-1]) & _NOT_A_NAME:
        return True                                         # a middle name or two, on either side
    n = len(name)                                           # a role right before the name: "Tesla CEO Elon Musk"
    return len(s) > n and s[-n:] == name and s[-n - 1] in _ROLES


def same_person(speaker: str, listed: str) -> bool:
    """Whether the speaker (one name) is the listed person."""
    said = _speakers(speaker)
    return len(said) == 1 and _same(said[0], listed)


def listed_people(speaker: str, names: list) -> list:
    """The listed people a speaker names, when every name in it is a listed person; else []."""
    out = []
    for said in _speakers(speaker):
        who = next((n for n in names or [] if _same(said, n)), None)
        if who is None:
            return []
        if who not in out:
            out.append(who)
    return out


def listed_show(video: Optional[dict], entries: list) -> str:
    """The show on the list whose own channel this video is on, or "": as noted on the video
    when its channel was looked up (note_show), else by the channel's name."""
    v = video or {}
    show = v.get("show") or show_channel({"title": v.get("channel") or ""}, entries)
    return show if show and any(e["kind"] == "show" and e["show"] == show for e in entries or []) else ""


def who_speaks(speaker, video: Optional[dict], entries: list) -> tuple:
    """(why not, who) for a moment of `video`: ("", the speaker) when it may be offered, else
    why not, in plain words. On a listed show's own channel anyone may speak, the host or a
    guest. In any other video only a listed person may: the interviewer, another guest or a
    voice with no clear name is not offered."""
    said = re.sub(r"\s+", " ", str(speaker or "")).strip()[:60]
    if listed_show(video, entries):
        return "", said
    if not said or _DOUBT.search(_plain(said)):
        return WHY_UNCLEAR, said
    who = listed_people(said, [e["who"] for e in entries or [] if e["kind"] == "person"])
    return ("", " and ".join(who)) if who else (WHY_OTHER, said)


def people_for(result: Optional[dict]) -> list:
    """The people box: the last search's people, plus any default added since that
    search (so a project searched before Lex Fridman was added gets him too)."""
    last = (result or {}).get("people")
    if last is None:
        return list(DEFAULT_PEOPLE)
    seen = (result or {}).get("defaults_seen") or _FIRST_DEFAULTS
    return list(last) + [p for p in DEFAULT_PEOPLE if p not in seen and p not in last]


def brands_of(data: Optional[dict]) -> list:
    """The organizations the script names (its brand logos: "Artificial Analysis", "Forrester", ...)."""
    out = []
    for rec in ((data or {}).get("logos") or {}).values():
        name = re.sub(r"\s+", " ", str((rec or {}).get("name") or "")).strip()
        if name and name.lower() not in {x.lower() for x in out}:
            out.append(name[:60])
    return out


# Which channels a PERSON's interviews are read from (user, 2026-12-07): "don't recommend video clips to
# download and add to the video explainer from a podcast or youtube channel that is either not directly
# tied to the brands mentioned e.g. forrester or any regular youtuber with less than 1M subscribers". A
# video passes when its channel is a brand's own (a company the script names) or has a million
# subscribers or more. A channel only ABOUT a brand ("Tesla Daily") is not its own, and a person's name
# is not a brand (channels named after famous people are often fan or fake channels): a person's
# interviews come from channels of 1M+. A show on the list is read from its own channel, whatever its
# size (2026-12-27). The searches of the sources' own channels and of anyone on the topic are gone
# (user, 2026-12-27: asked what should happen to those two searches, "Remove both").
MIN_SUBSCRIBERS = 1_000_000
# The rule's version, saved with each search's result. 2 (2026-12-27): only people on the list speak.
# A result saved under an older version is checked again the next time it is loaded (vet_result).
VETTED = 2
_OWN_SUFFIXES = ("", "official", "hq", "inc", "research", "ai", "labs", "group", "global")


def fmt_subs(n) -> str:
    """Subscribers the way YouTube shows them: 42, 8.1K, 386K, 1.49M."""
    if not isinstance(n, int) or isinstance(n, bool):
        return "?"
    if n >= 1_000_000:
        return f"{n / 1_000_000:.3g}M"
    if n >= 10_000:
        return f"{n / 1000:.0f}K"
    if n >= 1000:
        return f"{n / 1000:.1f}K".replace(".0K", "K")
    return str(n)


def brand_channel(info: Optional[dict], brands: list) -> str:
    """The brand whose own channel this is, or "": the channel's name is the brand's name,
    maybe with Official, Research, AI… ("Forrester Research"), or its @handle is (@forrester,
    @ArtificialAnalysisAI). A brand given as an @handle matches that handle."""
    title = _squash((info or {}).get("title"))
    handle = _squash(str((info or {}).get("handle") or "").lstrip("@"))
    for b in brands or []:
        k = _squash(b)
        if len(k) < 3:
            continue
        own = {k + s for s in _OWN_SUFFIXES}
        if title in own or (handle and handle in own):
            return str(b).strip()
    return ""


def channel_verdict(v: dict, channels: Optional[dict], brands: list) -> str:
    """"" when the video's clips may be offered, else why not (a few words). Notes the
    channel's subscribers on the video (v["subs"], None when hidden) and, for a brand's own
    channel, the brand (v["own"])."""
    info = (channels or {}).get(v.get("channel_id") or "")
    if info:
        subs = info.get("subs")
        v["subs"] = subs if isinstance(subs, int) and not info.get("hidden") else None
        if info.get("title") and not v.get("channel"):
            v["channel"] = info["title"]
    if v.get("typed"):
        return ""                                   # (a list saved before 2026-12-27: a channel typed in Sources)
    if not info:
        return "its channel could not be looked up"
    own = brand_channel(info, brands)
    if own:
        v["own"] = own
        return ""
    if v.get("subs") is not None and v["subs"] >= MIN_SUBSCRIBERS:
        return ""
    show = brand_channel(info, TRUSTED_SHOWS)           # a show searched by name, on its own channel
    if show:
        v["own"] = show
        return ""
    if v.get("subs") is None:
        return "subscribers hidden"
    return f"{fmt_subs(v['subs'])} subscribers"


def _left_row(v: dict, why: str) -> dict:
    return {"id": v.get("id", ""), "title": v.get("title", ""), "channel": v.get("channel", ""),
            "subs": v.get("subs"), "why": why}


def left_out_text(rows: list, limit: int = 6) -> str:
    """'Devin Mathis (42), AIM Network (386K) and 3 more channels': each channel once."""
    seen, names = set(), []
    for r in rows or []:
        ch = str(r.get("channel") or "").strip() or "an unknown channel"
        if ch.lower() in seen:
            continue
        seen.add(ch.lower())
        names.append(ch + (f" ({fmt_subs(r['subs'])})" if isinstance(r.get("subs"), int) else ""))
    if not names:
        return ""
    more = len(names) - limit
    return ", ".join(names[:limit]) + (f" and {more} more channel{'s' if more > 1 else ''}" if more > 0 else "")


def _plural(n: int, one: str, many: str) -> str:
    return f"{n} {one if n == 1 else many}"


def not_offered_lines(res: Optional[dict]) -> list:
    """What a result does not offer and why, in plain sentences for the page: "12 moments are
    not offered: someone who is not on your list is speaking." Counts the moments marked
    left_out in an earlier list, the moments dropped from the last pick (res["not_offered"])
    and the videos that were not read (res["left_out"])."""
    res = res or {}
    counts = {k: int(n or 0) for k, n in (res.get("not_offered") or {}).items()}
    small = 0
    for m in res.get("moments") or []:
        why = m.get("left_out")
        if why in (WHY_OTHER, WHY_UNCLEAR):
            counts[why] = counts.get(why, 0) + 1
        elif why:
            small += 1
    lines = [f"{_plural(n, 'moment is', 'moments are')} not offered: {why}."
             for why in (WHY_OTHER, WHY_UNCLEAR) for n in [counts.get(why, 0)] if n]
    tiny = f"the channel is small (under {fmt_subs(MIN_SUBSCRIBERS)} subscribers, and not a company's own)"
    if small:
        lines.append(f"{_plural(small, 'moment is', 'moments are')} not offered: {tiny}.")
    rows = res.get("left_out") or []
    for rule, why in (("show", "not on the show's own channel"), ("list", "not found for a person or a show on your list"),
                      ("", tiny)):
        mine = [r for r in rows if (r.get("rule") or "") == rule]
        if mine:
            lines.append(f"{_plural(len(mine), 'video is', 'videos are')} not read: {why}. From: {left_out_text(mine)}.")
    return lines


def recheck(res: Optional[dict], channels: Optional[dict] = None, brands: Optional[list] = None) -> dict:
    """A saved result under today's rule (user, 2026-12-27: "I dont' want clips of other people
    speaking!"). Nothing is looked up or saved here. Each moment keeps its place in the list
    (its number is its buttons' number); one that breaks the rule is marked left_out with the
    reason: kept in the file, not offered. The list is the result's own people (people_for).
    A video stays when it is on a listed show's own channel, was found for a listed person, or
    has a listed person speaking in a moment; the others leave (into left_out, so 📥 Read the
    rest skips them). `channels` is the lookup of the videos' channels, for a list that was
    never checked against the channel rule (MIN_SUBSCRIBERS): its small channels leave too."""
    res = dict(res or {})
    entries = entries_of(people_for(res))
    videos = [dict(v) for v in res.get("videos") or []]
    moments = [dict(m) for m in res.get("moments") or []]
    small = {}
    for v in videos:
        why = channel_verdict(v, channels, brands or []) if channels is not None else ""
        if not note_show(v, entries, channels) and why:
            small[v["id"]] = why
    by_id = {v["id"]: v for v in videos}
    heard = set()                   # videos with a moment that is still offered
    for m in moments:
        v = by_id.get(m.get("video"))
        if v is not None:
            m["subs"], m["own"] = v.get("subs", m.get("subs")), v.get("own") or m.get("own") or ""
        if m.get("left_out"):
            continue
        if v is not None and v["id"] in small:
            m["left_out"] = f"{v.get('channel') or 'its channel'}: {small[v['id']]}"
            continue
        why, _who = who_speaks(m.get("speaker"), v if v is not None else {"channel": m.get("channel")}, entries)
        if why:
            m["left_out"] = why
        elif v is not None:
            heard.add(v["id"])
    kept, out = [], []
    for v in videos:
        found_for = next((e for e in entries if _squash(e["name"]) == _squash(v.get("person"))), None)
        if v["id"] in small:
            out.append(_left_row(v, small[v["id"]]))
        elif v.get("show") or v["id"] in heard or (found_for and found_for["kind"] == "person" and not v.get("source")):
            kept.append(v)
        elif found_for:
            out.append({**_left_row(v, f"not {found_for['show']}'s own channel"), "rule": "show"})
        else:
            out.append({**_left_row(v, "not found for a person or a show on your list"), "rule": "list"})
    res.update(videos=kept, moments=moments, left_out=(list(res.get("left_out") or []) + out)[:80])
    return res


def vet_result(project_dir: Path, channels: Callable, brands: list) -> dict:
    """A search saved under an older rule, checked once and saved (recheck): moments where
    someone who is not on the list speaks are marked left_out, and the videos that do not
    count leave the list. A list from before the channel rule (2026-12-07) has its videos'
    channels looked up first (`channels`); a later one is checked from what it saved."""
    res = load_result(project_dir)
    if res.get("vetted") == VETTED or not (res.get("videos") or res.get("moments")):
        return res
    res["videos"] = [dict(v) for v in res.get("videos") or []]
    info = (channels(res["videos"]) or {}) if res.get("vetted") is None and res["videos"] else None
    res = recheck(res, info, brands)
    res["vetted"] = VETTED
    with _LOCK:
        p = result_path(project_dir)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def clock(seconds: float) -> str:
    s = max(0, int(seconds))
    return f"{s // 3600}:{s % 3600 // 60:02d}:{s % 60:02d}" if s >= 3600 else f"{s // 60}:{s % 60:02d}"


class TranscriptBlocked(RuntimeError):
    """YouTube is refusing transcript requests from this computer for now (too many)."""


# Transcripts are kept for every project on this computer (user 2026-12-01: a second
# search in another project asked YouTube again for all of them and got blocked).
SHARED_CACHE = Path(os.environ.get("SCRIPTCRAFT_TRANSCRIPTS") or (Path.home() / ".scriptcraft" / "transcripts"))
_BLOCK_WORDS = ("ipblocked", "requestblocked", "too many requests", "429", "blocking requests from your ip")


def _cached(video_id: str, places: list) -> Optional[list]:
    for d in places:
        f = Path(d) / f"{video_id}.json"
        if f.is_file():
            try:
                return [tuple(x) for x in json.loads(f.read_text(encoding="utf-8"))]
            except Exception:
                continue
    return None


def _ytdlp_captions(video_id: str) -> list:
    """English captions through yt-dlp (another way in when the transcript API is refused)."""
    import shutil
    import subprocess
    import tempfile
    exe = shutil.which("yt-dlp")
    if not exe:
        raise RuntimeError("yt-dlp is not installed")
    with tempfile.TemporaryDirectory(prefix="xv-subs-") as tmp:
        r = subprocess.run([exe, "--skip-download", "--write-auto-subs", "--write-subs", "--sub-langs", "en.*,en",
                            "--sub-format", "json3", "-o", str(Path(tmp) / "%(id)s"),
                            f"https://www.youtube.com/watch?v={video_id}"], capture_output=True, text=True, timeout=120)
        files = sorted(Path(tmp).glob("*.json3"))
        if not files:
            raise RuntimeError((r.stderr or r.stdout or "no captions")[-300:])
        data = json.loads(files[0].read_text(encoding="utf-8"))
    out = []
    for ev in data.get("events") or []:
        text = "".join(seg.get("utf8", "") for seg in ev.get("segs") or []).strip()
        if text and "tStartMs" in ev:
            out.append({"start": ev["tStartMs"] / 1000.0, "duration": (ev.get("dDurationMs") or 0) / 1000.0, "text": text})
    return out


def fetch_transcript(video_id: str, cache_dir: Optional[Path] = None, fetcher: Optional[Callable] = None,
                     shared: Optional[Path] = None, others: Optional[list] = None) -> list:
    """[(start, duration, text)] of a video's English captions ([] when there
    are none). Cached on disk per video: in the project, in the computer's
    shared cache, and found in `others` (other projects' caches). Raises
    TranscriptBlocked when YouTube refuses requests from this computer."""
    places = [d for d in (cache_dir, shared if shared is not None else (None if fetcher else SHARED_CACHE)) if d]
    have = _cached(video_id, places + list(others or []))
    if have is not None:
        _save(video_id, have, places)
        return have
    try:
        if fetcher is not None:
            raw = fetcher(video_id)
        else:
            from youtube_transcript_api import YouTubeTranscriptApi
            raw = YouTubeTranscriptApi().fetch(video_id, languages=["en", "en-US", "en-GB"])
    except Exception as e:
        msg = f"{type(e).__name__} {e}".lower()
        if not any(w in msg for w in _BLOCK_WORDS):
            return []                                   # no English captions on this one
        if fetcher is not None:
            raise TranscriptBlocked(str(e)[:200]) from e
        try:                                            # refused: try the other way in once
            raw = _ytdlp_captions(video_id)
        except Exception as e2:
            raise TranscriptBlocked(str(e2)[:200]) from e
    rows = []
    for s in raw:
        start = getattr(s, "start", None) if not isinstance(s, dict) else s.get("start")
        dur = getattr(s, "duration", None) if not isinstance(s, dict) else s.get("duration")
        text = getattr(s, "text", None) if not isinstance(s, dict) else s.get("text")
        if start is None or not text:
            continue
        rows.append((round(float(start), 2), round(float(dur or 0), 2), re.sub(r"\s+", " ", str(text)).strip()))
    _save(video_id, rows, places)
    return rows


def _save(video_id: str, rows: list, places: list) -> None:
    if not rows:
        return
    for d in places:
        f = Path(d) / f"{video_id}.json"
        if f.is_file():
            continue
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(json.dumps([list(r) for r in rows]), encoding="utf-8")
        except OSError:
            pass


def condensed(rows: list, limit: int = TRANSCRIPT_CHARS) -> str:
    """The transcript as [mm:ss] lines of about LINE_SECONDS each."""
    out, cur, t0, size = [], [], None, 0
    for start, _dur, text in rows:
        if t0 is None:
            t0 = start
        cur.append(text)
        if start - t0 >= LINE_SECONDS:
            line = f"[{clock(t0)}] {' '.join(cur)}"
            if size + len(line) > limit:
                break
            out.append(line)
            size += len(line) + 1
            cur, t0 = [], None
    if cur and t0 is not None and size < limit:
        out.append(f"[{clock(t0)}] {' '.join(cur)}")
    return "\n".join(out)


def _norm(s: str) -> list:
    return re.findall(r"[a-z0-9']+", (s or "").lower().replace("’", "'"))


def window_text(rows: list, a: float, b: float) -> str:
    return " ".join(t for s, d, t in rows if s + d >= a and s <= b)


def quote_found(rows: list, quote: str, start: float, end: float) -> bool:
    """Whether `quote` is said between start and end (a little slack either side)."""
    q = _norm(quote)
    if len(q) < 3:
        return False
    w = _norm(window_text(rows, start - 6, end + 6))
    if not w:
        return False
    target = " ".join(q)
    n = len(q)
    best = 0.0
    sm = difflib.SequenceMatcher(autojunk=False)
    sm.set_seq2(target)
    for i in range(0, max(1, len(w) - n + 1)):
        sm.set_seq1(" ".join(w[i:i + n]))
        if sm.real_quick_ratio() < QUOTE_MATCH:
            continue
        best = max(best, sm.ratio())
        if best >= 0.9:
            break
    return best >= QUOTE_MATCH


SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["moments"],
    "properties": {"moments": {"type": "array", "items": {
        "type": "object", "additionalProperties": False,
        "required": ["video", "start", "end", "slide", "speaker", "quote", "why"],
        "properties": {"video": {"type": "string"}, "start": {"type": "number"}, "end": {"type": "number"},
                       "slide": {"type": "string"}, "speaker": {"type": "string"}, "quote": {"type": "string"},
                       "why": {"type": "string"}}}}},
}

PROMPT = """You find clips for a narrated YouTube explainer. Below are its slides (what the narration says on each) and the transcripts of videos with [mm:ss] times: recent interviews and podcast episodes with the people the video is about.

Pick the moments worth cutting into the video: a well-known person saying, in their own words, something that backs up, sharpens or challenges what a slide's narration says. For each moment:
- video: the video id. start and end: seconds in that video; start on the sentence that begins the thought, end after it finishes; 6 to 45 seconds.
- slide: the id of the slide it fits best. The slides are listed in playing order, and one sentence can run over several short slides: read them together. The clip plays right after that slide or on it, so give the slide on which the narration finishes the point the moment backs up or answers, never the one before the point is made.
- speaker: who is talking (the guest or host by name when the transcript makes it clear).
- quote: the exact words spoken, copied from the transcript (up to 45 words; trim filler but never change wording).
- why: one line on what it adds to that slide.

Prefer moments on the video's MAIN TOPICS. A transcript may be only its parts on those topics ("…" between them).

Pick 8 to 20 moments, the strongest first, at most 3 per video and 2 per slide. Only real words from these transcripts; never a claim the speaker did not make; no cut that changes what they meant."""

# The rule Claude is told (user, 2026-12-27: "I dont' want clips of other people speaking!"). It is
# not left to the prompt: clean_moments drops every moment that breaks it (who_speaks).
PEOPLE_RULE = """WHO MAY SPEAK. The user's list: {listed}. This rule is hard: the app throws away every moment that breaks it.
- A video marked show="..." is an episode of a show on the list, on the show's own channel. Anyone speaking in it may be picked: the host or a guest. speaker: that person's full name; when you cannot tell which of the show's people is talking, write the show's name.
- A video marked only="..." gives a moment ONLY when a person named there is the one speaking, from the first word of the moment to the last. Start after the interviewer's question ends, and end before anyone else talks. Never pick the interviewer, another guest, a narrator, or a voice you cannot name. speaker: that person's name as the list writes it, and nothing else: no role, no second name. When you cannot tell who is speaking, do not pick the moment.
- Fewer moments, even none, is right when few fit this rule."""


def pick_moments(client, *, title: str, slides: list, videos: list, transcripts: dict,
                 cancel: Optional[threading.Event] = None, focus: Optional[list] = None,
                 people: Optional[list] = None) -> dict:
    """Claude's moments for `videos` that have a transcript. Returns
    {"moments": [...], "usage": {...}, "not_offered": {why: how many}}; each moment is checked
    against its transcript. `people` is the user's list: Claude is told who may speak, and a
    moment whose speaker is not on the list is dropped (counted in not_offered). Without it
    there is no such rule (the Shorts picker reads the video's own narration)."""
    import anthropic
    entries = entries_of(people) if people is not None else None
    names = [e["who"] for e in entries or [] if e["kind"] == "person"]
    have = [v for v in videos if transcripts.get(v["id"])]
    if entries is not None:             # nothing else is sent to Claude: a listed show's video, or a listed person's
        have = [v for v in have if names or listed_show(v, entries)]
    if not have:
        return {"moments": [], "usage": {}, "not_offered": {}}
    srows = "\n".join(f'<slide id="{s["id"]}">{(s.get("spoken") or "")[:SAID_CHARS]}</slide>' for s in slides)
    vrows = []
    each = max(4000, min(TRANSCRIPT_CHARS, TOTAL_CHARS // max(1, len(have))))
    for v in have:
        who = ""
        if entries is not None:
            show = listed_show(v, entries)
            who = f' show="{show}"' if show else f' only="{", ".join(names)}"'
        vrows.append(f'<video id="{v["id"]}" person="{v.get("person", "")}" channel="{v.get("channel", "")}"{who} '
                     f'date="{v.get("published", "")[:10]}">\nTitle: {v.get("title", "")}\n'
                     f'{focused(transcripts[v["id"]], focus or [], each)}\n</video>')
    topics = f"MAIN TOPICS: {', '.join(focus)}\n\n" if focus else ""
    user = f"VIDEO: {title}\n\n{topics}SLIDES\n{srows}\n\nVIDEOS\n" + "\n\n".join(vrows)
    system = PROMPT if entries is None else PROMPT + "\n\n" + PEOPLE_RULE.format(listed=", ".join(e["name"] for e in entries))
    kwargs = dict(model=MODEL, max_tokens=16000, system=system, messages=[{"role": "user", "content": user}],
                  thinking={"type": "adaptive"},
                  output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}})
    extra = dict(betas=[FALLBACK_BETA], extra_body={"fallbacks": "default"})
    waits = [15, 45]
    while True:
        try:
            msg = client.beta.messages.create(**kwargs, **extra)
            break
        except anthropic.BadRequestError as e:
            if extra and "fallback" in str(e).lower():
                extra = {}
                continue
            raise
        except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APIConnectionError):
            if not waits or (cancel is not None and cancel.is_set()):
                raise
            time.sleep(waits.pop(0))
    if msg.stop_reason == "refusal":
        raise InterviewError("Claude declined to pick clips from these interviews.")
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    try:
        raw = json.loads(text).get("moments") or []
    except ValueError:
        raise InterviewError("Claude's list of clips was not readable. Try again.")
    u = msg.usage
    usage = {k: int(getattr(u, k, 0) or 0) for k in ("input_tokens", "output_tokens")}
    gone: dict = {}
    return {"moments": clean_moments(raw, slides, have, transcripts, people=people, not_offered=gone), "usage": usage,
            "not_offered": gone}


def clean_moments(raw: list, slides: list, videos: list, transcripts: dict, people: Optional[list] = None,
                  not_offered: Optional[dict] = None) -> list:
    """Claude's moments, checked: a known video and slide, the words said at those times and,
    with `people` (the user's list), someone on the list speaking (user, 2026-12-27: "I dont'
    want clips of other people speaking!"). A moment that breaks that rule is dropped whatever
    the prompt said, and counted by its reason in `not_offered`."""
    ids = {s["id"]: s for s in slides}
    by_id = {v["id"]: v for v in videos}
    entries = entries_of(people) if people is not None else None
    out = []
    for m in raw:
        vid = str(m.get("video") or "")
        if vid not in by_id or str(m.get("slide") or "") not in ids:
            continue
        try:
            a, b = float(m.get("start")), float(m.get("end"))
        except (TypeError, ValueError):
            continue
        if b - a < MOMENT_MIN:
            b = a + MOMENT_MIN
        b = min(b, a + MOMENT_MAX)
        if a < 0 or not quote_found(transcripts.get(vid) or [], str(m.get("quote") or ""), a, b):
            continue
        v = by_id[vid]
        speaker = str(m.get("speaker") or "")[:60]
        if entries is not None:
            why, speaker = who_speaks(speaker, v, entries)
            if why:
                if not_offered is not None:
                    not_offered[why] = not_offered.get(why, 0) + 1
                continue
        # said: the scene's own words, so the moment finds its scene again when the scenes change (locate)
        out.append({"video": vid, "start": round(a, 2), "end": round(b, 2), "slide": m["slide"],
                    "said": " ".join(str(ids[m["slide"]].get("spoken") or "").split())[:SAID_CHARS],
                    "speaker": speaker, "quote": str(m.get("quote") or "")[:400],
                    "why": str(m.get("why") or "")[:200], "title": v.get("title", ""), "channel": v.get("channel", ""),
                    "published": v.get("published", ""), "url": watch_url(vid, a),
                    "subs": v.get("subs"), "own": v.get("own") or ""})
    return out


SAID_CHARS = 700            # of a slide's words: what Claude is shown of it, and what a moment keeps


def _same_words(a: list, b: list) -> int:
    """How many words the two texts share in runs of three or more (or a whole short text)."""
    if not a or not b:
        return 0
    least = min(3, len(a), len(b))
    return sum(m.size for m in difflib.SequenceMatcher(None, a, b, autojunk=False).get_matching_blocks() if m.size >= least)


def scene_of(said: str, slides: list, now: str = "") -> str:
    """The id of the slide that says these words (`now`: the id it had). A scene that was split is its
    part with the most of them; a scene that was renumbered is found by its words. "" when no slide says
    them any more."""
    want = _norm(said)
    if not want:
        return now if any(s["id"] == now for s in slides) else ""
    rows = [(s["id"], _norm(str(s.get("spoken") or "")[:SAID_CHARS])) for s in slides]
    same = [i for i, w in rows if w == want]
    if same:
        return now if now in same else same[0]
    best, n, have = "", 0, set(want)
    for i, w in rows:
        if sum(x in have for x in w) < max(1, n):        # (it cannot share more words than it has of them)
            continue
        k = _same_words(want, w)
        if k > n or (k == n and k and i == now):
            best, n = i, k
    return best if n >= max(2, 0.3 * min(len(want), 40)) else ""


def locate(res: dict, slides: list, old_said: Optional[Callable] = None) -> bool:
    """Each saved moment on the scene that says its words NOW (user, 2026-12-27: "the slide number that the
    clip downloader is recommending is way off at times"). `lost`: no scene says them any more, so none is
    suggested. True when something changed.

    `old_said(slide id)`: for a list saved before 2026-12-27, what Claude was shown as that slide's words.
    They were read on the wrong clock: with an intro or a video slide before it, they are the words of
    another scene, the one the moment was picked for."""
    if not slides:
        return False
    words = {s["id"]: " ".join(str(s.get("spoken") or "").split())[:SAID_CHARS] for s in slides}
    changed = False
    for m in res.get("moments") or []:
        was = (m.get("slide"), m.get("said"), bool(m.get("lost")))
        sid = str(m.get("slide") or "")
        said = m.get("said")
        if said is None:
            said = " ".join(str((old_said(sid) if old_said else "") or words.get(sid) or "").split())[:SAID_CHARS]
        now = scene_of(said, slides, sid)
        m["slide"], m["said"], m["lost"] = now or sid, words[now] if now else said, not now
        changed = changed or was != (m["slide"], m["said"], m["lost"])
    return changed


def locate_saved(project_dir: Path, slides: list, old_said: Optional[Callable] = None) -> dict:
    """The saved result with every moment on its scene of today (saved when one moved)."""
    res = load_result(project_dir)
    if res.get("moments") and locate(res, slides, old_said):
        with _LOCK:
            if (_JOBS.get(str(Path(project_dir).resolve())) or {}).get("state") != "running":
                result_path(project_dir).write_text(json.dumps(res, indent=1), encoding="utf-8")
    return res


def watch_url(video_id: str, at: float = 0.0) -> str:
    return f"https://www.youtube.com/watch?v={video_id}" + (f"&t={int(at)}s" if at else "")


def usage_cost(u: dict) -> float:
    return round((u.get("input_tokens", 0) * PRICE_IN + u.get("output_tokens", 0) * PRICE_OUT) / 1e6, 3)


# ---------------------------------------------------------------------------
# A find job per project
# ---------------------------------------------------------------------------

_JOBS: dict = {}
_LOCK = threading.Lock()


def result_path(project_dir: Path) -> Path:
    return Path(project_dir) / "working" / "interviews" / "latest.json"


def load_result(project_dir: Path) -> dict:
    try:
        return json.loads(result_path(project_dir).read_text(encoding="utf-8"))
    except Exception:
        return {}


def job_status(project_dir: Path) -> Optional[dict]:
    with _LOCK:
        j = _JOBS.get(str(Path(project_dir).resolve()))
        return dict(j) if j else None


# A search plan from the script (user 2026-12-01: "There must be more videos that have a
# leader talking about benchmarks"): short search phrases for its main topics, so each
# person and show of the list is searched on the topic too. The topic is not searched on
# its own and the script's sources are not searched (user, 2026-12-27: "Remove both").
PLAN_SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["phrases"],
    "properties": {"phrases": {"type": "array", "items": {"type": "string"}}},
}
PLAN_PROMPT = """You plan YouTube searches for clips to cut into a narrated explainer video. From its title and narration, give:
- phrases: 3 to 6 short YouTube search phrases (2 to 4 words each) for the video's main topics, in the words experts and leaders use when they talk about them (for a video on AI benchmarks: "AI benchmarks", "AI evals", "LLM leaderboard", "SWE-bench"). Most specific and most central first."""
PER_PERSON_TOPIC = 2            # each person's or show's videos on the top topic phrase
TOTAL_CHARS = 520000            # of all transcripts sent to Claude in one call (focused on the topic)
MAX_NEW_TRANSCRIPTS = 36        # asked of YouTube in one search (saved ones are free)
_STOP = set("a an and are as at be by can do does for from how in is it its of on or our the their this to vs what when "
            "where which who why will with your you real life".split())


def topic_words(phrases: list) -> list:
    """Words to look for in a transcript: the phrases' words (benchmark, eval, leaderboard...)."""
    out = []
    for ph in phrases or []:
        for w in re.findall(r"[a-z0-9][a-z0-9\-']+", str(ph).lower()):
            w = w.rstrip("s") if len(w) > 4 else w
            if w not in _STOP and len(w) >= 3 and w not in out and w != "ai":
                out.append(w)
    return out[:16]


def search_plan(client, title: str, slides: list, topic: str = "") -> dict:
    """{phrases} from the script (one small Claude call); the typed topic first.
    Without Claude, the topic's (or title's) own words."""
    typed = [topic] if topic else []
    fallback = typed + ([" ".join(topic_words([title])[:3])] if not topic else [])
    if client is None:
        return {"phrases": [p for p in fallback if p], "usage": {}}
    narration = " ".join((s.get("spoken") or "") for s in slides)[:9000]
    try:
        msg = client.beta.messages.create(
            model=MODEL, max_tokens=2000, system=PLAN_PROMPT,
            messages=[{"role": "user", "content": f"TITLE: {title}\n\nNARRATION:\n{narration}"}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": PLAN_SCHEMA}})
        text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
        got = json.loads(text)
        u = msg.usage
        usage = {k: int(getattr(u, k, 0) or 0) for k in ("input_tokens", "output_tokens")}
    except Exception:
        return {"phrases": [p for p in fallback if p], "usage": {}}
    phrases, seen = [], set()
    for ph in typed + list(got.get("phrases") or []):
        ph = re.sub(r"\s+", " ", str(ph or "")).strip()[:60]
        if ph and ph.lower() not in seen:
            seen.add(ph.lower())
            phrases.append(ph)
    return {"phrases": phrases[:6], "usage": usage}


def focused(rows: list, words: list, limit: int) -> str:
    """The transcript's [mm:ss] lines where the topic comes up (with the lines
    around them), else its start; at most `limit` characters."""
    lines = []
    cur, t0 = [], None
    for start, _dur, text in rows:
        if t0 is None:
            t0 = start
        cur.append(text)
        if start - t0 >= LINE_SECONDS:
            lines.append((t0, " ".join(cur)))
            cur, t0 = [], None
    if cur and t0 is not None:
        lines.append((t0, " ".join(cur)))
    if words:
        pat = re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")", re.I)
        hits = [i for i, (_t, tx) in enumerate(lines) if pat.search(tx)]
    else:
        hits = []
    if not hits:
        return condensed(rows, limit)
    keep = sorted({j for i in hits for j in range(max(0, i - 2), min(len(lines), i + 3))})
    out, size, last = [], 0, None
    for i in keep:
        line = f"[{clock(lines[i][0])}] {lines[i][1]}"
        if last is not None and i != last + 1:
            line = "…\n" + line
        if size + len(line) > limit:
            break
        out.append(line)
        size += len(line) + 1
        last = i
    return "\n".join(out)


def _read_transcripts(project_dir: Path, videos: list, fetcher: Optional[Callable], say: Callable) -> int:
    """Each video's transcript into v["rows"] (saved ones first, then YouTube, gently;
    after a refusal no more are asked). Returns how many were refused."""
    cache = Path(project_dir) / "working" / "interviews" / "transcripts"
    # Other projects' saved transcripts count too (the same interviews come up again).
    others = [d for d in Path(project_dir).parent.glob("*/working/interviews/transcripts") if d != cache]
    shared = None if fetcher is not None else SHARED_CACHE      # tests bring their own transcripts
    places = [d for d in (cache, shared) if d] + others
    blocked, asked = 0, 0
    for n, v in enumerate(videos, 1):
        say(f"Reading transcripts… {n} of {len(videos)}" + (f" (YouTube is refusing; {blocked} skipped)" if blocked else ""))
        if _cached(v["id"], places) is not None:            # saved before (any project): no request
            rows = fetch_transcript(v["id"], cache, fetcher, shared=shared, others=others)
        elif blocked or asked >= MAX_NEW_TRANSCRIPTS:        # refused once (or enough asked): no more this time
            blocked += 1
            rows = []
        else:
            if asked and fetcher is None:
                time.sleep(TRANSCRIPT_PAUSE)                  # gently: a burst gets the computer blocked
            asked += 1
            try:
                rows = fetch_transcript(v["id"], cache, fetcher, shared=shared, others=others)
            except TranscriptBlocked:
                blocked, rows = 1, []
        v["rows"] = rows
        v["transcript"] = bool(rows)
    return blocked


def _pick_and_save(project_dir: Path, key: str, client, title: str, slides: list, videos: list,
                   blocked: int, info: dict, plan_usage: Optional[dict] = None, people: Optional[list] = None) -> None:
    """Claude picks from the videos that have a transcript, under the list's rule (`people`,
    else the list saved in `info`), and the result is saved."""
    transcripts = {v["id"]: v.pop("rows", []) for v in videos}
    have = sum(1 for v in videos if v.get("transcript"))
    if not have and blocked:
        raise InterviewError("YouTube is refusing transcript requests from this computer right now (too many in a "
                             "short time), and none of these videos has a saved transcript. Try again in about an hour "
                             "with 📥 Read the rest.")
    with _LOCK:
        _JOBS[key]["message"] = f"Claude is picking moments from {have} transcripts…"
    got = pick_moments(client, title=title, slides=slides, videos=videos, transcripts=transcripts,
                       focus=topic_words(info.get("phrases") or []),
                       people=people if people is not None else people_for(info))
    cost = usage_cost(got["usage"]) + usage_cost(plan_usage or {})
    # (not_offered: the moments Claude picked that the rule dropped, by reason; the page says so)
    res = {**info, "blocked": blocked, "videos": videos, "moments": got["moments"],
           "not_offered": got.get("not_offered") or {}, "cost": round(cost, 3), "made": time.time()}
    p = result_path(project_dir)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(res, indent=1), encoding="utf-8")
    with _LOCK:
        _JOBS[key] = {"state": "done", "error": "", "started": _JOBS[key]["started"],
                      "message": f"{len(got['moments'])} moments from {have} of {len(videos)} videos with transcripts."
                                 + (f" YouTube refused transcripts for {blocked} (too many requests from this computer):"
                                    " press 📥 Read the rest in about an hour for those." if blocked else "")}


def _begin(project_dir: Path, message: str) -> str:
    key = str(Path(project_dir).resolve())
    with _LOCK:
        if (_JOBS.get(key) or {}).get("state") == "running":
            raise InterviewError("Already looking for interview clips.")
        _JOBS[key] = {"state": "running", "message": message, "error": "", "started": time.time()}
    return key


def _fail(key: str, e: Exception) -> None:
    with _LOCK:
        _JOBS[key] = {"state": "error", "message": "", "error": str(e)[:300],
                      "started": (_JOBS.get(key) or {}).get("started", time.time())}


def start_find(project_dir: Path, *, search: Callable, client, title: str, slides: list,
               people: Optional[list] = None, days: int = DEFAULT_DAYS,
               fetcher: Optional[Callable] = None, topic: str = "",
               plan_client=None, channels: Optional[Callable] = None, brands: Optional[list] = None) -> dict:
    """Run a find in the background. `people` is the user's list (shows and people, see
    entries_of): only they are searched. `search(person, q, days)` returns
    [{id, title, channel, channel_id, published, seconds}] (newest interviews first).
    `plan_client` (Claude) turns the script into search phrases (the typed `topic`
    first): each entry is searched on the top phrase too. The topic is never searched
    on its own, and no other channel is (user, 2026-12-27: "Remove both").
    `channels(videos)` looks up the videos' channels ({channel id: {title, handle,
    subs, hidden}}). A show's search gives only the videos on the show's own channel;
    a person's search gives the videos on a listed show's own channel, a brand's own
    channel (`brands`) or a channel of MIN_SUBSCRIBERS+; each search then gives its
    first ones."""
    entries = entries_of([p for p in (DEFAULT_PEOPLE if people is None else people) if str(p).strip()][:8])
    if not entries:
        raise InterviewError("Name at least one person or show to search.")
    people = [e["name"] for e in entries]
    key = _begin(project_dir, "Working out what to search for…")
    days = max(7, min(365, int(days or DEFAULT_DAYS)))
    topic = re.sub(r"\s+", " ", str(topic or "")).strip()[:120]

    def say(msg):
        with _LOCK:
            _JOBS[key]["message"] = msg

    def run():
        try:
            plan = search_plan(plan_client, title, slides, topic) if (plan_client or topic) else \
                {"phrases": [], "usage": {}}
            phrases = plan["phrases"]
            groups = []                     # each search: the entry it is for, its videos, how many it gives

            def add(entry, found, limit, **extra):
                groups.append((entry, [{**v, "person": entry["name"], **extra} for v in (found or []) if v.get("id")], limit))
            # Only the list is searched: each entry on the topic first, then each entry's other interviews.
            if phrases:
                for e in entries:
                    say(f"Searching YouTube for {e['name']} on {phrases[0]}…")
                    add(e, search(e["name"], f"{e['name']} {phrases[0]}", days), PER_PERSON_TOPIC, why=phrases[0])
            for e in entries:
                say(f"Searching YouTube for {e['name']}…")
                add(e, search(e["name"], e["q"], days), PER_PERSON)
            # Which videos count: every channel found is looked up once, before any transcript is read.
            firsts = {}
            for _e, g, _limit in groups:
                for v in g:
                    firsts.setdefault(v["id"], v)
            info = None
            if channels is not None and firsts:
                say(f"Checking the channels of {len(firsts)} videos…")
                try:
                    info = channels(list(firsts.values())) or {}
                except Exception as e:  # noqa: BLE001 - without the check nothing is offered
                    raise InterviewError("Could not look up the channels on YouTube, so no clips are offered (a show "
                                         "counts only on its own channel, and a person's interviews only on a brand's "
                                         "own channel or one with 1M+ subscribers): " + str(e)[:160])
            small = {}                      # video id -> why its channel does not pass for a person (2026-12-07)
            for vid, v in firsts.items():
                why = channel_verdict(v, info, brands or []) if info is not None else ""
                if not note_show(v, entries, info) and why:
                    small[vid] = why
            # A show's search gives only the show's own channel ("All-In Podcast" also returns other channels:
            # those are not the show). A person's search gives the channels that pass. Each search gives its first.
            videos, seen, passed = [], set(), set()
            for e, g, limit in groups:
                ok = [x for x in g if firsts[x["id"]].get("show") or (e["kind"] == "person" and x["id"] not in small)]
                passed.update(x["id"] for x in ok)
                for v in ok[:limit]:
                    if v["id"] not in seen:
                        seen.add(v["id"])
                        f = firsts[v["id"]]
                        videos.append({**v, **{k: f[k] for k in ("channel_id", "channel", "subs", "own", "show") if k in f}})
            left_out = []
            for vid, v in firsts.items():
                if vid in passed:
                    continue
                by = [e for e, g, _limit in groups if any(x["id"] == vid for x in g)]
                if any(e["kind"] == "person" for e in by):
                    left_out.append(_left_row(v, small[vid]))
                else:
                    left_out.append({**_left_row(v, f"not {by[0]['show']}'s own channel"), "rule": "show"})
            if not videos and left_out:
                raise InterviewError(f"YouTube found {_plural(len(firsts), 'video', 'videos')}, but none can be offered. "
                                     + " ".join(not_offered_lines({"left_out": left_out}))
                                     + " Search further back, or add a person or a show to your list.")
            if not videos:
                raise InterviewError("YouTube found no recent videos for the people and shows on your list.")
            blocked = _read_transcripts(project_dir, videos, fetcher, say)
            _pick_and_save(project_dir, key, client, title, slides, videos, blocked,
                           {"people": people, "topic": topic, "phrases": phrases, "days": days,
                            "defaults_seen": list(DEFAULT_PEOPLE), "left_out": left_out[:80],
                            **({"vetted": VETTED} if channels is not None else {})},
                           plan.get("usage"), people=people)
        except Exception as e:  # noqa: BLE001 - shown in the tab
            _fail(key, e)

    threading.Thread(target=run, name="interview-find", daemon=True).start()
    return job_status(project_dir) or {}


def start_more(project_dir: Path, *, client, title: str, slides: list, fetcher: Optional[Callable] = None,
               channels: Optional[Callable] = None, brands: Optional[list] = None) -> dict:
    """📥 Read the rest: the last search's videos whose transcripts YouTube refused
    are read now (saved ones are free), and Claude picks again from all of them,
    under the list's rule. A search saved under an older rule is checked first
    (recheck): the videos that do not count for the list are not read."""
    last = load_result(project_dir)
    if not last.get("videos"):
        raise InterviewError("Search first.")
    key = _begin(project_dir, "Reading the rest of the transcripts…")

    def say(msg):
        with _LOCK:
            _JOBS[key]["message"] = msg

    def run():
        try:
            res = {**last, "videos": [dict(v) for v in last.get("videos") or []]}
            checked = last.get("vetted") is not None            # the channel rule (2026-12-07) was applied
            if last.get("vetted") != VETTED:
                found = None
                if channels is not None and not checked:
                    say(f"Checking the channels of {len(res['videos'])} videos…")
                    try:
                        found = channels(res["videos"]) or {}
                    except Exception as e:  # noqa: BLE001 - without the check nothing is offered
                        raise InterviewError("Could not look up the channels on YouTube, so no clips are offered (a "
                                             "show counts only on its own channel, and a person's interviews only on a "
                                             "brand's own channel or one with 1M+ subscribers): " + str(e)[:160])
                    checked = True
                res = recheck(res, found, brands)
                if not res["videos"]:
                    raise InterviewError("None of the last search's videos can be offered under your list. "
                                         + " ".join(not_offered_lines({"left_out": res.get("left_out")}))
                                         + " Search again.")
            videos = res["videos"]
            info = {k: res.get(k) for k in ("people", "topic", "phrases", "days", "defaults_seen", "left_out") if k in res}
            if checked:
                info["vetted"] = VETTED
            blocked = _read_transcripts(project_dir, videos, fetcher, say)
            _pick_and_save(project_dir, key, client, title, slides, videos, blocked, info, people=people_for(last))
        except Exception as e:  # noqa: BLE001
            _fail(key, e)

    threading.Thread(target=run, name="interview-more", daemon=True).start()
    return job_status(project_dir) or {}
