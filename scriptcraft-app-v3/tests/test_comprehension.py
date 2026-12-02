"""Comprehension pass: first-use gloss on screen, one bridge line per chapter.

The script is not rewritten. The explainer puts the Pro writer's gloss on the
slide that says it, and keeps a single recap bridge on each chapter after the
first. The pass is on unless the project turns it off. No network.

    python scriptcraft-app-v3/tests/test_comprehension.py
"""
from __future__ import annotations

import importlib.util
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")

SPOKEN = (
    "Chapter one the setup starts here with the tool. "
    "The tool answers from the open web today. "
    "Chapter two the limit begins now. "
    "Now that we have covered the setup we look at the limit of memory. "
    "A context window, the text the model reads at one time, decides the answer a model can give. "
    "The context window stays the same size after that."
)
RAW = (
    '<section id="s01" data-at="Chapter one the setup" data-kind="chapter" data-section="c1">'
    '<h1 class="h1">The setup</h1></section>'
    '<section id="s02" data-at="The tool answers from" data-kind="slide" data-section="c1">'
    '<h1 class="h1">From the web</h1></section>'
    '<section id="s03" data-at="Chapter two the limit" data-kind="chapter" data-section="c2">'
    '<h1 class="h1">The limit</h1></section>'
    '<section id="s04" data-at="A context window the" data-kind="slide" data-section="c2">'
    '<h1 class="h1">What it can read</h1></section>'
    '<section id="s05" data-at="The context window stays" data-kind="slide" data-section="c2">'
    '<h1 class="h1">Same size</h1></section>'
)
GLOSS = "the text the model reads at one time"


def load(name: str, app: str):
    path = ROOT / app / "explainer_video.py"
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


def words_for(text: str):
    words, t = [], 0.0
    for w in text.split():
        words.append({"text": w, "start": round(t, 3), "end": round(t + 0.24, 3)})
        t += 0.32
    return words, t


def compile_raw(xv, raw: str, spoken: str = SPOKEN, comprehension=None):
    words, t = words_for(spoken)
    timeline = xv.Timeline(words, t + 0.5)
    return xv.compile_composition(
        raw, timeline, duration=t + 0.5, plan={"slides": [], "sections": [
            {"key": "c1", "label": "The setup"}, {"key": "c2", "label": "The limit"}]},
        logos={}, values={}, logo_choices={}, comprehension=comprehension)


def check_rules(xv, app: str) -> None:
    assert "Comprehension pass" in xv.SYSTEM_PROMPT, app
    assert 'data-comprehension="term"' in xv.SYSTEM_PROMPT, app
    assert 'data-comprehension="bridge"' in xv.SYSTEM_PROMPT, app
    assert "Chapter 1 has no bridge line." in xv.SYSTEM_PROMPT, app
    assert "does not copy a sentence of the narration" in xv.SYSTEM_PROMPT, app
    on = xv._plan_task(600.0, {}, None, comprehension=True)
    assert "Comprehension is on" in on, app
    assert "DEFINITION: term | gloss" in on, app
    assert "exactly one bridge line" in on, app
    off = xv._plan_task(600.0, {}, None, comprehension=False)
    assert "Comprehension is off" in off, app
    assert "do not plan definition slides" in off, app
    assert "DEFINITION:" not in off, app
    # The default plan still asks for the pass.
    assert "Comprehension is on" in xv._plan_task(600.0, {}, None), app
    assert xv.HEYGEN_WPM == 175, app


def check_gloss_and_aside(xv, app: str) -> None:
    from linedrive_azure.speaking_pace import HEYGEN_WPM
    glosses = xv.find_glosses(SPOKEN)
    assert len(glosses) == 1, (app, glosses)
    assert glosses[0]["gloss"] == GLOSS, glosses[0]
    assert glosses[0]["term_label"].lower() == "context window", glosses[0]
    assert glosses[0]["hold"] == xv.gloss_hold_seconds(GLOSS)
    assert glosses[0]["hold"] == round(max(3.0, len(GLOSS.split()) / HEYGEN_WPM * 60.0), 2)
    long = " ".join(["word"] * 12)
    assert xv.gloss_hold_seconds(long) == round(12 / HEYGEN_WPM * 60.0, 2)
    assert xv.gloss_hold_seconds(long) > 3.0
    cues = xv.gloss_cues(SPOKEN)
    assert len(cues) == 1, cues
    assert cues[0]["echo"] is False
    assert cues[0]["text"] == GLOSS
    echo = " ".join(SPOKEN.split())[:xv.ASIDE_ECHO_CHARS]
    assert cues[0]["text"] != echo
    assert "decides the answer" not in cues[0]["text"]
    # A later mention of the same term is not a second gloss.
    assert len(xv.gloss_cues(SPOKEN + " The context window is still that size.")) == 1
    which = "A context window, which is the text the model reads at one time, decides the answer."
    assert xv.find_glosses(which)[0]["gloss"] == GLOSS
    # Product names and ordinary clauses are not glosses.
    assert xv.find_glosses(
        "The ChatGPT window, the chatbot people open for a quick draft, writes the note.") == []
    assert xv.find_glosses(
        "The other day, the team shipped a new model, and then it broke.") == []
    assert xv.bridge_line(
        "Now that we have covered the setup we look at the limit of memory.") == (
            "Now that we have covered the setup")
    assert xv.bridge_line("Chapter one the setup starts here.") == ""
    assert xv.comprehension_on(None, None) is True
    assert xv.comprehension_on(None, False) is False
    assert xv.comprehension_on("off", True) is False
    assert xv.comprehension_on("on", False) is True
    assert xv.comprehension_on(False, True) is False


def check_compile(xv, app: str) -> None:
    comp = compile_raw(xv, RAW)
    html = comp["html"]
    assert comp["comprehension"] is True, app
    assert html.count('data-comprehension="term"') == 1, html
    assert GLOSS in html
    assert "decides the answer" not in html.split('data-comprehension="term"', 1)[1][:400]
    # Chapter 1 has no bridge. Chapter 2 has one, and it stops before the new point.
    assert html.count('data-comprehension="bridge"') == 1, html
    assert "Now that we have covered the setup" in html
    assert "we look at the limit" not in html
    s01 = html.split('id="s01"', 1)[1].split("<section", 1)[0]
    assert "bridge" not in s01, s01
    # The second mention does not get another card.
    s05 = html.split('id="s05"', 1)[1]
    assert 'data-comprehension="term"' not in s05, s05

    off = compile_raw(xv, RAW, comprehension=False)
    assert off["comprehension"] is False
    assert 'data-comprehension=' not in off["html"]
    assert "Now that we have covered" not in off["html"]

    # A slide that already shows the gloss is the definition slide: no second card.
    defined = (
        '<section id="s01" data-at="A context window the" data-kind="slide">'
        '<h1 class="h1">context window</h1>'
        f'<p class="lead">{GLOSS}</p></section>'
    )
    already = compile_raw(xv, defined, "A context window, the text the model reads at one time, decides it.")
    assert 'data-comprehension="term"' not in already["html"], already["html"]
    assert GLOSS in already["html"]

    # An aside that echoes the narration is replaced by the short gloss.
    echo_text = "A context window, the text the model reads at one time, decides the answer a model can give."
    echoed = (
        '<section id="s01" data-at="A context window the" data-kind="slide">'
        f'<div class="lower-third">{echo_text[:xv.ASIDE_ECHO_CHARS]}</div></section>'
    )
    upgraded = compile_raw(xv, echoed, echo_text)
    assert upgraded["html"].count('data-comprehension="term"') == 1, upgraded["html"]
    assert GLOSS in upgraded["html"]
    assert echo_text[:xv.ASIDE_ECHO_CHARS] not in upgraded["html"]

    # Two bridge elements collapse to the first.
    doubled = (
        '<section id="s01" data-at="Chapter one the setup" data-kind="chapter"></section>'
        '<section id="s02" data-at="Chapter two the limit" data-kind="chapter">'
        '<p class="bridge">Now that we have covered the setup</p>'
        '<p class="bridge">Now that we have covered the setup again</p>'
        '</section>'
    )
    one = compile_raw(xv, doubled, "Chapter one the setup starts. Chapter two the limit begins now.")
    body = one["html"].split('id="s02"', 1)[1]
    assert body.count('class="bridge') == 1, body
    assert "setup again" not in body

    # A card baked into the slide is removed when the pass is off.
    baked = (
        '<section id="s01" data-at="Hello there markets" data-kind="slide">'
        '<div class="lower-third term-card" data-comprehension="term">'
        '<span class="h3">context window</span></div></section>'
    )
    stripped = compile_raw(xv, baked, "Hello there markets are moving today.", comprehension=False)
    assert 'data-comprehension=' not in stripped["html"]
    assert "context window" not in stripped["html"]


def check_project(xv, app: str) -> None:
    words, t = words_for(SPOKEN)
    work = Path(tempfile.mkdtemp(prefix="xv-comp-"))
    p = xv.open_project(work / "proj")
    p.write("words.json", json.dumps(words))
    p.data.update(title="Comprehension test", audio_seconds=round(t + 0.5, 3))
    p.add_version(xv.split_sections(RAW), "build", "first")
    on = p.compile()
    assert on["comprehension"] is True, app
    assert on["html"].count('data-comprehension="term"') == 1
    p.data["comprehension"] = False
    p.save()
    off = p.compile()
    assert off["comprehension"] is False
    assert 'data-comprehension="term"' not in off["html"]
    # Turning it back on misses the compile cache and shows the card again.
    p.data["comprehension"] = True
    p.save()
    again = p.compile()
    assert again["html"].count('data-comprehension="term"') == 1


def check_review(app: str) -> None:
    text = (ROOT / app / "linedrive_azure" / "agents" / "script_review_agent_client.py").read_text(encoding="utf-8")
    assert "COMPREHENSION_REVIEW_NOTE" in text, app
    assert "Keep the first definition of a concept" in text, app
    assert "exactly one recap bridge" in text, app
    assert "Do not recommend deleting the first gloss" in text, app
    review = text.split("def review_script(", 1)[1].split("\n    def quick_feedback(", 1)[0]
    suit = text.split("def audience_suitability_check(", 1)[1].split("\n    def production_feasibility_review(", 1)[0]
    shorten = text.split("def shorten_to_target(", 1)[1].split("\n    def quick_feedback(", 1)[0]
    assert "COMPREHENSION_REVIEW_NOTE" in review, app
    assert "COMPREHENSION_REVIEW_NOTE" in suit, app
    # Shorten already uses the shared keep-rules. This pass does not replace them.
    assert "SMART_CUTTING_RULES" in shorten, app
    assert "COMPREHENSION_REVIEW_NOTE" not in shorten, app


def check_ui(app: str) -> None:
    html = (ROOT / app / "templates" / "index.html").read_text(encoding="utf-8")
    assert 'id="xvComprehension"' in html, app
    assert 'value="on" selected>comprehension: on' in html, app
    assert 'id="xvComprehensionWork"' in html, app
    assert "xvComprehensionToggle" in html, app
    assert "comprehension: (document.getElementById('xvComprehension')" in html, app
    assert "s.comprehension" in html, app
    gui = (ROOT / app / "web_gui.py").read_text(encoding="utf-8")
    assert 'comprehension = _xv.comprehension_on(data.get("comprehension"), True)' in gui, app
    assert "film_look=film_look, comprehension=comprehension" in gui, app
    assert '"comprehension": _xv.comprehension_on(None, d.get("comprehension", True))' in gui, app
    assert 'p.data["comprehension"] = _xv.comprehension_on(data.get("comprehension"), True)' in gui, app


def check_copies(local, container) -> None:
    assert local.SYSTEM_PROMPT == container.SYSTEM_PROMPT
    assert local._plan_task(600.0, {"scenes": 1}, None) == container._plan_task(600.0, {"scenes": 1}, None)
    assert local._plan_task(600.0, {}, None, comprehension=False) == container._plan_task(
        600.0, {}, None, comprehension=False)
    assert local.gloss_cues(SPOKEN) == container.gloss_cues(SPOKEN)
    assert local.bridge_line("Now that we have covered the setup we look at the limit.") == container.bridge_line(
        "Now that we have covered the setup we look at the limit.")
    assert local.HEYGEN_WPM == container.HEYGEN_WPM


def main() -> None:
    local = load("explainer_video_comp_v3", APPS[0])
    container = load("explainer_video_comp_container", APPS[1])
    for xv, app in ((local, APPS[0]), (container, APPS[1])):
        check_rules(xv, app)
        check_gloss_and_aside(xv, app)
        check_compile(xv, app)
        check_project(xv, app)
        check_review(app)
        check_ui(app)
    check_copies(local, container)
    print("PASS  comprehension pass shows a first-use gloss and one bridge per later chapter")


if __name__ == "__main__":
    main()
