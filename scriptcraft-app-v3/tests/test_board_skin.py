"""Board looks draw the video's own slides; look tests are kept.

Before 2026-11-23 a board look (whiteboard, chalkboard, sketchnote, marker)
on a real video hid every slide and drew only the board plus a placeholder
"Next token" heading from the bundled demo. Now the slides stay, recoloured
for the board (skin_markup) and lettered in Kalam; the board engine paints only
the board. (The 3D looks lay the slides on a surface in their world: see
test_stage_3d.py.) Each 2-minute test is kept in its own file, and the big
player steps through them and picks one look for the full render.

No Claude and no network; Chrome is used when it is installed.

    python scriptcraft-app-v3/tests/test_board_skin.py
"""
from __future__ import annotations

import asyncio
import importlib.util
import io
import os
import sys
import tempfile
import time
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")


def load(name: str, app: str):
    sys.path.insert(0, str(ROOT / app))
    spec = importlib.util.spec_from_file_location(name, ROOT / app / "explainer_video.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


RAW = ('<section id="s01" data-at="Markets moved by more" data-kind="slide">'
       '<style>.box{position:absolute; left:160px; top:520px; width:900px; padding:30px; background:#121824; '
       'border:2px solid #2a3446; color:#F2F4F8; box-shadow: 8px 10px 0 rgba(0, 0, 0, 0.38);}</style>'
       '<h1 class="h1" style="position:absolute; left:160px; top:200px; width:1500px;">Markets <span class="gold">moved</span> today</h1>'
       '<div class="box">A card with <b style="color:rgba(245,184,61,0.9)">gold</b> words</div>'
       '<svg width="80" height="80"><circle cx="40" cy="40" r="30" fill="none" stroke="#f5b83d" stroke-width="6"/></svg>'
       '</section>')


def timeline_of(xv):
    sentence = "Markets moved by more than anyone expected today and the index fund paid for the drop".split()
    words, t = [], 0.0
    for _ in range(4):
        for word in sentence:
            words.append({"text": word, "start": round(t, 3), "end": round(t + 0.28, 3)})
            t += 0.32
    return xv.Timeline(words, t + 2), t + 2


def check_colors(xv) -> None:
    st = sys.modules["explainer_styles"]
    out = st.skin_markup(RAW, "chalkboard")
    for old in ("#121824", "#2a3446", "#F2F4F8", "#f5b83d", "rgba(245,184,61,0.9)", "rgba(0, 0, 0, 0.38)"):
        assert old not in out, old
    chalk = st.SKIN_COLORS["chalkboard"]
    assert chalk["panel"] in out and chalk["text"] in out and chalk["gold"] in out
    assert "rgba(242, 196, 90, 0.9)" in out                    # rgba keeps its alpha
    assert "rgba(0, 0, 0, 0.190)" in out                        # the contact shadow softens on the slate
    assert st.skin_markup("#abcdef url(#f5b83d-id)", "chalkboard") == "#abcdef url(#f5b83d-id)"
    # A scene's navy sky and ground go see-through, so the board shows behind the scene.
    assert st.skin_markup('<rect fill="#0c1526"/><rect fill="#13213A"/>', "whiteboard") == \
        '<rect fill="transparent"/><rect fill="transparent"/>'
    # A shade next to a design colour follows it; white, black and brand colours stay.
    assert st.skin_markup("#0f1420", "whiteboard") == st.SKIN_COLORS["whiteboard"]["panel"]
    assert st.skin_markup("#ffffff #000000 #a07858", "whiteboard") == "#ffffff #000000 #a07858"
    assert st.skin_markup(RAW, "waves") == RAW and st.skin_markup(RAW, "tilt") == RAW
    for look in st.BOARD_LOOKS:                                 # every design colour has a board colour
        assert set(st.DESIGN_COLORS) <= set(st.SKIN_COLORS[look]), look


def check_page(xv) -> dict:
    timeline, duration = timeline_of(xv)
    comp = xv.compile_composition(RAW, timeline, duration=duration, plan={"slides": [], "sections": []},
                                  logos={}, values={}, logo_choices={}, host_on=False)
    pages = {}
    for look in ("waves", "chalkboard", "whiteboard"):
        html = xv.page_html(comp, mode="render", film_look=look)
        body = html.split("<body", 1)[1][:200]
        if look == "waves":
            assert "film-skin" not in body and "film-board" not in body
        else:
            assert f"film-skin look-{look}" in body and "film-board" in body, body
            slides = html.split('<div id="slides">', 1)[1].split('<div id="hud">', 1)[0]
            assert "#121824" not in slides and "#f5b83d" not in slides
            assert '"mode": "skin"' in html
        pages[look] = html
    assert 'id="xv-chalk"' in pages["chalkboard"] and 'id="xv-chalk"' not in pages["whiteboard"]
    css = (ROOT / APPS[0] / "static" / "explainer" / "design.css").read_text(encoding="utf-8")
    assert "body.film-board:not(.film-skin):not(.film-stage) #slides section.slide > * { visibility: hidden; }" in css
    return {"comp": comp, "pages": pages}


def check_engine() -> None:
    for app in APPS:
        board = (ROOT / app / "static" / "explainer" / "board.js").read_text(encoding="utf-8")
        assert "Next token" not in board                           # no placeholder over a real video
        assert "var SKIN = film.mode === 'skin';" in board and "if (SKIN) return;" in board
        rt = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        assert "var BOARD_DRAWS = BOARD && !XVBoard.skin;" in rt
        assert "var manualBoard = BOARD_DRAWS && !!fx;" in rt and "if (!BOARD_DRAWS || manualBoard) {" in rt


def pixels(im) -> list:
    raw = im.tobytes()
    return [tuple(raw[i:i + 3]) for i in range(0, len(raw), 3)]


def check_render(xv, made: dict) -> None:
    if not xv.find_chrome():
        print("skip  board render: Chrome is not installed")
        return
    from PIL import Image
    comp = made["comp"]
    s0 = comp["slides"][0]
    folder = Path(tempfile.mkdtemp(prefix="xv-skin-"))
    shots = {}

    async def shoot(path):
        exe, headless_new = xv.find_chrome()
        async with xv._Chrome(exe, headless_new) as ch:
            await ch.open(path, 0.5)
            return await ch.frame(min(s0["t1"] - 0.3, s0["t0"] + 4.0))
    for look, html in made["pages"].items():
        page = folder / f"{look}.html"
        page.write_text(html, encoding="utf-8")
        shots[look] = Image.open(io.BytesIO(asyncio.run(shoot(page)))).convert("RGB")
        shots[look].save(folder / f"{look}.png")
    # The heading's band: chalk-white letters on the green slate; dark ink on the whiteboard.
    band = (80, 95, 800, 170)                                    # 960x540 frame, heading at y 200-300 of 1080
    chalk = pixels(shots["chalkboard"].crop(band))
    light = sum(1 for r, g, b in chalk if r > 200 and g > 195 and b > 180)
    slate = sum(1 for r, g, b in chalk if g > r + 12 and g > b and r < 60)
    assert light > 1500 and slate > 6000, (light, slate)
    white = pixels(shots["whiteboard"].crop(band))
    ink = sum(1 for r, g, b in white if r < 80 and g < 80 and b < 90)
    paper = sum(1 for r, g, b in white if r > 225 and g > 220 and b > 205)
    assert ink > 1500 and paper > 6000, (ink, paper)
    print(f"ok    board looks draw the slide's own words ({folder})")


def check_3d_and_tests(xv) -> None:
    folder = Path(tempfile.mkdtemp(prefix="xv-look-"))
    p = xv.open_project(folder)
    p.data.update(title="Real video", film_look="tilt")
    p.save()
    assert xv.project_look(p) == "tilt"                         # 3D looks draw a real video's slides now
    p.data["film_look"] = "chalkboard"
    assert xv.project_look(p) == "chalkboard"
    assert xv.look_for_slides("island") and xv.look_for_slides("marker")
    # Saved tests: an older single test still shows; new ones are added; one can be deleted.
    (folder / "working").mkdir(parents=True, exist_ok=True)
    (folder / "working" / "look_test_whiteboard.mp4").write_bytes(b"old")
    p.data["look_test"] = {"look": "whiteboard", "path": "working/look_test_whiteboard.mp4", "created": 1.0, "seconds": 120}
    (folder / xv.LOOK_TEST_DIR).mkdir(parents=True, exist_ok=True)
    (folder / xv.LOOK_TEST_DIR / "chalkboard_20261123_190000.mp4").write_bytes(b"new")
    p.data["look_tests"] = [{"id": "chalkboard_20261123_190000", "look": "chalkboard", "created": time.time(),
                             "path": f"{xv.LOOK_TEST_DIR}/chalkboard_20261123_190000.mp4", "seconds": 120}]
    p.save()
    tests = xv.look_test_list(p)
    assert [t["look"] for t in tests] == ["chalkboard", "whiteboard"], tests
    xv.remove_look_test(p, tests[1]["id"])
    assert not (folder / "working" / "look_test_whiteboard.mp4").exists()
    assert [t["look"] for t in xv.look_test_list(p)] == ["chalkboard"]
    try:
        xv.remove_look_test(p, "nope")
    except ValueError:
        pass
    else:
        raise AssertionError("unknown test id")


def check_route() -> None:
    import web_gui
    folder_root = Path(tempfile.mkdtemp(prefix="xv-look-gui-"))
    web_gui._get_run_output_dir = lambda script_title, create=True: folder_root / "run"
    xv = web_gui._xv
    pid = xv.new_project_id()
    folder = folder_root / "run" / "explainer" / pid
    folder.mkdir(parents=True)
    (folder / "narration.wav").write_bytes(b"RIFF")
    p = xv.open_project(folder)
    p.data.update(title="Look route")
    p.save()
    client = web_gui.app.test_client()
    res = client.post(f"/api/explainer/{pid}/host", json={"title": "Look route", "film_look": "tilt"})
    assert res.status_code == 200 and res.get_json()["film_look"] == "tilt", res.get_json()
    res = client.post(f"/api/explainer/{pid}/host", json={"title": "Look route", "film_look": "clay"})
    assert res.status_code == 400, res.get_json()
    res = client.post(f"/api/explainer/{pid}/host", json={"title": "Look route", "film_look": "chalkboard"})
    assert res.status_code == 200 and res.get_json()["film_look"] == "chalkboard", res.get_json()
    assert res.get_json()["look_tests"] == []


def check_ui() -> None:
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        assert 'id="xvTestView"' in html and 'id="xvTestVideo"' in html and 'id="xvLookTests"' in html
        assert "function xvTestShow(" in html and "function xvTestClose(" in html and "async function xvTestRemove(" in html
        assert "_xv.lookWatch = true;" in html and "xvTestShow(tests[0].id);" in html
        assert 'id="xvLookPlayer"' not in html                     # the small side player is gone
        assert "data-sample-only" not in html and "sample lesson only" not in html
        assert '<option value="tilt">Tilt-shift miniature (3D)</option>' in html
        assert "look: tilt-shift miniature (3D)" in html             # a new video can start in a 3D look
        assert "_xvApi('/look-tests')" in html
        # The big player steps through the saved tests and picks one look for the full render.
        assert 'onclick="xvTestStep(-1)"' in html and 'onclick="xvTestStep(1)"' in html and 'id="xvTestPos"' in html
        assert 'id="xvTestUse"' in html and "async function xvTestUse(" in html
        assert "await xvLook('film_look', t.look);" in html
        assert "function _xvLookTestsSorted()" in html and "function xvLookSort(" in html
        assert "'✓ Full render uses this'" in html and "✓ full render</span>" in html
        assert "Use</b> picks a look for the full render." in html


def main() -> None:
    local = load("skin_v3", APPS[0])
    container = load("skin_v3c", APPS[1])
    check_colors(local)
    made = check_page(local)
    check_page(container)
    check_engine()
    check_3d_and_tests(local)
    check_ui()
    check_route()
    check_render(local, made)
    print("PASS  board looks draw the video's own slides in the board's colours; every look can be tested, kept, browsed and picked")


if __name__ == "__main__":
    main()
