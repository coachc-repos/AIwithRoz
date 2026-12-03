"""Credibility bumper: a short Roz line immediately before the music intro.

The approved line is about 10 seconds at the avatar pace (HEYGEN_WPM).
Shorter 3 to 6 second lines can replace CREDIBILITY_DEFAULT_TEXT later;
keep CREDIBILITY_KIND. This module has no network calls and no API keys.

The line is not part of the hook. It plays after the payoff, so the hook
enforcer's channel-name check does not see it.
"""
from __future__ import annotations

import re
from typing import Optional

try:
    from linedrive_azure.speaking_pace import HEYGEN_WPM
except ImportError:  # loaded by path before the app directory is on sys.path
    import sys
    from pathlib import Path
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    from linedrive_azure.speaking_pace import HEYGEN_WPM

# Slide kind. Compile, the hook checks, and the pacing check know this name.
CREDIBILITY_KIND = "credibility"
CREDIBILITY_ROLE = "credibility"
CREDIBILITY_ID = "xv-credibility"

# Approved wording. Do not put a person's name in this line.
CREDIBILITY_DEFAULT_TEXT = (
    "I'm Roz. After 40 plus years combined at the world's top software companies, "
    "my husband and I are here to cut through the AI noise."
)

# On-screen graphic for the narrated fallback (and under a presenter).
CREDIBILITY_LOWER_THIRD = "40+ years"

# The approved line is about this long. spoken_seconds() is the real hold.
CREDIBILITY_TARGET_SECONDS = 10.0
# Lengths considered for a shorter bumper. Drop a new line into
# CREDIBILITY_DEFAULT_TEXT (or CREDIBILITY_ALTERNATES) when one is chosen.
CREDIBILITY_ALT_SECONDS = (3.0, 6.0)
CREDIBILITY_ALTERNATES = {
    # "3s": "",
    # "6s": "",
}

CREDIBILITY_TEXT_MAX = 3000
# Off for new videos (user, 2026-12-03: "take out the scene xv-credibility moving forward as I've
# updated the intro clip"); a video can still turn it on.
CREDIBILITY_DEFAULT_ON = False
# Presenter layout for the generated bumper. The avatar and voice come from
# the HeyGen template and ElevenLabs voice already saved for Roz, not from here.
CREDIBILITY_HOST_LAYOUT = "full"

_OFF = {"0", "off", "false", "no"}


def record_of(data: Optional[dict]) -> dict:
    """The saved bumper, or {} when this project has none yet."""
    raw = (data or {}).get("credibility") if isinstance(data, dict) else None
    return dict(raw) if isinstance(raw, dict) else {}


def is_on(record: Optional[dict]) -> bool:
    """True when a saved bumper is switched on. No record means not placed yet.

    The app writes an on record when it creates or opens a video, so the
    bumper is on by default. A project file that has never been through that
    step is left unchanged.
    """
    if not isinstance(record, dict) or not record:
        return False
    flag = record.get("on")
    if flag is False:
        return False
    if isinstance(flag, str) and flag.strip().lower() in _OFF:
        return False
    return True


def spoken_line(record: Optional[dict] = None, text: Optional[str] = None) -> str:
    """The line this episode speaks. Blank means the approved default."""
    raw = text if text is not None else (record or {}).get("text")
    words = " ".join(str(raw or "").split())
    return (words or CREDIBILITY_DEFAULT_TEXT)[:CREDIBILITY_TEXT_MAX]


def spoken_seconds(text: str) -> float:
    """How long the line takes at HEYGEN_WPM. The approved line is about 10 seconds."""
    n = len(re.findall(r"\S+", text or ""))
    if n <= 0 or HEYGEN_WPM <= 0:
        return float(CREDIBILITY_TARGET_SECONDS)
    return round(max(1.5, n * 60.0 / float(HEYGEN_WPM)), 3)


def choose_mode(*, file_ready: bool, presenter_ready: bool) -> str:
    """file, presenter, or fallback. A local file wins. No presenter is the narrated slide."""
    if file_ready:
        return "file"
    if presenter_ready:
        return "presenter"
    return "fallback"


def section_html(iid: str, text: str, *, host: str = "") -> str:
    """The bumper slide. With a presenter, only the lower third is on screen.

    Without one, the same spoken line is on screen with the lower third, so
    the render still says the line when HeyGen is not available.
    """
    import html as _html
    line = spoken_line(text=text)
    esc = _html.escape
    lower = (
        '<div class="lower-third" style="left:160px; right:160px; bottom:84px; font-size:54px; '
        'font-weight:800; letter-spacing:0.04em;">'
        f'{esc(CREDIBILITY_LOWER_THIRD)}</div>'
    )
    if host:
        body = lower
    else:
        body = (
            '<div class="card" style="position:absolute; left:140px; top:250px; width:1640px; '
            'padding:48px 56px; box-sizing:border-box;">'
            f'<p style="margin:0; font-size:46px; line-height:1.35; font-weight:700; color:#f2f4f8;">'
            f'{esc(line)}</p></div>'
            + lower
        )
    at = " ".join(line.split()[:6])
    host_attr = f' data-host="{esc(host)}"' if host else ""
    return (
        f'<section id="{esc(iid)}" data-kind="{CREDIBILITY_KIND}" data-hud="off" '
        f'data-at="{esc(at)}"{host_attr}>'
        f'{body}</section>'
    )
