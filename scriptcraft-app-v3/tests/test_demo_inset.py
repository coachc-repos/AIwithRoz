"""A simulated demo on a tweet stays a corner inset. The post stays the picture.

Christian, 2026-12-21 (episode ld-23d0562794): embed the simulated demo in the same scene as the
tweet. Do not hide the tweet, and do not give the demo its own scene or half the frame.

No network and no model.

    python scriptcraft-app-v3/tests/test_demo_inset.py
"""
from __future__ import annotations

import os
import sys
import tempfile
import threading
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-inset-channel-"))
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import explainer_appdemo as ad          # noqa: E402
import explainer_postshots as ps        # noqa: E402
import explainer_video as xv            # noqa: E402
import test_video_slides as tv          # noqa: E402
from PIL import Image                   # noqa: E402

FRAME = ad.FRAME_W * ad.FRAME_H
QUARTER = int(FRAME * ad.INSET_MAX_SHARE)
CHAT = {"kind": "chat", "title": "Homeschool",
        "sidebar": {"heading": "Bots", "items": [{"id": "research", "label": "Research bot", "active": True}],
                    "button": {"id": "new", "label": "New bot"}},
        "messages": [], "placeholder": "Ask anything"}
SPEC = {"app": {"name": "Grok", "brand": "", "url": "grok.com", "theme": "dark", "accent": "#f5b83d"},
        "steps": [
            {"t": 0, "do": "screen", "screen": CHAT, "caption": "Open the bot"},
            {"t": 1.2, "do": "click", "target": "input"},
            {"t": 2.0, "do": "type", "target": "input", "text": "Show the post"},
            {"t": 3.2, "do": "send"}]}
POST_TEXT = ("Thank you to the European Union member countries who voted overwhelmingly "
             "to approve Tesla supervised FSD in Europe")
SYNC = (
    "explainer_appdemo.py", "explainer_video.py", "explainer_postshots.py", "explainer_toons.py",
    "explainer_demo.py", "static/explainer/appdemo.js", "static/explainer/appdemo.css",
)


def _project(prefix: str):
    return tv.make_project(Path(tempfile.mkdtemp(prefix=prefix)) / "run" / "explainer" / xv.new_project_id(),
                           "Tweet inset")


def _box(lay: dict) -> tuple:
    return tuple(lay["window"])


def check_quarter_and_corners() -> None:
    assert ad.window_area((0, 0, ad.INSET_W, ad.INSET_H)) <= QUARTER
    assert ad.within_quarter((0, 0, ad.INSET_W, ad.INSET_H))
    assert ad.INSET_W * ad.INSET_H <= QUARTER
    assert ad.INSET_W <= 720 and ad.INSET_H <= 420, (ad.INSET_W, ad.INSET_H)
    assert ad.INSET_W < ad.FRAME_W // 2 and ad.INSET_H < ad.FRAME_H // 2
    # Half the frame is not an inset.
    assert not ad.within_quarter((0, 0, ad.FRAME_W // 2, ad.FRAME_H))
    assert not ad.within_quarter(ad.WINDOW_FULL)
    assert not ad.within_quarter(ad.WINDOW_PIP)

    tweet_html = ('<section class="slide kind-slide" id="s65" data-kind="slide">'
                  '<div class="skeleton xpost"><div class="sk-avatar"></div></div>'
                  '<p>Elon posted on December 20</p></section>')
    plain_html = '<section class="slide kind-slide" id="s01" data-kind="slide"><h1>No post here</h1></section>'
    slides = [
        {"id": "s65", "t0": 0.0, "t1": 8.0, "kind": "slide", "spoken": "Elon posted this on December 20"},
        {"id": "s01", "t0": 8.0, "t1": 16.0, "kind": "slide", "spoken": "The market moved after that"},
    ]
    compiled = {"html": tweet_html + plain_html, "slides": slides, "host_windows": [], "spots": {}, "said": {}}
    tweet, plain = slides
    got = ad.layout(compiled, tweet)
    box = _box(got)
    # 2026-12-21, the user: "that scene will have the post image on the left and either a simulated demo or real
    # demo or large quote text on the right". With no presenter in the way the demo is the right half, beside the
    # post (the post's pane is x 56 to 940); the corner inset is kept for a slide whose presenter is in that half.
    assert got.get("inset") is True and got.get("place") == ad.POST_SPOT, got
    assert box == (980, 56, 884, 968), box
    assert ad._overlap_area(box, (56, 150, 884, 780)) == 0, box
    # The user's own spot wins, on a post and on a plain slide; "full" is the whole window again.
    assert _box(ad.layout(compiled, tweet, None, "upper-left")) == (56, 56, 544, 306)
    assert ad.layout(compiled, plain, None, "left-half")["inset"] is True
    assert tuple(ad.layout(compiled, tweet, None, "full")["window"]) == ad.WINDOW_FULL
    assert "inset" not in ad.layout(compiled, tweet, None, "full")
    full = ad.layout(compiled, plain)
    assert full.get("inset") is not True and tuple(full["window"]) == ad.WINDOW_FULL, full

    # A corner presenter owns the bottom-right. The inset moves to the top-right and does not cover her.
    pip = {**compiled, "host_windows": [{"t0": 0.0, "t1": 8.0, "layout": "pip"}]}
    pip_box = _box(ad.layout(pip, tweet))
    assert ad.within_quarter(pip_box), pip_box
    assert ad._overlap_area(pip_box, ad.PIP_ZONE) == 0, pip_box
    assert pip_box[1] < 200, pip_box
    device = {**compiled, "host_windows": [{"t0": 0.0, "t1": 8.0, "layout": "pip", "frame": "laptop"}]}
    dev_box = _box(ad.layout(device, tweet))
    assert ad._overlap_area(dev_box, ad._PIP_DEVICE) == 0, dev_box
    parked = {**compiled, "host_windows": [{"t0": 0.0, "t1": 8.0, "layout": "pip-off"}]}
    parked_box = _box(ad.layout(parked, tweet))
    assert ad._overlap_area(parked_box, ad._PRESENTER_BOX["pip-off"]) == 0, parked_box
    assert parked_box[0] >= 980, parked_box
    right = {**compiled, "host_windows": [{"t0": 0.0, "t1": 8.0, "layout": "right"}]}
    right_box = _box(ad.layout(right, tweet))
    assert ad._overlap_area(right_box, ad._PRESENTER_BOX["right"]) == 0, right_box
    assert right_box[0] < 200, right_box

    # An X article assigned to the slide counts, even before the card is in the markup.
    article_slide = {"id": "s02", "t0": 0.0, "t1": 6.0, "kind": "slide", "spoken": "He posted it"}
    article_html = '<section id="s02" data-kind="slide"><h1>The week</h1></section>'

    class P:
        data = {"articles": [{"slide": "s02", "source": "x", "url": "https://x.com/elonmusk/status/20"}]}

    assert ad.has_tweet_content({"html": article_html, "slides": [article_slide]}, article_slide, P())
    assert not ad.has_tweet_content({"html": plain_html, "slides": [plain]}, plain, P())
    print("ok    quarter-screen inset, clear of the post text and of the presenter corner")


def check_page_keeps_the_tweet() -> None:
    p = _project("inset-page-")
    ad.set_spec(p, "s01", SPEC, idea="Show the post.")
    ad.set_spec(p, "s02", SPEC, idea="A demo with nothing under it.")
    comp = p.compile()
    assert "The claim" in comp["html"] and "The test" in comp["html"]
    comp["html"] = comp["html"].replace(
        '<h1 class="h1">The claim</h1>',
        '<div class="skeleton xpost"><div class="sk-avatar"></div><div class="sk-line"></div></div>'
        '<h1 class="h1">The claim</h1>', 1)
    comp["said"] = {"s01": "Elon posted this on December 20", "s02": "then we test it"}
    parts = ad.page_parts(p, comp)
    by_id = {r["id"]: r for r in parts["sims"]}
    assert by_id["s01"].get("inset") is True and "inset" not in by_id["s02"], by_id
    s01 = next(m for m in comp["slides"] if m["id"] == "s01")
    window = ad.layout(comp, s01, p)["window"]
    assert tuple(window) == (980, 56, 884, 968), window         # beside the post, in the right half
    css = parts["css"]
    assert "#slides section#s01" not in css, css[-400:]
    assert "#slides section#s02 { opacity: 0 !important; }" in css
    scenes = [{"id": "s01", "t0": s01["t0"], "t1": s01["t1"], "marker": "tweet-scene-s01"},
              {"id": "s02", "t0": 0, "t1": 1, "marker": "dropped-scene-s02"}]
    # The filter page_html applies: a full-frame demo drops its scene, an inset does not.
    cover = {r["id"] for r in parts["sims"] if not r.get("inset")}
    assert cover == {"s02"}, cover
    kept = [sc for sc in scenes if sc["id"] not in cover]
    assert [sc["id"] for sc in kept] == ["s01"]
    html = xv.page_html(comp, mode="render", words=xv.load_words(p), sims=parts, scenes3d=scenes)
    assert "#slides section#s01 { opacity: 0" not in html
    assert "#slides section#s02 { opacity: 0 !important; }" in html
    assert "skeleton xpost" in html and "The claim" in html
    assert '"inset": true' in html or '"inset":true' in html
    assert "ad-inset" in (ROOT / APPS[0] / "static/explainer/appdemo.css").read_text(encoding="utf-8")
    assert "ad-inset" in (ROOT / APPS[0] / "static/explainer/appdemo.js").read_text(encoding="utf-8")
    print("ok    the tweet slide stays visible; only the demo with nothing under it is hidden")


def check_planner_keeps_a_tweet_scene() -> None:
    store = {"111": {"text": POST_TEXT, "name": "Elon Musk", "handle": "elonmusk",
                     "note": "Europe vote approved Tesla", "of": ""}}
    plan = {"slides": [
        {"id": "s65", "kind": "demo", "at": "Thank you to the European",
         "idea": "Open the post as a demo", "demo": "scroll the post",
         "spoken": POST_TEXT},
        {"id": "s02", "kind": "demo", "at": "let me show you",
         "idea": "The invoice bot sends one", "demo": "send an invoice",
         "spoken": "Here is how the bot sends one invoice to the school office"},
    ]}
    kept = ad.keep_tweet_scenes(plan, store)
    tweet, other = kept["slides"]
    assert tweet["kind"] == "slide" and tweet["tweet"] == "111" and tweet["demo"] == "", tweet
    assert "TWEET SCENE:" in tweet["idea"] and "skeleton xpost" in tweet["idea"]
    assert other["kind"] == "demo" and "tweet" not in other, other
    assert ad.keep_tweet_scenes(plan, {}) is plan

    raw = ('<section id="s65" data-at="Thank you to the European" data-kind="demo" '
           'data-demo="scroll the post"><h1>Demo only</h1></section>')
    composed = ad.compose_tweet_section(raw, tweet)
    assert 'data-kind="slide"' in composed and 'data-kind="demo"' not in composed
    assert "data-demo=" not in composed and "skeleton xpost" in composed and "Demo only" in composed
    # Already a post card: do not add a second one.
    again = ad.compose_tweet_section(composed, tweet)
    assert again.count("skeleton xpost") == 1

    root = Path(tempfile.mkdtemp(prefix="inset-post-"))
    (root / "posts").mkdir()
    Image.new("RGB", (800, 500), "#15202b").save(root / "posts" / "111.png")

    class P:
        def __init__(self):
            self.dir, self.data, self.lock = root, {}, threading.RLock()

    proj = P()
    proj.data["post_shots"] = {"111": {"file": "posts/111.png", "w": 800, "h": 500, "name": "Elon Musk",
                                        "handle": "elonmusk", "text": POST_TEXT, "how": "own", "of": "",
                                        "note": "Europe vote"}}
    demo = ('<section class="slide kind-demo" id="s65" data-kind="demo" data-demo="scroll the post">'
            '<p>Walkthrough</p></section>')
    said = {"s65": POST_TEXT}
    dressed = ps.dress(demo, proj, said)
    assert 'data-kind="slide"' in dressed and 'data-kind="demo"' not in dressed, dressed[:500]
    assert "kind-slide" in dressed and 'data-post="111"' in dressed and "data:image/jpeg;base64," in dressed
    assert "data-demo=" not in dressed
    comp = {"html": dressed, "slides": [{"id": "s65", "kind": "demo", "demo": "scroll the post"}]}
    ps.sync_tweet_kinds(comp)
    assert comp["slides"][0]["kind"] == "slide" and comp["slides"][0]["demo"] == ""
    # A walkthrough that is not about a saved post stays a demo-only scene.
    other_html = ('<section class="slide kind-demo" id="s02" data-kind="demo" data-demo="send an invoice">'
                  '<p>Send one invoice</p></section>')
    stayed = ps.dress(other_html, proj, {"s02": "Here is how the bot sends one invoice to the school office"})
    assert 'data-kind="demo"' in stayed and "xpost" not in stayed
    print("ok    a demo beat with a matching post screenshot is kept as a tweet scene")


def check_copies_and_search_guard() -> None:
    for name in SYNC:
        a, b = (ROOT / APPS[0] / name).read_bytes(), (ROOT / APPS[1] / name).read_bytes()
        assert a == b, name
    for app in APPS:
        text = (ROOT / app / "explainer_demo.py").read_text(encoding="utf-8")
        assert "duckduckgo.com" in text and "google.com" in text and "bing.com" in text
        assert "def is_search_site" in text and "def search_step" in text
        assert "Never record a raw search-results page" in text       # (the wording since the planner may look a page up)
        assert "A search-results page is not a demo page" in text
        assert "SEARCH_SITES" in text
    guide = (ROOT / APPS[0] / "explainer_demo.py").read_text(encoding="utf-8")
    assert "Never record a raw search-results page" in guide
    print("ok    both app copies match, and the search-results guard is unchanged")


def main() -> None:
    check_quarter_and_corners()
    check_page_keeps_the_tweet()
    check_planner_keeps_a_tweet_scene()
    check_copies_and_search_guard()
    print("PASS  simulated demo inset on a tweet")


if __name__ == "__main__":
    main()
