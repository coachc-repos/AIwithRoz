"""
Hook-and-Summary Agent Client for YouTube Script Optimization

This agent generates attention-grabbing hooks and compelling summaries (30-45s)
for completed video scripts to maximize viewer retention and engagement.

Hook length is not one fixed size. Both documented ranges live in
linedrive_azure.agents.hook_length. Christian is flexible on hook duration;
both ranges are acceptable and the final length can be tuned per episode.
This path defaults to 25-35 spoken words.
"""

from linedrive_azure.agents.base_agent_client import BaseAgentClient
from linedrive_azure.agents import channel_performance
from linedrive_azure.agents.hook_length import (
    HOOK_DURATION_NOTE,
    HOOK_RANGE_AGENT,
    HOOK_RANGE_PRO,
    format_hook_range,
    hook_length_prompt_clause,
    resolve_hook_words,
)
from linedrive_azure.speaking_pace import HEYGEN_WPM, words_for_minutes
import re
import logging

logger = logging.getLogger(__name__)


_HOOK_REQUEST = """
HOOK AND SUMMARY GENERATION REQUEST

SCRIPT DETAILS:
- Title: {script_title}
- Target Audience: {target_audience}
- Tone: {tone}
- Video Length: {video_length}

COMPLETE SCRIPT TO ANALYZE:
{script_content}

TASK:
Generate THREE different hook options, ONE opening statement (15-20 seconds), ONE summary/conclusion (30-45 seconds), THREE thumbnail hook text options for image generation, AND analyze the flow between chapters.

HOOK REQUIREMENTS (GENERATE 3 VARIATIONS):
- Create 3 DIFFERENT hooks using DIFFERENT opening patterns (shocking statement, bold question, personal confession, etc.)
- Each hook should be unique but equally effective
- Open with a beat that stops the scroll, using one of the proven patterns
- Include a pattern interrupt in the middle
- End on the open question or the tension itself, or on a concrete stake. That last sentence is not a promise of what the viewer will learn
- {hook_clause}
- {enforcer_clause}
- Reference specific elements from the script
- Match the video's tone and audience level

SUMMARY REQUIREMENTS:
- Quick recap of key takeaways (10-15 seconds)
- Satisfying wrap-up with closure (10-15 seconds)
- ONE clear call-to-action (10-15 seconds)
- Total: 90-135 words spoken naturally
- Reference specific tools/concepts from the script
- Create emotional closure and encourage engagement

OPENING STATEMENT REQUIREMENTS:
- Explain what the video is about
- Tease all major chapter topics to maintain watch time
- Total: 45-60 words spoken naturally
- If this opening still sits inside the first 15 seconds, it follows the same hedge ban as the hook. Do not start it with "this video covers", "in this video", or "welcome"
- The opening follows the same payoff-promise ban as the hook. Do not say what the viewer will learn unless this episode is a tutorial or how-to. End on the question or the stake

THUMBNAIL HOOK REQUIREMENTS:
- Return THREE thumbnail hook text options that can be used directly in thumbnail generation
- Must be short, emotionally strong, and curiosity-driven
- Use FOMO, warning, contrarian framing, or mistake-avoidance when appropriate
- Keep it to 3-8 words
- Prefer punchy thumbnail language, not descriptive summary language
- Avoid bland benefit-copy such as "save time", "save hours", "learn about", "tips for", or generic explanatory phrases
- Favor stronger patterns like second-person challenge, mistake framing, surprising outcome, or AI-powered transformation
- The line should feel clickable and provocative, not merely helpful
- Use the pattern, not the wording, of examples
- Do not copy example phrasing verbatim; generate a fresh line specific to the script topic
- Example pattern types: direct challenge, bold contrarian claim, painful mistake, dramatic shortcut, unexpected transformation
- Return them using these exact field names:
    - THUMBNAIL_HOOK_TEXT_1:
    - THUMBNAIL_HOOK_TEXT_2:
    - THUMBNAIL_HOOK_TEXT_3:

FLOW ANALYSIS REQUIREMENTS:
- Identify chapter transitions (look for "---" separators or chapter markers)
- Check if each chapter ending flows naturally into the next chapter opening
- Note any jarring transitions or disconnects
- Identify chapters that feel isolated vs well-connected
- Rate overall script flow (1-5, where 5 is seamless)
- Suggest 1-2 specific transition improvements if needed

OUTPUT FORMAT (follow exactly):

HOOK OPTION 1
[Complete hook dialogue for option 1]

ANALYSIS:
- Opening pattern used: [Pattern name]
- Pattern interrupt: [Interrupt technique]
- Aligns with script tone: [Yes/No + note]
- References script content: [Specific elements]

HOOK OPTION 2
[Complete hook dialogue for option 2]

ANALYSIS:
- Opening pattern used: [Pattern name]
- Pattern interrupt: [Interrupt technique]
- Aligns with script tone: [Yes/No + note]
- References script content: [Specific elements]

HOOK OPTION 3
[Complete hook dialogue for option 3]

ANALYSIS:
- Opening pattern used: [Pattern name]
- Pattern interrupt: [Interrupt technique]
- Aligns with script tone: [Yes/No + note]
- References script content: [Specific elements]

OPENING STATEMENT (15-20 SECONDS)
[Complete opening statement dialogue]

ANALYSIS:
- Value proposition: [What the video delivers]
- Chapters teased: [Topics mentioned]
- Anticipation level: [High/Medium + why]

SUMMARY/CONCLUSION (30-45 SECONDS)
[Complete summary dialogue]

ANALYSIS:
- Recap format used: [Format A/B/C]
- Wrap-up approach: [Closure type]
- CTA pattern used: [CTA Pattern number]
- Key elements reinforced: [List 2-3 takeaways]

THUMBNAIL HOOK OPTIONS (FOR IMAGE TEXT)
THUMBNAIL_HOOK_TEXT_1: [3-8 words, strong emotional headline]
THUMBNAIL_HOOK_TEXT_2: [3-8 words, strong emotional headline]
THUMBNAIL_HOOK_TEXT_3: [3-8 words, strong emotional headline]

ANALYSIS:
- Hook angle: [FOMO/Warning/Contrarian/Scare-Mistake/Outcome]
- Based on title: [How title informed this line]
- Promise alignment: [How script content supports this claim]
- Readability: [Why this works on a thumbnail]
- Why it is not bland: [Explain why it avoids generic benefit-copy]

FLOW ANALYSIS:
- Number of chapters detected: [Count]
- Overall flow rating: [1-5] - [Brief justification]
- Smooth transitions: [List chapter numbers with good flow]
- Jarring transitions: [List chapter numbers with problems, if any]
- Disconnected sections: [Identify isolated chapters, if any]
- Improvement suggestions: [1-2 specific fixes, or "None needed"]

YOUTUBE STRATEGY ALIGNMENT:
- Hook complements thumbnail text: [How they work together]
- Summary encourages [specific engagement action]
- Overall tone: [Match description]
"""

# Christian is flexible on hook duration. Both HOOK_RANGE_AGENT (25-35 spoken
# words) and HOOK_RANGE_PRO (40-55 spoken words) are acceptable, and hook_words
# can tune the episode. Do not hardcode one hook length in these checks.
# The proof stack is the first 30 seconds and hedges are banned before 15
# seconds. Both windows are spoken time at HEYGEN_WPM via words_for_minutes,
# not a second words-per-minute number. Either documented range fits inside
# the 30-second window, so the same checks apply to both.
PROOF_WINDOW_S = 30.0
HEDGE_WINDOW_S = 15.0
# A stack is more than one concrete claim. Seven cards in 35 seconds is the
# reference picture; a 25-word hook cannot hold that, so the floor stays at
# two and both ranges can pass it.
MIN_PROOF_POINTS = 2

_SENTENCE_SPLIT = re.compile(r"(?<=[.!?])\s+|\n+")
_NUMBER_WORD = (
    "one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|"
    "fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|"
    "fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|trillion|"
    "dozen|half|percent"
)
_CONCRETE = re.compile(
    rf"\$?\d[\d,]*(?:\.\d+)?%?|\b(?:{_NUMBER_WORD})\b|[\"“][^\"”]{{2,}}[\"”]",
    re.I,
)
_PROPER = re.compile(r"\b[A-Z][a-zA-Z0-9]{2,}\b")
_NOT_NAME = {
    "The", "This", "That", "These", "Those", "And", "But", "You", "Your",
    "Our", "Here", "What", "Why", "How", "When", "There", "Then", "They",
    "Their", "Now", "Today", "Welcome", "Let", "Just", "Not", "For", "With",
    "From", "After", "Before", "About", "Into", "Over", "Most", "Some",
    "Any", "Every", "Each", "One", "Two", "Three", "Four", "Five", "Six",
    "Seven", "Eight", "Nine", "Ten", "Host", "Hook",
}
# Same modals the plain-speech rules ban, plus the soft openers the newest
# video used ("this video covers", then a hedge). "May" the month is not one.
_HEDGE_WORD = re.compile(
    r"\b(?:should|would|might|could|maybe|perhaps|possibly|probably|welcome)\b|\bmay\b",
    re.I,
)
_HEDGE_PHRASE = re.compile(
    r"\b(?:i think|i guess|sort of|kind of|this video covers|in this video|"
    r"welcome to|let me explain|there are other|other bot tools)\b",
    re.I,
)
_MONTH_MAY = re.compile(
    r"\bMay\b(?=\s+(?:\d|of\b|this\b|last\b|next\b))|"
    r"\b(?:in|by|since|until|early|late|mid)\s+May\b"
)
_IDENT = re.compile(
    r"\b(?:ai with roz|i am roz|i'm roz|welcome to (?:the|my) channel|"
    r"like and subscribe|hit subscribe)\b",
    re.I,
)
_PAYOFF = re.compile(
    r"\b(?:that is why|here is why|this is why|the point is|by the end|"
    r"you will (?:see|learn|know)|the payoff)\b",
    re.I,
)
_HOST_LABEL = re.compile(r"^(?:Host|Roz)\s*:\s*", re.I)
_PRODUCTION = re.compile(r"\[[^\]]{0,400}\]")


def words_in_seconds(seconds: float) -> int:
    """Spoken words that fit in `seconds` at HEYGEN_WPM.

    words_for_minutes is the one clock. This does not define a new rate.
    """
    if HEYGEN_WPM <= 0:
        raise RuntimeError("HEYGEN_WPM is not set")
    return words_for_minutes(float(seconds) / 60.0)


def hook_enforcer_prompt_clause(is_tutorial: bool = False) -> str:
    """The opening rules, in seconds, with both hook ranges named.

    The word counts are the 15-second and 30-second windows at HEYGEN_WPM.
    They are not a target hook length. is_tutorial: this episode may name the
    result the viewer gets. Otherwise the payoff-promise line is banned.
    """
    hedge_n = words_in_seconds(HEDGE_WINDOW_S)
    proof_n = words_in_seconds(PROOF_WINDOW_S)
    if is_tutorial:
        tutorial_line = (
            " This episode is a tutorial or how-to, so a last line that names "
            "the result the viewer gets is allowed."
        )
    else:
        tutorial_line = (
            " This episode is not a tutorial, so those lines are not allowed. "
            "End on the open question or the tension, or on a concrete stake."
        )
    return (
        "Proof-point stack: put concrete proof points (a number, a name, or a "
        "quote, one point per sentence) in the first "
        f"{PROOF_WINDOW_S:.0f} seconds (about {proof_n} spoken words at the "
        "avatar pace). One point is one sentence. No hedges in the first "
        f"{HEDGE_WINDOW_S:.0f} seconds (about {hedge_n} spoken words): do not "
        "use should, would, may, might, could, maybe, perhaps, possibly, "
        "probably, \"I think\", \"this video covers\", \"in this video\", or "
        "\"welcome\" in that opening. The last sentence of the hook is the "
        "open question, the tension, or a concrete stake, not a promise of what "
        "the viewer will learn. Do not say the channel name or \"I am Roz\" before that "
        f"last sentence. {channel_performance.PAYOFF_PROMISE_RULE}{tutorial_line} "
        f"{HOOK_DURATION_NOTE} These checks apply to both "
        f"{format_hook_range(HOOK_RANGE_AGENT)} and "
        f"{format_hook_range(HOOK_RANGE_PRO)}; do not lock the hook to one length."
    )


def _spoken(text: str) -> str:
    text = _PRODUCTION.sub(" ", text or "")
    text = _HOST_LABEL.sub("", text.strip())
    return re.sub(r"\s+", " ", text).strip()


def leading_words(text: str, count: int) -> str:
    """The prefix of `text` that holds the first `count` spoken words."""
    if count <= 0 or not (text or "").strip():
        return ""
    spans = list(re.finditer(r"\S+", text))
    if len(spans) <= count:
        return text.strip()
    return text[:spans[count - 1].end()].strip()


def _sentences(text: str) -> list:
    return [p.strip() for p in _SENTENCE_SPLIT.split(text or "") if p.strip()]


def _is_proof_sentence(sentence: str) -> bool:
    if _IDENT.search(sentence):
        return False
    if len(sentence.split()) < 3:
        return False
    if _CONCRETE.search(sentence):
        return True
    return any(name not in _NOT_NAME for name in _PROPER.findall(sentence))


def find_proof_points(text: str) -> list:
    """Concrete claims in `text`: a number, a name, or a quote, one per sentence."""
    points = []
    for sentence in _sentences(text):
        for clause in (c.strip() for c in sentence.split(";")):
            if clause and _is_proof_sentence(clause):
                points.append(clause)
    return points


def find_hedges(text: str) -> list:
    """Hedge words and soft openers in `text`. The month May is not a hedge."""
    month = [m.span() for m in _MONTH_MAY.finditer(text or "")]
    found = []
    for match in _HEDGE_WORD.finditer(text or ""):
        span = match.span()
        if match.group(0).lower() == "may" and any(not (span[1] <= a or span[0] >= b) for a, b in month):
            continue
        found.append(match.group(0).lower())
    found.extend(m.group(0).lower() for m in _HEDGE_PHRASE.finditer(text or ""))
    return found


def logo_before_payoff(hook_text: str) -> dict:
    """Channel ident that lands before the payoff sentence.

    The payoff is the last sentence that states the promise, or the last
    sentence of the hook when none is marked. An ident on that last sentence
    with nothing before it still counts: the logo took the payoff's place.
    """
    sentences = _sentences(_spoken(hook_text))
    marked = [i for i, sentence in enumerate(sentences) if _PAYOFF.search(sentence)]
    if marked:
        payoff_at = marked[-1]
    elif sentences:
        payoff_at = len(sentences) - 1
    else:
        payoff_at = 0
    early = []
    for sentence in sentences[:payoff_at]:
        match = _IDENT.search(sentence)
        if match:
            early.append(match.group(0))
    if sentences and _IDENT.search(sentences[payoff_at]) and not marked and payoff_at == 0:
        early.append(_IDENT.search(sentences[0]).group(0))
    return {
        "payoff": sentences[payoff_at] if sentences else "",
        "early": early,
    }


def enforce_hook(text: str, *, opening: str = "", hook_words=None, is_tutorial: bool = False) -> dict:
    """Proof points, hedges, logo timing, and payoff-promise lines for one spoken hook.

    `hook_words` selects the episode range (HOOK_RANGE_AGENT, HOOK_RANGE_PRO,
    or an override) and is reported. It does not change the pass bar: a hook
    in either documented range can pass. Length outside the selected range is
    reported and is not itself a failure. Failing takes a thin proof stack
    in the first 30 seconds, a hedge in the first 15 seconds, the channel
    name before the last sentence, or a payoff-promise line in the hook or
    the opening when the episode is not a tutorial or how-to.
    """
    selected = resolve_hook_words(hook_words, default=HOOK_RANGE_AGENT)
    hook = _spoken(text)
    joined = " ".join(part for part in (hook, _spoken(opening)) if part)
    proof_budget = words_in_seconds(PROOF_WINDOW_S)
    hedge_budget = words_in_seconds(HEDGE_WINDOW_S)
    points = find_proof_points(leading_words(joined, proof_budget))
    hedges = find_hedges(leading_words(joined, hedge_budget))
    logo = logo_before_payoff(hook)
    promises = [] if is_tutorial else channel_performance.payoff_promise_hits(joined)
    word_count = len(re.findall(r"\S+", hook))
    in_selected = selected[0] <= word_count <= selected[1]
    in_any = any(lo <= word_count <= hi for lo, hi in (HOOK_RANGE_AGENT, HOOK_RANGE_PRO))
    ok = len(points) >= MIN_PROOF_POINTS and not hedges and not logo["early"] and not promises
    return {
        "ok": ok,
        "hook_words": [selected[0], selected[1]],
        "word_count": word_count,
        "in_selected_range": in_selected,
        "in_documented_range": in_any,
        "wpm": HEYGEN_WPM,
        "proof_window_s": PROOF_WINDOW_S,
        "hedge_window_s": HEDGE_WINDOW_S,
        "proof_window_words": proof_budget,
        "hedge_window_words": hedge_budget,
        "proof_points": points,
        "proof_points_needed": MIN_PROOF_POINTS,
        "hedges": hedges,
        "logo_before_payoff": logo["early"],
        "payoff": logo["payoff"],
        "payoff_promises": promises,
        "is_tutorial": bool(is_tutorial),
        "note": HOOK_DURATION_NOTE,
    }


def build_hook_request_message(
    script_content: str,
    script_title: str,
    target_audience: str = "general audience",
    tone: str = "conversational and educational",
    video_length: str = "10 minutes",
    hook_words=None,
    is_tutorial=None,
    episode_format: str = "",
) -> str:
    """The Hook-and-Summary request. `hook_words` overrides this path's default.

    is_tutorial and episode_format use episode_is_tutorial. When both are
    omitted, the script and the title are the signal.
    """
    selected = resolve_hook_words(hook_words, default=HOOK_RANGE_AGENT)
    hook_clause = hook_length_prompt_clause(selected)
    tutorial = channel_performance.episode_is_tutorial(
        is_tutorial=is_tutorial, format=episode_format,
        script=script_content, title=script_title,
    )
    return _HOOK_REQUEST.format(
        script_title=script_title,
        target_audience=target_audience,
        tone=tone,
        video_length=video_length,
        script_content=script_content,
        hook_clause=hook_clause,
        enforcer_clause=hook_enforcer_prompt_clause(is_tutorial=tutorial),
    )


class HookAndSummaryAgentClient(BaseAgentClient):
    """Client for Hook-and-Summary Agent on Azure AI Foundry"""

    def __init__(self):
        super().__init__(
            agent_name="Hook-and-Summary-Agent",
            agent_id="asst_IaM5FTf3cVZ33TjIatXwloWE"
        )

    def get_specialized_info(self) -> dict:
        """Get specialized information about this agent"""
        return {
            "purpose": "Generate hooks and summaries for video scripts",
            "hook_duration": "25-35 or 40-55 spoken words, tunable per episode",
            "hook_length_default": "25-35",
            "summary_duration": "30-45 seconds",
            "capabilities": [
                "Attention-grabbing hooks with pattern interrupts",
                "Comprehensive summaries with CTAs",
                "YouTube retention optimization",
                "Hook enforcer: proof points in the first 30 seconds, no hedges before 15 seconds, channel name after the payoff",
            ]
        }

    def generate_hook_and_summary(
        self,
        script_content: str,
        script_title: str,
        target_audience: str = "general audience",
        tone: str = "conversational and educational",
        video_length: str = "10 minutes",
        timeout: int = 120,
        hook_words=None,
        is_tutorial=None,
        episode_format: str = "",
    ) -> dict:
        """
        Generate hook and summary for a completed script.

        Args:
            script_content: The full reviewed script content
            script_title: The video title
            target_audience: Target audience level (beginners, hobbyists, professionals, experts)
            tone: Desired tone (conversational, educational, technical, entertaining)
            video_length: Approximate video length
            timeout: Maximum time to wait for response (default: 120 seconds)
            hook_words: Optional episode length. "agent" (25-35), "pro" (40-55),
                a "low-high" string, or a (low, high) pair. Omit it to keep
                this path's default of 25-35 spoken words.

        Returns:
            dict with success status, hook text, summary text, and analysis
        """
        print(f"\n🎯 Generating Hook and Summary for: {script_title}")
        print(f"   Audience: {target_audience}")
        print(f"   Tone: {tone}")
        print(f"   Script length: {len(script_content)} characters")

        # Create the request message. Both hook ranges are documented in
        # hook_length.py; this call's hook_words picks the episode length.
        tutorial = channel_performance.episode_is_tutorial(
            is_tutorial=is_tutorial, format=episode_format,
            script=script_content, title=script_title,
        )
        request_message = build_hook_request_message(
            script_content,
            script_title,
            target_audience,
            tone,
            video_length,
            hook_words,
            is_tutorial=tutorial,
        )


        # Create a new thread for this request
        thread = self.project.agents.threads.create()
        thread_id = thread.id

        # Send the message and get response
        result = self.send_message(
            thread_id=thread_id,
            message_content=request_message,
            show_sources=False,
            timeout=timeout
        )

        if not result["success"]:
            return {
                "success": False,
                "error": f"Hook-and-Summary generation failed: {result.get('error')}",
                "hook": None,
                "summary": None
            }

        # Parse the response
        response_text = result["response"]

        # Extract hook sections (3 options), opening statement, and summary
        hook1_text = ""
        hook2_text = ""
        hook3_text = ""
        opening_statement = ""
        summary_text = ""
        hook1_analysis = ""
        hook2_analysis = ""
        hook3_analysis = ""
        opening_analysis = ""
        summary_analysis = ""
        flow_analysis = ""
        thumbnail_hook_text = ""
        thumbnail_hook_text_options = []

        try:
            # Helper: regex split that's tolerant of bold markers, heading
            # markers, missing parens, and extra whitespace around section
            # labels. The agent occasionally returns `**HOOK OPTION 1**` or
            # `# HOOK OPTION 1:` instead of the literal heading specified in
            # the prompt — strict string.split() then returns empty hooks.
            def _section_between(text: str, start_label: str, end_label: str) -> str:
                start_pat = re.compile(
                    rf"\s*(?:\*{{0,2}}|#{{0,6}})\s*{start_label}"
                    rf"(?:\s*\(\s*\d+\s*[-\u2013]?\s*\d+\s*SECONDS?\s*\))?\s*[:\-]?\s*\*{{0,2}}",
                    flags=re.IGNORECASE,
                )
                end_pat = re.compile(
                    rf"\s*(?:\*{{0,2}}|#{{0,6}})\s*{end_label}",
                    flags=re.IGNORECASE,
                )
                m = start_pat.search(text)
                if not m:
                    return ""
                tail = text[m.end():]
                m2 = end_pat.search(tail)
                return (tail[:m2.start()] if m2 else tail).strip()

            def _split_analysis(section: str) -> tuple:
                if not section:
                    return "", ""
                a_match = re.search(r"\bANALYSIS\s*:", section, flags=re.IGNORECASE)
                if not a_match:
                    return section.strip(), ""
                return section[:a_match.start()].strip(), "ANALYSIS:" + section[a_match.end():].strip()

            hook1_section = _section_between(response_text, r"HOOK\s+OPTION\s*1", r"HOOK\s+OPTION\s*2")
            hook2_section = _section_between(response_text, r"HOOK\s+OPTION\s*2", r"HOOK\s+OPTION\s*3")
            hook3_section = _section_between(response_text, r"HOOK\s+OPTION\s*3", r"OPENING\s+STATEMENT")
            hook1_text, hook1_analysis = _split_analysis(hook1_section)
            hook2_text, hook2_analysis = _split_analysis(hook2_section)
            hook3_text, hook3_analysis = _split_analysis(hook3_section)

            opening_section = _section_between(response_text, r"OPENING\s+STATEMENT", r"SUMMARY\s*/\s*CONCLUSION")
            opening_statement, opening_analysis = _split_analysis(opening_section)

            summary_section = _section_between(response_text, r"SUMMARY\s*/\s*CONCLUSION", r"FLOW\s+ANALYSIS")
            summary_text, summary_analysis = _split_analysis(summary_section)

            flow_analysis = _section_between(response_text, r"FLOW\s+ANALYSIS", r"YOUTUBE\s+STRATEGY")

            # If the robust extractor returned nothing AND the raw response is
            # non-trivial, log a head/tail snippet to help diagnose format drift.
            if not (hook1_text or hook2_text or hook3_text) and response_text.strip():
                _snip = response_text.strip()
                _head = _snip[:400].replace("\n", "\\n")
                _tail = _snip[-400:].replace("\n", "\\n")
                logger.warning(
                    f"⚠️ Hook parser found 0 hooks. Response head: {_head!r} | tail: {_tail!r}"
                )

            # Extract thumbnail hook options (preferred format)
            for idx in range(1, 4):
                option_match = re.search(
                    rf'THUMBNAIL_HOOK_TEXT_{idx}\s*:\s*"?([^"\n]+)"?',
                    response_text,
                    flags=re.IGNORECASE,
                )
                if option_match:
                    option_text = option_match.group(1).strip().strip('"')
                    if option_text:
                        thumbnail_hook_text_options.append(option_text)

            # Backward compatibility: single field fallback
            if not thumbnail_hook_text_options:
                match = re.search(
                    r'THUMBNAIL_HOOK_TEXT\s*:\s*"?([^"\n]+)"?',
                    response_text,
                    flags=re.IGNORECASE,
                )
                if match:
                    fallback_text = match.group(1).strip().strip('"')
                    if fallback_text:
                        thumbnail_hook_text_options.append(fallback_text)

            thumbnail_hook_text = thumbnail_hook_text_options[0] if thumbnail_hook_text_options else ""

            if not thumbnail_hook_text_options:
                print("⚠️ Thumbnail hook text options not parsed from Hook-and-Summary response")
                print("🔍 Looking for 'THUMBNAIL_HOOK_TEXT_1/2/3:' markers in response...")
                marker_present = "THUMBNAIL_HOOK_TEXT" in response_text
                section_present = "THUMBNAIL HOOK" in response_text.upper()
                print(f"   Marker present: {marker_present}")
                print(f"   Section present: {section_present}")

            print(f"✅ Hook 1 generated: {len(hook1_text)} characters")
            print(f"✅ Hook 2 generated: {len(hook2_text)} characters")
            print(f"✅ Hook 3 generated: {len(hook3_text)} characters")
            print(
                f"✅ Opening statement generated: {len(opening_statement)} characters")
            print(f"✅ Summary generated: {len(summary_text)} characters")
            if flow_analysis:
                print(
                    f"✅ Flow analysis generated: {len(flow_analysis)} characters")
            if thumbnail_hook_text_options:
                print(
                    f"✅ Thumbnail hook options generated ({len(thumbnail_hook_text_options)}): {thumbnail_hook_text_options}")

        except Exception as parse_error:
            print(f"⚠️ Parsing warning: {parse_error}")
            # Fallback: use entire response
            hook1_text = "Could not extract hooks - see full response"
            hook2_text = ""
            hook3_text = ""
            summary_text = "Could not extract summary - see full response"

        return {
            "success": True,
            "hook": hook1_text,  # Keep for backward compatibility
            "hook1": hook1_text,
            "hook2": hook2_text,
            "hook3": hook3_text,
            # v3 fix: parsed above but never returned in v2, so web_gui's
            # "📺 OPENING STATEMENT" section was always empty.
            "opening_statement": opening_statement,
            "opening_analysis": opening_analysis,
            "summary": summary_text,
            "hook1_analysis": hook1_analysis,
            "hook2_analysis": hook2_analysis,
            "hook3_analysis": hook3_analysis,
            "summary_analysis": summary_analysis,
            "flow_analysis": flow_analysis,
            "thumbnail_hook_text": thumbnail_hook_text,
            "thumbnail_hook_text_options": thumbnail_hook_text_options,
            # Same checker for either hook range. Empty options simply fail it.
            "hook_enforcement": [
                enforce_hook(hook1_text, opening=opening_statement, hook_words=hook_words, is_tutorial=tutorial),
                enforce_hook(hook2_text, opening=opening_statement, hook_words=hook_words, is_tutorial=tutorial),
                enforce_hook(hook3_text, opening=opening_statement, hook_words=hook_words, is_tutorial=tutorial),
            ],
            "full_response": response_text,
            "script_title": script_title,
            "audience": target_audience,
            "tone": tone
        }
