#!/usr/bin/env python3
"""Verdict question and pinned-reply draft for the end of a video.

Feature 12 of the retention plan. The host already ends on one comment
prompt, and the upload-details agent already suggests a pinned comment.
This module makes that prompt a specific, answerable question tied to the
episode, and writes the channel's first reply (the reply that seeds the
answers) as a draft for approval.

A teaching explainer (the format that teaches instead: no side, no verdict,
no news hook) does not get a verdict question. It gets a "which would you
try first" question.

Nothing here posts to YouTube. Posting is a separate, explicit action.
"""

from __future__ import annotations

import re
from typing import Dict, List, Optional

# Phrases that are invitations, not questions a viewer can answer.
_GENERIC_RES = (
    re.compile(r"\blet me know what you think\b", re.I),
    re.compile(r"\bwhat do you think\b", re.I),
    re.compile(r"\bdrop a comment\b", re.I),
    re.compile(r"\bcomment below\b", re.I),
    re.compile(r"\bleave a comment\b", re.I),
    re.compile(r"\btell me what you think\b", re.I),
    re.compile(r"\btell me your thoughts\b", re.I),
    re.compile(r"\byour thoughts\b", re.I),
    re.compile(r"^\s*thoughts\??\s*$", re.I),
    re.compile(r"\bsound off\b", re.I),
    re.compile(r"\blet me know in the comments\b", re.I),
    re.compile(r"\bcomment if you agree\b", re.I),
    re.compile(r"\blet me know\b", re.I),
)

# A teaching episode must not ask the viewer to pick a winner.
_VERDICT_ASK_RE = re.compile(
    r"\b(yes or no|do you agree|who wins|who loses|pick a side|"
    r"your verdict|who is right)\b",
    re.I,
)

_TEACHING_TITLE_RE = re.compile(
    r"\b(explained|tutorial|how to|step[- ]by[- ]step|"
    r"what is the difference|myths vs facts)\b",
    re.I,
)
_VERDICT_TITLE_RE = re.compile(
    r"\b(will lose|will win|loses|wins the|who wins|verdict|is over)\b",
    re.I,
)

_FIELD_RE = re.compile(
    r"^(Kind|Question|Pinned reply|Pinned-reply|Reply|Seed reply)\s*:\s*(.*)$",
    re.I,
)

_FENCE_RE = re.compile(
    r"(?ms)^={3,}[ \t]*COMMENT QUESTION AND PINNED REPLY[ \t]*={3,}[ \t]*\n"
    r"(.*?)(?=^={3,}|\Z)"
)


def episode_is_teaching(
    idea_format: str = "",
    brief: str = "",
    script: str = "",
    kind: str = "",
) -> bool:
    """True only for the explainer format that teaches instead of arguing.

    A ranked list, a levels episode, or an explicit verdict kind stays a
    verdict question even if the title contains the word "explained".
    """
    kind_l = (kind or "").strip().lower()
    if kind_l in {"teaching", "explainer", "tutorial"}:
        return True
    if kind_l in {"verdict", "opinion", "list", "levels", "news"}:
        return False
    fmt = (idea_format or "").strip().lower()
    if fmt == "explainer":
        return True
    if fmt in {"list", "levels", "news"}:
        return False
    blob = f"{brief or ''}\n{script or ''}".lower()
    if "teaching explainer" in blob:
        return True
    if "explainer / tutorial" in blob and "not a verdict" in blob:
        return True
    if "one thing to try, not a verdict" in blob:
        return True
    if "teaches instead" in blob and "no verdict" in blob:
        return True
    return False


def title_looks_like_teaching(title: str) -> bool:
    """Fallback used only when the upload details never named a kind."""
    if _VERDICT_TITLE_RE.search(title or ""):
        return False
    return bool(_TEACHING_TITLE_RE.search(title or ""))


def is_generic_comment_prompt(text: str) -> bool:
    """True when the line is a generic invitation, not an answerable question."""
    cleaned = (text or "").strip()
    if not cleaned:
        return True
    return any(rx.search(cleaned) for rx in _GENERIC_RES)


def is_verdict_ask(text: str) -> bool:
    """True when the line asks the viewer to take a side or deliver a verdict."""
    return bool(_VERDICT_ASK_RE.search(text or ""))


def _short_claim(claim: str) -> str:
    text = re.sub(r"\s+", " ", (claim or "").strip()).strip("\"' ")
    if len(text) > 140:
        text = text[:137].rstrip() + "..."
    return text or "this episode"


def _clean_items(items: Optional[List[str]]) -> List[str]:
    out: List[str] = []
    seen = set()
    for item in items or []:
        text = re.sub(r"\s+", " ", str(item)).strip(" ,.;")
        key = text.lower()
        if not text or key in seen:
            continue
        seen.add(key)
        out.append(text[:60])
        if len(out) == 4:
            break
    return out


def build_comment_engagement(
    claim: str,
    *,
    teaching: bool,
    items: Optional[List[str]] = None,
) -> Dict[str, str]:
    """A specific question and a seed reply, from the episode claim alone.

    Used when the model omitted the section or wrote a generic prompt.
    The reply answers in the same frame as the question so the first
    comment shows viewers what kind of answer to leave.
    """
    claim = _short_claim(claim)
    names = _clean_items(items)
    if teaching:
        if len(names) >= 2:
            question = (
                f"Of {', '.join(names)}, which would you try first, "
                "and on what task?"
            )
            first = names[0]
        else:
            question = (
                f"Of the steps in {claim}, which would you try first, "
                "and on what task?"
            )
            first = f"the first step in {claim}"
        if len(question) > 280:
            question = (
                f"Of the steps in {claim}, which would you try first, "
                "and on what task?"
            )
            first = f"the first step in {claim}"
        reply = (
            f"I would try {first} first, because a beginner can finish it today. "
            "If you would start somewhere else, name it and the task you would use it on."
        )
        kind = "teaching"
    else:
        question = (
            f"The claim is {claim}. Do you agree, yes or no, "
            "and what is the one reason?"
        )
        reply = (
            f"I agree with the claim: {claim}. "
            "The one reason is the strongest point the episode already made. "
            "If you disagree, say no and give the one reason you would bet the other way."
        )
        kind = "verdict"
    return {
        "kind": kind,
        "question": question,
        "pinned_reply": reply,
        "source": "fallback",
    }


def _parse_fields(body: str) -> Dict[str, str]:
    body = body.replace("```", "")
    out = {"kind": "", "question": "", "pinned_reply": ""}
    current: Optional[str] = None
    buf: List[str] = []

    def flush() -> None:
        nonlocal current, buf
        if current:
            text = re.sub(r"\s+", " ", " ".join(x.strip() for x in buf if x.strip())).strip()
            text = text.strip("\"'")
            if text and not out[current]:
                out[current] = text
        buf = []

    for raw in (body or "").splitlines():
        line = re.sub(r"^[-*+][ \t]+", "", raw.strip())
        if not line or line.startswith("#") or line.startswith("==="):
            continue
        match = _FIELD_RE.match(line)
        if match:
            flush()
            label = match.group(1).lower().replace("-", " ")
            if label in {"pinned reply", "reply", "seed reply"}:
                current = "pinned_reply"
            elif label == "question":
                current = "question"
            else:
                current = "kind"
            buf = [match.group(2)]
            continue
        if current:
            buf.append(line)
    flush()
    kind = out["kind"].strip().lower()
    if kind:
        if "teach" in kind or "explainer" in kind or "tutorial" in kind:
            out["kind"] = "teaching"
        elif "verdict" in kind or "opinion" in kind:
            out["kind"] = "verdict"
    return out


def _section_bodies(text: str) -> List[str]:
    bodies: List[str] = []
    parts = re.split(r"(?m)^[ \t]*##[ \t]+", text or "")
    for chunk in parts[1:]:
        lines = chunk.splitlines()
        if not lines:
            continue
        heading = re.sub(r"^[^A-Za-z0-9]+", "", lines[0]).strip().lower()
        if heading.startswith("comment question and pinned reply"):
            bodies.append("\n".join(lines[1:]))
    for match in _FENCE_RE.finditer(text or ""):
        bodies.append(match.group(1))
    return bodies


def parse_comment_engagement(text: str) -> Dict[str, str]:
    """Pull Kind, Question, and Pinned reply out of upload details or a script.

    Prefers the markdown section the upload-details agent writes. Falls
    through to the script's === COMMENT QUESTION AND PINNED REPLY === fence
    when that section has no question yet.
    """
    found = {"kind": "", "question": "", "pinned_reply": ""}
    for body in _section_bodies(text or ""):
        parsed = _parse_fields(body)
        if parsed.get("question") or parsed.get("pinned_reply"):
            return parsed
        if any(parsed.values()):
            found = parsed
    return found


def resolve_comment_engagement(
    text: str,
    title: str = "",
    idea_format: str = "",
) -> Dict[str, object]:
    """The draft shown in the publish dialog.

    A usable model question is kept. A missing, generic, or (on a teaching
    episode) verdict-shaped question is replaced with a local draft tied to
    the title. posts_automatically is always false.
    """
    parsed = parse_comment_engagement(text or "")
    fmt = (idea_format or "").strip().lower()
    if fmt == "explainer":
        teaching = True
    elif fmt in {"list", "levels", "news"}:
        teaching = False
    elif parsed.get("kind") in {"teaching", "verdict"}:
        teaching = parsed["kind"] == "teaching"
    elif episode_is_teaching(brief=text, script=text):
        teaching = True
    else:
        teaching = title_looks_like_teaching(title)

    question = (parsed.get("question") or "").strip()
    reply = (parsed.get("pinned_reply") or "").strip()
    fallback = build_comment_engagement(title or "this episode", teaching=teaching)
    reasons: List[str] = []
    source = "details"

    question_bad = (
        not question
        or is_generic_comment_prompt(question)
        or (teaching and is_verdict_ask(question))
    )
    if question_bad:
        if question:
            reasons.append("Replaced a generic or mismatched question.")
        else:
            reasons.append(
                "No question in the upload details, so a draft was written from the title."
            )
        question = fallback["question"]
        source = "fallback"

    reply_bad = (
        not reply
        or is_generic_comment_prompt(reply)
        or (teaching and is_verdict_ask(reply))
    )
    if reply_bad:
        if reply:
            reasons.append("Replaced a generic pinned reply.")
        else:
            reasons.append("No pinned reply was drafted, so a seed reply was added.")
        reply = fallback["pinned_reply"]
        if source == "details":
            source = "mixed"
    return {
        "kind": "teaching" if teaching else "verdict",
        "question": question,
        "pinned_reply": reply,
        "source": source,
        "replaced_reason": " ".join(reasons),
        "needs_approval": True,
        "posts_automatically": False,
    }


def approve_for_post(question: str, pinned_reply: str, kind: str = "") -> Dict[str, object]:
    """Check a draft before the explicit post action. Never posts by itself."""
    question = re.sub(r"\s+", " ", (question or "").strip())
    reply = re.sub(r"\s+", " ", (pinned_reply or "").strip())
    if not question or not reply:
        return {
            "ok": False,
            "error": "A question and a pinned reply are both required.",
        }
    if is_generic_comment_prompt(question) or is_generic_comment_prompt(reply):
        return {
            "ok": False,
            "error": "The question and the reply must be specific. Generic prompts are not posted.",
        }
    teaching = episode_is_teaching(kind=kind)
    if teaching and (is_verdict_ask(question) or is_verdict_ask(reply)):
        return {
            "ok": False,
            "error": (
                "A teaching episode does not get a verdict question. "
                "Ask which the viewer would try first."
            ),
        }
    if len(question) > 500 or len(reply) > 1500:
        return {"ok": False, "error": "Question or reply is too long to post."}
    return {
        "ok": True,
        "question": question,
        "pinned_reply": reply,
        "kind": "teaching" if teaching else "verdict",
    }


def writer_user_addon(brief: str) -> str:
    """Rules appended to the Pro writer user message.

    The hosted writer agent may still be running an older copy of the system
    prompt, so the same request carries the rule. The classic writer sees it
    too, on top of SCRIPT_WRITER_PRO_SYSTEM.
    """
    if episode_is_teaching(brief=brief or ""):
        return (
            "COMMENT PROMPT OVERRIDE: This brief is a teaching explainer. "
            "It teaches instead: no side, no verdict, no news hook. "
            "The final chapter's one comment prompt must ask which item the viewer "
            "would try first, and on what task, and ask them to post that answer or guess "
            "in the comments. Do not ask for a verdict, a winner, "
            "or a side. Do not write \"let me know what you think\". "
            "Never write \"If this helped you make sense of where AI is actually going\". "
            "Also write a typed section fenced as === COMMENT QUESTION AND PINNED REPLY === "
            "with three lines: Kind: teaching, Question: that same question, "
            "Pinned reply: a first reply that says which item the host would try first "
            "and why, then invites a different choice. The reply is a draft for approval. "
            "Nothing is posted automatically."
        )
    return (
        "COMMENT PROMPT OVERRIDE: The final chapter's one comment prompt must be "
        "one specific, answerable verdict question tied to this episode's claim: a pick-a-side "
        "question with two named options. Name the claim. Ask them to post which they pick and why. "
        "Do not write a generic prompt such as "
        "\"let me know what you think\", \"what do you think\", or \"drop a comment\". "
        "Never write \"If this helped you make sense of where AI is actually going\". "
        "Also write a typed section fenced as === COMMENT QUESTION AND PINNED REPLY === "
        "with three lines: Kind: verdict, Question: that same question, "
        "Pinned reply: a first reply that states the host's verdict and one reason, "
        "then invites the opposite answer. The reply is a draft for approval. "
        "Nothing is posted automatically."
    )


def upload_details_section(idea_format: str = "") -> str:
    """The upload-details prompt block for this feature only.

    Kept as its own section so other edits to that prompt (end screens,
    Watch Next) can land beside it without sharing lines.
    """
    fmt = (idea_format or "").strip().lower()
    if fmt == "explainer":
        lock = (
            "FORMAT LOCK: This episode is a teaching explainer. It teaches instead: "
            "no side, no verdict, no news hook. Kind MUST be teaching. "
            "Ask which item the viewer would try first, and on what task. "
            "Do not ask for a verdict, a winner, or a side.\n"
        )
    elif fmt in {"list", "levels", "news"}:
        lock = (
            "FORMAT LOCK: This episode takes a side or ranks a claim. "
            "Kind MUST be verdict. Ask one specific verdict question tied to the claim. "
            "Do not ask which tool to try first.\n"
        )
    else:
        lock = (
            "Decide the kind from the script. If the script teaches instead "
            "(no side, no verdict, no news hook), Kind is teaching and the question "
            "asks which item the viewer would try first. Otherwise Kind is verdict "
            "and the question asks the viewer to answer the episode's claim.\n"
        )
    return (
        "## COMMENT QUESTION AND PINNED REPLY\n"
        "This section is the comment-engagement block for this episode. "
        "Write it even if VISIBILITY already has a First-comment pin line. "
        "That First-comment pin line must repeat the Question below, not a generic CTA.\n"
        "If the script already has a === COMMENT QUESTION AND PINNED REPLY === section, "
        "copy its Question and Pinned reply. Replace them only when the question is generic "
        "or when a teaching script was given a verdict question.\n"
        f"{lock}"
        "Emit exactly these three lines and nothing else in this section:\n"
        "Kind: verdict\n"
        "Question: <one question>\n"
        "Pinned reply: <the draft reply>\n"
        "Use Kind: teaching instead of Kind: verdict when the format lock or the script says so.\n"
        "QUESTION RULES:\n"
        "- One question only. Specific and answerable. Under 220 characters. No hashtags.\n"
        "- Never write \"let me know what you think\", \"what do you think\", "
        "\"drop a comment\", \"thoughts\", or \"comment below\".\n"
        "- Kind verdict: tie it to this episode's claim. Name the claim. "
        "The viewer can answer in one sentence, yes or no plus one reason, "
        "or by naming the side they take.\n"
        "- Kind teaching: do not ask for a verdict. Ask which item the viewer "
        "would try first, and on what task. The word \"would\" is allowed in this question.\n"
        "PINNED REPLY RULES:\n"
        "- This is the channel's first reply under that question. It seeds the answers. "
        "It is a draft for the channel owner to approve. It is not posted by this task.\n"
        "- Two to four sentences, under 400 characters. No link, no hashtag, no subscribe line.\n"
        "- On a verdict episode, state the host's verdict and one reason, then invite the opposite answer.\n"
        "- On a teaching episode, say which item the host would try first and why, "
        "then invite a different choice.\n"
        "- Do not claim the reply has been posted. Nothing in this section posts automatically.\n"
    )
