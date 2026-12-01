"""Pacing and pattern-interrupt warnings from compile_composition.

Too many words for the time they are on screen, and any stretch over
PATTERN_GAP_SECONDS with no visual change, come back as minor warnings.
The compile still returns the video. Both app trees share one clock,
HEYGEN_WPM from linedrive_azure.speaking_pace. No network.

    python scriptcraft-app-v3/tests/test_pacing_check.py
"""
from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")

_LOCAL_150 = re.compile(
    r"(?m)^(?!\s*#).*\b(?:_wpm|wpm|WPM|words_per_minute)\s*=\s*150\b"
)


def load(name: str, app: str):
    path = ROOT / app / "explainer_video.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _kinds(warnings: list) -> list:
    return [w.get("pacing") for w in warnings if w.get("pacing")]


def _compile(xv, raw: str, spoken: str, seconds: float):
    timeline = xv.talk_timeline(spoken, seconds)
    return xv.compile_composition(
        raw, timeline, duration=seconds, plan={"slides": [], "sections": []},
        logos={}, values={}, logo_choices={})


def check_clock(xv) -> None:
    assert xv.HEYGEN_WPM == 175, xv.HEYGEN_WPM
    assert xv.ONSCREEN_WORD_SLACK == 6
    assert xv.PATTERN_GAP_SECONDS == 20.0
    assert xv.onscreen_word_budget(0) == xv.ONSCREEN_WORD_SLACK
    assert xv.onscreen_word_budget(60) == 175 + xv.ONSCREEN_WORD_SLACK
    # A short label fits. One more word than the budget is the warning.
    assert not _kinds(xv.pacing_warnings("<h1>Six words fit on a beat</h1>", 0, 0.8))
    tight = " ".join(["word"] * 9)
    words = _kinds(xv.pacing_warnings(f"<h1>{tight}</h1>", 0, 0.8))
    assert words == ["words"], words
    # Exactly 20s of one picture is the limit. Just past it warns.
    assert not _kinds(xv.pacing_warnings("<h1>Hold</h1>", 0, 20))
    gap = xv.pacing_warnings("<h1>Hold</h1>", 0, 20.2)
    assert _kinds(gap) == ["gap"], gap
    assert "break the stretch before 20s" in gap[0]["msg"]
    assert gap[0]["minor"] is True


def check_words_follow_the_reveal(xv) -> None:
    """A card that arrives late is judged on the time it is up, not the whole slide."""
    dense = " ".join(["word"] * 30)
    body = f'<h1>Opening</h1><div data-t="14">{dense}</div>'
    found = xv.pacing_warnings(body, 0, 16)
    assert _kinds(found) == ["words"], found
    assert "30 words" not in found[0]["msg"]  # the headline is on screen with the card
    assert "31 words" in found[0]["msg"], found[0]["msg"]
    assert "175 wpm" in found[0]["msg"]
    # The same words spread across the whole slide fit under the clock.
    spread = xv.pacing_warnings(f"<p>{dense}</p>", 0, 16)
    assert not _kinds(spread), spread
    # Hidden text and style text are not on screen.
    hidden = f'<style>{"alpha " * 40}</style><div style="display: none">{dense}</div><h1>Hi</h1>'
    assert not _kinds(xv.pacing_warnings(hidden, 0, 8)), hidden
    # A hidden reveal does not count as a visual change.
    stalled = xv.pacing_warnings(
        '<div style="display:none" data-t="10">not a change</div><h1>Hi</h1>', 0, 25)
    assert _kinds(stalled) == ["gap"], stalled


def check_pattern_interrupt(xv) -> None:
    still = xv.pacing_warnings("<h1>Same picture</h1>", 0, 25)
    assert _kinds(still) == ["gap"], still
    # A reveal, an exit, and a camera move each split the stretch.
    revealed = '<h1>Same picture</h1><div data-t="12">Next card</div>'
    assert not _kinds(xv.pacing_warnings(revealed, 0, 25)), revealed
    exited = '<div data-tout="12"><h1>Same picture</h1></div>'
    assert not _kinds(xv.pacing_warnings(exited, 0, 25)), exited
    cam = '<div data-camt="0.000,0,0,1;12.000,20,0,1.4"><h1>Same picture</h1></div>'
    assert not _kinds(xv.pacing_warnings(cam, 0, 25)), cam
    # A slow zoom is the same picture. It does not reset the 20s clock.
    zoom = '<h1 data-anim="zoom">Same picture</h1>'
    assert _kinds(xv.pacing_warnings(zoom, 0, 25)) == ["gap"], zoom
    # The longest gap is the one reported, and a later reveal still leaves it.
    late = xv.pacing_warnings('<h1>Same picture</h1><div data-t="3">Tick</div>', 0, 28)
    assert _kinds(late) == ["gap"], late
    assert "3" in late[0]["msg"] or "0:03" in late[0]["msg"]


def check_compile(xv) -> None:
    spoken = "Hello there friend this line is short."
    dense = " ".join(["word"] * 40)
    crowded = (
        '<section id="s01" data-at="Hello there" data-kind="slide">'
        f"<p>{dense}</p></section>"
    )
    comp = _compile(xv, crowded, spoken, 4)
    assert comp["html"] and comp["slides"], "a pacing warning must not fail the compile"
    assert _kinds(comp["warnings"]) == ["words"], comp["warnings"]
    slide = comp["slides"][0]
    assert _kinds(slide["warnings"]) == ["words"], slide["warnings"]
    assert all(w.get("minor") and w.get("slide") == "s01" for w in comp["warnings"] if w.get("pacing"))
    # The layout fixer only forwards warnings that are not minor.
    assert not [w for w in comp["warnings"] if w.get("pacing") and not w.get("minor")]

    quiet = (
        '<section id="s01" data-at="Hello there" data-kind="slide">'
        "<h1>Hello there</h1></section>"
    )
    calm = _compile(xv, quiet, spoken, 4)
    assert not _kinds(calm["warnings"]), calm["warnings"]

    # Two slides split a stretch that would warn as one picture.
    long = (
        "First picture stays up before the cut and then the second picture takes over after it."
    )
    one = (
        '<section id="s01" data-at="First picture stays" data-kind="slide">'
        "<h1>First</h1></section>"
    )
    held = _compile(xv, one, long, 24)
    assert "gap" in _kinds(held["warnings"]), held["warnings"]
    two = (
        '<section id="s01" data-at="First picture stays" data-kind="slide"><h1>First</h1></section>'
        '<section id="s02" data-at="second picture takes" data-kind="slide"><h1>Second</h1></section>'
    )
    cut = _compile(xv, two, long, 24)
    assert not _kinds(cut["warnings"]), cut["warnings"]
    assert [s["id"] for s in cut["slides"]] == ["s01", "s02"]

    # A phrase cue inside a long slide is a reveal, so the gap goes away.
    revealed = (
        '<section id="s01" data-at="First picture stays" data-kind="slide">'
        '<h1>First</h1><div data-at="second picture takes">Second</div></section>'
    )
    moved = _compile(xv, revealed, long, 24)
    assert "gap" not in _kinds(moved["warnings"]), moved["warnings"]
    body = moved["html"]
    assert 'data-t="' in body


def check_one_clock(app: str) -> None:
    root = ROOT / app
    bad = []
    for path in list(root.rglob("*.py")) + list(root.rglob("*.js")) + list(root.rglob("*.html")):
        if "tests" in path.parts:
            continue
        text = path.read_text(encoding="utf-8", errors="ignore")
        for i, line in enumerate(text.splitlines(), 1):
            if _LOCAL_150.search(line) and not line.lstrip().startswith("//"):
                bad.append(f"{path.relative_to(ROOT)}:{i}:{line.strip()[:120]}")
    assert not bad, bad
    pace = (root / "linedrive_azure" / "speaking_pace.py").read_text(encoding="utf-8")
    assert re.search(r"(?m)^HEYGEN_WPM = 175$", pace), app
    page = (root / "templates" / "index.html").read_text(encoding="utf-8")
    assert "const HEYGEN_WPM = 175;" in page, app
    # The explainer already prints server warnings on the slide row. Pacing
    # warnings use that list (m.warnings), including the minor ones.
    assert "function _xvAllWarnings(m)" in page
    assert "const server = (m.warnings || []).map" in page
    assert "w.minor ? '#64748b' : '#fbbf24'" in page
    assert "w.msg" in page


def check_copies(local, container) -> None:
    fixtures = [
        ("<h1>Hold</h1>", 0, 25),
        ("<h1>" + " ".join(["word"] * 40) + "</h1>", 0, 4),
        ('<h1>Hi</h1><div data-t="12">Next</div>', 0, 25),
        ("<h1>Six words fit on a beat</h1>", 0, 0.8),
    ]
    for body, t0, t1 in fixtures:
        assert local.pacing_warnings(body, t0, t1) == container.pacing_warnings(body, t0, t1), body
    assert local.HEYGEN_WPM == container.HEYGEN_WPM
    assert local.PATTERN_GAP_SECONDS == container.PATTERN_GAP_SECONDS
    assert local.ONSCREEN_WORD_SLACK == container.ONSCREEN_WORD_SLACK


def main() -> None:
    local = load("explainer_video_pacing_v3", APPS[0])
    container = load("explainer_video_pacing_container", APPS[1])
    for xv in (local, container):
        check_clock(xv)
        check_words_follow_the_reveal(xv)
        check_pattern_interrupt(xv)
        check_compile(xv)
    for app in APPS:
        check_one_clock(app)
    check_copies(local, container)
    print("PASS  pacing warnings flag dense slides and 20s still pictures, and the compile still returns the video")


if __name__ == "__main__":
    main()
