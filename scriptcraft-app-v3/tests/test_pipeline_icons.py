"""The Process Script pipeline circles use drawn, colour-filled icons.

Since 2026-11-25 each stage icon is a symbol (sp-*) in the page's icon sheet,
drawn in the toolbar's line style with colour fills. HeyGen and ElevenLabs keep
their logo files. Since 2026-11-27 the main toolbar's drawn icons (tb-*) are in
the same colour style; the toolbar's logo images (X, LinkedIn, DaVinci, Grok,
YouTube, Word) are unchanged. Both app copies carry the same page.

    python scriptcraft-app-v3/tests/test_pipeline_icons.py
"""
from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
LOGOS = {"heygen": "heygen_icon.png", "elevenlabs": "icons8-elevenlabs-500.png"}


def check(app: str) -> int:
    html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
    block = html.split("window._spsStages = {", 1)[1].split("};", 1)[0]
    stages = dict(re.findall(r"^\s*(\w+):\s*\{[^\n]*?icon:\s*(.+?), status:", block, re.M))
    order = re.search(r"const _SPS_ORDER = \[(.*?)\];", html).group(1)
    keys = re.findall(r"'(\w+)'", order)
    assert keys and set(keys) == set(stages), (keys, sorted(stages))
    sprite = re.search(r'<svg width="0" height="0".*?</defs></svg>', html, re.S).group(0)
    drawn = 0
    for key, icon in stages.items():
        if key in LOGOS:
            assert LOGOS[key] in icon, (key, icon)
            continue
        m = re.fullmatch(r"_spsIco\('([\w-]+)'\)", icon)
        assert m, f"{key} is not a drawn icon: {icon}"
        sym = re.search(r'<symbol id="sp-%s" viewBox="0 0 24 24">(.*?)</symbol>' % m.group(1), sprite, re.S)
        assert sym, f"no symbol sp-{m.group(1)} for {key}"
        fills = set(re.findall(r'fill="(#[0-9a-fA-F]{3,6})"', sym.group(1)))
        assert len(fills) >= 2, f"sp-{m.group(1)} has no colour fill"
        drawn += 1
    assert "function _spsIco(id)" in html and ".sps-ico {" in html
    return drawn


def check_toolbar(app: str) -> int:
    html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
    sprite = re.search(r'<svg width="0" height="0".*?</defs></svg>', html, re.S).group(0)
    used = set(re.findall(r'<use href="#tb-([a-z]+)"/>', html))
    assert len(used) >= 16, used
    for key in used:
        sym = re.search(r'<symbol id="tb-%s" viewBox="0 0 24 24">(.*?)</symbol>' % key, sprite, re.S)
        assert sym, key
        fills = {f.lower() for f in re.findall(r'fill="(#[0-9a-fA-F]{3,6})"', sym.group(1))}
        colours = fills | {f.lower() for f in re.findall(r'stroke="(#[0-9a-fA-F]{3,6})"', sym.group(1))}
        assert fills and len(colours) >= 3 and "currentcolor" not in sym.group(1).lower(), f"tb-{key} is not drawn in colour"
    css = html.split(".toolbar-icon.tb {", 1)[1].split("/* Process Script", 1)[0]
    assert "stroke: currentColor" not in css and "drop-shadow" in css, "the toolbar icons keep their own colours"
    for logo in ("word_icon.png", "davinci_icon.png", "grok_icon.png"):
        assert logo in html, logo
    return len(used)


def main() -> None:
    counts = [check(app) for app in APPS]
    bar = [check_toolbar(app) for app in APPS]
    assert (ROOT / APPS[0] / "templates/index.html").read_bytes() == (ROOT / APPS[1] / "templates/index.html").read_bytes()
    print(f"PASS  Process Script stages: {counts[0]} drawn colour icons, HeyGen and ElevenLabs keep their logos; "
          f"toolbar: {bar[0]} drawn colour icons")


if __name__ == "__main__":
    main()
