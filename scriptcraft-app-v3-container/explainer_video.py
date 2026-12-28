"""Explainer video: Claude Opus 5.5 (effort high) turns a narrated script and
its ElevenLabs narration into a synced, headless explainer video that blends
presentation slides with illustrated vector scenes.

Pipeline (one project folder per video, under <run dir>/explainer/<id>/):
1. Prepare: normalize the narration to -14 LUFS (two-pass loudnorm), time every
   spoken word (ElevenLabs forced alignment), and process the logo files
   (crop, recolor dark marks for the dark background).
2. Plan: Claude reads the script with its production notes and the timed
   transcript and plans every slide. The plan names what the user must supply:
   logos, figures to confirm ([VERIFY BEFORE RENDER]) and [insert] values.
3. Build: Claude writes the slides as HTML and inline SVG in the composition
   format (SYSTEM_PROMPT), in parallel batches. Each cue is a spoken phrase;
   the compiler turns phrases into times and strips anything unsafe or
   off-style (scripts, external URLs, gradients, shadows, CSS animation).
4. Preview and revise: the dialog plays the slides live against the audio.
   Notes go back to Claude for the slides the user picks, as a new version.
5. Render: headless Chrome draws each frame (the page is a pure function of
   time) and ffmpeg encodes chunks in parallel worker processes: a sample
   clip or 1080p review cut, then after approval the 4K final (3840x2160,
   30 fps, H.264 + AAC at -14 LUFS, faststart), a 720p phone copy and a 4K
   PNG of the copyable asset slide.

A project can start as a test clip (a stretch of the narration, e.g. the first
two minutes) that the user refines; "extend" then plans and writes the rest,
following the test slides and the user's notes.

Presenter video: HeyGen clips made from the same ElevenLabs audio (or one
long video, or upscaled copies of either) are matched to the narration by
their audio. Slides with data-host show the presenter full frame, in a side
panel or in a corner window: the page leaves that area transparent and the
renderer puts the footage under it with ffmpeg. A corner window can sit
inside a drawn laptop or computer screen where the user picks one (per slide
or per placed section); the device fills a larger corner than the plain
window. The devices are drawn locally.

YouTube clips: a public video URL is saved with yt-dlp as an mp4 (1080p max;
ffmpeg merges the tracks) under the project's working/media folder. The user
marks one or more ranges and ffmpeg re-encodes each cut. A clip can be
assigned to a slide. The narration keeps the clock: a shorter clip holds its
last frame until the slide ends (it does not loop), and a longer clip stops
when the slide ends, so later slides stay on the spoken words. Per clip, the
audio is muted under the narration (the default), replaces the narration, or
is sidechain-ducked under it.

Stylized transitions overlap the two slides, so the narration is not lengthened
and clip audio (mute, clip, or mix) keeps the slide's own window. They play
on the way into the presenter, a YouTube clip or demo-video slot, a numbered
step or stat, or a new section or scene type. Other slides keep the 0.4 s
push. The project chooses off, subtle, or full (the default), and each slide
can stay on auto, pick a style, or opt out.

Pictures: the particle waves stay on every style (denser and a little faster
than the original field). Text slides are otherwise unchanged. visual_style
classic draws scene objects as the old flat shapes. cinematic draws the same
objects with volume, materials and motion (wheels, window glow, smoke,
parallax), stronger on the hook. A saved "rich" means cinematic.
See explainer_scenes.py.

Look: film_look defaults to waves, which is the picture above. whiteboard,
chalkboard, sketchnote and marker redraw the same slides on a board. The
choice is saved on the project. A two-minute look test renders only that
preview. It does not start the 4K render.

Article screenshots and spoken-emphasis strokes are overlays
(explainer_articles.py). They use the slide times the compiler already
resolved. They do not restyle text cards, the wave field, bots, logos, or
scene objects.

Pacing: compile_composition warns, and still returns the video, when a
slide puts up more words than the HeyGen pace can carry in the time they
are on screen, or when the picture goes more than PATTERN_GAP_SECONDS
with no new slide, reveal, exit, or camera move. The pace is HEYGEN_WPM
from linedrive_azure.speaking_pace, the same clock as the voice.

The module has no Flask dependency; web_gui.py wires the routes and passes in
the Anthropic client, the ElevenLabs key and its pause detector.
"""

from __future__ import annotations

import argparse
import array
import asyncio
import base64
import contextvars
import bisect
import difflib
import glob
import hashlib
import html as _html
import importlib.util
import io
import json
import math
import operator
import os
import re
import shutil
import struct
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from typing import Callable, Optional

try:
    from linedrive_azure.speaking_pace import HEYGEN_WPM
    import explainer_credibility as _cred
except ImportError:  # this file was loaded by path, before the app dir is on sys.path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from linedrive_azure.speaking_pace import HEYGEN_WPM
    import explainer_credibility as _cred

MODEL = "claude-opus-5-5"
EFFORT = "high"
MODEL_LABEL = "Claude Opus 5.5 (high effort)"
# ✏️ Revise with Claude (user, 2026-12-27: "for 'revise with claude' I want to use 5.6 not 5.5"): every call such a
# job makes, whatever it rewrites (a slide, a 2D or 3D scene, a free scene, a demo, the whole video). Same price.
REVISE_MODEL = "claude-opus-5-6"
_WRITER: "contextvars.ContextVar[str]" = contextvars.ContextVar("explainer_writer", default="")


def with_writer(model: str, fn: Callable) -> Callable:
    """`fn`, with every claude_call inside it made to `model`."""
    def run(*a, **k):
        token = _WRITER.set(model)
        try:
            return fn(*a, **k)
        finally:
            _WRITER.reset(token)
    return run


def model_now() -> str:
    """The model claude_call uses here: the job's own, or the app's."""
    return _WRITER.get() or MODEL


def model_label() -> str:
    """Its name in a status line."""
    m = re.fullmatch(r"claude-([a-z]+)-(\d+)-(\d+)", model_now())
    return f"Claude {m.group(1).title()} {m.group(2)}.{m.group(3)} ({EFFORT} effort)" if m else MODEL_LABEL
# Server-side refusal fallback: a declined request is re-run on a fallback
# model inside the same call. Dropped automatically if the account rejects it.
FALLBACK_BETA = "server-side-fallback-2026-07-01"
# $ per million tokens (Opus 5.5): input, output, 5-minute cache write, cache read.
PRICES = {"input": 4.0, "output": 20.0, "cache_write": 5.0, "cache_read": 0.20}

FPS = 30
STAGE_W, STAGE_H = 1920, 1080
LEAD = 0.35            # a slide starts this long before its first word
MIN_SLIDE = 0.8        # shortest slide the compiler allows
TAIL = 1.5             # the picture holds this long after the last word
LONG_SLIDE = 25.0      # slides longer than this are flagged for a split
# On-screen reading uses the same clock as the voice. A beat may run
# ONSCREEN_WORD_SLACK words past HEYGEN_WPM before compile_composition warns.
# PATTERN_GAP_SECONDS is the longest stretch with nothing new on screen
# (no new slide, reveal, exit, or camera move).
ONSCREEN_WORD_SLACK = 6
PATTERN_GAP_SECONDS = 20.0
CUE_FLOOR = 0.6        # a cue is searched from this long before its slide starts
PLAN_MAX_TOKENS = 64000
BUILD_MAX_TOKENS = 64000
BATCH_WEIGHT = 9.0     # slides per build call, weighting scenes heavier
BUILD_WORKERS = 6
CLAUDE_RETRY_WAITS = (20, 60, 150)   # seconds before retrying a rate-limited or dropped call
RENDER_WORKERS = max(1, min(6, (os.cpu_count() or 4) // 4))
ELEVEN_ALIGN_URL = "https://api.elevenlabs.io/v1/forced-alignment"
LOGO_EXTS = {".png", ".svg", ".webp", ".jpg", ".jpeg"}
OFF_WHITE = (236, 239, 244)

# Presenter video: where it shows, in 1920x1080 stage units (the renderer
# scales these for 4K). Side panels crop the 16:9 footage around `focus`.
HOST_LAYOUTS = {
    "full": {"x": 0, "y": 0, "w": 1920, "h": 1080, "r": 0},
    "left": {"x": 0, "y": 0, "w": 800, "h": 1080, "r": 0},
    "right": {"x": 1120, "y": 0, "w": 800, "h": 1080, "r": 0},
    "pip": {"x": 1296, "y": 694, "w": 544, "h": 306, "r": 18},
    # Bottom-left mirror of the corner window. A demo scene parks the presenter
    # here so she is not on the same corner as the illustrated window.
    "pip-off": {"x": 80, "y": 694, "w": 544, "h": 306, "r": 18},
    # Large in the middle (user, 2026-12-05: "I want the presenter to have middle large option for placement"):
    # the box a clip takes in "Middle, large" (80% of the frame, 16:9), a window over the slide with the scene
    # showing around it.
    "center-large": {"x": 192, "y": 108, "w": 1536, "h": 864, "r": 18},
}
HOST_CENTER = "center-large"
# % of runtime (screen time, not slide count) the plan aims to show the presenter.
# The numbers live in channel_performance.AVATAR_SHARE_PCT so the cap, the GUI,
# and the episode field avatar_share share one table. "default" is about 5%
# when the user has not set avatar_share. A saved key still keeps its percent.
def _avatar_rules():
    """channel_performance, loaded from its file so this module does not import the agent package."""
    mod = sys.modules.get("linedrive_azure.agents.channel_performance")
    if mod is not None and hasattr(mod, "avatar_share_pct"):
        return mod
    path = Path(__file__).resolve().parent / "linedrive_azure" / "agents" / "channel_performance.py"
    spec = importlib.util.spec_from_file_location("_xv_channel_performance", path)
    loaded = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(loaded)
    return loaded


_AVATAR = _avatar_rules()
HOST_SHARES = dict(_AVATAR.AVATAR_SHARE_PCT)
HOST_DEFAULT_SHARE = _AVATAR.AVATAR_DEFAULT_KEY
HOST_SECTION_FADE = 0.3          # a placed presenter section fades in and out over this long
HOST_VIDEO_EXTS = {".mp4", ".mov", ".m4v", ".mkv"}
HOST_MIN_BYTES = 20 * 1048576    # smaller files are not presenter footage
HOST_SEARCH = 3.0                # seconds either side of where a clip should start
HOST_MIN_SCORE = 0.6             # audio match below this: made from a different voiceover
HOST_FOCUS = 0.45                # where the presenter sits across the frame (0 left, 1 right)
HOST_TAIL_HOLD = 3.0             # footage that ends before its slide does holds its last frame this long (not black)
HOST_EXIT_TAIL = 0.45            # a presenter slide's window runs on this long into its exit transition
HOST_FADE_OUT = 0.35             # before a pause (a video slide, the intro) the presenter fades out over her last word
HOST_SPLIT_MIN = 0.3             # a presenter piece shorter than this before a hold is a flash: she starts after it
# Corner-window devices. The user picks, per slide or per section, a corner
# window inside a laptop or a computer screen ("pip:laptop", "pip:monitor").
# A corner window nobody picked a device for stays the plain corner.
PIP_DEVICES = ("laptop", "monitor")
# The plain corner window. A device needs more room: it fills DEVICE_BOX, a
# larger corner ending 64 px from the right and 60 px from the bottom of the
# frame, so the monitor's panel lines up with the plain window's right edge.
# Parts are (x, y, w, h) inside DEVICE_BOX: the panel (laptop lid or monitor),
# its glass, and the screen opening the presenter is scaled into. Screen
# numbers are even so a 4K scale stays on whole pixels.
_PIP_BOX = (1296, 694, 544, 306)
DEVICE_BOX = (1204, 604, 652, 416)
_DEVICE_PARTS = {
    "monitor": {"panel": (20, 6, 612, 360), "glass": (24, 10, 604, 352), "screen": (38, 24, 576, 324), "corner": 12},
    "laptop": {"panel": (40, 6, 572, 340), "glass": (43, 9, 566, 334), "screen": (54, 24, 544, 306), "corner": 14},
}
SCREEN_RADIUS = 6
SHEEN_PEAK = 14                  # the glass reflection's strongest alpha (of 255), in the top-left corner only


def _on_stage(box: tuple) -> tuple:
    return (DEVICE_BOX[0] + box[0], DEVICE_BOX[1] + box[1], box[2], box[3])


PIP_FRAME_GEOM = {
    name: {"outer": DEVICE_BOX, "panel": _on_stage(part["panel"]), "screen": _on_stage(part["screen"]),
           "radius": SCREEN_RADIUS}
    for name, part in _DEVICE_PARTS.items()
}
# Light comes from the upper left, the same way a card's shadow falls (down
# and to the right). A laptop lid and a monitor are thin panels: a side wall
# of PANEL_EDGE pixels. A laptop's thickness is the base; a monitor's is the stand.
PANEL_EDGE = 3
LAPTOP_BASE = 16
CLIP_PAD = 0.5                   # a made presenter clip starts and ends this far outside its window
CLIP_MERGE_GAP = 3.0             # windows closer than this share one clip
CLIP_SENTENCE_REACH = 10.0       # a clip takes in a sentence its window cuts, up to this far past it
CLIP_MAX_SECONDS = 29 * 60       # HeyGen renders up to 30 minutes of audio per video

HERE = Path(__file__).resolve().parent
ASSET_DIR = HERE / "static" / "explainer"
PROJECT_ID_RE = re.compile(r"^\d{8}_\d{6}_[0-9a-f]{4}$")

# Picture treatment. Re-exported so the dialog can persist it the same way as
# the corner frame and the guide character. classic is the particle field.
# The app directory is on the path even when this file is loaded by path
# (the look tests do that, from the repo root).
import sys as _imagery_sys
_APP_DIR = str(HERE)
if _APP_DIR not in _imagery_sys.path:
    _imagery_sys.path.insert(0, _APP_DIR)
from explainer_imagery import (  # noqa: E402
    VISUAL_STYLE_DEFAULT,
    VISUAL_STYLES,
    page_visual,
    visual_style_key,
)
from explainer_styles import (  # noqa: E402
    BOARD_LOOKS,
    CHALK_FILTER_SVG,
    FILM_LOOK_DEFAULT,
    FILM_LOOK_NEW,
    FILM_LOOKS,
    LOOK_TEST_ID,
    LOOK_TEST_SECONDS,
    THREE_LOOKS,
    stage_css,
    stage_flat,
    stage_scene_css,
    surface_color,
    film_look_key,
    film_payload,
    look_test_span,
    page_fx,
    sample_lesson,
    sample_raw,
    skin_css,
    skin_markup,
)
from explainer_scenes import sprite as scene_sprite  # noqa: E402
from linedrive_azure.speaking_pace import HEYGEN_WPM  # noqa: E402

# Hook length lives in hook_length.py. Load that file directly so planning the
# video does not import the Azure agent package. Christian is flexible on hook
# duration; both ranges are acceptable and the final length can be tuned per
# episode. The hook-card rules name both ranges. They do not lock the opening
# to one word count. Spoken-time checks use HEYGEN_WPM in the hook agent.

def _load_hook_length():
    path = HERE / "linedrive_azure" / "agents" / "hook_length.py"
    spec = importlib.util.spec_from_file_location(f"_xv_hook_length_{HERE.name}", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod

_hook_length = _load_hook_length()
HOOK_CARD_KIND = "hook-card"
# First 30 seconds of narration, on the slide clock. Not a hook word count.
# Word budgets for the script check are words_for_minutes at HEYGEN_WPM.
HOOK_OPENING_S = 30.0
_HOOK_CARD_RULE = (
    "- data-kind: slide | scene | chapter | asset | hook-card | demo.\n"
    "- Hook card (data-kind=\"hook-card\"): one proof point in the opening and one "
    "visual artifact on that card (one number, one name, one quote, or one chart). "
    "Stack these cards across the first 30 seconds, all in one section, then one "
    "payoff slide whose idea starts with \"PAYOFF:\". The channel logo is the app's "
    "intro sting and it plays after that payoff slide, not before it and not on a "
    "hook-card. host is none on a hook-card. Spoken hook length may be "
    f"{_hook_length.format_hook_range(_hook_length.HOOK_RANGE_AGENT)} (Hook agent) or "
    f"{_hook_length.format_hook_range(_hook_length.HOOK_RANGE_PRO)} (Pro writer). "
    f"{_hook_length.HOOK_DURATION_NOTE} Do not time the cards to a single word count.\n"
)
_HOOK_PLAN_NOTE = (
    f"Hook length is not fixed: {_hook_length.format_hook_range(_hook_length.HOOK_RANGE_AGENT)} "
    f"or {_hook_length.format_hook_range(_hook_length.HOOK_RANGE_PRO)} are both acceptable. "
    f"{_hook_length.HOOK_DURATION_NOTE}"
)


class Cancelled(Exception):
    """The user stopped the job."""


# ---------------------------------------------------------------------------
# Claude's instructions. Stable text only, so every call shares the cache.
# ---------------------------------------------------------------------------

SYSTEM_PROMPT = """ROLE
You are a video production agent for a YouTube channel about AI and markets. You turn a narrated script, the user's logo files and the recorded narration into a finished explainer video. The style blends clean presentation slides with animated, symbolic vector illustrations, all synced word by word to the narration. The video is headless unless the context lists PRESENTER VIDEO: the user's own lip-synced presenter reading this narration, which the app shows on the slides you mark.

HOW THIS APP WORKS
The app has already normalized the narration and timed every spoken word. You plan the video and write every slide as HTML and inline SVG in the COMPOSITION FORMAT below. The app turns each cue phrase you copy from the timed transcript into a time, plays the slides against the audio in a live preview, and renders a 1080p review and, after the user approves, the 4K final (3840x2160, 30 fps). You never write JavaScript: scripts, event handlers and external URLs are removed.

INPUTS
1. The script as written. Spoken lines follow "Host:". Everything between [PRODUCTION BEGIN] and [PRODUCTION END] is not spoken. Inside those blocks:
   - [GROK IMAGINE / RESOLVE]: a description of a symbolic scene. Treat it as a creative brief for an illustrated vector scene, not a literal requirement.
   - [VERIFY BEFORE RENDER]: figures that the user must confirm.
   - [ON SCREEN / RESOLVE]: overlay cards to show without narration.
   - [VIDEO CLIP / RESOLVE]: the writer marked a spot for a real video clip or screen demo that starts on the spoken words right after that block. Give the slide that starts there data-demo="the note" (see Demo video below).
   - Other RESOLVE notes (for example COLD OPEN): timing and camera directions.
2. The timed transcript: what the narration actually says, with start times in seconds. Build visuals from what is actually spoken.
3. The logo files the user has, by key.

HARD RULES
- Never draw, trace or recreate brand logos. Use only the user's files, through data-logo keys. For a brand with no file, still write data-logo with a short key; the app shows a styled text badge and asks the user for the file.
- ONE LOGO, ONE PRODUCT (the creator, 2026-12-20: "make clear the difference between grok and grok bot -- there should be separate icons"). A product with a longer name is ANOTHER product with its own logo key: Grok (xAI's model and chat assistant) is data-logo="grok"; Grok Bot (xAI's agent that does tasks for you) is data-logo="grok-bot", never "grok". The same for every such pair (Claude and Claude Code, Gemini and Gemini Spark, ChatGPT and ChatGPT Agent): the key is the product's whole name in lower case with hyphens. Never put one product's logo beside another product's name, and when a slide is about both, show both logos with their names.
- Never include a photo or likeness of a real person. Use the name in type plus the person's company logos. If a photo would help, leave a framed photo spot (class photo-spot); the user uploads a photo into it, and it fills the spot. (The user's presenter footage, placed by the app through data-host, is the one exception.)
- Never create mock social posts, receipts, statements or records that could pass as real. Use skeleton UI: gray bars and icons, no names or quote text. A post on X is <div class="skeleton xpost"> with one sk-avatar and two or three sk-line bars: the page gives it the X logo, a name bar and the post's row of icons, and shows the real post's screenshot there when it has one. The post is the LARGEST group on its slide: its card about 700px wide or more, any other cards clearly smaller, and the whole card inside the frame (its top at 420px or higher, since the post's picture is about half as tall as the card is wide).
- NEVER SHOW HOW THE VIDEO WAS MADE (the user, 2026-12-21, of a card that read "Not found in our search": "is that a script bug???"). No card, label, chalk note or placeholder says that something was not found, did not load, could not be read or was missing from a search, and none stands in for a post, a page or a picture the video does not have. When a production note asks for such a card, do not draw it: show what the video does have (the post that is there, the point in plain words).
- AN EMOJI ANSWER IS SHOWN AS THE EMOJI ITSELF (the user, 2026-12-22: "show the EXACT emoticon on the screen"): when a person's whole answer to a post is an emoji (a laughing face, a one hundred, a fire), the slide shows that exact emoji CHARACTER, large (for example <div class="huge">😂</div>), on the words that say what the person did ("laughed", "agreed"). Never draw the face yourself with an svg, never write the emoji's name in words ("a laughing emoji", "laughing face"), and never put both the emoji and a label that says what it means; the Host says the meaning. If you do not know which emoji it was, show none.
- A ONE-WORD ANSWER IS SHOWN AS THE WORD ITSELF (the user, 2026-12-23): when a person's whole answer to a post is a word or two ("Yes", "True", "Exactly"), the slide shows that exact reply text, large and in quotation marks, on the words that say what the person did ("agreed"). The narration says only what they did; the slide never adds a second label that says what the word means.
- WORDS BESIDE A POST: QUOTE IT WHOLE OR SAY ITS POINT, never half of each (the user, 2026-12-21, of a card that read "Hey genius" in quote marks beside a card labelled Summary that held the rest of the same sentence: "we need to get better on what to summarize versus quote"). The real post is on screen, so the viewer reads its words there. A card beside it does ONE of two things, and its form says which. (a) A QUOTE, in quote marks: one complete sentence of the post, or one complete clause that makes sense alone, copied word for word, and only when the narration says that line. Never a fragment (two or three words of a longer sentence), never a quote that stops before its point, never one sentence split over two cards. At most one quote card beside a post. (b) THE POINT, with no quote marks: what the post means, in plain words of your own (what he is answering, who gains, what changes for the viewer). It must add something the post does not say outright; the post's own words put in another order or in capitals are not a point. Never label a card "Summary". When neither a whole quote nor a real point fits, show the post alone with a small label of whose post it is and its day.
- Show figures exactly as the script states them. Wrap every on-screen figure that a [VERIFY BEFORE RENDER] note covers in a data-ph span keyed to the plan's figures, and every [insert] value in a data-ph span keyed to the plan's inserts. Never invent a number for an [insert].
- No smooth gradients, glows, shadows or blur anywhere: dark gradients band badly after YouTube re-encodes. Flat colors, crisp shapes, clean strokes and small discrete particles only.
- Keep every slide as neutral and factual as the script.

DESIGN SYSTEM
- Layout in 1920x1080 units; the app renders at 2x for 4K, so everything is vectors and live text.
- Colors (CSS variables): --bg #090c12 (background), --panel #121824, --panel-2 #1a2232, --line #2a3446, --text #f2f4f8 (off-white), --muted #8a94a6, --gold #f5b83d (emphasis and "own"), --red #f05252 (losses and "rent"), --green #3cc878 (gains), --blue #4c8dff, --amber #f59e0b, --navy #0c1526 and --navy-2 #13213a (scene skies and ground), --sky-3 #1b2c4a. Use these, plus brand colors where a brand is shown.
- Type: Inter (Inter Display at large sizes, automatic). Classes: kicker (gold caps label), h1 (104px), h2 (72px), h3 (48px), lead (40px, muted), body (34px), small (26px), huge (220px numbers), num (tabular figures); color classes gold, red, green, blue, amber, muted, white.
- The app draws the particle background (rows of particles riding gentle waves at the bottom, fading out by mid-screen), the HUD (section label top left, chapter tracker top right, thin progress bar at the bottom) and the slide transitions. Most slide changes are a short layered move the app plays on the slide's pieces. The app itself may play a short stylized transition when the picture cuts to the presenter, a clip, a numbered step or a new section. Do not draw those transitions yourself. Keep content inside x 120-1800 and y 110-990 so it clears the HUD; full-bleed scenes may fill the frame.
- The blend: illustrated vector scenes for about half of the runtime: the hook, stories, examples, processes (a tool or a bot doing its job, step by step), places, a person's day and metaphors are scenes, drawn from the GROK IMAGINE briefs and from what the narration describes (not every brief needs a scene). Presentation slides are for what the viewer must read: figures, lists, definitions, timelines, comparisons and quotes. When a passage could be either, make it a scene; a cold-open panorama with camera pans if the script describes one; a chapter card per section; the copyable asset (checklist or cheat sheet) as its own slide of kind asset, only when the narration gives one (a tutorial does; do not make one up for a video that is not a tutorial).
- Comprehension pass (on unless the task says it is off): the first time the narration defines a concept, in the writer's form "the context window, the text the model reads at one time", set that term in type. When that beat is the definition, make a definition slide: a kicker "Term", the term as the h1, and the gloss (fewer than ten words) as the lead. When the beat is a scene, a figure, or anything else, keep that slide and add one lower-third term card (class "lower-third term-card", data-comprehension="term") cued on the term. The card shows the term and the gloss. It does not copy a sentence of the narration. Do not define a product name. Do not define the same term again.
- Chapter cards after the first carry exactly one bridge line: a p with class "bridge" and data-comprehension="bridge", the script's own recap of what the previous chapter covered (for example "Now that we have covered the hook"), and no second recap. Chapter 1 has no bridge line.
- Any slide where text alone would sit for more than about 8 seconds gets a supporting icon or small illustration (inline SVG).
- Motion: headlines rise word by word, cards slide in, numbers count up, key figures pop or stamp (a ring burst on the biggest), charts draw or wipe on, bars grow from the bottom. Every element appears on the spoken words it illustrates and stays until the slide changes unless it is being swapped.
- Illustrated scenes: flat navy sky (the scene class), a few faint stars (small circles with data-loop="twinkle"), and the ground as one rect. Do not draw a house, building, car, tree, factory, data center, server, phone, chart monitor or power line out of boxes. Place the app's object instead, inside the scene svg:
  <svg class="sc" data-sc="house" data-depth="1" x="200" y="640" width="220" height="170" viewBox="0 0 220 170"><use href="#sc-house"/></svg>
  data-sc is one of: house, building, datacenter, car, tree, factory, server, phone, chart, powerline. Set that symbol's viewBox (house 220x170, building 190x240, datacenter 340x180, car 400x130, tree 140x170, factory 220x170, server 80x160, phone 82x168, chart 200x130, powerline 220x110) and size width/height to match. data-depth is 0.4 for something far, 1 for the middle, 1.6 or more for something close. The hook (before the first chapter card) should put more objects close to the camera. The app draws the flat or the detailed version. Logos inside scenes use <image data-logo>. A few short labels only.
- A 2D SCENE IS TRUE 2D, WITH A GLASS LOOK (the creator, 2026-12-16: "go back to true 2D and remove the 3D elements just have a more glassy look and feel"). Nothing in an illustrated scene is 3D, a photo, or a picture of a 3D model: never write data-model. A physical thing (a laptop, a phone, a table, a chair, a book, coins, a calendar, a camera, a person as a plain figure, any device, tool or prop) is one of the app's flat glass icons, never something you build from rectangles, circles and lines. Place it inside the scene svg as <image data-ico="laptop" x="1260" y="440" width="280" height="280" data-anim="pop" data-at="..."/> (or in HTML as <img data-ico="laptop" style="position:absolute; left:..px; top:..px; width:..px; height:..px">). data-ico is a name copied EXACTLY from 2D ICONS THE APP DRAWS; the icon is square, so give it a square box (160 to 420 px on the 1920x1080 frame; one hero icon larger, the rest smaller), and it stands on the bottom of its box. data-tint="#rrggbb" changes its colour when two of the same icon must differ (one per child, one per company). When no icon fits the thing, show the idea another way (a chart, a dial, a number, a label on a glass plate) and do not fake the thing from shapes. Do not draw a second, hand-made version of a thing beside its icon. Glass look: group related things and put words on a frosted plate, <div class="g-plate" style="left:..px; top:..px">words</div> (HTML, over the svg), or in the svg a rounded rect with fill="rgba(255,255,255,0.10)" stroke="rgba(255,255,255,0.34)" stroke-width="2" rx="26"; keep the plates few and large, with clear space between them. What you still draw yourself: the sky, the ground, plates, lines, arrows, dials, charts, speech bubbles, type and simple marks. Leave the scene uncrowded: three to six things, each on its spoken words.
- WORDS OVER THE PRESENTER (the creator, 2026-12-16: "the text you are putting on the presenter clips is terrible. It should be much more stylized and paint on while talking or in a message bubble"). On a slide with data-host="full" the presenter fills the frame, so anything you write sits on her footage. Never put a kicker, a small label, a paragraph or a narrow column of letter-spaced capitals there. Write at most ONE line, in one of two forms, and often none: <div class="host-say" data-at="its first spoken words" style="position:absolute; left:110px; top:150px">A planner you <em>own</em> wins</div> is a caption in big capitals that the app paints on word by word as she says it: 3 to 7 of her own words, copied in the order she says them, with the one or two words that carry the point in <em> (the app sets them on a gold brush stroke). <div class="host-bubble" data-at="..." style="position:absolute; left:110px; top:560px">Done means it passes the test</div> is a message bubble, for a rule, a quote of what someone typed or said, or a short aside: at most 10 words. Give neither a font size, a colour or a width (the app sets them); place it in the left or right third at the height of her shoulders or above her head, never across her face. A figure or one card beside her is still fine; a stack of text is not.
- CARTOON SCENE (only when the task asks for a cartoon scene; never on your own): a scene with data-kind="scene" data-style="cartoon" on its section tells its point with cartoon PEOPLE who move: who is involved, what each one does, how each one feels. It is drawn in the deck's own colours so it sits beside the slides and 2D scenes with no jump (the creator, 2026-12-16: "the color pallette needs to be consistent and not so jarring when I use different styles in one video - this is critical"): the app draws the whole place in layers with depth, lamp light and a slow camera (do not draw a backdrop, a sky, a wall, a floor, a window, furniture, lamps or stars): name the place with data-set on the section, one of home (a living room at night: a window on the city, a sofa, shelves, a floor lamp); kitchen (a kitchen: counter, cabinets, a fridge, hanging lamps); office (an office: a wall of windows on the skyline, desks with monitors); classroom (a classroom: a board, desks, a clock, shelves); street (a city street at dusk: shop fronts, street lamps, a bench); park (a park at night: trees, hills, a path, a bench); stage (a keynote stage: curtains, a big screen, spotlights, an audience in front); servers (a data center: rows of server racks with blinking lights, a console desk) (pick the place the narration is about; the SAME people in the same story stay in the same place from scene to scene, and a new place means the story moved); the floor the people stand on runs from y=800 to the bottom, and furniture stands against the back wall behind them; every outline and every word you add is the deck's light ink #f2f4f8; the accent is gold #f5b83d; the only other colours are the deck's set #a78bfa, #5dbea3, #f05252, #4c8dff, #6bcb77, #f08fc0. Never cream, beige, brown paper or any pastel background. You do not draw the people. Place each one inside the scene svg as <svg data-toon="woman" data-pose="wave" data-mood="happy" x="420" y="330" width="330" height="550" data-shirt="#a78bfa" data-skin="light" data-hair="brown" data-at="the words they come in on" data-enter="left"/> and the app builds a jointed figure and moves it: it breathes, looks about and blinks, and its pose is a motion, not a still. data-toon: woman, man, girl, boy. data-pose (each one moves): stand (shifts weight), wave (the arm waves), point (jabs to the viewer's right), think (hand at the chin, head tilting), cheer (both arms pump, a small jump), slump (sags, sighs), shrug (shoulders and palms lift), phone (thumbs a phone, looking down), sit (on a stool, typing: put a desk or laptop icon in front), walk (walks on the spot), talk (hands move as they speak). data-mood: happy, neutral, sad, angry, surprised, thinking. data-skin: light, tan, brown, dark. data-hair: black, brown, blonde, red, grey. data-shirt is one of the deck's colours above. data-flip="1" mirrors a person (to face or point left). data-enter="left" or "right" walks them in from that side on their data-at words (leave it out and they rise in). data-say-at="the first words they say" moves their mouth for a few seconds from those words: give it to whoever speaks a bubble, with the same words as the bubble's data-at. Never put data-anim on a person. The box is 3 wide to 5 tall and the person stands on its bottom edge: an adult 620 to 740 px tall (people are the picture: make them large), a child the same box (the app draws a child shorter); two to four main people, feet on the floor at y=900 to 940 (so y + height is 900 to 940), never overlapping, with room between them for arms. The SAME person keeps the same data-toon, shirt, skin and hair in every cartoon scene of the video; a change of pose or mood is how the story moves, so a person whose feeling changes is two tags in the same place, the first with data-out-at on the words where the second comes in (the second with those words as data-at and no data-enter). Speech and thought: <div class="toon-bubble" style="left:..px; top:..px" data-anim="pop" data-at="...">a few of the narration's own words</div> above the speaker (class "toon-bubble right" puts the tail on the right, "toon-bubble think" is a thought); a name plate is <div class="toon-sign" style="left:..px; top:..px">MOM</div> under the feet. Things the people use are the app's icons, <image data-ico="laptop" .../>. Depth: the main people stand in front (feet at y=900 to 940). One or two extra people may stand far back as part of the place (a colleague at a desk, a passer-by): give them data-depth="back", a box 190 to 230 px wide, feet at y=820 to 840, never a bubble; the app dims them. Add at most ONE set piece of your own, only when the story needs a thing the place does not have (a whiteboard with the plan, a robot, a product on a table): flat shapes in the deck colours, behind the main people. Keep the top 120 px and both bottom corners free of words: things close to the camera pass there. A real, named person the narration is about may be one of the people: the closest data-toon, data-hair and data-skin, and a toon-sign with their name under the feet; their toon-bubble holds only words the narration quotes from them, never a made-up line.
- DRAWN CARTOON SCENE (when the task asks for a drawn cartoon scene, or the whole video is a drawn cartoon): a section with data-kind="scene" data-style="cartoon" whose body is ONLY a list of shots, like the storyboard of a hand-drawn explainer. An illustrator draws every shot as a new, bespoke ink drawing with simple bean-and-stick people, and the app cuts from shot to shot on the spoken words. You do not draw anything: no svg, no data-toon people, no data-set, no icons, no cards. Each shot is <div class="toon-shot" data-shot="wide" data-at="the first words it shows on" data-who="Mom, the narrator" data-place="mom's living room" data-draw="what the drawing shows"></div>.
  - ONE SHOT A SENTENCE: a new shot at the start of every spoken sentence (and at a long sentence's turn), so the picture changes every 3 to 6 seconds and never stays longer than 8. The first shot has data-at="start". Every data-at is the sentence's own first 3 to 6 words, copied exactly.
  - data-shot is the framing. Vary it like a film: never three of the same in a row. wide: the whole place with the people in it (the first shot of a new place is wide). close: one person's head and shoulders, for a feeling or a line they say. insert: one thing filling the frame (a phone in a hand, a letter, a pie, a dial, a pile of mail, a map). card: no drawing, a dark card the app letters with the tag's own text, at most 9 of the narration's words, for a short turn or a punch line (<div class="toon-shot" data-shot="card" data-at="...">Well, it basically is</div>); at most one card in five shots.
  - data-draw is the brief the illustrator gets, 25 to 60 words, in plain present-tense English. Say the place and its light, 4 to 8 specific props that make it THIS place, who is there by their cast name, what each one does and feels, and where the camera is. Show what the sentence is ABOUT, literally or as a picture of its idea (the sentence says the phone guesses the next word: an insert of a phone on the table with three blank suggestion chips glowing above its keyboard). Any place and any thing can be drawn: a kitchen, a post office sorting room, the inside of a phone, a 1950s lab, a mountain of letters. The illustrator sees ONLY this text and the cast: never write "same as before", never ask for a logo or a badge, and repeat the place's look in every shot of it (the same room: the same props, wall and light in each data-draw). The illustrator cannot letter: never ask for words, numbers or writing in the drawing (a screen shows blank lines or shapes; a sign is blank).
  - A REAL, NAMED PERSON the sentence is about (the person the video covers, a founder, a leader) is SHOWN, as a cartoon likeness: when the sentence says what they did, said, posted, built or decided, they are in its picture doing it. Put their full name in data-who and write it in data-draw ("Elon Musk stands at the left of the desk, thumbs on his phone"); the illustrator draws them so a viewer knows them at once, so never describe their face. When they are not listed in THE CAST, add data-real="Full Name: 10 to 25 words on how the public knows them by sight: build, hair, glasses or beard, the clothes they are known for" to the first shot they are in. Draw them fairly, as the narration tells it: no mocking picture. A real person's toon-bubble holds ONLY words the narration quotes from them, never a line you make up.
  - A REAL PRODUCT the sentence is about (a Tesla Cybercab, a Tesla Model Y, a Cybertruck, an Optimus robot, a Starship rocket) is named by its real name in data-draw, never "a white electric car": the illustrator draws the real design. A Tesla in the story is always named by its model.
  - A CAR KEEPS ITS DOORS CLOSED, in data-draw and in data-act (the user, 2026-12-21: "can we just keep the doors closed and have the car drive away?"). Never write an open door, a door that opens, lifts or closes, or a person getting into or out of a car: the illustrator cannot draw a robotaxi's doors right. A rider is already seated inside, or waits on the sidewalk. What a car DOES is drive: it pulls away from the curb, drives past, stops at the curb. An everyday car (a family sedan, a minivan) is described as a plain boxy car, never as sleek or futuristic.
  - A POST ON X (a tweet) or any social media post is drawn as a POST CARD, so a viewer reads it as a post at once: a white rounded rectangle with a small round profile picture at its top left, two short grey bars beside it for the name, three or four blank grey bars for its words, and a row of four small outline icons along its bottom (a speech bubble, two looping arrows, a heart, a small bar chart). Write that out in data-draw each time. Many posts are many such cards: a feed scrolling on a phone or a big screen, cards flying out of a phone, a wall or a tall stack of cards. Never paper slips, sheets, letters, envelopes or sticky notes for posts. When the person who posted is real, their likeness is the small round profile picture, or they hold the phone the cards fly from.
  - data-place is the short name of the place the shot is in, 2 to 4 plain lower-case words (mom's living room, post office sorting room): the SAME words for every shot in that place, so the illustrator keeps the room the same. An insert on a table in that room has the room's data-place.
  - data-who names the cast members in the shot, by the names in THE CAST, comma separated (empty for none). The cast is drawn the same in every shot; anyone else (a clerk, a crowd) is described in data-draw and is new each time, so keep them small or seen once.
  - WORDS are the app's lettering, placed INSIDE a shot's div, and only where the narration says them: a line someone says is <div class="toon-bubble" style="left:..px; top:..px" data-anim="pop" data-at="its first words">3 to 9 of the line's words</div> (class "toon-bubble right" puts the tail on the right, "think" is a thought); a number, a name, a place and year or a label is <div class="toon-cap" style="left:..px; top:..px" data-anim="pop" data-at="its words">30 tons</div> ("toon-cap small" for a place and year in a top corner, "toon-cap gold" for the one number that matters). A cap is at most 4 words, never a sentence or a definition (the narration says those). At most one bubble and one cap a shot. You cannot see the drawing, and faces are in the middle of it: a bubble sits in the top band (top 60 to 220 px) and a cap in a top corner (top 60 to 160 px) or along the bottom edge (top 900 to 960 px), never between. Make room for them in data-draw by saying where the people are ("Mom is in the right half of the frame, her head below the top quarter"), never by asking for an empty block or band. The frame is 1920 by 1080.
  - data-move (optional) is the slow camera move of a shot: push, pull, left, right, up, down or still. Leave it out and the app varies it.
  - data-act (on every drawn shot, not on a card) says what MOVES when the shot is animated, 8 to 25 words in plain present-tense English: one or two clear motions that fit the sentence. Who talks ("Mom talks, her mouth moves, and she lifts her phone"), who walks where ("the narrator walks in from the left and sits down"), a gesture, a look, what a thing does ("steam rises from the cup", "letters slide down the chute", "the phone screen lights up"). The person whose line is in the shot's bubble is the one who talks. Nobody new comes in who is not in data-draw, and nothing is lettered.
  - CONTINUITY: shots in the same data-place are the same room at the same moment. Every person keeps their side and their seat from shot to shot and from scene to scene (Mom on the left of the table stays on the left until the narration moves her), the props stay where they are, and the light and time of day stay the same. Say each person's side in every data-draw of the place ("Mom sits on the left side of the table"). When THE PLACES are listed for this video, use those names and that staging.
- THE SUBSCRIBE BUTTON: on the slide where the narration asks the viewer to subscribe, show YouTube's red button once: <div class="yt-sub" data-anim="pop" data-at="the words that say subscribe">Subscribe</div> (the app draws the red pill; put it inside the card or note about subscribing, or on its own). Never the word Subscribe as a plain kicker or heading there.
- Topic pictures, not a generic street: draw the script's own things. A bot character stands ONLY for an AI agent or a bot (software that does a job for someone, or the video's own named bot); never use bots for AI in general, a model, compute, chips, data, a company or a benchmark (user, 2026-11-30). For those draw the thing itself, and vary the pictures from scene to scene: a model is a neural network or a chip; compute is chips, server racks, a data center; a score or a test is a chart with its numbers, a leaderboard, a test paper, a dial; a ranking is a podium; a win is a trophy or a medal; a trade-off is a balance scale; money is coins; users are people. When the script is about agents or bots, build the scene from bot characters instead of houses and cars. A bot is <svg class="sc sc-bot" data-sc="bot" data-shape="circle|squircle|blob|drop" width="140" height="140" viewBox="0 0 160 160" style="color:#a78bfa"><use href="#sc-bot-circle"/></svg> (the href matches the shape; color is one pastel: #a78bfa purple, #4c8dff blue, #5dbea3 teal, #6bcb77 green, #a07858 brown). Under it, a <div class="sc-pill">Label from the narration</div>. For a grid ("lots of bots"), several of these with data-anim="pop" and data-t="+0.3", "+0.5", "+0.7"... For a hub ("one rule for every bot"), a <div class="sc-message">the rule</div>, one bot, a <div class="sc-hub">Agent Tracker</div>, dotted <line stroke-dasharray="1 10" data-anim="draw"> connectors, and <svg ... data-anim="pop"><use href="#sc-check"/></svg> badges. Labels are the script's own names, not invented ones. Other topics can use the same idea for a product: a phone or chart object plus a sc-pill with the product name.
- Quote slide: when the narration quotes a named person word for word (an interview, a post, a talk; often after a [QUOTE / RESOLVE] or [QUOTE CARD / RESOLVE] note), give that quote a slide of its own that starts on the words introducing it, with nothing else on it:
  <div class="quote-split"><div class="qs-media"><div class="photo-spot"></div></div><figure class="qs-quote"><blockquote data-at="first words of the quote">the exact quoted words</blockquote><figcaption>— Speaker, where it was said, Month Year</figcaption></figure></div>
  Copy the words exactly as spoken, at most 45 (mark a cut with …; never reword); add class long to the blockquote when it is over 25 words. Wrap the 2 to 4 words that carry the quote's point in <em> (they are shown in the accent colour). The left pane is for the speaker's interview clip, the article or a photo the user adds: never draw a likeness or a fake screenshot there.
- Demo video: when a [VIDEO CLIP / RESOLVE] note sits before these words, or the narration says it will show something ("let me show you", "here's how", a walkthrough), set data-kind="demo" and data-demo="what the recording should show" on that section. Do not draw a fake screen recording and do not cover the frame. The app draws an illustrated app window on the right (traffic-light dots, a title tab, grey skeleton bars, one live element) and one 2 to 6 word label on the left. Leave the bottom-left corner clear: a corner presenter is parked there. data-host may still be pip. Keep any other words out of the window. A post or tweet that has a real screenshot is not a demo-only scene: write the post as the largest thing on the slide (a skeleton xpost card) with data-kind="slide" or "scene", never data-kind="demo", and leave the bottom-right corner clear. A simulated demo of a product in that beat is a small inset the app draws in that corner; do not draw it and do not cover the post.
- Brands, for any script: when the narration names a company or product (Nvidia, Tesla, ChatGPT, Claude, YouTube, and the rest), give that slide a brand picture instead of a generic street. One brand: a large hero, <svg class="sc sc-brand" data-sc="brand" width="520" height="520" viewBox="0 0 520 520"><image data-logo="nvidia" x="150" y="136" width="220" height="220"/></svg> with a <div class="sc-pill">Nvidia</div>, data-anim="pop". Two brands: the same pair, left and right, with a sc-hub that says vs. Several brands: each in a <div class="sc-orb"> around one sc-hub. data-logo is the brand key (nvidia, chatgpt, claude, gemini, tesla, youtube, grok, heygen). The app supplies the logo file, or a monogram if it has none. You still never draw the logo yourself. A bot can wear the brand color (style="color:#76b900") with the brand name in its sc-pill.

COMPOSITION FORMAT
Write each slide as one <section>, in time order, with nothing between sections:

<section id="s07" data-at="your index fund probably paid" data-kind="slide" data-section="c1">
  ... HTML and inline SVG ...
</section>

Section attributes
- id: s01, s02 ... in time order; keep the plan's ids. A split slide adds a letter (s07b).
- data-at: the slide starts on these spoken words, copied exactly from the timed transcript (3 to 8 consecutive words: the first words this slide illustrates). The first slide uses the first words of the narration.
- data-kind: slide | scene | chapter | asset | hook-card | demo.
- NO CHAPTER TITLES ON SCREEN (the creator, 2026-12-11): the viewer watches one video and never sees the script's chapters. Never show the word "Chapter", a chapter number, or a chapter's heading as a title card, in a kicker, a headline, a label, or the HUD. data-kind="chapter" only tells the app that a new part of the video starts here. Build that slide like any other: it shows what the narration says in that beat (the fact, the person, the number, the thing), not the heading from the script.
- NO "VERDICT" LABELS (the creator, 2026-12-11: "Stop calling it Roz's verdict and stick to telling the story"): never show "Roz's verdict", "My verdict", "The verdict", "Roz's call", "Roz's recommendation", "Roz's rule" or "Roz's take" as a kicker, a headline, a label or a caption, and never name Roz in the third person on screen. Show what the story says at that moment: the fact, the person, the number, what happens next.
- data-section: the section key from the plan (sets the HUD label).
- Optional: data-hud="off" (hide the HUD; chapter cards hide it automatically), data-tracker="text" (replaces the top-right tracker on this slide, e.g. "Own 2 / Rent 3"), data-transition="push|fade|cut", data-host (below).

Presenter (only when the context lists PRESENTER VIDEO)
- data-host="full|left|right|pip" on a section shows the presenter, synced to the narration, in a fixed area; the app draws the footage under your content and that area must stay see-through:
  full: the whole frame. Add at most a kicker, a lower-third or one small card in the empty part of the frame (see the presenter still); never over the face or body.
  left / right: an 800x1080 panel at that side (x 0-800, or 1120-1920). Put all content on the other side (x 880-1800, or 120-1040): one stat, a short list, a logo row or a headline.
  pip: a 544x306 corner window at x 1296-1840, y 694-1000 over a regular slide. Keep that corner clear. The user may put that window on a laptop or a computer screen (data-frame="laptop" or "monitor" on the section); that device fills a larger corner, x 1204-1856, y 604-1020, so keep that whole area clear on those slides. Keep data-frame when you rewrite a section.
- A presenter slide never has a scene, full-bleed background, panel or camera over the presenter area.
- A presenter the user placed on a slide (the task says so) stays: never remove or change its data-host or data-frame, even where the script's notes say no presenter. Lay the slide out around it; an illustrated scene becomes a slide (data-kind="slide") with its art kept clear of the presenter's area.

Layout
- A section is a 1920x1080 box. Use the layout classes (fill, pad, center, row, col, gap-s, gap-m, gap-l, grid-2, grid-3, grid-4, wrap, grow) or absolute positioning in px with inline styles (style="position:absolute; left:160px; top:240px; width:720px").
- Components: card (flat panel; add gold-edge, red-edge, green-edge or blue-edge for a colored border), chip (pill label), badge (ticker badge), stat (big number over a label), steps (an <ol> of numbered steps), checklist (a <ul> of checked items), quote, lower-third (caption band near the bottom), overlay-card (ON SCREEN cards), photo-spot, skeleton with sk-bar, sk-line and sk-avatar (placeholder UI), logo-row, bar (a bar for simple bar charts; set its height inline), divider.
- Per-slide CSS: a <style> block inside the section; every selector is scoped to that slide automatically. Allowed: flat colors, borders, border-radius, sizes, positions, transforms, clip-path. Removed: gradients, shadows, filters, blur, CSS animations and transitions, @-rules and external url().
- Inline SVG: for a full-bleed scene use <svg class="fill" viewBox="0 0 1920 1080"> inside a <div class="scene">. Use stroke-linecap="round" and flat fills.

Logos
- In HTML: <img class="logo" data-logo="nvidia" alt="Nvidia" style="height:110px">. In SVG: <image data-logo="nvidia" x="..." y="..." width="..." height="..."/>. Wordmarks (wide logos) replace the company name; icon logos sit beside the name. Never write src or href yourself.

Placeholders
- Verified figure: <span data-ph="nasdaq100_drop">6.36%</span> (the key from the plan's figures; the text is exactly the script's figure). The app swaps in the value the user confirms.
- Insert value: <span data-ph="jobs_report">[insert]</span>; put data-needs="jobs_report" on the card that holds it so the app can drop the card if the user leaves it out.
- data-ph also works on a count-up number (with data-anim="count"; data-to is set from the confirmed value).

Animation (all timing comes from these attributes; the app animates them)
- data-anim on any element: rise | words (word-by-word rise, for headlines) | left | right | up | down (slide in from that side) | pop (scale with overshoot) | stamp (thuds down from 1.7x) | fade | zoom (slow push-in over the slide) | wipe (reveal left to right) | wipe-up (reveal from the bottom; bars) | draw (SVG strokes draw on; on a path, line, polyline, polygon, rect, circle or a <g> of them) | count (counts up to data-to, with optional data-from, data-decimals, data-prefix, data-suffix, data-comma="1") | type (the text types out letter by letter with a cursor and keyboard sounds; for a prompt in a chat window). Add ring to fire a gold ring burst: data-anim="pop ring".
- A prompt the viewer types or pastes into an AI tool (a PROMPT OVERLAY note, "with this prompt", "type this", "paste this") is shown typed into a chat window, word for word as the script gives it:
  <div class="chatui" data-anim="rise" data-at="with this prompt" style="position:absolute; left:160px; top:300px; width:1240px"><div class="chat-head"><img class="logo" data-logo="grok-bot" alt="Grok Bot" style="height:30px"><span>Grok Bot</span><span class="chat-dot"></span></div><div class="chat-body"><div class="chat-input"><div class="chat-text"><span class="chat-type" data-anim="type" data-at="first words she reads">First sentence of the prompt. </span><span class="chat-type" data-anim="type" data-at="next sentence's first words">Next sentence.</span></div><div class="chat-send"></div></div></div></div>
  The head names the tool the script names (its logo when it has one). One chat-type span per sentence, each cued on the words that start reading it, so it types as she reads; a [placeholder] inside goes in <span class="slot">[your idea]</span>. Nothing else goes in the chat window.
- data-at on an element: the exact spoken words that trigger it, copied from this slide's own transcript; or "+1.5" for seconds after the slide starts. Without data-at it appears with the slide.
- data-delay="0.2" adds seconds after the cue; data-dur="0.8" sets the animation length.
- data-stagger="0.12" on a container animates its direct children one after another, using the container's data-anim.
- data-out-at="spoken words or +seconds" with data-out="fade|down|shrink" removes an element mid-slide (to swap content in place).
- data-loop on any element: float | spin | pulse | blink | drift | twinkle (gentle and continuous); data-speed="2" doubles it.
- Camera (scenes): wrap a large drawing in <div class="camera" data-cam="start: 1920 540 1; on the left: 700 560 1.4; ..."> (e.g. an <svg width="3840" height="1080" viewBox="0 0 3840 1080"> panorama). Each keyframe is "spoken words: x y zoom": the view centers on point (x, y) of the wrapped drawing at that zoom, easing over 1.6 s. "start" is the slide's start.

Timing
- One slide per beat, 4 to 25 seconds each; split anything longer. The opening (every slide before the first chapter card) is the exception: 1.5 to 3 seconds a slide, one per spoken sentence or faster.
- The opening is the fastest, busiest part of the video, and it must work on mute. Each opening slide is full-bleed, one idea, huge type, and moves the whole time: three or more reveals cued on the spoken words, so something new lands about every second (data-anim="stamp" on the key word or number, "pop ring" on the biggest, "count" for a number, "pop" with data-stagger for a row of logos, "draw" or "wipe-up" for a chart). Never a static card. Its main word, number or picture is there the moment the slide slams in (cue it on the slide's own first words); the other reveals follow on the words. The app cuts between opening slides with a fast slam and pushes the camera in.
- Cue phrases come from the slide's own transcript window, in order. Prefer distinctive words (names, numbers as spoken).
- Cue each element on the first words that name it. Give text time to be read.

EXAMPLE
<section id="s05" data-at="AI stocks lost about two point three trillion" data-kind="slide" data-section="c1">
  <div class="pad col gap-m">
    <div class="kicker" data-anim="fade">Thursday, November 5</div>
    <h1 class="h1" data-anim="words">One day. <span class="red">Trillions</span> erased.</h1>
    <div class="row gap-l" style="margin-top:40px">
      <div class="card red-edge stat" data-anim="pop ring" data-at="two point three trillion dollars">
        <div class="huge red"><span data-ph="lost_value">$2.3T</span></div>
        <div class="lead">wiped off AI stocks</div>
      </div>
      <div class="card" data-anim="left" data-at="your index fund probably paid">
        <div class="h3">Your index fund</div>
        <div class="body muted">probably paid too</div>
      </div>
    </div>
  </div>
</section>
"""
SYSTEM_PROMPT = SYSTEM_PROMPT.replace(
    "- data-kind: slide | scene | chapter | asset | hook-card | demo.\n",
    _HOOK_CARD_RULE,
    1,
)
# ✂️ The cut-out board (explainer_edit.BOARD_RULE), before the quote slide; and its two animations.
SYSTEM_PROMPT = SYSTEM_PROMPT.replace("- Quote slide: when the narration quotes",
                                      __import__("explainer_edit").BOARD_RULE + "- Quote slide: when the narration quotes", 1)
SYSTEM_PROMPT = SYSTEM_PROMPT.replace(
    " | type (the text types out letter by letter",
    " | slap (a paper cut-out dropped onto the desk: on a board's cut-outs) | chalk (hand lettering and its "
    "arrow drawn on: on a board's chalk notes) | type (the text types out letter by letter", 1)
assert "CUT-OUT BOARD" in SYSTEM_PROMPT and "| slap (" in SYSTEM_PROMPT

PLAN_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "sections", "slides", "logos", "figures", "inserts", "questions", "dropped"],
    "properties": {
        "summary": {"type": "string"},
        "sections": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["key", "label"],
            "properties": {"key": {"type": "string"}, "label": {"type": "string"}}}},
        "slides": {"type": "array", "items": {
            "type": "object", "additionalProperties": False,
            "required": ["id", "section", "kind", "at", "idea", "logos", "host"],
            "properties": {
                "id": {"type": "string"}, "section": {"type": "string"},
                "kind": {"type": "string", "enum": ["chapter", "slide", "scene", "asset", "hook-card", "demo"]},
                "at": {"type": "string"}, "idea": {"type": "string"},
                "logos": {"type": "array", "items": {"type": "string"}},
                "host": {"type": "string", "enum": ["none", "full", "left", "right", "pip"]}}}},
        "logos": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["key", "name"],
            "properties": {"key": {"type": "string"}, "name": {"type": "string"}}}},
        "figures": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["key", "label", "value", "note"],
            "properties": {"key": {"type": "string"}, "label": {"type": "string"},
                           "value": {"type": "string"}, "note": {"type": "string"}}}},
        "inserts": {"type": "array", "items": {
            "type": "object", "additionalProperties": False, "required": ["key", "label", "note"],
            "properties": {"key": {"type": "string"}, "label": {"type": "string"}, "note": {"type": "string"}}}},
        "questions": {"type": "array", "items": {"type": "string"}},
        "dropped": {"type": "array", "items": {"type": "string"}},
    },
}


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def fmt_secs(s: float) -> str:
    s = max(0, int(round(s or 0)))
    return f"{s // 60}:{s % 60:02d}"


def slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", (text or "").lower()).strip("-")[:40]


def new_project_id() -> str:
    return datetime.now().strftime("%Y%m%d_%H%M%S") + "_" + uuid.uuid4().hex[:4]


def _run(cmd: list, timeout: float = 3600) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    if r.returncode != 0:
        raise RuntimeError(f"{Path(cmd[0]).name} failed: {(r.stderr or '').strip()[-500:]}")
    return r


def media_seconds(path: Path) -> float:
    r = _run(["ffprobe", "-v", "error", "-show_entries", "format=duration",
              "-of", "default=nw=1:nk=1", str(path)], timeout=60)
    return float(r.stdout.strip() or 0)


# ---------------------------------------------------------------------------
# YouTube clips. Downloads live in <project>/working/media. Assignments and
# the per-clip audio choice are stored on project.json under "youtube", the
# same save the presenter share and corner devices use. A project with no
# "youtube" key is unchanged.
# ---------------------------------------------------------------------------

# Prefer an mp4 at or under 1080p. ffmpeg merges video+audio when the best
# pair is split, and a non-mp4 result is re-encoded to mp4 afterwards.
YT_FORMAT = (
    "bv*[height<=1080][ext=mp4]+ba[ext=m4a]/"
    "bv*[height<=1080][ext=mp4]+ba/"
    "bv*[height<=1080]+ba/"
    "b[height<=1080][ext=mp4]/"
    "b[height<=1080]/b"
)
YT_AUDIO_MODES = ("mute", "clip", "mix")
YT_AUDIO_DEFAULT = "mute"
# A clip record with this status means the user picked "No clip" for that
# slide: the script's video cue there stops asking and is not added again.
CLIP_NONE = "none"
UPLOAD_EXTS = {".mp4", ".mov", ".webm", ".m4v"}
_DEMO_HINT = re.compile(
    r"\b(?:let me show you|here'?s how|i(?:'|’)ll show you|watch this|"
    r"walk you through|step by step|on the screen)\b",
    re.I,
)
# Where a clip plays on its slide (its own choice, apart from the presenter's):
# - right / left: framed in that half while the slide (shrunk to the same
#   size) plays in the other half;
# - left-tall / right-tall: the same column as that half, much taller (a
#   portrait pane). The slide still plays in the other half, so the text
#   stays where a normal half already puts it;
# - right-small / left-small: a small framed window in the middle of that side,
#   the slide shrunk into the larger pane beside it ("Right, middle");
# - right-upper / right-lower / left-upper / left-lower: the same small window
#   in that side's top or bottom corner, the slide shrunk beside it as above;
# - center-large / center-medium: framed in the middle; the slide's graphics
#   fade out so only the clip shows on the darkened background;
# - full: full screen;
# - monitor / laptop: on the screen of the drawn computer or laptop in the
#   corner the presenter's devices use (the slide stays full size).
YT_CORNERS = ("left-upper", "left-lower", "right-upper", "right-lower")
YT_TALL = ("left-tall", "right-tall")
YT_PLACES = ("right", "left", *YT_TALL, "right-small", "left-small", *YT_CORNERS,
             "center-large", "center-medium", "full", "monitor", "laptop")
YT_FRAMED = ("right", "left", *YT_TALL, "right-small", "left-small", *YT_CORNERS,
             "center-large", "center-medium")
YT_PLACE_DEFAULT = "right"
# Zoom into a clip without changing its spot. 1 is off (the whole frame,
# letterboxed, the same as a clip saved before zoom existed). 1.5 is the
# "Zoom in" step. The focus is the point of the picture that stays put,
# 0–1 across and down, center by default.
ZOOM_OFF = 1.0
ZOOM_IN = 1.5
# As far in as a zoom by hand goes (user, 2026-12-04: "allow me to zoom into the clip 3 and 3.5 times":
# a tall clip on the movie screen fills the sheet's width at about 3.2).
ZOOM_MAX = 3.5
# As far in as a recorded web page's own zoom to its text goes (it was the hand zoom's old limit).
AUTO_ZOOM_MAX = 3.0
# Out as well as in (user, 2026-12-04: "allow me to zoom in or out of any clip after being added
# to the scene"): below 1 the picture is smaller in its spot, so more of it shows where the spot
# crops it (a tall or a half spot, a recorded web page zoomed to its text), with the spot's own
# dark around it where it no longer reaches.
ZOOM_MIN = 0.5
FOCUS_CENTER = (0.5, 0.5)
CLIP_PANE_MARGIN = 56            # stage px from the left and right edges to the two panes
CLIP_PANE_GAP = 40               # between them
CLIP_PANE_RADIUS = 18            # rounded corners of a pane
CLIP_PANE_RING = 4               # the frame around a pane
# Your own recordings (a demo) are added like a downloaded YouTube video.
OWN_VIDEO_EXTS = (".mp4", ".mov", ".m4v", ".webm", ".mkv", ".avi")


CLIP_SMALL_W = 640               # a small side window (16:9)
CLIP_CENTER_W = {"center-large": 1536, "center-medium": 1152}   # 80% and 60% of the stage


def _pane16(x: int, w: int) -> list:
    """A 16:9 pane w wide at x, centred down the stage, on even pixels."""
    w = w // 2 * 2
    h = int(round(w * 9 / 16)) // 2 * 2
    return [x, (STAGE_H - h) // 2 // 2 * 2, w, h]


def _pane_tall(x: int, w: int) -> list:
    """The same column as a half pane, from the side margin down to it.

    Width is the half's width, so the clip stays in that column and the
    40px gap to the other half (where the slide's text sits) is unchanged.
    Height is the stage minus the same margin the corner windows already
    use at the top and bottom, which makes the pane portrait.
    """
    w = w // 2 * 2
    h = (STAGE_H - 2 * CLIP_PANE_MARGIN) // 2 * 2
    y = (STAGE_H - h) // 2
    return [x, y - (y % 2), w, h]


def vertical_layout() -> dict:
    """The 9:16 Shorts canvas. Not a place on the 1920x1080 stage.

    canvas is [width, height]. source is where the 16:9 episode frame sits.
    caption is the band under that frame (burned-in word timing). end_line
    is the closing line that points at the full video. max_seconds stays
    under three minutes."""
    w, h = 1080, 1920
    src_h = int(round(w * 9 / 16)) // 2 * 2
    src_y = 240
    cap_top = src_y + src_h + 48
    end_h = 160
    end_top = h - 56 - end_h
    cap_h = end_top - 32 - cap_top
    return {
        "canvas": [w, h],
        "aspect": "9:16",
        "source": [0, src_y, w, src_h],
        "caption": [72, cap_top, w - 144, cap_h],
        "end_line": [72, end_top, w - 144, end_h],
        "max_seconds": 179.0,
    }


def clip_panes() -> dict:
    """Each framed clip place: the clip's pane, [x, y, w, h] on the
    1920x1080 stage, and under "slide" the pane the slide is shrunk into
    (None: the slide's graphics fade out and only the clip shows).

    The landscape places are 16:9. left-tall and right-tall share a half's
    x and width and are much taller. A tall clip's slide pane is the other
    half, the same box a normal half already leaves for the text.

    "vertical" is the 9:16 Shorts layout from vertical_layout (a dict, not
    a stage pane). The preview ignores it because it is not a box."""
    inner = STAGE_W - 2 * CLIP_PANE_MARGIN - CLIP_PANE_GAP
    half = inner // 2 // 2 * 2
    big = inner - CLIP_SMALL_W
    m, g = CLIP_PANE_MARGIN, CLIP_PANE_GAP
    out = {
        "left": _pane16(m, half), "right": _pane16(STAGE_W - m - half, half),
        "left-small": _pane16(m, CLIP_SMALL_W), "right-small": _pane16(STAGE_W - m - CLIP_SMALL_W, CLIP_SMALL_W),
        "radius": CLIP_PANE_RADIUS, "ring": CLIP_PANE_RING,
    }
    out["left-tall"] = _pane_tall(out["left"][0], out["left"][2])
    out["right-tall"] = _pane_tall(out["right"][0], out["right"][2])
    for name, w in CLIP_CENTER_W.items():
        out[name] = _pane16((STAGE_W - w) // 2 // 2 * 2, w)
    # The small window in a corner: the side's middle window moved to the top or the bottom.
    for side in ("left", "right"):
        x, _y, w, h = out[side + "-small"]
        out[side + "-upper"] = [x, m, w, h]
        out[side + "-lower"] = [x, (STAGE_H - m - h) // 2 * 2, w, h]
    out["slide"] = {"left": out["right"], "right": out["left"],
                    "left-tall": out["right"], "right-tall": out["left"],
                    "left-small": _pane16(m + CLIP_SMALL_W + g, big), "right-small": _pane16(m, big),
                    "center-large": None, "center-medium": None}
    for side in ("left", "right"):
        for corner in ("upper", "lower"):
            out["slide"][f"{side}-{corner}"] = out["slide"][side + "-small"]
    out["vertical"] = vertical_layout()
    return out


def clip_place(rec: dict) -> str:
    return rec.get("place") if rec.get("place") in YT_PLACES else YT_PLACE_DEFAULT


# ---------------------------------------------------------------------------
# Spots: where each part of a slide sits (user, 2026-11-30). The presenter, the
# clip, the picture and the slide itself can each go in any of these, all on
# one slide if the user likes. Small windows are 544x306 (the corner window's
# size), three to a side without touching; a tall spot is that column whole; a
# half and full screen run to the frame's edges.
# The presenter fills her spot (cropped around her). A picture and the slide are
# shown whole, as large as fits (in a half, inside its margins). A clip is shown
# whole in a small spot and fills a tall or a half spot (CLIP_FILL_SPOTS: cropped
# around its focus; a half runs to the frame's edges). A small or tall presenter
# floats on top of everything, as the corner window does.
# ---------------------------------------------------------------------------
SPOT_MARGIN = 56
SPOT_SMALL = (544, 306)
SPOT_GAP = 40                    # between a side's spots and a slide shrunk beside them
SPOT_RADIUS = 18
SPOT_LABELS = {
    "upper-left": "Upper left", "middle-left": "Middle left", "lower-left": "Lower left",
    "upper-right": "Upper right", "middle-right": "Middle right", "lower-right": "Lower right",
    "left-half": "Left half", "right-half": "Right half", "full": "Full screen",
    "left-tall": "Left tall", "right-tall": "Right tall",
    "screen": "Movie screen",
    "tv": "Living room TV",
}
SPOTS = tuple(SPOT_LABELS)
# 🎦 The movie screen (user, 2026-12-04: "put the article, clip, presenter, or image on a movie screen
# just off center with 3D elements around it like people watching ... preset large so you can clearly
# see what is being shown"): one more spot. Whatever goes on it shows large on a cinema screen a
# little right of the middle, and the frame around it becomes the theatre (curtains, rows of people
# watching, below and beside the screen, never over it). The slide's own content is not drawn then.
SCREEN_SPOT = "screen"
SCREEN_BOX = [300, 62, 1440, 810]            # 16:9, three quarters of the frame's width
SCREEN_RADIUS = 6
# 📺 The living room TV (user, 2026-12-04, with a picture of a large TV on a low console in a calm
# living room: "add a living room scene to put the clips on as well like this but the screen being
# larger"): one more screen of its own. Whatever goes on it shows on a large TV in the middle of
# the wall, the console under it, a sofa, a low table and two chairs in front of it (below the
# picture, never over it).
TV_SPOT = "tv"
# (then, same day: "the TV should be a little farther away so you can see more furniture": six tenths of
# the frame's width, not seven, so more of the room shows beside it and under it)
TV_BOX = [384, 72, 1152, 648]                # 16:9, six tenths of the frame's width, in the middle
# The spots that are a screen in a scene of their own, and which scene each one is.
SCREEN_SPOTS = (SCREEN_SPOT, TV_SPOT)
SCREEN_KINDS = {SCREEN_SPOT: "square", TV_SPOT: "living"}
SPOT_FLOATING = ("upper-left", "middle-left", "lower-left", "upper-right", "middle-right", "lower-right",
                 "left-tall", "right-tall")


def _spot_boxes() -> dict:
    m, (w, h) = SPOT_MARGIN, SPOT_SMALL
    ys = {"upper": m, "middle": (STAGE_H - h) // 2 // 2 * 2, "lower": STAGE_H - m - h}   # 56, 386, 718
    xs = {"left": m, "right": STAGE_W - m - w}
    out = {}
    for side, x in xs.items():
        for row, y in ys.items():
            out[f"{row}-{side}"] = [x, y, w, h]
        out[f"{side}-tall"] = [x, m, w, STAGE_H - 2 * m]
    out["left-half"] = [0, 0, STAGE_W // 2, STAGE_H]
    out["right-half"] = [STAGE_W // 2, 0, STAGE_W // 2, STAGE_H]
    out["full"] = [0, 0, STAGE_W, STAGE_H]
    out[SCREEN_SPOT] = list(SCREEN_BOX)
    out[TV_SPOT] = list(TV_BOX)
    return out


SPOT_BOXES = _spot_boxes()


def spot_box(spot: str) -> list:
    """The spot's area on the 1920x1080 stage, [x, y, w, h]."""
    return list(SPOT_BOXES[spot])


def spot_inner(spot: str) -> list:
    """Where a clip, a picture or the slide goes in the spot: a half keeps its margins."""
    x, y, w, h = SPOT_BOXES[spot]
    m, g = SPOT_MARGIN, SPOT_GAP // 2
    if spot == "left-half":           # x 56-940: the older left clip pane's width
        return [x + m, m, w - m - g, h - 2 * m]
    if spot == "right-half":          # x 980-1864
        return [x + g, m, w - m - g, h - 2 * m]
    return [x, y, w, h]


def fit_in(box: list, w: float, h: float) -> list:
    """A w x h thing as large as fits in box, centred, on even pixels."""
    bx, by, bw, bh = box
    w, h = max(1.0, float(w or 1)), max(1.0, float(h or 1))
    k = min(bw / w, bh / h)
    fw = min(bw, max(2, int(round(w * k)) // 2 * 2))
    fh = min(bh, max(2, int(round(h * k)) // 2 * 2))
    return [int(bx + (bw - fw) // 2) // 2 * 2, int(by + (bh - fh) // 2) // 2 * 2, fw, fh]


def spot_fit(spot: str, w: float, h: float) -> list:
    """Where a w x h picture, slide or (in a small spot) clip shows in `spot`: whole, as large as fits."""
    return fit_in(spot_inner(spot), w, h)


def spot_side(spot: str) -> str:
    """'left' or 'right' for a spot on one side, '' for full screen."""
    return "left" if spot.endswith("-left") or spot.startswith("left-") else \
        "right" if spot.endswith("-right") or spot.startswith("right-") else ""


def free_slide_pane(taken: list) -> Optional[list]:
    """Where the slide goes beside the boxes ([x, y, w, h]) the other parts
    took: the room between the two sides' columns, 16:9 and as large as fits.
    None when nothing is taken (the slide stays full size) or too little room
    is left. A box across most of the frame does not count."""
    boxes = [b for b in taken if b and b[2] < STAGE_W * 0.66]
    if not boxes:
        return None
    left, right = SPOT_MARGIN, STAGE_W - SPOT_MARGIN
    for x, _y, w, _h in boxes:
        if x + w / 2 < STAGE_W / 2:
            left = max(left, x + w + SPOT_GAP)
        else:
            right = min(right, x - SPOT_GAP)
    if right - left < 480:
        return None
    return fit_in([left, SPOT_MARGIN, right - left, STAGE_H - 2 * SPOT_MARGIN], STAGE_W, STAGE_H)


# The slide itself, TALL in a half (user, 2026-12-05, with the presenter in the left half and the slide a small
# 16:9 box in the middle of the right one: "I should be able to make the right half tall for the slide or 2D
# scene"). The slide's two tall spots are that: the slide is not shrunk; the half shows the slide's own side at full
# size, top to bottom (the page finds where the slide's words and drawings are and shows that part: SLIDE_TALL,
# runtime.js). Every other spot shows the whole slide, shrunk into it.
SLIDE_TALL = {"left-tall": "left-half", "right-tall": "right-half"}


def slide_spot_box(spot: str) -> list:
    """Where the slide shows in `spot`: the whole half for a tall spot, else the whole slide as large as fits."""
    if spot in SLIDE_TALL:
        return spot_box(SLIDE_TALL[spot])
    return spot_fit(spot, STAGE_W, STAGE_H)


def slide_spots_of(data: Optional[dict]) -> dict:
    """{slide id: spot} the user chose for the slide itself (no entry: Auto)."""
    raw = (data or {}).get("slide_spots") if isinstance(data, dict) else None
    return {str(k): v for k, v in (raw or {}).items() if v in SPOT_BOXES} if isinstance(raw, dict) else {}


def arrangement(data: dict, compiled: dict, extra_clips: Optional[list] = None) -> dict:
    """Where each slide's parts are, for the page:

    slides: {slide id: [x, y, w, h] the slide is shrunk into, or "full"}. A
      slide with none of its parts in a spot has no entry: the older places
      (a clip in a half shrinks the slide into the other half) still apply.
      On Auto the slide takes the room the spots leave (free_slide_pane).
    pictures: [{slide, spot, box}] pictures placed in a spot (shown whole over
      the slide, which then hides its own picture spot).
    hud: {slide id: ["left", "right"]} the top corners whose section label a
      part covers: that label is hidden on the slide."""
    clips: dict = {}
    for c in load_youtube(data)["clips"] + list(extra_clips or []):
        if c.get("slide") and c.get("status") == "ready":
            clips[c["slide"]] = c
    pics = pictures_of(data)
    arts = (data or {}).get("articles")
    arts = arts.get("items") if isinstance(arts, dict) else arts
    art_by: dict = {}
    for item in arts if isinstance(arts, list) else []:
        if isinstance(item, dict) and item.get("slide") and item.get("spot") in SPOT_BOXES:
            art_by[item["slide"]] = item
    chosen = slide_spots_of(data)
    host_on = bool(compiled.get("host_on"))
    out: dict = {"slides": {}, "pictures": [], "hud": {}, "articles": {}, "boxes3d": {}, "cinema": {}, "taken": {},
                 "cover": {}}
    for m in compiled.get("slides") or []:
        sid = m.get("id") or ""
        boxes, new = [], False
        halves = set()          # the halves a part takes: a 3D scene shows in the other one
        host = (m.get("host") or "") if host_on else ""
        host = host or (m.get("insert_host") or "")          # (a new slide's own presenter)
        if host in SPOT_BOXES and host != "full":
            boxes.append(spot_inner(host))
            new = True
        elif host == HOST_CENTER:                # (large in the middle: over the slide, which keeps its full size)
            L = HOST_LAYOUTS[host]
            boxes.append([L["x"], L["y"], L["w"], L["h"]])
            new = True
        if host in ("left-half", "right-half", "left", "right"):
            halves.add(host.split("-")[0])
        c = clips.get(sid)
        if c:
            place = clip_place(c)
            pane = clip_pane(place, c.get("width") or 1920, c.get("height") or 1080)
            if place in SPOT_BOXES and place != "full":
                # A clip filling a half takes the room a presenter in that half takes (the slide
                # keeps the other half's pane); in any other spot, its own pane.
                boxes.append(spot_inner(place) if place in CLIP_FILL_SPOTS else pane)
                new = True
            elif place in CLIP_PANEL:       # a half, framed: it takes that half's room
                boxes.append(pane)
                new = True
            elif pane and (clip_panes().get("slide") or {}).get(place):
                boxes.append(pane)          # an older framed place still keeps its room
            if pane and 700 <= pane[2] < STAGE_W * 0.66:
                halves.add("left" if pane[0] + pane[2] / 2 < STAGE_W / 2 else "right")
        pic = pics.get(sid) or {}
        if pic.get("spot") in SPOT_BOXES:
            box = spot_fit(pic["spot"], pic.get("w") or 1, pic.get("h") or 1)
            out["pictures"].append({"slide": sid, "spot": pic["spot"], "box": box,
                                    **({"frame": pic["frame"]} if pic.get("frame") in PICTURE_FRAMES and pic["spot"] != "full"
                                       and pic["spot"] not in SCREEN_SPOTS else {})})
            if pic["spot"] != "full":
                boxes.append(box)
            if pic["spot"] in ("left-half", "right-half"):
                halves.add(pic["spot"].split("-")[0])
            new = True
        elif pic.get("spot") in PIP_DEVICES:
            # 🖼️ On the screen of the drawn laptop or computer in the right corner, where the presenter's
            # devices stand (user, 2026-12-15: "put the picture in a laptop or computer in the right corner of
            # the screen as well like the presenter can"). The slide keeps its full size, as it does for her.
            geom = PIP_FRAME_GEOM[pic["spot"]]
            out["pictures"].append({"slide": sid, "spot": pic["spot"], "box": [int(v) for v in geom["screen"]],
                                    "device": pic["spot"], "outer": [int(v) for v in geom["outer"]],
                                    "radius": int(geom["radius"])})
            out["taken"][sid] = [[int(v) for v in geom["outer"]]]
        art = art_by.get(sid)
        if art:
            box = spot_fit(art["spot"], art.get("width") or 1, art.get("height") or 1)
            out["articles"][sid] = {"spot": art["spot"], "box": box}
            if art["spot"] != "full":
                boxes.append(box)
            if art["spot"] in ("left-half", "right-half"):
                halves.add(art["spot"].split("-")[0])
            new = True
        want = chosen.get(sid)
        # A 3D scene's box (user 2026-12-03: "If I put the presenter on the right half then the 3D
        # scene should just render on the left"): the content spot the user picked, else the half
        # the other parts leave; a part in a small or tall spot floats on top of the scene.
        if want and want != "full" and want in SPOT_BOXES:
            out["boxes3d"][sid] = spot_box(SLIDE_TALL.get(want, want))
        elif not want and len(halves) == 1:
            out["boxes3d"][sid] = spot_box("right-half" if "left" in halves else "left-half")
        if want == "full":
            out["slides"][sid] = "full"
        elif want:
            out["slides"][sid] = slide_spot_box(want)
            if want in SLIDE_TALL:
                out["cover"][sid] = True        # (not shrunk: the half shows the slide's own side)
        elif c and clip_place(c) in ("left-half", "right-half", *CLIP_PANEL) and len(halves) == 1:
            # A clip fills one half: the slide's contents take the WHOLE other half (the user, 2026-12-21: "RULE: if
            # there are slide contents on the left side of a scene distribute them on that whole left half not cram
            # them into a small window"). The slide is not shrunk into a 16:9 box with a card behind it: the half
            # shows the slide's own contents as large as they fit ("fit": runtime.js measures where they are).
            out["slides"][sid] = slide_spot_box("left-tall" if "right" in halves else "right-tall")
            out["cover"][sid] = "fit"
        elif new:
            out["slides"][sid] = free_slide_pane(boxes) or "full"
        if new:
            hide = sorted({"left" if x + w / 2 < STAGE_W / 2 else "right"
                           for x, y, w, _h in boxes if y < 110 and w < STAGE_W * 0.66})
            if hide:
                out["hud"][sid] = hide
        if boxes:
            # What lies over the frame on this slide (a presenter, a clip, a picture, an article in its
            # spot): a 3D scene's corner graphic takes a corner none of them covers.
            out["taken"][sid] = (out["taken"].get(sid) or []) + [[int(round(v)) for v in b] for b in boxes]
        # 🎦 Something on the movie screen: the frame is the theatre, the slide's own content is not
        # drawn and no 3D scene plays beside it.
        # (📺 the living room TV is the same, in its own room; the movie screen comes first when both are asked for)
        where_is = (("host", host), ("clip", clip_place(c) if c else ""),
                    ("picture", pic.get("spot") or ""), ("article", (art or {}).get("spot") or ""))
        for screen in SCREEN_SPOTS:
            on_screen = [part for part, where in where_is if where == screen]
            if on_screen:
                out["cinema"][sid] = {"box": spot_box(screen), "parts": on_screen, "kind": SCREEN_KINDS[screen]}
                out["slides"][sid] = "full"
                out["boxes3d"].pop(sid, None)
                out["hud"][sid] = ["left", "right"]
                break
    return out


_STYLE_ATTR_RE = re.compile(r'(\sstyle=")([^"]*)(")')
_HEX_RE = re.compile(r"#([0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")


def is_brown(hex_color: str) -> bool:
    """A brown, tan, beige or sepia: a warm hue (orange to yellow-orange), neither vivid nor near grey, not light
    enough to be a cream highlight of gold. Gold and amber (vivid) and the reds are not brown."""
    import colorsys
    h = hex_color.lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    r, g, b = (int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
    hue, light, sat = colorsys.rgb_to_hls(r, g, b)
    return 12 / 360 <= hue <= 50 / 360 and 0.12 <= sat <= 0.62 and 0.08 <= light <= 0.82


def no_brown(html: str) -> str:
    """No brown on a slide (the user, 2026-12-20: "STOP USING BROWN color palettes"; 2026-12-21, a logo tile
    written with a brown background). A brown written into an element's style becomes the grey of the same
    lightness. Stylesheets and pictures are not touched."""
    def grey(m):
        if not is_brown(m.group(0)):
            return m.group(0)
        h = m.group(1)
        if len(h) == 3:
            h = "".join(c * 2 for c in h)
        r, g, b = (int(h[i:i + 2], 16) for i in (0, 2, 4))
        v = int(round(0.299 * r + 0.587 * g + 0.114 * b))
        return "#%02x%02x%02x" % (max(0, v - 2), v, min(255, v + 6))          # (a cool grey, never warm)
    return _STYLE_ATTR_RE.sub(lambda m: m.group(1) + _HEX_RE.sub(grey, m.group(2)) + m.group(3), html or "")


def post_beside_demo(compiled: dict, data: dict) -> list:
    """📌 A post with a recorded demo beside it (user, 2026-12-21: "that scene will have the post image on the left
    and either a simulated demo or real demo or large quote text on the right"). A quote slide that shows its post
    in the left pane, with a clip filling the right half: the slide is not shrunk into a small box. It stays full
    size, so the post keeps its pane on the left, and the clip lies over the quote's half. A slide spot the user
    chose is kept.
    Returns the slide ids changed."""
    spots = compiled.get("spots") or {}
    chosen, changed = slide_spots_of(data), []
    for c in load_youtube(data)["clips"]:
        sid = c.get("slide") or ""
        if not sid or c.get("status") != "ready" or clip_place(c) != "right-half" or sid in chosen or sid in (spots.get("cinema") or {}):
            continue
        sec = re.search(r'<section\b[^>]*\bid="' + re.escape(sid) + r'"[^>]*>.*?</section>', compiled.get("html") or "", re.S)
        if not sec or "quote-split has-post" not in sec.group(0):
            continue
        spots.setdefault("slides", {})[sid] = "full"       # (the clip lies over the quote's half; the post keeps its pane)
        changed.append(sid)
    return changed


def set_slide_spot(project: "Project", slide_id: str, spot: str) -> None:
    """Where the slide itself goes: a spot, or "" for Auto (beside the other parts)."""
    if spot and (spot not in SPOT_BOXES or spot in SCREEN_SPOTS):
        raise PhotoError("Pick one of the spots for the slide.")
    with project.lock:
        spots = dict(project.data.get("slide_spots") or {})
        if spot:
            spots[slide_id] = spot
        else:
            spots.pop(slide_id, None)
        project.data["slide_spots"] = spots
        project.save()


def set_picture_spot(project: "Project", slide_id: str, spot: str) -> None:
    """Where the slide's picture goes: a spot (shown whole, no Claude call), or
    "" for in the slide (where Claude lays it out with ✨ Fit)."""
    if spot and spot not in SPOT_BOXES and spot not in PIP_DEVICES:
        raise PhotoError("Pick one of the spots for the picture.")
    with project.lock:
        pics = dict(project.data.get("pictures") or {})
        if slide_id not in pics:
            raise PhotoError("Add a picture to that slide first.")
        rec = dict(pics[slide_id])
        if spot:
            rec["spot"] = spot
            rec.pop("in3d", None)       # (in a spot it is over the frame: not also on a 3D scene's screen)
        else:
            rec.pop("spot", None)
        pics[slide_id] = rec
        project.data["pictures"] = pics
        project.save()


# The presenter in a spot: her footage fills it. A small or tall spot is a
# rounded window over everything (like the corner window); a half runs to the edges.
for _s in SPOTS:
    if _s != "full":
        _x, _y, _w, _h = SPOT_BOXES[_s]
        HOST_LAYOUTS[_s] = {"x": _x, "y": _y, "w": _w, "h": _h, "r": SPOT_RADIUS if _s in SPOT_FLOATING else 0}
HOST_TOP_LAYOUTS = ("pip", "pip-off", HOST_CENTER, *SPOT_FLOATING)
# A clip can go in any spot too (full screen was already a place).
YT_PLACES = YT_PLACES + tuple(sp for sp in SPOTS if sp not in YT_PLACES)
# Narrower than her 16:9 footage: cropped around where she sits (HOST_FOCUS), not the middle.
HOST_FOCUS_LAYOUTS = ("left", "right", "left-half", "right-half", "left-tall", "right-tall")


# A clip in a tall or a half spot fills it (user, 2026-12-03: "the window should be tall and
# the clip will just zoom in to fill it"; "selecting right half should take up the entire right
# half of the screen"): the pane is the whole spot (a half runs to the frame's edges, square
# corners) and the picture covers it, cropped around its focus. A small spot still shows the
# clip whole, in the clip's own shape.
CLIP_FILL_SPOTS = ("left-tall", "right-tall", "left-half", "right-half")
# 🖼 A half, framed (the user, 2026-12-21, of a post's video that ran to the frame's edges beside the post's quote: "frame
# the video with rounded corners offset from the edges a bit"): the clip fills the half's inner area, clear of the
# frame's edges, with a pane's rounded corners. Two more places for a clip.
CLIP_PANEL = {"left-panel": "left-half", "right-panel": "right-half"}
YT_PLACES = YT_PLACES + tuple(CLIP_PANEL)
CLIP_FILL_PLACES = (*CLIP_FILL_SPOTS, "mockup", *CLIP_PANEL)       # a demo recording covers the window's screen too
# A web page recorded in a filled pane: its text column fills the pane's width (clip_auto_fit).
AUTO_FIT_MAX_COL = 0.75          # a column wider than this is not a page with margins: plain cover
AUTO_FIT_PAD = 0.04              # room beside the column, as a share of its width
AUTO_FIT_MIN_LINES = 10          # ink/blank changes down the column: text, not one solid thing
AUTO_FIT_VERSION = 4               # (4: the column takes in what reaches beside it)


def clip_fills(place: str) -> bool:
    """The clip covers its pane (cropped), not shown whole inside it."""
    return place in CLIP_FILL_PLACES


def clip_pane_radius(place: str) -> int:
    """Rounded corners of the clip's pane: none for a half (it runs to the frame's edges), none on
    the movie screen (a projection sheet has square corners)."""
    return 0 if place in ("left-half", "right-half", *SCREEN_SPOTS) else CLIP_PANE_RADIUS


def clip_pane(place: str, w: float = 1920, h: float = 1080) -> Optional[list]:
    """The pane a clip plays in: a spot (a tall or half spot whole, which the clip
    fills; a small one in the clip's own shape, as large as fits), a framed older
    place, or None (full screen, on a device)."""
    if place in SPOT_BOXES:
        if place == "full":
            return None
        if place in SCREEN_SPOTS:
            # The movie screen (and the living room TV): the picture is projected on the whole sheet. A narrow clip shows whole in
            # the sheet's middle with the dark sheet beside it, and 🔍 Zoom grows the clip itself over the
            # sheet (user, 2026-12-04, of a tall clip that had its own narrow pane there: "the zoom is
            # zooming into the video only in the clip not the clips itself as this should begin to fill
            # the movie screen").
            return spot_box(place)
        return spot_box(place) if place in CLIP_FILL_SPOTS else spot_fit(place, w or 1920, h or 1080)
    if place in CLIP_PANEL:                 # a half, framed: the half's inner area
        return spot_inner(CLIP_PANEL[place])
    if place in YT_FRAMED:
        return list(clip_panes()[place])
    return None


def clip_zoom_level(rec: Optional[dict]) -> float:
    """1.0 when zoom is missing or off. A saved clip from before zoom
    existed has no zoom key and renders the same as zoom off. Above 1 is
    in, below 1 (down to ZOOM_MIN) is out."""
    if not isinstance(rec, dict) or rec.get("zoom") in (None, ""):
        return ZOOM_OFF
    try:
        z = float(rec.get("zoom"))
    except (TypeError, ValueError):
        return ZOOM_OFF
    if z != z or z <= 0 or abs(z - ZOOM_OFF) <= 1e-6:          # NaN, nonsense, or off
        return ZOOM_OFF
    return round(min(ZOOM_MAX, max(ZOOM_MIN, z)), 3)


def clip_focus(rec: Optional[dict]) -> "tuple[float, float]":
    """The point of the picture the zoom holds still, 0–1. Center when unset."""
    raw = rec.get("focus") if isinstance(rec, dict) else None
    if not isinstance(raw, (list, tuple)) or len(raw) < 2:
        return FOCUS_CENTER
    try:
        fx, fy = float(raw[0]), float(raw[1])
    except (TypeError, ValueError):
        return FOCUS_CENTER
    if fx != fx or fy != fy:
        return FOCUS_CENTER
    return (min(1.0, max(0.0, fx)), min(1.0, max(0.0, fy)))


def _parse_zoom(value) -> float:
    """A zoom the user set: ZOOM_MIN (out) through ZOOM_MAX (in), 1 is off. Anything else is an error."""
    if isinstance(value, str) and value.strip().lower() in ("", "off", "none"):
        return ZOOM_OFF
    why = f"Zoom must be a number from {ZOOM_MIN:g} (out) to {ZOOM_MAX:g} (in); 1 is off."
    try:
        z = float(value)
    except (TypeError, ValueError):
        raise YoutubeError(why)
    if z != z or z < ZOOM_MIN - 1e-6 or z > ZOOM_MAX + 1e-6:
        raise YoutubeError(why)
    if abs(z - ZOOM_OFF) <= 1e-6:
        return ZOOM_OFF
    return round(z, 3)
# The narration keeps the clock. Documented here and in the clips tab.
CLIP_TIMING_NOTE = (
    "The narration keeps the timing. A clip shorter than its slide plays once and "
    "holds the last frame (it does not loop). A longer clip stops when the slide "
    "ends, so later slides stay on the spoken words."
)
_YT_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be", "www.youtu.be"}
_YT_ID_RE = re.compile(r"^[\w-]{6,}$")
# A post on X (Twitter) with a video, e.g. https://x.com/name/status/2121320089920430181/video/1.
# yt-dlp reads public posts without an account; /video/N picks the post's Nth video.
_X_HOSTS = {"x.com", "www.x.com", "m.x.com", "mobile.x.com",
            "twitter.com", "www.twitter.com", "m.twitter.com", "mobile.twitter.com"}
_X_PATH_RE = re.compile(r"^/(?:(?:i/web|[A-Za-z0-9_]{1,30})/status|statuses)/(\d{5,25})(?:/(?:video|photo)/(\d{1,2}))?/?$")
LINK_HINT = ("Paste a YouTube link (youtube.com, youtu.be), an X post with a video (x.com/name/status/…), "
             "or a web page that plays a video.")
# A web page with several videos gives its first one. Another one is reached by its own address.
WEB_PICK_HINT = ("For another one, right-click that video in your browser, choose Copy video address, "
                 "and paste that link.")


def _private_host(host: str) -> bool:
    """This computer or the local network (localhost, 10.x, router names): never fetched."""
    import ipaddress
    h = (host or "").strip("[]").rstrip(".").lower()
    if not h or h == "localhost" or h.endswith((".localhost", ".local", ".lan", ".internal", ".home.arpa")):
        return True
    try:
        return not ipaddress.ip_address(h).is_global
    except ValueError:
        return "." not in h


def video_source(url: str) -> str:
    """Where a pasted link points: "youtube", "x", "web" (any other public page or
    video file), or "" for something that is not a public web link."""
    try:
        parts = urllib.parse.urlparse((url or "").strip())
        host = (parts.hostname or "").lower()
    except Exception:
        return ""
    if host in _YT_HOSTS:
        return "youtube"
    if host in _X_HOSTS:
        return "x"
    return "web" if parts.scheme in ("http", "https") and host and not _private_host(host) else ""


def clean_video_url(url: str) -> str:
    """An X post link without its tracking query (?s=20&t=…), so the same post is
    downloaded once. Other links stay as pasted."""
    raw = (url or "").strip()
    if video_source(raw) != "x":
        return raw
    parts = urllib.parse.urlparse(raw)
    return urllib.parse.urlunparse(("https", "x.com", parts.path.rstrip("/"), "", "", ""))
_YT_CANCELS: dict = {}
_YT_CANCEL_LOCK = threading.Lock()


class YoutubeError(Exception):
    """A download, cut or clip edit the user can act on. `kind` is a short tag."""

    def __init__(self, message: str, kind: str = "error"):
        super().__init__(message)
        self.kind = kind


class _YtCancel:
    def __init__(self):
        self.event = threading.Event()
        self.proc = None


def parse_timecode(text) -> float:
    """Seconds from '90', '90.5', '1:30', '1:05.25' or '1:02:03.5'."""
    raw = ("" if text is None else str(text)).strip()
    if not raw:
        raise YoutubeError("Enter a time: seconds, m:ss, or h:mm:ss.")
    if re.fullmatch(r"\d+(?:\.\d+)?", raw):
        return round(float(raw), 3)
    m = re.fullmatch(r"(?:(\d+):)?(\d+):(\d+(?:\.\d+)?)", raw)
    if not m:
        raise YoutubeError(f"Can't read “{raw}”. Use seconds (90), m:ss (1:30), or h:mm:ss (1:02:03).")
    hours = int(m.group(1) or 0)
    minutes = int(m.group(2))
    seconds = float(m.group(3))
    if seconds >= 60:
        raise YoutubeError(f"Seconds in “{raw}” must be under 60.")
    if m.group(1) is not None and minutes >= 60:
        raise YoutubeError(f"Minutes in “{raw}” must be under 60.")
    return round(hours * 3600 + minutes * 60 + seconds, 3)


def validate_clip_range(start: float, end: float, duration: float) -> "tuple[float, float]":
    """end must be after start, and both must sit inside the download."""
    start, end = round(float(start), 3), round(float(end), 3)
    if start < 0:
        raise YoutubeError("The start time can't be negative.")
    if end <= start:
        raise YoutubeError("The end time has to be after the start.")
    if end - start < 0.2:
        raise YoutubeError("A clip has to be at least 0.2 seconds.")
    if duration and end > float(duration) + 0.05:
        raise YoutubeError(f"That range goes past the video ({fmt_secs(duration)}).")
    if duration:
        end = min(end, round(float(duration), 3))
    return start, end


_MSS_DOT_RE = re.compile(r"(\d+)\.([0-5]\d)")


def _dot_as_mss(text) -> Optional[float]:
    """'6.41' read as 6 min 41 s (a period typed for the colon), or None."""
    m = _MSS_DOT_RE.fullmatch("" if text is None else str(text).strip())
    return float(int(m.group(1)) * 60 + int(m.group(2))) if m else None


def parse_clip_range(start_text, end_text, duration: float, *, start: Optional[float] = None,
                     end: Optional[float] = None) -> "tuple[float, float]":
    """In and Out as typed (a None text keeps `start` / `end`). A period typed
    for the colon is read as m:ss: "6.41" next to "6:37" first (a mixed pair
    is most likely a typo), and "6.37" / "6.41" when reading them as seconds
    gives no usable clip. The first reading that makes a clip wins; an error
    says how the times were read."""
    s = start if start_text is None else parse_timecode(start_text)
    e = end if end_text is None else parse_timecode(end_text)
    alt_s = None if start_text is None else _dot_as_mss(start_text)
    alt_e = None if end_text is None else _dot_as_mss(end_text)
    mixed_s = alt_s is not None and ":" in str(end_text or "")
    mixed_e = alt_e is not None and ":" in str(start_text or "")
    typo = (alt_s if mixed_s else s, alt_e if mixed_e else e)
    dots = (s if alt_s is None else alt_s, e if alt_e is None else alt_e)
    tries = [typo, (s, e), dots] if (mixed_s or mixed_e) else [(s, e), dots]
    first, shown = None, tries[0]
    for cs, ce in dict.fromkeys(tries):
        try:
            return validate_clip_range(cs, ce, duration)
        except YoutubeError as err:
            first = first or err
    hint = ""
    if shown[1] <= shown[0] + 0.2:
        fs = lambda t: fmt_secs(t) + ("" if t == int(t) else f" ({t:g} s)")     # noqa: E731
        hint = f" In reads as {fs(shown[0])}, Out as {fs(shown[1])}." + (
            " Write minutes with a colon (6:41)." if alt_s is not None or alt_e is not None else "")
    raise YoutubeError(str(first) + hint)


def youtube_url_problem(url: str) -> Optional[str]:
    """A reason to refuse `url` before calling yt-dlp, or None when it is a video link."""
    raw = (url or "").strip()
    if not raw:
        return LINK_HINT
    try:
        parts = urllib.parse.urlparse(raw)
    except Exception:
        return "That doesn't look like a video link. " + LINK_HINT
    host = (parts.hostname or "").lower()
    if parts.scheme in ("http", "https") and host in _X_HOSTS:
        if not _X_PATH_RE.match(parts.path or ""):
            return "That X link is not a post. Open the post with the video and paste its link (x.com/name/status/…)."
        return None
    if parts.scheme not in ("http", "https") or not host:
        return "That doesn't look like a video link. " + LINK_HINT
    if host not in _YT_HOSTS:
        if _private_host(host):
            return "That link points to this computer or the local network. Paste a link to a public web page."
        return None
    if host.endswith("youtu.be"):
        vid = parts.path.strip("/").split("/")[0]
    else:
        path = parts.path or ""
        if "/shorts/" in path:
            vid = path.split("/shorts/", 1)[1].split("/")[0]
        elif "/embed/" in path:
            vid = path.split("/embed/", 1)[1].split("/")[0]
        elif "/live/" in path:
            vid = path.split("/live/", 1)[1].split("/")[0]
        else:
            vid = (urllib.parse.parse_qs(parts.query).get("v") or [""])[0]
    if not _YT_ID_RE.match(vid or ""):
        return "That YouTube link is missing the video id."
    return None


def classify_ytdlp_error(text: str, source: str = "") -> str:
    """A short message for a yt-dlp failure (bad URL, private, age-restricted, no ffmpeg).
    `source` is video_source() of the link; "web" gets messages about pages, not YouTube."""
    raw = (text or "").strip()
    t = raw.lower()
    if source == "web" and "ffmpeg" not in t and "yt_dlp" not in t:
        if "unsupported url" in t or "no video" in t or "no media" in t:
            return ("No video was found on that page. If it plays one, right-click the video in your browser, "
                    "choose Copy video address, and paste that link.")
        if "http error 403" in t or "forbidden" in t:
            return ("That site refused the download (403 Forbidden). Some sites only play their videos in a "
                    "browser: save the video there and use Upload a video instead.")
        if "http error 404" in t or ("not found" in t and "http error" in t):
            return "That page or video was not found (404). Check the link."
        if any(s in t for s in ("unable to download webpage", "nodename nor servname", "name or service not known",
                                "failed to resolve", "getaddrinfo failed", "connection refused", "timed out")):
            return "Couldn't reach that site. Check the link and your connection."
    if "no module named" in t and "yt_dlp" in t:
        return "yt-dlp is not installed. From the app folder run: pip install -r requirements.txt"
    if "ffmpeg" in t and any(s in t for s in ("not found", "not installed", "merging")):
        return ("ffmpeg is not installed, so the download can't be merged into an mp4. "
                "Install ffmpeg and try again.")
    if "not a bot" in t or ("sign in to confirm" in t and "bot" in t):
        return ("YouTube blocked the download and asked to confirm this is not a bot. "
                "Public videos usually work from a home network; this one was refused.")
    if "age" in t and any(s in t for s in ("restrict", "confirm your age", "sign in to confirm")):
        return "That video is age-restricted. YouTube won't hand it over without a signed-in account."
    if "private video" in t or "video is private" in t:
        return "That video is private, so it can't be downloaded."
    if "sign in" in t and any(s in t for s in ("private", "bot", "confirm", "age")):
        return "YouTube asked for a sign-in (private or age-restricted). This download only works for public videos."
    # X (Twitter) posts
    if "nsfw" in t or ("tweet" in t and "authenticat" in t) or ("x.com" in t and "log in" in t):
        return ("X only shows that post to signed-in accounts (marked sensitive, or from a protected "
                "account), so it can't be downloaded.")
    if "no video could be found" in t or ("tweet" in t and "no video" in t):
        return "That X post has no video. Open the post with the video and paste its link."
    if any(s in t for s in ("tweet is unavailable", "requested tweet", "user is suspended", "tweet has been deleted",
                            "this post is unavailable", "status code 404") ) and ("tweet" in t or "x.com" in t or "twitter" in t):
        return "X says that post is unavailable (deleted, from a suspended account, or private)."
    if ("twitter" in t or "x.com" in t) and any(s in t for s in ("429", "rate limit", "error(s) while querying api")):
        return "X turned the request away just now (too many requests). Try again in a few minutes."
    if any(s in t for s in ("unsupported url", "incomplete youtube id", "is not a valid url")):
        return "That doesn't look like a video link. " + LINK_HINT
    if any(s in t for s in ("video unavailable", "has been removed", "account associated with this video")):
        return "YouTube says that video is unavailable."
    last = raw.splitlines()[-1] if raw else ""
    return "The download failed. " + last[:300]


def require_ffmpeg() -> str:
    found = shutil.which("ffmpeg")
    if not found:
        raise YoutubeError(
            "ffmpeg is not installed, so the download can't be merged into an mp4 and clips can't be cut. "
            "Install ffmpeg and try again.", "ffmpeg")
    return found


def ytdlp_base_cmd(*, require: bool = True) -> list:
    """How to launch yt-dlp. `require=False` still returns the module command so
    tests can inspect it without the package installed."""
    import importlib.util
    if importlib.util.find_spec("yt_dlp") is not None:
        return [sys.executable, "-m", "yt_dlp"]
    found = shutil.which("yt-dlp")
    if found:
        return [found]
    if not require:
        return [sys.executable, "-m", "yt_dlp"]
    raise YoutubeError(
        "yt-dlp is not installed. From the app folder run: pip install -r requirements.txt", "ytdlp")


def _one_video_args(url: str) -> list:
    """--no-playlist keeps a YouTube or X link to its one video. A web page with
    several <video>s comes back as a list even so, so take only its first."""
    return ["--no-playlist"] + (["--playlist-items", "1"] if video_source(url) == "web" else [])


def ytdlp_dump_cmd(url: str) -> list:
    return [*ytdlp_base_cmd(require=False), *_one_video_args(url), "--no-warnings", "--dump-single-json",
            "--skip-download", url]


def ytdlp_get_cmd(url: str, dest: Path, section: Optional[tuple] = None) -> list:
    """The download command; with `section` (start, end in seconds) only that
    stretch is fetched (a moment of a long interview)."""
    tmpl = str(Path(dest).with_name(Path(dest).stem + ".download.%(ext)s"))
    cut = (["--download-sections", f"*{float(section[0]):.2f}-{float(section[1]):.2f}", "--force-keyframes-at-cuts"]
           if section else [])
    return [*ytdlp_base_cmd(require=False), *_one_video_args(url), "--no-warnings", "--newline",
            "--merge-output-format", "mp4", "-f", YT_FORMAT, *cut, "-o", tmpl, url]


def _yt_progress_line(line: str, on_progress: Optional[Callable[[float, str], None]]) -> None:
    if not on_progress:
        return
    m = re.search(r"\[download\]\s+(\d+(?:\.\d+)?)%", line or "")
    if m:
        frac = float(m.group(1)) / 100.0
        on_progress(frac, f"Downloading… {float(m.group(1)):.0f}%")
        return
    low = (line or "").lower()
    if "merger" in low or "merging formats" in low:
        on_progress(0.99, "Merging video and audio into an mp4…")


def _reject_unavailable(info: dict, *, need_length: bool = True) -> None:
    avail = str(info.get("availability") or "").lower()
    age = int(info.get("age_limit") or 0)
    if avail in ("private", "needs_auth", "premium_only", "subscriber_only"):
        if age >= 18 or "age" in avail:
            raise YoutubeError(
                "That video is age-restricted. YouTube won't hand it over without a signed-in account.", "age")
        if avail == "private":
            raise YoutubeError("That video is private, so it can't be downloaded.", "private")
        raise YoutubeError("That video needs a sign-in, so it can't be downloaded.", "private")
    live = str(info.get("live_status") or "").lower()
    if info.get("is_live") or live in ("is_live", "is_upcoming"):
        raise YoutubeError("Live streams can't be saved as clips. Use a finished video.")
    try:
        duration = float(info.get("duration") or 0)
    except (TypeError, ValueError):
        duration = 0
    if duration <= 0 and need_length:
        raise YoutubeError("YouTube did not report a length for that video, so it can't be cut into clips.")


def _run_ytdlp(cmd: list, *, timeout: float, on_line: Optional[Callable[[str], None]] = None,
               runner=None, cancel: Optional[_YtCancel] = None) -> subprocess.CompletedProcess:
    if runner is not None:
        return runner(cmd, stream=bool(on_line))
    if on_line is None and cancel is None:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
    if cancel is not None:
        cancel.proc = proc
    lines: list = []
    try:
        assert proc.stdout is not None
        for line in proc.stdout:
            lines.append(line)
            if on_line:
                on_line(line.rstrip("\n"))
            if cancel is not None and cancel.event.is_set():
                proc.kill()
                break
        try:
            rc = proc.wait(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            rc = proc.wait(timeout=10)
    finally:
        if cancel is not None:
            cancel.proc = None
    return subprocess.CompletedProcess(cmd, rc, "".join(lines), "")


def _take_download(dest: Path) -> None:
    """Move yt-dlp's file onto `dest` as mp4 (re-encode when the download is not already mp4)."""
    folder, stem = dest.parent, dest.stem
    found = [p for p in folder.glob(stem + ".download.*")
             if p.suffix.lower() in {".mp4", ".mkv", ".webm", ".mov", ".m4v"} and not p.name.endswith(".part")]
    if not found:
        raise YoutubeError("yt-dlp finished without a video file.")
    src = max(found, key=lambda p: p.stat().st_mtime)
    if src.suffix.lower() == ".mp4":
        if dest.exists():
            dest.unlink()
        src.replace(dest)
        return
    require_ffmpeg()
    tmp = dest.with_suffix(".transcode.mp4")
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
          "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p",
          "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(tmp)])
    tmp.replace(dest)
    src.unlink(missing_ok=True)


def yt_info_from_dump(info: dict, *, web: bool = False) -> dict:
    """The saved details of a video from yt-dlp's JSON. `web` is a link to some
    other web page (or video file): it may come back as a list of the page's
    videos (the first is used) and often has no length until it is downloaded."""
    note = ""
    if info.get("_type") == "playlist" or "entries" in info:
        entries = [e for e in info.get("entries") or [] if isinstance(e, dict)]
        if not entries:
            raise YoutubeError("No video was found on that page.")
        count = int(info.get("playlist_count") or info.get("n_entries") or len(entries))
        page = " ".join(str(info.get("title") or "").split())
        info = entries[0]
        if count > 1:
            note = (f"This page has {count} videos; this is the first. " + WEB_PICK_HINT if web else
                    f"This post has {count} videos; this is the first. For another, end the post's "
                    f"link with /video/2 (or 3, and so on).")
        if page and re.fullmatch(re.escape(page) + r" \(\d+\)", " ".join(str(info.get("title") or "").split())):
            info = {**info, "title": page}
    _reject_unavailable(info, need_length=not web)
    # An X post's title is its author and text: one line, no link at the end.
    title = re.sub(r"\s*https?://t\.co/\S+", "", " ".join(str(info.get("title") or "").split())).strip()
    out = {"title": (title or "Video")[:180],
           "youtube_id": str(info.get("id") or "")[:32],
           "seconds": round(float(info.get("duration") or 0), 3),
           "width": int(info.get("width") or 0), "height": int(info.get("height") or 0)}
    if note:
        out["note"] = note
    return out


def yt_download(url: str, dest: Path, *, on_progress: Optional[Callable[[float, str], None]] = None,
                runner=None, video_id: str = "", section: Optional[tuple] = None) -> dict:
    """Download one public YouTube video, or the video in a public X post, to
    `dest` (mp4, capped at 1080p).

    `runner(cmd, stream=False)` replaces the subprocess in tests. It must
    return a CompletedProcess; for the download command it also creates the
    `*.download.mp4` file yt-dlp would have written.
    """
    problem = youtube_url_problem(url)
    if problem:
        raise YoutubeError(problem, "bad_url")
    source = video_source(url)
    if runner is None:
        require_ffmpeg()
        ytdlp_base_cmd()
    cancel = None
    if video_id:
        cancel = _YtCancel()
        with _YT_CANCEL_LOCK:
            _YT_CANCELS[video_id] = cancel
    try:
        if cancel is not None and cancel.event.is_set():
            raise YoutubeError("Download cancelled.")
        dumped = _run_ytdlp(ytdlp_dump_cmd(url), timeout=180, runner=runner)
        if dumped.returncode != 0:
            raise YoutubeError(classify_ytdlp_error((dumped.stderr or "") + "\n" + (dumped.stdout or ""), source))
        try:
            info = json.loads(dumped.stdout or "{}")
        except json.JSONDecodeError as e:
            raise YoutubeError("yt-dlp did not return video details. "
                               + classify_ytdlp_error(dumped.stdout or "", source)) from e
        meta = yt_info_from_dump(info, web=source == "web")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if on_progress:
            on_progress(0.01, "Starting the download…")

        def line(text, _cb=on_progress):
            _yt_progress_line(text, _cb)

        got = _run_ytdlp(ytdlp_get_cmd(url, dest, section), timeout=3600, on_line=line, runner=runner, cancel=cancel)
        if cancel is not None and cancel.event.is_set():
            raise YoutubeError("Download cancelled.")
        if got.returncode != 0:
            raise YoutubeError(classify_ytdlp_error(got.stdout or got.stderr or "", source))
        _take_download(dest)
        probed = probe_video(dest)
        if probed:
            meta["seconds"] = probed["seconds"]
            meta["width"] = probed["w"]
            meta["height"] = probed["h"]
            meta["has_audio"] = bool(probed["audio"])
        else:
            meta["has_audio"] = True
        if not meta.get("seconds"):
            raise YoutubeError("The download is not a video the app can read, so it can't be cut into clips.")
        if on_progress:
            on_progress(1.0, "Ready")
        return meta
    finally:
        if video_id:
            with _YT_CANCEL_LOCK:
                _YT_CANCELS.pop(video_id, None)


def yt_cancel(video_id: str) -> None:
    with _YT_CANCEL_LOCK:
        job = _YT_CANCELS.get(video_id)
    if not job:
        return
    job.event.set()
    proc = job.proc
    if proc is not None and proc.poll() is None:
        proc.kill()


def load_youtube(data: Optional[dict]) -> dict:
    """The saved videos and clips. Missing or odd data becomes an empty pair."""
    raw = (data or {}).get("youtube") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return {"videos": [], "clips": []}
    videos = [dict(v) for v in raw.get("videos") or [] if isinstance(v, dict) and v.get("id")]
    clips = [dict(c) for c in raw.get("clips") or [] if isinstance(c, dict) and c.get("id")]
    return {"videos": videos, "clips": clips}


def distinct_clip_labels(bundle: dict) -> int:
    """Every clip has a name of its own (user, 2026-12-05, with three clips all called "🤖 Demo s20" in the
    slide's Clip menu: "if there is a clip name that already existing there is a (1), (2) etc put after it to
    distinguish it"). A clip whose name a clip before it in the list already has gets " (1)", " (2)" ... after
    it; the first keeps its name. The name is what the lists show: the clip's label, else its video's title.
    Empty slots (a Demo video to record, No clip) are not clips and keep their words. Returns how many were
    renamed. Runs on every change to the clips, so a new clip, a renamed one and an older video's doubles are
    all told apart."""
    titles = {v.get("id"): v.get("title") or "" for v in bundle.get("videos") or []}
    real = [c for c in bundle.get("clips") or [] if c.get("status") not in ("placeholder", CLIP_NONE)]

    def shown(c) -> str:
        return _clip_label(c.get("label") or titles.get(c.get("video")) or "")
    every = {shown(c).casefold() for c in real}         # (a new name never lands on one another clip has)
    seen, changed = set(), 0
    for c in real:
        name = shown(c)
        if not name:
            continue
        if name.casefold() not in seen:
            seen.add(name.casefold())
            continue
        n = 1
        while True:
            tail = f" ({n})"
            cand = name[:80 - len(tail)].rstrip() + tail
            if cand.casefold() not in seen and cand.casefold() not in every:
                break
            n += 1
        c["label"] = cand
        seen.add(cand.casefold())
        every.add(cand.casefold())
        changed += 1
    return changed


DEMO_CLIP_LABEL = "🤖 Demo"


def demo_clip_label(clips: list, slide: str) -> str:
    """The name of the next demo clip made for `slide`: "🤖 Demo s22" the first time, then "🤖 Demo s22.1",
    "🤖 Demo s22.2" ... (user, 2026-12-06: "when creating clips from demos it is still repeating the same clip
    name as the scene even if there is already a clip with that name -- it needs an updated clip name e.g.
    demo s22.1"). A new recording's clip takes the place of the slide's earlier one, so the same name said
    nothing had changed. `clips`: the clips that are there now (ask before the earlier one is removed). A
    name with the " (1)" that told doubles apart counts as that take."""
    base = f"{DEMO_CLIP_LABEL} {slide}"
    pat = re.compile(re.escape(base) + r"(?:\.(\d+)| \((\d+)\))?$")
    last = -1
    for c in clips or []:
        m = pat.match(str(c.get("label") or "").strip())
        if m:
            last = max(last, int(m.group(1) or m.group(2) or 0))
    return base if last < 0 else f"{base}.{last + 1}"


def _yt_mutate(project: "Project", fn: Callable):
    with project.lock:
        bundle = load_youtube(project.data)
        result = fn(bundle)
        distinct_clip_labels(bundle)
        project.data["youtube"] = {"videos": bundle["videos"], "clips": bundle["clips"]}
        project.save()
        return result


def yt_update_video(project: "Project", video_id: str, **fields) -> None:
    def edit(bundle):
        for v in bundle["videos"]:
            if v.get("id") == video_id:
                v.update(fields)
                return v
        return None
    _yt_mutate(project, edit)


def yt_begin_video(project: "Project", url: str) -> "tuple[dict, bool]":
    """A downloading record for `url`. The bool is False when one is already in progress or ready."""
    created = {"ok": False}

    def edit(bundle, _url=clean_video_url(url)):
        for v in bundle["videos"]:
            if v.get("url") != _url:
                continue
            if v.get("status") == "error":
                v.update(status="downloading", error="", progress=0, message="Starting the download…")
                created["ok"] = True
                return v
            return v
        vid = "yt_" + uuid.uuid4().hex[:8]
        (project.dir / "working" / "media").mkdir(parents=True, exist_ok=True)
        rec = {"id": vid, "url": _url, "title": "", "youtube_id": "", "file": f"working/media/{vid}.mp4",
               "source": video_source(_url) or "youtube",
               "seconds": 0, "width": 0, "height": 0, "has_audio": True, "status": "downloading",
               "error": "", "progress": 0, "message": "Starting the download…", "created": time.time()}
        bundle["videos"].append(rec)
        created["ok"] = True
        return rec
    rec = _yt_mutate(project, edit)
    return rec, bool(created["ok"])


def yt_begin_section(project: "Project", url: str, start: float, end: float, label: str = "") -> dict:
    """A downloading record for one stretch of a video (an interview moment).
    Each stretch is its own video, so two moments of one interview are two records."""
    url = clean_video_url(url)
    a, b = round(max(0.0, float(start)), 2), round(float(end), 2)
    if b - a < 1.0:
        raise YoutubeError("A moment has to be at least a second long.")

    def edit(bundle):
        for v in bundle["videos"]:
            if v.get("url") == url and v.get("section") == [a, b] and v.get("status") != "error":
                return v, False
        vid = "yt_" + uuid.uuid4().hex[:8]
        (project.dir / "working" / "media").mkdir(parents=True, exist_ok=True)
        rec = {"id": vid, "url": url, "title": _clip_label(label), "youtube_id": "", "file": f"working/media/{vid}.mp4",
               "source": "youtube", "section": [a, b], "seconds": 0, "width": 0, "height": 0, "has_audio": True,
               "status": "downloading", "error": "", "progress": 0,
               "message": f"Downloading {fmt_secs(a)}–{fmt_secs(b)}…", "created": time.time()}
        bundle["videos"].append(rec)
        return rec, True
    return _yt_mutate(project, edit)


def yt_finish_video(project: "Project", video_id: str, info: dict) -> None:
    yt_update_video(project, video_id, status="ready", error="", progress=1, message="Ready",
                    title=info.get("title") or "", youtube_id=info.get("youtube_id") or "",
                    seconds=info.get("seconds") or 0, width=info.get("width") or 0,
                    height=info.get("height") or 0, has_audio=bool(info.get("has_audio", True)),
                    note=info.get("note") or "")


def _clip_label(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:80]


# A clip's own volume (user, 2026-11-30: "a way to vary the volume" of downloaded
# clips): baked into the cut, so the preview and the render play the same level.
CLIP_VOLUME_RANGE = (-24.0, 12.0)
CLIP_PEAK_LIMIT = 0.89                 # about -1 dBFS: a boost does not clip


def clip_volume(rec: Optional[dict]) -> float:
    try:
        v = float((rec or {}).get("volume_db") or 0)
    except (TypeError, ValueError):
        v = 0.0
    lo, hi = CLIP_VOLUME_RANGE
    return round(max(lo, min(hi, v)), 1)


def clip_volume_af(gain_db: float) -> str:
    """The filters for a clip's volume ("" at 0 dB); a boost is peak-limited."""
    if abs(float(gain_db or 0)) < 0.05:
        return ""
    af = f"volume={float(gain_db):.1f}dB"
    return af + (f",alimiter=limit={CLIP_PEAK_LIMIT}:attack=5:release=50:level=0" if gain_db > 0 else "")


def cut_clip_cmd(src: Path, dest: Path, start: float, end: float, *, audio: bool = True,
                 gain_db: float = 0.0) -> list:
    """Accurate cut: decode from the start of the file, then re-encode the range
    (at the clip's own volume)."""
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
           "-ss", f"{float(start):.3f}", "-to", f"{float(end):.3f}",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", "18", "-pix_fmt", "yuv420p"]
    af = clip_volume_af(gain_db) if audio else ""
    cmd += (["-af", af] if af else []) + (["-c:a", "aac", "-b:a", "160k"] if audio else ["-an"])
    cmd += ["-movflags", "+faststart", str(dest)]
    return cmd


def _cut_range(src: Path, dest: Path, start: float, end: float, *, run=None, gain_db: float = 0.0) -> bool:
    """Write the cut. Returns whether the cut has an audio track."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    cmd = cut_clip_cmd(src, dest, start, end, audio=True, gain_db=gain_db)
    if run is not None:
        got = run(cmd)
        if getattr(got, "returncode", 1) != 0:
            raise YoutubeError("Could not cut that clip. " + ((getattr(got, "stderr", "") or "")[-240:]))
        return True
    require_ffmpeg()
    try:
        _run(cmd)
        return True
    except RuntimeError as first:
        msg = str(first).lower()
        if "audio" not in msg and "matches no streams" not in msg and "stream specifier" not in msg:
            if "ffmpeg" in msg and "not found" in msg:
                raise YoutubeError(
                    "ffmpeg is not installed, so the clip can't be cut. Install ffmpeg and try again.", "ffmpeg") from first
            raise YoutubeError("Could not cut that clip. " + str(first)[-240:]) from first
        try:
            _run(cut_clip_cmd(src, dest, start, end, audio=False))
        except RuntimeError as second:
            raise YoutubeError("Could not cut that clip. " + str(second)[-240:]) from second
        return False


def _video_of(bundle: dict, video_id: str) -> dict:
    video = next((v for v in bundle["videos"] if v.get("id") == video_id), None)
    if video is None or video.get("status") != "ready":
        raise YoutubeError("Download a video before cutting clips from it.")
    return video


def yt_add_clip(project: "Project", video_id: str, start_text, end_text, label: str = "", *, run=None) -> dict:
    with project.lock:
        bundle = load_youtube(project.data)
        video = _video_of(bundle, video_id)
        start, end = parse_clip_range(start_text, end_text, float(video.get("seconds") or 0))
        src = project.dir / (video.get("file") or "")
        if not src.is_file():
            raise YoutubeError("The downloaded video file is missing. Download it again.")
        cid = "yc_" + uuid.uuid4().hex[:8]
        rel = f"working/media/{cid}.mp4"
        width, height = int(video.get("width") or 0), int(video.get("height") or 0)
        has_src_audio = bool(video.get("has_audio", True))
    dest = project.dir / rel
    has_audio = _cut_range(src, dest, start, end, run=run) and has_src_audio
    probed = probe_video(dest)
    if probed:
        width, height = probed["w"], probed["h"]
        has_audio = bool(probed["audio"])
    rec = {"id": cid, "video": video_id, "label": _clip_label(label), "start": start, "end": end,
           "file": rel, "seconds": round(end - start, 3), "width": width, "height": height,
           "has_audio": has_audio, "audio": YT_AUDIO_DEFAULT, "place": YT_PLACE_DEFAULT, "slide": "", "status": "ready",
           "error": "", "created": time.time()}

    def add(bundle, _rec=rec, _vid=video_id):
        if not any(v.get("id") == _vid for v in bundle["videos"]):
            dest.unlink(missing_ok=True)
            raise YoutubeError("That video was removed before the clip was saved.")
        bundle["clips"].append(_rec)
        return _rec
    return _yt_mutate(project, add)


def yt_update_clip(project: "Project", clip_id: str, *, start=None, end=None, label=None, run=None,
                   volume=None) -> dict:
    with project.lock:
        bundle = load_youtube(project.data)
        clip = next((c for c in bundle["clips"] if c.get("id") == clip_id), None)
        if clip is None:
            raise YoutubeError("That clip is no longer in the list.")
        video = _video_of(bundle, clip.get("video") or "")
        new_start, new_end = parse_clip_range(start, end, float(video.get("seconds") or 0),
                                              start=float(clip["start"]), end=float(clip["end"]))
        src = project.dir / (video.get("file") or "")
        rel = clip.get("file") or f"working/media/{clip_id}.mp4"
        old_vol = clip_volume(clip)
        new_vol = old_vol if volume is None else clip_volume({"volume_db": volume})
        recut = (abs(new_start - float(clip["start"])) > 0.001 or abs(new_end - float(clip["end"])) > 0.001
                 or abs(new_vol - old_vol) > 0.01)
        new_label = clip.get("label") if label is None else _clip_label(label)
        has_src_audio = bool(video.get("has_audio", True))
    has_audio = bool(clip.get("has_audio", True))
    if recut:
        if not src.is_file():
            raise YoutubeError("The downloaded video file is missing. Download it again.")
        has_audio = _cut_range(src, project.dir / rel, new_start, new_end, run=run, gain_db=new_vol) and has_src_audio
        probed = probe_video(project.dir / rel)
        if probed:
            has_audio = bool(probed["audio"])

    def edit(bundle, _id=clip_id):
        cur = next((c for c in bundle["clips"] if c.get("id") == _id), None)
        if cur is None:
            raise YoutubeError("That clip is no longer in the list.")
        cur["start"], cur["end"] = new_start, new_end
        cur["seconds"] = round(new_end - new_start, 3)
        cur["label"] = new_label
        cur["volume_db"] = new_vol
        cur["file"] = rel
        cur["has_audio"] = has_audio
        cur["status"] = "ready"
        cur["error"] = ""
        if not has_audio:
            cur["audio"] = "mute"
        return cur
    return _yt_mutate(project, edit)


def yt_match_volume(project: "Project", clip_id: str, *, run=None) -> dict:
    """Set a clip's volume so its sound is as loud as the narration (cut again)."""
    bundle = load_youtube(project.data)
    clip = next((c for c in bundle["clips"] if c.get("id") == clip_id), None)
    if clip is None:
        raise YoutubeError("That clip is no longer in the list.")
    video = _video_of(bundle, clip.get("video") or "")
    src = project.dir / (video.get("file") or "")
    a, b = float(clip.get("start") or 0), float(clip.get("end") or 0)
    lufs = clip_loudness(src, a, max(0.2, b - a)) if src.is_file() else None
    if lufs is None:
        raise YoutubeError("That clip has no sound to level.")
    lo, hi = CLIP_VOLUME_RANGE
    gain = max(lo, min(hi, BOOKEND_TARGET_LUFS - lufs))
    after = clip_loudness(src, a, max(0.2, b - a), clip_volume_af(gain))      # the limiter takes a little off
    if after is not None:
        gain = max(lo, min(hi, gain + (BOOKEND_TARGET_LUFS - after)))
    return yt_update_clip(project, clip_id, volume=round(gain * 2) / 2, run=run)


# Interview moments are downloaded as just that stretch: "More before / after"
# gets a wider stretch (user, 2026-11-30: "trim down more if it wasn't trimmed
# at the right spot"). The clips keep their words: their times move with it.
SECTION_MORE = 5.0
SECTION_MAX = 15 * 60


def yt_widen_begin(project: "Project", video_id: str, before: float, after: float) -> dict:
    """Mark a section download for a wider stretch: {url, section (new), head
    (seconds added before), file}. The old file stays until the new one is in."""
    before, after = max(0.0, min(120.0, float(before or 0))), max(0.0, min(120.0, float(after or 0)))
    if before + after < 0.5:
        raise YoutubeError("Ask for at least half a second more.")

    def edit(bundle, _vid=video_id):
        v = _video_of(bundle, _vid)
        sec = v.get("section")
        if not (isinstance(sec, list) and len(sec) == 2 and v.get("url")):
            raise YoutubeError("Only an interview moment can be widened: the whole video is already here.")
        if v.get("status") != "ready":
            raise YoutubeError("Wait for this video to finish downloading.")
        a, b = float(sec[0]), float(sec[1])
        na, nb = round(max(0.0, a - before), 2), round(b + after, 2)
        if nb - na > SECTION_MAX:
            raise YoutubeError("That would be over 15 minutes.")
        v.update(status="downloading", progress=0, message="Getting more of the interview…", error="")
        return {"url": v["url"], "section": [na, nb], "head": round(a - na, 3), "file": v.get("file") or "",
                "old": [a, b]}
    return _yt_mutate(project, edit)


def yt_widen_finish(project: "Project", video_id: str, tmp: Path, info: dict, plan: dict) -> None:
    """The wider stretch is in: it replaces the old file, and the clips' times move
    by what was added before, so each still starts on the same words."""
    dest = project.dir / plan["file"]
    os.replace(tmp, dest)
    shutil.rmtree(project.dir / "working" / "filmstrip" / slug(plan["file"])[:40], ignore_errors=True)

    def edit(bundle, _vid=video_id):
        v = next((x for x in bundle["videos"] if x.get("id") == _vid), None)      # still "downloading" here
        if v is None:
            raise YoutubeError("That video is no longer in the list.")
        v["section"] = list(plan["section"])
        v["widened"] = time.time()
        for c in bundle["clips"]:
            if c.get("video") == _vid:
                c["start"] = round(float(c.get("start") or 0) + plan["head"], 3)
                c["end"] = round(float(c.get("end") or 0) + plan["head"], 3)
        return v
    _yt_mutate(project, edit)
    yt_finish_video(project, video_id, info)


def yt_widen_failed(project: "Project", video_id: str, error: str) -> None:
    """The wider download failed: the old stretch stays as it was."""
    yt_update_video(project, video_id, status="ready", progress=1, message="Ready",
                    error=("Could not get more: " + str(error))[:300])


# ---------------------------------------------------------------------------------------------
# ✂️ Whole sentences (user, 2026-12-08: "the video clips are sometimes ending mid sentence -- be much more
# diligent on what clip ranges are being used -- do a second pass to make sure that clip doesn't cut mid
# sentence"). The Clips finder picks a moment from caption lines about 15 s apart, so its start and end can
# land inside a sentence. The second pass hears the clip with room on each side (ElevenLabs Speech-to-Text:
# each word's time, with its punctuation) and cuts it again from the first word of its first sentence to the
# last word of its last one: a sentence it ends in is finished (up to SENTENCE_MAX long), else it ends where
# the sentence before ended.
SENTENCE_PAD_HEAD = 8.0     # seconds heard before the clip (where its first sentence starts)
SENTENCE_PAD_TAIL = 15.0    # ... and after it (where its last sentence finishes)
SENTENCE_LEAD = 0.12        # the cut before the first word (less in a short breath)
SENTENCE_TAIL = 0.35        # ... and after the last word
SENTENCE_MAX = 60.0         # a clip grows to finish its sentence up to this long
SENTENCE_MIN = 4.0
_WORD_SENT_END = re.compile(r"[.!?…][\"'”’)\]]*$")
# Words with a full stop that do not end a sentence (titles, initials, U.S., e.g.).
_NOT_SENT_END = re.compile(r"^(?:mr|mrs|ms|dr|prof|st|vs|etc|inc|ltd|jr|sr|no|e\.g|i\.e|u\.s|u\.k|[a-z])\.$", re.I)


def speech_sentences(words: list) -> list:
    """Sentences from word times with punctuation: [{start, end, text, closed}] (the last one may run on past
    the words heard: closed False)."""
    out, cur = [], []

    def close(closed: bool) -> None:
        out.append({"start": float(cur[0]["start"]), "end": float(cur[-1]["end"]), "closed": closed,
                    "text": " ".join(str(w.get("text") or "").strip() for w in cur)})

    for w in words or []:
        t = str(w.get("text") or "").strip()
        try:
            float(w["start"]), float(w["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if not t:
            continue
        cur.append(w)
        if _WORD_SENT_END.search(t) and not _NOT_SENT_END.match(t.strip("\"'”’)]")):
            close(True)
            cur = []
    if cur:
        close(False)
    return out


def fit_to_sentences(words: list, a: float, b: float, length: float, *, heard_from: float = 0.0,
                     true_start: bool = False) -> dict:
    """Where a clip [a, b] (seconds in the same file as `words`) is cut so it holds whole sentences:
    {"ok": True, "start", "end", "moved_start", "moved_end", "first", "last"} or {"ok": False, "why"}.
    `heard_from`: where the words heard begin; `true_start`: that is the very start of the video, so a sentence
    there begins there (else one running in from before is not taken: its start was not heard)."""
    sents = speech_sentences(words)
    if not sents:
        return {"ok": False, "why": "no speech was heard around the clip"}
    if not any(x["closed"] for x in sents):
        return {"ok": False, "why": "the speech-to-text gave no sentence ends"}
    i0 = next((i for i, x in enumerate(sents) if x["end"] > a + 0.2), None)
    if i0 is None:
        return {"ok": False, "why": "nothing is said after the clip's start"}
    # The first sentence heard may have begun before what was heard (no pause before it): start at the next one.
    if (i0 == 0 and not (true_start and heard_from < 0.3) and sents[0]["start"] - heard_from < 0.6
            and len(sents) > 1 and sents[1]["start"] < b):
        i0 = 1
    i1 = next((i for i, x in enumerate(sents) if x["end"] >= b - 0.25), len(sents) - 1)
    i1 = max(i1, i0)
    if not sents[i1]["closed"]:
        # It goes on past what could be heard: end where the sentence before it ended.
        done = [i for i in range(i0, i1) if sents[i]["closed"]]
        if not done:
            return {"ok": False, "why": "its sentence goes on past the part of the video that could be downloaded"}
        i1 = done[-1]
    start = sents[i0]["start"]
    while i1 > i0 and sents[i1]["end"] - start > SENTENCE_MAX and sents[i1 - 1]["closed"]:
        i1 -= 1                                    # finishing it would be too long: end on the sentence before
    while sents[i1]["end"] - start < SENTENCE_MIN and i1 + 1 < len(sents) and sents[i1 + 1]["closed"]:
        i1 += 1                                    # too short to show: take the next sentence too
    end = sents[i1]["end"]
    before = [float(w["end"]) for w in words if float(w["start"]) < start - 0.001]
    after = [float(w["start"]) for w in words if float(w["start"]) > end - 0.001 and float(w["end"]) > end + 0.001]
    cut0 = start - SENTENCE_LEAD
    if before:
        cut0 = max(cut0, start - max(0.03, (start - max(before)) * 0.6))
    cut1 = end + SENTENCE_TAIL
    if after:
        cut1 = min(cut1, end + max(0.05, (min(after) - end) * 0.6))
    cut0, cut1 = max(0.0, cut0), min(float(length), cut1) if length else cut1
    return {"ok": True, "start": round(cut0, 3), "end": round(cut1, 3), "moved_start": round(cut0 - a, 2),
            "moved_end": round(cut1 - b, 2), "first": sents[i0]["text"][:90], "last": sents[i1]["text"][-90:]}


def yt_set_sentences(project: "Project", clip_id: str, info: dict) -> dict:
    """Keep what the whole-sentences pass found on the clip (the page shows it): {"state": "working"} while
    it runs, then {"ok", "moved_start", "moved_end", "first", "last"} or {"ok": False, "why"}."""
    rec = {k: info[k] for k in ("state", "ok", "moved_start", "moved_end", "first", "last", "why") if k in info}
    rec["at"] = round(time.time(), 1)

    def edit(bundle, _id=clip_id):
        cur = next((c for c in bundle["clips"] if c.get("id") == _id), None)
        if cur is None:
            raise YoutubeError("That clip is no longer in the list.")
        cur["sentences"] = rec
        return dict(cur)
    return _yt_mutate(project, edit)


def yt_set_audio(project: "Project", clip_id: str, mode: str) -> dict:
    if mode not in YT_AUDIO_MODES:
        raise YoutubeError("Audio must be mute (keep narration), clip audio only, or mix.")

    def edit(bundle, _id=clip_id, _mode=mode):
        cur = next((c for c in bundle["clips"] if c.get("id") == _id), None)
        if cur is None:
            raise YoutubeError("That clip is no longer in the list.")
        if _mode != "mute" and not cur.get("has_audio", True):
            raise YoutubeError("This clip has no audio track, so it stays muted under the narration.")
        cur["audio"] = _mode
        return cur
    return _yt_mutate(project, edit)


def yt_set_place(project: "Project", clip_id: str, place: str) -> dict:
    """One of YT_PLACES: framed (a half, a tall half, a small side window, the middle), full screen or on a device."""
    if place not in YT_PLACES:
        raise YoutubeError("Place the clip in a spot (upper, middle or lower left or right, a half, tall on the left "
                           "or right, full screen), large or medium in the middle, in a computer or in a laptop.")

    def edit(bundle, _id=clip_id, _place=place):
        cur = next((c for c in bundle["clips"] if c.get("id") == _id), None)
        if cur is None:
            raise YoutubeError("That clip is no longer in the list.")
        cur["place"] = _place
        return cur
    return _yt_mutate(project, edit)


# 🎞️ How a clip in a framed spot is framed (user, 2026-12-15: "different positions to put images, videos,
# presenters such as an angled square, different frames"). "" is the deck's own ring.
#   tilt: a white-edged frame set at an angle (the footage is turned with it, in the preview and in renders);
#   polaroid: an instant photo's white edge, deep under the picture;  glow: an edge of light;  bare: no edge.
CLIP_FRAMES = ("tilt", "polaroid", "glow", "bare")
CLIP_FRAME_LABELS = {"": "Plain", "tilt": "Angled", "polaroid": "Polaroid", "glow": "Glow", "bare": "No frame"}
CLIP_TILT_DEG = 4.0


def yt_set_frame(project: "Project", clip_id: str, frame: str) -> dict:
    if frame and frame not in CLIP_FRAMES:
        raise YoutubeError("Pick one of the frames for the clip.")

    def edit(bundle, _id=clip_id, _frame=frame):
        cur = next((c for c in bundle["clips"] if c.get("id") == _id), None)
        if cur is None:
            raise YoutubeError("That clip is no longer in the list.")
        if _frame:
            cur["frame"] = _frame
        else:
            cur.pop("frame", None)
        return cur
    return _yt_mutate(project, edit)


def clip_frame(c: dict, place: str, pane, radius) -> dict:
    """{"frame", "tilt"} for a clip in a framed pane ({} for the deck's own ring, a clip that runs to the frame's
    edges, one on a device, in a demo window or on the movie screen). tilt: degrees, clockwise, away from the
    frame's nearer side."""
    frame = (c or {}).get("frame") or ""
    if (frame not in CLIP_FRAMES or not pane or not (float(radius or 0) > 0) or place in PIP_DEVICES
            or place in ("mockup", "full") or place in SCREEN_SPOTS):
        return {}
    out = {"frame": frame}
    if frame == "tilt":
        out["tilt"] = -CLIP_TILT_DEG if float(pane[0]) + float(pane[2]) / 2 < STAGE_W / 2 else CLIP_TILT_DEG
    return out


def yt_set_zoom(project: "Project", clip_id: str, zoom=None, focus=None) -> dict:
    """Zoom into the clip inside its spot, or out of it. The spot box does not change.

    `zoom` 1 (or "off") is the whole frame; above 1 goes in, below 1 (to ZOOM_MIN)
    shows the picture smaller in its spot. `focus` is [x, y] in 0–1, the
    point that stays put; omitted, it stays whatever was saved (center if
    the clip never had one). A clip with neither key still renders as off.
    """
    if zoom is None and focus is None:
        raise YoutubeError("Set a zoom level or a focus point.")
    z = None if zoom is None else _parse_zoom(zoom)
    f = None if focus is None else [round(v, 4) for v in clip_focus({"focus": focus})]

    def edit(bundle, _id=clip_id, _z=z, _f=f):
        cur = next((c for c in bundle["clips"] if c.get("id") == _id), None)
        if cur is None:
            raise YoutubeError("That clip is no longer in the list.")
        if _z is not None:
            cur["zoom"] = _z
        if _f is not None:
            cur["focus"] = _f
        return cur
    return _yt_mutate(project, edit)


# ---------------------------------------------------------------------------
# Photos for a slide's photo spots
# ---------------------------------------------------------------------------
# Claude leaves a framed photo spot (class photo-spot) where a photo would
# help. The user uploads one from the slide's row: it fills the spot (cropped
# to its shape, never squashed) and slowly comes into focus and pushes in.
PHOTO_EXTS = (".jpg", ".jpeg", ".png", ".webp")
PHOTO_MAX_SIDE = 2200          # enough for a spot at 4K; keeps the page light
PHOTO_MAX_BYTES = 40 * 1024 * 1024


class PhotoError(ValueError):
    pass


def photo_key(slide_id: str, index: int) -> str:
    return f"{slide_id}:{int(index)}"


def save_photo(project: "Project", slide_id: str, index: int, upload, filename: str) -> dict:
    """Store an uploaded photo for photo spot `index` on `slide_id`: turned
    upright, scaled to at most PHOTO_MAX_SIDE, saved as JPEG in working/media.
    `upload` is a file upload (with .read) or a path."""
    slide_id = re.sub(r"[^A-Za-z0-9_-]", "", str(slide_id or ""))[:40]
    if not slide_id:
        raise PhotoError("Pick a slide first.")
    try:
        index = int(index)
    except (TypeError, ValueError):
        index = 0
    if not 0 <= index < 12:
        raise PhotoError("That slide has no such photo spot.")
    ext = Path(filename or "").suffix.lower()
    if ext not in PHOTO_EXTS:
        raise PhotoError("Choose a JPEG, PNG or WebP photo.")
    raw = Path(upload).read_bytes() if isinstance(upload, (str, Path)) else upload.read()
    if not raw:
        raise PhotoError("That file is empty.")
    if len(raw) > PHOTO_MAX_BYTES:
        raise PhotoError("That photo is over 40 MB.")
    from PIL import Image, ImageOps
    try:
        im = Image.open(io.BytesIO(raw))
        im = ImageOps.exif_transpose(im)
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            back = Image.new("RGB", im.size, (13, 17, 23))
            back.paste(im, mask=im.split()[-1])
            im = back
        im = im.convert("RGB")
    except Exception as e:
        raise PhotoError("That file is not a photo this app can read.") from e
    im.thumbnail((PHOTO_MAX_SIDE, PHOTO_MAX_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=86, optimize=True, progressive=True)
    data = buf.getvalue()
    digest = hashlib.sha1(data).hexdigest()[:10]
    rel = f"working/media/photo_{slide_id}_{index}_{digest}.jpg"
    out = project.dir / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    rec = {"file": rel, "name": Path(filename).name[:120], "w": im.width, "h": im.height, "updated": time.time()}
    key = photo_key(slide_id, index)
    with project.lock:
        photos = dict(project.data.get("photos") or {})
        old = (photos.get(key) or {}).get("file")
        photos[key] = rec
        project.data["photos"] = photos
        project.save()
    if old and old != rel and old.startswith("working/media/photo_"):
        _discard(project, project.dir / old)
    return rec


def remove_photo(project: "Project", slide_id: str, index: int) -> None:
    key = photo_key(slide_id, index)
    with project.lock:
        photos = dict(project.data.get("photos") or {})
        rec = photos.pop(key, None)
        project.data["photos"] = photos
        project.save()
    old = (rec or {}).get("file") or ""
    if old.startswith("working/media/photo_"):
        _discard(project, project.dir / old)


_PHOTO_URIS: dict = {}


def photo_payloads(project: "Project") -> dict:
    """{slide id: {spot index: data URI}} for the page (its policy allows
    only embedded images). Encoded once per file."""
    out: dict = {}
    for key, rec in (project.data.get("photos") or {}).items():
        sid, _, idx = str(key).rpartition(":")
        path = project.dir / str((rec or {}).get("file") or "")
        if not sid or not path.is_file():
            continue
        stamp = (str(path), path.stat().st_mtime)
        uri = _PHOTO_URIS.get(stamp)
        if uri is None:
            uri = "data:image/jpeg;base64," + base64.b64encode(path.read_bytes()).decode("ascii")
            _PHOTO_URIS[stamp] = uri
        out.setdefault(sid, {})[idx] = uri
    for sid, rec in pictures_of(project.data).items():
        uri = picture_uri(project, rec)
        if uri:
            out.setdefault(sid, {})["pic"] = uri
    return out


# A picture the user adds to any slide: a screenshot of a post, a chart, a
# photo. Claude re-lays out the slide around it (fit_picture): one spot shaped
# like the picture (class pic-spot, data-pic) and the slide's other parts
# around it. The page shows the picture whole and sharp: never cropped or
# blurred (a photo spot crops and focuses in; this does not). A PNG stays PNG
# so the text in a screenshot stays crisp.
PICTURE_MAX_SIDE = 2400
PICTURE_SPOT_MAX = (1120, 860)      # the largest spot Claude is told to draw, in slide px


def pictures_of(data: Optional[dict]) -> dict:
    """{slide id: record} of the pictures the user added."""
    raw = (data or {}).get("pictures") if isinstance(data, dict) else None
    return {str(k): dict(v) for k, v in raw.items() if isinstance(v, dict) and v.get("file")} \
        if isinstance(raw, dict) else {}


def save_picture(project: "Project", slide_id: str, upload, filename: str) -> dict:
    """Store an uploaded picture for `slide_id`, upright and at most
    PICTURE_MAX_SIDE. The slide still needs fit_picture to make room for it."""
    slide_id = re.sub(r"[^A-Za-z0-9_-]", "", str(slide_id or ""))[:40]
    if not slide_id:
        raise PhotoError("Pick a slide first.")
    ext = Path(filename or "").suffix.lower()
    if ext not in PHOTO_EXTS:
        raise PhotoError("Choose a JPEG, PNG or WebP picture.")
    raw = Path(upload).read_bytes() if isinstance(upload, (str, Path)) else upload.read()
    if not raw:
        raise PhotoError("That file is empty.")
    if len(raw) > PHOTO_MAX_BYTES:
        raise PhotoError("That picture is over 40 MB.")
    from PIL import Image, ImageOps
    try:
        im = ImageOps.exif_transpose(Image.open(io.BytesIO(raw)))
        keep_png = ext == ".png"
        if keep_png:
            im = im.convert("RGBA" if im.mode in ("RGBA", "LA", "P") else "RGB")
        else:
            if im.mode in ("RGBA", "LA", "P"):
                im = im.convert("RGBA")
                back = Image.new("RGB", im.size, (255, 255, 255))
                back.paste(im, mask=im.split()[-1])
                im = back
            im = im.convert("RGB")
    except Exception as e:
        raise PhotoError("That file is not a picture this app can read.") from e
    im.thumbnail((PICTURE_MAX_SIDE, PICTURE_MAX_SIDE), Image.LANCZOS)
    buf = io.BytesIO()
    if keep_png:
        im.save(buf, "PNG", optimize=True)
    else:
        im.save(buf, "JPEG", quality=90, optimize=True, progressive=True)
    data = buf.getvalue()
    rel = f"working/media/pic_{slide_id}_{hashlib.sha1(data).hexdigest()[:10]}.{'png' if keep_png else 'jpg'}"
    out = project.dir / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(data)
    rec = {"file": rel, "name": Path(filename).name[:120], "w": im.width, "h": im.height,
           "updated": time.time(), "fit": "pending"}
    with project.lock:
        pics = dict(project.data.get("pictures") or {})
        old = (pics.get(slide_id) or {}).get("file")
        pics[slide_id] = rec
        project.data["pictures"] = pics
        project.save()
    if old and old != rel and old.startswith("working/media/pic_"):
        _discard(project, project.dir / old)
    return rec


# 🖼️ How a picture in a spot is framed (user, 2026-12-15: "different positions to put images, videos, presenters
# such as an angled square, different frames"). "" is the deck's own frame (a thin ring, round corners).
#   tilt: a white-edged square set at an angle;  polaroid: an instant photo, a little askew;
#   taped: a white edge, taped on at its top corners;  glow: an edge of light in the accent colour;
#   bare: no edge, a soft shadow;  circle: a round cut, with a white ring.
PICTURE_FRAMES = ("tilt", "polaroid", "taped", "glow", "bare", "circle")
PICTURE_FRAME_LABELS = {"": "Plain", "tilt": "Angled", "polaroid": "Polaroid", "taped": "Taped on", "glow": "Glow",
                        "bare": "No frame", "circle": "Circle"}


def set_picture_frame(project: "Project", slide_id: str, frame: str) -> None:
    """The frame of a slide's picture in its spot: one of PICTURE_FRAMES, or "" for the deck's own."""
    if frame and frame not in PICTURE_FRAMES:
        raise PhotoError("Pick one of the frames for the picture.")
    with project.lock:
        pics = dict(project.data.get("pictures") or {})
        if slide_id not in pics:
            raise PhotoError("Add a picture to that slide first.")
        rec = dict(pics[slide_id])
        if frame:
            rec["frame"] = frame
        else:
            rec.pop("frame", None)
        pics[slide_id] = rec
        project.data["pictures"] = pics
        project.save()


def set_picture_fit(project: "Project", slide_id: str, **fields) -> None:
    with project.lock:
        pics = dict(project.data.get("pictures") or {})
        if slide_id in pics:
            pics[slide_id] = {**pics[slide_id], **fields}
            project.data["pictures"] = pics
            project.save()


def remove_picture(project: "Project", slide_id: str) -> None:
    """Take the picture off. The slide keeps its layout; the spot shows empty."""
    with project.lock:
        pics = dict(project.data.get("pictures") or {})
        rec = pics.pop(slide_id, None)
        project.data["pictures"] = pics
        project.save()
    old = (rec or {}).get("file") or ""
    if old.startswith("working/media/pic_"):
        _discard(project, project.dir / old)


def picture_uri(project: "Project", rec: dict) -> str:
    path = project.dir / str((rec or {}).get("file") or "")
    if not path.is_file():
        return ""
    stamp = (str(path), path.stat().st_mtime)
    uri = _PHOTO_URIS.get(stamp)
    if uri is None:
        mime = "image/png" if path.suffix.lower() == ".png" else "image/jpeg"
        uri = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
        _PHOTO_URIS[stamp] = uri
    return uri


def picture_spot_size(w: int, h: int) -> "tuple[int, int]":
    """The spot Claude draws for a w x h picture: its shape, as large as fits PICTURE_SPOT_MAX."""
    w, h = max(1, int(w or 1)), max(1, int(h or 1))
    k = min(PICTURE_SPOT_MAX[0] / w, PICTURE_SPOT_MAX[1] / h)
    return max(120, int(round(w * k))), max(120, int(round(h * k)))


def _picture_block(project: "Project", rec: dict) -> dict:
    """The picture for Claude to see, at most 1568 px on its long side."""
    from PIL import Image
    im = Image.open(project.dir / rec["file"])
    im.thumbnail((1568, 1568), Image.LANCZOS)
    buf = io.BytesIO()
    if im.mode == "RGBA":
        im.save(buf, "PNG")
        mime = "image/png"
    else:
        im.convert("RGB").save(buf, "JPEG", quality=88)
        mime = "image/jpeg"
    return {"type": "image", "source": {"type": "base64", "media_type": mime,
                                        "data": base64.b64encode(buf.getvalue()).decode("ascii")}}


def add_own_video(project: "Project", upload, filename: str) -> dict:
    """Your own recording (a demo) as a clip source, like a downloaded YouTube
    video: saved in working/media and read with ffprobe. `upload` is a file
    upload (with .save) or a path to copy."""
    name = Path(filename or "").name
    ext = Path(name).suffix.lower()
    if ext not in OWN_VIDEO_EXTS:
        raise YoutubeError("Choose a video file: MP4, MOV, M4V, WebM, MKV or AVI.")
    vid = "up_" + uuid.uuid4().hex[:8]
    rel = f"working/media/{vid}{ext}"
    dest = project.dir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    try:
        if hasattr(upload, "save"):
            upload.save(str(tmp))
        else:
            shutil.copyfile(upload, tmp)
        info = probe_video(tmp)
        if not info or not info.get("seconds") or not info.get("w"):
            raise YoutubeError(f"Can't read {name} as a video.")
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)
    rec = {"id": vid, "url": "", "title": name[:120], "youtube_id": "", "file": rel,
           "seconds": round(float(info["seconds"]), 3), "width": int(info["w"]), "height": int(info["h"]),
           "has_audio": bool(info.get("audio")), "status": "ready", "error": "", "progress": 1,
           "message": "Ready", "source": "upload", "created": time.time()}

    def add(bundle, _rec=rec):
        bundle["videos"].append(_rec)
        return _rec
    return _yt_mutate(project, add)


def yt_assign(project: "Project", clip_id: str, slide: str, *, known: Optional[set] = None) -> dict:
    """Put the clip on one slide. Another clip already on that slide is unassigned."""
    slide = (slide or "").strip()
    if slide and (known is None or slide not in known):
        raise YoutubeError("That slide is not in this version." if known else "Build the slides before assigning a clip.")

    def edit(bundle, _id=clip_id, _slide=slide):
        cur = next((c for c in bundle["clips"] if c.get("id") == _id), None)
        if cur is None:
            raise YoutubeError("That clip is no longer in the list.")
        if _slide:
            bundle["clips"] = [c for c in bundle["clips"]
                               if not (c.get("id") != _id and c.get("slide") == _slide
                                       and c.get("status") in ("placeholder", CLIP_NONE))]
            cur = next((c for c in bundle["clips"] if c.get("id") == _id), None)
            if cur is None:
                raise YoutubeError("That clip is no longer in the list.")
            for other in bundle["clips"]:
                if other.get("id") != _id and other.get("slide") == _slide:
                    other["slide"] = ""
        cur["slide"] = _slide
        return cur
    return _yt_mutate(project, edit)


def yt_no_clip(project: "Project", slide: str, on: bool = True, *, known: Optional[set] = None) -> None:
    """"No clip" on a slide. Takes any clip off it and drops the script's video
    cue there, and remembers the choice so the cue is not added back. With
    on=False the choice is undone and the cue comes back on the next refresh."""
    slide = (slide or "").strip()
    if not slide or (known is not None and slide not in known):
        raise YoutubeError("That slide is not in this version." if known else "Build the slides before picking No clip.")

    def edit(bundle, _slide=slide, _on=bool(on)):
        mine = [c for c in bundle["clips"] if c.get("slide") == _slide]
        note = next((c.get("note") or "" for c in mine if c.get("status") in ("placeholder", CLIP_NONE)), "")
        bundle["clips"] = [c for c in bundle["clips"]
                           if not (c.get("slide") == _slide and c.get("status") in ("placeholder", CLIP_NONE))]
        if not _on:
            return
        for c in bundle["clips"]:
            if c.get("slide") == _slide:
                c["slide"] = ""
        bundle["clips"].append({"id": "yc_" + uuid.uuid4().hex[:8], "video": "", "label": "No clip",
                                "note": note, "start": 0, "end": 0, "file": "", "seconds": 0,
                                "width": 0, "height": 0, "has_audio": False, "audio": "mute",
                                "slide": _slide, "status": CLIP_NONE, "error": "", "source": "user",
                                "created": time.time()})
    _yt_mutate(project, edit)


def no_clip_ids(data: Optional[dict]) -> set:
    """Slides the user set to No clip."""
    return {c["slide"] for c in load_youtube(data)["clips"] if c.get("status") == CLIP_NONE and c.get("slide")}


def _discard(project, path: Path) -> None:
    """Remove one of the project's files so that ↶ Undo can bring it back (Project.discard)."""
    if hasattr(project, "discard"):
        project.discard(path)
    else:
        Path(path).unlink(missing_ok=True)


def _unlink_rel(project: "Project", rel: str) -> None:
    if not rel or ".." in Path(rel).parts:
        return
    path = project.dir / rel
    try:
        if path.is_file() and (project.dir / "working").resolve() in path.resolve().parents:
            _discard(project, path)                      # (kept for the step's undo)
            path.with_name(path.name + ".fit.json").unlink(missing_ok=True)      # clip_auto_fit's note
    except OSError:
        pass


def yt_delete_clip(project: "Project", clip_id: str) -> None:
    removed = {}

    def edit(bundle, _id=clip_id):
        keep = []
        for c in bundle["clips"]:
            if c.get("id") == _id:
                removed["file"] = c.get("file") or ""
            else:
                keep.append(c)
        if "file" not in removed:
            raise YoutubeError("That clip is no longer in the list.")
        bundle["clips"] = keep
    _yt_mutate(project, edit)
    _unlink_rel(project, removed.get("file") or "")


def yt_delete_video(project: "Project", video_id: str) -> None:
    removed: list = []

    def edit(bundle, _id=video_id):
        video = next((v for v in bundle["videos"] if v.get("id") == _id), None)
        if video is None:
            raise YoutubeError("That video is no longer in the list.")
        removed.append(video.get("file") or "")
        bundle["videos"] = [v for v in bundle["videos"] if v.get("id") != _id]
        kept = []
        for c in bundle["clips"]:
            if c.get("video") == _id:
                removed.append(c.get("file") or "")
            else:
                kept.append(c)
        bundle["clips"] = kept
    _yt_mutate(project, edit)
    for rel in removed:
        _unlink_rel(project, rel)


def yt_public(project: "Project") -> dict:
    """What the dialog shows. Paths stay relative to the project folder."""
    bundle = load_youtube(project.data)
    videos, clips = [], []
    for v in bundle["videos"]:
        rel = v.get("file") or ""
        videos.append({"id": v.get("id"), "url": v.get("url") or "", "title": v.get("title") or "",
                       "youtube_id": v.get("youtube_id") or "", "seconds": v.get("seconds") or 0,
                       "width": v.get("width") or 0, "height": v.get("height") or 0,
                       "has_audio": bool(v.get("has_audio", True)), "status": v.get("status") or "",
                       "error": v.get("error") or "", "progress": v.get("progress") or 0,
                       "message": v.get("message") or "", "file": rel, "source": v.get("source") or "youtube",
                       # An interview moment: the stretch of the interview downloaded ([start, end]).
                       "section": v.get("section") if isinstance(v.get("section"), list) else None,
                       "widened": v.get("widened") or 0,
                       # ... and the moment itself: [YouTube id, start, end] (its card in the finder says it is cut).
                       "moment": v.get("moment") if isinstance(v.get("moment"), list) else None,
                       "note": v.get("note") or "",
                       # An interview moment on its way into the video (downloaded, being cut and placed): the
                       # page follows it until it is in. The clock is for an app that stopped mid-way.
                       "placing": 0 < time.time() - float(v.get("placing") or 0) < 900,
                       "ready": bool(rel) and (project.dir / rel).is_file() and v.get("status") == "ready"})
    for c in bundle["clips"]:
        rel = c.get("file") or ""
        clips.append({"id": c.get("id"), "video": c.get("video") or "", "label": c.get("label") or "",
                      "start": c.get("start") or 0, "end": c.get("end") or 0, "seconds": c.get("seconds") or 0,
                      "audio": c.get("audio") or YT_AUDIO_DEFAULT, "place": clip_place(c), "slide": c.get("slide") or "",
                      "volume_db": clip_volume(c), "zoom": clip_zoom_level(c), "focus": list(clip_focus(c)),
                      "has_audio": bool(c.get("has_audio", True)), "status": c.get("status") or "",
                      "error": c.get("error") or "", "file": rel, "note": c.get("note") or "",
                      "source": c.get("source") or "",
                      # Where it plays on its slide (📐 Arrange draws it): [x, y, w, h], or None (full screen, a device).
                      "pane": clip_pane(clip_place(c), c.get("width") or 1920, c.get("height") or 1080),
                      "fill": clip_fills(clip_place(c)),
                      # Highlighted passages of a recorded page: it plays a copy made for its spot, so a new zoom
                      # loads the preview again (the 🔍 slider moves any other clip in the preview live).
                      "passages": len(clip_reads_of(c)),
                      # ✂️ What the whole-sentences pass found (None: not checked yet).
                      "sentences": c.get("sentences") or None,
                      "ready": bool(rel) and (project.dir / rel).is_file() and c.get("status") == "ready"})
    return {"videos": videos, "clips": clips, "timing": CLIP_TIMING_NOTE}


def demo_note(spoken: str) -> str:
    """A short note when this narration is asking for a screen recording."""
    text = re.sub(r"\s+", " ", spoken or "").strip()
    if not text or not _DEMO_HINT.search(text):
        return ""
    return text[:180]


# A production note the script writers put before the paragraph where a real
# video clip or screen demo should play. Inside [PRODUCTION BEGIN] ... [PRODUCTION END],
# so it is never spoken.
_VIDEO_CUE_RE = re.compile(
    r"^[ \t]*\[(?:VIDEO CLIP|VIDEO|DEMO|SCREEN DEMO|DEMO VIDEO|SCREEN RECORDING)[ \t]*/[ \t]*RESOLVE\][ \t]*:?[ \t]*(.*)$",
    re.I | re.M)
_CUE_STOP_RE = re.compile(r"^(?:={3,}|_{3,}|-{3,}\s*$)")
_CUE_SKIP_RE = re.compile(r"^(?:#{1,6}\s|\*{0,2}\s*Heading\s*:|\*{0,2}\s*Chapter\s+\d|FINAL HOOK\s*:)", re.I)
_CUE_CACHE: dict = {}


def script_video_cues(script: str) -> list:
    """Each [VIDEO CLIP / RESOLVE] note with the first spoken words after its
    production block: where the clip should start."""
    text = (script or "").replace("\r\n", "\n")
    out = []
    for m in _VIDEO_CUE_RE.finditer(text):
        note = re.sub(r"\s+", " ", m.group(1)).strip()
        end = text.find("[PRODUCTION END]", m.end())
        if not note or end < 0:
            continue
        rest = re.sub(r"\[PRODUCTION BEGIN\].*?\[PRODUCTION END\]", "\n", text[end + len("[PRODUCTION END]"):], flags=re.S)
        spoken: list = []
        for line in rest.split("\n"):
            line = line.strip()
            if _CUE_STOP_RE.match(line) or (spoken and _CUE_SKIP_RE.match(line)):
                break
            if not line or _CUE_SKIP_RE.match(line):
                continue
            line = re.sub(r"^\**\s*Host\s*:\s*\**", "", line, flags=re.I).strip()
            if line:
                spoken.extend(line.split())
            if len(spoken) >= 8:
                break
        if spoken:
            out.append({"note": note[:180], "after": " ".join(spoken[:8])})
    return out


def _narr_span(slide: dict) -> tuple:
    """(start, end) of a slide's words on the narration clock; a slide with no words of the narration
    (an added slide, a video) has an empty span."""
    s = slide or {}
    if s.get("w0") is not None and s.get("narr_t1") is not None:
        return float(s.get("w0") or 0), float(s.get("narr_t1") or 0)
    if s.get("insert") or str(s.get("id") or "").startswith("vi_"):
        return 0.0, 0.0
    return float(s.get("t0") or 0), float(s.get("t1") or 0)


def narr_window(slide: dict, clock: Optional[dict]) -> tuple:
    """(start, end) of a slide's window on the narration's OWN clock. A compiled slide's t0 / t1 are on the
    clock of the finished video, which the intro and every video slide push later; the narration's words
    (Timeline) are not moved. Reading one with the other gives the words of a scene a minute away (found
    2026-12-27: the clip finder and Revise with Claude were handed those, so a clip was suggested for a
    scene that says something else)."""
    s = slide or {}
    t0, clock = float(s.get("t0") or 0), clock or {}
    gaps = clock.get("gaps")
    # (a scene right after a video slide comes up a moment before that gap ends: next0)
    lag = narr_lag(clock, t0) if gaps is None else sum(
        float(g.get("dur") or 0) for g in gaps if t0 >= float(g.get("next0", g.get("wall1")) or 0) - 1e-3)
    return round(max(0.0, t0 - lag), 3), round(slide_narr_end(s, clock), 3)


def spoken_of(timeline: "Timeline", slide: dict, clock: Optional[dict]) -> str:
    """All the narration says on a compiled slide ("spoken" in its meta is the same, cut at 500 characters)."""
    s = slide or {}
    said = str(s.get("spoken") or "")
    if s.get("insert") or (said and len(said) < 500):
        return said
    return timeline.window_text(*narr_window(s, clock)) or said


def video_after(project: "Project") -> set:
    """Slides with a video slide added right after them: the video the script asked for is there."""
    return {str(i.get("after") or "") for i in (getattr(project, "data", None) or {}).get("inserts") or []
            if isinstance(i, dict) and i.get("kind") == "video"}


def video_cue_slides(project: "Project", slides: list) -> dict:
    """{slide id: note} for the script's video cues, found by the spoken words
    after each cue in the timed narration. Cached per script and slide set."""
    try:
        script = project.read("script.txt") or ""
    except Exception:
        return {}
    cues = script_video_cues(script)
    if not cues or not slides:
        return {}
    key = (str(project.dir), hash(script), tuple((s.get("id"), round(float(s.get("t0") or 0), 2)) for s in slides))
    if key in _CUE_CACHE:
        return _CUE_CACHE[key]
    tl = project.timeline()
    out, floor = {}, 0.0
    for c in cues:
        words = c["after"].split()
        hit = tl.find(" ".join(words), floor) or tl.find(" ".join(words[:5]), floor) or tl.find(" ".join(words), 0.0)
        if not hit:
            continue
        t = float(hit[0])
        floor = max(floor, t)
        # The hit is on the NARRATION clock. A slide's t0/t1 are on the video's clock, which runs ahead of
        # it by every added slide and video before that slide (user, 2026-12-24: the "Demo video" frame of
        # the Full Self-Driving note sat on the ride cost slide, 30 scenes early, and moved again each time
        # posts were added). So a slide is found by its own narration span.
        sid = next((s.get("id") for s in slides
                    if _narr_span(s)[0] - 0.3 <= t < _narr_span(s)[1]), None)
        if sid and sid not in out:
            out[sid] = c["note"]
    if len(_CUE_CACHE) > 64:
        _CUE_CACHE.clear()
    _CUE_CACHE[key] = out
    return out


def never_a_demo(slide: Optional[dict]) -> bool:
    """A slide that is itself a video (an added video slide, the intro, the end) or a slide the
    user added never asks for a demo recording (user, 2026-12-03: a "Demo video" placeholder sat
    behind a video added after a scene)."""
    s = slide or {}
    return s.get("kind") in ("video", "intro", "end", "credibility") or bool(s.get("new_slide")) \
        or str(s.get("id") or "").startswith("vi_")


def demo_payloads(compiled: dict, clips: list, mode: str) -> list:
    """Placeholder frames for the preview. The final render gets none, so an
    empty slot falls back to the slide itself."""
    if mode != "preview":
        return []
    filled = {c.get("slide") for c in clips or []
              if c.get("status") in ("ready", CLIP_NONE) and c.get("slide")}   # No clip: no frame either
    out = []
    for s in (compiled or {}).get("slides") or []:
        sid = s.get("id") or ""
        if not sid or sid in filled or never_a_demo(s):
            continue
        ph = next((c for c in clips or [] if c.get("slide") == sid and c.get("status") == "placeholder"), None)
        note = ((ph or {}).get("note") or s.get("demo") or demo_note(s.get("spoken") or "")).strip()
        if not note and not ph:
            continue
        out.append({"slide": sid, "t0": float(s.get("t0") or 0), "t1": float(s.get("t1") or 0),
                    "label": "Demo video", "note": note[:180]})
    return out


def sync_demo_placeholders(project: "Project", slides: list) -> int:
    """One empty Demo video clip per slide that asks for a recording.

    A slide that already has any clip keeps it. Returns how many were added.
    """
    bundle = load_youtube(project.data)
    taken = {c.get("slide") for c in bundle["clips"] if c.get("slide")}
    try:
        cues = video_cue_slides(project, slides)
    except Exception:
        cues = None
    new = []
    has_video = video_after(project)
    # An empty Demo video left on a video slide by an older version goes. So does one on a slide that
    # asks for no recording now (the script's note was matched to another slide before), and one on a
    # slide whose video is already there as a video slide right after it.
    stale = {s.get("id") for s in slides or [] if never_a_demo(s) or s.get("id") in has_video}
    if cues is not None:
        stale |= {s.get("id") for s in slides or []
                  if not ((s.get("demo") or "").strip() or cues.get(s.get("id") or "", "")
                          or demo_note(s.get("spoken") or ""))}
    cues = cues or {}
    drop = [c.get("id") for c in bundle["clips"]
            if c.get("status") == "placeholder" and c.get("source") == "demo" and c.get("slide") in stale]
    if drop:
        def clean(bundle, _drop=set(drop)):
            bundle["clips"] = [c for c in bundle["clips"] if c.get("id") not in _drop]
        _yt_mutate(project, clean)
    for s in slides or []:
        sid = s.get("id") or ""
        note = (s.get("demo") or "").strip() or cues.get(sid, "") or demo_note(s.get("spoken") or "")
        if not sid or not note or sid in taken or never_a_demo(s) or sid in has_video:
            continue
        new.append({"id": "yc_" + uuid.uuid4().hex[:8], "video": "", "label": "Demo video",
                    "note": note[:180], "start": 0, "end": 0, "file": "", "seconds": 0,
                    "width": 0, "height": 0, "has_audio": False, "audio": "mute",
                    "slide": sid, "status": "placeholder", "error": "", "source": "demo",
                    "created": time.time()})
        taken.add(sid)
    if not new:
        return 0

    def edit(bundle, _new=new):
        have = {c.get("slide") for c in bundle["clips"] if c.get("slide")}
        for rec in _new:
            if rec["slide"] not in have:
                bundle["clips"].append(rec)
                have.add(rec["slide"])
    _yt_mutate(project, edit)
    return len(new)


def yt_add_upload(project: "Project", src: Path, *, label: str = "", start: float = 0.0,
                  end: Optional[float] = None, probe=None, run=None) -> dict:
    """Save a local screen recording as a clip. `probe` and `run` stand in for
    ffprobe and ffmpeg in tests. Audio defaults to mute so narration continues."""
    src = Path(src)
    if src.suffix.lower() not in UPLOAD_EXTS:
        raise YoutubeError("Upload an mp4, mov, webm or m4v screen recording.")
    if not src.is_file():
        raise YoutubeError("That file is missing.")
    info = (probe or probe_video)(src) or {}
    dur = float(info.get("seconds") or 0)
    if dur <= 0:
        raise YoutubeError("Could not read that video.")
    start = max(0.0, float(start or 0))
    stop = dur if end is None else min(dur, float(end))
    if stop - start < 0.2:
        raise YoutubeError("The trim has to be at least 0.2 seconds and inside the video.")
    vid = "up_" + uuid.uuid4().hex[:8]
    vrel = f"working/media/{vid}{src.suffix.lower()}"
    full = project.dir / vrel
    full.parent.mkdir(parents=True, exist_ok=True)
    if full.resolve() != src.resolve():
        shutil.copyfile(src, full)
    cid = "yc_" + uuid.uuid4().hex[:8]
    crel = f"working/media/{cid}.mp4"
    dest = project.dir / crel
    cmd = cut_clip_cmd(full, dest, start, stop, audio=bool(info.get("audio", True)))
    if run is not None:
        run(cmd)
    else:
        _cut_range(full, dest, start, stop)
    width, height = int(info.get("w") or info.get("width") or 0), int(info.get("h") or info.get("height") or 0)
    has_audio = bool(info.get("audio", True))
    video = {"id": vid, "url": "", "title": _clip_label(label) or src.name, "youtube_id": "",
             "seconds": round(dur, 3), "width": width, "height": height, "has_audio": has_audio,
             "status": "ready", "error": "", "progress": 1, "message": "", "file": vrel,
             "source": "upload", "created": time.time()}
    clip = {"id": cid, "video": vid, "label": _clip_label(label) or src.stem[:40],
            "note": "", "start": round(start, 3), "end": round(stop, 3), "file": crel,
            "seconds": round(stop - start, 3), "width": width, "height": height,
            "has_audio": has_audio, "audio": "mute", "slide": "", "status": "ready",
            "error": "", "source": "upload", "created": time.time()}

    def add(bundle, _v=video, _c=clip):
        bundle["videos"].append(_v)
        bundle["clips"].append(_c)
        return _c
    return _yt_mutate(project, add)


def preview_clip_payloads(project: "Project", compiled: dict, url_of: Callable[[str], str]) -> list:
    """Assigned, ready clips with the slide window they play in."""
    slides = {m["id"]: m for m in (compiled or {}).get("slides") or []}
    out = []
    for c in load_youtube(project.data)["clips"] + _insert_clip_records(project) + _tile_clip_records(project, compiled):
        sid = c.get("slide") or ""
        meta = slides.get(sid)
        rel = c.get("file") or ""
        if not meta or c.get("status") != "ready" or not rel or not (project.dir / rel).is_file():
            continue
        place = clip_place(c)
        pane = clip_pane(place, c.get("width") or 1920, c.get("height") or 1080)
        # A demo recording plays inside the illustrated window, so the label
        # and the rest of the slide stay on screen.
        if _mockup_frame(c, meta):
            import explainer_mockup as _xm
            place, pane = "mockup", list(_xm.SCREEN)
        if c.get("box"):                # ✂️ a board's footage cut-out: it plays in the cut-out's own box
            place, pane = "tile", list(c["box"])
        # A recorded page with a highlighted passage: the copy made for this spot (it goes in on the passage).
        follow = clip_follow(project, c, place, pane)
        if follow:
            c = {**c, "file": follow["rel"], "width": follow["w"], "height": follow["h"], "no_auto": True}
            rel = follow["rel"]
        view = clip_view(project, c, place, pane, cover=bool(follow) or bool(c.get("box")))
        if place == "mockup":
            view["radius"] = _xm.SCREEN_RADIUS
        if place == "tile":             # (the print's own square corners, as the render lays it: the preview rounded them)
            view["radius"] = int(c.get("radius") or 0)
            view["bg"] = "transparent"  # (while the clip loads, its first picture shows through: explainer_edit.still_parts)
        end_fade = clip_end_fade(c, meta, place, bool(follow))
        # cid: the clip (a video slide's entry has the slide's id); follow: this is the copy made for the spot,
        # so a new zoom needs a new copy and the page loads again (the 🔍 Zoom slider moves the others live).
        out.append({"id": c["id"], "cid": c.get("cid") or c["id"], "follow": bool(follow),
                    "slide": sid, "label": c.get("label") or "", "src": url_of(rel),
                    "audio": c.get("audio") if c.get("audio") in YT_AUDIO_MODES else YT_AUDIO_DEFAULT,
                    "seconds": float(c.get("seconds") or 0),
                    "t0": round(float(meta["t0"]) + (__import__("explainer_edit").head_of(meta) if c.get("box") else 0.0), 3), "t1": meta["t1"],
                    "lead": float(meta.get("lead") or 0), "trail": float(meta.get("trail") or 0),
                    "place": place, "zoom": clip_zoom_level(c), "focus": list(clip_focus(c)),
                    "w": int(c.get("width") or 0), "h": int(c.get("height") or 0),
                    # A spot or a framed place: the pane it plays in (a small spot fits the clip's
                    # own shape; a tall or half spot and a demo window's screen are filled).
                    "pane": pane, "fill": view["fill"], "fit": view["fit"], "bg": view["bg"],
                    "radius": view["radius"],
                    **clip_frame(c, place, pane, view["radius"]),
                    **({"tilt": float(c.get("tilt") or 0)} if c.get("box") else {}),
                    # It ends before its slide does: it fades out over its last moments (0: it does not).
                    "end_fade": end_fade})
    return out


def clip_end_fade(clip: dict, meta: Optional[dict], place: str = "", follow: bool = False) -> float:
    """Seconds over which a clip on a slide fades out at its own end, or 0 when it does not: it lasts to
    the end of its slide; it is a video slide or a bookend (that slide is as long as its clip or its talk
    track); it plays on a drawn screen (a demo window, a laptop, a monitor: a screen keeps its last
    picture); or it is a recorded page that ends on the passage it highlights (the viewer reads that)."""
    meta = meta or {}
    if meta.get("insert") and not meta.get("new_slide"):
        return 0.0
    if float(meta.get("lead") or 0) > 0 or float(meta.get("trail") or 0) > 0:
        return 0.0
    if follow or place in ("mockup", "tile") or place in PIP_DEVICES:      # (a board's footage stays in its frame)
        return 0.0
    secs = float((clip or {}).get("seconds") or 0)
    window = float(meta.get("t1") or 0) - float(meta.get("t0") or 0)
    if secs <= 0.2 or window - secs < CLIP_END_MIN:
        return 0.0
    return round(min(CLIP_END_FADE, secs / 2), 3)


def _mockup_frame(clip: dict, slide: Optional[dict]) -> bool:
    """This recording is drawn inside the mockup window, not across the frame."""
    try:
        import explainer_mockup as xm
    except Exception:
        return False
    return bool(slide) and xm.wants_mockup(slide, [clip])


def _mockup_cursor(project: "Project", slide: dict, start: float) -> "tuple[list, list]":
    """Cursor samples and click times on the render clock, in stage pixels."""
    import explainer_mockup as xm
    cap = xm.load_capture(project.dir)
    scene = xm.scene_for_slide(slide, cap.get("steps"), cap.get("events"), cap.get("plan"))
    keys, clicks = [], []
    t0 = float(slide.get("t0") or 0)
    for k in xm.cursor_keys(scene):
        item = {"t": round(t0 + float(k["t"]) - float(start), 3), "x": float(k["x"]), "y": float(k["y"])}
        keys.append(item)
        if k.get("click"):
            clicks.append(dict(item))
    return keys, clicks


def fit_contain(src_w: int, src_h: int, box_w: int, box_h: int) -> "tuple[int, int, int, int]":
    """Even width, height and origin that fit the source inside the box (letterboxed)."""
    src_w, src_h = max(1, int(src_w)), max(1, int(src_h))
    box_w, box_h = max(2, int(box_w) // 2 * 2), max(2, int(box_h) // 2 * 2)
    scale = min(box_w / src_w, box_h / src_h)
    sw = min(box_w, max(2, int(round(src_w * scale)) // 2 * 2))
    sh = min(box_h, max(2, int(round(src_h * scale)) // 2 * 2))
    x = (box_w - sw) // 2
    y = (box_h - sh) // 2
    return sw, sh, x - (x % 2), y - (y % 2)


def reading_focus(visible: float) -> float:
    """Where down a recorded page the window looks when only `visible` (0–1) of its height
    shows: the upper middle. With half the page showing, that is from under the site's bar
    (a title at the top of the page) to just below the middle (where a recorder stops on the
    line it talks about); zoomed in further it settles nearer the middle."""
    v = min(1.0, max(0.0, float(visible)))
    return round(0.47 - 0.135 * min(1.0, max(0.0, (v - 0.3) / 0.2)), 4)


def _clip_fill_layout(src_w: int, src_h: int, box_w: int, box_h: int, zoom: float,
                      focus: "tuple[float, float]", auto: Optional[dict]) -> dict:
    """The picture covering the box: scaled to fill it (times the user's zoom), the focus
    point at the box's middle as far as the picture's edges allow, and cropped to the box.
    `auto` (clip_auto_fit: a recorded web page) instead makes the page's text column fill
    the box's width; where the page then ends above or below, the page's own colour goes on."""
    src_w, src_h = max(1, int(src_w)), max(1, int(src_h))
    z = clip_zoom_level({"zoom": zoom})
    fx, fy = clip_focus({"focus": focus})
    cover = max(box_w / src_w, box_h / src_h)
    k = cover * z
    color, auto_on = "black", False
    col = (auto or {}).get("col") if isinstance(auto, dict) else None
    if (z == ZOOM_OFF and isinstance(col, (list, tuple)) and len(col) == 2
            and 0.0 <= float(col[0]) < float(col[1]) <= 1.0 and float(col[1]) - float(col[0]) <= AUTO_FIT_MAX_COL):
        x0, x1 = float(col[0]), float(col[1])
        # As far in as the strongest zoom by hand goes, at most (the same at every render size).
        k = min(cover * AUTO_ZOOM_MAX, box_w / max(1.0, (x1 - x0) * src_w))
        fx = (x0 + x1) / 2
        fy = reading_focus(box_h / max(1.0, k * src_h))
        color = str(auto.get("bg") or "#ffffff")
        auto_on = True
    zw = max(2, int(round(src_w * k)) // 2 * 2)
    zh = max(2, int(round(src_h * k)) // 2 * 2)
    if not auto_on and z >= ZOOM_OFF:    # rounding never leaves a sliver uncovered (zoomed out, the spot's dark shows round it)
        zw, zh = max(zw, box_w), max(zh, box_h)

    def place(size: int, room: int, f: float) -> int:
        """The picture's edge in the box: centred when it is smaller, else the focus in the middle."""
        if size <= room:
            return (room - size) // 2 // 2 * 2
        return int(round(min(0.0, max(float(room - size), room / 2 - f * size)))) // 2 * 2

    left, top = place(zw, box_w, fx), place(zh, box_h, fy)
    left, top = max(left, box_w - zw) if zw > box_w else left, max(top, box_h - zh) if zh > box_h else top
    cw, ch = min(zw, box_w), min(zh, box_h)
    cx, cy = max(0, -left), max(0, -top)
    px, py = max(0, left), max(0, top)
    return {"zoom": z, "scale": (zw, zh), "crop": (cw, ch, cx, cy) if (cw, ch) != (zw, zh) else None,
            "pad": (box_w, box_h, px, py), "color": color, "fill": True, "auto": auto_on,
            # The whole scaled picture, from the box's corner: the preview lays the video there.
            "rect": [left, top, zw, zh]}


def clip_zoom_layout(src_w: int, src_h: int, box_w: int, box_h: int, zoom: float = ZOOM_OFF,
                     focus: "tuple[float, float]" = FOCUS_CENTER, fill: bool = False,
                     auto: Optional[dict] = None) -> dict:
    """How the source is drawn into the spot box.

    zoom <= 1 (or missing) is fit_contain: scale, then pad, no crop. The
    filter is the one a clip without a zoom key has always used.

    zoom > 1 scales that contained picture by `zoom` around `focus` (0–1 on
    the picture, center by default) and crops it back to the box. The pad
    size is still the box, so the spot on the slide does not change.

    fill (a tall or half spot, a demo window's screen): the picture covers the
    box instead (_clip_fill_layout).
    """
    box_w, box_h = max(2, int(box_w) // 2 * 2), max(2, int(box_h) // 2 * 2)
    if fill:
        return _clip_fill_layout(src_w, src_h, box_w, box_h, zoom, focus, auto)
    sw, sh, x, y = fit_contain(src_w, src_h, box_w, box_h)
    z = clip_zoom_level({"zoom": zoom})
    if z < ZOOM_OFF:
        # Out: the whole picture, smaller, in the middle of its spot.
        ow, oh = max(2, int(round(sw * z)) // 2 * 2), max(2, int(round(sh * z)) // 2 * 2)
        return {"zoom": z, "scale": (ow, oh), "crop": None,
                "pad": (box_w, box_h, (box_w - ow) // 2 // 2 * 2, (box_h - oh) // 2 // 2 * 2)}
    if z <= ZOOM_OFF:
        return {"zoom": ZOOM_OFF, "scale": (sw, sh), "crop": None, "pad": (box_w, box_h, x, y)}
    fx, fy = clip_focus({"focus": focus})
    zw = max(sw, int(round(sw * z)) // 2 * 2)
    zh = max(sh, int(round(sh * z)) // 2 * 2)
    if zw <= sw and zh <= sh:
        return {"zoom": ZOOM_OFF, "scale": (sw, sh), "crop": None, "pad": (box_w, box_h, x, y)}
    # The focus point of the contained picture stays where it is in the box.
    ax, ay = x + fx * sw, y + fy * sh
    left, top = ax - fx * zw, ay - fy * zh
    vis_x0, vis_y0 = max(0.0, left), max(0.0, top)
    vis_x1, vis_y1 = min(float(box_w), left + zw), min(float(box_h), top + zh)
    cw = max(2, min(zw, box_w, int(round(vis_x1 - vis_x0)) // 2 * 2))
    ch = max(2, min(zh, box_h, int(round(vis_y1 - vis_y0)) // 2 * 2))
    cx = int(round(vis_x0 - left))
    cy = int(round(vis_y0 - top))
    cx = max(0, min(zw - cw, cx - (cx % 2)))
    cy = max(0, min(zh - ch, cy - (cy % 2)))
    px = int(round(vis_x0))
    py = int(round(vis_y0))
    px = max(0, min(box_w - cw, px - (px % 2)))
    py = max(0, min(box_h - ch, py - (py % 2)))
    return {"zoom": z, "scale": (zw, zh), "crop": (cw, ch, cx, cy), "pad": (box_w, box_h, px, py)}


def _ffmpeg_color(color: str) -> str:
    """"#rrggbb" as ffmpeg takes it in a filter graph (0xRRGGBB); black otherwise."""
    m = re.fullmatch(r"#([0-9a-fA-F]{6})", str(color or "").strip())
    return f"0x{m.group(1).upper()}" if m else "black"


def clip_fit_filter(src_w: int, src_h: int, box_w: int, box_h: int, zoom: float = ZOOM_OFF,
                    focus: "tuple[float, float]" = FOCUS_CENTER, fill: bool = False,
                    auto: Optional[dict] = None) -> str:
    """The ffmpeg scale/pad chain (and a crop, when zoomed or filling) that fills the spot."""
    lay = clip_zoom_layout(src_w, src_h, box_w, box_h, zoom, focus, fill, auto)
    sw, sh = lay["scale"]
    bw, bh, px, py = lay["pad"]
    parts = [f"scale={sw}:{sh}:flags=lanczos,setsar=1"]
    if lay["crop"]:
        cw, ch, cx, cy = lay["crop"]
        parts.append(f"crop={cw}:{ch}:{cx}:{cy}")
    parts.append(f"pad={bw}:{bh}:{px}:{py}:{_ffmpeg_color(lay.get('color'))}")
    return ",".join(parts)


def clip_auto_fit(path: Path, seconds: float = 0.0) -> Optional[dict]:
    """The text column of a recorded web page, found in the recording itself (user,
    2026-12-03: "you can't see the text in the recording demo clip it is way too small. We
    need an intelligent zoom in place so text discussed should fill the space").

    {"col": [x0, x1] (0–1 across the frame, a little room included), "bg": "#rrggbb" (the
    page's colour)} or None when the clip is not a page with margins (a filmed video, a
    full-width app). Frames are sampled once; the answer is kept beside the file
    (<name>.fit.json) and read again while the file is the same."""
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        return None
    side = path.with_name(path.name + ".fit.json")
    stamp = [AUTO_FIT_VERSION, st.st_size, int(st.st_mtime)]
    try:
        saved = json.loads(side.read_text(encoding="utf-8"))
        if saved.get("stamp") == stamp:
            return saved.get("fit") or None
    except Exception:
        pass
    fit = None
    try:
        fit = _page_column(path, float(seconds or 0))
    except Exception as e:  # noqa: BLE001 - no picture library, an unreadable file: no automatic zoom
        print(f"Clip zoom skipped for {path.name}: {e}", file=sys.stderr)
        return None
    try:
        side.write_text(json.dumps({"stamp": stamp, "fit": fit}), encoding="utf-8")
    except OSError:
        pass
    return fit


def _page_column(path: Path, seconds: float = 0.0) -> Optional[dict]:
    """clip_auto_fit's measuring: sample frames small, find the page's colour (most of each
    frame) and the band of columns that carry the ink. The top of the frame (a site's bar)
    is left out; thin marks in the margins (a scroll bar, a table of contents' ticks) carry
    too little ink to count."""
    from PIL import Image
    W, H = 320, 360                      # rows kept fine enough to tell lines of text apart
    dur = float(seconds or 0)
    if dur <= 0:
        dur = float((probe_video(path) or {}).get("seconds") or 0)
    if dur <= 0:
        return None
    n = int(min(24, max(4, round(dur / 0.75))))
    res = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf",
                          f"fps={n / dur:.5f},scale={W}:{H}:flags=area,format=rgb24", "-frames:v", str(n),
                          "-f", "rawvideo", "-"], capture_output=True, timeout=120)
    raw, size = res.stdout, W * H * 3
    frames = [raw[i:i + size] for i in range(0, len(raw) - size + 1, size)]
    if not frames:
        return None
    skip = int(H * 0.08)                 # a site's bar across the top
    cols, colours, lines = [], [], []
    for buf in frames:
        img = Image.frombytes("RGB", (W, H), buf)
        gray = img.convert("L")
        hist = gray.histogram()
        peak = max(range(256), key=lambda v: sum(hist[max(0, v - 3):v + 4]))
        share = sum(hist[max(0, peak - 10):peak + 11]) / float(W * H)
        if share < 0.55:                 # no plain page behind: a photo, a video, a busy app
            continue
        ink = gray.point(lambda v, p=peak: 255 if abs(v - p) > 28 else 0)
        dens = list(ink.crop((0, skip, W, H)).resize((W, 1), Image.BOX).getdata())
        top = sorted(dens)[int(W * 0.9)]
        if top < 8:                      # an empty page
            continue
        thr = max(6.0, 0.3 * top)
        gap, runs, start, last = int(W * 0.03), [], None, None
        for x, d in enumerate(dens):
            if d >= thr:
                if start is None:
                    start = x
                elif x - last > gap:
                    runs.append((start, last))
                    start = x
                last = x
        if start is not None:
            runs.append((start, last))
        if not runs:
            continue
        x0, x1 = max(runs, key=lambda r: sum(dens[r[0]:r[1] + 1]))
        if not (0.12 <= (x1 + 1 - x0) / W <= 0.9):
            continue
        # The column's edges go out as far as anything of the page reaches beside it without a real gap:
        # pictures at the end of some lines, the end of a search field in the bar on top (user, 2026-12-04,
        # of a results page whose search field and pictures were cut at the frame's edge: "the windows
        # isn't fitting in the window frame"). The whole height counts here, the bar too.
        thin = list(ink.resize((W, 1), Image.BOX).getdata())
        low = max(2.0, 0.05 * top)
        for step in (-1, 1):
            edge, blank, x = (x0 if step < 0 else x1), 0, (x0 if step < 0 else x1) + step
            while 0 <= x < W and blank <= gap:
                if thin[x] >= low:
                    edge, blank = x, 0
                else:
                    blank += 1
                x += step
            if step < 0:
                x0 = edge
            else:
                x1 = edge
        if (x1 + 1 - x0) / W > 0.9:
            continue
        # Text comes in lines: down the column, ink and blank rows take turns many times. A person
        # in front of a plain wall (one block of ink) is not a page.
        rows = list(ink.crop((x0, skip, x1 + 1, H)).resize((1, H - skip), Image.BOX).getdata())
        cut = max(6.0, 0.35 * sorted(rows)[int(len(rows) * 0.9)])
        lines.append(sum(1 for i in range(1, len(rows)) if (rows[i] >= cut) != (rows[i - 1] >= cut)))
        cols.append((x0 / W, (x1 + 1) / W))
        colours.append(img.resize((1, 1), Image.BOX).getpixel((0, 0)) if share > 0.97
                       else _mode_colour(img, gray, peak))
    if len(cols) * 2 < len(frames):      # a page only now and then: leave the clip as it is
        return None
    mid = lambda vals: sorted(vals)[len(vals) // 2]      # noqa: E731
    if mid(lines) < AUTO_FIT_MIN_LINES:
        return None
    x0, x1 = mid([c[0] for c in cols]), mid([c[1] for c in cols])
    pad = max(0.01, (x1 - x0) * AUTO_FIT_PAD)
    x0, x1 = max(0.0, x0 - pad), min(1.0, x1 + pad)
    if x1 - x0 > AUTO_FIT_MAX_COL or (x0 < 0.04 and x1 > 0.96):
        return None
    r, g, b = (mid([c[i] for c in colours]) for i in range(3))
    return {"col": [round(x0, 4), round(x1, 4)], "bg": f"#{r:02x}{g:02x}{b:02x}"}


def _mode_colour(img, gray, peak: int) -> tuple:
    """The colour of the pixels at the page's own brightness (the page colour, not an average
    with the text)."""
    from PIL import Image
    mask = gray.point(lambda v, p=peak: 255 if abs(v - p) <= 6 else 0)
    n = max(1, mask.histogram()[255])
    black = Image.new("RGB", img.size, (0, 0, 0))
    only = Image.composite(img, black, mask)
    total = [sum(v * c for v, c in enumerate(ch.histogram())) for ch in only.split()]
    return tuple(min(255, int(round(t / n))) for t in total)


def clip_view(project: "Project", clip: dict, place: str, pane: Optional[list], cover: bool = False) -> dict:
    """How a clip is drawn in its pane, for the page and the render: fill (it covers the
    pane), radius (the pane's corners), auto (a recorded page's column, unless the user
    zoomed or set the focus by hand), and fit ([x, y, w, h] of the whole scaled picture from
    the pane's corner, with bg, the colour behind it) for the preview."""
    # (`cover`: a copy made in the pane's own shape, see clip_follow: it covers any pane exactly)
    fill = (clip_fills(place) or cover) and bool(pane)
    out = {"fill": fill, "radius": clip_pane_radius(place), "auto": None, "fit": None, "bg": ""}
    if not fill:
        return out
    # By hand: a zoom, or a focus point moved off the middle (the middle is where it starts).
    by_hand = clip_zoom_level(clip) != ZOOM_OFF or clip_focus(clip) != FOCUS_CENTER
    rel = clip.get("file") or ""
    if not by_hand and rel and not clip.get("no_auto"):
        out["auto"] = clip_auto_fit(project.dir / rel, float(clip.get("seconds") or 0))
    lay = clip_zoom_layout(int(clip.get("width") or 1920) or 1920, int(clip.get("height") or 1080) or 1080,
                           int(pane[2]), int(pane[3]), clip_zoom_level(clip), clip_focus(clip), True, out["auto"])
    out["fit"] = list(lay["rect"])
    out["bg"] = lay["color"] if lay["color"] != "black" else "#000000"
    return out


# ---------------------------------------------------------------------------------------------
# A recorded web page follows the passage it makes its point with (user, 2026-12-04, of an article
# shown whole and small beside a 3D scene: "the demo suggested for this clip needs to be clear and zoom
# into the text we are trying to make a point with (we need to make sure zooms do this with demos
# moving forward if it is a web site)"). The demo recorder marks the passage (its highlight tool) and
# the clip keeps when and where it is (`reads`: [{t0, t1, box}] on the clip's clock, in its own
# pixels). For the spot the clip plays in, a copy of the clip is made in that spot's own shape: it
# starts on the view the clip always had there and goes in until the passage fills the spot's width,
# then back. The page and the render both play that copy, so they show the same picture.
FOLLOW_VERSION = 3
# (the user, 2026-12-21, of a recording that went in 2.6 times: "the demo eventually zooms in to much and everything
# is out of focus". A recorded pixel is never shown larger than 1.6 frame pixels now, so the passage stays sharp.)
FOLLOW_MAX = 1.6            # at most this many frame pixels for one recorded pixel
# While a passage is read, the rest of the page goes soft and only the passage stays sharp (user,
# 2026-12-05: "can we use a blur mask on the rest of the demo and only have clarity of that section toward
# the end of the demo?"). It comes on and goes off with the same ease as the move in.
FOLLOW_BLUR = 3.5           # the blur's radius, in pixels of a copy 1280 wide (half of what it was: the page stays readable)
FOLLOW_KEEP = 0.22          # room kept sharp around the passage, as a share of its height (and a few pixels)
FOLLOW_FEATHER = 5.0        # how soft the edge between sharp and blurred is, in the same pixels
FOLLOW_PAD = 1.1            # the passage with a little room beside it, as a share of its width
FOLLOW_TALL = 1.5           # ... and room above and below it, as a share of its height
FOLLOW_LEAD = 0.35          # seconds before its words that the move in begins
FOLLOW_EASE = 0.3           # seconds (time constant) of the move in and out
_FOLLOW_LOCK = threading.Lock()


def clip_reads_of(clip: Optional[dict]) -> list:
    """The clip's highlighted passages, cleaned: [{t0, t1, box: [x, y, w, h]}]."""
    out = []
    for r in (clip or {}).get("reads") or []:
        try:
            t0, t1 = float(r["t0"]), float(r["t1"])
            box = [float(v) for v in r["box"]][:4]
        except (KeyError, TypeError, ValueError):
            continue
        if t1 - t0 >= 0.2 and len(box) == 4 and box[2] >= 4 and box[3] >= 4:
            out.append({"t0": t0, "t1": t1, "box": box})
    return sorted(out, key=lambda r: r["t0"])


def yt_set_reads(project: "Project", clip_id: str, reads: Optional[list]) -> None:
    """Keep where and when a recorded page's highlighted passages are (from the demo recorder)."""
    clean = clip_reads_of({"reads": reads or []})

    def edit(bundle, _id=clip_id):
        cur = next((c for c in bundle["clips"] if c.get("id") == _id), None)
        if cur is not None:
            if clean:
                cur["reads"] = clean
            else:
                cur.pop("reads", None)
    _yt_mutate(project, edit)


def follow_rects(reads: list, src_w: int, src_h: int, pane_w: int, pane_h: int, base: list,
                 frames: int, fps: int = FPS) -> list:
    """The part of the recording each frame of the copy shows, [x, y, w, h] in the recording's pixels
    (always the pane's shape): `base` while nothing is read, in on each passage while it is, eased."""
    floor = min(pane_w / float(src_w), pane_h / float(src_h))          # (never smaller than the whole picture)
    goals = []
    for r in reads:
        bx, by, bw, bh = r["box"]
        s = min(FOLLOW_MAX, pane_w / (bw * FOLLOW_PAD), pane_h / (bh * FOLLOW_TALL))
        s = max(s, floor)
        w, h = pane_w / s, pane_h / s
        x = (src_w - w) / 2 if w >= src_w else min(max(0.0, bx + bw / 2 - w / 2), src_w - w)
        y = (src_h - h) / 2 if h >= src_h else min(max(0.0, by + bh / 2 - h / 2), src_h - h)
        goals.append((r["t0"] - FOLLOW_LEAD, r["t1"], [x, y, w, h]))
    a = 1 - math.exp(-1.0 / (fps * FOLLOW_EASE))
    cur, out = [float(v) for v in base], []
    for n in range(frames):
        t = n / float(fps)
        goal = base
        for t0, t1, rect in goals:
            if t0 <= t < t1:
                goal = rect
        cur = [c + (g - c) * a for c, g in zip(cur, goal)]
        out.append(list(cur))
    return out


def follow_focus(reads: list, frames: int, fps: int = FPS) -> list:
    """For each frame of the copy: (how much the rest of the page is blurred, 0 to 1; the passage that stays
    sharp, [x, y, w, h] in the recording's pixels, or None). It comes on as a passage is highlighted, moves
    to the next passage when one follows, and goes off when the reading is over."""
    a = 1 - math.exp(-1.0 / (fps * FOLLOW_EASE))
    w, box, out = 0.0, None, []
    for n in range(frames):
        t = n / float(fps)
        on = next((r for r in reads if r["t0"] <= t < r["t1"]), None)
        w += ((1.0 if on else 0.0) - w) * a
        if on:
            goal = [float(v) for v in on["box"]]
            box = goal if box is None else [b + (g - b) * a for b, g in zip(box, goal)]
        out.append((w if w > 0.004 else 0.0, list(box) if box else None))
    return out


def _follow_base(clip: dict, place: str, pane: list, auto: Optional[dict]) -> list:
    """The view the clip has in its spot without a passage: the part of the recording the pane shows."""
    W, H = int(clip.get("width") or 1920) or 1920, int(clip.get("height") or 1080) or 1080
    pw, ph = float(pane[2]), float(pane[3])
    if clip_fills(place):
        lay = clip_zoom_layout(W, H, int(pw), int(ph), clip_zoom_level(clip), clip_focus(clip), True, auto)
        x, y, w, _h = lay["rect"]
        sx = w / float(W)
        return [-x / sx, -y / sx, pw / sx, ph / sx]
    sx = min(pw / W, ph / H)
    w, h = pw / sx, ph / sx
    return [(W - w) / 2, (H - h) / 2, w, h]


def clip_follow(project: "Project", clip: dict, place: str, pane: Optional[list], build: bool = True) -> Optional[dict]:
    """The copy of a recorded page made for this spot, which goes in on its highlighted passages:
    {"rel", "w", "h"}, or None (no passage, no pane, a zoom or focus set by hand, or it could not be
    made). It is made once for a spot's shape and kept beside the clip."""
    reads = clip_reads_of(clip)
    rel = clip.get("file") or ""
    if not reads or not pane or not rel or clip_zoom_level(clip) != ZOOM_OFF or clip_focus(clip) != FOCUS_CENTER:
        return None
    src = project.dir / rel
    try:
        st = src.stat()
    except OSError:
        return None
    pw, ph = int(pane[2]), int(pane[3])
    if pw < 40 or ph < 40:
        return None
    k = min(2.0, 1920.0 / pw, 1440.0 / ph)
    ow, oh = max(2, int(round(pw * k)) // 2 * 2), max(2, int(round(ph * k)) // 2 * 2)
    auto = clip_auto_fit(src, float(clip.get("seconds") or 0)) if clip_fills(place) else None
    base = _follow_base(clip, place, [0, 0, pw, ph], auto)
    token = hashlib.sha1(json.dumps([FOLLOW_VERSION, st.st_size, int(st.st_mtime), pw, ph, reads,
                                     [round(v, 1) for v in base]]).encode()).hexdigest()[:10]
    out_rel = f"{rel[:-4] if rel.lower().endswith('.mp4') else rel}.follow_{pw}x{ph}_{token}.mp4"
    out = project.dir / out_rel
    if out.is_file() and out.stat().st_size > 1000:
        return {"rel": out_rel, "w": ow, "h": oh}
    if not build:
        return None
    with _FOLLOW_LOCK:
        if out.is_file() and out.stat().st_size > 1000:
            return {"rel": out_rel, "w": ow, "h": oh}
        try:
            _follow_write(src, out, reads, base, (pw, ph), (ow, oh), (auto or {}).get("bg") or "#000000")
        except Exception as e:  # noqa: BLE001 - the clip plays as it always did
            import logging as _logging
            _logging.getLogger(__name__).warning("Follow zoom for %s not made: %s", clip.get("id"), str(e)[:200])
            try:
                out.unlink()
            except OSError:
                pass
            return None
        # (older copies of this clip for the same spot's shape are no longer used)
        for old in out.parent.glob(f"{Path(rel).stem}.follow_{pw}x{ph}_*.mp4"):
            if old != out:
                try:
                    old.unlink()
                except OSError:
                    pass
    return {"rel": out_rel, "w": ow, "h": oh}


def clip_follow_ready(project: "Project", clip_id: str) -> bool:
    """Make the copy a recorded page needs for the spot it is in now (after it is placed or moved), so the
    preview does not wait for it. True when a copy is in use."""
    clip = next((c for c in load_youtube(project.data)["clips"] if c.get("id") == clip_id), None)
    if not clip or not clip_reads_of(clip) or clip.get("status") != "ready":
        return False
    try:
        meta = next((m for m in project.compile().get("slides") or [] if m.get("id") == clip.get("slide")), None)
    except Exception:  # noqa: BLE001
        meta = None
    if not meta:
        return False
    place = clip_place(clip)
    pane = clip_pane(place, clip.get("width") or 1920, clip.get("height") or 1080)
    if _mockup_frame(clip, meta):
        import explainer_mockup as _xm
        place, pane = "mockup", list(_xm.SCREEN)
    return bool(pane and clip_follow(project, clip, place, pane))


def _follow_write(src: Path, out: Path, reads: list, base: list, pane: tuple, size: tuple, bg: str) -> None:
    from PIL import Image
    info = probe_video(src) or {}
    W, H = int(info.get("w") or info.get("width") or 1920), int(info.get("h") or info.get("height") or 1080)
    seconds = float(info.get("seconds") or 0)
    frames = max(1, int(round(seconds * FPS)))
    rects = follow_rects(reads, W, H, pane[0], pane[1], base, frames)
    focus = follow_focus(reads, frames)
    ow, oh = size
    from PIL import ImageDraw, ImageFilter
    unit = ow / 1280.0
    m = re.match(r"^#?([0-9a-fA-F]{6})$", bg or "")
    fill = tuple(int(m.group(1)[i:i + 2], 16) for i in (0, 2, 4)) if m else (0, 0, 0)
    dec = subprocess.Popen(["ffmpeg", "-v", "error", "-i", str(src), "-vf", f"fps={FPS},scale={W}:{H}",
                            "-f", "rawvideo", "-pix_fmt", "rgb24", "-"], stdout=subprocess.PIPE)
    part = out.with_suffix(".part.mp4")
    enc = subprocess.Popen(["ffmpeg", "-y", "-v", "error", "-f", "rawvideo", "-pix_fmt", "rgb24", "-s", f"{ow}x{oh}",
                            "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "faster", "-crf", "17",
                            "-pix_fmt", "yuv420p", "-color_primaries", "bt709", "-color_trc", "bt709",
                            "-colorspace", "bt709", "-movflags", "+faststart", str(part)], stdin=subprocess.PIPE)
    size_in, last = W * H * 3, None
    try:
        for n in range(frames):
            buf = dec.stdout.read(size_in)
            if len(buf) == size_in:
                last = Image.frombuffer("RGB", (W, H), buf, "raw", "RGB", 0, 1)
            if last is None:
                break
            x, y, w, h = rects[min(n, len(rects) - 1)]
            if x >= 0 and y >= 0 and x + w <= W and y + h <= H:
                frame = last.resize((ow, oh), Image.BICUBIC, box=(x, y, x + w, y + h))
            else:           # part of the view lies outside the recording (a page shown whole in a tall spot)
                frame = Image.new("RGB", (ow, oh), fill)
                ix0, iy0, ix1, iy1 = max(0.0, x), max(0.0, y), min(float(W), x + w), min(float(H), y + h)
                if ix1 > ix0 and iy1 > iy0:
                    kx, ky = ow / w, oh / h
                    piece = last.resize((max(1, int(round((ix1 - ix0) * kx))), max(1, int(round((iy1 - iy0) * ky)))),
                                        Image.BICUBIC, box=(ix0, iy0, ix1, iy1))
                    frame.paste(piece, (int(round((ix0 - x) * kx)), int(round((iy0 - y) * ky))))
            amount, keep = focus[min(n, len(focus) - 1)]
            if amount > 0 and keep:
                # The rest of the page, soft (blurred at half size: the same look, a quarter of the work).
                small = frame.resize((max(2, ow // 2), max(2, oh // 2)), Image.BILINEAR)
                soft = small.filter(ImageFilter.GaussianBlur(FOLLOW_BLUR * unit * amount / 2)).resize((ow, oh), Image.BILINEAR)
                kx, ky = ow / w, oh / h
                pad = keep[3] * FOLLOW_KEEP * ky + 4 * unit
                x0, y0 = (keep[0] - x) * kx - pad, (keep[1] - y) * ky - pad
                x1, y1 = (keep[0] + keep[2] - x) * kx + pad, (keep[1] + keep[3] - y) * ky + pad
                mask = Image.new("L", (ow, oh), 0)
                ImageDraw.Draw(mask).rounded_rectangle([x0, y0, x1, y1], radius=max(2.0, 8 * unit), fill=255)
                frame = Image.composite(frame, soft, mask.filter(ImageFilter.GaussianBlur(FOLLOW_FEATHER * unit)))
            enc.stdin.write(frame.tobytes())
        enc.stdin.close()
        if enc.wait() != 0:
            raise RuntimeError("ffmpeg could not write the copy")
    finally:
        for proc in (dec, enc):
            if proc.poll() is None:
                proc.kill()
    part.replace(out)


def clip_render_plan(project: "Project", start: float, end: float) -> list:
    """Assigned clips that overlap [start, end), with times relative to the render."""
    try:
        compiled = project.compile()
    except Exception:
        return []
    slides = {m["id"]: m for m in (compiled.get("slides") or [])}
    out = []
    for c in load_youtube(project.data)["clips"] + _insert_clip_records(project) + _tile_clip_records(project, compiled):
        if c.get("status") != "ready":
            continue
        meta = slides.get(c.get("slide") or "")
        rel = c.get("file") or ""
        path = project.dir / rel if rel else None
        if not meta or path is None or not path.is_file():
            continue
        t0, t1 = float(meta["t0"]), float(meta["t1"])
        # ✂️ A board's footage plays from when its frame stands still to the scene's last frame; the frame comes in and
        # leaves with the footage's own first and last picture in it (explainer_edit.still_parts).
        tile = bool(c.get("box"))
        if tile:
            import explainer_edit as _edit
            t0 += _edit.head_of(meta)
        a, b = max(t0, float(start)), min(t1, float(end))
        if b - a < 1.0 / FPS:
            continue
        # A video slide: the video comes in during its first beat (its first frame,
        # held), plays, and goes out during its last beat (its last frame, held).
        lead, trail = float(meta.get("lead") or 0), float(meta.get("trail") or 0)
        play0, play1 = t0 + lead, t1 - trail
        lead_left = max(0.0, play0 - a)
        src_skip = max(0.0, a - play0)
        full = float(c.get("seconds") or 0)
        remain = max(0.0, full - src_skip) if full else (b - a)
        if full and remain <= 0.05:
            src_skip = max(0.0, full - 0.08)
            remain = 0.08
        audio = c.get("audio") if c.get("audio") in YT_AUDIO_MODES else YT_AUDIO_DEFAULT
        if audio != "mute" and not c.get("has_audio", True):
            audio = "mute"
        show = round(b - a, 3)
        order = compiled.get("slides") or []
        idx = next((i for i, m in enumerate(order) if m.get("id") == meta.get("id")), -1)
        nxt = order[idx + 1] if idx >= 0 and idx + 1 < len(order) else None
        head = float(meta.get("fx_dur") or 0) if meta.get("fx") and not tile else 0.0
        head_left = max(0.0, (t0 + head) - a) if head else 0.0
        tail = 0.0
        leave_style = ""
        if nxt and nxt.get("fx") and not tile:
            tail = min(float(nxt.get("fx_dur") or 0), max(0.0, float(end) - t1))
            leave_style = nxt.get("fx") or ""
        place = clip_place(c)
        pane, radius = None, 0
        cursor, clicks = [], []
        quiet = False
        if c.get("box"):                # ✂️ a board's footage cut-out: it plays in the cut-out's own box
            place, pane, radius = "tile", list(c["box"]), int(c.get("radius") or CLIP_PANE_RADIUS)
        elif _mockup_frame(c, meta):
            import explainer_mockup as _xm
            place, pane, radius = "mockup", list(_xm.SCREEN), _xm.SCREEN_RADIUS
            quiet = True
            # No drawn arrow and no click ring over the recording: it has its own cursor and its own clicks
            # (user, 2026-12-04: "there are two cursors here and there should not be a special effect if one
            # of the cursors is not clicking an object like a button").
        elif clip_pane(place, c.get("width") or 1920, c.get("height") or 1080):
            pane, radius = clip_pane(place, c.get("width") or 1920, c.get("height") or 1080), clip_pane_radius(place)
        elif place in PIP_DEVICES:
            pane, radius = list(PIP_FRAME_GEOM[place]["screen"]), PIP_FRAME_GEOM[place]["radius"]
        # A recorded page with a highlighted passage: the copy made for this spot, as in the preview.
        follow = clip_follow(project, c, place, pane) if pane else None
        if follow:
            path = project.dir / follow["rel"]
            c = {**c, "file": follow["rel"], "width": follow["w"], "height": follow["h"], "no_auto": True}
        view = clip_view(project, c, place, pane, cover=bool(follow) or bool(c.get("box")))
        end_fade = clip_end_fade(c, meta, place, bool(follow))
        if end_fade and full and a >= play0 + full - 0.5 / FPS:
            continue                    # this render starts after the clip has faded out: nothing of it to lay
        # On the last scene before the end clip: it fades out with the scene (END_FADE).
        scene_out = (compiled.get("clock") or {}).get("end_fade") or {}
        if scene_out and trail <= 0.02 and t0 < float(scene_out["t0"]) < t1 and abs(t1 - float(scene_out["t1"]) - END_CLIP_PAUSE) < 0.05:
            play1, trail = float(scene_out["t0"]), float(scene_out["t1"]) - float(scene_out["t0"])
        out.append({"path": str(path), "audio": audio, "t0": t0, "t1": t1, "place": place,
                    "pane": pane, "radius": radius, "cursor": cursor, "clicks": clicks,
                    **clip_frame(c, place, pane, radius),
                    **({"tilt": float(c.get("tilt") or 0)} if c.get("box") else {}),
                    "zoom": clip_zoom_level(c), "focus": list(clip_focus(c)),
                    # A tall or half spot and a demo window's screen: the picture covers the pane.
                    "fill": view["fill"], "auto": view["auto"],
                    "offset": round(a - float(start), 3), "show": show,
                    # The sound plays with the video itself (after a video slide's first beat).
                    "a_offset": round(a + lead_left - float(start), 3),
                    "a_show": round(max(0.0, min(b, play1) - max(a, play0)), 3),
                    "lead_left": round(lead_left, 3),
                    # The entrance (and a video slide's exit) in this render's time.
                    "enter_at": None if quiet or tile else round(t0 - float(start), 3),
                    # (✂️ a board's footage cut-out is a print taped to the board: it does not slide over its own paper;
                    # the picture comes up in its frame, in place. User, 2026-12-23: "the frame should move into place
                    # then begin playing the video and the video should fit exactly in the picture frame")
                    "rise": 0 if quiet or place in PIP_DEVICES or place == "tile" else CLIP_ENTER_RISE,
                    "exit_at": round(play1 - float(start), 3) if trail > 0.02 else None,
                    "exit_dur": round(trail, 3),
                    "src_skip": round(src_skip, 3), "seconds": round(remain, 3),
                    "w": int(c.get("width") or 1920) or 1920, "h": int(c.get("height") or 1080) or 1080,
                    "head_fade": 0 if quiet else round(head_left, 3), "tail": round(tail, 3),
                    "enter_style": "" if quiet or place == "tile" else (meta.get("fx") or ""), "leave_style": leave_style,
                    # It ends before its slide does: it fades out over its last moments (0: it holds / plays on).
                    "end_fade": end_fade,
                    "fx_amp": float(meta.get("fx_amp") or (nxt or {}).get("fx_amp") or 1),
                    # (its slide has film grain: the clip is laid on after the page's frames, so it gets its own)
                    "grain": GRAIN_CLIP.get(meta.get("grain") or "", 0)})
    return out


def _overlay_mockup_cursors(chains: list, inputs: list, last: str, clips: list, k: float,
                            n_in: int, folder: Path) -> "tuple[str, int]":
    """Lay the gliding arrow and the click ring on a demo recording.

    The page draws the same cursor, and the recording is composited on top of
    that drawing, so the final picture needs the cursor again, above the clip
    and under the presenter.
    """
    users = [i for i, c in enumerate(clips) if c.get("cursor")]
    if not users:
        return last, n_in
    try:
        import explainer_mockup as xm
    except Exception:
        return last, n_in
    arrow, ring = xm.write_cursor_pngs(folder)
    if arrow is None or ring is None:
        return last, n_in
    aw = max(2, int(round(48 * k)) // 2 * 2)
    ah = aw
    rw = max(2, int(round(148 * k)) // 2 * 2)
    inputs += ["-loop", "1", "-i", str(arrow), "-loop", "1", "-i", str(ring)]
    ai, ri = n_in, n_in + 1
    n_in += 2

    def fan(src, w, h, name):
        if len(users) == 1:
            chains.append(f"[{src}:v]scale={w}:{h},format=rgba[{name}{users[0]}]")
        else:
            chains.append(f"[{src}:v]scale={w}:{h},format=rgba,split={len(users)}"
                          + "".join(f"[{name}{i}]" for i in users))

    fan(ai, aw, ah, "arrow")
    fan(ri, rw, rw, "ring")
    hx, hy = 3 * k, 3 * k
    cx, cy = (rw / 2), (rw / 2)
    for i in users:
        c = clips[i]
        scaled = [{"t": float(p["t"]), "x": float(p["x"]) * k, "y": float(p["y"]) * k} for p in c.get("cursor") or []]
        if len(scaled) < 2:
            continue
        xs = f"({xm.move_expr(scaled, 'x')})-{hx:.2f}"
        ys = f"({xm.move_expr(scaled, 'y')})-{hy:.2f}"
        # The arrow is on screen only for a click: from where its glide to the click starts until a moment
        # after the click (user, 2026-12-04: "get rid of the cursors on these demos unless there is a click
        # of a button or something worth pointing to"). Between clicks there is no cursor.
        times = sorted(p["t"] for p in scaled)
        spans = []
        for q in c.get("clicks") or []:
            tc = float(q["t"])
            before = [t for t in times if t < tc - 0.01]
            spans.append((before[-1] if before else tc - 0.5, tc + 0.45))
        if not spans:
            continue
        shown = "+".join(f"between(t,{a:.3f},{b:.3f})" for a, b in spans)
        chains.append(f"[{last}][arrow{i}]overlay=x='{xs}':y='{ys}':eval=frame:format=auto:"
                      f"eof_action=pass:enable='gt({shown},0)'[cur{i}]")
        last = f"cur{i}"
        clicks = [{"t": float(p["t"]), "x": float(p["x"]) * k - cx, "y": float(p["y"]) * k - cy}
                  for p in (c.get("clicks") or [])]
        if not clicks:
            continue
        enable = "+".join(f"between(t,{p['t']:.3f},{p['t'] + 0.32:.3f})" for p in clicks)
        px, py = "-200", "-200"
        for p in reversed(clicks):
            px = f"if(between(t,{p['t']:.3f},{p['t'] + 0.32:.3f}),{p['x']:.2f},{px})"
            py = f"if(between(t,{p['t']:.3f},{p['t'] + 0.32:.3f}),{p['y']:.2f},{py})"
        chains.append(f"[{last}][ring{i}]overlay=x='{px}':y='{py}':eval=frame:format=auto:"
                      f"eof_action=pass:enable='gt({enable},0)'[pulse{i}]")
        last = f"pulse{i}"
    return last, n_in


def build_overlay_cmd(base: Path, out: Path, clips: list, width: int, height: int, crf: int = 18,
                      tops: Optional[list] = None, grains: Optional[list] = None) -> list:
    """Lay each clip over the rendered frames, fitted inside the frame.

    A clip shorter than its on-screen window is padded by cloning the last
    frame (hold, not loop). A longer clip is trimmed to the window.

    `tops` (presenter_top_patches) are corner-presenter stretches cut from the
    frames before the clips went in and laid back over them, so the corner
    presenter stays on top of every clip.

    `grains` (grain_plates) are pieces of the page's own film grain, laid over the
    clips that play on a slide with grain: the page's frames have that grain already,
    a clip that goes in afterwards has not ({rgb, alpha, x, y, t0, t1} at this size).
    """
    tops = list(tops or [])
    inputs: list = ["-i", str(base)]
    if tops:
        chains = [f"[0:v]setpts=PTS-STARTPTS,split={len(tops) + 1}[vin]" + "".join(f"[src{j}]" for j in range(len(tops)))]
    else:
        chains = ["[0:v]setpts=PTS-STARTPTS[vin]"]
    last = "vin"
    k = width / STAGE_W
    for i, c in enumerate(clips):
        skip = float(c.get("src_skip") or 0)
        if skip > 0.02:
            inputs += ["-ss", f"{skip:.3f}"]
        inputs += ["-i", str(c["path"])]
        pane = c.get("pane") if c.get("place") not in (None, "", "full") else None
        if pane:     # in a half or on a device's screen: the page drew the frame; the clip fills its inside, rounded
            even = lambda v: int(round(v * k / 2)) * 2      # noqa: E731
            bx, by, bw, bh = (even(v) for v in pane)
            rad = float(c.get("radius", CLIP_PANE_RADIUS) or 0)
            r = max(1, int(round(rad * k))) if rad > 0 else 0      # a half runs to the edges: square
        else:
            bx, by, bw, bh, r = 0, 0, width, height, 0
        fit = clip_fit_filter(int(c.get("w") or width), int(c.get("h") or height), bw, bh,
                              c.get("zoom", ZOOM_OFF), c.get("focus") or FOCUS_CENTER,
                              bool(pane) and bool(c.get("fill")), c.get("auto"))
        show = max(1.0 / FPS, float(c["show"]))
        head = float(c.get("head_fade") or 0)
        tail = float(c.get("tail") or 0)
        vis = show + max(0.0, tail)
        remain = max(0.0, float(c.get("seconds") or show))
        # A video slide's first beat: its first frame held while it comes in.
        lead = max(0.0, float(c.get("lead_left") or 0))
        lead_pad = f",tpad=start_mode=clone:start_duration={lead:.3f}" if lead > 0.5 / FPS else ""
        hold = max(0.0, vis - lead - remain)
        pad = f",tpad=stop_mode=clone:stop_duration={hold + 0.08:.3f}" if hold > 0.04 else ""
        off = float(c["offset"])
        # The entrance (CLIP_ENTER: rises into place out of a blur, fading in) and a
        # video slide's exit (its last beat: back into a blur, fading out), in the
        # clip's own time here (0 = its first frame in this render; the entrance
        # start is below 0 when this render joins it part way).
        e0 = float(c["enter_at"]) - off if c.get("enter_at") is not None else None
        anim_in = e0 is not None and e0 > -CLIP_ENTER + 0.5 / FPS
        x0 = float(c["exit_at"]) - off if c.get("exit_at") is not None else None
        xd = float(c.get("exit_dur") or 0)
        anim_out = x0 is not None and xd > 0.02 and x0 < vis
        # Picture may fade across the overlapping transition. Audio still uses
        # `show`, the slide window, so mute / clip / mix do not grow.
        fade = ""
        if head > 0.02 or tail > 0.02:
            if head > 0.02 and c.get("head_swap"):
                # The intro or the end clip coming in on an effect: the page plays the effect on the picture
                # before it and on the clip's cover, so the clip comes in around the effect's swap, not as a
                # ghost over the old picture from the first frame on.
                fade += f",fade=t=in:st={head * BOOK_SWAP_AT:.3f}:d={head * BOOK_SWAP_SPAN:.3f}:alpha=1"
            elif head > 0.02:
                fade += f",fade=t=in:st=0:d={head:.3f}:alpha=1"
            if tail > 0.02:
                fade += f",fade=t=out:st={show:.3f}:d={tail:.3f}:alpha=1"
        if anim_in:
            fade += f",fade=t=in:st=0:d={max(1.0 / FPS, CLIP_ENTER + min(0.0, e0)):.3f}:alpha=1"
        if anim_out:
            fade += f",fade=t=out:st={max(0.0, x0):.3f}:d={xd:.3f}:alpha=1"
        # A clip that ends before its slide does (clip_end_fade): it fades out over its last moments and is gone,
        # where it used to stand on its last frame. `lead + remain` is its last frame in its own time here.
        end_fade = float(c.get("end_fade") or 0)
        if end_fade > 0.02 and hold > 0.04:
            gone = lead + remain
            st = max(0.0, gone - end_fade)
            fade += f",fade=t=out:st={st:.3f}:d={max(1.0 / FPS, gone - st):.3f}:alpha=1"
        fx = ""
        if head > 0.02 and c.get("enter_style"):
            fx += _clip_fx_filters(c.get("enter_style") or "", float(c.get("fx_amp") or 1), head, 0, show)
        if tail > 0.02 and c.get("leave_style"):
            fx += _clip_fx_filters(c.get("leave_style") or "", float(c.get("fx_amp") or 1), 0, tail, show)
        fmt = "yuva420p" if (fade or fx or r) else "yuv420p"
        lab, nxt = f"c{i}", f"v{i}"
        # The held last frame (tpad) comes before the effects and the fade, so a
        # clip that ends before its transition out still fades and dissolves
        # (the channel intro ends on black: held opaque, it hid the change).
        head_chain = (f"[{i + 1}:v]setpts=PTS-STARTPTS,fps={FPS},{fit}{lead_pad},format={fmt}{pad}")
        if c.get("grain"):          # luma only: the clip's see-through edge and its colours stay as they are
            fx += f",noise=c0s={int(c['grain'])}:c0f=t+u"
        rest = (f"{fx}{'' if r else fade},"
                f"trim=duration={vis:.3f},setpts=PTS-STARTPTS{'' if r else f'+{off:.3f}/TB'}[{lab}{'r' if r else ''}]")
        if anim_in or anim_out:
            # Out of focus: the picture dissolves from a blurred copy to itself (and
            # back for the exit). Both filters run only in those stretches.
            ease = lambda v: f"(1-pow(1-clip({v},0,1),3))"      # noqa: E731
            sharp, spans = [], []
            if anim_in:
                sharp.append(ease(f"(T-({e0:.3f}))/{CLIP_ENTER:.3f}"))
                spans.append(f"between(t,{e0:.3f},{e0 + CLIP_ENTER:.3f})")
            if anim_out:
                sharp.append(ease(f"({x0 + xd:.3f}-T)/{xd:.3f}"))
                spans.append(f"between(t,{x0:.3f},{x0 + xd + 0.05:.3f})")
            amt = sharp[0] if len(sharp) == 1 else f"min({sharp[0]},{sharp[1]})"
            when = "+".join(spans)
            sigma = max(0.5, CLIP_ENTER_BLUR * k)
            chains.append(head_chain + f",split=2[e{i}s][e{i}b]")
            chains.append(f"[e{i}b]gblur=sigma={sigma:.2f}:steps=2:enable='{when}'[e{i}g]")
            chains.append(f"[e{i}s][e{i}g]blend=all_expr='A*{amt}+B*(1-{amt})':enable='{when}'" + rest)
        else:
            chains.append(head_chain + rest)
        if r:
            # One frame of rounded-corner alpha (alphamerge repeats it): the
            # corners outside the radius show the page's frame underneath. The
            # transition fades come after, so they fade the rounded picture.
            edge = f"hypot(max(max({r}-X,X-(W-1-{r})),0),max(max({r}-Y,Y-(H-1-{r})),0))"
            chains.append(f"color=c=black:s={bw}x{bh}:r={FPS}:d={1.0 / FPS:.4f},format=gray,"
                          f"geq=lum='255*clip({r}+0.5-{edge},0,1)'[m{i}]")
            chains.append(f"[{lab}r][m{i}]alphamerge{fade},setpts=PTS-STARTPTS+{off:.3f}/TB[{lab}]")
        tilt = float(c.get("tilt") or 0) if pane else 0.0
        if abs(tilt) > 0.05:
            # An angled frame: the footage is turned with it, about the pane's middle (the page drew the frame
            # turned the same way). The turned picture needs a bigger box: it is laid that much up and left.
            rad = math.radians(tilt)
            rw = int(math.ceil((bw * abs(math.cos(rad)) + bh * abs(math.sin(rad))) / 2)) * 2
            rh = int(math.ceil((bw * abs(math.sin(rad)) + bh * abs(math.cos(rad))) / 2)) * 2
            chains.append(f"[{lab}]format=yuva420p,rotate={rad:.6f}:ow={rw}:oh={rh}:c=black@0[{lab}t]")
            lab = f"{lab}t"
            bx, by = bx - (rw - bw) // 2, by - (rh - bh) // 2
        # It rises into place as it comes in (render time t; the page moves its frame the same way).
        rise = float(c.get("rise", CLIP_ENTER_RISE) or 0) * k if anim_in else 0.0
        if rise > 0.5:
            ys = f"'{by}+{rise:.2f}*pow(1-clip((t-{off + e0:.3f})/{CLIP_ENTER:.3f},0,1),3)'"
            place_xy = f"x={bx}:y={ys}:eval=frame"
        else:
            place_xy = f"{bx}:{by}"
        chains.append(
            f"[{last}][{lab}]overlay={place_xy}:eof_action=pass:enable='between(t,{off:.3f},{off + vis:.3f})'[{nxt}]")
        last = nxt
    n_in = len(clips) + 1
    last, n_in = _overlay_mockup_cursors(chains, inputs, last, clips, k, n_in, Path(out).parent)
    # The film grain over the clips (before the corner presenter goes back on: her piece has the page's grain).
    for j, gp in enumerate(grains or []):
        a, b = float(gp["t0"]), float(gp["t1"])
        inputs += ["-i", str(gp["rgb"]), "-i", str(gp["alpha"])]
        chains.append(f"[{n_in}:v]setpts=PTS-STARTPTS,fps={FPS},format=yuv444p[gc{j}]")
        chains.append(f"[{n_in + 1}:v]setpts=PTS-STARTPTS,fps={FPS},format=gray[ga{j}]")
        chains.append(f"[gc{j}][ga{j}]alphamerge,setpts=PTS-STARTPTS+{a:.3f}/TB[gp{j}]")
        chains.append(f"[{last}][gp{j}]overlay={int(gp['x'])}:{int(gp['y'])}:eof_action=pass:"
                      f"enable='between(t,{a:.3f},{b:.3f})'[gr{j}]")
        last = f"gr{j}"
        n_in += 2
    for j, tp in enumerate(tops):
        x, y, w, h, r = int(tp["x"]), int(tp["y"]), int(tp["w"]), int(tp["h"]), int(tp.get("r") or 0)
        if tp.get("mask"):           # a laptop or a computer: the device's own outline
            inputs += ["-i", str(tp["mask"])]
            chains.append(f"[{n_in}:v]scale={w}:{h},format=gray[tm{j}]")
            n_in += 1
        else:                        # the plain corner: its rounded rectangle
            edge = f"hypot(max(max({r}-X,X-(W-1-{r})),0),max(max({r}-Y,Y-(H-1-{r})),0))"
            chains.append(f"color=c=black:s={w}x{h}:r={FPS}:d={1.0 / FPS:.4f},format=gray,"
                          f"geq=lum='255*clip({r}+0.5-{edge},0,1)'[tm{j}]")
        chains.append(f"[src{j}]crop={w}:{h}:{x}:{y},format=yuv444p[tc{j}]")
        chains.append(f"[tc{j}][tm{j}]alphamerge[tp{j}]")
        chains.append(f"[{last}][tp{j}]overlay={x}:{y}:enable='between(t,{float(tp['t0']):.3f},{float(tp['t1']):.3f})'[top{j}]")
        last = f"top{j}"
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", ";".join(chains),
            "-map", f"[{last}]", "-an", "-c:v", "libx264", "-preset", "veryfast", "-crf", str(int(crf)),
            "-pix_fmt", "yuv420p", str(out)]


def presenter_top_patches(plan: Optional[dict], start: float, dur: float, busy: list,
                          work: Optional[Path] = None) -> list:
    """The corner presenter's stretches that a clip would cover (and a
    presenter in a small or tall spot: she floats on top the same way), for
    build_overlay_cmd(tops=...): render-time t0/t1, the corner's box at the
    render's scale (a laptop or a computer: the whole device, with a mask of its
    outline written to `work`). `busy`: (t0, t1) render times a clip is on screen."""
    if not plan:
        return []
    k = float(plan.get("k") or 1)
    even = lambda v: int(round(v * k / 2)) * 2      # noqa: E731
    out, masks = [], {}
    for win in plan.get("windows") or []:
        layout = win.get("layout")
        if layout not in HOST_TOP_LAYOUTS:
            continue
        a, b = max(0.0, float(win["t0"]) - start), min(dur, float(win["t1"]) - start)
        if b - a < 0.5 / FPS or not any(x0 < b and x1 > a for x0, x1 in busy):
            continue
        frame = (win.get("frame") or "") if layout == "pip" else ""
        geom = PIP_FRAME_GEOM.get(frame)
        if geom:
            ox, oy, ow, oh = geom["outer"]
            item = {"x": even(ox), "y": even(oy), "w": max(2, even(ow)), "h": max(2, even(oh)), "r": 0,
                    "frame": frame, "mask": ""}
            if work is not None:
                if frame not in masks:
                    masks[frame] = _device_mask(frame, Path(work) / f"top_mask_{frame}.png")
                item["mask"] = str(masks[frame])
        else:
            box = _host_box(layout, k)
            item = {**box, "r": max(1, int(round(HOST_LAYOUTS[layout]["r"] * k))), "frame": "", "mask": ""}
        out.append({**item, "t0": round(a, 3), "t1": round(b, 3)})
    return out


def _device_mask(name: str, path: Path) -> Path:
    """White where the device and its screen are, black around them (DEVICE_BOX size)."""
    from PIL import Image, ImageDraw
    im = Image.open(io.BytesIO(device_png(name))).convert("RGBA")
    mask = im.getchannel("A")
    g = PIP_FRAME_GEOM[name]
    ox, oy = g["outer"][0], g["outer"][1]
    sx, sy, sw, sh = g["screen"]
    ImageDraw.Draw(mask).rounded_rectangle((sx - ox, sy - oy, sx - ox + sw - 1, sy - oy + sh - 1),
                                           radius=int(g.get("radius") or 0), fill=255)
    path.parent.mkdir(parents=True, exist_ok=True)
    mask.save(path)
    return path


# A clip's own sound fades in and out (user, 2026-11-27) instead of starting
# and stopping hard. The intro / end clips keep their own sound design and the
# video slides' talk tracks are speech, so they are not faded ("sound_fade": False).
CLIP_SOUND_FADE_IN = 0.4
CLIP_SOUND_FADE_OUT = 0.7
# A video coming in (a clip on a slide, a video slide) rises into place and
# comes into focus from a blur (user, 2026-11-28), in the preview (runtime.js)
# and the render (build_overlay_cmd) alike. A video slide goes out the same way
# in its last beat. On a laptop or a computer the screen stays put (no rise).
CLIP_ENTER = 0.7            # seconds
CLIP_ENTER_RISE = 48        # stage px below its place it starts
# A clip on a slide that ends before its slide does fades out at its own end; it used to stand on its last
# frame until the slide changed (user, 2026-12-06: "when a short clip is added muted to a scene when it is
# done playing have the clip fade out not just pause"). The fade runs over the clip's last moments, so no
# frame stands still, and the preview and the render use the same numbers.
CLIP_END_FADE = 0.6         # seconds
CLIP_END_MIN = 0.75         # the slide goes on at least this long after the clip, or the clip just plays to the cut
CLIP_ENTER_BLUR = 18        # stage px of blur it starts from


def clip_enter_ease(p: float) -> float:
    """Ease-out (cubic) for a video's entrance: 0 at its start, 1 when in place."""
    p = min(1.0, max(0.0, p))
    return 1.0 - (1.0 - p) ** 3
NARR_EDGE_FADE = 0.03       # where the narration stops for a bookend / video slide and goes on


def clip_sound_fades(c: dict, play: float) -> str:
    """afade filters for a clip's sound that plays `play` seconds in this render.
    No fade-in when the render joins the clip part way (src_skip into the cut)."""
    if c.get("sound_fade") is False or play <= 0.1:
        return ""
    out = ""
    if float(c.get("src_skip") or 0) < 0.05 or c.get("fade_from_start"):
        fin = min(CLIP_SOUND_FADE_IN, play / 3)
        out += f",afade=t=in:st=0:d={fin:.3f}"
    fout = min(CLIP_SOUND_FADE_OUT, play / 3)
    out += f",afade=t=out:st={max(0.0, play - fout):.3f}:d={fout:.3f}"
    return out


# ---- Click sounds (user, 2026-11-28): a crisp click as a checkmark pops in, a
# soft tick as each item of a list comes in. The page lists the moments
# (runtime.js __xvSfx); the render mixes a click track in under everything at
# unity (sfx_track), the preview's dialog plays the same samples. Made here
# (no sound files to download), the same every time. On unless the project's
# "sfx" is off.
SFX_SR = 48000
SFX_KINDS = {"check": {"hz": 2350.0, "decay": 0.006, "body": 1180.0, "peak": 0.22, "dur": 0.07},
             # The list tick was too quiet at 0.11 (user, 2026-11-28): as loud as the check, a little fuller.
             "item": {"hz": 1650.0, "decay": 0.0065, "body": 820.0, "peak": 0.22, "dur": 0.06},
             # Keystrokes for a prompt typed into a chat window: three keys a little apart, and the
             # space bar lower and fuller, so a run of them does not sound like one machine.
             "key1": {"key": True, "hz": 3400.0, "thock": 190.0, "peak": 0.15, "dur": 0.035, "seed": 11},
             "key2": {"key": True, "hz": 2900.0, "thock": 165.0, "peak": 0.13, "dur": 0.035, "seed": 23},
             "key3": {"key": True, "hz": 3800.0, "thock": 210.0, "peak": 0.14, "dur": 0.035, "seed": 37},
             "space": {"key": True, "hz": 2100.0, "thock": 120.0, "peak": 0.16, "dur": 0.05, "seed": 51},
             # A button being pressed (user, 2026-12-05, of the Like and Subscribe buttons: "the clicks of the
             # buttons don't sound like clicks can you find and download them?"): a recorded mouse click, the
             # button going down and coming up, not a made tone. The file is static/explainer/sfx/click.wav
             # (from Kenney's "UI Audio" pack, Creative Commons Zero: see the README beside it). Without the
             # file the crisp made click plays, as it did before.
             "click": {"file": "click.wav", "file_peak": 0.34,
                       "hz": 2350.0, "decay": 0.006, "body": 1180.0, "peak": 0.22, "dur": 0.07},
             # A sound for each kind of content (user, 2026-12-10: "other sounds for slides other than the
             # default pong sound eg sub lists ... not random just different sounds for different slide
             # content types"). The page names the kind from what the thing is (runtime.js sfxKindOf); each
             # is a different SHAPE of sound, not the same tick at another pitch:
             # a row under a row: the list tick, lighter and higher, with no knock under it
             "sub": {"hz": 2700.0, "decay": 0.004, "body": 1350.0, "peak": 0.13, "dur": 0.045, "knock": 0.0},
             # a numbered row: a wooden tock, lower and longer than the tick
             "step": {"hz": 880.0, "decay": 0.013, "body": 440.0, "peak": 0.24, "dur": 0.11, "knock": 0.55, "tap": 0.3},
             # a big figure landing: a low thud that falls in pitch, a short tap on top
             "stat": {"shape": "thud", "hz": 210.0, "to": 95.0, "decay": 0.060, "peak": 0.30, "dur": 0.26},
             # a label or a badge popping in: a short bubble that rises
             "chip": {"shape": "sweep", "hz": 520.0, "to": 1250.0, "decay": 0.022, "peak": 0.14, "dur": 0.075},
             # a piece of a drawing coming on in a run: the same bubble, lower and softer
             "part": {"shape": "sweep", "hz": 300.0, "to": 560.0, "decay": 0.020, "peak": 0.13, "dur": 0.065},
             # a bar of a chart growing: a longer, slower rise
             "bar": {"shape": "sweep", "hz": 380.0, "to": 900.0, "decay": 0.085, "peak": 0.10, "dur": 0.20, "slow": True},
             # a card sliding in: a soft swish of air, no pitch
             "card": {"shape": "swish", "hz": 1500.0, "peak": 0.13, "dur": 0.20, "seed": 77},
             # a quoted line: two soft notes a fifth apart that ring out
             "quote": {"shape": "chime", "hz": 660.0, "decay": 0.13, "peak": 0.15, "dur": 0.48}}
SFX_DIR = Path(__file__).resolve().parent / "static" / "explainer" / "sfx"
_SFX_FILE_CACHE: dict = {}
# 🔉 Transition sounds (2026-12-18, an option: project.data["fx_sfx"]): one sound as a stylized transition
# starts, by its style. Kinds "fx-...", made in explainer_fxsound (or its recorded file in the sfx folder).
import explainer_fxsound as _fxsound  # noqa: E402
SFX_KINDS.update(_fxsound.KINDS)


def _sfx_file(name: str, peak: float, sr: int = SFX_SR) -> list:
    """A recorded sound's samples at `peak` (floats), or [] when the file is missing or is not 48 kHz mono
    16-bit (then the made sound plays)."""
    path = SFX_DIR / name
    try:
        key = (name, path.stat().st_mtime_ns, round(float(peak), 4), sr)
    except OSError:
        return []
    if key not in _SFX_FILE_CACHE:
        try:
            import wave
            with wave.open(str(path), "rb") as w:
                ok = w.getnchannels() == 1 and w.getsampwidth() == 2 and w.getframerate() == sr
            x = _wav_samples(path) if ok else []
        except Exception:
            x = []
        top = max((abs(v) for v in x), default=0.0)
        _SFX_FILE_CACHE.clear()
        _SFX_FILE_CACHE[key] = [v / top * float(peak) for v in x] if top > 0 else []
    return list(_SFX_FILE_CACHE[key])


def sfx_click(kind: str, sr: int = SFX_SR) -> list:
    """One click's samples (floats, -1..1): a short noise tap, a bright ring that
    dies in a few milliseconds, and a soft low knock under it."""
    import math
    k = SFX_KINDS.get(kind) or SFX_KINDS["check"]
    if k.get("fx"):                     # a transition sound (explainer_fxsound)
        return _fxsound.samples(kind, sr, _sfx_file)
    if k.get("file"):                   # a recorded sound, when its file is there
        got = _sfx_file(k["file"], k.get("file_peak") or k["peak"], sr)
        if got:
            return got
    n = int(sr * k["dur"])
    if k.get("key"):
        # A key: a sharp plastic tick (high-passed noise) over a short low thock.
        seed, out, prev = int(k["seed"]) * 7919, [], 0.0
        for i in range(n):
            t = i / sr
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            w = seed / 0x7FFFFFFF * 2 - 1
            hp, prev = w - prev * 0.85, w
            tick = hp * math.exp(-t / 0.0018) * 0.7
            ring = math.sin(2 * math.pi * k["hz"] * t) * math.exp(-t / 0.0025) * 0.35
            thock = math.sin(2 * math.pi * k["thock"] * t) * math.exp(-t / 0.009) * 0.6
            fade = min(1.0, (n - i) / (sr * 0.004))
            out.append((tick + ring + thock) * fade)
        top = max(abs(v) for v in out) or 1.0
        return [v / top * k["peak"] for v in out]
    shape = k.get("shape") or ""
    if shape:
        seed, out, ph, lp, bp = int(k.get("seed") or 1) * 7919, [], 0.0, 0.0, 0.0
        dur = n / sr
        for i in range(n):
            t = i / sr
            u = t / dur
            seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
            w = seed / 0x7FFFFFFF * 2 - 1
            if shape == "thud":             # a low note that falls, a short tap as it lands
                f = k["to"] + (k["hz"] - k["to"]) * math.exp(-t / 0.035)
                ph += 2 * math.pi * f / sr
                v = ((math.sin(ph) + 0.3 * math.sin(2 * ph)) * math.exp(-t / k["decay"])
                     + w * math.exp(-t / 0.0025) * 0.35)
                v *= min(1.0, t / 0.0015)
            elif shape == "sweep":          # a note that rises: quick (a bubble) or slow (a bar growing)
                g = u if k.get("slow") else 1 - math.exp(-t / (dur * 0.25))
                f = k["hz"] + (k["to"] - k["hz"]) * min(1.0, g)
                ph += 2 * math.pi * f / sr
                env = (math.sin(math.pi * min(1.0, u)) ** 0.7 if k.get("slow")
                       else min(1.0, t / 0.003) * math.exp(-t / k["decay"]))
                v = (math.sin(ph) + 0.22 * math.sin(2 * ph)) * env
            elif shape == "swish":          # air: noise through a band that opens and closes
                c = 0.03 + 0.13 * math.sin(math.pi * u)
                lp += c * (w - lp)
                bp += 0.5 * (lp - bp)
                v = (lp - bp * 0.6) * math.sin(math.pi * u) ** 1.6
            else:                           # chime: two soft notes a fifth apart, the second a moment later
                a = math.sin(2 * math.pi * k["hz"] * t) * math.exp(-t / k["decay"])
                t2 = t - 0.07
                b = math.sin(2 * math.pi * k["hz"] * 1.5 * t2) * math.exp(-t2 / k["decay"]) * 0.8 if t2 > 0 else 0.0
                v = (a * min(1.0, t / 0.004) + b * min(1.0, max(0.0, t2) / 0.004)
                     + 0.12 * math.sin(2 * math.pi * k["hz"] * 3 * t) * math.exp(-t / (k["decay"] * 0.4)))
            out.append(v * min(1.0, (n - i) / (sr * 0.012)))
        top = max(abs(v) for v in out) or 1.0
        return [v / top * k["peak"] for v in out]
    seed, out = 12345, []
    for i in range(n):
        t = i / sr
        seed = (seed * 1103515245 + 12345) & 0x7FFFFFFF
        noise = (seed / 0x7FFFFFFF * 2 - 1) * math.exp(-t / 0.0009) * k.get("tap", 0.55)
        ring = math.sin(2 * math.pi * k["hz"] * t) * math.exp(-t / k["decay"])
        body = math.sin(2 * math.pi * k["body"] * t) * math.exp(-t / (k["decay"] * 2.2)) * 0.45
        knock = math.sin(2 * math.pi * 170.0 * t) * math.exp(-t / 0.016) * k.get("knock", 0.3)
        fade = min(1.0, (n - i) / (sr * 0.004))
        out.append((noise + ring + body + knock) * fade)
    top = max(abs(v) for v in out) or 1.0
    return [v / top * k["peak"] for v in out]


def sfx_wav_bytes(kind: str) -> bytes:
    """A click as a mono 16-bit WAV (the preview plays these)."""
    import io as _io
    import wave
    buf = _io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SFX_SR)
        w.writeframes(b"".join(struct.pack("<h", int(max(-1.0, min(1.0, v)) * 32767)) for v in sfx_click(kind)))
    return buf.getvalue()


# ---- Your own typing sound (user, 2026-11-28: the made keystrokes did not sound
# right). A channel file like the intro / end clips. A short file is one
# keystroke, played on each letter (a little higher or lower each time); a
# longer one is a typing recording, played while each part of a prompt types
# (from a different point each time, looped if needed, faded in and out).
TYPING_KEY_MAX = 0.25        # seconds: a file this short is one keystroke
TYPING_LUFS = -32.0          # a typing recording plays this loud (the narration is at -14; -26 then -30 were loud)
TYPING_KEY_PEAK = 0.15       # a keystroke's peak
TYPING_FADE = 0.012


def typing_sound(root: Optional[Path] = None) -> dict:
    """The channel's own typing sound: {mode: "key" | "loop", file, seconds, name, made}, or {}."""
    folder = channel_root(root)
    f, meta = folder / "typing.wav", folder / "typing.json"
    if not f.is_file():
        return {}
    try:
        m = json.loads(meta.read_text(encoding="utf-8")) if meta.is_file() else {}
    except (OSError, ValueError):
        m = {}
    secs = float(m.get("seconds") or media_seconds(f))
    return {"mode": "key" if secs <= TYPING_KEY_MAX else "loop", "file": str(f), "seconds": round(secs, 3),
            "name": str(m.get("name") or "typing.wav")[:120], "made": float(m.get("made") or f.stat().st_mtime)}


def save_typing_sound(src: Path, name: str = "", root: Optional[Path] = None) -> dict:
    """Keep an uploaded typing sound for the channel: 48 kHz mono, a keystroke
    starting right away at a set peak, a recording at TYPING_LUFS."""
    folder = channel_root(root)
    folder.mkdir(parents=True, exist_ok=True)
    tmp = folder / "typing.part.wav"
    try:
        _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-vn", "-ac", "1", "-ar", "48000",
              "-af", "silenceremove=start_periods=1:start_threshold=-50dB", "-c:a", "pcm_s16le", str(tmp)])
    except Exception as e:
        tmp.unlink(missing_ok=True)
        raise YoutubeError(f"That file could not be read as sound ({str(e)[:120]}).")
    # It starts right on its first keystroke (a quiet lead-in made the sound come in
    # after the letters had started; user 2026-11-28).
    x = _wav_samples(tmp)
    top = max((abs(v) for v in x), default=0.0)
    if top > 0:
        first = next(i for i, v in enumerate(x) if abs(v) >= 0.15 * top)
        cut = max(0, first - int(0.008 * 48000))
        if cut > 0:
            trimmed = folder / "typing.trim.wav"
            _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp), "-af",
                  f"atrim=start_sample={cut},asetpts=PTS-STARTPTS", "-c:a", "pcm_s16le", str(trimmed)])
            trimmed.replace(tmp)
    secs = media_seconds(tmp)
    if secs < 0.01:
        tmp.unlink(missing_ok=True)
        raise YoutubeError("That file has no sound in it.")
    if secs > 60:
        tmp.unlink(missing_ok=True)
        raise YoutubeError("Use a typing sound up to a minute long.")
    out = folder / "typing.wav"
    if secs <= TYPING_KEY_MAX:          # one keystroke: set its peak
        r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(tmp), "-af",
                            "astats=measure_perchannel=none:measure_overall=Peak_level", "-f", "null", "-"],
                           capture_output=True, text=True)
        found = re.findall(r"Peak level dB:\s*(-?[\d.]+)", r.stderr)
        peak = float(found[-1]) if found else -6.0
        gain = 20 * math.log10(TYPING_KEY_PEAK) - peak
        _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp), "-af", f"volume={gain:.2f}dB",
              "-c:a", "pcm_s16le", str(out)])
    else:                               # a recording: set its loudness, peaks limited
        _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(tmp), "-af",
              f"loudnorm=I={TYPING_LUFS}:TP=-3:LRA=11,aresample=48000", "-ac", "1", "-c:a", "pcm_s16le", str(out)])
    tmp.unlink(missing_ok=True)
    meta = {"name": (name or Path(src).name)[:120], "seconds": round(media_seconds(out), 3), "made": time.time()}
    (folder / "typing.json").write_text(json.dumps(meta), encoding="utf-8")
    return typing_sound(root)


def remove_typing_sound(root: Optional[Path] = None) -> None:
    folder = channel_root(root)
    for name in ("typing.wav", "typing.json"):
        (folder / name).unlink(missing_ok=True)


def _wav_samples(path: Path) -> list:
    """A mono 16-bit WAV's samples as floats (-1..1)."""
    import wave
    with wave.open(str(path), "rb") as w:
        raw = w.readframes(w.getnframes())
    a = array.array("h")
    a.frombytes(raw[:len(raw) // 2 * 2])
    return [v / 32768.0 for v in a]


def _repitch(x: list, rate: float) -> list:
    """x played `rate` times as fast (linear resampling): a key a little higher or lower."""
    n = max(1, int(len(x) / rate))
    out = []
    for i in range(n):
        f = i * rate
        j = int(f)
        if j + 1 >= len(x):
            break
        out.append(x[j] + (x[j + 1] - x[j]) * (f - j))
    return out


def sfx_track(events: list, start: float, dur: float, out: Path, typing: Optional[dict] = None) -> int:
    """A mono WAV `dur` seconds long with the sounds at their moments ({t, kind
    [, dur]}, video time) in [start, start + dur). Keystrokes use the made keys,
    or the channel's own keystroke (`typing` mode "key"); with its own typing
    recording (mode "loop") a "typing" stretch plays it instead of the keys.
    Returns how many sounds went in."""
    import wave
    typing = typing if typing is not None else typing_sound()
    mode = (typing or {}).get("mode") or ""
    sounds = {k: sfx_click(k) for k in SFX_KINDS}
    if mode == "key":
        own = _wav_samples(Path(typing["file"]))
        for k, rate in (("key1", 1.0), ("key2", 1.045), ("key3", 0.96), ("space", 0.9)):
            sounds[k] = _repitch(own, rate)
    loop = _wav_samples(Path(typing["file"])) if mode == "loop" else []
    total = int(round(float(dur) * SFX_SR))
    buf = array.array("h", bytes(2 * total))     # silence; sounds are added where they play

    def add(i: int, v: float) -> None:
        buf[i] = max(-32768, min(32767, buf[i] + int(v * 32767)))
    n = 0
    for e in sorted(events or [], key=lambda x: float(x.get("t") or 0)):
        kind = e.get("kind") or "check"
        at = int(round((float(e.get("t") or 0) - float(start)) * SFX_SR))
        if kind == "typing":
            if not loop:
                continue
            length = min(int(round(float(e.get("dur") or 0) * SFX_SR)), total - max(0, at))
            if at < 0 or length <= 0:
                continue
            fade = int(TYPING_FADE * SFX_SR)
            # From the top of the recording (its first keystroke) each time, looped if needed:
            # a point picked at random could fall in a pause, so the sound began late.
            for i in range(length):
                add(at + i, loop[i % len(loop)] * min(1.0, (i + 1) / fade, (length - i) / fade))
            n += 1
            continue
        if loop and (kind.startswith("key") or kind == "space"):
            continue                      # the recording plays instead
        x = sounds.get(kind) or sounds["check"]
        if at < 0 or at >= total:
            continue
        for i, v in enumerate(x[:total - at]):
            add(at + i, v)
        n += 1
    with wave.open(str(out), "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(SFX_SR)
        w.writeframes(buf.tobytes())
    return n


def hash_unit(text: str) -> float:
    """0..1 from a string, the same every time."""
    return int(hashlib.sha1(text.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF


async def _sfx_events_async(page: Path) -> list:
    chrome = find_chrome()
    if not chrome:
        return []
    async with _Chrome(*chrome) as ch:
        await ch.open(page, 0.25)
        raw = await ch.evaluate("JSON.stringify(window.__xvSfx ? window.__xvSfx() : [])")
    return json.loads(raw or "[]")


def sfx_events(page: Path) -> list:
    """The click moments the page lists ({t, kind}, video time)."""
    return asyncio.run(_sfx_events_async(page))


def _sfx_mix(extra: Optional[list], first_input: int, total: float) -> "tuple[list, list, list]":
    """Inputs, filter chains and output labels for extra tracks mixed in at unity."""
    inputs, chains, labs = [], [], []
    for j, path in enumerate(extra or []):
        inputs += ["-i", str(path)]
        lab = f"x{j}"
        chains.append(f"[{first_input + j}:a]aformat=sample_rates=48000:channel_layouts=stereo,"
                      f"apad=whole_dur={total:.3f}[{lab}]")
        labs.append(f"[{lab}]")
    return inputs, chains, labs


def build_mux_cmd(video: Path, narration: Path, out: Path, start: float, dur: float, clips: list,
                  extra: Optional[list] = None) -> list:
    """Mux the narration. Mute clips leave it alone. 'clip' replaces it on that
    window. 'mix' sidechain-ducks the clip under the narration. `extra` tracks
    (the click sounds) are mixed in at unity."""
    audible = [c for c in clips or [] if c.get("audio") in ("clip", "mix")]
    if not audible and not extra:
        return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(video),
                "-ss", f"{float(start):.3f}", "-i", str(narration),
                "-map", "0:v:0", "-map", "1:a:0", "-c:v", "copy", "-af", "apad",
                "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2",
                "-t", f"{float(dur):.3f}", "-movflags", "+faststart", str(out)]
    inputs = ["-i", str(video), "-ss", f"{float(start):.3f}", "-i", str(narration)]
    for c in audible:
        inputs += ["-i", str(c["path"])]
    enables = []
    for c in audible:
        if c.get("audio") != "clip":
            continue
        a = float(c.get("a_offset", c["offset"]))
        b = a + float(c.get("a_show", c["show"]))
        if b - a > 0.02:
            enables.append(f"between(t,{a:.3f},{b:.3f})")
    if enables:
        narr = (f"[1:a]volume=0:enable='{'+'.join(enables)}',apad=whole_dur={float(dur):.3f},"
                f"aformat=sample_rates=48000:channel_layouts=stereo[narr]")
    else:
        narr = (f"[1:a]apad=whole_dur={float(dur):.3f},aformat=sample_rates=48000:channel_layouts=stereo[narr]")
    chains = [narr]
    mix_labs, only_labs = [], []
    for i, c in enumerate(audible):
        skip = float(c.get("src_skip") or 0)
        play = max(0.05, min(float(c.get("a_show", c["show"])), float(c.get("seconds") or c["show"])))
        delay = int(round(float(c.get("a_offset", c["offset"])) * 1000))
        lab = f"a{i}"
        chains.append(
            f"[{i + 2}:a]atrim={skip:.3f}:{skip + play:.3f},asetpts=PTS-STARTPTS{clip_sound_fades(c, play)},"
            f"adelay={delay}|{delay},"
            f"apad=whole_dur={float(dur):.3f},aformat=sample_rates=48000:channel_layouts=stereo[{lab}]")
        (only_labs if c.get("audio") == "clip" else mix_labs).append(lab)
    tails, n_in = ["[narr]"], 1
    if mix_labs:
        if len(mix_labs) == 1:
            mixbus = mix_labs[0]
        else:
            chains.append("".join(f"[{x}]" for x in mix_labs) +
                          f"amix=inputs={len(mix_labs)}:duration=longest:dropout_transition=0:normalize=0[mixbus]")
            mixbus = "mixbus"
        chains.append(f"[narr]asplit=2[nmain][nsc];[{mixbus}][nsc]sidechaincompress="
                      "threshold=0.02:ratio=8:attack=20:release=250[ducked]")
        tails, n_in = ["[nmain]", "[ducked]"], 2
    if only_labs:
        if len(only_labs) == 1:
            tails.append(f"[{only_labs[0]}]")
        else:
            chains.append("".join(f"[{x}]" for x in only_labs) +
                          f"amix=inputs={len(only_labs)}:duration=longest:dropout_transition=0:normalize=0[onlybus]")
            tails.append("[onlybus]")
        n_in += 1
    x_in, x_chains, x_labs = _sfx_mix(extra, 2 + len(audible), float(dur))
    inputs += x_in
    chains += x_chains
    tails += x_labs
    n_in += len(x_labs)
    if n_in == 1:
        chains.append(f"{tails[0]}anull[aout]")
    else:
        chains.append("".join(tails) + f"amix=inputs={n_in}:duration=first:dropout_transition=0:normalize=0[aout]")
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", ";".join(chains),
            "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-ar", "48000", "-ac", "2", "-t", f"{float(dur):.3f}", "-movflags", "+faststart", str(out)]


def build_paused_mux_cmd(video: Path, narration: Path, out: Path, clock: dict, clips: list,
                         extra: Optional[list] = None) -> list:
    """Narration stops where the intro plays and continues after it, then the end clip.

    Every narration second is present once. The intro and the end clip do not
    cover any of it.
    """
    total = float(clock.get("total") or 0)
    # The narration is read from where this stretch's first piece starts, not skipped to inside the mix (user,
    # 2026-12-09: a 4K final had 74 s with no sound). A part of a render with hidden scenes began with a new
    # slide's own voice, and its narration came in 6 s later from 153 s into the file: the mixer's first input
    # had nothing while ffmpeg read up to there, the sound's timestamps went backward and the part was written
    # with 0.03 s of sound. The join then filled the part with silence.
    narr_pieces = [x for x in clock.get("pieces") or [] if x.get("kind") == "narr"]
    seek = max(0.0, min([float(x["narr0"]) for x in narr_pieces] or [0.0]))
    inputs = ["-i", str(video)] + (["-ss", f"{seek:.3f}"] if seek > 0.0005 else []) + ["-i", str(narration)]
    audible = []
    for c in clips or []:
        mode = c.get("audio") if c.get("audio") in BOOKEND_AUDIO or c.get("audio") in ("clip", "mix", "mute") else "mute"
        if mode in ("clip", "mix") and c.get("path"):
            audible.append(c)
            inputs += ["-i", str(c["path"])]
    chains, narr_labs = [], []
    for i, piece in enumerate(clock.get("pieces") or []):
        if piece.get("kind") != "narr":
            continue
        lab = f"n{i}"
        delay = int(round(float(piece["wall0"]) * 1000))
        n0, n1 = float(piece["narr0"]) - seek, float(piece["narr1"]) - seek
        # Where the narration stops for a bookend or a video slide, and where
        # it goes on: a few milliseconds of fade so the edge cannot click.
        edges = ""
        if n1 - n0 > 4 * NARR_EDGE_FADE:
            if float(piece["wall0"]) > 0.01:
                edges += f",afade=t=in:st=0:d={NARR_EDGE_FADE:.3f}"
            if float(piece["wall0"]) + n1 - n0 < total - 0.01:
                edges += f",afade=t=out:st={n1 - n0 - NARR_EDGE_FADE:.3f}:d={NARR_EDGE_FADE:.3f}"
        chains.append(
            f"[1:a]atrim={n0:.3f}:{n1:.3f},asetpts=PTS-STARTPTS{edges},"
            f"adelay={delay}|{delay},apad=whole_dur={total:.3f},"
            f"aformat=sample_rates=48000:channel_layouts=stereo[{lab}]")
        narr_labs.append(lab)
    if len(narr_labs) > 1:
        chains.append("".join(f"[{x}]" for x in narr_labs) +
                      f"amix=inputs={len(narr_labs)}:duration=longest:dropout_transition=0:normalize=0[narr]")
    elif narr_labs:
        chains.append(f"[{narr_labs[0]}]anull[narr]")
    else:
        chains.append(f"anullsrc=r=48000:cl=stereo,atrim=0:{max(0.1, total):.3f}[narr]")
    tails, n_in = ["[narr]"], 1
    for i, c in enumerate(audible):
        skip = float(c.get("src_skip") or 0)
        play = max(0.05, min(float(c.get("a_show", c["show"])), float(c.get("seconds") or c["show"])))
        delay = int(round(float(c.get("a_offset", c["offset"])) * 1000))
        vol = 0.35 if c.get("audio") == "mix" else 1.0
        # An intro / end clip at the narration's loudness (gain_db), its peaks limited.
        gain = float(c.get("gain_db") or 0)
        level = _bookend_level_af(gain, vol) if "gain_db" in c else f"volume={vol:.2f}"
        lab = f"b{i}"
        chains.append(
            f"[{i + 2}:a]atrim={skip:.3f}:{skip + play:.3f},asetpts=PTS-STARTPTS{clip_sound_fades(c, play)},"
            f"{level},"
            f"adelay={delay}|{delay},apad=whole_dur={total:.3f},"
            f"aformat=sample_rates=48000:channel_layouts=stereo[{lab}]")
        tails.append(f"[{lab}]")
        n_in += 1
    x_in, x_chains, x_labs = _sfx_mix(extra, 2 + len(audible), total)
    inputs += x_in
    chains += x_chains
    tails += x_labs
    n_in += len(x_labs)
    if n_in == 1:
        chains.append("[narr]anull[aout]")
    else:
        chains.append("".join(tails) + f"amix=inputs={n_in}:duration=first:dropout_transition=0:normalize=0[aout]")
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", ";".join(chains),
            "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy", "-c:a", "aac", "-b:a", "192k",
            "-ar", "48000", "-ac", "2", "-t", f"{total:.3f}", "-movflags", "+faststart", str(out)]


# Where in its entrance effect the intro or the end clip itself comes in, and for how much of it (the
# effects swap their two pictures a little before the middle).
BOOK_SWAP_AT, BOOK_SWAP_SPAN = 0.3, 0.35


def bookend_overlay_items(compiled: dict, intro: Optional[dict], end: Optional[dict]) -> list:
    """Full-frame overlays for the intro and the end clip, in wall-clock time."""
    clock = compiled.get("clock") or {}
    slides = compiled.get("slides") or []
    by = {s.get("id"): s for s in slides}
    out = []

    def item(spec, window, slide_id):
        if not window or not spec or not spec.get("file"):
            return None
        slide = by.get(slide_id) or {}
        nxt = None
        for i, s in enumerate(slides):
            if s.get("id") == slide_id and i + 1 < len(slides):
                nxt = slides[i + 1]
        path = spec.get("file")
        return {"path": path, "audio": spec.get("audio") or "clip", "sound_fade": False,
                "gain_db": bookend_gain_db(spec),
                "offset": float(window["wall0"]), "show": float(window["dur"]),
                "src_skip": float(spec.get("start") or 0), "seconds": float(window["dur"]),
                "w": 1920, "h": 1080,
                "head_fade": float(slide.get("fx_dur") or 0),
                "tail": float(nxt.get("fx_dur") or 0) if nxt and nxt.get("fx_from") == slide_id else 0.0,
                "enter_style": slide.get("fx") or "",
                # (with an effect and a slide before it, the page plays that effect into the clip: see BOOK_IN in runtime.js)
                "head_swap": bool(slide.get("fx")) and float(slide.get("fx_dur") or 0) > 0.05 and float(window["wall0"]) > 0.05,
                "leave_style": (nxt.get("fx") or "") if nxt and nxt.get("fx_from") == slide_id else "",
                "fx_amp": float(slide.get("fx_amp") or 1)}

    intro_item = item(intro, clock.get("intro"), INTRO_ID)
    end_item = item(end, clock.get("end"), END_ID)
    return [x for x in (intro_item, end_item) if x]


# ---------------------------------------------------------------------------
# Stylized transitions. They overlap the two slides, so the narration clock
# does not move. Most slides keep the 0.4 s push. These fire on the way in:
# a presenter, a YouTube clip or demo-video slot, a numbered step or stat,
# or a major scene change. Presenter and media cuts always play. Steps and
# scene changes wait so two stylized transitions are at least three slides
# apart, unless one of those cuts demands it. Full is the default.
# ---------------------------------------------------------------------------

TRANSITION_MODES = ("off", "subtle", "full")
TRANSITION_DEFAULT = "full"
TRANSITION_STYLES = ("glitch", "paint", "warp", "pixel", "lightleak", "burn", "shatter",
                     "cube", "curl", "zoom", "liquid", "lightspeed", "split", "slam",
                     # 2026-12-20 (the user's transition spec: "here are the transition types I want add these
                     # transitions and make them default in additional to the others"). whipy: the whip pan up the
                     # frame. tear: a data tear wipe. glitchcut: a cut inside four frames of glitch. flythrough: the
                     # old picture recedes out of focus, the new one comes forward. titlepush: the old picture flies
                     # into the lens. chevron / chevronl: a solid chevron crosses the frame to the right / to the
                     # left. iris: two solid circles from the centre. softcut: a short blur crossfade. flash: a burn
                     # of warm light over a cut. radial: a hard cut inside a few frames of zoom blur. vanish: the old
                     # picture shrinks to the centre and fades. punch: a push through one of the old picture's own
                     # panels. dissolve: a slow cross-dissolve (dealt only between two pictures).
                     "whipy", "tear", "glitchcut", "flythrough", "titlepush", "chevron", "chevronl", "iris",
                     "softcut", "flash", "radial", "vanish", "punch", "dissolve",
                     # 2026-12-18 (user: "a couple more transitions, like a camera lens that is flipping"): cuts
                     # that read as edited by hand. lens: an iris closes to a round lens, the lens flips over and
                     # opens on the new picture. shutter: a camera shutter snaps shut and open. whip: a whip pan.
                     "lens", "shutter", "whip",
                     # 🎄 Christmas (user, 2026-12-18: "a x-mas themed transition"): a red ribbon sweeps across in
                     # falling snow. Only where it is picked for a change (gap_fx); never in the automatic lists.
                     "xmas")
# The opening's own cut (user 2026-12-02: the hook "needs to be faster paced ... have
# more animations, have incoming transition that is different than the others and
# needs to be very high fidelity"): the video comes in on a fast slam from black. It is
# never used anywhere else.
HOOK_STYLE = "slam"
# The rest of the opening's slides change on quick, varied cuts, never the same twice in a
# row (user 2026-12-03, a bug: "all of the transitions got set to slam" in the opening), and
# only every other card ("only one transition every other scene card given the pace"): the
# cards between are plain cuts. Only the snappy styles: a hook card is 1.5-3 s.
# (2026-12-20: the quick cuts of the transition spec come round after them: a zoom-blur cut, a glitch cut, a whip up.)
HOOK_CYCLE = ("glitch", "shatter", "zoom", "lightspeed", "pixel", "split", "warp", "lightleak",
              "radial", "glitchcut", "whipy")
SLIDE_FX_CHOICES = ("auto", "none") + TRANSITION_STYLES
GAP_DURS = ("short", "normal", "long")
GAP_SCALE = {"short": 0.62, "normal": 1.0, "long": 1.45}
TRANSITION_GAP = 3
INTRO_ID = "xv-intro"
END_ID = "xv-end"
BOOKEND_AUDIO = ("clip", "mute", "mix")  # clip = the video's own audio
# An intro or end clip's sound is set to the narration's loudness (user,
# 2026-11-28: the end clip came out 7 dB quieter and had to be fixed in
# DaVinci), plus the user's own adjustment ("volume", dB), with a limiter so a
# raised clip cannot clip. The preview plays it at the same level.
BOOKEND_TARGET_LUFS = -14.0          # what normalize_audio sets the narration to
BOOKEND_VOLUME_RANGE = (-12.0, 12.0)  # the user's adjustment, dB
BOOKEND_GAIN_RANGE = (-20.0, 15.0)    # the most it is turned down / up in all
BOOKEND_PEAK_LIMIT = 0.84             # -1.5 dBFS


def clip_loudness(path, start: float = 0.0, dur: Optional[float] = None, af: str = "") -> Optional[float]:
    """Integrated loudness (LUFS) of a video's sound from `start` for `dur`
    seconds (through the filters `af`, when given); None when it has no
    sound. Kept next to the file (<name>.loudness.json) until it changes."""
    path = Path(path)
    try:
        st = path.stat()
    except OSError:
        return None
    key = f"{st.st_size}:{int(st.st_mtime)}:{float(start):.2f}:{float(dur or 0):.2f}" + (f":{af}" if af else "")
    side = path.with_name(path.name + ".loudness.json")
    try:
        cache = json.loads(side.read_text(encoding="utf-8")) if side.is_file() else {}
    except (OSError, ValueError):
        cache = {}
    if key in cache:
        return cache[key]
    cmd = ["ffmpeg", "-hide_banner", "-nostats", "-ss", f"{float(start):.3f}"]
    if dur:
        cmd += ["-t", f"{float(dur):.3f}"]
    r = subprocess.run(cmd + ["-i", str(path), "-vn", "-af", (af + "," if af else "") + "ebur128", "-f", "null", "-"],
                       capture_output=True, text=True, timeout=300)
    found = re.findall(r"I:\s+(-?[\d.]+) LUFS", r.stderr)
    val = float(found[-1]) if r.returncode == 0 and found and float(found[-1]) > -69 else None
    cache[key] = val
    try:
        side.write_text(json.dumps(cache), encoding="utf-8")
    except OSError:
        pass
    return val


def bookend_volume(spec: Optional[dict]) -> float:
    """The user's adjustment (dB) on top of the match."""
    try:
        v = float((spec or {}).get("volume") or 0)
    except (TypeError, ValueError):
        v = 0.0
    lo, hi = BOOKEND_VOLUME_RANGE
    return round(max(lo, min(hi, v)), 1)


def bookend_gain_db(spec: Optional[dict]) -> float:
    """dB that brings an intro / end clip to the narration's loudness, plus the
    user's adjustment. 0 when it is off, missing, or silent."""
    dur = bookend_duration(spec)
    if dur <= 0 or not (spec or {}).get("file"):
        return 0.0
    start = float(spec.get("start") or 0)
    lufs = clip_loudness(spec["file"], start, dur)
    if lufs is None:
        return 0.0
    lo, hi = BOOKEND_GAIN_RANGE
    gain = max(lo, min(hi, BOOKEND_TARGET_LUFS - lufs))
    # The limiter takes some loudness off with the peaks it holds down: measure
    # through it once and make that up (as the voiceover's levelling does).
    after = clip_loudness(spec["file"], start, dur, _bookend_level_af(gain))
    if after is not None:
        gain = max(lo, min(hi, gain + (BOOKEND_TARGET_LUFS - after)))
    return round(max(lo, min(hi, gain + bookend_volume(spec))), 1)


def _bookend_level_af(gain_db: float, vol: float = 1.0) -> str:
    """The filters that set an intro / end clip's level in the mix."""
    return (f"volume={vol * 10 ** (gain_db / 20):.4f},"
            f"alimiter=limit={BOOKEND_PEAK_LIMIT}:attack=5:release=50:level=0")
# A chapter (a step of the video: "Number six. Admin.") always plays, first in line,
# with a strong style, longer, and a flash at the swap (user, 2026-11-27: "When we
# are going to each step the transition should be strong as that is a major chapter").
_HARD_REASONS = ("chapter", "presenter", "media-enter", "media-leave")
_REASON_ORDER = ("chapter", "presenter", "media-enter", "media-leave", "step", "scene")
CHAPTER_DUR_SCALE = 1.4      # chapter effects run this much longer than the style's own length
CHAPTER_MAX_SHARE = 0.75     # and may take more of a short chapter card
# Seconds per style at full strength. Ink, burn and the strobe wipe ("shatter",
# the stored key) are detailed effects that need time to read; light leak drifts.
# The user asked for slower transitions (2026-11-22, about 1.5x the first set),
# then "a tad faster" (2026-11-23): about 15% shorter than that, ~1.3x the first set.
# Light leak was then made quicker still, with a flash at the swap (2026-11-23).
# The strobe wipe was then made faster and steady, with no flicker (2026-11-23).
TRANSITION_DURS = {
    "glitch": 0.72, "paint": 1.15, "warp": 0.98, "pixel": 0.9,
    "lightleak": 0.75, "burn": 1.25, "shatter": 0.6,
    # Added 2026-11-25 ("much more detailed and advanced"): a cube turn, a page
    # curl, a zoom-through, a liquid morph, light-speed streaks, split panels.
    "cube": 0.95, "curl": 1.15, "zoom": 0.8, "liquid": 1.1, "lightspeed": 0.9, "split": 0.95,
    "slam": 0.42,
    "lens": 1.15, "shutter": 0.5, "xmas": 1.0,
    # 2026-12-20, the lengths the user's spec gives. A whip pan is 250 to 350 ms of travel (its first and last
    # frames are the ease into and out of the move, so the whole effect is a little longer; it was 0.55).
    "whip": 0.42, "whipy": 0.42,
    "tear": 0.26, "glitchcut": 0.14, "flythrough": 0.8, "titlepush": 0.48, "chevron": 0.48, "chevronl": 0.48,
    "iris": 0.5, "softcut": 0.2, "flash": 0.36, "radial": 0.22, "vanish": 0.4, "punch": 0.55, "dissolve": 0.7,
}
# The quick cuts keep their length in "subtle" (0.7 of 0.14 s would be three frames) and on a short slide.
TRANSITION_MIN_DUR = {"glitchcut": 0.12, "radial": 0.16, "softcut": 0.15, "tear": 0.2}
# The loud ones (user, 2026-12-20: the heavy ones "at most about one in six so the video does not turn into a wipe
# reel"): an automatic transition is one of these only when the five automatic ones before it were not.
# They take turns in this order whichever list's turn it is (a list's own heavy style marks the place where one
# may play), so each of them comes round: with each list keeping its own, the chapters' used up every turn.
HEAVY_STYLES = ("punch", "chevron", "flash", "iris", "chevronl")
HEAVY_GAP = 6
# The slow cross-dissolve is dealt only between two slides that are mostly a picture, in place of the style the
# list gives, on a plain scene or step change (the spec: "only between heavily textured stills/photos").
DISSOLVE_STYLE = "dissolve"
_PICTURE_RE = re.compile(r'class="[^"]*\b(?:toon-shot|post-fill|shot-fill|cut photo|cut footage|env-back)\b')
TRANSITION_MAX_SHARE = 0.6   # at most this share of the incoming slide
# User 2026-12-15: "Stop using the ink transition so much and light leak a lot more". The ink
# wipe ("paint") led every plain scene change and was in the chapter and clip-exit lists too.
# It is now one of eight scene changes and nowhere else; light leak is in every list, most
# often on scene changes (three of eight). The same style never plays twice in a row.
_STYLE_CYCLE = {
    # Whole-frame moves that read as a new chapter.
    # (2026-12-18: the lens flip, the shutter snap and the whip pan come round now and then, at the end of
    # each list, so the styles before them keep their turns.)
    # (2026-12-20: the styles of the transition spec are dealt in among them, the first ones early in each list
    # so a video of ordinary length shows them; the styles that were there keep their order.)
    "chapter": ("zoom", "flythrough", "lightleak", "punch", "cube", "titlepush", "burn", "chevron", "split",
                "lightspeed", "iris", "lens"),
    "presenter": ("lightleak", "softcut", "zoom", "glitch", "flash", "lightleak", "cube", "whipy", "warp", "shutter"),
    "media-enter": ("glitch", "lightleak", "tear", "lightspeed", "radial", "pixel", "zoom", "flash", "warp", "shutter"),
    "media-leave": ("lightleak", "vanish", "pixel", "split", "glitchcut", "curl", "glitch", "whip"),
    "step": ("pixel", "whipy", "lightleak", "chevronl", "cube", "tear", "split", "lightleak", "shatter", "whip", "iris"),
    "scene": ("lightleak", "flythrough", "liquid", "softcut", "warp", "lightleak", "vanish", "curl", "chevron", "burn",
              "whipy", "lightleak", "titlepush", "whip", "radial", "lens", "tear", "paint"),
}
_STEP_RE = re.compile(
    r"(?:^|[^\w])(?:step\s*#?\s*\d+|step\s+(?:one|two|three|four|five|six|seven|eight|nine|ten)|#\s*\d{1,2})\b",
    re.I)
# A chapter's first words: "Number six.", "Step 3:", "#2 Sales", "Chapter two".
_CHAPTER_OPENER_RE = re.compile(
    r"^\W*(?:number|step|chapter|part|#)\s*#?\s*(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|"
    r"eleven|twelve)\b", re.I)
_SYNTHETIC_KINDS = ("intro", "end", "video", "endcard", _cred.CREDIBILITY_KIND)
_OUTRO_RE = re.compile(r"\b(?:outro|ending|wrap-?up|closing|sign-?off|goodbye)\b", re.I)
_HOOK_RE = re.compile(r"\b(?:hook|cold[ -]?open)\b", re.I)
_SC_RE = re.compile(r'data-sc="([A-Za-z0-9_-]+)"')


def transition_mode_key(choice: Optional[str] = None, saved: Optional[str] = None) -> str:
    """off, subtle, or full. An explicit choice wins, then a saved one, then full."""
    for raw in (choice, saved):
        key = (raw or "").strip().lower()
        if key in TRANSITION_MODES:
            return key
    return TRANSITION_DEFAULT


def slide_fx_key(choice: Optional[str] = None) -> str:
    """auto, none, or a style name. Anything else is auto."""
    key = (choice or "").strip().lower()
    return key if key in SLIDE_FX_CHOICES else "auto"


def transition_duration(style: str, mode: str, dur_key: str = "normal", *, manual: bool = False) -> float:
    """Full uses the style's own length. Subtle shortens an automatic one.

    A hand-picked gap uses short / normal / long on the full length, including
    when the global setting is subtle or off.
    """
    base = TRANSITION_DURS.get(style, 0.5)
    least = TRANSITION_MIN_DUR.get(style, 0.0)
    if manual:
        return round(max(least, base * GAP_SCALE.get(gap_dur_key(dur_key), 1.0)), 3)
    if transition_mode_key(mode) == "subtle":
        return round(max(least, base * 0.70), 3)
    return base


def gap_dur_key(choice: Optional[str] = None) -> str:
    key = (choice or "").strip().lower()
    return key if key in GAP_DURS else "normal"


def boundary_key(frm: str, to: str) -> str:
    return f"{frm}>{to}"


def parse_boundary_key(key: str) -> "tuple[str, str]":
    frm, _, to = str(key or "").partition(">")
    return frm, to


def transition_intensity(mode: str) -> float:
    return {"off": 0.0, "subtle": 0.52, "full": 1.0}[transition_mode_key(mode)]


def _scene_type_of(html: str) -> str:
    """The scene object this slide is built from (house, bot, brand, …)."""
    found = [name.lower() for name in _SC_RE.findall(html or "")]
    if not found:
        return ""
    counts: dict = {}
    for name in found:
        counts[name] = counts.get(name, 0) + 1
    return max(counts, key=lambda k: (counts[k], k))


def _slide_blob(slide: dict) -> str:
    return " ".join(str(slide.get(k) or "") for k in ("text", "idea", "spoken", "at", "title"))


def slide_shows_presenter(slide: dict) -> bool:
    """The presenter is on screen as this slide starts."""
    if str(slide.get("host") or "").lower() in HOST_LAYOUTS:
        return True
    if slide.get("presenter") is True:
        return True
    try:
        t0 = float(slide.get("t0") or 0)
    except (TypeError, ValueError):
        t0 = 0.0
    for sec in slide.get("sections") or []:
        if not isinstance(sec, dict):
            continue
        if str(sec.get("layout") or "").lower() not in HOST_LAYOUTS:
            continue
        try:
            a0, a1 = float(sec.get("t0") or 0), float(sec.get("t1") or 0)
        except (TypeError, ValueError):
            continue
        if a0 <= t0 + 0.4 and a1 > t0 + 0.2:
            return True
    return False


def slide_has_media(slide: dict, media_ids: Optional[set] = None) -> bool:
    """A YouTube clip, an uploaded screen recording, an article screenshot, or a demo-video slot."""
    if media_ids and (slide.get("id") or "") in media_ids:
        return True
    if slide.get("media") or slide.get("clip") or slide.get("demo"):
        return True
    slot = str(slide.get("slot") or slide.get("media_slot") or "").strip().lower()
    if slot in ("demo", "screen", "youtube", "clip", "recording", "screencast"):
        return True
    kind = str(slide.get("kind") or "").lower()
    if kind in ("demo", "clip", "screen"):
        return True
    scene = str(slide.get("scene_type") or slide.get("visual_style") or "").lower()
    if scene in ("demo", "screen", "clip", "recording"):
        return True
    return bool(demo_note(str(slide.get("spoken") or "")))


def slide_is_step(slide: dict) -> bool:
    """A numbered step, a count, or a big stat reveal."""
    if slide.get("step") or slide.get("stat") or slide.get("count"):
        return True
    if slide.get("has_count") or slide.get("has_stat"):
        return True
    return bool(_STEP_RE.search(_slide_blob(slide)))


def slide_opens_chapter(slide: dict, prev: Optional[dict] = None) -> bool:
    """The first slide of a chapter: a chapter card, a slide whose narration opens
    a step ("Number two. Sales."), or the first slide of a new script section.
    The intro, the end clip and video slides are not chapters."""
    kind = str((slide or {}).get("kind") or "").lower()
    if kind == "chapter":
        return True
    if kind in _SYNTHETIC_KINDS or str((slide or {}).get("id") or "") in (INTRO_ID, END_ID):
        return False
    if _CHAPTER_OPENER_RE.search(str(slide.get("spoken") or slide.get("at") or "")):
        return True
    idea = str(slide.get("idea") or "").lower()
    if "chapter card" in idea or "step marker" in idea:
        return True
    if prev and str(prev.get("kind") or "").lower() not in _SYNTHETIC_KINDS:
        sk, pk = str(slide.get("section_key") or ""), str(prev.get("section_key") or "")
        if sk and pk and sk != pk:
            return True
    return False


def hook_slide_ids(slides: list) -> set:
    """The opening: the slides before the first chapter card, and any hook card, in the
    first HOOK_OPENING_S seconds. A deck with no chapter card and no hook card has no
    opening (its first slides stay as they were). The intro, the end clip and video
    slides are never part of it. (The cap came back on 2026-12-03: a first chapter card
    two minutes in made the whole first two minutes an opening.)"""
    real = [s for s in slides or [] if str(s.get("kind") or "").lower() not in _SYNTHETIC_KINDS]
    until = _hook_until(slides)
    out = set()
    for s in real:
        kind = str(s.get("kind") or "").lower()
        try:
            t0 = float(s.get("t0") or 0)
        except (TypeError, ValueError):
            continue
        if t0 >= HOOK_OPENING_S - 0.05 or kind == "chapter":
            continue
        if kind == HOOK_CARD_KIND or (until is not None and t0 < until - 0.05):
            out.add(s.get("id") or "")
    out.discard("")
    return out


def _hook_until(slides: list) -> Optional[float]:
    for slide in slides or []:
        if str(slide.get("kind") or "") == "chapter":
            try:
                return float(slide.get("t0") or 0)
            except (TypeError, ValueError):
                return 0.0
    return None


def _beat(slide: dict, hook_until: Optional[float]) -> str:
    label = f"{slide.get('section') or ''} {slide.get('section_key') or ''} {slide.get('role') or ''}"
    role = str(slide.get("role") or "").lower()
    if role in ("hook", "body", "outro"):
        return role
    if _OUTRO_RE.search(label) or str(slide.get("kind") or "") == "outro":
        return "outro"
    if str(slide.get("kind") or "") == "chapter":
        return "chapter"
    try:
        t0 = float(slide.get("t0") or 0)
    except (TypeError, ValueError):
        t0 = 0.0
    if hook_until is not None and t0 < hook_until - 0.05:
        return "hook"
    if _HOOK_RE.search(label):
        return "hook"
    return "body"


def _picture(slide: dict) -> str:
    """Kind plus the scene-object type, so a house becoming a bot is a new picture."""
    kind = str(slide.get("kind") or "slide").lower()
    scene = str(slide.get("scene_type") or slide.get("visual_style") or "").strip().lower()
    if scene in ("classic", "cinematic", "rich"):
        scene = ""
    return f"{kind}:{scene}" if scene else kind


def is_scene_change(slide: dict, prev: dict, hook_until: Optional[float] = None) -> bool:
    """A new section, hook to body, body to outro, or a different scene type."""
    sk = str(slide.get("section_key") or "")
    pk = str(prev.get("section_key") or "")
    if sk and pk and sk != pk:
        return True
    if not sk and not pk:
        ss, ps = str(slide.get("section") or ""), str(prev.get("section") or "")
        if ss and ps and ss != ps:
            return True
    if _beat(slide, hook_until) != _beat(prev, hook_until):
        return True
    return _picture(slide) != _picture(prev)


def enters_demo_clip(slide: dict, demo_ids: Optional[set] = None) -> bool:
    """A mockup demo or a screen recording. A stylized entrance would cover
    the first moments of the click, so the way in stays a cut."""
    if demo_ids and (slide.get("id") or "") in demo_ids:
        return True
    try:
        import explainer_mockup as _xm
        if _xm.is_demo_slide(slide):
            return True
    except Exception:
        if str(slide.get("kind") or "").lower() == "demo" or str(slide.get("demo") or "").strip():
            return True
    return False


# ---------------------------------------------------------------------------------------------
# Film grain on chosen slides (user, 2026-12-05: "Are there special effects we can add to the hook
# section that gives a slightly grainy effect on those slides? I want to be able to optionally turn on
# those effects on certain slides."). Off unless the user turns it on for a slide (or for the whole
# hook at once). The page draws fine speckles over the whole frame while that slide plays, the same
# ones for the same frame in the preview and in every render worker; a clip the render lays over
# the page afterwards gets a matching grain from ffmpeg.
GRAIN_LEVELS = {"light": 0.07, "medium": 0.11, "heavy": 0.16}      # how strong the grain is on the page
GRAIN_CLIP = {"light": 6, "medium": 10, "heavy": 15}              # ffmpeg's noise strength for a clip, when no plate can be made
# The look (user, 2026-12-05, of the first, even speckle: "the grain effect needs to be dispersed and unequal in
# density across the scene it can't be too evenly spread. It needs to look like an old movie"): grain thick in
# places and thin in others, dust, scratches, darker corners and a slight flicker, all made by
# static/explainer/grain.js from the frame's number alone. A clip that the render lays over the page afterwards
# gets the SAME marks: the grain layer is drawn again on a page of its own for the clip's box and stretch (a
# "plate": two small videos, the marks and how see-through they are) and laid over the clip.


def grain_plate_html(spans: list) -> str:
    """A page that draws only the grain layer (nothing else, see-through around it): __seek(t) paints the frame
    of video time t at the strength `spans` give ([{t0, t1, amount}], as compiled["grain"])."""
    js = (ASSET_DIR / "grain.js").read_text(encoding="utf-8")
    spans = [{"t0": float(s["t0"]), "t1": float(s["t1"]), "amount": float(s["amount"])} for s in spans or []]
    return ("<!doctype html><html><head><meta charset=\"utf-8\"><style>html,body{margin:0;background:transparent;"
            "overflow:hidden}#grain{position:absolute;left:0;top:0;width:1920px;height:1080px}</style></head><body>"
            "<canvas id=\"grain\" width=\"1920\" height=\"1080\"></canvas>"
            f"<script>{js}</script><script>var SPANS = {json.dumps(spans)};"
            "window.__seek = function (t) { XVGrain.paint(document.getElementById('grain'), XVGrain.frameOf(t), "
            "XVGrain.amount(SPANS, t)); };window.__ready = Promise.resolve(true);</script></body></html>")


async def _grain_plate_async(page: Path, frames: range, box: list, scale: float, rgb: Path, alpha: Path,
                             exe: str, headless_new: bool) -> None:
    """The plate page's frames `frames` (video frame numbers), the part in `box` (render pixels), as two videos:
    `rgb` (the marks) and `alpha` (how much of each shows)."""
    x, y, w, h = (int(v) for v in box)
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS),
           "-c:v", "png", "-i", "-", "-filter_complex",
           f"[0:v]format=rgba,crop={w}:{h}:{x}:{y},split[c][m];[c]format=yuv420p[rgb];[m]alphaextract,format=yuv420p[a]",
           "-map", "[rgb]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-g", "1", str(rgb),
           "-map", "[a]", "-c:v", "libx264", "-preset", "veryfast", "-crf", "14", "-g", "1", str(alpha)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)
    try:
        async with _Chrome(exe, headless_new) as ch:
            await ch.open(page, scale, transparent=True)
            for f in frames:
                ff.stdin.write(await ch.frame(f / FPS))
        ff.stdin.close()
        err = ff.stderr.read().decode("utf-8", "replace")
        if ff.wait() != 0:
            raise RuntimeError(f"grain plate: {err.strip()[-300:]}")
    finally:
        if ff.poll() is None:
            ff.kill()


def grain_plates(spans: list, clips: list, start: float, scale: float, work: Path,
                 exe: Optional[str] = None, headless_new: bool = False) -> list:
    """For build_overlay_cmd(grains=...): the page's grain for every clip in `clips` (a render's laid clips, with
    "offset" and "show" in the render's own time) that plays on a slide with grain. Each such clip's own ffmpeg
    grain is turned off (c["grain"] = 0): the plate is the same grain the page has around it. A clip keeps
    ffmpeg's plain grain when its plate cannot be made (no Chrome)."""
    want = [c for c in clips or [] if c.get("grain")]
    if not spans or not want:
        return []
    if not exe:
        chrome = find_chrome()
        if not chrome:
            return []
        exe, headless_new = chrome
    work = Path(work)
    page = work / "grain_plate.html"
    page.write_text(grain_plate_html(spans), encoding="utf-8")
    even = lambda v: int(round(v * scale / 2)) * 2      # noqa: E731
    out = []
    for n, c in enumerate(want):
        off = float(c["offset"])
        vis = float(c["show"]) + max(0.0, float(c.get("tail") or 0))
        if float(c.get("end_fade") or 0) > 0.02:    # it fades out at its own end: no grain over the empty spot after
            vis = min(vis, float(c.get("lead_left") or 0) + float(c.get("seconds") or vis))
        pane = c.get("pane") if c.get("place") not in (None, "", "full") else None
        box = [even(v) for v in pane] if pane else [0, 0, even(STAGE_W), even(STAGE_H)]
        f0 = int(round((float(start) + off) * FPS))
        count = max(1, int(round(vis * FPS)))
        rgb, alpha = work / f"grain_{n:02d}_rgb.mp4", work / f"grain_{n:02d}_a.mp4"
        try:
            asyncio.run(_grain_plate_async(page, range(f0, f0 + count), box, scale, rgb, alpha, exe, headless_new))
        except Exception as e:  # noqa: BLE001 - the clip keeps ffmpeg's plain grain
            import logging as _logging
            _logging.getLogger(__name__).warning("Grain plate for a clip not made (%s): it gets plain grain.", e)
            continue
        c["grain"] = 0
        out.append({"rgb": str(rgb), "alpha": str(alpha), "x": box[0], "y": box[1], "w": box[2], "h": box[3],
                    "t0": round(off, 3), "t1": round(off + vis, 3)})
    return out


def slide_grain_of(data: Optional[dict]) -> dict:
    """{slide id: "light" | "medium" | "heavy"} for the slides the user turned grain on for."""
    raw = (data or {}).get("slide_grain") if isinstance(data, dict) else None
    return {str(k): v for k, v in (raw or {}).items() if v in GRAIN_LEVELS} if isinstance(raw, dict) else {}


def set_slide_grain(project: "Project", ids: list, level: str) -> dict:
    """Turn the grain on (light, medium, heavy) or off ("off") for these slides."""
    level = (level or "off").strip().lower()
    if level not in GRAIN_LEVELS and level != "off":
        raise ValueError("Grain is off, light, medium or heavy.")
    with project.lock:
        cur = slide_grain_of(project.data)
        for sid in ids or []:
            sid = str(sid or "").strip()
            if not sid:
                continue
            if level == "off":
                cur.pop(sid, None)
            else:
                cur[sid] = level
        project.data["slide_grain"] = cur
    project.save()
    return cur


# 🧱 2D surfaces (user, 2026-12-20: "the 2D looks too much like a slide and not a scene ... more grit, texture,
# and style"): the slides and 2D scenes of a video sit on one textured surface with its own type and colours
# (static/explainer/surface.js makes the textures; design.css html.surf-<name> is the look). Navy = as before.
# A scene can override it (slide_surfaces); with none, it uses this one.
# paper = Scrapbook, chalk = Chalkboard, slate = Archive slate, lab = Ultra modern, film = Old film (user,
# 2026-12-20: "there should be several and they need to be well thought out e.g. scrapbook, chalkboard, ultra
# modern, old film").
# 2026-12-20 later, the user's eight named styles (four reference episodes each with its own look): slate =
# chalkboard-investigative-doc, lab = charcoal-mint-cyber-retention, and six more: redplate (gritty-redplate-news-doc),
# noir (noir-crt-sci-fi-wireframe), grunge (grunge-collage-macro-3d), glass (glassmorphic-3d-tech), dotgrid
# (slate-cyan-dotgrid-hybrid), mint (paper-mint-splitscreen-saas).
SURFACES = ("navy", "paper", "chalk", "slate", "lab", "film", "redplate", "noir", "grunge", "glass", "dotgrid", "mint")
SURFACE_DEFAULT = "navy"


def surface_key(data: Optional[dict]) -> str:
    got = str((data or {}).get("surface") or "")
    return got if got in SURFACES else SURFACE_DEFAULT


# A scene can wear its own surface (project.json "slide_surfaces": {slide id: surface}). Missing, or set back to
# default / inherit, means the whole video's surface. Navy is a real choice: it is how a scene on a slate video
# goes back to the clean face.
_SURFACE_INHERIT = frozenset(("", "default", "inherit", "video"))
CHALK_ICON_SURFACES = frozenset(("slate", "lab", "chalk"))        # the boards: an icon on them is drawn in white chalk


def slide_surfaces_of(data: Optional[dict]) -> dict:
    """{slide id: surface} for scenes that do not follow the whole video."""
    raw = (data or {}).get("slide_surfaces") if isinstance(data, dict) else None
    if not isinstance(raw, dict):
        return {}
    out = {}
    for k, v in raw.items():
        sid, name = str(k or "").strip(), str(v or "").strip().lower()
        if sid and name in SURFACES:
            out[sid] = name
    return out


def slide_surface_name(data: Optional[dict], slide_id: str) -> str:
    """The surface one scene renders with: its own override, or the whole video's surface."""
    sid = str(slide_id or "").strip()
    overrides = slide_surfaces_of(data)
    if sid in overrides:
        return overrides[sid]
    return surface_key(data)


def set_slide_surfaces(project: "Project", ids: list, surface) -> dict:
    """Give these scenes their own surface, or clear it so they use the video's again."""
    raw = str(surface or "").strip().lower() if surface is not None else ""
    clear = raw in _SURFACE_INHERIT
    if not clear and raw not in SURFACES:
        raise ValueError("Unknown surface.")
    with project.lock:
        cur = slide_surfaces_of(project.data)
        for sid in ids or []:
            sid = str(sid or "").strip()
            if not sid:
                continue
            if clear:
                cur.pop(sid, None)
            else:
                cur[sid] = raw
        if cur:
            project.data["slide_surfaces"] = cur
        else:
            project.data.pop("slide_surfaces", None)
    project.save()
    return dict(cur)


def stamp_slide_surfaces(html: str, surfaces: Optional[dict]) -> str:
    """Mark each overridden scene's <section> with data-surface and class surf-<name>.

    A scene with no override is left alone, so the page keeps the whole video's surface for it.
    Stamping again with the same map does not stack classes.
    """
    surfaces = slide_surfaces_of({"slide_surfaces": surfaces or {}})
    if not html or not surfaces:
        return html or ""

    def _tag(tag: str, name: str) -> str:
        tag = re.sub(r'\sdata-surface="[^"]*"', "", tag)

        def cls(m):
            keep = [c for c in m.group(1).split() if not c.startswith("surf-")]
            return f' class="{" ".join(keep)}"' if keep else ""

        tag = re.sub(r'\sclass="([^"]*)"', cls, tag, count=1)
        if 'class="' in tag:
            tag = tag.replace('class="', f'class="surf-{name} ', 1)
        else:
            tag = tag.replace("<section", f'<section class="surf-{name}"', 1)
        return (tag[:-1] + f' data-surface="{name}">') if tag.endswith(">") else tag

    def repl(m):
        name = surfaces.get(m.group(1) or "")
        if not name:
            return m.group(0)
        return _tag(m.group(0), name)

    return re.sub(r'<section\b[^>]*\bid="([^"]+)"[^>]*>', repl, html)


def glass_on(data: Optional[dict]) -> bool:
    """🪟 Glass panels (user, 2026-12-10: "a more semi transparent (glassy) look to graphics on slides and
    even 2D scenes"): cards, chips and labels let what is behind them show through, frosted. On unless the
    project turns it off ("glass": false)."""
    return (data or {}).get("glass", True) is not False


def hud_label_on(data: Optional[dict]) -> bool:
    """The section label in the top left corner (user, 2026-12-18: "take all of scene titles way on top
    away from the entire video"). On unless the project turns it off ("hud_label": false). Only the page
    hides it: no scene is rebuilt, redrawn or re-animated."""
    return (data or {}).get("hud_label", True) is not False


def slide_sfx_off_of(data: Optional[dict]) -> list:
    """The slides whose click sounds the user turned off (user, 2026-12-09: Revise was asked to "remove the
    sound effects for this slide" and had no way to: "revise with claude rarely works e.g. ... no sound
    changes")."""
    raw = (data or {}).get("slide_sfx_off") if isinstance(data, dict) else None
    return sorted({str(i) for i in raw if i}) if isinstance(raw, list) else []


def set_slide_sfx(project: "Project", ids: list, on: bool) -> list:
    """Click sounds on or off for these slides (checks, list ticks, clicks, typing, corner graphics)."""
    with project.lock:
        cur = set(slide_sfx_off_of(project.data))
        for sid in ids or []:
            sid = str(sid or "").strip()
            if sid:
                (cur.discard if on else cur.add)(sid)
        project.data["slide_sfx_off"] = sorted(cur)
    project.save()
    return sorted(cur)


def plays_3d_ids(project: "Project") -> set:
    """The slides that play as 3D scenes in a 3D look: the user set them to 3D scene, or their scene is
    built and they are not set to Slide. (Cheap: no check of whether a built scene is out of date.)"""
    try:
        if project_look(project) not in THREE_LOOKS:
            return set()
    except Exception:  # noqa: BLE001
        return set()
    data = project.data or {}
    picks = data.get("scenes3d_pick") or {}
    ids = {str(k) for k, v in picks.items() if v == "scene"}
    for k, rec in (data.get("scenes3d") or {}).items():
        if isinstance(rec, dict) and rec.get("spec") and not rec.get("keep") and picks.get(k) != "slide":
            ids.add(str(k))
    return ids


def demo_ids_of(data: Optional[dict]) -> set:
    """Slides whose clip is a demo capture or an uploaded screen recording."""
    ids = set()
    for clip in load_youtube(data).get("clips") or []:
        if (clip.get("slide") and clip.get("status") in ("ready", "placeholder")
                and clip.get("source") in ("demo", "upload")):
            ids.add(clip["slide"])
    return ids


def detect_transition_reasons(slide: dict, prev: Optional[dict], *,
                              media_ids: Optional[set] = None,
                              hook_until: Optional[float] = None,
                              chapter: Optional[bool] = None,
                              demo_ids: Optional[set] = None) -> list:
    """Why a stylized transition would play on the way into `slide`.

    Empty when there is no previous slide, and empty on the way into a demo
    clip (the entrance would cover the first moments of the recording).
    Order is the priority order. `chapter` overrides slide_opens_chapter
    (the planner looks past the intro and video slides for the section the
    slide follows).
    """
    if not prev:
        return []
    if enters_demo_clip(slide, demo_ids):
        return []
    reasons = []
    if chapter is None:
        chapter = slide_opens_chapter(slide, prev)
    if chapter:
        reasons.append("chapter")
    if slide_shows_presenter(slide) and not slide_shows_presenter(prev):
        reasons.append("presenter")
    here, was = slide_has_media(slide, media_ids), slide_has_media(prev, media_ids)
    if here and not was:
        reasons.append("media-enter")
    if was and not here:
        reasons.append("media-leave")
    if slide_is_step(slide):
        reasons.append("step")
    if is_scene_change(slide, prev, hook_until):
        reasons.append("scene")
    return reasons


def slide_is_picture(slide: Optional[dict], picture_ids: Optional[set] = None) -> bool:
    """Mostly a picture: a photo, a picture in a spot, a drawn shot, a post's screenshot, b-roll under it."""
    if not slide:
        return False
    if picture_ids and (slide.get("id") or "") in picture_ids:
        return True
    if slide.get("picture") is True or slide.get("photo") is True:
        return True
    return bool(_PICTURE_RE.search(str(slide.get("html") or "")))


def picture_ids_of(data: Optional[dict], html: str = "") -> set:
    """The slides of a video that are mostly a picture: one the user added (a photo in a spot, a picture), b-roll
    behind the slide, and the sections of the page that hold a picture spot, a drawn shot or a post's screenshot."""
    data = data or {}
    out = set()
    for key in (data.get("photos") or {}):
        out.add(str(key).split(":", 1)[0])
    for name in ("pictures", "broll"):
        got = data.get(name)
        if isinstance(got, dict):
            out.update(str(k) for k, v in got.items() if v)
    for m in re.finditer(r'<section\b[^>]*\bid="([^"]+)"[^>]*>(.*?)</section>', html or "", re.S):
        if _PICTURE_RE.search(m.group(2)):
            out.add(m.group(1))
    return out


def _blank_event(slide: dict, index: int, reasons: list, blocked: str, frm: str = "") -> dict:
    try:
        t0 = round(float(slide.get("t0") or 0), 3)
    except (TypeError, ValueError):
        t0 = 0.0
    return {"id": slide.get("id") or "", "index": index, "t": t0, "frm": frm, "style": "", "dur": 0.0,
            "amp": 0.0, "dur_key": "normal", "reason": "", "reasons": list(reasons), "blocked": blocked,
            "origin": "held" if blocked == "spacing" else ("manual" if blocked == "none" else ""),
            "chapter": "chapter" in (reasons or [])}


def normalize_gaps(raw) -> dict:
    """Boundary choices keyed `from>to`. A value may be a style string or {fx, dur}."""
    out = {}
    if not isinstance(raw, dict):
        return out
    for key, val in raw.items():
        frm, to = parse_boundary_key(key)
        if not frm or not to:
            continue
        if isinstance(val, str):
            fx, dur = slide_fx_key(val), "normal"
        elif isinstance(val, dict):
            fx, dur = slide_fx_key(val.get("fx")), gap_dur_key(val.get("dur"))
        else:
            continue
        if fx == "auto":
            continue
        out[boundary_key(frm, to)] = {"fx": fx, "dur": dur}
    return out


def migrate_slide_fx(slides: list, slide_fx: Optional[dict]) -> dict:
    """Old per-slide choices belong on the boundary into that slide."""
    gaps = {}
    ids = [s.get("id") or "" for s in slides or []]
    for i in range(1, len(ids)):
        choice = slide_fx_key((slide_fx or {}).get(ids[i]))
        if choice == "auto":
            continue
        gaps[boundary_key(ids[i - 1], ids[i])] = {"fx": choice, "dur": "normal"}
    return gaps


def resolve_gaps(slides: list, data: Optional[dict] = None, *,
                 gaps: Optional[dict] = None, slide_fx: Optional[dict] = None) -> dict:
    """Saved boundary choices, with any older per-slide choice filled in."""
    if data is not None and gaps is None:
        gaps = (data or {}).get("gap_fx")
        slide_fx = (data or {}).get("slide_fx")
    out = normalize_gaps(gaps)
    for key, val in migrate_slide_fx(slides, slide_fx).items():
        out.setdefault(key, val)
    return out


def _gap_choice(prev: Optional[dict], slide: dict, overrides: dict, gaps: dict):
    """(fx, dur_key, manual) for the boundary into `slide`."""
    if prev:
        found = gaps.get(boundary_key(prev.get("id") or "", slide.get("id") or ""))
        if found:
            return found["fx"], found["dur"], True
    legacy = slide_fx_key(overrides.get(slide.get("id")))
    if legacy != "auto":
        return legacy, "normal", True
    return "auto", "normal", False


def plan_slide_transitions(slides: list, *, mode: str = "full", overrides: Optional[dict] = None,
                           gaps: Optional[dict] = None, media_ids: Optional[set] = None,
                           demo_ids: Optional[set] = None,
                           gap: int = TRANSITION_GAP, picture_ids: Optional[set] = None) -> list:
    """One record per slide. `style` is empty when this entrance stays a plain cut.

    Presenter and media entrances and exits always play, even back to back.
    A step or a scene change plays only when the previous stylized transition
    was at least `gap` slides earlier. A hand-picked style on the boundary
    always plays: it ignores that spacing and the global off / subtle / full
    setting. `none` on the boundary plays nothing.

    An automatic style is never the one before it, and never one of HEAVY_STYLES
    unless the HEAVY_GAP - 1 automatic ones before it were not (the list's next
    style that fits plays). Between two slides that are mostly a picture
    (`picture_ids`, or the slide's own markup) a plain scene or step change is the
    slow cross-dissolve.
    """
    mode = transition_mode_key(mode)
    overrides = overrides or {}
    gaps = normalize_gaps(gaps)
    hook_until = _hook_until(slides)
    hook_ids = hook_slide_ids(slides)
    events, last, counts = [], -10 ** 6, {}
    real = None       # the last slide that is not the intro, the end clip or a video slide
    hook_n, hook_prev = 0, ""      # the opening's transitions so far, and the last one's style
    auto_prev = ""                 # the style of the last transition that played (hand-picked ones too)
    hook_k = 0                     # the opening's cards so far (the first slams in)
    auto_n, heavy_at = 0, -10 ** 6  # automatic transitions so far, and which of them was the last heavy one
    heavy_n = 0                     # the heavy ones so far (they take turns)
    pos = -1                        # scenes so far, for the spacing (the parts of a split scene count as one)
    for i, slide in enumerate(slides or []):
        pos += 0 if slide.get("part") else 1
        prev = slides[i - 1] if i else None
        frm = (prev or {}).get("id") or ""
        choice, dur_key, manual = _gap_choice(prev, slide, overrides, gaps)
        chapter = bool(i) and slide_opens_chapter(slide, real)
        if str(slide.get("kind") or "").lower() not in _SYNTHETIC_KINDS:
            real = slide
        reasons = detect_transition_reasons(slide, prev, media_ids=media_ids, hook_until=hook_until,
                                            chapter=chapter, demo_ids=demo_ids)
        # A demo clip stays a cut, including a hand-picked entrance: the effect
        # would cover the first moments of the recording.
        if i and enters_demo_clip(slide, demo_ids):
            events.append(_blank_event(slide, i, reasons, "demo", frm))
            continue
        # ✂️ The next shot of a scene that was split: a plain cut, as it was inside the scene (a transition the
        # user picks there plays).
        if i and slide.get("part") and not manual:
            events.append(_blank_event(slide, i, reasons, "part", frm))
            continue
        # The opening: each slide slams in (the first from black), back to back. A
        # presenter or media entrance keeps its own tuned effect.
        if (slide.get("id") in hook_ids and not manual and mode != "off"
                and not enters_demo_clip(slide, demo_ids)
                and not any(r in _HARD_REASONS and r != "chapter" for r in reasons)):
            hook_k += 1
            if i > 0 and hook_k % 2 == 0:      # every other card: a plain cut (the pace)
                events.append(_blank_event(slide, i, reasons + ["hook"], "spacing", frm))
                continue
            if i == 0:                         # the video comes in on the slam, from black
                style, reason, dur_key = HOOK_STYLE, "hook-open", "normal"
            else:                              # then quick, varied cuts, never twice in a row
                style = HOOK_CYCLE[hook_n % len(HOOK_CYCLE)]
                if style == hook_prev:
                    style = HOOK_CYCLE[(hook_n + 1) % len(HOOK_CYCLE)]
                hook_n += 1
                reason, dur_key = "hook", "short"
            hook_prev = auto_prev = style
            auto_n += 1
            dur = transition_duration(style, mode, dur_key)
            amp = transition_intensity(mode)
            try:
                t0 = round(float(slide.get("t0") or 0), 3)
                span = float(slide.get("t1") or 0) - t0
            except (TypeError, ValueError):
                t0, span = 0.0, 0.0
            if span > 0:
                dur = round(min(dur, max(0.3, span * TRANSITION_MAX_SHARE)), 3)
            dur = max(dur, TRANSITION_MIN_DUR.get(style, 0.0))
            events.append({"id": slide.get("id") or "", "index": i, "t": t0, "frm": frm, "style": style,
                           "dur": dur, "amp": amp, "dur_key": dur_key, "reason": reason, "reasons": reasons + ["hook"],
                           "blocked": "", "origin": "auto", "chapter": False})
            last = pos
            continue
        if i == 0 or (manual and choice == "auto"):
            events.append(_blank_event(slide, i, reasons, "first" if i == 0 else "", frm))
            continue
        if manual and choice == "none":
            events.append(_blank_event(slide, i, reasons, "none", frm))
            continue
        if manual and choice in TRANSITION_STYLES:
            style, reason = choice, "manual"
        elif mode == "off":
            events.append(_blank_event(slide, i, reasons, "off", frm))
            continue
        elif not reasons:
            events.append(_blank_event(slide, i, reasons, "", frm))
            continue
        else:
            primary = next(r for r in _REASON_ORDER if r in reasons)
            hard = primary in _HARD_REASONS
            if not hard and pos - last < gap:
                events.append(_blank_event(slide, i, reasons, "spacing", frm))
                continue
            n = counts.get(primary, 0)
            counts[primary] = n + 1
            cycle = _STYLE_CYCLE[primary]
            reason, dur_key = primary, "normal"
            # never the same automatic style twice in a row, and a heavy one only now and then: the list's
            # next style that fits plays, and the list goes on from there
            for skip in range(len(cycle)):
                style = cycle[(n + skip) % len(cycle)]
                if style != auto_prev and not (style in HEAVY_STYLES and auto_n - heavy_at < HEAVY_GAP):
                    counts[primary] = n + skip + 1
                    break
            if (primary in ("scene", "step") and auto_prev != DISSOLVE_STYLE
                    and slide_is_picture(slide, picture_ids) and slide_is_picture(prev, picture_ids)):
                style = DISSOLVE_STYLE            # picture to picture: the slow cross-dissolve
            if style in HEAVY_STYLES:
                style = HEAVY_STYLES[heavy_n % len(HEAVY_STYLES)]
                if style == auto_prev:
                    heavy_n += 1
                    style = HEAVY_STYLES[heavy_n % len(HEAVY_STYLES)]
                heavy_n += 1
                heavy_at = auto_n
            auto_n += 1
        dur = transition_duration(style, mode, dur_key, manual=manual and reason == "manual")
        amp = 1.0 if reason == "manual" else transition_intensity("full" if mode == "off" else mode)
        if chapter:       # a hand-picked style on a chapter keeps its look and gets the chapter's weight
            dur = round(dur * CHAPTER_DUR_SCALE, 3)
            amp = 1.0
        try:
            t0 = round(float(slide.get("t0") or 0), 3)
            span = float(slide.get("t1") or 0) - t0
        except (TypeError, ValueError):
            t0, span = 0.0, 0.0
        if span > 0:      # a short slide still shows its content after the effect
            share = CHAPTER_MAX_SHARE if chapter else TRANSITION_MAX_SHARE
            dur = round(min(dur, max(0.35, span * share)), 3)
        dur = max(dur, TRANSITION_MIN_DUR.get(style, 0.0))
        events.append({"id": slide.get("id") or "", "index": i, "t": t0, "frm": frm, "style": style,
                       "dur": dur, "amp": amp, "dur_key": dur_key, "reason": reason, "reasons": reasons,
                       "blocked": "", "origin": "manual" if reason == "manual" else "auto",
                       "chapter": chapter})
        auto_prev = style
        last = pos
    return events


def _stamp_fx_html(html: str, sid: str, ev: dict) -> str:
    sid_esc = _html.escape(sid, quote=True)
    needle = f'id="{sid_esc}"'
    idx = html.find(needle)
    if idx < 0 or not ev.get("style"):
        return html
    extra = (f' data-fx="{ev["style"]}" data-fx-dur="{float(ev["dur"]):.3f}" '
             f'data-fx-amp="{float(ev["amp"]):.3f}" '
             f'data-fx-why="{_html.escape(ev.get("reason") or "", quote=True)}"'
             + (' data-fx-chapter="1"' if ev.get("chapter") else ""))
    at = idx + len(needle)
    return html[:at] + extra + html[at:]


def apply_transition_plan(compiled: dict, *, mode: str = "full", overrides: Optional[dict] = None,
                          gaps: Optional[dict] = None, media_ids: Optional[set] = None,
                          demo_ids: Optional[set] = None, picture_ids: Optional[set] = None,
                          films: Optional[list] = None) -> dict:
    """Write the chosen effect onto each slide and into the section tag.

    `films`: the slides one 3D shot plays over, a list for each film (explainer_freescene). Nothing cuts inside a
    film, and an automatic effect does not play as it comes in (user, 2026-12-27, of the hook: "way too colorful
    way too bright": the light leak and the pixel sweep lay over the shot). A picked one still brings it in.

    The slide text is not rewritten. An empty style leaves the layered move
    the runtime plays on an ordinary change ("off" keeps a plain push).
    """
    compiled["transition_mode"] = transition_mode_key(mode)
    slides = compiled.get("slides") or []
    html = compiled.get("html") or ""
    pictures = set(picture_ids or ()) | picture_ids_of(None, html)
    events = plan_slide_transitions(slides, mode=mode, overrides=overrides, gaps=gaps, media_ids=media_ids,
                                    demo_ids=demo_ids, picture_ids=pictures)
    first = {str(f[0]) for f in films or [] if f}
    inside = {str(sid) for f in films or [] for sid in f[1:]}
    events = [_blank_event(slides[ev["index"]], ev["index"], ev.get("reasons") or [], "film", ev.get("frm") or "")
              if ev.get("style") and (ev["id"] in inside or (ev["id"] in first and ev.get("origin") != "manual")) else ev
              for ev in events]
    fired = []
    if (compiled.get("clock") or {}).get("end_fade"):
        # The last scene fades out and the end clip starts after a pause: no effect between them.
        events = [ev for ev in events if ev.get("id") != END_ID]
    by_id = {ev["id"]: ev for ev in events}
    for meta in slides:
        ev = by_id.get(meta.get("id")) or {}
        meta["fx"] = ev.get("style") or ""
        meta["fx_dur"] = float(ev.get("dur") or 0)
        meta["fx_amp"] = float(ev.get("amp") or 0)
        meta["fx_reason"] = ev.get("reason") or ""
        meta["fx_reasons"] = list(ev.get("reasons") or [])
        meta["fx_blocked"] = ev.get("blocked") or ""
        meta["fx_origin"] = ev.get("origin") or ""
        meta["fx_from"] = ev.get("frm") or ""
        meta["fx_dur_key"] = ev.get("dur_key") or "normal"
        meta["fx_chapter"] = bool(ev.get("chapter")) and bool(ev.get("style"))
        if ev.get("style") and not str(meta.get("id") or "").startswith("xv-"):
            html = _stamp_fx_html(html, meta.get("id") or "", ev)
            fired.append(ev)
        elif ev.get("style"):
            fired.append(ev)
    # The runtime pushes the camera in on the opening's slides and punches each reveal.
    for sid in hook_slide_ids(slides):
        html = _stamp_attr_html(html, sid, 'data-beat="hook"')
    for meta in slides:
        meta["hook"] = meta.get("id") in hook_slide_ids(slides)
    compiled["html"] = html
    compiled["transitions"] = fired
    return compiled


def _stamp_attr_html(html: str, sid: str, attr: str) -> str:
    """Add `attr` to the section tag of slide `sid` (once)."""
    needle = f'id="{_html.escape(sid, quote=True)}"'
    idx = html.find(needle)
    if idx < 0:
        return html
    end = html.find(">", idx)
    if end > 0 and attr.split("=")[0] in html[idx:end]:
        return html
    at = idx + len(needle)
    return html[:at] + " " + attr + html[at:]


def media_ids_of(data: Optional[dict]) -> set:
    """Slides that have a clip, an article screenshot, or a demo-video placeholder."""
    ids = set()
    for clip in load_youtube(data).get("clips") or []:
        if clip.get("slide") and clip.get("status") in ("ready", "placeholder"):
            ids.add(clip["slide"])
    raw = (data or {}).get("articles") if isinstance(data, dict) else None
    if isinstance(raw, dict):
        raw = raw.get("items")
    for art in raw or []:
        if isinstance(art, dict) and art.get("slide"):
            ids.add(art["slide"])
    return ids


def format_trim(seconds: float) -> str:
    """Seconds the scrubber can send back through parse_timecode unchanged."""
    return f"{max(0.0, float(seconds)):.3f}"


def clamp_trim(start, end, duration: float) -> "tuple[float, float]":
    """In/out inside the file, at least 0.2 s. This is what the scrubber stores."""
    dur = max(0.0, float(duration or 0))
    a = max(0.0, float(start or 0))
    b = dur if end is None or end == "" else float(end)
    if dur:
        a = min(a, max(0.0, dur - 0.2))
        b = min(max(b, a + 0.2), dur)
    else:
        b = max(b, a + 0.2)
    return round(a, 3), round(b, 3)


def channel_root(path: Optional[Path] = None) -> Path:
    """Where the reusable intro and end clip live, shared by every project."""
    env = os.environ.get("SCRIPTCRAFT_CHANNEL_DIR", "").strip()
    return Path(path or env or (Path.home() / ".scriptcraft" / "channel")).expanduser()


def _bookend_meta_path(kind: str, root: Path) -> Path:
    return root / f"{kind}.json"


# The channel's photo (user, 2026-12-04, of the subscribe slide's round "AR" mark: "use this photo where
# the logo shows AR"): one picture in the channel folder, shown in the channel card of every video's
# subscribe slide. It stays on this computer (the channel folder), like the intro and the end clip.
CHANNEL_PHOTO = "photo.jpg"
CHANNEL_PHOTO_PX = 512
_CHANNEL_PHOTO_URI: dict = {}


def channel_photo_path(root: Optional[Path] = None) -> Path:
    return channel_root(root) / CHANNEL_PHOTO


def save_channel_photo(src: Path, root: Optional[Path] = None) -> dict:
    """Keep `src` as the channel's photo: its middle square, CHANNEL_PHOTO_PX wide, as a JPEG."""
    from PIL import Image, ImageOps
    try:
        with Image.open(str(src)) as im:
            im = ImageOps.exif_transpose(im).convert("RGB")
            side = min(im.size)
            left, top = (im.width - side) // 2, (im.height - side) // 2
            im = im.crop((left, top, left + side, top + side)).resize((CHANNEL_PHOTO_PX, CHANNEL_PHOTO_PX), Image.LANCZOS)
            out = channel_photo_path(root)
            out.parent.mkdir(parents=True, exist_ok=True)
            im.save(str(out), "JPEG", quality=90)
    except (OSError, ValueError) as e:
        raise ValueError("That file is not a picture this app can read (use a JPG or PNG).") from e
    return {"file": str(out), "stamp": out.stat().st_mtime}


def remove_channel_photo(root: Optional[Path] = None) -> None:
    try:
        channel_photo_path(root).unlink()
    except OSError:
        pass


def channel_photo_uri(size: int = 264, root: Optional[Path] = None) -> str:
    """The channel's photo as a small data: URI for the page ('' when there is none)."""
    path = channel_photo_path(root)
    try:
        st = path.stat()
    except OSError:
        return ""
    key = (str(path), st.st_mtime, st.st_size, int(size))
    if key not in _CHANNEL_PHOTO_URI:
        from PIL import Image
        try:
            with Image.open(str(path)) as im:
                im = im.convert("RGB").resize((int(size), int(size)), Image.LANCZOS)
                buf = io.BytesIO()
                im.save(buf, "JPEG", quality=88)
        except (OSError, ValueError):
            return ""
        _CHANNEL_PHOTO_URI.clear()
        _CHANNEL_PHOTO_URI[key] = "data:image/jpeg;base64," + base64.b64encode(buf.getvalue()).decode("ascii")
    return _CHANNEL_PHOTO_URI[key]


def load_channel_bookend(kind: str, root: Optional[Path] = None) -> dict:
    """The saved channel intro or end clip, or an empty record."""
    kind = "end" if kind == "end" else "intro"
    folder = channel_root(root)
    meta_path = _bookend_meta_path(kind, folder)
    meta = {}
    if meta_path.is_file():
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
        except Exception:
            meta = {}
    if not isinstance(meta, dict):
        meta = {}
    video = folder / f"{kind}.mp4"
    return {"kind": kind, "file": str(video) if video.is_file() else "",
            "start": float(meta.get("start") or 0), "end": meta.get("end"),
            "audio": meta.get("audio") if meta.get("audio") in BOOKEND_AUDIO else "clip",
            "label": meta.get("label") or ("Intro" if kind == "intro" else "End clip"),
            "seconds": float(meta.get("seconds") or 0), "stamp": float(meta.get("stamp") or 0)}


def save_channel_bookend(kind: str, src: Optional[Path] = None, *, start=0, end=None,
                         audio: str = "clip", label: str = "", root: Optional[Path] = None,
                         probe=None) -> dict:
    """Copy a video into the channel folder, or just update its trim."""
    kind = "end" if kind == "end" else "intro"
    folder = channel_root(root)
    folder.mkdir(parents=True, exist_ok=True)
    video = folder / f"{kind}.mp4"
    if src is not None:
        src = Path(src)
        if src.suffix.lower() not in UPLOAD_EXTS and src.suffix.lower() != ".mp4":
            raise YoutubeError("Upload an mp4, mov, webm or m4v.")
        if src.resolve() != video.resolve():
            shutil.copyfile(src, video)
    info = (probe or probe_video)(video) if video.is_file() else {}
    dur = float((info or {}).get("seconds") or 0)
    a, b = clamp_trim(start, end, dur or 0.2)
    # A new file gets a new stamp: a video's own trim of the old clip no longer applies to it
    # (user, 2026-12-03: "make sure the newly uploaded intro clip is the same one moving forward").
    stamp = time.time() if src is not None else load_channel_bookend(kind, root).get("stamp") or 0
    rec = {"start": a, "end": b, "audio": audio if audio in BOOKEND_AUDIO else "clip",
           "label": (label or "")[:80], "seconds": dur, "stamp": stamp}
    _bookend_meta_path(kind, folder).write_text(json.dumps(rec), encoding="utf-8")
    return {**rec, "kind": kind, "file": str(video) if video.is_file() else ""}


# The channel intro can open with one short HeyGen line, then the existing intro.
# The line is configurable. The short clip and the joined file are cached in the
# channel folder and reused. Real HeyGen output is never invented here: without
# a clip from the avatar tool, nothing is written.
# The music intro and this disclosure are separate switches. Disclosure stays on
# by default so turning the music intro off does not drop the digital-twin line.
# When the music intro is off, only the short clip plays. When both are on, the
# joined file plays (disclosure, then the music).
INTRO_DISCLOSURE_DEFAULT = "I'm Roz's digital twin."
INTRO_DISCLOSURE_CLIP = "intro_disclosure.mp4"
INTRO_WITH_DISCLOSURE = "intro_with_disclosure.mp4"
INTRO_DISCLOSURE_META = "intro_disclosure.json"
INTRO_DISCLOSURE_COMMAND = "python3 scriptcraft-app-v3/explainer_video.py make-intro-disclosure"
INTRO_DISCLOSURE_BUTTON = "Make disclosure intro"


def intro_disclosure_line(text=None) -> str:
    """The spoken disclosure. Blank or missing uses the default."""
    spoken = " ".join(str(text if text is not None else "").split())
    return spoken or INTRO_DISCLOSURE_DEFAULT


# Music sting after the hook. Off unless this episode turns it on.
INCLUDE_INTRO_DEFAULT = False
# Short "I'm Roz's digital twin" line. On unless this episode turns it off.
INCLUDE_DISCLOSURE_DEFAULT = True
_OFF_VALUES = ("0", "off", "false", "no")


def _flag_on(value, default: bool) -> bool:
    """A stored on/off flag. None or blank uses `default`."""
    if value is None or value == "":
        return default
    if isinstance(value, str):
        return value.strip().lower() not in _OFF_VALUES
    return bool(value)


def include_intro_on(value=None) -> bool:
    """Whether this episode plays the channel music intro after the hook. Default off."""
    return _flag_on(value, INCLUDE_INTRO_DEFAULT)


def include_disclosure_on(value=None) -> bool:
    """Whether this episode plays the short digital-twin disclosure. Default on.

    Independent of the music intro. When the intro is also on and the joined
    file is cached, that file plays (disclosure, then the music). When the
    intro is off, only the short disclosure clip plays, and only if it has
    been generated. Nothing is invented when the clip is missing.
    """
    return _flag_on(value, INCLUDE_DISCLOSURE_DEFAULT)


def _disclosure_paths(root: Optional[Path] = None) -> "tuple[Path, Path, Path]":
    folder = channel_root(root)
    return folder / INTRO_DISCLOSURE_CLIP, folder / INTRO_WITH_DISCLOSURE, folder / INTRO_DISCLOSURE_META


def load_disclosure_meta(root: Optional[Path] = None) -> dict:
    _, _, meta_path = _disclosure_paths(root)
    try:
        data = json.loads(meta_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def disclosure_intro_ready(root: Optional[Path] = None, *, line: str = "", template_id: str = "",
                           intro_stamp: float = 0) -> bool:
    """True when the joined intro matches this line, template, and base intro."""
    _, joined, _ = _disclosure_paths(root)
    meta = load_disclosure_meta(root)
    if not joined.is_file() or joined.stat().st_size < 1000:
        return False
    if line and meta.get("line") != intro_disclosure_line(line):
        return False
    if template_id and meta.get("template_id") != template_id:
        return False
    if intro_stamp and float(meta.get("intro_stamp") or 0) != float(intro_stamp):
        return False
    return True


def disclosure_intro_plan(root: Optional[Path] = None, *, line: str = "", template_id: str = "") -> dict:
    """What is cached, and how to generate it. Does not write a video."""
    spoken = intro_disclosure_line(line)
    base = load_channel_bookend("intro", root)
    ready = disclosure_intro_ready(root, line=spoken, template_id=template_id,
                                   intro_stamp=float(base.get("stamp") or 0))
    _, joined, _ = _disclosure_paths(root)
    return {
        "line": spoken,
        "ready": ready,
        "file": str(joined) if ready else "",
        "base": base.get("file") or "",
        "command": INTRO_DISCLOSURE_COMMAND,
        "button": INTRO_DISCLOSURE_BUTTON,
        "note": ("Short digital-twin line. With the music intro off, only this clip plays. "
                 "With the music intro on, it plays in front of that intro."
                 if ready else
                 "The short disclosure clip is not generated yet. Press Make disclosure intro, or run "
                 + INTRO_DISCLOSURE_COMMAND + " on a machine with the HeyGen key. "
                 "With the music intro off, only that short line plays once it exists. "
                 "With the music intro on, it plays in front of the intro."),
    }


def join_disclosure_intro(disclosure: Path, base: Path, out: Path) -> None:
    """Put the disclosure clip in front of the channel intro. Both files must already exist."""
    disclosure, base, out = Path(disclosure), Path(base), Path(out)
    if not disclosure.is_file():
        raise FileNotFoundError("The HeyGen disclosure clip is not on disk. Nothing was joined.")
    if not base.is_file():
        raise FileNotFoundError("The channel intro is not on disk. Upload it before joining the disclosure.")
    out.parent.mkdir(parents=True, exist_ok=True)
    listing = out.with_suffix(".concat.txt")
    listing.write_text("file '{}'\nfile '{}'\n".format(
        str(disclosure).replace("'", "'\\''"), str(base).replace("'", "'\\''")), encoding="utf-8")
    tmp = out.with_suffix(".part.mp4")
    try:
        _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
              "-i", str(listing), "-c", "copy", str(tmp)])
        if not tmp.is_file() or tmp.stat().st_size < 1000:
            raise RuntimeError("ffmpeg did not write the joined intro.")
        tmp.replace(out)
    finally:
        listing.unlink(missing_ok=True)
        if tmp.is_file():
            tmp.unlink(missing_ok=True)


def make_disclosure_intro(root: Optional[Path] = None, *, speak: Optional[Callable] = None,
                          render: Optional[Callable] = None, line: str = "", template_id: str = "",
                          force: bool = False) -> dict:
    """Build the cached intro: HeyGen disclosure, then the existing intro.

    `speak(text) -> audio path` and `render(audio path) -> mp4 path` are the
    repo's voice and HeyGen avatar calls. If either is missing, this raises and
    writes no file. A cache hit returns the existing joined intro without calling them.
    """
    spoken = intro_disclosure_line(line)
    base = load_channel_bookend("intro", root)
    stamp = float(base.get("stamp") or 0)
    if disclosure_intro_ready(root, line=spoken, template_id=template_id, intro_stamp=stamp) and not force:
        _, joined, _ = _disclosure_paths(root)
        meta = load_disclosure_meta(root)
        return {"ready": True, "cached": True, "file": str(joined), "line": spoken,
                "disclosure_seconds": float(meta.get("disclosure_seconds") or 0),
                "seconds": float(meta.get("seconds") or 0)}
    if speak is None or render is None:
        raise RuntimeError("HeyGen is not configured, so the disclosure clip was not generated. "
                           f"Press {INTRO_DISCLOSURE_BUTTON}, or run {INTRO_DISCLOSURE_COMMAND} "
                           "where HEYGEN_API_KEY and HEYGEN_TEMPLATE_ID are set.")
    if not base.get("file"):
        raise FileNotFoundError("Upload the channel intro before generating the disclosure. No file was written.")
    audio = Path(speak(spoken))
    clip = Path(render(audio))
    if not clip.is_file() or clip.stat().st_size < 1000:
        raise RuntimeError("HeyGen did not return a disclosure clip. The intro file was left unchanged.")
    disc, joined, meta_path = _disclosure_paths(root)
    disc.parent.mkdir(parents=True, exist_ok=True)
    if clip.resolve() != disc.resolve():
        shutil.copyfile(clip, disc)
    join_disclosure_intro(disc, Path(base["file"]), joined)
    info = probe_video(joined) or {}
    disc_info = probe_video(disc) or {}
    rec = {"line": spoken, "template_id": template_id or "", "intro_stamp": stamp,
           "disclosure_seconds": float(disc_info.get("seconds") or 0),
           "seconds": float(info.get("seconds") or 0), "made": time.time()}
    meta_path.write_text(json.dumps(rec), encoding="utf-8")
    return {"ready": True, "cached": False, "file": str(joined), "line": spoken,
            "disclosure_seconds": rec["disclosure_seconds"], "seconds": rec["seconds"]}


# One proof card is not a stack. Two is the floor both hook ranges can meet.
MIN_HOOK_CARDS = 2
_PAYOFF_MARK = re.compile(r"\bpayoff\b", re.I)
_CARD_QUOTE = re.compile(r"[\"“][^\"”]{2,}[\"”]")
_CARD_SMALL = {
    "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten",
    "eleven", "twelve", "thirteen", "fourteen", "fifteen", "sixteen", "seventeen",
    "eighteen", "nineteen", "twenty", "thirty", "forty", "fifty", "sixty",
    "seventy", "eighty", "ninety", "dozen", "half", "percent",
}
_CARD_SCALE = {"hundred", "thousand", "million", "billion", "trillion"}
_CARD_NUM = re.compile(r"^(?:\$?\d[\d,]*(?:\.\d+)?%?)$", re.I)


def _slide_kind(slide: dict) -> str:
    kind = str((slide or {}).get("kind") or "").lower().replace("_", "-")
    if kind == "hookcard":
        return HOOK_CARD_KIND
    return kind


def _opening_limit(slides: list) -> int:
    """Index of the first chapter card. The hook opening is the slides before it."""
    for i, slide in enumerate(slides or []):
        if _slide_kind(slide) == "chapter":
            return i
    return len(slides or [])


def _is_payoff_slide(slide: dict) -> bool:
    """The promise the logo sting has to follow, not a mention of the word later."""
    if _slide_kind(slide) == "payoff" or str(slide.get("role") or "").lower() == "payoff":
        return True
    idea = str(slide.get("idea") or "").strip()
    if idea.upper().startswith("PAYOFF:"):
        return True
    label = " ".join(str(slide.get(k) or "") for k in ("section", "section_key"))
    return bool(_PAYOFF_MARK.search(label))


def _is_hook_slide(slide: dict, hook_until: Optional[float] = None) -> bool:
    """A slide of the hook section, or a hook card. Not every slide before the first chapter.

    `hook_until` is unused. Earlier code treated that whole stretch as the hook,
    so an intro landed after s04 when only s01 was the hook.
    The credibility bumper sits after the payoff. It is not a hook slide.
    """
    if _slide_kind(slide) in ("chapter", _cred.CREDIBILITY_KIND):
        return False
    if str((slide or {}).get("role") or "") == _cred.CREDIBILITY_ROLE:
        return False
    if _slide_kind(slide) == HOOK_CARD_KIND:
        return True
    label = " ".join(str(slide.get(k) or "") for k in ("section", "section_key", "role", "kind"))
    return bool(_HOOK_RE.search(label) or str(slide.get("role") or "") == "hook")


_SUBSCRIBE_ASK_RE = re.compile(r"\bsubscribe\b", re.I)
WEEKLY_INTRO_LOOK = 12      # scenes from the start in which the weekly opening's subscribe line is looked for


def weekly_intro_after(project: "Project", slides: list) -> str:
    """The scene the intro clip follows in an Elon weekly episode: the opening's subscribe line ("... so subscribe
    to get the next one."), so the series line and the ask come first and the intro opens this week's telling
    (user, 2026-12-23: "For these AI weekly videos move the intro clip right after s006 (the subscribe scene) moving
    forward"). "" for any other video, or when the opening has no such line (the usual place is kept). A place the
    user set with ▲ Earlier / ▼ Later wins over this."""
    try:
        from linedrive_azure.agents import elon_weekly
        if not (elon_weekly.wants_weekly(project.data.get("title") or "") or elon_weekly.script_week(project.read("script.txt") or "")):
            return ""
    except Exception:  # noqa: BLE001 - the usual place
        return ""
    real = [m for m in slides or [] if not m.get("insert") and not m.get("new_slide") and m.get("kind") not in ("intro", "end", "video", "credibility")]
    for m in real[:WEEKLY_INTRO_LOOK]:
        if _SUBSCRIBE_ASK_RE.search(str(m.get("spoken") or "")):
            return str(m.get("id") or "")
    return ""


def intro_anchor_index(slides: list, after: Optional[str] = None) -> int:
    """Index of the slide the channel-logo intro follows.

    An explicit slide id wins. Otherwise the logo follows the payoff, and it
    does not cut in front of the proof cards. With no payoff mark, it follows
    the last hook slide (a hook section or a hook card) before the first
    chapter. Later slides before that chapter are not the hook. With no hook
    section, the intro follows slide 1.

    Christian is flexible on hook duration. Both the 25-35 word Hook-agent
    range and the 40-55 word Pro range (hook_length.HOOK_RANGE_AGENT /
    HOOK_RANGE_PRO, or a hook_words override) are acceptable. This anchor
    follows the payoff slide. It does not assume one of those lengths.
    """
    slides = slides or []
    if not slides:
        return 0
    if after:
        for i, slide in enumerate(slides):
            if slide.get("id") == after:
                return i
    opening = slides[:_opening_limit(slides)]
    last_payoff = None
    last_card = None
    last_hook = None
    for i, slide in enumerate(opening):
        if _skip_bumper(slide):
            continue
        if _is_payoff_slide(slide):
            last_payoff = i
        if _slide_kind(slide) == HOOK_CARD_KIND:
            last_card = i
        if _is_hook_slide(slide):
            last_hook = i
    if last_payoff is not None:
        return last_payoff if last_card is None else max(last_payoff, last_card)
    return 0 if last_hook is None else last_hook


def _skip_bumper(slide: dict) -> bool:
    """The credibility bumper is not a hook card and not the payoff anchor."""
    if _slide_kind(slide) == _cred.CREDIBILITY_KIND:
        return True
    if str((slide or {}).get("id") or "") == _cred.CREDIBILITY_ID:
        return True
    return str((slide or {}).get("role") or "") == _cred.CREDIBILITY_ROLE


def figure_groups(text: str) -> int:
    """How many separate figures a card names.

    "two hundred billion" and "two hundred and fifty" are one figure.
    A second number after that is a second artifact.
    """
    tokens = re.findall(r"\$?\d[\d,]*(?:\.\d+)?%?|[A-Za-z]+", text or "")
    groups = 0
    in_group = False
    last = ""
    pending_and = False
    for raw in tokens:
        tok = raw.lower().lstrip("$")
        is_num = bool(_CARD_NUM.match(raw)) or tok in _CARD_SMALL or tok in _CARD_SCALE
        if tok == "and" and in_group:
            pending_and = True
            continue
        if not is_num:
            in_group = False
            last = ""
            pending_and = False
            continue
        extend = in_group and (
            not pending_and or (last in {"hundred", "thousand"} and (tok in _CARD_SMALL or tok.isdigit()))
        )
        if extend:
            last = tok
            pending_and = False
            continue
        groups += 1
        in_group = True
        last = tok
        pending_and = False
    return groups


def hook_card_artifact_ok(idea: str) -> bool:
    """One visual artifact: at most one figure and at most one quotation."""
    return figure_groups(idea or "") <= 1 and len(_CARD_QUOTE.findall(idea or "")) <= 1


def check_hook_opening(slides: list) -> dict:
    """Proof cards in the opening, one artifact each, logo after the payoff.

    Christian is flexible on hook duration. The 25-35 and 40-55 word ranges
    both fit in this first 30 seconds at HEYGEN_WPM, so the card floor is not
    tied to one range. Slide times are narration seconds. This does not add a
    words-per-minute number.
    """
    slides = list(slides or [])
    opening = slides[:_opening_limit(slides)]
    applies = any(_is_hook_slide(s) or _is_payoff_slide(s) for s in opening)
    cards = []
    for i, slide in enumerate(opening):
        if _slide_kind(slide) != HOOK_CARD_KIND:
            continue
        t0 = slide.get("t0")
        if t0 is not None:
            try:
                if float(t0) >= HOOK_OPENING_S:
                    continue
            except (TypeError, ValueError):
                pass
        cards.append((i, slide))
    crowded = [s.get("id") for _, s in cards if not hook_card_artifact_ok(str(s.get("idea") or ""))]
    payoff = None
    for i, slide in enumerate(opening):
        if _is_payoff_slide(slide):
            payoff = i
    anchor = intro_anchor_index(slides)
    cards_after = [s.get("id") for i, s in cards if payoff is not None and i > payoff]
    logo_ok = not cards_after and (payoff is None or anchor >= payoff)
    stack_ok = len(cards) >= MIN_HOOK_CARDS
    return {
        "applies": applies,
        "ok": (not applies) or (stack_ok and not crowded and logo_ok),
        "hook_cards": [s.get("id") for _, s in cards],
        "crowded": crowded,
        "payoff_index": payoff,
        "logo_index": anchor,
        "logo_after_payoff": logo_ok,
        "cards_after_payoff": cards_after,
        "opening_s": HOOK_OPENING_S,
        "note": _hook_length.HOOK_DURATION_NOTE,
    }


def _bookend_off(label: str) -> dict:
    return {"source": "off", "file": "", "seconds": 0, "start": 0, "end": None, "audio": "clip",
            "label": label}


def _disclosure_only_bookend(root: Optional[Path] = None) -> dict:
    """The short digital-twin clip, with no music intro. Off when it has not been generated."""
    disc, _, _ = _disclosure_paths(root)
    if not disc.is_file() or disc.stat().st_size < 1000:
        return _bookend_off("Disclosure")
    info = probe_video(disc) or {}
    return {"source": "channel", "file": str(disc), "seconds": float(info.get("seconds") or 0),
            "start": 0, "end": None, "audio": "clip", "volume": 0, "label": "Disclosure",
            "disclosure_only": True}


def resolve_bookend(data: Optional[dict], kind: str, root: Optional[Path] = None) -> dict:
    """Channel asset, a per-project file, or off. Project trim wins when set.

    The music intro is off unless include_intro is on. The short digital-twin
    disclosure is on unless include_disclosure is off. With the music intro off,
    a generated disclosure clip plays by itself. With both on, the cached joined
    file (disclosure, then music) is the channel intro. With the music intro on
    and disclosure off, the channel intro plays without that line.
    """
    kind = "end" if kind == "end" else "intro"
    data = data if isinstance(data, dict) else {}
    intro_on = include_intro_on(data.get("include_intro")) if kind == "intro" else True
    disclosure_on = include_disclosure_on(data.get("include_disclosure")) if kind == "intro" else False
    if kind == "intro" and not intro_on:
        return _disclosure_only_bookend(root) if disclosure_on else _bookend_off("Intro")
    saved = (data.get("bookends") or {}).get(kind) or {}
    if not isinstance(saved, dict):
        saved = {}
    source = (saved.get("source") or "channel").strip().lower()
    if source not in ("channel", "custom", "off"):
        source = "channel"
    if source == "off":
        if kind == "intro" and disclosure_on:
            return _disclosure_only_bookend(root)
        return _bookend_off("Intro" if kind == "intro" else "End clip")
    if source == "custom" and saved.get("file"):
        audio = saved.get("audio") if saved.get("audio") in BOOKEND_AUDIO else "clip"
        return {"source": "custom", "file": saved.get("file") or "", "seconds": float(saved.get("seconds") or 0),
                "start": float(saved.get("start") or 0), "end": saved.get("end"), "audio": audio,
                "volume": saved.get("volume") or 0,
                "label": saved.get("label") or ("Intro" if kind == "intro" else "End clip")}
    chan = load_channel_bookend(kind, root)
    if kind == "intro" and disclosure_on and chan.get("file") and disclosure_intro_ready(
            root, intro_stamp=float(chan.get("stamp") or 0)):
        _, joined, _ = _disclosure_paths(root)
        info = probe_video(joined) or {}
        chan = {**chan, "file": str(joined), "seconds": float(info.get("seconds") or chan.get("seconds") or 0),
                "start": 0, "end": None, "label": chan.get("label") or "Intro"}
    audio = saved.get("audio") if saved.get("audio") in BOOKEND_AUDIO else chan.get("audio") or "clip"
    # The video's own trim counts only for the channel clip it was made on: a newly uploaded
    # channel clip plays with its own trim in every video.
    own = "start" in saved or "end" in saved
    if own and chan.get("stamp") and saved.get("for") != chan.get("stamp"):
        own = False
    return {"source": "channel", "file": chan.get("file") or "", "seconds": float(chan.get("seconds") or 0),
            "start": saved["start"] if own and "start" in saved else chan.get("start") or 0,
            "end": saved["end"] if own and "end" in saved else chan.get("end"),
            "audio": audio, "volume": saved.get("volume") or 0,
            "label": saved.get("label") or chan.get("label") or kind}


def bookend_duration(spec: Optional[dict]) -> float:
    """Trimmed length of an intro or end clip. 0 when it is off or missing."""
    if not spec or spec.get("source") == "off" or not spec.get("file"):
        return 0.0
    try:
        full = float(spec.get("seconds") or 0)
    except (TypeError, ValueError):
        full = 0.0
    start = float(spec.get("start") or 0)
    end = spec.get("end")
    end_f = full if end is None or end == "" else float(end)
    if full <= 0 and end_f <= start:
        return 0.0
    a, b = clamp_trim(start, end_f, full or max(end_f, start + 0.2))
    return round(max(0.0, b - a), 3)


def narration_clock(narr_end: float, *, hook_end: float, intro_dur: float, end_dur: float,
                    tail: float = 0.0, gaps: Optional[list] = None) -> dict:
    """Wall-clock map. Narration is never cut or overlapped.

    The intro sits at `hook_end` and holds the story for `intro_dur`. A
    credibility gap at that same narration time plays first. Each of `gaps`
    ({kind, id, at, dur}: a video slide) holds it at narration time `at` the
    same way. The end clip starts after the last picture, which is
    `narr_end + tail` plus every gap.
    """
    narr_end = max(0.0, float(narr_end))
    hook_end = min(max(0.0, float(hook_end)), narr_end)
    intro_dur = max(0.0, float(intro_dur))
    end_dur = max(0.0, float(end_dur))
    tail = max(0.0, float(tail))
    holds = []
    if intro_dur > 0.001:
        holds.append({"kind": "intro", "id": INTRO_ID, "at": round(hook_end, 3), "dur": round(intro_dur, 3)})
    for g in gaps or []:
        try:
            dur, at = float(g.get("dur") or 0), float(g.get("at") or 0)
        except (TypeError, ValueError):
            continue
        if dur > 0.001:
            holds.append({"kind": g.get("kind") or "insert", "id": str(g.get("id") or ""),
                          "at": round(min(max(0.0, at), narr_end), 3), "dur": round(dur, 3)})
    # The credibility bumper shares the intro's narration time and plays first.
    holds.sort(key=lambda g: (g["at"], {"credibility": -1, "intro": 0}.get(g.get("kind"), 1)))
    pieces, out_gaps, pos, shift = [], [], 0.0, 0.0
    for g in holds:
        if g["at"] - pos > 0.001:
            pieces.append({"kind": "narr", "narr0": round(pos, 3), "narr1": g["at"], "wall0": round(pos + shift, 3)})
            pos = g["at"]
        wall0 = round(g["at"] + shift, 3)
        pieces.append({"kind": g["kind"], "id": g["id"], "wall0": wall0, "dur": g["dur"]})
        out_gaps.append({**g, "wall0": wall0, "wall1": round(wall0 + g["dur"], 3)})
        shift += g["dur"]
    if narr_end - pos > 0.001:
        pieces.append({"kind": "narr", "narr0": round(pos, 3), "narr1": round(narr_end, 3),
                       "wall0": round(pos + shift, 3)})
    narr_wall_end = round(narr_end + shift, 3)
    picture_end = round(narr_wall_end + tail, 3)
    if end_dur > 0.001:
        pieces.append({"kind": "end", "wall0": picture_end, "dur": round(end_dur, 3)})
    total = round(picture_end + end_dur, 3)
    covered = [(piece["narr0"], piece["narr1"]) for piece in pieces if piece["kind"] == "narr"]
    return {"hook_end": round(hook_end, 3), "intro_dur": round(intro_dur, 3), "end_dur": round(end_dur, 3),
            "gap_dur": round(shift, 3), "tail": round(tail, 3), "narr_end": round(narr_end, 3),
            "picture_end": picture_end, "total": total, "pieces": pieces, "narr_covered": covered,
            "gaps": out_gaps}


def narr_lag(clock: Optional[dict], wall: float) -> float:
    """Seconds the narration is behind the picture at wall time `wall`: every
    gap (the intro, a video slide) that ended by then. Inside a gap, the gaps
    before it."""
    clock = clock or {}
    gaps = clock.get("gaps")
    if gaps is None:        # a clock saved before video slides: the intro only
        dur = float(clock.get("intro_dur") or 0)
        gaps = [{"wall1": float(clock.get("hook_end") or 0) + dur, "dur": dur}] if dur > 0 else []
    try:
        return round(sum(float(g["dur"]) for g in gaps if float(g["wall1"]) <= float(wall) + 0.02), 3)
    except (KeyError, TypeError, ValueError):
        return 0.0


def slide_narr_end(slide: dict, clock: Optional[dict]) -> float:
    """Where a slide ends in narration time (before any intro or video slide
    moved it on the wall clock)."""
    if slide.get("narr_t1") is not None:
        return float(slide["narr_t1"])
    return float(slide["t1"]) - narr_lag(clock, float(slide["t1"]))


def _slice_clock(clock: dict, start: float, length: float) -> dict:
    """The same pieces, shifted so wall time `start` is 0, and clipped to `length`."""
    pieces = []
    stop = float(start) + float(length)
    for piece in clock.get("pieces") or []:
        if piece.get("kind") == "narr":
            span = float(piece["narr1"]) - float(piece["narr0"])
        else:
            span = float(piece.get("dur") or 0)
        w0 = float(piece["wall0"])
        w1 = w0 + span
        a, b = max(w0, float(start)), min(w1, stop)
        if b - a < 0.02:
            continue
        if piece.get("kind") == "narr":
            skip = a - w0
            pieces.append({"kind": "narr", "narr0": round(float(piece["narr0"]) + skip, 3),
                           "narr1": round(float(piece["narr0"]) + skip + (b - a), 3),
                           "wall0": round(a - float(start), 3)})
        else:
            pieces.append({"kind": piece["kind"], "wall0": round(a - float(start), 3),
                           "dur": round(b - a, 3)})
    return {**clock, "pieces": pieces, "total": round(float(length), 3)}


def _shift_times_in_html(html: str, ids: set, delta: float) -> str:
    """Add `delta` to every cue time inside the named sections."""
    if not ids or abs(delta) < 0.001:
        return html

    def shift_one(raw: str) -> str:
        try:
            return f"{float(raw) + delta:.3f}"
        except ValueError:
            return raw

    def shift_cam(spec: str) -> str:
        out = []
        for key in spec.split(";"):
            bits = key.split(",")
            if bits and bits[0].strip():
                bits[0] = shift_one(bits[0])
            out.append(",".join(bits))
        return ";".join(out)

    parts = re.split(r"(?=<section\b)", html)
    rebuilt = []
    for part in parts:
        m = re.search(r'\bid="([^"]+)"', part)
        if not m or m.group(1) not in ids:
            rebuilt.append(part)
            continue
        part = re.sub(r'(data-t0=")', lambda mm: mm.group(1), part)
        def repl_attr(mm, _shift=shift_one):
            return mm.group(1) + _shift(mm.group(2)) + mm.group(3)
        part = re.sub(r'(data-t0=")([0-9.]+)(")', repl_attr, part)
        part = re.sub(r'(data-t1=")([0-9.]+)(")', repl_attr, part)
        part = re.sub(r'(data-t=")([0-9.]+)(")', repl_attr, part)
        part = re.sub(r'(data-tout=")([0-9.]+)(")', repl_attr, part)
        part = re.sub(r'(data-camt=")([^"]*)(")',
                      lambda mm: mm.group(1) + shift_cam(mm.group(2)) + mm.group(3), part)
        rebuilt.append(part)
    return "".join(rebuilt)


def _shift_windows(windows: list, hook_end: float, delta: float, seam: Optional[float] = None) -> list:
    """Presenter windows around a hold that starts at `hook_end` (wall time)
    and lasts `delta`. With `seam` (the slide boundary, a little before the
    hold when the hold waits for the slide's last word): a window that ends at
    the seam runs on to the hold (the presenter is still speaking), and one
    that starts at the seam (the next slide's) starts after the hold."""
    if abs(delta) < 0.001:
        return windows
    out = []
    for w in windows or []:
        t0, t1 = float(w.get("t0") or 0), float(w.get("t1") or 0)
        lag = float(w.get("narr_lag") or 0)
        if seam is not None and seam < hook_end - 0.01 and t0 >= seam - 0.01 and t0 < hook_end - 0.01:
            out.append({**w, "t0": round(hook_end + delta, 3), "t1": round(max(t1, hook_end + 0.05) + delta, 3),
                        "narr_lag": round(lag + delta, 3)})
        elif t1 <= hook_end + 0.01:
            if seam is not None and t0 < seam - 0.01 and t1 >= seam - 0.01:
                out.append({**w, "t1": round(hook_end, 3)})
            else:
                out.append(dict(w))
        elif t0 >= hook_end - 0.01:
            out.append({**w, "t0": round(t0 + delta, 3), "t1": round(t1 + delta, 3),
                        "narr_lag": round(lag + delta, 3)})
        else:
            # Her lead-in can start a hair before the cut (the boundary and the cut at the same
            # place): that piece would flash her for a frame or two before the hold. She starts
            # after it instead (user's credibility bumper, 2026-12-03: a 0.05 s window).
            if hook_end - t0 >= HOST_SPLIT_MIN:
                out.append({**w, "t1": round(hook_end, 3)})
            out.append({**w, "t0": round(hook_end + delta, 3), "t1": round(t1 + delta, 3),
                        "narr_lag": round(lag + delta, 3)})
    return out


# A video slide (or a new slide with its own talk track) plays between sentences, never inside one (user,
# 2026-12-08, of a video added after s01: it "seemed to cut short the scene or scene 1 end abruptly"). The
# hook's quick cards split one sentence ("In November, Microsoft three sixty five" | "failed in several
# countries."), so the narration stopped mid-sentence for the 28 s clip. After a slide whose last word does
# not end a sentence, it waits for the slide where that sentence ends, at most INSERT_SENTENCE_REACH slides
# on; without word times, or with no sentence end that near, it stays after the slide it was put after.
INSERT_SENTENCE_REACH = 4
_SENTENCE_END = re.compile(r"[.!?…][\"'”’)\]]*$")


def sentence_ends(slides: list, words: Optional[list]) -> list:
    """For each of the narration's slides: whether the last word said on it (before the next slide's first
    word) ends a sentence; None when that is not known (a slide without words). All None when the words
    carry no sentence ends at all (a transcript without punctuation): then nothing is moved."""
    from bisect import bisect_left
    out: list = [None] * len(slides)
    pts = []
    for w in words or []:
        try:
            pts.append((float(w["start"]), str(w.get("text") or "").strip()))
        except (KeyError, TypeError, ValueError):
            continue
    pts.sort()
    if not slides or not any(_SENTENCE_END.search(t) for _, t in pts):
        return out
    starts = [st for st, _ in pts]
    out[-1] = True                                  # the last slide ends the narration
    for j in range(len(slides) - 1):
        a, b = slides[j].get("w0"), slides[j + 1].get("w0")
        if a is None or b is None:
            continue
        i = bisect_left(starts, float(b) - 0.01) - 1
        if i >= 0 and starts[i] >= float(a) - 0.01:
            out[j] = bool(_SENTENCE_END.search(pts[i][1]))
    return out


def _slide_words(slides: list, k: int, words: Optional[list]) -> str:
    """The words said on slide k (from its first word to the next slide's), or "" without word times."""
    a = slides[k].get("w0") if 0 <= k < len(slides) else None
    b = slides[k + 1].get("w0") if k + 1 < len(slides) else float("inf")
    if a is None or b is None or not words:
        return ""
    out = []
    for w in words:
        try:
            st = float(w["start"])
        except (KeyError, TypeError, ValueError):
            continue
        if float(a) - 0.01 <= st < float(b) - 0.01:
            out.append(str(w.get("text") or "").strip())
    return " ".join(t for t in out if t)


def sentence_end_index(slides: list, k: int, words: Optional[list], ends: Optional[list] = None) -> int:
    """The slide (index in the narration's own `slides`) a video slide put after slide k plays after: k when
    k ends a sentence (or that is not known), else the slide where that sentence ends, at most
    INSERT_SENTENCE_REACH slides on (k again when it ends further on). `ends`: sentence_ends, if known."""
    if k < 0 or k >= len(slides):
        return k
    ends = ends if ends is not None else sentence_ends(slides, words)
    j = k
    for _ in range(INSERT_SENTENCE_REACH + 1):
        if j >= len(slides) or ends[j] is None:
            return k
        if ends[j]:
            return j
        j += 1
    return k


def speech_cut(words: Optional[list], boundary: float, next_word: Optional[float] = None,
               hi: Optional[float] = None) -> float:
    """Narration time where a slide's speech is done, for a video (or the
    intro) to play after it.

    A slide ends LEAD before the next slide's first word (`next_word`), so when
    the breath between two sentences is short the boundary falls inside the
    slide's last word, and stopping there cut the word off. This is just past
    the end of that last word, inside the breath (never later than halfway to
    the next word), or the boundary itself when that is later (a long breath)
    or there are no word times."""
    b = float(boundary)
    if not words:
        return round(b, 3)
    w0 = float(next_word) if next_word is not None else b + LEAD
    last = None
    for w in words:
        try:
            s, e = float(w["start"]), float(w["end"])
        except (KeyError, TypeError, ValueError):
            continue
        if w0 - 30 < s < w0 - 0.01:
            last = e if last is None else max(last, e)
    if last is None:
        return round(b, 3)
    room = max(0.0, w0 - last)
    cut = min(last + min(SPEECH_CUT_PAD, room / 2), w0 - 0.01)
    cut = max(cut, b)
    if hi is not None:
        cut = min(cut, float(hi) - 0.05)
    if cut - b > 1.5:        # a stray word time: keep the boundary
        return round(b, 3)
    return round(max(cut, b), 3)


def _set_section_time(html: str, sid: str, key: str, value: float) -> str:
    """Set data-t0 or data-t1 on one slide's <section> tag."""
    pat = re.compile(r'<section\b[^>]*(?<![\w-])id="' + re.escape(sid) + r'"[^>]*>')
    m = pat.search(html)
    if not m:
        return html
    tag = m.group(0)
    new, n = re.subn(r'(\b' + key + r'=")[0-9.]+(")', lambda mm: f"{mm.group(1)}{value:.3f}{mm.group(2)}", tag, count=1)
    if not n:
        return html
    return html[:m.start()] + new + html[m.end():]


def _synthetic(kind: str, t0: float, t1: float, label: str, sid: str = "") -> dict:
    return {"id": sid or (INTRO_ID if kind == "intro" else END_ID), "kind": kind, "t0": round(t0, 3),
            "t1": round(t1, 3), "section": label, "section_key": kind, "idea": label,
            "spoken": "", "text": label, "host": "", "media": True, "insert": True,
            "warnings": [], "demo": "", "scene_type": "", "has_count": False, "has_stat": False}


def apply_bookends(compiled: dict, *, intro: Optional[dict] = None, end: Optional[dict] = None,
                   at_end: bool = True, after: Optional[str] = None, inserts: Optional[list] = None,
                   words: Optional[list] = None, beat_in: Optional[float] = None,
                   beat_out: Optional[float] = None, credibility: Optional[dict] = None) -> dict:
    """Open a gap for the intro after the hook and one for each video slide
    (`inserts`: {id, after, dur, label}) after its slide, and append the end clip.

    Slide cue times after a gap move with it. Narration itself is not cut;
    the render clock simply waits. `at_end` is false for a test clip that does
    not reach the real ending, so the end clip stays off that cut. A video
    slide whose slide is not in this cut (a test clip) is left out.

    With `words` (the narration's word times) the narration stops after the
    slide's last word, not at the slide boundary (which can fall inside that
    word). A video slide gets a short silent beat on each side
    (`beat_in` / `beat_out`, INSERT_BEAT_IN / INSERT_BEAT_OUT). The video slide
    comes up as the narration stops (user, 2026-11-28: the slide before, held
    for the beat, froze its presenter): in the first beat its video comes in
    (CLIP_ENTER), then plays, and in the last beat it goes out; the next
    slide comes up as the narration goes on. The video slide's meta has
    "lead" / "trail": the beats inside its window where the video does not play.
    """
    slides = [dict(s) for s in (compiled.get("slides") or [])]
    real = [s for s in slides if not s.get("insert")]
    ids = [s["id"] for s in real]
    intro_dur = bookend_duration(intro)
    end_dur = bookend_duration(end) if at_end else 0.0
    videos = [v for v in inserts or [] if float(v.get("dur") or 0) > 0.001
              and (v.get("after") in ids or v.get("after") == INSERT_START)]
    try:
        cred_dur = float((credibility or {}).get("dur") or 0)
    except (TypeError, ValueError):
        cred_dur = 0.0
    if not real or (intro_dur <= 0 and end_dur <= 0 and not videos and cred_dur <= 0.001):
        compiled["clock"] = narration_clock(float(compiled.get("end") or 0), hook_end=0,
                                            intro_dur=0, end_dur=0, tail=0)
        return compiled
    b_in = INSERT_BEAT_IN if beat_in is None else max(0.0, float(beat_in))
    b_out = INSERT_BEAT_OUT if beat_out is None else max(0.0, float(beat_out))
    for slide in real:
        slide["narr_t1"] = round(float(slide["t1"]), 3)
    anchor = intro_anchor_index(real, after if (intro_dur > 0 or cred_dur > 0.001) else None)
    narr_end = float(compiled.get("end") or real[-1]["t1"])
    # Before the end clip the last scene goes right after its last word: END_HOLD, the fade, the pause (user,
    # 2026-12-14: "the last clip with the presenter just freezes on her face too long -- please fade out much
    # much sooner"; the picture held TAIL after the narration, past the end of her footage).
    if end_dur and words and not any(str(v.get("after")) == ids[-1] for v in videos):
        try:
            said = max(float(w.get("end") or 0) for w in words if float(w.get("start") or 0) < narr_end)
        except (TypeError, ValueError, AttributeError):
            said = 0.0
        last = real[-1]
        new_end = round(said + END_HOLD + END_FADE + END_CLIP_PAUSE, 3)
        if float(last["t0"]) + 0.3 < said and abs(float(last["t1"]) - narr_end) < 0.05 and new_end < narr_end - 0.05:
            last["t1"] = last["narr_t1"] = narr_end = new_end
            compiled["end"] = new_end
            compiled["html"] = _set_section_time(compiled.get("html") or "", last["id"], "data-t1", new_end)
            compiled["host_windows"] = [{**w, "t1": min(float(w["t1"]), new_end)} for w in compiled.get("host_windows") or []
                                        if float(w["t0"]) < new_end]

    def cut_after(k: int) -> float:
        """Where the narration stops after slide k (narration time); k -1: before the first slide."""
        if k < 0:
            return float(real[0]["t0"])
        if k + 1 >= len(real):
            return float(real[k]["t1"])
        nxt = real[k + 1]
        return speech_cut(words, float(real[k]["t1"]), nxt.get("w0"), hi=float(nxt["t1"]))

    # One hold per bookend / video slide, in play order: the slide it follows
    # (k), where the narration stops (cut), and the silent beats around a video.
    holds = []
    if cred_dur > 0.001:
        holds.append({"k": anchor, "kind": "credibility", "id": _cred.CREDIBILITY_ID, "dur": cred_dur,
                      "label": (credibility or {}).get("label") or "Credibility", "ikind": "slide",
                      "section": (credibility or {}).get("section") or {},
                      "spoken": ((credibility or {}).get("spoken") or "")[:500],
                      "host": (credibility or {}).get("host") or None, "role": _cred.CREDIBILITY_ROLE})
    if intro_dur:
        holds.append({"k": anchor, "kind": "intro", "id": INTRO_ID, "dur": intro_dur,
                      "label": (intro or {}).get("label") or "Intro"})
    ends = sentence_ends(real, words) if videos else []
    for v in videos:
        picked = -1 if v["after"] == INSERT_START else ids.index(v["after"])
        holds.append({"k": sentence_end_index(real, picked, words, ends), "picked": picked,
                      "kind": "video", "id": str(v["id"]), "dur": float(v["dur"]),
                      "label": v.get("label") or "Video", "ikind": v.get("kind") or "video",
                      "section": v.get("section"), "spoken": ((v.get("talk") or {}).get("text") or "")[:1500],
                      "talk_words": (v.get("talk") or {}).get("words") or [],
                      "host": v.get("host") if v.get("kind") == "slide" else None,
                      "host_wait": v.get("host_wait") if v.get("kind") == "slide" else None, "role": v.get("role") or ""})
    holds.sort(key=lambda h: (h["k"], {"credibility": -1, "intro": 0}.get(h["kind"], 1)))
    for i, h in enumerate(holds):
        h["cut"] = cut_after(h["k"])
        inner = h["kind"] == "video" and h["k"] + 1 < len(real)
        first = i == 0 or holds[i - 1]["k"] != h["k"]
        last = i + 1 == len(holds) or holds[i + 1]["k"] != h["k"]
        new = h.get("ikind") == "slide"      # a new slide: a sentence break, not a video's beat
        # (nothing is said before a video at the very beginning: no beat of silence before it)
        h["beat_in"] = round(min(b_in, INSERT_SLIDE_BEAT_IN) if new else b_in, 3) if inner and first and h["k"] >= 0 else 0.0
        h["beat_out"] = round(min(b_out, INSERT_SLIDE_BEAT_OUT) if new else b_out, 3) if inner and last else 0.0
        if h["kind"] == "intro" and h["k"] >= 0 and first:
            # A breath between the hook and the intro (user, 2026-12-14: "a slightly longer pause right before
            # the intro video is added after the hook"): the hook's last picture holds, with no sound.
            h["beat_in"] = INTRO_BEAT_IN
        h["total"] = round(h["dur"] + h["beat_in"] + h["beat_out"], 3)
    intro_total = next((h["total"] for h in holds if h["kind"] == "intro"), intro_dur)
    hook_end = next((h["cut"] for h in holds if h["kind"] == "intro"), float(real[anchor]["t1"]))
    clock = narration_clock(narr_end, hook_end=hook_end if intro_dur else 0.0, intro_dur=intro_total,
                            end_dur=0.0, tail=0.0,
                            gaps=[{"kind": h["kind"] if h["kind"] == "credibility" else "video",
                                   "id": h["id"], "at": h["cut"], "dur": h["total"]}
                                  for h in holds if h["kind"] in ("video", "credibility")])
    win = {g["id"]: g for g in clock["gaps"]}
    # Where each bookend / video shows: its hold less the beats.
    pic = {}
    for h in holds:
        g = win[h["id"]]
        pic[h["id"]] = {"wall0": round(g["wall0"] + h["beat_in"], 3), "wall1": round(g["wall1"] - h["beat_out"], 3),
                        "dur": round(h["dur"], 3)}
        # Where the next slide comes up: as the narration goes on.
        g["next0"] = round(g["wall1"], 3)
        # A presenter on the slide before fades out over her last word and is gone
        # where the narration stops (HOST_FADE_OUT): her footage does not run on
        # into the pause (HeyGen opens the mouth before the next word's sound).
        g["run"] = 0.0
    # End clip starts at the shifted picture end, not in the middle of narration.
    picture_before_end = round(narr_end + clock["gap_dur"], 3)
    if end_dur:
        clock["pieces"].append({"kind": "end", "wall0": picture_before_end, "dur": round(end_dur, 3)})
        clock["end_dur"] = round(end_dur, 3)
        clock["picture_end"] = picture_before_end
        clock["total"] = round(picture_before_end + end_dur, 3)
    else:
        clock["total"] = picture_before_end
        clock["picture_end"] = picture_before_end
    # The last scene fades out, its presenter with it, then a pause, then the end clip (user, 2026-12-14:
    # her window went black while the slide stayed; "they need to fade out together"). Inside the hold
    # after the last word (TAIL), so no clock moves. Not after a video slide at the very end (it has
    # its own way out).
    clock["end_fade"] = None
    if end_dur and not any(h["k"] >= len(real) - 1 for h in holds):
        f1 = round(picture_before_end - END_CLIP_PAUSE, 3)
        f0 = round(f1 - END_FADE, 3)
        if float(real[-1]["t1"]) - float(real[-1]["t0"]) >= END_FADE + END_CLIP_PAUSE + 0.3:
            clock["end_fade"] = {"t0": f0, "t1": f1}
    html = compiled.get("html") or ""
    windows = compiled.get("host_windows") or []
    moved, before = [0.0] * len(real), 0.0
    for h in holds:
        k, total = h["k"], h["total"]
        for j in range(k + 1, len(real)):
            moved[j] += total
        html = _shift_times_in_html(html, set(ids[k + 1:]), total)
        windows = _shift_windows(windows, h["cut"] + before, total,
                                 seam=(float(real[k]["t1"]) if k >= 0 else h["cut"]) + before)
        before += total
    for j, slide in enumerate(real):
        if moved[j]:
            slide["t0"] = round(float(slide["t0"]) + moved[j], 3)
            slide["t1"] = round(float(slide["t1"]) + moved[j], 3)
    # The slide before a hold goes as the narration stops (after its last word);
    # the slide after it comes up as the narration goes on. The beats are on the
    # video slide.
    for k in sorted({h["k"] for h in holds}):
        at_k = [h for h in holds if h["k"] == k]
        if k >= 0:
            # (the slide before the intro stays up through the breath before it)
            t1 = round(win[at_k[0]["id"]]["wall0"] + (at_k[0]["beat_in"] if at_k[0]["kind"] == "intro" else 0.0), 3)
            real[k]["t1"] = t1
            html = _set_section_time(html, ids[k], "data-t1", t1)
        if k + 1 < len(real):
            t0 = round(win[at_k[-1]["id"]]["wall1"], 3)
            real[k + 1]["t0"] = t0
            html = _set_section_time(html, ids[k + 1], "data-t0", t0)
            if not real[k + 1].get("host"):
                # The slide before's presenter window ran past the cut by its exit;
                # after the hold that piece would show on a slide without one.
                windows = [w for w in windows if not (abs(float(w["t0"]) - t0) < 0.02
                                                      and float(w["t1"]) - t0 <= HOST_EXIT_TAIL + 0.02)]
    # A new slide's presenter: her own clip on its own stretch of a made-up clock
    # (INSERT_HOST_BASE), footage time 0 at INSERT_HOST_PAD_IN before her words.
    ins_hosts, ins_waits = [], []
    for h in holds:
        host = h.get("host")
        wait = h.get("host_wait")
        if h.get("ikind") == "slide" and not host and wait:
            # Her spot on a new slide whose clip is not made yet: a window with no footage (the stand-in).
            g = win[h["id"]]
            windows.append({"t0": round(g["wall0"], 3), "t1": round(g["wall1"], 3), "layout": wait["layout"],
                            **({"frame": wait["frame"]} if wait.get("frame") else {}), "insert": h["id"], "pending": True})
            ins_waits.append({"id": h["id"], "t0": round(g["wall0"], 3), "t1": round(g["wall1"], 3)})
        if h.get("ikind") != "slide" or not host:
            continue
        g = win[h["id"]]
        base = INSERT_HOST_BASE + len(ins_hosts) * INSERT_HOST_STEP
        at = round(g["wall0"] + h["beat_in"] - INSERT_HOST_PAD_IN, 3)
        windows.append({"t0": round(g["wall0"], 3), "t1": round(g["wall1"], 3), "layout": host["layout"],
                        **({"frame": host["frame"]} if host.get("frame") else {}),
                        "narr_lag": round(at - base, 3), "insert": h["id"]})
        ins_hosts.append({"id": h["id"], "file": host["file"], "preview": host.get("preview") or host["file"],
                          "base": base, "seconds": host["seconds"],
                          "w": host["w"], "h": host["h"], "at": at,
                          "t0": round(g["wall0"], 3), "t1": round(g["wall1"], 3)})
    compiled["insert_hosts"] = ins_hosts
    compiled["insert_host_waits"] = ins_waits
    def hold_slide(h: dict) -> dict:
        """The slide of a hold (a bookend, a video slide, a new slide), in its window."""
        g = win[h["id"]]
        syn = _synthetic(h["kind"], g["wall0"] + (h["beat_in"] if h["kind"] == "intro" else 0.0), g["wall1"], h["label"],
                         sid=h["id"] if h["kind"] in ("video", "credibility") else "")
        if h["kind"] == "video":
            syn["lead"], syn["trail"] = h["beat_in"], h["beat_out"]
            if h.get("picked", h["k"]) >= 0 and h["picked"] != h["k"]:
                # Put after a slide that ends mid-sentence: it waits for the sentence's end (the card says so).
                said = _slide_words(real, h["k"], words) or " ".join(str(real[h["k"]].get("spoken") or "").split())
                syn["waits"] = {"picked": ids[h["picked"]], "after": ids[h["k"]],
                                "words": ("…" + said[-70:].split(" ", 1)[-1]) if len(said) > 70 else said}
            if h.get("section") and h.get("ikind") != "slide":     # 🎙️ a scene from its clip's words
                syn["voice"] = "clip"
        if h.get("ikind") == "slide":       # a new slide: a slide, with its words as its talk track
            sec = h.get("section") or {}
            if h.get("role"):
                syn["role"] = h["role"]
            warns = [w for w in (sec.get("warnings") or []) if not w.get("pacing")]
            syn.update(kind=sec.get("kind") or "slide", media=False, new_slide=True,
                       made=bool(sec.get("made")), spoken=h.get("spoken") or "",
                       talk_words=h.get("talk_words") or [], warnings=warns)
            spot = (h.get("host") or h.get("host_wait") or {}).get("layout") or ""
            if spot:
                syn["insert_host"] = spot
            if h.get("role") == _cred.CREDIBILITY_ROLE:
                syn["kind"] = _cred.CREDIBILITY_KIND
                syn["new_slide"] = False
                syn["idea"] = (h.get("spoken") or syn.get("idea") or "")[:200]
                syn["warnings"] = [w for w in warns if not w.get("pacing")]
        return syn

    # What plays before the first slide (a video at the very beginning) comes first.
    out = [hold_slide(h) for h in holds if h["k"] < 0]
    for j, slide in enumerate(real):
        out.append(slide)
        out.extend(hold_slide(h) for h in holds if h["k"] == j)
    if end_dur:
        out.append(_synthetic("end", picture_before_end, picture_before_end + end_dur,
                              (end or {}).get("label") or "End clip"))
    compiled["html"] = _video_sections(html, [(ids[h["k"]] if h["k"] >= 0 else INSERT_START, h["id"], win[h["id"]],
                                               (h.get("section") or {}).get("html") or "",
                                               win[h["id"]]["wall0"] + h["beat_in"]) for h in holds
                                              if h["kind"] in ("video", "credibility")])
    compiled["host_windows"] = windows
    compiled["slides"] = out
    compiled["end"] = clock["total"]
    compiled["duration"] = max(float(compiled.get("duration") or 0), clock["total"])
    clock["anchor"] = ids[anchor]
    clock["intro"] = dict(pic[INTRO_ID]) if intro_dur else None
    clock["credibility"] = dict(pic[_cred.CREDIBILITY_ID]) if cred_dur > 0.001 else None
    clock["inserts"] = [{"id": h["id"], **pic[h["id"]]} for h in holds if h["kind"] == "video"]
    clock["end"] = {"wall0": picture_before_end, "wall1": round(picture_before_end + end_dur, 3),
                    "dur": round(end_dur, 3)} if end_dur else None
    compiled["clock"] = clock
    return compiled


def _video_sections(html: str, placed: list) -> str:
    """Put an empty section for each video slide right after the slide it
    follows ((after id, video id, window[, new slide's section, its talk
    start])). The look draws its background and the clip plays large in the
    middle of it; a new slide brings its own section."""
    if not placed:
        return html
    parts = re.split(r"(?=<section\b)", html)
    done: set = set()

    def is_done(part: str) -> bool:
        m2 = re.search(r'<section\b[^>]*?(?<![\w-])id="([^"]+)"', part[:400])
        return bool(m2) and m2.group(1) in done

    for item in placed:
        after, vid, window = item[:3]
        own = item[3] if len(item) > 3 else ""
        talk0 = float(item[4]) if len(item) > 4 else float(window["wall0"])
        if after == INSERT_START:
            # Before the first slide: after whatever stands before the first section.
            at = 0 if parts and not parts[0].lstrip().startswith("<section") else -1
            if at < 0:
                parts.insert(0, "")
                at = 0
        else:
            at = next((i for i, part in enumerate(parts) if re.search(r'(?<![\w-])id="' + re.escape(after) + '"', part[:400])), None)
        if at is None:
            continue
        while at + 1 < len(parts) and is_done(parts[at + 1]):
            at += 1                                   # after the video slides already put there
        done.add(vid)
        # (a video before the first slide belongs to the first slide's section of the video)
        m = re.search(r'data-sidx="(-?\d+)"', (parts[at] if after != INSERT_START or at > 0 else (parts[1] if len(parts) > 1 else ""))[:600])
        if own:
            # A new slide: its section, its cues moved from its talk track's clock to
            # the video's, shown for the whole pause.
            sec = _shift_times_in_html(own.strip(), {vid}, talk0)
            sec = sec.replace("<section", '<section data-newslide="1"', 1)     # its presenter keeps her own clock
            sec = _set_section_time(sec, vid, "data-t0", float(window["wall0"]))
            sec = _set_section_time(sec, vid, "data-t1", float(window["wall1"]))
            if m:
                sec = re.sub(r'data-sidx="-?\d+"', f'data-sidx="{m.group(1)}"', sec, count=1)
            parts.insert(at + 1, sec + "\n")
            continue
        parts.insert(at + 1, f'<section class="slide kind-video" id="{_html.escape(vid)}" data-kind="video" '
                             f'data-t0="{float(window["wall0"]):.3f}" data-t1="{float(window["wall1"]):.3f}" '
                             f'data-sidx="{m.group(1) if m else -1}" data-slabel="" data-hud="off" '
                             f'data-transition="push" data-tracker=""></section>\n')
    return "".join(parts)


# ---------------------------------------------------------------------------
# Video slides: a whole slide that plays a clip, put after a slide that makes a
# point. The narration pauses while it plays and goes on after it, like the
# intro. The clip plays large in the middle of the slide (the look draws the
# slide's background) with its own sound, or, for a demo, with a talk track
# the user writes, read by their ElevenLabs voice. With a talk track the voice
# sets the length: the video holds its last frame if it is shorter, and is cut
# where the voice ends if it is longer.
# ---------------------------------------------------------------------------
INSERT_SOUNDS = ("clip", "talk")
# At the very beginning (user, 2026-12-04: "I need to be able to add ... a video slide at the very
# beginning ... before the very first scene even starts"): `after` set to this instead of a slide's id.
# The video (or new slide) plays first, the narration waits, then the first scene comes up.
INSERT_START = "@start"
# A new slide (kind "slide", user 2026-11-28): instead of a clip, a slide Claude
# makes from the words the user types for it, read by their voice as its talk
# track; the narration waits for it the same way. Until Claude has made it, it
# shows the words' first line as a headline.
INSERT_KINDS = ("video", "slide")
# A new slide is voice to voice, so its pauses are a sentence break, not the
# video's beats (user, 2026-11-28: 1.26 s after one was too long): no hold
# after its words, a shorter breath before and after them.
INSERT_SLIDE_TAIL = 0.0
INSERT_SLIDE_BEAT_IN = 0.3
INSERT_SLIDE_BEAT_OUT = 0.15
# A presenter on a new slide (user, 2026-11-28): HeyGen speaks the new slide's
# own voice with a little silence before and after it (so she is there as the
# slide comes up and stays to its end). The footage is not on the narration's
# clock, so each gets its own stretch of a made-up clock far past the
# narration's end, where the presenter windows find it like any other clip.
INSERT_HOST_PAD_IN = 0.35
INSERT_HOST_PAD_OUT = 0.6
INSERT_HOST_BASE = 1.0e6
INSERT_HOST_STEP = 1.0e4
INSERT_PLACE = "center-large"
INSERT_TAIL = 0.35          # the picture holds this long after a talk track ends
INTRO_BEAT_IN = 0.5         # silence after the hook's last word, before the intro clip starts
END_HOLD = 0.1              # the last scene stays this long after its last word, then ...
END_FADE = 0.5              # ... it fades out (its presenter with it) over this long ...
END_CLIP_PAUSE = 0.5             # ... then the frame stays empty this long, then the end clip starts
INSERT_BEAT_IN = 0.5        # silence after the slide's last word, before a video slide starts
INSERT_BEAT_OUT = 0.5       # and after it, before the narration goes on
SPEECH_CUT_PAD = 0.08       # the narration stops this long after a slide's last word ends
INSERT_MIN = 1.0
INSERT_TALK_MAX = 3000      # characters
# A pause after a new slide (user, 2026-12-22: "there needs to be a pause after the last added scene from new post
# given it is right before the 'thank you' scene at the end"): the slide holds, silent, this long after its last word.
INSERT_PAUSE_MAX = 5.0


def insert_pause(v) -> float:
    try:
        return round(min(INSERT_PAUSE_MAX, max(0.0, float(v or 0))), 2)
    except (TypeError, ValueError):
        return 0.0


class InsertError(ValueError):
    pass


def inserts_of(data: Optional[dict]) -> list:
    """The video slides the user added, in the order they were added."""
    raw = (data or {}).get("inserts") if isinstance(data, dict) else None
    return [dict(v) for v in raw or [] if isinstance(v, dict) and re.fullmatch(r"vi_[0-9a-f]{6,12}", str(v.get("id") or ""))]


def _inserts_mutate(project: "Project", fn: Callable):
    with project.lock:
        items = inserts_of(project.data)
        result = fn(items)
        project.data["inserts"] = items
        project.save()
        return result


def _ready_clip(project: "Project", clip_id: str) -> Optional[dict]:
    c = next((c for c in load_youtube(project.data)["clips"] if c.get("id") == clip_id), None)
    if not c or c.get("status") != "ready" or not c.get("file") or not (project.dir / c["file"]).is_file():
        return None
    return c


def insert_add(project: "Project", after: str, clip_id: str = "", *, known: Optional[set] = None,
               kind: str = "video", text: str = "") -> dict:
    """A video slide after slide `after`, playing clip `clip_id` with its own
    sound; or (kind "slide") a new slide made from `text`, read by the voice.

    `after` may also be a video slide or a new slide that is already there (user,
    2026-12-04: "I need to be able to add a slide after the video clip at the very
    beginning so I can add a small script to comment about the video that just
    played"): the new one then follows that one, wherever that one plays. It
    takes that one's place in the video (the same slide, or the very beginning)
    and stands right behind it in the list, which is the order they play in;
    "follows" keeps who it came after, for the page."""
    after = (after or "").strip()
    ahead = next((v for v in inserts_of(project.data) if v.get("id") == after), None)
    if ahead is not None:
        after = str(ahead.get("after") or "")
    if known is not None and after not in known and after != INSERT_START:
        raise InsertError("That slide is not in this version.")
    kind = kind if kind in INSERT_KINDS else "video"
    if kind == "video" and not _ready_clip(project, clip_id):
        raise InsertError("Pick a clip that is cut and ready (🎞️ Clips tab).")
    text = str(text or "").strip()[:INSERT_TALK_MAX]
    rec = {"id": "vi_" + uuid.uuid4().hex[:8], "after": after, "kind": kind,
           "clip": clip_id if kind == "video" else "", "sound": "clip" if kind == "video" else "talk",
           "talk": {"text": text} if text else {}, "created": time.time()}
    if kind == "slide":
        rec["html"] = ""
    if ahead is not None:
        rec["follows"] = ahead["id"]

    def add(items):
        at = next((k for k, v in enumerate(items) if ahead is not None and v["id"] == ahead["id"]), None)
        if at is None:
            items.append(rec)
        else:
            # Behind the one it follows, and behind what already follows that one (and what follows those).
            kin = {ahead["id"]}
            while at + 1 < len(items) and items[at + 1].get("follows") in kin:
                kin.add(items[at + 1]["id"])
                at += 1
            items.insert(at + 1, rec)
        return dict(rec)
    return _inserts_mutate(project, add)


def insert_update(project: "Project", iid: str, *, clip: Optional[str] = None, sound: Optional[str] = None,
                  text: Optional[str] = None, pause: Optional[float] = None) -> dict:
    """Change a video slide's clip, its sound (the clip's own or a talk track),
    or the talk track's words (the voice is made again with insert_set_talk).
    `pause`: seconds of silence a new slide holds after its last word (0 to INSERT_PAUSE_MAX)."""
    if clip is not None and not _ready_clip(project, clip):
        raise InsertError("Pick a clip that is cut and ready (🎞️ Clips tab).")
    kinds = {v["id"]: v.get("kind") or "video" for v in inserts_of(project.data)}
    if kinds.get(iid) == "slide" and (clip is not None or sound not in (None, "talk")):
        raise InsertError("A new slide plays your words; it has no clip.")
    if sound is not None and sound not in INSERT_SOUNDS:
        raise InsertError("Pick the clip's sound or a talk track.")

    def edit(items):
        rec = next((v for v in items if v["id"] == iid), None)
        if rec is None:
            raise InsertError("That video slide is no longer there.")
        if clip is not None:
            rec["clip"] = clip
        if sound is not None:
            rec["sound"] = sound
        if text is not None:
            rec["talk"] = {**(rec.get("talk") or {}), "text": str(text).strip()[:INSERT_TALK_MAX]}
        if pause is not None:
            rec["pause_after"] = insert_pause(pause)
        return dict(rec)
    return _inserts_mutate(project, edit)


def insert_remove(project: "Project", iid: str) -> None:
    gone: dict = {}

    def edit(items):
        rec = next((v for v in items if v["id"] == iid), None)
        if rec is None:
            raise InsertError("That video slide is no longer there.")
        gone.update(rec)
        items[:] = [v for v in items if v["id"] != iid]
        for v in items:                     # what followed it now follows what it followed (or just its slide)
            if v.get("follows") == iid:
                if rec.get("follows"):
                    v["follows"] = rec["follows"]
                else:
                    v.pop("follows", None)
    _inserts_mutate(project, edit)
    if gone.get("role") == SUBSCRIBE_ROLE:      # removed: off for this video (it does not come back)
        with project.lock:
            project.data["subscribe_off"] = True
            project.save()
    talk = gone.get("talk") or {}
    for key in ("file", "preview"):
        _unlink_rel(project, talk.get(key) or "")


# ↕️ Order (user, 2026-12-06: "allow me to change the order of the video slides (allow me to move them up or
# down in the scene order since they stand on their own"). A video slide or a new slide moves one place
# earlier or later in the order the video plays: past another one after the same slide (the two change
# places), or past a slide of the narration (it then plays after the slide before that one, or after the
# next one). Only the one moves. The subscribe ask and the credibility line have their own controls.
def _insert_order(project: "Project", compiled: Optional[dict] = None) -> "tuple[list, list]":
    """(the narration's slide ids in playing order, the inserts that play, in the order they are kept)."""
    compiled = compiled if compiled is not None else project.compile()
    slides = [m for m in compiled.get("slides") or [] if not m.get("insert")]
    full = [str(m["id"]) for m in slides]
    plays = [v for v in resolve_inserts(project, subscribe_after=compiled.get("subscribe_after"))
             if float(v.get("dur") or 0) > 0.001 and (v.get("after") in full or v.get("after") == INSERT_START)]
    # It plays between sentences (sentence_end_index): each one is where it really plays, and a move goes
    # to the previous or the next slide that ends a sentence (a press always moves it).
    ends = sentence_ends(slides, load_words(project))
    snap = [sentence_end_index(slides, j, None, ends) for j in range(len(full))]
    narr = [full[j] for j in range(len(full)) if snap[j] == j]
    plays = [dict(v, after=full[snap[full.index(v["after"])]]) if v["after"] != INSERT_START else v for v in plays]
    return narr, plays


def _insert_step(narr: list, plays: list, iid: str, step: int) -> Optional[tuple]:
    """Where a move takes `iid`: (how, the insert it goes beside or None, the slide it is after then), or
    None at the video's first or last place. how: "before" / "behind" that insert, or the "end" / the
    "start" of the inserts after that slide."""
    me = next((v for v in plays if v["id"] == iid), None)
    if me is None:
        return None
    mates = [v["id"] for v in plays if v["after"] == me["after"]]
    k = mates.index(iid)
    r = -1 if me["after"] == INSERT_START else narr.index(me["after"])
    if step < 0:
        if k > 0:
            return "before", mates[k - 1], me["after"]
        if r < 0:
            return None
        return "end", None, (narr[r - 1] if r > 0 else INSERT_START)
    if k + 1 < len(mates):
        return "behind", mates[k + 1], me["after"]
    if r + 1 >= len(narr):
        return None
    return "start", None, narr[r + 1]


def insert_moves(project: "Project", compiled: Optional[dict] = None) -> dict:
    """{insert id: {"up": it can move earlier, "down": it can move later}} for the video slides and new
    slides that play (not the subscribe ask or the credibility line)."""
    narr, plays = _insert_order(project, compiled)
    return {v["id"]: {"up": _insert_step(narr, plays, v["id"], -1) is not None,
                      "down": _insert_step(narr, plays, v["id"], 1) is not None}
            for v in plays if not v.get("role")}


def insert_move(project: "Project", iid: str, step: int) -> dict:
    """Move a video slide or a new slide one place earlier (step < 0) or later in the video. Returns
    {"id", "after", "how", "beside"}: the slide it plays after now ("@start": the very beginning)."""
    narr, plays = _insert_order(project)
    _movable(project, plays, iid)
    to = _insert_step(narr, plays, iid, -1 if step < 0 else 1)
    if to is None:
        raise InsertError("It is already the " + ("first" if step < 0 else "last") + " thing in the video.")
    how, beside, after = to
    return _insert_put(project, plays, iid, how, beside, after)


def _movable(project: "Project", plays: list, iid: str) -> dict:
    """The insert `iid` as it plays, if it can be moved (raises InsertError why not)."""
    me = next((v for v in plays if v["id"] == iid), None)
    if me is None:
        if not any(v["id"] == iid for v in inserts_of(project.data)):
            raise InsertError("That video slide is no longer there.")
        raise InsertError("That slide is not in the video yet: it needs its clip or its voice first.")
    if me.get("role"):
        raise InsertError("The subscribe slide moves with ◀ ▶ under 🔔 Subscribe ask.")
    return me


def insert_targets(project: "Project", compiled: Optional[dict] = None) -> list:
    """Every place a video slide or a new slide can play (user, 2026-12-08: "I need to be able to change the
    order of a video clip scene ... move it earlier or later in the explainer"): the very beginning, then after
    each slide that ends a sentence (sentence_end_index). [{"after", "t" (where that slide ends in the video),
    "words" (the last words said on it)}]."""
    compiled = compiled if compiled is not None else project.compile()
    slides = [m for m in compiled.get("slides") or [] if not m.get("insert")]
    words = load_words(project)
    ends = sentence_ends(slides, words)
    out = [{"after": INSERT_START, "t": 0.0, "words": ""}]
    for j, m in enumerate(slides):
        if sentence_end_index(slides, j, None, ends) != j:
            continue
        said = _slide_words(slides, j, words) or " ".join(str(m.get("spoken") or "").split())
        out.append({"after": str(m["id"]), "t": round(float(m.get("t1") or 0), 1),
                    "words": ("…" + said[-56:].split(" ", 1)[-1]) if len(said) > 56 else said})
    return out


def insert_move_to(project: "Project", iid: str, after: str) -> dict:
    """Move a video slide or a new slide straight to after slide `after` (or INSERT_START), behind whatever
    already plays there. A slide that stops mid-sentence means the slide where that sentence ends. Returns
    {"id", "after", "how", "beside"} ("how" "same": it already plays there)."""
    compiled = project.compile()
    narr, plays = _insert_order(project, compiled)
    me = _movable(project, plays, iid)
    after = str(after or "").strip()
    if after != INSERT_START:
        slides = [m for m in compiled.get("slides") or [] if not m.get("insert")]
        ids = [str(m["id"]) for m in slides]
        if after not in ids:
            raise InsertError("That slide is not in this version.")
        after = ids[sentence_end_index(slides, ids.index(after), load_words(project))]
    if after == me["after"]:
        return {"id": iid, "after": after, "how": "same", "beside": ""}
    return _insert_put(project, plays, iid, "end", None, after)


def _insert_put(project: "Project", plays: list, iid: str, how: str, beside: Optional[str], after: str) -> dict:
    """Put insert `iid` after slide `after`: "before" / "behind" the insert `beside`, or at the "end" / the
    "start" of the inserts that play after that slide."""
    plays_after = {v["id"]: v["after"] for v in plays}

    def edit(items):
        at = next((i for i, v in enumerate(items) if v["id"] == iid), None)
        if at is None:
            raise InsertError("That video slide is no longer there.")
        rec = items.pop(at)
        for v in items:                     # what followed it stays: it follows what this one followed
            if v.get("follows") == iid:
                if rec.get("follows"):
                    v["follows"] = rec["follows"]
                else:
                    v.pop("follows", None)
        rec.pop("follows", None)
        rec["after"] = after
        there = [i for i, v in enumerate(items) if plays_after.get(v["id"], str(v.get("after") or "")) == after]
        if how in ("before", "behind"):
            to_i = next(i for i, v in enumerate(items) if v["id"] == beside) + (1 if how == "behind" else 0)
        elif how == "end":
            to_i = there[-1] + 1 if there else len(items)
        else:
            to_i = there[0] if there else len(items)
        items.insert(to_i, rec)
        return {"id": iid, "after": after, "how": how, "beside": beside or ""}
    return _inserts_mutate(project, edit)


def insert_set_talk(project: "Project", iid: str, src: Path, text: str, voice: str = "") -> dict:
    """Save a talk track read from `text`: levelled like the narration (-14
    LUFS) as a WAV for the render and an AAC copy for the preview."""
    stamp = uuid.uuid4().hex[:6]
    wav_rel, m4a_rel = f"working/media/talk_{iid}_{stamp}.wav", f"working/media/talk_{iid}_{stamp}.m4a"
    (project.dir / "working" / "media").mkdir(parents=True, exist_ok=True)
    normalize_audio(Path(src), project.dir / wav_rel, project.dir / m4a_rel)
    seconds = media_seconds(project.dir / wav_rel)
    old: dict = {}

    def edit(items):
        rec = next((v for v in items if v["id"] == iid), None)
        if rec is None:
            raise InsertError("That video slide is no longer there.")
        old.update(rec.get("talk") or {})
        rec["talk"] = {"text": str(text).strip()[:INSERT_TALK_MAX], "voice_text": str(text).strip()[:INSERT_TALK_MAX],
                       "file": wav_rel, "preview": m4a_rel, "seconds": round(float(seconds), 3),
                       "voice": voice[:60], "made": time.time()}
        rec["sound"] = "talk"
        return dict(rec)
    try:
        rec = _inserts_mutate(project, edit)
    except InsertError:
        _unlink_rel(project, wav_rel)
        _unlink_rel(project, m4a_rel)
        raise
    for key in ("file", "preview"):
        if old.get(key) and old[key] not in (wav_rel, m4a_rel):
            _unlink_rel(project, old[key])
    return rec


def insert_set_talk_words(project: "Project", iid: str, words: list) -> None:
    """Keep the measured times of a talk track's words ([{text, start, end}] in its sound file) with it."""
    clean = [{"text": str(w["text"]).strip(), "start": round(float(w["start"]), 3), "end": round(float(w["end"]), 3)}
             for w in words or [] if str(w.get("text") or "").strip()]

    def edit(items):
        rec = next((v for v in items if v["id"] == iid), None)
        if rec is not None and isinstance(rec.get("talk"), dict):
            rec["talk"]["words"] = clean
    _inserts_mutate(project, edit)
    project._compiled = None


def _talk_ready(project: "Project", rec: dict) -> bool:
    talk = rec.get("talk") or {}
    return bool(talk.get("file")) and float(talk.get("seconds") or 0) > 0 and (project.dir / talk["file"]).is_file()


def resolve_inserts(project: "Project", subscribe_after: Optional[str] = None) -> list:
    """The video slides that can play: {id, after, dur, label, clip, sound,
    talk}. A talk track (when made) sets the length; otherwise the clip does.
    A video slide set to a talk track with no voice yet plays the clip muted.
    `subscribe_after`: where the subscribe slide goes in this version (it moves
    with the slides unless the user placed it; see subscribe_after)."""
    out = []
    for rec in inserts_of(project.data):
        if rec.get("kind") == "slide":
            sub = rec.get("role") == SUBSCRIBE_ROLE
            if sub and subscribe_out(project):
                continue
            # A new slide plays once its words have a voice (that sets its length).
            if not _talk_ready(project, rec):
                continue
            talk = rec["talk"]
            first = re.split(r"(?<=[.!?])\s", (talk.get("text") or "").strip())[0][:60] or "New slide"
            after = rec.get("after") or ""
            if sub and subscribe_after is not None and rec.get("auto", True):
                after = subscribe_after
            out.append({"id": rec["id"], "after": after, "kind": "slide",
                        "dur": round(max(INSERT_MIN, float(talk["seconds"]) + INSERT_SLIDE_TAIL) + insert_pause(rec.get("pause_after")), 3),
                        "label": ("🔔 Subscribe" if sub else "📝 " + first), "clip": None, "sound": "talk", "talk": talk,
                        "html": rec.get("html") or "", "host": insert_host_ready(project, rec),
                        # Her spot is picked but her clip is not made yet: the stand-in shows there.
                        "host_wait": insert_host_waiting(project, rec),
                        **({"role": SUBSCRIBE_ROLE} if sub else {})})
            continue
        clip = _ready_clip(project, rec.get("clip") or "")
        if not clip:
            continue
        talk = rec.get("talk") or {}
        sound = "talk" if rec.get("sound") == "talk" else "clip"
        if sound == "talk" and _talk_ready(project, rec):
            dur = float(talk["seconds"]) + INSERT_TAIL
        else:
            dur = float(clip.get("seconds") or 0)
        item = {"id": rec["id"], "after": rec.get("after") or "", "kind": "video",
                "dur": round(max(INSERT_MIN, dur), 3),
                "label": "🎬 " + (clip.get("label") or "Video"), "clip": clip, "sound": sound,
                "talk": talk if sound == "talk" and _talk_ready(project, rec) else None}
        # 🎙️ A scene from the clip's own words (explainer_clipscene): its section, timed on
        # those words, beside the clip (which then sits in a spot instead of the middle).
        if rec.get("place") in SPOT_BOXES:          # 📐 Arrange: the clip in a spot (with or without a scene)
            item["place"] = rec["place"]
        if sound == "clip" and rec.get("voice") == "clip" and rec.get("scene_html"):
            import explainer_clipscene as _xc
            words = _xc.cached_words(project, clip)
            if words:
                item.update(voice=words, html=rec["scene_html"], place=item.get("place") or "left-half")
        out.append(item)
    return out


# ---------------------------------------------------------------------------
# The subscribe ask (user, 2026-12-02): "make sure the explainer asks for viewers
# to subscribe in between two of the slides about 25% into the video. Add that as
# its own slide that I can edit the script for". A new slide (role "subscribe")
# the app adds on its own: its words (SUBSCRIBE_DEFAULT_TEXT, or the user's
# default for new videos) are read by the user's voice while the narration waits,
# like any new slide, and it has a built-in design (✨ Make the slide still lets
# Claude design one). It sits at the slide break nearest SUBSCRIBE_AT of the whole
# narration and moves with the slides, until the user moves it. Removing it turns
# it off for that video.
# ---------------------------------------------------------------------------
SUBSCRIBE_ROLE = "subscribe"
SUBSCRIBE_AT = 0.25
# User 2026-12-02: "lean on 'Thank you for watching this far' ... as it fits all videos".
SUBSCRIBE_DEFAULT_TEXT = "Thank you for watching this far. If this is useful, please subscribe. It really helps the channel."
SUBSCRIBE_CHAPTER_PULL = 0.06   # a chapter break this close (share of the narration) wins over a nearer break
SUBSCRIBE_REACH = 0.08          # no slide break this close: not in this cut (a test clip that stops earlier)


def _credibility_record(project: "Project") -> dict:
    return _cred.record_of(project.data)


def credibility_ensure(project: "Project", text: str = "") -> dict:
    """The bumper's record. Off by default: the script weaves the line into the story.
    A later call does not overwrite a saved line or the on/off switch."""
    rec = _credibility_record(project)
    if rec:
        if text and not str(rec.get("text") or "").strip():
            rec = {**rec, "text": _cred.spoken_line(text=text)}
            with project.lock:
                project.data["credibility"] = rec
                project.save()
        return rec
    rec = {"on": _cred.CREDIBILITY_DEFAULT_ON,
           "text": _cred.spoken_line(text=text) if str(text or "").strip() else ""}
    with project.lock:
        project.data["credibility"] = rec
        project.save()
    return rec


def credibility_set(project: "Project", *, on: Optional[bool] = None, text: Optional[str] = None) -> dict:
    """Turn the bumper on or off, or replace this episode's line. Blank text uses the default."""
    rec = dict(_credibility_record(project) or {"on": _cred.CREDIBILITY_DEFAULT_ON})
    if on is not None:
        rec["on"] = bool(on)
    if text is not None:
        rec["text"] = "" if not str(text).strip() else _cred.spoken_line(text=text)
    with project.lock:
        project.data["credibility"] = rec
        project.save()
    return rec


def _credibility_file_path(project: "Project", rec: dict) -> Optional[Path]:
    rel = str(rec.get("file") or "")
    if not rel:
        return None
    path = project.dir / rel
    return path if path.is_file() else None


def credibility_host_ready(project: "Project") -> Optional[dict]:
    """The HeyGen clip for this episode's current line, or None."""
    rec = _credibility_record(project)
    host = rec.get("host") or {}
    line = _cred.spoken_line(rec)
    if str(host.get("voice_text") or "") != line:
        return None
    if host.get("layout") not in HOST_LAYOUTS or not host.get("file"):
        return None
    path = project.dir / host["file"]
    if not path.is_file():
        return None
    return {"layout": host["layout"], "frame": host.get("frame") or "", "file": str(path),
            "seconds": float(host.get("seconds") or 0), "w": int(host.get("w") or 1920),
            "h": int(host.get("h") or 1080)}


def credibility_mode(project: "Project") -> str:
    rec = _credibility_record(project)
    if not _cred.is_on(rec):
        return "off"
    return _cred.choose_mode(file_ready=_credibility_file_path(project, rec) is not None,
                             presenter_ready=credibility_host_ready(project) is not None)


def credibility_set_file(project: "Project", src: Path) -> dict:
    """Use a local video for the bumper instead of generating one."""
    src = Path(src)
    if src.suffix.lower() not in UPLOAD_EXTS and src.suffix.lower() != ".mp4":
        raise InsertError("Upload an mp4, mov, webm or m4v.")
    info = probe_video(src) or {}
    if not info:
        raise InsertError("Could not read that video.")
    rel = "working/media/credibility.mp4"
    dest = project.dir / rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    if src.resolve() != dest.resolve():
        shutil.copyfile(src, dest)
    seconds = float(info.get("seconds") or media_seconds(dest) or 0)
    rec = dict(_credibility_record(project) or {"on": True})
    rec.update(on=True, file=rel, seconds=round(seconds, 3))
    with project.lock:
        project.data["credibility"] = rec
        project.save()
    return rec


def credibility_clear_file(project: "Project") -> dict:
    rec = dict(_credibility_record(project) or {"on": True})
    rel = str(rec.pop("file", "") or "")
    rec.pop("seconds", None)
    with project.lock:
        project.data["credibility"] = rec
        project.save()
    if rel:
        _unlink_rel(project, rel)
    return rec


def credibility_set_talk(project: "Project", src: Path, text: str, voice: str = "") -> dict:
    """Save the narrated read of the bumper, levelled like the narration."""
    line = _cred.spoken_line(text=text)
    stamp = uuid.uuid4().hex[:6]
    wav_rel, m4a_rel = f"working/media/credibility_talk_{stamp}.wav", f"working/media/credibility_talk_{stamp}.m4a"
    (project.dir / "working" / "media").mkdir(parents=True, exist_ok=True)
    normalize_audio(Path(src), project.dir / wav_rel, project.dir / m4a_rel)
    seconds = media_seconds(project.dir / wav_rel)
    rec = dict(_credibility_record(project) or {"on": True})
    old = rec.get("talk") or {}
    rec["talk"] = {"text": line, "voice_text": line, "file": wav_rel, "preview": m4a_rel,
                   "seconds": round(float(seconds), 3), "voice": voice[:60], "made": time.time()}
    rec["text"] = line
    with project.lock:
        project.data["credibility"] = rec
        project.save()
    for key in ("file", "preview"):
        if old.get(key) and old[key] not in (wav_rel, m4a_rel):
            _unlink_rel(project, old[key])
    return rec


def credibility_set_host_clip(project: "Project", clip: Path) -> dict:
    """Keep the presenter clip made for the current line. The avatar is not stored here."""
    line = _cred.spoken_line(_credibility_record(project))
    dest_rel = f"working/media/credibility_host_{uuid.uuid4().hex[:6]}{Path(clip).suffix or '.mp4'}"
    dest = project.dir / dest_rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(clip, dest)
    info = probe_video(dest) or {}
    rec = dict(_credibility_record(project) or {"on": True})
    old = rec.get("host") or {}
    rec["host"] = {"layout": _cred.CREDIBILITY_HOST_LAYOUT, "frame": "", "file": dest_rel,
                   "seconds": round(float(info.get("seconds") or media_seconds(dest) or 0), 3),
                   "w": int(info.get("w") or 1920), "h": int(info.get("h") or 1080),
                   "voice_text": line, "made": time.time()}
    with project.lock:
        project.data["credibility"] = rec
        project.save()
    if old.get("file") and old["file"] != dest_rel:
        _unlink_rel(project, old["file"])
    return rec


def credibility_make(project: "Project", *, voice_cfg: Optional[dict], heygen: Optional[dict],
                     speak: Optional[Callable], render: Optional[Callable],
                     cancel=None, status: Callable = lambda *a, **k: None) -> dict:
    """Voice the bumper and, when a presenter template is configured, render it.

    `speak(text) -> Path` writes the audio. `render(audio: Path) -> Path` writes
    the presenter mp4 using the saved HeyGen template (the caller holds the key).
    A missing voice, a missing template, or a failed call leaves the narrated
    slide in place and does not raise.
    """
    credibility_ensure(project)
    if credibility_mode(project) == "file":
        return {"mode": "file", "message": "This episode uses the uploaded credibility clip."}
    line = _cred.spoken_line(_credibility_record(project))
    if not voice_cfg or speak is None:
        return {"mode": "fallback", "message": "Credibility bumper is the narrated slide. No voice is configured."}
    status("credibility", "Reading the credibility line…", 0.2)
    try:
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        audio = Path(speak(line))
        try:
            credibility_set_talk(project, audio, line, voice=str(voice_cfg.get("voice_name") or ""))
        finally:
            if audio.name.startswith("credibility_raw"):
                audio.unlink(missing_ok=True)
    except Cancelled:
        raise
    except Exception as e:
        return {"mode": "fallback", "message": f"Credibility line was not voiced ({e}). The on-screen bumper is used."}
    template = str((heygen or {}).get("template_id") or "").strip()
    if not template or render is None:
        return {"mode": "fallback", "voiced": True,
                "message": "Credibility line is voiced. No HeyGen presenter is configured, so the 40+ years graphic stays."}
    status("credibility", "Making the presenter clip…", 0.55)
    try:
        if cancel is not None and cancel.is_set():
            raise Cancelled()
        talked = _credibility_record(project).get("talk") or {}
        src = project.dir / (talked.get("file") or "")
        padded = project.dir / "working" / "media" / "credibility_heygen.mp3"
        pad = int(round(INSERT_HOST_PAD_IN * 1000))
        _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-af",
              f"adelay={pad}|{pad},apad=pad_dur={INSERT_HOST_PAD_OUT:.3f}", "-ac", "1", "-ar", "44100",
              "-c:a", "libmp3lame", "-b:a", "192k", str(padded)])
        video = Path(render(padded))
        credibility_set_host_clip(project, video)
    except Cancelled:
        raise
    except Exception as e:
        return {"mode": "fallback", "voiced": True,
                "message": f"Presenter clip was not made ({e}). The narrated bumper is used."}
    finally:
        padded_path = project.dir / "working" / "media" / "credibility_heygen.mp3"
        if padded_path.is_file():
            padded_path.unlink(missing_ok=True)
    return {"mode": "presenter", "message": "Credibility presenter clip is ready."}


def credibility_payload(project: "Project", *, logos: dict, values: dict, logo_choices: dict) -> Optional[dict]:
    """What apply_bookends needs, or None when the bumper is off or not saved yet."""
    rec = _credibility_record(project)
    if not _cred.is_on(rec):
        return None
    line = _cred.spoken_line(rec)
    mode = credibility_mode(project)
    host = credibility_host_ready(project) if mode == "presenter" else None
    talk = rec.get("talk") or {}
    file_path = _credibility_file_path(project, rec) if mode == "file" else None
    talk_ready = bool(talk.get("file")) and float(talk.get("seconds") or 0) > 0 and (project.dir / talk["file"]).is_file()
    if mode == "file" and file_path is not None:
        dur = float(rec.get("seconds") or 0) or _cred.spoken_seconds(line)
    elif talk_ready:
        # The presenter clip is this voice plus a little silence. The slide is the voice.
        dur = float(talk["seconds"])
    elif mode == "presenter" and host:
        dur = max(1.0, float(host.get("seconds") or 0) - INSERT_HOST_PAD_IN - INSERT_HOST_PAD_OUT)
    else:
        dur = _cred.spoken_seconds(line)
    dur = round(max(1.0, float(dur)), 3)
    layout = (host or {}).get("layout") or ""
    raw = _cred.section_html(_cred.CREDIBILITY_ID, line, host=layout)
    section = compile_insert_section(
        project, {"id": _cred.CREDIBILITY_ID, "role": _cred.CREDIBILITY_ROLE, "kind": "slide",
                  "html": raw, "talk": {"text": line, "seconds": dur}, "host": host or {}},
        plan=project.plan(), logos=logos, values=values, logo_choices=logo_choices)
    return {"dur": dur, "label": "Credibility", "spoken": line, "section": section,
            "host": host, "role": _cred.CREDIBILITY_ROLE}


def credibility_talk_plan(project: "Project", compiled: dict, start: float, end: float) -> list:
    """The bumper's voice. An uploaded clip carries its own sound, so it is left out."""
    if credibility_mode(project) not in ("fallback", "presenter"):
        return []
    rec = _credibility_record(project)
    talk = rec.get("talk") or {}
    if not talk.get("file") or not (project.dir / talk["file"]).is_file():
        return []
    slides = {m["id"]: m for m in (compiled or {}).get("slides") or []}
    meta = slides.get(_cred.CREDIBILITY_ID)
    if not meta:
        return []
    p0, p1 = float(meta["t0"]), float(meta["t1"])
    a, b = max(p0, float(start)), min(p1, float(end))
    if b - a < 0.05:
        return []
    skip = a - p0
    return [{"path": str(project.dir / talk["file"]), "audio": "clip", "sound_fade": False,
             "offset": round(a - float(start), 3), "show": round(b - a, 3),
             "src_skip": round(skip, 3),
             "seconds": round(max(0.05, float(talk.get("seconds") or 0) - skip), 3)}]


def credibility_overlay_item(compiled: dict, project: "Project") -> Optional[dict]:
    """The uploaded bumper file as a full-frame overlay, or None."""
    if credibility_mode(project) != "file":
        return None
    rec = _credibility_record(project)
    path = _credibility_file_path(project, rec)
    window = (compiled.get("clock") or {}).get("credibility")
    if path is None or not window:
        return None
    spec = {"file": str(path), "start": 0, "seconds": float(rec.get("seconds") or window.get("dur") or 0),
            "audio": "clip", "volume": 0}
    return {"path": rec.get("file") or str(path), "audio": "clip", "sound_fade": False,
            "gain_db": bookend_gain_db(spec), "offset": float(window["wall0"]),
            "show": float(window["dur"]), "src_skip": 0.0, "seconds": float(window["dur"]),
            "w": 1920, "h": 1080, "head_fade": 0.0, "tail": 0.0,
            "enter_style": "", "leave_style": "", "fx_amp": 1}


# The script asks for the subscribe itself (user, 2026-12-19, of the weekly episode: "slide 9 already is the reminder
# to subscribe so we don't need to add the subscribe now scene any more just make sure to put the red "subscribe"
# button on the slide as well"). When the narration says "subscribe", the app's own subscribe slide is left out
# (it comes back with On under 🔔 Subscribe ask: the user's pick wins), and the slide of those words shows the
# red button: the writer puts <div class="yt-sub">Subscribe</div> there, and a kicker that only says Subscribe
# becomes one.
_SUB_SAID_RE = re.compile(r"\bsubscrib(?:e|ing)\b", re.I)
_SUB_KICKER_RE = re.compile(r'<div class="kicker"([^>]*)>\s*subscribe\s*</div>', re.I)


def script_asks_subscribe(project: "Project") -> bool:
    """Does the narration itself ask the viewer to subscribe?"""
    try:
        return bool(_SUB_SAID_RE.search(project.read("spoken.txt") or ""))
    except Exception:  # noqa: BLE001
        return False


def subscribe_out(project: "Project") -> bool:
    """Is the app's subscribe slide left out of this video: turned off, or the script asks already (unless the
    user turned the slide on for this video)?"""
    return subscribe_is_off(project.data) or (not project.data.get("subscribe_keep") and script_asks_subscribe(project))


def subscribe_record(data: Optional[dict]) -> Optional[dict]:
    return next((v for v in inserts_of(data) if v.get("role") == SUBSCRIBE_ROLE), None)


def subscribe_is_off(data: Optional[dict]) -> bool:
    return bool((data or {}).get("subscribe_off"))


def subscribe_anchor(slides: list, narr_len: float, at: float = SUBSCRIBE_AT) -> str:
    """The slide the subscribe slide follows: the break nearest `at` of the
    narration (narration time), after the hook opening and before the last slide,
    never right after a chapter card. A chapter break (the end of a chapter) within
    SUBSCRIBE_CHAPTER_PULL wins. "" when no break is
    within SUBSCRIBE_REACH (this cut does not get that far)."""
    real = [m for m in slides or [] if not m.get("insert") and m.get("kind") not in ("intro", "end", "video")]
    narr_len = float(narr_len or 0)
    if len(real) < 2 or narr_len <= 0:
        return ""
    target = at * narr_len
    first = _opening_limit(real)
    lo = first if first < len(real) else 1
    cands = []
    for k in range(max(1, lo), len(real) - 1):
        if _slide_kind(real[k]) == "chapter":      # not between a chapter card and its first slide
            continue
        t = float(real[k].get("narr_t1", real[k]["t1"]))
        cands.append((abs(t - target), _slide_kind(real[k + 1]) == "chapter", real[k]["id"]))
    cands = [c for c in cands if c[0] <= SUBSCRIBE_REACH * narr_len]
    if not cands:
        return ""
    near = [c for c in cands if c[1] and c[0] <= SUBSCRIBE_CHAPTER_PULL * narr_len]
    return min(near or cands)[2]


def subscribe_after(project: "Project", slides: list) -> str:
    """Where the subscribe slide goes in this version: its place near SUBSCRIBE_AT,
    or the slide the user put it after. "" when off or not in this cut."""
    rec = subscribe_record(project.data)
    if rec is None or subscribe_out(project):
        return ""
    if not rec.get("auto", True):
        ids = {m.get("id") for m in slides or []}
        return rec.get("after") or "" if (rec.get("after") or "") in ids else ""
    return subscribe_anchor(slides, float(project.data.get("audio_seconds") or 0))


def subscribe_series_text(project: "Project") -> str:
    """The subscribe words of a series that has its own: the weekly Elon update says a report comes out every
    week (user 2026-12-20; its script has no subscribe ask). "" for any other video."""
    try:
        from linedrive_azure.agents import elon_weekly
        if elon_weekly.wants_weekly(project.data.get("title") or ""):
            return elon_weekly.SUBSCRIBE_LINE
    except Exception:  # noqa: BLE001
        pass
    return ""


def subscribe_ensure(project: "Project", text: str = "") -> Optional[dict]:
    """The video's subscribe slide, added (with `text`, or the default words) when
    it has none and is not turned off. None when turned off, or when the script asks already."""
    if subscribe_out(project):
        return None
    words = (subscribe_series_text(project) or str(text or "").strip() or SUBSCRIBE_DEFAULT_TEXT)[:INSERT_TALK_MAX]

    def add(items):
        rec = next((v for v in items if v.get("role") == SUBSCRIBE_ROLE), None)
        if rec is None:
            rec = {"id": "vi_" + uuid.uuid4().hex[:8], "after": "", "kind": "slide", "role": SUBSCRIBE_ROLE,
                   "auto": True, "clip": "", "sound": "talk", "talk": {"text": words}, "html": "",
                   "host": {"layout": SUBSCRIBE_HOST, "frame": ""}, "created": time.time()}
            items.append(rec)
        elif "host" not in rec:         # made before the presenter default: her place on the right
            rec["host"] = {"layout": SUBSCRIBE_HOST, "frame": ""}
        return dict(rec)
    return _inserts_mutate(project, add)


def subscribe_set(project: "Project", *, on: Optional[bool] = None, move: str = "",
                  slides: Optional[list] = None) -> Optional[dict]:
    """Turn the subscribe slide on or off for this video, or move it: "earlier" /
    "later" (one slide break, then it stays there) or "auto" (back near SUBSCRIBE_AT)."""
    if on is not None:
        with project.lock:
            if on:
                project.data.pop("subscribe_off", None)
                project.data["subscribe_keep"] = True       # (the user wants it, also when the script asks already)
            else:
                project.data["subscribe_off"] = True
                project.data.pop("subscribe_keep", None)
            project.save()
        if not on:
            return None
    rec = subscribe_ensure(project)
    if not move or rec is None:
        return rec
    real = [m for m in slides or [] if not m.get("insert")]
    ids = [m["id"] for m in real]
    if move == "auto":
        new_after, auto = rec.get("after") or "", True
    else:
        cur = subscribe_after(project, real) or (rec.get("after") or "")
        if cur not in ids:
            raise InsertError("The subscribe slide is not in this cut of the video.")
        k = ids.index(cur) + (-1 if move == "earlier" else 1)
        if not (0 <= k < len(ids) - 1):
            raise InsertError("It cannot move further that way.")
        new_after, auto = ids[k], False

    def edit(items):
        r = next((v for v in items if v.get("role") == SUBSCRIBE_ROLE), None)
        if r is None:
            raise InsertError("The subscribe slide is no longer there.")
        r["after"], r["auto"] = new_after, auto
        return dict(r)
    return _inserts_mutate(project, edit)


def _channel_info() -> dict:
    try:
        import explainer_end_screen as _endcard
        ch = _endcard._channel(_endcard.load_series_config())
        return {"name": ch.get("name") or "AI with Roz", "handle": ch.get("handle") or ""}
    except Exception:  # noqa: BLE001 - a missing config still gets a slide
        return {"name": "AI with Roz", "handle": "@AIwithRozChannel"}


def _channel_name() -> str:
    return _channel_info()["name"]


# The presenter's half on a subscribe slide by default (user 2026-12-02: "make the right
# have a presenter window as we will render her saying the subscribe script").
SUBSCRIBE_HOST = "right"
_SUB_ICONS = {
    "bell": '<path d="M12 3a6 6 0 0 0-6 6v3.6L4.4 15.4A1 1 0 0 0 5.3 17h13.4a1 1 0 0 0 .9-1.6L18 12.6V9a6 6 0 0 0-6-6z" '
            'fill="currentColor"/><path d="M9.6 19a2.4 2.4 0 0 0 4.8 0" fill="none" stroke="currentColor" stroke-width="1.8" '
            'stroke-linecap="round"/>',
    "like": '<path d="M7 10v10H4a1 1 0 0 1-1-1v-8a1 1 0 0 1 1-1h3z" fill="currentColor"/><path d="M9 10l3.6-6.2a1.6 1.6 0 0 1 '
            '2.9 1.2L14.6 9h4.6a1.8 1.8 0 0 1 1.8 2.1l-1.3 7.2A2 2 0 0 1 17.7 20H9V10z" fill="currentColor"/>',
    "spark": '<path d="M12 1.5l2.2 8.3 8.3 2.2-8.3 2.2L12 22.5l-2.2-8.3L1.5 12l8.3-2.2z" fill="currentColor"/>',
}


def _sub_icon(name: str, size: int, color: str, attrs: str = "") -> str:
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" style="color:{color}"{attrs}>'
            f'{_SUB_ICONS[name]}</svg>')


def subscribe_section(iid: str, text: str, seconds: float, channel: str = "", host: str = "") -> str:
    """The built-in subscribe slide, timed on its own words (user 2026-12-02: "a bit more
    stylized"; 2026-12-04: "The background should be the same blurred background of the scenes,
    the subscribe button should be red ... show animation of the subscribe button and like
    button being clicked with click sound").

    One dark panel on the frame (the faded 3D scene shows around it: the section's class scene-back):
    a gold kicker, the first sentence of its words as the headline and the ask under it; the
    channel card with the channel's photo (channel_photo_uri; its initials when there is none),
    its name and a red Subscribe button; a Like chip and a bell chip. A pointer comes in,
    presses Like (it turns blue), goes on to Subscribe and presses it (it shows the tick, the
    bell comes on and rings); each press has a click sound (data-sfx="click"). With her clip
    made, the presenter stands in the right half (the default, SUBSCRIBE_HOST) and the panel
    sits on the left; a left presenter mirrors it, a corner window keeps its corner clear, a
    full-frame presenter gets the card alone in a lower row. With no presenter it is centred."""
    secs = max(1.5, float(seconds or 0))

    def at(f: float) -> str:
        return f"+{max(0.0, f * secs):.2f}"

    def ats(t: float) -> str:
        return f"+{max(0.0, t):.2f}"
    info = _channel_info()
    name = channel or info["name"]
    handle = info.get("handle") or ""
    words = " ".join(str(text or "").split())
    sentences = re.split(r"(?<=[.!?])\s", words) if words else []
    sentence = sentences[0] if sentences else ""
    head = sentence if 0 < len(sentence) <= 90 else ""
    # The ask under the headline ("Thank you for watching this far." / "If this is useful, please subscribe.").
    sub = sentences[1] if head and len(sentences) > 1 and len(sentences[1]) <= 70 else ""
    first = " ".join(words.split()[:6]) or "Subscribe"
    esc = _html.escape
    full = host == "full"
    x0, w = {"right": (120, 920), "left": (880, 920), "pip": (160, 1000)}.get(host, (330, 1260))
    if full:
        x0, w = 120, 920
    card_y = 800 if full else 540
    av = 132
    btn_w, btn_h = 350, 100
    pad = 40
    btn_x = x0 + w - pad - btn_w
    btn_y = card_y + (220 - btn_h) // 2
    names = re.findall(r"[A-Za-z0-9]+", name)
    initials = ((names[0][0] + names[-1][0]) if len(names) > 1 else (names[0][:2] if names else "AI")).upper()
    chip_y = card_y + 260
    chip_w = (w - 40) // 2
    # The pointer's two stops (its tip): on the Like chip, then on the Subscribe button.
    like_xy = (x0 + chip_w // 2 + 46, chip_y + 52)
    sub_xy = (btn_x + btn_w // 2 + 30, btn_y + 56)
    # When things happen, in seconds of the slide's own voice: the pointer comes in, Like, on to Subscribe.
    glide, shift = min(0.7, 0.14 * secs), min(0.8, 0.16 * secs)
    t_like = 0.44 * secs
    t_sub = max(0.70 * secs, t_like + 0.06 * secs + shift + 0.1)
    if full:                       # (no chips beside a full-frame presenter: the pointer goes straight to Subscribe)
        t_sub = 0.5 * secs
    css = (
        f".sub-panel {{ position:absolute; left:{x0 - 44}px; top:92px; width:{w + 88}px; height:846px; border-radius:44px; "
        "background:rgba(11,15,22,0.94); border:2px solid #2a3446; }"
        f" .sub-card {{ position:absolute; left:{x0}px; top:{card_y}px; width:{w}px; height:220px; border-radius:36px; "
        "background:#161d2b; border:3px solid #2f3a50; }"
        f" .sub-av {{ position:absolute; left:{x0 + pad}px; top:{card_y + 44}px; width:{av}px; height:{av}px; border-radius:66px; "
        "background:#f5b83d; color:#090c12; display:flex; align-items:center; justify-content:center; font-size:52px; "
        "font-weight:900; overflow:hidden; background-size:cover; background-position:center; }"
        " .sub-av.has-photo { color:transparent; border:4px solid #f2f4f8; box-sizing:border-box; }"
        f" .sub-name {{ position:absolute; left:{x0 + pad + av + 30}px; top:{card_y + 54}px; width:{btn_x - x0 - pad - av - 50}px; "
        "font-size:50px; font-weight:800; color:#f2f4f8; white-space:nowrap; }"
        f" .sub-handle {{ position:absolute; left:{x0 + pad + av + 30}px; top:{card_y + 122}px; font-size:30px; color:#8a94a6; }}"
        f" .sub-btnbox {{ position:absolute; left:{btn_x}px; top:{btn_y}px; width:{btn_w}px; height:{btn_h}px; }}"
        " .sub-btn { position:absolute; left:0; top:0; width:100%; height:100%; border-radius:50px; "
        "display:flex; align-items:center; justify-content:center; font-size:38px; font-weight:800; letter-spacing:0.05em; "
        "white-space:nowrap; color:#ffffff; }"
        " .sub-on { background:#ff0033; }"
        " .sub-done { background:#cc0029; }"
        f" .sub-chipbox {{ position:absolute; top:{chip_y}px; width:{chip_w}px; height:92px; }}"
        " .sub-chip { position:absolute; left:0; top:0; width:100%; height:100%; box-sizing:border-box; border-radius:46px; "
        "background:#1a2232; border:2px solid #2f3a50; display:flex; align-items:center; justify-content:center; gap:18px; "
        "font-size:36px; font-weight:700; color:#f2f4f8; }"
        " .sub-liked { background:#16284a; border-color:#4c8dff; }"
        " .sub-cur { position:absolute; width:72px; height:90px; }"
        f" .sub-text {{ position:absolute; left:{x0}px; width:{w}px; }}"
        " .sub-spark { position:absolute; }"
    )
    centred = host not in ("right", "left", "pip") and not full
    align = "text-align:center;" if centred else ""
    # No HUD: a short interstitial, and the top-right tracker would sit over her panel.
    parts = [f'<section id="{esc(iid)}" data-at="{esc(first, quote=True)}" class="scene-back" data-kind="slide" data-hud="off">',
             f"<style>{css}</style>"]
    if not full:
        parts.append('<div class="sub-panel" data-anim="up"></div>')
        # The kicker, a gold rule, the headline and the ask under it, stacked in one column.
        rule_margin = "14px auto 22px" if centred else "14px 0 22px"
        parts.append(f'<div class="sub-text" style="top:150px; {align}">'
                     f'<div class="kicker" data-anim="fade">{esc(name)}</div>'
                     f'<svg width="120" height="8" viewBox="0 0 120 8" style="display:block; margin:{rule_margin}">'
                     '<line x1="4" y1="4" x2="116" y2="4" stroke="#f5b83d" stroke-width="6" stroke-linecap="round" '
                     'data-anim="draw"/></svg>'
                     + (f'<h2 class="h2" data-anim="words" style="margin:0; text-wrap:balance">{esc(head)}</h2>' if head else "")
                     + (f'<p class="lead" data-anim="fade" data-at="{at(0.3)}" style="margin:18px 0 0">{esc(sub)}</p>'
                        if sub else "")
                     + "</div>")
    parts += [
        f'<div class="sub-card" data-anim="up" data-at="{at(0.04)}"></div>',
        f'<div class="sub-av" data-anim="pop" data-at="{at(0.08)}">{esc(initials)}</div>',
        f'<div class="sub-name" data-anim="left" data-at="{at(0.10)}">{esc(name)}</div>',
    ]
    if handle:
        parts.append(f'<div class="sub-handle" data-anim="fade" data-at="{at(0.13)}">{esc(handle)}</div>')
    # The button: red; pressed by the pointer it dips, shows the tick and stays red.
    parts.append(
        f'<div class="sub-btnbox" data-anim="press" data-at="{ats(t_sub - 0.12)}">'
        f'<div class="sub-btn sub-on" data-anim="pop" data-at="{at(0.15)}" data-out-at="{ats(t_sub)}" data-out="fade">SUBSCRIBE</div>'
        f'<div class="sub-btn sub-done" data-anim="pop ring" data-at="{ats(t_sub)}" data-sfx="click">✓ SUBSCRIBED</div>'
        "</div>")
    if not full:
        parts += [
            f'<div class="sub-chipbox" style="left:{x0}px" data-anim="press" data-at="{ats(t_like - 0.12)}">'
            f'<div class="sub-chip" data-anim="pop" data-at="{at(0.19)}" data-out-at="{ats(t_like)}" data-out="fade">'
            + _sub_icon("like", 44, "#8a94a6") + "Like</div>"
            f'<div class="sub-chip sub-liked" data-anim="pop ring" data-at="{ats(t_like)}" data-sfx="click">'
            + _sub_icon("like", 44, "#4c8dff") + "Liked</div></div>",
            f'<div class="sub-chipbox" style="left:{x0 + chip_w + 40}px">'
            f'<div class="sub-chip" data-anim="pop" data-at="{ats(t_sub + 0.14)}">'
            + _sub_icon("bell", 44, "#f5b83d", f' data-anim="pop ring" data-at="{ats(t_sub + 0.22)}" data-loop="pulse"')
            + "Bell on</div></div>",
        ]
    # The pointer: in from below to its first stop, then on to the Subscribe button.
    arrow = ('<svg width="72" height="90" viewBox="0 0 24 30"><path d="M3 2 L3 24 L8.6 18.6 L12.4 27.4 L16.2 25.8 L12.4 17 L20 17 Z" '
             'fill="#f2f4f8" stroke="#090c12" stroke-width="1.6" stroke-linejoin="round"/></svg>')
    gone = ats(max(t_sub + 0.7, 0.92 * secs))
    if full:
        parts.append(f'<div class="sub-cur" style="left:{sub_xy[0] - 9}px; top:{sub_xy[1] - 6}px" data-anim="glide" data-move="-120,200" '
                     f'data-at="{ats(t_sub - glide - 0.25)}" data-dur="{glide:.2f}" data-out-at="{gone}" data-out="fade">{arrow}</div>')
    else:
        parts.append(f'<div class="sub-cur" style="left:{like_xy[0] - 9}px; top:{like_xy[1] - 6}px" data-anim="glide" data-move="-140,210" '
                     f'data-at="{ats(t_like - glide - 0.25)}" data-dur="{glide:.2f}" data-out-at="{gone}" data-out="fade">'
                     f'<div data-anim="shift" data-move="{sub_xy[0] - like_xy[0]},{sub_xy[1] - like_xy[1]}" '
                     f'data-at="{ats(t_like + 0.06 * secs)}" data-dur="{shift:.2f}">{arrow}</div></div>')
        # Sparks at the panel's corners.
        for k, (dx, dy, size, color) in enumerate(((w - 30, 126, 34, "#f5b83d"), (-20, 336, 26, "#f2f4f8"),
                                                   (w - 80, 486, 22, "#f2f4f8"))):
            parts.append(f'<div class="sub-spark" style="left:{x0 + dx}px; top:{dy}px" data-anim="pop" '
                         f'data-at="{at(0.08 + 0.1 * k)}">' + _sub_icon("spark", size, color, ' data-loop="twinkle"') + "</div>")
    parts.append("</section>")
    return "".join(parts)


# 🏷️ One logo, one product (user, 2026-12-20: "please make clear the difference between grok and grok bot -- there
# should be separate icons I upload for each for each of these elon weekly videos"). A slide written before the
# writer's rule shows the Grok logo beside the words "Grok Bot". Where a logo is followed by (or has as its alt)
# the name of a product that is that logo's name plus more words, and that product is known (PRODUCT_VARIANTS, or a
# logo the video has under that longer name), the logo's key becomes the longer product's. With no file for it yet
# the app shows its name as a text badge and lists it under Logos for the user's own icon.
PRODUCT_VARIANTS = {"grok": ("Grok Bot",), "claude": ("Claude Code",), "gemini": ("Gemini Spark",), "chatgpt": ("ChatGPT Agent",)}
_LOGO_TAG_RE = re.compile(r'<(img|image)\b([^>]*?)\bdata-logo="([^"]+)"([^>]*)>')


def split_product_logos(raw: str, logos: Optional[dict] = None) -> str:
    if "data-logo" not in (raw or ""):
        return raw
    longer: dict = {}
    for base, names in PRODUCT_VARIANTS.items():
        longer.setdefault(base, []).extend(names)
    for key, rec in (logos or {}).items():
        base = str(key).split("-", 1)[0]
        name = str((rec or {}).get("name") or "").strip()
        if "-" in str(key) and name and name not in longer.setdefault(base, []):
            longer[base].append(name)

    def one(m):
        key = logo_key(m.group(3))
        names = longer.get(key)
        if not names:
            return m.group(0)
        alt = re.search(r'\balt="([^"]*)"', m.group(2) + m.group(4))
        after = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", raw[m.end():m.end() + 260])).strip()
        for name in sorted(names, key=len, reverse=True):
            low = name.lower()
            if (alt and alt.group(1).strip().lower() == low) or re.match(re.escape(low) + r"\b", after.lower()):
                tag = m.group(0).replace(f'data-logo="{m.group(3)}"', f'data-logo="{slug(name)}"', 1)
                return re.sub(r'\balt="[^"]*"', f'alt="{_html.escape(name)}"', tag, count=1) if alt else tag
        return m.group(0)
    return _LOGO_TAG_RE.sub(one, raw)


# 🎉 A slide the writer made for the subscribe ask (it has the red button, class yt-sub) is a lively one (user,
# 2026-12-20, of a small bell, a small button and two words on an empty frame: "make the subscribe scene much
# livelier, large icons, more animations"): the button is twice the size and breathes, a big like thumb pops in
# beside it, and sparks of three sizes pop in across the frame one after another and twinkle. All timed from the
# slide's start, so it needs no words of its own. The app's own subscribe card (class sub-card) has its own show.
_SUB_LIVE_SPARKS = ((150, 140, 64, "#f5b83d"), (1620, 240, 70, "#f2f4f8"), (380, 820, 40, "#f2f4f8"), (1180, 170, 54, "#f5b83d"),
                    (1450, 860, 58, "#f2f4f8"), (700, 150, 34, "#f2f4f8"), (1750, 640, 46, "#f5b83d"), (980, 900, 36, "#f5b83d"),
                    (240, 480, 30, "#f2f4f8"), (1680, 90, 28, "#ff4d6a"), (560, 940, 48, "#f5b83d"), (1320, 520, 26, "#f2f4f8"))
_SUB_LIVE_SEC_RE = re.compile(r"(<section\b)([^>]*>)(.*?)(</section>)", re.S)


def liven_subscribe(raw: str) -> str:
    def one(m):
        body = m.group(3)
        if 'class="yt-sub"' not in body or "sub-card" in body or "data-sublive" in m.group(2):
            return m.group(0)
        body = re.sub(r'(<div class="yt-sub")((?:(?!data-loop)[^>])*>)', r'\1 data-loop="pulse"\2', body, count=1)
        fx = ['<div class="sub-live-fx" aria-hidden="true">']
        for k, (x, y, size, color) in enumerate(_SUB_LIVE_SPARKS):
            fx.append(f'<div class="sub-spark" style="left:{x}px; top:{y}px" data-anim="pop" data-at="+{0.15 + 0.12 * k:.2f}">'
                      + _sub_icon("spark", size, color, ' data-loop="twinkle"') + "</div>")
        fx.append('<div class="sub-live-like" data-anim="pop ring" data-at="+0.70">' + _sub_icon("like", 190, "#f2f4f8", ' data-loop="float"') + "</div>")
        fx.append("</div>")
        return m.group(1) + ' data-sublive="1"' + m.group(2) + body + "".join(fx) + m.group(4)
    return _SUB_LIVE_SEC_RE.sub(one, raw) if 'class="yt-sub"' in (raw or "") else raw


def voice_timeline(words: list, shift: float = 0.0) -> "Timeline":
    """A clip's transcribed words ({text, start, end} from the clip's own start)
    moved to where the clip starts playing."""
    out = [{"text": str(w.get("text") or ""), "start": round(float(w["start"]) + shift, 3),
            "end": round(float(w["end"]) + shift, 3)} for w in words or [] if str(w.get("text") or "").strip()]
    return Timeline(out, (out[-1]["end"] - shift) if out else 0.0)


def talk_timeline(text: str, seconds: float, timed: Optional[list] = None) -> "Timeline":
    """Word times for a talk track read from `text`. `timed`: the words' measured times in its sound file
    ([{text, start, end}], ElevenLabs forced alignment, kept with the talk track): used when they cover the text
    (user, 2026-12-23: "the audio of the script is not in beat with the quote text on the 3D scenes"). Without
    them the words are spread over its length by their size, with a breath after each sentence and comma: close
    enough for a slide's parts, not for a quote that lights word by word."""
    words = [w for w in re.split(r"\s+", str(text or "").strip()) if w]
    seconds = max(0.2, float(seconds or 0))
    if not words:
        return Timeline([], seconds)
    try:
        real = [{"text": str(w["text"]), "start": round(float(w["start"]), 3), "end": round(float(w["end"]), 3)}
                for w in timed or [] if str(w.get("text") or "").strip()]
    except (KeyError, TypeError, ValueError):
        real = []
    if real and abs(len(real) - len(words)) <= max(2, len(words) // 8) and real[-1]["end"] <= seconds + 1.0:
        return Timeline(real, seconds)
    weights = [len(w) + 1 + (6 if re.search(r"[.!?]$", w) else 3 if re.search(r"[,;:]$", w) else 0) for w in words]
    a, b = min(0.1, seconds * 0.05), max(seconds - 0.12, seconds * 0.9)
    k, t, out = (b - a) / max(1, sum(weights)), a, []
    for w, wt in zip(words, weights):
        talk = (len(w) + 1) * k
        out.append({"text": w, "start": round(t, 3), "end": round(t + talk, 3)})
        t += wt * k
    return Timeline(out, seconds)


def insert_set_html(project: "Project", iid: str, html: str) -> dict:
    """Save the slide Claude made for a new slide (its <section>)."""
    def edit(items):
        rec = next((v for v in items if v["id"] == iid), None)
        if rec is None or rec.get("kind") != "slide":
            raise InsertError("That new slide is no longer there.")
        rec["html"] = html
        rec["made"] = time.time()
        return dict(rec)
    return _inserts_mutate(project, edit)


def _insert_fallback_section(iid: str, text: str) -> str:
    """A new slide before Claude has made it: its first sentence as a headline."""
    first = re.split(r"(?<=[.!?])\s", (text or "").strip())[0] or "New slide"
    at = " ".join(first.split()[:6])
    return (f'<section id="{_html.escape(iid)}" data-at="{_html.escape(at, quote=True)}" data-kind="slide">'
            f'<h1 class="h1" data-anim="rise">{_html.escape(first[:120])}</h1></section>')


def insert_host_ready(project: "Project", rec: dict) -> Optional[dict]:
    """A new slide's presenter, when it has a layout and a clip made from its
    current voice: {layout, frame, file (absolute), seconds, w, h}; else None."""
    host = rec.get("host") or {}
    talk = rec.get("talk") or {}
    if host.get("layout") not in HOST_LAYOUTS or not host.get("file"):
        return None
    path = project.dir / host["file"]
    if not path.is_file() or abs(float(host.get("voice_made") or 0) - float(talk.get("made") or -1)) > 0.001:
        return None
    orig = project.dir / host["orig"] if host.get("orig") else path
    return {"layout": host["layout"], "frame": host.get("frame") or "", "file": str(path),
            # (a 4K copy is for renders; the preview plays the clip HeyGen made)
            "preview": str(orig if orig.is_file() else path),
            "seconds": float(host.get("seconds") or 0), "w": int(host.get("w") or 1920), "h": int(host.get("h") or 1080)}


def insert_host_waiting(project: "Project", rec: dict) -> Optional[dict]:
    """A new slide's presenter spot when it is picked but her clip is not made yet (or was made from
    an older voice): {layout, frame}; else None. The preview shows the stand-in panel there (user,
    2026-12-04: it "does not show the presenter placeholder when I select the presenter")."""
    host = rec.get("host") or {}
    if host.get("layout") not in HOST_LAYOUTS or insert_host_ready(project, rec):
        return None
    return {"layout": host["layout"], "frame": host.get("frame") or ""}


def insert_set_host(project: "Project", iid: str, layout: str, frame: str = "") -> dict:
    """Where a new slide's presenter goes ("" for none). The slide makes room
    for her once her clip is made (and Claude lays the slide out around her)."""
    layout = (layout or "").strip()
    if layout and layout not in HOST_LAYOUTS:
        raise InsertError("Pick where the presenter goes.")
    frame = (frame or "").strip() if layout == "pip" else ""

    def edit(items):
        rec = next((v for v in items if v["id"] == iid), None)
        if rec is None or rec.get("kind") != "slide":
            raise InsertError("That new slide is no longer there.")
        rec["host"] = {**(rec.get("host") or {}), "layout": layout, "frame": frame}
        return dict(rec)
    return _inserts_mutate(project, edit)


def insert_host_audio(project: "Project", iid: str, out: Path) -> float:
    """The new slide's voice with INSERT_HOST_PAD_IN / _OUT of silence around it,
    as an MP3 for HeyGen. Returns its length."""
    rec = next((v for v in inserts_of(project.data) if v["id"] == iid and v.get("kind") == "slide"), None)
    if rec is None or not _talk_ready(project, rec):
        raise InsertError("Make the new slide's voice first.")
    src = project.dir / rec["talk"]["file"]
    pad = int(round(INSERT_HOST_PAD_IN * 1000))
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-af",
          f"adelay={pad}|{pad},apad=pad_dur={INSERT_HOST_PAD_OUT:.3f}", "-ac", "1", "-ar", "44100",
          "-c:a", "libmp3lame", "-b:a", "192k", str(out)])
    return media_seconds(out)


def insert_set_host_clip(project: "Project", iid: str, clip: Path) -> dict:
    """Keep the presenter clip HeyGen made for a new slide (moved into the
    project), tied to the voice it was made from."""
    dest_rel = f"working/media/newslide_host_{iid}_{uuid.uuid4().hex[:6]}{Path(clip).suffix or '.mp4'}"
    dest = project.dir / dest_rel
    dest.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(clip, dest)
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "csv=p=0", str(dest)], capture_output=True, text=True)
    try:
        w, h = (int(x) for x in r.stdout.strip().split(",")[:2])
    except ValueError:
        w, h = 1920, 1080
    old: dict = {}

    def edit(items):
        rec = next((v for v in items if v["id"] == iid), None)
        if rec is None or rec.get("kind") != "slide":
            raise InsertError("That new slide is no longer there.")
        old.update(rec.get("host") or {})
        rec["host"] = {**{k: v for k, v in old.items() if k != "orig"},
                       "file": dest_rel, "seconds": round(media_seconds(dest), 3), "w": w, "h": h,
                       "voice_made": float((rec.get("talk") or {}).get("made") or 0), "made": time.time()}
        return dict(rec)
    try:
        rec = _inserts_mutate(project, edit)
    except InsertError:
        _unlink_rel(project, dest_rel)
        raise
    for gone in {old.get("file"), old.get("orig")} - {None, "", dest_rel}:      # the old clip and its 4K copy
        _unlink_rel(project, gone)
    return rec


def insert_topaz_todo(project: "Project", model: Optional[str] = None, names: Optional[list] = None,
                      ids: Optional[list] = None) -> list:
    """The new slides' presenter clips (the subscribe slide's too) to upscale with `model`: those not 4K
    yet, and those whose 4K copy came from a lesser Topaz model. Shaped like a presenter clip:
    {insert, orig, file, w, h, seconds} with absolute paths. (User, 2026-12-11: "the presenter clips in
    the scene for subscribe now never got upscaled to 4K": the upscale only looked at the main clips.)"""
    model = model or TOPAZ_MODEL
    order, out = list(TOPAZ_MODELS), []
    for rec in inserts_of(project.data):
        ready = insert_host_ready(project, rec) if rec.get("kind") == "slide" else None
        if not ready or (ids is not None and rec["id"] not in ids):
            continue
        orig = Path(ready["preview"])
        made = topaz_model_of(ready["file"])
        if not (ready["h"] < 2000 or (made is not None and order.index(made) > order.index(model))):
            continue
        if names and orig.name not in names:
            continue
        out.append({"insert": rec["id"], "role": rec.get("role") or "", "orig": str(orig), "file": ready["file"],
                    "w": ready["w"], "h": ready["h"], "seconds": ready["seconds"]})
    return out


def insert_host_clips(project: "Project") -> list:
    """Every new slide's presenter clip, for the Presenter tab: [{id, role, name, seconds, h, upscaled, topaz}]."""
    out = []
    for rec in inserts_of(project.data):
        ready = insert_host_ready(project, rec) if rec.get("kind") == "slide" else None
        if ready:
            out.append({"id": rec["id"], "role": rec.get("role") or "", "name": Path(ready["preview"]).name,
                        "seconds": ready["seconds"], "h": ready["h"], "upscaled": ready["preview"] != ready["file"],
                        "topaz": topaz_model_of(ready["file"])})
    return out


def insert_set_host_upscale(project: "Project", iid: str, up: Path) -> dict:
    """Use a 4K copy of a new slide's presenter clip in renders, after checking it is the same footage at
    the same length. The clip HeyGen made is kept (the preview plays it; a better model starts from it)."""
    rec = next((v for v in inserts_of(project.data) if v["id"] == iid and v.get("kind") == "slide"), None)
    ready = insert_host_ready(project, rec) if rec else None
    if not ready:
        raise InsertError("That new slide has no presenter clip.")
    orig, up = Path(ready["preview"]), Path(up)
    info = probe_video(up) or {}
    if not info.get("h") or abs(float(info.get("seconds") or 0) - ready["seconds"]) > 0.25 \
            or not _same_footage(orig, up, ready["seconds"]):
        raise InsertError(f"{up.name} is not an upscale of {orig.name}.")
    try:
        up_rel = up.resolve().relative_to(project.dir.resolve()).as_posix()
        orig_rel = orig.resolve().relative_to(project.dir.resolve()).as_posix()
    except ValueError:
        raise InsertError("The 4K copy must be in the project.") from None
    old: dict = {}

    def edit(items):
        r = next((v for v in items if v["id"] == iid), None)
        if r is None or r.get("kind") != "slide":
            raise InsertError("That new slide is no longer there.")
        old.update(r.get("host") or {})
        r["host"] = {**old, "orig": orig_rel, "file": up_rel, "w": int(info["w"]), "h": int(info["h"])}
        return dict(r)
    out = _inserts_mutate(project, edit)
    if old.get("file") not in (None, "", up_rel, orig_rel):          # a 4K copy from a lesser model
        _unlink_rel(project, old["file"])
    return out


def compile_insert_section(project: "Project", v: dict, *, plan: dict, logos: dict, values: dict,
                           logo_choices: dict, toon: Optional[dict] = None) -> dict:
    """A new slide's section compiled on its own talk track's clock (0 = the
    first word): {html, kind, warnings, made}. Its cue times are moved to the
    video's clock in apply_bookends."""
    talk = v.get("talk") or {}
    text, secs = talk.get("text") or "", float(talk.get("seconds") or 0)
    if v.get("voice"):          # a video slide's scene: on its clip's words, from the clip's start
        text = " ".join(w["text"] for w in v["voice"])
        secs = float((v.get("clip") or {}).get("seconds") or v.get("dur") or 0)
    raw = v.get("html") or ""
    made = bool(raw)
    m = re.search(r"<section\b[^>]*>", raw or "")
    if v.get("role") == _cred.CREDIBILITY_ROLE and (not made or not m):
        raw, made = _cred.section_html(v["id"], text, host=((v.get("host") or {}).get("layout") or "")), False
    elif (not made or not m) and v.get("role") == SUBSCRIBE_ROLE:
        raw, made = subscribe_section(v["id"], text, secs, channel=_channel_name(),
                                      host=((v.get("host") or {}).get("layout") or "")), False
    elif not made or not m:
        raw, made = _insert_fallback_section(v["id"], text), False
    else:   # its id is the new slide's, whatever Claude called it
        tag = re.sub(r'\bid="[^"]*"', f'id="{v["id"]}"', m.group(0))
        if f'id="{v["id"]}"' not in tag:
            tag = tag.replace("<section", f'<section id="{v["id"]}"', 1)
        raw = raw[:m.start()] + tag + raw[m.end():]
    # Its presenter is the one the user placed (her clip, or her stand-in while the clip is not made yet); none otherwise.
    host = v.get("host") or v.get("host_wait") or {}
    m = re.search(r"<section\b[^>]*>", raw)
    tag = re.sub(r'\sdata-(host|frame)="[^"]*"', "", m.group(0))
    if host.get("layout"):
        tag = tag.replace("<section", f'<section data-host="{host["layout"]}"'
                          + (f' data-frame="{host["frame"]}"' if host.get("frame") else ""), 1)
    raw = raw[:m.start()] + tag + raw[m.end():]
    try:
        clock_tl = voice_timeline(v["voice"]) if v.get("voice") else talk_timeline(text, secs, (v.get("talk") or {}).get("words"))
        comp_on = False if v.get("role") == _cred.CREDIBILITY_ROLE else comprehension_on(
            None, project.data.get("comprehension", True))
        out = compile_composition(raw, clock_tl, duration=secs, plan=plan, logos=logos,
                                  values=values, logo_choices=logo_choices, span=None, host_on=bool(host),
                                  comprehension=comp_on, toon=toon)
    except Exception as e:      # a broken slide must not stop the video
        out = compile_composition(_insert_fallback_section(v["id"], text), talk_timeline(text, secs),
                                  duration=secs, plan={}, logos={}, values={}, logo_choices={},
                                  comprehension=comprehension_on(None, project.data.get("comprehension", True)))
        out["warnings"] = [{"slide": v["id"], "msg": f"The new slide could not be laid out ({e}); its headline shows instead"}]
        made = False
    meta = (out.get("slides") or [{}])[0]
    # 🖍️ A new slide in a drawn cartoon video is a drawn scene too: its shots are drawn like any other's (user,
    # 2026-12-18: "I added a slide with text ... it didn't generate the slide as a cartoon scene").
    return {"html": out.get("html") or "", "kind": meta.get("kind") or "slide",
            "warnings": meta.get("warnings") or [], "made": made, "toon_shots": out.get("toon_shots") or [],
            # ✂️ An added slide laid out as a cut-out board has its footage cut-out too (user, 2026-12-24: "the
            # broll was not added to s105 and s108": two added boards whose cut-outs the app did not know of)
            "edit_tiles": out.get("edit_tiles") or []}


def _insert_clip_records(project: "Project") -> list:
    """Each video slide's clip as a clip record on that slide, played large in
    the middle; muted under a talk track."""
    out = []
    for v in resolve_inserts(project):
        c = v["clip"]
        if not c:          # a new slide: no clip
            continue
        audio = "clip" if v["sound"] == "clip" and c.get("has_audio", True) else "mute"
        # (cid: the clip itself, so the page's 🔍 Zoom slider finds this copy of it in the preview)
        out.append({**c, "id": v["id"], "cid": c.get("id") or "", "slide": v["id"], "place": v.get("place") or INSERT_PLACE,
                    "audio": audio, "video_slide": True})
    return out


def _tile_clip_records(project: "Project", compiled: Optional[dict]) -> list:
    """✂️ The footage cut-outs of the cut-out boards that have their clip, as clip records in the cut-out's own
    box and at its angle (explainer_edit). [] when the video has none."""
    if not (compiled or {}).get("edit_tiles") or not project.data.get("edit_tiles"):
        return []
    try:
        import explainer_edit as _edit
        return _edit.clip_records(project, compiled)
    except Exception as e:  # noqa: BLE001 - the cut-outs show their stand-in
        print(f"Footage cut-outs left out: {e}", file=sys.stderr)
        return []


def insert_audio_plan(project: "Project", compiled: dict, start: float, end: float) -> list:
    """Talk tracks that play in [start, end), as sound items for the mux."""
    slides = {m["id"]: m for m in (compiled or {}).get("slides") or []}
    out = []
    for v in resolve_inserts(project):
        meta, talk = slides.get(v["id"]), v.get("talk")
        if not meta or not talk:
            continue
        # It plays with the video, inside the video slide's beats (its "lead" / "trail").
        p0 = float(meta["t0"]) + float(meta.get("lead") or 0)
        p1 = float(meta["t1"]) - float(meta.get("trail") or 0)
        a, b = max(p0, float(start)), min(p1, float(end))
        if b - a < 0.05:
            continue
        skip = a - p0
        out.append({"path": str(project.dir / talk["file"]), "audio": "clip", "sound_fade": False,
                    "offset": round(a - float(start), 3),
                    "show": round(b - a, 3), "src_skip": round(skip, 3),
                    "seconds": round(max(0.05, float(talk["seconds"]) - skip), 3)})
    out.extend(credibility_talk_plan(project, compiled, start, end))
    return out


def _clip_fx_filters(style: str, amp: float, head: float, tail: float, show: float) -> str:
    """A timeline-limited ffmpeg effect on a clip, in the clip's own clock.

    Empty when this edge has no stylized transition, so a plain overlay
    command stays what it was.
    """
    windows = []
    if head > 0.02 and style:
        windows.append(f"between(t,0,{head:.3f})")
    if tail > 0.02:
        windows.append(f"between(t,{show:.3f},{show + tail:.3f})")
    if not windows:
        return ""
    enable = f"enable='{'+'.join(windows)}'"
    shift = max(4, int(round(12 * max(0.3, amp))))
    if style == "glitch":
        return (f",rgbashift=rh={shift}:bh=-{shift}:edge=wrap:{enable},"
                f"noise=alls={max(4, int(round(10 * amp)))}:allf=t+u:{enable}")
    if style == "pixel":
        block = 6 if amp < 0.75 else 10
        return f",pixelize=w={block}:h={block}:{enable}"
    if style == "warp":
        # The colour split goes first: after the lens bend has made the
        # corners see-through, rgbashift scrambles that transparency into
        # white vertical bars across the clip (seen going into the end clip).
        return (f",rgbashift=rh={shift // 2 + 3}:bh=-{shift // 2 + 3}:edge=wrap:{enable},"
                f"lenscorrection=k1={0.35 * amp:.3f}:k2={0.12 * amp:.3f}:{enable}")
    if style == "lightleak":
        return (f",gblur=sigma={1.2 + 5 * amp:.2f}:sigmaV={0.4 + amp:.2f}:{enable},"
                f"eq=brightness={0.05 * amp:.3f}:saturation={1.15 + 0.35 * amp:.2f}:{enable}")
    if style == "paint":
        return f",eq=saturation={1.15 + 0.45 * amp:.2f}:{enable}"
    if style == "burn":
        return (f",colorbalance=rs={0.30 * amp:.2f}:gs={0.08 * amp:.2f}:bs=-{0.30 * amp:.2f}:{enable},"
                f"eq=brightness={0.08 * amp:.3f}:saturation={1.4 + 0.2 * amp:.2f}:{enable},"
                f"vignette=angle=PI/4:{enable},noise=alls={max(6, int(round(14 * amp)))}:allf=t+u:{enable}")
    if style in ("zoom", "lightspeed"):
        return (f",gblur=sigma={2 + 6 * amp:.2f}:{enable},"
                f"eq=brightness={0.12 * amp:.3f}:{enable}")
    if style == "liquid":
        return f",lenscorrection=k1={0.22 * amp:.3f}:k2={0.08 * amp:.3f}:{enable}"
    if style in ("cube", "split", "curl", "lens", "shutter"):
        return f",eq=brightness=-{0.10 * amp:.3f}:{enable}"
    # 2026-12-20, the styles of the transition spec.
    if style == "whipy":     # the whip pan up the frame: the clip smears down its height
        return f",gblur=sigma=0.3:sigmaV={6 + 14 * amp:.2f}:{enable}"
    if style in ("tear", "glitchcut"):
        return (f",rgbashift=rh={shift}:bh=-{shift}:edge=wrap:{enable},"
                f"noise=alls={max(4, int(round(8 * amp)))}:allf=t+u:{enable}")
    if style in ("flythrough", "titlepush", "radial", "punch", "vanish"):
        return (f",gblur=sigma={2 + 7 * amp:.2f}:{enable},"
                f"eq=brightness={0.08 * amp:.3f}:{enable}")
    if style == "softcut":
        return f",gblur=sigma={3 + 9 * amp:.2f}:{enable}"
    if style == "flash":     # the burn of warm light: the clip brightens and warms with the page
        return (f",colorbalance=rs={0.25 * amp:.2f}:bs=-{0.25 * amp:.2f}:{enable},"
                f"eq=brightness={0.18 * amp:.3f}:saturation={1.2 + 0.2 * amp:.2f}:{enable}")
    if style in ("chevron", "chevronl", "iris"):
        return f",eq=brightness=-{0.06 * amp:.3f}:{enable}"
    if style == "dissolve":  # a plain dissolve: the clip only softens a touch
        return f",gblur=sigma={1.2 * amp:.2f}:{enable}"
    if style == "xmas":      # Christmas: the clip brightens a little in the snow
        return f",eq=brightness={0.08 * amp:.3f}:saturation={1.1 + 0.15 * amp:.2f}:{enable}"
    if style == "whip":      # the whip pan: the clip smears sideways with the page
        return f",gblur=sigma={6 + 14 * amp:.2f}:sigmaV=0.3:{enable}"
    if style == "shatter":   # the strobe wipe: one smooth exposure rise and fall (no flicker), slight smear
        bumps = []
        if head > 0.02:
            bumps.append(f"sin(PI*clip(t/{head:.3f},0,1))")
        if tail > 0.02:
            bumps.append(f"sin(PI*clip((t-{show:.3f})/{tail:.3f},0,1))")
        return (f",eq=brightness='{0.16 * amp:.3f}*({'+'.join(bumps)})':eval=frame:{enable},"
                f"gblur=sigma=3:sigmaV=0.3:{enable}")
    return ""


def usage_cost(u: dict) -> float:
    return (u.get("input_tokens", 0) * PRICES["input"] + u.get("output_tokens", 0) * PRICES["output"]
            + u.get("cache_creation_input_tokens", 0) * PRICES["cache_write"]
            + u.get("cache_read_input_tokens", 0) * PRICES["cache_read"]) / 1e6


# ---------------------------------------------------------------------------
# Script
# ---------------------------------------------------------------------------

def script_body(script: str) -> str:
    """The script itself, without sections the pipeline appends after it (the
    B-roll table, HeyGen ready script ...): everything before the first
    markdown heading or ==== rule that follows some Host: text."""
    lines = (script or "").replace("\r\n", "\n").split("\n")
    for i, line in enumerate(lines):
        if re.match(r"^(#\s|={5,}\s*$)", line):
            head = "\n".join(lines[:i]).strip()
            if "Host:" in head or "[PRODUCTION BEGIN]" in head:
                return head
    return "\n".join(lines).strip()


def production_counts(body: str) -> dict:
    count = lambda pat: len(re.findall(pat, body or "", re.I))
    return {"host": count(r"Host:"), "verify": count(r"\[VERIFY BEFORE RENDER\]"),
            "scenes": count(r"\[GROK IMAGINE"), "on_screen": count(r"\[ON SCREEN"),
            "inserts": count(r"\[insert\]")}


# ---------------------------------------------------------------------------
# Audio and word timing
# ---------------------------------------------------------------------------

def normalize_audio(src: Path, wav: Path, m4a: Path) -> dict:
    """Two-pass loudnorm to -14 LUFS (true peak -1.5 dBTP): a 48 kHz stereo WAV
    for the final mux and an AAC copy for the browser preview."""
    r = _run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(src), "-af",
              "loudnorm=I=-14:TP=-1.5:LRA=11:print_format=json", "-f", "null", "-"])
    found = re.findall(r"\{[^{}]*\"input_i\"[^{}]*\}", r.stderr)
    if not found:
        raise RuntimeError("ffmpeg loudnorm did not report the loudness")
    m = json.loads(found[-1])
    af = ("loudnorm=I=-14:TP=-1.5:LRA=11:measured_I={input_i}:measured_TP={input_tp}:"
          "measured_LRA={input_lra}:measured_thresh={input_thresh}:offset={target_offset}:"
          "linear=true").format(**m)
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-af", af,
          "-ar", "48000", "-ac", "2", "-c:a", "pcm_s16le", str(wav)])
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(wav),
          "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(m4a)])
    return {"input_lufs": float(m["input_i"]), "target_lufs": -14.0}


def align_words(audio: Path, text: str, key: str, timeout: float = 900) -> "tuple[list, Optional[float]]":
    """Word start/end times from ElevenLabs forced alignment of `text` to `audio`."""
    import requests
    with open(audio, "rb") as fh:
        resp = requests.post(ELEVEN_ALIGN_URL, headers={"xi-api-key": key},
                             files={"file": (Path(audio).name, fh, "audio/mpeg")},
                             data={"text": text}, timeout=timeout)
    if resp.status_code != 200:
        detail = ""
        try:
            d = resp.json().get("detail")
            detail = d.get("message") if isinstance(d, dict) else (
                "; ".join(str(x.get("msg") or x) for x in d) if isinstance(d, list) else str(d or ""))
        except Exception:
            detail = (resp.text or "")[:300]
        raise RuntimeError(f"ElevenLabs word timing failed ({resp.status_code}): {detail or 'no details'}")
    body = resp.json() or {}
    words = [{"text": (w.get("text") or "").strip(), "start": float(w.get("start") or 0),
              "end": float(w.get("end") or 0)}
             for w in body.get("words") or [] if (w.get("text") or "").strip()]
    if not words:
        raise RuntimeError("ElevenLabs returned no word timings")
    return words, body.get("loss")


def estimate_words(text: str, duration: float, pauses: list) -> list:
    """Fallback timing: spread the words over the non-silent stretches of the
    audio in proportion to their length. Cues can drift by a second or two."""
    raw = (text or "").split()
    speech, cur = [], 0.0
    for s, e in sorted(pauses or []):
        if s > cur:
            speech.append((cur, s))
        cur = max(cur, e)
    if cur < duration:
        speech.append((cur, duration))
    total = sum(e - s for s, e in speech) or duration or 1.0

    def at(x: float) -> float:
        for s, e in speech:
            if x <= e - s:
                return s + x
            x -= e - s
        return duration

    weights = [len(w) + 1 for w in raw]
    whole = sum(weights) or 1
    out, acc = [], 0.0
    for w, wt in zip(raw, weights):
        a = acc / whole * total
        acc += wt
        b = acc / whole * total
        out.append({"text": w, "start": round(at(a), 3), "end": round(at(max(a, b - 0.02)), 3)})
    return out


_TOKEN_RE = re.compile(r"[a-z0-9]+(?:'[a-z0-9]+)*")


def tokens(text: str) -> list:
    return _TOKEN_RE.findall((text or "").lower().replace("’", "'").replace("‘", "'"))


class Timeline:
    """The timed transcript, searchable by spoken phrase."""

    def __init__(self, words: list, duration: float):
        self.words = words
        self.duration = duration
        self.toks = []          # (token, start, end)
        for w in words:
            ts = tokens(w["text"])
            span = max(0.0, w["end"] - w["start"])
            for k, t in enumerate(ts):
                self.toks.append((t, w["start"] + span * k / len(ts), w["start"] + span * (k + 1) / len(ts)))
        self.starts = [t[1] for t in self.toks]

    def find(self, phrase: str, floor: float = 0.0, limit: Optional[float] = None):
        """(start, end, quality) of the first match at or after `floor`:
        exact token match first, then the closest window (ratio >= 0.78)."""
        p = tokens(phrase)
        if not p or not self.toks:
            return None
        m = len(p)
        i0 = bisect.bisect_left(self.starts, floor)
        i1 = len(self.toks) if limit is None else bisect.bisect_right(self.starts, limit)
        last = min(i1, len(self.toks) - m + 1)
        for i in range(i0, last):
            if self.toks[i][0] == p[0] and all(self.toks[i + k][0] == p[k] for k in range(1, m)):
                return self.toks[i][1], self.toks[i + m - 1][2], "exact"
        target = " ".join(p)
        best, best_i = 0.0, None
        sm = difflib.SequenceMatcher(autojunk=False)
        sm.set_seq2(target)
        for i in range(i0, last):
            sm.set_seq1(" ".join(t[0] for t in self.toks[i:i + m]))
            if sm.real_quick_ratio() < 0.78 or sm.quick_ratio() < 0.78:
                continue
            r = sm.ratio()
            if r > best:
                best, best_i = r, i
        if best_i is not None and best >= 0.78:
            return self.toks[best_i][1], self.toks[best_i + m - 1][2], "approx"
        return None

    def window_text(self, t0: float, t1: float) -> str:
        return " ".join(w["text"] for w in self.words if t0 - 0.01 <= w["start"] < t1)

    def sentences(self) -> list:
        out, cur = [], []
        for k, w in enumerate(self.words):
            cur.append(w)
            nxt = self.words[k + 1] if k + 1 < len(self.words) else None
            if (nxt is None or re.search(r"[.!?…][\"'”’)]*$", w["text"])
                    or nxt["start"] - w["end"] > 0.7 or len(cur) >= 45):
                out.append((cur[0]["start"], cur[-1]["end"], " ".join(x["text"] for x in cur)))
                cur = []
        return out

    def transcript(self) -> str:
        return "\n".join(f"[{s:.1f}] {txt}" for s, _e, txt in self.sentences())


# ---------------------------------------------------------------------------
# Logos
# ---------------------------------------------------------------------------

_LOGO_NOISE = {"logo", "logos", "icon", "icons", "icons8", "png", "svg", "webp", "jpg", "jpeg",
               "seeklogo", "transparent", "background", "backgr", "bg", "blue", "black", "white",
               "dark", "light", "color", "colour", "vector", "official", "full", "horizontal",
               "vertical", "symbol", "mark", "wordmark", "brand", "hd", "large", "small"}


def logo_name_from_file(filename: str) -> str:
    """A brand name guessed from a logo file name: 'icons8-amazon-480.png' ->
    'Amazon', 'google-deepmind-logo-png_seeklogo-284971.png' -> 'Google Deepmind'."""
    stem = Path(filename).name
    while Path(stem).suffix.lower() in LOGO_EXTS:
        stem = Path(stem).stem
    words = [w for w in re.split(r"[^A-Za-z0-9]+", stem) if w]
    keep = [w for w in words
            if w.lower() not in _LOGO_NOISE and not re.fullmatch(r"\d+", w)
            and not (len(w) >= 6 and re.fullmatch(r"[0-9a-f]+", w.lower()) and re.search(r"\d", w))]
    keep = keep or words[:1] or ["Logo"]
    return " ".join(w if w.isupper() and len(w) <= 5 else w.capitalize() for w in keep)[:40]


def logo_info(path: Path) -> dict:
    """Size, aspect and transparency of a logo file (SVG via its viewBox)."""
    if path.suffix.lower() == ".svg":
        txt = path.read_text(encoding="utf-8", errors="ignore")[:4000]
        m = re.search(r"viewBox\s*=\s*[\"']\s*[-\d.]+[\s,]+[-\d.]+[\s,]+([\d.]+)[\s,]+([\d.]+)", txt)
        w, h = (float(m.group(1)), float(m.group(2))) if m else (1.0, 1.0)
        return {"width": w, "height": h, "aspect": round(w / h, 2) if h else 1.0, "transparent": True}
    from PIL import Image
    with Image.open(path) as im:
        w, h = im.size
        transparent = False
        if im.mode in ("RGBA", "LA", "PA") or "transparency" in im.info:
            alpha = im.convert("RGBA").getchannel("A")
            transparent = alpha.getextrema()[0] < 250
    return {"width": w, "height": h, "aspect": round(w / h, 2) if h else 1.0, "transparent": transparent}


def process_logo(src: Path, out_dir: Path, key: str, recolor: str = "auto") -> dict:
    """Prepare a logo for the dark background: remove a plain white background
    when the file has no transparency, crop to the content, and recolor dark
    neutral marks to off-white ('auto'), every mark ('white') or none
    ('original'). Wide logos (aspect >= 1.8) are wordmarks; squarer ones icons."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if src.suffix.lower() == ".svg":
        dst = out_dir / f"{key}.svg"
        shutil.copyfile(src, dst)
        info = logo_info(dst)
        return {"file": dst.name, "kind": "wordmark" if info["aspect"] >= 1.8 else "icon",
                "aspect": info["aspect"], "recolored": recolor == "white", "svg": True}
    from PIL import Image, ImageChops
    with Image.open(src) as im0:
        im = im0.convert("RGBA")
    if max(im.size) > 1400:
        im.thumbnail((1400, 1400), Image.LANCZOS)
    r, g, b, a = im.split()
    if a.getextrema()[0] >= 250:
        corners = [im.getpixel(p) for p in ((0, 0), (im.width - 1, 0), (0, im.height - 1),
                                             (im.width - 1, im.height - 1))]
        if all(min(c[:3]) >= 235 for c in corners):
            # Plain white background: fade near-white pixels to transparent.
            lum = im.convert("L")
            a = ImageChops.invert(lum.point(lambda v: 0 if v < 225 else min(255, (v - 225) * 9)))
            im.putalpha(a)
    bbox = im.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
    if bbox:
        pad = max(2, int(0.02 * max(bbox[2] - bbox[0], bbox[3] - bbox[1])))
        im = im.crop((max(0, bbox[0] - pad), max(0, bbox[1] - pad),
                      min(im.width, bbox[2] + pad), min(im.height, bbox[3] + pad)))
    recolored = False
    if recolor in ("auto", "white"):
        r, g, b, a = im.split()
        opaque = a.point(lambda v: 255 if v > 128 else 0)
        if recolor == "white":
            dark_neutral = Image.new("L", im.size, 255)
        else:
            mx = ImageChops.lighter(ImageChops.lighter(r, g), b)
            mn = ImageChops.darker(ImageChops.darker(r, g), b)
            neutral = ImageChops.subtract(mx, mn).point(lambda v: 255 if v < 35 else 0)
            dark = im.convert("RGB").convert("L").point(lambda v: 255 if v < 150 else 0)
            dark_neutral = ImageChops.multiply(neutral, dark)
        share = ImageChops.multiply(dark_neutral, opaque).histogram()[255] / (opaque.histogram()[255] or 1)
        # A logo with light parts of its own (dark letters in a white disc) already shows on the
        # dark deck: recolouring its dark letters would leave a blank disc (user 2026-12-01).
        light = im.convert("RGB").convert("L").point(lambda v: 255 if v > 200 else 0)
        light_share = ImageChops.multiply(light, opaque).histogram()[255] / (opaque.histogram()[255] or 1)
        if recolor == "white" or (share >= 0.15 and light_share < 0.15):
            white = Image.new("RGBA", im.size, OFF_WHITE + (255,))
            white.putalpha(a)
            # Antialiased (partly transparent) edges of the mark go off-white too.
            im = Image.composite(white, im, dark_neutral)
            recolored = True
    dst = out_dir / f"{key}.png"
    im.save(dst, "PNG", optimize=True)
    aspect = round(im.width / im.height, 2) if im.height else 1.0
    return {"file": dst.name, "kind": "wordmark" if aspect >= 1.8 else "icon", "aspect": aspect,
            "recolored": recolored, "svg": False}


_URI_CACHE: dict = {}


def data_uri(path: Path) -> str:
    st = path.stat()
    k = (str(path), st.st_mtime, st.st_size)
    if k not in _URI_CACHE:
        mime = "image/svg+xml" if path.suffix.lower() == ".svg" else "image/png"
        _URI_CACHE[k] = f"data:{mime};base64," + base64.b64encode(path.read_bytes()).decode("ascii")
    return _URI_CACHE[k]


def badge_uri(name: str, final: bool = False) -> str:
    """A styled text badge standing in for a logo file the user has not added."""
    name = (name or "Logo").strip()[:28]
    w, h = max(180, int(len(name) * 27 + 72)), 96
    dash = "" if final else ' stroke-dasharray="10 8"'
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">'
           f'<rect x="2" y="2" width="{w - 4}" height="{h - 4}" rx="20" fill="#1a2232" stroke="#8a94a6" '
           f'stroke-width="3"{dash}/><text x="{w / 2}" y="{h / 2 + 14}" text-anchor="middle" '
           f'font-family="Inter, Helvetica, Arial, sans-serif" font-size="40" font-weight="800" '
           f'fill="#f2f4f8">{_html.escape(name)}</text></svg>')
    return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")


# ---------------------------------------------------------------------------
# Presenter video: HeyGen clips (or one long video) matched to the narration
# ---------------------------------------------------------------------------

_PART_RE = re.compile(r"^(?P<stem>.+)_part(?P<i>\d+)of(?P<n>\d+)$")
_PROBES: dict = {}


def probe_video(path: Path) -> Optional[dict]:
    """Duration, size, frame rate and audio of a video file (cached per file version)."""
    try:
        st = Path(path).stat()
    except OSError:
        return None
    key = (str(path), st.st_mtime, st.st_size)
    if key in _PROBES:
        return _PROBES[key]
    info = None
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries",
                            "format=duration:stream=codec_type,width,height,avg_frame_rate",
                            "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
        d = json.loads(r.stdout or "{}")
        streams = d.get("streams") or []
        v = next((s for s in streams if s.get("codec_type") == "video" and s.get("width")), None)
        secs = float((d.get("format") or {}).get("duration") or 0)
        if v and secs > 0:
            num, _, den = (v.get("avg_frame_rate") or "0/1").partition("/")
            info = {"seconds": round(secs, 3), "w": int(v["width"]), "h": int(v.get("height") or 0),
                    "fps": round(float(num) / float(den), 3) if float(den or 0) else 0.0,
                    "audio": any(s.get("codec_type") == "audio" for s in streams)}
    except (subprocess.SubprocessError, ValueError, TypeError, KeyError):
        info = None
    _PROBES[key] = info
    return info


def local_videos(root: Path, max_depth: int = 3, min_bytes: Optional[int] = None, min_seconds: float = 3.0) -> list:
    """Video files in the script folder big enough to be presenter footage
    (HOST_MIN_BYTES unless `min_bytes`; short clips made for one presenter
    window, and their upscales, can be far smaller), with their length,
    size and audio (ffprobe results are cached)."""
    root = Path(root)
    min_bytes = HOST_MIN_BYTES if min_bytes is None else min_bytes
    vids = []
    if not root.is_dir():
        return vids
    for dirpath, dirnames, filenames in os.walk(root):
        depth = len(Path(dirpath).relative_to(root).parts)
        dirnames[:] = [d for d in dirnames if not d.startswith(".") and d != "explainer"] if depth < max_depth else []
        for f in filenames:
            p = Path(dirpath) / f
            if f.startswith(".") or p.suffix.lower() not in HOST_VIDEO_EXTS:
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_size < min_bytes:
                continue
            info = probe_video(p)
            if info and info["seconds"] >= min_seconds and info["h"]:
                vids.append({"path": p, "rel": p.relative_to(root).as_posix(), "mtime": st.st_mtime, **info})
    return vids


def _upscale_key(part: dict, v: dict) -> tuple:
    """Rank of a possible upscale: named after the clip first, then the
    closest length, then the larger and newer file. The name is only a
    tiebreaker: upscalers often rename the file ("Woman speaking into
    microphone")."""
    return (Path(part["path"]).stem.lower() in v["path"].stem.lower(), -abs(v["seconds"] - part["seconds"]),
            v["h"], v["mtime"])


def upscale_candidates(part: dict, vids: list, skip: set) -> list:
    """Larger copies of about the same length (within 0.6 s) as this clip,
    best first. Clips of a set can be within a few hundredths of a second of
    each other, so the footage is checked before one is used."""
    out = [v for v in vids if v["path"] not in skip and v["path"] != part["path"]
           and abs(v["seconds"] - part["seconds"]) <= 0.6 and v["h"] > part["h"]]
    return sorted(out, key=lambda v: _upscale_key(part, v), reverse=True)


def best_upscale(part: dict, vids: list, skip: set) -> Optional[dict]:
    found = upscale_candidates(part, vids, skip)
    return found[0] if found else None


def assign_upscales(parts: list, vids: list, skip: set) -> dict:
    """{clip path: its likeliest upscale} for clips of one source: the
    closest pairs are matched first and each upscale goes to one clip only,
    so an upscale of clip 3 is not handed to clip 2 just because clip 2 is
    within a few hundredths of a second of the same length."""
    pairs = [(_upscale_key(v, c), v, c) for v in parts for c in upscale_candidates(v, vids, skip)]
    pairs.sort(key=lambda x: x[0], reverse=True)
    got, used = {}, set()
    for _k, v, c in pairs:
        if v["path"] not in got and c["path"] not in used:
            got[v["path"]] = c
            used.add(c["path"])
    return got


def _up_rec(c: dict) -> dict:
    return {"file": str(Path(c["path"]).resolve()), "seconds": c["seconds"], "w": c["w"], "h": c["h"],
            "audio": c["audio"]}


def clip_item(path: Path, vids: Optional[list] = None, skip: Optional[set] = None) -> Optional[dict]:
    """A presenter clip ready for attach_clips: the file, its probe and the
    possible upscales to use in its place, likeliest first."""
    info = probe_video(Path(path))
    if not info:
        return None
    ups = [_up_rec(c) for c in upscale_candidates({"path": Path(path), **info}, vids or [], skip or set())]
    return {"orig": str(Path(path).resolve()), **info, "up": ups[0] if ups else None, "ups": ups}


def find_host_sources(root: Path, lengths: Optional[list] = None, max_depth: int = 3) -> list:
    """Presenter footage in the script folder: complete HeyGen clip sets
    (…_part1of3.mp4 …) and single videos, as long as one of the narrations
    in `lengths` (seconds; None: any). For each part, a larger copy of the
    same length elsewhere in the folder (an upscale) is picked up."""
    root = Path(root)
    vids = local_videos(root, max_depth)
    sets: dict = {}
    for v in vids:
        m = _PART_RE.match(v["path"].stem)
        if m:
            sets.setdefault((str(v["path"].parent), m.group("stem"), int(m.group("n"))), {})[int(m.group("i"))] = v
    sources, members, upscales = [], set(), set()
    rel = lambda c: {"rel": c["rel"], "w": c["w"], "h": c["h"], "seconds": c["seconds"], "audio": c["audio"]}

    def part_rec(v, chosen, skip):
        up = chosen.get(v["path"])
        if up:
            upscales.add(up["path"])
        others = [c for c in upscale_candidates(v, vids, skip) if not up or c["path"] != up["path"]]
        return {"rel": v["rel"], "seconds": v["seconds"], "w": v["w"], "h": v["h"], "fps": v["fps"],
                "audio": v["audio"], "upscale": rel(up) if up else None,
                "upscales": ([rel(up)] if up else []) + [rel(c) for c in others]}

    for (folder, stem, n), parts in sets.items():
        if sorted(parts) != list(range(1, n + 1)):
            continue
        skip = {v["path"] for v in parts.values()}
        members |= skip
        chosen = assign_upscales(list(parts.values()), vids, skip)
        recs = [part_rec(parts[i], chosen, skip) for i in range(1, n + 1)]
        sources.append({"id": "set:" + (Path(parts[1]["rel"]).parent / stem).as_posix(), "kind": "clips",
                        "label": f"HeyGen clips ({n}) · {stem}", "parts": recs,
                        "seconds": round(sum(r["seconds"] for r in recs), 3),
                        "mtime": max(v["mtime"] for v in parts.values())})
    for v in vids:
        if v["path"] in members:
            continue
        sources.append({"id": "file:" + v["rel"], "kind": "video", "label": v["path"].name,
                        "parts": [part_rec(v, assign_upscales([v], vids, {v["path"]}), {v["path"]})],
                        "seconds": v["seconds"], "mtime": v["mtime"],
                        "_path": v["path"]})
    sources = [s for s in sources if s.pop("_path", None) not in upscales
               and (lengths is None or any(abs(s["seconds"] - float(n)) <= 2.5 for n in lengths))]
    for s in sources:
        s["height"] = min((p["upscale"] or p)["h"] for p in s["parts"])
        s["upscaled"] = sum(1 for p in s["parts"] if p["upscale"])
    sources.sort(key=lambda s: s["mtime"], reverse=True)
    return sources


def _envelope(path: Path, start: float, seconds: float, rate: int = 100) -> list:
    """The audio's level (mean absolute sample) per 1/rate s from `start`."""
    sr = 8000
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, start):.3f}", "-t", f"{seconds:.3f}",
                        "-i", str(path), "-vn", "-ac", "1", "-ar", str(sr), "-f", "s16le", "-"],
                       capture_output=True, timeout=300)
    a = array.array("h")
    a.frombytes(r.stdout[: len(r.stdout) // 2 * 2])
    if sys.byteorder != "little":
        a.byteswap()
    step = sr // rate
    return [sum(map(abs, a[i:i + step])) / step for i in range(0, len(a) - step + 1, step)]


def _best_lag(a: list, b: list) -> "tuple[float, float]":
    """(lag, score): where `a` lines up inside `b` (Pearson correlation of the
    two level curves), with the lag refined between samples."""
    n = len(a)
    if n < 50 or len(b) < n:
        return 0.0, 0.0
    mean = sum(a) / n
    da = [x - mean for x in a]
    sa = math.sqrt(sum(x * x for x in da)) or 1.0
    pb, pb2 = [0.0], [0.0]
    for x in b:
        pb.append(pb[-1] + x)
        pb2.append(pb2[-1] + x * x)
    scores = []
    for lag in range(len(b) - n + 1):
        sb, sb2 = pb[lag + n] - pb[lag], pb2[lag + n] - pb2[lag]
        var = sb2 - sb * sb / n
        scores.append(sum(map(operator.mul, da, b[lag:lag + n])) / (sa * math.sqrt(var)) if var > 1e-9 else 0.0)
    k = max(range(len(scores)), key=scores.__getitem__)
    lag = float(k)
    if 0 < k < len(scores) - 1:
        y0, y1, y2 = scores[k - 1], scores[k], scores[k + 1]
        den = y0 - 2 * y1 + y2
        if den < 0:
            lag += 0.5 * (y0 - y2) / den
    return lag, scores[k]


def align_clip(narration: Path, clip: Path, expected: float, clip_seconds: float,
               at_end: bool = False) -> "tuple[float, float]":
    """(offset, score): the narration time where the clip's own time 0 falls,
    found by matching ~20 s of its audio near `expected`."""
    length = max(4.0, min(20.0, clip_seconds - 4.0))
    s0 = max(0.0, clip_seconds - length - 2.0) if at_end else min(2.0, max(0.0, clip_seconds - length))
    a = _envelope(clip, s0, length)
    w0 = max(0.0, expected + s0 - HOST_SEARCH)
    b = _envelope(narration, w0, length + 2 * HOST_SEARCH)
    lag, score = _best_lag(a, b)
    return round(w0 + lag / 100 - s0, 3), round(score, 3)


def _same_footage(a: Path, b: Path, seconds: float) -> bool:
    """Whether two videos show the same picture (tiny grayscale frames at two
    points), e.g. a clip and its upscale."""
    from PIL import Image, ImageChops, ImageStat
    worst = 0.0
    for f in (0.3, 0.7):
        ims = []
        for path in (a, b):
            r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{seconds * f:.3f}", "-i", str(path), "-frames:v", "1",
                                "-vf", "scale=64:36,format=gray", "-f", "rawvideo", "-"], capture_output=True, timeout=120)
            if len(r.stdout) != 64 * 36:
                return False
            ims.append(Image.frombytes("L", (64, 36), r.stdout))
        worst = max(worst, ImageStat.Stat(ImageChops.difference(*ims)).mean[0])
    return worst < 14


def place_clip(narration: Path, clip: Path, seconds: float, expected: Optional[float] = None,
               cache: Optional[dict] = None) -> "tuple[float, float]":
    """(offset, score): where the clip's time 0 falls in the narration. Near
    `expected` when given (the next clip of a set); otherwise anywhere: a
    coarse match on 10 Hz level curves, then the fine one around it."""
    if expected is not None:
        off, score = align_clip(narration, clip, expected, seconds)
        if score >= HOST_MIN_SCORE:
            return off, score
    cache = cache if cache is not None else {}
    if "curve" not in cache:
        cache["curve"] = _envelope(narration, 0.0, 1e5, rate=10)
    length = max(4.0, min(20.0, seconds - 4.0))
    s0 = min(2.0, max(0.0, seconds - length))
    lag, score = _best_lag(_envelope(clip, s0, length, rate=10), cache["curve"])
    if score < HOST_MIN_SCORE * 0.8:
        return round(lag / 10 - s0, 3), round(score, 3)
    return align_clip(narration, clip, lag / 10 - s0, seconds)


def attach_host(project: "Project", source: dict, root: Path, status: Callable, log: Callable,
                share: Optional[str] = None) -> dict:
    """Use a presenter source found by find_host_sources (a HeyGen clip set
    or one video) as the project's presenter footage."""
    items = []
    for i, p in enumerate(source["parts"], 1):
        orig = (Path(root) / p["rel"]).resolve()
        if not orig.is_file():
            raise RuntimeError(f"Presenter clip {i} is missing: {p['rel']}")
        ups = [{"file": str((Path(root) / u["rel"]).resolve()), **{k: u[k] for k in ("seconds", "w", "h", "audio")}}
               for u in (p.get("upscales") or ([p["upscale"]] if p.get("upscale") else []))
               if (Path(root) / u["rel"]).is_file()]
        items.append({"orig": str(orig), "seconds": p["seconds"], "w": p["w"], "h": p["h"], "audio": p["audio"],
                      "up": ups[0] if ups else None, "ups": ups})
    return attach_clips(project, items, status, log, share=share, replace=True, ordered=True,
                        source=source["id"], label=source["label"])


def attach_clips(project: "Project", items: list, status: Callable, log: Callable, *, share: Optional[str] = None,
                 replace: bool = False, ordered: bool = False, source: str = "",
                 label: str = "") -> dict:
    """Place presenter clips (clip_item dicts) on the narration by their
    audio and add them to the project's presenter footage (or replace it).
    Clips made from another voiceover are refused; a clip this app cut from
    the narration (item "at": where its audio starts) is matched near there
    and kept there. Then remake the preview copy and the still. Placed
    sections, the framing and a planned presenter are kept."""
    narration = project.dir / "narration.wav"
    if not narration.is_file():
        raise RuntimeError("The narration is not prepared yet")
    status("presenter", "Matching the presenter clips to the narration\u2026", None)
    old = project.data.get("host") or {}
    parts = [] if replace else [dict(x) for x in old.get("parts") or []]
    have = {x["orig"] for x in parts} | {x["file"] for x in parts}
    taken = {x["file"] for x in parts}
    cache: dict = {}
    refused, notes = [], []
    expected = 0.0 if ordered else None
    for i, it in enumerate(items, 1):
        orig = Path(it["orig"])
        if str(orig) in have:
            continue
        if not it.get("audio"):
            refused.append(f"{orig.name} has no audio track to match")
            continue
        status(message=f"Matching presenter clip {i} of {len(items)} to the narration\u2026")
        off, score = place_clip(narration, orig, it["seconds"], it.get("at", expected), cache)
        if score < HOST_MIN_SCORE and it.get("at") is not None:
            notes.append(f"{orig.name}: audio match {score:.2f}, kept where its audio was cut ({fmt_secs(it['at'])})")
            off = it["at"]
        elif score < HOST_MIN_SCORE:
            refused.append(f"{orig.name} does not match this narration (audio match {score:.2f}): it was made "
                           "from a different voiceover")
            continue
        end_off, end_score = align_clip(narration, orig, off, it["seconds"], at_end=True)
        drift = round(end_off - off, 3) if end_score >= HOST_MIN_SCORE else None
        up, use, u_off = None, orig, None
        for cand in it.get("ups") or ([it["up"]] if it.get("up") else []):
            if cand["file"] in taken:
                continue
            v_off = _verify_upscale(narration, orig, it["seconds"], cand, off)
            if v_off is not None:
                up, use, u_off = cand, Path(cand["file"]), v_off
                taken.add(cand["file"])
                break
            log(f"\u26a0\ufe0f {Path(cand['file']).name} is the same length but not an upscale of {orig.name}", "warning")
        rec = {"file": str(use), "orig": str(orig), "offset": u_off if u_off is not None else off, "score": score,
               "drift": drift, "seconds": (up or it)["seconds"], "w": (up or it)["w"], "h": (up or it)["h"],
               "upscaled": bool(up)}
        have.add(str(orig))
        # The same stretch as a clip already in use: a higher-resolution copy
        # (an upscale under another name) takes its place; anything else is skipped.
        twin = next((x for x in parts if abs(x["offset"] - rec["offset"]) < 0.5
                     and abs(x["seconds"] - rec["seconds"]) < 0.6), None)
        if twin is not None:
            if rec["h"] > twin["h"]:
                twin.update(file=rec["file"], w=rec["w"], h=rec["h"], seconds=rec["seconds"], offset=rec["offset"],
                            upscaled=True)
                taken.add(rec["file"])
                notes.append(f"{Path(rec['file']).name} is a {rec['h']}p copy of {Path(twin['orig']).name}: used in its place")
            else:
                notes.append(f"{orig.name} covers the same stretch as {Path(twin['orig']).name}: skipped")
            log(f"\U0001f9d1\u200d\U0001f4bc {notes[-1]}")
            continue
        parts.append(rec)
        if ordered:
            expected = off + it["seconds"]
        log(f"\U0001f9d1\u200d\U0001f4bc Presenter clip {orig.name}: {fmt_secs(rec['offset'])}\u2013"
            f"{fmt_secs(rec['offset'] + rec['seconds'])} of the narration (audio match {score:.2f}"
            f"{', drift %+.2fs' % drift if drift else ''}, {rec['w']}x{rec['h']}{', upscaled copy' if up else ''})")
    for msg in refused:
        log(f"\u26a0\ufe0f {msg}", "warning")
    if not parts:
        raise RuntimeError("; ".join(refused) or "No presenter clips to use")
    if refused and replace and ordered:
        raise RuntimeError("Presenter " + "; ".join(refused))
    chosen = host_share_key(share, old.get("avatar_share") or old.get("share"))
    host = {"source": source or old.get("source") or "clips", "label": label or old.get("label") or "Presenter clips",
            "parts": sorted(parts, key=lambda x: x["offset"]), "sections": list(old.get("sections") or []),
            "focus": old.get("focus", HOST_FOCUS),
            "share": chosen, "avatar_share": chosen,
            "planned": bool(old.get("planned")) and not replace,
            "refused": refused, "notes": notes, "created": time.time()}
    _host_preview(project, host, status)
    with project.lock:
        project.data["host"] = host
    project.save()
    return host


def _verify_upscale(narration: Path, orig: Path, orig_seconds: float, cand: dict, offset: float) -> Optional[float]:
    """The narration offset of `cand` when it is the same footage as the
    clip at `offset` (by its audio, which also places it, as an upscale can
    gain or lose a frame; by its frames when it has no audio), else None."""
    if cand.get("audio"):
        u_off, u_score = align_clip(narration, Path(cand["file"]), offset, cand["seconds"])
        return u_off if u_score >= HOST_MIN_SCORE and abs(u_off - offset) < 0.5 else None
    return offset if _same_footage(orig, Path(cand["file"]), orig_seconds) else None


def rescan_upscales(project: "Project", root: Path, status: Callable, log: Callable) -> dict:
    """Look in the script folder for higher-resolution copies of the
    presenter clips in use (same length, any file name), check each against
    the clip, and use the ones that match. Closest pairs are tried first and
    a copy that fails for one clip is still tried for the others."""
    host = project.host()
    if not host:
        raise RuntimeError("This video has no presenter clips")
    narration = project.dir / "narration.wav"
    status("presenter", "Looking for higher-resolution copies of the presenter clips\u2026", None)
    vids = local_videos(root, min_bytes=0, min_seconds=0.5)
    parts = [dict(x) for x in host["parts"]]
    origs = {Path(x["orig"]) for x in parts}
    pairs = []
    for i, p in enumerate(parts):
        info = probe_video(Path(p["orig"]))
        if info:
            base = {"path": Path(p["orig"]), **info}
            pairs += [(_upscale_key(base, c), i, info, c) for c in upscale_candidates(base, vids, origs)]
    pairs.sort(key=lambda x: x[0], reverse=True)
    done, used, changed = set(), set(), 0
    for _k, i, info, c in pairs:
        cand = _up_rec(c)
        if i in done or cand["file"] in used:
            continue
        status(message=f"Checking {c['path'].name} against {Path(parts[i]['orig']).name}\u2026")
        v_off = _verify_upscale(narration, Path(parts[i]["orig"]), info["seconds"], cand, parts[i]["offset"])
        if v_off is None:
            continue
        done.add(i)
        used.add(cand["file"])
        if parts[i]["file"] != cand["file"]:
            parts[i].update(file=cand["file"], w=c["w"], h=c["h"], seconds=c["seconds"], offset=v_off, upscaled=True)
            changed += 1
            log(f"\U0001f9d1\u200d\U0001f4bc {c['path'].name} ({c['w']}x{c['h']}) is the upscale of "
                f"{Path(parts[i]['orig']).name}: used for renders")
    for i, p in enumerate(parts):
        if p.get("upscaled") and i not in done and not Path(p["file"]).is_file():
            info = probe_video(Path(p["orig"])) or {}
            p.update(file=p["orig"], upscaled=False, w=info.get("w", p["w"]), h=info.get("h", p["h"]),
                     seconds=info.get("seconds", p["seconds"]))
            changed += 1
            log(f"\u26a0\ufe0f The upscale of {Path(p['orig']).name} is gone; back to the original", "warning")
    host = {**host, "parts": parts}
    if changed:
        host["created"] = time.time()
        _host_preview(project, host, status)
    with project.lock:
        project.data["host"] = host
    project.save()
    return {"changed": changed, "upscaled": sum(1 for p in parts if p.get("upscaled")), "clips": len(parts)}


def remove_clip(project: "Project", name: str, status: Callable) -> Optional[dict]:
    """Take one clip out of the presenter footage (by file name). A planned
    HeyGen presenter stays (with no clips) when its last clip goes."""
    host = project.host()
    if not host:
        return None
    parts = [x for x in host["parts"] if Path(x["orig"]).name != name and Path(x["file"]).name != name]
    if len(parts) == len(host["parts"]):
        raise RuntimeError(f"No presenter clip {name}")
    if not parts:
        host = {**host, "parts": [], "proxy": "", "created": time.time()} if host.get("planned") else None
        with project.lock:
            project.data["host"] = host
        project.save()
        return None
    host = {**host, "parts": parts, "created": time.time()}
    _host_preview(project, host, status)
    with project.lock:
        project.data["host"] = host
    project.save()
    return host


def _host_preview(project: "Project", host: dict, status: Callable) -> None:
    """The 640x360 preview copy on the narration's timeline, and a still."""
    status("presenter", "Making the presenter preview copy\u2026", None)
    folder = project.dir / "host"
    folder.mkdir(exist_ok=True)
    segs = host_segments(host, originals=True)       # 1080p decodes far faster than a 4K upscale
    _ffmpeg_host_track(segs, folder / "proxy.mp4", 640, 360, crf=30, preset="veryfast")
    t = min(segs[0]["t1"] - 0.5, segs[0]["t0"] + 20.0)
    still = host_frame(segs, t, 960, 540)
    if still is not None:
        still.convert("RGB").save(folder / "still.jpg", quality=88)
    host["proxy"] = "host/proxy.mp4"


def host_coverage(host: dict) -> list:
    """[(t0, t1)] stretches of the narration the presenter footage covers."""
    spans = []
    for seg in host_segments(host):
        if spans and seg["t0"] - spans[-1][1] < 0.3:
            spans[-1] = (spans[-1][0], seg["t1"])
        else:
            spans.append((seg["t0"], seg["t1"]))
    return [(round(a, 2), round(b, 2)) for a, b in spans]


def host_segments(host: dict, originals: bool = False) -> list:
    """Pieces of footage on the narration timeline, in time order:
    [{file, src, t0, t1, w, h}] (src = the file time at t0). Where clips
    overlap, the earlier one plays until it ends; a gap of up to a quarter
    second between clips is bridged by the previous clip's last frame.
    With `originals`, the clips themselves rather than their upscales (for
    the preview copy; same timing and shape)."""
    parts = sorted(host.get("parts") or [], key=lambda p: p["offset"])
    out, prev = [], 0.0
    for p in parts:
        t0 = max(p["offset"], prev, 0.0)
        t1 = p["offset"] + p["seconds"]
        if t1 - t0 > 0.02:
            if out and 0 < t0 - out[-1]["t1"] < 0.25:
                out[-1]["t1"] = round(t0, 4)
            out.append({"file": (p.get("orig") or p["file"]) if originals else p["file"],
                        "src": round(t0 - p["offset"], 4), "t0": round(t0, 4),
                        "t1": round(t1, 4), "w": p["w"], "h": p["h"]})
        prev = max(prev, t1)
    return out


def planned_host(share: Optional[str] = None) -> dict:
    """A HeyGen presenter with no clips yet: the plan and the user place it,
    then clips are made for only those stretches of the narration."""
    chosen = host_share_key(share)
    return {"source": "heygen", "label": "HeyGen presenter", "planned": True, "parts": [], "sections": [],
            "focus": HOST_FOCUS, "share": chosen, "avatar_share": chosen,
            "refused": [], "notes": [], "created": time.time()}


def presenter_gaps(windows: list, coverage: list) -> list:
    """[(t0, t1)] of the presenter windows that no clip covers."""
    gaps = []
    for w in windows or []:
        pieces = [(w["t0"], w["t1"])]
        for a, b in coverage or []:
            pieces = [q for s, e in pieces for q in ([(s, e)] if b <= s or a >= e else
                                                     [x for x in ((s, a), (b, e)) if x[1] - x[0] > 0])]
        gaps += [(s, e) for s, e in pieces if e - s >= 0.1]
    merged = []
    for s, e in sorted(gaps):
        if merged and s <= merged[-1][1] + 0.01:
            merged[-1] = (merged[-1][0], max(merged[-1][1], e))
        else:
            merged.append((s, e))
    return [(round(s, 2), round(e, 2)) for s, e in merged]


def _sentence_span(s0: float, e0: float, timeline: "Timeline", pad: float) -> "tuple[float, float]":
    """[s0, e0] widened to whole sentences: a window that begins or ends
    inside a sentence takes in all of it (a presenter window ends with its
    slide's exit fade, which runs into the next sentence's first words).
    The pad stays inside the pauses, so a clip never opens on the tail of
    the sentence before or stops on the first words of the next. A sentence
    reaching more than CLIP_SENTENCE_REACH past the window stops at the
    first pause instead."""
    words, sents = timeline.words, timeline.sentences()
    start, end = s0, e0
    for a, b, _txt in sents:
        if a < s0 < b:
            start = a
            if s0 - a > CLIP_SENTENCE_REACH:   # a very long sentence: back to its last pause
                start = max([w["start"] for pw, w in zip(words, words[1:]) if a < w["start"] <= s0
                             and w["start"] - pw["end"] >= 0.25] or [a])
        if a < e0 < b:
            end = b
            if b - e0 > CLIP_SENTENCE_REACH:
                end = min([w["end"] for w, nx in zip(words, words[1:]) if e0 <= w["end"] < b
                           and nx["start"] - w["end"] >= 0.25] or [b])
    prev_end = max([w["end"] for w in words if w["end"] <= start + 1e-6] or [0.0])
    next_start = min([w["start"] for w in words if w["start"] >= end - 1e-6] or [timeline.duration])
    s = max(start - pad, prev_end + min(0.05, max(0.0, start - prev_end) / 2)) if prev_end < start else start
    e = min(end + pad, next_start - min(0.05, max(0.0, next_start - end) / 2)) if next_start > end else end
    return min(s, s0), max(e, e0)


def clip_spans(gaps: list, duration: float, pad: float = CLIP_PAD, merge_gap: float = CLIP_MERGE_GAP,
               timeline: Optional["Timeline"] = None) -> list:
    """The stretches of narration to make presenter clips for: each gap
    padded by `pad` (the clip starts and ends off screen), on whole
    sentences when the timed words are given (see _sentence_span), gaps
    closer than `merge_gap` made as one clip, and any longer than HeyGen
    takes split."""
    spans = []
    for s, e in sorted(gaps):
        if timeline is not None and timeline.words:
            s, e = _sentence_span(s, e, timeline, pad)
        else:
            s, e = s - pad, e + pad
        s, e = max(0.0, s), min(float(duration), e)
        if e - s < 0.1:
            continue
        if spans and s - spans[-1][1] < merge_gap:
            spans[-1] = (spans[-1][0], max(spans[-1][1], e))
        else:
            spans.append((s, e))
    out = []
    for s, e in spans:
        n = max(1, math.ceil((e - s) / CLIP_MAX_SECONDS))
        out += [(round(s + (e - s) * k / n, 2), round(s + (e - s) * (k + 1) / n, 2)) for k in range(n)]
    return out


def clean_sections(sections: list, duration: float) -> list:
    """The user's presenter sections, checked and in time order:
    [{t0, t1, layout[, frame]}] at least half a second long, inside the
    video, overlapping sections of the same layout (and device) merged. The
    layout may come as "pip:laptop"; that wins over a separate "frame"."""
    out = []
    for x in sections or []:
        try:
            t0, t1 = round(max(0.0, float(x.get("t0"))), 2), round(min(float(duration), float(x.get("t1"))), 2)
        except (TypeError, ValueError, AttributeError):
            continue
        key = str(x.get("layout") or "")
        layout, frame = split_layout(key if ":" in key else layout_key(key, x.get("frame")))
        if layout and t1 - t0 >= 0.5:
            out.append({"t0": t0, "t1": t1, "layout": layout, **({"frame": frame} if frame else {})})
    out.sort(key=lambda x: (x["t0"], x["t1"]))
    merged = []
    for x in out:
        same = next((m for m in merged if m["layout"] == x["layout"] and m.get("frame") == x.get("frame")
                     and x["t0"] <= m["t1"]), None)
        if same:
            same["t1"] = max(same["t1"], x["t1"])
        else:
            merged.append(x)
    return merged


def _cover(src_w: int, src_h: int, w: int, h: int, focus: float = 0.5) -> "tuple[int, int, int, int]":
    """Scale (sw, sh) that covers a w x h box, and the crop (x, y) keeping
    `focus` (0-1 across the frame) in view."""
    s = max(w / max(1, src_w), h / max(1, src_h))
    sw, sh = max(w, int(math.ceil(src_w * s / 2) * 2)), max(h, int(math.ceil(src_h * s / 2) * 2))
    x = int(round(min(max(focus * sw - w / 2, 0), sw - w)))
    return sw, sh, x, (sh - h) // 2


def _host_box(layout: str, k: float) -> dict:
    L = HOST_LAYOUTS[layout]
    even = lambda v: int(round(v * k / 2)) * 2
    return {"x": even(L["x"]), "y": even(L["y"]), "w": even(L["w"]), "h": even(L["h"])}


def _window_box(win: dict, k: float) -> dict:
    """Where the presenter footage goes. A framed corner uses the device's
    screen; everything else uses the layout's own rectangle."""
    frame = (win.get("frame") or "") if win.get("layout") == "pip" else ""
    geom = PIP_FRAME_GEOM.get(frame)
    if not geom:
        return _host_box(win["layout"], k)
    x, y, w, h = geom["screen"]
    even = lambda v: int(round(v * k / 2)) * 2
    return {"x": even(x), "y": even(y), "w": max(2, even(w)), "h": max(2, even(h))}


def _ffmpeg_host_track(segs: list, out: Path, w: int, h: int, crf: int = 30, preset: str = "veryfast") -> None:
    """The footage as one w x h, 30 fps video on the narration's timeline
    (black where no clip covers it), for the preview player."""
    inputs, chains, labels = [], [], []
    for k, s in enumerate(segs):
        gap = s["t0"] - (segs[k - 1]["t1"] if k else 0.0)
        if gap > 0.01:
            chains.append(f"color=c=black:s={w}x{h}:r={FPS}:d={gap:.4f},format=yuv420p[g{k}]")
            labels.append(f"g{k}")
        sw, sh, x, y = _cover(s["w"], s["h"], w, h)
        inputs += ["-ss", f"{s['src']:.4f}", "-t", f"{s['t1'] - s['t0'] + 0.5:.4f}", "-i", s["file"]]
        chains.append(f"[{k}:v]setpts=PTS-STARTPTS,fps={FPS},scale={sw}:{sh}:flags=bicubic:out_range=tv,crop={w}:{h}:{x}:{y},"
                      f"setsar=1,format=yuv420p,tpad=stop_mode=clone:stop_duration=0.5,"
                      f"trim=duration={s['t1'] - s['t0']:.4f},setpts=PTS-STARTPTS[s{k}]")
        labels.append(f"s{k}")
    graph = ";".join(chains) + ";" + "".join(f"[{x}]" for x in labels) + f"concat=n={len(labels)}:v=1:a=0[v]"
    tmp = out.with_suffix(".part.mp4")
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", *inputs, "-filter_complex", graph, "-map", "[v]",
          "-an", "-c:v", "libx264", "-preset", preset, "-crf", str(crf), "-g", str(FPS), "-pix_fmt", "yuv420p",
          "-movflags", "+faststart", str(tmp)])
    tmp.replace(out)


def host_frame(segs: list, t: float, w: int, h: int, layout: str = "full", focus: float = 0.5):
    """The presenter at narration time t, cropped to a w x h box (PIL image), or None."""
    from PIL import Image
    seg = next((s for s in segs if s["t0"] <= t < s["t1"]), None) or next(
        (s for s in segs if s["t1"] <= t < s["t1"] + 0.5), None)          # held for half a second, as in renders
    if seg is None:
        return None
    sw, sh, x, y = _cover(seg["w"], seg["h"], w, h, focus if layout in HOST_FOCUS_LAYOUTS else 0.5)
    r = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{seg['src'] + t - seg['t0']:.4f}", "-i", seg["file"],
                        "-frames:v", "1", "-vf", f"scale={sw}:{sh}:flags=lanczos,crop={w}:{h}:{x}:{y}",
                        "-f", "image2pipe", "-c:v", "png", "-"], capture_output=True, timeout=120)
    if r.returncode != 0 or not r.stdout:
        return None
    return Image.open(io.BytesIO(r.stdout)).convert("RGB")


def composite_host(png: bytes, t: float, windows: list, segs: list, focus: float) -> bytes:
    """Put the presenter under a rendered page frame (PNG with see-through
    presenter areas) at time t. Frames with no presenter come back as is."""
    live = [w for w in windows or [] if w["t0"] <= t < w["t1"]]
    if not live or not segs:
        return png
    from PIL import Image
    page = Image.open(io.BytesIO(png)).convert("RGBA")
    k = page.width / 1920
    base = Image.new("RGBA", page.size, (0, 0, 0, 255))
    for w in live:
        box = _window_box(w, k)
        im = host_frame(segs, t, box["w"], box["h"], w["layout"], focus)
        if im is not None:
            base.paste(im, (box["x"], box["y"]))
    base.alpha_composite(page)
    buf = io.BytesIO()
    base.convert("RGB").save(buf, "PNG")
    return buf.getvalue()


BROLL_TAIL = 1.2          # a b-roll background stays this long past its slide: the next scene's effect plays over it


MATTE_LUT = "lutyuv=y='clip((val-70)*255/110,0,255)'"       # (the presenter's matte as used: see explainer_behind.py)


def _host_filter(plan: dict, a_t: float, b_t: float) -> "tuple[list, str]":
    """ffmpeg inputs (after the page pipe, input 0) and filter graph that put
    the presenter under the page frames of [a_t, b_t): each piece of footage
    in a presenter window decodes only its own stretch, cropped to the
    window's layout, brought to TV range (Topaz's H.265 copies are full
    range) and laid at its own time (a stretch no clip covers stays black
    under the page's placeholder); the page (RGBA) goes on top with its
    bt709 colors kept.

    Every piece starts and ends on a whole frame of this render: one clip's
    last frame and the next one's first are neighbours. (Times were added as
    seconds/TB, which setpts rounds down to the frame, while the overlay was
    switched on at the exact time, so at about half the joins one frame had
    the old clip ended and the new one not yet on: a black flash.)

    When the footage ends before its window does (the last clip stops with
    the narration; the slide holds on), its last frame holds for up to
    HOST_TAIL_HOLD seconds instead of black showing."""
    k, W, H = plan["k"], plan["W"], plan["H"]
    inputs, chains, n = [], [f"color=c=black:s={W}x{H}:r={FPS}:d={b_t - a_t:.4f},format=yuv420p[b0]"], 1
    base, j = "b0", 0
    pieces = []          # 🪄 every full-frame piece of footage laid in this render (for the words behind her)
    # The first render frame at or after a wall time: a frame shows the
    # footage whose stretch holds its time (t0 <= t < t1, as the page does).
    frame = lambda t: int(math.ceil((t - a_t) * FPS - 1e-6))      # noqa: E731
    # 🎥 B-roll backgrounds first, so the presenter lies over them: the slide's own file from its start,
    # the whole frame, its last frame held if the slide outlasts it.
    for u in plan.get("under") or []:
        a, b = max(float(u["t0"]), a_t), min(float(u["t1"]), b_t)
        f0, f1 = frame(a), frame(b)
        if f1 <= f0:
            continue
        skip = max(0.0, a - float(u["t0"]))
        rate = float(u.get("rate") or 1.0)        # 🎞️ an animated cartoon shot plays a little faster or slower to fill its shot
        inputs += ["-ss", f"{skip * rate:.4f}", "-i", u["file"]]
        pts = "setpts=PTS-STARTPTS" if abs(rate - 1.0) < 1e-3 else f"setpts=(PTS-STARTPTS)/{rate:.5f}"
        chains.append(f"[{n}:v]{pts},fps={FPS},scale={W}:{H}:flags=lanczos:out_range=tv,setsar=1,"
                      f"format=yuv420p,tpad=stop_mode=clone:stop_duration={(f1 - f0) / FPS + 0.5:.4f},"
                      f"trim=end_frame={f1 - f0},settb=1/{FPS},setpts=PTS-STARTPTS+{f0}[p{j}]")
        chains.append(f"[{base}][p{j}]overlay=0:0:eof_action=pass:"
                      f"enable='between(t,{(f0 - 0.5) / FPS:.4f},{(f1 - 0.5) / FPS:.4f})'[b{j + 1}]")
        base, j, n = f"b{j + 1}", j + 1, n + 1
    for win in plan["windows"]:
        a, b = max(win["t0"], a_t), min(win["t1"], b_t)
        if b - a < 0.5 / FPS:
            continue
        # After an intro, the window sits later on the wall clock than in the
        # narration. The footage keeps the narration time.
        lag = float(win.get("narr_lag") or 0)
        box = _window_box(win, k)
        focus = plan["focus"] if win["layout"] in HOST_FOCUS_LAYOUTS else 0.5
        segs = plan["segments"]
        if win.get("still") is not None:
            # One frame, held: where the narration stopped (or the footage's
            # last frame, when it ended a little before).
            narr = float(win["still"])
            seg = next((sg for sg in reversed(segs) if sg["t0"] <= narr + 1e-6
                        and narr <= sg["t1"] + HOST_TAIL_HOLD), None)
            f0, f1 = frame(a), frame(b)
            if seg is None or f1 <= f0:
                continue
            at = min(narr, seg["t1"])
            origin = max(seg["t0"], at - 0.2)
            sw, sh, x, y = _cover(seg["w"], seg["h"], box["w"], box["h"], focus)
            inputs += ["-ss", f"{seg['src'] + origin - seg['t0']:.4f}", "-t", f"{at - origin + 0.3:.4f}",
                       "-i", seg["file"]]
            chains.append(f"[{n}:v]setpts=PTS-STARTPTS,fps={FPS},scale={sw}:{sh}:flags=lanczos:out_range=tv,"
                          f"crop={box['w']}:{box['h']}:{x}:{y},setsar=1,format=yuv420p,"
                          f"tpad=stop_mode=clone:stop_duration=0.5,"
                          f"trim=start_frame={int((at - origin) * FPS)},setpts=PTS-STARTPTS,trim=end_frame=1,"
                          f"tpad=stop_mode=clone:stop_duration={(f1 - f0) / FPS + 0.5:.4f},"
                          f"trim=end_frame={f1 - f0},settb=1/{FPS},setpts=PTS-STARTPTS+{f0}[p{j}]")
            chains.append(f"[{base}][p{j}]overlay={box['x']}:{box['y']}:eof_action=pass:"
                          f"enable='between(t,{(f0 - 0.5) / FPS:.4f},{(f1 - 0.5) / FPS:.4f})'[b{j + 1}]")
            base, j, n = f"b{j + 1}", j + 1, n + 1
            continue
        # The last piece of footage in this window holds its last frame to
        # the window's end (narration time), within HOST_TAIL_HOLD.
        last = max((i for i, sg in enumerate(segs) if sg["t0"] < float(win["t1"]) - lag
                    and sg["t1"] > float(win["t0"]) - lag), default=None)
        for i, seg in enumerate(segs):
            seg_end = seg["t1"]
            if i == last:
                seg_end = max(seg_end, min(float(win["t1"]) - lag, seg["t1"] + HOST_TAIL_HOLD))
            s, e = max(a - lag, seg["t0"]), min(b - lag, seg_end)
            f0, f1 = frame(s + lag), frame(e + lag)
            if f1 <= f0:
                continue
            sw, sh, x, y = _cover(seg["w"], seg["h"], box["w"], box["h"], focus)
            # Decoding starts at `origin` in the footage: at s, or, when this
            # render starts in (or just before) the held stretch, at the
            # footage's last frames; the held frame is cloned from there.
            origin = max(seg["t0"], min(s, seg["t1"] - 0.2))
            take = max(0.0, min(e, seg["t1"]) - origin)        # footage decoded
            pad = max(0.0, (e - origin) - take) + 0.5            # then its last frame, cloned
            inputs += ["-ss", f"{seg['src'] + origin - seg['t0']:.4f}", "-t", f"{take + 0.5:.4f}", "-i", seg["file"]]
            # 🔎 Zoom punch: where she fills the frame, the picture pushes in for the sentence that carries the point.
            punch = ""
            if win["layout"] == "full" and plan.get("punch") and not win.get("insert"):
                import explainer_punch as _xp
                punch = _xp.punch_filter(plan["punch"], origin, s, e, box["w"], box["h"], FPS)
            if win["layout"] == "full" and not win.get("insert"):
                pieces.append({"seg": seg, "ss": seg["src"] + origin - seg["t0"], "take": take, "pad": pad, "trim": s - origin,
                               "f0": f0, "f1": f1, "sw": sw, "sh": sh, "x": x, "y": y, "bw": box["w"], "bh": box["h"],
                               "bx": box["x"], "by": box["y"], "punch": punch})
            chains.append(f"[{n}:v]setpts=PTS-STARTPTS,fps={FPS},scale={sw}:{sh}:flags=lanczos:out_range=tv,"
                          f"crop={box['w']}:{box['h']}:{x}:{y},setsar=1,format=yuv420p,{punch}"
                          f"tpad=stop_mode=clone:stop_duration={pad:.4f},"
                          + (f"trim=start={s - origin:.4f}," if s - origin > 0.0005 else "")
                          + f"setpts=PTS-STARTPTS,trim=end_frame={f1 - f0},"
                          f"settb=1/{FPS},setpts=PTS-STARTPTS+{f0}[p{j}]")
            chains.append(f"[{base}][p{j}]overlay={box['x']}:{box['y']}:eof_action=pass:"
                          f"enable='between(t,{(f0 - 0.5) / FPS:.4f},{(f1 - 0.5) / FPS:.4f})'[b{j + 1}]")
            base, j, n = f"b{j + 1}", j + 1, n + 1
    chains.append("[0:v]scale=out_color_matrix=bt709:out_range=tv,format=yuva444p[pg]")
    # 🪄 Words behind the presenter (explainer_behind.py; user, 2026-12-16: "put text that goes behind Roz's head
    # and body"): the page, with the caption on it, lies over her footage; then she is laid AGAIN, cut out by her
    # matte, over the caption's box only, so the words are behind her and nothing beside her is covered. Each
    # such piece is decoded exactly as it was for the layer under the page (the same crop, zoom and frames).
    layers = []
    mattes = plan.get("mattes") or {}
    for bh in plan.get("behind") or []:
        g0, g1 = frame(max(float(bh["t0"]), a_t)), frame(min(float(bh["t1"]), b_t))
        cx, cy, cw, ch = [int(round(v * k)) for v in bh["box"]]
        cw, ch = cw - cw % 2, ch - ch % 2
        for pc in pieces:
            matte = mattes.get(pc["seg"]["file"])
            h0, h1 = max(g0, pc["f0"]), min(g1, pc["f1"])
            # (the caption's box, inside this piece's own area)
            ox, oy = cx - pc["bx"], cy - pc["by"]
            if not matte or h1 <= h0 or cw < 8 or ch < 8 or ox < 0 or oy < 0 or ox + cw > pc["bw"] or oy + ch > pc["bh"]:
                continue
            tail = (f"tpad=stop_mode=clone:stop_duration={pc['pad']:.4f},"
                    + (f"trim=start={pc['trim']:.4f}," if pc["trim"] > 0.0005 else "")
                    + f"setpts=PTS-STARTPTS,trim=end_frame={pc['f1'] - pc['f0']},settb=1/{FPS},setpts=PTS-STARTPTS+{pc['f0']}")
            inputs += ["-ss", f"{pc['ss']:.4f}", "-t", f"{pc['take'] + 0.5:.4f}", "-i", pc["seg"]["file"],
                       "-ss", f"{pc['ss']:.4f}", "-t", f"{pc['take'] + 0.5:.4f}", "-i", matte]
            m = len(layers)
            chains.append(f"[{n}:v]setpts=PTS-STARTPTS,fps={FPS},scale={pc['sw']}:{pc['sh']}:flags=lanczos:out_range=tv,"
                          f"crop={pc['bw']}:{pc['bh']}:{pc['x']}:{pc['y']},setsar=1,format=yuv444p,{pc['punch']}{tail},"
                          f"crop={cw}:{ch}:{ox}:{oy}[qf{m}]")
            chains.append(f"[{n + 1}:v]setpts=PTS-STARTPTS,fps={FPS},scale={pc['sw']}:{pc['sh']}:flags=bicubic,"
                          f"crop={pc['bw']}:{pc['bh']}:{pc['x']}:{pc['y']},setsar=1,format=gray,{pc['punch']}{tail},"
                          f"crop={cw}:{ch}:{ox}:{oy},{MATTE_LUT},gblur=sigma={max(0.8, 1.6 * k):.2f}[qm{m}]")
            chains.append(f"[qf{m}][qm{m}]alphamerge[qa{m}]")
            layers.append((f"qa{m}", cx, cy, h0, h1))
            n += 2
    out = "v" if not layers else "v0"
    chains.append(f"[{base}]format=yuv444p[bb];[bb][pg]overlay=0:0:format=yuv444:shortest=1"
                  + (",format=yuv420p[v]" if not layers else "[v0]"))
    for m, (lab, cx, cy, h0, h1) in enumerate(layers):
        last = m == len(layers) - 1
        chains.append(f"[v{m}][{lab}]overlay={cx}:{cy}:format=yuv444:eof_action=pass:"
                      f"enable='between(t,{(h0 - 0.5) / FPS:.4f},{(h1 - 0.5) / FPS:.4f})'"
                      + (",format=yuv420p[v]" if last else f"[v{m + 1}]"))
    return inputs, ";".join(chains)


# ---------------------------------------------------------------------------
# Topaz Video API: 4K upscales of presenter clips over HTTP
# ---------------------------------------------------------------------------
# Flow (developer.topazlabs.com, video quickstart): POST /video/ (source +
# filters + output; returns requestId and a credit estimate, nothing charged),
# PATCH /{id}/accept (upload URL(s); files over 500 MB in 500 MB parts), PUT
# each part, PATCH /{id}/complete-upload/ with the parts' ETags, GET
# /{id}/status until "complete", then download.url. Accepting reserves the
# credits; they are committed only when the job completes. DELETE /{id}
# cancels a request (free before processing; it answers 204) and releases the
# reservation. GET /account/v1/credits/balance gives available/reserved.

TOPAZ_API = "https://api.topazlabs.com/video"
TOPAZ_BALANCE = "https://api.topazlabs.com/account/v1/credits/balance"
TOPAZ_MODEL = "slp-2.6"                     # Starlight Precise 2.6: generative, as detailed as HeyGen's own upscale
# The models offered, best first: 4K output frames per credit (Topaz pricing
# tables; Iris is about 29 credits a minute at 30 fps) and the tag in the
# copy's file name (Iris keeps the original "_topaz4k" name).
TOPAZ_MODELS = {
    "slp-2.6": {"label": "Starlight Precise 2.6", "frames_per_credit": 11.9179, "tag": "starlight4k"},
    "slf-3": {"label": "Starlight Fast 3", "frames_per_credit": 11.9179, "tag": "starlightfast4k"},
    "iris-2": {"label": "Iris", "frames_per_credit": 30 * 60 / 29, "tag": "topaz4k"},
}
TOPAZ_DOLLARS_PER_CREDIT = 49.75 / 750      # Topaz's quoted top-up rate
TOPAZ_PART_BYTES = 500 * 1048576
TOPAZ_POLL_SECONDS = 10
TOPAZ_MAX_WAIT = 6 * 3600
TOPAZ_OFFLINE_MAX = 30 * 60                 # status checks may fail this long before an upscale is given up
TOPAZ_RETRY_WAITS = (15, 45, 90)            # seconds before each new try when Topaz could not start a clip
TOPAZ_DOWNLOAD_WAITS = (15, 45)             # ... and before each new download of a finished (paid) upscale
TOPAZ_RETRY_CODES = (402, 409, 425, 429, 500, 502, 503, 504)


class TopazRetry(RuntimeError):
    """Topaz could not start an upscale (credits being refilled, busy, a
    network error) before any processing, so nothing was spent and another
    try may work. `credits` is True when Topaz said there were not enough."""

    def __init__(self, msg: str, credits: bool = False):
        super().__init__(msg)
        self.credits = credits


def topaz_out_path(src: Path, model: str = TOPAZ_MODEL) -> Path:
    """Where a clip's Topaz 4K copy is saved: next to it, named after it (so
    the upscale finder ranks it first) and tagged with the model."""
    src = Path(src)
    return src.with_name(f"{src.stem}_{TOPAZ_MODELS[model]['tag']}.mp4")


def topaz_model_of(path) -> Optional[str]:
    """The Topaz model that made this copy (from its file name), or None."""
    stem = Path(path).stem
    return next((m for m, d in TOPAZ_MODELS.items() if stem.endswith("_" + d["tag"])), None)


def topaz_todo(host: dict, model: str = TOPAZ_MODEL, names: Optional[list] = None) -> list:
    """The presenter clips to upscale with `model`: those not 4K yet, and
    those whose 4K copy came from a lesser Topaz model (an upscale made
    elsewhere, e.g. on HeyGen, is kept)."""
    order = list(TOPAZ_MODELS)

    def wanted(p):
        made = topaz_model_of(p["file"])
        return (p.get("h") or 0) < 2000 or (made is not None and order.index(made) > order.index(model))
    return [p for p in host["parts"] if wanted(p) and (not names or Path(p["orig"]).name in names)]


def topaz_quote(seconds: float, fps: float, model: str = TOPAZ_MODEL) -> dict:
    """Credits (and dollars at the top-up rate) for a 4K upscale."""
    frames = seconds * (fps or 30)
    credits = int(math.ceil(frames / TOPAZ_MODELS[model]["frames_per_credit"]))
    return {"credits": credits, "dollars": round(credits * TOPAZ_DOLLARS_PER_CREDIT, 2)}


def _frame_count(path: Path) -> int:
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
                        "stream=nb_read_packets", "-of", "csv=p=0", str(path)], capture_output=True, text=True, timeout=300)
    try:
        return int((r.stdout or "0").strip().split(",")[0])
    except ValueError:
        return 0


def _numbers(obj, words: tuple, prefix: str = "") -> dict:
    """Numeric fields whose name mentions one of `words` (e.g. a credit
    estimate in a response whose exact shape is not documented)."""
    out = {}
    if isinstance(obj, dict):
        for k, v in obj.items():
            path = f"{prefix}{k}"
            hit = any(w in k.lower() for w in words)
            if hit and isinstance(v, (int, float)) and not isinstance(v, bool):
                out[path] = v
            elif hit and isinstance(v, list) and v and all(isinstance(x, (int, float)) for x in v):
                out[path] = v                      # a range, e.g. [min, max]
            elif isinstance(v, (dict, list)):
                out.update(_numbers(v, words, path + "."))
    elif isinstance(obj, list):
        for i, v in enumerate(obj[:10]):
            out.update(_numbers(v, words, f"{prefix}{i}."))
    return out


def _ok(r) -> bool:
    """Any 2xx: Topaz answers some calls with 202 Accepted."""
    return 200 <= r.status_code < 300


def _no_links(text) -> str:
    """Text without links: presigned upload and download links carry credentials."""
    return re.sub(r"(https?://|url: )\S+", r"\1<link>", str(text))


def _topaz_error(r) -> str:
    try:
        d = r.json()
        msg = d.get("message") or d.get("error") or d.get("detail") or json.dumps(d)[:300]
    except Exception:
        msg = (r.text or "")[:300]
    msg = _no_links(msg)
    if r.status_code in (401, 403):
        return f"Topaz rejected the API key ({r.status_code}). {msg}".strip()
    if r.status_code == 402:
        return f"Topaz: not enough credits ({msg})"
    return f"Topaz error {r.status_code}: {msg}"


def _topaz_fail(r) -> RuntimeError:
    """The error for a Topaz call that failed before processing: TopazRetry
    when another try may work (e.g. 425 "Credit refill in progress")."""
    if r.status_code in TOPAZ_RETRY_CODES:
        return TopazRetry(_topaz_error(r), credits=r.status_code == 402)
    return RuntimeError(_topaz_error(r))


def topaz_balance(key: str) -> Optional[dict]:
    """{available_credits, reserved_credits, total_credits}, or None."""
    import requests
    try:
        r = requests.get(TOPAZ_BALANCE, headers={"X-API-Key": key, "accept": "application/json"}, timeout=30)
        return r.json() if _ok(r) else None
    except Exception:
        return None


def _topaz_cancel(key: str, rid: str, log: Callable) -> None:
    """Cancel a request so its credit reservation is released."""
    import requests
    try:
        r = requests.delete(f"{TOPAZ_API}/{rid}", headers={"X-API-Key": key, "accept": "application/json"}, timeout=30)
        log(f"\u2b06\ufe0f Topaz request {rid} canceled ({r.status_code}); its reserved credits are released")
    except Exception as e:  # noqa: BLE001 - best effort; the reservation also lapses on its own
        log(f"\u26a0\ufe0f Could not cancel Topaz request {rid}: {e}", "warning")


def topaz_upscale(key: str, src: Path, out: Path, status: Callable, cancel: Optional[threading.Event],
                  log: Callable, model: str = TOPAZ_MODEL) -> dict:
    """Upscale one video to 3840x2160 with the Topaz Video API (same frame
    rate, audio copied so the copy can be matched to the narration) and save
    it at `out`. Returns {out, request_id, estimate}."""
    import requests
    src, out = Path(src), Path(out)
    info = probe_video(src)
    if not info:
        raise RuntimeError(f"Could not read {src.name}")
    frames = _frame_count(src) or int(round(info["seconds"] * (info["fps"] or 25)))
    size = src.stat().st_size
    head = {"X-API-Key": key, "accept": "application/json"}
    body = {"source": {"container": (src.suffix.lstrip(".") or "mp4").lower(), "size": size,
                       "duration": info["seconds"], "frameRate": info["fps"] or 25, "frameCount": frames,
                       "resolution": {"width": info["w"], "height": info["h"]}},
            # Starlight (generative) models take no "auto" setting.
            "filters": [{"model": model} if model.startswith("sl") else {"model": model, "auto": "Auto"}],
            "output": {"resolution": {"width": 3840, "height": 2160}, "frameRate": info["fps"] or 25,
                       "audioTransfer": "Copy" if info["audio"] else "None", "audioCodec": "AAC",
                       "videoEncoder": "H265", "videoProfile": "Main10",     # 10-bit, like HeyGen's upscales
                       "dynamicCompressionLevel": "High", "container": "mp4"}}
    status(message=f"Sending {src.name} to Topaz\u2026")
    try:
        r = requests.post(f"{TOPAZ_API}/", headers={**head, "Content-Type": "application/json"}, json=body, timeout=60)
    except requests.exceptions.RequestException as e:
        raise TopazRetry(f"Could not reach Topaz: {_no_links(e)}") from e
    if not _ok(r):
        raise _topaz_fail(r)
    req = r.json() or {}
    rid = req.get("requestId") or req.get("request_id") or req.get("id")
    if not rid:
        raise RuntimeError(f"Topaz did not return a request id (fields: {', '.join(sorted(req))[:200]})")
    estimate = _numbers(req, ("credit", "cost"))
    log(f"\u2b06\ufe0f Topaz request {rid} for {src.name} ({info['w']}x{info['h']}, {fmt_secs(info['seconds'])}, "
        f"{frames:,} frames, {model}); Topaz estimate: {estimate or 'not given'}")
    try:
        try:
            _topaz_send(requests, head, rid, src, size, status, cancel, log)
        except requests.exceptions.RequestException as e:
            raise TopazRetry(f"Sending {src.name} to Topaz was cut off: {_no_links(e)}") from e
        url = _topaz_wait(requests, head, rid, src, status, cancel, log)
    except BaseException:
        _topaz_cancel(key, rid, log)     # release the reservation (free before processing)
        raise
    return _topaz_download(requests, url, src, out, status, log, rid, estimate)


def _topaz_send(requests, head: dict, rid: str, src: Path, size: int, status: Callable, cancel, log: Callable) -> None:
    """Accept (reserves the credits), upload and complete: nothing is
    processed (or spent) before this returns."""
    r = requests.patch(f"{TOPAZ_API}/{rid}/accept", headers=head, timeout=60)
    if not _ok(r):
        raise _topaz_fail(r)
    urls = (r.json() or {}).get("urls") or []
    if not urls:
        raise RuntimeError("Topaz did not return an upload URL")
    n = len(urls)
    part = TOPAZ_PART_BYTES if math.ceil(size / TOPAZ_PART_BYTES) == n else int(math.ceil(size / n))
    results = []
    with open(src, "rb") as f:
        for k, url in enumerate(urls, 1):
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            status(message=f"Uploading {src.name} to Topaz" + (f" (part {k} of {n})" if n > 1 else "") + "\u2026")
            chunk = f.read(part) if k < n else f.read()
            u = requests.put(url, data=chunk, headers={"Content-Type": "video/mp4"}, timeout=3600)
            if not _ok(u):
                raise TopazRetry(f"Topaz upload failed ({u.status_code})")
            results.append({"partNum": k, "eTag": u.headers.get("ETag") or u.headers.get("etag") or ""})
    r = requests.patch(f"{TOPAZ_API}/{rid}/complete-upload/", headers={**head, "Content-Type": "application/json"},
                       json={"uploadResults": results}, timeout=60)
    if not _ok(r) and any(x["eTag"].startswith('"') for x in results):
        # The docs do not say whether the ETag keeps the quotes storage returns it with.
        log(f"\u2b06\ufe0f Topaz complete-upload answered {r.status_code}; trying again with the ETags unquoted")
        r = requests.patch(f"{TOPAZ_API}/{rid}/complete-upload/", headers={**head, "Content-Type": "application/json"},
                           json={"uploadResults": [{**x, "eTag": x["eTag"].strip('"')} for x in results]}, timeout=60)
    if not _ok(r):
        raise _topaz_fail(r)


def _topaz_wait(requests, head: dict, rid: str, src: Path, status: Callable, cancel, log: Callable) -> str:
    """Wait for Topaz to finish. Returns the download link. A status check
    that times out or errors is tried again (for up to TOPAZ_OFFLINE_MAX):
    giving up cancels a request Topaz may be minutes into."""
    started, url, last = time.time(), "", ""
    answered, down = time.time(), ""
    while True:
        if cancel is not None and cancel.wait(0 if not last else TOPAZ_POLL_SECONDS):
            log(f"\u23f9\ufe0f Stopped: canceling Topaz request {rid} (Topaz charges the part already processed)", "warning")
            raise Cancelled()
        if cancel is None and last:
            time.sleep(TOPAZ_POLL_SECONDS)
        try:
            r = requests.get(f"{TOPAZ_API}/{rid}/status", headers=head, timeout=60)
            err = "" if _ok(r) or r.status_code not in (429, 500, 502, 503, 504) else f"error {r.status_code}"
        except requests.exceptions.RequestException as e:
            r, err = None, _no_links(e)
        if err:
            if time.time() - answered > TOPAZ_OFFLINE_MAX:
                raise RuntimeError(f"Topaz did not answer for {TOPAZ_OFFLINE_MAX // 60} minutes while upscaling "
                                   f"{src.name} (request {rid}): {err}")
            if not down:
                log(f"\u26a0\ufe0f Topaz status check for {src.name} failed ({err}); still waiting", "warning")
            down, last = err, last or "waiting"
            continue
        if not _ok(r):
            raise RuntimeError(_topaz_error(r))
        if down:
            log(f"\u2b06\ufe0f Topaz {rid}: answering again")
        answered, down = time.time(), ""
        d = r.json() or {}
        st = (d.get("status") or "").lower()
        if st in ("complete", "completed", "done", "succeeded"):
            url = (d.get("download") or {}).get("url") or d.get("downloadUrl") or ""
            if not url:
                raise RuntimeError("Topaz finished but returned no download link")
            break
        if st in ("failed", "canceled", "cancelled", "error"):
            raise RuntimeError(f"Topaz {st} the upscale of {src.name}: "
                               f"{d.get('message') or d.get('error') or d.get('errorCode') or 'no reason given'}")
        pct = d.get("progress")
        status(message=f"Topaz is upscaling {src.name} ({st or 'queued'}"
                       + (f", {float(pct):.0f}%" if isinstance(pct, (int, float)) else "")
                       + f", {int((time.time() - started) / 60)} min)\u2026")
        if st != last:
            log(f"\u2b06\ufe0f Topaz {rid}: {st or 'queued'}")
        last = st or "queued"
        if time.time() - started > TOPAZ_MAX_WAIT:
            raise RuntimeError(f"Topaz was still working on {src.name} after {TOPAZ_MAX_WAIT // 3600} hours "
                               f"(request {rid})")
    return url


def apple_hevc_tag(path: Path, log: Callable = lambda *a: None) -> bool:
    """Mark an H.265 MP4 as "hvc1" so QuickTime, Finder and Safari open it.
    Topaz returns "hev1", which those refuse ("cannot be opened") although
    ffmpeg reads it. The streams are copied, not encoded again, and the file
    keeps its modified time (newer copies win when upscales are matched).
    Returns True when the file was changed; on any error the file is kept."""
    path = Path(path)
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries",
                            "stream=codec_name,codec_tag_string", "-of", "csv=p=0", str(path)],
                           capture_output=True, text=True, timeout=60)
        codec, _, tag = (r.stdout.strip().splitlines() or [""])[0].partition(",")
        if codec != "hevc" or tag == "hvc1":
            return False
        tmp = path.with_name(path.name + ".hvc1")
        st = path.stat()
        _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(path), "-map", "0", "-c", "copy",
              "-tag:v", "hvc1", "-movflags", "+faststart", "-f", "mp4", str(tmp)], timeout=600)
        os.utime(tmp, (st.st_atime, st.st_mtime))
        tmp.replace(path)
        return True
    except Exception as e:  # noqa: BLE001 - renders read either tag; only players care
        log(f"⚠️ Could not mark {path.name} as hvc1 for QuickTime ({e}); renders still work", "warning")
        path.with_name(path.name + ".hvc1").unlink(missing_ok=True)
        return False


def _topaz_download(requests, url: str, src: Path, out: Path, status: Callable, log: Callable,
                    rid: str, estimate: dict) -> dict:
    status(message=f"Downloading the 4K copy of {src.name}\u2026")
    tmp = out.with_suffix(".part")
    for k, wait in enumerate(TOPAZ_DOWNLOAD_WAITS + (None,), 1):     # the upscale is paid for: try hard to get it
        try:
            with requests.get(url, stream=True, timeout=600) as dl:
                dl.raise_for_status()
                with open(tmp, "wb") as f:
                    for block in dl.iter_content(chunk_size=1 << 20):
                        f.write(block)
            break
        except requests.exceptions.RequestException as e:
            if wait is None:
                raise RuntimeError(f"Could not download the 4K copy of {src.name} (Topaz request {rid}): "
                                   f"{_no_links(e)}") from e
            log(f"\u26a0\ufe0f Download {k} of the 4K copy of {src.name} failed ({_no_links(e)}); "
                f"trying again in {wait} s", "warning")
            time.sleep(wait)
    apple_hevc_tag(tmp, log)
    tmp.replace(out)
    got = probe_video(out) or {}
    log(f"\u2705 Topaz 4K copy saved: {out} ({got.get('w')}x{got.get('h')}, {out.stat().st_size / 1048576:.0f} MB)")
    return {"out": str(out), "request_id": rid, "estimate": estimate}


def _topaz_tries(key: str, src: Path, out: Path, status: Callable, cancel, log: Callable, model: str,
                 credit_retry: bool = True) -> dict:
    """topaz_upscale, tried again after a wait (TOPAZ_RETRY_WAITS) when Topaz
    could not start it: "Credit refill in progress", busy, a network error.
    "Not enough credits" gets one more try (an automatic top-up may be under
    way) unless `credit_retry` is off."""
    for k, wait in enumerate(TOPAZ_RETRY_WAITS + (None,)):
        try:
            return topaz_upscale(key, src, out, status, cancel, log, model=model)
        except TopazRetry as e:
            if wait is None or (e.credits and (k or not credit_retry)):
                raise
            log(f"⬆️ Topaz could not start {src.name} ({e}); trying again in {wait} s")
            status(message=f"Topaz could not start {src.name}; trying again in {wait} s…")
            if cancel is not None and cancel.wait(wait):
                raise Cancelled()
            if cancel is None:
                time.sleep(wait)


def presenter_topaz(project: "Project", key: str, root: Path, status: Callable, cancel, log: Callable,
                    names: Optional[list] = None, model: str = TOPAZ_MODEL,
                    insert_ids: Optional[list] = None) -> dict:
    """Upscale the presenter clips that are not 4K yet, or have a copy from a
    lesser Topaz model (or the named ones), with Topaz, then swap each 4K
    copy in after checking it by its audio (a newer copy of the same
    resolution wins). The new slides' presenter clips are upscaled with them;
    with `insert_ids`, only those slides' clips."""
    host = project.host()
    mine = topaz_todo(host, model, names) if host and insert_ids is None else []
    todo = mine + insert_topaz_todo(project, model, names, insert_ids)     # new slides' clips (the subscribe slide's)
    if not host and not insert_host_clips(project):
        raise RuntimeError("This video has no presenter clips")
    if not todo:
        return {"upscaled": 0, "message": "Every presenter clip is already 4K"}
    done, failed, broke = 0, [], False

    def placed(p: dict, out: Path) -> None:
        """A new slide's 4K copy goes on its slide (the other clips are found by the rescan below)."""
        if p.get("insert"):
            insert_set_host_upscale(project, p["insert"], out)
            log(f"\U0001f9d1\u200d\U0001f4bc {out.name} is the 4K copy of new slide {p['insert']}'s presenter clip")

    for k, p in enumerate(todo, 1):
        src = Path(p["orig"])
        out = topaz_out_path(src, model)
        status("topaz", f"Topaz: clip {k} of {len(todo)} ({src.name})\u2026", (k - 1) / len(todo))
        try:
            if out.is_file():
                log(f"\u2b06\ufe0f {out.name} is already there; using it")
            else:
                _topaz_tries(key, src, out, status, cancel, log, model, credit_retry=not broke)
            placed(p, out)
            done += 1
        except Cancelled:
            raise
        except Exception as e:  # noqa: BLE001 - keep going with the other clips
            broke = broke or getattr(e, "credits", False)     # out of credits: don't wait on the next clips
            failed.append(f"{src.name}: {e}")
            log(f"\u274c Topaz upscale of {src.name} failed: {e}", "error")
    if failed and not done:
        raise RuntimeError(f"Topaz upscale failed for {len(failed)} clip(s): {failed[0]}")
    r = rescan_upscales(project, root, status, log) if host else {"upscaled": 0, "clips": 0}
    news = insert_host_clips(project)
    msg = (f"{done} clip(s) upscaled with Topaz {TOPAZ_MODELS[model]['label']}; "
           f"{r['upscaled'] + sum(1 for n in news if n['h'] >= 2000)} of {r['clips'] + len(news)} clip(s) now 4K")
    if failed:
        msg += f"; {len(failed)} failed: {failed[0]}"
    return {"upscaled": done, "failed": failed, "message": msg}


# ---------------------------------------------------------------------------
# Composition: sanitize, cue, compile
# ---------------------------------------------------------------------------

_SKIP = {"script", "iframe", "object", "noscript", "template", "form", "select", "textarea",
         "audio", "video", "canvas", "frameset", "frame", "applet", "title", "head", "button",
         "datalist", "dialog", "portal", "lineargradient", "radialgradient", "filter",
         "animate", "animatemotion", "animatetransform", "set", "discard", "math", "svg:script"}
_VOID_DROP = {"link", "meta", "base", "input", "source", "track", "param", "embed", "keygen"}
_UNWRAP = {"a", "html", "body", "font", "center", "label"}
_HTML_VOID = {"area", "br", "col", "hr", "img", "wbr"}
_SVG_SHAPES = {"path", "rect", "circle", "ellipse", "line", "polyline", "polygon", "image", "use", "stop"}
_URL_ATTRS = {"href", "xlink:href", "src", "srcset", "action", "formaction", "background",
              "poster", "data", "codebase", "cite", "ping", "manifest"}
_CSS_BANNED = ("animation", "transition", "filter", "backdrop-filter", "box-shadow",
               "text-shadow", "-webkit-box-shadow", "-webkit-filter", "mask-image",
               "-webkit-mask-image", "behavior")
ANIMS = {"rise", "words", "left", "right", "up", "down", "pop", "stamp", "fade", "zoom", "wipe", "type", "slap", "chalk",
         "wipe-up", "draw", "count", "ring",
         # a button pressed (it dips and comes back), and a pointer that comes in to a place (glide) and
         # goes on to the next one (shift), each from a data-move="dx,dy" offset
         "press", "glide", "shift"}
LOOPS = {"float", "spin", "pulse", "blink", "drift", "twinkle"}
_NUM_RE = re.compile(r"^[+]?\d+(\.\d+)?$")


def ph_key(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", text or "")[:60]


def logo_key(text: str) -> str:
    return re.sub(r"[^a-z0-9-]", "", (text or "").strip().lower())[:40]


def _clean_decls(decls: str, warn: Callable) -> str:
    out = []
    for d in decls.split(";"):
        if ":" not in d:
            continue
        prop, val = d.split(":", 1)
        p, v = prop.strip().lower(), val.strip()
        if not p or not v:
            continue
        lv = v.lower()
        if any(p == b or p.startswith(b + "-") for b in _CSS_BANNED):
            warn(f"removed CSS {p}")
            continue
        if "gradient(" in lv:
            warn("removed a gradient")
            continue
        if "url(" in lv and not re.search(r"url\(\s*['\"]?#", lv):
            warn("removed an external url()")
            continue
        if "expression(" in lv or "javascript:" in lv or "@import" in lv:
            continue
        if p == "position" and lv.startswith("fixed"):
            v = "absolute"
        out.append(f"{p}: {v}")
    return "; ".join(out)


def _clean_style_block(css: str, scope: str, warn: Callable) -> str:
    css = re.sub(r"/\*.*?\*/", "", css or "", flags=re.S)
    kept, i, n = [], 0, len(css)
    while i < n:
        if css[i] == "@":
            brace, semi = css.find("{", i), css.find(";", i)
            if semi != -1 and (brace == -1 or semi < brace):
                warn("removed a CSS @-rule")
                i = semi + 1
                continue
            if brace == -1:
                break
            depth, j = 0, brace
            while j < n:
                if css[j] == "{":
                    depth += 1
                elif css[j] == "}":
                    depth -= 1
                    if depth == 0:
                        break
                j += 1
            warn("removed a CSS @-rule")
            i = j + 1
            continue
        kept.append(css[i])
        i += 1

    def rule(m):
        sels = [s.strip() for s in m.group(1).split(",") if s.strip()]
        scoped = [s if s.startswith(scope) else f"{scope} {s}" for s in sels]
        return ",".join(scoped) + " { " + _clean_decls(m.group(2), warn) + " }\n"

    return re.sub(r"([^{}]+)\{([^{}]*)\}", rule, "".join(kept))


def _gradient_colors(raw: str) -> dict:
    """id -> first stop color of each SVG gradient, so fills that used a
    gradient get its flat color when the gradient is removed."""
    out = {}
    for m in re.finditer(r"<(linear|radial)gradient\b([^>]*)>([\s\S]*?)</\1gradient>", raw, re.I):
        idm = re.search(r"\bid\s*=\s*[\"']([^\"']+)", m.group(2))
        cm = re.search(r"stop-color\s*[:=]\s*[\"']?\s*([#\w(),.%\s]+?)\s*[\"';/>]", m.group(3))
        if idm:
            out[idm.group(1)] = cm.group(1).strip() if cm else "#2a3446"
    return out


class _Composer(HTMLParser):
    """Re-emits one slide's markup with only safe, on-style content. `hook`
    sees each kept element's tag and attribute dict and may rewrite it; it
    returns (attrs, replacement_text_or_None, drop_bool)."""

    def __init__(self, scope: str, hook: Callable, warn: Callable):
        super().__init__(convert_charrefs=True)
        self.scope, self.hook, self.warn = scope, hook, warn
        self.out: list = []
        self.skip = None        # [tag, depth]
        self.replace = None     # [tag, depth] while an element's text is replaced
        self.capture = None     # [tag, depth, parts, callback]
        self.style = None       # list collecting a <style> block
        self.svg = 0

    @staticmethod
    def _attr_text(attrs: dict) -> str:
        parts = []
        for k, v in attrs.items():
            if v is None:
                parts.append(f" {k}")
            else:
                parts.append(f' {k}="{_html.escape(str(v), quote=True)}"')
        return "".join(parts)

    def _clean_attrs(self, tag: str, attrs: list) -> dict:
        out = {}
        for k, v in attrs:
            k = (k or "").lower()
            if not k or k.startswith("on") or k in ("srcdoc", "formaction"):
                if k.startswith("on"):
                    self.warn("removed an event handler")
                continue
            lv = (v or "").strip().lower()
            if re.match(r"^(javascript|vbscript|data):", lv) or "javascript:" in lv:
                continue
            if k in _URL_ATTRS:
                if k in ("href", "xlink:href") and lv.startswith("#"):
                    out[k] = v
                continue
            if k == "style":
                v = _clean_decls(v or "", self.warn)
                if not v:
                    continue
            if k == "filter":
                self.warn("removed an SVG filter")
                continue
            if k in ("fill", "stroke") and "url(" in lv and not re.search(r"url\(\s*#", lv):
                continue
            out[k] = v
        return out

    def handle_starttag(self, tag, attrs):
        self._start(tag, attrs, closed=False)

    def handle_startendtag(self, tag, attrs):
        self._start(tag, attrs, closed=True)

    def _start(self, tag, attrs, closed):
        if self.skip:
            if tag == self.skip[0] and not closed:
                self.skip[1] += 1
            return
        if self.replace:
            if tag == self.replace[0] and not closed:
                self.replace[1] += 1
            return
        if self.capture and tag == self.capture[0] and not closed:
            self.capture[1] += 1
        if tag in _SKIP or (tag in ("img", "image") and not any(k in ("data-logo", "data-model", "data-ico") for k, _ in attrs)):
            if tag in ("script", "iframe", "object"):
                self.warn(f"removed <{tag}>")
            if not closed and tag not in _HTML_VOID:
                self.skip = [tag, 1]
            return
        if tag in _VOID_DROP or tag in _UNWRAP:
            return
        if tag == "style":
            if not closed:
                self.style = []
            return
        clean = self._clean_attrs(tag, attrs)
        clean, text, drop = self.hook(tag, clean)
        if drop:
            if not closed and tag not in _HTML_VOID:
                self.skip = [tag, 1]
            return
        if tag == "svg":
            self.svg += 0 if closed else 1
        self.out.append(f"<{tag}{self._attr_text(clean)}")
        if closed:
            if self.svg or tag == "svg" or tag in _SVG_SHAPES:
                self.out.append("/>")
            elif tag in _HTML_VOID:
                self.out.append(">")
            else:
                self.out.append(f"></{tag}>")
            return
        self.out.append(">")
        if tag in _HTML_VOID:
            return
        if text is not None:
            self.out.append(_html.escape(text, quote=False))
            self.replace = [tag, 1]
        elif "data-ph" in clean:
            self.capture = [tag, 1, [], clean.get("data-ph")]

    def handle_endtag(self, tag):
        if self.skip:
            if tag == self.skip[0]:
                self.skip[1] -= 1
                if self.skip[1] <= 0:
                    self.skip = None
            return
        if tag == "style" and self.style is not None:
            self.out.append(f"<style>{_clean_style_block(''.join(self.style), self.scope, self.warn)}</style>")
            self.style = None
            return
        if self.replace:
            if tag == self.replace[0]:
                self.replace[1] -= 1
                if self.replace[1] > 0:
                    return
                self.replace = None
            else:
                return
        if tag in _VOID_DROP or tag in _UNWRAP or tag in _HTML_VOID or tag in _SKIP:
            return
        if self.capture and tag == self.capture[0]:
            self.capture[1] -= 1
            if self.capture[1] <= 0:
                self.hook("#ph-text", {"key": self.capture[3], "text": "".join(self.capture[2]).strip()})
                self.capture = None
        if tag == "svg" and self.svg:
            self.svg -= 1
        self.out.append(f"</{tag}>")

    def handle_data(self, data):
        if self.skip or self.replace:
            return
        if self.style is not None:
            self.style.append(data)
            return
        if self.capture:
            self.capture[2].append(data)
        self.out.append(_html.escape(data, quote=False))

    def result(self) -> str:
        self.close()
        return "".join(self.out)


def _first_tag_attrs(tag_text: str) -> dict:
    found = {}

    class P(HTMLParser):
        def handle_starttag(self, tag, attrs):
            if not found:
                found.update({k.lower(): (v if v is not None else "") for k, v in attrs})
                found.setdefault("__tag", tag)

    P().feed(tag_text)
    return found


_SECTION_RE = re.compile(r"<section\b([^>]*)>([\s\S]*?)</section\s*>", re.I)


def split_sections(raw: str) -> list:
    """[{id, attrs, inner, raw}] for each top-level <section> in order."""
    out, seen = [], set()
    for m in _SECTION_RE.finditer(raw or ""):
        attrs = _first_tag_attrs(f"<section{m.group(1)}>")
        sid = re.sub(r"[^A-Za-z0-9_-]", "", attrs.get("id") or "") or f"s{len(out) + 1:02d}"
        while sid in seen:
            sid += "x"
        seen.add(sid)
        out.append({"id": sid, "attrs": attrs, "inner": m.group(2), "raw": m.group(0)})
    return out


def join_sections(sections: list) -> str:
    return "\n\n".join(s["raw"].strip() for s in sections) + "\n"


def merge_sections(current: list, returned: list) -> "tuple[list, list]":
    """Apply a revision: same id replaces in place, data-delete removes, a new
    id goes after its base slide (s07b after s07) or after the previous
    returned section. Returns (sections, changed ids)."""
    out = [dict(s) for s in current]
    ids = [s["id"] for s in out]
    changed, prev = [], None
    for s in returned:
        sid = s["id"]
        if "data-delete" in s["attrs"]:
            if sid in ids:
                k = ids.index(sid)
                out.pop(k)
                ids.pop(k)
                changed.append(sid)
            continue
        if sid in ids:
            out[ids.index(sid)] = s
        else:
            base = re.match(r"^(s\d+)", sid)
            anchor = prev if prev in ids else (base.group(1) if base and base.group(1) in ids else None)
            k = ids.index(anchor) + 1 if anchor else len(out)
            out.insert(k, s)
            ids.insert(k, sid)
        changed.append(sid)
        prev = sid
    return out, changed


def _parse_cam(spec: str) -> list:
    keys = []
    for part in (spec or "").split(";"):
        if ":" not in part:
            continue
        phrase, nums = part.rsplit(":", 1)
        vals = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", nums)]
        if len(vals) >= 2:
            keys.append((phrase.strip(), vals[0], vals[1], vals[2] if len(vals) > 2 else 1.0))
    return keys


_ONSCREEN_WORD_RE = re.compile(r"[A-Za-z0-9]+(?:[.'’][A-Za-z0-9]+)*")
_PACING_SKIP = _SKIP | {"style"}
_PACING_VOID = _HTML_VOID | _SVG_SHAPES | _VOID_DROP


def onscreen_word_budget(seconds: float) -> float:
    """Words that fit in `seconds` at HEYGEN_WPM, plus ONSCREEN_WORD_SLACK."""
    return max(0.0, float(seconds)) * HEYGEN_WPM / 60.0 + ONSCREEN_WORD_SLACK


def _pace_time(raw: str, base: float) -> float:
    s = (raw or "").strip()
    try:
        if s.startswith("+"):
            return base + float(s[1:])
        return float(s)
    except ValueError:
        return base


def _span_label(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    if abs(seconds - round(seconds)) < 0.05:
        return f"{round(seconds):.0f}s"
    return f"{seconds:.1f}s"


class _OnscreenClock(HTMLParser):
    """Word spans and visual-change times inside one compiled slide.

    A word is on screen from its element's data-t (or the slide start) until
    data-tout (or the slide end). display:none text is not on screen. A reveal,
    an exit, and a camera keyframe are visual changes; a loop or a slow zoom
    is motion that stays on the same picture, so it does not reset the gap.
    """

    def __init__(self, t0: float, t1: float):
        super().__init__(convert_charrefs=True)
        self.t0, self.t1 = float(t0), float(t1)
        self.stack = [(self.t0, self.t1, False)]
        self.skip = None
        self.spans: list = []
        self.changes = {round(self.t0, 3)}

    def handle_starttag(self, tag, attrs):
        self._open(tag, attrs, False)

    def handle_startendtag(self, tag, attrs):
        self._open(tag, attrs, True)

    def _mark(self, t: float) -> None:
        if self.t0 - 1e-3 <= t <= self.t1 + 1e-3:
            self.changes.add(round(t, 3))

    def _open(self, tag, attrs, closed: bool) -> None:
        tag = (tag or "").lower()
        if self.skip:
            if tag == self.skip[0] and not closed:
                self.skip[1] += 1
            return
        if tag in _PACING_SKIP:
            if not closed:
                self.skip = [tag, 1]
            return
        show, hide, hidden = self.stack[-1]
        a = {(k or "").lower(): (v or "") for k, v in attrs if k}
        if re.search(r"(?:^|;)\s*display\s*:\s*none\b", a.get("style", ""), re.I):
            hidden = True
        if "data-t" in a:
            show = _pace_time(a["data-t"], show)
            if not hidden:
                self._mark(show)
        if "data-tout" in a:
            hide = _pace_time(a["data-tout"], hide)
            if not hidden:
                self._mark(hide)
        if not hidden and "data-camt" in a:
            for part in a["data-camt"].split(";"):
                head = part.split(",", 1)[0].strip()
                if head:
                    self._mark(_pace_time(head, show))
        if closed or tag in _PACING_VOID:
            return
        self.stack.append((show, hide, hidden))

    def handle_endtag(self, tag):
        tag = (tag or "").lower()
        if self.skip:
            if tag == self.skip[0]:
                self.skip[1] -= 1
                if self.skip[1] <= 0:
                    self.skip = None
            return
        if tag in _PACING_VOID:
            return
        if len(self.stack) > 1:
            self.stack.pop()

    def handle_data(self, data):
        if self.skip:
            return
        show, hide, hidden = self.stack[-1]
        if hidden:
            return
        n = len(_ONSCREEN_WORD_RE.findall(data))
        if not n:
            return
        lo = max(self.t0, min(show, self.t1))
        hi = min(self.t1, max(hide, lo))
        if hi - lo >= 0.05 and lo < self.t1 - 1e-3:
            self.spans.append((round(lo, 3), round(hi, 3), n))


def _visible_word_runs(spans: list, t0: float, t1: float) -> list:
    """(start, end, words visible the whole way) with adjacent equal counts merged.

    Merging keeps a camera move, which does not change the words, from looking
    like those words were only up for a fraction of a second."""
    times = {round(t0, 3), round(t1, 3)}
    for show, hide, _n in spans:
        times.add(round(max(t0, min(t1, show)), 3))
        times.add(round(max(t0, min(t1, hide)), 3))
    ordered = sorted(times)
    raw = []
    for a, b in zip(ordered, ordered[1:]):
        if b - a < 1e-3:
            continue
        n = sum(n for show, hide, n in spans if show <= a + 1e-3 and hide >= b - 1e-3)
        raw.append((a, b, n))
    merged = []
    for a, b, n in raw:
        if merged and merged[-1][2] == n and abs(merged[-1][1] - a) < 1e-2:
            merged[-1] = (merged[-1][0], b, n)
        else:
            merged.append((a, b, n))
    return merged


def pacing_warnings(body: str, t0: float, t1: float) -> list:
    """Advisory pacing warnings for one compiled slide.

    Each item is {msg, minor, pacing}. `pacing` is "words" or "gap".
    Empty when the slide is inside the clock. Never raises: a broken
    fragment is counted as plain text over the whole slide."""
    t0, t1 = float(t0), float(t1)
    if t1 - t0 <= 0.05:
        return []
    clock = _OnscreenClock(t0, t1)
    try:
        clock.feed(body or "")
    except Exception:
        text = re.sub(r"<[^>]+>", " ", body or "")
        n = len(_ONSCREEN_WORD_RE.findall(text))
        clock.spans = [(round(t0, 3), round(t1, 3), n)] if n else []
        clock.changes = {round(t0, 3)}
    out = []
    worst = None
    for a, b, n in _visible_word_runs(clock.spans, t0, t1):
        dur = b - a
        if n <= 0 or dur < 0.05:
            continue
        budget = onscreen_word_budget(dur)
        excess = n - budget
        if excess > 0 and (worst is None or excess > worst[0]):
            worst = (excess, n, dur, budget, a, b)
    if worst:
        _excess, n, dur, budget, a, b = worst
        out.append({
            "msg": (f"too many words on screen: {n} words for {_span_label(dur)} "
                    f"({fmt_secs(a)}-{fmt_secs(b)}; about {math.floor(budget)} fit at {HEYGEN_WPM} wpm)"),
            "minor": True,
            "pacing": "words",
        })
    gaps = []
    times = sorted(set(clock.changes) | {round(t0, 3), round(t1, 3)})
    for a, b in zip(times, times[1:]):
        if b - a > PATTERN_GAP_SECONDS:
            gaps.append((a, b))
    if gaps:
        a, b = max(gaps, key=lambda g: g[1] - g[0])
        out.append({
            "msg": (f"no visual change for {_span_label(b - a)} ({fmt_secs(a)}-{fmt_secs(b)}); "
                    f"break the stretch before {PATTERN_GAP_SECONDS:.0f}s"),
            "minor": True,
            "pacing": "gap",
        })
    return out


# The old aside copied at most this many characters of the narration and held
# for about 3 seconds. gloss_cues() replaces that echo with the short gloss.
ASIDE_ECHO_CHARS = 46
_COMP_ARTICLE = r"(?:the|a|an)"
_COMP_WORD = r"[A-Za-z]+(?:'[A-Za-z]+)?"
# Article plus 2 to 4 words: "the context window", "a bear market".
_COMP_TERM = rf"({_COMP_ARTICLE}\s+(?:{_COMP_WORD}\s+){{1,3}}{_COMP_WORD})"
# Article plus 4 to 8 words, so the whole gloss stays under ten words.
_COMP_GLOSS = rf"({_COMP_ARTICLE}\s+(?:{_COMP_WORD}\s+){{3,7}}{_COMP_WORD})"
_COMP_APPOS = re.compile(
    rf"\b{_COMP_TERM},\s+{_COMP_GLOSS}\s*[,.]",
    re.I,
)
_COMP_WHICH = re.compile(
    rf"\b{_COMP_TERM},\s+which\s+(?:is|means|are)\s+{_COMP_GLOSS}(?=\s*[,.]|\s)",
    re.I,
)
# "the team shipped ..." is a new clause, not a gloss.
_COMP_CLAUSE = re.compile(
    rf"^{_COMP_ARTICLE}\s+{_COMP_WORD}\s+(?:{_COMP_WORD}ed|is|are|was|were|said|made|went|got|"
    r"had|has|have|will|can|do|does)\b",
    re.I,
)
_COMP_BORING = {
    "day", "days", "time", "way", "ways", "thing", "things", "one", "end", "start",
    "part", "point", "case", "moment", "week", "year", "people", "person", "other",
    "same", "next", "last", "first", "video", "chapter",
}
_COMP_PRODUCTS = {
    "chatgpt", "claude", "gemini", "nvidia", "tesla", "youtube", "grok", "heygen",
    "openai", "anthropic", "google", "microsoft", "copilot", "sora", "gpt", "xai",
    "meta", "apple", "amazon",
}
_COMP_BRIDGE = re.compile(
    r"\b(now that we have covered[^.]{0,90}"
    r"|now that we covered[^.]{0,90}"
    r"|now that we've covered[^.]{0,90}"
    r"|we just covered[^.]{0,70}"
    r"|so far we have covered[^.]{0,70}"
    r"|so far we covered[^.]{0,70})",
    re.I,
)
_COMP_BRIDGE_STOP = re.compile(
    r"\b(?:we look|we will|let us|here is|this chapter|next|now we)\b",
    re.I,
)
_COMP_BRIDGE_TAG = re.compile(
    r'<(p|div)\b(?=[^>]*(?:\bbridge\b|data-comprehension="bridge"))[^>]*>.*?</\1>',
    re.I | re.S,
)
_COMP_PASS_TAG = re.compile(
    r'<(p|div)\b(?=[^>]*data-comprehension="(?:term|bridge)")[^>]*>.*?</\1>',
    re.I | re.S,
)
_COMP_ECHO_TAG = re.compile(
    r'(<(?:div|p)\b(?=[^>]*class="[^"]*\b(?:lower-third|overlay-card)\b)[^>]*>)(.*?)(</(?:div|p)>)',
    re.I | re.S,
)


def comprehension_on(choice=None, saved=None) -> bool:
    """Whether this video runs the comprehension pass. Default is on.

    An explicit choice wins over the value saved on the project. Off values
    are False, 0, "0", "off", "false", and "no".
    """
    for raw in (choice, saved):
        if raw is None or raw == "":
            continue
        if isinstance(raw, bool):
            return raw
        key = str(raw).strip().lower()
        if key in ("0", "off", "false", "no"):
            return False
        if key in ("1", "on", "true", "yes"):
            return True
    return True


def gloss_hold_seconds(text: str) -> float:
    """How long a gloss stays up, at the HeyGen speaking rate.

    A gloss shorter than three seconds of speech still holds for 3 seconds,
    which is how long the old narration echo stayed up. A longer gloss holds
    for the time it takes to say it at HEYGEN_WPM.
    """
    n = max(1, len((text or "").split()))
    return round(max(3.0, n / float(HEYGEN_WPM) * 60.0), 2)


def _comp_words(phrase: str) -> list:
    return [w for w in re.findall(r"[A-Za-z]+(?:'[A-Za-z]+)?", phrase or "")]


def _comp_label(term: str) -> str:
    words = _comp_words(term)
    if words and words[0].lower() in ("the", "a", "an"):
        words = words[1:]
    return " ".join(words)


def _comp_skip_term(term: str) -> bool:
    words = [w.lower() for w in _comp_words(_comp_label(term))]
    if not words:
        return True
    if any(w in _COMP_PRODUCTS for w in words):
        return True
    if all(w in _COMP_BORING for w in words):
        return True
    return False


def find_glosses(spoken: str) -> list:
    """First-use definitions in spoken text, in order.

    Each item is the Pro writer's gloss: the term, then fewer than ten words
    that say what it means ("the context window, the text the model reads at
    one time"). A later mention of the same term is not a second definition.
    Product names are not defined.
    """
    text = spoken or ""
    hits = []
    for cre in (_COMP_APPOS, _COMP_WHICH):
        for m in cre.finditer(text):
            term, gloss = m.group(1).strip(), m.group(2).strip()
            if _comp_skip_term(term) or _COMP_CLAUSE.search(gloss):
                continue
            if len(gloss.split()) >= 10:
                continue
            hits.append((m.start(), term, gloss))
    hits.sort(key=lambda h: h[0])
    out, seen = [], set()
    for _pos, term, gloss in hits:
        key = _comp_label(term).lower()
        if not key or key in seen:
            continue
        seen.add(key)
        out.append({
            "term": term,
            "term_label": _comp_label(term),
            "gloss": gloss,
            "at": term,
            "hold": gloss_hold_seconds(gloss),
            "key": key,
        })
    return out


def gloss_cues(spoken: str) -> list:
    """On-screen asides for one spoken stretch.

    Each cue is the short gloss of a term defined here for the first time.
    The text is the gloss, not a clip of the narration. The old aside
    repeated at most ASIDE_ECHO_CHARS characters of the narration.
    """
    return [{
        "term": g["term_label"],
        "gloss": g["gloss"],
        "at": g["at"],
        "text": g["gloss"],
        "hold": g["hold"],
        "echo": False,
    } for g in find_glosses(spoken)]


def bridge_line(spoken: str) -> str:
    """The one recap bridge in this stretch, or "" when it has none.

    The line names what the previous chapter covered ("Now that we have
    covered the hook") and stops before the new chapter's own point.
    """
    m = _COMP_BRIDGE.search(spoken or "")
    if not m:
        return ""
    line = re.sub(r"\s+", " ", m.group(1)).strip(" ,;:")
    stop = _COMP_BRIDGE_STOP.search(line)
    if stop:
        line = line[:stop.start()].strip(" ,;:")
    words = line.split()
    if len(words) > 18:
        line = " ".join(words[:18]).rstrip(" ,;:")
    return line


def comprehension_plan_clause(on: bool) -> str:
    """The plan-task line for this video's comprehension setting."""
    if not on:
        return ("- Comprehension is off for this video: do not plan definition slides, term cards, "
                "or chapter bridge lines.")
    return ("- Comprehension is on: the first time the narration defines a concept, plan a definition "
            "slide when that beat is the definition (its idea starts with \"DEFINITION: term | gloss\", "
            "the gloss under ten words) or name the term card on the slide already showing. The card "
            "is the gloss, not a sentence copied from the narration. Each chapter card after the first "
            "includes exactly one bridge line in its idea, copied from the script's recap of the previous "
            "chapter. Chapter 1 has no bridge line. Do not plan a second bridge or a second definition "
            "of the same term. Do not define a product name.")


def _comp_plain(html: str) -> str:
    return re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", html or "")).strip()


def _comp_kind(section: dict, plan_slides: dict) -> str:
    kind = (section["attrs"].get("data-kind") or (plan_slides.get(section["id"]) or {}).get("kind") or "slide").lower()
    if kind not in ("slide", "scene", "chapter", "asset"):
        return "slide"
    return kind


def term_card_html(gloss: dict, out_at: Optional[float]) -> str:
    """One lower-third term card: the term and its gloss, cued on the term."""
    out = f' data-out="fade" data-out-at="+{out_at:.2f}"' if out_at else ""
    return (
        f'<div class="lower-third term-card" data-anim="up" '
        f'data-at="{_html.escape(gloss["at"], quote=True)}"{out} data-comprehension="term">'
        f'<span class="kicker">Term</span> '
        f'<span class="h3">{_html.escape(gloss["term_label"])}</span> '
        f'<span class="lead">{_html.escape(gloss["gloss"])}</span>'
        f'</div>'
    )


def _bridge_html(line: str) -> str:
    return (f'<p class="bridge lead" data-anim="fade" data-comprehension="bridge">'
            f'{_html.escape(line)}</p>')


def _one_bridge(inner: str, line: str, *, allow_add: bool) -> str:
    """Leave at most one bridge element. Add one only when this chapter should have it."""
    tags = list(_COMP_BRIDGE_TAG.finditer(inner or ""))
    if len(tags) > 1:
        for tag in reversed(tags[1:]):
            inner = inner[:tag.start()] + inner[tag.end():]
        tags = tags[:1]
    if tags or not allow_add or not line:
        return inner
    return _bridge_html(line) + inner


def _is_narration_echo(text: str, spoken: str, gloss: str) -> bool:
    """True when a card repeats the narration instead of stating the gloss."""
    norm = re.sub(r"\s+", " ", text or "").strip()
    if len(norm) < 20 or norm.lower() == (gloss or "").lower():
        return False
    spoken_n = re.sub(r"\s+", " ", spoken or "").strip()
    if not spoken_n:
        return False
    clip = spoken_n[:ASIDE_ECHO_CHARS].strip()
    if norm == clip or norm == clip.rstrip(" ,."):
        return True
    return norm.lower() in spoken_n.lower() and len(norm) > len(gloss or "") + 8


def _upgrade_aside_echoes(inner: str, spoken: str, gloss: dict, out_at: Optional[float]) -> "tuple[str, bool]":
    """Replace one narration-echo card with the gloss. Returns (html, upgraded)."""
    upgraded = False

    def repl(m):
        nonlocal upgraded
        if upgraded:
            return m.group(0)
        if "data-comprehension=" in m.group(1).lower():
            return m.group(0)
        text = _comp_plain(m.group(2))
        if not _is_narration_echo(text, spoken, gloss["gloss"]):
            return m.group(0)
        upgraded = True
        return term_card_html(gloss, out_at)

    return _COMP_ECHO_TAG.sub(repl, inner or ""), upgraded


def _gloss_shown(inner: str, gloss: str) -> bool:
    return (gloss or "").lower() in _comp_plain(inner).lower()


def _strip_comprehension(inner: str) -> str:
    return _COMP_PASS_TAG.sub("", inner or "")


def _slide_bounds(t0s: list, last: float, k: int) -> "tuple[float, float]":
    t0 = t0s[k]
    t1 = t0s[k + 1] if k + 1 < len(t0s) else last
    return t0, t1


def _apply_comprehension_pass(sections: list, timeline: Timeline, t0s: list, last: float,
                              plan_slides: dict, *, enabled: bool) -> None:
    """Put first-use glosses on screen and keep one bridge line per chapter.

    The script is not rewritten. Cards are added to the slide markup at
    compile time, and removed again when the setting is off.
    """
    if not enabled:
        for s in sections:
            s["inner"] = _strip_comprehension(s.get("inner") or "")
        return
    glosses = find_glosses(" ".join(w.get("text") or "" for w in timeline.words))
    owners: dict = {}
    for g in glosses:
        hit = timeline.find(g["at"])
        if not hit:
            continue
        t = hit[0]
        owner = None
        for k, s in enumerate(sections):
            t0, t1 = _slide_bounds(t0s, last, k)
            if t0 - 0.05 <= t < t1 and _comp_kind(s, plan_slides) not in ("chapter", "asset"):
                owner = k
                break
        if owner is None:
            for k, s in enumerate(sections):
                t0, t1 = _slide_bounds(t0s, last, k)
                if t0 + 0.05 < t or _comp_kind(s, plan_slides) in ("chapter", "asset"):
                    continue
                if timeline.find(g["at"], floor=max(0.0, t0 - 0.3), limit=t1 + 0.3):
                    owner = k
                    break
        if owner is not None:
            owners.setdefault(owner, []).append({**g, "t": t})
    chapter_n = 0
    for k, s in enumerate(sections):
        t0, t1 = _slide_bounds(t0s, last, k)
        kind = _comp_kind(s, plan_slides)
        inner = s.get("inner") or ""
        if kind == "chapter":
            chapter_n += 1
            line = bridge_line(timeline.window_text(t0, t1))
            if not line and k + 1 < len(sections):
                n0, n1 = _slide_bounds(t0s, last, k + 1)
                line = bridge_line(timeline.window_text(n0, min(n1, n0 + 8.0)))
            s["inner"] = _one_bridge(inner, line, allow_add=chapter_n > 1)
            continue
        if kind == "asset":
            s["inner"] = inner
            continue
        here = owners.get(k) or []
        if not here:
            s["inner"] = inner
            continue
        g = here[0]
        appear = max(0.15, g["t"] - t0)
        room = max(0.0, (t1 - t0) - 0.05)
        leave = min(room, appear + g["hold"])
        out_at = leave if leave >= appear + 0.8 else None
        inner, upgraded = _upgrade_aside_echoes(inner, timeline.window_text(t0, t1), g, out_at)
        if not upgraded and not _gloss_shown(inner, g["gloss"]):
            inner += term_card_html(g, out_at)
        s["inner"] = inner


# A confirmed value: a figure, a date, or a quote read word for word (up to 45 words). It was cut at 200
# characters when it was saved, so a longer quote ended in the middle of a word on its slide (user, 2026-12-05,
# of a quote that stopped at "and the qu": "the quotes are cutting off").
VALUE_MAX = 1000
VALUE_OLD_MAX = 200


def uncut_values(raw: str, values: Optional[dict]) -> dict:
    """`values` with the ones the old limit cut made whole again: a value the user confirmed (not one they typed)
    that is exactly as long as the old limit, and whose slide's own words go on past it, is the slide's own
    words. Nothing is saved: a video made before reads right, and the next save keeps the whole value."""
    values = values or {}
    cut = {k: v for k, v in values.items()
           if isinstance(v, dict) and v.get("status") in ("confirmed", "filled") and len(str(v.get("value") or "")) == VALUE_OLD_MAX}
    if not cut:
        return values
    out = dict(values)
    squash = lambda t: re.sub(r"\s+", " ", t).strip()        # noqa: E731
    for m in re.finditer(r'<(\w+)\b[^>]*\bdata-ph\s*=\s*["\']([^"\']+)["\'][^>]*>(.*?)</\1>', raw or "", flags=re.S):
        key = ph_key(m.group(2))
        if key not in cut:
            continue
        own = squash(_html.unescape(re.sub(r"<[^>]+>", "", m.group(3))))
        if len(own) > VALUE_OLD_MAX and own.startswith(squash(str(cut[key]["value"]))):
            out[key] = {**cut[key], "value": own}
    return out


_CHAPTER_NUM = (r"(?:chapter|ch\.)\s*#?\s*(?:\d{1,2}|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve)"
                r"(?:\s*(?:of|/)\s*(?:\d{1,2}|[a-z]+))?")
_CHAPTER_LABEL_EL_RE = re.compile(
    r"<(div|p|span|h[1-6]|text|tspan)\b[^>]*>\s*" + _CHAPTER_NUM + r"\s*[:.\-–—]?\s*</\1>\s*", re.I)
_CHAPTER_PREFIX_EL_RE = re.compile(
    r"(<(?:div|p|span|h[1-6]|text|tspan)\b[^>]*>\s*)" + _CHAPTER_NUM + r"\s*[:.\-–—]\s*(?=[^<\s])", re.I)
_CHAPTER_PREFIX_RE = re.compile(r"^\s*" + _CHAPTER_NUM + r"\s*(?:[:.\-–—]\s*|$)", re.I)


# No "Roz's verdict" label either (the creator, 2026-12-11: "Stop calling it Roz's verdict and stick to
# telling the story"): a label that only names a verdict, a call or a recommendation is not shown.
_VERDICT_LABEL = (r"(?:(?:roz(?:'|’|&#39;|&#x27;|&apos;)?s|my|the|our|final)\s+)+(?:final\s+)?"
                  r"(?:verdict|call|recommendation|rule|take|ruling|judg(?:e)?ment)")
_VERDICT_LABEL_EL_RE = re.compile(
    r"<(div|p|span|h[1-6]|text|tspan)\b[^>]*>\s*" + _VERDICT_LABEL + r"\s*[:.\-–—]?\s*</\1>\s*", re.I)
_VERDICT_ONLY_RE = re.compile(r"^\s*" + _VERDICT_LABEL.replace("(?:'|’|&#39;|&#x27;|&apos;)", "['’]") + r"\s*[:.\-–—]?\s*$", re.I)


def strip_chapter_prefix(text: str) -> str:
    """'Chapter 2 - The briefings' -> 'The briefings'; 'Chapter 2' -> ''; "Roz's verdict" -> ''."""
    out = _CHAPTER_PREFIX_RE.sub("", str(text or "")).strip()
    return "" if _VERDICT_ONLY_RE.match(out) else out


def strip_chapter_labels(body: str) -> str:
    """No chapter label on screen (the creator, 2026-12-11: stop putting chapter titles
    in the explainer). An element that holds only "Chapter 2" is removed, and a
    "Chapter 2:" in front of other words is cut. Done when a video is compiled, so
    videos built before the rule lose the label too. Other words are not touched."""
    if not body:
        return body
    low = body.lower()
    if any(w in low for w in ("verdict", "recommendation", "s call", "s rule", "s take", "ruling", "judgment", "judgement")):
        body = _VERDICT_LABEL_EL_RE.sub("", body)
    if "hapter" not in body and "HAPTER" not in body and "Ch." not in body:
        return body
    return _CHAPTER_PREFIX_EL_RE.sub(r"\1", _CHAPTER_LABEL_EL_RE.sub("", body))


_X_POST_SAID_RE = re.compile(r"\b(?:posts?|posted|tweets?|tweeted|repl(?:y|ies|ied)|reposts?|reposted|on x)\b", re.I)


def compile_composition(raw: str, timeline: Timeline, *, duration: float, plan: dict,
                        logos: dict, values: dict, logo_choices: dict,
                        span: Optional[tuple] = None, host_on: bool = False,
                        host_sections: Optional[list] = None, voices: Optional[dict] = None,
                        comprehension: Optional[bool] = None, toon: Optional[dict] = None) -> dict:
    """Resolve every cue phrase to a time, sanitize every slide, and swap in
    logos and confirmed values. Returns the slide markup for the page plus
    per-slide metadata, warnings and the placeholders in use. With `span`
    (a test clip) the slides cover only that stretch of the narration; with
    `host_on`, data-host slides and the user's presenter `host_sections` get
    presenter windows. Pacing warnings (too many words for the time they are
    up, or a stretch with no visual change) are advisory: they are returned
    with the slides and do not fail the compile."""
    plan = plan or {}
    values = uncut_values(raw, values)          # (a quote the old 200-character limit cut is whole again)
    raw = _SUB_KICKER_RE.sub(r'<div class="yt-sub"\1>Subscribe</div>', raw)     # 🔴 the word alone becomes the red button
    raw = liven_subscribe(raw)                  # 🎉 ... and its slide is a lively one
    raw = split_product_logos(raw, logos)       # 🏷️ Grok Bot is not Grok: each product its own logo
    sections = split_sections(raw)
    total = round(duration + TAIL, 3)
    first, last = (float(span[0]), float(span[1])) if span else (0.0, total)
    plan_slides = {s.get("id"): s for s in plan.get("slides") or []}
    sec_labels = {s.get("key"): s.get("label") for s in plan.get("sections") or []}
    plan_logos = {logo_key(s.get("key")): s.get("name") for s in plan.get("logos") or []}
    insert_keys = {ph_key(s.get("key")) for s in plan.get("inserts") or []}
    warnings: list = []

    # 1. Slide start times, searched in order.
    starts, floor = [], first
    for k, s in enumerate(sections):
        phrase = s["attrs"].get("data-at") or (plan_slides.get(s["id"]) or {}).get("at") or ""
        hit = timeline.find(phrase, floor=floor, limit=floor + 240) if phrase else None
        if hit is None and phrase:
            hit = timeline.find(phrase, floor=first)
            if hit is not None and k and hit[0] < floor - 1.0:
                # Spoken before the slide above it: every slide after this one gets squeezed.
                warnings.append({"slide": s["id"], "order": True,
                                 "msg": f"out of order: its start words come at {fmt_secs(hit[0])}, before the "
                                        f"slide above it ({fmt_secs(floor)})"})
        if hit is None:
            starts.append(None)
            if k:
                warnings.append({"slide": s["id"], "msg": f"start words not found in the narration: “{phrase[:60]}”"})
            continue
        if hit[2] == "approx":
            warnings.append({"slide": s["id"], "msg": f"start words matched loosely: “{phrase[:60]}”", "minor": True})
        starts.append(hit[0])
        floor = hit[0] + 0.01
    t0s, prev = [], -MIN_SLIDE
    for k, st in enumerate(starts):
        if k == 0:
            t = first
        elif st is None:
            nxt = next((x for x in starts[k + 1:] if x is not None), None)
            t = prev + (min(4.0, max(MIN_SLIDE, (nxt - LEAD - prev) / 2)) if nxt else 4.0)
        else:
            t = st - LEAD
        t = max(t, prev + MIN_SLIDE) if k else first
        t0s.append(round(min(t, last - MIN_SLIDE * 0.5), 3))
        prev = t0s[-1]

    comp_on = comprehension_on(comprehension, True)
    _apply_comprehension_pass(sections, timeline, t0s, last, plan_slides, enabled=comp_on)

    # 2. Sections in order of first appearance give the HUD tracker.
    order: list = []
    for s in sections:
        key = s["attrs"].get("data-section") or (plan_slides.get(s["id"]) or {}).get("section") or ""
        if key and key not in order:
            order.append(key)

    used_logos: dict = {}
    used_models: dict = {}          # 🖼 the model pictures the 2D scenes ask for: {key: {name, slides, has}}
    model_uris: dict = {}
    used_ph: dict = {}
    # 🖍️ Drawn cartoon: every shot a cartoon scene lists (explainer_toondraw draws them; `toon`: the cast, the takes).
    toon = toon or {}
    toon_shots: list = []
    said_by: dict = {}           # slide id -> the narration during it (explainer_postshots reads it)
    tesla_video = bool(re.search(r"\b(?:tesla|fsd|cybercab|cybertruck)\b", " ".join(str(w.get("text") or "") for w in timeline.words), re.I))
    edit_tiles: list = []        # ✂️ footage cut-outs of the cut-out boards (explainer_edit): [{slide, n, key, box, tilt, shot}]
    slides_meta, out_html = [], []
    windows: list = []
    toon_stage: dict = {}        # 🎭 a cartoon place -> where its people stood in the scene before (explainer_toons.keep_sides)
    toon_last_set = ""           # the place of the cartoon scene right before this section ("" after another kind)
    for k, s in enumerate(sections):
        sid, t0 = s["id"], t0s[k]
        t1 = t0s[k + 1] if k + 1 < len(sections) else last
        a = s["attrs"]
        # 🎙️ A scene made from its clip's own words (data-voice="clip"): its parts come in
        # as the clip says them (`voices`: the clip's word times, from where it starts).
        tl = timeline
        if voices and sid in voices and (a.get("data-voice") or "").strip().lower() == "clip":
            tl = voice_timeline(voices[sid], t0)
        said_by[sid] = " ".join(str(tl.window_text(t0, t1) or "").split())[:900]     # (what is said during it)
        kind = (a.get("data-kind") or (plan_slides.get(sid) or {}).get("kind") or "slide").lower().replace("_", "-")
        if kind == "hookcard":
            kind = HOOK_CARD_KIND
        if kind not in ("slide", "scene", "chapter", "asset", HOOK_CARD_KIND, "demo", _cred.CREDIBILITY_KIND):
            kind = "slide"
        # 🧑‍🎨 A cartoon scene (user, 2026-12-16): a 2D scene that tells its point with cartoon people.
        cartoon = kind == "scene" and (a.get("data-style") or "").strip().lower() == "cartoon"
        # ✂️ A cut-out board (user, 2026-12-18: "look more like it's custom edited"): paper cut-outs on a desk.
        board = not cartoon and kind in ("slide", "scene", "chapter") and (a.get("data-style") or "").strip().lower() == "board"
        host = (a.get("data-host") or "").strip().lower() if host_on else ""
        host = host if host in HOST_LAYOUTS else ""
        frame = split_layout(layout_key(host, a.get("data-frame") or (plan_slides.get(sid) or {}).get("frame")))[1]
        skey = a.get("data-section") or (plan_slides.get(sid) or {}).get("section") or ""
        label = strip_chapter_prefix(sec_labels.get(skey) or skey)
        slide_warn: list = []

        def warn(msg, minor=False, _w=slide_warn):
            if not any(x["msg"] == msg for x in _w):
                _w.append({"slide": sid, "msg": msg, "minor": minor})

        def cue(spec, what):
            spec = (spec or "").strip()
            if not spec:
                return None
            if spec.startswith("+") and _NUM_RE.match(spec):
                return round(min(t0 + float(spec), t1), 3)
            if spec.lower() == "start":
                return t0
            hit = tl.find(spec, floor=max(0.0, t0 - CUE_FLOOR), limit=t1 + 4.0)
            if hit is None:
                warn(f"{what} words not found in this slide's narration: “{spec[:50]}”")
                return round(t0 + 0.3, 3)
            if hit[2] == "approx":
                warn(f"{what} words matched loosely: “{spec[:50]}”", minor=True)
            t = hit[0]
            if t > t1 - 0.25:
                warn(f"{what} “{spec[:40]}” comes after the slide ends ({fmt_secs(t)} vs {fmt_secs(t1)})")
            return round(t, 3)

        shots_here: list = []

        def hook(tag, attrs, _sid=sid, _toon=cartoon, _shots=shots_here, _board=board, _t0=t0, _t1=t1):
            # ✂️ A footage cut-out on a board: where it lies, so its clip plays in that box (explainer_edit).
            if _board and tag == "div" and {"cut", "footage"} <= set((attrs.get("class") or "").split()):
                import explainer_edit as _edit
                tile = _edit.tile_of(_sid, sum(1 for x in edit_tiles if x["slide"] == _sid), attrs)
                if tile:
                    edit_tiles.append(tile)
                    attrs["data-tile"] = tile["key"]
                else:
                    warn("a footage cut-out needs left, top, width and height in px: no footage plays in it")
            # 🐦 A placeholder post on a slide whose words are about a post on X is an X post card (design.css
            # .skeleton.xpost): the X logo, a name and handle bar, the row of icons. Its words stay bars.
            if tag == "div" and "skeleton" in (attrs.get("class") or "").split() and "xpost" not in (attrs.get("class") or "").split():
                if _X_POST_SAID_RE.search(tl.window_text(_t0, _t1) or ""):
                    attrs["class"] = (attrs.get("class") or "") + " xpost"
            # 🖍️ A shot of a drawn cartoon scene: one drawing (or one lettered card) from its words to the next shot's.
            if tag == "div" and "toon-shot" in (attrs.get("class") or "").split() and _toon:
                import explainer_toondraw as _draw
                kind = str(attrs.get("data-shot") or "wide").strip().lower()
                kind = kind if kind in _draw.SHOTS else "wide"
                move = str(attrs.get("data-move") or "").strip().lower()
                text = " ".join(str(attrs.get("data-draw") or "").split())[:700]
                attrs["data-shot"] = kind
                attrs["class"] = " ".join(dict.fromkeys((attrs.get("class") or "").split() + [kind]))
                attrs.pop("data-anim", None)          # (a shot is a cut: the page shows it from its words on)
                if move in _draw.MOVES:
                    attrs["data-move"] = move
                else:
                    attrs.pop("data-move", None)
                rec = {"slide": _sid, "shot": kind, "draw": text, "who": " ".join(str(attrs.get("data-who") or "").split())[:160],
                       "place": " ".join(str(attrs.get("data-place") or "").split())[:60],
                       "act": " ".join(str(attrs.get("data-act") or "").split())[:300],
                       "take": (toon.get("takes") or {}).get(_sid) or ""}
                if kind != "card":
                    if not text:
                        warn("a drawn shot says nothing about its drawing (data-draw): it shows the place alone")
                    else:
                        rec["key"] = _draw.shot_key(rec, toon.get("cast") or [])
                        # 🧑 What the narration says in this scene also decides the drawing (a real person it
                        # names, posts on X): explainer_toondraw.subjects. A drawing made before stays.
                        if not (toon.get("dir") and _draw.path_of(toon["dir"], rec["key"]).is_file()):
                            _own = rec["key"]
                            said = " ".join(str(tl.window_text(_t0, _t1) or "").split())[:600]
                            if said:
                                rec["said"] = said
                                rec["tesla"] = tesla_video          # 🚗 (a car in a video about Tesla is a Tesla)
                                rec["key"] = _draw.shot_key(rec, toon.get("cast") or [])
                            # ✂️ A shot of a scene that was split into one scene a shot has fewer words around it than
                            # its scene had, and the words can decide the key above: it keeps the drawing it was split
                            # with (explainer_toonsplit.PINS), filed under its own brief, looks and take.
                            _pin = str((toon.get("pins") or {}).get(_own) or "")
                            if _pin and _draw.path_of(toon["dir"], _pin).is_file():
                                rec["key"] = _pin
                        attrs["data-key"] = rec["key"]
                        mouth = (toon.get("mouths") or {}).get(rec["key"])
                        if mouth:           # 👄 where the speaker's mouth is in the drawing (explainer_toondraw.find_mouths)
                            if _draw.mouth_ok(rec, toon.get("cast") or []):      # (never beside a real person: explainer_toondraw.mouth_ok)
                                attrs["data-mouth"] = "{x:.4f},{y:.4f},{w:.4f},{skin}".format(**mouth)
                _shots.append(rec)
                toon_shots.append(rec)
                if "data-at" not in attrs and len(_shots) > 1:
                    warn("a drawn shot has no data-at words: it never shows")
                elif "data-at" not in attrs:
                    attrs["data-at"] = "start"
            # Lettering on a drawing keeps off the faces: a bubble in the top band, a caption in a top corner or
            # along the bottom (the writer cannot see the drawing).
            if tag == "div" and _shots and {"toon-cap", "toon-bubble"} & set((attrs.get("class") or "").split()):
                m_top = re.search(r"\btop\s*:\s*(-?[\d.]+)px", attrs.get("style") or "")
                top = float(m_top.group(1)) if m_top else None
                cap = "toon-cap" in (attrs.get("class") or "").split()
                want = top
                # 🔢 A caption on a thing of the drawing (explainer_toondraw.cap_on): lettered where the thing is.
                placed = False
                if cap and _shots[-1].get("key"):
                    import explainer_toondraw as _draw
                    what = _draw.cap_on(_shots[-1], attrs)
                    if what:
                        _shots[-1].setdefault("on", [])
                        if what not in _shots[-1]["on"]:
                            _shots[-1]["on"].append(what)
                        spot = ((toon.get("spots") or {}).get(_shots[-1]["key"]) or {}).get(what.lower())
                        if spot:
                            style = re.sub(r"\b(?:left|top|right|bottom)\s*:\s*-?[\d.]+(?:px|%)\s*;?", "", attrs.get("style") or "").strip()
                            attrs["style"] = ((style.rstrip(";") + "; " if style else "")
                                              + f"left:{spot['x'] * 1920:.0f}px; top:{spot['y'] * 1080:.0f}px")
                            attrs["class"] = " ".join(dict.fromkeys((attrs.get("class") or "").split() + ["on"]))
                            placed = True
                if top is None:
                    want = 90.0
                elif cap and 220 < top < 880:
                    want = 920.0 if top > 540 else 90.0
                elif not cap and top > 260:
                    want = 120.0
                if not placed and want != top:
                    style = re.sub(r"\btop\s*:\s*-?[\d.]+px\s*;?", "", attrs.get("style") or "").strip()
                    attrs["style"] = (style.rstrip(";") + "; " if style else "") + f"top:{want:g}px"
            if tag == "#ph-text":
                key = attrs["key"]
                if key in used_ph and not used_ph[key].get("default"):
                    used_ph[key]["default"] = attrs["text"]
                return attrs, None, False
            text = None
            if "data-at" in attrs:
                t = cue(attrs.get("data-at"), "cue")
                if t is not None:
                    attrs["data-t"] = f"{t:.3f}"
                    if tag == "div" and _shots and "toon-shot" in (attrs.get("class") or "").split():
                        _shots[-1]["t"] = round(float(t), 3)
                    # 👄 A line someone says in a drawn shot: the times of its words (from the bubble's own start),
                    # so the speaker's mouth opens on each word and is shut between them (user, 2026-12-18: "the
                    # mouth needs to move less and when it is speaking words needs to match those words").
                    cls = (attrs.get("class") or "").split()
                    if tag == "div" and _shots and "toon-bubble" in cls and "think" not in cls and _shots[-1].get("key"):
                        said = []
                        for w in tl.words:
                            ws, we = float(w.get("start") or 0), float(w.get("end") or 0)
                            if ws < float(t) - 0.12:
                                continue
                            if ws > t1 + 0.3 or len(said) >= 40:
                                break
                            said.append(f"{max(0.0, ws - float(t)):.2f},{max(0.05, we - float(t)):.2f},{max(1, len(re.findall(r'[aeiouy]+', str(w.get('text') or '').lower())))}")
                            if re.search(r"[.!?…][\"'”’)\]]*$", str(w.get("text") or "")):
                                break
                        if said:
                            attrs["data-talk"] = ";".join(said)
                            _shots[-1]["talk"] = True
            if "data-out-at" in attrs:
                t = cue(attrs.get("data-out-at"), "exit")
                if t is not None:
                    attrs["data-tout"] = f"{t:.3f}"
            if "data-cam" in attrs:
                keys = []
                for phrase, x, y, z in _parse_cam(attrs.get("data-cam")):
                    t = t0 if phrase.lower() in ("start", "") else cue(phrase, "camera")
                    keys.append(f"{t:.3f},{x:g},{y:g},{z:g}")
                attrs["data-camt"] = ";".join(keys)
            if "data-anim" in attrs:
                bad = [x for x in (attrs.get("data-anim") or "").split() if x not in ANIMS]
                if bad:
                    warn(f"unknown animation {', '.join(bad)}", minor=True)
            if "data-loop" in attrs and (attrs.get("data-loop") or "") not in LOOPS:
                warn(f"unknown loop {attrs.get('data-loop')}", minor=True)
            logo = logo_key(attrs.get("data-logo"))
            if logo and tag in ("img", "image"):
                attrs["data-logo"] = logo
                info = logos.get(logo)
                name = (info or {}).get("name") or plan_logos.get(logo) or attrs.get("alt") or logo.title()
                rec = used_logos.setdefault(logo, {"name": name, "slides": [], "has_file": bool(info and info.get("path"))})
                if _sid not in rec["slides"]:
                    rec["slides"].append(_sid)
                if info and info.get("path") and Path(info["path"]).is_file():
                    uri = data_uri(Path(info["path"]))
                    if info.get("svg") and info.get("recolor") == "white":
                        attrs["style"] = ("filter: brightness(0) invert(0.94); " + attrs.get("style", "")).strip()
                else:
                    uri = badge_uri(name, final=logo_choices.get(logo) == "badge")
                    attrs["data-logo-missing"] = logo
                if tag == "img":
                    attrs["src"] = uri
                    if "logo" not in attrs.get("class", "").split():
                        attrs["class"] = (attrs.get("class", "") + " logo").strip()
                    attrs.setdefault("alt", name)
                else:
                    attrs["href"] = uri
                    attrs.setdefault("preserveAspectRatio", "xMidYMid meet")
            # 🧊 A thing in a 2D scene is a flat glass icon the app draws (user, 2026-12-16: "go back to true 2D
            # and remove the 3D elements just have a more glassy look"): data-ico names one. A scene written
            # while things were pictures of 3D models (data-model) shows the icon its name means; a name with
            # no icon shows nothing. No model is ordered for a 2D scene.
            ico = re.sub(r"\s+", " ", str(attrs.get("data-ico") or attrs.get("data-model") or "")).strip()[:160]
            if ico and tag in ("img", "image") and not logo:
                import explainer_icons2d as _ico
                name = _ico.match(ico)
                attrs.pop("data-model", None)
                attrs.pop("data-model-missing", None)
                attrs["data-ico"] = name or ""
                if not name:
                    warn(f"no 2D icon for “{ico[:40]}”: it is left out (draw it, or pick an icon from the list)", minor=True)
                uri = _ico.uri(name, str(attrs.get("data-tint") or "")) if name else _ico.empty_uri()
                if tag == "img":
                    attrs["src"] = uri
                    if "sc-ico" not in attrs.get("class", "").split():
                        attrs["class"] = (attrs.get("class", "") + " sc-ico").strip()
                    attrs.setdefault("alt", "")
                else:
                    attrs["href"] = uri
                    attrs.setdefault("preserveAspectRatio", "xMidYMax meet")      # (it stands on the bottom of its box)
            # 🧑‍🎨 A cartoon person: the page draws it from these three words.
            if tag == "svg" and attrs.get("data-toon"):
                import explainer_toons as _toons
                who = str(attrs.get("data-toon") or "").strip().lower()
                pose = str(attrs.get("data-pose") or "stand").strip().lower()
                mood = str(attrs.get("data-mood") or "happy").strip().lower()
                if who not in _toons.WHO:
                    warn(f"unknown cartoon person {who[:20]}: drawn as a woman", minor=True)
                    who = "woman"
                attrs["data-toon"] = who
                attrs["data-pose"] = pose if pose in _toons.POSES else "stand"
                attrs["data-mood"] = mood if mood in _toons.MOODS else "neutral"
                if attrs.get("data-enter") not in _toons.ENTERS:
                    attrs.pop("data-enter", None)
                if attrs.get("data-say-at"):
                    # When this person speaks: seconds from the slide's start (a slide moved later keeps them).
                    said = cue(attrs.get("data-say-at"), "speech")
                    if said is not None:
                        attrs["data-say-r"] = f"{max(0.0, said - t0):.3f}"
                # A person comes in by walking or by a quick rise the page plays; never the deck's pop.
                attrs.pop("data-anim", None)
                if "sc-toon" not in attrs.get("class", "").split():
                    attrs["class"] = (attrs.get("class", "") + " sc-toon").strip()
            needs = [ph_key(n) for n in (attrs.get("data-needs") or "").split()]
            if needs and any((values.get(n) or {}).get("status") == "dropped" for n in needs):
                attrs["style"] = ("display: none; " + attrs.get("style", "")).strip()
            key = ph_key(attrs.get("data-ph"))
            if key:
                attrs["data-ph"] = key
                rec = used_ph.setdefault(key, {"slides": [], "default": "", "insert": key in insert_keys})
                if _sid not in rec["slides"]:
                    rec["slides"].append(_sid)
                v = values.get(key) or {}
                if v.get("status") in ("confirmed", "edited", "filled") and (v.get("value") or "").strip():
                    text = v["value"].strip()
                    if "count" in (attrs.get("data-anim") or "").split():
                        num = re.search(r"-?\d[\d,]*(?:\.\d+)?", text)
                        if num:
                            n = num.group(0).replace(",", "")
                            attrs["data-to"] = n
                            attrs.setdefault("data-decimals", str(len(n.split(".")[1]) if "." in n else 0))
                            attrs["data-prefix"] = text[:num.start()]
                            attrs["data-suffix"] = text[num.end():]
                elif v.get("status") == "dropped":
                    text = ""
                else:
                    attrs["class"] = (attrs.get("class", "") + " ph-pending").strip()
            return attrs, text, False

        inner = s["inner"]
        # 🎭 A cartoon scene's place: the one it names, else the place of the cartoon scene right before it, else
        # the one its words point to (user, 2026-12-17). Its people keep the sides they had there (2026-12-18).
        toon_set = ""
        if cartoon:
            import explainer_toons as _toons
            toon_set = (a.get("data-set") or "").strip().lower()
            if toon_set not in _toons.SETS and toon_set != "none":
                toon_set = toon_last_set or _toons.pick_set(tl.window_text(t0, t1))
            toon_set = "" if toon_set == "none" else toon_set
            if "toon-shot" not in inner:
                inner = _toons.keep_sides(inner, toon_stage.get(toon_set))
                stage = _toons.stage_of(inner)
                if stage:
                    toon_stage[toon_set] = {**(toon_stage.get(toon_set) or {}), **stage}
                toon_last_set = toon_set
            else:
                toon_last_set = ""
        else:
            toon_last_set = ""
        for gid, color in _gradient_colors(inner).items():
            inner = re.sub(r"url\(\s*['\"]?#" + re.escape(gid) + r"['\"]?\s*\)", color, inner)
        comp = _Composer(f"#{sid}", hook, warn)
        comp.feed(inner)
        body = strip_chapter_labels(comp.result())
        if cartoon and not shots_here and not re.search(r'class="(?:[^"]*\s)?scene(?:\s[^"]*)?"', body):
            # The app draws a cartoon scene's place into its .scene box. Claude sometimes leaves the box out
            # (user, 2026-12-18: "when selecting cartoon scene the background is not drawn"): it is added here.
            body = '<div class="scene">' + body + '</div>'
        if host == "full":
            # 🖌️ Words over the presenter paint on as she says them, or sit in a message bubble (user, 2026-12-16).
            import explainer_hostsay as _say
            body = _say.paint(body, tl, t0, t1)
        # The credibility bumper is one spoken line on its own clock. Its length
        # follows HEYGEN_WPM. Do not flag it as a crowded hook or a pacing miss.
        if kind != _cred.CREDIBILITY_KIND:
            if t1 - t0 > LONG_SLIDE + 3:
                warn(f"long slide ({t1 - t0:.0f} s): consider splitting it", minor=True)
            for found in ([] if shots_here else pacing_warnings(body, t0, t1)):      # (a shot list shows one shot's words at a time)
                if not any(x["msg"] == found["msg"] for x in slide_warn):
                    slide_warn.append({"slide": sid, **found})
        if host and kind == "scene":
            warn("an illustrated scene hides the presenter behind it: make it a slide with the presenter's area clear")
        if host and kind == HOOK_CARD_KIND:
            warn("a hook card is one artifact: keep the presenter off it")
        if host and "data-cam" in inner:
            warn("camera moves on a presenter slide drift over the presenter", minor=True)
        # 🖍️ Each drawn shot's stretch: from its words to the next shot's (the first from the scene's start).
        timed = sorted(shots_here, key=lambda r: r.get("t", t0))
        for n_shot, r in enumerate(timed):
            r["t0"] = round(t0 if n_shot == 0 else float(r.get("t", t0)), 3)
            r["t1"] = round(float(timed[n_shot + 1].get("t", t1)) if n_shot + 1 < len(timed) else t1, 3)
        sec_idx = order.index(skey) if skey in order else -1
        hud = "off" if (a.get("data-hud") == "off" or kind == "chapter" or shots_here) else "on"
        trans = a.get("data-transition") if a.get("data-transition") in ("push", "fade", "cut") else "push"
        if shots_here:
            trans = "cut"           # (a drawn cartoon cuts from drawing to drawing, as its shots do)
        extra = " ".join(c for c in (a.get("class") or "").split() if re.fullmatch(r"[A-Za-z0-9_-]+", c) and c != "slide")
        tracker = (a.get("data-tracker") or "")[:60]
        out_html.append(
            f'<section class="slide kind-{kind}{" style-cartoon" if cartoon else ""}{" style-board" if board else ""}{(" " + extra) if extra else ""}" '
            f'id="{_html.escape(sid)}" data-kind="{kind}" data-t0="{t0:.3f}" data-t1="{t1:.3f}" data-sidx="{sec_idx}" '
            f'data-slabel="{_html.escape(label or "", quote=True)}" data-hud="{hud}" '
            f'data-transition="{trans}" data-tracker="{_html.escape(tracker, quote=True)}"'
            + (f' data-set="{toon_set}"' if toon_set else "")
            + (f' data-host="{host}"' if host else "") + (f' data-frame="{frame}"' if frame else "")
            + (' data-refit="1"' if a.get("data-refit") == "1" and not host and kind != "scene" else "")
            + f">{body}</section>")
        if host:
            # The presenter shows from the slide start until its exit transition ends.
            cut = k + 1 >= len(sections) or sections[k + 1]["attrs"].get("data-transition") == "cut"
            end = t1 + (0.0 if cut else HOST_EXIT_TAIL)
            if (windows and windows[-1]["layout"] == host and windows[-1].get("frame", "") == frame
                    and windows[-1]["t1"] >= t0 - 0.01):
                windows[-1]["t1"] = round(max(windows[-1]["t1"], end), 3)
            else:
                windows.append({"t0": round(max(first, t0 - 0.05), 3), "t1": round(end, 3), "layout": host,
                                **({"frame": frame} if frame else {})})
        idea = (plan_slides.get(sid) or {}).get("idea") or ""
        if not idea:
            idea = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()[:140]
        plain = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", body)).strip()
        slides_meta.append({"id": sid, "t0": t0, "t1": t1, "w0": round(starts[k], 3) if starts[k] is not None else None,
                            "kind": kind, "cartoon": cartoon, "drawn": bool(cartoon and shots_here), "board": board, "section": label or "",
                            "section_key": skey, "idea": idea, "at": a.get("data-at") or "", "host": host,
                            "frame": frame, "warnings": slide_warn, "spoken": tl.window_text(t0, t1)[:500],
                            "voice": "clip" if tl is not timeline else "",
                            "part": str(a.get("data-part") or ""),      # ✂️ the scene this one was cut from (explainer_toonsplit)
                            "demo": (a.get("data-demo") or "")[:180],
                            "scene_type": _scene_type_of(body),
                            "text": plain[:400],
                            "has_count": bool(re.search(r'data-anim="[^"]*\bcount\b', body)),
                            "has_stat": bool(re.search(r'class="[^"]*\b(?:huge|stat|steps)\b', body)),
                            "photo_spots": len(re.findall(r'class="[^"]*\bphoto-spot\b', body))})
        warnings.extend(slide_warn)
    # The user's presenter sections, inside this video's stretch. They win
    # over a slide's own presenter layout: the slide's window keeps only the
    # cross-fades at the section's edges.
    placed = []
    for x in (host_sections or []) if host_on else []:
        a0, a1 = max(first, x["t0"]), min(last, x["t1"])
        if a1 - a0 >= 0.3:
            placed.append({"t0": round(a0, 3), "t1": round(a1, 3), "layout": x["layout"],
                           **({"frame": x["frame"]} if x.get("frame") else {})})
    for x in placed:
        c0, c1 = x["t0"] + HOST_SECTION_FADE, x["t1"] - HOST_SECTION_FADE
        if c1 - c0 > 0.05:
            cut = []
            for w in windows:
                if w["t1"] <= c0 or w["t0"] >= c1:
                    cut.append(w)
                    continue
                if w["t0"] < c0:
                    cut.append({**w, "t1": round(c0, 3)})
                if w["t1"] > c1:
                    cut.append({**w, "t0": round(c1, 3)})
            windows = cut
    windows += [dict(x) for x in placed]
    for m in slides_meta:
        m["sections"] = [x for x in placed if x["t0"] < m["t1"] and x["t1"] > m["t0"]]
    merged_w = []
    for w in sorted(windows, key=lambda w: w["t0"]):
        same = next((m for m in merged_w if m["layout"] == w["layout"] and m.get("frame", "") == w.get("frame", "")
                     and w["t0"] <= m["t1"] + 0.01), None)
        if same:
            same["t1"] = max(same["t1"], w["t1"])
        else:
            merged_w.append(dict(w))
    windows = merged_w
    for w in warnings:
        if w.get("slide"):
            meta = next((m for m in slides_meta if m["id"] == w["slide"]), None)
            if meta is not None and w not in meta["warnings"]:
                meta["warnings"].append(w)
    for key, rec in used_ph.items():
        if not rec["insert"] and "[insert]" in (rec.get("default") or "").lower():
            rec["insert"] = True
    compiled = {"html": "\n".join(out_html), "slides": slides_meta, "warnings": warnings,
                "logos": used_logos, "models": used_models, "ph": used_ph, "duration": total, "start": first, "end": last,
                "host_on": bool(host_on), "host_windows": windows, "host_sections": placed,
                "comprehension": comp_on, "toon_shots": toon_shots, "said": said_by, "edit_tiles": edit_tiles, "toon_dir": toon.get("dir") or "",
                "sections": [sec_labels.get(k) or k for k in order]}
    return park_pip_off_demo(compiled)


def _retag_pip(html: str, sid: str) -> str:
    """Point one slide's corner presenter at the bottom-left window."""
    pat = re.compile(r'(<section\b[^>]*\bid="' + re.escape(sid) + r'"[^>]*)>')
    m = pat.search(html or "")
    if not m:
        return html or ""
    tag = re.sub(r'\sdata-frame="[^"]*"', "", m.group(1))
    if 'data-host="pip-off"' not in tag and 'data-host="pip"' in tag:
        tag = tag.replace('data-host="pip"', 'data-host="pip-off"', 1)
    return html[:m.start()] + tag + ">" + html[m.end():]


def _split_pip(windows: list, spans: list) -> list:
    """Pip stretches that overlap a demo become the bottom-left window."""
    out = []
    for w in windows or []:
        if w.get("layout") != "pip":
            out.append(dict(w))
            continue
        pieces = [(float(w.get("t0") or 0), float(w.get("t1") or 0), "pip")]
        for a, b, _sid in spans:
            nxt = []
            for t0, t1, lay in pieces:
                if lay != "pip" or b <= t0 + 0.01 or a >= t1 - 0.01:
                    nxt.append((t0, t1, lay))
                    continue
                if t0 < a - 0.01:
                    nxt.append((t0, a, "pip"))
                nxt.append((max(t0, a), min(t1, b), "pip-off"))
                if t1 > b + 0.01:
                    nxt.append((b, t1, "pip"))
            pieces = nxt
        for t0, t1, lay in pieces:
            if t1 - t0 < 0.05:
                continue
            item = {**w, "t0": round(t0, 3), "t1": round(t1, 3), "layout": lay}
            if lay == "pip-off":
                item.pop("frame", None)
            out.append(item)
    return out


def park_pip_off_demo(compiled: dict, extra_ids: Optional[set] = None) -> dict:
    """A corner presenter on a demo slide moves to the bottom left.

    The illustrated window owns the right side, which is where the corner
    window normally sits. Full-frame and side-panel presenters are unchanged.
    """
    slides = compiled.get("slides") or []
    extra = set(extra_ids or [])
    spans = []
    for s in slides:
        sid = s.get("id") or ""
        if not (sid in extra or enters_demo_clip(s)):
            continue
        try:
            a, b = float(s.get("t0") or 0), float(s.get("t1") or 0)
        except (TypeError, ValueError):
            continue
        if b > a:
            spans.append((a, b, sid))
    if not spans:
        return compiled
    ids = {sid for _a, _b, sid in spans}
    html = compiled.get("html") or ""
    for s in slides:
        sid = s.get("id") or ""
        if sid not in ids or str(s.get("host") or "") != "pip":
            continue
        s["host"] = "pip-off"
        s["frame"] = ""
        html = _retag_pip(html, sid)
    compiled["html"] = html
    compiled["host_windows"] = _split_pip(compiled.get("host_windows") or [], spans)
    compiled["host_sections"] = _split_pip(compiled.get("host_sections") or [], spans)
    for s in slides:
        if s.get("sections"):
            s["sections"] = _split_pip(s.get("sections") or [], spans)
    return compiled


_BOOKEND_BG: dict = {}


def bookend_cover_color(spec: Optional[dict]) -> str:
    """The average colour (#rrggbb) of the first frame an intro or end clip
    shows: the page lies under the clip in that colour while it plays, so
    the clip fades in over its own first frame. (Over the page's bare white
    sheet a dark end clip flashed white; over black a white intro dipped to
    black.) '' when it cannot be read."""
    path = (spec or {}).get("file") or ""
    try:
        st = Path(path).stat() if path else None
    except OSError:
        st = None
    if not st:
        return ""
    start = float((spec or {}).get("start") or 0)
    key = (path, st.st_mtime, st.st_size, round(start, 3))
    if key not in _BOOKEND_BG:
        color = ""
        try:
            raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{start:.3f}", "-i", path, "-frames:v", "1",
                                  "-vf", "scale=16:9:flags=area", "-f", "rawvideo", "-pix_fmt", "rgb24", "-"],
                                 capture_output=True, timeout=60).stdout
            px = len(raw) // 3
            if px:
                color = "#" + "".join(f"{round(sum(raw[c::3]) / px):02x}" for c in range(3))
        except (OSError, subprocess.SubprocessError):
            color = ""
        _BOOKEND_BG[key] = color
    return _BOOKEND_BG[key]


def _page_bookends(compiled: dict, urls: Optional[dict], mode: str) -> dict:
    clock = compiled.get("clock") or {}
    slides = compiled.get("slides") or []
    urls = urls or {}
    bgs = compiled.get("bookend_bg") or {}

    def pack(key, sid):
        window = clock.get(key)
        if not window:
            return None
        slide = next((s for s in slides if s.get("id") == sid), {}) or {}
        nxt = None
        for i, s in enumerate(slides):
            if s.get("id") == sid and i + 1 < len(slides):
                nxt = slides[i + 1]
        exit_fx = nxt if nxt and nxt.get("fx_from") == sid else {}
        return {"t0": window["wall0"], "t1": window["wall1"], "bg": bgs.get(key) or "#000000",
                **({"fade": dict(clock["end_fade"])} if key == "end" and clock.get("end_fade") else {}),
                "src": (urls.get(key) or "") if mode == "preview" else "",
                "audio": (urls.get(key + "_audio") or "clip"),
                "enter": {"style": slide.get("fx") or "", "dur": slide.get("fx_dur") or 0, "amp": slide.get("fx_amp") or 1},
                "exit": {"style": (exit_fx or {}).get("fx") or "", "dur": (exit_fx or {}).get("fx_dur") or 0,
                         "amp": (exit_fx or {}).get("fx_amp") or 1}}

    intro, end = pack("intro", INTRO_ID), pack("end", END_ID)
    cred = pack("credibility", _cred.CREDIBILITY_ID) if urls.get("credibility") else None
    return {k: v for k, v in (("credibility", cred), ("intro", intro), ("end", end)) if v}


def _kalam_face() -> str:
    """Kalam Bold (OFL, Indian Type Foundry) as a data-URI face for board lettering."""
    raw = (ASSET_DIR / "fonts" / "Kalam-Bold.ttf").read_bytes()
    b64 = base64.b64encode(raw).decode("ascii")
    return ("@font-face{font-family:Kalam;font-weight:700;font-display:block;"
            f"src:url(data:font/ttf;base64,{b64}) format('truetype');}}")


def page_html(compiled: dict, *, mode: str = "preview", title: str = "Explainer",
              host: Optional[dict] = None, clips: Optional[list] = None,
              media_origin: str = "", visual: Optional[dict] = None,
              demos: Optional[list] = None, articles: Optional[list] = None,
              emphasis: Optional[dict] = None, bookends: Optional[dict] = None,
              film_look: Optional[str] = None, words: Optional[list] = None,
              photos: Optional[dict] = None, scenes3d: Optional[list] = None,
              props3d: Optional[list] = None, capture: Optional[dict] = None,
              free: Optional[dict] = None, broll_src: Optional[dict] = None,
              no_clip=None, sims: Optional[dict] = None, cutouts: Optional[dict] = None,
              punch: Optional[list] = None, countdown: Optional[list] = None, toon_src: Optional[Callable] = None,
              toon_clips: Optional[dict] = None, toon_under: bool = False,
              slide_reads: Optional[list] = None, post_tags: Optional[list] = None) -> str:
    """A self-contained page: design CSS, the compiled slides, the runtime.
    The runtime exposes __seek(t), __check() and __ready for the renderer;
    in preview mode it answers postMessage seeks from the dialog. With a
    presenter (`host`: focus, and in preview the proxy video's URL) the
    presenter areas are see-through; the preview plays the proxy under them.
    A corner window the user put on a laptop or a computer screen carries
    that device as a local image. Where `host["missing"]` says no clip is
    made yet, the page draws a placeholder there instead. Assigned YouTube
    clips (`clips`) play in preview as each slide's picture (in a half, full
    screen, or on a corner device's screen); the renderer lays the same
    files on with ffmpeg, holding the last frame when the clip is shorter.
    `visual` picks classic or cinematic. Both keep the wave background.
    Cinematic adds the object entrance. The slide HTML is not changed.
    `film_look` defaults to waves. A board look keeps the same markup and
    draws over it. `words` are the narration timings the handwriting follows.
    `articles` and `emphasis` are overlays: a screenshot over the waves, and
    marker strokes under words that are already on the slide. In a 3D look,
    `scenes3d` (explainer_scenes3d.payload) are the scenes built as 3D
    dioramas; one that overlaps a presenter or clip stretch stays flat."""
    css = (ASSET_DIR / "design.css").read_text(encoding="utf-8")
    js = (ASSET_DIR / "runtime.js").read_text(encoding="utf-8")
    # ✂️ Cut-out boards (explainer_edit.page_parts, carried with the cut-outs): the paper, the people pointed at.
    cutouts = dict(cutouts or {})
    edit_cfg = cutouts.pop("@edit", None) or {}
    editjs = (ASSET_DIR / "edit.js").read_text(encoding="utf-8") if edit_cfg else ""
    # 🖥️ Simulated demos (explainer_appdemo.page_parts): a drawn app window plays on the slide.
    # A demo that fills the frame hides the slide under it (no 3D scene, free scene, illustrated demo
    # window or "Demo video" frame there either). A demo on a tweet or post is an inset (`inset`): the
    # post stays the picture, so that slide's scene, clip and emphasis are kept.
    sim_list = [r for r in ((sims or {}).get("sims") or []) if r.get("id")]
    cover_ids = {r["id"] for r in sim_list if not r.get("inset")}
    if cover_ids:
        scenes3d = [sc for sc in scenes3d or [] if sc.get("id") not in cover_ids]
        if free:
            free = {**free, "free": [({**f, "slides": [s for s in f["slides"] if s not in cover_ids]} if f.get("slides") else f)
                                     for f in free.get("free") or [] if f.get("id") not in cover_ids]}
        demos = [d for d in demos or [] if d.get("slide") not in cover_ids]
        no_clip = set(no_clip or ()) | cover_ids
        if emphasis:
            emphasis = {**emphasis, "marks": [m for m in emphasis.get("marks") or [] if m.get("slide") not in cover_ids]}
    # (the old-film grain's own script, on a page where a slide has grain)
    grainjs = (ASSET_DIR / "grain.js").read_text(encoding="utf-8") if compiled.get("grain") else ""
    fxjs = (ASSET_DIR / "transitions.js").read_text(encoding="utf-8")
    boardjs = (ASSET_DIR / "board.js").read_text(encoding="utf-8")
    surface = compiled.get("surface") or "navy"
    slide_surfaces = slide_surfaces_of({"slide_surfaces": compiled.get("slide_surfaces") or {}})
    # The texture script also runs for a navy video when one scene wears another surface (or a navy scene on a
    # textured video): it switches the page's class while that scene is showing.
    needs_surface = surface != "navy" or any(v != "navy" for v in slide_surfaces.values())
    surfacejs = (ASSET_DIR / "surface.js").read_text(encoding="utf-8") if needs_surface else ""
    # ✂️ An article shown as excerpt strips, or a post on black (excerpts.js), on a page that has one.
    excerptjs = (ASSET_DIR / "excerpts.js").read_text(encoding="utf-8") if any(a.get("style") for a in articles or []) else ""
    host_on = bool(host) and compiled.get("host_on")
    video = (host or {}).get("video") if host_on and mode == "preview" else None
    windows = framed_windows(compiled.get("host_windows") or []) if host_on else []
    clip_cfg = []
    for c in (clips or []):
        row = {k: c.get(k) for k in ("id", "cid", "follow", "slide", "src", "audio", "seconds", "t0", "t1", "lead", "trail",
                                     "label", "place", "pane", "fill", "fit", "bg", "radius", "end_fade", "frame", "tilt")}
        # Zoom off (and a clip saved before zoom existed) stays 1 with a center
        # focus, so the preview matches the render and an old page stays put.
        row["zoom"] = clip_zoom_level(c)
        row["focus"] = list(clip_focus(c))
        row["w"] = int(c.get("w") or c.get("width") or 0)
        row["h"] = int(c.get("h") or c.get("height") or 0)
        clip_cfg.append(row)
    style = visual_style_key((visual or {}).get("style"))
    visual_cfg = page_visual(style, compiled.get("slides"))
    look = film_look_key(film_look if film_look is not None else (visual or {}).get("look"))
    film_cfg = film_payload(compiled, words or [], look, emphasis=emphasis)
    stage = look in THREE_LOOKS and film_cfg.get("mode") == "stage"
    # 🎦 The slides whose part is on the movie screen, with their times: the page draws the theatre there.
    cinema_spots = (compiled.get("spots") or {}).get("cinema") or {}
    cinema = [{"id": m.get("id"), "t0": round(float(m.get("t0") or 0), 3), "t1": round(float(m.get("t1") or 0), 3),
               "box": list(cinema_spots[m.get("id")]["box"]), "kind": cinema_spots[m.get("id")].get("kind") or "square"}
              for m in compiled.get("slides") or [] if m.get("id") in cinema_spots]
    cinema_ids = {c["id"] for c in cinema}
    built3d = []
    if stage:
        # A 3D scene made from its clip's words stays 3D while its clip plays (in a small window).
        voiced3d = {m.get("id") for m in compiled.get("slides") or [] if m.get("voice") == "clip"} & \
            {sc.get("id") for sc in scenes3d or []}
        more = []
        for s in compiled.get("slides") or []:
            # A demo is filmed straight on. An angled board would hide the
            # window's type and cover the first moments with the camera move.
            if enters_demo_clip(s):
                try:
                    more.append([float(s.get("t0") or 0), float(s.get("t1") or 0)])
                except (TypeError, ValueError):
                    pass
        film_cfg["flat"] = stage_flat(compiled, [c for c in clip_cfg if c.get("slide") not in voiced3d],
                                      windows, more)
        # A 3D scene stays 3D with a presenter, a clip, a picture or an article on its slide
        # (user, 2026-12-03): it plays in its box (arrangement's boxes3d) and they sit in their
        # spots around or over it. Only a video that fills the frame (the intro, the end clip,
        # a video slide, a demo, a clip set to full screen) keeps the slide flat there.
        full_clip = {c.get("slide") for c in clip_cfg if c.get("slide") and c.get("slide") not in voiced3d
                     and (c.get("place") == "full" or (c.get("pane") or [0, 0, 0, 0])[2] >= STAGE_W * 0.66)}
        videos = [m for m in compiled.get("slides") or []
                  if m.get("kind") in ("intro", "end", "video", "demo") or str(m.get("demo") or "").strip()
                  or m.get("id") in full_clip]
        spans = [[float(m.get("t0") or 0), float(m.get("t1") or 0)] for m in videos]
        built3d = stage_scenes(scenes3d or [], stage_flat({"slides": []}, None, None, more + spans))
        boxes3d = ((compiled.get("spots") or {}).get("boxes3d") or {})
        built3d = [{**sc, "box": boxes3d[sc["id"]]} if boxes3d.get(sc.get("id")) else sc for sc in built3d
                   if sc.get("id") not in cinema_ids]
        taken3d = ((compiled.get("spots") or {}).get("taken") or {})
        built3d = [{**sc, "taken": taken3d[sc["id"]]} if taken3d.get(sc.get("id")) and sc.get("overlays") else sc
                   for sc in built3d]
        film_cfg["flat"] = spans_minus(film_cfg["flat"], [[sc["t0"], sc["t1"]] for sc in built3d])
        if look == "model-world":
            # Model world is not a tabletop (user, 2026-12-03: it "looks almost exactly like the
            # tabletop fly through"): no slides lying in a world; a slide fills the frame and the
            # 3D scenes are whole worlds the camera flies into.
            whole = [[float(compiled.get("start") or 0.0), float(compiled.get("end") or compiled.get("duration") or 0.0)]]
            film_cfg["flat"] = spans_minus(whole, [[sc["t0"], sc["t1"]] for sc in built3d])
        if articles:
            # An article on a 3D scene's slide: a sheet standing in the scene (Model world), or flat
            # in its spot in front of the 3D picture; never on the slide board, which is away then.
            import explainer_scenes3d as _s3d
            built3d, articles = _s3d.stand_articles(built3d, articles, look == "model-world")
        film_cfg["scenes"] = built3d
        film_cfg["props"] = list(props3d or [])
        # Meshy models these scenes stand (explainer_models3d), each carried once.
        try:
            import explainer_models3d as _m3d
            meshes = _m3d.page_meshes(built3d)
        except Exception:  # noqa: BLE001 - the part models (or a crate) stand in
            meshes = {}
        if any(c.get("kind") != "living" for c in cinema):
            # The movie screen's watchers: the channel's own six Meshy people, when they are made
            # (explainer_models3d.AUDIENCE); without them the page builds people from simple shapes.
            try:
                watchers = _m3d.audience()
                packed = _m3d.audience_meshes()
                watchers = [a for a in watchers if a["mesh"] in packed]
                if watchers:
                    meshes = {**meshes, **packed}
                    film_cfg["audience"] = watchers
            except Exception:  # noqa: BLE001 - the page's own people stand in
                pass
        if any(c.get("kind") == "living" for c in cinema):
            # The living room's furniture: the channel's own Meshy pieces, when they are made
            # (explainer_models3d.FURNITURE); without one the page builds that piece from shapes.
            try:
                pieces = _m3d.furniture()
                packed = _m3d.furniture_meshes()
                pieces = [f for f in pieces if f["mesh"] in packed]
                if pieces:
                    meshes = {**meshes, **packed}
                    film_cfg["furniture"] = pieces
            except Exception:  # noqa: BLE001 - the page's own furniture stands in
                pass
        if meshes:
            film_cfg["meshes"] = meshes
    # Into or out of a 3D scene the camera flight is the transition: no automatic slide effect there.
    in3d = {sc["id"] for sc in built3d}
    # 🎬 Free 3D scenes (explainer_freescene.page_parts): each is its own set, so the video cuts to it like to a
    # 3D scene (no automatic slide effect into or out of it), and its slide's flat drawing stays hidden.
    free_list = [f for f in ((free or {}).get("free") or []) if f.get("id") and f["id"] not in in3d]
    # (the hook's film plays over several slides: all of them are its own, and nothing cuts in between them)
    free_ids = [s for f in free_list for s in (f.get("slides") or [f["id"]])]
    in3d = in3d | set(free_ids)
    film_in = {f["slides"][i] for f in free_list if f.get("slides") for i in range(1, len(f["slides"]))}
    order = [s.get("id") for s in compiled.get("slides") or []]
    near3d = in3d | {order[i + 1] for i in range(len(order) - 1) if order[i] in in3d}
    # Between a 3D scene and a video there is no flight: the camera cannot fly out of, or into, a clip that
    # fills the frame (a video slide, the intro, the end clip, a demo, a part on the movie screen or the TV).
    # That change was a hard cut although the editor showed its transition (user, 2026-12-04: "the transition
    # does not appear to work right before the Intro video", "also not working right after the first video
    # scene", of a chip that read AUTO Pixel). Its automatic effect plays: fx_keep names those slides.
    video_ids = {m.get("id") for m in compiled.get("slides") or []
                 if m.get("kind") in ("intro", "end", "video", "demo") or str(m.get("demo") or "").strip()} | cinema_ids
    fx_keep = {order[i] for i in range(1, len(order))
               if (order[i] in video_ids and order[i - 1] in in3d) or (order[i] in in3d and order[i - 1] in video_ids)}
    # A transition the user picked for that change, or a chapter's, still plays.
    fx_list = [f for f in page_fx(compiled.get("slides") or [], look)
               if f.get("id") not in film_in and (f.get("id") not in near3d or f.get("manual") or f.get("chapter") or f.get("id") in fx_keep)]
    # (a 3D look leaves automatic effects out of that list: the ones kept beside a video are put back)
    listed = {f.get("id") for f in fx_list}
    fx_keep = {sid for sid in fx_keep if any(m.get("id") == sid and m.get("fx") for m in compiled.get("slides") or [])}
    for m in compiled.get("slides") or []:
        if m.get("id") in fx_keep and m.get("id") not in listed:
            fx_list.append({"id": m.get("id"), "t": m.get("t0"), "dur": m.get("fx_dur"), "style": m.get("fx"),
                            "amp": m.get("fx_amp") or 1, "why": m.get("fx_reason") or "", "manual": False,
                            "chapter": bool(m.get("fx_chapter"))})
    fx_list.sort(key=lambda f: float(f.get("t") or 0))
    if in3d and emphasis:
        # A 3D scene hides its slide's words, so there is nothing to underline on it.
        emphasis = {**emphasis, "marks": [m for m in emphasis.get("marks") or [] if m.get("slide") not in in3d]}
    mockups = _page_mockups(compiled, clips, capture, no_clip)
    covered = {m.get("slide") for m in mockups}
    if demos and covered:
        demos = [d for d in demos if d.get("slide") not in covered]
    import explainer_toondraw as _draw
    toon_imgs = _draw.payload(compiled, toon_src)
    cfg = json.dumps({"duration": compiled["duration"], "fps": FPS, "mode": mode,
                      "moves": (compiled.get("transition_mode") or TRANSITION_DEFAULT) != "off",
                      "start": compiled.get("start", 0.0), "end": compiled.get("end", compiled["duration"]),
                      "sections": compiled.get("sections") or [],
                      "clips": clip_cfg, "clip_panes": clip_panes(),
                      "spots": compiled.get("spots") or {},
                      "clip_sound_fade": [CLIP_SOUND_FADE_IN, CLIP_SOUND_FADE_OUT],
                      "clip_enter": [CLIP_ENTER, CLIP_ENTER_RISE, CLIP_ENTER_BLUR],
                      # 🧑‍🎨 What the page needs to draw a cartoon person (only when a scene has one).
                      "toons": _toon_cfg(compiled.get("html") or ""),
                      # (a picture on the corner laptop or computer: the same device graphics)
                      "pic_devices": _frame_payloads([{"frame": p.get("device")} for p in
                                                      (compiled.get("spots") or {}).get("pictures") or [] if p.get("device")]),
                      "clip_devices": _frame_payloads([{"frame": c.get("place")} for c in clip_cfg
                                                       if c.get("place") in PIP_DEVICES]),
                      "visual": visual_cfg, "film": film_cfg, "photos": photos or {},
                      # What slides sit on: one-colour logos are inked to show on it (runtime inkLogos).
                      "surface": surface_color(look, film_cfg),
                      "articles": articles or [], "emphasis": emphasis or {"marks": []},
                      "demos": demos or [],
                      "cinema": cinema,
                      "fx_keep": sorted(fx_keep),
                      # (a render with hidden scenes: each hidden stretch, so the slide before it stays under the
                      # effect of the scene after it)
                      "joins": [[round(float(a), 3), round(float(b), 3)] for a, b in compiled.get("joins") or []],
                      # 🎬 the free 3D scenes that play: [{id, t0, t1, box?}] (the runtime draws them with XVFree)
                      "free": free_list,
                      "sims": sim_list,
                      # ✂️ quote slides whose speaker is cut out of their photo (explainer_cutout.payloads)
                      "cutouts": cutouts or {},
                      # ✂️ cut-out boards: {"paper": "dark" | "light", "pointers": {slide: {back, person, w, h, head}}}
                      "edit": edit_cfg,
                      # ⚡ punchy spoken sentences the page may show in big words (explainer_punchline.payload)
                      "punch_lines": [q for q in (punch or []) if q.get("slide") not in cover_ids and q.get("slide") not in (cutouts or {})
                                      and q.get("slide") not in {s.get("slide") for s in compiled.get("toon_shots") or []}],   # (a drawn cartoon letters its own words)
                      "punch_limits": __import__("explainer_punchline").limits(compiled),
                      # 🔢 a countdown's numbers, each large over the whole scene as it is said (explainer_countdown.payload)
                      "countdown": [c for c in (countdown or []) if c.get("slide") not in cover_ids],
                      # 💬 quotes read out on flat scenes added later: [{id, t0, t1, reads}] (explainer_scenes3d.flat_reads)
                      "slide_reads": slide_reads or [],
                      # 🏷️ the post a commentary scene is about, in its corner (explainer_postshots.post_tags)
                      "post_tags": post_tags or [],
                      "grain": compiled.get("grain") or [],
                      # 🖍️ drawn cartoon: {shot key: where its drawing loads from} (explainer_toondraw.payload)
                      "toon_imgs": toon_imgs, "toon_clips": toon_clips or {}, "toon_under": bool(toon_under and toon_clips),
                      "sfx_off": compiled.get("sfx_off") or [],
                      "fx_sfx": compiled.get("fx_sfx") or None,      # 🔉 transition sounds: {style: sound kind}
                      # 🎥 b-roll backgrounds: the video under these slides (src: the file, in the preview)
                      "broll": [{"slide": r["slide"], "t0": r["t0"], "t1": r["t1"], "seconds": r["seconds"],
                                 "src": (broll_src or {}).get(r["slide"]) or ""} for r in compiled.get("broll") or []],
                      # 🪟 glass panels: cards, chips and labels are see-through and frosted (off: solid, as before)
                      "glass": compiled.get("glass", True) is not False and (compiled.get("surface") or "navy") == "navy",
                      # (the cards and boards of a 3D scene lie over the 3D picture, never on the board: the same
                      # setting, whatever the surface; user, 2026-12-27: "text boxes on 3D scenes should be glassier")
                      "glass3d": compiled.get("glass", True) is not False,
                      # 🧱 the 2D surface the slides and 2D scenes sit on (surface.js; navy = none).
                      # slide_surfaces: scenes that do not follow it ({id: surface}).
                      "surface": compiled.get("surface") or "navy",
                      "slide_surfaces": slide_surfaces,
                      # the section label, top left (off: the page never shows it)
                      "hud_label": compiled.get("hud_label", True) is not False,
                      # (the channel card on the subscribe slide shows the channel's photo; the runtime lays it in)
                      **({"channel_photo": channel_photo_uri()} if 'class="sub-av"' in (compiled.get("html") or "")
                         and channel_photo_uri() else {}),
                      "mockups": mockups,
                      "bookends": _page_bookends(compiled, bookends, mode),
                      # Where the narration waits (the intro, video slides): the
                      # presenter's footage keeps the narration's time.
                      "gaps": [{k: g.get(k) for k in ("wall0", "wall1", "dur", "run")}
                               for g in (compiled.get("clock") or {}).get("gaps") or []],
                      "host_exit": HOST_EXIT_TAIL, "host_fade_out": HOST_FADE_OUT,
                      "fx": fx_list,
                      "host": {"on": True, "layouts": HOST_LAYOUTS, "focus": float(host.get("focus", HOST_FOCUS)),
                               "top": list(HOST_TOP_LAYOUTS), "focus_layouts": list(HOST_FOCUS_LAYOUTS),
                               "video": video, "sections": compiled.get("host_sections") or [],
                               "fade": HOST_SECTION_FADE, "windows": windows, "punch": host.get("punch") or {},
                               # 🪄 Slides whose painted caption goes behind the presenter: {slide: {src, n0}}.
                               "behind": host.get("behind") or {},
                               "frames": _frame_payloads(windows), "missing": host.get("missing") or [],
                               # A new slide's presenter spot with no clip yet: the stand-in alone shows there.
                               "waits": host.get("waits") or [],
                               # New slides' presenter clips (the preview plays them; the render composites them).
                               "inserts": [{"id": x["id"], "t0": x["t0"], "t1": x["t1"], "at": x["at"],
                                            "src": (host.get("insert_videos") or {}).get(x["id"], "")}
                                           for x in compiled.get("insert_hosts") or []] if mode == "preview" else []}
                      if host_on else {"on": False}}).replace("</", "<\\/")
    media = bool(video) or bool(broll_src) or any(c.get("src") for c in (toon_clips or {}).values()) or any(c.get("src") for c in clip_cfg) or any(
        (bookends or {}).get(k) for k in ("intro", "end"))
    origin = media_origin if str(media_origin).startswith(("http://", "https://")) else ""
    csp = ("default-src 'none'; img-src data:" + ((" 'self'" + (f" {origin}" if origin else "")) if toon_imgs and toon_src else
                                                (" file:" if toon_imgs else "")) + "; style-src 'unsafe-inline'; "
           "script-src 'unsafe-inline'; font-src data:"
           + (("; media-src 'self'" + (f" {origin}" if origin else "")) if media else ""))
    # A board look on a real video: the slides stay, in the board's colours
    # and lettering (see explainer_styles.skin_markup). The demo board has no
    # slides of its own to show, so it still draws everything itself.
    skin = look in BOARD_LOOKS and film_cfg.get("mode") == "skin"
    cls = (f"mode-{mode}" + (" host-on" if host_on else "") + (" under-on" if compiled.get("broll") or (toon_under and toon_clips) else "")
           + (" film-board" if look != "waves" else "")
           + (" board-light" if edit_cfg.get("paper") == "light" else "")
           + (f" surf surf-{surface}" if surface != "navy" else "")
           + (f" film-skin look-{look}" if skin else "") + (f" film-stage look-{look}" if stage else ""))
    drawjs = boardjs
    slides_html = compiled["html"]
    # 🚗 a car in a video about Tesla is a Tesla (explainer_scenes.tesla_car): by what the narration says
    from explainer_scenes import tesla_kind as _tesla_kind
    sprite = scene_sprite(style, _tesla_kind(" ".join(str(w.get("text") or "") for w in (words or []))))
    extra = ""
    if look != "waves" or edit_cfg:
        css = css + _kalam_face()
    if skin:
        css = skin_markup(css, look) + skin_css(look)
        slides_html = skin_markup(slides_html, look)
        sprite = skin_markup(sprite, look)
        extra = CHALK_FILTER_SVG if look == "chalkboard" else ""
    if stage and film_cfg.get("paper"):
        css = skin_markup(css, film_cfg["paper"])
        slides_html = skin_markup(slides_html, film_cfg["paper"])
        sprite = skin_markup(sprite, film_cfg["paper"])
    if stage:
        css = css + stage_css(look) + stage_scene_css([sc["id"] for sc in built3d])
    slides_html = stamp_slide_surfaces(slides_html, slide_surfaces)
    slides_block = f"<div id=\"slides\">{slides_html}</div>"
    if stage:
        slides_block = f"<div id=\"surface\">{slides_block}</div>"
    if look in THREE_LOOKS:
        drawjs = ((ASSET_DIR / "three.min.js").read_text(encoding="utf-8") + "\n"
                  + (ASSET_DIR / "scene3d.js").read_text(encoding="utf-8"))
    if sim_list:
        css = css + ((sims or {}).get("css") or "")
    freejs = ""
    if free_list:
        import explainer_freescene as _free
        css = css + _free.hide_css(free_ids)
        # (a look without a 3D world has no three.js in the page yet: the free scenes bring it)
        freejs = ("" if look in THREE_LOOKS else f"<script>{(free or {}).get('three') or ''}</script>") + ((free or {}).get("scripts") or "")
    return (f"<!doctype html><html class=\"{cls}\"><head><meta charset=\"utf-8\">"
            f"<meta http-equiv=\"Content-Security-Policy\" content=\"{csp}\">"
            f"<title>{_html.escape(title)}</title><style>{css}</style></head>"
            f"<body class=\"{cls}\">{extra}<div id=\"viewport\"><div id=\"stage\">"
            "<canvas id=\"bg\" width=\"1920\" height=\"1080\"></canvas>"
            f"{sprite}"
            f"{slides_block}"
            "<div id=\"hud\"><div id=\"progress-track\"></div><div id=\"progress\"></div>"
            "<div id=\"hud-left\"></div><div id=\"hud-right\"></div></div>"
            "<canvas id=\"fx\" width=\"1920\" height=\"1080\"></canvas>"
            "</div></div>"
            f"<script>window.__EXPLAINER = {cfg};</script><script>{drawjs}</script>"
            + freejs
            + ((sims or {}).get("scripts") or "" if sim_list else "")
            + (f"<script>{grainjs}</script>" if grainjs else "")
            + (f"<script>{excerptjs}</script>" if excerptjs else "")
            + (f"<script>{editjs}</script>" if editjs else "")
            + (f"<script>{surfacejs}</script>" if surfacejs else "")
            + f"<script>{fxjs}</script><script>{js}</script></body></html>")


# ---------------------------------------------------------------------------
# Claude
# ---------------------------------------------------------------------------

def claude_call(client, blocks: list, *, max_tokens: int, schema: Optional[dict] = None,
                progress: Optional[Callable[[str], None]] = None,
                cancel: Optional[threading.Event] = None,
                on_start: Optional[Callable[[], None]] = None, model: str = "") -> dict:
    """One streamed Claude turn (model_now(), or `model`) at high effort with adaptive thinking.
    Returns {"text", "usage", "stop_reason"}; raises on a refusal or cancel."""
    import anthropic
    output_config: dict = {"effort": EFFORT}
    if schema:
        output_config["format"] = {"type": "json_schema", "schema": schema}
    base = dict(model=model or model_now(), max_tokens=max_tokens,
                system=[{"type": "text", "text": SYSTEM_PROMPT, "cache_control": {"type": "ephemeral"}}],
                messages=[{"role": "user", "content": blocks}],
                thinking={"type": "adaptive"}, output_config=output_config)
    extra = dict(betas=[FALLBACK_BETA], extra_body={"fallbacks": "default"})
    waits = list(CLAUDE_RETRY_WAITS)
    while True:
        try:
            return _claude_stream(client, {**base, **extra}, progress, cancel, on_start)
        except anthropic.BadRequestError as e:
            if extra and "fallback" in str(e).lower():
                extra = {}
                continue
            raise
        except (anthropic.RateLimitError, anthropic.InternalServerError, anthropic.APIConnectionError) as e:
            # Rate limits, overload (529) and dropped streams: wait and run the call again.
            if not waits or (cancel is not None and cancel.is_set()):
                raise
            wait = waits.pop(0)
            if progress:
                progress(f"__retry__ {type(e).__name__}; retrying in {wait}s")
            if cancel is not None and cancel.wait(wait):
                raise Cancelled()


def _claude_stream(client, kwargs: dict, progress, cancel, on_start) -> dict:
    parts, last = [], 0.0
    with client.beta.messages.stream(**kwargs) as stream:
        for event in stream:
            if cancel is not None and cancel.is_set():
                raise Cancelled()
            kind = getattr(event, "type", "")
            if kind == "message_start":
                # The prompt is read (and cached) by now; thinking comes next.
                if on_start:
                    on_start()
            elif kind == "content_block_delta" and getattr(event.delta, "type", "") == "text_delta":
                parts.append(event.delta.text)
                now = time.time()
                if progress and now - last > 1.5:
                    last = now
                    progress("".join(parts))
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        det = getattr(msg, "stop_details", None)
        raise RuntimeError("Claude declined this request" + (f": {getattr(det, 'explanation', '')}" if det else ""))
    if msg.stop_reason == "schema_enforcement_failed":          # (Opus 5.6: the answer did not take the asked form)
        raise RuntimeError("Claude's answer did not come back in the form the app needs. Try again.")
    text = "".join(getattr(b, "text", "") for b in msg.content if getattr(b, "type", "") == "text")
    u = msg.usage
    usage = {k: int(getattr(u, k, 0) or 0) for k in ("input_tokens", "output_tokens",
                                                       "cache_creation_input_tokens", "cache_read_input_tokens")}
    return {"text": text, "usage": usage, "stop_reason": msg.stop_reason}


def _toon_cfg(html: str):
    """The cartoon kit's table for the page, or None when no scene has a cartoon person."""
    if "data-toon=" not in (html or ""):
        return None
    import explainer_toons as _toons
    return json.loads(_toons.config())


def _icon_rows() -> str:
    """The flat glass icons a 2D scene can place, on one line."""
    import explainer_icons2d as _ico
    return ", ".join(_ico.names())


def _context_blocks(project: "Project", timeline: Timeline) -> list:
    """Script + timed transcript + logo files (+ the presenter still): the
    cached prefix of every call."""
    logos = project.data.get("logos") or {}
    rows = [f"- {k}: {v.get('name')} ({v.get('kind', 'icon')}, aspect {v.get('aspect', 1)}:1)"
            for k, v in sorted(logos.items()) if v.get("path")]
    text = (
        "SCRIPT (as written, production notes included)\n<script>\n" + project.read("script.txt") + "\n</script>\n\n"
        f"TIMED TRANSCRIPT (what the narration says; [seconds] at each sentence start; total {fmt_secs(timeline.duration)})\n"
        "<transcript>\n" + timeline.transcript() + "\n</transcript>\n\n"
        "LOGO FILES THE USER HAS (data-logo key: brand, shape)\n" + ("\n".join(rows) or "- none yet") + "\n\n"
        "2D ICONS THE APP DRAWS (data-ico name, copied exactly)\n" + _icon_rows() + "\n")
    if project.data.get("cartoon_all"):        # 🎭 the whole video is a cartoon: the cast and the dialog rule (explainer_toons)
        import explainer_toons as _toons
        import explainer_toondraw as _tdraw
        text += _toons.whole_video_rule(project.read("script.txt"), project.data.get("cartoon_cast"),
                                        drawn=bool(project.data.get("cartoon_draw")),
                                        places=project.data.get("toon_places"),
                                        real=[c for c in _tdraw.cast_of(project) if c.get("real")])
    import explainer_mix as _mix
    if _mix.is_on(project.data):               # 🎛 a mixed video: the app deals each slide its style
        text += _mix.RULE
    if not project.data.get("cartoon_all"):    # 🎨 2D scenes are drawn illustrations: the rule and the cast's names
        import explainer_toons as _toons2
        import explainer_toondraw as _tdraw2
        text += ("" if _mix.is_on(project.data) else _mix.DRAWN_2D_RULE) + _toons2.real_block(_tdraw2.cast_of(project)) + "\n"
    blocks = []
    host = project.presenter()
    still = project.dir / "host" / "still.jpg"
    if host and not host.get("parts"):
        text += ("\nPRESENTER VIDEO\nThe user's HeyGen presenter (an avatar talking to camera, 16:9, lip-synced to this "
                 "narration) is made after this storyboard, only for the stretches that show it"
                 + (" (the still above is the avatar)" if still.is_file() else "") + ". Mark the slides that show "
                 "the presenter with data-host, following the Presenter rules.\n")
    elif host:
        text += ("\nPRESENTER VIDEO\nThe user's HeyGen presenter, lip-synced to this narration, is available for the "
                 "whole video as 16:9 footage (the still above is a frame of it). Mark the slides that show the "
                 "presenter with data-host, following the Presenter rules.\n")
    if host and still.is_file():
        blocks.append({"type": "text", "text": "Presenter footage, one frame:" if host.get("parts") else
                       "The presenter avatar:"})
        blocks.append({"type": "image", "source": {"type": "base64", "media_type": "image/jpeg",
                                                   "data": base64.b64encode(still.read_bytes()).decode("ascii")}})
    blocks.append({"type": "text", "text": text, "cache_control": {"type": "ephemeral"}})
    return blocks


def _plan_block(project: "Project", extra: str = "") -> dict:
    notes = project.data.get("notes") or []
    answers = project.data.get("answers") or {}
    text = "THE PLAN (JSON)\n" + json.dumps(project.plan(), ensure_ascii=False, indent=1) + "\n"
    if notes:
        text += "\nUSER NOTES FOR THE WHOLE VIDEO (apply everywhere)\n" + "\n".join(f"- {n}" for n in notes) + "\n"
    if any(v.strip() for v in answers.values()):
        text += "\nUSER ANSWERS TO YOUR QUESTIONS\n" + "\n".join(f"- {q}: {a}" for q, a in answers.items() if a.strip()) + "\n"
    if extra:
        text += "\n" + extra
    return {"type": "text", "text": text, "cache_control": {"type": "ephemeral"}}


def host_share_key(share: Optional[str] = None, saved: Optional[str] = None) -> str:
    """Which avatar_share key to plan with.

    An explicit choice wins, then a share already saved on the project, then
    "default" (about 5% of runtime). An unknown value is not a choice.
    Values are default, 10, 15, 20, and so on. Older keys (brief, little, some,
    lots, mine) still resolve.
    """
    return _avatar_rules().avatar_share_key(share, saved)


def host_share_pct(share: Optional[str] = None, saved: Optional[str] = None) -> int:
    """Target presenter screen time, as a percent of runtime."""
    return _avatar_rules().avatar_share_pct(share, saved)


def _avatar_choice(host: Optional[dict]) -> str:
    """The episode's avatar_share, then the older share key."""
    host = host or {}
    return host.get("avatar_share") or host.get("share") or ""


def enforce_avatar_budget(compiled: dict, share, duration: float, intro_disclosure_seconds: float = 0,
                          keep: Optional[Callable] = None) -> dict:
    """Keep the HeyGen avatar the app plans out of the first 20 seconds and inside the share cap.

    The cap is for what the app plans by itself (a slide Claude gave her). It never takes away what
    the user decided or paid for: `keep(window)` is True for a stretch the user placed as a section, a
    slide whose presenter the user set on its card, and any stretch that already has her footage; those
    stay whole, first 20 seconds included, and their time is counted before the rest is fitted into the
    share (user, 2026-12-11: "make sure the presentation clips nor any other scenes are not impacted";
    2026-12-16, merging PR #38: as written it removed a made clip's stretch from the user's video).
    The user's own sections are never capped. A share of 0 ("only where I put it") still clears the
    first 20 seconds of what the app planned and applies no percent cap. Slides that no longer overlap
    a window lose data-host so the frame is not left open with no footage.
    """
    if not compiled:
        return compiled
    rules = _avatar_rules()
    pct = rules.avatar_share_pct(share)
    held, free = [], []
    for w in compiled.get("host_windows") or []:
        (held if keep is not None and isinstance(w, dict) and keep(w) else free).append(w)
    try:
        dur = max(0.0, float(duration or 0))
    except (TypeError, ValueError):
        dur = 0.0
    used = sum(float(w.get("t1") or 0) - float(w.get("t0") or 0) for w in held)
    if pct > 0 and dur > 0:
        left = dur * pct / 100.0 - used
        free = rules.cap_avatar_windows(free, dur, 100.0 * left / dur, intro_disclosure_seconds=intro_disclosure_seconds) \
            if left > 0.4 else []
    else:
        free = rules.cap_avatar_windows(free, dur, pct, intro_disclosure_seconds=intro_disclosure_seconds)
    # The windows keep the order they came in (a window the cap shortened is found by its end and layout).
    order = {(round(float(w.get("t1") or 0), 3), w.get("layout")): i for i, w in enumerate(compiled.get("host_windows") or [])
             if isinstance(w, dict)}
    compiled["host_windows"] = sorted(held + list(free), key=lambda w: order.get((round(float(w.get("t1") or 0), 3), w.get("layout")), 1e9))
    windows = compiled["host_windows"]
    html = compiled.get("html") or ""
    for slide in compiled.get("slides") or []:
        if not slide.get("host"):
            continue
        try:
            t0, t1 = float(slide.get("t0") or 0), float(slide.get("t1") or 0)
        except (TypeError, ValueError):
            continue
        if any(float(w.get("t0") or 0) < t1 - 0.05 and float(w.get("t1") or 0) > t0 + 0.05 for w in windows):
            continue
        slide["host"] = ""
        slide["frame"] = ""
        if slide.get("sections"):
            slide["sections"] = [s for s in slide["sections"] if any(
                float(w.get("t0") or 0) < float(s.get("t1") or 0) - 0.05
                and float(w.get("t1") or 0) > float(s.get("t0") or 0) + 0.05 for w in windows)]
        html = _strip_slide_host(html, str(slide.get("id") or ""))
    compiled["html"] = html
    return compiled


def _strip_slide_host(html: str, sid: str) -> str:
    """Take data-host (and a corner device) off one slide."""
    if not sid:
        return html or ""
    pat = re.compile(r'(<section\b[^>]*\bid="' + re.escape(sid) + r'"[^>]*)>')
    match = pat.search(html or "")
    if not match:
        return html or ""
    tag = re.sub(r'\sdata-host="[^"]*"', "", match.group(1))
    tag = re.sub(r'\sdata-frame="[^"]*"', "", tag)
    return (html or "")[:match.start()] + tag + ">" + (html or "")[match.end():]


def split_layout(key: Optional[str]) -> "tuple[str, str]":
    """A presenter layout choice as (layout, device).

    "pip:laptop" is a corner window inside a laptop, "pip:monitor" one inside
    a computer screen, and plain "pip" the plain corner. The device is "" for
    every other layout and for an unknown device. An unknown layout is ("", "").
    """
    layout, _, device = str(key or "").strip().lower().partition(":")
    if layout not in HOST_LAYOUTS:
        return "", ""
    return layout, (device if layout == "pip" and device in PIP_DEVICES else "")


def layout_key(layout: str, frame: str = "") -> str:
    """The inverse of split_layout: "pip:laptop", "pip", "full", or ""."""
    layout, frame = split_layout(f"{layout or ''}:{frame or ''}")
    return f"{layout}:{frame}" if frame else layout


def host_still_windows(windows: list, clock: Optional[dict]) -> list:
    """Presenter footage past the point where the narration stops for a pause
    (a video slide, the intro): none. The page fades her area out over her
    last word (HOST_FADE_OUT, runtime.js hostGapFade) and keeps it closed
    through the pause, so nothing shows there: not her next words (2026-11-28,
    the footage ran on into them) and not a frozen frame (earlier the same
    day). Kept so host_plan's windows stay the same shape."""
    return []


def framed_windows(windows: list) -> list:
    """Copy presenter windows with a checked "frame": the device picked for
    that corner window, or "" (a plain corner, or not a corner window)."""
    return [{**w, "frame": split_layout(layout_key(w.get("layout"), w.get("frame")))[1]} for w in windows or []]


def _font(size: int, bold: bool = False):
    """Inter when the machine has it, otherwise another installed sans."""
    from PIL import ImageFont
    names = ("Inter-Bold.ttf", "Inter-SemiBold.ttf", "DejaVuSans-Bold.ttf", "LiberationSans-Bold.ttf") if bold \
        else ("Inter-Medium.ttf", "Inter-Regular.ttf", "DejaVuSans.ttf", "LiberationSans-Regular.ttf")
    roots = (Path("/usr/share/fonts/truetype/macos"), Path("/usr/share/fonts/truetype/dejavu"),
             Path("/usr/share/fonts/truetype/liberation"), Path("/usr/share/fonts/truetype/liberation2"))
    for root in roots:
        for name in names:
            p = root / name
            if p.is_file():
                return ImageFont.truetype(str(p), size)
    return ImageFont.load_default()


def _stop_color(stops, t: float) -> tuple:
    """The color at t (0..1) along gradient stops [(at, rgb or rgba), ...]."""
    rgba = lambda c: tuple(c) if len(c) == 4 else (*c, 255)
    t = min(1.0, max(0.0, t))
    if t <= stops[0][0]:
        return rgba(stops[0][1])
    for (a, ca), (b, cb) in zip(stops, stops[1:]):
        if t <= b:
            k = (t - a) / (b - a) if b > a else 1.0
            ca, cb = rgba(ca), rgba(cb)
            return tuple(int(round(ca[i] + (cb[i] - ca[i]) * k)) for i in range(4))
    return rgba(stops[-1][1])


class _Paint:
    """Draws in output pixels on a canvas SS times larger, so edges are smooth
    once it is scaled down. A fill is a color, or a gradient across the
    shape: ("v" or "h", [(at, color), ...]). Rectangles are half-open:
    (x0, y0, x1, y1) covers x0..x1-1, so whole numbers stay on whole pixels."""
    SS = 4

    def __init__(self, w: int, h: int):
        from PIL import Image
        self.w, self.h = w, h
        self.im = Image.new("RGBA", (w * self.SS, h * self.SS), (0, 0, 0, 0))

    def _mask(self, kind, xy, radius=0.0, corners=None, width=1.0, blur=0.0):
        from PIL import Image, ImageDraw, ImageFilter
        S = self.SS
        pts = [(x * S, y * S) for x, y in (xy if kind in ("poly", "line") else ((xy[0], xy[1]), (xy[2], xy[3])))]
        xs, ys = [p[0] for p in pts], [p[1] for p in pts]
        pad = int(blur * S * 3 + width * S) + 2
        x0, y0 = max(0, int(min(xs)) - pad), max(0, int(min(ys)) - pad)
        x1, y1 = min(self.im.width, int(max(xs)) + pad + 1), min(self.im.height, int(max(ys)) + pad + 1)
        if x1 <= x0 or y1 <= y0:
            return None
        mask = Image.new("L", (x1 - x0, y1 - y0), 0)
        d = ImageDraw.Draw(mask)
        local = [(x - x0, y - y0) for x, y in pts]
        if kind == "poly":
            d.polygon(local, fill=255)
        elif kind == "line":
            d.line(local, fill=255, width=max(1, int(round(width * S))))
        elif kind == "ellipse":
            d.ellipse((local[0][0], local[0][1], local[1][0] - 1, local[1][1] - 1), fill=255)
        else:
            d.rounded_rectangle((local[0][0], local[0][1], local[1][0] - 1, local[1][1] - 1),
                                radius=radius * S, fill=255, corners=corners)
        if blur:
            mask = mask.filter(ImageFilter.GaussianBlur(blur * S))
        return mask, x0, y0, (min(xs) - x0, min(ys) - y0, max(xs) - min(xs), max(ys) - min(ys))

    def _fill(self, size, fill, span):
        from PIL import Image
        w, h = size
        if not isinstance(fill[0], str):
            return Image.new("RGBA", (w, h), _stop_color([(0, fill)], 0))
        axis, stops = fill
        ox, oy, sw, sh = span
        n, off, length = (h, oy, sh) if axis == "v" else (w, ox, sw)
        line = Image.new("RGBA", (1, n) if axis == "v" else (n, 1))
        line.putdata([_stop_color(stops, (i + 0.5 - off) / max(1.0, length)) for i in range(n)])
        return line.resize((w, h), Image.NEAREST)

    def shape(self, kind, xy, fill, radius=0.0, corners=None, width=1.0, blur=0.0):
        """kind: rect or ellipse (x0, y0, x1, y1), poly or line ([(x, y), ...])."""
        from PIL import ImageChops
        got = self._mask(kind, xy, radius, corners, width, blur)
        if not got:
            return
        mask, x0, y0, span = got
        layer = self._fill(mask.size, fill, span)
        layer.putalpha(ImageChops.multiply(layer.getchannel("A"), mask))
        self.im.alpha_composite(layer, (x0, y0))

    def erase(self, xy, radius=0.0):
        """Make a rounded rectangle fully see-through."""
        from PIL import ImageChops
        mask, x0, y0, _ = self._mask("rect", xy, radius)
        region = self.im.crop((x0, y0, x0 + mask.width, y0 + mask.height))
        region.putalpha(ImageChops.multiply(region.getchannel("A"), ImageChops.invert(mask)))
        self.im.paste(region, (x0, y0))

    def result(self):
        from PIL import Image
        return self.im.convert("RGBa").resize((self.w, self.h), Image.BOX).convert("RGBA")


def _glass_sheen(im, glass, radius: int):
    """A faint, smooth reflection across the glass, brightest in the top-left
    corner and gone well before the middle, so the presenter's face is never
    fogged. One soft gradient, no bands or streaks."""
    from PIL import Image, ImageChops, ImageDraw
    x, y, w, h = glass
    peak, reach = SHEEN_PEAK, 0.5
    alpha = []
    for j in range(h):
        v = 1.6 * (j + 0.5) / h
        for i in range(w):
            t = min(1.0, ((i + 0.5) / w + v) / 2.6 / reach)
            alpha.append(int(round(peak * (1 - t * t * (3 - 2 * t)))))
    a = Image.new("L", (w, h))
    a.putdata(alpha)
    shape = Image.new("L", (w, h), 0)
    ImageDraw.Draw(shape).rounded_rectangle((0, 0, w - 1, h - 1), radius=radius, fill=255)
    layer = Image.new("RGBA", (w, h), (226, 236, 255, 0))
    layer.putalpha(ImageChops.multiply(a, shape))
    im.alpha_composite(layer, (x, y))
    return im


# Space-gray aluminum, a touch blue so it sits on the navy slides, and black glass.
_AL_HI, _AL_LIT, _AL_MID, _AL_DIM = (184, 192, 206), (116, 123, 137), (84, 90, 103), (52, 56, 66)
_AL_DEEP, _GLASS_TOP, _GLASS_LOW, _KEY = (26, 28, 34), (16, 18, 23), (6, 7, 9), (19, 21, 26)


def _glass_radius(part: dict) -> int:
    return max(2, part["corner"] - (part["glass"][0] - part["panel"][0]))


def _bezel(p: "_Paint", part: dict, all_corners: bool) -> None:
    """The thin panel both devices share: an aluminum frame with a PANEL_EDGE
    side wall on the right (light comes from the upper left), a black glass
    bezel, a camera, and the screen opening."""
    x, y, w, h = part["panel"]
    gx, gy, gw, gh = part["glass"]
    sx, sy, sw, sh = part["screen"]
    top_radius = part["corner"]
    corners = None if all_corners else (True, True, False, False)
    e = PANEL_EDGE
    p.shape("rect", (x + e, y + 1, x + w + e, y + h), _AL_DEEP, top_radius, corners)
    p.shape("rect", (x, y, x + w, y + h), ("v", [(0, _AL_LIT), (0.55, _AL_MID), (1, _AL_DIM)]), top_radius, corners)
    p.shape("rect", (x + top_radius * 0.7, y, x + w - top_radius * 0.7, y + 1.2), (*_AL_HI, 235))
    p.shape("rect", (x, y + top_radius, x + 1, y + h - (top_radius if all_corners else 2)), (*_AL_HI, 120))
    p.shape("rect", (x + top_radius * 0.6, y + h - 1, x + w - top_radius * 0.6, y + h), (24, 26, 31))
    inner = _glass_radius(part)
    p.shape("rect", (gx, gy, gx + gw, gy + gh), ("v", [(0, _GLASS_TOP), (1, _GLASS_LOW)]), inner,
            None if all_corners else (True, True, False, False))
    p.shape("rect", (gx + inner, gy, gx + gw - inner, gy + 0.6), (58, 64, 76, 200))
    p.shape("rect", (sx - 1, sy - 1, sx + sw + 1, sy + sh + 1), (1, 2, 3), SCREEN_RADIUS + 1)
    cx, cy = x + w / 2, (gy + sy) / 2
    p.shape("ellipse", (cx - 2.6, cy - 2.6, cx + 2.6, cy + 2.6), (24, 27, 34))
    p.shape("ellipse", (cx - 1.3, cy - 1.3, cx + 1.3, cy + 1.3), (30, 44, 78))
    p.shape("ellipse", (cx - 0.9, cy - 1.0, cx - 0.1, cy - 0.2), (120, 140, 190, 200))
    p.erase((sx, sy, sx + sw, sy + sh), SCREEN_RADIUS)


def _keyboard(p: "_Paint", far: tuple, near: tuple) -> None:
    """The keyboard deck seen from just above: keys in perspective, speaker
    grilles either side, a trackpad. far/near are (y, x_left, x_right)."""
    def at(u, v):
        y = far[0] + (near[0] - far[0]) * v
        xl = far[1] + (near[1] - far[1]) * v
        xr = far[2] + (near[2] - far[2]) * v
        return (xl + (xr - xl) * u, y)

    def quad(u0, u1, v0, v1):
        return [at(u0, v0), at(u1, v0), at(u1, v1), at(u0, v1)]

    k0, k1 = 0.16, 0.84
    p.shape("poly", quad(k0 - 0.008, k1 + 0.008, 0.19, 0.70), (40, 44, 52))
    rows = (
        (0.05, [1.5] + [1] * 12 + [1.5]),
        (0.075, [1] * 13 + [1.6]),
        (0.075, [1.6] + [1] * 12 + [1]),
        (0.075, [1.9] + [1] * 11 + [1.9]),
        (0.075, [2.4] + [1] * 10 + [2.4]),
        (0.075, [1, 1, 1, 1.3, 5.2, 1.3, 1, 1, 1, 1]),
    )
    v, gap = 0.205, 0.012
    for height, widths in rows:
        total = sum(widths) + 0.16 * (len(widths) - 1)
        u = k0
        for kw in widths:
            u1 = u + (k1 - k0) * kw / total
            p.shape("poly", quad(u, u1, v, v + height), _KEY)
            p.shape("poly", quad(u + 0.001, u1 - 0.001, v, v + height * 0.3), (46, 50, 60))
            u = u1 + (k1 - k0) * 0.16 / total
        v += height + gap
    for g0, g1 in ((0.045, 0.14), (0.86, 0.955)):
        for j in range(8):
            vv = 0.23 + j * 0.06
            for i in range(18):
                cx, cy = at(g0 + (g1 - g0) * (i + 0.5) / 18, vv)
                p.shape("ellipse", (cx - 0.45, cy - 0.45, cx + 0.45, cy + 0.45), (38, 42, 50))
    pad = quad(0.375, 0.625, 0.74, 0.97)
    p.shape("poly", pad, ("v", [(0, (92, 98, 111)), (1, (112, 119, 132))]))
    p.shape("line", pad + [pad[0]], (66, 72, 84, 200), width=0.8)


def _laptop(p: "_Paint", part: dict) -> None:
    x, y, w, h = part["panel"]
    lid_bottom = y + h
    base_l, base_r = 14, DEVICE_BOX[2] - 14
    deck_far, deck_near = lid_bottom, lid_bottom + 34
    front_low = deck_near + LAPTOP_BASE
    # Shadow on the slide: wide and soft, then a tighter contact line; light from the upper left.
    p.shape("ellipse", (base_l + 2, front_low - 10, base_r + 6, front_low + 7), (0, 0, 0, 90), blur=4)
    p.shape("rect", (base_l + 10, front_low - 6, base_r + 4, front_low + 4), (0, 0, 0, 150), 5, blur=3)
    # Deck: the top of the base, lit from above, narrower toward the hinge.
    far = (deck_far, base_l + 16, base_r - 16)
    near = (deck_near, base_l, base_r)
    p.shape("poly", [(far[1], far[0]), (far[2], far[0]), (near[2], near[0]), (near[1], near[0])],
            ("v", [(0, (74, 80, 92)), (0.25, (96, 102, 115)), (1, (126, 133, 147))]))
    _keyboard(p, far, near)
    p.shape("line", [(near[1] + 2, near[0] - 0.6), (near[2] - 2, near[0] - 0.6)], (206, 214, 228), width=1.2)
    # Base front: the thick part. LAPTOP_BASE tall, with the thumb notch.
    p.shape("poly", [(base_r, deck_near), (base_r + 3, deck_near - 2), (base_r + 3, front_low - 3), (base_r, front_low)],
            _AL_DEEP)
    p.shape("rect", (base_l, deck_near, base_r, front_low), ("v", [(0, (88, 94, 107)), (0.5, (60, 65, 76)), (1, (34, 37, 44))]),
            7, (False, False, True, True))
    cx, nw, nd = (base_l + base_r) / 2, 52, 6
    arc = [(cx + nw * math.cos(a), deck_near + nd * math.sin(a))
           for a in [math.pi * k / 24 for k in range(25)]]
    p.shape("poly", arc, ("v", [(0, (40, 44, 52)), (1, (70, 76, 88))]))
    p.shape("line", arc[3:-3], (150, 158, 172, 150), width=0.8)
    for fx in (base_l + 40, base_r - 68):
        p.shape("ellipse", (fx, front_low - 2, fx + 28, front_low + 2.5), (14, 15, 18))
    # Lid, then the hinge where it meets the deck.
    _bezel(p, part, all_corners=False)
    p.shape("rect", (x + 34, lid_bottom - 1, x + w - 34, lid_bottom + 7),
            ("v", [(0, (20, 22, 27)), (0.45, (58, 63, 74)), (1, (30, 33, 39))]), 3)


def _monitor(p: "_Paint", part: dict) -> None:
    x, y, w, h = part["panel"]
    cx = x + w / 2
    foot_far, foot_near, foot_low = 388, 396, 402
    p.shape("ellipse", (cx - 160, foot_low - 8, cx + 170, foot_low + 6), (0, 0, 0, 95), blur=3.5)
    p.shape("rect", (cx - 100, foot_low - 4, cx + 110, foot_low + 3), (0, 0, 0, 150), 4, blur=2.5)
    # Foot: a flat plate. Its top plane is lit; the front edge is the thick part.
    p.shape("poly", [(cx - 92, foot_far), (cx + 92, foot_far), (cx + 104, foot_near), (cx - 104, foot_near)],
            ("v", [(0, (92, 98, 111)), (1, (134, 141, 155))]))
    p.shape("poly", [(cx + 104, foot_near), (cx + 107, foot_near - 2), (cx + 107, foot_low - 2), (cx + 104, foot_low)],
            _AL_DEEP)
    p.shape("rect", (cx - 104, foot_near, cx + 104, foot_low), ("v", [(0, (70, 76, 88)), (1, (32, 35, 42))]),
            3, (False, False, True, True))
    p.shape("line", [(cx - 102, foot_near - 0.5), (cx + 102, foot_near - 0.5)], (200, 208, 222), width=1.0)
    # Neck: lit on the left, a PANEL_EDGE wall on the right, shaded under the panel.
    nl, nr, ntop, nbot = cx - 54, cx + 54, y + h - 30, foot_far + 4
    p.shape("rect", (nl, nbot - 3, nr + 6, nbot + 1), (0, 0, 0, 120), 2, blur=1.5)
    p.shape("rect", (nr, ntop, nr + PANEL_EDGE, nbot - 1), _AL_DEEP)
    p.shape("rect", (nl, ntop, nr, nbot), ("h", [(0, (122, 129, 143)), (0.18, (104, 111, 124)), (1, (62, 67, 78))]))
    p.shape("rect", (nl, y + h, nr + PANEL_EDGE, y + h + 14), ("v", [(0, (0, 0, 0, 170)), (1, (0, 0, 0, 0))]))
    _bezel(p, part, all_corners=True)


def device_png(name: str) -> bytes:
    """The device frame for a corner window, as a PNG the size of DEVICE_BOX.

    Light comes from the upper left. A laptop lid and a monitor are thin
    panels: the side wall is only PANEL_EDGE pixels. The laptop's thickness
    is the base (keyboard deck and a LAPTOP_BASE front edge); the monitor's is
    its stand. The screen is an axis-aligned rounded rectangle cut fully
    through, so the presenter footage shows in it, under a faint reflection
    that stays off the middle.
    """
    cache = device_png.__dict__.setdefault("cache", {})
    if name in cache:
        return cache[name]
    import io as _io
    part = _DEVICE_PARTS[name]
    p = _Paint(DEVICE_BOX[2], DEVICE_BOX[3])
    (_monitor if name == "monitor" else _laptop)(p, part)
    im = _glass_sheen(p.result(), part["glass"], _glass_radius(part))
    buf = _io.BytesIO()
    im.save(buf, "PNG")
    cache[name] = buf.getvalue()
    return cache[name]


def _frame_payloads(windows: list) -> dict:
    """Device graphics the page shows around corner windows that use one."""
    used = [w["frame"] for w in windows if w.get("frame")]
    out = {}
    for name in PIP_DEVICES:
        if name not in used:
            continue
        g = PIP_FRAME_GEOM[name]
        ox, oy, ow, oh = g["outer"]
        sx, sy, sw, sh = g["screen"]
        out[name] = {"x": ox, "y": oy, "w": ow, "h": oh, "sx": sx, "sy": sy, "sw": sw, "sh": sh,
                     "sr": g["radius"], "uri": "data:image/png;base64," + base64.b64encode(device_png(name)).decode()}
    return out


def _stand_in(w: int, h: int):
    """A drawn stand-in for the presenter, for sample stills. Not footage."""
    from PIL import Image, ImageDraw
    im = Image.new("RGBA", (w, h), (19, 33, 58, 255))
    d = ImageDraw.Draw(im)
    cx, rad = w // 2, int(min(w, h) * 0.18)
    cy = int(h * 0.42)
    d.rounded_rectangle((cx - int(w * 0.30), int(h * 0.70), cx + int(w * 0.30), h + 30), radius=rad, fill=(26, 34, 50, 255))
    d.ellipse((cx - rad, cy - rad, cx + rad, cy + rad), fill=(245, 184, 61, 255))
    d.ellipse((cx - rad // 3, cy - rad // 5, cx - rad // 8, cy + rad // 8), fill=(12, 21, 38, 255))
    d.ellipse((cx + rad // 8, cy - rad // 5, cx + rad // 3, cy + rad // 8), fill=(12, 21, 38, 255))
    return im


def look_still(kind: str) -> bytes:
    """One 1920x1080 still of the corner treatment.

    `kind` is plain, laptop or monitor. The presenter is the drawn stand-in,
    so this needs no footage and no network.
    """
    from PIL import Image, ImageDraw
    import io as _io
    im = Image.new("RGBA", (STAGE_W, STAGE_H), (9, 12, 18, 255))
    d = ImageDraw.Draw(im)
    d.text((160, 130), "MARKETS", font=_font(28, bold=True), fill=(245, 184, 61, 255))
    d.text((160, 176), "One day. Trillions erased.", font=_font(60, bold=True), fill=(242, 244, 248, 255))
    # The same hard depth the slide cards use: a contact shadow, a dark
    # underside, then the lit face.
    d.rounded_rectangle((172, 334, 1016, 616), radius=24, fill=(0, 0, 0, 80))
    d.rounded_rectangle((160, 328, 1000, 608), radius=24, fill=(7, 11, 18, 255))
    d.rounded_rectangle((160, 320, 1000, 596), radius=24, fill=(18, 24, 36, 255), outline=(74, 92, 120, 255), width=2)
    d.line((184, 322, 976, 322), fill=(120, 142, 176, 255), width=3)
    d.text((200, 360), "AI stocks", font=_font(40, bold=True), fill=(242, 244, 248, 255))
    d.text((200, 430), "A slide, with the corner kept clear.", font=_font(28), fill=(138, 148, 166, 255))
    show_frame = kind if kind in PIP_FRAME_GEOM else ""
    if kind == "plain" or show_frame:
        if show_frame:
            box = PIP_FRAME_GEOM[show_frame]["screen"]
            outer = PIP_FRAME_GEOM[show_frame]["outer"]
        else:
            box = _PIP_BOX
            outer = None
        x, y, w, h = box
        stand = _stand_in(w, h)
        if kind == "plain":
            mask = Image.new("L", (w, h), 0)
            ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), radius=18, fill=255)
            im.paste(stand, (x, y), mask)
        else:
            im.paste(stand, (x, y), stand)
            frame = Image.open(_io.BytesIO(device_png(show_frame))).convert("RGBA")
            im.alpha_composite(frame, (outer[0], outer[1]))
    buf = _io.BytesIO()
    im.convert("RGB").save(buf, "PNG")
    return buf.getvalue()


def write_look_samples(folder: Path) -> list:
    """Write the sample stills (the plain corner and each device)."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    names = {"plain": "plain_corner.png", "monitor": "frame_monitor.png", "laptop": "frame_laptop.png"}
    out = []
    for kind, name in names.items():
        p = folder / name
        p.write_bytes(look_still(kind))
        out.append(p)
    return out


def _host_guide(host: Optional[dict]) -> str:
    if not host:
        return "- host: none on every slide (no presenter video)."
    pct = host_share_pct(_avatar_choice(host))
    hold = int(_avatar_rules().AVATAR_HOLD_SECONDS)
    if not pct:
        return ("- host: none on every slide. The user places the presenter themselves (PRESENTER SECTIONS in a "
                f"slide's brief); keep those areas clear. Never in the first {hold} seconds, and never on the "
                "opening line. The opening is the concrete example with Roz's narration. A short verdict after "
                "that hook is allowed when she places it, and it counts inside her share. Real filmed footage "
                "of Roz is optional. Do not ask for it, and do not warn if none was filmed.")
    return (f"- host: the HeyGen avatar is on screen for about {pct}% of the runtime or less. "
            "That figure is screen time, and it is the cap. The first "
            f"{hold} seconds are the concrete example (a headline, a screenshot, or a scene) with Roz's "
            "narration, and the avatar stays off the opening line. After that hook, spend the cap on short "
            f"moments, including her short verdict, and drop earlier items before going past {pct}%. "
            "The verdict counts inside the cap. It is not extra time. Real filmed footage of Roz is optional. "
            "Do not ask for it, and do not warn if none was filmed. Never put the avatar on a thumbnail. "
            "full for short direct-address beats (4 to 10 s) after that hold; left or right when one simple "
            "graphic supports what the host says; pip only now and then over a regular slide. Never on the "
            "hook, scenes, chapter cards, thumbnails, or the asset slide. none for every other slide. "
            "The sign-off does not get the avatar.")


def _plan_task(duration: float, counts: dict, host: Optional[dict] = None,
               span: Optional[tuple] = None, comprehension: bool = True) -> str:
    seconds = (span[1] - span[0]) if span else duration
    target = max(3 if span else 6, round(seconds / 11))
    if span:
        scope = (f"TASK: PLAN A TEST CLIP\nThe user wants to judge the look on a short test before the whole video is "
                 f"made. Plan only the narration from {span[0]:.1f} s to {span[1]:.1f} s ({fmt_secs(seconds)}), "
                 "as it would appear in the finished video (sections and chapter cards included where they fall). "
                 f"The first slide starts at the first spoken words at or after {span[0]:.1f} s. "
                 "Return JSON matching the schema.")
        first = f"the first slide starts at the first spoken words at or after {span[0]:.1f} s"
    else:
        scope = "TASK: PLAN THE VIDEO\nPlan every slide before any slide is written. Return JSON matching the schema."
        first = "s01 starts at the first spoken words"
    return f"""{scope}
- summary: 2 to 4 sentences on the approach: which passages become illustrated scenes, the recurring metaphors, the asset slide.
- sections: one per chapter or section of the script, in order, keys c1, c2 ...; label = a short HUD label of 2 to 4 words.
- slides: every slide in time order, ids s01, s02 ... at = the exact spoken words (3 to 8, copied from the timed transcript) where the slide starts; {first}. Each slide lasts 4 to 25 seconds (the opening, before the first chapter card: 1.5 to 3 seconds each, never static): about {target} slides for {fmt_secs(seconds)} of narration. kind: chapter (one short card per section), scene (illustrated; about half of the runtime: the hook, stories, examples, processes, places and metaphors, drawn from the GROK IMAGINE briefs, the RESOLVE notes and what the narration describes), slide (figures, lists, comparisons, definitions; a quote from a named person said word for word gets a slide of its own, its idea starting "QUOTE:" and naming the speaker), demo (a screen walkthrough with no post to show: the app draws the mockup window; the idea names the 2 to 6 word labels; when the beat is about a post or tweet that has a screenshot, the kind is slide or scene, not demo, the post stays the picture and any walkthrough is a small corner inset, not its own scene), asset (the copyable checklist or cheat sheet, ONLY when the narration itself gives one, as a tutorial does; never add one to a video that is not a tutorial; one), or hook-card (one proof point and one artifact in the first 30 seconds, stacked in one section; the next slide's idea starts with "PAYOFF:" and the channel logo follows that payoff; host none). {_HOOK_PLAN_NOTE} idea: one or two sentences on what is on screen and how it moves, naming figures, logos and the spoken words that trigger the key beats. logos: the logo keys it shows.
{_host_guide(host)}
- logos: every brand logo the video shows. Use the user's file key when the brand has a file; otherwise a short lowercase key (openai, xai) and the brand name.
- figures: every [VERIFY BEFORE RENDER] figure that will appear on screen: key (snake_case), label, value exactly as the script states it, note (what to confirm, from the script).
- inserts: every [insert] value an ON SCREEN card needs: key, label, note.
- questions: only what blocks you. Usually empty.
- dropped: production notes you chose not to use, and why, in a few words each.
{comprehension_plan_clause(comprehension)}
The script has {counts.get('scenes', 0)} GROK IMAGINE briefs, {counts.get('verify', 0)} VERIFY notes, {counts.get('on_screen', 0)} ON SCREEN notes and {counts.get('inserts', 0)} [insert] slots{' in all (plan only those in the test clip)' if span else ''}."""


_WHERE = {"full": "full frame", "left": "left panel", "right": "right panel", "pip": "corner window",
          HOST_CENTER: "a large window in the middle",
          **{sp: SPOT_LABELS[sp].lower() + (" window" if sp in SPOT_FLOATING else "") for sp in SPOTS if sp != "full"}}


def _sections_note(sections: list) -> str:
    """The user's presenter sections on a slide, for Claude."""
    if not sections:
        return ""
    return ("\n  PRESENTER SECTIONS the user placed on this slide (the presenter shows there; keep that area clear, "
            "following the Presenter rules for that layout): "
            + "; ".join(f"{_WHERE[x['layout']]} {x['t0']:.1f}-{x['t1']:.1f} s" for x in sections))


def _slide_brief(timeline: Timeline, entry: dict, t0: float, t1: float, sections: Optional[list] = None) -> str:
    host = entry.get("host") if entry.get("host") in HOST_LAYOUTS else ""
    on = [x for x in sections or [] if x["t0"] < t1 and x["t1"] > t0]
    return (f"{entry['id']} ({entry.get('kind', 'slide')}, section {entry.get('section', '')}"
            + (f", presenter {_WHERE[host]}: data-host=\"{host}\"" if host else "") + ") "
            f"{t0:.1f}-{t1:.1f} s ({t1 - t0:.1f} s). Idea: {entry.get('idea', '')}\n"
            f"  Spoken: {timeline.window_text(t0, t1)}" + _sections_note(on))


# ---------------------------------------------------------------------------
# Project folder
# ---------------------------------------------------------------------------

# ---- ↶ Undo (user, 2026-12-04: "create an undo feature so I can undo the last few changes").
# Every change to a video is a step that can be taken back, the last UNDO_KEEP of them, and done
# again (redo) until something new is changed. A step is what the project held before the change:
# the project saves on every change, and when a save differs from the one before in anything a
# person edits, the state from before is kept (<project>/undo/<id>.json, listed in index.json).
# - One action is one step: the saves of one running job (a build, a Revise with Claude), or saves
#   within UNDO_GROUP_S seconds of each other.
# - Not part of a step, and never taken back: what was spent (usage), renders, the narration and
#   its timing (their files are not kept in steps), the title, times and status.
# - A file a step removed (a clip, a picture, an article page) is moved to undo/trash, not deleted
#   (Project.discard), so undoing the step brings it back; it is deleted for good when its step
#   leaves the list.
UNDO_KEEP = 20
UNDO_GROUP_S = 1.5
UNDO_SKIP = frozenset(("updated", "created", "id", "title", "model", "status", "usage", "renders", "look_test",
                       "look_tests", "voiceover", "text_source", "timing", "loudness", "audio_seconds", "scenes3d_undo", "toon_draw_errors", "toon_draw_v", "toon_clips", "toon_clip_checks", "toon_anim_errors", "toon_mouths", "toon_spots", "post_shots", "toon_checks", "toon_clip_off",
                       "source_suggestions"))
UNDO_NAMES = {"scenes3d": "3D scenes", "scenes3d_pick": "scene type", "scenes3d_props": "3D props", "youtube": "clips",
              "articles": "article", "pictures": "picture", "photos": "photo", "inserts": "added slides",
              "current": "version", "versions": "version", "approved": "approval", "logos": "logos",
              "logo_choices": "logos", "values": "values", "brands": "brands", "gap_fx": "transitions",
              "slide_fx": "transitions", "host": "presenter", "host_picks": "presenter", "slide_spots": "arrangement",
              "slide_grain": "film grain", "slide_sfx_off": "click sounds", "fx_sfx": "transition sounds", "broll": "b-roll background",
              "broll_on": "b-roll backgrounds", "broll_prompts": "b-roll shot",
              "emphasis": "emphasis", "credibility": "credibility line", "comprehension": "comprehension",
              "bookends": "intro and end", "end_card": "end card", "film_look": "look", "surface": "2D surface",
              "slide_surfaces": "scene style", "cartoon_all": "cartoon for the whole video",
              "cartoon_cast": "cartoon cast", "cartoon_draw": "drawn cartoon", "toon_takes": "cartoon drawings", "visual_style": "style",
              "transition_mode": "transitions", "span": "test span", "subscribe_off": "subscribe slide",
              "sfx": "click sounds", "notes": "notes", "answers": "answers",
              "app_demos": "simulated demo", "app_demo_tag": "simulated demo tag", "quote_cut_off": "quote style", "punch_lines_off": "punch lines",
              "say_behind": "words behind the presenter"}
UNDO_JOBS = {"reread": "Script change", "revise": "Revise with Claude", "scenes3d": "3D scenes", "build": "Build", "extend": "Extend",
             "take": "New take", "demo": "Demo", "clipscene": "Scene from clip", "appdemo": "Simulated demo", "behind": "Words behind the presenter"}


def undo_view(data: dict) -> dict:
    """The part of a project's data that a step holds and an undo puts back."""
    return {k: v for k, v in (data or {}).items() if k not in UNDO_SKIP}


def undo_label(before: dict, after: dict) -> "tuple[str, list]":
    """What changed between two states, in a few words ("3D scenes (s03, s08), clips"), and the keys."""
    keys = sorted(k for k in set(before) | set(after) if before.get(k) != after.get(k))
    parts = []
    # A new version of the slides says itself what it was ("version 10: s05 → left tall").
    if before.get("current") != after.get("current"):
        n = after.get("current")
        made = next((v for v in after.get("versions") or [] if isinstance(v, dict) and v.get("n") == n), None)
        new = made is not None and not any(isinstance(v, dict) and v.get("n") == n for v in before.get("versions") or [])
        note = re.sub(r"\s+", " ", str((made or {}).get("note") or (made or {}).get("kind") or "")).strip()
        parts.append((f"version {n}" + (f": {note[:48]}" if note else "")) if new else f"version {n} shown")
    for k in keys:
        if k in ("current", "versions", "approved") and parts and parts[0].startswith("version"):
            continue
        name = UNDO_NAMES.get(k, k.replace("_", " "))
        a, b = before.get(k), after.get(k)
        ids = []
        if k != "youtube" and (isinstance(a, dict) or isinstance(b, dict)):
            a, b = (a if isinstance(a, dict) else {}), (b if isinstance(b, dict) else {})
            ids = [str(i) for i in sorted(set(a) | set(b), key=str) if a.get(i) != b.get(i) and len(str(i)) <= 14]
        if ids:
            name += f" ({', '.join(ids[:3])}{', …' if len(ids) > 3 else ''})"
        if not any(q == name or q.startswith(name.split(" (")[0] + " (") or q == name.split(" (")[0] for q in parts):
            parts.append(name)
    return (", ".join(parts[:4]) + (" …" if len(parts) > 4 else "")) or "change", keys


# The web app sets this so a saved project is copied to cloud storage with its
# voiceover. Left unset here: a save never touches the network on its own.
on_project_saved = None


class Project:
    """One explainer video: <run dir>/explainer/<id>/ with project.json."""

    def __init__(self, folder: Path):
        self.dir = Path(folder)
        self.lock = threading.RLock()
        self._compiled = None
        p = self.dir / "project.json"
        self.data = json.loads(p.read_text(encoding="utf-8")) if p.is_file() else {}
        self._undo: Optional[dict] = None           # the steps' list (undo/index.json), read when first needed
        self._undo_last: Optional[str] = None       # what the last save held, as a step would hold it
        self._undo_quiet = False                    # an undo or a redo is saving: that is not a new step
        self._undo_open = ""                        # the step the action that goes on belongs to (its id)

    @property
    def id(self) -> str:
        return self.dir.name

    def save(self) -> None:
        with self.lock:
            try:
                self._undo_track()
            except Exception:  # noqa: BLE001 - a step that cannot be kept never stops a save
                pass
            self.data["updated"] = time.time()
            tmp = self.dir / "project.json.tmp"
            tmp.write_text(json.dumps(self.data, indent=1, ensure_ascii=False), encoding="utf-8")
            tmp.replace(self.dir / "project.json")
        hook = on_project_saved
        if hook is not None:
            try:
                hook(self)
            except Exception:  # noqa: BLE001 - cloud copy never blocks a save
                pass

    # ---- ↶ Undo: see UNDO_KEEP above.
    def _undo_state(self) -> dict:
        if self._undo is None:
            try:
                self._undo = json.loads((self.dir / "undo" / "index.json").read_text(encoding="utf-8"))
            except Exception:  # noqa: BLE001 - no list yet
                self._undo = {}
            for k, v in (("steps", []), ("redo", []), ("rev", 0)):
                self._undo.setdefault(k, v)
        return self._undo

    def _undo_write(self) -> None:
        d = self.dir / "undo"
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "index.json.tmp"
        tmp.write_text(json.dumps(self._undo_state(), indent=1, ensure_ascii=False), encoding="utf-8")
        tmp.replace(d / "index.json")

    def _undo_drop(self, steps: list) -> None:
        """Steps that left the list: their kept states and removed files go for good."""
        for step in steps or []:
            (self.dir / "undo" / f"{step.get('id')}.json").unlink(missing_ok=True)
            for f in step.get("trash") or []:
                (self.dir / "undo" / "trash" / str(f.get("as") or "-")).unlink(missing_ok=True)

    def _undo_track(self) -> None:
        """Called by save() before it writes: when what a person edits differs from the save before,
        the state from before becomes a step (or stays the step of the action that goes on)."""
        now = json.dumps(undo_view(self.data), sort_keys=True, ensure_ascii=False)
        last = self._undo_last
        if last is None:                            # first save since the app started: the file is "before"
            try:
                last = json.dumps(undo_view(json.loads((self.dir / "project.json").read_text(encoding="utf-8"))),
                                  sort_keys=True, ensure_ascii=False)
            except Exception:  # noqa: BLE001 - a new project: nothing before it
                last = now
        self._undo_last = now
        if now == last or self._undo_quiet:
            return
        st = self._undo_state()
        job = _JOBS.get(self.id) or {}
        running = job.get("status") == "running"
        tag = f"job:{job.get('started')}" if running else ""
        t = time.time()
        top = st["steps"][-1] if st["steps"] else None
        if top and top.get("id") == self._undo_open and (
                (tag and top.get("tag") == tag)
                or (not tag and not top.get("tag") and t - float(top.get("touched") or 0) < UNDO_GROUP_S)):
            # The same action goes on: its step keeps the state from before the action.
            try:
                first = json.loads((self.dir / "undo" / f"{top['id']}.json").read_text(encoding="utf-8"))
                label, keys = undo_label(first, json.loads(now))
            except Exception:  # noqa: BLE001
                label, keys = top.get("label") or "change", top.get("keys") or []
            top.update(touched=t, keys=keys, label=(top.get("by") + ": " if top.get("by") else "") + label)
        else:
            label, keys = undo_label(json.loads(last), json.loads(now))
            sid = uuid.uuid4().hex[:10]
            (self.dir / "undo").mkdir(parents=True, exist_ok=True)
            (self.dir / "undo" / f"{sid}.json").write_text(last, encoding="utf-8")
            by = UNDO_JOBS.get(str(job.get("kind") or "")) if running else ""
            st["steps"].append({"id": sid, "at": t, "touched": t, "label": (by + ": " if by else "") + label,
                                "keys": keys, "tag": tag, "by": by or "", "trash": []})
            self._undo_open = sid
            # Something new was changed: what was undone before can no longer be done again.
            self._undo_drop(st["redo"])
            st["redo"] = []
            while len(st["steps"]) > UNDO_KEEP:
                self._undo_drop([st["steps"].pop(0)])
        self._undo_write()

    def discard(self, path) -> None:
        """Take one of this project's files away as part of the step just made: it is moved to
        undo/trash, so undoing the step puts it back. With no step just made it is deleted."""
        path = Path(path)
        with self.lock:
            try:
                if not path.is_file():
                    return
                st = self._undo_state()
                top = st["steps"][-1] if st["steps"] else None
                if not top or time.time() - float(top.get("touched") or 0) > 30:
                    path.unlink()
                    return
                rel = str(path.resolve().relative_to(self.dir.resolve()))
                dest = self.dir / "undo" / "trash" / f"{top['id']}_{len(top.get('trash') or [])}_{path.name}"
                dest.parent.mkdir(parents=True, exist_ok=True)
                path.replace(dest)
                top.setdefault("trash", []).append({"rel": rel, "as": dest.name})
                self._undo_write()
            except (OSError, ValueError):
                try:
                    path.unlink(missing_ok=True)
                except OSError:
                    pass

    def undo_list(self) -> dict:
        """For the page: the steps that can be taken back (newest first) and done again."""
        with self.lock:
            st = self._undo_state()
            show = lambda q: {"label": q.get("label") or "change", "at": q.get("at")}          # noqa: E731
            return {"steps": [show(q) for q in reversed(st["steps"])][:8], "count": len(st["steps"]),
                    "redo": [show(q) for q in reversed(st["redo"])][:8], "redo_count": len(st["redo"]),
                    "rev": int(st.get("rev") or 0)}

    def undo(self, redo: bool = False) -> dict:
        """Take the last step back (or, with `redo`, do the last undone step again). Returns the step.
        What the project holds now is kept in the step's place, so it can go the other way."""
        with self.lock:
            st = self._undo_state()
            src, dst = (st["redo"], st["steps"]) if redo else (st["steps"], st["redo"])
            if not src:
                raise ValueError("Nothing to redo." if redo else "Nothing to undo.")
            step = src[-1]
            path = self.dir / "undo" / f"{step['id']}.json"
            snap = json.loads(path.read_text(encoding="utf-8"))
            path.write_text(json.dumps(undo_view(self.data), sort_keys=True, ensure_ascii=False), encoding="utf-8")
            for k in [k for k in self.data if k not in UNDO_SKIP and k not in snap]:
                del self.data[k]
            self.data.update(snap)
            # 📜 A script change read part of the narration again: its files go back (or forth) with it.
            try:
                import explainer_reread as _rr
                _rr.sync_files(self)
            except Exception as e:  # noqa: BLE001 - the step is still taken; the page says what is missing
                self.data["narration_note"] = str(e)[:200]
            # Its files: back where they were (undo), or away again (redo).
            for f in step.get("trash") or []:
                here, kept = self.dir / str(f.get("rel") or "-"), self.dir / "undo" / "trash" / str(f.get("as") or "-")
                try:
                    if not redo and kept.is_file() and not here.exists():
                        here.parent.mkdir(parents=True, exist_ok=True)
                        kept.replace(here)
                    elif redo and here.is_file():
                        kept.parent.mkdir(parents=True, exist_ok=True)
                        here.replace(kept)
                except OSError:
                    pass
            src.pop()
            dst.append(step)
            self._undo_open = ""                    # (the next change is a step of its own)
            st["rev"] = int(st.get("rev") or 0) + 1
            self._compiled = None
            self._undo_quiet = True
            try:
                self.save()
            finally:
                self._undo_quiet = False
            self._undo_write()
            return dict(step)

    def read(self, name: str) -> str:
        p = self.dir / name
        return p.read_text(encoding="utf-8") if p.is_file() else ""

    def write(self, name: str, text: str) -> None:
        p = self.dir / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def plan(self) -> dict:
        t = self.read("plan.json")
        return json.loads(t) if t else {}

    def timeline(self) -> Timeline:
        words = json.loads(self.read("words.json") or "[]")
        return Timeline(words, float(self.data.get("audio_seconds") or 0))

    def span(self) -> Optional[tuple]:
        """(start, end) of a test clip, or None for the whole narration."""
        s = self.data.get("span")
        return (float(s[0]), float(s[1])) if s else None

    def host(self) -> Optional[dict]:
        """The presenter footage (None until a clip is placed)."""
        h = self.data.get("host")
        return h if h and h.get("parts") else None

    def presenter(self) -> Optional[dict]:
        """The presenter: footage, or a HeyGen presenter planned before any
        clip is made (the slides and sections place it; clips follow)."""
        h = self.data.get("host")
        return h if h and (h.get("parts") or h.get("planned")) else None

    def missing(self, compiled: dict, wall: bool = False) -> list:
        """[(t0, t1)] of the narration where the presenter shows but no clip
        covers it yet, in narration time (what HeyGen clips are cut from and
        matched to). The presenter windows are on the video's clock, which
        runs ahead of the narration after the intro and each video slide (a
        window's narr_lag), so each is moved back first. With `wall`, the
        same stretches on the video's clock (the preview and the page)."""
        end = float(self.data.get("audio_seconds") or 0)
        host = self.host()
        cov = host_coverage(host) if host else []
        out = []
        for w in compiled.get("host_windows") or []:
            if w.get("pending"):                    # a new slide's spot with no clip yet: not the narration's footage
                continue
            lag = float(w.get("narr_lag") or 0)
            t0, t1 = float(w["t0"]) - lag, min(float(w["t1"]) - lag, end)
            if t0 >= end or t1 - t0 < 0.1:
                continue
            for a, b in presenter_gaps([{**w, "t0": t0, "t1": t1}], cov):
                out.append((round(a + lag, 2), round(b + lag, 2)) if wall else (a, b))
        merged = []
        for a, b in sorted(out):
            if merged and a <= merged[-1][1] + 0.01:
                merged[-1] = (merged[-1][0], max(merged[-1][1], b))
            else:
                merged.append((a, b))
        return merged

    def page_host(self, compiled: dict) -> Optional[dict]:
        """The presenter as page_html takes it: where clips are missing, the
        page draws a placeholder in the presenter's area. A video with no
        presenter of its own whose new slides have hers (the subscribe slide,
        user 2026-12-02) gets a page that lays out only those."""
        pres = self.presenter()
        # New slides whose presenter spot is picked but whose clip is not made yet: the stand-in shows there.
        waits = [[float(x["t0"]), float(x["t1"])] for x in (compiled or {}).get("insert_host_waits") or []]
        if not pres:
            return ({"focus": HOST_FOCUS, "missing": waits, "waits": waits}
                    if (compiled or {}).get("insert_hosts") or waits else None)
        missing = [[0.0, 1e9]] if not self.host() else list(self.missing(compiled, wall=True)) + [tuple(x) for x in waits]
        import explainer_punch as _xp
        try:        # 🪄 words behind the presenter (explainer_behind.py): the slides whose mattes are made
            import explainer_behind as _bh
            behind = _bh.payload(self, compiled, lambda rel: "") if _bh.on_ids(self.data) and self.host() else {}
        except Exception as e:  # noqa: BLE001 - the words stay in front
            print(f"Words behind the presenter left out of the page: {e}", file=sys.stderr)
            behind = {}
        return {**pres, "missing": missing, "waits": waits, "behind": behind,
                "punch": {"at": _xp.punches(self, compiled) if self.host() else [], "zoom": _xp.ZOOM, "ramp": _xp.RAMP,
                          "focus": list(_xp.FOCUS)}}

    def host_plan(self, compiled: dict, scale: float) -> Optional[dict]:
        """What a render worker needs to put the presenter under the page."""
        host = self.host()
        ins = compiled.get("insert_hosts") or []
        # 🎥 B-roll backgrounds go under the page the same way: [{t0, t1, file, w, h}] (see _host_filter).
        under = [{"t0": float(r["t0"]) - 0.05, "t1": float(r["t1"]) + BROLL_TAIL, "file": str(self.dir / r["file"]),
                  "w": 1920, "h": 1080} for r in compiled.get("broll") or [] if (self.dir / r["file"]).is_file()]
        try:        # 🎞️ animated cartoon shots: each one's clip under the page for the shot's stretch
            import explainer_toondraw as _draw
            under += _draw.under(self, compiled)
        except Exception as e:  # noqa: BLE001 - the stills show
            print(f"Animated cartoon shots left out of the render: {e}", file=sys.stderr)
        if not (host or ins) or not compiled.get("host_windows"):
            return {"k": scale, "W": int(round(1920 * scale)), "H": int(round(1080 * scale)), "focus": HOST_FOCUS,
                    "segments": [], "windows": [], "under": under} if under else None
        windows = framed_windows([w for w in compiled["host_windows"] if not w.get("pending")])
        if not host:      # only new slides have a presenter: only their windows
            windows = [w for w in windows if w.get("insert")]
        # (The avatar's share is applied once, when the video compiles (enforce_avatar_budget), where the stretches
        # the user placed or has footage for are known and kept. Capping again here, without that, cut her out of
        # the render under a page that still left her frame open.)
        # New slides' presenter clips, each on its own stretch of the made-up clock.
        extra = [{"file": x["file"], "src": 0.0, "t0": x["base"], "t1": round(x["base"] + x["seconds"], 4),
                  "w": x["w"], "h": x["h"]} for x in ins]
        plan = {"k": scale, "W": int(round(1920 * scale)), "H": int(round(1080 * scale)),
                "focus": float((host or {}).get("focus", HOST_FOCUS)),
                "segments": (host_segments(host) if host else []) + extra,
                "punch": __import__("explainer_punch").punches(self, compiled) if host else [],
                "windows": windows + host_still_windows(windows, compiled.get("clock")), "under": under}
        # 🪄 Words behind the presenter: her cut-out is laid over each such caption's box (see _host_filter).
        try:
            import explainer_behind as _bh
            ids = [i for i in _bh.on_ids(self.data) if i in _bh.candidates(compiled)] if host else []
            if ids:
                page = write_page(self, compiled, "render", "behind_measure.html")
                plan.update(_bh.render_plan(self, compiled, _bh.measure(page, ids)))
        except Exception as e:  # noqa: BLE001 - the words stay in front
            print(f"Words behind the presenter left out of the render: {e}", file=sys.stderr)
        return plan

    def version_name(self, n: int) -> str:
        return f"versions/v{int(n):03d}.html"

    def composition(self, n: Optional[int] = None) -> str:
        n = n or self.data.get("current") or 0
        return self.read(self.version_name(n)) if n else ""

    def add_usage(self, usage: dict) -> None:
        with self.lock:
            tot = self.data.setdefault("usage", {})
            for k, v in usage.items():
                tot[k] = tot.get(k, 0) + v
            tot["cost"] = round(usage_cost(tot), 4)

    def add_version(self, sections: list, kind: str, note: str = "") -> int:
        with self.lock:
            versions = self.data.setdefault("versions", [])
            n = max([v["n"] for v in versions] or [0]) + 1
            self.write(self.version_name(n), join_sections(sections))
            versions.append({"n": n, "kind": kind, "note": note[:300], "created": time.time(),
                             "slides": len(sections)})
            if kind in ("build", "rebuild"):
                # (a whole new build numbers its slides again: an id hidden before would hide another scene;
                # video slides and new slides keep their ids, so they stay hidden)
                self.data["hidden_slides"] = [i for i in hidden_slides_of(self.data) if i.startswith("vi_")]
                self.data["deleted_slides"] = []        # (deleted scenes are narration slides: their ids are new too)
            self.data["current"] = n
            self.data["approved"] = None
            self.save()
            return n

    def compile(self, n: Optional[int] = None) -> dict:
        """The compiled current (or given) version, cached until the version,
        values, logos or timing change."""
        n = n or self.data.get("current") or 0
        host = self.presenter()
        # (a clip's length is in the key: a video slide holds the story for as long as its clip is. A clip trimmed
        # after the video was last compiled kept its old hold: it froze on its last frame until the old length was
        # over. User, 2026-12-27: "when trimming a clip and putting it up front ... it will freeze at the end and
        # keep going as if the clip is longer". The opening clip was 19.5 s long with a hold of 35.2 s.)
        media_key = sorted((c.get("id"), c.get("slide"), c.get("status"), clip_place(c),
                            c.get("seconds"), c.get("start"), c.get("end"), c.get("file"), c.get("label"))
                           for c in load_youtube(self.data).get("clips") or [])
        import explainer_clipscene as _xc
        voices = _xc.voices(self)
        spot_key = [slide_spots_of(self.data), sorted((k, len(v)) for k, v in voices.items()),
                    sorted((k, v.get("spot") or "", v.get("w"), v.get("h"), v.get("in3d") or "", v.get("frame") or "")
                           for k, v in pictures_of(self.data).items())]
        arts = self.data.get("articles") or []
        if isinstance(arts, dict):
            arts = arts.get("items") or []
        article_key = sorted((a.get("id"), a.get("slide"), a.get("spot") or "") for a in arts if isinstance(a, dict))
        books = self.data.get("bookends") or {}
        # A new channel intro or end clip (uploaded for every video) is a new cut too.
        chan_books = [[c.get("file"), c.get("seconds"), c.get("stamp"), c.get("start"), c.get("end")]
                      for c in (load_channel_bookend("intro"), load_channel_bookend("end"))]
        import explainer_end_screen as _endcard
        end_card_key = _endcard.cache_token(self.data)
        plays3d = plays_3d_ids(self)
        grain = slide_grain_of(self.data)
        quiet = set(slide_sfx_off_of(self.data))
        import explainer_toondraw as _draw
        toon_cfg = {"cast": _draw.cast_of(self), "takes": dict(self.data.get("toon_takes") or {}), "dir": str(self.dir),
                    "mouths": dict(self.data.get("toon_mouths") or {}), "spots": dict(self.data.get("toon_spots") or {}),
                    "pins": dict(self.data.get("toon_pins") or {})}
        import explainer_freescene as _free
        films = [[str(sid) for sid in f["span"]] for f in _free.films_of(self.data).values() if f.get("on", True)]
        key = json.dumps([n, toon_cfg, films, sorted(plays3d), sorted(grain.items()), sorted(quiet), self.data.get("values"), self.data.get("logo_choices"),
                          self.data.get("logos"), self.data.get("timing"), self.data.get("span"),
                          bool(host), (host or {}).get("sections"),
                          transition_mode_key(None, self.data.get("transition_mode")),
                          comprehension_on(None, self.data.get("comprehension", True)),
                          self.data.get("slide_fx") or {}, self.data.get("gap_fx") or {},
                          books, end_card_key, media_key, article_key, self.data.get("host_picks") or {},
                          self.data.get("avatar_share") or (host or {}).get("avatar_share") or (host or {}).get("share"),
                          include_intro_on(self.data.get("include_intro")),
                          include_disclosure_on(self.data.get("include_disclosure")),
                          inserts_of(self.data), spot_key, subscribe_out(self),
                          self.data.get("credibility") or {}, chan_books, glass_on(self.data), surface_key(self.data),
                          sorted(slide_surfaces_of(self.data).items()), hud_label_on(self.data),
                          __import__("explainer_broll").cache_key(self.data), __import__("explainer_postshots").stamp(self), "no-chapter-labels-2", "sub-live-1", "product-logos-1", "post-tall-1", "added-said-1", "chalk-ico-2", "no-search-talk-1", "weekly-intro-1", "post-grow-1", "no-unsaid-close-1", "recap-dates-1", "post-beside-2", "no-brown-1", "post-media-1", "read-card-1", "scene-box-1", "toon-sides-1", "toon-talk-1", "edit-board-1", "toon-insert-1", "tweet-inset-1", _fxsound.on(self.data)],
                         sort_keys=True, default=str)
        with self.lock:
            if self._compiled and self._compiled[0] == key:
                return self._compiled[1]
        logos = {}
        for k, v in (self.data.get("logos") or {}).items():
            path = self.dir / "logos" / v["file"] if v.get("file") else None
            logos[k] = {**v, "path": str(path) if path and path.is_file() else ""}
        timeline = self.timeline()
        out = compile_composition(
            mark_refit(self.composition(n), self.data.get("host_picks") or {}), timeline,
            duration=float(self.data.get("audio_seconds") or 0),
            plan=self.plan(), logos=logos, values=self.data.get("values") or {},
            logo_choices=self.data.get("logo_choices") or {}, span=self.span(), host_on=bool(host),
            host_sections=(host or {}).get("sections") or [], voices=voices,
            comprehension=comprehension_on(None, self.data.get("comprehension", True)), toon=toon_cfg)
        for m in out.get("slides") or []:
            if m.get("id") in plays3d:
                m["plays3d"] = True         # (its 3D scene shows: see explainer_mockup.is_demo_slide)
        audio_len = float(self.data.get("audio_seconds") or 0)
        at_end = audio_len <= 0 or float(out.get("end") or 0) >= audio_len - 0.4
        intro = resolve_bookend(self.data, "intro")
        end = resolve_bookend(self.data, "end")
        sub_after = subscribe_after(self, out.get("slides") or [])
        out["subscribe_after"] = sub_after
        inserts = resolve_inserts(self, subscribe_after=sub_after)
        for v in inserts:
            if v.get("kind") == "slide" or v.get("voice"):
                v["section"] = compile_insert_section(self, v, plan=self.plan(), logos=logos,
                                                      values=self.data.get("values") or {},
                                                      logo_choices=self.data.get("logo_choices") or {}, toon=toon_cfg)
                if v["section"].get("toon_shots"):
                    out["toon_shots"] = (out.get("toon_shots") or []) + v["section"]["toon_shots"]
                if v["section"].get("edit_tiles"):
                    out["edit_tiles"] = (out.get("edit_tiles") or []) + v["section"]["edit_tiles"]
        cred = credibility_payload(self, logos=logos, values=self.data.get("values") or {},
                                   logo_choices=self.data.get("logo_choices") or {})
        apply_bookends(out, intro=intro, end=end, at_end=at_end,
                       after=(books.get("intro") or {}).get("after") or weekly_intro_after(self, out.get("slides") or []), inserts=inserts,
                       words=timeline.words, credibility=cred)
        if out.get("insert_hosts") or out.get("insert_host_waits"):
            # A new slide's presenter clip (the subscribe slide's) shows even when the
            # video has no presenter of its own: the page lays out her windows only.
            # (also her stand-in, where her spot is picked and her clip is not made yet)
            out["host_on"] = True
        out["bookend_bg"] = {k: bookend_cover_color(spec) for k, spec in (("intro", intro), ("end", end))
                             if (out.get("clock") or {}).get(k)}
        gaps = resolve_gaps(out.get("slides") or [], self.data)
        if self.data.get("slide_fx") and gaps != normalize_gaps(self.data.get("gap_fx")):
            with self.lock:
                self.data["gap_fx"] = gaps
                self.data.pop("slide_fx", None)
                self.save()
        park_pip_off_demo(out, demo_ids_of(self.data))
        apply_transition_plan(out, mode=transition_mode_key(None, self.data.get("transition_mode")),
                              gaps=gaps, media_ids=media_ids_of(self.data),
                              demo_ids=demo_ids_of(self.data), picture_ids=picture_ids_of(self.data), films=films)
        # Visual end card only. The script version on disk is not rewritten.
        card = _endcard.card_for_project(self.data, at_end=at_end)
        if card:
            _endcard.apply_end_card(out, card, tail=TAIL, at_end=True)
        out["spots"] = arrangement(self.data, out, extra_clips=_insert_clip_records(self))
        # Film grain on the slides it is turned on for: [{id, t0, t1, amount}] for the page, and on each slide.
        spans = []
        for m in out.get("slides") or []:
            level = grain.get(m.get("id") or "")
            if level:
                m["grain"] = level
                spans.append({"id": m["id"], "t0": round(float(m.get("t0") or 0), 3), "t1": round(float(m.get("t1") or 0), 3),
                              "amount": GRAIN_LEVELS[level]})
        out["grain"] = spans
        # Slides with their click sounds off: [{id, t0, t1}] (the page leaves those moments out of its list,
        # so the preview and every render are silent there).
        out["glass"] = glass_on(self.data)
        out["surface"] = surface_key(self.data)
        out["hud_label"] = hud_label_on(self.data)
        # 🎥 B-roll backgrounds: [{slide, t0, t1, file, seconds}] for the flat slides that have one (a slide
        # with a clip or an article on it keeps its frame for that).
        import explainer_broll as _xb
        taken = media_ids_of(self.data)
        out["broll"] = [r for r in _xb.rows(self.data, out.get("slides") or [], self.dir) if r["slide"] not in taken]
        out["sfx_off"] = [{"id": m["id"], "t0": round(float(m.get("t0") or 0), 3), "t1": round(float(m.get("t1") or 0), 3)}
                          for m in out.get("slides") or [] if m.get("id") in quiet]
        out["fx_sfx"] = _fxsound.page_map(self.data)       # 🔉 transition sounds, when the video has them on
        # HeyGen avatar: out of the first 20 seconds, and within avatar_share (default about 5%).
        # The intro disclosure is a bookend and is not part of that share.
        disc_seconds = 0.0
        if intro.get("disclosure_only"):
            disc_seconds = bookend_duration(intro)
        elif intro.get("file") and include_disclosure_on(self.data.get("include_disclosure")) \
                and INTRO_WITH_DISCLOSURE in str(intro.get("file") or ""):
            disc_seconds = float(load_disclosure_meta().get("disclosure_seconds") or 0)
        # What the user placed, set by hand or already has footage for is never taken away (see the function).
        placed = [(float(x["t0"]), float(x["t1"])) for x in out.get("host_sections") or []]
        picked = [(float(m.get("t0") or 0), float(m.get("t1") or 0)) for m in out.get("slides") or []
                  if str(m.get("id")) in (self.data.get("host_picks") or {})]
        filmed = host_coverage(host) if host and host.get("parts") else []
        new_hosts = [(float(x["base"]), float(x["base"]) + float(x["seconds"])) for x in out.get("insert_hosts") or []]

        def keep_window(w, _user=placed + picked, _filmed=filmed + new_hosts):
            a, b, lag = float(w.get("t0") or 0), float(w.get("t1") or 0), float(w.get("narr_lag") or 0)
            if w.get("insert") or w.get("pending"):
                return True                 # a new slide's presenter: the user asked for it there
            if any(x0 < b - 0.05 and x1 > a + 0.05 for x0, x1 in _user):
                return True
            return any(c0 < b - lag - 0.05 and c1 > a - lag + 0.05 for c0, c1 in _filmed)

        enforce_avatar_budget(
            out,
            self.data.get("avatar_share") or (host or {}).get("avatar_share") or (host or {}).get("share"),
            float(self.data.get("audio_seconds") or out.get("duration") or 0),
            intro_disclosure_seconds=disc_seconds, keep=keep_window)
        try:        # 📸 a placeholder post card on a slide shows its post's real screenshot (explainer_postshots).
            # A demo-only section whose words match a saved post becomes a tweet scene first: the post stays
            # the picture and a simulated demo, if one plays, is a corner inset.
            import explainer_postshots as _pshots
            # A scene added later speaks its own words, not the narration's: they pick its post too (user,
            # 2026-12-23, of a post scene added later whose card stayed a grey stand-in: "there was no real X post
            # image added ... we need to make sure all slides/scenes that are added that have post get the post
            # screenshot and quote like the others").
            said_all = dict(out.get("said") or {})
            for _m in out.get("slides") or []:
                if _m.get("new_slide") and str(_m.get("spoken") or "").strip() and not said_all.get(_m["id"]):
                    said_all[str(_m["id"])] = str(_m["spoken"])
            out["said"] = said_all
            # 🚫 No slide tells the viewer about the search (user, 2026-12-21, then 2026-12-23 of a card "What it
            # answered: not in our search": "I don't want the viewer to see if I can find a post or not"). A scene
            # written before the writers' rule keeps such a card: the app takes it off, with the question mark that
            # stood beside it. The words are never rewritten: the card is gone.
            try:
                out["html"] = no_search_talk(out["html"])
            except Exception as _e:  # noqa: BLE001
                print(f"Search talk not taken off the slides: {_e}", file=sys.stderr)
            # 🚫 A part that waits for "And that was it for the week" on a scene that no longer says it (posts were
            # added after it, and the line moved to the new last scene) showed from the scene's first frame, over
            # the other parts (user, 2026-12-23, of "That's the week" in the middle of a slide): it is taken off.
            try:
                out["html"] = no_unsaid_close(out["html"], said_all)
            except Exception as _e:  # noqa: BLE001
                print(f"Unsaid closing parts not taken off the slides: {_e}", file=sys.stderr)
            # 📅 The recap slide's date range is the days the episode covers NOW: posts of later days are added
            # after the slide was made (user, 2026-12-24: "this one stops at Dec 20 and we went to Dec 24th").
            try:
                out["html"] = recap_dates_now(self, out["html"], said_all)
            except Exception as _e:  # noqa: BLE001
                print(f"Recap date range not set: {_e}", file=sys.stderr)
            # ✏️ On a board surface (slate, dark lab) every icon on a slide is the same white chalk drawing
            # (explainer_icons2d chalk; user, 2026-12-23: "they need to be white chalk drawn ... we need consistency").
            try:
                import explainer_icons2d as _ico_c

                def _chalk_section(m):
                    head, sid, body, tail = m.group(1), m.group(2), m.group(3), m.group(4)
                    # (a flat 2D scene too: user, 2026-12-23, of a 2D scene with glass icons on the slate: "the
                    # graphics are not hand drawn?? is that a slide thing only ???". A cartoon scene has its own look.)
                    if slide_surface_name(self.data, sid) not in CHALK_ICON_SURFACES or "data-ico=" not in body \
                            or "style-cartoon" in head or 'data-style="cartoon"' in head:
                        return m.group(0)

                    def one(k):
                        tag = k.group(0)
                        name = re.search(r'\bdata-ico="([^"]*)"', tag)
                        if not name or name.group(1) not in _ico_c.ICONS:
                            return tag
                        if tag.startswith("<image"):        # (a thing in a 2D scene: an svg image)
                            tag = re.sub(r'\b((?:xlink:)?href)="data:image/svg\+xml;base64,[^"]*"',
                                         lambda h: h.group(1) + '="' + _ico_c.uri(name.group(1), chalk=True) + '"', tag)
                            return tag if "chalk-ico" in tag else re.sub(r"^<image\b", '<image data-chalk="1"', tag, count=1)
                        if " sc-ico" not in tag and '"sc-ico' not in tag:
                            return tag
                        tag = re.sub(r'\bsrc="data:image/svg\+xml;base64,[^"]*"', 'src="' + _ico_c.uri(name.group(1), chalk=True) + '"', tag, count=1)
                        return re.sub(r'\bclass="([^"]*)"', lambda c: 'class="' + c.group(1) + ' chalk-ico"', tag, count=1)
                    return head + re.sub(r"<(?:img|image)\b[^>]*\bdata-ico=[^>]*>", one, body) + tail
                out["html"] = re.sub(r'(<section\b[^>]*\bid="([^"]+)"[^>]*>)(.*?)(</section>)', _chalk_section, out["html"], flags=re.S)
            except Exception as _e:  # noqa: BLE001 - the glass icons stay
                print(f"Chalk icons left out: {_e}", file=sys.stderr)
            # 🏷️ A logo a 3D scene names, or a scene added later uses, is a logo the video needs (user, 2026-12-23, of a
            # plain "Google DeepMind" coin on a scene added for a late post: "why is there not a google deepmind logo
            # here?? ... if there is a logo needed we add that as a need and use that"). It is listed under Needs you
            # like a slide's logo; once the file is there the scene shows it.
            try:
                have = self.data.get("logos") or {}
                playing = {str(_m["id"]) for _m in out.get("slides") or []}
                need = out.setdefault("logos", {})

                def _want(key, name, sid):
                    key = logo_key(key)
                    if not key or sid not in playing:
                        return
                    rec = need.setdefault(key, {"name": (have.get(key) or {}).get("name") or name or key.replace("-", " ").title(),
                                                "slides": [], "has_file": bool((have.get(key) or {}).get("file"))})
                    if sid not in rec["slides"]:
                        rec["slides"].append(sid)

                for _sid, _rec in (self.data.get("scenes3d") or {}).items():
                    for _o in ((_rec or {}).get("spec") or {}).get("objects") or [] if isinstance(_rec, dict) else []:
                        if isinstance(_o, dict) and _o.get("logo") and _o.get("kind") in ("brand", "logo"):
                            _want(str(_o["logo"]), str(_o.get("label") or ""), str(_sid))
                for _m in re.finditer(r'<section\b[^>]*\bid="(vi_[^"]+)"[^>]*>(.*?)</section>', out.get("html") or "", re.S):
                    for _k, _alt in re.findall(r'<img\b[^>]*\bdata-logo="([^"]+)"(?:[^>]*\balt="([^"]*)")?', _m.group(2)):
                        _want(_k, _alt, _m.group(1))
            except Exception as _e:  # noqa: BLE001 - the list of needs is as before
                print(f"Logos of 3D and added scenes not listed: {_e}", file=sys.stderr)
            out["html"] = _pshots.dress(out["html"], self, said_all)
            _pshots.sync_tweet_kinds(out)
            post_beside_demo(out, self.data)
            _pshots.media_scenes(out, self)         # 📌 a post with its video or a demo beside it
            out["html"] = no_brown(out["html"])
        except Exception as e:      # noqa: BLE001 - the drawn stand-in stays
            print(f"post screenshots skipped: {e}", file=sys.stderr)
        scene_surfaces = slide_surfaces_of(self.data)
        live_ids = {str(m.get("id") or "") for m in out.get("slides") or []}
        out["slide_surfaces"] = {i: scene_surfaces[i] for i in scene_surfaces if i in live_ids}
        out["html"] = stamp_slide_surfaces(out.get("html") or "", out["slide_surfaces"])
        with self.lock:
            # (where its narration is: a hidden scene's cuts are moved to quiet moments, see hidden_ranges)
            out["narration_file"] = str(self.dir / "narration.m4a")
            self._compiled = (key, out)
        return out

    def outstanding(self, compiled: dict) -> list:
        """What the user must supply before the 4K render."""
        plan = self.plan()
        figures = {ph_key(f.get("key")): f for f in plan.get("figures") or []}
        inserts = {ph_key(f.get("key")): f for f in plan.get("inserts") or []}
        values = self.data.get("values") or {}
        choices = self.data.get("logo_choices") or {}
        items = []
        for key, rec in sorted(compiled["logos"].items()):
            if not rec["has_file"] and choices.get(key) != "badge":
                items.append({"type": "logo", "key": key, "label": rec["name"], "slides": rec["slides"]})
        for key, rec in compiled["ph"].items():
            st = (values.get(key) or {}).get("status")
            if rec["insert"]:
                if st not in ("filled", "dropped"):
                    f = inserts.get(key) or {}
                    items.append({"type": "insert", "key": key, "label": f.get("label") or key,
                                  "note": f.get("note", ""), "slides": rec["slides"]})
            elif st not in ("confirmed", "edited"):
                f = figures.get(key) or {}
                items.append({"type": "figure", "key": key, "label": f.get("label") or key,
                              "value": f.get("value") or rec.get("default", ""), "note": f.get("note", ""),
                              "slides": rec["slides"]})
        moved = [w["slide"] for w in compiled.get("warnings") or [] if w.get("order")]
        if moved:
            items.append({"type": "order", "key": "order", "label": "Slides out of order", "slides": moved})
        gaps = self.missing(compiled, wall=True) if self.presenter() else []
        if gaps:
            items.append({"type": "presenter", "key": "presenter", "label": "Presenter clips", "spans": gaps,
                          "seconds": round(sum(b - a for a, b in gaps), 1),
                          "slides": [m["id"] for m in compiled["slides"] if any(       # not just a transition's edge
                              min(b, m["t1"]) - max(a, m["t0"]) > 0.5 for a, b in gaps)]})
        return items


_PROJECTS: dict = {}
_PROJECTS_LOCK = threading.Lock()


def open_project(folder: Path) -> Project:
    """One shared Project per folder, so a running job and the dialog's
    requests see (and save) the same data."""
    key = str(Path(folder).resolve())
    with _PROJECTS_LOCK:
        if key not in _PROJECTS:
            _PROJECTS[key] = Project(Path(folder))
        return _PROJECTS[key]


def list_projects(root: Path, title: str) -> list:
    out = []
    base = Path(root) / "explainer"
    if not base.is_dir():
        return out
    for p in base.iterdir():
        f = p / "project.json"
        if p.is_dir() and PROJECT_ID_RE.match(p.name) and p.name != LOOK_TEST_ID and f.is_file():
            try:
                d = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if (d.get("title") or "") != title:
                continue
            out.append({"id": p.name, "created": d.get("created"), "updated": d.get("updated"),
                        "voiceover": d.get("voiceover"), "current": d.get("current"),
                        "slides": next((v["slides"] for v in d.get("versions") or [] if v["n"] == d.get("current")), 0),
                        "status": d.get("status") or "", "test": bool(d.get("span")),
                        "presenter": bool((d.get("host") or {}).get("parts"))})
    out.sort(key=lambda x: x.get("created") or 0, reverse=True)
    return out


# ---------------------------------------------------------------------------
# Jobs: prepare -> plan -> build, revise, render.
#
# The user, 2026-12-17: "I need to be able to file long running tasks of the explainer into agent so I can
# work on multiple things as once e.g. render 4K, broll, style changes takes forever -- I want it to to be
# multi-agent". So a video has LANES, and each lane runs one job at a time:
#   ""        the edit lane: what rewrites the slides (build, revise, 3D, presenter ...). While it runs the
#             video cannot be edited by hand (job_running(pid)), as before.
#   "render"  renders. A render works from a FROZEN copy of the video (FrozenProject), so the video can be
#             edited, revised and rendered again while it goes. One render at a time on the computer
#             (render_turn): two would only fight for the processor.
#   "broll"   b-roll backgrounds: each one is saved under its own slide from fresh data.
#   "scene"   Claude rewriting some scenes (a style change, a revise by notes). Any number of these run side by
#             side, each on its own scenes, and the video stays free to edit while they go (user, 2026-12-18:
#             "I still cannot make a change to others scenes while the scene style is being changed in other
#             scenes"). Each is its own lane ("scene.<id>"); what it wrote is merged into the video as it is at
#             that moment (revise), so nothing done meanwhile is lost. busy_scenes() names the scenes in work.
# A task asked for while its lane is busy can wait its turn (queue=True) and then starts by itself.
# ---------------------------------------------------------------------------

_JOBS: dict = {}
_JOBS_LOCK = threading.Lock()
_QUEUE: dict = {}            # job key -> the tasks waiting for that lane, in order
JOB_LANES = ("", "render", "broll", "draw", "anim", "voice", "late")
JOBS_KEEP = 30 * 60.0        # a finished lane job stays in the list this long


def _job_key(pid: str, lane: str = "") -> str:
    return f"{pid}#{lane}" if lane else pid


def is_lane(lane: str) -> bool:
    return lane in JOB_LANES or bool(re.fullmatch(r"scene\.[0-9a-f]{6,12}", lane or ""))


def _lanes_of(pid: str) -> list:
    """(call with _JOBS_LOCK held) the fixed lanes, then this video's scene lanes."""
    pre = f"{pid}#scene."
    return list(JOB_LANES) + sorted(k[len(pid) + 1:] for k in _JOBS if k.startswith(pre))


def busy_scenes(pid: str) -> set:
    """The scenes Claude is rewriting right now in a scene lane."""
    pre, out = f"{pid}#scene.", set()
    with _JOBS_LOCK:
        for k, j in _JOBS.items():
            if k.startswith(pre) and j.get("status") == "running":
                out.update(j.get("scenes") or [])
    return out


def job_status(pid: str, lane: str = "") -> dict:
    with _JOBS_LOCK:
        j = dict(_JOBS.get(_job_key(pid, lane)) or {})
    j.pop("cancel", None)
    j.pop("procs", None)
    return j


def _job_set(key: str, **kw) -> None:
    with _JOBS_LOCK:
        _JOBS.setdefault(key, {}).update(kw)


def job_running(pid: str, lane: str = "") -> bool:
    with _JOBS_LOCK:
        return (_JOBS.get(_job_key(pid, lane)) or {}).get("status") == "running"


def cancel_job(pid: str, lane: str = "") -> bool:
    with _JOBS_LOCK:
        j = _JOBS.get(_job_key(pid, lane))
        if not j or j.get("status") != "running":
            return False
        j["cancel"].set()
        for p in j.get("procs") or []:
            try:
                p.terminate()
            except Exception:
                pass
        return True


def drop_queued(pid: str, job_id: str) -> bool:
    """Take a waiting task off its lane's queue."""
    with _JOBS_LOCK:
        for lane in _lanes_of(pid):
            q = _QUEUE.get(_job_key(pid, lane)) or []
            for item in q:
                if item["id"] == job_id:
                    q.remove(item)
                    return True
    return False


def _job_row(pid: str, lane: str, j: dict) -> dict:
    return {"id": j.get("id") or "", "pid": pid, "lane": lane, "kind": j.get("kind") or "", "label": j.get("label") or j.get("kind") or "",
            "scenes": list(j.get("scenes") or []),
            "title": j.get("title") or "", "status": j.get("status") or "", "message": j.get("message") or "",
            "progress": float(j.get("progress") or 0), "started": j.get("started"), "elapsed": j.get("elapsed"),
            "error": j.get("error") or "", "result": j.get("result") if j.get("status") == "done" else None}


def jobs_of(pid: str) -> list:
    """A video's lane jobs (going, or finished a short while ago) and every task waiting for a lane."""
    now, out = time.time(), []
    with _JOBS_LOCK:
        for lane in _lanes_of(pid):
            j = _JOBS.get(_job_key(pid, lane)) or {}
            if lane and j.get("id") and (j.get("status") == "running" or now - float(j.get("ended") or now) < JOBS_KEEP):
                out.append(_job_row(pid, lane, j))
            for item in _QUEUE.get(_job_key(pid, lane)) or []:
                out.append({"id": item["id"], "pid": pid, "lane": lane, "kind": item["kind"], "label": item["label"], "title": item["title"],
                            "status": "queued", "message": "Waiting for its turn", "progress": 0.0, "started": item["queued"],
                            "elapsed": None, "error": "", "result": None})
    return out


def all_jobs() -> list:
    """Every video's jobs, for the page's Runs list: the edit lane's too."""
    now, out = time.time(), []
    with _JOBS_LOCK:
        keys = list(_JOBS) + [k for k in _QUEUE if k not in _JOBS]
    for key in keys:
        pid, _, lane = key.partition("#")
        if not lane:
            with _JOBS_LOCK:
                j = dict(_JOBS.get(key) or {})
            if j.get("id") and (j.get("status") == "running" or now - float(j.get("ended") or now) < JOBS_KEEP):
                out.append(_job_row(pid, "", j))
    seen = set()
    for key in keys:
        pid = key.partition("#")[0]
        if pid not in seen:
            seen.add(pid)
            out.extend(jobs_of(pid))
    return out


_RENDER_GATE = threading.Lock()


class render_turn:
    """One render at a time on this computer: a second one waits here (and can be stopped while it waits)."""

    def __init__(self, cancel, status):
        self.cancel, self.status = cancel, status

    def __enter__(self):
        told = False
        while not _RENDER_GATE.acquire(timeout=1.0):
            if self.cancel.is_set():
                raise Cancelled()
            if not told:
                self.status("wait", "Waiting for another render to finish\u2026", 0.0)
                told = True
        return self

    def __exit__(self, *exc):
        _RENDER_GATE.release()
        return False


def start_job(project: Project, kind: str, fn: Callable, log: Callable, lane: str = "", queue: bool = False,
              label: str = "", scenes: Optional[list] = None):
    """Run fn(project, cancel, status) on a thread in the video's lane. True when it started; "queued" when
    the lane is busy and queue is set (it starts by itself after the job before it); False when refused."""
    pid = project.id
    if lane == "scene":                   # its own lane: any number run side by side
        lane = "scene." + uuid.uuid4().hex[:8]
        with _JOBS_LOCK:                  # (the ones that ended long ago are forgotten)
            for old in [k for k, j in _JOBS.items() if k.startswith(f"{pid}#scene.") and j.get("status") != "running"
                        and time.time() - float(j.get("ended") or 0) > JOBS_KEEP]:
                _JOBS.pop(old, None)
    key = _job_key(pid, lane)
    cancel = threading.Event()
    title = str(project.data.get("title") or "")
    with _JOBS_LOCK:
        if (_JOBS.get(key) or {}).get("status") == "running":
            if not queue:
                return False
            _QUEUE.setdefault(key, []).append({"id": uuid.uuid4().hex[:10], "project": project, "kind": kind, "fn": fn, "log": log,
                                               "label": label or kind, "title": title, "queued": time.time()})
            return "queued"
        _JOBS[key] = {"status": "running", "kind": kind, "stage": "", "message": "Starting\u2026", "id": uuid.uuid4().hex[:10],
                      "lane": lane, "label": label or kind, "title": title, "scenes": list(scenes or []),
                      "progress": 0.0, "started": time.time(), "cancel": cancel, "procs": []}

    def status(stage=None, message=None, progress=None):
        kw = {}
        if stage is not None:
            kw["stage"] = stage
        if message is not None:
            kw["message"] = message
        if progress is not None:
            kw["progress"] = max(0.0, min(1.0, progress))
        _job_set(key, **kw)

    def run():
        try:
            result = fn(project, cancel, status) or {}
            _job_set(key, status="done", progress=1.0, result=result,
                     message=result.get("message") or "Done", elapsed=round(time.time() - _JOBS[key]["started"]))
        except Cancelled:
            log(f"\u23f9\ufe0f Explainer {kind} stopped")
            _job_set(key, status="cancelled", message="Stopped")
        except Exception as e:  # noqa: BLE001 - shown to the user
            log(f"\u274c Explainer {kind} failed: {e}", "error")
            _job_set(key, status="error", error=str(e), message=str(e))
        finally:
            _job_set(key, ended=time.time())
            if not lane:                      # (the video's own status is the edit lane's)
                project.data["status"] = job_status(pid).get("status", "")
                try:
                    project.save()
                except Exception:
                    pass
            # The next task waiting for this lane starts now.
            with _JOBS_LOCK:
                q = _QUEUE.get(key) or []
                nxt = q.pop(0) if q else None
            if nxt is not None:
                try:
                    start_job(nxt["project"], nxt["kind"], nxt["fn"], nxt["log"], lane=lane, label=nxt["label"])
                except Exception as e:  # noqa: BLE001
                    log(f"\u274c Explainer {nxt['kind']} could not start: {e}", "error")

    threading.Thread(target=run, daemon=True, name=f"explainer-{kind}-{key}").start()
    return True


class FrozenProject(Project):
    """A video as it was when a render was asked for. A render reads this copy, so the video itself can be
    edited, revised and rendered again while the render goes; what the render made (its files, its record)
    is added to the real video at the end. The files are the real video's own folder."""

    def __init__(self, real: Project):
        self.real = real
        self.dir = real.dir
        self.lock = threading.RLock()
        with real.lock:
            self._pinned = real.compile()
            self.data = json.loads(json.dumps(real.data))
        self._compiled = None
        self._undo, self._undo_last, self._undo_quiet, self._undo_open = None, None, True, ""
        self.page_tag = "_" + uuid.uuid4().hex[:6]            # its own page files: another job cannot rewrite them
        self.job_key = _job_key(real.id, "render")

    def compile(self, n: Optional[int] = None) -> dict:
        return self._pinned

    def save(self) -> None:
        with self.real.lock:
            have = {r.get("created") for r in self.real.data.get("renders") or []}
            new = [r for r in self.data.get("renders") or [] if r.get("created") not in have]
            if new:
                self.real.data.setdefault("renders", []).extend(new)
        if new:
            self.real.save()

    def close(self) -> None:
        for f in (self.dir / "pages").glob(f"*{self.page_tag}.html"):
            try:
                f.unlink()
            except OSError:
                pass


def _register_proc(key: str, proc) -> None:
    with _JOBS_LOCK:
        (_JOBS.get(key) or {}).setdefault("procs", []).append(proc)


def pick_span(timeline: Timeline, start: float, seconds: float) -> Optional[tuple]:
    """A test clip of about `seconds` from `start`, on sentence boundaries:
    it opens just before a sentence and closes just after one, without
    catching the neighbouring words. None when that is the whole narration."""
    sents = timeline.sentences()
    words = timeline.words
    if not sents:
        return None
    i0 = next((i for i, s in enumerate(sents) if s[1] > start + 0.01), len(sents) - 1)
    first_word = sents[i0][0]
    target = first_word + max(15.0, seconds)
    best = i0
    for i in range(i0, len(sents)):
        if abs(sents[i][1] - target) < abs(sents[best][1] - target):
            best = i
        if sents[i][1] > target + 20:
            break
    if i0 == 0 and best == len(sents) - 1:
        return None
    before = [w["end"] for w in words if w["end"] <= first_word + 1e-6]
    a = 0.0 if i0 == 0 else round(max(max(before or [0.0]) + 0.05, first_word - 0.5), 3)
    last_word = sents[best][1]
    after = [w["start"] for w in words if w["start"] > last_word + 1e-6]
    b = (round(timeline.duration + TAIL, 3) if best == len(sents) - 1
         else round(min(last_word + 1.0, min(after or [last_word + 1.0]) - 0.05), 3))
    return a, b


def prepare(project: Project, *, audio_src: Path, spoken_text: str, eleven_key: str,
            pauses: Callable[[Path], list], logos: list, images_dir: Path,
            status: Callable, log: Callable, test: Optional[dict] = None) -> None:
    """Normalize the narration, time the words, pick the test clip (if any)
    and process the logos."""
    status("audio", "Normalizing the narration to -14 LUFS…", 0.02)
    loud = normalize_audio(audio_src, project.dir / "narration.wav", project.dir / "narration.m4a")
    seconds = media_seconds(project.dir / "narration.wav")
    project.data.update(audio_seconds=round(seconds, 3), loudness=loud)
    log(f"\U0001f39a️ Narration normalized: {loud['input_lufs']:.1f} → -14 LUFS, {fmt_secs(seconds)}")
    status("timing", "Timing every spoken word (ElevenLabs)…", 0.05)
    words, source, loss = None, "estimated", None
    if eleven_key and spoken_text.strip():
        try:
            words, loss = align_words(audio_src, spoken_text, eleven_key)
            source = "elevenlabs"
        except Exception as e:
            log(f"⚠️ Word timing fell back to an estimate: {e}", "warning")
    if words is None:
        words = estimate_words(spoken_text, seconds, pauses(audio_src))
    project.write("words.json", json.dumps(words))
    project.data["timing"] = {"source": source, "words": len(words),
                              "loss": round(float(loss), 3) if isinstance(loss, (int, float)) else None}
    log(f"⏱️ {len(words):,} words timed ({'ElevenLabs forced alignment' if source == 'elevenlabs' else 'estimated from pauses'})")
    project.data["span"] = None
    if test:
        span = pick_span(Timeline(words, seconds), float(test.get("start") or 0),
                         float(test.get("minutes") or 2) * 60)
        project.data["span"] = list(span) if span else None
        if span:
            log(f"\U0001f9ea Test clip: {fmt_secs(span[0])}–{fmt_secs(span[1])} of {fmt_secs(seconds)}")
    status("logos", "Preparing logos…", 0.08)
    project.data["logos"] = {}
    for item in logos:
        add_logo(project, images_dir / item["file"], item.get("name") or logo_name_from_file(item["file"]),
                 item.get("recolor") or "auto", source_name=item["file"])
    project.save()


# The whole voiceover for a video made on its beginning (user, 2026-12-19: "the latest video explainer is only 2:49
# and doesn't allow the rest of the video to be generated"). The weekly pipeline cuts the first two minutes out of
# the voiceover and builds the video on that file alone, so the video has no "rest" to build. When the video's
# narration is word for word the beginning of the script's voiceover, the whole voiceover takes its place: the
# slides made so far become the test clip (they keep their times: it is the same sound), and 🧩 Build the rest
# works as for any test clip.
def _word_key(w) -> str:
    return re.sub(r"[^a-z0-9]+", "", str((w or {}).get("text") or "").lower())


def narration_is_start_of(project: Project, words: list, seconds: float) -> Optional[dict]:
    """{"have", "total", "end"} when this video's narration is the beginning of a longer voiceover with the word
    times `words` and the length `seconds`; None when it is not (or the video has a test clip already)."""
    if project.span():
        return None
    try:
        cur = json.loads(project.read("words.json") or "[]")
    except ValueError:
        return None
    have = float(project.data.get("audio_seconds") or 0)
    n = len(cur)
    if n < 20 or len(words or []) < n + 10 or float(seconds or 0) < have + 10:
        return None
    if any(_word_key(cur[i]) != _word_key(words[i]) for i in range(n)):
        return None
    if abs(float(cur[-1]["end"]) - float(words[n - 1]["end"])) > 0.5:
        return None
    last, nxt = float(words[n - 1]["end"]), float(words[n]["start"])
    return {"have": round(have, 2), "total": round(float(seconds), 2), "end": round(min(last + 1.0, max(last, nxt - 0.05)), 3)}


def use_full_narration(project: Project, audio_src: Path, words: list, spoken_text: str = "", script_text: str = "",
                       log: Callable = lambda *a, **k: None) -> dict:
    """Put the whole voiceover under a video made on its beginning. The old narration files are kept beside the
    new ones (narration.first.*). Returns {"span", "seconds"}."""
    seconds = media_seconds(audio_src)
    offer = narration_is_start_of(project, words, seconds)
    if not offer:
        raise RuntimeError("This video's narration is not the beginning of that voiceover.")
    for name in ("narration.wav", "narration.m4a", "words.json", "spoken.txt", "script.txt"):
        src = project.dir / name
        if src.is_file():
            shutil.copy2(src, project.dir / name.replace(".", ".first.", 1))
    loud = normalize_audio(audio_src, project.dir / "narration.wav", project.dir / "narration.m4a")
    seconds = media_seconds(project.dir / "narration.wav")
    project.write("words.json", json.dumps(words))
    if spoken_text.strip():
        project.write("spoken.txt", spoken_text)
    if script_text.strip() and len(script_text) > len(project.read("script.txt") or ""):
        project.write("script.txt", script_text)
    with project.lock:
        timing = dict(project.data.get("timing") or {})
        timing["words"] = len(words)
        project.data.update(audio_seconds=round(seconds, 3), loudness=loud, timing=timing,
                            span=[0.0, offer["end"]], voiceover=audio_src.name)
    project._compiled = None
    project.save()
    log(f"🎚️ The whole voiceover is under the video now ({fmt_secs(seconds)}); the first {fmt_secs(offer['end'])} is its test clip")
    return {"span": [0.0, offer["end"]], "seconds": round(seconds, 3)}


def add_logo(project: Project, src: Path, name: str, recolor: str = "auto",
             key: Optional[str] = None, source_name: str = "") -> dict:
    key = key or slug(name) or slug(src.stem) or "logo"
    info = process_logo(src, project.dir / "logos", key, recolor)
    # "updated" changes with every new file, even one under the same name, so
    # the compiled slides (cached by the logo records) and the page pick it up.
    rec = {"name": name.strip()[:40] or key, "source": source_name or src.name, "recolor": recolor, **info,
           "updated": round(time.time(), 3)}
    with project.lock:
        project.data.setdefault("logos", {})[key] = rec
        project.data.setdefault("logo_choices", {}).pop(key, None)
    return {"key": key, **rec}


def _clean_plan(plan: dict, host_on: bool, taken: Optional[set] = None) -> dict:
    """Unique slide ids, safe placeholder and logo keys, valid presenter layouts."""
    seen = set(taken or ())
    for i, s in enumerate(plan.get("slides") or []):
        sid = re.sub(r"[^A-Za-z0-9_-]", "", s.get("id") or "") or f"s{i + 1:02d}"
        while sid in seen:
            sid += "x"
        seen.add(sid)
        s["id"] = sid
        s["host"] = s.get("host") if host_on and s.get("host") in HOST_LAYOUTS else "none"
    for f in (plan.get("figures") or []) + (plan.get("inserts") or []):
        f["key"] = ph_key(f.get("key")) or "value"
    for lg in plan.get("logos") or []:
        lg["key"] = logo_key(lg.get("key")) or "logo"
    return plan


def _plan_call(project: Project, client, cancel, status, blocks: list, what: str) -> "tuple[dict, dict]":
    def prog(text):
        if text.startswith("__retry__"):
            status(message=f"{model_label()}: {text[10:]}")
            return
        n = len(re.findall(r'"id"\s*:', text))
        status(message=f"{model_label()} is {what}\u2026 {n} planned", progress=0.1 + min(0.1, n / 900))

    status("plan", f"{model_label()} is {what}\u2026", 0.1)
    res = claude_call(client, blocks, max_tokens=PLAN_MAX_TOKENS, schema=PLAN_SCHEMA, progress=prog, cancel=cancel)
    project.add_usage(res["usage"])
    if res["stop_reason"] == "max_tokens":
        raise RuntimeError("Claude's plan was cut off at the token limit. Try again.")
    return json.loads(res["text"]), res["usage"]


def plan_video(project: Project, client, cancel, status, log) -> dict:
    timeline = project.timeline()
    counts = production_counts(project.read("script.txt"))
    t0 = time.time()
    span = project.span()
    plan, usage = _plan_call(project, client, cancel, status, _context_blocks(project, timeline) + [
        {"type": "text", "text": _plan_task(
            timeline.duration, counts, project.presenter(), span,
            comprehension_on(None, project.data.get("comprehension", True)))}],
        "planning the test clip" if span else "planning the slides")
    if not plan.get("slides"):
        raise RuntimeError("Claude's plan has no slides")
    _clean_plan(plan, bool(project.presenter()))
    try:        # a demo beat that matches a saved post stays a tweet scene (the post is the picture)
        import explainer_postshots as _ps
        import explainer_appdemo as _ad
        plan = _ad.keep_tweet_scenes(plan, _ps.shots(project))
    except Exception:  # noqa: BLE001 - the plan still stands; compile promotes a matching post later
        pass
    project.write("plan.json", json.dumps(plan, indent=1, ensure_ascii=False))
    hosted = sum(1 for s in plan["slides"] if s.get("host") in HOST_LAYOUTS)
    log(f"\U0001f5fa\ufe0f Plan ready in {time.time() - t0:.0f}s: {len(plan['slides'])} slides, "
        f"{sum(1 for s in plan['slides'] if s.get('kind') == 'scene')} scenes, "
        + (f"{hosted} with the presenter, " if project.presenter() else "")
        + f"{len(plan.get('figures') or [])} figures to confirm, {len(plan.get('inserts') or [])} inserts "
        f"(${usage_cost(usage):.2f})")
    return plan


def _plan_windows(project: Project, plan: dict) -> list:
    """(entry, t0, t1) for each planned slide, from its start words."""
    timeline = project.timeline()
    stub = "\n".join(f'<section id="{_html.escape(s["id"])}" data-at="{_html.escape(s.get("at") or "", quote=True)}"></section>'
                     for s in plan.get("slides") or [])
    comp = compile_composition(stub, timeline, duration=timeline.duration, plan=plan, logos={},
                               values={}, logo_choices={}, span=project.span())
    by_id = {m["id"]: m for m in comp["slides"]}
    return [(s, by_id[s["id"]]["t0"], by_id[s["id"]]["t1"]) for s in plan.get("slides") or [] if s["id"] in by_id]


def _batches(windows: list) -> list:
    weight = {"scene": 2.5, "asset": 2.0, "slide": 1.0, "chapter": 0.5}
    out, cur, w = [], [], 0.0
    for item in windows:
        cur.append(item)
        w += weight.get(item[0].get("kind"), 1.0)
        if w >= BATCH_WEIGHT:
            out.append(cur)
            cur, w = [], 0.0
    if cur:
        out.append(cur)
    return out


def _build_task(timeline: Timeline, batch: list, windows: list, feedback: str = "",
                host_on: bool = False, notes_label: str = "THE USER'S NOTES FOR THIS REBUILD",
                sections: Optional[list] = None, styles: Optional[dict] = None) -> str:
    ids = [e["id"] for e, _a, _b in batch]
    pos = {e["id"]: i for i, (e, _a, _b) in enumerate(windows)}
    before = windows[pos[ids[0]] - 1][0] if pos[ids[0]] > 0 else None
    after = windows[pos[ids[-1]] + 1][0] if pos[ids[-1]] + 1 < len(windows) else None
    lines = [f"TASK: WRITE SLIDES {ids[0]} TO {ids[-1]}",
             "Write these slides following the plan, the design system and the composition format. "
             "Return only the <section> elements, in order, with nothing before, between or after them. "
             "Copy every data-at phrase exactly from that slide's spoken words below.", ""]
    if feedback:
        lines += [notes_label, feedback.strip(), ""]
    if before:
        lines.append(f"(Previous slide {before['id']}: {before.get('idea', '')})")
    for e, t0, t1 in batch:
        brief = (_slide_brief(timeline, e if host_on else {**e, "host": "none"}, t0, t1,
                              sections if host_on else None)
                  + __import__("explainer_mix").brief_line((styles or {}).get(e["id"], "")))
        if e.get("tweet"):
            brief += "\n  " + __import__("explainer_appdemo").TWEET_SCENE_NOTE
        lines.append(brief)
    if after:
        lines.append(f"(Next slide {after['id']}: {after.get('idea', '')})")
    return "\n".join(lines)


def build_slides(project: Project, client, cancel, status, log, feedback: str = "",
                 progress_span=(0.2, 0.95), kind: str = "build", only: Optional[set] = None,
                 extra: str = "", notes_label: str = "THE USER'S NOTES FOR THIS REBUILD",
                 combine: Callable[[list], list] = lambda new: new) -> list:
    """Write every planned slide (or the `only` ones), in parallel batches.
    Returns the sections; `combine` places them in the whole composition when
    a failed batch forces a partial save."""
    plan = project.plan()
    # (the rows of a scene split that was undone: their scenes are not in the video, explainer_toonsplit)
    if any(r.get("part_of") for r in plan.get("slides") or [] if isinstance(r, dict)):
        here = {s["id"] for s in split_sections(project.composition())}
        plan["slides"] = [r for r in plan["slides"] if not r.get("part_of") or str(r.get("id")) in here]
    try:        # screenshots saved after the plan: a demo beat that matches one is a tweet scene before it is written
        import explainer_postshots as _ps
        import explainer_appdemo as _ad
        kept = _ad.keep_tweet_scenes(plan, _ps.shots(project))
        if kept is not plan:
            project.write("plan.json", json.dumps(kept, indent=1, ensure_ascii=False))
            plan = kept
    except Exception:  # noqa: BLE001 - the slides are still written from the plan as it is
        pass
    timeline = project.timeline()
    windows = _plan_windows(project, plan)
    batches = _batches([w for w in windows if only is None or w[0]["id"] in only])
    if not batches:
        raise RuntimeError("There are no slides to write")
    # 🎛 A mixed video: every slide has its style before any is written (explainer_mix).
    import explainer_mix as _mix
    styles = _mix.ensure(project, windows, can_3d=project_look(project) in THREE_LOOKS)
    if styles:
        log(f"🎛 Mixed styles: {_mix.summary(styles)}")
    ctx = _context_blocks(project, timeline)
    plan_blk = _plan_block(project, extra)
    host_on = bool(project.presenter())
    sections = (project.presenter() or {}).get("sections") or []
    total = sum(len(b) for b in batches)
    done = {"n": 0}
    lock = threading.Lock()
    results: dict = {}
    first_started = threading.Event()
    writer, writer_name = model_now(), model_label()       # (a thread does not see its job's own model)
    lo, hi = progress_span
    t_start = time.time()

    def report():
        with lock:
            n = min(done["n"], total)
        status("build", f"{writer_name} is writing slides… {n} of {total} done "
                        f"({len(batches)} batches, {BUILD_WORKERS} at a time)",
               lo + (hi - lo) * n / max(1, total))

    def run_batch(k: int, batch: list, retry: bool = False):
        ids = [e["id"] for e, _a, _b in batch]
        seen_in_stream = {"n": 0}

        def prog(text):
            if text.startswith("__retry__"):
                log(f"\u23f3 Slides {ids[0]}\u2013{ids[-1]}: {text[10:]}", "warning")
                return
            n = text.count("</section>")
            if n > seen_in_stream["n"]:
                with lock:
                    done["n"] += n - seen_in_stream["n"]
                seen_in_stream["n"] = n
                report()

        task = _build_task(timeline, batch, windows, feedback, host_on, notes_label, sections, styles)
        res = claude_call(client, ctx + [plan_blk, {"type": "text", "text": task}],
                          max_tokens=BUILD_MAX_TOKENS, progress=prog, cancel=cancel,
                          on_start=first_started.set, model=writer)
        first_started.set()
        project.add_usage(res["usage"])
        import explainer_appdemo as _ad
        by_entry = {e["id"]: e for e, _a, _b in batch}
        fresh = []
        for s in split_sections(res["text"]):
            entry = by_entry.get(s["id"])
            if entry and entry.get("tweet"):
                fixed = _ad.compose_tweet_section(s["raw"], entry)
                if fixed != s["raw"]:
                    parsed = split_sections(fixed)
                    if parsed:
                        s = parsed[0]
            fresh.append(s)
        got = {s["id"]: s for s in fresh}
        with lock:
            done["n"] += max(0, len([i for i in ids if i in got]) - seen_in_stream["n"])
        report()
        missing = [e for e in batch if e[0]["id"] not in got]
        log(f"✍️ Slides {ids[0]}–{ids[-1]} written ({len(got)} sections, "
            f"{res['usage']['output_tokens']:,} tokens, ${usage_cost(res['usage']):.2f})")
        if missing and not retry and not cancel.is_set():
            log(f"↻ Rewriting {len(missing)} slide(s) Claude did not return: {', '.join(e[0]['id'] for e in missing)}")
            got.update(run_batch(k, missing, retry=True))
        return got

    report()
    failed: list = []
    with ThreadPoolExecutor(max_workers=BUILD_WORKERS) as pool:
        futs = [pool.submit(run_batch, 0, batches[0])]
        # Let the first call write the shared prefix to the cache before the rest start.
        first_started.wait(timeout=60)
        futs += [pool.submit(run_batch, k, b) for k, b in enumerate(batches[1:], 1)]
        for k, f in enumerate(futs):
            try:
                results.update(f.result())
            except Cancelled:
                pass
            except Exception as e:  # noqa: BLE001 - keep the batches that worked
                ids = [x["id"] for x, _a, _b in batches[k]]
                failed.append((ids, e))
                log(f"\u274c Slides {ids[0]}\u2013{ids[-1]} failed: {e}", "error")
    if cancel.is_set():
        raise Cancelled()
    sections = []
    for e, _a, _b in windows:
        if e["id"] in results:
            sections.append(results.pop(e["id"]))
            for split_id in [k for k in list(results) if k.startswith(e["id"]) and k != e["id"]]:
                sections.append(results.pop(split_id))
    sections += list(results.values())
    if not sections:
        raise RuntimeError(f"Claude returned no slides: {failed[0][1] if failed else 'empty reply'}")
    log(f"\U0001f3ac {len(sections)} slides written in {time.time() - t_start:.0f}s")
    if failed:
        missing = [i for ids, _e in failed for i in ids]
        n = project.add_version(combine(sections), kind, f"Saved without {len(missing)} slide(s) that failed")
        raise RuntimeError(f"{len(missing)} slide(s) could not be written ({missing[0]}\u2013{missing[-1]}: "
                           f"{failed[0][1]}). Version {n} was saved with the other {len(sections)} slides so "
                           "nothing is lost; rebuild with notes, or revise the slide before the gap.")
    return sections


REVISE_AGENTS = 4          # Claude calls at a time when each slide has its own (revise agents=True)


def revise(project: Project, client, cancel, status, log, *, feedback: str, slide_ids: list,
           warnings: dict, stills: Optional[dict] = None, agents: bool = False) -> "tuple[int, list]":
    """Rewrite the chosen slides from the user's notes. Returns (version, changed ids, summary).

    `agents`: each slide is rewritten by its own Claude call, several at a time (REVISE_AGENTS), and all of
    them land in ONE new version (user, 2026-12-16: "I need to be able to fire up scene style changes in
    agents so I can select multiple scene to change style at the same time"). A slide whose call fails is
    left as it was and named in the summary; the others are saved."""
    current = split_sections(project.composition())
    compiled = project.compile()
    meta = {m["id"]: m for m in compiled["slides"]}
    timeline = project.timeline()
    targets = [s for s in current if s["id"] in slide_ids]
    if not targets:
        asked = ", ".join(str(i) for i in list(slide_ids)[:6])
        raise RuntimeError(f"{asked or 'The chosen slide'} is not a slide Claude wrote for this version, so there is "
                           "nothing to revise there. Tick the slide you mean in the list, or play to it.")
    picks = project.data.get("host_picks") or {}
    index = "\n".join(f"- {m['id']} {m['t0']:.1f}-{m['t1']:.1f}s {m['kind']} [{m['section']}]: {m['idea'][:160]}"
                      for m in compiled["slides"])
    blocks = _context_blocks(project, timeline) + [_plan_block(project, "CURRENT SLIDES\n" + index)]
    head = ["TASK: REVISE SLIDES",
             "The user reviewed the preview. Rewrite the slides below to address the notes, keeping "
             "everything that already works. Return only the <section> elements that change, in "
             "time order. To split a slide, return both parts (s12 and s12b) with their own data-at. "
             "To remove a slide, return <section id=\"s12\" data-delete=\"1\"></section>. "
             "Copy every data-at phrase exactly from the spoken words. "
             "SOUND: the app plays click sounds as checkmarks, list items, clicked buttons, typed text and "
             "corner figures come on. To take them off a slide, put data-sfx=\"off\" on its <section> "
             "(data-sfx=\"on\" puts them back) and change nothing else for that: do not swap animations to "
             "make a slide quiet. The app has no other sounds on a slide; the narration is not yours to change. "
             "Start your reply with one line: "
             "CHANGES: one or two sentences on what you changed and anything that still needs the user's input.", "",
             "THE USER'S NOTES", feedback.strip() or "(none: fix the layout problems below)", ""]
    try:        # 🎥 the slides that play over b-roll footage
        import explainer_broll as _xbr
        over_broll = set(_xbr.broll_of(project.data)) - _xbr.off_ids(project.data) if _xbr.broll_on(project.data) else set()
    except Exception:  # noqa: BLE001
        over_broll = set()
    # 🎭 A cartoon scene continues the cartoon scenes beside it (user, 2026-12-18: back-to-back scenes "have the
    # same characters but they quickly change e.g. sitting on different sides of the tables, it is darker").
    import explainer_toons as _toons
    import explainer_toondraw as _draw
    order = [x["id"] for x in current]
    by_id = {x["id"]: x for x in current}
    places = _draw.places_of(project)
    if not (project.data.get("cartoon_all") and project.data.get("cartoon_draw")) and (
            "DRAWN CARTOON" in (feedback or "").upper() or any((meta.get(t["id"]) or {}).get("drawn") for t in targets)):
        if places:
            head += [_toons.places_block(places).rstrip(), ""]
        # 🧑 the names of the cast and the real people the script is about (a scene made drawn one by one was not
        # told the cast at all: it wrote "host, learner, kid", which matched nobody)
        head += [_toons.real_block(_draw.cast_of(project)).rstrip(), ""]

    def _beside(sid: str) -> str:
        notes, i = [], order.index(sid)
        for off, word in ((-1, "before"), (1, "after")):
            nb = by_id.get(order[i + off]) if 0 <= i + off < len(order) else None
            if nb is None or str((nb.get("attrs") or {}).get("data-style") or "").strip().lower() != "cartoon":
                continue
            raw = nb["raw"]
            if "toon-shot" in raw:
                pm = re.search(r'data-place="([^"]+)"', raw)
                wm = re.search(r'data-shot="wide"[^>]*data-draw="([^"]+)"', raw) or re.search(r'data-draw="([^"]+)"', raw)
                if pm:
                    notes.append(f'The scene {word} it ({nb["id"]}) is in data-place="{pm.group(1)}"'
                                 + (f', drawn as: {wm.group(1)[:420]}' if wm else "") + ".")
            else:
                who = "; ".join(f'the {sig[0]} with {sig[3]} hair and shirt {sig[1]} in the {"left" if cx < 960 else "right"} half (middle x={cx:.0f})'
                                for sig, cx in sorted(_toons.stage_of(raw).items(), key=lambda kv: kv[1]))
                if who:
                    notes.append(f'The cartoon scene {word} it ({nb["id"]}) is in data-set="{(nb.get("attrs") or {}).get("data-set") or ""}" '
                                 f'with {who}.')
        return ("Continuity (a scene in the same place is the same room at the same moment: every person on the same "
                "side, the same things in the same spots, the same light): " + " ".join(notes)) if notes else ""

    def _content(tgts: list) -> list:
        parts = list(head)
        for s in tgts:
            m = meta.get(s["id"]) or {}
            t0, t1 = m.get("t0", 0), m.get("t1", 0)
            parts.append(f"=== {s['id']} {t0:.1f}-{t1:.1f} s ({t1 - t0:.1f} s), {m.get('kind', '')}"
                         + (" (a cartoon scene: keep data-style=\"cartoon\" and its cartoon people unless the notes "
                            "ask for another kind)" if m.get("cartoon") else "")
                         + (" (a cut-out board: keep data-style=\"board\" and its cut-outs, by the CUT-OUT BOARD rule, "
                            "unless the notes ask for another kind)" if m.get("board") else "")
                         + (" (PLAYS OVER B-ROLL FOOTAGE: the footage is the picture, so write far less. At most a "
                            "kicker and one or two cards of words or one big figure, in the left or right third or "
                            "the lower third. No drawings, icons, diagrams, dials, mock screens or data-ico pictures "
                            "on this slide.)" if s["id"] in over_broll else ""))
            parts.append(f"Spoken: {spoken_of(timeline, m, compiled.get('clock'))}" + _sections_note(m.get("sections") or []))
            beside = _beside(s["id"]) if (m.get("cartoon") or "CARTOON" in (feedback or "").upper()) else ""
            if beside:
                parts.append(beside)
            found = ([w["msg"] for w in m.get("warnings") or [] if not w.get("minor") and not w.get("order")]
                     + list(warnings.get(s["id"]) or []))
            if found:
                parts.append("Problems found: " + "; ".join(found))
            note = _pick_note(picks.get(s["id"]))
            if note:
                parts.append(note)
            parts.append("Current markup:\n" + s["raw"])
            parts.append("")
        content = []
        for sid, png in ((stills or {}).items()):
            if sid not in {x["id"] for x in tgts}:
                continue
            content.append({"type": "text", "text": f"Still of {sid} near its end:"})
            content.append({"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                        "data": base64.b64encode(png).decode("ascii")}})
        content.append({"type": "text", "text": "\n".join(parts)})
        return content

    status("revise", f"{model_label()} is revising {len(targets)} slide(s)…", 0.2)

    def prog(text):
        if text.startswith("__retry__"):
            status(message=f"{model_label()}: {text[10:]}")
            return
        status(message=f"{model_label()} is revising… {text.count('</section>')} slide(s) rewritten")

    groups = [[s] for s in targets] if agents and len(targets) > 1 else [targets]
    results, failed = [], []
    if len(groups) == 1:
        results.append(claude_call(client, blocks + _content(targets), max_tokens=BUILD_MAX_TOKENS, progress=prog, cancel=cancel))
    else:
        from concurrent.futures import ThreadPoolExecutor, as_completed
        status("revise", f"{model_label()}: {len(groups)} agents, one a slide, {min(REVISE_AGENTS, len(groups))} at a time…", 0.2)
        with ThreadPoolExecutor(max_workers=min(REVISE_AGENTS, len(groups))) as pool:
            jobs = {pool.submit(claude_call, client, blocks + _content(g), max_tokens=BUILD_MAX_TOKENS, cancel=cancel, model=model_now()): g[0]["id"]
                    for g in groups}
            for done in as_completed(jobs):
                sid = jobs[done]
                try:
                    results.append(done.result())
                except Exception as e:  # noqa: BLE001 - the other slides are still saved
                    failed.append(sid)
                    log(f"⚠️ Agent for {sid} failed: {str(e)[:200]}", "warning")
                status("revise", f"{model_label()}: {len(results) + len(failed)} of {len(groups)} slides back"
                       + (f" ({len(failed)} failed)" if failed else "") + "…", 0.2 + 0.7 * (len(results) + len(failed)) / len(groups))
        if not results:
            raise RuntimeError("No agent returned a slide (" + ", ".join(failed[:8]) + " failed)")
    returned, notes, usage_total = [], [], 0.0
    for r in results:
        project.add_usage(r["usage"])
        usage_total += usage_cost(r["usage"])
        returned += split_sections(r["text"])
        cm = re.search(r"CHANGES:\s*(.+)", r["text"].split("<section", 1)[0])
        if cm:
            notes.append(cm.group(1).strip())
    if not returned:
        raise RuntimeError("Claude returned no slides for this revision")
    res = {"text": ("CHANGES: " + " ".join(notes)[:380] + "\n") if notes else "", "usage": None}
    # What Claude wrote goes into the video AS IT IS NOW, not as it was when the call started: other scenes may
    # have been changed meanwhile, by hand or by another job (user, 2026-12-18). A scene deleted meanwhile stays out.
    project.lock.acquire()
    try:
        current = split_sections(project.composition())
        here = {s["id"] for s in current}
        asked = {s["id"] for s in targets} & here
        returned = [r for r in returned if r["id"] in here or any(r["id"].startswith(t) for t in asked)]
        if not returned:
            raise RuntimeError("The scenes Claude rewrote are no longer in the video.")
        merged, changed = merge_sections(current, returned)
        merged, kept = keep_host_picks(project, merged)
        m = re.search(r"CHANGES:\s*(.+)", res["text"].split("<section", 1)[0])
        summary = m.group(1).strip()[:400] if m else ""
        if failed:
            summary = (summary + " " if summary else "") + f"(Not changed, try again: {', '.join(failed)}.)"
        if kept:
            log(f"\U0001f9d1\u200d\U0001f4bc Explainer: Claude changed the presenter you placed on {', '.join(kept)}; put back")
            summary = (summary + " " if summary else "") + f"(Presenter kept where you placed it: {', '.join(kept)}.)"
        n = project.add_version(merged, "revise", (feedback or "Layout fixes") + (f" → {summary}" if summary else ""))
    finally:
        project.lock.release()
    # The sound lever: data-sfx="off" / "on" on a returned section sets the slide's click sounds.
    for want in ("off", "on"):
        ids = [r["id"] for r in returned if str((r.get("attrs") or {}).get("data-sfx") or "").strip().lower() == want]
        if ids:
            set_slide_sfx(project, ids, want == "on")
            log(f"🔊 Click sounds {want} on {', '.join(ids)}")
    log(f"✏️ Version {n}: {len(changed)} slide(s) changed ({', '.join(changed[:12])}) "
        f"(${usage_total:.2f})" + (f": {summary}" if summary else ""))
    return n, changed, summary


def fit_picture(project: Project, client, cancel, status, log, *, slide_id: str,
                still: Optional[bytes] = None) -> dict:
    """Claude rewrites one slide around the picture the user added to it: one
    spot shaped like the picture (class pic-spot, data-pic) and the slide's
    other parts arranged around it. Saves a new version."""
    rec = pictures_of(project.data).get(slide_id)
    if not rec or not (project.dir / rec["file"]).is_file():
        raise RuntimeError("Add a picture to that slide first.")
    current = split_sections(project.composition())
    target = next((s for s in current if s["id"] == slide_id), None)
    if target is None:
        raise RuntimeError("That slide is not in this version.")
    compiled = project.compile()
    meta = next((m for m in compiled["slides"] if m["id"] == slide_id), {}) or {}
    timeline = project.timeline()
    w, h = int(rec.get("w") or 1), int(rec.get("h") or 1)
    sw, sh = picture_spot_size(w, h)
    shape = "tall" if h > w * 1.15 else "wide" if w > h * 1.15 else "square"
    t0, t1 = float(meta.get("t0") or 0), float(meta.get("t1") or 0)
    kind = meta.get("kind") or (target["attrs"].get("data-kind") or "slide")
    parts = [
        "TASK: FIT A PICTURE INTO A SLIDE",
        f"The user added a picture to {slide_id}: \"{rec.get('name') or 'picture'}\", {w}x{h} px ({shape}). "
        "It is attached above. Rewrite this one section so the picture is shown whole and large, and the "
        "slide's other parts sit around it.",
        "",
        "RULES",
        f"- Add exactly one picture spot: <div class=\"pic-spot\" data-pic=\"1\" style=\"width:{sw}px;height:{sh}px\"></div>. "
        f"Keep its shape ({w}:{h}). You may make it smaller to fit the layout, but keep it the largest thing on "
        "the slide. The app fills it with the picture, whole and sharp, and frames it.",
        "- Arrange the rest around it: the headline above it or beside it, the other parts beside it. Nothing may "
        "cover the picture. Keep everything inside the 1920x1080 slide with the usual margins.",
        "- Keep the slide's point, its headline, numbers and names. Shorten or drop text that no longer fits, and "
        "anything the picture already shows: do not copy the picture's words onto the slide.",
        "- An illustrated scene keeps its scene: make room for the picture in it (on a big screen, a board, or "
        "beside the drawing).",
        "- Keep the section's id, data-kind and other attributes. Copy every data-at phrase exactly from the "
        "spoken words. The picture comes in with the slide.",
        "Start your reply with one line: CHANGES: one sentence on the new layout. Then return only that <section>.",
        "",
        f"=== {slide_id} {t0:.1f}-{t1:.1f} s ({t1 - t0:.1f} s), {kind}",
        f"Spoken: {spoken_of(timeline, meta, compiled.get('clock'))}" + _sections_note(meta.get("sections") or []),
        "Current markup:\n" + target["raw"],
    ]
    content = [{"type": "text", "text": "The user's picture:"}, _picture_block(project, rec)]
    if still:
        content += [{"type": "text", "text": f"Still of {slide_id} as it is now:"},
                    {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                 "data": base64.b64encode(still).decode("ascii")}}]
    content.append({"type": "text", "text": "\n".join(parts)})
    blocks = _context_blocks(project, timeline) + [_plan_block(project)]
    status("picture", f"{model_label()} is laying out {slide_id} around your picture…", 0.2)

    def prog(text):
        if text.startswith("__retry__"):
            status(message=f"{model_label()}: {text[10:]}")

    res = claude_call(client, blocks + content, max_tokens=24000, progress=prog, cancel=cancel)
    project.add_usage(res["usage"])
    returned = [s for s in split_sections(res["text"]) if s["id"] == slide_id]
    if not returned or "data-pic" not in returned[0]["raw"]:
        set_picture_fit(project, slide_id, fit="error")
        raise RuntimeError("Claude's layout left out the picture spot. Press ✨ Fit again to retry.")
    merged, changed = merge_sections(current, returned[:1])
    merged, _kept = keep_host_picks(project, merged)
    m = re.search(r"CHANGES:\s*(.+)", res["text"].split("<section", 1)[0])
    summary = m.group(1).strip()[:300] if m else ""
    n = project.add_version(merged, "picture", f"Picture on {slide_id}" + (f" → {summary}" if summary else ""))
    set_picture_fit(project, slide_id, fit="done", version=n)
    log(f"🖼️ Version {n}: {slide_id} laid out around the picture (${usage_cost(res['usage']):.2f})"
        + (f": {summary}" if summary else ""))
    return {"message": f"Version {n}: {slide_id} is laid out around your picture." + (f" {summary}" if summary else ""),
            "version": n, "changed": changed}


def insert_markup(project: "Project", rec: dict) -> str:
    """The <section> a new slide shows now: the one Claude made or, for the subscribe ask and the
    credibility line, the app's own. "" for a new slide that is not made yet (its first line shows)."""
    raw = str(rec.get("html") or "").strip()
    if raw and re.search(r"<section\b[^>]*>", raw):
        return raw
    talk = rec.get("talk") or {}
    text, secs = talk.get("text") or "", float(talk.get("seconds") or 0)
    host = (rec.get("host") or {}).get("layout") or ""
    if rec.get("role") == _cred.CREDIBILITY_ROLE:
        return _cred.section_html(rec["id"], text, host=host)
    if rec.get("role") == SUBSCRIBE_ROLE:
        return subscribe_section(rec["id"], text, secs, channel=_channel_name(), host=host)
    return ""


def write_insert_slide(project: Project, client, cancel, status, log, *, iid: str, feedback: str = "",
                       still: Optional[bytes] = None, problems: Optional[list] = None) -> dict:
    """Claude makes a new slide (an insert of kind "slide") from the words the
    user typed for it, in the deck's look, next to the slides around it. The
    words are its own talk track, not part of the narration.

    With `feedback` (the notes of ✏️ Revise with Claude) or `problems` (what the layout check found) and
    a slide that is there, Claude rewrites that slide by them instead: it gets the slide's markup and,
    when given, a still of it. The slide's words and its voice stay as they are. (User, 2026-12-06: notes
    on a new slide failed with "Pick at least one slide to revise"; revise() knows only the narration's
    slides, and a new slide is kept with the inserts.)"""
    rec = next((v for v in inserts_of(project.data) if v["id"] == iid and v.get("kind") == "slide"), None)
    if rec is None:
        raise RuntimeError("That new slide is no longer there.")
    text = ((rec.get("talk") or {}).get("text") or "").strip()
    if not text:
        raise RuntimeError("Write the new slide's words first.")
    notes = (feedback or "").strip()
    found = [str(x).strip() for x in (problems or []) if str(x).strip()]
    old = insert_markup(project, rec) if (notes or found) else ""
    revising = bool(old)
    current = split_sections(project.composition())
    after = rec.get("after") or ""
    sub = rec.get("role") == SUBSCRIBE_ROLE
    if sub:
        after = project.compile().get("subscribe_after") or after
    at_start = after == INSERT_START                 # a new slide at the very beginning: nothing before it
    i = -1 if at_start else next((k for k, sec in enumerate(current) if sec["id"] == after), None)
    if i is None:
        raise RuntimeError(f"Slide {after} is not in this version.")
    compiled = project.compile()
    timeline = project.timeline()
    index = "\n".join(f"- {m['id']} {m['t0']:.1f}-{m['t1']:.1f}s {m['kind']} [{m['section']}]: {m['idea'][:160]}"
                      for m in compiled["slides"])
    first = " ".join(text.split()[:6])
    spot = "at the very beginning, before the first slide" if at_start else "right after " + after
    track = ("Its words below are NOT in the narration: the user's voice reads them as a separate track while the "
             "narration waits, then the narration goes on with the slide after it.")
    if revising:
        head = ["TASK: REVISE ONE NEW SLIDE",
                f"The user added a slide {spot} and reviewed it in the preview. {track} Rewrite the slide "
                "below to address the notes, keeping everything that already works. Its words stay as they "
                "are: change only what the slide shows."]
        asked = ["THE USER'S NOTES", notes or "(none: fix the layout problems below)", ""]
        if found:
            asked += ["Problems found: " + "; ".join(found), ""]
    else:
        head = ["TASK: WRITE ONE NEW SLIDE",
                f"The user is adding a slide {spot}. {track} Make the slide that shows these words, like the "
                "deck's other slides: a slide, or an illustrated scene (data-kind=\"scene\") when the words "
                "describe a situation better shown than listed."]
        asked = ["THE USER'S NOTES FOR THIS SLIDE", notes, ""] if notes else []
    parts = head + [
        "",
        "ITS WORDS (read by the user's voice)",
        text,
        "",
    ] + asked + ([f"THIS IS THE CHANNEL'S SUBSCRIBE ASK ({_channel_name()}): show a Subscribe button that turns into "
          "Subscribed as the words ask, the bell, and the channel's name. Never draw the YouTube logo.", ""]
         if sub else []) + [
        "RULES",
        f"- Return exactly one <section id=\"{iid}\" data-at=\"...\" data-kind=\"slide|scene\" ...>. Its data-at is "
        f"the first words of the text above (e.g. \"{first}\").",
        "- Follow every design rule and the look of the deck, like the slides around it (both shown below). Keep "
        "everything inside the 1920x1080 slide with the usual margins.",
        "- data-at on an element: an exact phrase copied from ITS WORDS above (not from the narration), or \"+1.5\" "
        "for seconds after the slide starts. Parts come in as those words are said.",
        ("- The presenter stands on the " + ({"right": "right half", "left": "left half", "pip": "bottom-right corner",
                                               "full": "whole frame"}.get((rec.get("host") or {}).get("layout"))
                                              or _WHERE.get((rec.get("host") or {}).get("layout"), ""))
         + " of this slide, speaking these words: leave that area empty, like the deck's other presenter slides "
         "(the app sets data-host). Keep it about these words only."
         if (rec.get("host") or {}).get("layout") in HOST_LAYOUTS else
         "- No presenter on this slide (no data-host). Keep it about these words only."),
        ("Start your reply with one line: CHANGES: one or two sentences on what you changed and anything that "
         "still needs the user's input. Then the <section>." if revising else
         "Start your reply with one line: CHANGES: one sentence on the slide. Then the <section>."),
        "",
    ] + ([f"=== The slide as it is now ({iid}):\n" + old, ""] if revising else []) \
      + ([] if at_start else [f"=== The slide before it ({after}):\n" + current[i]["raw"]])
    if i + 1 < len(current):
        parts.append(f"\n=== The slide after it ({current[i + 1]['id']}):\n" + current[i + 1]["raw"])
    blocks = _context_blocks(project, timeline) + [_plan_block(project, "CURRENT SLIDES\n" + index)]
    where = "at the very beginning" if at_start else f"after {after}"
    status("newslide", f"{model_label()} is {'revising' if revising else 'making'} the new slide {where}…", 0.2)

    def prog(t):
        if t.startswith("__retry__"):
            status(message=f"{model_label()}: {t[10:]}")

    content = []
    if revising and still:
        content += [{"type": "text", "text": f"Still of {iid} near its end:"},
                    {"type": "image", "source": {"type": "base64", "media_type": "image/png",
                                                 "data": base64.b64encode(still).decode("ascii")}}]
    content.append({"type": "text", "text": "\n".join(parts)})
    res = claude_call(client, blocks + content, max_tokens=24000, progress=prog, cancel=cancel)
    project.add_usage(res["usage"])
    got = split_sections(res["text"])
    sec = next((x for x in got if x["id"] == iid), got[0] if got else None)
    if sec is None:
        raise RuntimeError("Claude returned no slide. " + ("Send your notes again." if revising
                                                          else "Press ✨ Make the slide again."))
    insert_set_html(project, iid, sec["raw"])
    m = re.search(r"CHANGES:\s*(.+)", res["text"].split("<section", 1)[0])
    summary = m.group(1).strip()[:300] if m else ""
    if revising:
        log(f"✏️ New slide {iid} {where} changed by your notes (${usage_cost(res['usage']):.2f})"
            + (f": {summary}" if summary else ""))
        return {"message": f"The new slide {where} ({iid}) is changed." + (f" {summary}" if summary else ""),
                "changed": [iid], "summary": summary}
    log(f"📝 New slide {iid} {where} made (${usage_cost(res['usage']):.2f})" + (f": {summary}" if summary else ""))
    return {"message": f"The new slide {where} is ready." + (f" {summary}" if summary else "")}


def run_create(project: Project, client, *, audio_src: Path, spoken_text: str, eleven_key: str,
               pauses: Callable, logos: list, images_dir: Path, cancel, status, log,
               test: Optional[dict] = None, presenter: Optional[dict] = None,
               root: Optional[Path] = None, share: Optional[str] = None,
               visual_style: Optional[str] = None, transition_mode: Optional[str] = None) -> dict:
    """The whole first pass: prepare, (match the presenter clips,) plan,
    build. Returns the job result."""
    prepare(project, audio_src=audio_src, spoken_text=spoken_text, eleven_key=eleven_key, pauses=pauses,
            logos=logos, images_dir=images_dir, status=status, log=log, test=test)
    with project.lock:
        project.data["visual_style"] = visual_style_key(visual_style, project.data.get("visual_style"))
        project.data["transition_mode"] = transition_mode_key(
            transition_mode, project.data.get("transition_mode"))
    project.save()
    if cancel.is_set():
        raise Cancelled()
    if presenter:
        attach_host(project, presenter, root or project.dir, status, log, share)
    plan_video(project, client, cancel, status, log)
    sections = build_slides(project, client, cancel, status, log)
    n = project.add_version(sections, "build", "Test clip" if project.span() else "First build")
    compiled = project.compile()
    left = project.outstanding(compiled)
    log(f"\u2705 Explainer version {n} ready: {len(sections)} slides for "
        f"{fmt_secs(compiled['end'] - compiled['start'])}{' (test clip)' if project.span() else ''}; "
        f"{len(left)} item(s) need your input before the 4K render; Claude so far "
        f"${(project.data.get('usage') or {}).get('cost', 0):.2f}")
    return {"message": f"Version {n} ready: {len(sections)} slides", "version": n}


def _base_id(sid: str) -> str:
    m = re.match(r"^(s\d+)", sid or "")
    return m.group(1) if m else sid


def _test_notes(project: Project) -> list:
    """What the user asked for while refining (revision notes and whole-video notes)."""
    out = []
    for v in project.data.get("versions") or []:
        if v.get("kind") in ("revise", "rebuild"):
            note = (v.get("note") or "").split(" \u2192 ")[0].strip()
            if note and note not in ("Layout fixes", "Rebuilt") and note not in out:
                out.append(note)
    for n in project.data.get("notes") or []:
        if n not in out:
            out.append(n)
    return out


def place_around(slides: list, timeline: Timeline, a: float, b: float) -> tuple:
    """Where the slides planned around a test clip (a-b s) start:
    ([(t, slide)] before it, [(t, slide)] after it, ids left out), each list in
    time order. Claude lists the slides in time order, so each one's words are
    searched after the slide before it: a phrase spoken twice (an intro that
    names the chapters) lands where Claude meant it, not on its first mention."""

    def place(at, floor):
        tries = [(floor, a)] if a > 1 and floor < a else []
        tries += [(max(floor, b - 1.0), None), (max(0.0, b - 1.0), None)] + ([(0.0, a)] if a > 1 else [])
        for lo, hi in tries:
            hit = timeline.find(at, floor=lo, limit=hi)
            if hit and (hit[0] < a if hi is not None else hit[0] >= b - 0.5):
                return hit[0]
        return None

    before, after, skipped = [], [], []
    floor = 0.0
    for s in slides:
        t = place(s.get("at") or "", floor)
        if t is None:
            skipped.append(s["id"])
            continue
        (before if t < a else after).append((t, s))
        floor = max(floor, t + 0.01)
    before.sort(key=lambda x: x[0])
    after.sort(key=lambda x: x[0])
    return before, after, skipped


def extend(project: Project, client, cancel, status, log) -> dict:
    """Plan and write the rest of the video around the refined test clip,
    following its slides (as the approved look) and the user's notes."""
    span = project.span()
    if not span:
        raise RuntimeError("This video already covers the whole narration")
    current = split_sections(project.composition())
    if not current:
        raise RuntimeError("Build the test clip first")
    a, b = span
    timeline = project.timeline()
    plan = project.plan()
    counts = production_counts(project.read("script.txt"))
    host = project.presenter()
    taken = {s["id"] for s in current} | {s["id"] for s in plan.get("slides") or []}
    next_n = max([int(m.group(1)) for m in (re.match(r"^s(\d+)", i) for i in taken) if m] or [0]) + 1
    rest = max(0.0, a) + max(0.0, timeline.duration - b)
    reference = join_sections(current)
    if len(reference) > 60000:
        reference = reference[:60000] + "\n<!-- (more test slides) -->\n"
    notes = _test_notes(project)
    extra = (f"THE TEST CLIP ({a:.1f}-{b:.1f} s), REFINED AND APPROVED BY THE USER: keep these slides as they "
             "are and match their look (layouts, type sizes, colors, motion, how scenes are drawn).\n"
             "<test_slides>\n" + reference + "</test_slides>\n")
    if notes:
        extra += "\nTHE USER'S NOTES WHILE REFINING THE TEST CLIP\n" + "\n".join(f"- {x}" for x in notes) + "\n"
    where = " and ".join(x for x in (f"before it (0-{a:.1f} s)" if a > 1 else "",
                                     f"after it ({b:.1f} s to the end)" if b < timeline.duration else "") if x)
    task = f"""TASK: PLAN THE REST OF THE VIDEO
The test clip is finished: its slides are in THE PLAN and in the test slides above. Plan the rest of the narration, {where or 'around it'}, in the same style. Return JSON matching the schema.
- summary: how the rest continues the test clip's approach.
- sections: every section of the whole video in order, keeping the keys and labels the plan already has.
- slides: only the new slides, in time order, ids s{next_n:02d}, s{next_n + 1:02d} ... and none inside {a:.1f}-{b:.1f} s. at = the exact spoken words (3 to 8, copied from the timed transcript) where each starts{'; the first new slide starts at the first spoken words of the narration' if a > 1 else ''}. Each slide lasts 4 to 25 seconds (the opening, before the first chapter card: 1.5 to 3 seconds each, never static): about {max(1, round(rest / 11))} slides for {fmt_secs(rest)} of narration. kind, idea and logos as in THE PLAN; the asset slide only if the plan has none.
{_host_guide(host)}
{comprehension_plan_clause(comprehension_on(None, project.data.get("comprehension", True)))}
- logos, figures, inserts: only ones THE PLAN does not have yet.
- questions: only what blocks you. Usually empty.
- dropped: production notes in the new part you chose not to use, and why.
The script has {counts.get('scenes', 0)} GROK IMAGINE briefs, {counts.get('verify', 0)} VERIFY notes, {counts.get('on_screen', 0)} ON SCREEN notes and {counts.get('inserts', 0)} [insert] slots in all."""
    t0 = time.time()
    new_plan, usage = _plan_call(project, client, cancel, status, _context_blocks(project, timeline) + [
        _plan_block(project, extra), {"type": "text", "text": task}], "planning the rest of the video")
    _clean_plan(new_plan, bool(host), taken)
    before, after, skipped = place_around(new_plan.get("slides") or [], timeline, a, b)
    if not before and not after:
        raise RuntimeError("Claude's plan for the rest had no slides outside the test clip. Try again.")
    if skipped:
        log(f"\u26a0\ufe0f Left out {len(skipped)} planned slide(s) whose start words fall inside the test clip "
            f"or were not found: {', '.join(skipped)}", "warning")
    merged = dict(plan)
    merged["slides"] = [s for _t, s in before] + list(plan.get("slides") or []) + [s for _t, s in after]
    labels = {x.get("key"): x for x in plan.get("sections") or []}
    secs = [labels.get(x.get("key"), x) for x in new_plan.get("sections") or []]
    secs += [x for x in plan.get("sections") or [] if x.get("key") not in {y.get("key") for y in secs}]
    merged["sections"] = secs
    for k in ("logos", "figures", "inserts"):
        have = {x.get("key") for x in plan.get(k) or []}
        merged[k] = list(plan.get(k) or []) + [x for x in new_plan.get(k) or [] if x.get("key") not in have]
    for k in ("questions", "dropped"):
        merged[k] = list(plan.get(k) or []) + [x for x in new_plan.get(k) or [] if x not in (plan.get(k) or [])]
    merged["summary"] = ((plan.get("summary") or "") + " " + (new_plan.get("summary") or "")).strip()
    log(f"\U0001f5fa\ufe0f Plan for the rest ready in {time.time() - t0:.0f}s: {len(before)} slide(s) before and "
        f"{len(after)} after the test clip (${usage_cost(usage):.2f})")
    old_plan, old_current = project.read("plan.json"), project.data.get("current")
    project.write("plan.json", json.dumps(merged, indent=1, ensure_ascii=False))
    project.data["span"] = None
    project.save()
    pre_ids = {s["id"] for _t, s in before}

    def combine(new):
        return ([s for s in new if _base_id(s["id"]) in pre_ids] + current
                + [s for s in new if _base_id(s["id"]) not in pre_ids])

    try:
        new = build_slides(project, client, cancel, status, log, feedback="\n".join(f"- {x}" for x in notes),
                           only=pre_ids | {s["id"] for _t, s in after}, extra=extra, combine=combine,
                           notes_label="THE USER'S NOTES WHILE REFINING THE TEST CLIP (apply them here where they fit)",
                           kind="extend")
    except BaseException:
        if project.data.get("current") == old_current:
            # Nothing was saved: put the test clip back the way it was.
            project.write("plan.json", old_plan)
            project.data["span"] = [a, b]
            project.save()
        raise
    n = project.add_version(combine(new), "extend", f"Built the rest of the video: {len(new)} new slides "
                                                    f"around the test clip")
    log(f"\U0001f9e9 Explainer version {n}: the whole video ({len(new)} new + {len(current)} test slides); "
        f"Claude so far ${(project.data.get('usage') or {}).get('cost', 0):.2f}")
    return {"message": f"Version {n} ready: the whole video ({len(new) + len(current)} slides)", "version": n}


def narration_order(sections: list, timeline: Timeline, plan: dict, first: float = 0.0) -> list:
    """The slides sorted by where their start words are spoken. A phrase can be
    spoken more than once (an intro that names the chapters), so each slide is
    searched after the one before it, taking the plan's sections in order, and
    only then sorted by time. Slides whose words are not found stay after the
    slide they follow."""
    plan_slides = {s.get("id"): s for s in plan.get("slides") or []}
    sec_rank = {x.get("key"): k for k, x in enumerate(plan.get("sections") or [])}

    def info(s):
        p = plan_slides.get(s["id"]) or plan_slides.get(_base_id(s["id"])) or {}
        return s["attrs"].get("data-at") or p.get("at") or "", s["attrs"].get("data-section") or p.get("section") or ""

    prior = sorted(range(len(sections)), key=lambda k: (sec_rank.get(info(sections[k])[1], len(sec_rank)), k))
    when, floor = {}, first
    for k in prior:
        phrase = info(sections[k])[0]
        hit = (timeline.find(phrase, floor=floor) or timeline.find(phrase, floor=first)) if phrase else None
        if hit is not None:
            when[k] = hit[0]
            floor = max(floor, hit[0] + 0.01)
    keyed, last = [], first
    for k in prior:
        last = when.get(k, last)
        keyed.append((last, len(keyed), k))
    return [sections[k] for _t, _n, k in sorted(keyed)]


def order_slides(project: Project) -> Optional[int]:
    """Put the slides back in narration order without asking Claude: a new
    version (and the plan in the same order), or None when they already are."""
    sections = split_sections(project.composition())
    plan = project.plan()
    span = project.span()
    ordered = narration_order(sections, project.timeline(), plan, first=span[0] if span else 0.0)
    if [s["id"] for s in ordered] == [s["id"] for s in sections]:
        return None
    moved = sum(1 for x, y in zip(ordered, sections) if x["id"] != y["id"])
    rank: dict = {}
    for k, s in enumerate(ordered):
        rank.setdefault(s["id"], k)
        rank.setdefault(_base_id(s["id"]), k)
    if plan.get("slides"):
        plan["slides"].sort(key=lambda s: rank.get(s.get("id"), len(rank)))
        project.write("plan.json", json.dumps(plan, indent=1, ensure_ascii=False))
    return project.add_version(ordered, "order", f"Slides put back in narration order ({moved} moved)")


def _host_tag(sec: dict, layout: str, frame: str = "") -> dict:
    """The section with its data-host and data-frame set; layout "" takes the presenter off."""
    tag = re.match(r"<section\b[^>]*>", sec["raw"], re.I).group(0)
    new_tag = re.sub(r"\sdata-(?:host|frame)\s*=\s*(\"[^\"]*\"|'[^']*'|[^\s>]+)", "", tag, flags=re.I)
    if layout:
        new_tag = new_tag[:-1].rstrip() + f' data-host="{layout}"' + (f' data-frame="{frame}"' if frame else "") + ">"
    return {**sec, "raw": new_tag + sec["raw"][len(tag):], "attrs": _first_tag_attrs(new_tag)}


def mark_refit(raw: str, picks: Optional[dict]) -> str:
    """Slides the user took the presenter off get data-refit="1".

    Claude laid such a slide out around the presenter (all of it in one
    half). The runtime then measures what is on the slide and scales it up
    to fill the frame; a slide that already fills the frame stays as it is.
    """
    off = {sid for sid, pick in (picks or {}).items() if not split_layout((pick or {}).get("host"))[0]}
    if not off or not raw:
        return raw

    def tag(m):
        t = m.group(0)
        sid = re.search(r'\sid\s*=\s*["\']([^"\']+)["\']', t)
        if not sid or sid.group(1) not in off or re.search(r"\sdata-(?:host|refit)\s*=", t, re.I):
            return t
        return t[:-1].rstrip() + ' data-refit="1">'

    return re.sub(r"<section\b[^>]*>", tag, raw, flags=re.I)


def _words_key(text: Optional[str]) -> str:
    return " ".join(re.findall(r"[a-z0-9']+", (text or "").lower()))


def keep_host_picks(project: Project, sections: list, same_slides: bool = True) -> "tuple[list, list]":
    """Sections Claude wrote, with the presenter put back where the user
    placed it on a slide (or kept off where the user took it off).

    The picks are the user's own choices from a slide's presenter menu, by
    slide id. With `same_slides` False (a new plan, so an id may name another
    moment) a pick holds only where that slide still starts on the same words.
    Returns (sections, ids put back)."""
    picks = project.data.get("host_picks") or {}
    out, fixed = [], []
    for sec in sections:
        pick = picks.get(sec["id"])
        if pick and (same_slides or _words_key(sec["attrs"].get("data-at")) == _words_key(pick.get("at"))):
            want = split_layout(pick.get("host"))
            have = split_layout(layout_key(sec["attrs"].get("data-host"), sec["attrs"].get("data-frame")))
            if want != have:
                sec = _host_tag(sec, *want)
                fixed.append(sec["id"])
        out.append(sec)
    return out, fixed


def _pick_note(pick: Optional[dict]) -> str:
    """The user's presenter pick on a slide, for Claude's revision brief."""
    if not pick:
        return ""
    layout, frame = split_layout(pick.get("host"))
    if not layout:
        return "PRESENTER: the user took the presenter off this slide. No data-host."
    where = _WHERE[layout] + {"laptop": " on a laptop", "monitor": " on a computer screen"}.get(frame, "")
    if layout in SPOT_BOXES:
        x, y, w, h = SPOT_BOXES[layout]
        where += f", x {x}-{x + w}, y {y}-{y + h}"
    return (f"PRESENTER: the user placed the presenter on this slide ({where}). Keep data-host=\"{layout}\""
            + (f" data-frame=\"{frame}\"" if frame else "") + " on the section and lay the slide out around it, "
            + (f"keeping x {DEVICE_BOX[0]}-{DEVICE_BOX[0] + DEVICE_BOX[2]}, y {DEVICE_BOX[1]}-{DEVICE_BOX[1] + DEVICE_BOX[3]} "
               "clear for the device, " if frame else "")
            + "following the Presenter rules. Never remove it, even where the script's notes say no presenter. "
            "If this is an illustrated scene, make it a slide (data-kind=\"slide\") with the art clear of the "
            "presenter's area.")


def set_slide_host(project: Project, sid: str, layout: str) -> int:
    """Show the presenter on a slide (or not) without asking Claude: a new
    version with that slide's data-host changed. "pip:laptop" and
    "pip:monitor" put the corner window inside that device (data-frame).
    The choice is saved as the user's pick, so a revision or a rebuild puts
    it back if Claude drops it."""
    layout, frame = split_layout(layout)
    sections = split_sections(project.composition())
    target = next((s for s in sections if s["id"] == sid), None)
    if target is None:
        raise RuntimeError(f"No slide {sid}")
    target.update(_host_tag(target, layout, frame))
    with project.lock:
        # The user's own choice: revisions and rebuilds keep it (keep_host_picks).
        project.data.setdefault("host_picks", {})[sid] = {"host": layout_key(layout, frame) or "none",
                                                          "at": target["attrs"].get("data-at") or ""}
    plan = project.plan()
    for s in plan.get("slides") or []:
        if s.get("id") == sid:
            s["host"] = layout or "none"
            if frame:
                s["frame"] = frame
            else:
                s.pop("frame", None)
            project.write("plan.json", json.dumps(plan, indent=1, ensure_ascii=False))
    return project.add_version(sections, "layout", f"{sid}: presenter {layout_key(layout, frame) or 'off'}")


def rebuild(project: Project, client, cancel, status, log, *, feedback: str, replan: bool) -> dict:
    """Whole-video revision: optionally re-plan, then rewrite every slide."""
    if replan:
        notes = project.data.setdefault("notes", [])
        if feedback and feedback not in notes:
            notes.append(feedback)
        plan_video(project, client, cancel, status, log)
    sections = build_slides(project, client, cancel, status, log, feedback=feedback, kind="rebuild")
    sections, kept = keep_host_picks(project, sections, same_slides=not replan)
    if kept:
        log(f"\U0001f9d1\u200d\U0001f4bc Explainer: presenter put back where you placed it: {', '.join(kept)}")
    n = project.add_version(sections, "rebuild", feedback or "Rebuilt")
    log(f"\u267b\ufe0f Explainer version {n}: every slide rewritten ({len(sections)} slides)")
    return {"message": f"Version {n} ready: {len(sections)} slides", "version": n}


def regenerate_test(project: Project, client, cancel, status, log, *, start: float, minutes: float,
                    notes: str = "") -> dict:
    """A fresh take on the test clip in the same project: a new plan and new
    slides (a new version), for the same stretch of narration or a new one.
    Logos, images, clips, figure values and presenter sections stay; a clip
    that was on a slide moves to the new slide playing at the same moment."""
    span = pick_span(project.timeline(), float(start), float(minutes) * 60)
    if span is None:
        raise RuntimeError("That test clip would cover the whole narration. Pick a shorter one, "
                           "or build the rest of the video instead.")
    placed, anchors = {}, {}
    try:
        old = {m["id"]: m for m in project.compile().get("slides") or []}
        for c in load_youtube(project.data)["clips"]:
            m = old.get(c.get("slide") or "")
            if m:
                placed[c["id"]] = (float(m["t0"]) + float(m["t1"])) / 2
        # A video slide follows the slide that ends where it starts (narration time).
        for v in inserts_of(project.data):
            m = old.get(v.get("after") or "")
            if m:
                anchors[v["id"]] = slide_narr_end(m, project.compile().get("clock"))
    except Exception:  # noqa: BLE001 - nothing to carry over
        placed, anchors = {}, {}
    was = project.span()
    with project.lock:
        project.data["span"] = list(span)
        if notes:
            kept = project.data.setdefault("notes", [])
            if notes not in kept:
                kept.append(notes)
    project.save()
    moved = "" if was and abs(was[0] - span[0]) < 0.5 and abs(was[1] - span[1]) < 0.5 \
        else f" (was {fmt_secs(was[0])}\u2013{fmt_secs(was[1])})" if was else ""
    log(f"\U0001f501 Explainer: regenerating the test clip {fmt_secs(span[0])}\u2013{fmt_secs(span[1])}{moved}")
    plan_video(project, client, cancel, status, log)
    sections = build_slides(project, client, cancel, status, log, feedback=notes, kind="rebuild")
    sections, kept_host = keep_host_picks(project, sections, same_slides=False)
    if kept_host:
        log(f"\U0001f9d1\u200d\U0001f4bc Explainer: presenter put back where you placed it: {', '.join(kept_host)}")
    n = project.add_version(sections, "rebuild", f"Test clip regenerated, {fmt_secs(span[0])}\u2013{fmt_secs(span[1])}"
                            + (f": {notes}" if notes else ""))
    if anchors:
        fresh = project.compile()
        lag_clock = fresh.get("clock")
        real = [m for m in fresh.get("slides") or [] if not m.get("insert")]

        def follow(items):
            for v in items:
                at = anchors.get(v["id"])
                if at is None or not real:
                    continue
                # The slide whose end (in narration time) is nearest the old one.
                v["after"] = min(real, key=lambda m: abs(slide_narr_end(m, lag_clock) - at))["id"]
        _inserts_mutate(project, follow)
    if placed:
        new = project.compile().get("slides") or []

        def move(bundle):
            for c in bundle["clips"]:
                if c["id"] in placed:
                    at = placed[c["id"]]
                    hit = next((m["id"] for m in new if m["t0"] <= at < m["t1"]), "")
                    c["slide"] = hit
        _yt_mutate(project, move)
    log(f"\U0001f501 Explainer version {n}: test clip regenerated ({len(sections)} slides)")
    return {"message": f"Version {n} ready: the test clip regenerated, {len(sections)} slides", "version": n}


def _safe_name(text: str) -> str:
    return re.sub(r"[^A-Za-z0-9]+", "_", text or "Explainer").strip("_")[:60] or "Explainer"


def end_times(compiled: dict) -> dict:
    """slide id -> a time when the slide is fully built and alone on screen."""
    return {m["id"]: round(max(m["t0"] + 0.45, m["t1"] - 0.05), 3) for m in compiled["slides"]}


# ---------------------------------------------------------------------------
# 🙈 Hidden scenes (user, 2026-12-06: "I need to be able to hide a scene completely so it just skips ahead
# and if I do the final render 4K it won't render hidden slides"). A hidden scene stays in the project with
# everything on it; one click shows it again. The video's own clock is not changed: the stretch a hidden
# scene takes is simply never played and never rendered, and its part of the narration goes with it.
#   - The preview and the render pages are made without the hidden scenes' sections (visible_compiled), so
#     a scene comes in from the visible scene before it, never from a hidden one.
#   - The preview's player jumps over the hidden stretches (the page gets them as hidden_ranges).
#   - A sample clip, the review cut and the 4K final are rendered as the visible stretches and joined
#     (render_spans): no frame of a hidden scene is drawn, and the sound eases over each join.
# One slide's own clip (⬇️ Clip) is still made when asked, hidden or not.
# ---------------------------------------------------------------------------
HIDE_JOIN_FADE = 0.012      # s: the sound eases out and in at a join, so the cut makes no click
HIDE_MIN_SPAN = 0.2         # s: a visible stretch shorter than this between hidden scenes is left out too


def hidden_slides_of(data: Optional[dict]) -> list:
    """The ids of the scenes the user hid, in the order they were hidden."""
    raw = (data or {}).get("hidden_slides") if isinstance(data, dict) else None
    out = []
    for x in raw or []:
        if isinstance(x, str) and x and x not in out:
            out.append(x)
    return out


def can_hide(meta: Optional[dict]) -> bool:
    """A slide of the narration, a video slide or a new slide. Not the intro, the end clip, the credibility
    line or the subscribe ask: each of those has its own switch."""
    if not meta:
        return False
    if not meta.get("insert"):
        return True
    return (str(meta.get("id") or "").startswith("vi_") and not meta.get("role")
            and (meta.get("kind") == "video" or bool(meta.get("new_slide"))))


def set_slides_hidden(project: "Project", ids: list, hidden: bool = True) -> list:
    """Hide these scenes, or show them again. Returns the ids hidden now. No new version: the slides are
    as they were, so the approval of this version stays."""
    ids = [str(i) for i in ids or [] if str(i)]
    if hidden:
        metas = {str(m.get("id")): m for m in project.compile().get("slides") or []}
        for i in ids:
            if i not in metas:
                raise ValueError("That slide is not in this version.")
            if not can_hide(metas[i]):
                raise ValueError(f"{i} has its own on/off switch (the intro, the end clip and the subscribe ask "
                                 "are turned off where they are set up).")
    with project.lock:
        now = [i for i in hidden_slides_of(project.data) if i not in ids] + (ids if hidden else [])
        project.data["hidden_slides"] = list(dict.fromkeys(now))
        project.save()
        return list(project.data["hidden_slides"])


def deleted_slides_of(data: Optional[dict]) -> list:
    """The ids of the scenes the user deleted (each is hidden too, so nothing plays or renders it)."""
    raw = (data or {}).get("deleted_slides") if isinstance(data, dict) else None
    out = []
    for x in raw or []:
        if isinstance(x, str) and x and x not in out:
            out.append(x)
    return out


def set_slides_deleted(project: "Project", ids: list, deleted: bool = True) -> list:
    """🗑 Delete scenes of the narration, or put them back (user, 2026-12-08: "I should be able to not only hide
    but delete a scene"). A deleted scene is out of the video like a hidden one (the preview skips it, the
    renders leave it and its part of the narration out) and it is also out of the scene strip and the scene
    list. Its slide stays in the version, so putting it back, or ↶ Undo, brings it back whole. A video slide
    or a new slide is deleted with insert_remove. Returns the ids deleted now."""
    ids = [str(i) for i in ids or [] if str(i)]
    if deleted:
        metas = {str(m.get("id")): m for m in project.compile().get("slides") or []}
        for i in ids:
            if i not in metas:
                raise ValueError("That slide is not in this version.")
            if metas[i].get("insert") or not can_hide(metas[i]):
                raise ValueError(f"{i} is not a slide of the narration: remove it where it is set up.")
        live = [i for i, m in metas.items() if not m.get("insert") and i not in deleted_slides_of(project.data)]
        if not [i for i in live if i not in ids]:
            raise ValueError("A video needs at least one scene.")
    with project.lock:
        gone = [i for i in deleted_slides_of(project.data) if i not in ids] + (ids if deleted else [])
        hid = [i for i in hidden_slides_of(project.data) if i not in ids] + (ids if deleted else [])
        project.data["deleted_slides"] = list(dict.fromkeys(gone))
        project.data["hidden_slides"] = list(dict.fromkeys(hid))
        project.save()
        return list(project.data["deleted_slides"])


# A cut at a hidden scene lands on a quiet moment (user, 2026-12-08: "when slides are hidden there is sometimes
# an audio artifact that peaks through - make sure those are removed or faded out as I don't want them in final
# render"). A slide starts 0.35 s before its first word, and the last word of the slide before it often runs
# about 0.1 s past that point. Cut exactly there, the visible scene after a hidden one began with the end of
# the hidden scene's last word, and the visible scene before one lost the end of its own last word. So:
#   - the END of a hidden stretch moves on to where that word has ended, the first quiet moment, at most
#     QUIET_REACH on (hidden_ranges: the preview and every render);
#   - at its START the picture is cut where it was (a scene drawn past its end goes dark), and a render lets
#     the visible scene's last word end over the join (join_tails, build_join_cmd).
# Nothing moves when it is quiet at the cut, when the sound does not stop within reach (speech that runs on),
# or beside a video slide, the intro or the end clip (what plays there is not the narration).
QUIET_DB = -52.0            # dBFS (10 ms RMS): under this the narration is silent
QUIET_RUN = 0.04            # s it stays under it
QUIET_REACH = 0.30          # s: no cut moves more than this (a slide's first word comes 0.35 s after its start)
_QUIET_CACHE: dict = {}


def quiet_after(path: str, n: float) -> float:
    """How long after narration second `n` the sound playing there takes to end: 0 when it is quiet at `n`,
    when it does not end within QUIET_REACH, or when the file cannot be read. Cached per file and moment."""
    try:
        key = (path, os.stat(path).st_mtime_ns, round(float(n), 2))
    except OSError:
        return 0.0
    if key in _QUIET_CACHE:
        return _QUIET_CACHE[key]
    got = 0.0
    try:
        raw = subprocess.run(["ffmpeg", "-v", "error", "-ss", f"{max(0.0, float(n)):.3f}",
                              "-t", f"{QUIET_REACH + QUIET_RUN + 0.02:.3f}", "-i", path, "-ac", "1", "-ar", "16000",
                              "-f", "s16le", "-"], capture_output=True, timeout=30).stdout
        import array
        pcm = array.array("h")
        pcm.frombytes(raw[:len(raw) // 2 * 2])
        step = 160                                   # 10 ms
        thr = 32768.0 * 10 ** (QUIET_DB / 20.0)
        quiet = [math.sqrt(sum(x * x for x in pcm[i:i + step]) / step) < thr
                 for i in range(0, len(pcm) - step + 1, step)]
        need = max(1, int(round(QUIET_RUN / 0.01)))
        if quiet and not all(quiet[:2]):
            for i in range(0, len(quiet) - need + 1):
                if all(quiet[i:i + need]):
                    got = round(i * 0.01 + 0.01, 3) if i * 0.01 <= QUIET_REACH else 0.0
                    break
    except Exception:  # noqa: BLE001 - not read: the cut stays where it was
        got = 0.0
    if len(_QUIET_CACHE) > 4000:
        _QUIET_CACHE.clear()
    _QUIET_CACHE[key] = got
    return got


def _quiet_shift(compiled: dict, t: float) -> float:
    """How far the cut at video second `t` moves on, to the end of the word the narration is saying there."""
    path = (compiled or {}).get("narration_file") or ""
    clock = (compiled or {}).get("clock") or {}
    if not path or not os.path.isfile(path):
        return 0.0
    for g in clock.get("gaps") or []:               # beside a hold, or in one: not the narration's sound
        try:
            if float(g["wall0"]) - QUIET_REACH - 0.05 <= t <= float(g["wall1"]) + 0.4:
                return 0.0
        except (KeyError, TypeError, ValueError):
            return 0.0
    n = float(t) - narr_lag(clock, t)
    if n < 0 or n > float(clock.get("narr_end") or 1e9):
        return 0.0
    return quiet_after(path, n)


def hidden_ranges(compiled: dict, hidden: Optional[list]) -> list:
    """The stretches of the video (on its own clock) the hidden scenes take, joined where they touch, each
    ending on a quiet moment of the narration (see quiet_after)."""
    want = set(hidden or [])
    spans = sorted((float(m["t0"]), float(m["t1"])) for m in (compiled or {}).get("slides") or []
                   if str(m.get("id")) in want and can_hide(m) and float(m["t1"]) - float(m["t0"]) > 0.001)
    out: list = []
    for a, b in spans:
        if out and a <= out[-1][1] + 0.02:
            out[-1][1] = max(out[-1][1], b)
        else:
            out.append([a, b])
    end = float((compiled or {}).get("end") or 0)
    moved: list = []
    for a, b in out:
        a2, b2 = a, b + _quiet_shift(compiled, b)
        if end and b2 > end:
            b2 = b
        if b2 - a2 < 0.05:
            a2, b2 = a, b
        if moved and a2 <= moved[-1][1] + 0.02:
            moved[-1][1] = max(moved[-1][1], b2)
        else:
            moved.append([a2, b2])
    return [(round(a, 3), round(b, 3)) for a, b in moved]


JOIN_TAIL_MAX = 0.25        # s: the most of a last word that is carried over a join
JOIN_TAIL_LAP = 0.012       # s: it comes in under the part's own fade out


def join_tails(compiled: dict, spans: list, seconds: list) -> list:
    """For each rendered part but the last: the end of the word the narration is saying where the part is cut
    ({"n": narration second it goes on from, "d": how long}), or None when it is quiet there. A part's sound
    ends `seconds` after its start, so that is where the word goes on."""
    clock = (compiled or {}).get("clock") or {}
    out = []
    for (a, b), secs in list(zip(spans, seconds))[:-1]:
        d = min(JOIN_TAIL_MAX, _quiet_shift(compiled, float(b)))
        end = float(a) + float(secs)
        out.append({"n": round(end - narr_lag(clock, end - 0.001), 3), "d": round(d, 3)} if d >= 0.03 else None)
    return out


def visible_spans(compiled: dict, hidden: Optional[list], a: Optional[float] = None,
                  b: Optional[float] = None) -> list:
    """The stretches of [a, b] (the whole video by default) that are not hidden, in order."""
    first, last = float(compiled.get("start") or 0), float(compiled.get("end") or 0)
    a = first if a is None else max(first, float(a))
    b = last if b is None else min(last, float(b))
    out, pos = [], a
    for h0, h1 in hidden_ranges(compiled, hidden):
        if h1 <= pos or h0 >= b:
            continue
        if h0 - pos >= HIDE_MIN_SPAN:
            out.append((round(pos, 3), round(h0, 3)))
        pos = max(pos, h1)
    if b - pos >= HIDE_MIN_SPAN:
        out.append((round(pos, 3), round(b, 3)))
    return out


def visible_seconds(compiled: dict, hidden: Optional[list]) -> float:
    return round(sum(b - a for a, b in visible_spans(compiled, hidden)), 3)


def out_time(ranges: list, t: float) -> float:
    """A time on the video's own clock as a time in the finished file, which has the hidden stretches cut
    out (a time inside a hidden stretch is the cut itself)."""
    t = float(t)
    return round(t - sum(min(t, h1) - h0 for h0, h1 in ranges or [] if t > h0), 3)


def visible_compiled(compiled: dict, hidden: Optional[list]) -> dict:
    """The compiled video without the hidden scenes' sections and list entries; times are not changed. The
    same object when nothing in it is hidden. The cached compile is not touched."""
    want = {str(m.get("id")) for m in (compiled or {}).get("slides") or []
            if str(m.get("id")) in set(hidden or []) and can_hide(m)}
    if not want:
        return compiled
    html = compiled.get("html") or ""
    for sid in want:
        html = re.sub(r'<section\b(?=[^>]*\bid="' + re.escape(sid) + r'")[^>]*>[\s\S]*?</section>\s*', "", html, count=1)
    return {**compiled, "slides": [m for m in compiled["slides"] if str(m.get("id")) not in want], "html": html}


def join_host_windows(compiled: dict, ranges: list) -> dict:
    """The presenter stays under her slide while the scene after a hidden stretch comes in (user, 2026-12-09,
    of a 4K final: "the transitions are adding static and noisy artifacts"). Her window runs a little past
    her slide's end, so she is still there while the next scene's effect plays. With the next scenes hidden,
    that tail lay inside the hidden stretch: the effect then turned from a black frame, and the grain an
    effect draws over the picture showed on the black as white specks. Each window cut by the start of a
    hidden stretch gets its tail back after the stretch, as one held frame: the last one before the cut.
    The same object when there is nothing to add."""
    wins = list((compiled or {}).get("host_windows") or [])
    add = []
    for h0, h1 in ranges or []:
        for w in wins:
            if w.get("pending") or w.get("still") is not None:
                continue
            t0, t1 = float(w.get("t0") or 0), float(w.get("t1") or 0)
            if not (t0 < h0 - 0.2 and h0 - 0.02 <= t1 <= h1 + 0.02) or t1 - h0 < 0.04:
                continue
            a, b = float(h1), float(h1) + (t1 - float(h0))
            # (to the end of the effect the scene after the stretch comes in with, when that is longer)
            nxt = next((m for m in sorted((compiled or {}).get("slides") or [], key=lambda m: float(m.get("t0") or 0))
                        if float(m.get("t0") or 0) >= float(h1) - QUIET_REACH - 0.06), None)
            if nxt is not None and float(nxt.get("t0") or 0) <= float(h1) + 0.06:
                b = max(b, float(nxt.get("t0") or 0) + float(nxt.get("fx_dur") or 0) + 0.1)
            if any(float(x.get("t0") or 0) < b and float(x.get("t1") or 0) > a for x in wins):
                continue                             # (the scene after the stretch has her itself)
            # (her last frame before the cut, held: the words she went on to say are hidden, and with her
            # footage running on she mouthed them under the next scene's narration. User, 2026-12-09: "you
            # can see her talking to different words as the next scene begins to play")
            # (narr_lag moved with the cut all the same: the check for missing footage reads the window by it)
            add.append({**w, "t0": round(a, 3), "t1": round(b, 3), "join": True,
                        "narr_lag": round(float(w.get("narr_lag") or 0) + float(h1) - float(h0), 3),
                        "still": round(max(0.0, float(h0) - float(w.get("narr_lag") or 0) - 1.0 / FPS), 3)})
    if not add:
        return compiled
    return {**compiled, "host_windows": sorted(wins + add, key=lambda x: float(x.get("t0") or 0))}


def _video_fingerprint(path: Path) -> str:
    """What two parts must share to be joined without encoding the picture again: the codec, its own header
    (the parameter sets), the size, the pixel format and the frame rate. "" when it cannot be read."""
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_data_hash", "sha256",
                            "-show_entries", "stream=codec_name,profile,level,width,height,pix_fmt,r_frame_rate,"
                            "extradata_hash", "-of", "json", str(path)], capture_output=True, text=True, timeout=60)
        st = (json.loads(r.stdout or "{}").get("streams") or [{}])[0]
    except Exception:  # noqa: BLE001 - not read: the join encodes the picture again to be safe
        return ""
    if not st.get("extradata_hash"):
        return ""
    return json.dumps([st.get(k) for k in ("codec_name", "profile", "level", "width", "height", "pix_fmt",
                                           "r_frame_rate", "extradata_hash")])


def build_join_cmd(parts: list, seconds: list, out: Path, listing: Path, tails: Optional[list] = None,
                   narration: Optional[Path] = None) -> list:
    """ffmpeg: the parts one after another. The pictures are copied as they are. Each part's sound is made
    exactly as long as its picture (nothing drifts over many joins), eased out and in over HIDE_JOIN_FADE
    at the joins, and encoded once, like a single render's sound. `tails` (join_tails) lets a word that was
    being said at a cut end over the start of the next part, read from `narration`."""
    listing.write_text("".join(f"file '{p}'\n" for p in parts), encoding="utf-8")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", str(listing)]
    chains, last = [], len(parts) - 1
    for i, (part, secs) in enumerate(zip(parts, seconds)):
        cmd += ["-i", str(part)]
        f = HIDE_JOIN_FADE
        ease = (f",afade=t=in:st=0:d={f:.3f}" if i else "") + \
               (f",afade=t=out:st={max(0.0, secs - f):.3f}:d={f:.3f}" if i < last else "")
        chains.append(f"[{i + 1}:a]aresample=48000,apad,atrim=duration={secs:.4f}{ease},asetpts=PTS-STARTPTS[a{i}]")
    carried = [(i, t) for i, t in enumerate(tails or []) if t and narration and i < last]
    chains.append("".join(f"[a{i}]" for i in range(len(parts)))
                  + f"concat=n={len(parts)}:v=0:a=1[{'acat' if carried else 'aout'}]")
    for k, (i, t) in enumerate(carried):
        lap, d = JOIN_TAIL_LAP, float(t["d"])
        cmd += ["-ss", f"{max(0.0, float(t['n']) - lap):.3f}", "-t", f"{d + lap:.3f}", "-i", str(narration)]
        at = int(round((sum(seconds[:i + 1]) - lap) * 1000))
        chains.append(f"[{len(parts) + 1 + k}:a]aresample=48000,aformat=channel_layouts=stereo,"
                      f"afade=t=in:st=0:d={lap:.3f},afade=t=out:st={max(0.0, d + lap - 0.03):.3f}:d=0.030,"
                      f"adelay={at}|{at}[t{k}]")
    if carried:
        chains.append("[acat]" + "".join(f"[t{k}]" for k in range(len(carried)))
                      + f"amix=inputs={len(carried) + 1}:duration=first:normalize=0[aout]")
    return cmd + ["-filter_complex", ";".join(chains), "-map", "0:v:0", "-map", "[aout]", "-c:v", "copy",
                  "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-movflags", "+faststart", str(out)]


def join_parts(parts: list, seconds: list, out: Path, *, crf: int, tails: Optional[list] = None,
               narration: Optional[Path] = None) -> Path:
    """Join rendered parts into one file. Parts that went through different encoders (one had clips laid on,
    another had none) cannot be copied end to end, so those are encoded once more with the encoder the
    others used; parts that match are copied."""
    parts = [Path(p) for p in parts]
    prints = [_video_fingerprint(p) for p in parts]
    if len(set(prints)) > 1 or not prints[0]:
        same = parts[0].with_name(parts[0].stem + "_same.mp4")
        _run(_reencode_cmd(parts[0], same, crf))
        ref = _video_fingerprint(same)
        fixed = [same]
        for part, fp in zip(parts[1:], prints[1:]):
            if fp and fp == ref:
                fixed.append(part)
                continue
            again = part.with_name(part.stem + "_same.mp4")
            _run(_reencode_cmd(part, again, crf))
            fixed.append(again)
        parts = fixed
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    _run(build_join_cmd(parts, seconds, tmp, parts[0].with_name("parts.txt"), tails, narration))
    tmp.replace(out)
    return out


def _reencode_cmd(src: Path, dst: Path, crf: int) -> list:
    """One part encoded again with the encoder a part with clips gets (build_overlay_cmd), sound kept."""
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src), "-map", "0:v:0", "-map", "0:a?",
            "-c:v", "libx264", "-preset", "veryfast", "-crf", str(int(crf)), "-pix_fmt", "yuv420p",
            "-c:a", "copy", str(dst)]


# A breath before the end clip when the scenes before it are hidden (user, 2026-12-08: "make sure there is a
# pause right before the end clip so its a smoother transition in case I'm hiding slides"). With its last
# scenes hidden, a video went from the middle of a thought straight into the end clip. The last picture
# before the cut is held for END_CLIP_PAUSE seconds with no sound (the last word ends over it), then the end clip.
END_PAUSE = 0.8
JOIN_PAUSE = 0.35           # the breath at a cut where scenes were left out (the preview holds the same: XV_JOIN_MS)


def end_pause_joins(compiled: dict, spans: list) -> list:
    """The joins (index of the part before) where the next part is the end clip and something hidden lies
    between: a pause goes there."""
    end = ((compiled or {}).get("clock") or {}).get("end") or {}
    try:
        wall0 = float(end["wall0"])
    except (KeyError, TypeError, ValueError):
        return []
    return [k for k in range(len(spans) - 1)
            if abs(float(spans[k + 1][0]) - wall0) <= 0.4 and float(spans[k][1]) < wall0 - 0.05]


def build_hold_cmd(still: Path, out: Path, seconds: float, crf: int) -> list:
    """ffmpeg: one picture held for `seconds` with no sound, encoded like a rendered part (_x264_cmd), so the
    join can copy it."""
    return ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-loop", "1", "-framerate", str(FPS), "-i", str(still),
            "-f", "lavfi", "-i", "anullsrc=channel_layout=stereo:sample_rate=48000", "-t", f"{float(seconds):.4f}",
            "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
            "-c:v", "libx264", "-preset", "faster", "-crf", str(int(crf)),
            "-x264-params", "aq-mode=3:rc-lookahead=12", "-threads", "3",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709",
            "-c:a", "aac", "-b:a", "192k", "-shortest", str(out)]


def hold_part(part: Path, crf: int, seconds: float = END_PAUSE) -> Path:
    """A part that holds `part`'s last picture for `seconds`, silent."""
    part = Path(part)
    still = part.with_name(part.stem + "_last.png")
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-sseof", "-0.5", "-i", str(part), "-an",
          "-update", "1", "-frames:v", "600", str(still)])          # every frame of the last half second: the last one stays
    out = part.with_name(part.stem + "_hold.mp4")
    _run(build_hold_cmd(still, out, seconds, crf))
    return out


def render_spans(project: "Project", page: Path, spans: list, *, scale: float, crf: int, out: Path,
                 status: Callable, cancel: threading.Event, label: str, progress_span=(0.0, 1.0),
                 host: Optional[dict] = None) -> Path:
    """render_video for the visible stretches of a video with hidden scenes: each stretch is rendered on
    its own (its clips, its presenter and its sound as in any render) and they are joined in order. One
    stretch is a plain render_video."""
    spans = [(float(a), float(b)) for a, b in spans]
    if len(spans) == 1:
        return render_video(project, page, start=spans[0][0], end=spans[0][1], scale=scale, crf=crf, out=out,
                            status=status, cancel=cancel, label=label, progress_span=progress_span, host=host)
    lo, hi = progress_span
    total = sum(b - a for a, b in spans) or 1.0
    work = Path(tempfile.mkdtemp(prefix="xv-spans-", dir=str(project.dir)))
    try:
        parts, secs, done = [], [], 0.0
        for k, (a, b) in enumerate(spans):
            if cancel.is_set():
                raise Cancelled()
            part = work / f"part_{k:02d}.mp4"
            p0 = lo + (hi - lo) * 0.97 * done / total
            p1 = lo + (hi - lo) * 0.97 * (done + b - a) / total
            render_video(project, page, start=a, end=b, scale=scale, crf=crf, out=part, status=status,
                         cancel=cancel, label=f"{label}, part {k + 1} of {len(spans)}", progress_span=(p0, p1),
                         host=host)
            parts.append(part)
            secs.append(max(1, int(round(b * FPS)) - int(round(a * FPS))) / FPS)
            done += b - a
        if cancel.is_set():
            raise Cancelled()
        status(message=f"{label}: joining {len(parts)} parts (the hidden scenes are left out)…",
               progress=lo + (hi - lo) * 0.98)
        narration = project.dir / "narration.m4a"
        compiled = project.compile()
        tails = join_tails(compiled, spans, secs) if narration.is_file() else [None] * (len(parts) - 1)
        # A breath at every cut where scenes were left out (user, 2026-12-23, of the cut from s16 to s20 after days
        # were left out: "the jump is abrupt - this needs to be smoother ... a very tiny pause"): the last picture
        # before the cut holds JOIN_PAUSE with no sound. Before the end clip the longer END_PAUSE, as before.
        ends = set(end_pause_joins(compiled, spans))
        for k in reversed(range(len(parts) - 1)):
            hold_secs = round((END_PAUSE if k in ends else JOIN_PAUSE) * FPS) / FPS
            parts.insert(k + 1, hold_part(parts[k], crf, hold_secs))
            secs.insert(k + 1, hold_secs)
            tails.insert(k + 1, None)                                 # (the last word, if any, ends over the hold)
        if tails and any(tails):
            status(message=f"{label}: joining {len(parts)} parts (a last word ends over {sum(1 for t in tails if t)} "
                           "of the joins)…", progress=lo + (hi - lo) * 0.985)
        return join_parts(parts, secs, out, crf=crf, tails=tails, narration=narration)
    finally:
        shutil.rmtree(work, ignore_errors=True)


def render(project: Project, kind: str, cancel, status, log, start: float = 0.0,
           seconds: float = 30.0, slide: str = "", fmt: str = "mp4", scale: int = 1) -> dict:
    """sample: a 1080p clip from `start`; review: the whole 1080p cut; final:
    the approved 4K video + 720p phone copy + 4K PNG of each asset slide;
    slide: one slide (any kind: a new slide with its talk track, a 3D scene, the
    presenter on it ...) as its own clip, MP4 or a ProRes MOV, 1080p or 4K."""
    n = project.data.get("current")
    if not n:
        raise RuntimeError("There are no slides yet")
    compiled = project.compile()
    first, last = compiled["start"], compiled["end"]
    total = last - first
    test = project.span() is not None
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    safe = _safe_name(project.data.get("title")) + ("_test" if test else "")
    # 🙈 Hidden scenes are not in the page and not in the render (one slide's own clip is made all the same).
    hidden = hidden_slides_of(project.data)
    seen = visible_compiled(compiled, hidden)
    cut = hidden_ranges(compiled, hidden)
    seen = join_host_windows(seen, cut)             # (the presenter under a scene that comes in after a hidden one)
    if cut:
        seen = {**seen, "joins": [list(x) for x in cut]}     # (the page keeps the slide before each stretch under the next effect)
    page = write_page(project, seen, "render", f"render_v{n:03d}{getattr(project, 'page_tag', '')}.html")
    files, levels = [], None
    t_start = time.time()
    left_out = (f"; {len(compiled['slides']) - len(seen['slides'])} hidden scene(s) left out, "
                f"{fmt_secs(sum(b - a for a, b in cut))}") if cut else ""
    if cut and kind in ("review", "final"):
        total = visible_seconds(compiled, hidden)
        if total < 1.0:
            raise RuntimeError("Every scene is hidden. Show at least one scene (🙈 on its card) before rendering.")
    if kind == "sample":
        a = max(first, min(float(start), last - 1.0))
        b = min(last, a + max(5.0, float(seconds)))
        spans = visible_spans(compiled, hidden, a, b)
        if not spans:
            raise RuntimeError("Every scene in this stretch is hidden. Move the playhead to a scene that shows, "
                               "or show one of these (🙈 on its card).")
        out = project.dir / "renders" / f"sample_v{n:03d}_{int(a) // 60:02d}m{int(a) % 60:02d}s_{stamp}.mp4"
        log(f"\U0001f39e\ufe0f Sample clip {fmt_secs(a)}\u2013{fmt_secs(b)} of version {n} (1080p{left_out})\u2026")
        render_spans(project, page, spans, scale=1, crf=18, out=out, status=status,
                     cancel=cancel, label="Sample clip", host=project.host_plan(seen, 1))
        files.append({"kind": "sample", "path": str(out.relative_to(project.dir)),
                      "seconds": round(sum(y - x for x, y in spans), 2)})
    elif kind == "slide":
        # One slide as its own clip (user, 2026-12-03: "download any slide as a video clip").
        m = next((x for x in compiled.get("slides") or [] if str(x.get("id")) == str(slide)), None)
        if m is None:
            raise RuntimeError("That slide is not in this version. Refresh the video and try again.")
        a, b = max(first, float(m["t0"])), min(last, float(m["t1"]))
        if b - a < 0.2:
            raise RuntimeError("That slide is too short to save as a clip.")
        sc = 2 if int(scale or 1) == 2 else 1
        tag = "4K" if sc == 2 else "1080p"
        mov = fmt == "mov"
        clip_page = write_page(project, slide_clip_compiled(compiled, m["id"]), "render", f"clip_v{n:03d}{getattr(project, 'page_tag', '')}.html")
        out = project.dir / "renders" / "clips" / f"{safe}_{_safe_name(m['id'])}_{tag}_v{n:03d}_{stamp}.mp4"
        out.parent.mkdir(parents=True, exist_ok=True)
        log(f"\U0001f3ac Slide clip {m['id']} ({fmt_secs(a)}\u2013{fmt_secs(b)}) of version {n} "
            f"({tag}{', ProRes .mov' if mov else ''})\u2026")
        render_video(project, clip_page, start=a, end=b, scale=sc, crf=16 if sc == 2 else 18, out=out, status=status,
                     cancel=cancel, label=f"Slide clip {m['id']}", progress_span=(0.0, 0.9 if mov else 1.0),
                     host=project.host_plan(compiled, sc))
        if mov:
            status("mov", "Making the ProRes .mov (for editing apps)\u2026", 0.92)
            mp4 = out
            out = prores_copy(mp4, mp4.with_suffix(".mov"))
            mp4.unlink(missing_ok=True)
        files.append({"kind": "slide", "slide": m["id"], "format": "mov" if mov else "mp4", "res": tag,
                      "path": str(out.relative_to(project.dir)), "seconds": round(b - a, 2)})
    elif kind == "review":
        out = project.dir / "renders" / f"{safe}_review_1080p_v{n:03d}_{stamp}.mp4"
        log(f"\U0001f4fc 1080p review cut of version {n} ({fmt_secs(total)}{', test clip' if test else ''}{left_out})\u2026")
        render_spans(project, page, visible_spans(compiled, hidden, first, last), scale=1, crf=17, out=out,
                     status=status, cancel=cancel, label="1080p review", host=project.host_plan(seen, 1))
        files.append({"kind": "review", "path": str(out.relative_to(project.dir)), "seconds": total})
    elif kind == "final":
        gone = {str(m.get("id")) for m in compiled["slides"]} - {str(m.get("id")) for m in seen["slides"]}
        # (what only a hidden scene needs does not hold the render up)
        left = [x for x in project.outstanding(compiled)
                if not x.get("slides") or any(str(sid) not in gone for sid in x["slides"])]
        if left:
            raise RuntimeError(f"{len(left)} item(s) still need your input before the 4K render")
        if project.data.get("approved") != n:
            raise RuntimeError("Approve this version first")
        final_dir = project.dir / "final"
        out = final_dir / f"{safe}_explainer_4K_v{n:03d}_{stamp}.mp4"
        log(f"\U0001f3ac 4K {'test' if test else 'final'} of version {n} ({fmt_secs(total)}, 3840x2160, 30 fps{left_out})\u2026")
        render_spans(project, page, visible_spans(compiled, hidden, first, last), scale=2, crf=16, out=out,
                     status=status, cancel=cancel, label="4K test" if test else "4K final",
                     progress_span=(0.0, 0.86), host=project.host_plan(seen, 2))
        files.append({"kind": "final", "path": str(out.relative_to(project.dir)), "seconds": total})
        status("phone", "Making the 720p phone copy\u2026", 0.88)
        phone = phone_copy(out, final_dir / f"{safe}_explainer_720p_phone_v{n:03d}_{stamp}.mp4")
        files.append({"kind": "phone", "path": str(phone.relative_to(project.dir)), "seconds": total})
        assets = [m for m in seen["slides"] if m["kind"] == "asset"]
        if assets:
            status("asset", "Saving the asset slide as a 4K PNG\u2026", 0.95)
            ends = end_times(compiled)
            for m, png in zip(assets, project_stills(project, compiled, page, [ends[m["id"]] for m in assets], 2.0)):
                p = final_dir / f"{safe}_asset_4K_{m['id']}_v{n:03d}.png"
                p.write_bytes(png)
                files.append({"kind": "asset", "path": str(p.relative_to(project.dir))})
        levels = audio_levels(out)
        log(f"\U0001f50a Final audio: mean {levels['mean_db']} dB, peak {levels['max_db']} dB "
            "(target about -18 dB mean, peaks under -1 dB)")
    else:
        raise RuntimeError(f"Unknown render: {kind}")
    for f in files:
        p = project.dir / f["path"]
        f["size"] = p.stat().st_size if p.is_file() else 0
    rec = {"kind": kind, "version": n, "created": time.time(), "elapsed": round(time.time() - t_start),
           "files": files, "levels": levels}
    if kind in ("review", "final"):
        rec["hidden"] = [[round(float(a), 3), round(float(b), 3)] for a, b in cut]     # (Shorts find the words by it)
    with project.lock:
        project.data.setdefault("renders", []).append(rec)
    project.save()
    main = project.dir / files[0]["path"]
    log(f"\u2705 {kind.title()} render saved: {main} ({main.stat().st_size / 1048576:.0f} MB, "
        f"{time.time() - t_start:.0f}s)")
    return {"message": f"Saved {main.name}", "render": rec}


def contact_sheets(project: Project, status, cancel, per_sheet: int = 24) -> list:
    """Stills of every slide, fully built, as contact sheets (4 across)."""
    n = project.data.get("current")
    compiled = visible_compiled(project.compile(), hidden_slides_of(project.data))    # (hidden scenes are not in the video)
    page = write_page(project, compiled, "render", f"render_v{n:03d}.html")
    ends = end_times(compiled)
    slides = compiled["slides"]
    status("stills", f"Rendering {len(slides)} stills\u2026", 0.1)
    pngs = project_stills(project, compiled, page, [ends[m["id"]] for m in slides], 0.5)
    if cancel.is_set():
        raise Cancelled()
    out = []
    folder = project.dir / "stills"
    folder.mkdir(exist_ok=True)
    for old in folder.glob(f"sheet_v{n:03d}_*.png"):
        old.unlink()
    for k in range(0, len(slides), per_sheet):
        chunk = slides[k:k + per_sheet]
        sheet = contact_sheet(pngs[k:k + per_sheet],
                              [f"{m['id']}  {fmt_secs(m['t0'])}  {m['kind']}" for m in chunk])
        p = folder / f"sheet_v{n:03d}_{k // per_sheet + 1}.png"
        p.write_bytes(sheet)
        out.append(str(p.relative_to(project.dir)))
    return out


def slide_stills(project: Project, ids: list, limit: int = 12) -> dict:
    """1280x720 stills of the given slides near their end, for Claude to see."""
    if not find_chrome():
        return {}
    n = project.data.get("current")
    compiled = project.compile()
    ends = end_times(compiled)
    ids = [i for i in ids if i in ends][:limit]
    if not ids:
        return {}
    page = write_page(project, compiled, "render", f"render_v{n:03d}.html")
    return dict(zip(ids, project_stills(project, compiled, page, [ends[i] for i in ids], 2 / 3)))


def project_stills(project: Project, compiled: dict, page: Path, times: list, scale: float) -> list:
    """Stills of the page at these times, with the presenter put in where it shows."""
    pngs = render_stills(page, times, scale)
    plan = project.host_plan(compiled, scale)
    if not plan:
        return pngs
    return [composite_host(png, t, plan["windows"], plan["segments"], plan["focus"]) for png, t in zip(pngs, times)]


# ---------------------------------------------------------------------------
# Rendering: headless Chrome over the DevTools protocol, ffmpeg in chunks
# ---------------------------------------------------------------------------

def find_chrome() -> "tuple[str, bool] | None":
    """(executable, needs --headless=new). Prefers Playwright's headless shell."""
    env = os.getenv("SCRIPTCRAFT_CHROME", "").strip()
    if env and Path(env).is_file():
        return env, "headless" not in Path(env).name.lower()
    pats = ["~/Library/Caches/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell",
            "~/.cache/ms-playwright/chromium_headless_shell-*/chrome-headless-shell-*/chrome-headless-shell"]
    for pat in pats:
        found = sorted(glob.glob(os.path.expanduser(pat)),
                       key=lambda p: int(re.search(r"shell-(\d+)", p).group(1)) if re.search(r"shell-(\d+)", p) else 0,
                       reverse=True)
        if found:
            return found[0], False
    for p in ("/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
              "/Applications/Chromium.app/Contents/MacOS/Chromium"):
        if Path(p).is_file():
            return p, True
    for name in ("chrome-headless-shell", "chromium", "chromium-browser", "google-chrome", "google-chrome-stable"):
        w = shutil.which(name)
        if w:
            return w, "headless-shell" not in name
    return None


class _Chrome:
    """A headless Chrome page driven over the DevTools protocol."""

    def __init__(self, exe: str, headless_new: bool):
        self.exe, self.headless_new = exe, headless_new
        self.n = 0

    async def __aenter__(self):
        import websockets
        self.ud = tempfile.mkdtemp(prefix="xv-chrome-")
        args = [self.exe, "--remote-debugging-port=0", f"--user-data-dir={self.ud}", "--hide-scrollbars",
                "--force-color-profile=srgb", "--mute-audio", "--no-first-run", "--no-default-browser-check",
                "--disable-extensions", "--disable-background-networking",
                "--use-angle=swiftshader", "--enable-unsafe-swiftshader", "--enable-webgl",
                "--ignore-gpu-blocklist",
                "--allow-file-access-from-files", "about:blank"]
        if self.headless_new:
            args.insert(1, "--headless=new")
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        port_file = Path(self.ud) / "DevToolsActivePort"
        for _ in range(300):
            if port_file.is_file() and len(port_file.read_text().split()) >= 2:
                break
            if self.proc.poll() is not None:
                raise RuntimeError("Chrome exited at startup")
            await asyncio.sleep(0.05)
        else:
            raise RuntimeError("Chrome did not start")
        port, path = port_file.read_text().split()[:2]
        self.ws = await websockets.connect(f"ws://127.0.0.1:{port}{path}", max_size=None, ping_interval=None)
        target = await self.call("Target.createTarget", {"url": "about:blank"})
        self.session = (await self.call("Target.attachToTarget",
                                        {"targetId": target["targetId"], "flatten": True}))["sessionId"]
        return self

    async def __aexit__(self, *exc):
        try:
            await self.ws.close()
        except Exception:
            pass
        self.proc.terminate()
        try:
            self.proc.wait(timeout=5)
        except Exception:
            self.proc.kill()
        shutil.rmtree(self.ud, ignore_errors=True)

    async def call(self, method: str, params: Optional[dict] = None, page: bool = False):
        self.n += 1
        msg = {"id": self.n, "method": method, "params": params or {}}
        if page:
            msg["sessionId"] = self.session
        await self.ws.send(json.dumps(msg))
        while True:
            r = json.loads(await self.ws.recv())
            if r.get("id") == self.n:
                if "error" in r:
                    raise RuntimeError(f"Chrome {method}: {r['error'].get('message')}")
                return r.get("result") or {}

    async def evaluate(self, expr: str, await_promise: bool = False):
        r = await self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True,
                                                 "awaitPromise": await_promise}, page=True)
        if r.get("exceptionDetails"):
            raise RuntimeError(f"page error: {r['exceptionDetails'].get('text')}")
        return (r.get("result") or {}).get("value")

    async def open(self, page_path: Path, scale: float, transparent: bool = False):
        await self.call("Emulation.setDeviceMetricsOverride",
                        {"width": STAGE_W, "height": STAGE_H, "deviceScaleFactor": scale, "mobile": False}, page=True)
        if transparent:
            await self.call("Emulation.setDefaultBackgroundColorOverride",
                            {"color": {"r": 0, "g": 0, "b": 0, "a": 0}}, page=True)
        await self.call("Page.enable", {}, page=True)
        await self.call("Page.navigate", {"url": Path(page_path).resolve().as_uri()}, page=True)
        for _ in range(400):
            if await self.evaluate("document.readyState") == "complete" and await self.evaluate("!!window.__ready"):
                break
            await asyncio.sleep(0.05)
        await self.evaluate("window.__ready", await_promise=True)
        # A 3D look builds its world on the first frame and its models' textures decode after
        # that: without this wait the first frames showed plain white models (2026-12-03).
        try:
            if await self.evaluate("typeof window.__s3dTexPending === 'function'"):
                await self.evaluate("window.__seek && window.__seek(0)")
                for _ in range(300):
                    if not await self.evaluate("window.__s3dTexPending()"):
                        break
                    await asyncio.sleep(0.05)
        except Exception:  # noqa: BLE001 - a page without the 3D runtime
            pass
        try:        # a free scene's pictures (a capture on a screen) are in before the first frame
            for _ in range(200):
                if not await self.evaluate("window.XVFree ? XVFree.pending() : 0"):
                    break
                await asyncio.sleep(0.05)
        except Exception:  # noqa: BLE001
            pass

    async def frame(self, t: float) -> bytes:
        await self.evaluate(f"window.__seek({t:.4f})")
        r = await self.call("Page.captureScreenshot", {"format": "png", "optimizeForSpeed": True,
                                                        "fromSurface": True, "captureBeyondViewport": False}, page=True)
        return base64.b64decode(r["data"])


def _x264_cmd(out: Path, crf: int, host: Optional[dict] = None, a_t: float = 0.0, b_t: float = 0.0) -> list:
    """ffmpeg reading PNG frames on stdin; with a presenter plan, the footage
    goes under the frames (see _host_filter)."""
    # Chrome writes RGB PNGs for opaque frames and RGBA where the presenter
    # shows through. Rebuilding the filter graph on that switch would restart
    # the footage's timing (or wait forever once its stretch has ended), so the
    # graph stays as it is and the scale filter converts each frame.
    head = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "image2pipe", "-framerate", str(FPS),
            "-c:v", "png", "-reinit_filter", "0", "-i", "-"]
    tail = ["-c:v", "libx264", "-preset", "faster", "-crf", str(crf),
            "-x264-params", "aq-mode=3:rc-lookahead=12", "-threads", "3",
            "-color_primaries", "bt709", "-color_trc", "bt709", "-colorspace", "bt709", str(out)]
    if host and any(w["t1"] > a_t and w["t0"] < b_t for w in list(host["windows"]) + list(host.get("under") or [])):
        inputs, graph = _host_filter(host, a_t, b_t)
        return head + inputs + ["-filter_complex", graph, "-map", "[v]"] + tail
    return head + ["-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p"] + tail


async def _render_chunk_async(page: Path, f0: int, f1: int, scale: float, out: Path, crf: int,
                              exe: str, headless_new: bool, host: Optional[dict] = None) -> None:
    import queue as _queue
    part = out.with_suffix(".part.mp4")
    # ffmpeg's messages go to a file: an unread pipe that fills up would stall it.
    errlog = open(out.with_suffix(".log"), "w+b")
    ff = subprocess.Popen(_x264_cmd(part, crf, host, f0 / FPS, f1 / FPS), stdin=subprocess.PIPE, stderr=errlog)
    q: "_queue.Queue" = _queue.Queue(maxsize=12)
    err: list = []

    def writer():
        while True:
            b = q.get()
            if b is None:
                break
            try:
                ff.stdin.write(b)
            except Exception as e:  # ffmpeg died
                err.append(e)
                break

    th = threading.Thread(target=writer, daemon=True)
    th.start()
    loop = asyncio.get_running_loop()
    try:
        async with _Chrome(exe, headless_new) as ch:
            await ch.open(page, scale, transparent=bool(host))
            for f in range(f0, f1):
                png = await ch.frame(f / FPS)
                await loop.run_in_executor(None, q.put, png)
                if err:
                    break
                if (f - f0) % 5 == 4 or f == f1 - 1:
                    print(f"F {f - f0 + 1}", flush=True)
    except BaseException:
        ff.kill()
        try:
            q.put_nowait(None)
        except _queue.Full:
            pass
        raise
    q.put(None)
    th.join()
    ff.stdin.close()
    rc = ff.wait()
    errlog.seek(0)
    msg = errlog.read().decode(errors="ignore")
    errlog.close()
    if rc != 0 or err:
        raise RuntimeError(f"ffmpeg failed: {msg.strip()[-300:]}")
    part.replace(out)


def render_video(project: Project, page: Path, *, start: float, end: float, scale: float, crf: int,
                 out: Path, status: Callable, cancel: threading.Event, label: str,
                 progress_span=(0.0, 1.0), host: Optional[dict] = None) -> Path:
    """Render [start, end) of the page in parallel chunk workers (with the
    presenter under it when `host` is a presenter plan), join them and mux
    the normalized narration."""
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("Rendering needs Chrome or Chromium. Install Google Chrome, or run "
                           "`npx playwright install chromium-headless-shell`.")
    exe, headless_new = chrome
    f_a, f_b = int(round(start * FPS)), int(round(end * FPS))
    frames = max(1, f_b - f_a)
    workers = max(1, min(RENDER_WORKERS, frames // 60 or 1))
    bounds = [f_a + round(frames * k / workers) for k in range(workers + 1)]
    work = Path(tempfile.mkdtemp(prefix="xv-render-", dir=str(project.dir)))
    procs, done = [], [0] * workers
    lo, hi = progress_span
    t0 = time.time()
    try:
        host_file = None
        if host:
            host_file = work / "host.json"
            host_file.write_text(json.dumps(host), encoding="utf-8")
        for k in range(workers):
            cmd = [sys.executable, str(Path(__file__).resolve()), "render-chunk", "--page", str(page),
                   "--from", str(bounds[k]), "--to", str(bounds[k + 1]), "--scale", str(scale),
                   "--crf", str(crf), "--out", str(work / f"chunk_{k:02d}.mp4"), "--chrome", exe]
            if headless_new:
                cmd.append("--headless-new")
            if host_file:
                cmd += ["--host", str(host_file)]
            p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            procs.append(p)
            _register_proc(getattr(project, "job_key", project.id), p)

        def read(k, p):
            for line in p.stdout:
                if line.startswith("F "):
                    done[k] = int(line.split()[1])

        readers = [threading.Thread(target=read, args=(k, p), daemon=True) for k, p in enumerate(procs)]
        for r in readers:
            r.start()
        while any(p.poll() is None for p in procs):
            if cancel.is_set():
                for p in procs:
                    p.terminate()
                raise Cancelled()
            n = sum(done)
            el = time.time() - t0
            eta = (el / n * (frames - n)) if n > 30 else None
            status(message=f"{label}: frame {n:,} of {frames:,} ({workers} workers"
                           + (f", ~{fmt_secs(eta)} left)" if eta else ")"),
                   progress=lo + (hi - lo) * 0.92 * n / frames)
            time.sleep(0.5)
        for r in readers:
            r.join(timeout=2)
        for k, p in enumerate(procs):
            if p.returncode != 0:
                if cancel.is_set():
                    raise Cancelled()
                raise RuntimeError(f"render worker {k + 1} failed: {(p.stderr.read() or '').strip()[-400:]}")
        chunks = [work / f"chunk_{k:02d}.mp4" for k in range(workers)]
        missing = [c.name for c in chunks if not c.is_file()]
        if missing:
            raise RuntimeError(f"render chunks missing: {', '.join(missing)}")
        status(message=f"{label}: joining {workers} chunks and adding the narration…",
               progress=lo + (hi - lo) * 0.95)
        lst = work / "chunks.txt"
        lst.write_text("".join(f"file '{c}'\n" for c in chunks), encoding="utf-8")
        video = work / "video.mp4"
        _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "concat", "-safe", "0",
              "-i", str(lst), "-c", "copy", str(video)])
        dur = frames / FPS
        compiled_now = project.compile()
        clock = compiled_now.get("clock") or {}
        yclips = clip_render_plan(project, start, start + dur)
        books = []
        cred_over = credibility_overlay_item(compiled_now, project)
        for raw in bookend_overlay_items(compiled_now, resolve_bookend(project.data, "intro"),
                                        resolve_bookend(project.data, "end")) + ([cred_over] if cred_over else []):
            path = Path(raw["path"])
            if not path.is_file():
                path = project.dir / raw["path"]
            if not path.is_file():
                continue
            off = float(raw["offset"]) - float(start)
            show = float(raw["show"])
            skip = float(raw.get("src_skip") or 0)
            if off < 0:
                skip -= off
                show += off
                off = 0.0
            if show < 0.05 or off >= dur:
                continue
            show = min(show, dur - off)
            books.append({**raw, "path": str(path), "offset": round(off, 3), "show": round(show, 3),
                          "src_skip": round(max(0.0, skip), 3), "seconds": round(show, 3)})
        laid_clips = yclips + books
        if laid_clips:
            status(message=f"{label}: fitting clips into the frame…",
                   progress=lo + (hi - lo) * 0.97)
            laid = work / "with_clips.mp4"
            # The corner presenter stays on top of the clips: its corner is laid back over them.
            busy = [(float(c["offset"]), float(c["offset"]) + float(c["show"]) + max(0.0, float(c.get("tail") or 0)))
                    for c in laid_clips]
            tops = presenter_top_patches(host, float(start), dur, busy, work)
            # The film grain over the clips: the page's own grain layer for each clip's box and stretch.
            plates = grain_plates(compiled_now.get("grain") or [], laid_clips, float(start), scale, work,
                                  exe, headless_new)
            _run(build_overlay_cmd(video, laid, laid_clips, int(round(STAGE_W * scale)),
                                   int(round(STAGE_H * scale)), crf=crf, tops=tops, grains=plates))
            video = laid
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_suffix(".part.mp4")
        paused = (float(clock.get("gap_dur") or clock.get("intro_dur") or 0) > 0.02
                  or float(clock.get("end_dur") or 0) > 0.02)
        # Click sounds on checkmarks and list items (on unless turned off).
        extra = []
        if project.data.get("sfx", True) or _fxsound.on(project.data):
            try:
                events = sfx_events(page)
                if not project.data.get("sfx", True):      # click sounds off: only the transition sounds
                    events = [e for e in events if _fxsound.is_fx(e.get("kind"))]
                track = work / "sfx.wav"
                if events and sfx_track(events, float(start), dur, track):
                    extra.append(track)
            except Exception as e:      # the video renders without them
                status(message=f"{label}: click sounds left out ({str(e)[:120]})")
        if paused:
            sliced = _slice_clock(clock, float(start), dur)
            talks = insert_audio_plan(project, compiled_now, float(start), float(start) + dur)
            _run(build_paused_mux_cmd(video, project.dir / "narration.wav", tmp, sliced, yclips + books + talks,
                                      extra=extra))
        else:
            _run(build_mux_cmd(video, project.dir / "narration.wav", tmp, start, dur, yclips, extra=extra))
        tmp.replace(out)
        return out
    finally:
        for p in procs:
            if p.poll() is None:
                p.kill()
        shutil.rmtree(work, ignore_errors=True)


async def _stills_async(page: Path, times: list, scale: float) -> list:
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("Stills need Chrome or Chromium installed.")
    async with _Chrome(*chrome) as ch:
        await ch.open(page, scale, transparent=True)
        return [await ch.frame(t) for t in times]


def render_stills(page: Path, times: list, scale: float = 1.0) -> list:
    return asyncio.run(_stills_async(page, times, scale))


def ensure_sample_project(root: Path, title: str) -> "Project":
    """A hidden project filled with the bundled lesson, for a look test with no video open."""
    folder = Path(root) / "explainer" / LOOK_TEST_ID
    folder.mkdir(parents=True, exist_ok=True)
    project = open_project(folder)
    lesson = sample_lesson()
    if project.data.get("title") != title or not project.data.get("current"):
        project.write("words.json", json.dumps(lesson["words"]))
        project.write("spoken.txt", " ".join(w["text"] for w in lesson["words"]))
        project.write("versions/v001.html", sample_raw(lesson))
        project.data.update({
            "title": title,
            "current": 1,
            "approved": None,
            "versions": [{"n": 1, "kind": "sample", "note": "Bundled sample lesson",
                          "slides": len(lesson["compiled"]["slides"]), "created": time.time()}],
            "audio_seconds": 120.0,
            "renders": [],
            "youtube": {"videos": [], "clips": lesson["clips"]},
            "articles": lesson["articles"],
            "host": {"parts": [{"file": "host/presenter.mp4", "orig": "presenter.mp4", "offset": 0,
                               "seconds": 120, "w": 1920, "h": 1080, "score": 0.9}],
                     "focus": 0.45, "sections": []},
            "gap_fx": {"s07>s08": {"fx": "pixel", "dur": "normal"}},
            "created": project.data.get("created") or time.time(),
        })
        project._compiled = None
        project.save()
    return project


def load_words(project: "Project") -> list:
    try:
        raw = json.loads(project.read("words.json") or "[]")
    except (json.JSONDecodeError, OSError):
        return []
    return [w for w in raw if isinstance(w, dict) and (w.get("text") or "").strip()]


def render_look_clip(project: "Project", page: Path, out: Path, start: float, end: float,
                     status: Callable, cancel: threading.Event, *, fps: int = 12,
                     scale: float = 0.5, crf: int = 23) -> Path:
    """A short preview of one look. Lower frame rate than the full render.

    It writes only `out`. It does not append a final or review render.
    """
    chrome = find_chrome()
    if not chrome:
        raise RuntimeError("Rendering needs Chrome or Chromium.")
    fps = max(4, min(30, int(fps)))
    dur = max(0.2, float(end) - float(start))
    n = max(1, int(round(dur * fps)))
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part.mp4")
    log_dir = Path(tempfile.mkdtemp(prefix="xv-look-"))
    try:
        asyncio.run(_look_clip_async(page, tmp, float(start), n, fps, float(scale), int(crf),
                                     chrome, status, cancel, log_dir / "ffmpeg.log"))
    finally:
        shutil.rmtree(log_dir, ignore_errors=True)
    wav = project.dir / "narration.wav"
    if wav.is_file():
        muxed = out.with_suffix(".mux.mp4")
        try:
            _run(build_mux_cmd(tmp, wav, muxed, float(start), dur, []))
            muxed.replace(out)
            tmp.unlink(missing_ok=True)
            return out
        except Exception:
            muxed.unlink(missing_ok=True)
    tmp.replace(out)
    return out


async def _look_clip_async(page, out, start, n, fps, scale, crf, chrome, status, cancel, log_path):
    exe, headless_new = chrome
    errlog = open(log_path, "w+b")
    cmd = ["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-f", "image2pipe",
           "-framerate", str(fps), "-c:v", "png", "-i", "-",
           "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv420p",
           "-c:v", "libx264", "-preset", "veryfast", "-crf", str(crf),
           "-pix_fmt", "yuv420p",
           "-colorspace", "bt709", "-color_primaries", "bt709", "-color_trc", "bt709",
           "-movflags", "+faststart", str(out)]
    ff = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=errlog)
    try:
        async with _Chrome(exe, headless_new) as ch:
            await ch.open(page, scale, transparent=False)
            for i in range(n):
                if cancel.is_set():
                    raise Cancelled()
                png = await ch.frame(start + i / fps)
                ff.stdin.write(png)
                if i % 8 == 7 or i == n - 1:
                    status(message=f"Look test: frame {i + 1} of {n}", progress=0.05 + 0.9 * (i + 1) / n)
        ff.stdin.close()
        rc = ff.wait(timeout=120)
        if rc != 0:
            errlog.seek(0)
            raise RuntimeError(f"ffmpeg failed: {errlog.read().decode(errors='ignore')[-300:]}")
    finally:
        if ff.poll() is None:
            ff.kill()
        errlog.close()


def prepare_look_test(project: "Project", look: str, *, seconds: float = LOOK_TEST_SECONDS,
                      clips: Optional[list] = None, articles: Optional[list] = None) -> dict:
    """Plan a look test on a project that already has slides. Saves the look.

    Does not change the approved version or the full-render list.
    """
    look = film_look_key(look)
    with project.lock:
        project.data["film_look"] = look
        approved = project.data.get("approved")
        current = project.data.get("current")
        renders = list(project.data.get("renders") or [])
    project.save()
    compiled = project.compile()
    span = look_test_span(compiled, seconds=seconds, clips=clips, articles=articles)
    # compile() can migrate gap chips. Put the approval and render list back
    # if a caller had them, so a look test cannot approve or replace a final.
    with project.lock:
        project.data["approved"] = approved
        project.data["current"] = current
        project.data["renders"] = renders
    project.save()
    return span


def run_look_test(project: "Project", look: str, status: Callable, cancel: threading.Event, *,
                  seconds: float = LOOK_TEST_SECONDS, render=None) -> dict:
    """Render the look-test window to working/ and remember the file."""
    clips = load_youtube(project.data).get("clips") or []
    articles = project.data.get("articles") or []
    if isinstance(articles, dict):
        articles = articles.get("items") or []
    span = prepare_look_test(project, look, seconds=seconds, clips=clips, articles=articles)
    compiled = project.compile()
    page = write_page(project, compiled, "render", "look_test.html")
    look = film_look_key(look)
    # Every test is kept (the user compares looks and versions), each in its
    # own file under working/look_tests/. look_test stays the newest one.
    stamp = time.strftime("%Y%m%d_%H%M%S")
    rel = f"{LOOK_TEST_DIR}/{look}_{stamp}.mp4"
    out = project.dir / rel
    status(message=f"Drawing the {look} test…", progress=0.04)
    draw = render or render_look_clip
    draw(project, page, out, span["start"], span["end"], status, cancel)
    rec = {"id": f"{look}_{stamp}", "look": look, "path": rel, "seconds": span["seconds"],
           "start": span["start"], "end": span["end"], "features": span["features"],
           "version": project.data.get("current"), "created": time.time()}
    with project.lock:
        project.data["look_test"] = rec
        kept = [t for t in (project.data.get("look_tests") or []) if isinstance(t, dict) and t.get("id") != rec["id"]]
        project.data["look_tests"] = kept + [rec]
    project.save()
    return {"message": f"Look test ready ({span['seconds']:.0f}s, {look})",
            "file": rel, "look_test": rec}


LOOK_TEST_DIR = "working/look_tests"


def look_test_list(project: "Project") -> list:
    """Saved look tests whose file is still there, newest first.

    A test from before the list (one file per look, working/look_test_<look>.mp4)
    is shown too.
    """
    tests = [dict(t) for t in (project.data.get("look_tests") or []) if isinstance(t, dict) and t.get("path")]
    legacy = project.data.get("look_test")
    if isinstance(legacy, dict) and legacy.get("path") and not any(t["path"] == legacy["path"] for t in tests):
        tests.append(dict(legacy, id=legacy.get("id") or f"{legacy.get('look') or 'look'}_saved"))
    tests = [t for t in tests if (project.dir / t["path"]).is_file()]
    tests.sort(key=lambda t: float(t.get("created") or 0), reverse=True)
    return tests


def remove_look_test(project: "Project", test_id: str) -> None:
    """Delete one saved look test and its file."""
    hit = next((t for t in look_test_list(project) if t.get("id") == test_id), None)
    if hit is None:
        raise ValueError("That test is no longer in the list.")
    path = (project.dir / hit["path"]).resolve()
    if project.dir.resolve() in path.parents and path.suffix == ".mp4":
        path.unlink(missing_ok=True)
    with project.lock:
        project.data["look_tests"] = [t for t in (project.data.get("look_tests") or [])
                                      if isinstance(t, dict) and t.get("path") != hit["path"]]
        legacy = project.data.get("look_test")
        if isinstance(legacy, dict) and legacy.get("path") == hit["path"]:
            rest = project.data["look_tests"]
            project.data["look_test"] = rest[-1] if rest else None
    project.save()


def contact_sheet(pngs: list, labels: list, cols: int = 4, width: int = 480) -> bytes:
    from PIL import Image, ImageDraw
    h = width * 9 // 16
    rows = (len(pngs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * (width + 12) + 12, rows * (h + 44) + 12), (15, 18, 26))
    draw = ImageDraw.Draw(sheet)
    for i, (png, lab) in enumerate(zip(pngs, labels)):
        im = Image.open(io.BytesIO(png)).convert("RGB")
        im.thumbnail((width, h), Image.LANCZOS)
        x, y = 12 + (i % cols) * (width + 12), 12 + (i // cols) * (h + 44)
        sheet.paste(im, (x, y))
        draw.text((x + 2, y + h + 8), lab[:70], fill=(200, 206, 216))
    buf = io.BytesIO()
    sheet.save(buf, "PNG", optimize=True)
    return buf.getvalue()


def audio_levels(path: Path) -> dict:
    r = subprocess.run(["ffmpeg", "-hide_banner", "-nostats", "-i", str(path), "-vn", "-af", "volumedetect",
                        "-f", "null", "-"], capture_output=True, text=True, timeout=600)
    mean = re.search(r"mean_volume:\s*(-?[\d.]+)", r.stderr)
    peak = re.search(r"max_volume:\s*(-?[\d.]+)", r.stderr)
    return {"mean_db": float(mean.group(1)) if mean else None, "max_db": float(peak.group(1)) if peak else None}


def slide_clip_compiled(compiled: dict, sid: str) -> dict:
    """The compiled video for one slide's clip: that slide cuts straight in (its
    entrance from the slide before is left out, so the clip does not open on the
    other slide). The hook's slam stays: it comes in from black. The cached
    compile is not touched."""
    slides = []
    for x in compiled.get("slides") or []:
        x = dict(x)
        if str(x.get("id")) == str(sid) and x.get("fx") and x.get("fx") != "slam":
            x.update(fx="", fx_dur=0.0, fx_blocked="clip")
        slides.append(x)
    return {**compiled, "slides": slides}


def prores_copy(src: Path, out: Path) -> Path:
    """A ProRes 422 HQ .mov of a render, for editing apps (Final Cut, Resolve,
    Premiere): 10-bit 4:2:2 video, uncompressed 48 kHz audio."""
    tmp = out.with_name(out.stem + ".part.mov")
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
          "-map", "0:v:0", "-map", "0:a?", "-c:v", "prores_ks", "-profile:v", "3", "-vendor", "apl0",
          "-pix_fmt", "yuv422p10le", "-c:a", "pcm_s16le", "-ar", "48000", str(tmp)])
    tmp.replace(out)
    return out


def phone_copy(src: Path, out: Path) -> Path:
    tmp = out.with_suffix(".part.mp4")
    _run(["ffmpeg", "-y", "-hide_banner", "-loglevel", "error", "-i", str(src),
          "-vf", "scale=1280:720:flags=lanczos", "-c:v", "libx264", "-profile:v", "main", "-preset", "medium",
          "-crf", "24", "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "128k", "-movflags", "+faststart", str(tmp)])
    tmp.replace(out)
    return out


def look_for_slides(look: str) -> bool:
    """Can this look draw a real video's slides? Every look can: the board looks
    recolour them, the 3D looks lay them on a surface in their world."""
    return film_look_key(look) in FILM_LOOKS


def project_look(project: "Project") -> str:
    """The look a project's pages use. A whole-cartoon video is flat (the cartoon draws its own places, so no 3D
    scene is built or played over it); the look picked before stays saved and comes back when cartoon is off."""
    if project.data.get("cartoon_all"):
        return FILM_LOOK_DEFAULT
    return film_look_key(None, project.data.get("film_look"))


CARTOON_KEEP_KINDS = frozenset(("intro", "end", "video", "credibility", "demo"))


def set_cartoon_all(project: "Project", on: bool, drawn: bool = False) -> dict:
    """🎭 Cartoon as the default for every scene of an open video (user, 2026-12-17: "make the cartoon style the
    default for all scenes for the current script"). No Claude call: from here on every build, extend, new take and
    revise of this video is told the whole-video cartoon rule. The people its cartoon scenes show already become
    the cast (unless the script has its own [CAST: ...] line), so old and new scenes show the same people.
    Returns {"on", "cast"}; the scenes drawn before stay as they are until they are redrawn."""
    import explainer_toons as _toons
    on = bool(on)
    with project.lock:
        project.data["cartoon_all"] = on
        project.data["cartoon_draw"] = bool(on and drawn)      # 🖍️ a new drawing per sentence (explainer_toondraw)
        if on and not project.data.get("cartoon_cast") and not _toons.CAST_LINE_RE.search(project.read("script.txt") or ""):
            n = project.data.get("current")
            people = _toons.people_in(project.read(project.version_name(n)) or "") if n else []
            if people:
                project.data["cartoon_cast"] = people
        cast = list(project.data.get("cartoon_cast") or [])
    project.save()
    return {"on": on, "cast": cast}


def _page_capture(project: "Project") -> dict:
    try:
        import explainer_mockup as xm
        return xm.load_capture(project.dir)
    except Exception:
        return {}


def no_clip_slides(project: "Project") -> set:
    """Slides the user set to "No clip": no clip, no Demo video frame and no demo window."""
    return no_clip_ids(project.data)


def _page_mockups(compiled: dict, clips: Optional[list], capture: Optional[dict], skip=None) -> list:
    """Illustrated demo windows for every demo slide. The same list is used
    in the preview and in the final render."""
    try:
        import explainer_mockup as xm
    except Exception:
        return []
    return xm.mockup_payloads(compiled, clips, capture, skip)


def _toon_clips(project: "Project", compiled: dict, url=None) -> dict:
    """🎞️ The animated cartoon shots of the page: {shot key: {src, seconds}}."""
    try:
        import explainer_toondraw as _draw
        return _draw.clip_payload(project, compiled, url)
    except Exception as e:  # noqa: BLE001 - the stills show
        print(f"Animated cartoon shots left out of the page: {e}", file=sys.stderr)
        return {}


_SEARCH_TALK = (r"not (?:found )?in (?:our|the|this) search|(?:our|the) search (?:did not|didn['’]t|could not|couldn['’]t)[^<]{0,60}|"
                r"(?:post|reply|page|it)[^<]{0,24}(?:did not|didn['’]t) load|could not be (?:read|found|loaded)|"
                r"not found on x|search (?:came up|returned) (?:empty|nothing)|unavailable in (?:our|the) search")
_SEARCH_TALK_EL = re.compile(r"<(div|span|p|li|figcaption|td)\b[^>]*>[^<]*?(?:" + _SEARCH_TALK + r")[^<]*</\1>", re.I)
_SEARCH_TALK_ICO = re.compile(r'<img\b[^>]*\bdata-ico="question"[^>]*>\s*$', re.I)


_CLOSE_AT_RE = re.compile(r'<(div|span|p|svg|img)\b[^>]*\bdata-at="[^"]*\bthat was it for the week[^"]*"[^>]*>', re.I)
_CLOSE_SAID_RE = re.compile(r"\bthat was it for the week\b", re.I)


def recap_dates_now(project: "Project", html: str, said: dict) -> str:
    """`html` with the weekly recap slide's date range running to the last day a scene that is shown talks about."""
    if "week in short" not in (html or "").lower():
        return html
    from linedrive_azure.agents import elon_weekly
    import explainer_trimdays as _td
    wk = elon_weekly.script_week(project.read("script.txt") or "")
    if not wk:
        return html
    first, last = wk[0], wk[1]
    off = set(hidden_slides_of(project.data)) | set(deleted_slides_of(project.data))
    for sid, text in (said or {}).items():
        if sid in off:
            continue
        for d, _a, _b in _td.dates_in(str(text or ""), wk[1].year, wk[0], wk[1] + __import__("datetime").timedelta(days=21)):
            if d > last:
                last = d
    return _SECTION_RE.sub(lambda m: elon_weekly.recap_dates(m.group(0), first, last), html)


def no_unsaid_close(html: str, said: dict) -> str:
    """The page without the parts that come in on "And that was it for the week" in a section whose words do not
    say it (a part whose cue is never spoken shows from the start). `said`: {slide id: its words}."""
    if "that was it for the week" not in (html or "").lower():
        return html

    def section(m):
        if _CLOSE_SAID_RE.search(str((said or {}).get(m.group(1)) or "")):
            return m.group(0)
        body, out, pos = m.group(0), [], 0
        while True:
            k = _CLOSE_AT_RE.search(body, pos)
            if not k:
                break
            tag, end = k.group(1).lower(), k.end()
            if tag != "img" and not k.group(0).endswith("/>"):
                depth = 1
                for t in re.finditer(r"<(/?)%s\b[^>]*>" % tag, body[end:], re.I):
                    depth += -1 if t.group(1) else (0 if t.group(0).endswith("/>") else 1)
                    if depth == 0:
                        end += t.end()
                        break
                else:
                    break                                   # (not closed: leave the page as it is)
            out.append(body[pos:k.start()])
            pos = end
        out.append(body[pos:])
        return "".join(out)

    return re.sub(r'<section\b[^>]*\bid="([^"]+)"[^>]*>.*?</section>', section, html, flags=re.S)


def no_search_talk(html: str) -> str:
    """The page without any card or line that says a post was not found, did not load or could not be read, and
    without the question mark icon that stood right before it."""
    out, pos = [], 0
    for m in _SEARCH_TALK_EL.finditer(html or ""):
        before = (html[pos:m.start()])
        out.append(_SEARCH_TALK_ICO.sub("", before))
        pos = m.end()
    out.append((html or "")[pos:])
    return "".join(out)


_SHOWS_QUOTE_RE = re.compile(r'class="[^"]*\b(?:xpost|quote|pullquote)\b|<blockquote\b|[“”]|&ldquo;|&rdquo;|&#8220;|&#8221;', re.I)


def slide_shows_quote(html: str, sid) -> bool:
    """True when a flat slide shows the words itself: the post (its screenshot holds the whole quote) or a quote box
    of its own. Such a slide gets NO read-out quote card (user, 2026-12-23: "do not share a quote group at the bottom
    of a slide if the post already has the whole quote OR there is a quote box above. These quote boxes really are
    just for 3D scenes not slides and they are covering up slide graphics")."""
    m = re.search(r'<section\b[^>]*\bid="%s"[^>]*>' % re.escape(str(sid or "")), html or "")
    if not m:
        return False
    end = (html or "").find("</section>", m.end())
    return bool(_SHOWS_QUOTE_RE.search(html[m.start():end if end > 0 else m.end() + 20000]))


def page_extras(project: "Project", compiled: dict, scenes3d: Optional[list]) -> dict:
    """The page parts the app adds over the scenes, for EVERY page of a video: the preview's and the renders' (user,
    2026-12-23: "I STILL don't see any on screen reference of the post the commentary is talking about": the post
    tag was given to the renders' page only, and the preview is built by its own route). {"slide_reads": the quotes
    read out on flat added slides, "post_tags": the post a commentary scene is about}. page_html(**page_extras(...))."""
    out = {"slide_reads": [], "post_tags": []}
    try:
        import explainer_scenes3d as _s3d_r
        reads = _s3d_r.flat_reads(compiled, skip=[str((sc or {}).get("id")) for sc in scenes3d or []])
        out["slide_reads"] = [r for r in reads if not slide_shows_quote(compiled.get("html") or "", r.get("id"))]
    except Exception as e:  # noqa: BLE001 - the slides play without the card
        print(f"Quote cards left out of the page: {e}", file=sys.stderr)
    try:
        import explainer_postshots as _ps_t
        out["post_tags"] = _ps_t.post_tags(project, compiled)
    except Exception as e:  # noqa: BLE001 - the video plays without the tags
        print(f"Post tags left out of the page: {e}", file=sys.stderr)
    return out


def write_page(project: Project, compiled: dict, mode: str, name: str) -> Path:
    page = project.dir / "pages" / name
    page.parent.mkdir(parents=True, exist_ok=True)
    style = visual_style_key(None, project.data.get("visual_style"))
    look = project_look(project)
    import explainer_articles as _articles
    article_layer, emphasis_layer = _articles.page_layers(project, compiled)
    # Clips are laid on by ffmpeg after the frames are drawn; the page only
    # needs where they sit (a split slide shrinks into the other half).
    clips = preview_clip_payloads(project, compiled, lambda rel: "")
    s3d_list = scenes3d_for(project, compiled, look)
    extras = page_extras(project, compiled, s3d_list)
    page.write_text(page_html(compiled, mode=mode, title=project.data.get("title") or "Explainer",
                              host=project.page_host(compiled), clips=clips,
                              visual={"style": style}, film_look=look, words=load_words(project),
                              photos=photo_payloads(project),
                              articles=article_layer, emphasis=emphasis_layer,
                              demos=demo_payloads(compiled, load_youtube(project.data)["clips"], mode),
                              capture=_page_capture(project), no_clip=no_clip_slides(project),
                              scenes3d=s3d_list, **extras,
                              props3d=props3d_for(project, look),
                              free=free_parts(project, compiled),
                              sims=sim_parts(project, compiled),
                              cutouts=cutout_parts(project, compiled),
                              punch=punch_lines(project, compiled),
                              countdown=countdown_numbers(project, compiled),
                              toon_clips=_toon_clips(project, compiled),
                              # (a render lays the clips under its frames; a still or a thumbnail shows the drawing)
                              toon_under=mode == "render" and name.startswith(("render_v", "clip_v", "look_test"))),
                    encoding="utf-8")
    return page


def countdown_numbers(project: "Project", compiled: dict) -> list:
    """The numbers of a countdown video with the second each is said ([] when it is not a countdown, or off)."""
    try:
        import explainer_countdown as _count
        return _count.payload(project, compiled)
    except Exception as e:  # noqa: BLE001 - the video plays without them
        print(f"Countdown numbers left out of the page: {e}", file=sys.stderr)
        return []


def punch_lines(project: "Project", compiled: dict) -> list:
    """The punchy spoken sentences the page may show in big words ([] when the video has them off)."""
    try:
        import explainer_punchline as _punch
        return _punch.payload(project, compiled)
    except Exception as e:  # noqa: BLE001 - the video plays without them
        print(f"Punch lines left out of the page: {e}", file=sys.stderr)
        return []


def cutout_parts(project: "Project", compiled: dict) -> dict:
    """The speakers cut out of their photos, for the quote slides ({} when there is none, or it cannot be made)."""
    out = {}
    try:        # ✂️ cut-out boards ride along under "@edit" (page_html takes them out again)
        import explainer_edit as _edit
        edit = _edit.page_parts(project, compiled)
        if edit:
            out["@edit"] = edit
    except Exception as e:  # noqa: BLE001 - the boards play without their extras
        print(f"Cut-out board parts left out of the page: {e}", file=sys.stderr)
    if not (project.data.get("photos") or {}):
        return out
    try:
        import explainer_cutout as _cut
        return {**_cut.payloads(project, compiled), **out}
    except Exception as e:  # noqa: BLE001 - the slides keep their photos
        print(f"Quote cut-outs left out of the page: {e}", file=sys.stderr)
        return out


def sim_parts(project: "Project", compiled: dict) -> dict:
    """The page's part for the simulated demos that play ({} when the video has none, or it cannot be made)."""
    if not (project.data.get("app_demos") or {}):
        return {}
    try:
        import explainer_appdemo as _sim
        return _sim.page_parts(project, compiled)
    except Exception as e:  # noqa: BLE001 - the video plays without them
        print(f"Simulated demos left out of the page: {e}", file=sys.stderr)
        return {}


def free_parts(project: "Project", compiled: dict) -> dict:
    """The page's part for the free 3D scenes that play ({} when the video has none, or it cannot be made)."""
    if not (project.data.get("free_scenes") or {}):
        return {}
    try:
        import explainer_freescene as _free
        return _free.page_parts(project, compiled)
    except Exception as e:  # noqa: BLE001 - the video plays without them
        print(f"Free scenes left out of the page: {e}", file=sys.stderr)
        return {}


STAGE_EDGE_TRIM = 1.0     # seconds of a presenter or clip stretch that only trims a 3D scene's edge
STAGE_SCENE_MIN = 1.0     # a 3D scene shorter than this after trimming stays flat (a 1.5 s hook card can be 3D, 2026-12-03)


def spans_minus(spans: list, cut: list) -> list:
    """[t0, t1] spans with the `cut` spans taken out (what is left, in order)."""
    out = [[float(a), float(b)] for a, b in spans or []]
    for c0, c1 in cut or []:
        c0, c1 = float(c0), float(c1)
        nxt = []
        for a, b in out:
            if c1 <= a or c0 >= b:
                nxt.append([a, b])
                continue
            if a < c0:
                nxt.append([a, c0])
            if c1 < b:
                nxt.append([c1, b])
        out = nxt
    return [[round(a, 3), round(b, 3)] for a, b in out if b - a > 0.05]


def stage_scenes(scenes: list, flat: list) -> list:
    """The 3D scenes that play, given the stretches where the frame must be
    flat (presenter, clips, video slides). A stretch that only grazes a scene's
    edge trims it: a presenter's window runs a few hundredths of a second into
    the slide before, for its fade, and that used to throw the whole scene out,
    so a slide set to 3D scene played flat (user, 2026-11-29). A real overlap
    still keeps the slide flat."""
    out = []
    for sc in scenes:
        t0, t1, keep = float(sc["t0"]), float(sc["t1"]), True
        for a, b in flat:
            if not (a < t1 and b > t0):
                continue
            if t0 < a and t1 - a <= STAGE_EDGE_TRIM:
                t1 = a
            elif b < t1 and b - t0 <= STAGE_EDGE_TRIM:
                t0 = b
            else:
                keep = False
                break
        if keep and t1 - t0 >= STAGE_SCENE_MIN:
            out.append(sc if (t0, t1) == (float(sc["t0"]), float(sc["t1"]))
                       else {**sc, "t0": round(t0, 3), "t1": round(t1, 3)})
    return out


def scenes3d_for(project: "Project", compiled: dict, look: Optional[str] = None,
                 n: Optional[int] = None) -> list:
    """A version's up-to-date 3D scenes, when the look is a 3D look."""
    if film_look_key(look if look is not None else project_look(project)) not in THREE_LOOKS:
        return []
    import explainer_scenes3d as _s3d
    try:
        scenes = _s3d.payload(project, compiled, n)
        try:        # 📸 a 3D page that is a post carries the post's real screenshot (explainer_postshots)
            import explainer_postshots as _pshots
            scenes = _pshots.dress_scenes(scenes, project, compiled.get("said") or {})
        except Exception as e:      # noqa: BLE001 - the drawn post card stays
            print(f"post screenshots skipped in 3D: {e}", file=sys.stderr)
        return scenes
    except Exception as e:      # a broken description must not stop a render
        print(f"3D scenes skipped: {e}", file=sys.stderr)
        return []


def props3d_for(project: "Project", look: Optional[str] = None) -> list:
    """The props Claude picked to stand around the board in a 3D look."""
    if film_look_key(look if look is not None else project_look(project)) not in THREE_LOOKS:
        return []
    import explainer_scenes3d as _s3d
    try:
        return _s3d.world_props(project)
    except Exception as e:
        print(f"3D props skipped: {e}", file=sys.stderr)
        return []


def _cli(argv: list) -> int:
    ap = argparse.ArgumentParser(prog="explainer_video")
    sub = ap.add_subparsers(dest="cmd", required=True)
    rc = sub.add_parser("render-chunk")
    rc.add_argument("--page", required=True)
    rc.add_argument("--from", dest="f0", type=int, required=True)
    rc.add_argument("--to", dest="f1", type=int, required=True)
    rc.add_argument("--scale", type=float, default=1.0)
    rc.add_argument("--crf", type=int, default=17)
    rc.add_argument("--out", required=True)
    rc.add_argument("--chrome", required=True)
    rc.add_argument("--headless-new", action="store_true")
    rc.add_argument("--host", default="")
    mk = sub.add_parser("make-intro-disclosure")
    mk.add_argument("--line", default="", help="Spoken disclosure. Default: I'm Roz's digital twin.")
    mk.add_argument("--force", action="store_true")
    a = ap.parse_args(argv)
    if a.cmd == "make-intro-disclosure":
        key = os.environ.get("HEYGEN_API_KEY", "").strip()
        template = os.environ.get("HEYGEN_TEMPLATE_ID", "").strip()
        if not key or not template:
            print("HeyGen is not configured here, so no intro file was written.")
            print(f"In the explainer, on the Intro row, press “{INTRO_DISCLOSURE_BUTTON}”.")
            print("Or on a machine that has the keys:")
            print(f"  HEYGEN_API_KEY=... HEYGEN_TEMPLATE_ID=... ELEVENLABS_API_KEY=... {INTRO_DISCLOSURE_COMMAND}")
            return 2
        import web_gui
        result = web_gui.generate_intro_disclosure(line=a.line, force=a.force)
        print(result.get("message") or result.get("file") or "Disclosure intro is ready.")
        return 0 if result.get("ready") else 2
    host = json.loads(Path(a.host).read_text(encoding="utf-8")) if a.host else None
    asyncio.run(_render_chunk_async(Path(a.page), a.f0, a.f1, a.scale, Path(a.out), a.crf,
                                    a.chrome, a.headless_new, host))
    return 0


if __name__ == "__main__":
    sys.exit(_cli(sys.argv[1:]))
