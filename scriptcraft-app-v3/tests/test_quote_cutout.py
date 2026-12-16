"""✂️ Quote slides with the speaker cut out of their photo (user, 2026-12-15: "have more style with the quotes
and pictures of those quoting", with a reference frame of a cut-out speaker beside a quote in big capitals).

  - the cut-out: a person's mask becomes the person on a clear ground with a white outline, trimmed; a photo
    with no person gives none (the slide keeps its plain photo);
  - a quote slide with a photo plays that way: the page gets the cut-out and the slide's spoken words with
    their times; other slides, and a quote slide the user turned off, do not;
  - in the page: the speaker's picture stands at the bottom right once it has come up, the plain photo is
    hidden, each word of the quote comes on when it is spoken, the key words are marked;
  - the photo route turns it off and on; the state says which slides have it; undo sees it.

The person segmentation itself is this Mac's (Core Image): the checks that need a real photo of a person
use a stand-in mask, so no photo of anyone is kept in the repository.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_quote_cutout.py
"""
from __future__ import annotations

import asyncio
import io
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import explainer_cutout as cut     # noqa: E402
import explainer_video as xv       # noqa: E402
import test_pictures as tp         # noqa: E402
import test_video_slides as tv     # noqa: E402

RAW = ('<section id="s01" data-at="Elon Musk said one" data-kind="slide"><div class="quote-split"><div class="qs-media">'
       '<div class="photo-spot"></div></div><figure class="qs-quote"><blockquote data-at="one founder can run">One <em>founder</em> '
       'can run a company with bots.</blockquote><figcaption>— A speaker, interview, May 2026</figcaption></figure></div></section>\n'
       '<section id="s02" data-at="then we test it" data-kind="slide"><div class="photo-spot" style="position:absolute;left:100px;top:100px;'
       'width:400px;height:300px"></div><h1 class="h1">The test</h1></section>')


def _photo() -> bytes:
    from PIL import Image
    im = Image.new("RGB", (800, 600), (40, 90, 160))
    for x in range(300, 500):
        for y in range(150, 600):
            im.putpixel((x, y), (220, 170, 140))
    out = io.BytesIO()
    im.save(out, "JPEG")
    return out.getvalue()


def _mask():
    from PIL import Image, ImageDraw
    m = Image.new("L", (800, 600), 0)
    d = ImageDraw.Draw(m)
    d.ellipse((330, 120, 470, 300), fill=255)          # a head
    d.rectangle((280, 290, 520, 600), fill=255)        # shoulders, cut off by the photo's lower edge
    return m


def check_outline() -> None:
    from PIL import Image
    pic = Image.open(io.BytesIO(_photo())).convert("RGB")
    out = cut.outlined(pic, _mask())
    assert out is not None and out.mode == "RGBA"
    w, h = out.size
    r = max(5, int(600 * cut.OUTLINE * cut.TORN_WIDE))
    assert 240 + r <= w <= 240 + 6 * r + 4 and 480 <= h <= 480 + 3 * r + 4, (out.size, r)       # trimmed to the person and the paper
    px = out.load()
    assert px[w // 2, h // 2][3] == 255 and px[w // 2, h // 2][:3] != (255, 255, 255), "the person, in the photo's own colours"
    edge = [px[x, h // 2] for x in range(0, 4 * r)]
    assert any(p[3] > 200 and min(p[:3]) > 215 for p in edge), "white paper beside the person"
    # Torn, not a glow (user, 2026-12-16): the paper's reach changes along the edge, and the edge is crisp.
    def reach(y):
        return next(x for x in range(w) if px[x, y][3] > 128)
    reaches = [reach(y) for y in range(h // 2, h - 4, 3)]
    assert max(reaches) - min(reaches) >= 3, reaches
    # Frayed (user, 2026-12-16: "more detail showing the paper fraying"): loose fibres past the solid edge, so
    # along a row the paper starts, breaks and starts again; and a greyer torn core inside the edge.
    def runs(y):
        on = [px[x, y][3] > 100 for x in range(0, 4 * r)]
        return sum(1 for i in range(1, len(on)) if on[i] and not on[i - 1])
    assert sum(1 for y in range(h // 2, h - 4, 2) if runs(y) >= 2) >= 5, "fibres stand free of the sheet"
    tones = {px[x, y][:3] for y in range(h // 2, h - 4, 3) for x in range(0, 4 * r) if px[x, y][3] == 255 and min(px[x, y][:3]) > 200}
    assert len(tones) >= 3, tones
    assert cut.outlined(pic, _mask()).tobytes() == out.tobytes(), "the same photo tears the same way"
    assert px[1, 1][3] == 0, "clear outside the outline"
    assert px[w // 2, h - 1][3] == 255 and px[w // 2, h - 1][:3] != (255, 255, 255), "no outline under a person the photo cuts off: they stand on the frame's edge"
    empty = Image.new("L", (800, 600), 0)
    assert cut.outlined(pic, empty) is None, "no person in the photo: no cut-out"
    print("ok    the cut-out: the person in the photo's own colours, a white outline round them, clear outside, trimmed; none when there is no person")


def check_slides_and_page() -> None:
    keep_raw, keep_mask, keep_can = tv.RAW, cut._person_mask, cut.can_cut
    tv.RAW = RAW
    try:
        p = tv.make_project(Path(tempfile.mkdtemp(prefix="cut-")) / "run" / "explainer" / xv.new_project_id(), "Quote cut-out")
    finally:
        tv.RAW = keep_raw
    comp = p.compile()
    assert cut.quote_slides(p) == ["s01"] and cut.status(p) == {} and xv.cutout_parts(p, comp) == {}, "no photo yet: nothing"
    xv.save_photo(p, "s01", 0, tp.Upload(_photo()), "speaker.jpg")
    xv.save_photo(p, "s02", 0, tp.Upload(_photo()), "other.jpg")
    try:
        cut.can_cut = lambda: True
        cut._person_mask = lambda path: _mask()
        comp = p.compile()
        assert cut.status(p) == {"s01": "on"}, cut.status(p)
        parts = xv.cutout_parts(p, comp)
        assert set(parts) == {"s01"}, "a photo spot on another kind of slide stays a photo"
        one = parts["s01"]
        assert one["src"].startswith("data:image/png;base64,") and one["w"] > 240 and one["h"] > 440
        assert [w for w, _t in one["words"]][:6] == ["Elon", "Musk", "said", "one", "founder", "can"] and one["words"][3][1] > one["words"][0][1]
        made = sorted((p.dir / "working" / "cutouts").glob("s01_*.png"))
        assert len(made) == 1
        stamp = made[0].stat().st_mtime
        xv.cutout_parts(p, p.compile())
        assert made[0].stat().st_mtime == stamp, "made once for a photo, not on every page"
        html = xv.page_html(comp, mode="render", words=xv.load_words(p), photos=xv.photo_payloads(p), cutouts=parts)
        assert '"cutouts": {"s01": {"src": "data:image/png;base64,' in html
        assert '"cutouts": {}' in xv.page_html(comp, mode="render", words=xv.load_words(p))
        if xv.find_chrome():
            page = xv.write_page(p, comp, "render", "cut.html")
            s01 = next(m for m in comp["slides"] if m["id"] == "s01")
            said = dict((w.lower().strip("."), t) for w, t in one["words"])
            q = "document.querySelector('#s01')"
            probe = ("(function(){var st=document.getElementById('stage').getBoundingClientRect(),k=st.width/1920,im=" + q + ".querySelector('.qs-person'),"
                     "r=im.getBoundingClientRect();return JSON.stringify({cls:" + q + ".classList.contains('qs-cutout'),"
                     "media:getComputedStyle(" + q + ".querySelector('.qs-media')).display,"
                     "box:[(r.left-st.left)/k,(r.top-st.top)/k,(r.right-st.left)/k,(r.bottom-st.top)/k].map(Math.round),"
                     "words:Array.from(" + q + ".querySelectorAll('.qw')).map(function(w){return [w.textContent,+w.style.opacity,w.classList.contains('key')];}),"
                     "upper:getComputedStyle(" + q + ".querySelector('blockquote')).textTransform})})()")

            async def go():
                async with xv._Chrome(*xv.find_chrome()) as ch:
                    await ch.open(page, 0.5)
                    out = []
                    for t in (s01["t0"] + 0.05, said["can"] + 0.3, s01["t1"] - 0.1):
                        await ch.evaluate(f"window.__seek({t:.3f})")
                        out.append(__import__("json").loads(await ch.evaluate(probe)))
                    return out
            first, mid, last = asyncio.run(go())
            assert first["cls"] and first["media"] == "none" and first["upper"] == "uppercase", first
            assert first["box"][1] > 1000, "the speaker starts below the frame"
            assert abs(last["box"][3] - 1080) <= 2 and last["box"][0] > 1000 and last["box"][2] <= 1900, last["box"]   # standing on the bottom edge, at the right
            texts = [w[0] for w in last["words"]]
            assert texts == ["One", "founder", "can", "run", "a", "company", "with", "bots."], texts
            assert [w[2] for w in last["words"]] == [False, True, False, False, False, False, False, False], "the writer's <em> word is the key one"
            lit = {w[0]: w[1] for w in mid["words"]}
            assert lit["One"] == 1 and lit["founder"] == 1 and lit["can"] == 1 and lit["bots."] < 0.3, lit
            assert all(w[1] < 0.3 for w in first["words"]) and all(w[1] == 1 for w in last["words"]), "dim before it is spoken, full after"
            page_note = "in the page: up from below to the bottom right, the photo hidden, words on as spoken, the key word marked"
        else:
            page_note = "no Chrome: the page was not played"
        # The user's switch: the plain photo again, and back.
        cut.set_off(p, "s01", True)
        assert cut.status(p) == {"s01": "off"} and xv.cutout_parts(p, p.compile()) == {}
        cut.set_off(p, "s01", False)
        assert cut.status(p) == {"s01": "on"}
        # A photo with no person: looked at once, then left as a photo.
        cut._person_mask = lambda path: None
        xv.save_photo(p, "s01", 0, tp.Upload(_photo()), "landscape.jpg")
        os.utime(p.dir / (p.data["photos"]["s01:0"]["file"]), (stamp + 50, stamp + 50))
        assert cut.status(p) == {"s01": "none"} and xv.cutout_parts(p, p.compile()) == {}
        assert list((p.dir / "working" / "cutouts").glob("s01_*.none")), "not looked at again on every page"
        # A computer with no person segmentation (the cloud's Linux): the plain photo, and nothing is marked.
        cut.can_cut = lambda: False
        xv.save_photo(p, "s01", 0, tp.Upload(_photo()), "again.jpg")
        os.utime(p.dir / (p.data["photos"]["s01:0"]["file"]), (stamp + 90, stamp + 90))
        assert xv.cutout_parts(p, p.compile()) == {} and not list((p.dir / "working" / "cutouts").glob(f"s01_{int(stamp + 90)}.*"))
    finally:
        cut._person_mask, cut.can_cut = keep_mask, keep_can
    print(f"ok    a quote slide with a photo of a person plays with the speaker cut out ({page_note}); off and on by the user; a photo with no person stays a photo")


def check_route_and_menu() -> None:
    os.environ.setdefault("SCRIPTCRAFT_SETTINGS_FILE", str(Path(tempfile.mkdtemp(prefix="cut-settings-")) / "settings.json"))
    import web_gui
    keep_raw, keep_mask, keep_can, keep_dir = tv.RAW, cut._person_mask, cut.can_cut, web_gui._get_run_output_dir
    title = "Quote cut-out route"
    tv.RAW = RAW
    try:
        p = tv.make_project(Path(tempfile.mkdtemp(prefix="cut-route-")) / "run" / "explainer" / xv.new_project_id(), title)
    finally:
        tv.RAW = keep_raw
    run = p.dir.parent.parent
    c = web_gui.app.test_client()
    try:
        web_gui._get_run_output_dir = lambda script_title, create=True: run
        cut.can_cut = lambda: True
        cut._person_mask = lambda path: _mask()
        xv.save_photo(p, "s01", 0, tp.Upload(_photo()), "speaker.jpg")
        st = c.get(f"/api/explainer/{p.id}", query_string={"title": title}).get_json()
        assert st["quote_cuts"] == {"s01": "on"}, st.get("quote_cuts")
        d = c.post(f"/api/explainer/{p.id}/photo", json={"title": title, "slide": "s01", "index": 0, "cutout": False}).get_json()
        assert d["success"] and d["quote_cuts"] == {"s01": "off"}
        assert '"cutouts": {}' in c.get(f"/api/explainer/{p.id}/preview", query_string={"title": title}).get_data(as_text=True)
        d = c.post(f"/api/explainer/{p.id}/photo", json={"title": title, "slide": "s01", "index": 0, "cutout": True}).get_json()
        assert d["success"] and d["quote_cuts"] == {"s01": "on"}
        assert '"cutouts": {"s01": {"src": "data:image/png;base64,' in c.get(f"/api/explainer/{p.id}/preview", query_string={"title": title}).get_data(as_text=True)
    finally:
        cut._person_mask, cut.can_cut, web_gui._get_run_output_dir = keep_mask, keep_can, keep_dir
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("function _xvQuoteCutCell(m, running)", "✂️ Cut out the speaker</label>", "cutout: !!on });", "s.app_demo_tag, s.quote_cuts,"):
            assert needle in html, (app, needle)
        js = (ROOT / app / "static" / "explainer" / "runtime.js").read_text(encoding="utf-8")
        a, b = js.index("    var CUTS = CFG.cutouts || {}"), js.index("    var PHOTO_FOCUS = 1.1")
        for banned in ("Math.random", "Date.now", "new Date", "setTimeout", "requestAnimationFrame"):
            assert banned not in js[a:b], banned
        assert "placeCutouts(t);" in js
    prompt = xv.SYSTEM_PROMPT
    assert "Wrap the 2 to 4 words that carry the quote's point in <em>" in prompt
    for name in ("explainer_cutout.py", "explainer_video.py", "web_gui.py", "templates/index.html", "static/explainer/runtime.js",
                 "static/explainer/design.css"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the photo route turns the cut-out off and on, the state names the slides, the photo row has the tick box, the writer marks the key words")


def main() -> None:
    check_outline()
    check_slides_and_page()
    check_route_and_menu()
    print("PASS  quote cut-outs")


if __name__ == "__main__":
    main()
