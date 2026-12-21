"""The demo recorder's guards (user, 2026-12-05, of slide 22: "the text shows instructions for the demo, the
demo doesn't highlight the article authors like it should ... There were search results as a recording demo
step which doesn't work. can we make sure this bug doesn't crop up for other videos").

What went wrong, and what is checked here:
- A highlight whose words were not found sent the page's screenshot inside an error result; the API refuses
  that, and the whole recording stopped. An error result is text only now, and one step's trouble no longer
  ends the run.
- "Highlight the authors" was not found because the names are separate links. The page script matches words
  with all spacing taken out, across elements, and takes the place that is on screen.
- A plan that only opens a search engine, and never a real destination page, still names that slide as missing
  its page. A step typed by hand that needs search results gets a note beside it. A destination page the
  planner found is kept (tests/test_demo_known_pages.py).
- A clip was cut for a slide whose step had not worked. Clips come only from steps that were carried out, and
  the build says which slides got none.
- (The slide's label read like the step's instruction: tests/test_mockup_scenes.py.)

No network and no model. Chrome is used for the page script when it is installed.

    python3 scriptcraft-app-v3/tests/test_demo_guards.py
"""
from __future__ import annotations

import asyncio
import json
import os
import sys
import tempfile
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
sys.path.insert(0, str(ROOT / APPS[0]))

import explainer_demo as xd      # noqa: E402
import explainer_video as xv     # noqa: E402


def check_error_results() -> None:
    page = [{"type": "text", "text": "PAGE"}, {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": "AA=="}}]
    ok = [{"type": "tool_result", "tool_use_id": "a", "content": "Scrolled down."}]
    got = xd.with_page(ok, page)
    assert len(got) == 1 and got[0]["content"][0] == {"type": "text", "text": "Scrolled down."} and got[0]["content"][1:] == page
    assert ok[0]["content"] == "Scrolled down.", "the caller's list is not changed"
    bad = [{"type": "tool_result", "tool_use_id": "a", "content": "Scrolled down."},
           {"type": "tool_result", "tool_use_id": "b", "content": "Those words are not in the text of this page.", "is_error": True}]
    got = xd.with_page(bad, page)
    # Every error result holds text only (the API: "all content must be type `text` if `is_error` is true"),
    # the results come first, and the page follows them as blocks of its own.
    assert [g.get("type") for g in got] == ["tool_result", "tool_result", "text", "image"], got
    for g in got:
        if g.get("is_error"):
            assert isinstance(g["content"], str), g
    assert xd.with_page([], page) == page
    src = (ROOT / APPS[0] / "explainer_demo.py").read_text(encoding="utf-8")
    assert "results = with_page(results, page_block(snap, self._sites()))" in src
    assert 'last["content"] = [{"type": "text", "text": str(last["content"])}] + page_block(' not in src, "the old line is gone"
    print("ok    a tool's error goes back as text only, with the page after the results (a highlight that is not found no longer stops the recording)")


class _FakeRecorder:
    def __init__(self, *a):
        self.frames, self.latest, self.t = [], None, 0.0

    async def start(self):
        pass

    async def resume(self, page):
        pass

    def pause(self):
        pass

    async def stop(self):
        pass

    def now(self):
        self.t += 0.5
        return self.t


class _FakePage:
    session = "s"

    async def set_blur(self, *a):
        pass

    async def navigate(self, url):
        pass

    async def banner(self, text):
        pass


def check_one_step_fails() -> None:
    keep = (xd.ENGINE.get_browser, xd._Recorder)

    class Browser:
        cdp = None

        async def new_page(self):
            return _FakePage()
    xd.ENGINE.get_browser = lambda **kw: Browser()
    xd._Recorder = _FakeRecorder
    try:
        def run_with(breaks: set, n: int = 4):
            work = Path(tempfile.mkdtemp(prefix="demo-guard-"))
            plan = {"start_url": "", "allowed_sites": ["example.com"],
                    "steps": [{"slide": f"s{k + 1:02d}", "say": "", "do": f"Step {k + 1}", "user": False} for k in range(n)]}
            run = xd.DemoRun(work, plan, client=object(), title="t")
            run.dir.mkdir(parents=True, exist_ok=True)

            async def step(i, st):
                st["status"], st["t0"] = "running", run.recorder.now()
                if i in breaks:
                    raise RuntimeError("Error code: 400 - all content must be type `text` if `is_error` is true")
                st["status"], st["summary"], st["t1"] = "done", "Done.", run.recorder.now()
            run._run_step = step
            asyncio.run(run._main())
            return run
        run = run_with({1})
        assert run.state == "done" and run.error == "", (run.state, run.error)
        assert [s["status"] for s in run.steps] == ["done", "failed", "done", "done"], [s["status"] for s in run.steps]
        assert "Stopped by an error" in run.steps[1]["summary"] and run.steps[1]["t1"] is not None
        assert any("Step 2 failed" in x["text"] and "Going on with the next step" in x["text"] for x in run.log)
        saved = json.loads((run.dir / "steps.json").read_text())
        assert [s["status"] for s in saved] == ["done", "failed", "done", "done"]
        # Two in a row that cannot even be tried (a key or a connection that is gone): the run stops and says why.
        run = run_with({1, 2})
        assert run.state == "error" and "400" in run.error, (run.state, run.error)
        assert [s["status"] for s in run.steps] == ["done", "failed", "failed", "todo"], [s["status"] for s in run.steps]
        # What the build makes of it: clips only from steps that were carried out, and a list of the rest.
        slides = [{"id": f"s{k + 1:02d}", "t0": k * 4.0, "t1": k * 4.0 + 4.0} for k in range(4)]
        gaps = xd.unrecorded(run.dir, slides)
        assert [g["slide"] for g in gaps] == ["s02", "s03", "s04"] and all(g["done"] == 0 for g in gaps), gaps
        assert "400" in gaps[0]["failed"][0]["why"] and gaps[2]["failed"][0]["why"] == "it was not reached", gaps
    finally:
        xd.ENGINE.get_browser, xd._Recorder = keep
    print("ok    one step that breaks is marked failed and the recording goes on; two in a row stop it with the reason")


def check_clips_from_done_steps() -> None:
    work = Path(tempfile.mkdtemp(prefix="demo-build-"))
    steps = [
        {"slide": "s20", "say": "", "do": "Click the post", "status": "done", "t0": 0.5, "t1": 2.0, "events": [0], "summary": "Opened."},
        {"slide": "s39", "say": "", "do": "Click the News tab in the search results", "status": "failed", "t0": 2.0, "t1": 2.0,
         "events": [], "summary": "There is no search results page."},
        {"slide": "s22", "say": "", "do": "Highlight the authors of the article", "status": "running", "t0": 2.0, "t1": None,
         "events": [], "summary": ""},
        {"slide": "s23", "say": "", "do": "Scroll down", "status": "done", "t0": 2.5, "t1": 3.5, "events": [1], "summary": "Scrolled."},
        {"slide": "s23", "say": "", "do": "Hover over the names", "status": "failed", "t0": 3.5, "t1": 3.6, "events": [],
         "summary": "The recorder cannot hover."},
    ]
    events = [{"t": 1.0, "kind": "click", "step": 0, "label": "Post title", "box": [10, 10, 100, 20]},
              {"t": 3.0, "kind": "scroll", "step": 3, "label": "down"}]
    (work / "steps.json").write_text(json.dumps(steps))
    (work / "events.json").write_text(json.dumps(events))
    (work / "frames.json").write_text(json.dumps([[k / 10.0, f"f{k:04d}.jpg"] for k in range(40)]))
    (work / "run.json").write_text(json.dumps({"id": work.name, "state": "error", "viewport": [1920, 1080]}))
    slides = [{"id": "s20", "t0": 0.0, "t1": 6.0}, {"id": "s22", "t0": 6.0, "t1": 12.0},
              {"id": "s23", "t0": 12.0, "t1": 18.0}, {"id": "s39", "t0": 30.0, "t1": 36.0}]
    keep = (xd.render_clip, xd.drop_stale_rings)
    xd.render_clip = lambda run_dir, frames, rtimes, zooms, out: out
    xd.drop_stale_rings = lambda run_dir, frames, events, viewport=None: frames
    try:
        made = xd.build_clips(work, slides, work / "clips")
    finally:
        xd.render_clip, xd.drop_stale_rings = keep
    assert [m["slide"] for m in made] == ["s20", "s23"], [m["slide"] for m in made]       # none for s22 (never finished) or s39 (failed)
    assert made[1]["steps"] == [3], "a slide's clip is cut from its steps that worked"
    gaps = {g["slide"]: g for g in xd.unrecorded(work, slides)}
    assert set(gaps) == {"s22", "s39", "s23"} and gaps["s22"]["done"] == 0 and gaps["s39"]["done"] == 0 and gaps["s23"]["done"] == 1
    assert gaps["s22"]["failed"][0]["why"] == "it did not finish" and "no search results" in gaps["s39"]["failed"][0]["why"]
    # A recording made before steps had a status still builds.
    assert xd.step_recorded({"slide": "s01"}) and not xd.step_recorded({"status": "failed"}) and not xd.step_recorded({"status": "running"})
    # The list of recordings says what each one holds.
    proj = Path(tempfile.mkdtemp(prefix="demo-proj-"))
    root = proj / "working" / "demo"
    run_id = "20261205_121012_49a3"
    (root / run_id).mkdir(parents=True)
    for name in ("steps.json", "run.json"):
        (root / run_id / name).write_text((work / name).read_text())
    row = xd.last_runs(proj)[0]
    assert row["steps"] == 5 and row["done"] == 2 and row["slides"] == ["s20", "s23"] and row["state"] == "error", row
    for app in APPS:
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert "_xd.unrecorded(run_dir, slides)" in gui and "has no new clip" in gui and "its clip is not complete" in gui
    print("ok    clips are cut only from steps that were carried out; the build names the slides left without one, and why")


def check_no_web_search() -> None:
    engine = ['Open https://duckduckgo.com and search for "Progress will still seem fast"',
              'Search DuckDuckGo for "give us time to improve the security" model weights',
              "Open https://www.google.com/search?q=pace+the+frontier", 'Google "pace the frontier"',
              "Do a web search for the essay", "Search online for the report", "Open bing.com and look for the essay"]
    for do in engine:
        assert xd.search_step(do) == "engine", do
    assert xd.search_step("Click the News tab in the search results to show the coverage of the announcement") == "results"
    fine = ["Click Sign in with Google", "Type 'Chief of Staff' into the search box and press Enter", "Open https://gemini.google.com",
            "Highlight the authors of the article", "Search the site for bots", "Click the Bing Image Creator button",
            "Scroll down the AI Futures blog homepage to show the list of posts", "Open https://blog.aifutures.org/p/q35"]
    for do in fine:
        assert xd.search_step(do) == "", do
    assert xd.is_search_site("https://www.google.co.uk/search?q=1") and xd.is_search_site("duckduckgo.com")
    assert not xd.is_search_site("gemini.google.com") and not xd.is_search_site("blog.aifutures.org") and not xd.is_search_site("")

    slides = [{"id": "s20", "spoken": "The original scenario. This video uses the November update."},
              {"id": "s22", "spoken": "Progress will still seem fast. He asks for wise use of the time we gain."},
              {"id": "s39", "spoken": "News coverage followed on December second."}]
    raw = {"start_url": "https://blog.aifutures.org", "allowed_sites": ["blog.aifutures.org", "duckduckgo.com", "www.google.com"],
           "missing": [{"slide": "s39", "need": "the news page that covered the announcement"}, {"slide": "nope", "need": "x"}],
           "steps": [
               {"slide": "s20", "say": "The original scenario", "do": "Scroll down the homepage to show the list of posts", "user": False},
               {"slide": "s22", "say": "Progress will still seem fast", "user": False,
                "do": 'Open https://duckduckgo.com and search for "Progress will still seem fast" "wise use of the time we gain"'},
               {"slide": "s22", "say": "wise use of the time", "do": "Hover over the top search result so its snippet is visible", "user": False},
               {"slide": "s20", "say": "This video uses the November update", "do": "Click the post titled 'Q3.5 Timelines Update'", "user": False}]}
    plan = xd.clean_plan(raw, slides, start_url="https://blog.aifutures.org")
    assert [(s["slide"], s["do"][:6]) for s in plan["steps"]] == [("s20", "Scroll"), ("s20", "Click ")], plan["steps"]
    assert plan["allowed_sites"] == ["blog.aifutures.org"], plan["allowed_sites"]
    miss = {m["slide"]: m["need"] for m in plan["missing"]}
    assert set(miss) == {"s22", "s39"} and "address" in miss["s22"] and miss["s39"].startswith("the news page"), plan["missing"]
    assert xd.step_issues(plan) == {}
    # A demo OF a search engine is the producer's to make: started there, nothing is taken out.
    own = xd.clean_plan({**raw, "start_url": "https://duckduckgo.com"}, slides, start_url="https://duckduckgo.com")
    assert len(own["steps"]) == 4 and "duckduckgo.com" in own["allowed_sites"]
    # A step typed by hand is kept as written, with a note beside it; not when the producer lists the engine.
    typed = xd.edit_plan(plan, steps=plan["steps"] + [
        {"slide": "s39", "say": "", "do": "Click the News tab in the search results to show the coverage", "user": False},
        {"slide": "s39", "say": "", "do": "Search Google for the announcement", "user": False}], known={"s20", "s22", "s39"})
    notes = xd.step_issues(typed)
    assert sorted(notes) == [2, 3] and "search results" in notes[2] and "search engine" in notes[3], notes
    assert typed["missing"] == plan["missing"], "what Claude could not plan stays on the saved plan"
    assert xd.step_issues({**typed, "allowed_sites": typed["allowed_sites"] + ["google.com"]}) == {}
    assert "missing" in xd.PLAN_SCHEMA["required"] and "`missing`" in xd.PLAN_PROMPT
    assert "NO WEB SEARCH" not in xd.PLAN_PROMPT and "FOUND PAGES" in xd.PLAN_PROMPT and "search-results" in xd.PLAN_PROMPT
    assert "search-results page" in xd.AGENT_PROMPT and "a line of a search result" not in xd.AGENT_PROMPT
    print("ok    a plan with only a search is still named as missing its page; a typed search step gets a note")


PAGE = """<!doctype html><html><head><meta charset="utf-8"><style>
body { margin: 0; font: 18px/1.5 Georgia, serif; } main { width: 720px; margin: 0 auto; }
.byline { text-transform: uppercase; font: 11px/1.4 Arial, sans-serif; letter-spacing: 0.04em; margin: 8px 0 24px; }
.byline a { color: #333; text-decoration: none; } .hidden { display: none; } p { margin: 0 0 22px; }
</style></head><body><main>
<h1>Q3.5 Timelines Update: Looks Like the Intelligence Explosion Will Happen in 2027 After All</h1>
<div class="byline"><span class="hidden">Eli Lifland, Brendan Halstead, Daniel Kokotajlo, and 3 others</span><a href="#a">Eli Lifland</a><span>, </span><a href="#b">Brendan Halstead</a><span>, </span><a href="#c">Daniel Kokotajlo</a><span>, and 3 others</span><br><span>Nov 10, 2026</span></div>
""" + "".join(f"<p>Paragraph {k}. This level of acceleration due to AI is very unexpected, and the forecast is long enough to fill the page.</p>" for k in range(40)) + """
<p id="thanks">Thanks to Eli Lifland for the review, and to everyone else who read a draft of this post.</p>
</main></body></html>"""


def check_authors_found() -> None:
    chrome = xv.find_chrome()
    if not chrome:
        print("skip  the authors' names on a real page: no Chrome")
        return
    page = Path(tempfile.mkdtemp(prefix="guard-page-")) / "post.html"
    page.write_text(PAGE, encoding="utf-8")

    async def go():
        async with xv._Chrome(*chrome) as ch:
            await ch.call("Emulation.setDeviceMetricsOverride", {"width": 1920, "height": 1080, "deviceScaleFactor": 1, "mobile": False}, page=True)
            await ch.call("Page.enable", {}, page=True)
            await ch.call("Page.navigate", {"url": page.as_uri()}, page=True)
            await asyncio.sleep(0.8)
            read = lambda words: ch.evaluate(f"JSON.stringify(({xd.READ_JS})({json.dumps(words)}))")     # noqa: E731
            await ch.evaluate("window.scrollTo(0, 900)")            # (the page was read further down, as after the steps before)
            # As the agent copies it from the visible text: upper case, one run of words.
            by = json.loads(await read("ELI LIFLAND, BRENDAN HALSTEAD, DANIEL KOKOTAJLO, AND 3 OTHERS"))
            at_top = await ch.evaluate("window.scrollY")
            # A name that stands in two places: the one on screen is the one meant.
            await ch.evaluate("document.getElementById('thanks').scrollIntoView({block: 'center'})")
            low = json.loads(await read("Eli Lifland"))
            y_low = await ch.evaluate("window.scrollY")
            await ch.evaluate("window.scrollTo(0, 0)")
            high = json.loads(await read("Eli Lifland"))
            y_high = await ch.evaluate("window.scrollY")
            none = json.loads(await read("Dario Amodei and Sam Altman"))
            return by, at_top, low, y_low, high, y_high, none
    by, at_top, low, y_low, high, y_high, none = asyncio.run(go())
    assert by.get("box"), by
    x, y, w, h = by["box"]
    assert by["text"].lower().startswith("eli lifland") and by["text"].lower().rstrip().endswith("and 3 others"), by
    assert at_top < 200 and 250 < w < 520 and h < 30, ("the byline's one line, back at the top of the page", by["box"], at_top)
    assert low.get("box") and high.get("box") and y_low > 1500 and y_high < 200, (low, y_low, high, y_high)
    assert "not in the text of this page" in none.get("error", "") and "fewer" in none["error"], none
    print(f"ok    the authors' names, each a link of its own, are found as one passage and marked ({[round(v) for v in by['box']]}); "
          "a name in two places: the one on screen")


def check_dialog() -> None:
    for app in APPS:
        html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
        for needle in ("function xvDemoMove(btn, dir)", "function xvDemoRenumber()", 'onclick="xvDemoMove(this, -1)"',
                       'onclick="xvDemoMove(this, 1)"', "class=\"xv-demo-issue\"", "(d.issues || {})[i]", "plan.missing",
                       "The steps run from top to bottom in one browser window", "This is an older recording",
                       "Where each slide’s clip is now", "steps worked", "id=\"xvDemoStepMsg\""):
            assert needle in html, (app, needle)
        gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
        assert '"issues": {str(k): v for k, v in _xd.step_issues(plan).items()}' in gui
    for name in ("explainer_demo.py", "explainer_mockup.py", "web_gui.py", "templates/index.html"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    the Demo tab: ▲ ▼ change a step's order, a step that cannot work has a note, an older recording asks before its clips replace newer ones")


def check_short_address() -> None:
    """A start page typed as "grok.com" is opened as https://grok.com: Chrome refuses an address with no
    scheme, and the recording stopped at 0 of 7 steps (2026-12-15)."""
    for typed, want in (("grok.com", "https://grok.com"), (" grok.com/chat ", "https://grok.com/chat"),
                        ("https://grok.com", "https://grok.com"), ("http://a.b", "http://a.b"),
                        ("about:blank", "about:blank"), ("localhost:8082/x", "https://localhost:8082/x"), ("", "")):
        assert xd.full_url(typed) == want, (typed, xd.full_url(typed))
    assert xd.edit_plan({"start_url": "", "steps": []}, start_url="grok.com")["start_url"] == "https://grok.com"
    plan = xd.clean_plan({"start_url": "grok.com", "allowed_sites": ["grok.com"], "steps": []}, [], start_url="grok.com")
    assert plan["start_url"] == "https://grok.com" and "grok.com" in plan["allowed_sites"], plan
    sent = []

    class _P(xd.DemoPage):
        def __init__(self):
            self.loading = False

        async def call(self, method, params=None):
            sent.append((method, params))

        async def settle(self, *_a, **_k):
            return None

    asyncio.run(_P().navigate("grok.com"))                   # a plan saved before the fix
    assert sent == [("Page.navigate", {"url": "https://grok.com"})], sent
    print("ok    a start page typed without https:// is opened with it, in a new plan, an edited plan and a saved one")


def main() -> None:
    check_short_address()
    check_error_results()
    check_one_step_fails()
    check_clips_from_done_steps()
    check_no_web_search()
    check_authors_found()
    check_dialog()
    print("PASS  the demo recorder's guards")


if __name__ == "__main__":
    main()
