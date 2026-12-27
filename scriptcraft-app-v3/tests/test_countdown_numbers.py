"""🔢 Countdown numbers (user, 2026-12-27): "a large number that is put on top of the whole scene that is animated
when the narration says the number for each item", in the latest script "and other future countdowns".
Offline: no model call, no network."""
import sys
from pathlib import Path

APP = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(APP))
import explainer_countdown as cd  # noqa: E402


def words(text):
    return [[w, i * 0.4] for i, w in enumerate(text.split())]


def check_find():
    said = words("I rank them by the whole bill. Number ten is Musk versus Altman. He got nothing. "
                 "It sits at number one. Number nine is the people who walked out. That is why it is number two. "
                 "Number eight is the copying fight. Number nine came before.")
    got = cd.find(said)
    assert [g["n"] for g in got] == [10, 9, 8], got                 # each item once, in spoken order
    assert all(said[g["i"]][0] == "Number" for g in got)
    # "number one" inside a sentence is not an item; two items are not a countdown
    assert cd.find(words("It sits at number one. Number two is next. Number three is last.")) == []
    assert cd.find(words("Number 7 is a. Number twenty one is b. Number Three is c.")) and \
        [g["n"] for g in cd.find(words("Number 7 is a. Number twenty one is b. Number Three is c."))] == [7, 21, 3]
    assert cd.number_of("sixty") == (0, 0) and cd.number_of("ten,") == (10, 1) and cd.number_of("0") == (0, 0)
    print("ok    the items of a countdown are found where the narration starts a sentence with Number and a number")


def check_page():
    video = (APP / "explainer_video.py").read_text(encoding="utf-8")
    run = (APP / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
    css = (APP / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
    for needle in ('"countdown": [c for c in (countdown or [])', "countdown=countdown_numbers(project, compiled)",
                   "def countdown_numbers(project"):
        assert needle in video, needle
    # the preview page is built in web_gui.py, apart from the render page: it gets the numbers too
    assert "countdown=_xv.countdown_numbers(p, comp)" in (APP / "web_gui.py").read_text(encoding="utf-8")
    for needle in ("CFG.countdown", "function placeCount(t)", "placeCount(t);", "countEl.id = 'xv-count'", "popCurve(a)"):
        assert needle in run, needle
    assert "#xv-count {" in css and "z-index: 860" in css
    # the presenter captions: each word grows on as it is said (no wipe from the left)
    assert "'scale(' + ws.toFixed(4) + ')'" in run and "inset(-20% ' + ((1 - e) * 104)" not in run
    for copy in ("explainer_countdown.py", "static/explainer/runtime.js", "static/explainer/design.css"):
        twin = APP.parent / "scriptcraft-app-v3-container" / copy
        assert twin.is_file() and twin.read_bytes() == (APP / copy).read_bytes(), copy
    print("ok    the page gets the numbers and draws them over the stage; the container copy is the same")


if __name__ == "__main__":
    check_find()
    check_page()
    print("PASS  countdown numbers")
