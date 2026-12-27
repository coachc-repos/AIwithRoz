"""🔢 Countdown numbers: in a countdown video, a large number comes on over the whole scene when the narration
says it.

The user (2026-12-27, on "10 Biggest AI Scandals of 2026"): "for the latest script (and other future
countdowns) there needs to be a large number that is put on top of the whole scene that is animated when the
narration says the number for each item."

The app finds where the narration names each item of the list ("Number ten is ...", "Number nine is ...") and
gives the page each number with its time on the video's clock. The page draws it (runtime.js placeCount): the
number comes on large over the whole frame as the word is said, holds for a moment and leaves. A video that
does not count its items shows none. No model call.

Only the standard library is imported at load.
"""
from __future__ import annotations

import re
from typing import Optional

OFF_KEY = "countdown_numbers_off"   # project.data: True turns them off for the video
MIN_ITEMS = 3                       # fewer numbered items than this: not a countdown
MOST = 50                           # the largest number that is shown
HOLD = 1.9                          # seconds a number is on screen, from the word "Number"

_ONES = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9,
         "ten": 10, "eleven": 11, "twelve": 12, "thirteen": 13, "fourteen": 14, "fifteen": 15, "sixteen": 16,
         "seventeen": 17, "eighteen": 18, "nineteen": 19}
_TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50}
_END = re.compile(r"[.!?…:][\"”’')\]]*$")


def on(data: Optional[dict]) -> bool:
    return not bool((data or {}).get(OFF_KEY))


def set_on(project, value: bool) -> None:
    with project.lock:
        if on(project.data) != bool(value):
            if value:
                project.data.pop(OFF_KEY, None)
            else:
                project.data[OFF_KEY] = True
            project.save()


def _bare(word) -> str:
    return re.sub(r"[^a-z0-9]+", "", str(word or "").lower())


def number_of(first, second="") -> tuple:
    """(the number, how many words it took) for the word or two after "Number": "ten" → (10, 1), "twenty" "one"
    → (21, 2), "7" → (7, 1); (0, 0) when it is not a number from 1 to MOST."""
    a, b = _bare(first), _bare(second)
    if a.isdigit():
        n = int(a)
        return (n, 1) if 1 <= n <= MOST else (0, 0)
    if a in _ONES:
        return _ONES[a], 1
    if a in _TENS:
        # ("twenty one": two words, but only when the first of them does not end the sentence)
        if b in _ONES and _ONES[b] < 10 and not _END.search(str(first or "")):
            n = _TENS[a] + _ONES[b]
            return (n, 2) if n <= MOST else (0, 0)
        return _TENS[a], 1
    return 0, 0


def find(words: list) -> list:
    """[{"n", "i"}] for each item the narration names: the word "Number" that starts a sentence, then the
    number. `words`: [[word, ...], ...] in spoken order. "i" is the place of the word "Number". A number is
    kept the first time it is named. [] when fewer than MIN_ITEMS different numbers are named (the video is
    not a countdown)."""
    out, seen = [], set()
    for i, row in enumerate(words or []):
        word = str(row[0] if isinstance(row, (list, tuple)) else row or "").strip()
        if _bare(word) != "number" or not word[:1].isupper():
            continue
        before = str(words[i - 1][0] if i and isinstance(words[i - 1], (list, tuple)) else (words[i - 1] if i else "")).strip()
        if i and not _END.search(before):
            continue                                    # "it sits at number one": said inside a sentence
        nxt = words[i + 1][0] if i + 1 < len(words) else ""
        nxt2 = words[i + 2][0] if i + 2 < len(words) else ""
        n, _used = number_of(nxt, nxt2)
        if n and n not in seen:
            seen.add(n)
            out.append({"n": n, "i": i})
    return out if len(out) >= MIN_ITEMS else []


def payload(project, compiled: dict) -> list:
    """[{"n", "t", "slide"}] in time order: each item's number and the second of the video its "Number" is
    said. [] when the video has them off or is not a countdown."""
    if not on(project.data):
        return []
    import explainer_freescene as _free
    import explainer_video as xv
    hidden = set(xv.hidden_slides_of(project.data)) if hasattr(xv, "hidden_slides_of") else set()
    words_all = xv.load_words(project)
    said = []                                           # [word, video seconds, slide] for every word of a shown slide
    for m in compiled.get("slides") or []:
        sid = str(m.get("id"))
        if sid in hidden or m.get("insert") or m.get("new_slide") or m.get("kind") in ("intro", "end", "credibility"):
            continue
        t0, t1 = float(m["t0"]), float(m["t1"])
        n0 = t0 - xv.narr_lag(compiled.get("clock"), t0)
        for w, t in _free.scene_words(words_all, n0, n0 + (t1 - t0)):
            said.append([w, round(t0 + t, 3), sid])
    return [{"n": hit["n"], "t": said[hit["i"]][1], "slide": said[hit["i"]][2]} for hit in find(said)]
