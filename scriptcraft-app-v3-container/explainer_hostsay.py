"""Words over the presenter: a caption that paints on as she says it, or a message bubble.

The user, 2026-12-16, of a small gold label blown up in a narrow column over the presenter's clip
("A PLANNER YOU OWN WINS"): "the text you are putting on the presenter clips is terrible. It should
be much more stylized and paint on while talking or in a message bubble".

On a slide where the presenter fills the frame (data-host="full"), a line of words is one of:
    <div class="host-say">A planner you <em>own</em> wins</div>      big capitals, painted on word by word
    <div class="host-bubble">Done means it passes the test</div>     a message bubble, the same painting
The compile (paint) splits the line into words and gives each the second it is spoken (counted from
the slide's start), from the narration's own word times; the page (runtime.js placeHostSay) paints each word in at its second.
A plain label, headline or lead the writer put over the presenter (an older slide) becomes a
host-say here, so no slide needs a rewrite.
"""

import html as _html
import re

SAY, BUBBLE = "host-say", "host-bubble"
MAX_WORDS = 14                       # a caption, not a paragraph: longer text is left as it is
WORD_GAP = 0.34                      # seconds a word, when the line is not in the narration
MIN_WIDTH = {SAY: 640, BUBBLE: 520}
_PLAIN = ("kicker", "headline", "lead", "eyebrow")
_EL = re.compile(
    r"<(?P<tag>div|p|h1|h2|h3)(?P<attrs>(?:\s+[\w:-]+(?:=\"[^\"]*\")?)*)\s*>(?P<inner>(?:[^<]|</?(?:em|strong|b|br)\s*/?>)*)</(?P=tag)>",
    re.S)
_CLASS = re.compile(r'\sclass="([^"]*)"')
_STYLE = re.compile(r'\sstyle="([^"]*)"')
_T = re.compile(r'\sdata-t="([\d.]+)"')
_NORM = re.compile(r"[^a-z0-9]+")


def _norm(w: str) -> str:
    return _NORM.sub("", str(w or "").lower())


def _words(inner: str) -> list:
    """[(word, is a key word)] of a line; a key word is inside <em>, <strong> or <b>."""
    out, key = [], False
    for part in re.split(r"(</?(?:em|strong|b|br)\s*/?>)", inner):
        tag = part.lower().replace(" ", "")
        if tag in ("<em>", "<strong>", "<b>"):
            key = True
        elif tag in ("</em>", "</strong>", "</b>"):
            key = False
        elif not tag.startswith("<"):
            out.extend((w, key) for w in _html.unescape(part).split())
    return out


def word_times(words: list, tl, t0: float, t1: float, cue: float) -> list:
    """The second each word of the line is spoken. The line is looked for in the slide's own narration
    (from its cue on, then from the slide's start); a line that is not spoken comes in from its cue
    at an even pace."""
    want = [_norm(w) for w in words]
    toks = [(tok, s) for tok, s, _e in getattr(tl, "toks", []) if t0 - 0.4 <= s <= t1 + 0.4]
    have = [_norm(t) for t, _s in toks]
    best = None
    for start in range(len(have)):
        i, hits, times = start, 0, []
        for w in want:
            # the next few spoken words may hold this one (a word the caption leaves out, a number said in words)
            j = next((k for k in range(i, min(i + 3, len(have))) if w and have[k] == w), None)
            if j is None:
                times.append(None)
            else:
                times.append(toks[j][1])
                hits += 1
                i = j + 1
        if hits >= max(2, round(len(want) * 0.7)) and times[0] is not None:
            score = (hits, -abs(toks[start][1] - cue))
            if best is None or score > best[0]:
                best = (score, times)
    if best is None:
        return [round(cue + 0.1 + k * WORD_GAP, 3) for k in range(len(words))]
    times, last = [], None
    for k, t in enumerate(best[1]):         # a word that was not heard follows the one before it
        t = t if t is not None else (last + 0.18 if last is not None else cue)
        last = t
        times.append(round(t, 3))
    return times


def paint(body: str, tl, t0: float, t1: float) -> str:
    """The section's body with every line over the presenter made a painted caption (see the module's
    words). Anything that is not a short plain line is left as it is."""
    def swap(m):
        attrs = m.group("attrs") or ""
        cm = _CLASS.search(attrs)
        classes = (cm.group(1) if cm else "").split()
        kind = BUBBLE if BUBBLE in classes else SAY if (SAY in classes or m.group("tag") in ("h1", "h2")
                                                        or any(c in classes for c in _PLAIN)) else ""
        if not kind or "ph-pending" in classes or "data-ph=" in attrs or "data-anim=\"count" in attrs:
            return m.group(0)
        words = _words(m.group("inner"))
        if not (1 <= len(words) <= MAX_WORDS):
            return m.group(0)
        if kind == SAY and len(words) >= 3 and not any(k for _w, k in words):
            # No word marked: the longest one carries the brush stroke (the later of two as long).
            best = max(range(len(words)), key=lambda i: (len(_norm(words[i][0])), i))
            if len(_norm(words[best][0])) >= 4:
                words[best] = (words[best][0], True)
        tm = _T.search(attrs)
        cue = float(tm.group(1)) if tm else t0 + 0.3
        times = word_times([w for w, _k in words], tl, t0, t1, cue)
        # Seconds from the slide's start, not on the video's clock: a slide moved later (a video slide put in
        # before it) keeps its words in step.
        spans = " ".join(f'<span class="hw{" key" if key else ""}" data-wr="{max(0.0, t - t0):.3f}">{_html.escape(w)}</span>'
                         for (w, key), t in zip(words, times))
        keep = [c for c in classes if c not in _PLAIN and c not in (SAY, BUBBLE)]
        attrs = _CLASS.sub("", attrs)
        sm = _STYLE.search(attrs)
        if sm:      # where the writer put it stays; its type size and narrow column do not
            rules = [r.strip() for r in sm.group(1).split(";") if r.strip()]
            rules = [r for r in rules if not re.match(r"(?i)(font|line-height|letter-spacing|color|text-transform|width|max-width)\b", r)]
            attrs = _STYLE.sub("", attrs) + (f' style="{"; ".join(rules)}"' if rules else "")
        # The whole line is there from its first word (each word paints itself in): no pop of the block.
        attrs = re.sub(r'\sdata-anim="[^"]*"', "", attrs)
        return f'<div class="{" ".join([kind] + keep)}"{attrs} data-first="{max(0.0, min(times) - t0):.3f}">{spans}</div>'
    return _EL.sub(swap, body)
