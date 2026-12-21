"""The demo planner may look up a real destination page. A raw search-results page stays off camera.

Christian, 2026-12-21: the Dec 5 guard stopped the planner from browsing at all, because demos were
recording search results. The planner can search for the page when it is not already known. Google,
Bing, DuckDuckGo, Yahoo and Brave results pages are still refused. No network and no model.

    python3 scriptcraft-app-v3/tests/test_demo_known_pages.py
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
sys.path.insert(0, str(ROOT / APPS[0]))

import explainer_demo as xd      # noqa: E402


SLIDES = [
    {"id": "s22", "spoken": "Progress will still seem fast.", "note": ""},
    {"id": "s39", "spoken": "News coverage followed on December second.", "note": ""},
]
DEST_22 = "https://blog.aifutures.org/p/q35"
DEST_39 = "https://www.reuters.com/world/ai-futures-note"


def _msg(text: str):
    return SimpleNamespace(
        content=[SimpleNamespace(type="text", text=text)],
        stop_reason="end_turn",
        usage=SimpleNamespace(input_tokens=3, output_tokens=5,
                              cache_creation_input_tokens=0, cache_read_input_tokens=0))


class _Client:
    """Stands in for the Anthropic client. Records every call. Never touches the network."""

    def __init__(self, lookup: str, plan: str, *, search_error: BaseException = None):
        self.lookup, self.plan, self.search_error = lookup, plan, search_error
        self.calls = []
        self.messages = self
        self.beta = SimpleNamespace(messages=self)

    def create(self, **kw):
        self.calls.append(kw)
        if kw.get("tools"):
            if self.search_error is not None:
                raise self.search_error
            return _msg(self.lookup)
        return _msg(self.plan)


def _plan_json() -> str:
    return json.dumps({
        "start_url": "https://blog.aifutures.org",
        "allowed_sites": ["blog.aifutures.org", "duckduckgo.com", "www.google.com"],
        "missing": [{"slide": "s39", "need": "the news page that covered the announcement"}],
        "steps": [
            {"slide": "s22", "say": "Progress will still seem fast", "user": False,
             "do": "Open https://duckduckgo.com/?q=progress+will+still+seem+fast"},
            {"slide": "s22", "say": "", "do": "Click the first search result", "user": False},
            {"slide": "s39", "say": "", "do": "Search Bing for the announcement", "user": False},
        ],
    })


def _lookup_json() -> str:
    return json.dumps({"pages": [
        {"slide": "s22", "url": "https://www.google.com/search?q=progress", "title": "Google results"},
        {"slide": "s22", "url": DEST_22, "title": "Q3.5 Timelines Update"},
        {"slide": "s39", "url": "https://duckduckgo.com/?q=news", "title": "DuckDuckGo results"},
        {"slide": "s39", "url": DEST_39, "title": "Reuters"},
        {"slide": "s39", "url": "https://www.bing.com/search?q=announcement", "title": "Bing results"},
    ]})


def check_results_pages_blocked() -> None:
    blocked = [
        "https://www.google.com/search?q=pace+the+frontier",
        "https://www.google.co.uk/search?q=1",
        "https://www.bing.com/search?q=essay",
        "https://duckduckgo.com/?q=essay",
        "https://html.duckduckgo.com/html/?q=essay",
        "https://search.yahoo.com/search?p=essay",
        "https://search.brave.com/search?q=essay",
    ]
    for url in blocked:
        assert xd.is_search_results_page(url), url
        assert not xd.navigation_allowed(url, {"allowed_sites": ["grok.com"], "steps": [], "discovered": []}), url
    allowed = [DEST_22, DEST_39, "https://gemini.google.com/app", "https://en.wikipedia.org/wiki/AI",
               "https://duckduckgo.com/", "https://finance.yahoo.com/quote/AAPL",
               "https://news.yahoo.com/ai-lab-publishes-the-note-123.html"]
    for url in allowed:
        assert not xd.is_search_results_page(url), url
    assert xd._parse_found_pages(_lookup_json(), {"s22", "s39"}) == [
        {"slide": "s22", "url": DEST_22, "title": "Q3.5 Timelines Update"},
        {"slide": "s39", "url": DEST_39, "title": "Reuters"},
    ]
    print("ok    Google, Bing, DuckDuckGo, Yahoo and Brave results pages are refused; destination pages are not")


def check_destination_kept() -> None:
    slides = [{"id": "s22", "spoken": "Progress will still seem fast."},
              {"id": "s39", "spoken": "News coverage followed on December second."}]
    raw = {"start_url": "https://blog.aifutures.org",
           "allowed_sites": ["blog.aifutures.org", "duckduckgo.com"],
           "missing": [{"slide": "s22", "need": "the essay"}, {"slide": "s39", "need": "the news page"}],
           "steps": [
               {"slide": "s22", "say": "Progress will still seem fast", "user": False,
                "do": 'Open https://duckduckgo.com and search for "Progress will still seem fast"'},
               {"slide": "s22", "say": "", "do": "Hover over the top search result", "user": False},
               {"slide": "s22", "say": "", "do": "Open " + DEST_22, "user": False},
               {"slide": "s22", "say": "", "do": "Highlight the sentence that begins Progress will still seem fast", "user": False},
               {"slide": "s39", "say": "", "do": "Open https://www.bing.com/search?q=announcement", "user": False},
           ]}
    plan = xd.clean_plan(raw, slides, start_url="https://blog.aifutures.org",
                         discovered=[{"slide": "s39", "url": DEST_39, "title": "Reuters"},
                                     {"slide": "s39", "url": "https://www.google.com/search?q=nope"}])
    dos = [(s["slide"], s["do"]) for s in plan["steps"]]
    assert ("s22", "Open " + DEST_22) in dos, dos
    assert any(s["slide"] == "s22" and s["do"].startswith("Highlight") for s in plan["steps"]), dos
    assert not any("duckduckgo" in s["do"] or "bing.com" in s["do"] for s in plan["steps"]), dos
    assert any(s["do"] == "Open " + DEST_39 for s in plan["steps"]), dos
    assert plan["missing"] == [], plan["missing"]
    assert "blog.aifutures.org" in plan["allowed_sites"] and "reuters.com" in plan["allowed_sites"], plan["allowed_sites"]
    assert "duckduckgo.com" not in plan["allowed_sites"] and "google.com" not in plan["allowed_sites"]
    assert "bing.com" not in plan["allowed_sites"]
    # Nothing found and nothing but a search: the slide is still missing, and its results steps are gone.
    bare = xd.clean_plan({"start_url": "https://blog.aifutures.org", "allowed_sites": ["blog.aifutures.org"],
                          "steps": [{"slide": "s22", "say": "", "do": "Open https://duckduckgo.com/?q=essay", "user": False},
                                    {"slide": "s22", "say": "", "do": "Click the first search result", "user": False}]},
                         slides, start_url="https://blog.aifutures.org")
    assert bare["steps"] == [] and {m["slide"] for m in bare["missing"]} == {"s22"}, bare
    print("ok    a found destination page is kept and opened; a search with no destination is still dropped")


def check_recorder_allows_discovered() -> None:
    plan = {"start_url": "https://grok.com", "allowed_sites": ["grok.com"],
            "discovered": [DEST_22],
            "steps": [{"slide": "s39", "do": "Open " + DEST_39, "user": False}]}
    assert xd.navigation_allowed(DEST_22, plan), "a page the lookup found is openable"
    assert xd.navigation_allowed(DEST_39, plan), "a destination named in a step is openable"
    assert xd.navigation_allowed("https://grok.com/chat", plan)
    for url in ("https://www.google.com/search?q=essay", "https://duckduckgo.com/?q=essay",
                "https://www.bing.com/search?q=essay", "https://search.yahoo.com/search?p=essay",
                "https://search.brave.com/search?q=essay", "https://evil.com/phish"):
        assert not xd.navigation_allowed(url, plan), url
    # The narrow allowlist still blocks a host nobody listed and nobody found.
    assert not xd.site_allowed("https://evil.com", ["x.ai"])
    assert xd.site_allowed("https://accounts.x.ai/sign-in", ["x.ai"])
    # A demo the producer pointed at a search engine may still open that engine's results.
    own = {"start_url": "https://duckduckgo.com", "allowed_sites": ["duckduckgo.com"], "steps": []}
    assert xd.navigation_allowed("https://duckduckgo.com/?q=essay", own)
    print("ok    the recorder opens listed and discovered destination pages, and refuses results pages")


def check_capped_search_wiring() -> None:
    assert xd._web_search_tool(100)["max_uses"] == xd.DEMO_SEARCH_MAX == 4
    assert xd._web_search_tool(2)["max_uses"] == 2
    assert xd._web_search_tool(0) == {"type": "web_search_20260209", "name": "web_search", "max_uses": 1}
    client = _Client(_lookup_json(), _plan_json())
    plan = xd.plan_steps(client, title="Timelines", slides=SLIDES, notes="", start_url="https://blog.aifutures.org")
    tool_calls = [c for c in client.calls if c.get("tools")]
    plan_calls = [c for c in client.calls if not c.get("tools")]
    assert len(tool_calls) == 1 and len(plan_calls) == 1, [list(c) for c in client.calls]
    tool = tool_calls[0]["tools"][0]
    assert tool == xd._web_search_tool(xd.DEMO_SEARCH_MAX)
    assert "output_config" not in tool_calls[0], "the lookup is not a structured-output call"
    assert "tools" not in plan_calls[0]
    assert plan_calls[0]["output_config"]["format"]["type"] == "json_schema"
    user = plan_calls[0]["messages"][0]["content"]
    assert DEST_22 in user and DEST_39 in user and "FOUND PAGES" in user
    assert "google.com/search" not in user and "duckduckgo.com/?q" not in user
    assert "search-results" in plan_calls[0]["system"]
    dos = [s["do"] for s in plan["steps"]]
    assert "Open " + DEST_22 in dos and "Open " + DEST_39 in dos, dos
    assert not any("duckduckgo" in d or "bing" in d.lower() or "google.com/search" in d for d in dos), dos
    assert plan["missing"] == [], plan["missing"]
    assert "reuters.com" in plan["allowed_sites"] and "google.com" not in plan["allowed_sites"]
    # A slide that already has its page is not looked up. The other slide still is.
    known_client = _Client(_lookup_json(), _plan_json())
    xd.plan_steps(known_client, title="Timelines", slides=SLIDES, start_url="https://blog.aifutures.org",
                  known_pages=[{"url": DEST_22, "slides": ["s22"]}])
    lookup_user = [c for c in known_client.calls if c.get("tools")][0]["messages"][0]["content"]
    assert '<slide id="s39">' in lookup_user and '<slide id="s22">' not in lookup_user, lookup_user
    # Every slide already known: no search call at all.
    quiet = _Client(_lookup_json(), _plan_json())
    xd.plan_steps(quiet, title="Timelines", slides=SLIDES[:1],
                  known_pages=[{"url": DEST_22, "slide": "s22"}])
    assert not any(c.get("tools") for c in quiet.calls), quiet.calls
    # A note that already names the page counts as known.
    noted = _Client(_lookup_json(), _plan_json())
    xd.plan_steps(noted, title="Timelines",
                  slides=[{"id": "s22", "spoken": "Progress will still seem fast.", "note": "Show " + DEST_22}])
    assert not any(c.get("tools") for c in noted.calls)
    # The search call failing must not stop the plan. No live retry.
    down = _Client(_lookup_json(), json.dumps({
        "start_url": "https://blog.aifutures.org", "allowed_sites": ["blog.aifutures.org"], "missing": [],
        "steps": [{"slide": "s22", "say": "Progress will still seem fast", "do": "Open " + DEST_22, "user": False}],
    }), search_error=RuntimeError("search unavailable"))
    survived = xd.plan_steps(down, title="Timelines", slides=SLIDES[:1], start_url="https://blog.aifutures.org")
    assert survived["steps"][0]["do"] == "Open " + DEST_22
    assert sum(1 for c in down.calls if c.get("tools")) == 1
    print("ok    web search is one capped call, results pages are dropped, and a failed search still plans")


def check_ui_and_parity() -> None:
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert "A demo never searches the web." not in html, app
        assert "search the web for the real destination page" in html, app
        assert "Search-results pages (Google, Bing, DuckDuckGo and the like) stay off camera." in html, app
        assert "known_pages=known_pages" in gui, app
        demo = (ROOT / app / "explainer_demo.py").read_text(encoding="utf-8")
        assert "NO WEB SEARCH" not in demo and "DEMO_SEARCH_MAX" in demo
    for name in ("explainer_demo.py", "web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    both app copies say the planner can search, and they match")


def check_known_x_posts() -> None:
    """Posts the video already holds are given to the plan, so it does not ask for their address
    (user, 2026-12-21). No paid call."""
    import threading
    import explainer_postshots as ps

    class P:
        def __init__(self, script, data):
            self.dir, self.data, self.lock, self._script = Path("/nonexistent"), data, threading.RLock(), script

        def read(self, name):
            return self._script if name == "script.txt" else ""

    script = ("[POST: https://x.com/elonmusk/status/213400002222]\nOn Sunday, December twentieth, he shared it and wrote that all Teslas "
              "made in the last five years can do this.\n\n[POST: https://x.com/elonmusk/status/213400003333]\nA third post, not read yet, is still linked here.\n")
    store = {"213400002222": {"file": "posts/213400002222.png", "name": "Elon Musk", "handle": "elonmusk", "how": "own",
                              "text": "All Teslas made in the last ~5 years can do this"},
             "213400001111": {"file": "posts/213400001111.png", "name": "Yabba", "handle": "yabbanx", "how": "quote", "of": "213400002222",
                              "text": "Tesla's tech is not from this planet bro"},
             "bad": {"handle": "x y"}, "9": "junk"}
    pages = ps.known_pages(P(script, {"post_shots": store}))
    urls = [g["url"] for g in pages]
    assert urls == ["https://x.com/elonmusk/status/213400002222", "https://x.com/elonmusk/status/213400003333",
                    "https://x.com/yabbanx/status/213400001111"], urls
    assert pages[2]["who"] == "Yabba @yabbanx" and pages[2]["how"] == "quote" and "not from this planet" in pages[2]["text"]
    assert pages[0]["note"].startswith("On Sunday, December twentieth") and pages[1]["text"] == ""
    assert ps.known_pages(P("no posts here", {})) == []
    block = xd.pages_block(pages + [{"url": "javascript:1"}, {"url": ""}])
    assert block.startswith("PAGES WHOSE ADDRESS IS KNOWN") and block.count("\n- https://x.com/") == 3, block
    assert "(the post that was quoted)" in block and "Tesla's tech is not from this planet bro" in block
    assert xd.pages_block([]) == "" and xd.pages_block(None) == ""
    assert "PAGES WHOSE ADDRESS IS KNOWN" in xd.PLAN_PROMPT and "Never name such a slide in `missing`" in xd.PLAN_PROMPT

    seen = {}
    reply = {"start_url": "https://x.com/yabbanx/status/213400001111", "allowed_sites": ["x.com"], "missing": [],
             "steps": [{"slide": "s64", "say": "not from this planet", "do": "Open https://x.com/yabbanx/status/213400001111", "user": False},
                       {"slide": "s64", "say": "planet bro", "do": "Highlight the sentence that begins 'Tesla's tech'", "user": False}]}

    class _Posts:
        def __init__(self):
            self.calls = []
            self.messages = self
            self.beta = SimpleNamespace(messages=self)

        def create(self, **kw):
            self.calls.append(kw)
            seen.clear()
            seen.update(kw)
            return _msg(json.dumps(reply))

    client = _Posts()
    slides = [{"id": "s64", "spoken": "The yabbanx post reads Tesla's tech is not from this planet bro.", "note": ""}]
    plan = xd.plan_steps(client, title="Elon weekly", slides=slides, pages=pages)
    user = seen["messages"][0]["content"]
    assert "https://x.com/yabbanx/status/213400001111 | Yabba @yabbanx" in user, user
    assert user.index("PAGES WHOSE ADDRESS IS KNOWN") < user.index("SLIDES IN THE DEMO")
    assert len(plan["steps"]) == 2 and plan["missing"] == [] and plan["steps"][0]["do"].startswith("Open https://x.com/yabbanx")
    # The posts are already known, so the lookup must not be asked to find a search-results page for them.
    lookup = [c for c in client.calls if c.get("tools")]
    if lookup:
        assert "yabbanx/status/213400001111" in lookup[0]["messages"][0]["content"]
    seen.clear()
    xd.plan_steps(client, title="t", slides=slides)
    assert "PAGES WHOSE ADDRESS" not in seen["messages"][0]["content"]
    for app in APPS:
        src = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert "pages=_xv_known_pages(p)" in src and "def _xv_known_pages(p)" in src, app
    print("ok    a plan is given the posts the video already holds, and does not ask for their address")


def main() -> None:
    check_results_pages_blocked()
    check_destination_kept()
    check_recorder_allows_discovered()
    check_capped_search_wiring()
    check_known_x_posts()
    check_ui_and_parity()
    print("PASS  destination pages are allowed; search-results pages stay off camera")


if __name__ == "__main__":
    main()
