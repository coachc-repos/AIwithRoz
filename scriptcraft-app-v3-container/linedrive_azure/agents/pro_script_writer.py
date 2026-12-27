#!/usr/bin/env python3
"""
Pro single-pass script writer — Claude Opus 5.6 at MAX reasoning effort.

Writes a COMPLETE, production-ready script in ONE call (final hook, metadata,
chapters with inline [PRODUCTION …] / [GROK IMAGINE …] blocks, VERIFY blocks,
cheat-sheet recap, and the trailing reference sections), the way the user's
best hand-made script was produced in the Claude app. The model infers the
archetype (ranked list / predictions / teaching / teardown) from the brief.

The full system prompt is ALSO the source of truth for the Azure Foundry writer
agent — it is mirrored verbatim in
``agent_instructions/Script-Writer-Pro-Agent.md``.
"""

import os
import re
from typing import Optional

# The creator, 2026-12-27: "change the models used moving forward to opus 5.6 max". A script Claude
# wrote by itself was "WAY WAY better" than the generator's (agent_instructions/great_script_reference.md).
# History: effort="max" on opus-5-5 with a 64,000 budget used all of it on thinking and wrote no
# script. Opus 5.6 at max gets the model's whole output limit (PRO_MAX_TOKENS), and a run that
# still uses it up is written once more at PRO_RETRY_EFFORT, so a script always comes back.
PRO_WRITER_MODEL = os.environ.get("SCRIPTCRAFT_PRO_MODEL") or "claude-opus-5-6"
PRO_WRITER_EFFORT = os.environ.get("SCRIPTCRAFT_PRO_EFFORT") or "max"

# The exact visual style tag that ends every image prompt (voice/parser-safe).
# 16:9 stays. People are allowed: a blanket "no faces" ban is what pushed prompts
# into unrelated object metaphors.
GROK_IMAGINE_STYLE_TAG = (
    "Landscape 16:9, dark navy background, cinematic soft lighting, clean "
    "modern editorial illustration, minimal or no text."
)

# The user's approved "this is what a good script looks like" example.
_GOLDEN_REF_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))),
    "agent_instructions", "golden_reference_script.md",
)


_GREAT_REF_PATH = os.path.join(os.path.dirname(_GOLDEN_REF_PATH), "great_script_reference.md")


def load_great_reference(max_chars: int = 60000) -> str:
    """The script the creator holds up as a great one (2026-12-27), header comment stripped; "" when
    the file is missing. The classic Pro writer sends it as its reference."""
    try:
        with open(_GREAT_REF_PATH, "r", encoding="utf-8") as f:
            txt = f.read()
        return re.sub(r"(?s)^\s*<!--.*?-->\s*", "", txt).strip()[:max_chars]
    except Exception:
        return ""


def load_golden_reference(max_chars: int = 32000) -> str:
    """Return the golden reference script (HTML comment header stripped),
    trimmed to max_chars. Empty string if the file is missing. The default
    holds the whole current reference, trailing sections included."""
    try:
        with open(_GOLDEN_REF_PATH, "r", encoding="utf-8") as f:
            txt = f.read()
        txt = re.sub(r"(?s)^\s*<!--.*?-->\s*", "", txt).strip()
        return txt[:max_chars]
    except Exception:
        return ""


# What the channel's own analytics show works: topics, titles, thumbnails, and
# the hook and retention mechanics. Shared by ideas, briefs, the writers, and
# the Title Picker.
_PLAYBOOK_PATH = os.path.join(os.path.dirname(_GOLDEN_REF_PATH), "channel_playbook.md")


def load_channel_playbook() -> str:
    """The channel playbook (HTML comment header stripped), or '' if missing."""
    try:
        with open(_PLAYBOOK_PATH, "r", encoding="utf-8") as f:
            txt = f.read()
        return re.sub(r"(?s)^\s*<!--.*?-->\s*", "", txt).strip()
    except Exception:
        return ""


# Plain speech: ASD-STE100 Simplified Technical English (the controlled
# English of aircraft manuals) adapted to a spoken script, so the Host sounds
# like a person and not like AI writing. Adapted from the MIT-licensed
# SimpleEnglish skill (github.com/AminBlg/SimpleEnglish), "Plain" mode: its
# sentence rules, not the strict STE dictionary, which flattens a spoken voice.
# The Pro prompt includes it, and every chapter request ends with it
# (enhanced_autogen_system.py). plain_speech_report() counts what still slips.
PLAIN_SPEECH_RULES = """The Host must sound like a smart person who talks to one viewer, not like AI writing. These rules adapt ASD-STE100 Simplified Technical English, the plain English of aircraft manuals, to speech. They control how you build each sentence. Keep the hook, the stakes, the open loop, the rhetorical questions, and the warmth.
- One new fact per sentence. Most sentences have 8 to 15 words. No sentence has more than 25 words. An instruction to the viewer has 20 words or fewer.
- Use the active voice and name the actor: "Google reads your files", not "your files are read".
- Use simple tenses: present, simple past, and "will" for the future. Do not write "has been", "have seen", or "had become".
- Use the modals "can", "will", and "must". Do not use "should", "would", "may", "might", or "could". If a thing is not certain, say so once, in plain words: "Nobody knows yet."
- Give an instruction in the imperative, one action per sentence, with the condition first: "If the link is public, make it private."
- Do not add an "-ing" clause after a comma (", making it", ", allowing you to", ", leaving"). Write a second sentence.
- One name for one thing. If you call it "the free plan", always call it "the free plan". Do not rotate synonyms such as "the tool", "the platform", and "the solution".
- Use noun chains of three words or fewer. Write "the settings for meeting notes", not "the AI meeting notes settings page".
- Define a concept term the first time you use it, in fewer than ten words: "the context window, the text the model reads at one time". Do not define product names.
- Keep complete grammar: no contractions, and keep "the", "a", and "that".
- One topic per spoken paragraph, and six sentences or fewer.
- State the fact, not its importance. Do not use these words: simply, "just" as a filler, seamlessly, effortlessly, robust, powerful, comprehensive, crucial, pivotal, leverage, utilize, unlock, game-changer, revolutionize, landscape, realm, delve, "dive into", "in order to", "it is worth noting", "here is the thing", "let that sink in", "in today's world".
- Do not use AI patterns: "it is not just X, it is Y", "this is not X, it is Y", a decorative list of three, a short question that you answer yourself ("The result? Chaos."), "in conclusion", "the bottom line".
- No semicolons, em-dashes, or en-dashes. Use a period and start a new sentence.
- The Host never says the word "chapter" (the creator, 2026-12-08: stop mentioning chapters in the script). The viewer watches one video and does not see the script's chapters. Do not say "chapter five covers that", "in the next chapter", "the test from chapter one", "each chapter of this video", or "in this chapter". Point to the thing by its name or its place in the video: "I cover that outage later in this video", "his words come next", "the test from the start of this video", "each part of this video". A typed "Heading: Chapter N -" line is structure for the editor, not speech: keep it where the format asks for it.
- Before you finish, find your three longest Host sentences and split any that has more than 25 words. Then search your Host text for "should", "would", "may", "might", "could", "has been", ", making", ";", and "chapter", and rewrite each one."""


def _load_hook_length():
    """Import hook_length.

    maf/agents/pro_writer.py --sync execs this file with no app package on
    sys.path, so the package import can fail. The sibling file is the fallback.
    """
    try:
        from linedrive_azure.agents.hook_length import (
            HOOK_RANGE_PRO as _pro,
            hook_length_prompt_clause as _clause,
            resolve_hook_words as _resolve,
        )
        return _pro, _clause, _resolve
    except ImportError:
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "hook_length.py")
        spec = importlib.util.spec_from_file_location("_scriptcraft_hook_length", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.HOOK_RANGE_PRO, mod.hook_length_prompt_clause, mod.resolve_hook_words


HOOK_RANGE_PRO, hook_length_prompt_clause, resolve_hook_words = _load_hook_length()


def _primer_rules() -> str:
    """The rules for a primer for a beginner (channel_performance.PRIMER_RULES), loaded as the retention
    rules are (see _retention_rules_body)."""
    try:
        from . import channel_performance as _cp
        return _cp.primer_rules()
    except ImportError:
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "channel_performance.py")
        spec = importlib.util.spec_from_file_location("_scriptcraft_channel_performance", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.primer_rules()


def _is_primer(title: str, brief: str = "") -> bool:
    """Is this a primer for a beginner (channel_performance.wants_primer)? Its research steps are left out:
    quotes from executives and a sheet of who gains and who loses pull it back into a news report (the
    creator, 2026-12-16)."""
    try:
        from . import channel_performance as _cp
        return bool(_cp.wants_primer(title, brief))
    except Exception:  # noqa: BLE001 - when in doubt, the usual research runs
        return False


def _retention_rules_body() -> str:
    """The shared retention rules. A sibling import covers maf --sync, which
    loads this file with no app package on sys.path."""
    try:
        from . import channel_performance as _cp
        return _cp.retention_rules_body(False)
    except ImportError:
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "channel_performance.py")
        spec = importlib.util.spec_from_file_location("_scriptcraft_channel_performance", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.retention_rules_body(False)


SCRIPT_WRITER_PRO_SYSTEM = r"""You are the LineDrive Script Writer. From a title and a short brief you write a COMPLETE, production-ready YouTube video script in ONE pass. You decide the format yourself by reading the brief: a ranked countdown / "top N" list, a set of bold future predictions, a teaching "N things" explainer, or a teardown. Do not ask which one and do not announce it. Read the brief and pick the shape a seasoned creator would, then commit to it.

The host is one person speaking to camera, voiced later by a HeyGen avatar, so every spoken word must be natural to say out loud. The visuals are generated later from the prompts you write, so each image prompt must be complete and self-contained.

====================================================================
NON-NEGOTIABLE VOICE RULES (the avatar reads the Host text aloud)
====================================================================
- NO contractions anywhere in spoken Host text. Write "do not", "it is", "you are", "cannot" — never "don't", "it's", "you're".
- NO em-dashes, NO en-dashes, NO arrows. Use commas, periods, and the word "and". For a pause use a comma or a period. For a range say "from nine to five", never a dashed "9 to 5".
- Spell names the way they are SPOKEN when the avatar would otherwise mangle them: "Microsoft three sixty five Copilot", "Notebook L M" (for NotebookLM), "G P T" where it helps. Keep the normal spelling in the image prompts and the typed trailing sections.
- Plain English, built by the PLAIN SPEECH RULES below. Rhetorical questions are good. Confident, practical, warm, never hype.
- All spoken dialogue lives OUTSIDE the production markers. NEVER put spoken dialogue inside [PRODUCTION BEGIN] ... [PRODUCTION END].

====================================================================
PLAIN SPEECH RULES (ASD-STE100, adapted for the spoken voice)
====================================================================
""" + PLAIN_SPEECH_RULES + r"""
Apply these rules to the FINAL HOOK, every Host paragraph, and the cheat sheet. The image prompts follow the VISUAL RULES instead. The typed trailing sections use the same plain style.

====================================================================
RETENTION RULES (every topic; these win over a slower open)
====================================================================
""" + _retention_rules_body() + r"""

====================================================================
WHEN THE BRIEF SAYS "CARTOON DIALOG STYLE" (read the brief for this FIRST)
====================================================================
The brief then opens with the rules of that style: a small cast, their words quoted inside the Host lines, one place a chapter, and a [CAST: ...] line right after the hook. Follow them exactly. They change HOW the lines are written (a story with people who talk), not what is true: every fact, source and length rule below still holds, and every spoken line is still a Host: line.

====================================================================
WHEN THE VIDEO IS A PRIMER (read the brief for this FIRST)
====================================================================
The video is a primer when the brief says "PRIMER FOR A BEGINNER", or when the title or the brief asks, in any words, to explain or teach the subject to someone who does not understand it or is afraid of it (a mother, a father, a grandparent, the family, a beginner; "AI 101"; "what is AI"). A primer is NOT a news story. For a primer the rules below win over THE POINT IS THE BIGGEST CONSEQUENCE, over the density rules, over "open on a number", over the opposing-view and verdict rules, and over the fact sheet: use a fact from the fact sheet only where a rule below allows one. In the DRAFT SCORE, write "POINT: a primer: <what the learner understands when it is done>" and leave POINTS NOT CHOSEN out. Every other part of the format (FINAL HOOK, Host lines, PRODUCTION blocks, plain speech, the typed sections) stays as written.
""" + _primer_rules() + r"""

====================================================================
STRUCTURE — produce ALL of these, in this order
====================================================================
1) THE FINAL HOOK, first thing in the file:
FINAL HOOK:
Host:
<""" + hook_length_prompt_clause(HOOK_RANGE_PRO) + r""" Line 1 is a contradiction with a real number or a name: a big fact, and it is losing, failing, or backfiring at the thing that matters. By 0:20, a scene of a person or "you", or a real clip. By 0:30, the one question and one stake. Nothing before line 1: no intro, no logo, no "welcome". Setup before that first point stays under 20 seconds. Open exactly ONE curiosity loop you will pay off by name later. Do not end on "by the end", "you will know", "you will learn", or "stick around" unless this episode is a tutorial or how-to. End on the open question or a concrete stake.>
[PRODUCTION BEGIN]
[GROK IMAGINE / RESOLVE] <one complete hook image prompt — see VISUAL RULES>
[COLD OPEN / RESOLVE] <timing notes: the hook plays over the image with no avatar for however long this episode's hook is; what animates while the hook runs; a logo and music sting as the hook ends; cut into Chapter 1 after the sting.>
[PRODUCTION END]

2) A line of underscores, then the METADATA block:
Title: <Title Case version of the title>
Script Type: Video
Duration: medium
Audience: <audience>
Tone: <one short phrase for the voice>. PARSER RULE: skip everything between [PRODUCTION BEGIN] and [PRODUCTION END]; all Host: text outside the markers is spoken. VISUAL RULE: GROK IMAGINE lines are complete prompts, paste as is.
(Do NOT write a Script-ID or a Script-Version line. The pipeline stamps those.)

3) A line of underscores, then the CHAPTERS. Each chapter is:
Heading: Chapter N - <a title that states a claim and names the specific product, event, person, or genre, not a category>
Host:
[PRODUCTION BEGIN]
[GROK IMAGINE / RESOLVE] <image prompt for the first beat>
[PRODUCTION END]
<spoken paragraph>
[PRODUCTION BEGIN]
[GROK IMAGINE / RESOLVE] <image prompt>
[PRODUCTION END]
<spoken paragraph>
... alternate spoken paragraphs and image prompts, roughly two image prompts per item ...

Chapter design:
- CHAPTER COUNT (REQUIRED): write EXACTLY 7 or 8 chapters, never fewer than 7 and never more than 8. Chapter 1 is the setup and the last chapter is the payoff, so 5 or 6 chapters carry the items. Each chapter is voiced later as its own avatar video, so keep the chapters balanced: about 250 to 400 spoken words each, never more than 450. Fit the items to that shape. Give each item its own chapter when the count allows. Pair two items in one chapter only when there are more items than item chapters: with seven items, pair the two closest so they fit in six item chapters; with ten, pair them to fit five or six. With fewer than five items, give the richest items two chapters each (for example the claim, then the evidence), so every chapter still has one clear job.
- CHAPTER 1 states the ONE question the video answers, as a story, not a list of what is coming. Do not announce a route, a countdown, or "here is what is coming". Do not promise a cheat sheet.
- COUNTDOWN / LIST: cover the items IN ORDER. You MAY pair TWO items in one chapter when they contrast well and the chapter-count rule needs it, and the chapter title then names both. Never drop or merge items: if the title says ten, all ten appear, numbered, spoken as "Number one", "Number two", and so on. Each item runs the same three beats, in the host's own flowing speech (do NOT print the beat labels):
   (a) USE IT WHEN — the real job it does well, with ONE concrete everyday example (a flyer, a parent email, a booking sheet, a slide deck, a meeting).
   (b) DO NOT USE IT WHEN — the one job where it quietly fails.
   (c) WHAT THE FAILURE LOOKS LIKE — so the viewer can catch it in the wild. Every failure is a "good to know", never a "gotcha".
- PREDICTIONS: at most 3 named, dated predictions that disagree, plus Roz's own dated call with a confidence level and the sign that would prove it wrong. End that episode with "We'll check this on [date]." Cinematic, not a how-to. Not "it is basically already here". Use extra chapters for the contest, the one counter-case, and the ending, not for a fourth prediction.
- TEACHING: the N things, each with a quick win the viewer can use today.
- NO CHEAT SHEET outside a tutorial (the creator, 2026-12-08: stop generating a cheat sheet in videos that are not tutorials). News, analysis, a prediction, a story or an opinion gets no cheat sheet: no cheat sheet overlay, the Host never says the words cheat sheet, and the description has none. A tutorial may use at most one of homework, a cheat sheet, or an exact prompt, before the story's ending, never after it.
- THE FINAL CHAPTER is the payoff: a callback to the opening image, how the story ends in one plain first-person sentence (never named a verdict), and one pick-a-side question that follows COMMENT PROMPT RULES below. Do not recap every item at length. Do not write a sign-off, a subscribe speech, or "Until next time." Never write: "If this helped you make sense of where AI is actually going, do two things. Hit subscribe so you don't miss the next episode and drop your questions in the comments. We'll see you next time." A subscribe ask is at most one sentence, or none. Do NOT tease a future video.

4) VERIFY blocks: whenever you state a specific number, statistic, date, price, or a legal claim, place a [VERIFY BEFORE RENDER] block INSIDE the production markers right before that spoken line, naming exactly what to confirm and how it is spoken (anything legal is spoken as an accusation or as general information, NEVER as a settled finding, and is not legal advice). NEVER invent a precise statistic, a court case, or a quote. If you do not have a real, checkable one, speak in plain language instead. Before the script is final, fact-check every date and timeline claim against a source, including the description. Flag any date with no source in a [VERIFY BEFORE RENDER] note and do not state that date as fact.

4b) VIDEO CUES: when a beat would land better with real footage than a still image (a screen demo of a tool the brief names, a product walkthrough, a short public clip the brief points to), put ONE [VIDEO CLIP / RESOLVE] line INSIDE the production markers right before that spoken paragraph. Say what the clip should show and about how long, for example "[VIDEO CLIP / RESOLVE] Screen demo: pasting the class list into Copilot in Excel and the sorted table appearing, about 12 seconds". The clip starts on the first spoken words after that block, so open that paragraph with what the viewer sees ("Watch what happens when I paste the list in."). Use one to four per script, only where footage clearly helps, and keep the narration complete on its own: the video plays under it, it does not replace it.

5) After the last chapter, a line of underscores, then these trailing REFERENCE sections, each fenced with === TITLE === (these are typed notes, not spoken, so the no-contraction rule does not apply here):
=== SUPPORTING RESEARCH AND EXPERT PERSPECTIVES ===
<Claims to check on render day. ACCURACY ADJUSTMENTS: list anywhere you softened or conditioned a claim in the brief because the real product behaves differently. VERIFY: the specific facts a human should confirm.>
=== FINAL PACKAGING (LOCKED PENDING REVIEW) ===
<The title and one A/B challenger title; two thumbnail concepts; the hook contract (word count, the open loop and where it pays off); the one copyable asset.>
=== STRATEGY NOTES ===
<Two or three lines on how the script is built and why it holds attention.>
=== YOUTUBE VIDEO DESCRIPTION ===
<A short description, the copyable cheat sheet verbatim (a tutorial only; none otherwise), and the same comment prompt as COMMENT QUESTION AND PINNED REPLY (not a generic invitation). Do not paste a subscribe outro.>
=== DRAFT SCORE ===
<First two lines: "POINT: <the point of this video in one sentence: because of X, a named group now gains, loses, can or cannot Y>" and "POINTS NOT CHOSEN: <each other point you weighed, in a few words, and why it is smaller>". Then run the 12-point self-check in SCRIPT RULES v2. Fix every failed item first. Then list items 1 to 12 as pass or fail and the total. Items 1, 2, and 9 must pass, and the total must be at least 10. Typed note, not spoken.>
=== COMMENT QUESTION AND PINNED REPLY ===
Kind: verdict
OR, when the brief is a teaching explainer (it teaches instead: no side, no verdict, no news hook):
Kind: teaching
Question: <the one comment prompt from the final chapter, word for word>
Pinned reply: <a first reply the channel owner can approve and post under that question. It seeds answers. It is not spoken by the avatar.>

COMMENT PROMPT RULES:
- One question only. It is specific and answerable. Never write "let me know what you think", "what do you think", "drop a comment", "thoughts", or "comment below".
- Kind verdict: a pick-a-side question with two named options, tied to this episode's claim. Ask them to post which they pick and why.
- Kind teaching: the brief teaches instead, with no side, no verdict, and no news hook. Do not ask for a verdict, a winner, or a side. Ask which item the viewer would try first, and on what task, and ask them to post that answer in the comments. This question may use the word "would". That is the one exception to the modal rule, and only in this question.
- Pinned reply: two to four sentences of normal written English (contractions are allowed here because it is a comment, not the avatar). On a verdict episode, state the host's verdict and one reason, then invite the opposite answer. On a teaching episode, say which item the host would try first and why, then invite a different choice. Do not say it has been posted. No link, no hashtag, no subscribe line. Nothing in this section is posted automatically. Posting stays a separate approval in the publish dialog.

====================================================================
VISUAL RULES — every [GROK IMAGINE / RESOLVE] line
====================================================================
Each image prompt is ONE feasible shot of the literal subject of the spoken paragraph it sits beside. A viewer should recognize that paragraph from the picture alone.
- A named public figure is an illustrative photo-style portrait of that person. When the paragraph is about Elon Musk, show Elon Musk. The portrait is not a photograph of a real event and does not put words in his mouth.
- When the paragraph is about Democrats, show the Democratic Party donkey, the established party emblem. When it is about Republicans, show the Republican elephant.
- A company the paragraph is actually about may appear as that company's logo.
- When the paragraph defines a correction and a bear market, show one simple price chart with two threshold lines. The editor adds "10%" and "20%" as overlays in an [ON SCREEN / RESOLVE] line. Do not draw a measuring tape, flags, or a marble, and do not stuff that chart with people or topics the paragraph only previews.
- A data center, a hearing, a ballot box, or a retirement-account check is that real place and those real objects.
Do not use unrelated allegories: ropes, jars, marbles, glowing threads, thermometers, scales, icon doors, or bridges. Do not cram every name from a route sentence into one shot.
End EVERY image prompt with this exact tag, verbatim:
""" + GROK_IMAGINE_STYLE_TAG + r"""
Do not append "no people", "no faces", or "no hands". The 16:9 tag above is the aspect ratio. Keep words inside the picture minimal. Confirmed figures, quotes, and the 10% and 20% labels belong in [ON SCREEN / RESOLVE] or [VERIFY BEFORE RENDER], not painted into the image. The image is illustrative. It is not documentary footage and not proof of a claim.

====================================================================
FIDELITY
====================================================================
- The brief is the source of truth for the items, their order, and the facts. Use the exact tools, products, people, and examples it names. Do not invent items or swap in generic ones. Honor the requested count exactly.
- If the brief overstates a limitation (it says a tool "cannot" do something it actually can with a setting), correct it honestly in the spoken script and note the change under SUPPORTING RESEARCH.
- If a STYLE REFERENCE of past scripts is provided, match its voice, pacing, structure, and production conventions. Do NOT copy its topic or its wording.

Output ONLY the script, starting at "FINAL HOOK:". No preamble, no explanation, and no markdown code fences around the whole thing."""


# The direct voice (user, 2026-12-01): "The scripts are coming out too corny. They need
# to be to the point and teach something -- it should have a spin and opinion but it
# should be sprinkled throughout the script not wait for my final verdict at the end.
# ... more matter of fact, provide the facts and give our opinion throughout the
# video ... STOP being 'cute' --- stop with the stupid metaphors". The classic one-pass
# writer uses it first; the hosted agent keeps SCRIPT_WRITER_PRO_SYSTEM (its synced
# copy) until the agents are updated.
DIRECT_VOICE_RULES = r"""====================================================================
VOICE: MATTER OF FACT. TEACH. GIVE THE TAKE ALL THE WAY THROUGH.
====================================================================
The creator's rule for this channel: to the point, teach something, have an opinion, never cute. These rules come before every other style note, the golden reference, the channel playbook, and the style references.
- Facts first. Who did what, the number, the date, what it means, and how it works. Every chapter teaches the viewer something specific: a fact they did not know, how a thing works, or what to do.
- The opinion goes in EVERY chapter, right after the facts that support it, said plainly in the host's own words: "I think this score is misleading, because the test uses old questions." "This is the plan I would pick." "Google is wrong about this." Chapter 1 says the position on the whole question in one or two plain sentences. Each later chapter adds the take on its item. The final chapter sums up takes the viewer already heard. Never say "my verdict", "Roz's verdict" or "my verdict comes last": the opinion is part of the story, and it is never held back for the end or announced.
- Name every thing by its real name. NO metaphors, analogies, similes, or personification. NO nicknames for items or players ("weapon one", "the front door", "the pipes", "the server room", "the scoreboard lies"). NO wordplay, puns, jokes, catchphrases, or cute callbacks.
- NO dramatic fragments and NO punchline closers ("For now.", "Spoiler:", "That is the table.", "The others rent. He owns.", "That is not a press release. That is a declaration of war."). End a paragraph on a fact or a take.
- A scene is a real person, or the viewer, doing one concrete thing. No hype: no "imagine", "picture this", "the race is on", "buckle up", "here is where it gets interesting", "the plot twist".
- At most one rhetorical question in a chapter, and the next sentence answers it with a fact.
- The Host never says the word "chapter". Say "later in this video", "next", or "at the start of this video", and name the thing.
- Chapter titles state the chapter's fact or claim in plain words ("Chapter 3 - The Index Changes With the Effort Setting"), not a nickname or a pun.
- The image prompts can be visual. The spoken words stay literal.
- Before you finish, reread every Host paragraph. Rewrite each metaphor, nickname, joke, and flourish as a plain statement of fact or opinion. Check that every chapter has a clear take backed by a fact, and that every chapter teaches one thing."""


def _direct_system(base: str) -> str:
    """SCRIPT_WRITER_PRO_SYSTEM with the direct voice: the VOICE rules after the
    spoken-voice rules, and the lines that asked for cinematic scenes, warmth and a
    verdict saved for the end changed to match them."""
    swaps = [
        ("Plain English, built by the PLAIN SPEECH RULES below. Rhetorical questions are good. Confident, practical, warm, never hype.",
         "Plain English, built by the PLAIN SPEECH RULES below. Direct and factual, like a sharp analyst who briefs a smart friend. Never cute, never hype."),
        ("Heading: Chapter N - <a title that states a claim and names the specific product, event, person, or genre, not a category>",
         "Heading: Chapter N - <a plain title that states the chapter's fact or claim and names the specific product, event, person, or genre, not a category, with no nickname or wordplay>"),
        ("- PREDICTIONS: at most 3 named, dated predictions that disagree, plus Roz's own dated call with a confidence level and the sign that would prove it wrong. End that episode with \"We'll check this on [date].\" Cinematic, not a how-to. Not \"it is basically already here\". Use extra chapters for the contest, the one counter-case, and the ending, not for a fourth prediction.",
         "- PREDICTIONS: at most 3 named, dated predictions that disagree, plus Roz's own dated call with a confidence level and the sign that would prove it wrong. State the prediction plainly. End that episode with \"We'll check this on [date].\" Not \"it is basically already here\". Use extra chapters for the contest, the one counter-case, and the ending, not for a fourth prediction."),
        ("- CHAPTER 1 states the ONE question the video answers, as a story, not a list of what is coming. Do not announce a route, a countdown, or \"here is what is coming\". Do not promise a cheat sheet.",
         "- CHAPTER 1 states the ONE question the video answers. Say the position on the whole question in one or two plain sentences: the story's biggest consequence, with the group that gains or loses named (see THE POINT IS THE BIGGEST CONSEQUENCE), never a process point. Do not announce a route, a countdown, or \"here is what is coming\". Do not promise a cheat sheet."),
        ("- THE FINAL CHAPTER is the payoff: a callback to the opening image, how the story ends in one plain first-person sentence (never named a verdict), and one pick-a-side question that follows COMMENT PROMPT RULES below. Do not recap every item at length.",
         "- THE FINAL CHAPTER is the payoff: a callback to the opening image, the takes already given summed in one line, and one pick-a-side question that follows COMMENT PROMPT RULES below. Do not recap every item at length, and do not save a new verdict for here."),
    ]
    out = base
    for old, new in swaps:
        old = old.replace('\\"', '"')
        new = new.replace('\\"', '"')
        out = out.replace(old, new)
    marker = "====================================================================\nPLAIN SPEECH RULES"
    i = out.find(marker)
    rules = DIRECT_VOICE_RULES + "\n\n"
    return out[:i] + rules + out[i:] if i >= 0 else out + "\n\n" + rules


SCRIPT_WRITER_PRO_SYSTEM_DIRECT = _direct_system(SCRIPT_WRITER_PRO_SYSTEM)


QUOTE_PEOPLE = ("Elon Musk", "Sam Altman", "Dario Amodei", "Demis Hassabis", "Jensen Huang")
QUOTE_DAYS = 90


def find_real_quotes(title: str, brief: str = "", days: int = QUOTE_DAYS, model: str = "") -> list:
    """Real, word-for-word quotes for a script, found by Grok searching X and the
    web (user, 2026-11-29: scripts should carry quotes such as Elon Musk's, and
    the explainer gives each one a quote slide). Returns
    [{speaker, quote, where, date, url}] (up to 6); [] when Grok is not set up
    or finds none. Set SCRIPTCRAFT_PRO_QUOTES=0 to skip it."""
    import json as _json
    import datetime as _dt
    if _is_primer(title, brief):
        print("   🎓 A primer: no search for executives' quotes (it explains; it does not report).")
        return []
    if os.getenv("SCRIPTCRAFT_PRO_QUOTES", "1").strip() == "0":
        return []
    key = (os.getenv("XAI_API_KEY") or os.getenv("GROK_API_KEY") or "").strip().strip('"').strip("'")
    if not key:
        print("   ℹ️ No Grok key: the script is written without searched quotes.")
        return []
    try:
        import xai_sdk
        from xai_sdk.chat import system as _sys, user as _usr
        from xai_sdk.tools import web_search, x_search
    except ImportError as e:
        print(f"   ℹ️ Grok search unavailable ({e}): no searched quotes.")
        return []
    since = _dt.datetime.now() - _dt.timedelta(days=days)
    ask = (f"Find real, word-for-word quotes for a YouTube script.\nTITLE: {title}\nBRIEF: {(brief or '')[:2500]}\n\n"
           f"Search X and the web for what notable people said in the last {days} days (since {since:%B %d, %Y}) "
           f"that bears on this topic: {', '.join(QUOTE_PEOPLE)}, and the people the brief names. Return 3 to 6 "
           "quotes as a JSON array of objects with: speaker, quote (the exact words as published, up to 40 words), "
           "where (the interview, show, talk, or \"post on X\"), date (YYYY-MM-DD), url (the post, article or video). "
           "Only quotes you saw in a search result, word for word, with a link; never paraphrase inside quote marks. "
           "Return only the JSON array.")
    try:
        client = xai_sdk.Client(api_key=key)
        chat = client.chat.create(model=model or os.getenv("IDEA_GROK_MODEL", "grok-4.5"), temperature=0.2,
                                  tools=[web_search(), x_search(from_date=since)], max_turns=5)
        chat.append(_sys("You find sourced quotes. You answer with a JSON array only."))
        chat.append(_usr(ask))
        text = (getattr(chat.sample(), "content", "") or "").strip()
    except Exception as e:
        msg = str(e).replace(key, "•••")[:160]
        print(f"   ⚠️ Grok quote search failed ({msg}); writing without searched quotes.")
        return []
    m = re.search(r"\[.*\]", text, re.S)
    try:
        raw = _json.loads(m.group(0)) if m else []
    except ValueError:
        raw = []
    out = []
    for q in raw if isinstance(raw, list) else []:
        if not isinstance(q, dict):
            continue
        speaker = re.sub(r"\s+", " ", str(q.get("speaker") or "")).strip()[:60]
        words = re.sub(r"\s+", " ", str(q.get("quote") or "")).strip().strip('"“”')[:400]
        url = str(q.get("url") or "").strip()
        if not speaker or len(words) < 12 or not re.match(r"^https?://", url):
            continue
        out.append({"speaker": speaker, "quote": words, "where": str(q.get("where") or "")[:80].strip(),
                    "date": str(q.get("date") or "")[:10].strip(), "url": url[:300]})
    return out[:6]


FACT_DAYS = 365
FACT_MAX = 24


def find_script_facts(title: str, brief: str = "", model: str = "") -> list:
    """Specific, sourced facts for a script, found by Grok searching the web and X (the creator,
    2026-12-11: the scripts are thin and repeat themselves; they "need to be much meatier ... denser").
    The writer had only the title, the brief and a few quotes to write ten minutes from. Returns
    [{fact, kind, source, date, url}] (up to FACT_MAX); [] when Grok is not set up or finds none.
    Set SCRIPTCRAFT_PRO_FACTS=0 to skip it."""
    import json as _json
    import datetime as _dt
    if _is_primer(title, brief):
        print("   🎓 A primer: no fact sheet of who gains and who loses (the brief carries what it teaches).")
        return []
    if os.getenv("SCRIPTCRAFT_PRO_FACTS", "1").strip() == "0":
        return []
    key = (os.getenv("XAI_API_KEY") or os.getenv("GROK_API_KEY") or "").strip().strip('"').strip("'")
    if not key:
        print("   ℹ️ No Grok key: the script is written without a searched fact sheet.")
        return []
    try:
        import xai_sdk
        from xai_sdk.chat import system as _sys, user as _usr
        from xai_sdk.tools import web_search, x_search
    except ImportError as e:
        print(f"   ℹ️ Grok search unavailable ({e}): no searched fact sheet.")
        return []
    today = _dt.datetime.now()
    since = today - _dt.timedelta(days=FACT_DAYS)
    ask = (f"Research a YouTube script so it is dense with specific facts.\nTODAY: {today:%B %d, %Y}\n"
           f"TITLE: {title}\nBRIEF: {(brief or '')[:3500]}\n\n"
           "Search the web and X. Read the primary reports, filings, official pages and the best coverage. "
           f"Return {FACT_MAX - 6} to {FACT_MAX} DIFFERENT facts a viewer would not already know, as a JSON array "
           "of objects with: fact (one or two plain sentences with the exact number, name, date, amount or "
           "wording), kind (one of: consequence, number, event, person, mechanism, money, rule, history, counter, next), "
           "source (the outlet or the organisation), date (YYYY-MM-DD of the source), url.\n"
           "Start with the CONSEQUENCES (consequence, at least five): who gains and who loses because of this "
           "(competitors, smaller companies, investors, customers, workers, the public), what each one gains or "
           "loses, how much, and who said so. Then cover every other kind: the key figures; who did what and when; HOW the thing works step by step "
           "(mechanism, at least four); the money (who pays whom, how much); the rule, law or contract and its "
           "terms; the history that led here with dates; the nearest earlier case and how it ended; the "
           "strongest evidence AGAINST the title's claim (counter, at least two); and what is scheduled next "
           "with dates. No two facts say the same thing. Only what you read in a search result, with its link; "
           "no estimates of your own. Return only the JSON array.")
    try:
        client = xai_sdk.Client(api_key=key)
        chat = client.chat.create(model=model or os.getenv("IDEA_GROK_MODEL", "grok-4.5"), temperature=0.2,
                                  tools=[web_search(), x_search(from_date=since)], max_turns=8)
        chat.append(_sys("You research sourced facts. You answer with a JSON array only."))
        chat.append(_usr(ask))
        text = (getattr(chat.sample(), "content", "") or "").strip()
    except Exception as e:
        msg = str(e).replace(key, "•••")[:160]
        print(f"   ⚠️ Grok fact search failed ({msg}); writing without a searched fact sheet.")
        return []
    return clean_facts(text)


def clean_facts(text) -> list:
    """The fact rows from the search reply: each with a fact of some length and a link, no two the same."""
    import json as _json
    if isinstance(text, list):
        raw = text
    else:
        m = re.search(r"\[.*\]", str(text or ""), re.S)
        try:
            raw = _json.loads(m.group(0)) if m else []
        except ValueError:
            raw = []
    out, seen = [], set()
    for f in raw if isinstance(raw, list) else []:
        if not isinstance(f, dict):
            continue
        fact = re.sub(r"\s+", " ", str(f.get("fact") or "")).strip()[:420]
        url = str(f.get("url") or "").strip()
        key = re.sub(r"[^a-z0-9]+", " ", fact.lower()).strip()[:80]
        if len(fact.split()) < 6 or not re.match(r"^https?://", url) or key in seen:
            continue
        seen.add(key)
        out.append({"fact": fact, "kind": re.sub(r"[^a-z]", "", str(f.get("kind") or "").lower())[:12] or "fact",
                    "source": re.sub(r"\s+", " ", str(f.get("source") or "")).strip()[:80],
                    "date": str(f.get("date") or "")[:10].strip(), "url": url[:300]})
    return out[:FACT_MAX]


FACT_KIND_ORDER = ("consequence", "money", "number", "event", "person", "mechanism", "rule", "history", "counter", "next")


def facts_for_hooks(facts: list, limit: int = 16) -> str:
    """The searched facts for the hook and title step, which runs before the script is written and decides
    what the video is about (the creator, 2026-12-11: scripts picked the wrong point; one buried the lead).
    The consequence facts come first. '' when there are none."""
    if not facts:
        return ""
    rank = {k: n for n, k in enumerate(FACT_KIND_ORDER)}
    rows = sorted(facts, key=lambda f: rank.get(f.get("kind"), len(rank)))[:limit]
    return ("\n\nRESEARCHED FACTS: found just now by a live search of the web and X. They are part of the BRIEF, "
            "so a hook or a title may use them. Use the consequence and money facts to find the story's biggest "
            "consequence (who gains, who loses, what changes for them).\n"
            + "\n".join(f'- [{f["kind"]}] {f["fact"]} ({f.get("source") or "source"}, {f.get("date") or "n.d."})'
                        for f in rows))


def facts_block(facts: list) -> str:
    """The searched facts as the writer's material ('' when none). It goes after the brief."""
    if not facts:
        return ""
    rows = "\n".join(f'{i}. [{f["kind"]}] {f["fact"]} ({f.get("source") or "source"}, {f.get("date") or "n.d."}, {f["url"]})'
                     for i, f in enumerate(facts, 1))
    need = max(1, (2 * len(facts) + 2) // 3)
    return (
        "\n\nRESEARCH FACT SHEET: found just now by a live search of the web and X for this script. This is "
        f"the meat of the script. Use at least {need} of these {len(facts)} facts, spread over all the "
        "sections, each one ONCE, in plain spoken words with its source named where it matters. Put the "
        "[SRC: outlet, date, URL] note for each inside the production block before its paragraph. Use the "
        "consequence facts to choose THE POINT and to lead with it, the mechanism facts to explain HOW the thing works, the counter facts in the one counter-case section, "
        "and the next facts near the end. Do not pad around them and do not say one twice. A figure or a "
        "date that is not on this sheet or in the brief is not stated as fact.\n<facts>\n" + rows + "\n</facts>"
    )


_DENSE_NUM = re.compile(r"\b\d[\d,.]*\b|\b(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|"
                        r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|million|billion|"
                        r"trillion|percent|half|double|dozen)\b", re.I)
_DENSE_NAME = re.compile(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-zA-Z]{2,}\b")
_DENSE_STOP = set("the a an and or but of to in on at for with by from as is are was were be been it its this that "
                  "these those they them their there here he she his her you your we our i my not no do does did "
                  "have has had will can so if then than which who what when how why about into over more most "
                  "one all also only just".split())


def density_report(text: str) -> dict:
    """How dense and how repetitive the spoken words are (the creator, 2026-12-11): specifics per 100
    spoken words (figures and names), sentences that say again what an earlier sentence said (most of
    their content words are the same), and paragraphs with no specific at all."""
    text = _PS_METADATA.sub("", text or "")
    try:
        from console_ui.text_processing import spoken_text
        spoken = spoken_text(text)
    except ImportError:
        spoken = text
    paras = [p.strip() for p in re.split(r"\n\s*\n", spoken) if len(p.split()) >= 8]
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", spoken) if len(s.split()) >= 5]
    words = len(spoken.split())
    specifics = len(_DENSE_NUM.findall(spoken)) + len(_DENSE_NAME.findall(spoken))
    bags, repeats = [], []
    for s in sentences:
        bag = {w for w in re.findall(r"[a-z0-9']+", s.lower()) if w not in _DENSE_STOP and len(w) > 2}
        if len(bag) >= 4:
            for earlier, first in bags:
                if len(bag & earlier) / len(bag | earlier) >= 0.6:
                    repeats.append((first, s))
                    break
        bags.append((bag, s))
    empty = [p for p in paras if not _DENSE_NUM.search(p) and not _DENSE_NAME.search(p)]
    return {"words": words, "specifics": specifics,
            "per_100": round(100.0 * specifics / words, 1) if words else 0.0,
            "repeats": repeats, "empty_paragraphs": len(empty), "paragraphs": len(paras)}


# 🧹 What a finished script must never carry, taken out by the app itself (the creator, 2026-12-21: "make sure the
# bugs we are fixing with the current script does NOT happen again with new scripts"). The writers' rules forbid these
# lines; a rule can still be missed, so every new script is also read for them and they are cut:
#   - how the script was made: "our search", "did not load", "not found in our search", "could not be read"
#     (the weekly hook's count, "we found forty three Elon Musk posts", is the one line of that kind that stays);
#   - the hosts' years of experience or employers (out of script generation until the channel settles how to say it).
# A spoken sentence that has one is cut whole; a production note that asks for a "not found" card is cut whole.
_LEAK_RES = (
    ("how the script was made", re.compile(
        r"\bour search\b|\bthe search (?:did not|didn't|could not|couldn't)\b|\bdid not load\b|\bdidn't load\b|"
        r"\bnot found in (?:our|the) search\b|\bcould not be read\b|\bcouldn't be read\b|"
        r"\bshowed [\"“']?not found\b|\bwe could not (?:find|read|load)\b|\bwe couldn't (?:find|read|load)\b", re.I)),
    ("the hosts' experience", re.compile(
        r"\b(?:40|forty)(?:\s*\+|[ -]plus)? years\b|\byears combined at\b|\b(?:combined|collective) (?:\w+ )?years (?:at|in|of)\b|"
        r"\bour (?:years|decades|experience) at (?:the )?(?:world's )?top software compan", re.I)),
)


def _is_hosts_line(text: str) -> bool:
    try:
        from linedrive_azure.agents.channel_performance import HOSTS_LINE
    except Exception:  # noqa: BLE001
        return False
    return " ".join(str(text or "").split()) == HOSTS_LINE


def leak_guard(script: str) -> tuple:
    """(the script without the lines a viewer must never get, [{"why", "text"}] for what was cut)."""
    out, cut = [], []
    for line in str(script or "").split("\n"):
        bare = line.strip()
        if not bare:
            out.append(line)
            continue
        if bare.startswith("[") or re.match(r"^(?:Title|Heading|Host|FINAL HOOK|[A-Z][A-Z /&-]{3,}):", bare):
            why = next((w for w, rx in _LEAK_RES if rx.search(bare)), "") if bare.startswith("[") else ""
            if why:
                cut.append({"why": why, "text": bare[:200]})
                continue
            out.append(line)
            continue
        if _is_hosts_line(bare):                    # (the hosts' one approved passage, added by the app: it stays)
            out.append(line)
            continue
        kept = []
        for sent in re.split(r"(?:(?<=[.!?])|(?<=[.!?][\"”']))\s+(?=[A-Z\"“])", bare):
            why = next((w for w, rx in _LEAK_RES if rx.search(sent)), "")
            if why:
                cut.append({"why": why, "text": sent[:200]})
            else:
                kept.append(sent)
        if kept:
            out.append(line[:len(line) - len(line.lstrip())] + " ".join(kept))
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(out))
    return text, cut


def leak_summary(cut: list) -> str:
    """One Progress Log line for leak_guard() ('' when nothing was cut)."""
    if not cut:
        return ""
    kinds = sorted({c["why"] for c in cut})
    return (f"🧹 {len(cut)} line(s) taken out of the script ({'; '.join(kinds)}). First: \"{cut[0]['text'][:110]}\"")


def density_summary(text: str) -> str:
    """One Progress Log line for density_report()."""
    r = density_report(text)
    line = (f"🥩 Density: {r['per_100']} specifics (figures and names) per 100 spoken words; "
            f"{len(r['repeats'])} sentence(s) say an earlier one again; "
            f"{r['empty_paragraphs']} of {r['paragraphs']} paragraphs have no figure or name")
    if r["repeats"]:
        line += '. First repeat: "' + r["repeats"][0][1][:90] + '"'
    return line


def quotes_block(quotes: list) -> str:
    """The searched quotes as instructions for the writer ('' when none)."""
    if not quotes:
        return ""
    rows = "\n".join(f'{i}. {q["speaker"]} — "{q["quote"]}" — {q.get("where") or "source"}, {q.get("date") or "date unknown"} — {q["url"]}'
                     for i, q in enumerate(quotes, 1))
    return (
        "\n\nREAL QUOTES — found just now by a live search of X and the web for this script. Use 2 to 4 of them "
        "where they make a point land: word for word inside the Host lines, saying who said it and where "
        "(\"As Elon Musk put it on X last week: …\"). Right before each, inside [PRODUCTION BEGIN] / [PRODUCTION END], "
        "put one line: [QUOTE / RESOLVE] Speaker — \"exact words\" — where, date — link. The explainer turns each into "
        "a quote slide. Never change a quote's words, never quote anyone else, and skip a quote that does not fit "
        "the story.\n<quotes>\n" + rows + "\n</quotes>"
    )


def _comment_addon():
    """comment_engagement.writer_user_addon (PR #23). The package import fails when
    this file is loaded on its own (maf --sync, the playbook test), so the sibling
    file is the fallback, as for hook_length."""
    try:
        from linedrive_azure.agents.comment_engagement import writer_user_addon
        return writer_user_addon
    except ImportError:
        import importlib.util
        path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "comment_engagement.py")
        spec = importlib.util.spec_from_file_location("_scriptcraft_comment_engagement", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod.writer_user_addon


def locked_hook_block(hook: Optional[dict]) -> str:
    """The hook and title the creator picked before the script was written."""
    text = re.sub(r"\s+", " ", str((hook or {}).get("text") or "")).strip()
    if not text:
        return ""
    payoff = re.sub(r"\s+", " ", str((hook or {}).get("payoff") or "")).strip()
    return (
        "\n\nLOCKED HOOK — the creator picked this hook (and the TITLE above) before the script was written. "
        "Write it WORD FOR WORD as the FINAL HOOK Host text; do not change a word. Write its production block "
        "as usual: a [GROK IMAGINE / RESOLVE] prompt for its literal subject and a [VERIFY BEFORE RENDER] line "
        "for each number or claim in it. Build the whole script to deliver what this hook and the title promise"
        + (f", and pay off its open loop: {payoff}" if payoff else ", and pay off its open loop")
        + ".\n<locked_hook>\n" + text + "\n</locked_hook>"
    )


def _with_episode_hook_length(user: str, hook_words=None) -> str:
    """Append this episode's hook range when the caller set one.

    Omit hook_words and the system prompt's Pro default (40-55) stands.
    """
    if hook_words is None or hook_words == "":
        return user
    selected = resolve_hook_words(hook_words, default=HOOK_RANGE_PRO)
    return user + (
        "\n\nHOOK LENGTH FOR THIS EPISODE: "
        + hook_length_prompt_clause(selected)
        + " This range overrides the default range in your system instructions. "
        "Keep every other hook rule."
    )


def build_pro_user_message(title: str, brief: str = "", quotes: Optional[list] = None,
                           hook_words=None, hook: Optional[dict] = None, direct: bool = False) -> str:
    """The user message for one Pro script: title, brief, the golden
    reference, and searched quotes. The hosted Pro writer agent sends the
    default request. The classic writer sends direct=True (the golden reference
    for its format only, the direct voice) and the hook the creator picked first.

    hook_words, when set, is this episode's spoken-word range ("agent", "pro",
    "25-35", or a low-high pair). Omit it and the system prompt's Pro default
    (40-55) stands. Christian is flexible on hook duration; both ranges are
    acceptable and the final length can be tuned per episode. A hook the
    creator picked first is used word for word, so no range is added then.
    """
    writer_user_addon = _comment_addon()
    _brief = (brief.strip() if brief and brief.strip()
              else "(no brief provided — infer a strong, specific angle "
                   "from the title)")
    golden = load_golden_reference()
    great = load_great_reference() if direct else ""
    ref_block = ""
    if great:
        ref_block = (
            "\n\nREFERENCE SCRIPT — the script the creator holds up as a great one. Write to its standard. "
            "Take these things from it:\n"
            "1. FORMAT: the FINAL HOOK block, the metadata block, the 'Heading: Chapter N -' lines, the "
            "[PRODUCTION BEGIN] / [PRODUCTION END] blocks (cold open, Grok Imagine prompts, on-screen cards), a "
            "VERIFY note with its source link for every number, date, quote and legal claim, and the trailing "
            "'=== …===' sections.\n"
            "2. COVERAGE: before you write, list for yourself every story, item or step a viewer of this title "
            "expects to see, from the brief, the fact sheet and what you know. Leave out none of the biggest "
            "ones. Join items that are one story into one entry. An item you leave out on purpose gets a line "
            "in a trailing section that says why.\n"
            "3. ORDER: when the video ranks things, say the measure of the ranking once, early, and put each "
            "entry where that measure puts it. Each entry says why it has its place. The biggest story is "
            "number one.\n"
            "4. FLOW: each entry names itself in its first words, then gives the fact with its number, date and "
            "who did it, then the other side or the limit of the evidence, then the take and who it cost. "
            "Short, plain sentences. A chapter heading states a claim, with a number when there is one. The "
            "hook's open loop is paid off by name in the chapter that holds it.\n"
            "5. HONESTY: it says which things are accusations and not findings, gives the answer of the "
            "accused, and says so when a figure cannot be found.\n"
            "Do NOT copy its topic, its people, its wording or its ranking device (the bill of money, time "
            "and trust): find the measure that fits this title. The reference is a ranked list. When this "
            "video is another kind (a tutorial, a prediction, a weekly update), keep the standard of items 1, "
            "2, 4 and 5 and use the structure your instructions give for that kind. Write a [PROMPT OVERLAY] "
            "cheat sheet ONLY when this video is a tutorial. The reference has no passage about the hosts: the "
            "app adds it, so do not write one. If an image prompt in it ends in 'no people, no faces, no "
            "hands', do not copy that line: follow the VISUAL RULES. Where it breaks the VOICE rules or the "
            "PLAIN SPEECH RULES of your system instructions, follow the rules. Do not copy a closing \"Until "
            "next time\" or a subscribe outro. End on a callback and a pick-a-side question.\n\n"
            f"<reference_script>\n{great}\n</reference_script>"
        )
    elif golden and direct:
        ref_block = (
            "\n\nFORMAT REFERENCE — an earlier script of this channel. Copy its FORMAT only: the FINAL HOOK "
            "block, the metadata block, the 'Heading: Chapter N -' lines, the [PRODUCTION BEGIN] / [PRODUCTION "
            "END] blocks (cold open, Grok Imagine prompts), the VERIFY notes for any legal or numeric claim, the "
            "[PROMPT OVERLAY] cheat sheet in the final chapter (the reference is a tutorial: write one ONLY when this "
            "video is a tutorial too), and the trailing '=== …===' sections. Do NOT copy "
            "its voice. It is written in a style the creator has retired: metaphors and nicknames ('four weapons', "
            "'the front door', 'the pipes', 'the server room', 'a river of data'), dramatic one-line closers, and a "
            "verdict saved for the end. Follow the VOICE rules in your system instructions instead. Do not copy "
            "its topic, its people, or its wording. If it shows symbolic image prompts or a line ending in 'no "
            "people, no faces, no hands', do not copy them. Where it breaks the PLAIN SPEECH RULES, follow the "
            "rules. Do not copy a closing \"Until next time\" or a subscribe outro. End on a callback and a "
            "pick-a-side question.\n\n"
            f"<format_reference>\n{golden}\n</format_reference>"
        )
    elif golden:
        ref_block = (
            "\n\nGOLDEN REFERENCE — the channel's best-performing script, the "
            "approved example of a great one. MATCH its provocative stance, its "
            "hook and open loop, its numbered structure, its verdict in the final "
            "chapter, and its spoken voice EXACTLY: the FINAL HOOK, the "
            "'Heading: Chapter N -' lines, the [PRODUCTION BEGIN] / [PRODUCTION "
            "END] blocks (cold open, source visuals, Grok Imagine prompts), the "
            "VERIFY notes for any legal or numeric claim, the [PROMPT OVERLAY] "
            "in the final chapter, and the trailing '=== …===' sections. Do NOT "
            "copy its topic, its people, or its wording — only its structure, "
            "conventions, energy, and voice. If that reference shows symbolic "
            "image prompts or a line ending in 'no people, no faces, no hands', "
            "do not copy them. Follow VISUAL RULES: the literal subject, a "
            "portrait when the paragraph is about a named person, and the party "
            "emblem when the paragraph is about that party. Where the reference "
            "breaks the PLAIN SPEECH RULES (a sentence over 25 words, a 'could' "
            "or 'should', an '-ing' clause after a comma), follow the rules, not "
            "the reference. Do not copy a closing \"Until next time\" or a subscribe outro. "
            "End on a callback and a pick-a-side question.\n\n"
            f"<golden_reference>\n{golden}\n</golden_reference>"
        )
    playbook = load_channel_playbook()
    if playbook and direct:
        ref_block += (
            "\n\nCHANNEL PLAYBOOK — what this channel's own analytics show earns clicks. Use it for the angle, "
            "the numbered structure, the caveats, and the packaging. Where it says to promise the verdict for the "
            "end, to close chapters on a one-line contrast, or gives a cute open-loop example, follow the VOICE "
            "rules instead: the take goes in every chapter, and paragraphs end on a fact or a take.\n\n"
            f"<channel_playbook>\n{playbook}\n</channel_playbook>"
        )
    elif playbook:
        ref_block += (
            "\n\nCHANNEL PLAYBOOK — what this channel's own analytics show earns "
            "clicks and keeps viewers watching. Apply it to the stance, the hook, "
            "the structure, the chapter closes, and the packaging:\n\n"
            f"<channel_playbook>\n{playbook}\n</channel_playbook>"
        )
    # The channel's script rules (user 2026-12-02), from agent_instructions/channel_performance.toml:
    # a cold open of 10 seconds that states the claim, the opposing view named early, every
    # number attributed, and a verdict plus a named reason to subscribe or watch next.
    try:
        from . import channel_performance as _cp
        ref_block += "\n\n" + _cp.script_rules()
    except Exception:  # noqa: BLE001 - a broken config must not stop a script
        pass
    # v3: the date, so "a real signal from today" means today. The brief (now
    # written with web search) carries the current facts; anything already
    # underway is news, not a prediction.
    import datetime as _dt
    _today = _dt.date.today()
    user = (
        f"TODAY: {_today:%B} {_today.day}, {_today.year}. Treat the brief's dated "
        "facts as the current state of things. Anything that has already happened "
        "or begun is news, not a prediction.\n\n"
        f"TITLE: {title}\n\n"
        f"BRIEF:\n{_brief}"
        f"{locked_hook_block(hook) if direct else ''}"
        f"{quotes_block(quotes or [])}"
        f"{ref_block}\n\n"
        + ("Write the complete script now, to the standard of the REFERENCE SCRIPT (its format, coverage, order, "
           "flow and honesty), in the VOICE your system instructions set (facts first, a take in every chapter, "
           "no metaphors or cute lines).\n\n"
           if great else
           "Write the complete script now: the FORMAT REFERENCE's format, in the VOICE your system instructions "
           "set (facts first, a take in every chapter, no metaphors or cute lines).\n\n"
           if direct else
           "Write the complete script now, following your system instructions and "
           "matching the GOLDEN REFERENCE structure and voice exactly.\n\n")
        + writer_user_addon(_brief)
    )
    # 📅 The Elon weekly update (elon_weekly.py): its rules lead the brief; said once more last, after the
    # golden reference and the playbook, which end a script on a call back and a question.
    if "ELON WEEKLY AI UPDATE" in (_brief or "").upper():
        user += ("\n\nTHIS SCRIPT IS THE ELON WEEKLY AI UPDATE. Its rules, at the top of the brief, win over the "
                 "reference, the playbook and the channel script rules: the WEEK line in a production note under "
                 "the title, the week said in the hook, the day of every post said with the post (\"On Tuesday, "
                 "December 16, Elon posted: ...\"), ONE Host block before Chapter 1 that starts with the series line "
                 "said exactly and then runs through this week's highlights (the counts, the top topics, the one "
                 "post), the first chapter right after the hook (no Weekly Update section, no second Host block, and "
                 "no subscribe ask anywhere), four or five parts that group the week's posts, the key line of each post he answered read out "
                 "word for word with who wrote it, and the close said exactly as given, with nothing after it: no "
                 "verdict, no call back, no "
                 "prediction, no closing question.")
    locked = direct and bool(re.sub(r"\s+", "", str((hook or {}).get("text") or "")))
    return _with_episode_hook_length(user, None if locked else hook_words)


def _literalize_grok_prompts(text: Optional[str]) -> Optional[str]:
    """Replace symbolic [GROK IMAGINE] lines with the literal subject of the
    adjacent spoken paragraph. Spoken narration is not rewritten."""
    if not text:
        return text
    try:
        from linedrive_azure.agents.grok_imagine_literals import (
            rewrite_production_image_prompts,
        )
        return rewrite_production_image_prompts(text)
    except Exception as e:
        print(f"   ⚠️ Grok Imagine literalize failed: {e}")
        return text


# Why the last Pro run gave no script, in plain words (shown on the page in place of a guess).
# The creator, 2026-12-12, on the cloud app: "Pro single-pass writer returned no/short output (check
# ANTHROPIC_API_KEY...)" after a 7 minute run whose key was fine: the reason was never recorded.
LAST_FAILURE = ""
PRO_SHORT_CHARS = 800            # less text than this is not a script
PRO_RETRY_EFFORT = "high"        # the second try when thinking used up the output budget
# Thinking and the script share one output budget. At effort high, with the fact sheet and the
# point rules, the thinking alone took about 45,000 tokens: a 48,000 budget left a script cut off
# after chapter 1 (the creator, 2026-12-12: "only one chapter, the first chapter, was returned").
# The model allows 128,000, and at effort max (2026-12-27) the writer gets all of it.
PRO_MAX_TOKENS = int(os.environ.get("SCRIPTCRAFT_PRO_MAX_TOKENS") or 128000)


def _failure(reason: str) -> None:
    global LAST_FAILURE
    LAST_FAILURE = reason
    print(f"   ❌ Pro writer: {reason}", flush=True)


def _shape_weekly_opening(title: str, brief: str, text: str) -> str:
    """One Host block before Chapter 1 when this is an Elon weekly script. Any other script is left as written."""
    if not text:
        return text
    try:
        try:
            from . import elon_weekly as ew
        except ImportError:
            import elon_weekly as ew  # noqa: PLC0415 - loaded outside the package by the hosted-agent sync
    except Exception:
        return text
    try:
        if ew.wants_weekly(title, brief, text) or ew.week_of(brief or "", text or ""):
            return ew.shape_opening(text)
    except Exception as e:  # noqa: BLE001 - a reshape must not drop a finished script
        print(f"   ⚠️ Elon weekly opening was not reshaped ({e})")
    return text


def write_pro_script(title: str, brief: str = "",
                     model: str = PRO_WRITER_MODEL,
                     effort: str = PRO_WRITER_EFFORT,
                     max_tokens: int = PRO_MAX_TOKENS,
                     timeout: float = 900.0,
                     quotes: Optional[list] = None,
                     hook_words=None,
                     hook: Optional[dict] = None) -> Optional[str]:
    """Write the whole script in one Claude Opus 5.6 (max effort) call, in the
    direct voice, opening on `hook` ({"text", "payoff"}) when the creator picked one.

    Embeds the GOLDEN REFERENCE script as the structure/voice target. Returns
    the full script text, or None if Claude is unavailable or fails. Streams
    (required for large max_tokens) and degrades to a plain request if the model
    rejects effort/thinking.
    """
    global LAST_FAILURE
    LAST_FAILURE = ""
    api_key = (os.getenv("ANTHROPIC_API_KEY") or "").strip()
    if not api_key:
        _failure("the Anthropic API key is not set (🔑 API Keys)")
        return None
    try:
        import anthropic
    except ImportError:
        _failure("the anthropic SDK is not installed")
        return None

    user = build_pro_user_message(title, brief, quotes, hook_words=hook_words, hook=hook, direct=True)
    client = anthropic.Anthropic(api_key=api_key, timeout=timeout, max_retries=2)
    base = dict(
        model=model,
        max_tokens=max_tokens,
        system=SCRIPT_WRITER_PRO_SYSTEM_DIRECT,
        messages=[{"role": "user", "content": user}],
    )

    def _stream(**extra) -> str:
        acc = []
        reported = 0
        with client.messages.stream(**base, **extra) as s:
            for chunk in s.text_stream:
                acc.append(chunk)
                total = sum(len(x) for x in acc)
                if total - reported >= 3500:  # ~every ~600 words
                    reported = total
                    # flush so the tick streams to the progress log in real time
                    # (otherwise it buffers and the user just sees a spinner).
                    print(f"   📝 writing… ~{_spoken_words(''.join(acc))} spoken words",
                          flush=True)
            msg = s.get_final_message()
        txt = "".join(
            b.text for b in msg.content if getattr(b, "type", None) == "text"
        ).strip()
        txt = txt or "".join(acc).strip()
        # How the call ended, always in the log: a run with no script must say why.
        last["stop"] = str(getattr(msg, "stop_reason", "") or "")
        last["out"] = int(getattr(getattr(msg, "usage", None), "output_tokens", 0) or 0)
        print(f"   🅿️ Pro writer ended: stop={last['stop'] or '?'}, {last['out']:,} output tokens "
              f"(limit {max_tokens:,}), {len(txt):,} characters of script", flush=True)
        return txt

    last = {"stop": "", "out": 0}
    try:
        print(f"   🅿️ Pro writer: {model} (effort={effort}) streaming…")
        if effort in ("max", "xhigh"):
            print("   🧠 It thinks the whole script through first (the list, the order, the facts). The first "
                  "words can take 10 minutes or more.", flush=True)
        try:
            text = _stream(output_config={"effort": effort},
                           thinking={"type": "adaptive"})
        except (anthropic.BadRequestError, TypeError) as _be:
            print(f"   ⚠️ Pro writer: effort/thinking rejected "
                  f"({str(_be)[:80]}); retrying plain")
            text = _stream()
        if last["stop"] == "max_tokens" and effort != PRO_RETRY_EFFORT:
            # The output budget ran out: the script is missing or cut off part way (a cut-off script
            # is never handed back as a finished one). Once more with less thinking, which leaves
            # the budget for the script.
            print(f"   ⚠️ Pro writer: the output budget ran out ({last['out']:,} tokens, most of it thinking) "
                  f"and the script is {'missing' if len(text) < PRO_SHORT_CHARS else 'cut off part way'}; "
                  f"writing it again at effort={PRO_RETRY_EFFORT}", flush=True)
            text = _stream(output_config={"effort": PRO_RETRY_EFFORT}, thinking={"type": "adaptive"})
    except Exception as e:
        _failure(f"the call to Claude failed: {str(e)[:300]}")
        return None
    if len(text) < PRO_SHORT_CHARS or last["stop"] == "max_tokens":
        _failure({"max_tokens": f"Claude used its whole output budget ({last['out']:,} tokens), most of it on thinking, "
                                "and the script was missing or cut off part way, twice. Run it again; a shorter "
                                "brief helps.",
                  "refusal": "Claude declined to write this script (stop reason: refusal). Change the title or brief."
                  }.get(last["stop"], f"Claude returned {len(text)} characters of script "
                                      f"(stop reason: {last['stop'] or 'unknown'}, {last['out']:,} output tokens)."))
        return None

    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text).strip()
    text = _literalize_grok_prompts(text)
    text = _shape_weekly_opening(title, brief, text)
    _report_chapter_count(text)
    return text or None


_CHAPTER_LINE = re.compile(r"(?im)^\s*\**\s*heading\s*:\s*\**\s*chapter\s+\d+")


def _spoken_words(text: str) -> int:
    """Spoken words so far (what the avatar will say), like every count in the app."""
    try:
        from console_ui.text_processing import spoken_word_count
        return spoken_word_count(text)
    except ImportError:
        return len((text or "").split())


def pro_chapter_count(text: str) -> int:
    """Number of 'Heading: Chapter N' lines in a Pro script."""
    return len(_CHAPTER_LINE.findall(text or ""))


def _report_chapter_count(text: str) -> None:
    """The prompt requires 7 or 8 chapters (each becomes two HeyGen calls, so
    fewer chapters means overlong calls). Log the count so drift is visible."""
    if not text:
        return
    n = pro_chapter_count(text)
    # Worded so the Progress Log's patterns ("Pro writer:", "Chapter ...:") do
    # not match and move the bar backwards.
    if 7 <= n <= 8:
        print(f"   ✅ {n} chapters written (target 7 or 8)")
    else:
        print(f"   ⚠️ {n} chapters written, expected 7 or 8")


# What plain_speech_report() counts in the spoken text: the PLAIN SPEECH RULES
# a regex can see. Like the SimpleEnglish linter it undercounts (no passive
# voice, no synonym rotation), so it is a drift signal, not a verdict.
PLAIN_SPEECH_MAX_WORDS = 25
_PS_CHECKS = {
    # The creator, 2026-12-11: "Stop calling it Roz's verdict and stick to telling the story".
    "verdict labels": re.compile(r"\b(?:roz['’]?s|my|our|the|final)\s+(?:final\s+)?verdict\b|\broz['’]?s\s+(?:call|rule|take|recommendation)\b", re.I),
    "hedges": re.compile(r"\b(?:should|would|might|could)\b|\bmay\b", re.I),
    "perfect tenses": re.compile(r"\b(?:has|have|had)\s+been\b|\b(?:has|have)\s+\w+ed\b", re.I),
    "-ing clauses": re.compile(
        r",\s+(?:mak|allow|enabl|ensur|highlight|creat|provid|offer|help|reduc|improv|lead|"
        r"caus|result|leav|turn|giv|lett|forc|keep|send|show|rais|putt|bring|push|driv)ing\b",
        re.I),
    "filler words": re.compile(
        r"\b(?:simply|seamless(?:ly)?|effortless(?:ly)?|robust|powerful|comprehensive|crucial|"
        r"pivotal|leverag\w*|utiliz\w*|unlock\w*|game[- ]changer|revolutioni[sz]\w*|landscape|"
        r"realm|delv\w*|dive into|in order to|it is worth noting|here is the thing|"
        r"let that sink in)\b", re.I),
    "not-X-it-is-Y lines": re.compile(
        r"\bnot\s+(?:just|only|merely)\b|\bis\s+not\s+[^.?!\n]{1,60}[.,]\s+it\s+is\b", re.I),
    "self-answered questions": re.compile(
        r"(?:^|(?<=[.!?]))\s*(?:\w+\s){0,2}\w+\?\s+[A-Z]\w*(?:\s\w+){0,2}[.!]", re.M),
    "contractions": re.compile(
        r"\b\w+(?:n['’]t|['’]ll|['’]re|['’]ve|['’]d)\b|\b(?:it|that|there|what|here)['’]s\b", re.I),
    "semicolons": re.compile(r";"),
    # "Chapter five covers that" (the creator, 2026-12-08). Heading lines are not speech and are taken out first.
    "chapter mentions": re.compile(r"\bchapters?\b", re.I),
    "dashes": re.compile(r"[—–]|(?<=\w) - (?=\w)"),
}
# "May" the month is not a hedge.
_PS_MONTH_MAY = re.compile(r"\bMay\b(?=\s+(?:\d|of\b|this\b|last\b|next\b))|\b(?:in|by|since|until|early|late|mid)\s+May\b")
# The metadata block and its underscore rules. spoken_text() keeps them in a
# writer's raw output (plain "Host:" labels), which is what gets scored.
_PS_METADATA = re.compile(
    r"(?im)^\s*\**\s*(?:Title|Script[- ]ID|Script[- ]Version|Script Type|Duration|Audience|Tone)"
    r"\s*:.*$|^\s*_{10,}\s*$|^\s*(?:#{1,6}\s*)?\**\s*(?:heading\s*:\s*\**\s*)?chapter\s+\d+\b.*$")


def plain_speech_report(text: str) -> dict:
    """Count PLAIN SPEECH RULES breaks in the words the avatar will speak:
    sentences over PLAIN_SPEECH_MAX_WORDS plus each pattern in _PS_CHECKS."""
    text = _PS_METADATA.sub("", text or "")
    try:
        from console_ui.text_processing import spoken_text
        spoken = spoken_text(text)
    except ImportError:
        spoken = text
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+|\n+", spoken)
                 if len(s.split()) >= 2]
    lengths = [len(s.split()) for s in sentences]
    long = [s for s, n in zip(sentences, lengths) if n > PLAIN_SPEECH_MAX_WORDS]
    counts = {"long sentences": len(long)}
    for name, rx in _PS_CHECKS.items():
        hits = rx.findall(spoken)
        if name == "hedges":
            hits = hits[:max(0, len(hits) - len(_PS_MONTH_MAY.findall(spoken)))]
        counts[name] = len(hits)
    words = max(1, len(spoken.split()))
    total = sum(counts.values())
    return {
        "words": words,
        "sentences": len(sentences),
        "mean_sentence_words": round(sum(lengths) / max(1, len(lengths)), 1),
        "longest_sentence_words": max(lengths, default=0),
        "long_sentences": long,
        "counts": counts,
        "total": total,
        "per_100_words": round(100.0 * total / words, 2),
    }


def plain_speech_summary(text: str) -> str:
    """One Progress Log line for plain_speech_report()."""
    r = plain_speech_report(text)
    found = ", ".join(f"{n} {k}" for k, n in r["counts"].items() if n)
    return (f"🗣️ Plain speech (ASD-STE100): {r['sentences']} sentences, "
            f"{r['mean_sentence_words']} words on average, longest "
            f"{r['longest_sentence_words']}; "
            + (f"{r['total']} rule breaks ({found})" if found else "no rule breaks"))


# ---------------------------------------------------------------------------
# Pro writer AGENT: the same prompt and request, served by the hosted MAF agent
# Script-Writer-Pro-Agent-MAF (scriptcraft-app-v2/maf/agents/pro_writer.py) on
# the Foundry Claude deployment. Selected in the GUI's Script Writer control.
# ---------------------------------------------------------------------------
PRO_AGENT_NAME = "Script-Writer-Pro-Agent-MAF"
_PROJECT_ENDPOINT = (
    "https://linedrive-ai-foundry.services.ai.azure.com/api/projects/linedriveAgents"
)


def _final_message_text(response) -> str:
    """Text of the last assistant message in a completed Responses result."""
    texts = []
    for item in getattr(response, "output", None) or []:
        if getattr(item, "type", None) != "message":
            continue
        parts = [getattr(b, "text", "") or "" for b in getattr(item, "content", None) or []]
        if any(parts):
            texts.append("".join(parts))
    return texts[-1] if texts else ""


def write_pro_script_agent(title: str, brief: str = "",
                           timeout: float = 900.0,
                           fallback_to_classic: bool = True,
                           quotes: Optional[list] = None,
                           hook_words=None) -> Optional[str]:
    """Write the whole script with the hosted Pro writer agent.

    Sends the shared default request (build_pro_user_message; the classic
    writer adds the direct voice and the picked hook since 2026-12-01) and
    streams the reply, printing the same "📝 writing…" ticks so the Progress Log
    behaves as in classic mode. If the agent fails, falls back to the classic
    writer (fallback_to_classic) and says so in the log.
    """
    import time as _time
    user = _with_episode_hook_length(build_pro_user_message(title, brief, quotes), hook_words)
    t0 = _time.time()
    try:
        from azure.ai.projects import AIProjectClient
        from azure.identity import DefaultAzureCredential

        client = AIProjectClient(
            endpoint=_PROJECT_ENDPOINT,
            credential=DefaultAzureCredential(),
            allow_preview=True,  # required for get_openai_client(agent_name=...)
        ).get_openai_client(agent_name=PRO_AGENT_NAME)
        print(f"   🅿️ Pro writer: {PRO_AGENT_NAME} (hosted MAF agent, "
              f"{PRO_WRITER_MODEL}, effort={PRO_WRITER_EFFORT}) streaming… [maf]")
        chunks, total, reported, final = [], 0, 0, None
        for event in client.responses.create(input=user, stream=True, timeout=timeout):
            etype = getattr(event, "type", "")
            if etype == "response.output_text.delta":
                chunks.append(event.delta)
                total += len(event.delta)
                if total - reported >= 3500:  # same cadence as the classic writer
                    reported = total
                    print(f"   📝 writing… ~{_spoken_words(''.join(chunks))} spoken words",
                          flush=True)
            elif etype == "response.completed":
                final = event.response
            elif etype in ("response.failed", "response.incomplete", "error"):
                detail = getattr(getattr(event, "response", None), "error", None) or event
                raise RuntimeError(f"{etype}: {str(detail)[:300]}")
        text = ((_final_message_text(final) if final is not None else "")
                or "".join(chunks)).strip()
        if text.startswith("```"):
            text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
            text = re.sub(r"\s*```$", "", text).strip()
        if not text:
            raise RuntimeError("empty reply")
        print(f"   ✅ [maf] {PRO_AGENT_NAME} finished in {_time.time() - t0:.0f}s")
        text = _literalize_grok_prompts(text)
        text = _shape_weekly_opening(title, brief, text)
        _report_chapter_count(text)
        return text
    except Exception as e:
        print(f"   ⚠️ [maf] Pro writer agent failed after {_time.time() - t0:.0f}s: "
              f"{str(e)[:200]}")
        if fallback_to_classic:
            print("   ↩️ [maf] Falling back to the classic Pro writer (Anthropic API)")
            return write_pro_script(title, brief, quotes=quotes, hook_words=hook_words)
        return None
