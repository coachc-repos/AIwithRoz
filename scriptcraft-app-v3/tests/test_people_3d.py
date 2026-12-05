"""A named person in a 3D scene is a person with that person's look (user, 2026-12-04, of a grey office
block labelled "Dario Amodei": "if there is a specific person mentioned that is 3D you need to use a
meshy person and put dario's face or characteristics e.g. glasses and brown hair on that person").

The thing prompts end "no people", so the model named "a lab leader in a dark suit" came back as a
building. Checks: which model names are people (not robots, statues, buildings, a person's desk); a
person's pictures are asked for as a person, by the look alone; a thing's prompts are as they were;
the channel keeps each named person's look and finds them by full or family name; a generic person
whose label names one of them becomes that person's own model, and never a printed thing; the
writer's "Full Name: look" is remembered; a person once made as a thing is made again as a person;
until a person's own model exists a stand-in person shows, never the other model; the writer is told
the rule. No network, no Meshy, no Claude.

    venv314_v2/bin/python3 scriptcraft-app-v3/tests/test_people_3d.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
from pathlib import Path

os.environ["SCRIPTCRAFT_CHANNEL_DIR"] = tempfile.mkdtemp(prefix="people-channel-")
os.environ.setdefault("SCRIPT_ARTIFACTS_BLOB_CONTAINER", "")
os.environ["SCRIPTCRAFT_SETTINGS_FILE"] = str(Path(tempfile.mkdtemp(prefix="people-settings-")) / "settings.json")
ROOT = Path(__file__).resolve().parents[2]
APPS = ("scriptcraft-app-v3", "scriptcraft-app-v3-container")
sys.path.insert(0, str(ROOT / APPS[0]))
import explainer_models3d as m3d  # noqa: E402
import explainer_scenes3d as s3d  # noqa: E402

DARIO = "a man in his forties with short curly dark brown hair and round glasses, in a navy cardigan over a white T-shirt"
LEADER = "a lab leader in a dark suit"


def fake_mesh(name: str, **rec) -> None:
    """A model in the library with a (tiny) mesh file."""
    m3d.library_dir().mkdir(parents=True, exist_ok=True)
    m3d._mesh_path(name).write_text(json.dumps({"prims": [{"n": 1}], "tris": 1, "verts": 3}), encoding="utf-8")
    m3d.save(name, {"name": name, "mesh": m3d.key_of(name), "mesh_span": 1.4, "span": 1.4, **rec})


def check_names() -> None:
    for name in (LEADER, "a researcher in a white lab coat", "a man in a suit at a podium", "an analyst in a blue shirt",
                 f"Dario Amodei: {DARIO}", "a tall, broad-shouldered man in his fifties", "a woman scientist holding a tablet"):
        assert m3d.is_person(name), name
    for name in ("a humanoid robot researcher at a lab bench", "a UN Security Council horseshoe table", "the CEO's desk",
                 "a glass-walled AI lab server aisle with blue lights", "a bronze statue of a soldier", "SpaceX Starship rocket",
                 "a research lab building", "Model weights: a brass padlock", 'a coffee mug with the words "WORLD\'S BEST BOSS"',
                 "a doctor's bag", "a student desk", "a photo of a president", "a trophy for the best teacher"):
        assert not m3d.is_person(name), name
    assert m3d.person_parts(f"Dario Amodei: {DARIO}") == ("Dario Amodei", DARIO)
    assert m3d.person_parts(LEADER) == ("", LEADER)
    # A person is asked for as a person, by the look alone (no name, and never "no people").
    for prompt in (m3d.reference_prompt(f"Dario Amodei: {DARIO}"), m3d.meshy_prompt(f"Dario Amodei: {DARIO}"),
                   m3d.reference_prompt(LEADER), m3d.meshy_prompt(LEADER)):
        assert "no people" not in prompt.lower() and "Dario" not in prompt and "person" in prompt, prompt[:200]
    assert "round glasses" in m3d.reference_prompt(f"Dario Amodei: {DARIO}") and "full-body" in m3d.meshy_prompt(LEADER)
    # A thing is asked for as before.
    assert "no people" in m3d.reference_prompt("a brass balance scale") and "people" in m3d.meshy_prompt("a brass balance scale")
    print("ok    which models are people; a person's pictures are asked for as a person, by the look; a thing's are unchanged")


def check_people_table() -> None:
    assert m3d.people() == {} and m3d.person_text("Dario Amodei") == ""
    assert m3d.save_person("Dario Amodei", DARIO) and not m3d.save_person("Dario Amodei", "a man in a red hat"), "the first look stays"
    assert m3d.save_person("Sam Altman", "a slim man in his late thirties with short tousled light brown hair, in a grey sweater")
    assert not m3d.save_person("Anthropic", "a tall glass office building"), "not a person"
    own = f"Dario Amodei: {DARIO}"
    assert m3d.person_text("Dario Amodei") == own and m3d.person_text("Amodei") == own and m3d.person_text("dario") == own
    assert m3d.person_text("Altman").startswith("Sam Altman: ") and m3d.person_text("Elon Musk") == ""
    m3d.save_person("Sam Amodei", "a woman with long red hair in a green coat")
    assert m3d.person_text("Amodei") == "" and m3d.person_text("Sam") == "", "a name two people share names neither"
    assert m3d.person_text("Dario Amodei") == own
    assert m3d.save_person("Sam Amodei", "a woman with short red hair in a green coat", replace=True)
    print("ok    the channel keeps each named person's look; found by full name, or a family or first name only one has")


def check_specs() -> None:
    own = f"Dario Amodei: {DARIO}"
    spec = s3d.typeset({"objects": [{"key": "a", "kind": "model", "text": LEADER, "label": "Dario Amodei"},
                                    {"key": "b", "kind": "model", "text": LEADER, "label": "Elon Musk"},
                                    {"key": "altman", "kind": "model", "text": LEADER, "label": ""},
                                    {"key": "c", "kind": "model", "text": "a journalist holding a printed report", "label": "Press"},
                                    {"key": "d", "kind": "model", "text": "a printed research report", "label": "Report"}]})
    kinds = {o["key"]: (o["kind"], o["text"]) for o in spec["objects"]}
    assert kinds["a"] == ("model", own), "labelled with a person the channel knows: that person's own model"
    assert kinds["b"] == ("model", LEADER), "nobody the channel knows: the generic person"
    assert kinds["altman"][1].startswith("Sam Altman: "), "no label: its key names the person"
    assert kinds["c"][0] == "model" and kinds["d"][0] == "sheet", ("a person is never typeset as a printed thing", kinds)
    assert s3d.typeset(spec) == spec, "applied twice it changes nothing"
    # The writer's own "Full Name: look" is kept for the channel (and the first look wins everywhere).
    out = s3d.modelize({"objects": [{"key": "m", "kind": "model", "text": "Elon Musk: a tall man with short dark hair in a black T-shirt and blazer"},
                                    {"key": "n", "kind": "model", "text": "Dario Amodei: a man in a red hat"}]})
    assert m3d.person_text("Musk").startswith("Elon Musk: a tall man") and out["objects"][0]["label"] == "Elon Musk"
    assert out["objects"][1]["text"] == own, "the look the channel already has"
    assert "Full Name: how they look" in s3d._EDIT_MODEL_WORLD or any(
        "Full Name: how they look" in str(v) for v in vars(s3d).values() if isinstance(v, str)), "the writer is told the rule"
    print("ok    a generic person labelled with a known name becomes that person; never a printed thing; the writer's own "
          "description is remembered")


def check_made_as_a_person() -> None:
    own = f"Dario Amodei: {DARIO}"
    fake_mesh(LEADER)                       # made before, as a thing (the building)
    fake_mesh("a brass balance scale")
    fake_mesh("a researcher in a white lab coat", person=True)
    asked = []

    def fake_make(name, ctx, key, cancel, prog):
        asked.append(name)
        fake_mesh(name, person=m3d.is_person(name))
        return m3d._record(name)
    keep = (m3d.meshy_make, m3d.meshy_key, m3d.size_models)
    m3d.meshy_make, m3d.meshy_key = fake_make, (lambda: "k")
    m3d.size_models = lambda client, names, cancel=None: {}
    try:
        specs = [{"objects": [{"kind": "model", "text": LEADER}, {"kind": "model", "text": own},
                              {"kind": "model", "text": "a brass balance scale"},
                              {"kind": "model", "text": "a researcher in a white lab coat"}]}]
        m3d.ensure_models(object(), specs)
    finally:
        m3d.meshy_make, m3d.meshy_key, m3d.size_models = keep
    assert sorted(asked) == sorted([LEADER, own]), ("a person made as a thing is made again; one made as a person, and a thing, are not", asked)
    assert m3d._record(own).get("person") and m3d._record(LEADER).get("person")
    print("ok    a person once made as a thing is made again as a person; a person made as a person and a thing are left alone")


def check_standin() -> None:
    who = "Sam Altman: a slim man in his late thirties with short tousled light brown hair, in a grey sweater"
    assert m3d.person_standin(who) is None, "no watchers in the library: no stand-in"
    for name, _look in m3d.AUDIENCE:
        fake_mesh(name)
    a, b = m3d.person_standin(who), m3d.person_standin(who)
    grown = {x["mesh"] for x in m3d.audience() if x["span"] >= 1.5}
    assert a == b and a["mesh"] in grown and a["standin"], ("the same grown-up watcher for the same name", a)
    men = {m3d.key_of(n) for n, look in m3d.AUDIENCE if " man " in f" {look.lower()} "}
    women = {m3d.key_of(n) for n, look in m3d.AUDIENCE if " woman " in f" {look.lower()} "}
    assert a["mesh"] in men and m3d.person_standin("Ada Lovelace: a woman with dark hair in a long dress")["mesh"] in women, \
        "a man stands in for a man, a woman for a woman"
    fake_mesh("an office block")
    rec = {"mesh": m3d.key_of("an office block")}                 # (what a thing prompt once made for a person's name)
    assert not m3d.person_ok(rec) and m3d.person_ok({**rec, "person": True})
    got = m3d.models_for([{"kind": "model", "text": "a researcher in a white lab coat"}, {"kind": "model", "text": "a brass balance scale"}])
    assert got[m3d.key_of("a researcher in a white lab coat")].get("person") and "person" not in got[m3d.key_of("a brass balance scale")]
    for app in APPS:
        src = (ROOT / app / "explainer_scenes3d.py").read_text(encoding="utf-8")
        assert "rec = _m3d().person_standin(o.get(\"text\") or \"\") or (None if rec and rec.get(\"mesh\") else rec)" in src, app
    for name in ("explainer_models3d.py", "explainer_scenes3d.py"):
        assert (ROOT / APPS[0] / name).read_bytes() == (ROOT / APPS[1] / name).read_bytes(), name
    print("ok    until a person's own model is made a grown-up watcher stands in (the same one each time), never another model")


if __name__ == "__main__":
    check_names()
    check_people_table()
    check_specs()
    check_made_as_a_person()
    check_standin()
    print("PASS  a named person in 3D is a person with their look")
