"""Shorts are cut where their words are in the finished file (2026-12-09).

The user: "the shorts cuts are not good and need a lot of work to cut in the right place, words are being cut
off, they are not top cuts and having it cut where there are video clips doesn't make sense". The cuts were
chosen on the narration's clock and cut from the finished file at the same seconds; the file also holds the
intro and the video slides and leaves hidden scenes out.

Run: venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_shorts_file_clock.py
"""
import os
import sys
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import explainer_video as xv      # noqa: E402
import explainer_shorts as xs     # noqa: E402


def _timeline():
    """Twelve sentences of 5 s (4.6 s of words, a short gap), six words each."""
    words = []
    for k in range(12):
        t = k * 5.0
        for j in range(6):
            text = f"w{k}_{j}" + ("." if j == 5 else "")
            if k == 7 and j == 0:
                text = "Ninety"
            words.append({"text": text, "start": round(t + j * 0.75, 3), "end": round(t + j * 0.75 + 0.6, 3)})
    return xv.Timeline(words, 60.0)


def _compiled():
    # A video slide of 20 s where the narration is at 10 s; the video starts at 0 and ends at 80.
    clock = xv.narration_clock(60.0, hook_end=0.0, intro_dur=0.0, end_dur=0.0,
                               gaps=[{"kind": "insert", "id": "vi_1", "at": 10.0, "dur": 20.0}])
    return {"clock": clock, "start": 0.0, "end": 80.0, "slides": []}


def test_stretches():
    comp = _compiled()
    assert xs.stretches(comp, []) == [{"n0": 0.0, "n1": 10.0, "f0": 0.0}, {"n0": 10.0, "n1": 60.0, "f0": 30.0}]
    # a scene hidden from 50 to 60 on the video's clock (narration 30 to 40): the file is 10 s shorter after it
    got = xs.stretches(comp, [(50.0, 60.0)])
    assert got == [{"n0": 0.0, "n1": 10.0, "f0": 0.0}, {"n0": 10.0, "n1": 30.0, "f0": 30.0},
                   {"n0": 40.0, "n1": 60.0, "f0": 50.0}], got
    print("ok: the narration's stretches in the finished file")


def test_cuts():
    tl, comp = _timeline(), _compiled()
    parts = xs.stretches(comp, [(50.0, 60.0)])
    rows = xs.pick_rows(tl, parts)
    assert [r["group"] for r in rows] == [1, 1, 2, 2, 2, 2, 3, 3, 3, 3], "hidden sentences are not offered"
    picks = [{"a": 40.0, "b": 54.35, "title": "Ninety things", "why": "A number first."}]
    got = xs.choose_cuts(tl, [], hook="w0_0 w0_1 w0_2", parts=parts, picks=picks)
    cuts = got["cuts"]
    assert cuts, got
    for c in cuts:
        a, b = c["narr"]
        st = xs._stretch_of(parts, a, b)
        assert st, ("a Short lies inside one stretch", c)
        assert abs((c["start"] - a) - (st["f0"] - st["n0"])) < 0.002, "its place in the file, not on the narration"
        # no word is cut: every word starts and ends inside or outside, none straddles an edge
        for w in tl.words:
            assert not (w["start"] < a < w["end"]) and not (w["start"] < b < w["end"]), (c, w)
        assert c["cues"] and c["cues"][0]["start"] >= 0 and c["cues"][-1]["end"] <= c["seconds"] - c["hold"] + 0.001
    pick = next(c for c in cuts if c["title"] == "Ninety things")
    assert abs(pick["start"] - 50.0) < 0.002 and pick["why"] == "A number first.", "narration 40 s is at 50 s in the file"
    assert abs(pick["cues"][0]["start"] - (40.0 - pick["narr"][0])) < 0.002, "captions keep their words' times"
    # the opening is 10 s before the video slide: a hook of whole sentences, inside the first stretch
    hook = next((c for c in cuts if c["role"] == "hook"), None)
    assert hook and hook["narr"][1] <= 10.0 and abs(hook["end"] - hook["narr"][1]) < 0.002
    # an opening a video slide cuts after 5 s is no hook Short
    clock = xv.narration_clock(60.0, hook_end=0.0, intro_dur=0.0, end_dur=0.0,
                               gaps=[{"kind": "insert", "id": "vi_1", "at": 5.0, "dur": 20.0}])
    short = xs.choose_cuts(tl, [], hook="w0_0 w0_1", parts=xs.stretches({"clock": clock, "start": 0, "end": 80}, []))
    assert all(c["role"] != "hook" for c in short["cuts"]) and "no hook Short" in short["note"]
    # without stretches (an old caller) nothing changes
    old = xs.choose_cuts(tl, [], hook="w0_0 w0_1")
    assert all("narr" not in c for c in old["cuts"])
    print("ok: cuts lie in one stretch, on whole words, at their place in the file")


class _Msg:
    def __init__(self, text):
        self.content = [type("B", (), {"type": "text", "text": text})()]
        self.usage = type("U", (), {"input_tokens": 10, "output_tokens": 5})()
        self.stop_reason = "end_turn"


class _Client:
    def __init__(self, text):
        self.text, self.sent = text, None
        self.messages = self

    def create(self, **kw):
        self.sent = kw
        return _Msg(self.text)


def test_picker():
    tl = _timeline()
    parts = xs.stretches(_compiled(), [(50.0, 60.0)])
    rows = xs.pick_rows(tl, parts)
    # 3-5 is one group; 2-3 crosses the video slide; 9-99 names a sentence that is not there
    client = _Client('{"picks": [{"first": 3, "last": 5, "title": "T", "why": "W"}, '
                     '{"first": 2, "last": 3, "title": "X", "why": "X"}, {"first": 9, "last": 99, "title": "Y", "why": "Y"}]}')
    got = xs.pick_with_claude(client, title="A title", rows=rows)
    assert len(got["picks"]) == 1 and got["picks"][0]["a"] == rows[2]["a"] and got["picks"][0]["b"] == rows[4]["b"]
    assert "GROUP 2" in client.sent["messages"][0]["content"] and client.sent["model"] == xs.PICK_MODEL
    print("ok: Claude's picks are checked (one group, real sentences)")


def test_wiring():
    py = (ROOT / "explainer_video.py").read_text(encoding="utf-8")
    gui = (ROOT / "web_gui.py").read_text(encoding="utf-8")
    assert 'rec["hidden"] = [[round(float(a), 3), round(float(b), 3)] for a, b in cut]' in py
    assert "picker=picker)" in gui and "_xs.pick_with_claude(client, title=title, rows=rows)" in gui
    for name in ("explainer_shorts.py", "explainer_video.py", "web_gui.py"):
        assert (ROOT.parent / "scriptcraft-app-v3-container" / name).read_bytes() == (ROOT / name).read_bytes(), name
    print("ok: renders record their hidden stretches; the plan asks Claude; the container copy matches")


if __name__ == "__main__":
    test_stretches()
    test_cuts()
    test_picker()
    test_wiring()
    print("ALL OK")
