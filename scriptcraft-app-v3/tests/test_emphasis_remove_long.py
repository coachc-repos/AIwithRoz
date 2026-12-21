"""Remove works on a long post underline (user, 2026-12-21: "I'm not able to remove any underlines now??").
The list shows a post phrase cut at 80 characters and Remove sends that back; the removal must still match."""
import sys
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import explainer_articles as xa

LONG = "either revenue must be at least break even or the user must allow Grok to train on the data, he wrote"
assert len(LONG) > 80
slides = [{"id": "s18", "t0": 0.0, "t1": 12.0, "spoken": "He said " + LONG + ".", "text": LONG}]
words = [{"text": w, "start": i * 0.4, "end": i * 0.4 + 0.3} for i, w in enumerate(("He said " + LONG).split())]
proofs = [{"slide": "s18", "phrase": LONG}]
base = {"enabled": True, "slides": {}, "removed": [], "added": []}
marks = xa.collect_marks("", slides, words, None, base, "", None, proofs)
mine = [m for m in marks if m["source"] == "x"]
assert len(mine) == 1 and mine[0]["phrase"] == LONG[:80], marks
shown = mine[0]["phrase"]                                   # what the Remove button sends back


class P:
    import threading
    lock = threading.RLock()
    def __init__(self): self.data = {}
    def save(self): pass


p = P()
prefs = xa.remove_emphasis(p, "s18", shown)
after = xa.collect_marks("", slides, words, None, prefs, "", None, proofs)
assert not [m for m in after if m["source"] == "x"], after
other = xa.collect_marks("", slides, words, None, {**base, "removed": [{"slide": "s19", "phrase": shown}]}, "", None, proofs)
assert [m for m in other if m["source"] == "x"], "a removal on another slide leaves this one"
print("OK long underline removed")
