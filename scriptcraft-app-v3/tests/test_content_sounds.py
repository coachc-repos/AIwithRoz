"""A sound for each kind of content (user, 2026-12-10: "Add other sounds for slides other than the
default pong sound eg sub lists, etc. not random just different sounds for different slide content
types"). What a thing IS picks its sound (runtime.js sfxKindOf): a list row ticks, a row under a row
ticks lighter, a numbered row tocks, a big figure thuds, a label pops, a card swishes, a chart bar
rises, a quote chimes, a piece of a drawing in a run pops softly. The same page gives the same
sounds every time, in the preview and the render.

The same day: "I don't want sounds on transitions just points and special effects once the slides are
showing": nothing sounds under a slide's entrance effect, and a card sliding in has no sound.

    python scriptcraft-app-v3/tests/test_content_sounds.py
"""
from __future__ import annotations

import array
import math
import os
import sys
import tempfile
import wave
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_video as xv  # noqa: E402
import test_video_slides as tv  # noqa: E402

NEW = ("sub", "step", "stat", "chip", "part", "bar", "card", "quote")

# One of each kind, half a second apart (data-at="+seconds" needs no transcript).
RAW = ('<section id="s01" data-at="Elon Musk said one" data-kind="slide">'
       '<ul><li data-anim="rise" data-at="+0.5">A row<ul><li data-anim="rise" data-at="+1.0">A row under it</li></ul></li></ul>'
       '<div class="rb" data-anim="fade" data-at="+1.5"><div class="nb">1</div><div class="tx">Forecast</div></div>'
       '<div class="card stat" data-anim="pop" data-at="+2.0"><div class="huge">$2.3T</div></div>'
       '<span class="chip" data-anim="pop" data-at="+2.5">Label</span>'
       '<div class="card" data-anim="left" data-at="+3.0">A card</div>'
       '<div class="bar" data-anim="wipe-up" data-at="+3.5" style="width:40px;height:200px"></div>'
       '<blockquote data-anim="rise" data-at="+4.0">The exact words</blockquote>'
       '<svg width="300" height="100" viewBox="0 0 300 100"><g data-anim="pop" data-stagger="0.5" data-at="+4.5">'
       '<circle cx="40" cy="50" r="20"/><circle cx="140" cy="50" r="20"/></g>'
       '<g data-anim="fade" data-at="+5.6"><circle cx="240" cy="50" r="20"/></g></svg>'
       '<div class="big" data-anim="stamp" data-at="+6.0">9</div>'
       '<div class="card" data-anim="pop" data-at="+6.5">Not a list</div>'
       '<h2 class="h2" data-anim="words" data-at="+7.0">A headline</h2>'
       '<span class="chip" data-anim="pop" data-at="+7.5" data-sfx="none">Quiet</span>'
       '<div class="kicker" data-anim="fade" data-at="+5.3" data-sfx="quote">Named</div>'
       '<div class="list" data-anim="rise" data-stagger="0.3" data-at="+8.0"><div class="it">One'
       '<div class="list" data-anim="rise" data-stagger="0.2" data-at="+8.6"><div>One a</div><div>One b</div></div></div>'
       '<div class="it">Two</div></div>'
       '</section>\n')
# The slide has fifteen things that could sound. Few sounds on a slide (user, 2026-12-11: "there are too many
# things being added as sounds and there should be different sounds per object type per slide"): five are
# kept, one for each kind of thing, the kinds that say most first.
WANT = [(0.5, "item"), (1.0, "sub"), (1.5, "step"), (2.0, "stat"), (3.5, "bar")]


def samples(path: Path) -> array.array:
    with wave.open(str(path), "rb") as w:
        a = array.array("h")
        a.frombytes(w.readframes(w.getnframes()))
    return a


def band(x: list, hz: float, sr: int = 48000) -> float:
    """How much of one frequency a sound has (Goertzel), per sample."""
    k = 2 * math.cos(2 * math.pi * hz / sr)
    a = b = 0.0
    for v in x:
        a, b = v + k * a - b, a
    return math.sqrt(max(0.0, a * a + b * b - k * a * b)) / max(1, len(x))


def main() -> None:
    # The sounds: every kind is there, short, no louder than a button click, the same every time,
    # and each new one is a different sound (length and where its energy sits), not the list tick again.
    tick = xv.sfx_click("item")
    made = {k: xv.sfx_click(k) for k in NEW}
    for k, x in made.items():
        assert k in xv.SFX_KINDS and x == xv.sfx_click(k), k
        assert 0.04 <= len(x) / xv.SFX_SR <= 0.5 and 0.09 < max(abs(v) for v in x) <= 0.30 + 1e-6, (k, len(x))
        assert abs(x[-1]) < 0.01, k                                   # it ends without a snap
        assert x != tick and xv.sfx_wav_bytes(k)[:4] == b"RIFF", k
    names = list(made)
    for i, k in enumerate(names):
        for j in names[i + 1:]:
            assert made[k] != made[j], (k, j)
    assert band(made["bar"], 640) > 4 * band(made["card"], 640) and band(made["card"], 5000) > 50 * band(made["bar"], 5000)              # a note against a swish of air
    assert len(made["sub"]) < len(tick) and max(abs(v) for v in made["sub"]) < max(abs(v) for v in tick)   # lighter
    assert band(made["stat"], 110) > 6 * band(made["stat"], 1650)             # a low thud
    assert band(made["step"], 880) > 2 * band(tick, 880)                      # a lower tock than the tick
    assert band(made["chip"], 1200) > band(made["part"], 1200) * 2            # the label's pop is the higher one
    # The page names the kind from what each thing is.
    p = tv.make_project(Path(tempfile.mkdtemp(prefix="xv-kinds-")))
    p.add_version(xv.split_sections(RAW), "build", "checks")
    comp = p.compile()
    page = xv.write_page(p, comp, "render", "render.html")
    t0 = next(s for s in comp["slides"] if s["id"] == "s01")["t0"]
    ev = [(round(e["t"] - t0, 1), e["kind"]) for e in xv.sfx_events(page)]
    assert ev == WANT, ev
    assert len({k for _t, k in ev}) == len(ev)                                 # each kind once: no kind repeats
    assert xv.sfx_events(page) == xv.sfx_events(page)                          # not random
    # The render's track has each sound at its moment.
    track = Path(tempfile.mkdtemp(prefix="xv-kinds-t-")) / "sfx.wav"
    n = xv.sfx_track(xv.sfx_events(page), t0, 11.0, track)
    a = samples(track)
    assert n == len(WANT), n
    for t, k in WANT:
        i = int(t * 48000)
        got = [v / 32767 for v in a[i:i + len(made.get(k) or tick)]]
        want = made.get(k) or tick
        assert max(abs(g - w) for g, w in zip(got, want)) < 0.002, (t, k)
    assert max(abs(v) for v in a[int(7.0 * 48000):int(7.9 * 48000)]) == 0       # a headline, a quiet chip: nothing
    # Both apps carry it; the preview fetches any kind the page lists.
    for app in APPS:
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        for needle in ("function sfxKindOf(it, s) {", "var kind = sfxKindOf(it, s);", "if (named === 'none' || named === 'off') return '';",
                       "if ((list || step) && sfxIsSub(e, s.el)) return 'sub';", "(SFX_RANK[x.kind] || 0) > (SFX_RANK[last.kind] || 0)",
                       "if (it.t < showing - 0.02) return;", "var showing = s.t0 + (s.fx && s.fx !== 'cut'"):
            assert needle in js, (app, needle)
        py = (ROOT / app / "explainer_video.py").read_text(encoding="utf-8")
        for k in NEW:
            assert f'"{k}": {{' in py, (app, k)
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert "if kind not in _xv.SFX_KINDS:" in gui
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert "[...new Set(_xv.sfx.map(e => e.kind))].forEach(k => { if (k !== 'typing') _xvSfxBuf(k); });" in html
        assert "a lighter tick on a sub-item, a tock on a numbered row, a thud on a big figure" in html
    print("ok    a sound for each kind of content: list row, sub-item, numbered row, figure, label, card, bar, quote, drawing part")


if __name__ == "__main__":
    main()
