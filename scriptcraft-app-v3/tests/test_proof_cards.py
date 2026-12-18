"""Proof cards from public X posts. No network: fixtures stand in for syndication and oEmbed.

    python3 scriptcraft-app-v3/tests/test_proof_cards.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")

POST_TEXT = "The next models will be smarter than most humans by next year."
STATUS_ID = "1234567890123456789"
STATUS_URL = f"https://x.com/darioamodei/status/{STATUS_ID}?s=20"
SCRIPT = (
    '[QUOTE / RESOLVE] Dario Amodei — "smarter than most humans" — post on X, 2026-11-02 — '
    f"https://twitter.com/darioamodei/status/{STATUS_ID}\n"
    "Host: Dario said the next models will be smarter than most humans.\n"
)
QUOTE_SLIDES = [
    {"id": "s1", "t0": 0.0, "t1": 4.0, "spoken": "Here is the lab note.", "text": "Lab note", "photo_spots": 0},
    {"id": "s2", "t0": 4.0, "t1": 10.0,
     "spoken": "Dario said the next models will be smarter than most humans.",
     "text": "smarter than most humans", "photo_spots": 1},
]
PLAIN_SLIDES = [
    {"id": "s3", "t0": 0.0, "t1": 6.0,
     "spoken": "Dario said the next models will be smarter than most humans.",
     "text": "smarter than most humans", "photo_spots": 0},
]
PANE = (56, 292, 884, 496)  # quote slide left pane, the same box as a left clip


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def _words():
    words, t = [], 4.2
    for text in "Dario said the next models will be smarter than most humans".split():
        words.append({"text": text, "start": round(t, 3), "end": round(t + 0.28, 3)})
        t += 0.34
    return words


class Project:
    def __init__(self, folder: Path, script: str = "", spoken: str = ""):
        self.dir = folder
        self.data = {}
        self.lock = threading.Lock()
        self.files = {"script.txt": script, "spoken.txt": spoken, "words.json": json.dumps(_words())}

    def save(self):
        self.saved = True

    def read(self, name):
        return self.files.get(name, "")


def _syn_ok() -> str:
    return json.dumps({
        "__typename": "Tweet",
        "text": "The next models will be smarter…",
        "note_tweet": {"text": POST_TEXT},
        "created_at": "2026-11-02T15:04:00.000Z",
        "user": {"name": "Dario Amodei", "screen_name": "darioamodei"},
        "id_str": STATUS_ID,
    })


def _oembed() -> str:
    html = (
        '<blockquote class="twitter-tweet"><p lang="en" dir="ltr">' + POST_TEXT
        + '</p>&mdash; Dario Amodei (@darioamodei) '
        f'<a href="https://twitter.com/darioamodei/status/{STATUS_ID}">November 2, 2026</a></blockquote>'
    )
    return json.dumps({
        "author_name": "Dario Amodei",
        "author_url": "https://twitter.com/darioamodei",
        "html": html,
    })


def _fetch(table):
    calls = []

    def fetch(url):
        calls.append(url)
        for needle, result in table:
            if needle in url:
                if isinstance(result, Exception):
                    raise result
                return result
        raise AssertionError("no fixture for " + url)

    return calls, fetch


def _ok_table():
    return [("tweet-result", (200, _syn_ok())), ("oembed", (200, _oembed()))]


def check_parse(mod) -> None:
    got = mod.parse_status_url(STATUS_URL)
    assert got["id"] == STATUS_ID and got["user"] == "darioamodei"
    assert got["url"] == f"https://x.com/darioamodei/status/{STATUS_ID}"
    assert "s=20" not in got["url"]
    mobile = mod.parse_status_url(f"https://mobile.twitter.com/darioamodei/status/{STATUS_ID}/photo/1")
    assert mobile["id"] == STATUS_ID and mobile["url"].startswith("https://x.com/")
    web = mod.parse_status_url(f"https://x.com/i/web/status/{STATUS_ID}")
    assert web["id"] == STATUS_ID and web["user"] == ""
    assert mod.parse_status_url("https://x.com/darioamodei") is None
    assert mod.parse_status_url("https://example.com/status/" + STATUS_ID) is None
    assert mod.x_link_kind("https://x.com/darioamodei") == "other"
    assert mod.x_link_kind(STATUS_URL) == "status"
    assert mod.x_link_kind("https://example.com/story") == ""
    assert mod.url_problem("http://127.0.0.1/status/" + STATUS_ID)
    cites = mod.cited_x_posts(SCRIPT)
    assert len(cites) == 1 and cites[0]["id"] == STATUS_ID
    assert cites[0]["phrase"] == "smarter than most humans"
    ascii_line = (
        '[QUOTE / RESOLVE] Ada Lovelace - "the bench stays clear" - post on X - '
        "https://x.com/ada/status/1234567890123456789."
    )
    ascii_cites = mod.cited_x_posts(ascii_line)
    assert ascii_cites and ascii_cites[0]["phrase"] == "the bench stays clear"
    assert mod.key_phrase(POST_TEXT, "she said smarter than most humans yesterday") == "smarter than most humans"


def check_failures(mod, folder: Path) -> None:
    deleted = json.dumps({
        "__typename": "TweetTombstone",
        "tombstone": {"text": {"text": "This Post was deleted by the Post author."}},
    })
    private = json.dumps({
        "__typename": "TweetTombstone",
        "tombstone": {"text": {"text": "This Post is from a protected account."}},
    })
    cases = [
        ([("tweet-result", (200, deleted))], "unavailable", "deleted", 1),
        ([("tweet-result", (200, private))], "private account", "private", 1),
        ([("tweet-result", (429, '{"errors":[{"message":"Rate limit exceeded"}]}'))], "too many requests", "rate", 1),
        # A bare 404 is not proof the post is gone, so oEmbed is tried once.
        ([("tweet-result", (404, "")), ("oembed", (404, ""))], "unavailable", "deleted", 2),
        ([("tweet-result", OSError("timed out")), ("oembed", OSError("timed out"))], "Could not reach X", "network", 2),
    ]
    for i, (table, needle, reason, ncalls) in enumerate(cases):
        calls, fetch = _fetch(table)
        dest = folder / f"{reason}-{i}.png"
        out = mod.capture_url(STATUS_URL, dest, fetch=fetch)
        assert out["ok"] is False and needle in out["error"], out
        assert out.get("reason") == reason, out
        assert not dest.exists()
        assert len(calls) == ncalls, calls
        if ncalls == 1:
            assert "tweet-result" in calls[0] and "oembed" not in calls[0]
        assert all("api_key" not in url and "Authorization" not in url for url in calls)


def check_card(mod, folder: Path) -> None:
    calls, fetch = _fetch(_ok_table())
    mod._capture_chrome = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("chrome"))
    mod._capture_playwright = lambda *args, **kwargs: (_ for _ in ()).throw(AssertionError("playwright"))
    dest = folder / "card.png"
    out = mod.capture_url(STATUS_URL, dest, fetch=fetch)
    assert out["ok"] and out["kind"] == "x", out
    assert len(calls) == 1 and "cdn.syndication.twimg.com/tweet-result" in calls[0]
    assert STATUS_ID in calls[0] and "token" not in calls[0]
    assert out["post"]["handle"] == "darioamodei"
    assert out["post"]["created"] == "2 Nov 2026"
    assert "by next year" in out["post"]["text"]
    assert dest.is_file() and dest.stat().st_size > 800
    from PIL import Image
    image = Image.open(dest).convert("RGB")
    assert image.size == (out["width"], out["height"])
    assert image.getpixel((4, 4))[0] < 40
    assert image.getpixel((600, 20)) == mod.POST_CARD          # X's own dark card (2026-12-18), no gold bar
    ids = mod.phrase_line_ids(out["lines"], "smarter than most humans")
    assert ids
    joined = " ".join(ln["text"] for ln in out["lines"] if ln["id"] in ids)
    assert "smarter" in joined and "humans" in joined
    # The highlighter is a line box for the runtime, not a gold fill baked into the card.
    pixels = image.load()
    gold = 0
    for ln in out["lines"]:
        if ln["id"] not in ids:
            continue
        x0, y0 = int(ln["x"] * image.size[0]), int(ln["y"] * image.size[1])
        x1, y1 = int((ln["x"] + ln["w"]) * image.size[0]), int((ln["y"] + ln["h"]) * image.size[1])
        light = 0
        for y in range(y0, max(y0 + 1, y1)):
            for x in range(x0, max(x0 + 1, x1)):
                px = pixels[x, y]
                if px[0] > 200 and px[1] > 200 and px[2] > 200:
                    light += 1
                if px[0] > 200 and 140 < px[1] < 210 and px[2] < 120:
                    gold += 1
        assert light > 12, ln
    assert gold < 15

    calls, fetch = _fetch([("tweet-result", (404, "")), ("oembed", (200, _oembed()))])
    fallback = mod.capture_url(f"https://twitter.com/darioamodei/status/{STATUS_ID}", folder / "oembed.png", fetch=fetch)
    assert fallback["ok"] and fallback["post"]["name"] == "Dario Amodei", fallback
    assert any("oembed" in url for url in calls) and any("tweet-result" in url for url in calls)

    profile = mod.capture_url("https://x.com/darioamodei", folder / "profile.png", fetch=fetch)
    assert profile["ok"] is False and "not a post" in profile["error"]
    assert not (folder / "profile.png").exists()


def check_article_path(mod, folder: Path) -> None:
    seen = []
    mod._can = lambda name: False
    mod._chrome_bin = lambda: "/usr/bin/chrome"

    def chrome(binary, url, dest):
        seen.append(url)
        return {"ok": True}

    mod._capture_chrome = chrome
    fetched = []

    def fetch(url):
        fetched.append(url)
        raise AssertionError("an article URL must stay on the screenshot path")

    out = mod.capture_url("https://example.com/story", folder / "article.png", fetch=fetch)
    assert out.get("ok") is True and seen == ["https://example.com/story"] and fetched == []


def _project(folder: Path) -> Project:
    return Project(folder, SCRIPT, "Dario said the next models will be smarter than most humans.")


def check_attach(mod, folder: Path) -> None:
    _calls, fetch = _fetch(_ok_table())
    project = _project(folder)
    item = mod.add_captured(project, STATUS_URL, QUOTE_SLIDES, fetch=fetch)
    assert item["source"] == "x" and item["slide"] == "s2", item
    assert item.get("place") == "quote-media"
    assert item["key_phrase"] == "smarter than most humans"
    assert item["chosen"]
    assert item["post"]["id"] == STATUS_ID and "text" not in item["post"]
    assert any(ln.get("cue") == item["key_phrase"] for ln in item["lines"])
    kept = [ln["text"] for ln in item["lines"]]
    again = mod.reocr(project, item["id"])
    assert [ln["text"] for ln in again["lines"]] == kept and again["chosen"]
    pub = mod.public_articles(project, QUOTE_SLIDES)
    assert pub[0]["place"] == "quote-media" and pub[0]["key_phrase"] == item["key_phrase"]
    layer = mod.article_runtime(project, QUOTE_SLIDES)
    assert len(layer) == 1 and layer[0]["slide"] == "s2"
    box = layer[0]["box"]
    assert box and len(box) == 4
    x, y, w, h = box
    assert x >= PANE[0] - 1 and y >= PANE[1] - 1
    assert x + w <= PANE[0] + PANE[2] + 1 and y + h <= PANE[1] + PANE[3] + 1
    assert layer[0]["lines"] and layer[0]["lines"][0]["t"] >= 4.0
    prefs = mod.emphasis_prefs({})
    marks = mod.collect_marks(SCRIPT, QUOTE_SLIDES, _words(), None, prefs, "", None, mod._captured_proofs(project))
    proof = [m for m in marks if m["source"] == "x" and m["slide"] == "s2"]
    # The quote stays on screen beside the card, so the spoken line is still underlined.
    assert proof and proof[0]["on_slide"] is True and proof[0]["t"] is not None
    assert any(m["slide"] == "s2" for m in mod.drawable_marks(marks, QUOTE_SLIDES))

    plain = _project(folder / "plain")
    (folder / "plain").mkdir()
    _calls, fetch = _fetch(_ok_table())
    plain_item = mod.add_captured(plain, STATUS_URL, PLAIN_SLIDES, fetch=fetch)
    assert plain_item["slide"] == "s3" and not plain_item.get("place"), plain_item
    covered = mod.collect_marks(SCRIPT, PLAIN_SLIDES, _words(), None, mod.emphasis_prefs({}), "", None,
                                mod._captured_proofs(plain))
    full = [m for m in covered if m["source"] == "x" and m["slide"] == "s3"]
    assert full and full[0]["on_slide"] is False
    # Moved onto the quote slide, the same card uses the left pane.
    moved = mod.assign_article(plain, plain_item["id"], "s2", QUOTE_SLIDES)
    assert moved["place"] == "quote-media" and moved["slide"] == "s2"
    cleared = mod.assign_article(plain, plain_item["id"], "", QUOTE_SLIDES)
    assert cleared["slide"] == "" and not cleared.get("place")
    # No QUOTE line: the card still follows the narration.
    heard = Project(folder / "heard", "", "She said smarter than most humans on the show.")
    heard_slides = [{"id": "s9", "t0": 0.0, "t1": 8.0,
                     "spoken": "She said smarter than most humans on the show.",
                     "text": "Note", "photo_spots": 0}]
    _calls, fetch = _fetch(_ok_table())
    heard_item = mod.add_captured(heard, STATUS_URL, heard_slides, fetch=fetch)
    assert heard_item["slide"] == "s9" and not heard_item.get("place"), heard_item
    assert heard_item["key_phrase"] == "smarter than most humans"


def check_marks(mod) -> None:
    prefs = mod.emphasis_prefs({})
    marks = mod.collect_marks(SCRIPT, QUOTE_SLIDES, _words(), None, prefs, "")
    proof = [m for m in marks if m["source"] == "x"]
    assert len(proof) == 1, marks
    assert proof[0]["slide"] == "s2" and proof[0]["kind"] == "proof"
    assert proof[0]["on_slide"] is True and abs(proof[0]["t"] - 6.58) < 0.05
    drawn = mod.drawable_marks(marks, QUOTE_SLIDES)
    assert any(m["slide"] == "s2" and "smarter" in m["phrase"] for m in drawn)
    # A slide that never says the line does not get the mark.
    assert not any(m["source"] == "x" and m["slide"] == "s1" for m in marks)


def check_ui(app: str) -> None:
    html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
    assert "proof card" in html
    assert "x.com/name/status" in html
    gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
    assert 'add_captured(p, (data.get("url") or "").strip(), slides)' in gui
    src = (ROOT / app / "explainer_articles.py").read_text(encoding="utf-8")
    assert "api.twitter.com" not in src and "Bearer " not in src
    assert "cdn.syndication.twimg.com/tweet-result" in src
    assert "publish.twitter.com/oembed" in src


def main() -> None:
    for app in APPS:
        mod = load("proof_" + app.replace("-", "_"), ROOT / app / "explainer_articles.py")
        # quote-media placement imports this app's explainer_video
        app_path = str(ROOT / app)
        sys.path.insert(0, app_path)
        sys.modules.pop("explainer_video", None)
        try:
            check_parse(mod)
            with tempfile.TemporaryDirectory() as tmp:
                folder = Path(tmp)
                check_failures(mod, folder)
                check_card(mod, folder)
                check_article_path(mod, folder)
                check_attach(mod, folder)
            check_marks(mod)
            check_ui(app)
        finally:
            sys.path.remove(app_path)
            sys.modules.pop("explainer_video", None)
        print(f"PASS  {app} proof cards")
    print("PASS  X proof cards from fixtures")


if __name__ == "__main__":
    main()
