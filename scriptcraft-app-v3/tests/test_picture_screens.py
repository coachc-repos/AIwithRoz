"""🖼️ A picture on a laptop or computer screen (user, 2026-12-15: "if I add a picture to a scene I want to be
able to put it on the screen of the laptop or computers in the 3D animations" and "I also want to be able to
put the picture in a laptop or computer in the right corner of the screen as well like the presenter can").

  - Laptop and Computer screen are picture spots: the picture shows whole on the drawn device in the right
    corner, the slide keeps its full size, and the page draws the device over the picture's screen.
  - In a 3D scene the picture can go on the scene's own laptop or computer (the easel is left out); a scene
    with no such device gets a laptop where the easel stood.
  - A spot and the 3D screen are one choice at a time; the route, the page's state and the menu carry both.

No network and no model. The page check needs Chrome.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_picture_screens.py
"""
from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_scenes3d as s3d   # noqa: E402
import explainer_video as xv       # noqa: E402
import test_pictures as tp         # noqa: E402


def check_corner_device() -> None:
    p = tp.make_project(Path(tempfile.mkdtemp(prefix="pic-dev-")) / "run" / "explainer" / xv.new_project_id(), "Picture device")
    xv.save_picture(p, "s01", tp.Upload(tp.post_png()), "post.png")
    for name in xv.PIP_DEVICES:
        xv.set_picture_spot(p, "s01", name)
        comp = p.compile()
        geom = xv.PIP_FRAME_GEOM[name]
        mine = [x for x in comp["spots"]["pictures"] if x["slide"] == "s01"]
        assert mine == [{"slide": "s01", "spot": name, "box": [int(v) for v in geom["screen"]], "device": name,
                         "outer": [int(v) for v in geom["outer"]], "radius": int(geom["radius"])}], mine
        assert "s01" not in comp["spots"]["slides"], "the slide keeps its full size, as it does for the presenter's device"
        assert comp["spots"]["taken"]["s01"] == [[int(v) for v in geom["outer"]]], "a corner graphic keeps off the device"
        html = xv.page_html(comp, mode="render", words=xv.load_words(p), photos=xv.photo_payloads(p))
        assert f'"pic_devices": {{"{name}": {{"x": {geom["outer"][0]}' in html, "the device's own picture is in the page"
    try:
        xv.set_picture_spot(p, "s01", "fridge")
    except xv.PhotoError:
        pass
    else:
        raise AssertionError("an unknown spot was accepted")
    if not xv.find_chrome():
        print("skip  the corner device in the page: no Chrome")
        return
    xv.set_picture_spot(p, "s01", "laptop")
    comp = p.compile()
    page = xv.write_page(p, comp, "render", "dev.html")
    s01 = next(m for m in comp["slides"] if m["id"] == "s01")
    geom = xv.PIP_FRAME_GEOM["laptop"]

    async def probe():
        async with xv._Chrome(*xv.find_chrome()) as ch:
            await ch.open(page, 0.5)
            await ch.evaluate(f"window.__seek({(s01['t0'] + s01['t1']) / 2:.3f})")
            return await ch.evaluate(
                "(function(){var d=document.querySelector('.spot-pic'),s=d.querySelector('.spot-pic-screen'),"
                "k=document.getElementById('stage').getBoundingClientRect().width/1920,r=s.getBoundingClientRect(),"
                "o=document.getElementById('stage').getBoundingClientRect(),im=d.querySelectorAll('img');"
                "return [d.style.display,Math.round((r.left-o.left)/k),Math.round((r.top-o.top)/k),Math.round(r.width/k),Math.round(r.height/k),"
                "im.length,getComputedStyle(im[0]).objectFit,im[1].src.slice(0,22),d.lastChild===im[1]];})()")
    got = asyncio.run(probe())
    assert got[0] == "block" and got[1:5] == [int(v) for v in geom["screen"]], got
    assert got[5] == 2 and got[6] == "contain" and got[7] == "data:image/png;base64," and got[8] is True, \
        "the picture whole on the screen, the device drawn over it"
    print("ok    Laptop and Computer screen are picture spots: the picture whole on the device's screen in the right corner, the slide at full size")


def check_3d_screen() -> None:
    easel = {"key": "userpic", "kind": "picture", "x": 0.0, "z": 0.8, "lift": 0.0, "size": 1.5, "label": ""}
    laptop = {"key": "lap", "kind": "model", "text": "an open silver laptop", "label": "Our site", "screen": "</>"}
    girl = {"key": "g", "kind": "model", "text": "a girl at a laptop, seen from behind"}
    sign = {"key": "s", "kind": "sign", "text": "No coders"}
    pic = {"file": "x.png", "w": 1200, "h": 900}
    # Not asked for: the picture stays on its easel.
    assert s3d.picture_on_screen([easel, laptop, sign], pic) == ([easel, laptop, sign], "")
    assert s3d.picture_on_screen([easel, laptop], None) == ([easel, laptop], "")
    # On the scene's own laptop: the easel is left out. A person at a laptop is not a laptop.
    objs, key = s3d.picture_on_screen([girl, easel, laptop, sign], {**pic, "in3d": "screen"})
    assert key == "lap" and objs == [girl, laptop, sign], (key, objs)
    for text in ("a desktop computer on a desk", "an iMac", "a wide monitor", "a flat TV on a stand"):
        assert s3d.picture_on_screen([easel, {"key": "d", "kind": "model", "text": text}], {**pic, "in3d": "screen"})[1] == "d", text
    # No device in the scene: a laptop stands where the easel stood, showing the picture.
    objs, key = s3d.picture_on_screen([sign, easel], {**pic, "in3d": "screen"})
    assert key == "userpic" and objs[0] == sign, objs
    assert objs[1]["kind"] == "model" and objs[1]["text"] == "laptop" and objs[1]["screen"] == "picture" and objs[1]["x"] == 0.0 and objs[1]["z"] == 0.8, objs[1]
    assert s3d.picture_on_screen([sign], {**pic, "in3d": "screen"}) == ([sign], "")
    # It stays on that device for as long as the device is in the story (user, 2026-12-15: "only for a one or
    # two seconds then goes back to default"; "keep it on each screen unless I take it off"): the same key in
    # the same place, in every later section, also after a section that leaves the device out.
    def story():
        return [{"id": "s01", "place": "hook", "objects": [{"key": "lap", "screen": "</>"}]},
                {"id": "s02", "place": "hook", "objects": [{"key": "g"}, {"key": "lap", "screen": "picture"}]},
                {"id": "s03", "place": "hook", "objects": [{"key": "lap", "screen": "logo: grok", "screen_logo": "grok", "logo_src": "data:x"},
                                                           {"key": "tab", "screen": "Lesson 1"}]},
                {"id": "s04", "place": "hook", "objects": [{"key": "tab", "screen": "Lesson 1"}]},
                {"id": "s05", "place": "hook", "objects": [{"key": "lap", "screen": "</>"}]},
                {"id": "s07", "place": "home", "objects": [{"key": "lap", "screen": "</>"}, {"key": "lap2", "screen": "</>"}]}]
    kept = s3d.keep_screen_pictures(story())
    assert kept[0]["objects"][0] == {"key": "lap", "screen": "</>"}, "not before its own slide"
    assert kept[1]["objects"][1] == {"key": "lap", "screen": "picture"}
    assert kept[2]["objects"][0] == {"key": "lap", "screen": "picture", "screen_pic": "s02"}, kept[2]["objects"][0]
    assert kept[2]["objects"][1]["screen"] == "Lesson 1" and kept[3]["objects"][0]["screen"] == "Lesson 1", "another device keeps its own"
    assert kept[4]["objects"][0] == {"key": "lap", "screen": "picture", "screen_pic": "s02"}, "also after a section without the device"
    assert [o["screen"] for o in kept[5]["objects"]] == ["</>", "</>"], "a device in another place is another device"
    # Taken off its slide (no object shows it): nothing is kept. A later slide's own picture replaces it.
    off = story()
    off[1]["objects"][1]["screen"] = "</>"
    assert all(o.get("screen") != "picture" for sc in s3d.keep_screen_pictures(off) for o in sc["objects"])
    two = story()
    two[4]["objects"][0]["screen"] = "picture"
    two.append({"id": "s06", "place": "hook", "objects": [{"key": "lap", "screen": "</>"}]})
    assert s3d.keep_screen_pictures(two)[-1]["objects"][0]["screen_pic"] == "s05"
    js = (ROOT / APPS[0] / "static" / "explainer" / "scene3d.js").read_text(encoding="utf-8")
    for needle in ("screen_src: o.screen_pic ? (((CFG.photos || {})[o.screen_pic] || {}).pic || pic) : pic });",
                   "map: o.screen === 'picture' ? screenPicTex(o.screen_src, face.w / face.h) : screenTex(",
                   "function screenPicTex(uri, aspect)", "var k = Math.min(W / img.naturalWidth, H / img.naturalHeight)"):
        assert needle in js, needle
    print("ok    in a 3D scene: on the scene's laptop or computer (the easel left out), a laptop put there when it has none; the picture whole on the screen")


def check_route() -> None:
    os.environ.setdefault("SCRIPTCRAFT_SETTINGS_FILE", str(Path(tempfile.mkdtemp(prefix="pic-settings-")) / "settings.json"))
    import web_gui
    title = "Picture screen route"
    p = tp.make_project(Path(tempfile.mkdtemp(prefix="pic-route-")) / "run" / "explainer" / xv.new_project_id(), title)
    xv.save_picture(p, "s01", tp.Upload(tp.post_png()), "post.png")
    run = p.dir.parent.parent
    c = web_gui.app.test_client()
    keep = web_gui._get_run_output_dir

    def post(**body):
        r = c.post(f"/api/explainer/{p.id}/picture", json={"title": title, "slide": "s01", **body})
        return r.status_code, r.get_json()
    try:
        web_gui._get_run_output_dir = lambda script_title, create=True: run
        code, d = post(action="spot", spot="laptop")
        assert code == 200 and d["pictures"]["s01"]["spot"] == "laptop", d.get("error")
        code, d = post(action="in3d", where="screen")
        assert code == 200 and d["pictures"]["s01"]["in3d"] == "screen" and not d["pictures"]["s01"]["spot"], "on the 3D screen: not also in a spot"
        code, d = post(action="spot", spot="monitor")
        assert code == 200 and d["pictures"]["s01"]["spot"] == "monitor" and not d["pictures"]["s01"].get("in3d"), "in a spot: not also on the 3D screen"
        code, d = post(action="in3d", where="screen")
        code, d = post(action="in3d", where="")
        assert code == 200 and not d["pictures"]["s01"].get("in3d")
        code, d = post(action="spot", spot="fridge")
        assert code == 400
        r = c.post(f"/api/explainer/{p.id}/picture", json={"title": title, "slide": "s02", "action": "in3d", "where": "screen"})
        assert r.status_code == 400 and "Add a picture" in r.get_json()["error"]
    finally:
        web_gui._get_run_output_dir = keep
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("word('pic', 'monitor', cur, 'Computer screen') + word('pic', 'laptop', cur, 'Laptop')",
                       "onchange=\"xvPic3d(this.dataset.id, this.value)\"", "On the laptop or computer screen</option>",
                       "async function xvPic3d(id, where)"):
            assert needle in html, (app, needle)
    for name in ("explainer_video.py", "explainer_scenes3d.py", "web_gui.py", "templates/index.html",
                 "static/explainer/runtime.js", "static/explainer/scene3d.js"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the route and the menu: Laptop, Computer screen, and In 3D on the laptop or computer screen; one of the two at a time")


def main() -> None:
    check_corner_device()
    check_3d_screen()
    check_route()
    print("PASS  a picture on a laptop or computer screen")


if __name__ == "__main__":
    main()
