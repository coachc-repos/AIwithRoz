"""Channel performance leans for ideas, titles and scripts (user, 2026-12-02):
"Update the episode idea generator and the script pipeline so every idea is
distinctive, provocative and backed by what has actually performed on the AI with
Roz channel ... Treat these as leans, not proof, and keep all weights and thresholds
in one editable config file."

The config is agent_instructions/channel_performance.toml. This module reads it and
gives the app:
- ideas_block(mode), IDEA_FIELDS: what the idea writers are told and must return;
- title_rules(), title_problems(), script_rules(), cold_open_words(): the rules for
  every title writer and script writer;
- the scoring call's prompt and schema, and apply_scores(): five scores 0-5
  (tension, distinctiveness, substance, searchability, verifiability), the cutoff,
  and "unverified" ideas (they never go to scripting);
- feedback_run(): the Studio exports read, per-video measures, the weights nudged
  toward what is winning (written into the file's LEARNED WEIGHTS block), and
  videos flagged whose angle was not distinct enough.
"""
from __future__ import annotations

import copy
import csv
import glob
import json
import logging
import math
import os
import re
import time
from typing import Callable, Optional

logger = logging.getLogger(__name__)

_HERE = os.path.dirname(os.path.abspath(__file__))
DEFAULT_PATH = os.path.normpath(os.path.join(_HERE, "..", "..", "agent_instructions", "channel_performance.toml"))
DIMENSIONS = ("tension", "distinctiveness", "substance", "searchability", "verifiability")
WPM = 175                       # the voice's pace (linedrive_azure.speaking_pace.HEYGEN_WPM)
LEARNED_BEGIN = "# ---- LEARNED WEIGHTS"
LEARNED_END = "# ---- END LEARNED WEIGHTS ----"

# Used when the file is missing or cannot be read, so ideas still come back.
DEFAULTS: dict = {
    "source": {"summary": "YouTube Studio, June 5 to Dec 1, 2026: 29 videos, 5,046 views, 63,722 impressions, 2.4% CTR",
               "average_views": 174},
    "traffic": [],
    "lessons": {"items": []},
    "scoring": {"enabled": True, "effort": "medium", "cutoff": 60, "min_tension": 3, "min_distinctiveness": 3,
                "min_verifiability": 3, "same_take_reject": 5, "search_ideas": 20, "search_results": 5,
                "sort_by_score": True, "show_best_if_none_pass": 3,
                "weights": {"tension": 0.25, "distinctiveness": 0.25, "substance": 0.2, "searchability": 0.15,
                            "verifiability": 0.15}},
    "tension": {"what": "A named person, company or number set against a belief viewers hold.", "low": ""},
    "distinctiveness": {"what": "Roz takes a side nobody on the first page of YouTube results has.", "signature": "",
                        "low": ""},
    "substance": {"what": "A specific report, number, test or demo the video walks through.", "low": ""},
    "searchability": {"what": "The title contains an exact phrase people type.", "low": ""},
    "verifiability": {"what": "Every claim has a real, linked, checkable source.", "low": ""},
    "truth": {"payoff_seconds": 60, "rules": []},
    "titles": {"rule": "Put the claim, the conflict or the surprising number in the title.", "options": 2,
               "thumbnail_max_words": 4,
               "banned_phrases": ["Explained", "Myths vs Facts", "Myth vs Fact", "What Is the Difference",
                                  "What's the Difference", "Step-by-Step", "Beginner's Guide", "Beginners Guide",
                                  "Complete Guide"],
               "banned_why": "", "format_words": ["Explainer", "Tutorial", "Scorecard"], "tutorial_rule": ""},
    "script": {"cold_open_seconds": 10, "rules": [], "recurring": []},
    "formats": {"report_breakdown_share": 0.5, "tutorial_share_max": 0.2, "skills_series_max": 0, "report_examples": []},
    "feedback": {"enabled": True, "data_dir": "/workspace/yt-research/data",
                 "videos_globs": ["roz_studio_videos_180d_*.csv", "roz_studio_videos_*.csv"],
                 "browse_globs": ["roz_browse_impressions_180d_*.csv"], "min_videos": 8, "min_impressions": 100,
                 "step": 0.5, "max_change": 0.05, "flag_suggested_share": 0.7, "flag_ctr": 1.5,
                 "winning": {"ctr": 0.3, "views_per_impression": 0.2, "browse_share": 0.3, "subs_per_100_views": 0.2}},
}

_cache: dict = {"key": None, "cfg": None}


def path() -> str:
    return os.environ.get("SCRIPTCRAFT_CHANNEL_PERFORMANCE_FILE") or DEFAULT_PATH


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (over or {}).items():
        out[k] = _merge(out[k], v) if isinstance(v, dict) and isinstance(out.get(k), dict) else v
    return out


def load() -> dict:
    """The config (the file over DEFAULTS), read again whenever the file changes."""
    p = path()
    try:
        key = (p, os.path.getmtime(p), os.path.getsize(p))
    except OSError:
        key = (p, None, None)
    if _cache["key"] == key and _cache["cfg"] is not None:
        return _cache["cfg"]
    cfg = copy.deepcopy(DEFAULTS)
    if key[1] is not None:
        try:
            import tomllib
            with open(p, "rb") as f:
                cfg = _merge(DEFAULTS, tomllib.load(f))
        except Exception as e:  # noqa: BLE001 - a typo in the file must not stop the ideas
            logger.warning(f"⚠️ {os.path.basename(p)} could not be read ({e}); using the built-in leans")
    _cache.update(key=key, cfg=cfg)
    return cfg


def _num(v, default: float) -> float:
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def base_weights(cfg: Optional[dict] = None) -> dict:
    s = (cfg or load())["scoring"]
    w = {d: max(0.0, _num((s.get("weights") or {}).get(d), DEFAULTS["scoring"]["weights"][d])) for d in DIMENSIONS}
    total = sum(w.values()) or 1.0
    return {d: v / total for d, v in w.items()}


def weights(cfg: Optional[dict] = None) -> dict:
    """The weights in use: the feedback loop's learned weights when it has written
    them (and is on), otherwise the base weights."""
    c = cfg or load()
    learned = (c["scoring"].get("learned") or {})
    if (c.get("feedback") or {}).get("enabled", True) and all(d in learned for d in DIMENSIONS):
        w = {d: max(0.0, _num(learned[d], 0.0)) for d in DIMENSIONS}
        total = sum(w.values())
        if total > 0:
            return {d: v / total for d, v in w.items()}
    return base_weights(c)


def _clamp(v, lo: int = 0, hi: int = 5) -> int:
    try:
        return min(hi, max(lo, int(round(float(v)))))
    except (TypeError, ValueError):
        return lo


def total_score(scores: dict, cfg: Optional[dict] = None) -> int:
    """0-100 from the five 0-5 scores and the weights."""
    w = weights(cfg)
    return int(100 * sum(w[d] * _clamp(scores.get(d)) / 5 for d in DIMENSIONS) + 0.5 + 1e-9)


def cold_open_words(cfg: Optional[dict] = None) -> int:
    """How many spoken words fit in the cold open (cold_open_seconds at the voice's pace)."""
    secs = _num((cfg or load())["script"].get("cold_open_seconds"), 10)
    return max(8, int(secs * WPM / 60))


# ---- titles ---------------------------------------------------------------

def _norm(s: str) -> str:
    s = re.sub(r"[-‐‑–—_/]+", " ", str(s or "").lower()).replace("’", "'")
    return " " + re.sub(r"[^a-z0-9' ]+", " ", s).strip() + " "


def title_problems(title: str, cfg: Optional[dict] = None) -> list:
    """What a title breaks: ['uses "Explained"', 'names the format "Tutorial"']."""
    t = (cfg or load())["titles"]
    text = re.sub(r"\s+", " ", _norm(title))
    out = []
    for p in t.get("banned_phrases") or []:
        if re.sub(r"\s+", " ", _norm(p)) in text:
            out.append(f'uses "{p}"')
    for w in t.get("format_words") or []:
        if re.search(r"\b" + re.escape(str(w).lower()) + r"s?\b", text):
            out.append(f'names the format "{w}"')
    return out


def _bullets(items) -> str:
    return "\n".join(f"- {x}" for x in items or [] if str(x).strip())


def data_lines(cfg: Optional[dict] = None) -> str:
    """The Studio data as prompt lines: the summary, traffic sources and the lessons."""
    c = cfg or load()
    lines = [f"{c['source'].get('summary')}. These are leans, not proof."]
    traffic = [t for t in c.get("traffic") or [] if isinstance(t, dict)]
    if traffic:
        lines.append("Impressions by source: " + "; ".join(
            f"{t.get('source')} {int(_num(t.get('impressions'), 0)):,} ({_num(t.get('ctr'), 0):g}% CTR)" for t in traffic)
            + ". Browse (the home feed) is what scales the best videos.")
    lines += [str(x) for x in (c.get("lessons") or {}).get("items") or []]
    return "\n".join(f"- {x}" for x in lines)


def title_rules(cfg: Optional[dict] = None) -> str:
    """The title rules for any title writer, from the config."""
    c = cfg or load()
    t = c["titles"]
    banned = ", ".join(f'"{p}"' for p in t.get("banned_phrases") or [])
    fmt = ", ".join(str(w).lower() for w in t.get("format_words") or [])
    lines = [f"CHANNEL TITLE RULES (from {c['source'].get('summary')}; leans, not proof):",
             f"- {t.get('rule')} A named person, company or number plus a claim someone could argue with won the home "
             "feed (\"Musk Will Win the AI Race - Here is Why\": 5.9% browse CTR, the top video).",
             "- Pair the claim with a searchable noun people type: the model, the report, the tool or the person."]
    if banned:
        lines.append(f"- Never use these in a title: {banned}. {t.get('banned_why') or ''}".rstrip())
    if fmt:
        lines.append(f"- Keep the format name ({fmt}) in the description, not in the title.")
    if t.get("tutorial_rule"):
        lines.append(f"- {t['tutorial_rule']}")
    lines.append("- Promise only what the video pays off in its first minute: no exaggeration it cannot back up.")
    lines.append("- Do not reuse an ending a recent title already used. \"Here is Why\" is one of those endings. "
                 "The browse winner \"Musk Will Win the AI Race - Here is Why\" is history, not a pattern to copy.")
    return "\n".join(lines)


def title_guidance() -> str:
    """Advisory packaging. Not a title rule: title_problems() and the scorer do not enforce it.

    Christian chooses the title. Do not drop, reject, or sharpen an idea for these.
    """
    return (
        "TITLE GUIDANCE (advisory only. Christian chooses the title himself. "
        "Do not drop, reject, sharpen, or block an idea because of this guidance): "
        "prefer a specific product, event, person, or genre over a category; "
        "keep a title under about 60 characters; a thumbnail has at most two labeled items. "
        "A repeated title ending (such as \"Here is Why\" against a recent title) is advisory only. "
        "Do not replace the title the user chose."
    )


# Verbatim pre-final check from the 2026-12-10 script comparison. Do not paraphrase.
DRAFT_SCORE_CHECKLIST = """SCORE THE DRAFT (pass = 10 of 12, and items 1, 2, 9, and 13 must pass)
1. [ ] A paradox or contradiction with a real number or name in the first 2 sentences.
2. [ ] A person or "you" scene, or a primary-source clip, starts before 0:20 (about word 55).
3. [ ] The one question the video answers is spoken by 0:30.
4. [ ] Zero route announcements; at most 1 meta signpost total.
5. [ ] At least 1 scene with a person per 2 minutes of runtime.
6. [ ] An interrupt ([VOICE 2], [CLIP], [TWIST]) at least every 60 seconds (count them: runtime in minutes minus 1, or more).
7. [ ] One open loop planted in the first 60 seconds and paid off by name later.
8. [ ] Exactly one counter-case section, at 60-70% of runtime; at most one other caveat.
9. [ ] Every number, date and quote has [SRC: ...] and has been date-checked against today's date.
10. [ ] The story's ending says where it lands in one sentence, specific and falsifiable, in the Host's own first-person words, and is never called a verdict (predictions: confidence level plus check-back date).
11. [ ] The ending is a callback plus a pick-a-side question; no boilerplate outro; total outro of 15 seconds or less.
12. [ ] No slogan or motif used more than 3 times; no reassurance line that undercuts the thesis.
13. [ ] The script is one story, not a list of topics. The ending is a callback that returns to the hook. No boilerplate outro.
Report the score and fix every failed item before handing off."""

# Spoken outro that 5 of 6 videos repeated. Writers must not generate it.
BOILERPLATE_OUTRO = (
    "If this helped you make sense of where AI is actually going, do two things. "
    "Hit subscribe so you don't miss the next episode and drop your questions in the comments. "
    "We'll see you next time."
)


# The creator, 2026-12-11: "the density of content within the 10 minutes of the video has gone down. It
# seems to repeat itself. There isn't new information or specific information in there to make it meatier.
# These scripts need to be much meatier, less repetitive, has a lot to be absorbed, and just be denser".
DENSITY_RULES = (
    "DENSITY (the creator, 2026-12-11: the scripts repeat themselves and are thin; they must be meatier, "
    "with a lot to take in). A viewer learns something new in every paragraph.\n"
    "- NEW IN EVERY PARAGRAPH: each Host paragraph gives at least one specific the viewer has not heard yet "
    "in this video: a number with its unit, a name, a date, what a person or company did, how a thing works "
    "step by step, a price, a rule's exact wording, an example with its details. A paragraph with no new "
    "specific is cut or replaced.\n"
    "- EACH SECTION carries at least four new specifics, one explanation of HOW or WHY it works (the "
    "mechanism, not only the result), and one consequence with a figure or a named party. Two sections never "
    "rest on the same fact.\n"
    "- SAY IT ONCE. A fact, a figure, a claim and an example are each said one time. The thesis is said in "
    "full once near the start and once at the end of the story, in different words. No recap of an earlier section, "
    "no \"as I said\", no \"remember\", no closing line that says the section's point again, no sentence "
    "that says the same thing as the one before it in other words. A callback names the thing in a few "
    "words and adds what is new about it.\n"
    "- NO FILLER SENTENCES: cut a sentence that only says a thing matters, is big, is interesting, or is "
    "coming next. Cut a question whose answer the viewer already heard. Say the fact that shows it.\n"
    "- GO DEEPER, NOT WIDER AND NOT AGAIN. When the material runs short, do not stretch it and do not say "
    "it again. Add depth on the same story: how the thing works inside, the history that led here with "
    "dates, the money (who pays, how much, to whom), the people and what each one did or said, the rule or "
    "law and its exact terms, the nearest earlier case and how it ended, the strongest evidence against "
    "Roz's view, and what happens next with a date.\n"
    "- USE THE RESEARCH. When the request has a RESEARCH FACT SHEET, it is the meat of the script: use at "
    "least two thirds of its facts, spread over all the sections, each one once, with its source. A fact "
    "that is not on the sheet, in the brief, or common knowledge is not stated as fact.\n"
    "- A motif or a slogan is used at most twice in the whole script.\n"
    "- DENSITY CHECK before the script is final (fix, then do not print it in Host lines): for each "
    "section, list its new specifics; a section with fewer than four gets more from the research or is "
    "merged into its neighbour's story. Then read the spoken lines once for anything said twice and cut "
    "the second one."
)


# The creator, 2026-12-11, on a script about the CIA briefing five AI labs: it "buried the lead way in the
# video where it affects the other labs from competing and those of us from investing. too much of the video
# (especially up front) is devoted to saying that there is no public rules for which labs are chosen which I
# think misses the point ... the script are picking the wrong point to focus on and not the ones that are
# most consequential".
POINT_RULES = (
    "THE POINT IS THE BIGGEST CONSEQUENCE (the creator, 2026-12-11: a script \"buried the lead\", spent its "
    "opening on a side point, and scripts were \"picking the wrong point to focus on and not the ones that are "
    "most consequential\"). This rule decides WHAT the video is about. Every other rule decides how it is told.\n"
    "- PICK THE POINT BEFORE YOU WRITE. List at least four different points this story could be about. For "
    "each one answer: who is affected beyond the people in the story, how many of them, what they gain or lose "
    "(money, an investment, a job, a company's ability to compete, a price, safety, access, time), how large "
    "it is, and how hard it is to undo. The point is the one with the largest real effect on the people the "
    "viewer is or cares about. On this channel that is most often who wins and who loses the competition, "
    "where the money goes, and what changes for the viewer's job, bills, investments or choices.\n"
    "- A PROCESS POINT IS NOT THE POINT. \"No rule was published\", \"nobody knows the criteria\", \"it is not "
    "transparent\", \"the sources are unnamed\", \"the company did not comment\", \"questions remain\" and "
    "\"they must disclose more\" are supporting facts. Each one gets one short paragraph at the place where it "
    "explains the consequence. A process point is never the hook, the question, the thesis, the first "
    "section's position or the ending.\n"
    "- THE TEST. Say the point as: \"Because of X, [a named group] now gains, loses, can or cannot Y.\" A point "
    "that cannot name the group and what changes for it is not the point. Then ask \"so what?\" of it. When the "
    "answer is bigger than the point, the answer is the point. Wrong: \"The C I A published no rule for which "
    "labs it briefs.\" Right: \"Five labs now get C I A intelligence on China, so every other lab competes "
    "without it, and money put into those labs is a worse bet.\"\n"
    "- LEAD WITH IT. The point is inside the hook, and it is the position the first section states. The group "
    "that pays or gains (competitors, investors, customers, workers, the viewer) is named in the first 60 "
    "seconds with what changes for it. The consequence is never saved for a late section.\n"
    "- GIVE IT THE ROOM. At least half of the spoken words are about the consequence: who gains, who loses, "
    "how it happens step by step, how much, the nearest earlier case, and what those people can do now. Every "
    "section moves the point forward with a new consequence or a new part of how it works. What is unknown or "
    "unconfirmed about the story is said once, in one short passage of about 60 spoken words, and is never a "
    "section of its own.\n"
    "- THE BRIEF. Test the brief's claim, take and edge the same way. When the brief's claim is a process point "
    "and the story has a larger consequence, keep the brief's subject and facts, lead with the consequence, and "
    "use the brief's claim as support. A line the producer typed as THE POINT or MAIN POINT wins over this "
    "choice. In a tutorial the point is the result the viewer gets.\n"
    "- REPORT IT (typed, never spoken). On a full script the DRAFT SCORE section starts with two lines: "
    "\"POINT: <the point in one sentence>\" and \"POINTS NOT CHOSEN: <each other point in a few words, and why "
    "it is smaller>\"."
)


# ---- a primer for a beginner -------------------------------------------------
# The creator, 2026-12-16, of a script made from "a primer for family members who do not understand AI and
# may fear it, Christmas themed": "The script is terrible. My intent was ... a script that is good for teaching
# AI to family members, like my mother or my father ... really good explanations of AI for those who just don't
# understand it." The pipeline had made a news piece: survey percentages, layoff counts, an F T C settlement,
# and "five sourced sentences", and it never said what AI is. The channel's news rules (the point is the
# biggest consequence, pack in facts, open on a number) are wrong for this kind of video, so these rules
# replace them when the request is a primer.
PRIMER_MARK = "PRIMER FOR A BEGINNER"
_PRIMER_ASK = re.compile(
    r"\bprimer\b|\b(?:ai|a\.i\.|artificial intelligence|chatgpt)\s+101\b|\bfor (?:total |complete |absolute )?beginners?\b"
    r"|\bfrom (?:zero|scratch)\b"
    r"|\b(?:explain|explains|explaining|teach|teaches|teaching|introduce|introducing)\b[^.\n]{0,80}\b(?:to|for)\b[^.\n]{0,40}"
    r"\b(?:my|your|a|an|the|our)?\s*(?:mom|mum|mother|dad|father|parents?|grand(?:ma|pa|mother|father|parents?)|family|relatives?|"
    r"in-?laws?|aunt|uncle|kids?|children|friends?|beginners?|someone|people|anyone)\b"
    r"|\b(?:do(?:es)?n[\u2019']?t|do(?:es)? not|never)\s+(?:really\s+)?(?:understand|get|know|used?)\b[^.\n]{0,30}\b(?:ai|a\.i\.|it|chatgpt)\b"
    r"|\b(?:afraid|scared|fearful|nervous|worried|skeptical|suspicious)\s+(?:of|about)\s+(?:ai|a\.i\.|artificial intelligence|it|chatgpt)\b"
    r"|\bwhat (?:is|are) (?:ai|a\.i\.|artificial intelligence)\b",
    re.I)


_FORMAT_LINE = re.compile(r"(?im)^(?:episode format|format|kind)\s*:\s*(.+)$")
# A verdict piece. These words in the format name win over a primer keyword in the brief.
_PROVOCATIVE_FMT = re.compile(
    r"power play|the report says otherwise|report says otherwise|follow the money|"
    r"\bverdict\b|\bopinion\b|news reaction|\bnews\b|\bteardown\b",
    re.I,
)
# Step-by-step work, where a careful hedge is still allowed.
_CAREFUL_FMT = re.compile(
    r"\b(?:tutorial|how-?to|explainer|step-?by-step|primer|fix|walkthrough|breakdown)\b",
    re.I,
)


def declared_format(*texts, format: str = "") -> str:
    """The episode format, from an explicit value or an 'Episode format:' line in the brief."""
    named = " ".join(str(format or "").split())
    if named and named.lower() not in ("auto", "pro"):
        return named
    blob = "\n".join(str(t or "") for t in texts)
    match = _FORMAT_LINE.search(blob)
    return " ".join(match.group(1).split()) if match else ""


def is_provocative_format(fmt: str) -> bool:
    """Power Play, The Report Says Otherwise, Follow the Money, and other verdict pieces."""
    name = str(fmt or "").strip()
    if not name:
        return False
    if _CAREFUL_FMT.search(name) and not _PROVOCATIVE_FMT.search(name):
        return False
    return bool(_PROVOCATIVE_FMT.search(name))


def is_careful_format(fmt: str) -> bool:
    """A tutorial, explainer, fix, or step-by-step breakdown. Hedging is allowed here."""
    name = str(fmt or "").strip()
    return bool(name) and bool(_CAREFUL_FMT.search(name)) and not _PROVOCATIVE_FMT.search(name)


def wants_primer(*texts, format: str = "") -> bool:
    """Is this a request for a primer: a video that teaches the subject to someone who does not know it
    (and may fear it)? True for the marker a brief carries, and for a request in the producer's own words
    ("teach AI to my mother", "a primer for family who do not understand AI", "AI 101", "for beginners").

    A declared provocative format wins. A Power Play is not a primer because the brief also says
    "explain this to people"."""
    if is_provocative_format(declared_format(*texts, format=format)):
        return False
    text = "\n".join(str(t or "") for t in texts)
    return bool(text.strip()) and (PRIMER_MARK.lower() in text.lower() or bool(_PRIMER_ASK.search(text)))


NO_HEDGE_RULE = (
    "NO HEDGING ON A PROVOCATIVE TAKE. When the episode format is Power Play, The Report Says Otherwise, "
    "Follow the Money, or any opinion or verdict piece: do not hedge. Cut lines shaped like \"I think X, "
    "because Y\". State the verdict flatly. Never tell viewers to \"give them the benefit of the doubt\" as a "
    "statement, and do not say \"let's give them the benefit of the doubt\" or \"to be fair to them\". Ask it "
    "as a rhetorical question, then reject it. Examples: \"Should we give them the benefit of the doubt? No. "
    "The trust is already broken.\" \"Should we give Anthropic the benefit of the doubt and say no live session "
    "ever took all 136? It doesn't matter. They built code that could take it, and they hid it.\" Every factual "
    "claim still needs a source. Opinions are stated as verdicts. Careful hedging stays only for step-by-step "
    "breakdowns, tutorials, fixes, and basic explainers."
)

_HEDGE_PATTERNS = (
    ("I think", re.compile(r"\bI think\b", re.I)),
    ("I believe", re.compile(r"\bI believe\b", re.I)),
    ("in my opinion", re.compile(r"\bin my opinion\b", re.I)),
    ("arguably", re.compile(r"\barguably\b", re.I)),
    ("it seems", re.compile(r"\bit seems\b", re.I)),
    ("might be", re.compile(r"\bmight be\b", re.I)),
    ("could be argued", re.compile(r"\bcould be argued\b", re.I)),
    ("I think, because", re.compile(r"\bI (?:think|believe)\b[^.\n]{0,160}\bbecause\b", re.I)),
    ("benefit of the doubt", re.compile(
        r"\bgive\b(?:\s+\w+){0,8}\s+the benefit of the doubt\b"
        r"|\blet['’]?s give\b[^.\n]{0,60}\bthe benefit of the doubt\b",
        re.I)),
    ("to be fair", re.compile(r"\bto be fair to\b", re.I)),
)

# A rhetorical question that names the doubt, followed by a rejection, is the allowed form.
_BENEFIT_QUESTION = re.compile(
    r"(?i)^should we\b[^?\n]{0,240}\b(?:the benefit of the doubt|to be fair to)\b[^?\n]*\?\s*$"
)
_BENEFIT_REJECT = re.compile(r"(?i)^(?:no\b|it doesn['’]?t matter\b|it does not matter\b)")


def _benefit_question_rejected(line: str, nxt: str) -> bool:
    """True when this line asks the doubt as a question and the next line rejects it."""
    return bool(_BENEFIT_QUESTION.match(line.strip()) and _BENEFIT_REJECT.match(nxt.strip()))


def hedge_flags(script: str, format: str = "", brief: str = "") -> list:
    """Hedge lines in the spoken script of a provocative take.

    Empty when the format is a tutorial, explainer, fix, or anything that is not
    a verdict piece. Each hit is {"pattern", "text"}.
    """
    fmt = declared_format(brief, script, format=format)
    if not is_provocative_format(fmt):
        return []
    body = re.sub(r"\[PRODUCTION\s+BEGIN\].*?\[PRODUCTION\s+END\]", " ", script or "", flags=re.I | re.S)
    sentences = [" ".join(s.split()) for s in re.split(r"(?<=[.!?])\s+|\n+", body)]
    sentences = [s for s in sentences if s]
    hits = []
    for index, line in enumerate(sentences):
        if len(line.split()) < 3:
            continue
        nxt = sentences[index + 1] if index + 1 < len(sentences) else ""
        if _benefit_question_rejected(line, nxt):
            continue
        for name, rx in _HEDGE_PATTERNS:
            if rx.search(line):
                hits.append({"pattern": name, "text": line[:180]})
                break
    return hits


PRIMER_RULES = (
    PRIMER_MARK + " (the creator, 2026-12-16: \"really good explanations of AI for those who just don't understand "
    "it\"; a primer came back as a news report full of survey numbers and never said what AI is). This video "
    "teaches the subject to ONE person who does not know it and may be afraid of it. When the request is a "
    "primer, these rules REPLACE the channel's news rules: do not pick \"the biggest consequence\", do not name "
    "winners and losers, do not build to a verdict, do not open on a statistic, and do not pack in facts.\n"
    "- THE VIEWER AND THE LEARNER. The viewer wants to explain this to someone they love. The learner is that "
    "person: name them once and keep them (a mother of seventy who has never opened a chat app, a father who "
    "thinks it is a robot). They are smart and they know nothing about this subject. Never talk down to them, "
    "and never make a joke at their cost.\n"
    "- ONE QUESTION PER SECTION, IN THE ORDER A BEGINNER NEEDS IT. Each section answers a question the learner "
    "really asks, in their words, and the heading is that question. Start with what the thing IS before anything "
    "about what it does to the world. For AI the usual order is: What is it? Is it alive, does it think? Where "
    "does it get its answers? Why is it sometimes wrong? Is it listening to me, and what does it know about me? "
    "Is that voice or picture real? Will it take a job in our family? How do I try it safely? Use the questions "
    "this learner would ask; five to seven of them.\n"
    "- EVERY SECTION HAS THE SAME FOUR PARTS. (1) The answer in plain words first: one or two sentences the "
    "viewer can say at the table tonight, with no term that is not explained in the same sentence. (2) ONE "
    "everyday example from the learner's own life that works the same way and that they already trust or use: "
    "the phone that suggests the next word of a text, the email that sorts junk mail, the map that picks a "
    "route, the bank that calls about a strange charge. Show it step by step. It is a real thing that works "
    "the same way, never a poetic comparison. (3) What is true in the fear and what is not: say the real risk "
    "plainly, then its real size, then what a person does about it. (4) One small thing to try together, with "
    "the exact words to type or say.\n"
    "- THE EXPLANATION IS THE CONTENT. At least two thirds of the spoken words explain how the thing works or "
    "show the example. A number is spoken only when it changes what the learner should do, and at most one in a "
    "section. No survey percentages, layoff counts, lawsuits, settlements, market shares, company rankings or "
    "quotes from executives. Name a product only when the learner will see that name on their own phone.\n"
    "- THE OCCASION IS THE SETTING, NOT A COAT OF PAINT. When the request names an occasion (Christmas, "
    "Thanksgiving, a birthday, a visit home), the whole video happens there: the hook opens on a real moment at "
    "that occasion, each example uses what is in the room (the new tablet under the tree, the smart speaker "
    "someone was given, the family group text, the recipe, the photo of the grandchildren), and the ending "
    "returns to that moment. Do not add jokes about the season, and do not mention it only in the first and "
    "last lines.\n"
    "- THE HOOK. It opens on the learner's own question or a real moment (\"My mother asked me if the computer "
    "is alive.\"), and it ends on the question the video answers. It has no statistic. It does not promise what "
    "the viewer will learn or have by the end.\n"
    "- THE ENDING. Go back to the learner and the moment in the hook, and give three things to try together "
    "before the visit is over, in order of how easy they are. No verdict, no warning to end on, no list of "
    "what was covered.\n"
    "- STILL TRUE. Every statement about how the thing works is correct today. Where experts do not agree, or "
    "nobody knows, say that in one plain sentence. Sources stay in the typed notes, never in the Host lines, "
    "except one that the learner should look at."
)


PLAIN_PRIMER_CLOSE = (
    "Nothing comes before the hook (no intro, logo or \"welcome back\"). Marks such as [SRC], [CLIP], [VOICE 2] and "
    "[TWIST] are typed, never spoken. " + '')


# 🎭 Cartoon / dialog style (the creator, 2026-12-17: "give that as a script generation option e.g. cartoon / dialog
# style", for a video whose every scene is a cartoon with "dialog from the script"). One voice still reads the whole
# script, so a character's words are quoted INSIDE the Host's lines; the cartoon puts them in that character's
# speech bubble. The [CAST: ...] line is how the explainer learns who the people are (explainer_toons.cast).
DIALOG_MARK = "CARTOON DIALOG STYLE"
DIALOG_RULES = (
    DIALOG_MARK + " (the creator chose this for the video; where it differs from the usual format, it wins)\n"
    "The video is a cartoon: a small cast of people talk the subject through, and a narrator tells the story around "
    "them. Write the script as that story.\n"
    "- THE CAST: two to four people, each a role a viewer knows at once (Mom, Dad, a kid with a first name, Grandpa, "
    "a new hire, a shop owner), never a real, named person. Each has one thing they want or fear about the subject. "
    "Right after the hook, on a line of its own, write the cast in square brackets, exactly in this form: "
    "[CAST: Mom (woman), Dad (man), Sam (boy), Grandpa (man)]. That line is never spoken.\n"
    "- ONE VOICE: every spoken line is still a Host: line, and one narrator reads all of it. A character's words go "
    "INSIDE the Host line in double quotes, with who says it right before or right after the quote: Host: Mom puts her "
    "phone down. \"Is this thing alive?\" she asks. Never write Mom: or Sam: as a speaker label.\n"
    "- THE LINES: a quoted line is how a person talks, at most 15 words. Four to eight quoted lines in a chapter. One "
    "person asks what the viewer would ask, in the viewer's own words; another answers, tries it, or gets it wrong and is "
    "put right. After two or three lines back and forth the narrator steps in and says the point plainly, in one or two "
    "sentences.\n"
    "- THE PLACE: each chapter happens in one place, named in its first sentence, and it is one of these (the cartoon "
    "can draw them): a living room, a kitchen, an office, a classroom, a city street, a park, a keynote stage, a data "
    "center. The story moves from place to place for a reason (the kitchen at breakfast, then Dad's office).\n"
    "- THE STORY: the cast and what each one wants come in the first 30 seconds; every chapter moves them one step (a "
    "fear answered, a thing tried, a mistake fixed); the last chapter shows what changed for each of them. No moral "
    "spoken at the end.\n"
    "- WHAT STAYS: every fact, number, date and source rule of this channel, the plain speech, the length asked for, "
    "the headings and the production notes. A fact the video teaches is said by the narrator or by a character who "
    "would know it, never invented to make a line funnier.\n")


def dialog_rules() -> str:
    """The rules a script follows when the creator picks the cartoon / dialog style."""
    return DIALOG_RULES


def primer_rules() -> str:
    """The rules for a primer (see PRIMER_RULES): for the idea, the brief and every script writer."""
    return PRIMER_RULES


def idea_point_rules() -> str:
    """The same rule for an idea: its claim is the story's biggest consequence, not a side point."""
    return "\n".join([
        "THE CLAIM IS THE BIGGEST CONSEQUENCE (the creator, 2026-12-11: scripts were \"picking the wrong point "
        "to focus on and not the ones that are most consequential\"; one \"buried the lead\" under a side point):",
        "- For each story, ask who is affected beyond the people in it, how many, and what they gain or lose "
        "(money, an investment, a job, a company's ability to compete, a price, safety, access, time). The "
        "idea's claim, title, thumbnail and cold open are about the largest of those effects.",
        "- A process point is not the claim: \"no rule was published\", \"nobody knows the criteria\", \"it is "
        "not transparent\", \"the sources are unnamed\", \"questions remain\". Those are facts inside the video.",
        "- The test: the claim reads \"Because of X, [a named group] now gains, loses, can or cannot Y.\" Ask "
        "\"so what?\" of it. When the answer is bigger, the answer is the claim. Wrong: \"The C I A picked five "
        "AI labs with no public rule.\" Right: \"Five AI labs now get C I A intelligence on China, so every "
        "other lab competes without it.\"",
        "- In \"stakes\" say in one line who gains, who loses and what changes for them.",
    ])


_POINT_LINE_RE = re.compile(r"^[ \t>*#-]*POINT[ \t]*:[ \t]*\**[ \t]*(.+)$", re.MULTILINE)


def point_line(script: str) -> str:
    """The point the writer reported in the typed DRAFT SCORE section ('' when there is none)."""
    m = _POINT_LINE_RE.search(script or "")
    return re.sub(r"\s+", " ", m.group(1)).strip(" *")[:400] if m else ""


# The creator, 2026-12-13: stop ending a hook on "by the end, you will know..."
# unless the episode is a tutorial or how-to. Hook prompts, the hook enforcer,
# and the script rules all use this sentence.
PAYOFF_PROMISE_RULE = (
    "NO PAYOFF-PROMISE LINE (the creator, 2026-12-13: stop using \"by the end\" or saying the viewer will "
    "learn something; it is cheesy unless the episode is a tutorial). Do not use \"by the end\", "
    "\"by the end of this video\", \"you'll learn\", \"you will learn\", \"you will know\", "
    "\"stick around to find out\", \"in this video you will learn\", or a similar promise of what the viewer "
    "will learn or be able to do. End the hook on the open question or the tension itself "
    "(\"So can you believe him?\") or on a concrete stake. A tutorial or how-to may name the result the viewer gets."
)

# The creator, 2026-12-20: stop the standalone credibility bumper, say the fact once inside the story.
# 2026-12-21: that sentence landed in unrelated scenes ("the inclusion in the script of 'christian and me' having 40+
# year is misplaced on a scene that is completely unrelated. That defeats the purpose -- take that out for now on
# script generation"). No writer adds it now. OPEN ITEM: a natural way to give the hosts' software background
# (said outright, slipped in as "based on our experience at top software companies ...", or a short intro clip after
# the hook). The name is kept: every writer already carries this rule.
# 2026-12-21, later the same day, the creator chose the words and where they go: "going with this one ... make sure
# the new scripts generated have this somewhere moving forward". The app puts the passage into every new script
# itself, word for word, as its own short section right after the hook and before the first chapter (add_hosts_line):
# it is never left to a writer to place, so it cannot land in an unrelated scene again. Writers still write no line
# of their own about the hosts.
HOSTS_LINE = ("Christian and I have spent more than forty years, between us, working at some of the largest software "
              "companies in the world. We don't have all the answers. But that time taught us how this industry works, "
              "and we use it to make AI easier to understand and to help you see what is coming next.")
HOSTS_HEADING = "Who We Are"
_RULE_LINE = "_" * 60

CREDIBILITY_IN_BODY_RULE = (
    "NO CREDENTIALS SENTENCE OF YOUR OWN (the creator, 2026-12-21: a sentence about Christian and Roz's years at top "
    "software companies was landing in scenes it had nothing to do with). Do not write any sentence about the hosts' "
    "years of experience, their employers, their careers or their place in the AI industry: not in the FINAL HOOK, "
    "not in the story body, not in the close. The app adds the hosts' one approved passage itself, word for word, in "
    "its own short section right after the hook; do not write it, repeat it, paraphrase it or refer to it. The hook "
    "still opens on the contradiction and still ends on the open question or a concrete stake. A non-tutorial hook "
    "still has no payoff promise."
)


def add_hosts_line(script: str) -> tuple:
    """(the script with the hosts' approved passage in its own section before the first chapter, True when it was
    added). A script that has the passage already, or has no heading to put it before, is returned as it is."""
    text = str(script or "")
    if not text.strip() or HOSTS_LINE[:60] in text:
        return text, False
    heads = list(re.finditer(r"^#?\s*Heading:\s*(.*)$", text, re.M))
    if not heads:
        return text, False
    first = next((h for h in heads if re.match(r"\s*Chapter\b", h.group(1), re.I)), None) or heads[0]
    block = (f"Heading: {HOSTS_HEADING}\n"
             "[PRODUCTION BEGIN]\n"
             "[ON SCREEN / RESOLVE] Roz to camera, full frame, for this passage only. No cards, no figures, no title. "
             "It plays right after the hook, before the first chapter.\n"
             "[PRODUCTION END]\n"
             f"Host:\n{HOSTS_LINE}\n"
             f"{_RULE_LINE}\n")
    return text[:first.start()] + block + text[first.start():], True

# Spoken phrases the rule bans in a non-tutorial hook or opening. "You'll" and
# "you will" both count. "by the end" covers "by the end of this video".
_PAYOFF_PROMISE_RE = re.compile(
    r"\bby the end\b"
    r"|\byou(?:['’]ll| will) (?:learn|know|find out|be able to)\b"
    r"|\byou are going to (?:learn|know)\b"
    r"|\bstick around\b"
    r"|\bstay tuned\b"
    r"|\bin this video you will learn\b"
    r"|\bwhat you will learn\b",
    re.I,
)

# Idea format "explainer" and script format "teaching" are the tutorial paths.
# predictions, list, levels, news, teardown, and verdict are not. "pro" is not
# in either set: a Pro episode is a tutorial only when the brief, the script,
# or the title says so (see episode_is_tutorial).
_TUTORIAL_FORMATS = frozenset({"teaching", "explainer", "tutorial", "how-to", "howto"})
_NOT_TUTORIAL_FORMATS = frozenset({"predictions", "list", "levels", "news", "teardown", "verdict"})
_TUTORIAL_MARKERS = re.compile(
    r"TEACHING EXPLAINER(?:\s*/\s*TUTORIAL)?"
    r"|\bKind\s*:\s*teaching\b"
    r"|\b(?:this|the) (?:episode|video) is a (?:tutorial|how-to|how to)\b"
    r"|\bScript Type\s*:\s*(?:tutorial|teaching|how-?to)\b",
    re.I,
)
_HOWTO_TITLE = re.compile(r"^\s*(?:how to|how-to)\b|\btutorial\b|\bstep[- ]by[- ]step\b", re.I)


def payoff_promise_hits(text: str) -> list:
    """Payoff-promise phrases in `text`, lowercased, in order, without duplicates.

    Empty when the text does not use one. This does not decide whether the
    episode is a tutorial; the caller does.
    """
    found, seen = [], set()
    for match in _PAYOFF_PROMISE_RE.finditer(text or ""):
        phrase = re.sub(r"\s+", " ", match.group(0)).strip().lower().replace("’", "'")
        if phrase not in seen:
            seen.add(phrase)
            found.append(phrase)
    return found


def episode_is_tutorial(*, is_tutorial=None, format: str = "", script: str = "",
                        brief: str = "", title: str = "") -> bool:
    """Whether this episode may end a hook on what the viewer will learn.

    An explicit is_tutorial True or False wins. Otherwise the format is the
    signal the pipeline already has: teaching, explainer, tutorial, and how-to
    are tutorials; predictions, list, levels, news, teardown, and verdict are
    not. Pro has no format of its own, so the brief and the script are read
    next: the explainer brief says "TEACHING EXPLAINER / TUTORIAL", and a
    teaching script labels itself "Kind: teaching". A title that is a how-to,
    a tutorial, or step-by-step is a tutorial. Anything else is not.
    """
    if is_tutorial is True or is_tutorial is False:
        return bool(is_tutorial)
    if wants_primer(brief, title):
        return False            # a primer explains; its hook ends on the learner's question, with no promise
    fmt = str(format or "").strip().lower().replace("_", "-")
    if fmt in _TUTORIAL_FORMATS or fmt == "how-to":
        return True
    if fmt in _NOT_TUTORIAL_FORMATS:
        return False
    if _TUTORIAL_MARKERS.search("\n".join(str(x or "") for x in (brief, script))):
        return True
    return bool(_HOWTO_TITLE.search(str(title or "")))


def retention_rules_body(teaching: bool = False) -> str:
    """Script rules v2 merged with the six retention rules.

    A v2 line replaces the older line it refines (the open, the ending, the
    opposing view, the date check). teaching omits the word provocative so an
    explainer brief can include the block. The 12-point check is verbatim.
    """
    if teaching:
        close = (
            "ENDING: the last 30 seconds are a callback that returns to the hook (go back to the same person, number, or example the hook opened on and say what is now known about it, as a plain fact, not a cute line) plus the one question "
            "asking which item the viewer would try, or their guess, with two named options. "
            "Ask them to post that answer. Do not ask them to pick a winner. "
            "Do not write a subscribe speech, a homework block, or a cheat sheet after that question. "
            f'Never write this outro: "{BOILERPLATE_OUTRO}"'
        )
        tension = (
            "Hold the lesson. One other reading, once, at 60 to 70 percent of the runtime. "
            "Do not add a caveat after every section. No reassurance line that undercuts the lesson."
        )
    else:
        close = (
            "ENDING: the last 30 seconds are a callback that returns to the hook (go back to the same person, number, or example the hook opened on and say what is now known about it, as a plain fact, not a cute line), how the story ends in one plain first-person sentence (where things stand and what the Host thinks of it, never named a verdict), "
            "and a pick-a-side question with two named options "
            '("Would you have taken the deal, or walked? Tell me which and why."). '
            "On a teaching episode the question is which item they would try, not a winner. "
            "A subscribe ask is at most one sentence, or none. "
            "Homework, a cheat sheet, or an exact prompt: only in a tutorial or how-to, never in news, analysis, "
            "a prediction, a story, or an opinion video. In a tutorial, at most one of those, at most 30 seconds, "
            "before the story's ending, never after it, and never all three. "
            f'Never write this outro: "{BOILERPLATE_OUTRO}"'
        )
        tension = (
            "The thesis is a claim someone smart could disagree with, in one plain sentence. "
            "No reassurance line that undercuts it (\"this is not a collapse\", \"steady hands\", \"not doom\", "
            "\"not a hit piece\"). If calm is the truth, calm is the claim. "
            "The other side gets ONE section, at 60 to 70 percent of the runtime, framed as a turn "
            "(\"So is Nvidia finished? Not even close.\"), plus at most one short caveat at the end. "
            "Do not scatter caveats or \"honest caveat\" blocks after every section."
        )
    return "\n".join([
        "=== AI WITH ROZ SCRIPT RULES v2 (2026-12-10) ===",
        "These win over any older line that lets the first point wait, announces a route, or adds a subscribe outro.",
        "",
        "RULING PRINCIPLE (the creator, 2026-12-10): be specific in a way the viewer relates to, and do it first. "
        "The first 30 seconds show ONE very specific example the viewer can see: a named product, person, or event, "
        "with what happened. This matters most on a broad topic (AI and jobs, AI safety, the AI race): never open a "
        "broad topic on the category. Open on the one case, then widen. "
        "Specific does not mean insider. The example uses names a general viewer already knows (ChatGPT, Google, "
        "Roblox, a twenty dollar plan) or a thing they can picture after one plain clause. A test name, an acronym, "
        "or a model version number is not a relatable example; explain those later, where they are needed.",
        "",
        POINT_RULES,
        "",
        "VOICE: these rules set the structure. The channel's voice rules still set the words: matter of fact, "
        "teach something in every section, the Host's own view in every section right after its facts, said as part of the story (the ending "
        "follows from views the viewer already heard, nothing is saved for it), no metaphors, no nicknames, "
        "no cute closers. The Host never says the word \"chapter\".",
        "",
        "TELL THE STORY. NO \"VERDICT\" (the creator, 2026-12-11: \"Stop calling it Roz's verdict and stick to "
        "telling the story\"). The Host is Roz and speaks in the first person. The Host never says \"Roz's "
        "verdict\", \"my verdict\", \"the verdict\", \"my final call\", \"Roz's take\", \"Roz's rule\" or "
        "\"Roz's recommendation\", and never speaks of Roz in the third person. No section, heading, caption or "
        "on-screen label is named a verdict, a call or a recommendation. The script does not stop the story to "
        "announce an opinion: what happened, how it works, who gains and who loses, and what comes next carry the "
        "view. Where the Host gives an opinion it is one plain sentence inside the story (\"I think this rule "
        "will not hold, because ...\"), right after the fact it rests on.",
        "",
        DENSITY_RULES,
        "",
        "SPINE: one question, told as ONE story, not a list of topics or a list of what is coming. "
        "Write it as QUESTION: the line a viewer would ask out loud. "
        "Shape: setup, one surprising turn, escalation, one counter-case at 60 to 70 percent, how it ends, "
        "then a callback to the opening image. "
        "A list inside a section has at most 3 items, and each item has a scene. "
        "On a ranked-list episode the title's countdown is the story: every promised item still appears, "
        "each as a turn with a scene, and the max-3 limit applies only to a side list inside an item. "
        "Delete route announcements (\"Here is our route\", \"First, then, my verdict comes last\", "
        "\"we count down from seven\"). At most one meta signpost in the whole script.",
        "",
        "HOOK: line 1 is a contradiction with a real number or a name. Pattern: a big fact, and it is losing, "
        "failing, or backfiring at the thing that matters. "
        "By 0:20, a scene of a person or \"you\" doing something concrete, or a real clip of the newsmaker "
        "saying the key line. By 0:30, say the question and one stake (job, money, kids, safety, or time). "
        "Nothing comes before that first line: no intro, no logo, no \"welcome back\", no \"this video covers\", "
        "no credentials, no definition, no unexplained meme, no riddle without a fact. "
        "Keep setup before that first point under 20 seconds. "
        "In this pipeline the FINAL HOOK is all that plays before the channel intro. So the contradiction and "
        "the specific example are both inside the FINAL HOOK, in its word slot. The question and the stake are in "
        "the hook too, or in the first two sentences after it. "
        "You write no sentence about the hosts' experience or employers anywhere in the script (see NO CREDENTIALS SENTENCE OF YOUR OWN). "
        "Name the exact thing, not the category: the hook and every chapter title name a specific product, "
        "event, person, or genre (for example, Roblox \"In this town\" shorts, or OpenAI's December 9 "
        "chat-ending rule), not \"AI slop\" or \"AI tools\".",
        "",
        PAYOFF_PROMISE_RULE,
        "",
        CREDIBILITY_IN_BODY_RULE,
        "",
        "SCENES: at least one named person or \"you\" scene per 2 minutes (who, where, what they did, what happened "
        "next). Real, sourced people first. A clearly hypothetical person is allowed. "
        "Every key number gets a picture or a comparison. "
        "A first-person moment from Roz or Christian's real work is included only when it is true and belongs to the "
        "point of that scene. If none fits, leave it out. It never states their years of experience or their employers. "
        "Never invent a job, a date, or a project. A scene is that concrete action, not a metaphor and not \"imagine\" or \"picture this\".",
        "",
        "RE-HOOK: every 45 to 60 seconds, one interrupt, rotating: a 2 to 4 line second-voice exchange that asks "
        "the viewer's question, marked [VOICE 2]; a primary-source clip or quote under 15 seconds with the source "
        "named, marked [CLIP: source, timestamp]; or a twist that opens a new loop, marked [TWIST]. "
        "Plant one open loop in the first 60 seconds and pay it off by name later. At most two open loops at once. "
        "MARKS ARE TYPED NOTES, NEVER SPOKEN. This pipeline has ONE voice, and it speaks every word outside "
        "the production markers. So [VOICE 2], [CLIP: ...], [TWIST], and [SRC: ...] each go on "
        "their own line inside the production block right before the paragraph they mark. Never put one in a Host "
        "line. For [VOICE 2] the Host says the viewer's question himself in one sentence, and the next sentence "
        "answers it with a fact. For [CLIP] also write the [QUOTE / RESOLVE] or [VIDEO CLIP / RESOLVE] line this "
        "script format already uses. [SRC: ...] sits with the [VERIFY BEFORE RENDER] note for that fact. "
        "A [TWIST] is a new fact that changes the story, said plainly, with no hype words. "
        "Where a play-along fits (a test, a guess, or which one the viewer would pick), reveal each answer on "
        "screen with an [ON SCREEN / RESOLVE] cue. Skip the play-along when the topic has no natural test or choice.",
        "",
        "STAKES: state the viewer's stake in the hook and once more at the end of the story, in concrete terms. "
        "At most two explicit \"this matters to you\" lines. Show the rest through scenes.",
        "",
        tension,
        "",
        "SOURCES: every number, date, and quote has [SRC: outlet, date, URL] and has been date-checked against "
        "today. A date with no source is not spoken as fact. Flag it in a [VERIFY BEFORE RENDER] note. "
        "A description once dated a December 2025 event to August. Check the description and the chapter titles too.",
        "",
        "PREDICTIONS, when the episode forecasts: open with 2 or 3 named people's dated predictions that disagree "
        "(who, what, by when, source), then \"Who is right?\". For each: the claim, the date, the evidence for, "
        "and the evidence against. The Host's own prediction is specific, dated, and falsifiable, with a confidence level "
        "(\"I put 60 percent on X by June 2027\") and the one sign that would prove it wrong. "
        "End with \"We'll check this on [date].\" At most 3 predictions or 3 years. Depth beats coverage. "
        "This template is required for a predictions episode.",
        "",
        close,
        "",
        channel_promise_rule(),
        "",
        deprioritize_rule(),
        "",
        money_advice_rule(),
        "",
        one_story_rule(),
        "",
        "NEWS EXPLAINER, when the episode is a news story: the first 30 seconds are the event in one sentence plus the "
        "surprising consequence. Then one concrete scene that carries the story, planted once. Then what is actually "
        "confirmed, named and dated. The middle is 2 or 3 turns, each a new fact. The other side is at 60 to 70 percent. "
        "The ending is one sentence on where the story stands. The last 20 seconds are the callback and the pick-a-side question.",
        "",
        "LENGTH: when the producer set a length for this video, that length wins. Otherwise "
        "aim for about 9 to 11 minutes, about 1,500 to 1,800 spoken words, unless a turn needs the room. "
        "This pipeline still voices exactly 7 or 8 chapters, so keep each chapter toward the short end of its range. "
        "Most spoken sentences are 8 to 14 words. A 2 to 4 word line is allowed at a turn when it is a fact, not a cute closer.",
        "",
        "CUT: route maps, countdown announcements, definitions longer than two sentences, a slogan or motif used "
        "more than twice, and a generic role label when a specific person or scene can be named. "
        "Define a term only when it is first needed, in one clause.",
        "",
        "Before the script is final, run this check, fix every failed item, then report the score. "
        "The hook also fails the draft when it uses a payoff-promise line (see NO PAYOFF-PROMISE LINE) "
        "and the episode is not a tutorial or how-to. Rewrite that line before you score. "
        "Items 1, 2, and 9 must pass, and the total must be at least 10 of 12. "
        "On a full script, put that report in a typed === DRAFT SCORE === section. It is not spoken. "
        "On a single chapter, fix the chapter and do not print the checklist in Host lines.",
        DRAFT_SCORE_CHECKLIST,
    ])


_STRAY_MARK_RE = re.compile(r"[ \t]*\[(?:SRC|CLIP|VOICE ?2|TWIST)\b[^\]\n]{0,400}\]", re.IGNORECASE)
_PROD_BLOCK_RE = re.compile(r"\[PRODUCTION\s+BEGIN\].*?\[PRODUCTION\s+END\]", re.IGNORECASE | re.DOTALL)
_SECTION_RE = re.compile(r"^[ \t]*={3,}[ \t]*[A-Za-z]", re.MULTILINE)
SOURCE_NOTES_HEADER = "=== SOURCE AND RE-HOOK NOTES ==="


def tuck_stray_marks(script: str) -> str:
    """Take [SRC: ...], [CLIP: ...], [VOICE 2] and [TWIST] out of the spoken lines.

    The one voice speaks every word outside a production block, so a mark left in a Host
    line would be read aloud (a source link included). Marks inside production blocks and
    in the typed === sections stay. A mark with content (a source, a clip) is kept in a
    typed === SOURCE AND RE-HOOK NOTES === section before the other typed sections, with
    the words it stood beside. Returns the script unchanged when no spoken line has one."""
    text = script or ""
    m = _SECTION_RE.search(text)
    body, tail = (text[:m.start()], text[m.start():]) if m else (text, "")
    notes, out, pos = [], [], 0

    def clean(chunk: str) -> str:
        lines = []
        for line in chunk.split("\n"):
            found = _STRAY_MARK_RE.findall(line)
            if not found:
                lines.append(line)
                continue
            rest = re.sub(r"[ \t]{2,}", " ", _STRAY_MARK_RE.sub("", line)).strip()
            rest = re.sub(r"\s+([.,;:!?])", r"\1", rest)
            for f in found:
                f = f.strip()
                if ":" in f:
                    beside = " ".join(rest.split()[:10])
                    notes.append(f + (f" (beside: {beside} ...)" if beside else ""))
            if rest:
                lines.append(rest)
        return "\n".join(lines)

    for b in _PROD_BLOCK_RE.finditer(body):
        out.append(clean(body[pos:b.start()]))
        out.append(b.group(0))
        pos = b.end()
    out.append(clean(body[pos:]))
    new_body = "".join(out)
    if new_body == body:
        return text
    if notes:
        block = SOURCE_NOTES_HEADER + "\n" + "\n".join(notes) + "\n"
        new_body = new_body.rstrip("\n") + "\n\n" + block + ("\n" if tail else "")
    return new_body + tail


# The creator, 2026-12-11: "All ideas generate are very specific - there also needs to be more that aren't
# targeted to a very specific set of viewers - I want distinctive takes not make the idea so fringe that only
# those really deep in the subject will like it. The new ideas are so advanced they are unrecognizable for
# anyone not super deep in the sub topic."
REACH_WIDE_OF_10 = 7        # of ten ideas, this many are for the general viewer
REACH_DEEP_MAX = 2          # and at most this many are for people deep in a sub topic


def reach_rules(n: int = 10) -> str:
    """Who an idea is for. Distinctive is the take, not an obscure subject."""
    wide = max(1, round(n * REACH_WIDE_OF_10 / 10))
    deep = max(0, min(REACH_DEEP_MAX, n - wide))
    return "\n".join([
        "WHO THE IDEA IS FOR (the creator, 2026-12-11: the ideas were \"so advanced they are unrecognizable for "
        "anyone not super deep in the sub topic\"; \"I want distinctive takes\", not ideas \"so fringe that only "
        "those really deep in the subject will like it\"). This rule comes before the others about naming and "
        "searchability:",
        "- THE VIEWER is a general adult who uses AI at work or at home and follows the news a little. They know "
        "ChatGPT, Google, Apple, Microsoft, Meta, Elon Musk, Sam Altman, Nvidia, their own job, their bills, "
        "their kids' school and their phone. They do not know a benchmark's name, a model's version number, a "
        "paper, an agency program, a lab's internal team or an industry acronym.",
        f"- At least {wide} of the {n} ideas are WIDE: that viewer understands the title and the thumbnail at "
        "once, with no term to look up, and sees why it touches their money, job, family, safety or time. "
        f"At most {deep} are DEEP (for people who already follow the sub topic). Set \"reach\" to \"wide\" or "
        "\"deep\" on each idea and put the wide ones first.",
        "- DISTINCTIVE IS THE TAKE, NOT THE SUBJECT. Take a subject many people already care about (AI and "
        "jobs, ChatGPT at school, AI and your bills, AI and privacy, who controls AI, is the AI boom real) and "
        "say the thing nobody on the first page says about it, with the one fact that earns it. Do not go "
        "looking for an obscure subject to be different.",
        "- A SPECIFIC STORY IS THE WAY IN, NOT THE TITLE'S SUBJECT. A named report, rule, test or event is the "
        "proof inside the video and the example in the first 30 seconds. In a wide idea's title it appears only "
        "when that viewer already knows the name; otherwise the title says what it means for them in plain "
        "words, and the name goes in \"claim\", \"sources\" and the cold open. Wrong: \"The GDPval Gap Nobody "
        "Models\". Right: \"AI Passed the Test for Your Job. Here Is What It Still Cannot Do.\"",
        "- THE STRANGER TEST for a wide idea: read the title to someone who has never followed AI news. They "
        "can say what the video is about and why they would click. If they would ask \"what is that?\", the "
        "idea is deep or it needs a plainer title.",
        "- In \"who_for\" say in one line who watches this and what they get from it.",
    ])


def idea_shaping_rules() -> str:
    """Rules 2, 3, and 6 for the idea generator: a named subject, a play-along where it fits,
    and evidence that the subject is trending on small channels right now."""
    return "\n".join([
        "HOW TO SHAPE EACH IDEA:",
        "- Favor a subject that is trending right now, unless the producer locked a topic or this batch is an "
        "evergreen explainer. An explainer can still use a subject people are talking about, without turning it "
        "into a news reaction. When the topic is locked, keep that subject.",
        "- Name the exact thing, not the category, when the general viewer knows that thing: a specific product, "
        "event, person, or genre (for example, Roblox \"In this town\" shorts, or ChatGPT's new chat-ending rule), "
        "not \"AI slop\" or \"AI tools\". A thing they have never heard of is named inside the video, not in the "
        "title (see WHO THE IDEA IS FOR).",
        "- Where it fits, the angle is a play-along the viewer does with the video: a test, a guess, or a choice "
        "(AI versus real, which one would you pick, I tested one tool on 5 real jobs), and say that each answer is "
        "revealed on screen. Skip it when there is no natural test or choice.",
        "- Show the evidence in trend_evidence: one to three recent videos from small channels with high views per "
        "subscriber. Each entry needs the YouTube link, the view count, the channel's subscriber count, and the "
        "upload date. Use videos you found by search. Never invent a link, a view count, a subscriber count, or a "
        "date. If you cannot find one, use an empty list. Missing evidence does not drop the idea.",
    ])


def clean_reach(raw) -> str:
    """"wide" or "deep" ("" when the idea does not say)."""
    r = str(raw or "").strip().lower()
    return r if r in ("wide", "deep") else ""


def clean_trend_evidence(raw) -> list:
    """Up to three small-channel videos the idea cites. Empty when the model found none.
    Missing evidence is kept as an empty list; it does not reject the idea."""
    out = []
    if not isinstance(raw, list):
        return out

    def clip(v, n: int) -> str:
        return " ".join(str(v if v is not None else "").split())[:n]

    for x in raw:
        if not isinstance(x, dict):
            continue
        url = clip(x.get("url") or x.get("link"), 500)
        title = clip(x.get("title"), 180)
        if not title and not url.startswith("http"):
            continue
        out.append({
            "title": title,
            "url": url if url.startswith("http") else "",
            "channel": clip(x.get("channel"), 80),
            "views": clip(x.get("views"), 40),
            "subscribers": clip(x.get("subscribers") or x.get("subscriber_count"), 40),
            "uploaded": clip(x.get("uploaded") or x.get("upload_date") or x.get("date"), 40),
        })
        if len(out) >= 3:
            break
    return out


def truth_rules(cfg: Optional[dict] = None) -> str:
    c = cfg or load()
    return "PROVOCATIVE, NOT MISLEADING (hard rules):\n" + _bullets((c.get("truth") or {}).get("rules"))


def script_rules(cfg: Optional[dict] = None, with_truth: bool = True, teaching: bool = False,
                 primer: bool = False) -> str:
    """The channel's script rules for every script writer (Pro, agents, briefs). teaching:
    the subset for a teaching video (no side to argue): the cold open, the payoff in the
    first minute, every number attributed, and a named reason to watch the next video."""
    c = cfg or load()
    s = c["script"]
    if primer:
        return ("CHANNEL SCRIPT RULES for this primer:\n" + PRIMER_RULES + "\n" + PLAIN_PRIMER_CLOSE
                + "\n" + CREDIBILITY_IN_BODY_RULE)
    if teaching:
        return ("CHANNEL SCRIPT RULES for this teaching video:\n"
                "The first line is a contradiction with a real number or name. A scene, a clip, or a person starts "
                "by 0:20. The question is spoken by 0:30. Nothing comes before that line (no intro, logo, or "
                "\"welcome back\").\n"
                + retention_rules_body(True))
    rec = [str(x) for x in s.get("recurring") or [] if str(x).strip()]
    out = ["CHANNEL SCRIPT RULES (from what has performed on the channel; they come before format examples):",
           _bullets(s.get("rules"))]
    if rec:
        out.append("- Recurring formats (" + ", ".join(f'"{r}"' for r in rec) + ") keep their shape, but each episode "
                   "has ONE provocative through-line, stated in the title and the cold open, not a list of topics.")
    if with_truth:
        out.append(truth_rules(c))
    out.append(NO_HEDGE_RULE)
    out.append(retention_rules_body(False))
    return "\n".join(x for x in out if x)


# ---- the idea prompt --------------------------------------------------------

def _dim_lines(c: dict) -> str:
    out = []
    for d in DIMENSIONS:
        sec = c.get(d) or {}
        out.append(f"  • {d.upper()}: {sec.get('what')}" + (f" {sec['signature']}" if sec.get("signature") else ""))
    return "\n".join(out)


def format_counts(n: int = 10, cfg: Optional[dict] = None) -> tuple:
    f = (cfg or load())["formats"]
    reports = int(math.ceil(_num(f.get("report_breakdown_share"), 0.5) * n - 1e-9))
    tutorials = int(math.floor(_num(f.get("tutorial_share_max"), 0.2) * n + 1e-9))
    return reports, tutorials


def ideas_block(mode: str = "auto", cfg: Optional[dict] = None) -> str:
    """The leans, the five scores, the hard rules, the title rules and the format mix
    for the idea prompt. mode: auto, explainer, list or levels (a format the producer
    picked keeps its shape; the mix is for Auto only)."""
    c = cfg or load()
    f = c["formats"]
    t = c["titles"]
    out = [channel_promise_rule(), deprioritize_rule(), "",
           "WHAT HAS ACTUALLY PERFORMED ON THIS CHANNEL:", data_lines(c), "",
           "EVERY idea must be DISTINCTIVE and PROVOCATIVE, and backed by that data. After you answer, the app "
           "searches YouTube for each idea's title and topic, checks every source link, and scores each idea 0 to 5 "
           "on these five; an idea under the cutoff is dropped:", _dim_lines(c), "",
           truth_rules(c), "", title_rules(c), "",
           f"PACKAGING: {int(_num(t.get('options'), 2))} title options per idea, each a different angle (for Studio's "
           f"title and thumbnail test), and a thumbnail concept: at most {int(_num(t.get('thumbnail_max_words'), 4))} "
           "words of text with one face or one object.", "",
           script_rules(c, with_truth=False)]
    rec = [str(x) for x in (c["script"].get("recurring") or [])]
    if mode == "auto":
        reports, tutorials = format_counts(10, c)
        rep = "; ".join(f.get("report_examples") or [])
        mix = ["", "FORMAT MIX for your 10 ideas:",
               f"  • At least {reports} are breakdowns of a named report or study whose finding contradicts a popular "
               "belief" + (f" (for example {rep})" if rep else "") + ". Use the newest report or study on the topic.",
               f"  • At most {tutorials} tutorials, and only when the title promises a result, not a method.",
               "  • No \"AI Skills for ...\" series ideas." if int(_num(f.get("skills_series_max"), 0)) == 0
               else f"  • At most {int(_num(f.get('skills_series_max'), 0))} \"AI Skills for ...\" series ideas."]
        if rec:
            mix.append("  • A recurring format (" + ", ".join(f'"{r}"' for r in rec) + ") is welcome, with one provocative "
                       "through-line in its title, not a list of topics.")
        out += mix
    elif mode == "explainer":
        out += ["", "In this teaching batch the tension comes from what the viewer finds out: a surprising number, the "
                "finding that contradicts what they assume, or the result they get. Roz still gives a verdict on what "
                "to pick or skip, which is what makes it distinctive. Tutorials promise the result, not the method."]
    out += ["", reach_rules(), "", idea_point_rules(), "", idea_shaping_rules(), "", title_guidance()]
    return "\n".join(out) + "\n\n"


# What each idea returns (the JSON fields), after "title".
IDEA_FIELDS = (
    '  "title_b": a second title option with a different angle (same claim, different hook)\n'
    '  "thumbnail": {"text": "at most 4 words", "subject": "the one face or object in it"}\n'
    '  "claim": the claim the video tests, in one sentence\n'
    '  "opposing": {"who": "who disagrees (a named person, company or the common belief)", "why": "why, and the '
    'number that settles it for Roz"}\n'
    '  "cold_open": line 1 is a contradiction with a real number or name; a scene, clip, or person by 0:20; the question by 0:30; no intro or "welcome back"\n'
    '  "format": the format name (report breakdown, verdict, news reaction, experiment, tutorial, ...)\n'
    '  "sources": [{"title": "...", "url": "https://..."}] the real pages the claim stands on, found by your search '
    '(at least one; never invent one)\n'
    '  "existing": [{"title": "...", "channel": "..."}] up to 5 of the top YouTube videos already on this title and topic\n'
    '  "gap": what Roz says that those videos do not, in one line ("Roz\'s take: ...")\n'
    '  "edge": the provocative claim and the fact it stands on, in one line\n'
    '  "why_beat_median": one line on why this should beat the channel\'s median, tied to the data above (browse, '
    'search, CTR, a named person or report)\n'
    '  "reach": "wide" (a general viewer understands the title at once and it touches their life) or "deep" '
    '(for people who already follow this sub topic)\n'
    '  "who_for": one line: who watches this and what they get from it\n'
    '  "stakes": one line: who gains, who loses and what changes for them (the biggest consequence of the story; '
    'the claim is about this)\n'
    '  "trend_evidence": [{"title": "...", "url": "https://www.youtube.com/watch?v=...", "channel": "...", '
    '"views": "120000", "subscribers": "8000", "uploaded": "Dec 8, 2026"}] one to three RECENT videos from SMALL '
    'channels with high views per subscriber that show this subject is trending now. Real videos you found by search. '
    'Never invent a link, a view count, a subscriber count, or a date. Use [] if you cannot find one. Missing evidence '
    'does not drop the idea\n'
)


# ---- scoring ----------------------------------------------------------------

SCORE_MARK = "IDEA SCORER"
_SCORES = {"type": "object", "additionalProperties": False, "required": list(DIMENSIONS),
           "properties": {d: {"type": "integer"} for d in DIMENSIONS}}
_REASONS = {"type": "object", "additionalProperties": False, "required": list(DIMENSIONS),
            "properties": {d: {"type": "string"} for d in DIMENSIONS}}
KINDS = ("report_breakdown", "verdict", "news", "experiment", "recurring", "explainer", "tutorial", "skills_series",
         "list", "other")
_ITEM = {
    "type": "object", "additionalProperties": False,
    "required": ["index", "kind", "scores", "reasons", "roz_take", "same_take", "action", "new_title", "new_title_b",
                 "new_claim", "new_cold_open", "new_angle", "new_scores"],
    "properties": {
        "index": {"type": "integer"},
        "kind": {"type": "string", "enum": list(KINDS)},
        "scores": _SCORES, "reasons": _REASONS,
        "roz_take": {"type": "string"},
        "same_take": {"type": "integer"},
        "action": {"type": "string", "enum": ["keep", "sharpen", "reject"]},
        "new_title": {"type": "string"}, "new_title_b": {"type": "string"},
        "new_claim": {"type": "string"}, "new_cold_open": {"type": "string"}, "new_angle": {"type": "string"},
        "new_scores": _SCORES,
    },
}
SCORE_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["ideas"],
                "properties": {"ideas": {"type": "array", "items": _ITEM}}}


def score_system(fix: bool = True, cfg: Optional[dict] = None) -> str:
    c = cfg or load()
    s = c["scoring"]
    rules = [
        f"{SCORE_MARK}. You score YouTube video ideas for @AIwithRoz (AI videos for a general audience) against what has "
        "actually performed on the channel. These are leans, not proof: judge each idea on its merits with them in mind.",
        data_lines(c), "",
        "Score every idea 0 (none) to 5 (strong) on each of these, with a one-line reason for each score:",
        _dim_lines(c),
        "- For DISTINCTIVENESS, read the TOP YOUTUBE VIDEOS listed under the idea (found by searching its title and topic; "
        "when none were found, use the ones the idea lists and what you know). roz_take: in one line, what Roz says that "
        "they do not. same_take: how many of them already say the same thing as the idea.",
        "- For VERIFIABILITY, read the SOURCES and their link checks: a link that does not open, or a number or quote with "
        "no source, scores low. Never assume a source exists.",
        "- kind: what the idea is. report_breakdown = a named report or study; tutorial = the viewer learns a task; "
        "skills_series = an \"AI Skills for ...\" episode; recurring = a recurring format such as \"5 Moves Elon Made This Week\".",
        "", truth_rules(c), "", deprioritize_rule(), "", title_rules(c),
    ]
    if fix:
        rules += [
            "", "THEN FIX THE WEAK ONES:",
            f"- action \"sharpen\" when tension is below {int(_num(s.get('min_tension'), 3))}, when distinctiveness is below "
            f"{int(_num(s.get('min_distinctiveness'), 3))}, when {int(_num(s.get('same_take_reject'), 5))} or more of the top "
            "videos already say the same thing, when a title breaks a title rule, or when a tutorial title promises a "
            "method. Keep the subject, the facts and the sources; give Roz a side the top videos do not take. new_title and new_title_b: two titles with different angles. new_claim, "
            "new_cold_open (at most 10 seconds), new_angle (the format name first, same ending as the old angle). "
            "Never invent a number, a report or a quote. Score the sharpened version in new_scores.",
            "- action \"reject\" when no true, distinct version exists.",
            "- action \"keep\" otherwise; then the new_ fields are \"\" and new_scores are all 0.",
        ]
    else:
        rules += ["", "SCORE ONLY: the creator shaped this idea. action is always \"keep\"; the new_ fields are \"\" and "
                      "new_scores are all 0."]
    rules += ["", "Reply with JSON only: {\"ideas\": [one object per idea, with its index]}."]
    return "\n".join(rules)


def _fmt_link(src: dict) -> str:
    st = src.get("status") or "unchecked"
    return f"{src.get('title') or src.get('url')} <{src.get('url')}> [{st}]"


def score_user(ideas: list, topic: str = "", mode: str = "auto", searched: Optional[dict] = None) -> str:
    """The ideas for the scorer: each with its fields, its sources and their link checks, and
    the top YouTube videos found for it (`searched`: {index: [{title, channel, views}]})."""
    kind = {"explainer": "Explainer / tutorial (teaching videos)", "list": "Ranked list / countdown",
            "levels": "'N levels of'"}.get(mode, "Auto (any format)")
    rows = []
    for i, idea in enumerate(ideas):
        opp = idea.get("opposing") or {}
        found = (searched or {}).get(i) or []
        listed = found or idea.get("existing") or []
        rows.append(
            f"[{i}] Title A: {idea.get('title', '')}\n    Title B: {idea.get('title_b', '')}\n"
            f"    Angle: {idea.get('angle', '')}\n    Claim: {idea.get('claim', '')}\n"
            f"    Who disagrees: {opp.get('who', '')} — {opp.get('why', '')}\n"
            f"    Cold open: {idea.get('cold_open', '')}\n    Format: {idea.get('format', '')}\n"
            + (f"    Edge: {idea['edge']}\n" if idea.get("edge") else "")
            + (f"    What sets it apart: {idea['gap']}\n" if idea.get("gap") else "")
            + "    Sources: " + ("; ".join(_fmt_link(s) for s in idea.get("sources") or []) or "NONE") + "\n"
            + ("    TOP YOUTUBE VIDEOS (searched): " if found else "    Top videos the writer listed: ")
            + ("; ".join(f'"{v.get("title")}" ({v.get("channel") or "?"}' + (f", {int(v['views']):,} views" if v.get("views") else "")
                         + ")" for v in listed) or "none found"))
    return ((f"THE TOPIC THE CREATOR ASKED FOR: {topic}\n" if (topic or "").strip() else "")
            + f"THIS BATCH'S FORMAT: {kind}\n\nIDEAS:\n" + "\n".join(rows) + f"\n\nScore all {len(ideas)} ideas.")


def links_ok(idea: dict) -> bool:
    """At least one source link opens (or exists behind a paywall or a bot wall)."""
    return any((s.get("status") in ("ok", "blocked")) for s in idea.get("sources") or [])


def apply_scores(ideas: list, reply: dict, fix: bool = True, cfg: Optional[dict] = None,
                 recent_titles: Optional[list] = None) -> tuple:
    """(ideas, report). Each idea gets "scores" (five 0-5), "reasons", "score" (0-100), "kind",
    "roz_take", "same_take", "title_issues" and "verified" (False = "unverified": it never goes
    to scripting); a sharpened one keeps "sharpened_from" (its old title A). With fix, ideas
    under the cutoff are dropped (if none of a model's pass, its best few come back marked)."""
    c = cfg or load()
    s = c["scoring"]
    cut = int(_num(s.get("cutoff"), 60))
    mins = {d: int(_num(s.get("min_" + d), 0)) for d in ("tension", "distinctiveness", "verifiability")}
    same_max = int(_num(s.get("same_take_reject"), 5))
    by_index = {}
    for r in (reply or {}).get("ideas") or []:
        if isinstance(r, dict) and isinstance(r.get("index"), int) and 0 <= r["index"] < len(ideas):
            by_index.setdefault(r["index"], r)
    out, dropped = [], []
    for i, idea in enumerate(ideas):
        idea = dict(idea)
        r = by_index.get(i)
        if not r:
            idea["title_issues"] = title_problems(idea.get("title", ""), c)
            idea["title_ending_notes"] = title_ending_notes(idea.get("title", ""), recent_titles)
            idea["verified"] = False
            idea["verify_note"] = "not scored"
            out.append(idea)
            continue
        action = r.get("action") if fix else "keep"
        new_title = " ".join(str(r.get("new_title") or "").split()).strip('"“”')[:120]
        sharpened = action == "sharpen" and bool(new_title) and new_title.lower() != str(idea.get("title", "")).lower()
        if sharpened:
            idea["sharpened_from"] = idea.get("title", "")
            idea["title"] = new_title
            for f, k, n in (("title_b", "new_title_b", 120), ("claim", "new_claim", 400),
                            ("cold_open", "new_cold_open", 400), ("angle", "new_angle", 1200)):
                if str(r.get(k) or "").strip():
                    idea[f] = " ".join(str(r[k]).split())[:n]
            sc = {d: _clamp((r.get("new_scores") or {}).get(d)) for d in DIMENSIONS}
        else:
            sc = {d: _clamp((r.get("scores") or {}).get(d)) for d in DIMENSIONS}
        idea["scores"] = sc
        idea["score"] = total_score(sc, c)
        idea["reasons"] = {d: " ".join(str((r.get("reasons") or {}).get(d) or "").split())[:200] for d in DIMENSIONS}
        idea["kind"] = str(r.get("kind") or "")
        idea["roz_take"] = " ".join(str(r.get("roz_take") or "").split())[:300]
        idea["same_take"] = max(0, int(_num(r.get("same_take"), 0)))
        idea["title_issues"] = title_problems(idea["title"], c)
        idea["title_ending_notes"] = title_ending_notes(idea.get("title", ""), recent_titles)
        ok_links = links_ok(idea)
        idea["verified"] = ok_links and sc["verifiability"] >= mins["verifiability"]
        idea["verify_note"] = ("" if idea["verified"] else
                               "no source link opens" if not ok_links else
                               f"verifiability {sc['verifiability']}/5 (needs {mins['verifiability']})")
        below = (idea["score"] < cut or sc["tension"] < mins["tension"]
                 or sc["distinctiveness"] < mins["distinctiveness"]
                 or (idea["same_take"] >= same_max and not sharpened))
        why_down = idea_depriority_reason(idea)
        if why_down:
            # Rank it behind the others. Do not drop it only for being a promo or a lifestyle how-to.
            idea["deprioritized"] = why_down
            idea["score"] = max(0, idea["score"] - DEPRIORITY_POINTS)
        if fix and (action == "reject" or below):
            idea["below_cutoff"] = True
            dropped.append(idea)
        else:
            out.append(idea)
    # A model none of whose ideas pass shows its best few, marked, so the producer sees why.
    keep_n = int(_num(s.get("show_best_if_none_pass"), 3))
    back = []
    for src in dict.fromkeys(i.get("source", "") for i in ideas):
        if not any(i.get("source", "") == src for i in out):
            back += sorted((d for d in dropped if d.get("source", "") == src), key=lambda d: -d.get("score", 0))[:keep_n]
    out += back
    if s.get("sort_by_score", True):
        order = {src: n for n, src in enumerate(dict.fromkeys(i.get("source", "") for i in ideas))}
        out.sort(key=lambda i: (order.get(i.get("source", ""), 99), bool(i.get("below_cutoff")),
                                not i.get("verified", False), -int(i.get("score") or 0)))
    report = {"scored": sum(1 for i in out if "scores" in i), "sharpened": sum(1 for i in out if i.get("sharpened_from")),
              "dropped": [d.get("title", "") for d in dropped if d not in back], "shown_below_cutoff": len(back),
              "unverified": sum(1 for i in out if "scores" in i and not i.get("verified")), "cutoff": cut}
    return out, report


# ---- feedback loop ----------------------------------------------------------

def state_path() -> str:
    return os.environ.get("SCRIPTCRAFT_CHANNEL_FEEDBACK_STATE") or os.path.join(
        os.path.expanduser("~"), ".scriptcraft", "channel_feedback.json")


def _load_state() -> dict:
    try:
        with open(state_path(), encoding="utf-8") as f:
            d = json.load(f)
            return d if isinstance(d, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _save_state(d: dict) -> None:
    try:
        os.makedirs(os.path.dirname(state_path()), exist_ok=True)
        with open(state_path(), "w", encoding="utf-8") as f:
            json.dump(d, f, indent=2)
    except Exception as e:  # noqa: BLE001
        logger.warning(f"⚠️ Could not save the channel feedback state: {e}")


def data_dir(cfg: Optional[dict] = None) -> str:
    return os.environ.get("SCRIPTCRAFT_STUDIO_DATA_DIR") or str((cfg or load())["feedback"].get("data_dir") or "")


def find_files(cfg: Optional[dict] = None) -> dict:
    """{"videos": [paths], "browse": [paths]}: the newest file of each glob (a glob's
    files that another, earlier glob already took are skipped)."""
    c = cfg or load()
    fb, d = c["feedback"], data_dir(c)
    out = {"videos": [], "browse": []}
    if not d or not os.path.isdir(d):
        return out
    taken = set()
    for key, globs in (("browse", fb.get("browse_globs")), ("videos", fb.get("videos_globs"))):
        for g in globs or []:
            files = sorted((p for p in glob.glob(os.path.join(d, g)) if p not in taken), key=os.path.getmtime)
            if files:
                out[key].append(files[-1])
                taken.update(files)
    return out


def _key(h: str) -> str:
    return re.sub(r"[^a-z0-9%]+", " ", str(h or "").lower()).strip()


def _f(v) -> Optional[float]:
    s = str(v if v is not None else "").strip().replace(",", "").replace("%", "")
    if not s or s in ("-", "—"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _col(headers: list, *want, exclude: tuple = ()) -> Optional[str]:
    keys = {h: _key(h) for h in headers}
    for w in want:
        for h, k in keys.items():
            if k == w and not any(x in k for x in exclude):
                return h
    for w in want:
        for h, k in keys.items():
            if w in k and not any(x in k for x in exclude):
                return h
    return None


def _read_csv(p: str) -> list:
    with open(p, encoding="utf-8-sig", newline="") as f:
        return [r for r in csv.DictReader(f)]


_SOURCES = {"browse": ("browse",), "suggested": ("suggested",), "search": ("search",)}


def parse_studio(files: dict) -> list:
    """Per-video rows from the Studio exports: {id, title, views, impressions, ctr,
    subscribers, browse, suggested, search} (missing where an export does not say)."""
    vids: dict = {}
    by_title: dict = {}

    def row_key(r, idc, tc):
        vid = str(r.get(idc) or "").strip() if idc else ""
        title = str(r.get(tc) or "").strip() if tc else ""
        if not (vid or title) or vid.lower() == "total" or title.lower() == "total":
            return None, vid, title
        k = vid or by_title.get(title.lower()) or title.lower()
        if title:
            by_title.setdefault(title.lower(), k)
        return k, vid, title

    for p in files.get("videos") or []:
        rows = _read_csv(p)
        if not rows:
            continue
        h = list(rows[0].keys())
        tc = _col(h, "video title", "title")
        idc = _col(h, "content", "video id", "video", exclude=("title",))
        vc, ic = _col(h, "views", exclude=("per",)), _col(h, "impressions", exclude=("rate", "%", "ctr"))
        cc = _col(h, "impressions click through rate %", "click through rate", "ctr")
        sc = _col(h, "subscribers gained", "subscribers", exclude=("lost",))
        for r in rows:
            k, vid, title = row_key(r, idc, tc)
            if not k:
                continue
            v = vids.setdefault(k, {"id": vid, "title": title})
            v["title"] = v.get("title") or title
            for name, col in (("views", vc), ("impressions", ic), ("ctr", cc), ("subscribers", sc)):
                val = _f(r.get(col)) if col else None
                if val is not None and v.get(name) is None:
                    v[name] = val
    for p in files.get("browse") or []:
        rows = _read_csv(p)
        if not rows:
            continue
        h = list(rows[0].keys())
        tc = _col(h, "video title", "title")
        idc = _col(h, "content", "video id", "video", exclude=("title",))
        src = _col(h, "traffic source")
        wide = {s: _col(h, f"{s} impressions", f"{s} features impressions", f"{s} videos impressions") for s in _SOURCES}
        ic = _col(h, "impressions", exclude=("rate", "%", "ctr", "browse", "suggested", "search"))
        for r in rows:
            k, vid, title = row_key(r, idc, tc)
            if not k:
                continue
            v = vids.setdefault(k, {"id": vid, "title": title})
            v["title"] = v.get("title") or title
            if src:                         # long: one row per video and traffic source
                name = _key(r.get(src))
                for s, words in _SOURCES.items():
                    if any(w in name for w in words):
                        v[s] = (v.get(s) or 0) + (_f(r.get(ic)) or 0)
            else:
                hit = False
                for s, col in wide.items():
                    if col and _f(r.get(col)) is not None:
                        v[s], hit = _f(r.get(col)), True
                if not hit and ic and _f(r.get(ic)) is not None:   # a browse-only export
                    v["browse"] = _f(r.get(ic))
    return [v for v in vids.values() if v.get("title") or v.get("id")]


def video_measures(v: dict) -> dict:
    """CTR (%), views per impression, browse and suggested share of impressions, subscribers per 100 views."""
    imp, views = v.get("impressions"), v.get("views")
    ctr = v.get("ctr")
    out = {"ctr": ctr if ctr is not None else (100 * views / imp if imp and views is not None else None),
           "views_per_impression": (views / imp) if imp and views is not None else None,
           "browse_share": (v["browse"] / imp) if imp and v.get("browse") is not None else None,
           "suggested_share": (v["suggested"] / imp) if imp and v.get("suggested") is not None else None,
           "subs_per_100_views": (100 * v["subscribers"] / views) if views and v.get("subscribers") is not None else None}
    return {k: (round(x, 4) if isinstance(x, float) else x) for k, x in out.items()}


def _ranks(xs: list) -> list:
    order = sorted(range(len(xs)), key=lambda i: xs[i])
    r = [0.0] * len(xs)
    i = 0
    while i < len(order):
        j = i
        while j + 1 < len(order) and xs[order[j + 1]] == xs[order[i]]:
            j += 1
        for k in range(i, j + 1):
            r[order[k]] = (i + j) / 2
        i = j + 1
    return r


def spearman(a: list, b: list) -> float:
    if len(a) < 3:
        return 0.0
    ra, rb = _ranks(a), _ranks(b)
    ma, mb = sum(ra) / len(ra), sum(rb) / len(rb)
    num = sum((x - ma) * (y - mb) for x, y in zip(ra, rb))
    den = math.sqrt(sum((x - ma) ** 2 for x in ra) * sum((y - mb) ** 2 for y in rb))
    return num / den if den else 0.0


def winning_scores(videos: list, cfg: Optional[dict] = None) -> list:
    """One "winning" number per video: the [feedback.winning] measures, each scaled
    across the videos (z-scores; a missing one counts as the average), weighted."""
    win = (cfg or load())["feedback"].get("winning") or {}
    out = [0.0] * len(videos)
    for m, wt in win.items():
        xs = [v["measures"].get(m) for v in videos]
        have = [x for x in xs if x is not None]
        if len(have) < 3:
            continue
        mu = sum(have) / len(have)
        sd = math.sqrt(sum((x - mu) ** 2 for x in have) / len(have)) or 1.0
        for i, x in enumerate(xs):
            out[i] += _num(wt, 0) * (((x if x is not None else mu) - mu) / sd)
    return out


def nudge(base: dict, rho: dict, cfg: Optional[dict] = None) -> dict:
    """Each weight moved toward what correlates with winning: base x (1 + step x rho),
    kept within max_change of its base, then scaled to add up to 1."""
    fb = (cfg or load())["feedback"]
    step, cap = _num(fb.get("step"), 0.5), _num(fb.get("max_change"), 0.05)
    raw = {d: min(base[d] + cap, max(max(0.0, base[d] - cap), base[d] * (1 + step * rho.get(d, 0.0)))) for d in DIMENSIONS}
    total = sum(raw.values()) or 1.0
    return {d: round(v / total, 3) for d, v in raw.items()}


def write_learned(new: dict, note: dict, cfg_path: Optional[str] = None) -> bool:
    """Rewrite only the LEARNED WEIGHTS block of the config file."""
    p = cfg_path or path()
    try:
        with open(p, encoding="utf-8") as f:
            txt = f.read()
        block = (f"{LEARNED_BEGIN} (written by the feedback loop; delete this block to use the weights above) ----\n"
                 "[scoring.learned]\n"
                 + "".join(f"{k} = {json.dumps(v)}\n" for k, v in note.items())
                 + "".join(f"{d} = {new[d]}\n" for d in DIMENSIONS)
                 + LEARNED_END)
        i, j = txt.find(LEARNED_BEGIN), txt.find(LEARNED_END)
        txt = (txt[:i] + block + txt[j + len(LEARNED_END):]) if i >= 0 and j > i else (txt.rstrip("\n") + "\n\n" + block + "\n")
        with open(p, "w", encoding="utf-8") as f:
            f.write(txt)
        return True
    except Exception as e:  # noqa: BLE001
        logger.warning(f"⚠️ Could not write the learned weights into {os.path.basename(p)}: {e}")
        return False


def _signature(files: dict) -> str:
    parts = []
    for k in ("videos", "browse"):
        for p in files.get(k) or []:
            try:
                parts.append(f"{os.path.basename(p)}:{int(os.path.getmtime(p))}:{os.path.getsize(p)}")
            except OSError:
                pass
    return "|".join(parts)


def feedback_run(score_titles: Optional[Callable[[list], dict]] = None, cfg: Optional[dict] = None,
                 force: bool = False) -> dict:
    """Read the Studio exports (when they exist), measure each published video, flag
    the ones whose angle was not distinct enough, and nudge the weights toward what is
    winning. `score_titles(titles) -> {title: {dimension: 0-5}}` scores published titles
    on the five things (cached, so only new titles cost a call). Runs again only when
    the exports change (or force). Returns the report (the last one when nothing changed)."""
    c = cfg or load()
    fb = c["feedback"]
    if not fb.get("enabled", True):
        return {"ran": False, "why": "the feedback loop is off in channel_performance.toml"}
    files = find_files(c)
    if not files["videos"]:
        return {"ran": False, "why": f"no Studio exports in {data_dir(c) or '(no folder set)'}"}
    state = _load_state()
    sig = _signature(files)
    if not force and state.get("signature") == sig and state.get("report"):
        return {**state["report"], "ran": False, "cached": True}
    videos = parse_studio(files)
    for v in videos:
        v["measures"] = video_measures(v)
    flags = []
    share_cap, ctr_cap = _num(fb.get("flag_suggested_share"), 0.7), _num(fb.get("flag_ctr"), 1.5)
    for v in videos:
        m = v["measures"]
        if (m.get("suggested_share") is not None and m["suggested_share"] > share_cap
                and m.get("ctr") is not None and m["ctr"] < ctr_cap):
            flags.append({"title": v.get("title") or v.get("id"), "suggested_share": round(m["suggested_share"], 3),
                          "ctr": round(m["ctr"], 2), "impressions": v.get("impressions"),
                          "why": f"suggested impressions over {share_cap:.0%} of the total and CTR under {ctr_cap:g}%: "
                                 "the angle was not distinct enough"})
    views = sorted(v["views"] for v in videos if v.get("views") is not None)
    report = {"ran": True, "files": [os.path.basename(p) for k in ("videos", "browse") for p in files[k]],
              "videos": len(videos), "median_views": views[len(views) // 2] if views else None,
              "videos_table": [{"title": v.get("title") or v.get("id"), "impressions": v.get("impressions"),
                                "views": v.get("views"), **{k: v["measures"].get(k) for k in
                                ("ctr", "views_per_impression", "browse_share", "suggested_share", "subs_per_100_views")}}
                               for v in videos],
              "flags": flags, "changes": [], "weights": weights(c), "at": time.strftime("%Y-%m-%d %H:%M")}
    if not any(v["measures"].get("suggested_share") is not None for v in videos):
        report["note"] = "The exports have no suggested-impressions column, so no video could be checked for the flag."
    usable = [v for v in videos if (v.get("impressions") or 0) >= _num(fb.get("min_impressions"), 100) and v.get("title")]
    need = int(_num(fb.get("min_videos"), 8))
    if len(usable) < need:
        report["why_no_nudge"] = f"{len(usable)} videos with enough impressions (needs {need})"
    elif score_titles is None:
        report["why_no_nudge"] = "no title scorer"
    else:
        cache = state.get("title_scores") or {}
        new_titles = [v["title"] for v in usable if v["title"] not in cache]
        if new_titles:
            try:
                got = score_titles(new_titles) or {}
                for t, sc in got.items():
                    if isinstance(sc, dict):
                        cache[t] = {d: _clamp(sc.get(d)) for d in DIMENSIONS}
            except Exception as e:  # noqa: BLE001
                report["why_no_nudge"] = f"the published titles could not be scored: {str(e)[:160]}"
        scored = [v for v in usable if v["title"] in cache]
        state["title_scores"] = cache
        if "why_no_nudge" in report:
            pass
        elif len(scored) < need:
            report["why_no_nudge"] = f"only {len(scored)} published titles scored (needs {need})"
        else:
            win = winning_scores(scored, c)
            rho = {d: round(spearman([cache[v["title"]][d] for v in scored], win), 3) for d in DIMENSIONS}
            base = base_weights(c)
            new = nudge(base, rho, c)
            before = weights(c)
            report["changes"] = [{"dimension": d, "base": round(base[d], 3), "from": round(before[d], 3), "to": new[d],
                                  "correlation": rho[d],
                                  "why": f"{'+' if rho[d] >= 0 else ''}{rho[d]:.2f} correlation with winning across "
                                         f"{len(scored)} videos"} for d in DIMENSIONS]
            note = {"updated": report["at"], "videos": len(scored), "files": ", ".join(report["files"])[:300]}
            report["written"] = write_learned(new, note)
            report["weights"] = new
            _cache["key"] = None
    state.update(signature=sig, report=report)
    _save_state(state)
    for ch in report["changes"]:
        logger.info("📈 Weight %s: %.3f → %.3f (%s)", ch["dimension"], ch["from"], ch["to"], ch["why"])
    for fl in flags:
        logger.info("🚩 %s: %s", str(fl["title"])[:70], fl["why"])
    return report


def last_report() -> dict:
    return _load_state().get("report") or {}


# ---- avatar share, title endings, money advice, thumbnail variety ----------
# One place for the four channel rules added after the v2 script rules. Callers
# (the explainer, the idea scorer, thumbnail generation, upload details) use
# these functions. They do not keep a second copy of the rules.

AVATAR_DEFAULT_PCT = 5
AVATAR_HOLD_SECONDS = 20.0
AVATAR_DEFAULT_KEY = "default"
# Percent of runtime. "default" is the minimum (about 5%). A number is a user
# override. The older explainer keys (brief, little, some, lots, mine) still
# resolve, so a share already saved on a project keeps its percent.
AVATAR_SHARE_PCT = {
    "default": AVATAR_DEFAULT_PCT,
    "mine": 0,
    "brief": 10, "10": 10,
    "little": 15, "15": 15,
    "20": 20,
    "25": 25,
    "some": 30, "30": 30,
    "40": 40,
    "lots": 50, "50": 50,
}
# Steps the episode control offers, in order. "mine" is "only where I put it".
AVATAR_SHARE_CHOICES = ("default", "mine", "10", "15", "20", "25", "30", "40", "50")

DEPRIORITY_POINTS = 15

# Last words that count as a title ending. Short function words stay, so
# "Here is Why" stays three words and can match another title's ending.
_TITLE_ENDING_WORDS = 3

_MONEY_ADVICE_RE = re.compile(
    r"\bcheck your fund\b"
    r"|\binvest in\b"
    r"|\byour portfolio\b"
    r"|\bbuy\b"
    r"|\bsell\b",
    re.I,
)

_PROMO_RE = re.compile(r"\bgrok bot\b|\bproduct promo\b", re.I)
_LIFESTYLE_RE = re.compile(
    r"\b(?:morning routine|daily routine|night routine|lifestyle how-?to|life hack)\b",
    re.I,
)

# Named people a thumbnail must not render as a realistic AI face. Roz's own
# supplied photos are not in this list.
_REAL_PERSON_RE = re.compile(
    r"\b(?:elon(?:\s+musk)?|musk|sam altman|altman|mark zuckerberg|zuckerberg|"
    r"jensen huang|donald trump|joe biden|tim cook|satya nadella|sundar pichai|"
    r"demis hassabis|dario amodei)\b"
    r"|\b(?:photorealistic|realistic)\b[^.]{0,40}\b(?:portrait|photo|face|likeness|image)\b"
    r"|\b(?:portrait|photo|face|likeness)\b[^.]{0,40}\b(?:photorealistic|realistic)\b",
    re.I,
)

THUMBNAIL_LAYOUTS = ("big_number", "headline_text", "mystery_scene", "comparison")
THUMBNAIL_COLOR_SCHEMES = (
    {"id": "navy_gold", "background": "deep navy, darker at the edges, with one gold highlight. Not a crimson-red field."},
    {"id": "teal_charcoal", "background": "charcoal with a teal rim light. Not a crimson-red field."},
    {"id": "blue_amber", "background": "a blue and amber split. Not an all-red field."},
    {"id": "forest_cream", "background": "forest green fading into warm cream. Not a crimson-red field."},
    {"id": "violet_white", "background": "violet dusk with white type. Not a crimson-red field."},
)


def channel_promise_rule() -> str:
    """The one promise for the idea generator and every script prompt."""
    return ("CHANNEL PROMISE: AI news for people outside tech, from two software insiders. "
            "Every idea and every script serves that promise.")


def deprioritize_rule() -> str:
    """Product promos and lifestyle how-tos rank behind a news story."""
    return ("DEPRIORITIZE product promos (for example Grok Bot) and lifestyle how-tos "
            "(a routine, a habit, or a life hack with no news stake). They can be a fact inside a news story. "
            "They are not the episode, and they score behind a news story with a stake for someone outside tech.")


def money_advice_rule() -> str:
    """Roz does not tell the viewer what to do with money."""
    return ("NO MONEY ADVICE. Roz does not give money or investing advice. Do not say \"check your fund\", "
            "\"invest in\", \"your portfolio\", or tell the viewer to buy or sell. Report what a company, a fund, "
            "or a market did. The viewer decides.")


def one_story_rule() -> str:
    """A script is one story. The ending returns to the hook."""
    return ("ONE STORY, NOT A LIST. Build the script as one story: a beginning, a turn, and an ending that "
            "returns to the hook (the same person, number, or example the hook opened on). It is not a list of "
            "topics, tips, or chapters that could stand alone. On a ranked-list episode each item is a turn in "
            "that one story. Do not write the boilerplate outro.")


def avatar_placement_rule() -> str:
    """Where the HeyGen avatar may appear. The explainer, B-roll plan, and thumbnails use this.

    Real filmed footage of Roz is optional. The pipeline does not ask for it and does not
    warn when none was filmed. Her narration plays over the opening either way.
    """
    return (f"AVATAR PLACEMENT: the first {int(AVATAR_HOLD_SECONDS)} seconds are the concrete example "
            "(a headline, a screenshot, or a scene) with Roz's narration. The HeyGen avatar stays out of "
            "that opening and out of thumbnails, then comes in briefly after the hook. One of those moments "
            f"is her short verdict, and that time counts inside the default share of about {AVATAR_DEFAULT_PCT} "
            "percent of runtime. It is not extra time. A higher avatar_share, set by the user, raises the cap. "
            "Real filmed footage of Roz is optional. Do not ask for it, and do not warn when none was filmed.")


def _avatar_token(value) -> str:
    return str(value if value is not None else "").strip().lower().rstrip("%").strip()


def avatar_share_key(value=None, saved=None) -> str:
    """The avatar_share key in use. An explicit value wins, then a saved one, else \"default\"."""
    for raw in (value, saved):
        key = _avatar_token(raw)
        if key in AVATAR_SHARE_PCT:
            return key
    return AVATAR_DEFAULT_KEY


def avatar_share_pct(value=None, saved=None) -> int:
    """Percent of runtime for the HeyGen avatar. Missing or \"default\" is 5. \"20\" is 20."""
    return AVATAR_SHARE_PCT[avatar_share_key(value, saved)]


def window_is_verdict(window: dict) -> bool:
    """A short moment where Roz states what she thinks. The avatar is allowed here, inside the cap."""
    if not isinstance(window, dict):
        return False
    if window.get("verdict") is True:
        return True
    blob = " ".join(str(window.get(k) or "") for k in ("role", "kind", "label", "idea")).lower()
    return "verdict" in blob


def cap_avatar_windows(windows, duration: float, pct: float, hold: float = AVATAR_HOLD_SECONDS,
                       intro_disclosure_seconds: float = 0) -> list:
    """Avatar windows after the hold, within pct percent of runtime.

    Nothing starts before `hold` seconds (the first 20). A window that crosses
    the hold starts at the hold. When pct is above 0, total screen time is cut
    to that share. A verdict moment is kept ahead of other windows, and its time
    counts inside the share. pct 0 (\"only where I put it\") still applies the hold
    and does not apply a percent cap. The input windows are not mutated.

    intro_disclosure_seconds is the fixed HeyGen line at the front of the channel
    intro. That bookend is not a narration window, so those seconds are not added
    to the used time and they do not shrink the share.
    """
    del intro_disclosure_seconds  # excluded from the budget on purpose
    try:
        duration = max(0.0, float(duration or 0))
    except (TypeError, ValueError):
        duration = 0.0
    try:
        pct_n = float(pct)
    except (TypeError, ValueError):
        pct_n = float(AVATAR_DEFAULT_PCT)
    try:
        hold_n = max(0.0, float(hold))
    except (TypeError, ValueError):
        hold_n = AVATAR_HOLD_SECONDS
    kept = []
    for raw in windows or []:
        if not isinstance(raw, dict):
            continue
        if str(raw.get("role") or "") == "disclosure" or str(raw.get("bookend") or "") in ("intro", "disclosure") \
                or raw.get("exclude_from_cap"):
            continue
        try:
            t0, t1 = float(raw.get("t0") or 0), float(raw.get("t1") or 0)
        except (TypeError, ValueError):
            continue
        t0 = max(t0, hold_n)
        if t1 - t0 < 0.3:
            continue
        kept.append({**raw, "t0": round(t0, 3), "t1": round(t1, 3)})
    kept.sort(key=lambda w: (1 if window_is_verdict(w) else 0, w["t0"], w["t1"]))
    if pct_n <= 0 or duration <= 0:
        # pct 0 is "only where I put it". A missing runtime still clears the
        # first 20 seconds and does not throw the later windows away.
        return kept
    budget = duration * pct_n / 100.0
    total = sum(w["t1"] - w["t0"] for w in kept)
    while kept and total > budget + 0.05:
        span = kept[0]["t1"] - kept[0]["t0"]
        overflow = total - budget
        if span - overflow >= 0.4:
            kept[0] = {**kept[0], "t0": round(kept[0]["t0"] + overflow, 3)}
            total = budget
        else:
            total -= span
            kept.pop(0)
    return kept


def title_ending(title: str, words: int = _TITLE_ENDING_WORDS) -> str:
    """The normalized last words of a title, used to spot a repeated ending."""
    parts = [w for w in _norm(title).split() if w]
    if len(parts) < 2:
        return ""
    return " ".join(parts[-max(2, words):])


def title_ending_notes(title: str, recent_titles=None) -> list:
    """Advisory flags when this title's ending matches a recent title.

    Empty when the ending is new, or when no recent titles were passed.
    This does not reject or replace a title. title_problems() does not call it.
    """
    end = title_ending(title)
    if not end:
        return []
    me = _norm(title)
    hits = []
    for other in recent_titles or []:
        if title_ending(str(other)) != end:
            continue
        if _norm(other) == me:
            continue
        hits.append(" ".join(str(other).split())[:140])
        break
    if not hits:
        return []
    return [f'ending "{end}" repeats "{hits[0]}". Advisory only: this does not replace the title.']


def money_advice_flags(text: str) -> list:
    """Lines that give money or investing advice, and the phrase that matched.

    Each item is {\"line\", \"phrase\"}. A line with no such phrase is not listed.
    """
    out = []
    for raw in re.split(r"[\n\r]+|(?<=[.!?])\s+", text or ""):
        line = " ".join(raw.split())
        if not line:
            continue
        found = []
        for match in _MONEY_ADVICE_RE.finditer(line):
            phrase = match.group(0).lower()
            if phrase not in found:
                found.append(phrase)
        if found:
            out.append({"line": line[:400], "phrase": found[0], "phrases": found})
    return out


def idea_depriority_reason(idea: dict) -> str:
    """Why an idea ranks behind the others, or \"\" when it does not."""
    if not isinstance(idea, dict):
        return ""
    blob = " ".join(str(idea.get(k) or "") for k in ("title", "title_b", "claim", "angle", "format", "cold_open"))
    if _PROMO_RE.search(blob):
        return "product promo (for example Grok Bot); the channel is AI news, not a product pitch"
    if _LIFESTYLE_RE.search(blob):
        return "lifestyle how-to; the channel is AI news for people outside tech"
    return ""


def pick_thumbnail_look(last_layout: str = "", last_scheme: str = "", index: int = 0) -> dict:
    """The next thumbnail layout and color scheme.

    Skips last_layout and last_scheme when another choice exists, so a batch
    does not repeat the previous thumbnail's layout or its color scheme.
    """
    layouts = list(THUMBNAIL_LAYOUTS)
    schemes = list(THUMBNAIL_COLOR_SCHEMES)
    start = int(index or 0)
    layout = layouts[start % len(layouts)]
    for step in range(len(layouts)):
        cand = layouts[(start + step) % len(layouts)]
        if cand != (last_layout or ""):
            layout = cand
            break
    scheme = schemes[start % len(schemes)]
    for step in range(len(schemes)):
        cand = schemes[(start + step) % len(schemes)]
        if cand["id"] != (last_scheme or ""):
            scheme = cand
            break
    return {"layout": layout, "scheme": scheme["id"], "background": scheme["background"]}


def vary_thumbnail_plans(n: int, last_layout: str = "", last_scheme: str = "") -> list:
    """n thumbnail plans. None repeats the previous plan's layout or color scheme."""
    out = []
    prev_layout, prev_scheme = last_layout or "", last_scheme or ""
    for i in range(max(0, int(n))):
        look = pick_thumbnail_look(prev_layout, prev_scheme, i)
        # pick_thumbnail_look skips the previous one, then the next index may
        # land on it again. Walk forward until this plan differs from the last.
        if out and (look["layout"] == prev_layout or look["scheme"] == prev_scheme):
            for step in range(1, len(THUMBNAIL_LAYOUTS) * len(THUMBNAIL_COLOR_SCHEMES)):
                nxt = pick_thumbnail_look(prev_layout, prev_scheme, i + step)
                if nxt["layout"] != prev_layout and nxt["scheme"] != prev_scheme:
                    look = nxt
                    break
        out.append(look)
        prev_layout, prev_scheme = look["layout"], look["scheme"]
    return out


_OTHER_PERSON_RE = re.compile(
    r"\b(?:elon(?:\s+musk)?|musk|sam altman|altman|mark zuckerberg|zuckerberg|"
    r"jensen huang|donald trump|joe biden|tim cook|satya nadella|sundar pichai|"
    r"demis hassabis|dario amodei)\b",
    re.I,
)


def thumbnail_real_person_flags(text: str, supplied_roz_photo: bool = False) -> list:
    """Phrases that ask for a realistic AI image of a real person.

    Empty when the text does not. An approved photo of Roz is not an AI image,
    so it is not flagged (pass supplied_roz_photo=True when that photo is used).
    A named person other than Roz, such as an AI-generated Elon, still is.
    A flag means the thumbnail must keep YouTube's altered-content disclosure on.
    """
    found, seen = [], set()
    for match in _REAL_PERSON_RE.finditer(text or ""):
        phrase = " ".join(match.group(0).split()).lower()
        if supplied_roz_photo and not _OTHER_PERSON_RE.search(phrase):
            continue
        if phrase not in seen:
            seen.add(phrase)
            found.append(phrase)
    return found


def thumbnail_needs_disclosure(text: str = "", flagged: bool = False) -> bool:
    """YouTube's altered-content disclosure stays on for this channel.

    The HeyGen avatar and the generated images are AI, so the flag defaults on.
    A realistic AI image of a real person, if one is used anyway, is another
    reason it cannot be turned off. `text` and `flagged` record that reason
    for the caller; the answer here is still on.
    """
    if flagged or thumbnail_real_person_flags(text):
        return True
    return True


def read_thumbnail_layout_state(path: str) -> dict:
    """{\"layout\", \"scheme\", \"photo\"} last used, or empty strings when the file is missing."""
    empty = {"layout": "", "scheme": "", "photo": ""}
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return dict(empty)
    if not isinstance(data, dict):
        return dict(empty)
    return {"layout": str(data.get("layout") or ""), "scheme": str(data.get("scheme") or ""),
            "photo": str(data.get("photo") or "")}


def write_thumbnail_layout_state(path: str, layout: str, scheme: str = "", photo: str = "") -> None:
    """Remember the last thumbnail layout, color scheme, and Roz photo so the next one differs."""
    folder = os.path.dirname(path)
    if folder:
        os.makedirs(folder, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"layout": layout or "", "scheme": scheme or "", "photo": photo or ""}, f)


# Approved stills of Roz for thumbnails. Photo files stay out of git.
# Set SCRIPTCRAFT_ROZ_PHOTOS to use another folder. An empty folder is normal:
# thumbnails then stay visual, with no avatar and no warning.
ROZ_PHOTO_EXTS = (".jpg", ".jpeg", ".png", ".webp")
ROZ_PHOTO_NOTE = ("Thumbnails are visual only until approved Roz photos are added to the photo folder.")


def default_roz_photo_dir() -> str:
    """scriptcraft-app-v3/data/roz_photos, next to this app."""
    here = os.path.dirname(os.path.abspath(__file__))
    return os.path.normpath(os.path.join(here, "..", "..", "data", "roz_photos"))


def roz_photo_dir(override: Optional[str] = None) -> str:
    """The folder of approved Roz photos. An explicit path, then SCRIPTCRAFT_ROZ_PHOTOS, then the default."""
    chosen = (override or os.environ.get("SCRIPTCRAFT_ROZ_PHOTOS") or "").strip()
    return chosen or default_roz_photo_dir()


def list_roz_photos(folder: Optional[str] = None) -> list:
    """Approved photo files in the library, by name. Empty when the folder is missing or has none."""
    root = roz_photo_dir(folder)
    if not os.path.isdir(root):
        return []
    names = []
    for name in sorted(os.listdir(root)):
        if name.startswith("."):
            continue
        if os.path.splitext(name)[1].lower() in ROZ_PHOTO_EXTS and os.path.isfile(os.path.join(root, name)):
            names.append(os.path.join(root, name))
    return names


def assign_roz_photos(n: int, photos, last_used: str = "") -> list:
    """One photo per thumbnail. The same photo is not used back to back when another exists.

    An empty library returns empty strings, which means a visual thumbnail with no person
    and no avatar. A library of one photo may repeat, because there is no other photo.
    """
    files = [str(p) for p in photos or [] if str(p).strip()]
    count = max(0, int(n))
    if not files:
        return [""] * count
    last = os.path.basename(str(last_used or ""))
    start = 0
    for i, path in enumerate(files):
        if os.path.basename(path) != last:
            start = i
            break
    out = []
    for i in range(count):
        choice = files[(start + i) % len(files)]
        if out and os.path.basename(choice) == os.path.basename(out[-1]) and len(files) > 1:
            choice = files[(start + i + 1) % len(files)]
        out.append(choice)
    return out


def roz_photo_library_note(photos) -> str:
    """One gentle line when the library is empty. Nothing when photos are there.

    Not a warning: the pipeline does not block, and it does not ask for footage.
    """
    if photos:
        return ""
    return ROZ_PHOTO_NOTE
