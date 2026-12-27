"""Three hooks and three titles for a new script (user, 2026-12-01): "The last
hook ... was awful -- every script it generates need to give me three hooks to
choose from, I choose which hook, and it ends up being the FINAL HOOK in the
returned script" and "I also need to choose from three titles during script
creation as well".

After the writer finishes, one Claude call reads the script and writes three
hooks (three angles, each with its own still-image prompt and the claims to
verify) and three titles. The create run waits for the pick; the chosen hook
replaces the spoken text of the script's FINAL HOOK (its image and VERIFY lines
too), and the chosen title replaces the working title.
"""
from __future__ import annotations

import json
import re
from typing import Optional

from . import channel_performance
from .pro_script_writer import GROK_IMAGINE_STYLE_TAG, PLAIN_SPEECH_RULES
from .youtube_search_ready import title_search_flags

MODEL = "claude-opus-5-6"       # 2026-12-27: the script generator moved to Opus 5.6
EFFORT = "high"                 # the hook and title decide the video (user 2026-12-01)
SCRIPT_CHARS = 60000            # of the script sent to Claude
BRIEF_CHARS = 16000             # of the brief, when the script is not written yet
HOOK_COUNT = 6                  # user 2026-12-01: "maybe select from 6 hooks"
TITLE_COUNT = 3

SCHEMA = {
    "type": "object", "additionalProperties": False, "required": ["hooks", "titles"],
    "properties": {
        "hooks": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["angle", "text", "payoff", "image", "verify"],
            "properties": {"angle": {"type": "string"}, "text": {"type": "string"}, "payoff": {"type": "string"},
                           "image": {"type": "string"}, "verify": {"type": "array", "items": {"type": "string"}}}}},
        "titles": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["title", "why"],
            "properties": {"title": {"type": "string"}, "why": {"type": "string"}}}},
    },
}

_AFTER = ("The script is finished. Write SIX different hooks and THREE different titles for it. The creator "
          "picks one of each. Use only facts, numbers, names and claims that are in the SCRIPT.")
_BEFORE = ("The script is NOT written yet. The creator picks the hook and the title FIRST, and the writer then builds "
           "the whole script around them: it opens on the hook word for word and delivers what the title promises. "
           "So these two decide the video. Write SIX different hooks and THREE different titles from the TITLE IDEA "
           "and the BRIEF. Use only facts, numbers, names and claims that are in the BRIEF, plus common knowledge a general viewer already has.")

SYSTEM = """You write the opening hook and the title of a YouTube video for the @AIwithRoz channel: AI videos for a general audience that teach something and take a side. {mode} WHEN THE VIDEO IS A PRIMER (the brief says \"PRIMER FOR A BEGINNER\", or it asks to explain or teach the subject to someone who does not understand it or fears it): every hook opens on the learner's own question or a real moment with that person, at the occasion the brief names when it names one; it has no statistic, no survey, no layoff count and no company news; it ends on the question the video answers; and it never promises what the viewer will learn or have by the end. Every title says what that person will finally understand, in their words.

THE CHANNEL'S VOICE: matter of fact. Facts first, then the take, said plainly. Teach something. Never cute: no metaphors, analogies, nicknames, wordplay, puns, jokes, or dramatic one-line flourishes. Name every thing by its real name.

HOOKS
The hook is the first thing the viewer hears: about 15 seconds of the host's voice over one still image, before the logo sting. It decides whether they stay.
WHO IS LISTENING: a general viewer who uses AI but has never heard this topic's insider terms. The hook speaks from that viewer's world.
- The hook sets up the WHOLE video: the main question the title and the brief promise to answer (for a video on how to read AI benchmarks: which test scores matter for you). It is never one detail from inside the video.
- THE POINT IS THE BIGGEST CONSEQUENCE (the creator, 2026-12-11: a script "buried the lead" and scripts were "picking the wrong point to focus on and not the ones that are most consequential"). Before you write, find the story's largest real effect: who gains or loses beyond the people in it (competitors, investors, customers, workers, the viewer), what changes for them (money, an investment, a job, a company's ability to compete, a price, safety), and how large it is. Every hook and every title is about that effect, each from its own angle, and names the group it lands on. A process point ("no rule was published", "nobody knows the criteria", "it is not transparent", "the sources are unnamed", "questions remain") is never the hook's turn, its question, or a title. Wrong: "The C I A published zero rules for picking them. How does a company qualify?" Right: "Five AI labs now get C I A intelligence on China. Every other lab competes without it."
- Use only names and terms that viewer already knows: well-known companies and products (ChatGPT, Google, OpenAI, Anthropic), money, time, their job, and things they have seen (a launch chart, an ad's claim). NO test names, acronyms, model version numbers, index names or jargon they have not heard of ("SWE-bench", "GDPval", "MMLU", "the Intelligence Index"), unless the brief says the viewer already knows it. Those belong in the chapters, where the script explains them.
- {length}
- The first sentence has fewer than 12 words and states something concrete from the viewer's world. No warm-up.
- At least two proof points come early: sentences that each carry a number or a name the viewer knows ("OpenAI says it.", "You pay twenty dollars a month for an AI plan.").
- Then the take, said as a plain statement ("Most of those scores are not about you."), never as "I think" or "maybe": the opening 15 seconds has no hedges.
- Open exactly ONE question the video answers later, said plainly. The LAST sentence is that open question or the tension itself ("So can you believe him?"), or a concrete stake (the job, the money, the safety, the time). It is not a promise of what the viewer will learn. The channel name never comes before it. In "payoff", say {payoff}.
- Six different angles, one each, named in "angle": "The claim" (what the viewer keeps hearing, such as every company saying its model is best), "The stakes" (what the viewer wins or loses: money, time, a job, trust), "The fit" (the right tool for one person is the wrong tool for another), "The take" (the host's opinion on the main question), "The question" (the question the viewer is already asking, which the video answers), "The promise" (the concrete stake the viewer is left holding; on a tutorial or how-to only, the result they get).
- Never invent a specific number, score, date or quote. Common knowledge a general viewer already has (well-known companies and products, everyday prices such as a twenty dollar monthly plan) is fine.

HOOK CRAFT (what keeps viewers past the first 15 seconds)
- Confirm the click, then open one question. Three beats in about 15 seconds: (1) the familiar thing, in the title's own terms, so the viewer knows they clicked the right video (first 3 seconds); (2) the turn: the gap between what they assume and what is true, the "wait, what?" moment (by 10 seconds); (3) the last beat is the open question or the stake, not a promise of what they will learn. On a tutorial or how-to, that beat may name the result. One subject, one question.
- It must FLOW when read aloud. Vary the sentence length: a longer setup, then a short punch of two to five words ("They cannot all win."). End each sentence on its strongest word. No list of three adjectives, no filler.
- Do not lean on one word. Use a content word at most twice. After that, say "them", "it", "these", or build the sentence another way. (A hook that said "scores" four times in five sentences read as clumsy; the creator rewrote it.)
- Clever, never corny: one sharp turn of logic, such as a reversal ("thirty numbers, three that matter"), a contrast of sizes, or a last line that answers the first. No puns, jokes, rhymes or metaphors.
- Each sentence is one picture the opening animation can show: a launch chart, a row of logos, a number. It works on mute.
- Avoid the four hook killers: delay (a warm-up), confusion (two ideas, or a term the viewer does not know), irrelevance (about the companies, not about the viewer), and no tension (nothing at stake, no open question).
- Before you answer, read each hook aloud in your head. Rewrite any that stumbles, repeats a word, sounds like an ad, or could open any other video.
{examples}- Never: a metaphor or a nickname ("the scoreboard lies", "four weapons", "the front door"), "in this video", "welcome", "today we", "imagine", "picture this", "have you ever wondered", "buckle up", "let's dive in", "game changer", "you won't believe", "spoiler", "here is the thing". Not a list of what is coming.
- The host's voice is read aloud by an avatar: NO contractions ("do not", "it is", never "don't", "it's"); NO em-dashes, en-dashes or arrows (use commas and periods); numbers and names spelled the way they are spoken ("sixty five", "G P T five", "Notebook L M").
- If a CURRENT HOOK is given, the creator found it weak. Do better, and do not reuse its opening.

PLAIN SPEECH RULES for the hooks:
""" + PLAIN_SPEECH_RULES + """

For each hook:
- image: one complete image prompt for its still. One feasible shot of the hook's literal subject: a named public figure as an illustrative photo-style portrait, a company the hook is about as its logo, or the real place or object. No allegories (ropes, jars, marbles, glowing threads, scales, doors, bridges). No numbers or words painted into it. Do not add a style tag; it is added for you.
- verify: each specific number, date, price, ranking or legal claim the hook states, as one short line naming what to confirm and how it is spoken. An empty list when there is none.

TITLES
- 3 titles. Christian chooses the final title. These are options. Do not silently replace a title he already picked. Flag a problem in "why"; leave the title text as the option.
- 55 to 65 characters, never over 70. The subject words go in the first 40 characters.
- Use the words a news searcher types. Do not shorten "intelligence" to "Intel".
- When the story names more than three companies, use the category noun ("AI labs" or "AI companies"), not a partial list of the names.
- State the take or the fact, plainly, and name the person, product or number the video is built on: "Musk Will Win the AI Race - Here is Why", "Everyone Fears AI Taking Jobs - Nobody Sees the Raise", "The Top AI Score Changes With One Setting". Neutral topic labels ("What Is Grok Bot?") draw far fewer clicks.
- No wordplay, puns, metaphors, or clickbait phrases. Front-load the most interesting word.
- No test names, acronyms or jargon the viewer has not heard of; the companies and products everyone knows are fine.
- Honest: promise only what the video delivers. Keep the list count when it is a numbered list.
- Three different angles (a verdict, who wins or who pays, a number the video is built on). Take the side the video takes.
- Title Case. At most one word in ALL CAPS. No emojis, no hashtags.
- why: one short line on the angle."""


def _enforcer():
    """The hook enforcer (PR #32): its rule text and its checker, or (None, None)."""
    try:
        from .hook_and_summary_agent_client import enforce_hook, hook_enforcer_prompt_clause
        return enforce_hook, hook_enforcer_prompt_clause
    except Exception:
        return None, None


def _length_clause(hook_words=None) -> str:
    """The episode's hook length (PR #28: 25-35 or 40-55 words; Pro default 40-55)."""
    try:
        from .hook_length import HOOK_RANGE_PRO, hook_length_prompt_clause, resolve_hook_words
        return hook_length_prompt_clause(resolve_hook_words(hook_words, default=HOOK_RANGE_PRO))
    except Exception:
        return "40 to 55 words."


# The creator's own hooks teach the generator (user 2026-12-02: "The hook is incredibly
# important ... let's get this right moving forward"). The first ones: the benchmarks
# hook the creator rewrote, and the draft it replaced.
# The 2026-12-02 approved hook ended on "By the end, you will know...". The creator,
# 2026-12-13: that payoff-promise line is cheesy unless the episode is a tutorial.
# The approved hook now ends on the question. The draft in the edit still shows the
# old ending, so the generator can see the line to cut. The draft also still says
# "scores" four times; that repeat is what the repair call is tested against.
SEED_EXAMPLES = {
    "approved": [
        "Every new AI launch comes with a chart of benchmarks. OpenAI, Google and Anthropic all publish these "
        "charts. One chart can list up to thirty of them. Most of them do not measure your work. So which ones "
        "matter for you?",
    ],
    "edits": [
        ("Every new AI launch comes with a chart of scores. OpenAI, Google and Anthropic all publish these charts. "
         "One chart can list thirty scores. Most of them do not measure your work. So which scores matter for you? "
         "By the end, you will know your three scores and how to read them.",
         "Every new AI launch comes with a chart of benchmarks. OpenAI, Google and Anthropic all publish these "
         "charts. One chart can list up to thirty of them. Most of them do not measure your work. So which ones "
         "matter for you?"),
    ],
}


def examples_block(examples: Optional[dict] = None) -> str:
    """The creator's approved hooks and edits, as style models (never topic models)."""
    ex = {"approved": list(SEED_EXAMPLES["approved"]), "edits": list(SEED_EXAMPLES["edits"])}
    for key in ("approved", "edits"):
        for item in (examples or {}).get(key) or []:
            if item and item not in ex[key]:
                ex[key].insert(0, item)
    approved = [a for a in ex["approved"] if str(a).strip()][:8]
    edits = [e for e in ex["edits"] if e and len(e) == 2 and str(e[0]).strip() != str(e[1]).strip()][:4]
    if not approved and not edits:
        return ""
    out = ["", "HOOKS THIS CREATOR WROTE OR APPROVED (match their plain voice, rhythm and flow; never copy their "
           "topic or wording). Do not copy a last line that promises what the viewer will learn "
           "(\"By the end, you will know...\"). Cut that line unless this episode is a tutorial or how-to. "
           "End on the question or the stake:"]
    out += [f'- "{a}"' for a in approved]
    if edits:
        out += ["", "WHAT THE CREATOR CHANGED (a draft, then the version to match; the draft's "
                "\"By the end, you will know\" line is the one to cut unless this episode is a tutorial):"]
        out += [f'- Draft: "{d}"\n  Creator: "{f}"' for d, f in edits]
    return "\n".join(out) + "\n"


def system_prompt(before: bool = False, hook_words=None, examples: Optional[dict] = None,
                  is_tutorial: bool = False) -> str:
    out = SYSTEM.replace("{examples}", examples_block(examples))
    # The channel's title rules (user 2026-12-02), from agent_instructions/channel_performance.toml.
    out = out.replace("\n- why: one short line on the angle.",
                      "\n- why: one short line on the angle.\n\n" + channel_performance.title_rules()
                      + "\n\n" + channel_performance.title_guidance(), 1)
    # The cold open (user 2026-12-02): the claim or the stake in the first 10 seconds, nothing before it.
    # The first words are a showable example (user 2026-12-10). Title guidance above is advisory.
    out = out.replace("\nTITLES\n", f"\nCOLD OPEN (channel rule): each hook's first {channel_performance.cold_open_words()} "
                      "spoken words (about 10 seconds) are a contradiction with a real number or a name. "
                      "A scene, a clip, or a real person starts by 0:20, and the question is spoken by 0:30. "
                      "The hook is all that plays before the channel intro, so its words hold ONE very specific "
                      "example the viewer can see (a named product, person, or event, and what happened), most of all "
                      "on a broad topic: open on the one case, not the category. Specific is not insider: WHO IS "
                      "LISTENING still decides which names the hook may use. "
                      "Nothing comes before them: no intro, no \"welcome back\", no \"in this video\". "
                      "Setup stays under 20 seconds.\n\nTITLES\n", 1)
    out = out.replace("{length}", _length_clause(hook_words)).replace("{mode}", _BEFORE if before else _AFTER).replace(
        "{payoff}", "what the script must show to answer it (one line)" if before
        else "where the script answers it (for example \"Chapter 6: the test the experts threw out\")")
    _check, clause = _enforcer()
    if clause:
        # The same opening rules the Process Script hook agent follows and the enforcer checks.
        out = out.replace("\nPLAIN SPEECH RULES for the hooks:",
                          "\nTHE HOOK ENFORCER checks every hook against these opening rules: "
                          + clause(is_tutorial=is_tutorial)
                          + "\n\nPLAIN SPEECH RULES for the hooks:", 1)
    return out


_COMMON_WORDS = set("""a an and are as at be been but by can do does for from had has have he her his how i if in
into is it its just me more most my no not of on one or our out over so than that the their them then there
these they this those to too up us was we were what when where which who why will with would you your yours
every all any each also only own same some such very once both few here now new get gets""".split())


def _stem(w: str) -> str:
    w = w.lower().strip("'")
    for suf in ("ies", "es", "s"):
        if len(w) > 4 and w.endswith(suf) and not w.endswith("ss"):
            return w[: -len(suf)] + ("y" if suf == "ies" else "")
    return w


def repeated_words(text: str, limit: int = 4) -> list:
    """Content words used `limit` or more times (plural and singular count
    together): [["score", 4]]. User 2026-12-02: "the word 'scores' is repeated over and over"."""
    counts, shown = {}, {}
    for w in re.findall(r"[A-Za-z][A-Za-z'-]+", text or ""):
        st = _stem(w)
        if st in _COMMON_WORDS or len(st) < 3:
            continue
        counts[st] = counts.get(st, 0) + 1
        shown.setdefault(st, w.lower())
    return [[shown[k], n] for k, n in sorted(counts.items(), key=lambda kv: -kv[1]) if n >= limit]


REPAIR_PROMPT = """You edit opening hooks for a YouTube video. Each hook below leans on one word (listed). Rewrite each so no content word appears more than twice: use "them", "it", "these", or build the sentence another way. Keep its meaning, its facts, its angle and its length (within five words). Keep the same plain, spoken voice: no contractions, no dashes, no metaphors, no puns. It must flow when read aloud, with one short punchy sentence. Do not add "by the end", "you will know", "you will learn", or "stick around". Return the hooks in the same order."""
REPAIR_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["hooks"],
                 "properties": {"hooks": {"type": "array", "items": {"type": "string"}}}}

PAYOFF_REPAIR_PROMPT = """You edit opening hooks for a YouTube video that is not a tutorial. Each hook below promises what the viewer will learn ("by the end", "you will know", "you will learn", "stick around to find out", or similar). Rewrite each so that promise is gone. End on the open question or the tension itself (for example "So can you believe him?") or on a concrete stake. Keep the facts, the angle, and the length within five words. Keep the same plain, spoken voice: no contractions, no dashes, no metaphors, no puns. Return the hooks in the same order."""


def repair_repeats(client, hooks: list, usage: Optional[dict] = None) -> list:
    """One short Claude call that rewrites the hooks using a content word three or
    more times. Hooks keep their angle, image and VERIFY lines; a failed call keeps them."""
    bad = [i for i, h in enumerate(hooks) if repeated_words(h.get("text") or "", 3)]
    if not bad or client is None:
        return hooks
    rows = "\n".join(f'{n}. ({", ".join(w for w, _ in repeated_words(hooks[i]["text"], 3))}) {hooks[i]["text"]}'
                     for n, i in enumerate(bad, 1))
    try:
        msg = client.beta.messages.create(
            model=MODEL, max_tokens=4000, system=REPAIR_PROMPT, messages=[{"role": "user", "content": rows}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": REPAIR_SCHEMA}})
        text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
        fixed = [_voice_safe(x) if isinstance(x, str) else "" for x in json.loads(text).get("hooks") or []]
        u = getattr(msg, "usage", None)
        if usage is not None and u is not None:
            for k in ("input_tokens", "output_tokens"):
                usage[k] = usage.get(k, 0) + int(getattr(u, k, 0) or 0)
    except Exception:
        return hooks
    out = [dict(h) for h in hooks]
    for i, new in zip(bad, fixed):
        if new and len(repeated_words(new, 3)) < len(repeated_words(out[i]["text"], 3)) + 1:
            out[i]["text"] = new
    return out


def repair_payoff_promises(client, hooks: list, usage: Optional[dict] = None) -> list:
    """One short Claude call that rewrites a non-tutorial hook ending on a payoff
    promise. A rewrite that still has the phrase is not kept. A failed call keeps
    the hooks, and the checker still flags them."""
    bad = [i for i, h in enumerate(hooks) if channel_performance.payoff_promise_hits(h.get("text") or "")]
    if not bad or client is None:
        return hooks
    rows = "\n".join(f'{n}. ({", ".join(channel_performance.payoff_promise_hits(hooks[i]["text"]))}) {hooks[i]["text"]}'
                     for n, i in enumerate(bad, 1))
    try:
        msg = client.beta.messages.create(
            model=MODEL, max_tokens=4000, system=PAYOFF_REPAIR_PROMPT, messages=[{"role": "user", "content": rows}],
            output_config={"effort": "low", "format": {"type": "json_schema", "schema": REPAIR_SCHEMA}})
        text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
        fixed = [_voice_safe(x) if isinstance(x, str) else "" for x in json.loads(text).get("hooks") or []]
        u = getattr(msg, "usage", None)
        if usage is not None and u is not None:
            for k in ("input_tokens", "output_tokens"):
                usage[k] = usage.get(k, 0) + int(getattr(u, k, 0) or 0)
    except Exception:
        return hooks
    out = [dict(h) for h in hooks]
    for i, new in zip(bad, fixed):
        if new and not channel_performance.payoff_promise_hits(new):
            out[i]["text"] = new
    return out


def check_hook(text: str, *, is_tutorial: bool = False) -> Optional[dict]:
    """The enforcer's verdict on one hook, short enough for the picker: ok, proof
    points found and needed, hedges, the channel name before the payoff, payoff
    promises (empty on a tutorial), words."""
    check, _clause = _enforcer()
    if not check:
        return None
    try:
        r = check(text, hook_words="pro", is_tutorial=is_tutorial)
    except Exception:
        return None
    reps = repeated_words(text)
    promises = list(r.get("payoff_promises") or [])
    return {"ok": bool(r.get("ok")) and not reps, "proof_points": len(r.get("proof_points") or []),
            "proof_points_needed": r.get("proof_points_needed"), "hedges": list(r.get("hedges") or [])[:4],
            "logo_before_payoff": bool(r.get("logo_before_payoff")), "payoff_promises": promises,
            "is_tutorial": bool(is_tutorial), "words": r.get("word_count"),
            "repeats": reps}


_DASHES = [(re.compile(r"(\d)\s*[–—]\s*(\d)"), r"\1 to \2"), (re.compile(r"\s*[—–]\s*"), ", "),
           (re.compile(r"\s*(?:→|->)\s*"), " to ")]


def _voice_safe(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip().strip('"“”')
    for pat, rep in _DASHES:
        text = pat.sub(rep, text)
    return re.sub(r",\s*,", ",", text)


def _image(prompt: str) -> str:
    p = re.sub(r"\s+", " ", str(prompt or "")).strip()
    p = re.sub(r"^\[?GROK IMAGINE[^\]]*\]\s*", "", p, flags=re.I)
    if not p:
        return ""
    tag = GROK_IMAGINE_STYLE_TAG.strip()
    return p if p.endswith(tag) else (p.rstrip(" .") + ". " + tag)


def make_options(client, script: str, title: str, brief: str = "", current: str = "",
                 before: bool = False, hook_words=None, examples: Optional[dict] = None,
                 is_tutorial=None, episode_format: str = "") -> dict:
    """{"hooks": [{angle, text, payoff, image, verify}], "titles": [{title, why}], "usage"}
    from one Claude call (structured output). before=True: from the title idea and
    the brief, before the script is written (the writer then builds on the pick).
    is_tutorial and episode_format follow episode_is_tutorial. A non-tutorial hook
    that promises what the viewer will learn is rewritten once."""
    tutorial = channel_performance.episode_is_tutorial(
        is_tutorial=is_tutorial, format=episode_format, script=script, brief=brief, title=title)
    if before:
        user = (f"TITLE IDEA: {title or '(none)'}\n\n"
                f"BRIEF:\n{(brief or '').strip()[:BRIEF_CHARS] or '(no brief: work from the title idea)'}")
    else:
        current = current if current else current_hook(script)
        user = (f"WORKING TITLE: {title or '(none)'}\n\n"
                + (f"BRIEF:\n{brief.strip()[:4000]}\n\n" if (brief or "").strip() else "")
                + (f"CURRENT HOOK:\n{current}\n\n" if current else "")
                + f"SCRIPT:\n{(script or '')[:SCRIPT_CHARS]}")
    # 📅 The Elon weekly update: every hook starts with the series line, then the week's highlights (elon_weekly.py)
    from . import elon_weekly
    if elon_weekly.wants_weekly(title, (brief or "")[:3000], (script or "")[:3000]):
        user = elon_weekly.hook_rule() + "\n\n" + user
    msg = client.beta.messages.create(
        model=MODEL, max_tokens=16000, system=system_prompt(before, hook_words, examples, is_tutorial=tutorial),
        messages=[{"role": "user", "content": user}],
        thinking={"type": "adaptive"},
        output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}})
    if getattr(msg, "stop_reason", "") == "refusal":
        raise RuntimeError("Claude declined to write hooks for this script.")
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    try:
        got = json.loads(text)
    except ValueError:
        raise RuntimeError("Claude's hooks and titles were not readable. Try again.")
    hooks, seen = [], set()
    for h in got.get("hooks") or []:
        t = _voice_safe(h.get("text"))
        if t and t.lower() not in seen:
            seen.add(t.lower())
            hooks.append({"angle": re.sub(r"\s+", " ", str(h.get("angle") or "")).strip()[:40],
                          "text": t, "payoff": str(h.get("payoff") or "").strip()[:200],
                          "check": check_hook(t, is_tutorial=tutorial),
                          "image": _image(h.get("image")),
                          "verify": [re.sub(r"\s+", " ", str(v)).strip()[:400] for v in (h.get("verify") or []) if str(v).strip()][:4]})
    titles, seen = [], set()
    for t in got.get("titles") or []:
        x = re.sub(r"\s+", " ", str(t.get("title") or "")).strip().strip('"“”')[:100]
        if x and x.lower() not in seen:
            seen.add(x.lower())
            issues = channel_performance.title_problems(x)
            flags = title_search_flags(x, script=script or brief)
            why = str(t.get("why") or "").strip()[:200]
            if issues:
                why = (why + " (⚠️ breaks a channel title rule: " + "; ".join(issues) + ")").strip()
            titles.append({"title": x, "why": why, "issues": issues, "search_flags": flags})
    titles.sort(key=lambda t: bool(t["issues"]))       # a title that breaks a rule goes last
    if not hooks:
        raise RuntimeError("Claude wrote no hooks. Try again.")
    u = getattr(msg, "usage", None)
    usage = {k: int(getattr(u, k, 0) or 0) for k in ("input_tokens", "output_tokens")}
    hooks = repair_repeats(client, hooks[:HOOK_COUNT], usage)
    if not tutorial:
        hooks = repair_payoff_promises(client, hooks, usage)
    for h in hooks:
        h["check"] = check_hook(h["text"], is_tutorial=tutorial)
    return {"hooks": hooks[:HOOK_COUNT], "titles": titles[:TITLE_COUNT], "usage": usage}


# ---------------------------------------------------------------------------
# The FINAL HOOK block in a script
# ---------------------------------------------------------------------------
# The writer's raw form:            Processed scripts:
#   FINAL HOOK:                       ## FINAL HOOK
#   Host:                             **Host:**
#   <spoken hook>                     <spoken hook>
#   [PRODUCTION BEGIN] ...            [PRODUCTION BEGIN] ...

_HEAD = re.compile(r"^\s*(?:#{1,6}\s*)?\**\s*(?:🎯\s*)?FINAL HOOK\s*:?\s*\**\s*:?\s*$", re.I)
_HOST = re.compile(r"^(\s*\**\s*Host\s*\**\s*:\s*\**\s*)(.*)$", re.I)
_STOP = re.compile(r"^\s*(?:\[PRODUCTION BEGIN\]|_{5,}|={5,}|-{5,}|#{1,6}\s|\**\s*(?:Heading|Title|Chapter\s+\d|Script-ID|Script Type)\b)", re.I)
_PROD_END = re.compile(r"^\s*\[PRODUCTION END\]", re.I)
_VERIFY = re.compile(r"^\s*\[VERIFY BEFORE RENDER\]", re.I)
_GROK = re.compile(r"^\s*\[GROK IMAGINE[^\]]*\]", re.I)


def _find(lines: list) -> Optional[tuple]:
    """(head, stop): the FINAL HOOK heading line and the first line after its spoken text."""
    for i, ln in enumerate(lines):
        if _HEAD.match(ln):
            k = i + 1
            while k < len(lines) and not _STOP.match(lines[k]):
                k += 1
            return i, k
    return None


def current_hook(script: str) -> str:
    """The spoken text of the script's FINAL HOOK ('' when it has none)."""
    lines = (script or "").split("\n")
    f = _find(lines)
    if not f:
        return ""
    out = []
    for ln in lines[f[0] + 1:f[1]]:
        m = _HOST.match(ln)
        out.append(m.group(2) if m else ln)
    return re.sub(r"\s+", " ", " ".join(out)).strip()


def _prod_lines(image: str, verify: Optional[list]) -> list:
    out = [f"[VERIFY BEFORE RENDER] {v}" for v in (verify or [])]
    if image:
        out.append(f"[GROK IMAGINE / RESOLVE] {image}")
    return out


def apply_hook(script: str, text: str, image: str = "", verify: Optional[list] = None) -> str:
    """Put `text` in as the FINAL HOOK's spoken words. With `image`, the hook's
    [GROK IMAGINE] line becomes it; with `verify` (a list), the hook's VERIFY lines
    become those (they were about the old hook). A script without a FINAL HOOK
    gets one at the top."""
    text = _voice_safe(text)
    if not text:
        return script
    lines = (script or "").split("\n")
    f = _find(lines)
    if not f:
        block = ["FINAL HOOK:", "Host:", text]
        prod = _prod_lines(image, verify)
        if prod:
            block += ["[PRODUCTION BEGIN]", *prod, "[PRODUCTION END]"]
        block += ["", "_" * 40, ""]
        first = next((i for i, ln in enumerate(lines) if ln.strip()), 0)
        at = first + 1 if lines and re.match(r"^\s*#\s+\S", lines[first]) else 0
        if at:
            block = [""] + block
        return "\n".join(lines[:at] + block + lines[at:])
    head, stop = f
    region = lines[head + 1:stop]
    tail_blanks = 0
    while tail_blanks < len(region) and not region[len(region) - 1 - tail_blanks].strip():
        tail_blanks += 1
    body = region[:len(region) - tail_blanks] if tail_blanks else region
    new = []
    label = next((j for j, ln in enumerate(body) if _HOST.match(ln)), None)
    if label is None:
        new = [text]
    else:
        m = _HOST.match(body[label])
        if m.group(2).strip():                     # "Host: words..." on one line
            new = body[:label] + [m.group(1) + text]
        else:                                      # "**Host:**", blank lines, the words
            j = label + 1
            while j < len(body) and not body[j].strip():
                j += 1
            new = body[:j] + [text]
    region = new + [""] * tail_blanks
    out = lines[:head + 1] + region
    rest = lines[stop:]
    if rest and re.match(r"^\s*\[PRODUCTION BEGIN\]", rest[0]) and (image or verify is not None):
        end = next((j for j, ln in enumerate(rest) if _PROD_END.match(ln)), None)
        if end is not None:
            inner = rest[1:end]
            if verify is not None:
                inner = [ln for ln in inner if not _VERIFY.match(ln)]
            if image:
                g = next((j for j, ln in enumerate(inner) if _GROK.match(ln)), None)
                if g is not None:
                    inner[g] = f"[GROK IMAGINE / RESOLVE] {image}"
                else:
                    inner = [f"[GROK IMAGINE / RESOLVE] {image}"] + inner
            inner = [f"[VERIFY BEFORE RENDER] {v}" for v in (verify or [])] + inner
            rest = [rest[0]] + inner + rest[end:]
    elif image or verify:
        prod = _prod_lines(image, verify)
        if prod:
            out = lines[:head + 1] + new + ["[PRODUCTION BEGIN]", *prod, "[PRODUCTION END]"] + [""] * tail_blanks
    return "\n".join(out + rest)


# ---------------------------------------------------------------------------
# Every hook written for a script, kept with it (user 2026-12-02: "Please store
# all of the hooks moving forward so I can switch them out if I want"). A typed
# section at the end of the script, like the other === sections: never spoken
# (the HeyGen and spoken-word extractors cut at an "=== X" header), and it
# travels with the script to the .md, the .docx and the cloud.
# ---------------------------------------------------------------------------
HOOKS_SECTION = "=== ALTERNATE HOOKS ==="
_SECTION_HEAD = re.compile(r"^[ \t]*={3,}[ \t]*ALTERNATE HOOKS[ \t]*={3,}[ \t]*$", re.I)
_SECTION_END = re.compile(r"^[ \t]*={3,}")
_ENTRY = re.compile(r"^\s*(\d+)\.\s+\[([^\]]*)\]\s+(\S.*)$")
_FIELD = re.compile(r"^\s+(Pays off|Image|Verify):\s*(.*)$", re.I)
# The note never says "FINAL HOOK": older code finds the hook block by that phrase.
_SECTION_NOTE = ("Not spoken. Every hook written for this script. In the Script tab, 🎯 Switch hook puts "
                 "any of them in as the opening hook (the one it replaces stays here).")


def _norm(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", _voice_safe(text).lower()).strip()


def _section_span(lines: list) -> Optional[tuple]:
    for i, ln in enumerate(lines):
        if _SECTION_HEAD.match(ln):
            j = i + 1
            while j < len(lines) and not _SECTION_END.match(lines[j]):
                j += 1
            return i, j
    return None


def saved_hooks(script: str) -> dict:
    """{"hooks": [{angle, text, payoff, image, verify}], "titles": [...]} from the script's section."""
    lines = (script or "").split("\n")
    span = _section_span(lines)
    hooks, titles = [], []
    if not span:
        return {"hooks": hooks, "titles": titles}
    for ln in lines[span[0] + 1:span[1]]:
        m = _ENTRY.match(ln)
        if m:
            hooks.append({"angle": m.group(2).strip(), "text": m.group(3).strip(), "payoff": "", "image": "", "verify": []})
            continue
        f = _FIELD.match(ln)
        if f and hooks:
            key, val = f.group(1).lower(), f.group(2).strip()
            if key == "pays off":
                hooks[-1]["payoff"] = val
            elif key == "image":
                hooks[-1]["image"] = val
            elif val:
                hooks[-1]["verify"].append(val)
            continue
        if ln.strip().lower().startswith("titles offered:"):
            titles += [t.strip() for t in ln.split(":", 1)[1].split(" | ") if t.strip()]
    return {"hooks": hooks, "titles": titles}


def with_saved_hooks(script: str, hooks: Optional[list] = None, titles: Optional[list] = None) -> str:
    """The script with `hooks` (and `titles`) added to its ALTERNATE HOOKS section
    (made at the end when missing). Hooks already there stay first; repeats are skipped."""
    have = saved_hooks(script)
    out_hooks, seen = [], set()
    for h in have["hooks"] + [dict(x) for x in (hooks or []) if isinstance(x, dict)]:
        text = re.sub(r"\s+", " ", str(h.get("text") or "")).strip()
        if text and _norm(text) not in seen:
            seen.add(_norm(text))
            out_hooks.append({**h, "text": text})
    out_titles, tseen = [], set()
    for t in have["titles"] + [str(x.get("title") if isinstance(x, dict) else x or "") for x in (titles or [])]:
        t = re.sub(r"\s+", " ", t).strip()
        if t and t.lower() not in tseen:
            tseen.add(t.lower())
            out_titles.append(t)
    lines = (script or "").rstrip("\n").split("\n")
    span = _section_span(lines)
    if span:
        lines = lines[:span[0]] + lines[span[1]:]
        while lines and not lines[-1].strip():
            lines.pop()
    if not out_hooks and not out_titles:
        return "\n".join(lines) + "\n"
    def one_line(x) -> str:
        return re.sub(r"\s+", " ", str(x or "")).strip()
    block = ["", HOOKS_SECTION, _SECTION_NOTE]
    for i, h in enumerate(out_hooks, 1):
        angle = re.sub(r"[\[\]]", "", one_line(h.get("angle")) or "Hook")
        block.append(f"{i}. [{angle}] {h['text']}")
        if h.get("payoff"):
            block.append("   Pays off: " + one_line(h["payoff"]))
        if h.get("image"):
            block.append("   Image: " + one_line(h["image"]))
        for v in h.get("verify") or []:
            block.append("   Verify: " + one_line(v))
    if out_titles:
        block.append("Titles offered: " + " | ".join(out_titles))
    return "\n".join(lines + block) + "\n"


def hook_block(script: str) -> dict:
    """The FINAL HOOK in use: its words, its image prompt and its VERIFY lines."""
    lines = (script or "").split("\n")
    out = {"text": current_hook(script), "image": "", "verify": []}
    f = _find(lines)
    if not f:
        return out
    rest = lines[f[1]:]
    if rest and re.match(r"^\s*\[PRODUCTION BEGIN\]", rest[0]):
        for ln in rest[1:]:
            if _PROD_END.match(ln):
                break
            if _GROK.match(ln) and not out["image"]:
                out["image"] = _GROK.sub("", ln).strip()
            elif _VERIFY.match(ln):
                out["verify"].append(_VERIFY.sub("", ln).strip())
    return out


def switch_hook(script: str, text: str, *, image: str = "", verify: Optional[list] = None,
                replaced_angle: str = "Earlier hook") -> str:
    """Put `text` in as the FINAL HOOK and keep the hook it replaces in the
    ALTERNATE HOOKS section (with its image and VERIFY lines), so it can come back."""
    old = hook_block(script)
    updated = apply_hook(script, text, image=image, verify=verify)
    if old["text"] and _norm(old["text"]) != _norm(text):
        updated = with_saved_hooks(updated, [{"angle": replaced_angle, "text": old["text"], "payoff": "",
                                              "image": old["image"], "verify": old["verify"]}])
    return updated
