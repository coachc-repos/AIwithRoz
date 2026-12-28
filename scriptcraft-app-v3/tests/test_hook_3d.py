"""🔥 The hook in 3D (user, 2026-12-27: "the hook scenes MUST be more exciting, more action, more advanced 3D scenes").
Offline: no model call."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import explainer_freescene as fr  # noqa: E402

comp = {"slides": [{"id": "s01", "kind": "hook-card", "t0": 0.0, "t1": 2.0, "section": "Cold open"},
                   {"id": "s08", "kind": "scene", "t0": 15.8, "t1": 18.3, "section": "Cold open"},
                   {"id": "xv-intro", "kind": "intro", "t0": 18.3, "t1": 22.9, "section": "Intro", "insert": True},
                   {"id": "s09", "kind": "slide", "t0": 22.9, "t1": 29.3, "section": "The ranking"},
                   {"id": "s12", "kind": "scene", "t0": 53.5, "t1": 65.9, "section": "The ranking"}]}
assert fr.hook_ids(comp) == ["s01", "s08"] and fr.hook_end(comp) == 18.3
no_intro = {"slides": [m for m in comp["slides"] if m["kind"] != "intro"]}
assert fr.hook_ids(no_intro) == ["s01", "s08"], "with no intro the hook is the first section"
one = {"slides": [{"id": "a", "kind": "scene", "t0": 4.0, "t1": 9.0, "section": "x"}, {"id": "b", "kind": "scene", "t0": 40.0, "t1": 50.0, "section": "x"}]}
assert fr.hook_ids(one) == ["a"], "one section only: the first 30 seconds"
req = {"id": "s01", "dur": 2.0, "words": [["Nvidia", 0.2]], "hook": True}
text = fr.task_text(req)
for want in ("THIS SCENE IS IN THE HOOK", "ACTION FROM THE FIRST FRAME", "THE CAMERA NEVER STOPS", "A HIT ON THE KEY WORD",
             "These rules win over rule 5"):
    assert want in text, want
assert "IN THE HOOK" not in fr.task_text(dict(req, hook=False))
gui, tpl = (ROOT / "web_gui.py").read_text(encoding="utf-8"), (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
assert 'if action == "hook":' in gui and "_free.hook_ids(p.compile())" in gui
assert "async function xvHook3d()" in tpl and 'onclick="xvHook3d()"' in tpl and "action: 'hook'" in tpl
# a click on a scene: while playing to the scene's first frame; paused, Play then starts the scene from its first frame
assert "function _xvGoTo(m, shown)" in tpl and "_xv.goFrom = { t: _xv.t, t0: first };" in tpl
assert "if (_xv.goFrom && Math.abs(_xv.t - _xv.goFrom.t) < 0.02) xvScrubTo(_xv.goFrom.t0);" in tpl
assert "_xv.heldNarr = true; a.pause();" in tpl, "the narration clock waits for a clip too"
assert 'request.args.get("v") == str(int(path.stat().st_mtime))' in gui and '"private, max-age=604800, immutable"' in gui, "kept only under the file's own time"
# a replayed cartoon clip: the clock waits while it goes to its place, and it is sent there once
run = (ROOT / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
for want in ("var busy = !!V.seeking;", "(V.readyState < 2 || (V.seeking && V.paused) || (S.went && performance.now() - S.went > 160))", "function toonWake(S, start, t)", "TOON_DRIFT = 1.5", "Math.abs(off) > TOON_DRIFT", "function toonRewind(v)", "toonRewind(S.vid); continue;",
             # on the first frame of a play, a jump or a shot the clip is put in step once; a clip at its end is not sent back
             "toonJump = !!d.playing !== toonPlay || nt < lastT - 0.05 || nt > lastT + 0.5;", "fresh = toonJump || !S.live || V.loop || S.idle != null",
             "if (V.currentTime >= len - 0.05 && off >= -0.12) { /* at its end */ }"):
    assert want in run, want
for f in ("explainer_freescene.py", "web_gui.py", "templates/index.html", "static/explainer/runtime.js"):
    assert (ROOT / f).read_bytes() == (ROOT.parent / "scriptcraft-app-v3-container" / f).read_bytes(), f + ": the cloud copy differs"
print("PASS  the hook's scenes are written to the action rules; one button makes every hook scene 3D; a replayed clip is waited for")
