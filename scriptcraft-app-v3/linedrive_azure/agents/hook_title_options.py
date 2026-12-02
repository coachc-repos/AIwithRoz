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

from .pro_script_writer import GROK_IMAGINE_STYLE_TAG, PLAIN_SPEECH_RULES

MODEL = "claude-opus-5-5"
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

SYSTEM = """You write the opening hook and the title of a YouTube video for the @AIwithRoz channel: AI videos for a general audience that teach something and take a side. {mode}

THE CHANNEL'S VOICE: matter of fact. Facts first, then the take, said plainly. Teach something. Never cute: no metaphors, analogies, nicknames, wordplay, puns, jokes, or dramatic one-line flourishes. Name every thing by its real name.

HOOKS
The hook is the first thing the viewer hears: about 15 seconds of the host's voice over one still image, before the logo sting. It decides whether they stay.
WHO IS LISTENING: a general viewer who uses AI but has never heard this topic's insider terms. The hook speaks from that viewer's world.
- The hook sets up the WHOLE video: the main question the title and the brief promise to answer (for a video on how to read AI benchmarks: which test scores matter for you). It is never one detail from inside the video.
- Use only names and terms that viewer already knows: well-known companies and products (ChatGPT, Google, OpenAI, Anthropic), money, time, their job, and things they have seen (a launch chart, an ad's claim). NO test names, acronyms, model version numbers, index names or jargon they have not heard of ("SWE-bench", "GDPval", "MMLU", "the Intelligence Index"), unless the brief says the viewer already knows it. Those belong in the chapters, where the script explains them.
- {length}
- The first sentence has fewer than 12 words and states something concrete from the viewer's world. No warm-up.
- At least two proof points come early: sentences that each carry a number or a name the viewer knows ("OpenAI says it.", "You pay twenty dollars a month for an AI plan.").
- Then the take, said as a plain statement ("Most of those scores are not about you."), never as "I think" or "maybe": the opening 15 seconds has no hedges.
- Open exactly ONE question the video answers later, said plainly. The LAST sentence is the payoff: what the viewer will learn or be able to do by the end ("By the end, you will know which scores matter for you."). The channel name never comes before it. In "payoff", say {payoff}.
- Six different angles, one each, named in "angle": "The claim" (what the viewer keeps hearing, such as every company saying its model is best), "The stakes" (what the viewer wins or loses: money, time, a job, trust), "The fit" (the right tool for one person is the wrong tool for another), "The take" (the host's opinion on the main question), "The question" (the question the viewer is already asking, which the video answers), "The promise" (what the viewer will be able to do by the end).
- Never invent a specific number, score, date or quote. Common knowledge a general viewer already has (well-known companies and products, everyday prices such as a twenty dollar monthly plan) is fine.
- Never: a metaphor or a nickname ("the scoreboard lies", "four weapons", "the front door"), "in this video", "welcome", "today we", "imagine", "picture this", "have you ever wondered", "buckle up", "let's dive in", "game changer", "you won't believe", "spoiler", "here is the thing". Not a list of what is coming.
- The host's voice is read aloud by an avatar: NO contractions ("do not", "it is", never "don't", "it's"); NO em-dashes, en-dashes or arrows (use commas and periods); numbers and names spelled the way they are spoken ("sixty five", "G P T five", "Notebook L M").
- If a CURRENT HOOK is given, the creator found it weak. Do better, and do not reuse its opening.

PLAIN SPEECH RULES for the hooks:
""" + PLAIN_SPEECH_RULES + """

For each hook:
- image: one complete image prompt for its still. One feasible shot of the hook's literal subject: a named public figure as an illustrative photo-style portrait, a company the hook is about as its logo, or the real place or object. No allegories (ropes, jars, marbles, glowing threads, scales, doors, bridges). No numbers or words painted into it. Do not add a style tag; it is added for you.
- verify: each specific number, date, price, ranking or legal claim the hook states, as one short line naming what to confirm and how it is spoken. An empty list when there is none.

TITLES
- 3 titles, each under 70 characters, so nothing is cut off in search.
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


def system_prompt(before: bool = False, hook_words=None) -> str:
    out = SYSTEM.replace("{length}", _length_clause(hook_words)).replace("{mode}", _BEFORE if before else _AFTER).replace(
        "{payoff}", "what the script must show to answer it (one line)" if before
        else "where the script answers it (for example \"Chapter 6: the test the experts threw out\")")
    _check, clause = _enforcer()
    if clause:
        # The same opening rules the Process Script hook agent follows and the enforcer checks.
        out = out.replace("\nPLAIN SPEECH RULES for the hooks:",
                          "\nTHE HOOK ENFORCER checks every hook against these opening rules: " + clause()
                          + "\n\nPLAIN SPEECH RULES for the hooks:", 1)
    return out


def check_hook(text: str) -> Optional[dict]:
    """The enforcer's verdict on one hook, short enough for the picker: ok, proof
    points found and needed, hedges, the channel name before the payoff, words."""
    check, _clause = _enforcer()
    if not check:
        return None
    try:
        r = check(text, hook_words="pro")
    except Exception:
        return None
    return {"ok": bool(r.get("ok")), "proof_points": len(r.get("proof_points") or []),
            "proof_points_needed": r.get("proof_points_needed"), "hedges": list(r.get("hedges") or [])[:4],
            "logo_before_payoff": bool(r.get("logo_before_payoff")), "words": r.get("word_count")}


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
                 before: bool = False, hook_words=None) -> dict:
    """{"hooks": [{angle, text, payoff, image, verify}], "titles": [{title, why}], "usage"}
    from one Claude call (structured output). before=True: from the title idea and
    the brief, before the script is written (the writer then builds on the pick)."""
    if before:
        user = (f"TITLE IDEA: {title or '(none)'}\n\n"
                f"BRIEF:\n{(brief or '').strip()[:BRIEF_CHARS] or '(no brief: work from the title idea)'}")
    else:
        current = current if current else current_hook(script)
        user = (f"WORKING TITLE: {title or '(none)'}\n\n"
                + (f"BRIEF:\n{brief.strip()[:4000]}\n\n" if (brief or "").strip() else "")
                + (f"CURRENT HOOK:\n{current}\n\n" if current else "")
                + f"SCRIPT:\n{(script or '')[:SCRIPT_CHARS]}")
    msg = client.beta.messages.create(
        model=MODEL, max_tokens=16000, system=system_prompt(before, hook_words), messages=[{"role": "user", "content": user}],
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
                          "text": t, "payoff": str(h.get("payoff") or "").strip()[:200], "check": check_hook(t),
                          "image": _image(h.get("image")),
                          "verify": [re.sub(r"\s+", " ", str(v)).strip()[:400] for v in (h.get("verify") or []) if str(v).strip()][:4]})
    titles, seen = [], set()
    for t in got.get("titles") or []:
        x = re.sub(r"\s+", " ", str(t.get("title") or "")).strip().strip('"“”')[:100]
        if x and x.lower() not in seen:
            seen.add(x.lower())
            titles.append({"title": x, "why": str(t.get("why") or "").strip()[:200]})
    if not hooks:
        raise RuntimeError("Claude wrote no hooks. Try again.")
    u = getattr(msg, "usage", None)
    usage = {k: int(getattr(u, k, 0) or 0) for k in ("input_tokens", "output_tokens")}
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
