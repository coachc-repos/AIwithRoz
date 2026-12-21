"""Cartoon people for the Cartoon scene style.

The user, 2026-12-16: "I want another scene style called cartoon that we will use symbolize
people as cartoons to get the point across. That will be the fourth style I can flip on for each
scene." Then, of the first version (frozen drawings on cream paper): "cartoon style is terrible -
the characters don't move and the color scheme breaks from the colors we are using", and "each
scene style still need to tie into each other thematically -- the color pallette needs to be
consistent and not so jarring when I use different styles in one video - this is critical".

So a cartoon scene is drawn in the deck's own colours: the navy sky and ground of a 2D scene, the
deck's light ink for every outline, gold for what matters, and clothes from the deck's accent set.
Nothing in it uses a colour the slides and 2D scenes do not.

The people are jointed figures, not pictures. A scene places
    <svg data-toon="woman" data-pose="wave" data-mood="happy" x= y= width= height=/>
and the page (runtime.js toonMount / toonMotion) builds the figure and moves it by the clock:
arms wave, point, shrug, pump and type; legs walk; the head tilts; the eyes look about and blink;
the mouth moves while that person speaks (data-say-at); data-enter walks them in from a side.
This file is the kit's table: who, the poses, the moods and the colours.
"""

import json
import re
from typing import Optional

W, H = 240, 400
WHO = ("woman", "man", "girl", "boy")
POSES = ("stand", "wave", "point", "think", "cheer", "slump", "shrug", "phone", "sit", "walk", "talk")
MOODS = ("happy", "neutral", "sad", "angry", "surprised", "thinking")
ENTERS = ("left", "right")
SKINS = {"light": "#f3cfa9", "tan": "#deaa7c", "brown": "#b07a4e", "dark": "#7c4d2e"}
HAIRS = {"black": "#1c2030", "brown": "#5b3a26", "blonde": "#e8bd58", "red": "#b9532c", "grey": "#b8c0cf"}
# The deck's accents (design.css :root and the bot colours): what a person wears when no colour is given.
SHIRTS = ("#f5b83d", "#a78bfa", "#5dbea3", "#f05252", "#4c8dff", "#6bcb77", "#f08fc0")
INK = "#f2f4f8"            # the deck's text colour: every outline
LEGS = "#5a6c9a"
SAY_SECONDS = 2.8          # how long a mouth moves from its data-say-at words

# 🎭 The places a cartoon scene can be set in (user, 2026-12-17: "it isn't as rich ... with backgrounds and
# depth"). runtime.js TS_SETS draws each one in layers, in the deck's colours, and moves the camera.
SETS = ("home", "kitchen", "office", "classroom", "street", "park", "stage", "servers")
SET_NOTES = {
    "home": "a living room at night: a window on the city, a sofa, shelves, a floor lamp",
    "kitchen": "a kitchen: counter, cabinets, a fridge, hanging lamps",
    "office": "an office: a wall of windows on the skyline, desks with monitors",
    "classroom": "a classroom: a board, desks, a clock, shelves",
    "street": "a city street at dusk: shop fronts, street lamps, a bench",
    "park": "a park at night: trees, hills, a path, a bench",
    "stage": "a keynote stage: curtains, a big screen, spotlights, an audience in front",
    "servers": "a data center: rows of server racks with blinking lights, a console desk",
}
_SET_WORDS = (
    ("servers", ("data center", "datacenter", "server", "gpu", "chip", "compute", "cluster", "training run", "cloud")),
    ("stage", ("keynote", "stage", "conference", "announce", "launch event", "audience", "investor day", "presentation")),
    ("classroom", ("school", "class", "teacher", "student", "homework", "lesson", "homeschool", "curriculum", "tutor")),
    ("kitchen", ("kitchen", "dinner", "breakfast", "cook", "fridge", "recipe")),
    ("home", ("home", "family", "mom", "dad", "grandma", "grandpa", "parent", "kid", "couch", "living room", "christmas", "holiday")),
    ("street", ("street", "city", "shop", "store", "customer", "commute", "taxi", "downtown")),
    ("park", ("park", "outside", "walk", "weekend", "garden")),
    ("office", ("office", "company", "team", "boss", "employee", "startup", "meeting", "work", "job", "engineer", "founder")),
)


def pick_set(text: str) -> str:
    """The place for a cartoon scene that names none: the first place its words point to, else an office."""
    low = " " + re.sub(r"[^a-z0-9]+", " ", (text or "").lower()) + " "
    for name, words in _SET_WORDS:
        if any(f" {w} " in low or f" {w}s " in low for w in words):
            return name
    return "office"


# 🎭 A whole video as a cartoon (user, 2026-12-17: "when creating a video explainer for the first time I want to be
# able to the entire video in a cartoon style this includes dialog from the script"). The slides are written in
# parallel, so the cast is fixed HERE, from the script, before any of them is written: every writer gets the same
# people with the same look.
_CAST_LOOKS = (("woman", "#a78bfa", "light", "brown"), ("man", "#4c8dff", "tan", "black"), ("girl", "#f5b83d", "light", "brown"),
               ("man", "#5dbea3", "brown", "grey"), ("woman", "#f08fc0", "dark", "black"), ("boy", "#6bcb77", "tan", "blonde"))
_WHO_WORDS = (("girl", ("girl", "daughter", "niece", "granddaughter")), ("boy", ("boy", "son", "kid", "nephew", "grandson", "child")),
              ("woman", ("woman", "mom", "mother", "grandma", "grandmother", "aunt", "wife", "sister", "she", "lady")),
              ("man", ("man", "dad", "father", "grandpa", "grandfather", "uncle", "husband", "brother", "he", "guy")))
CAST_LINE_RE = re.compile(r"^\s*\[CAST\s*:\s*(.+?)\]\s*$", re.I | re.M)


def _who_of(text: str, fallback: str) -> str:
    low = set(re.findall(r"[a-z]+", (text or "").lower()))
    for who, words in _WHO_WORDS:
        if low & set(words):
            return who
    return fallback


def cast(script: str) -> list:
    """The video's people: the host first (the narrator's stand-in, never drawn as a real person), then the
    script's own cast from its [CAST: Name (woman), Name (boy)] line, at most five. No line: two stock roles."""
    out = [{"name": "the host", "role": "the narrator: guides the viewer, talks and points", "toon": "woman",
            "shirt": "#f05252", "skin": "light", "hair": "black"}]
    m = CAST_LINE_RE.search(script or "")
    names = [x.strip() for x in re.split(r"[,;]", m.group(1)) if x.strip()][:5] if m else []
    if not names:
        names = ["the learner (man): asks what the viewer would ask", "the kid (girl): curious, quick to try things"]
    for k, raw in enumerate(names):
        name = re.sub(r"\s*[(:].*$", "", raw).strip()[:30] or f"person {k + 1}"
        toon, shirt, skin, hair = _CAST_LOOKS[k % len(_CAST_LOOKS)]
        toon = _who_of(raw, toon)
        if toon in ("girl", "boy") and hair == "grey":
            hair = "brown"
        note = re.sub(r"^[^(:]*[(:]\s*", "", raw).rstrip(") ").strip() if re.search(r"[(:]", raw) else ""
        out.append({"name": name, "role": note[:80], "toon": toon, "shirt": shirt, "skin": skin, "hair": hair})
    return out


# 🧑 Real people (user, 2026-12-19: "for cartoon drawings - try to make the cartoon character look like the person we
# are speaking about e.g. elon musk should look something like him on the first scene of the weekly script"). The
# cast was roles only (host, learner, kid) and the shot writer was told never to name a real person, so a sentence
# about Elon Musk showed three strangers. A real, named person the script is about is a cast member too, drawn as a
# caricature a viewer knows at once. Their look comes from here (the people the channel talks about most), from the
# channel's own people file (the looks the 3D scenes use), or from the shot writer (data-real on a shot).
# A real person never gets made-up words: their bubble holds only what the narration quotes from them, and they are
# left out of the character voices.
REAL_LOOKS = {
    "Elon Musk": ("man", "a tall, broad-shouldered man with short dark brown hair brushed up and to one side, a wide "
                         "square jaw, small eyes and a half smile, in a black T-shirt under a black bomber jacket"),
    "Sam Altman": ("man", "a slim man with short tousled light brown hair, large wide-set eyes and a boyish face, in a "
                          "plain grey crew-neck sweater"),
    "Dario Amodei": ("man", "a man with thick curly dark brown hair and round dark-rimmed glasses, a wide smile, in a "
                            "dark blazer over an open-collar blue shirt"),
    "Jensen Huang": ("man", "a man with swept-back silver grey hair and thin rectangular glasses, in a black leather "
                            "biker jacket over a black T-shirt"),
    "Mark Zuckerberg": ("man", "a man with short curly light brown hair and a pale round face, in a loose dark T-shirt "
                               "with a thin gold chain"),
    "Satya Nadella": ("man", "a slim man with a shaved head, brown skin and thin dark-rimmed glasses, in a dark blazer "
                             "over a dark crew-neck shirt"),
    "Sundar Pichai": ("man", "a slim man with short black hair, brown skin, a short black and grey beard and "
                             "rectangular glasses, in a dark zip sweater"),
    "Demis Hassabis": ("man", "a slim man with short dark hair going grey, thin-rimmed glasses and a narrow face, in a "
                              "dark blazer over a dark shirt"),
    "Tim Cook": ("man", "a lean man with short silver grey hair and thin rimless glasses, in a dark zip sweater"),
    "Bill Gates": ("man", "an older man with side-parted grey hair and rimmed glasses, in a blue crew-neck sweater "
                          "over a collared shirt"),
}
REAL_ROLE = "a real person the script is about: drawn as a cartoon likeness"
REAL_MAX = 4
_REAL_ATTR_RE = re.compile(r'data-real\s*=\s*"([^"]{3,400})"', re.I)
_REAL_NAME_RE = re.compile(r"^[A-Z][\w.'\u2019-]*(?: [A-Za-z][\w.'\u2019-]*){1,3}$")
_REAL_SHIRTS = ("#4c8dff", "#5dbea3", "#6bcb77", "#a78bfa")


def _words(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip() + " "


def _channel_looks() -> dict:
    """{full name: look} of the people the channel keeps a look for (the 3D scenes' people file). {} when none."""
    try:
        import explainer_models3d as _m3d
        return {v["name"]: v["look"] for v in _m3d.people().values()}
    except Exception:  # noqa: BLE001 - no channel folder, no file
        return {}


def real_person(name: str, look: str = "", toon: str = "", k: int = 0) -> dict:
    """A real, named person as a cast member."""
    name = " ".join(str(name or "").split())[:40]
    known = REAL_LOOKS.get(name)
    look = " ".join(str(look or "").split())[:240] or (known[1] if known else "")
    toon = toon if toon in WHO else (known[0] if known else _who_of(look, "man"))
    low = look.lower()
    hm = re.search(r"\b(blonde|red|black|brown|grey|gray|silver|white)\b[^,]{0,24}\bhair\b", low)
    hair = {"gray": "grey", "silver": "grey", "white": "grey"}.get(hm.group(1), hm.group(1)) if hm else ("grey" if re.search(r"\b(bald|shaved)\b", low) else "brown")
    skin = "dark" if "dark skin" in low else "brown" if "brown skin" in low else "tan" if "tan skin" in low else "light"
    first, last = name.split()[0], name.split()[-1]
    return {"name": name, "role": REAL_ROLE, "toon": toon, "shirt": _REAL_SHIRTS[k % len(_REAL_SHIRTS)], "skin": skin,
            "hair": hair, "look": look, "real": True, "aka": sorted({first, last} - {name})}


# ⭐ The star: a video that is ABOUT one real person (its title names them: "Elon on AI This Week: ...") shows that
# person in every drawn shot with people in it (user, 2026-12-20, of a drawn scene with the host, a learner and a
# kid in a studio: "the cartoon scene style change is STILL not always showing Elon in the scene"). The sentence
# need not name them: the whole video is their week.
STAR_RULE = ("  THE STAR of this video is {name}: the whole video is about them. {name} is in EVERY drawn shot that has "
             "a person in it, as the one the picture is about (reading or writing a post on a phone, at a desk, on a "
             "stage, beside the thing the sentence names), also when the sentence does not say their name. The host, "
             "the learner and the kid are at most the people who watch: never a shot of them without {name}.\n")


def star_of(title: str) -> str:
    """The real person a video is about: the one its title names (full name, or a first or family name only one
    known person has). "" when the title names none."""
    text = _words(title)
    looks = dict(_channel_looks())
    looks.update({n: v[1] for n, v in REAL_LOOKS.items()})
    names = list(looks)
    for name in names:
        parts = name.lower().split()
        alone = [w for w in (parts[0], parts[-1]) if sum(w in n.lower().split() for n in names) == 1 and len(w) > 3]
        if _words(name) in text or any(f" {w} " in text for w in alone):
            return name
    return ""


def real_people(script: str, html: str = "", have: Optional[list] = None) -> list:
    """The real, named people a video shows, as cast members: the ones a shot names with data-real (the writer's
    words on how they look), then the people with a known look that the script or a shot names (by full name, or by
    a first or family name only one of them has). People in `have` (the cast so far, by name) are left out."""
    taken = {str(c.get("name") or "").strip().lower() for c in (have or [])}
    out, seen = [], set(taken)

    def add(name, look=""):
        key = name.strip().lower()
        if key and key not in seen and len(out) < REAL_MAX:
            seen.add(key)
            out.append(real_person(name, look, k=len(out)))

    looks = dict(_channel_looks())
    looks.update({n: v[1] for n, v in REAL_LOOKS.items()})
    for raw in _REAL_ATTR_RE.findall(html or ""):
        name, _, look = raw.replace("&#39;", "'").replace("&amp;", "&").partition(":")
        name = " ".join(name.split())
        if _REAL_NAME_RE.match(name):
            add(name, look if not REAL_LOOKS.get(name) else "")
    text = _words(script) + _words(" ".join(re.findall(r'data-(?:who|draw)\s*=\s*"([^"]*)"', html or "")))
    names = list(looks)
    for name in names:
        parts = name.lower().split()
        alone = [w for w in (parts[0], parts[-1]) if sum(w in n.lower().split() for n in names) == 1 and len(w) > 3]
        if _words(name) in text or any(f" {w} " in text for w in alone):
            add(name, looks[name] if not REAL_LOOKS.get(name) else "")
    return out


def real_block(cast: Optional[list]) -> str:
    """What a shot writer is told about the cast of a drawn cartoon: every name it can use, and the real people."""
    cast = [c for c in (cast or []) if isinstance(c, dict) and str(c.get("name") or "").strip()]
    if not cast:
        return ""
    rows = "\n".join(f'  - {c["name"]}' + (" (REAL PERSON: the illustrator draws a likeness of them)" if c.get("real") else "")
                     for c in cast)
    star = next((c["name"] for c in cast if c.get("star")), "")
    return ("- THE CAST of the drawn cartoon scenes (the names for data-who and data-draw; the illustrator has each "
            "one's look, so never describe their hair, face or clothes):\n" + rows + "\n"
            + ("  A REAL PERSON is in the shot whenever its sentence says what they did, said, posted, built or "
               "decided: put them in the picture doing it (in a wide shot with the others, or alone in a close-up), "
               "by their full name.\n" if any(c.get("real") for c in cast) else "")
            + (STAR_RULE.format(name=star) if star else ""))


# 🎭 Cartoon switched on for a video that is open already (user, 2026-12-17: "make the cartoon style the default for
# all scenes for the current script"): the people its cartoon scenes show already ARE the cast, so a scene drawn
# before and the scenes drawn after show the same people. A name comes from the name plate under a person.
_TOON_TAG_RE = re.compile(r"<svg\b[^>]*\bdata-toon\s*=[^>]*>", re.I)
_SIGN_RE = re.compile(r'class="toon-sign[^"]*"\s+style="[^"]*?left:\s*(-?[\d.]+)px[^"]*"[^>]*>([^<]{1,40})<', re.I)
_SECTION_RE = re.compile(r"<section\b.*?</section>", re.I | re.S)
DRAWN_ROLE = "drawn in this video already: the person of the script they play keeps this look"


# 🧑‍🎨 The cartoon styles by name (user, 2026-12-18: "we need to name the cartoon styles as we will use many in the
# future"). `look`: the value of the Look menus; `scene`: the value of the Scene type menus.
STYLES = (
    {"id": "puppet", "name": "Puppet Stage", "look": "cartoon", "scene": "flat-cartoon", "drawn": False,
     "about": "jointed people the app moves (thicker arms), in the app's own layered places"},
    {"id": "ink", "name": "Stick & Ink", "look": "cartoon-drawn", "scene": "flat-drawn", "drawn": True,
     "about": "a new hand-drawn picture for every sentence: bean people with stick arms, any place, shots that can be animated"},
)


# A person keeps their side from one cartoon scene to the next (user, 2026-12-18: "when there are two scenes with
# basically the same setup they are different when back to back ... sitting on different sides of the tables").
# The scenes are written one by one, so the same two people can come back mirrored. No Claude call: the tags of a
# scene are moved so each person is on the side they had in the scene before, in the same place.
_STAGE_DIV_RE = re.compile(r'<div\b[^>]*\bclass="toon-(?:bubble|sign)[^"]*"[^>]*>', re.I)


def _stage_people(inner: str) -> dict:
    groups: dict = {}
    for m in _TOON_TAG_RE.finditer(inner or ""):
        a = {k.lower(): v for k, v in re.findall(r'([\w-]+)\s*=\s*"([^"]*)"', m.group(0))}
        if a.get("data-depth", "").strip().lower() == "back":
            continue
        try:
            x, w = float(a.get("x", "")), float(a.get("width", ""))
        except ValueError:
            continue
        sig = (a.get("data-toon", "").strip().lower(), a.get("data-shirt", "").strip().lower(),
               a.get("data-skin", "").strip().lower(), a.get("data-hair", "").strip().lower())
        g = groups.setdefault(sig, {"sig": sig, "tags": [], "x": x, "w": w, "flip": a.get("data-flip", "").strip() == "1"})
        g["tags"].append(m)
    for g in groups.values():
        g["cx"] = g["x"] + g["w"] / 2
    return groups


def stage_of(inner: str) -> dict:
    """{person look: the middle of where they stand} of a cartoon scene's main people."""
    return {sig: g["cx"] for sig, g in _stage_people(inner).items()}


def _set_attr(tag: str, name: str, value: Optional[str]) -> str:
    tag = re.sub(r'\s+' + re.escape(name) + r'\s*=\s*"[^"]*"', "", tag)
    if value is None:
        return tag
    end = "/>" if tag.rstrip().endswith("/>") else ">"
    return tag.rstrip()[: -len(end)].rstrip() + f' {name}="{value}"' + end


def keep_sides(inner: str, before: Optional[dict]) -> str:
    """`inner` with its people on the sides they had in `before` (stage_of the scene before, in the same place)."""
    groups = _stage_people(inner)
    shared = [sig for sig in groups if sig in (before or {})]
    if not shared or len(groups) < 2:
        return inner
    if len(shared) >= 2:
        want = sorted(shared, key=lambda g: before[g])
        have = sorted(shared, key=lambda g: groups[g]["cx"])
    else:                               # one person both scenes show: they keep their half of the frame
        me = shared[0]
        if len(groups) != 2:
            return inner
        other = next(g for g in groups if g != me)
        have = sorted([me, other], key=lambda g: groups[g]["cx"])
        want = [me, other] if before[me] < 960 else [other, me]
    if want == have:
        return inner
    slots = [{k: groups[g][k] for k in ("x", "w", "cx", "flip")} for g in have]
    edits, moved = [], {}
    for sig, slot in zip(want, slots):
        g = groups[sig]
        dx = slot["cx"] - g["cx"]
        if abs(dx) < 1:
            continue
        moved[sig] = dx
        for m in g["tags"]:
            a = dict(re.findall(r'([\w-]+)\s*=\s*"([^"]*)"', m.group(0)))
            tag = _set_attr(m.group(0), "x", f"{float(a.get('x') or 0) + dx:g}")
            tag = _set_attr(tag, "data-flip", "1" if slot["flip"] else None)
            if a.get("data-enter") in ("left", "right"):       # (they walk in from the side they now stand on)
                tag = _set_attr(tag, "data-enter", "left" if slot["cx"] < 960 else "right")
            edits.append((m.start(), m.end(), tag))
    # A bubble or a name plate goes with the person it is nearest to.
    for m in _STAGE_DIV_RE.finditer(inner):
        lm = re.search(r"\bleft\s*:\s*(-?[\d.]+)px", m.group(0))
        if not lm:
            continue
        left = float(lm.group(1))
        near = min(groups.values(), key=lambda g: abs(left + 170 - g["cx"]))
        dx = moved.get(near["sig"])
        if dx:
            new = max(20.0, min(1380.0, left + dx))
            edits.append((m.start(), m.end(), m.group(0)[:lm.start(1)] + f"{new:g}" + m.group(0)[lm.end(1):]))
    for a, b, text in sorted(edits, reverse=True):
        inner = inner[:a] + text + inner[b:]
    return inner


def people_in(html: str) -> list:
    """The main people a version's cartoon scenes show, each look once, in the order they come in (far-back extras
    left out). At most six."""
    out, seen = [], {}
    for sec in _SECTION_RE.findall(html or "") or [html or ""]:
        signs = [(float(x), " ".join(t.split())) for x, t in _SIGN_RE.findall(sec)]
        for tag in _TOON_TAG_RE.findall(sec):
            a = {k.lower(): v for k, v in re.findall(r'([\w-]+)\s*=\s*"([^"]*)"', tag)}
            toon = a.get("data-toon", "").strip().lower()
            if toon not in WHO or a.get("data-depth", "").strip().lower() == "back":
                continue
            look = (toon, a.get("data-shirt", "").strip().lower(), a.get("data-skin", "").strip().lower(),
                    a.get("data-hair", "").strip().lower())
            if not (look[1] and look[2] in SKINS and look[3] in HAIRS):
                continue
            name = ""
            try:
                x, w = float(a.get("x", "")), float(a.get("width", ""))
                near = [t for sx, t in signs if x - 40 <= sx <= x + w and t]
                name = near[0].title() if len(near) == 1 else ""
            except ValueError:
                pass
            if look in seen:
                if name and not seen[look]["named"]:
                    seen[look].update(name=name, named=True)
                continue
            seen[look] = {"name": name or f"the {toon} with {look[3]} hair", "named": bool(name), "role": DRAWN_ROLE,
                          "toon": toon, "shirt": look[1], "skin": look[2], "hair": look[3]}
            out.append(seen[look])
    return [{k: v for k, v in c.items() if k != "named"} for c in out[:6]]


# 🖍️ Drawn cartoon (user, 2026-12-17: "work until the fidelity is the same as the video I had you reference ... add
# it as a style I would like to start with for the whole video or only parts"): the scene is a SHOT LIST; a picture
# model draws each shot (explainer_toondraw), the app letters the words on top.
DRAWN_RULE = (
    "DRAWN CARTOON SCENE (when the task asks for a drawn cartoon scene, or the whole video is a drawn cartoon): a "
    "section with data-kind=\"scene\" data-style=\"cartoon\" whose body is ONLY a list of shots, like the storyboard of "
    "a hand-drawn explainer. An illustrator draws every shot as a new, bespoke ink drawing with simple bean-and-stick "
    "people, and the app cuts from shot to shot on the spoken words. You do not draw anything: no svg, no data-toon "
    "people, no data-set, no icons, no cards. Each shot is "
    "<div class=\"toon-shot\" data-shot=\"wide\" data-at=\"the first words it shows on\" data-who=\"Mom, the narrator\" "
    "data-place=\"mom's living room\" data-draw=\"what the drawing shows\"></div>.\n"
    "  - ONE SHOT A SENTENCE: a new shot at the start of every spoken sentence (and at a long sentence's turn), so the "
    "picture changes every 3 to 6 seconds and never stays longer than 8. The first shot has data-at=\"start\". Every "
    "data-at is the sentence's own first 3 to 6 words, copied exactly.\n"
    "  - data-shot is the framing. Vary it like a film: never three of the same in a row. wide: the whole place with "
    "the people in it (the first shot of a new place is wide). close: one person's head and shoulders, for a feeling "
    "or a line they say. insert: one thing filling the frame (a phone in a hand, a letter, a pie, a dial, a pile of "
    "mail, a map). card: no drawing, a dark card the app letters with the tag's own text, at most 9 of the "
    "narration's words, for a short turn or a punch line (<div class=\"toon-shot\" data-shot=\"card\" data-at=\"...\">"
    "Well, it basically is</div>); at most one card in five shots.\n"
    "  - data-draw is the brief the illustrator gets, 25 to 60 words, in plain present-tense English. Say the place "
    "and its light, 4 to 8 specific props that make it THIS place, who is there by their cast name, what each one "
    "does and feels, and where the camera is. Show what the sentence is ABOUT, literally or as a picture of its "
    "idea (the sentence says the phone guesses the next word: an insert of a phone on the table with three blank "
    "suggestion chips glowing above its keyboard). Any place and any thing can be drawn: a kitchen, a post office "
    "sorting room, the inside of a phone, a 1950s lab, a mountain of letters. The illustrator sees ONLY this text and "
    "the cast: never write \"same as before\", never ask for a logo or a badge, and repeat the "
    "place's look in every shot of it (the same room: the same props, wall and light in each data-draw). The "
    "illustrator cannot letter: never ask for words, numbers or writing in the drawing (a screen shows blank lines "
    "or shapes; a sign is blank).\n"
    "  - A REAL, NAMED PERSON the sentence is about (the person the video covers, a founder, a leader) is SHOWN, as a "
    "cartoon likeness: when the sentence says what they did, said, posted, built or decided, they are in its "
    "picture doing it. Put their full name in data-who and write it in data-draw (\"Elon Musk stands at the left "
    "of the desk, thumbs on his phone\"); the illustrator draws them so a viewer knows them at once, so never "
    "describe their face. When they are not listed in THE CAST, add data-real=\"Full Name: 10 to 25 words on how "
    "the public knows them by sight: build, hair, glasses or beard, the clothes they are known for\" to the first "
    "shot they are in. Draw them fairly, as the narration tells it: no mocking picture. A real person's "
    "toon-bubble holds ONLY words the narration quotes from them, never a line you make up.\n"
    "  - A REAL PRODUCT the sentence is about (a Tesla Cybercab, a Tesla Model Y, a Cybertruck, an Optimus robot, a "
    "Starship rocket) is named by its real name in data-draw, never \"a white electric car\": the illustrator "
    "draws the real design. A Tesla in the story is always named by its model.\n"
    "  - A CAR KEEPS ITS DOORS CLOSED, in data-draw and in data-act (the user, 2026-12-21: \"can we just keep the "
    "doors closed and have the car drive away?\"). Never write an open door, a door that opens, lifts or closes, or "
    "a person getting into or out of a car: the illustrator cannot draw a robotaxi's doors right. A rider is already "
    "seated inside, or waits on the sidewalk. What a car DOES is drive: it pulls away from the curb, drives past, "
    "stops at the curb. An everyday car (a family sedan, a minivan) is described as a plain boxy car, never as "
    "sleek or futuristic.\n"
    "  - A POST ON X (a tweet) or any social media post is drawn as a POST CARD, so a viewer reads it as a post at "
    "once: a white rounded rectangle with a small round profile picture at its top left, two short grey bars beside "
    "it for the name, three or four blank grey bars for its words, and a row of four small outline icons along its "
    "bottom (a speech bubble, two looping arrows, a heart, a small bar chart). Write that out in data-draw each "
    "time. Many posts are many such cards: a feed scrolling on a phone or a big screen, cards flying out of a "
    "phone, a wall or a tall stack of cards. Never paper slips, sheets, letters, envelopes or sticky notes for "
    "posts. When the person who posted is real, their likeness is the small round profile picture, or they hold "
    "the phone the cards fly from.\n"
    "  - data-place is the short name of the place the shot is in, 2 to 4 plain lower-case words (mom's living room, "
    "post office sorting room): the SAME words for every shot in that place, so the illustrator keeps the room the "
    "same. An insert on a table in that room has the room's data-place.\n"
    "  - data-who names the cast members in the shot, by the names in THE CAST, comma separated (empty for none). The "
    "cast is drawn the same in every shot; anyone else (a clerk, a crowd) is described in data-draw and is new each "
    "time, so keep them small or seen once.\n"
    "  - WORDS are the app's lettering, placed INSIDE a shot's div, and only where the narration says them: a line "
    "someone says is <div class=\"toon-bubble\" style=\"left:..px; top:..px\" data-anim=\"pop\" data-at=\"its first "
    "words\">3 to 9 of the line's words</div> (class \"toon-bubble right\" puts the tail on the right, \"think\" is a "
    "thought); a number, a name, a place and year or a label is <div class=\"toon-cap\" style=\"left:..px; top:..px\" "
    "data-anim=\"pop\" data-at=\"its words\">30 tons</div> (\"toon-cap small\" for a place and year in a top corner, "
    "\"toon-cap gold\" for the one number that matters). A cap is at most 4 words, never a sentence or a definition "
    "(the narration says those). At most one bubble and one cap a shot. You cannot see the drawing, and faces are "
    "in the middle of it: a bubble sits in the top band (top 60 to 220 px) and a cap in a top corner (top 60 to 160 "
    "px) or along the bottom edge (top 900 to 960 px), never between. Make room for them in data-draw by saying where the people are (\"Mom is in "
    "the right half of the frame, her head below the top quarter\"), never by asking for an empty block or band. "
    "The frame is 1920 by 1080.\n"
    "  - data-move (optional) is the slow camera move of a shot: push, pull, left, right, up, down or still. Leave it "
    "out and the app varies it.\n"
    "  - data-act (on every drawn shot, not on a card) says what MOVES when the shot is animated, 8 to 25 words in "
    "plain present-tense English: one or two clear motions that fit the sentence. Who talks (\"Mom talks, her mouth "
    "moves, and she lifts her phone\"), who walks where (\"the narrator walks in from the left and sits down\"), a "
    "gesture, a look, what a thing does (\"steam rises from the cup\", \"letters slide down the chute\", \"the "
    "phone screen lights up\"). The person whose line is in the shot's bubble is the one who talks. Nobody new "
    "comes in who is not in data-draw, and nothing is lettered.\n"
    "  - CONTINUITY: shots in the same data-place are the same room at the same moment. Every person keeps their "
    "side and their seat from shot to shot and from scene to scene (Mom on the left of the table stays on the left "
    "until the narration moves her), the props stay where they are, and the light and time of day stay the same. "
    "Say each person's side in every data-draw of the place (\"Mom sits on the left side of the table\"). When THE "
    "PLACES are listed for this video, use those names and that staging.\n")


def places_block(places: Optional[list]) -> str:
    """THE PLACES of a drawn cartoon video, as every scene writer is told: one name and one staging a place."""
    rows = [f'  - data-place="{p["name"]}": {p["look"]}' for p in (places or [])
            if isinstance(p, dict) and str(p.get("name") or "").strip() and str(p.get("look") or "").strip()]
    if not rows:
        return ""
    return ("- THE PLACES. These are the video's places. A shot in one of them has exactly its data-place name, and its "
            "data-draw keeps this staging: the same room, each person on the same side and in the same seat, the "
            "same props and the same light, in every shot and every scene. A place the story needs that is not "
            "listed gets a new name:\n" + "\n".join(rows) + "\n")


def whole_video_rule(script: str, people: Optional[list] = None, drawn: bool = False, places: Optional[list] = None,
                     real: Optional[list] = None) -> str:
    """What every slide writer is told when the whole video is a cartoon. `people`: the video's own cast (the people
    its scenes show already), used in place of the cast read from the script."""
    people = [c for c in (people or []) if isinstance(c, dict) and c.get("toon") in WHO]
    rows = "\n".join(
        f'  - {c["name"]}{(" (" + c["role"] + ")") if c.get("role") else ""}: data-toon="{c["toon"]}" data-shirt="{c["shirt"]}" '
        f'data-skin="{c["skin"]}" data-hair="{c["hair"]}"' for c in (people or cast(script)))
    for c in (real or []) if drawn else []:        # 🧑 the real people the script is about: drawn as likenesses
        rows += (f'\n  - {c["name"]} (REAL PERSON: the illustrator draws a likeness of them. In the shot whenever its '
                 "sentence says what they did, said, posted, built or decided, by their full name)")
        if c.get("star"):
            rows += "\n" + STAR_RULE.format(name=c["name"]).rstrip("\n")
    if people:
        rows += ("\n  (A person of the script who is not in this list gets one look of their own, from the CARTOON SCENE "
                 "rule's choices and unlike the looks above, the same in every scene.)")
    if drawn:
        return (
            "\nTHIS WHOLE VIDEO IS A DRAWN CARTOON (the creator chose it for this video. It wins over the usual mix of "
            "slides and scenes, over the CARTOON SCENE rule's app-drawn people and places, and over 3D)\n"
            "- Every section is a drawn cartoon scene: a shot list, written by the DRAWN CARTOON SCENE rule. No plain "
            "slide, no 2D glass scene, no chapter card, no hook card, no data-toon people, no data-set, and no data-host "
            "unless the task says the user placed the presenter there. Two things keep their own kind: a demo "
            "(data-kind=\"demo\") and the word-for-word quote of a real, named person (the quote slide). When a task "
            "asks for another kind for one slide, that pick wins for that slide. A post or tweet with a real "
            "screenshot is not a demo-only scene: the post card is the picture, and a corner stays clear for a "
            "small simulated-demo inset.\n"
            "- THE CAST. These are the video's people. Name them in data-who and in data-draw by exactly these names; "
            "the illustrator draws each one the same in every shot from these looks, so never describe their hair, "
            "colours or clothes again:\n" + rows + "\n"
            + places_block(places) +
            "- DIALOG. When the script gives someone a line (the narration quotes what a person says, or the script "
            "writes Name: words), a shot shows that person saying it (a close-up, or the wide shot with them turned to "
            "the listener) with the line in a toon-bubble. The narration between the lines is shown, not told: draw "
            "what it talks about.\n"
            "- ONE STORY. The shots of a section, and the sections after it, stay in the same place until the story "
            "moves; then the first shot of the new place is wide. A chapter's first shot is a wide shot of its place; "
            "its heading is never lettered.\n"
            "- FACTS. A number or a term the narration states is a toon-cap on the shot that shows it, at the words "
            "that say it. Never a list, never a card of text besides the card shot.\n")
    return (
        "\nTHIS WHOLE VIDEO IS A CARTOON (the creator chose it for this video. It wins over \"only when the task asks\" in the "
        "CARTOON SCENE rule, over the usual mix of slides and scenes, and over 3D)\n"
        "- Every section is a cartoon scene: data-kind=\"scene\" data-style=\"cartoon\" with data-set, written by the CARTOON "
        "SCENE rule. No plain slide, no 2D glass scene, no chapter card, no hook card, and no data-host unless the task says "
        "the user placed the presenter there. Two things keep their own kind: a demo (data-kind=\"demo\") and the word-for-word "
        "quote of a real, named person (the quote slide). When a task asks for another kind for one slide, that pick wins "
        "for that slide. A post or tweet with a real screenshot is not a demo-only scene: the post card is the "
        "picture, and a corner stays clear for a small simulated-demo inset.\n"
        "- THE CAST. The same person looks the same in every scene: copy these attributes exactly, and use no other main "
        "people (extras far back, data-depth=\"back\", are free):\n" + rows + "\n"
        "- DIALOG. When the script gives someone a line (the narration quotes what a person says, or the script writes "
        "Name: words), that person is in the scene and SAYS it: the line's own first 3 to 9 words in a toon-bubble above "
        "them, with data-at on the line's first spoken words, and data-say-at with the same words on the person, so the "
        "mouth moves. Whoever listens reacts with pose and mood (think, surprised, shrug, cheer). One bubble at a time: "
        "the earlier bubble gets data-out-at on the words where the next one comes in. The narration between the lines "
        "needs no bubble: the host talks (data-pose=\"talk\") or points at what the scene shows, or is out of the scene "
        "while the others act it out.\n"
        "- FACTS ON SCREEN. A number, a name or a term the narration states is written on a thing in the place, never on a "
        "card or in a list: <div class=\"toon-board\" style=\"left:..px; top:..px\" data-anim=\"pop\" data-at=\"its words\">"
        "$4 billion</div> (a board on the wall: at most 6 words, on the back wall between y=120 and y=520, clear of the "
        "people's heads), or a toon-sign. A logo (data-logo) hangs on the wall or stands on a desk.\n"
        "- ONE STORY, SHOT BY SHOT. Two to four scenes in a row stay in the same place with the people in the same spots, "
        "so a cut reads as the next shot of one scene: change who speaks, a pose, a mood, the board. Change the place "
        "only when the story moves (home, then the office, then the data center). The first scene of a place brings "
        "its people in (data-enter); later shots of it do not walk them in again.\n")


def config() -> str:
    """What the page needs to build a cartoon person, as JSON."""
    return json.dumps({"who": WHO, "poses": POSES, "moods": MOODS, "skins": SKINS, "hairs": HAIRS,
                       "shirts": SHIRTS, "sets": SETS, "ink": INK, "legs": LEGS, "say": SAY_SECONDS, "w": W, "h": H},
                      separators=(",", ":"))
