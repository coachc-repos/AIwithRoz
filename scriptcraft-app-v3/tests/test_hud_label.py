"""The section label in the top left corner can be turned off for a video (the user, 2026-12-18: "take all of
screne titles way on top away from the entire video BUT DO NOT regenerate the scene again"). Only the page
hides it: the compiled slides are the same."""
import json, os, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
tmp = Path(tempfile.mkdtemp())
os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = str(tmp / "channel")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(tmp / "settings.json")
(tmp / "settings.json").write_text(json.dumps({"output_dir": str(tmp / "out")}))
os.environ["SCRIPT_ARTIFACTS_BLOB_CONTAINER"] = ""
import explainer_video as xv

assert xv.hud_label_on({}) and xv.hud_label_on(None) and not xv.hud_label_on({"hud_label": False})
p = xv.ensure_sample_project(tmp, "Hud label")
on = p.compile()
assert on["hud_label"] is True and '"hud_label": true' in xv.page_html(on)
p.data["hud_label"] = False
p._compiled = None
off = p.compile()
assert off["hud_label"] is False and '"hud_label": false' in xv.page_html(off)
assert off["html"] == on["html"], "the slides are not changed"
rt = (ROOT / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
css = (ROOT / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
tpl = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
gui = (ROOT / "web_gui.py").read_text(encoding="utf-8")
assert "CFG.hud_label === false" in rt and "body.no-hud-label #hud-left { display: none; }" in css
assert 'id="xvHudLabel"' in tpl and "xvHudLabelToggle" in tpl and '"hud_label" in data' in gui
print("PASS test_hud_label")
