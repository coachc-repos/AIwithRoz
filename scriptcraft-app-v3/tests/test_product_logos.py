"""🏷️ One logo, one product (user, 2026-12-20: "please make clear the difference between grok and grok bot -- there
should be separate icons I upload for each for each of these elon weekly videos").

    python3 scriptcraft-app-v3/tests/test_product_logos.py
"""
import os, sys
from pathlib import Path
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "scriptcraft-app-v3"))
import explainer_video as xv

raw = ('<section id="s1"><img class="logo" data-logo="grok" alt="Grok" style="height:28px"> <span>Grok Bot</span>'
       '<img class="logo" data-logo="grok" alt="Grok" style="height:84px"> <span>Grok models</span>'
       '<svg><image data-logo="grok" x="1" y="2" width="9" height="9"/></svg>'
       '<img class="logo" data-logo="claude" alt="Claude Code"><b>the tool</b></section>')
out = xv.split_product_logos(raw, {})
assert out.count('data-logo="grok-bot" alt="Grok Bot"') == 1, out            # the logo beside "Grok Bot" is Grok Bot's
assert out.count('data-logo="grok" alt="Grok"') == 1 and '<image data-logo="grok" x="1"' in out      # "Grok models" and a bare mark stay Grok
assert 'data-logo="claude-code" alt="Claude Code"' in out
assert xv.split_product_logos(out, {}) == out
# a longer product the video has a logo for is told apart too
more = xv.split_product_logos('<img class="logo" data-logo="tesla" alt="Tesla"> Tesla Optimus walks', {"tesla-optimus": {"name": "Tesla Optimus"}})
assert 'data-logo="tesla-optimus" alt="Tesla Optimus"' in more
assert xv.slug("Grok Bot") == "grok-bot" and xv.logo_name_from_file("Grok Bot.png") == "Grok Bot"
src = (ROOT / "scriptcraft-app-v3" / "explainer_video.py").read_text()
assert "ONE LOGO, ONE PRODUCT" in src and 'data-logo="grok-bot" alt="Grok Bot" style="height:30px"><span>Grok Bot</span>' in src
assert 'data-logo="grok" alt="Grok" style="height:30px"><span>Grok Bot</span>' not in src
gui = (ROOT / "scriptcraft-app-v3" / "web_gui.py").read_text()
assert 'name = brand_file + Path(name).suffix.lower()' in gui
for name in ("explainer_video.py", "web_gui.py"):
    assert (ROOT / "scriptcraft-app-v3" / name).read_bytes() == (ROOT / "scriptcraft-app-v3-container" / name).read_bytes(), name
print("PASS  one logo, one product: Grok Bot has its own logo key, an upload is kept under the product's name for the next video")
