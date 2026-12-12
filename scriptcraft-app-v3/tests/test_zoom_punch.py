"""🔎 Zoom punch on the presenter's full-screen stretches.

User, 2026-12-11: "for scenes with Roz full screen I want a quick zoom punch when a point is
emphasized like youtube videos do."

- Only where she fills the frame; never in the first moments of a stretch; never two close together.
- The sentence that carries the point: a stressed word, a number, a contrast, her own view.
- A punch that ends with the stretch stays in until the cut.
- The render (zoompan on that footage) and the preview (a scale on her video) use the same times.
- A tick box turns it off.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_zoom_punch.py
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_punch as xp  # noqa: E402


def words_of(text: str, t0: float = 0.0, step: float = 0.4) -> list:
    out, t = [], t0
    for w in text.split():
        out.append({"text": w, "start": round(t, 3), "end": round(t + step * 0.8, 3)})
        t += step + (0.5 if w[-1] in ".?!" else 0.0)
    return out


def main() -> None:
    w = words_of("Here is how it works today. The lab gets the briefing first. Only five labs get it. "
                 "Then the others wait for news. I think that is wrong.")
    end = w[-1]["end"] + 0.5
    sents = xp.sentences(w, 0.0, end)
    assert [s["text"] for s in sents][2] == "Only five labs get it." and len(sents) == 5
    assert xp.score(sents[2], set()) >= 3.0 and xp.score(sents[1], set()) < xp.SCORE_MIN       # a number, a contrast, short
    assert xp.score(sents[1], {sents[1]["i0"] + 1}) >= 2.0                                         # a stressed word
    got = xp.window_punches(w, 0.0, end)
    assert len(got) == 2, got
    a, b = got[0]
    assert abs(a - (sents[2]["t0"] - 0.06)) < 0.01 and abs(b - (sents[2]["t1"] + 0.18)) < 0.01     # the whole sentence
    assert got[1][0] > b + xp.GAP - 0.01 and got[1][1] > end                                       # the last one stays in to the cut
    assert all(x >= xp.LEAD for x, _y in got)                                                      # it opens at normal size
    assert xp.window_punches(w, 0.0, 4.0) == []                                                    # too short a stretch
    assert xp.window_punches(words_of("Then we wait. Then we go on. Then it ends here."), 0.0, 8.0) == []      # no point: none
    # Only full-screen stretches, on the narration's clock.
    comp = {"host_windows": [{"t0": 100.0, "t1": 110.0, "layout": "full", "narr_lag": 80.0},
                             {"t0": 120.0, "t1": 130.0, "layout": "left-tall", "narr_lag": 80.0},
                             {"t0": 140.0, "t1": 150.0, "layout": "full", "narr_lag": 80.0, "insert": "vi_1"},
                             {"t0": 160.0, "t1": 170.0, "layout": "full", "pending": True}]}
    assert xp.full_spans(comp) == [(20.0, 30.0, 80.0)]
    assert xp.punch_on({}) and xp.punch_on({"host_punch": True}) and not xp.punch_on({"host_punch": False})
    # The render: one zoompan on the footage of that stretch, timed from where the footage starts.
    f = xp.punch_filter([[22.0, 25.0], [90.0, 92.0]], 20.0, 20.0, 30.0, 3840, 2160, 30)
    assert f.startswith("zoompan=z='1+0.140*min(1,clip((in_time-2.000)/0.12,0,1)*clip((5.000-in_time)/0.12,0,1))'") and f.endswith("s=3840x2160:fps=30,")
    assert "x='(iw-iw/zoom)*0.5'" in f and "y='(ih-ih/zoom)*0.36'" in f and "92" not in f
    assert xp.punch_filter([[90.0, 92.0]], 20.0, 20.0, 30.0, 1920, 1080, 30) == ""
    for app in APPS:
        base = ROOT / app
        assert (base / "explainer_punch.py").read_bytes() == (ROOT / APPS[0] / "explainer_punch.py").read_bytes()
        xvsrc = (base / "explainer_video.py").read_text(encoding="utf-8")
        for needle in ('punch = _xp.punch_filter(plan["punch"], origin, s, e, box["w"], box["h"], FPS)',
                       '"punch": __import__("explainer_punch").punches(self, compiled) if host else [],',
                       '"punch": host.get("punch") or {},'):
            assert needle in xvsrc, (app, needle)
        js = (base / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "if (!ins && best === 'full' && PUNCH.length) {" in js and "st.transform = pz > 1.0005 ? 'scale('" in js, app
        html = (base / "templates" / "index.html").read_text(encoding="utf-8")
        assert 'id="xvPunch" checked onchange="xvPunchToggle(this.checked)"' in html and "s.glass, s.host_punch," in html, app
        gui = (base / "web_gui.py").read_text(encoding="utf-8")
        assert 'if "host_punch" in data:' in gui and '"host_punch": d.get("host_punch", True) is not False,' in gui, app
    print("PASS  zoom punch: the sentence that carries the point, full screen only, the same in the render and the preview")


if __name__ == "__main__":
    main()
