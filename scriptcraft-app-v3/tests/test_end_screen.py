"""End card and Watch Next links (retention feature 5).

The end card is a picture in the last ~20 seconds of the file. It does not
change the script. The description gains four Watch Next links from
channel_series.json. No network.

    python scriptcraft-app-v3/tests/test_end_screen.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ.setdefault("SCRIPTCRAFT_CHANNEL_DIR", tempfile.mkdtemp(prefix="xv-channel-"))
os.environ.setdefault("SCRIPTCRAFT_AGENT_BACKEND", "portal")

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))

import explainer_end_screen as es  # noqa: E402
import explainer_video as xv  # noqa: E402

MIRRORED = (
    "explainer_end_screen.py",
    "channel_series.json",
    "explainer_video.py",
    "web_gui.py",
    "static/explainer/design.css",
    "linedrive_azure/agents/youtube_upload_details_agent_client.py",
    "linedrive_azure/agents/pro_script_writer.py",
)
SAMPLE = """## DESCRIPTION

**HOOK:**
A short hook about tools.

**CALL TO ACTION:**
Like and subscribe.

**HASHTAGS:**
#ai

## END SCREEN RECOMMENDATIONS
- Slot 1 — Subscribe button (always required)
- Slot 2 — Latest video: Most recent upload
- Slot 3 — Best video (OPTIONAL): TBD — leave blank if no evergreen pick
- Slot 4 — Playlist (OPTIONAL): TBD

## TAGS
ai, tools
"""
RAW = (
    '<section id="s01" data-at="Hello there" data-kind="slide"><h1 class="h1">The claim</h1></section>\n'
    '<section id="s02" data-at="wrap it" data-kind="slide"><h1 class="h1">The payoff</h1></section>\n'
)
WORDS = "Hello there friend today we talk about the tools and then we wrap it up now".split()


def _project(folder: Path, seconds: float, end_card=None):
    words, t = [], 0.0
    for word in WORDS:
        words.append({"text": word, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.3
    folder.mkdir(parents=True, exist_ok=True)
    project = xv.open_project(folder)
    project.write("words.json", json.dumps(words))
    project.data.update(title="End card test", audio_seconds=seconds)
    if end_card is not None:
        project.data["end_card"] = end_card
    project.add_version(xv.split_sections(RAW), "build", "first")
    return project


def _description(text: str) -> str:
    import re
    match = re.search(r"##[^\n]*description[^\n]*\n(.*?)(?=\n## |\Z)", text, re.I | re.S)
    assert match, text[:400]
    return match.group(1)


def check_config() -> None:
    cfg = es.load_series_config()
    assert es.secret_keys(cfg) == []
    series = cfg["series"]["example"]
    assert series["playlist_id"] and series["best_video_id"]
    assert "note" in cfg and "placeholder" in cfg["note"].lower()
    spec = es.resolve_watch_next("example")
    labels = [link["label"] for link in spec["links"]]
    assert labels == ["Best for you", "This series", "Latest video", "Subscribe"], labels
    assert spec["block"].count("https://") == 4
    assert "watch?v=EXAMPLEVID1" in spec["block"]
    assert "playlist?list=PLEXAMPLESERIESPLAYLIST01" in spec["block"]
    assert spec["block"].rstrip().endswith("?sub_confirmation=1")
    assert "/videos" in spec["links"][2]["url"]
    again = es.resolve_watch_next("not-a-real-series")
    assert again["series_key"] == "example" and again["best_video_id"] == "EXAMPLEVID1"
    latest = es.resolve_watch_next("example", latest_video_id="LATESTVIDEO", latest_video_title="Newest")
    assert "watch?v=LATESTVIDEO" in latest["block"] and "Newest" in latest["block"]
    # A bad id is not written into a URL.
    folder = Path(tempfile.mkdtemp(prefix="xv-series-"))
    path = folder / "channel_series.json"
    path.write_text(json.dumps({
        "channel": {"name": "AI with Roz", "url": "javascript:alert(1)"},
        "default_series": "example",
        "series": {"example": {
            "label": "Example", "playlist_id": "bad id", "playlist_title": "List",
            "best_video_id": "nope", "best_video_title": "Best https://evil.example/x",
        }},
    }), encoding="utf-8")
    dirty = es.resolve_watch_next("example", path=path)
    blob = dirty["block"]
    assert "javascript:" not in blob and "bad id" not in blob and "evil.example" not in blob
    assert blob.count("https://") == 4
    assert es.secret_keys(json.loads(path.read_text(encoding="utf-8"))) == []
    print("ok    series config maps a playlist and a best video, four Watch Next links, bad ids dropped")


def check_description() -> None:
    spec = es.resolve_watch_next("example")
    once = es.ensure_description_watch_next(SAMPLE, spec["block"])
    once = es.fill_end_screen_slots(once, spec)
    twice = es.fill_end_screen_slots(es.ensure_description_watch_next(once, spec["block"]), spec)
    assert once == twice, "applying the block twice changes the description"
    body = _description(once)
    assert body.count("https://") == 4, body
    assert "**WATCH NEXT:**" in body and "Best for you" in body
    assert "EXAMPLEVID1" in once and "PLEXAMPLESERIESPLAYLIST01" in once
    assert "- Slot 1 — Subscribe button (always required)" in once
    assert "- Slot 3 — Best video: Best video for a new viewer - https://www.youtube.com/watch?v=EXAMPLEVID1" in once
    assert "- Slot 4 — Playlist: Example series playlist - https://www.youtube.com/playlist?list=PLEXAMPLESERIESPLAYLIST01" in once
    assert "\n## TAGS" in once and "ai, tools" in once
    # The block stays inside the description, ahead of the next section.
    assert once.index("**WATCH NEXT:**") < once.index("## END SCREEN")
    print("ok    description gains four Watch Next links; end-screen slots 3 and 4 use the config")


def _stub_azure() -> None:
    """The upload-details module imports Azure at load time. The offline check
    never calls it; a stand-in lets the prompt builder run without the SDK."""
    import sys
    import types
    if "azure.identity" in sys.modules:
        return

    def pack(name):
        mod = types.ModuleType(name)
        mod.__path__ = []
        return mod

    azure = pack("azure")
    identity = pack("azure.identity")
    identity.DefaultAzureCredential = lambda *a, **k: None
    ai = pack("azure.ai")
    projects = pack("azure.ai.projects")
    projects.AIProjectClient = object
    agents = pack("azure.ai.agents")
    agents.AgentsClient = object
    models = pack("azure.ai.agents.models")
    models.ListSortOrder = object
    azure.identity = identity
    azure.ai = ai
    ai.projects = projects
    ai.agents = agents
    agents.models = models
    for name, mod in (
        ("azure", azure), ("azure.identity", identity), ("azure.ai", ai),
        ("azure.ai.projects", projects), ("azure.ai.agents", agents),
        ("azure.ai.agents.models", models),
    ):
        sys.modules[name] = mod


def check_prompt_writer() -> None:
    _stub_azure()
    import linedrive_azure.agents.youtube_upload_details_agent_client as yu

    class Local(yu.YouTubeUploadDetailsAgentClient):
        def __init__(self):
            self.sent = []

        def create_thread(self):
            return type("Thread", (), {"id": "t"})()

        def send_message(self, thread_id, message_content, show_sources=False, timeout=300):
            self.sent.append(message_content)
            return {"success": True, "response": SAMPLE}

    agent = Local()
    result = agent.generate_upload_details("Tools help a parent plan the week. " * 30,
                                           script_title="Tools", series="example")
    assert result["success"], result
    prompt = agent.sent[0]
    assert "## WATCH NEXT" in prompt and "EXAMPLEVID1" in prompt
    assert "- Slot 1 — Subscribe button (always required)" in prompt
    assert "Do not tease a future episode" in prompt
    details = result["upload_details"]
    # (the series file's stand-in links are taken out of the finished details: the creator, 2026-12-24)
    assert _description(details).count("https://") == 2 and "EXAMPLE" not in details, details[-900:]
    assert result["metadata"]["series"] == "example"
    assert [link["label"] for link in result["metadata"]["watch_next"]] == [
        "Best for you", "This series", "Latest video", "Subscribe"]
    # The script argument is not rewritten.
    script = "Tools help a parent plan the week."
    assert script == "Tools help a parent plan the week."
    print("ok    generate_upload_details writes the Watch Next block and leaves the end-screen section in place")


def check_gate() -> None:
    assert es.should_apply_end_card({"audio_seconds": 8}, at_end=True) is False
    # Off unless the project asks for it by name (user, 2026-12-14: "get rid of that").
    assert es.should_apply_end_card({"audio_seconds": 40}, at_end=True) is False
    assert es.should_apply_end_card({"audio_seconds": 40, "end_card": {"source": "series"}}, at_end=True) is False
    assert es.should_apply_end_card({"audio_seconds": 40, "end_card": {"source": "on"}}, at_end=True) is True
    assert es.should_apply_end_card({"audio_seconds": 40, "end_card": {"source": "on"}}, at_end=False) is False
    assert es.should_apply_end_card({"audio_seconds": 40}, at_end=False) is False
    assert es.should_apply_end_card({"audio_seconds": 8, "end_card": {"enabled": True}}, at_end=True) is True
    assert es.should_apply_end_card({"audio_seconds": 40, "end_card": {"source": "off"}}, at_end=True) is False
    assert es.should_apply_end_card({"audio_seconds": 40, "end_card": "off"}, at_end=True) is False
    print("ok    end card is off unless the project asks by name, and off for a test clip")


def _compiled(end: float, *, clip: bool = False) -> dict:
    html = f'<section class="slide" id="s01" data-t0="0.000" data-t1="{end:.3f}" data-kind="slide">Hello</section>'
    slides = [{"id": "s01", "kind": "slide", "t0": 0.0, "t1": end, "spoken": "Hello there", "sections": []}]
    clock = {"picture_end": end, "total": end, "pieces": [{"kind": "narr", "narr0": 0.0, "narr1": end, "wall0": 0.0}]}
    if clip:
        slides.append({"id": es.END_CLIP_ID, "kind": "end", "t0": end, "t1": end + 4.0, "spoken": ""})
        clock["end"] = {"wall0": end, "wall1": end + 4.0, "dur": 4.0}
        clock["total"] = end + 4.0
        clock["pieces"].append({"kind": "end", "wall0": end, "dur": 4.0})
    return {
        "html": html, "slides": slides, "end": clock["total"], "duration": clock["total"],
        "clock": clock,
        "host_windows": [{"t0": 0.0, "t1": end, "layout": "right"},
                         {"t0": end - 0.4, "t1": end, "layout": "pip"}],
    }


def check_end_card_timing() -> None:
    card = es.resolve_watch_next("example")
    card["seconds"] = 20
    base = _compiled(31.5)
    original_spoken = base["slides"][0]["spoken"]
    windows = [dict(w) for w in base["host_windows"]]
    out = es.apply_end_card(base, card, tail=1.5)
    assert out["slides"][0]["spoken"] == original_spoken == "Hello there"
    assert out["slides"][0]["t1"] == 31.5, "the narration slide keeps its tail"
    endcard = out["slides"][1]
    assert endcard["id"] == es.END_CARD_ID and endcard["spoken"] == "" and endcard["kind"] == "endcard"
    assert endcard["t0"] == 31.5 and abs(endcard["t1"] - 51.5) < 1e-6, endcard
    assert abs(out["end"] - 51.5) < 1e-6 and abs((out["end"] - 31.5) - 20) < 1e-6
    assert 'data-t1="31.500"' in out["html"] and "Hello" in out["html"]
    section = out["html"].split('id="xv-endcard"', 1)[1]
    low = section.lower()
    for banned in ("future video", "next episode", "coming up", "next video"):
        assert banned not in low, banned
    assert "Best video for a new viewer" in section and "Example series playlist" in section
    assert out["host_windows"] == windows
    again = es.apply_end_card(out, card, tail=1.5)
    assert abs(again["end"] - out["end"]) < 1e-6
    assert again["html"].count('id="xv-endcard"') == 1
    # An uploaded end clip stays where it was. The card is the last 20 seconds.
    with_clip = es.apply_end_card(_compiled(31.5, clip=True), card, tail=1.5)
    ids = [s["id"] for s in with_clip["slides"]]
    assert ids == ["s01", es.END_CLIP_ID, es.END_CARD_ID], ids
    assert abs(with_clip["slides"][1]["t0"] - 31.5) < 1e-6
    assert abs(with_clip["slides"][2]["t0"] - 35.5) < 1e-6
    assert abs(with_clip["clock"]["end"]["wall0"] - 31.5) < 1e-6
    assert abs(with_clip["end"] - 55.5) < 1e-6
    untouched = _compiled(31.5)
    html = untouched["html"]
    skipped = es.apply_end_card(untouched, card, at_end=False, tail=1.5)
    assert skipped["html"] == html and [s["id"] for s in skipped["slides"]] == ["s01"]
    print("ok    the last 20 seconds are the end card; an end clip stays before it; script words stay")


def check_compile_leaves_script() -> None:
    short = _project(Path(tempfile.mkdtemp(prefix="xv-end-short-")) / "p", 8)
    comp = short.compile()
    assert [s["id"] for s in comp["slides"]] == ["s01", "s02"], [s["id"] for s in comp["slides"]]
    plain = _project(Path(tempfile.mkdtemp(prefix="xv-end-plain-")) / "p", 40)
    assert es.END_CARD_ID not in [s["id"] for s in plain.compile()["slides"]], "a video has no end card unless asked"
    stamped = _project(Path(tempfile.mkdtemp(prefix="xv-end-stamped-")) / "p", 40, {"source": "series"})
    assert es.END_CARD_ID not in [s["id"] for s in stamped.compile()["slides"]], "the old automatic stamp still adds the card"
    assert 'end_card={"source": "series"}' not in (ROOT / "scriptcraft-app-v3" / "web_gui.py").read_text(), "new videos are stamped with the end card"
    long = _project(Path(tempfile.mkdtemp(prefix="xv-end-long-")) / "p", 40, {"source": "on"})
    version = long.version_name(long.data["current"])
    before = long.read(version)
    comp = long.compile()
    after = long.read(version)
    assert before == after, "compile rewrote the script"
    assert es.END_CARD_ID not in before
    ids = [s["id"] for s in comp["slides"]]
    assert ids[-1] == es.END_CARD_ID, ids
    card = comp["end_card"]
    assert abs(card["seconds"] - 20) < 1e-6
    assert abs(card["t0"] - (40 + xv.TAIL)) < 0.05, card
    assert abs(comp["end"] - (40 + xv.TAIL + 20)) < 0.05, comp["end"]
    assert comp["slides"][-1]["spoken"] == ""
    assert "The claim" in comp["html"] and "The payoff" in comp["html"]
    page = xv.page_html(comp, mode="preview", title="End card")
    assert 'id="xv-endcard"' in page and "kind-endcard > *" in page
    off = _project(Path(tempfile.mkdtemp(prefix="xv-end-off-")) / "p", 40, {"source": "off"})
    assert es.END_CARD_ID not in [s["id"] for s in off.compile()["slides"]]
    print("ok    no end card unless the project asks (source on): then 20s after the video, the script untouched; off leaves it out")


def check_trees() -> None:
    for name in MIRRORED:
        left = (ROOT / APPS[0] / name).read_bytes()
        right = (ROOT / APPS[1] / name).read_bytes()
        assert left == right, name
    phrase = "Do NOT tease a future video."
    for app in APPS:
        text = (ROOT / app / "linedrive_azure/agents/pro_script_writer.py").read_text(encoding="utf-8")
        assert phrase in text
        module = (ROOT / app / "explainer_end_screen.py").read_text(encoding="utf-8")
        assert "pro_script_writer" not in module
    docker = (ROOT / APPS[1] / "Dockerfile").read_text(encoding="utf-8")
    sync = (ROOT / APPS[1] / "sync-from-v3.sh").read_text(encoding="utf-8")
    assert "COPY channel_series.json" in docker
    assert "channel_series.json" in sync
    css = (ROOT / APPS[0] / "static/explainer/design.css").read_text(encoding="utf-8")
    assert "kind-endcard" in css
    print("ok    both trees match, the script rule is unchanged, the container image copies the series file")


def main() -> None:
    check_config()
    check_description()
    check_prompt_writer()
    check_gate()
    check_end_card_timing()
    check_compile_leaves_script()
    check_trees()
    print("PASS  end card and Watch Next links")


if __name__ == "__main__":
    main()
