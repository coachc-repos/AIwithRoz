"""One-colour logos and icons (user, 2026-12-01): "color the icons black if using
a white background and white on dark background".

A logo is prepared for the dark deck (its dark marks made off-white). The page
inks every one-colour logo from what is behind it: near-white on a dark slide,
black on a white card, a board look or a 3D look's paper. Coloured marks and
two-tone logos (text in a disc) keep their own colours. The 3D brand coin (a
white disc) draws a one-colour logo black.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_logo_ink.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_video as xv  # noqa: E402

WORDS = "here are the labs and the leaderboard that ranks them every single week for you".split()
RAW = ('<section id="s01" data-at="here are the labs" data-kind="slide"><h1 class="h1">The labs</h1>'
       '<div class="logo-row"><img class="logo" data-logo="xmark"><img class="logo" data-logo="colour">'
       '<img class="logo" data-logo="disc"></div>'
       '<div style="position:absolute;left:200px;top:640px;width:900px;height:260px;background:#ffffff;border-radius:20px">'
       '<img class="logo" data-logo="xmark" id="oncard"></div></section>\n'
       '<section id="s02" data-at="that ranks them every" data-kind="slide"><h1 class="h1">Ranked</h1></section>')


def logo_files(folder: Path) -> dict:
    from PIL import Image, ImageDraw
    out = {}
    # A black wordmark on transparent (like an X or a Grok mark).
    im = Image.new("RGBA", (600, 200), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([20, 40, 580, 160], fill=(10, 10, 10, 255))
    d.rectangle([60, 80, 540, 120], fill=(0, 0, 0, 0))
    out["xmark"] = im
    # A coloured mark.
    im = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle([20, 20, 150, 280], fill=(220, 40, 40, 255))
    d.rectangle([150, 20, 280, 280], fill=(40, 90, 230, 255))
    out["colour"] = im
    # Two tones: dark letters in a white disc.
    im = Image.new("RGBA", (300, 300), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse([10, 10, 290, 290], fill=(250, 250, 250, 255))
    d.rectangle([90, 110, 210, 190], fill=(20, 20, 20, 255))
    out["disc"] = im
    paths = {}
    for k, im in out.items():
        f = folder / f"{k}.png"
        im.save(f)
        paths[k] = f
    return paths


def make_project(root: Path):
    words, t = [], 0.0
    for w in WORDS:
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3
    p = xv.open_project(root / "proj")
    p.write("words.json", json.dumps(words))
    p.data.update(title="Logo ink", audio_seconds=round(t + 0.6, 3))
    p.add_version(xv.split_sections(RAW), "build", "first")
    for k, f in logo_files(root).items():
        xv.add_logo(p, f, k.title(), "auto", key=k)
    p.save()
    return xv.open_project(root / "proj")


def check_logos(p) -> None:
    logos = p.data.get("logos") or {}
    assert set(logos) >= {"xmark", "colour", "disc"}, sorted(logos)
    assert logos["xmark"].get("recolored"), "the black mark is made off-white for the dark deck"
    print("ok    logos prepared for the dark deck (the black mark made off-white)")


def check_pages(p) -> None:
    if not xv.find_chrome():
        print("skip  logo ink: no Chrome")
        return
    comp = p.compile()
    work = Path(tempfile.mkdtemp(prefix="xv-ink-"))
    probe = """JSON.stringify((() => {
        const ink = el => el ? (el.getAttribute('data-ink') || '') : 'none';
        const by = k => Array.from(document.querySelectorAll('#s01 img[data-logo="' + k + '"]'));
        const px = el => {               // the colour of the logo's darkest-or-lightest opaque pixels
            const c = document.createElement('canvas'); c.width = 60; c.height = 20;
            const g = c.getContext('2d'); g.drawImage(el, 0, 0, 60, 20);
            const d = g.getImageData(0, 0, 60, 20).data; let s = 0, n = 0;
            for (let i = 0; i < d.length; i += 4) if (d[i + 3] > 200) { s += d[i]; n++; }
            return n ? Math.round(s / n) : -1;
        };
        return {slide: ink(by('xmark')[0]), card: ink(document.getElementById('oncard')),
                slidePx: px(by('xmark')[0]), cardPx: px(document.getElementById('oncard')),
                colour: ink(by('colour')[0]), disc: ink(by('disc')[0]), surface: (window.__EXPLAINER || {}).surface};
    })())"""
    out = {}

    async def go():
        exe, hn = xv.find_chrome()
        async with xv._Chrome(exe, hn) as ch:
            for look in ("waves", "whiteboard", "tabletop", "chalkboard"):
                page = work / f"{look}.html"
                page.write_text(xv.page_html(comp, mode="render", film_look=look, words=xv.load_words(p)), encoding="utf-8")
                await ch.open(page, 0.5)
                await ch.frame(1.5)
                out[look] = json.loads(await ch.evaluate(probe))
    asyncio.run(go())
    w = out["waves"]
    assert w["slide"] == "light" and w["slidePx"] > 200, ("dark deck: white mark", w)
    assert w["card"] == "dark" and w["cardPx"] < 40, ("a white card: black mark", w)
    assert w["colour"] == "" and w["disc"] == "", ("brand colours and two tones stay", w)
    for look in ("whiteboard", "tabletop"):
        assert out[look]["slide"] == "dark" and out[look]["slidePx"] < 40, (look, out[look])
    assert out["chalkboard"]["slide"] == "light", out["chalkboard"]
    assert out["tabletop"]["surface"] == xv.surface_color("tabletop", {"face": out["tabletop"]["surface"]})
    print("ok    one-colour logos: white on the dark deck and the chalkboard, black on a white card, the whiteboard "
          "and the tabletop's paper; coloured and two-tone logos keep their colours")


def check_sources() -> None:
    for app in APPS:
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "function inkLogos()" in js and "}).then(inkLogos).then(" in js
        s3 = (ROOT / app / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
        assert "window.__xvMonoTone(img) === 'mono'" in s3, "the 3D brand coin draws a one-colour logo black"
        for rel in ("static/explainer/runtime.js", "static/explainer/scene3d.js", "explainer_styles.py", "explainer_video.py"):
            assert (ROOT / APPS[0] / rel).read_bytes() == (ROOT / app / rel).read_bytes(), (app, rel)
    print("ok    the container copy matches")


if __name__ == "__main__":
    root = Path(tempfile.mkdtemp(prefix="xv-ink-proj-"))
    proj = make_project(root)
    check_logos(proj)
    check_pages(proj)
    check_sources()
    print("PASS  logos and icons: black on light, white on dark")
