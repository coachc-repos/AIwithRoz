"""🖍️ Drawn cartoon: a new hand-drawn picture for almost every sentence.

The user, 2026-12-17, of the reference video (Crayon Capital, "Data Centers are Insane"): "Please work until the
fidelity is the same as the video I had you reference, use any means necessary to add it as a style I would like to
start with for the whole video or only parts." What the reference has and the app-drawn cartoon scenes lacked: a new
bespoke drawing per sentence (wide shots, close-ups, inserts, text cards), simple bean-and-stick people, and any
place at all (not eight drawn sets).

How it works. Claude writes a SHOT LIST inside a cartoon scene: one <div class="toon-shot"> per sentence, each with
what its drawing shows. Grok draws every shot (a paid picture each) in ONE house style, with the video's cast sheet
as its reference picture, so the same person looks the same in every shot. The page cuts from shot to shot on the
spoken words with a slow camera move; speech bubbles, captions and text cards are lettered by the app on top (a
picture model cannot spell).

The house style is the channel's own (the user: "have my own style spin to it ... I dont' want an exact copy cat"):
an ink line and bean people like the genre, in the deck's evening colours (navy shadows, amber light, the deck's
accents), so a drawn scene sits beside the slides and the other scene styles.

A drawing is a file named by what it shows (toons/<key>.jpg in the project): a shot whose words did not change
keeps its drawing, an undo finds the old drawing again, and nothing is drawn twice.
"""
from __future__ import annotations

import base64
import hashlib
import io
import os
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Callable, Optional

DIR = "toons"
MODELS = ("grok-imagine-image-2.0", "grok-imagine-image-pro")
PRICE_LOW, PRICE_HIGH = 0.02, 0.07          # dollars a picture (an estimate shown before a run; xAI bills the real price)
WORKERS = 4
SHOTS = ("wide", "close", "insert", "card")
MOVES = ("push", "pull", "left", "right", "up", "down", "still")
STYLE_VERSION = "ink-1"                     # (a new house style is a new set of drawings)

# Where the Grok key comes from; web_gui points this at its saved key (🔑 API Keys).
xai_key: Callable[[], str] = lambda: (os.environ.get("XAI_API_KEY") or "").strip()

# The hands (user, 2026-12-18, with a frame of the look they want: "the cartoon images don't always have hands - can
# we make their hands consistent for each scene ... for this script and future one"). In one picture a person had
# coloured balls for hands, in the next their arms ended in nothing. Every arm is a thin bendy tube in the person's
# skin tone and ends in the same small hand with short fingers; the check sends back a picture where one does not.
HANDS = ("thin bendy noodle arms in the person's own skin tone with a dark ink outline (soft tubes, not single ink "
         "lines), each arm ending in a small simple cartoon hand in the same skin tone with a thumb and three short "
         "rounded fingers. Every arm in the picture ends in such a hand, also when it rests on a table or holds a "
         "thing: never a stump, a point, a ball, a mitten or a coloured blob, never a missing hand (the hands follow "
         "the character sheet, whatever another reference picture shows),")
SHEET_VERSION = "hands-2"       # (a new look of the people: each video's cast sheet is drawn again once, its drawings keep their names)
STYLE = (
    "Hand-drawn 2D cartoon illustration, one frame of an animated explainer video. Thick, even, slightly wobbly dark ink "
    "outline around every shape. Clean flat colour fills with one simple darker shade per shape; no gradients, no paint "
    "texture, no grain, no photo realism, no 3D render. Well lit and easy to read: muted mid-tone colours with navy and "
    "indigo in the shadows, warm amber light, and teal, dusty violet, coral and sage accents. "
    "People are simple stick-and-bean characters: a large round head in a skin tone, set on top of a small smooth "
    "bean-shaped body in one flat shirt colour, thin stick legs, and " + HANDS + " "
    "two small black dot eyes, a tiny mouth, no nose, a simple solid hair shape. The head is separate from the body. "
    "The place is rich and specific, drawn in perspective with depth and many props. Cinematic 16:9 composition with "
    "the subject clear of the edges. The scene fills the whole frame edge to edge: no border, no letterbox bars, no "
    "bands or blank blocks of flat colour, no split panels. "
    "No text, no letters, no numbers, no words, no captions, no speech bubbles, no logos, no watermark.")
LEAD = {
    "wide": "Wide shot of the whole place. ",
    "close": "Close-up shot, head and shoulders, the face large in the frame with the top of the head below the top fifth of the frame, the background simple and soft. ",
    "insert": "Insert shot: an extreme close-up of the thing itself, filling the frame. ",
}
_SHIRT_NAMES = {"#f5b83d": "amber yellow", "#a78bfa": "dusty violet", "#5dbea3": "teal", "#f05252": "coral red",
                "#4c8dff": "blue", "#6bcb77": "sage green", "#f08fc0": "coral pink"}
_WHO_NAMES = {"woman": "a woman", "man": "a man", "girl": "a young girl, smaller than the adults",
              "boy": "a young boy, smaller than the adults"}
_SKIN_NAMES = {"light": "light", "tan": "tan", "brown": "brown", "dark": "dark brown"}


# (The user, 2026-12-18, of a close-up where Mom's phone showed its lit screen to the camera and her hands
# showed through it: "the device is still backwards and not transparent".)
DEVICES = ("A phone, tablet or laptop that a person holds or uses is a solid object, never see-through, and its screen "
           "faces the person who uses it: the camera sees its plain back or its edge, unless this text says the screen "
           "is shown. ")


class DrawError(RuntimeError):
    pass


# ---------------------------------------------------------------------------------------------
# 🔎 A look at every new drawing and clip before it is used (user, 2026-12-18: "can you do a run through after
# render to check and then run again automatically if it isn't right?"). Claude sees the picture with its brief
# and the house rules, gives it a mark and names what is wrong; a picture under the pass mark is made again
# with the correction in its prompt, up to CHECK_TRIES pictures, and the best one is kept.
CHECK_MODEL = os.environ.get("TOON_CHECK_MODEL", "claude-opus-5-5")
CHECK_TRIES = 3             # pictures drawn for one shot at most
CHECK_PASS = 7              # the mark (0 to 10) from which a picture is used without another try
CHECK_RULES = (
    "- It shows what the brief says: the place, the people named, what each does, the things named.\n"
    "- The people are the cast as described, each ONCE, on the side the brief gives them; nobody extra in front. "
    "Count the people: mark the picture down (5 or less) when it shows more people than THE CAST in it lists, and say "
    "how many there must be in the fix.\n"
    "- Bodies make sense: two arms and two hands a person, hands on the things they hold, nothing fused or doubled.\n"
    "- Hands are the same everywhere: every arm of a PLAIN cartoon person is a thin skin-tone tube that ends in a small "
    "skin-tone hand with short fingers. Mark the picture down (5 or less) when an arm ends in nothing, in a point, in a "
    "ball or in a coloured blob, or when the arms are bare ink lines. Say which person and which arm in the fix.\n"
    "- A REAL person in THE CAST (a caricature of a named person) is the exception: their arms are normal adult arms, "
    "as thick as a real arm, filling the sleeve, with a normal wrist and hand. Mark the picture down (5 or less) when a "
    "real person's arm or wrist is a thin tube, a noodle or a stick, also in a close view of a hand that holds a thing, "
    "and say in the fix: draw that arm at a normal adult thickness. Never mark a real person down for normal arms.\n"
    "- A phone, tablet or laptop a person holds or uses is solid (never see-through: no hand or body showing through "
    "it) and faces its user: the camera sees its back or edge, unless the brief says the screen is shown.\n"
    "- Things are things: no object has eyes, a mouth or a face.\n"
    "- A real person in THE CAST is in the picture exactly ONCE. Mark the picture down (4 or less) when two people "
    "have that person's face or hair, or when another cast member is drawn with that person's head, and say in the "
    "fix who must be a plain cartoon person instead.\n"
    "- A cast member described as a caricature of a real person has the look the cast line gives them (that hair, "
    "that build, those clothes, a real face and not two dots, a whole body with trousers and shoes). Mark the picture "
    "down (5 or less) when they are drawn as a plain bean person like the others or stand on thin stick legs, and say "
    "so in the fix.\n"
    "- A social media post the brief asks for is a post CARD (a rounded card with a round profile picture, blank "
    "bars for its words and a row of small icons under them), never a slip or sheet of paper.\n"
    "- Inside a Tesla, the big centre screen is on and shows the self-driving view (a dark map of the road with the "
    "car, lane lines and a blue path), never a blank or plain screen.\n"
    "- No lettering: no readable words, letters or numbers (blank lines and shapes on a screen or a page are fine).\n"
    "- One whole picture: no split panels, no blank band, no border.\n")


def check_picture(client, jpeg: bytes, shot: dict, cast: list, *, clip: bool = False) -> dict:
    """{score: 0-10, why, fix}: Claude's look at a drawing (or, with `clip`, at frames of a clip side by side)
    against its brief and the rules. One Claude call."""
    people = "; ".join(look_line(c) for c in people_of(shot, cast)) or "(none of the cast)"
    # (A clip was judged like a new drawing, and was not told what it had been asked to do: on 2026-12-27 nine of ten
    # clips of one shot were refused because "the case folder vanishes", which the shot's action asks for, and every
    # clip of another because the wall clock of its own drawing has numbers on it. No new clip could pass.)
    act = " ".join(str(shot.get("act") or "").split())
    extra = ("These are frames of a short ANIMATED clip of the drawing, in order, side by side. The FIRST frame is the "
             "approved drawing: nothing that is already in the first frame counts against the clip (lettering or numbers "
             "on a prop, the shape of a prop, how a person looks). Judge only what the clip CHANGED from it. "
             + (f"THE ACTION the animator was asked for: {act[:400]} What the action asks for is right, also when a thing "
                "moves, falls or leaves the picture, or a person leans or turns. " if act else "")
             + "Check across the frames: the people stay the same people with the same look (nobody appears, and nobody "
             "vanishes unless the action says so; no face changes style), every mouth stays closed, a real person's arms "
             "stay normal arms as in the first frame (never a thin tube or a noodle), and nothing melts or morphs.\n"
             if clip else "")
    got = _ask_json(client, _small_jpeg(jpeg, 1568), (
        "You check one drawing of a hand-drawn cartoon explainer before it is used. " + extra
        + "THE BRIEF the illustrator got: " + (brief_of(shot) + (" " + POST_CARDS if about_posts(shot) else "")
                                               + (" " + CAR_DOORS if _ANY_CAR_RE.search(brief_of(shot)) else ""))[:1400]
        + "\nTHE CAST in it: " + people + "\nTHE RULES:\n" + CHECK_RULES
        + "Reply with JSON only: {\"score\": 0 to 10 (10 = right; 6 or less = a viewer would notice something wrong), "
        "\"why\": the one or two worst faults in at most 25 words (\"\" when fine), \"fix\": one plain sentence the "
        "illustrator must follow next time to avoid them (\"\" when fine)}."))
    try:
        score = max(0.0, min(10.0, float(got.get("score"))))
    except (TypeError, ValueError):
        score = float(CHECK_PASS)                   # (no answer: the picture is used)
    return {"score": score, "why": " ".join(str(got.get("why") or "").split())[:200], "fix": " ".join(str(got.get("fix") or "").split())[:300]}


def person_line(c: dict) -> str:
    """One cast member as the picture model is told: who they are and how they look."""
    look = " ".join(str(c.get("look") or "").split())
    if c.get("real"):           # 🧑 a real, named person: a likeness, not a plain bean person (explainer_toons.REAL_LOOKS)
        name = c.get("name") or "a person"
        return (f"{name}: a friendly cartoon caricature of the real {name}, drawn so a viewer knows who it is at once"
                + (f": {look}" if look else "") + f". Unlike the plain bean people, {name} has a real face in the same "
                "thick ink line and flat colours: the true face shape and jaw, hairline and hair, eyebrows, a small nose, "
                "real eyes and the usual expression, a little larger than the others' heads, with these clothes on a "
                "small simple body with the same thin arms, hands and stick legs as everyone else")
    shirt = _SHIRT_NAMES.get(str(c.get("shirt") or "").lower(), "teal")
    base = (f'{_WHO_NAMES.get(c.get("toon"), "a person")} with {c.get("hair") or "brown"} hair, '
            f'a {_SKIN_NAMES.get(c.get("skin"), "light")} skin head and a {shirt} bean body')
    return f'{c.get("name") or "a person"}: {base}' + (f", {look}" if look else "")


_REAL_BODY_OLD = "on a small simple body with the same thin arms, hands and stick legs as everyone else"
REAL_BODY = ("on a real cartoon body of their own, like a caricature drawing: shoulders and a torso in those clothes, "
             "normal arms in the sleeves with real hands, dark trousers on normal legs and dark shoes. Never thin "
             "stick legs, never noodle arms and never a bean body on them")


def look_line(c: dict) -> str:
    """A cast member as the illustrator is told. A real person keeps a whole body of their own (user, 2026-12-19,
    on the cast sheet's Elon: "Elon looks good here. Just not the one with the skinny legs on him"). `person_line`
    stays as it was: it names the drawings and the cast sheet that exist."""
    return person_line(c).replace(_REAL_BODY_OLD, REAL_BODY) if c.get("real") else person_line(c)


def cast_key(cast: list) -> str:
    text = STYLE_VERSION + "|" + SHEET_VERSION + "|" + "|".join(person_line(c) for c in cast or [])
    return "cast_" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:12]


def sheet_prompt(cast: list) -> str:
    n = len(cast)
    rows = " ".join(f"Number {k + 1} from the left, {look_line(c)}." for k, c in enumerate(cast))
    return (f"Character sheet on a plain flat slate blue background with nothing else in it: {n} cartoon "
            f"character{'s' if n != 1 else ''} standing side by side in one row, full body, facing the viewer, "
            f"evenly spaced, all the same drawing style. {rows} " + STYLE)


def _named(text: str, who: str, cast: list, loose: bool = False) -> list:
    """The cast members a shot shows: those its `who` names, else those its words name. `loose`: "host" also
    names "the host" (a shot that reads its narration: the older drawings keep their names)."""
    low = " " + re.sub(r"[^a-z0-9]+", " ", (who or "").lower()) + " "
    def said(c, low):           # (a real person also by their first or family name: "Elon", "Musk")
        names = [c.get("name")] + (list(c.get("aka") or []) if c.get("real") else [])
        if loose and not c.get("real") and str(c.get("name") or "").lower().startswith("the "):
            names.append(str(c["name"])[4:])
        return any(f' {re.sub(r"[^a-z0-9]+", " ", str(n or "").lower()).strip()} ' in low for n in names if n)

    hits = [c for c in cast if said(c, low)]
    if hits or (who or "").strip():
        # A real person the brief names is in the picture, also when the writer left them out of data-who.
        full = " " + re.sub(r"[^a-z0-9]+", " ", (text or "").lower()) + " "
        return hits + [c for c in cast if c.get("real") and c not in hits
                       and f' {re.sub(r"[^a-z0-9]+", " ", str(c.get("name") or "").lower()).strip()} ' in full]
    low = " " + re.sub(r"[^a-z0-9]+", " ", (text or "").lower()) + " "
    return [c for c in cast if said(c, low)]


# ---------------------------------------------------------------------------------------------
# 🧑 The sentence decides too (user, 2026-12-19: "the first scene cartoon style still doesn't show a likeness of Elon
# as one of the characters and there is no animation / cartoon tweets / X post"). A shot written before the writer
# knew about real people and posts names only the bean cast and "blank slips". So a drawing also reads what the
# narration SAYS during its scene (`said`): a real person named there stands in a wide shot, and where the words
# are about posts on X the slips and sheets of the brief are post cards. Free: no scene is rewritten. A drawing
# made before keeps its name (explainer_video gives a shot `said` only when it has no drawing under the old name).
_POST_SAID_RE = re.compile(r"\b(?:posts?|posted|posting|tweets?|tweeted|repl(?:y|ies|ied)|reposts?|reposted)\b", re.I)
_PAPER = r"(?:(?:blank|paper|little|small|white|loose|tiny)\s+)*(?:slip|sheet|paper|note|page)"
_PAPER_STACK_RE = re.compile(r"\bpaper\s+(stack|pile|tower)\b", re.I)
_PAPERS_RE = re.compile(r"\b" + _PAPER + r"s(?:\s+of\s+paper)?\b", re.I)
_PAPER_RE = re.compile(r"\b" + _PAPER + r"(?:\s+of\s+paper)?\b", re.I)
_PAPER_ANY_RE = re.compile(r"\b(?:slips?|sheets?|papers?|notes?|pages?|posts?|tweets?)\b", re.I)
POST_CARDS = ("Every post card is a post on X, drawn as a small white rounded card: a round profile picture at its top "
              "left, a short dark bar for the name, two or three grey bars for its words and a row of four tiny icons "
              "along its bottom. Never a blank slip or a sheet of paper, and no readable words on them. ")


def about_posts(shot: dict) -> bool:
    """The narration of this shot's scene is about posts on X, and its drawing has papers (or posts) to show them."""
    return bool(_POST_SAID_RE.search(str(shot.get("said") or "")) and _PAPER_ANY_RE.search(str(shot.get("draw") or "")))


def _as_posts(text: str) -> str:
    text = _PAPER_STACK_RE.sub(lambda m: m.group(1) + " of post cards", text or "")
    text = _PAPERS_RE.sub("post cards", text)
    return re.sub(r"\bpost cards? post cards?\b", "post cards", _PAPER_RE.sub("post card", text))


# 🚪 A car's doors stay closed (the user, 2026-12-21, after drawing one scene again and again: "it can't get the
# robotaxi's right with the doors - can we just keep the doors closed and have the car drive away?"). An open door of a
# Cybercab (they lift up) is what the picture model gets wrong, and a door that opens or closes is what the clip model
# gets wrong. So no drawing shows an open door and no clip moves one: what a brief says about doors and about getting
# in or out is taken out before the illustrator sees it, the rule is said in the prompt, and a car that does
# something drives away.
_ANY_CAR_RE = re.compile(r"\b(?:cars?|sedans?|suvs?|crossovers?|minivans?|vehicles?|taxis?|robotaxis?|cyber\s?cabs?|cyber\s?trucks?|"
                         r"teslas?|model\s?[y3sx]|waymos?)\b", re.I)
_DOOR_OPEN_RE = re.compile(
    r"(?:['’]s)?,?\s*(?:and\s+|with\s+)?(?:(?:its|their|his|her|the|both|one|two|all)\s+)*(?:butterfly\s+|gull-?wing\s+|scissor\s+|side\s+|rear\s+|front\s+)?"
    r"doors?\s+(?:(?:are|is|stand|stands|swing|swings|lift|lifts|flung|held|wide|standing)\s+)*(?:open(?:ed|s|ing)?|up|raised|lifted|ajar)\b"
    r"(?:\s+(?:wide|upward|upwards|up))?", re.I)
_DOOR_MOVE_RE = re.compile(
    r"(?:['’]s)?,?\s*(?:and\s+)?(?:(?:its|their|the|a|one|both)\s+)*(?:butterfly\s+|gull-?wing\s+)?doors?\s+"
    r"(?:(?:slowly|gently|softly|then)\s+)*(?:close[sd]?|closing|shuts?|shutting|opens?|opening|lifts?|lifting|swings?(?:\s+(?:open|shut|up|down))?|slides?(?:\s+(?:open|shut))?)\b"
    r"(?:\s+(?:behind|after)\s+(?:them|him|her|it))?", re.I)
_BOARD_RE = re.compile(
    r"\b(?:steps?|stepping|climbs?|climbing|gets?|getting|hops?|hopping|slides?|sliding|ducks?|ducking)\s+(?:in|into|inside|out of|out from)\b", re.I)
CAR_DOORS = ("Every car has all its doors closed. No car door is open, lifted, opening or closing, and nobody is getting "
             "into or out of a car: a rider is already seated inside behind the closed window, or stands on the sidewalk. ")
ORDINARY_CARS = ("The ordinary cars in this picture (a family sedan, a minivan, a private car) are plain everyday cars: a "
                 "boxy four-door body in a dull colour (grey, white, dark blue), normal door handles, side mirrors and "
                 "a normal round steering wheel. They are not a Cybercab, not a futuristic coupe and not gold. ")
_ORDINARY_RE = re.compile(r"\b(?:family\s+(?:sedan|car)s?|minivans?|private\s+(?:family\s+)?(?:car|sedan)s?|ordinary\s+(?:car|sedan)s?|parked\s+(?:car|sedan)s?)\b", re.I)


def doors_closed(text: str) -> str:
    """A brief or an action with what it says about a car's doors, and about getting in or out, taken out."""
    text = str(text or "")
    if not _ANY_CAR_RE.search(text):
        return text
    text = _DOOR_OPEN_RE.sub("", text)
    text = _DOOR_MOVE_RE.sub("", text)
    text = _BOARD_RE.sub("stand beside", text)
    text = re.sub(r"\s+([,.;])", r"\1", re.sub(r"\s{2,}", " ", text))
    return re.sub(r"([,;])\s*(?=[.;])", "", text).strip(" ,")


def brief_of(shot: dict) -> str:
    """The drawing's brief as the illustrator gets it: the writer's, with the papers as post cards where the
    narration is about posts, and with no open car door (doors_closed)."""
    text = doors_closed(" ".join(str(shot.get("draw") or "").split()))
    return _as_posts(text) if about_posts(shot) else text


def subjects(shot: dict, cast: list) -> list:
    """The real people the narration of a WIDE shot's scene names and its brief leaves out."""
    said = " " + re.sub(r"[^a-z0-9]+", " ", str(shot.get("said") or "").lower()) + " "
    if not said.strip():
        return []
    wide = (shot.get("shot") or "wide") == "wide"
    have = _named(str(shot.get("draw") or ""), shot.get("who") or "", cast, bool(shot.get("said")))
    def named(c):
        return any(f' {re.sub(r"[^a-z0-9]+", " ", str(n or "").lower()).strip()} ' in said
                   for n in [c.get("name")] + list(c.get("aka") or []) if n)
    # ⭐ the star of the video (explainer_toons.star_of) is in every shot with people in it, named or not
    star = [c for c in cast if c.get("star") and c not in have and (wide or (shot.get("who") or "").strip())]
    return (star + [c for c in cast if wide and c.get("real") and c not in have and c not in star and named(c)])[:2]


def people_of(shot: dict, cast: list) -> list:
    return _named(str(shot.get("draw") or ""), shot.get("who") or "", cast, bool(shot.get("said"))) + subjects(shot, cast)


_EMPTY_RE = re.compile(r"(?:(?<=[.!?])\s+|^)[^.!?]*\b(?:upper|top|left|right|corner)\b[^.!?]*\b(?:empty|blank|plain|bare)\b[^.!?]*[.!?]", re.I)


# 🚗 Inside a Tesla (user, 2026-12-19: "any inside shot of a tesla car should have the main screen show the full
# FSD map"): the big centre screen is on and shows the self-driving view, never a blank or a made-up screen.
_TESLA_RE = re.compile(r"\b(?:tesla|cyber\s?cab|cyber\s?truck|robo\s?taxi|model\s?[y3sx]\b|fsd|full self.driving)", re.I)
_INSIDE_RE = re.compile(r"\b(?:inside|interior|cabin|cockpit|dashboard|dash|steering wheel|behind the wheel|driver'?s seat|"
                        r"front seats?|passenger seat|back seat|rear seat|centre screen|center screen|touchscreen|"
                        r"windscreen|windshield|through the window)\b", re.I)
TESLA_SCREEN = ("The car's one big centre touchscreen is on, faces the camera and fills with the Full Self-Driving view, "
                "edge to edge: a dark grey 3D map of the road ahead seen from behind and above the car, the car itself "
                "as a small light grey shape in its lane, pale lane lines, a bright blue path line running ahead of it, "
                "and small grey shapes of the other cars and people around. No readable words or numbers on it. ")


_CAR_RE = re.compile(r"\b(?:electric\s+)?(?:car|sedan|suv|crossover|hatchback|vehicle|taxi|robotaxi)s?\b", re.I)
_TESLA_SAID_RE = re.compile(r"\b(?:tesla|teslas|fsd|full self.driving|cybercab|cybertruck|robotaxi|model\s?[y3sx])\b", re.I)


def tesla_car(shot: dict) -> str:
    """A car in the brief that the brief does not name, in a video about Tesla: the words that make it a Tesla
    ("" = none). The user, 2026-12-19: "the cars do not look like Tesla" (the writer had asked for "a white electric
    car"). `tesla`: the video's narration is about Tesla (explainer_video sets it with `said`)."""
    text = str(shot.get("draw") or "")
    if not shot.get("tesla") or not _CAR_RE.search(text) or _TESLA_RE.search(text):
        return ""
    # (an everyday car the brief asks for by name stays one: the user's scene of a family sedan in a parking garage
    # was drawn as a gold Cybercab six times, 2026-12-21, because this rule made "the car" the story's Tesla)
    if _ORDINARY_RE.search(text):
        return ""
    import explainer_models3d as _m3d
    named = _m3d.real_things(str(shot.get("said") or ""))
    name, look = named[0] if named and "robot" not in named[0][0].lower() and "Starship" not in named[0][0] else ("Tesla Model Y", dict((n, l) for _, n, l in _m3d.REAL_THINGS)["Tesla Model Y"])
    return (f"The car in this picture is a {name}, drawn as the real one so a viewer knows it at once: {look}. "
            "No badge and no logo on it. ")


def tesla_inside(text: str) -> bool:
    """Does this brief show the inside of a Tesla?"""
    return bool(_TESLA_RE.search(text or "") and _INSIDE_RE.search(text or ""))


def shot_prompt(shot: dict, cast: list, has_sheet: bool, has_place: bool = False, staging: str = "") -> str:
    kind = shot.get("shot") if shot.get("shot") in LEAD else "wide"
    text = brief_of(shot).rstrip(".") + ". "
    # (A brief that asks for an empty part of the frame gets a flat dark block painted there: left out.)
    text = _EMPTY_RE.sub("", text).strip() + " "
    extra = subjects(shot, cast)
    people = _named(str(shot.get("draw") or ""), shot.get("who") or "", cast, bool(shot.get("said"))) + extra
    who = ""
    if people:
        who = "The characters: " + "; ".join(look_line(c) for c in people) + ". "
        for c in extra:         # 🧑 the person the sentence is about (the brief left them out)
            who += (f"{c['name']} is the one this picture is about: {c['name']} stands in clear view, full body, in the "
                    "front of the picture beside what the others look at, busy with it (a phone in one hand), and "
                    "the others look at them. ")
        if has_sheet:
            who += "They look exactly like the same characters in the reference picture: same hair, same colours, same shapes. "
        for c in [c for c in people if c.get("real")]:      # (user, 2026-12-20, of two Elons in one picture: "what the hell is this nonsense??")
            who += (f"There is exactly ONE {c['name']} in the picture. Nobody else has {c['name']}'s face, hair or head: every "
                    "other person is a plain cartoon bean person with a simple round face and their own hair, and looks "
                    f"nothing like {c['name']}. {c['name']}'s mouth is closed. ")
            # (user, 2026-12-23, of a hand on a noodle arm coming out of Elon's jacket sleeve: "elon cartoon style keeps
            # using thin arms for Elon!!". The style's own line gives every person thin tube arms, and the check sent
            # back a picture whose arms were not tubes: the real person is said to be the exception, in both.)
            who += (f"{c['name']}'s ARMS ARE NORMAL ADULT ARMS: as thick as a real grown man's arm from the shoulder to "
                    "the wrist, filling the sleeve, with a normal wrist and a full-size hand. The thin tube arms of this "
                    f"style are ONLY for the plain bean people, NEVER for {c['name']}: not when the arm is raised, reaches "
                    "out, points, or holds a thing up, and not in a close view of the hand. ")
        if (shot.get("who") or "").strip() or extra:        # (the head count: no doubles, no onlookers)
            n = len(people)
            who += (f"Exactly {n} {'person is' if n == 1 else 'people are'} in this picture, each one once, and nobody "
                    "else: " + ", ".join(str(c.get("name")) for c in people) + ". ")
    elif has_sheet:
        who = ("Use the reference picture only for its drawing style. None of its characters are in this picture"
               + ("" if kind == "insert" else "; any person here is a new simple character in the same style") + ". ")
    if not people and kind == "insert" and not re.search(r"\b(?:hand|hands|finger|person|people|man|woman|child|rider|driver|crowd)\b", text, re.I):
        who += "There are no people in this picture at all: nobody stands in it and nobody sits in any car. "
    if not people and kind == "insert" and re.search(r"\b(?:hand|hands|fingers?)\b", text, re.I):
        # (a close view of a hand with nobody named: the arm it is on is a real arm, not the style's thin tube)
        who += ("The hand in this close view is a full-size hand on a normal wrist and a normal adult forearm that "
                "fills its sleeve: never a thin tube, a noodle or a stick behind the hand. ")
    place = ""
    if staging and kind != "insert":
        place = "The place, the same in every shot of it: " + " ".join(staging.split()).rstrip(".") + ". "
    if has_place:
        place += ("The last reference picture is this same place, drawn before: keep its walls, furniture, props, colours, "
                  "light and time of day, and keep every person on the same side and in the same seat as there; show them "
                  "from this shot's own camera, in this shot's own framing. ")
    things = "" if kind == "insert" else DEVICES
    car = tesla_car(shot)       # 🚗 "an electric car" in a video about Tesla is a Tesla
    things += car
    if tesla_inside(text) or (car and _INSIDE_RE.search(text)):      # 🚗 the main screen of a Tesla seen from inside
        things += TESLA_SCREEN
    if about_posts(shot):       # 🐦 the papers of this picture are posts on X
        things += POST_CARDS
    if _ANY_CAR_RE.search(text):        # 🚪 no open car door, in any picture with a car
        things += CAR_DOORS
    if _ORDINARY_RE.search(text):       # (an everyday car is not drawn as the story's robotaxi)
        things += ORDINARY_CARS
    try:        # 🚗 a real product the brief names is drawn as the real one (explainer_models3d.REAL_THINGS)
        import explainer_models3d as _m3d
        for name, look in _m3d.real_things(text)[:2]:
            things += (f"The {name} is drawn as the real one, so a viewer knows which it is at once: {look}. No badge "
                       "and no logo on it. ")
    except Exception:  # noqa: BLE001
        pass
    return LEAD[kind] + text + who + place + things + STYLE


# ---------------------------------------------------------------------------------------------
# One place, one look. The scenes of a video are written side by side, so five scenes each describe "the living
# room" in their own words; drawn one by one that is five different rooms. The shots are grouped by the place
# they show (one small Claude call, else by the name the writer gave it), the first wide shot of a place is drawn
# first, and every later shot of that place gets it as a reference picture.
_PLACE_STOP = frozenset("the a an of in at on same this that cozy cosy warm old big small little dim dark night evening".split())


def _place_name(text: str) -> str:
    return " ".join(w for w in re.findall(r"[a-z0-9]+", (text or "").lower().replace("'", "").replace("\u2019", "")) if w not in _PLACE_STOP)


def group_by_name(shots: list) -> dict:
    """{shot key: place name} from the names the writer gave (data-place)."""
    return {s["key"]: _place_name(s.get("place")) for s in shots if _place_name(s.get("place"))}


PLACES_MODEL = os.environ.get("TOON_PLACES_MODEL", "claude-haiku-5-5")


def group_by_claude(client, shots: list) -> dict:
    """{shot key: place id}: Claude reads every shot's brief and says which shots show the same physical place."""
    rows = "\n".join(f'{k + 1}. [{s.get("shot")}] {s.get("place") or ""} :: {s.get("draw")}' for k, s in enumerate(shots))
    msg = client.messages.create(
        model=PLACES_MODEL, max_tokens=2000,
        system=("You group the shots of a cartoon storyboard by the physical place they show. Two shots are the same "
                "place when a viewer would expect the same room or the same spot outdoors (a 'living room' and a "
                "'dining room' with the same Christmas tree and dessert table are one place). A shot of a different "
                "location, an imagined scene, or a thing on a plain background is its own place. Reply with JSON only: "
                "a list with one short lower-case place name per shot, in order."),
        messages=[{"role": "user", "content": rows}])
    text = "".join(getattr(b, "text", "") for b in msg.content)
    m = re.search(r"\[[\s\S]*\]", text)
    import json
    names = json.loads(m.group(0)) if m else []
    if len(names) != len(shots):
        raise ValueError("the places reply does not match the shots")
    return {s["key"]: _place_name(str(n)) for s, n in zip(shots, names) if _place_name(str(n))}


def shot_key(shot: dict, cast: list) -> str:
    """The name of a shot's drawing: what it shows, who is in it and how they look."""
    people = _named(str(shot.get("draw") or ""), shot.get("who") or "", cast, bool(shot.get("said")))
    text = "|".join([STYLE_VERSION, str(shot.get("shot") or "wide"), " ".join(str(shot.get("draw") or "").lower().split()),
                     "|".join(person_line(c) for c in people), str(shot.get("take") or "")])
    more = subjects(shot, cast)         # (what the narration adds; nothing added = the name the drawing had before)
    if more or about_posts(shot) or tesla_car(shot):
        text += ("|about:" + "|".join(person_line(c) for c in more) + ("|posts" if about_posts(shot) else "")
                 + ("|tesla" if tesla_car(shot) else ""))
    return hashlib.sha1(text.encode("utf-8")).hexdigest()[:14]


def path_of(project_dir, key: str) -> Path:
    return Path(project_dir) / DIR / f"{key}.jpg"


def draw(prompt: str, refs: Optional[list] = None, *, api_key: str, size: int = 2816) -> bytes:
    """Grok's picture of `prompt` (16:9) as JPEG bytes, with `refs` (JPEG bytes) as its reference pictures.
    A paid call."""
    if not (api_key or "").strip():
        raise DrawError("There is no xAI (Grok) key. Add it under API keys.")
    try:
        import xai_sdk
        from PIL import Image
    except ImportError as e:
        raise DrawError(f"A library is missing: {e}")
    client = xai_sdk.Client(api_key=api_key.strip())
    extra = {}
    if refs:
        extra["image_urls"] = ["data:image/jpeg;base64," + base64.b64encode(r).decode("ascii") for r in refs if r]
    last = None
    for model in MODELS:
        try:
            resp = client.image.sample(prompt=prompt, model=model, image_format="base64", aspect_ratio="16:9",
                                       resolution="2k", **extra)
            data = resp.image
            if isinstance(data, str):
                data = base64.b64decode(data.split(",", 1)[-1])
            if not data:
                continue
            im = Image.open(io.BytesIO(data)).convert("RGB")
            if im.width > size:
                im = im.resize((size, round(im.height * size / im.width)), Image.LANCZOS)
            buf = io.BytesIO()
            im.save(buf, "JPEG", quality=90)
            return buf.getvalue()
        except Exception as e:       # noqa: BLE001 - the SDK raises its own kinds
            last = e
            if "moderation" in str(e).lower():
                break
    raise DrawError("Grok could not draw the picture: " + str(last)[:200])


# ---------------------------------------------------------------------------------------------
# A project's drawings
def cast_of(project) -> list:
    """The video's people: its own cast (the people its scenes show already, or set by the user), else the cast
    read from the script."""
    import explainer_toons as _toons
    own = [c for c in (project.data.get("cartoon_cast") or []) if isinstance(c, dict) and c.get("toon") in _toons.WHO]
    base = own or _toons.cast(project.read("script.txt"))
    real = _real_of(project, base)
    star = _toons.star_of(project.data.get("title") or "")      # ⭐ the person the video is about (its title)
    if star:
        if not any(c.get("name") == star for c in real):
            real = [_toons.real_person(star, k=len(real))] + real
        real = [dict(c, star=True) if c.get("name") == star else c for c in real]
    return base + real


_REAL_CACHE: dict = {}


def _real_of(project, base: list) -> list:
    """🧑 The real, named people this video shows (explainer_toons.real_people), beside the cast `base`: read from
    the script and the current version's shots, and kept until one of the two files changes."""
    import explainer_toons as _toons
    root = Path(project.dir)
    n = project.data.get("current")
    files = [root / "script.txt"] + ([root / project.version_name(n)] if n else [])
    stamp = tuple((str(f), f.stat().st_mtime_ns, f.stat().st_size) for f in files if f.is_file())
    stamp += (tuple(str(c.get("name") or "").lower() for c in base), tuple(sorted(_toons._channel_looks().items())))
    hit = _REAL_CACHE.get(str(root))
    if hit and hit[0] == stamp:
        return [dict(c) for c in hit[1]]
    html = project.read(project.version_name(n)) if n else ""
    got = _toons.real_people(project.read("script.txt"), html or "", base)
    _REAL_CACHE[str(root)] = (stamp, got)
    return [dict(c) for c in got]


def voice_cast(project) -> list:
    """The cast that can be given a voice and lines: never a real person (no words are made up for them)."""
    return [c for c in cast_of(project) if not c.get("real")]


def shots_of(compiled: dict) -> list:
    return [s for s in (compiled.get("toon_shots") or []) if s.get("shot") != "card" and s.get("key")]


def state(project, compiled: dict) -> dict:
    """What the page shows about the drawings: how many shots, how many are drawn, what the rest would cost."""
    shots = shots_of(compiled)
    keys = list(dict.fromkeys(s["key"] for s in shots))
    missing = [k for k in keys if not path_of(project.dir, k).is_file()]
    errors = {k: v for k, v in (project.data.get("toon_draw_errors") or {}).items() if k in missing}
    n = len(missing) + (1 if missing and not path_of(project.dir, cast_key(cast_of(project))).is_file() else 0)
    weak = [{"slide": c.get("slide") or "", "score": c.get("score"), "why": c.get("why") or ""}
            for k, c in (project.data.get("toon_checks") or {}).items() if k in keys and float(c.get("score") or 10) < CHECK_PASS]
    return {"shots": len(keys), "made": len(keys) - len(missing), "missing": len(missing), "weak": weak,
            "slides": sorted({s["slide"] for s in shots if s["key"] in missing}),
            "errors": [{"slide": next((s["slide"] for s in shots if s["key"] == k), ""), "msg": v} for k, v in errors.items()],
            "pictures": n, "low": round(n * PRICE_LOW, 2), "high": round(n * PRICE_HIGH, 2)}


def payload(compiled: dict, url: Optional[Callable] = None) -> dict:
    """{key: where the page loads the drawing from} for the drawings that exist. `url(rel)`: the preview's file
    address; without it the file itself (a render page is a local file)."""
    root = compiled.get("toon_dir")
    out = {}
    if not root:
        return out
    for s in shots_of(compiled):
        p = path_of(root, s["key"])
        if s["key"] not in out and p.is_file():
            out[s["key"]] = url(f"{DIR}/{p.name}") if url else p.resolve().as_uri() + f"?v={int(p.stat().st_mtime)}"
    return out


def sheet(project, api_key: str, log=print) -> Optional[bytes]:
    """The video's cast sheet (drawn once for a cast): the reference picture of every shot."""
    cast = cast_of(project)
    if not cast:
        return None
    p = path_of(project.dir, cast_key(cast))
    if p.is_file():
        return p.read_bytes()
    log(f"🖍️ Drawing the cast sheet ({len(cast)} people)…")
    data = draw(sheet_prompt(cast), api_key=api_key)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)
    return data


def make(project, compiled: dict, *, slides: Optional[list] = None, again: bool = False, api_key: str = "",
         cancel=None, status=None, log=print, client=None) -> dict:
    """Draw the shots that have no drawing yet (`slides`: only theirs; `again`: draw those slides' shots anew).
    Paid: one Grok picture a shot, and one for the cast sheet the first time. Returns {"made", "failed"}."""
    api_key = (api_key or xai_key() or "").strip()
    if not api_key:
        raise DrawError("There is no xAI (Grok) key. Add it under API keys.")
    cast = cast_of(project)
    want = [s for s in shots_of(compiled) if not slides or s["slide"] in slides]
    todo, seen = [], set()
    for s in want:
        if s["key"] in seen:
            continue
        seen.add(s["key"])
        if again or not path_of(project.dir, s["key"]).is_file():
            todo.append(s)
    if not todo:
        return {"made": 0, "failed": 0}
    ref = sheet(project, api_key, log)
    refs = [ref] if ref else None
    done, failed, lock = [0], {}, threading.Lock()
    checks: dict = {}
    (Path(project.dir) / DIR).mkdir(parents=True, exist_ok=True)
    # The places: every shot of the video (drawn or not), so a new shot finds the drawing of its place.
    every = list({s["key"]: s for s in shots_of(compiled)}.values())
    places = group_by_name(every)
    staging = {p["name"]: p["look"] for p in places_of(project)}
    planned = bool(staging) and all(places.get(s["key"]) in staging for s in every)
    if client is not None and len(every) > 1 and not planned:        # (planned places have one name each already)
        try:
            places = group_by_claude(client, every)
        except Exception as e:      # noqa: BLE001 - the names the writer gave still work
            log(f"🖍️ Places grouped by their names (Claude could not group them: {str(e)[:120]})")
    todo_keys = {s["key"] for s in todo}
    anchors: dict = {}              # place -> the shot whose drawing is the place's reference
    for s in every:
        pl = places.get(s["key"])
        if not pl or s.get("shot") != "wide":
            continue
        have = path_of(project.dir, s["key"]).is_file() and s["key"] not in todo_keys
        if pl not in anchors or (have and anchors[pl]["key"] in todo_keys):
            anchors[pl] = s
    first = [s for s in todo if any(a["key"] == s["key"] for a in anchors.values())]
    rest = [s for s in todo if s not in first]

    def place_ref(s):
        a = anchors.get(places.get(s["key"]) or "")
        if not a or a["key"] == s["key"]:
            return None
        p = path_of(project.dir, a["key"])
        return p.read_bytes() if p.is_file() else None

    def one(s):
        if cancel is not None and cancel.is_set():
            return
        try:
            pref = place_ref(s)
            prompt = shot_prompt(s, cast, bool(refs), bool(pref), staging.get(_place_name(s.get("place")), ""))
            data, best, fix = None, None, ""
            for attempt in range(CHECK_TRIES if client is not None else 1):
                if cancel is not None and cancel.is_set():
                    break
                got = draw((("IMPORTANT, a first drawing got this wrong: " + fix + " ") if fix else "") + prompt,
                           (refs or []) + ([pref] if pref else []) or None, api_key=api_key)
                if client is None:
                    data = got
                    break
                try:
                    res = check_picture(client, got, s, cast)
                except Exception as e:      # noqa: BLE001 - the picture is used unchecked
                    log(f"🔎 {s['slide']}: the drawing was not checked ({str(e)[:100]})")
                    data = got
                    break
                if best is None or res["score"] > best[1]["score"]:
                    best = (got, res)
                if res["score"] >= CHECK_PASS:
                    break
                fix = res["fix"] or res["why"]
                log(f"🔎 {s['slide']}: drawing {attempt + 1} scored {res['score']:g}/10 ({res['why']})"
                    + ("; drawn again" if attempt + 1 < CHECK_TRIES else "; the best one is kept"))
            if data is None:
                if best is None:
                    raise DrawError("Stopped.")
                data = best[0]
                with lock:
                    checks[s["key"]] = {"score": best[1]["score"], "why": best[1]["why"], "tries": attempt + 1, "slide": s["slide"]}
            tmp = path_of(project.dir, s["key"]).with_suffix(".part")
            tmp.write_bytes(data)
            tmp.replace(path_of(project.dir, s["key"]))
        except Exception as e:       # noqa: BLE001
            with lock:
                failed[s["key"]] = str(e)[:200]
            log(f"⚠️ {s['slide']}: {str(e)[:160]}")
        with lock:
            done[0] += 1
            if status:
                status(message=f"Drawing the cartoon: {done[0]} of {len(todo)} pictures", progress=done[0] / len(todo))

    for batch in (first, rest):         # a place's first wide shot, then the shots that follow its look
        with ThreadPoolExecutor(WORKERS) as ex:
            list(ex.map(one, batch))
    with project.lock:
        errs = {k: v for k, v in (project.data.get("toon_draw_errors") or {}).items() if k not in seen}
        errs.update(failed)
        project.data["toon_draw_errors"] = errs
        kept = {k: v for k, v in (project.data.get("toon_checks") or {}).items() if k not in seen}
        kept.update(checks)
        project.data["toon_checks"] = kept
        project.data["toon_draw_v"] = int(project.data.get("toon_draw_v") or 0) + 1
    project.save()
    again_n = sum(1 for c in checks.values() if c["tries"] > 1)
    weak = [c for c in checks.values() if c["score"] < CHECK_PASS]
    return {"made": len(todo) - len(failed), "failed": len(failed), "redrawn": again_n,
            "weak": [{"slide": c["slide"], "score": c["score"], "why": c["why"]} for c in weak]}


# ---------------------------------------------------------------------------------------------
# 🎞️ Animated shots (user, 2026-12-18: "I want full animation on the new stick arm style with mouth moving,
# close ups, animations on objects, walking, etc."). A drawn shot's picture is the first frame of a short Grok
# clip that moves what the shot's data-act says: who talks, who walks, what a thing does. The clip plays in place
# of the still for the shot's stretch (a little faster or slower so it fits); the lettering stays the app's, on
# top. A shot with no clip keeps its still and the slow camera move. Paid: one Grok clip a shot.
VIDEO_MODEL = "grok-imagine-video"
CLIP_MIN, CLIP_MAX = 3, 15                  # seconds a clip can be asked for
CLIP_PRICE_LOW, CLIP_PRICE_HIGH = 0.07, 0.08    # dollars a second of clip (xAI lists $0.07 a second at 720p; an estimate, xAI bills the real price)
CLIP_WORKERS = 5
RATE_MIN, RATE_MAX = 0.6, 1.15              # how much slower or faster a clip may play to fit its shot
ANIM = ("Animate this exact drawing as hand-drawn 2D cartoon animation, like a classic limited-animation TV cartoon. "
        "{act} Keep the drawing as it is: the same thick ink outlines, the same flat colours, the same place and props. "
        "{people}The camera holds steady with only a very slow push-in: no cut, no zoom out, no shake, no morphing, no "
        "change of style, no photo realism. No text, no letters, no numbers, no captions, no speech bubbles appear.")
# (Seen in the first whole video, 2026-12-18: an insert of a book or a laptop got eyes and a mouth, a third person
# walked into a two-person scene, and faces gained eyelashes. Each kind of shot is told what may not change.)
# (The user, 2026-12-18: "the mouth needs to move less and when it is speaking words needs to match those words".
# A clip cannot follow the words, so nobody talks in a clip: mouths stay shut. A shot where someone says a line
# keeps its drawing, and the app moves that person's mouth on the line's own words: see find_mouths.)
ANIM_PEOPLE = ("The same people, and only them: nobody new comes in and nobody leaves. Each keeps the look of the drawing: "
               "the same simple round head, small dot eyes with no eyelashes, the same hair shape, the same bean body "
               "and thin skin-tone noodle arms that end in small hands with short fingers (keep every hand as drawn). NOBODY TALKS: every mouth stays closed and still for the whole clip, a small "
               "closed line, never open. Eyes blink now and then; heads, arms, hands and bodies move in simple, calm, "
               "clear poses. Things are things: no object gets eyes, a mouth or a face. ")
ANIM_THINGS = ("Only what is already in the drawing moves. Things are things: no object gets eyes, a mouth or a face, "
               "and no character appears. No person comes into the frame; a hand that is already there may move. "
               "A hand, a wrist or an arm in the picture keeps the exact shape and thickness it has in the drawing: it "
               "never becomes a thin tube and never stretches. ")
# 🦾 A real person's arms in a clip (user, 2026-12-27, with a frame of a clip where a thin bent tube came out of
# Elon's sleeve behind his hand: "cartoon animations are still giving spagetti arms!"). The drawings have had normal
# arms for a real person since 2026-12-23, but every clip was still told that each person has "thin skin-tone noodle
# arms", so the video model bent a real arm into a tube as soon as it moved. Now the people line of a clip follows
# who is in the shot: the tube arms are named only for the plain bean people, a real person's arms are said to be
# normal and to stay as drawn, and a real person's arms and hands are kept almost still.
ANIM_SAME = ("The same people, and only them: nobody new comes in and nobody leaves. Each keeps the look of the drawing: "
             "the same head and face, the same eyes with no eyelashes, the same hair shape, the same body and the same clothes. ")
ANIM_PLAIN = ("{who} the plain bean bodies and the thin skin-tone tube arms of the drawing, each arm ending in its small "
              "hand with short fingers (keep every hand as drawn). ")
ANIM_REAL = ("{names} {verb} drawn as a real person with NORMAL ADULT ARMS: as thick as a real arm from the shoulder to the "
             "wrist, filling the sleeve, with a normal wrist and a full-size hand. For the whole clip each of these arms "
             "keeps the exact length and thickness it has in the drawing: it never gets thinner or longer, never bends "
             "like a tube, a rope or a noodle, never slides out of its sleeve, and a hand never leaves its wrist. An arm "
             "bends only at the shoulder, the elbow and the wrist. Keep these arms and hands almost still: the head, the "
             "eyes and the shoulders do the moving, and a hand that rests on something stays where it is. ")
ANIM_QUIET = ("NOBODY TALKS: every mouth stays closed and still for the whole clip, a small closed line, never open. Eyes "
              "blink now and then; heads and bodies move in simple, calm, clear poses. Things are things: no object "
              "gets eyes, a mouth or a face. ")


def anim_people(shot: dict, cast: Optional[list] = None) -> str:
    """The people line of a clip's prompt, for the people this shot shows. With no cast given: as it always was."""
    if cast is None:
        return ANIM_PEOPLE
    here = people_of(shot, cast)
    real = [str(c.get("name") or "").strip() for c in here if c.get("real") and str(c.get("name") or "").strip()]
    plain = [c for c in here if not c.get("real")]
    out = ANIM_SAME
    if real:
        names = real[0] if len(real) == 1 else ", ".join(real[:-1]) + " and " + real[-1]
        out += ANIM_REAL.format(names=names, verb="is" if len(real) == 1 else "are")
    if plain or not real:
        out += ANIM_PLAIN.format(who="The other people keep" if real else "They keep")
    return out + ANIM_QUIET
_ACT_DEFAULT = {
    "wide": "The people look at each other and gesture a little, and they blink; small things in the place move a little.",
    "close": "The person listens and thinks: the eyes blink, the head nods and tilts a little.",
    "insert": "The thing moves a little, as it would in use: it lights up, shakes, turns or is touched by a hand.",
}


def clip_path(project_dir, key: str) -> Path:
    return Path(project_dir) / DIR / f"{key}.mp4"


def act_prompt(shot: dict, cast: Optional[list] = None) -> str:
    """What Grok is told for a shot's clip. `cast`: the video's people (cast_of), so a real person keeps real arms."""
    act = " ".join(str(shot.get("act") or "").split()).rstrip(".")
    # (what the writer said about talking is left out: mouths are the app's)
    act = re.sub(r",?\s*(?:and\s+)?(?:her|his|their|the)\s+mouth\s+(?:moves|opens(?:\s+and\s+closes)?)\b", "", act, flags=re.I)
    act = re.sub(r"\b(talks|speaks|says something|is talking|is speaking)\b", "looks up", act, flags=re.I).strip(" ,")
    brief = brief_of(shot).rstrip(".")
    # 🚪 a car in the clip keeps its doors closed, and a car that does something drives away
    car = bool(_ANY_CAR_RE.search(act + " " + brief))
    if car:
        said_doors = bool(_DOOR_OPEN_RE.search(act) or _DOOR_MOVE_RE.search(act) or _BOARD_RE.search(act))
        act = doors_closed(act)
        if said_doors and not re.search(r"\b(?:pulls? away|drives?|rolls?|glides?)\b", act, re.I):
            act = (act + ("; " if act else "") + "the nearest car pulls away from the curb and drives off down the street").strip(" ;,")
        act = act[:1].upper() + act[1:]
    if about_posts(shot):       # 🐦 the slips that fall are post cards, and they keep falling and piling up
        act = _as_posts(act)
        act = act[:1].upper() + act[1:]
        if not re.search(r"post card", act, re.I):
            act = (act + ", and post cards flutter down and pile up").strip(" ,")
    kind = shot.get("shot") if shot.get("shot") in _ACT_DEFAULT else "wide"
    text = (act + "." if act else _ACT_DEFAULT[kind]) + (f" (The drawing shows: {brief}.)" if brief else "")
    if car:
        text += (" Every car door stays closed for the whole clip: no door opens, lifts or closes, and nobody gets into or "
                 "out of a car. A car that moves drives smoothly along the road, its wheels turning, and keeps its shape.")
    return ANIM.format(act=text, people=ANIM_THINGS if kind == "insert" else anim_people(shot, cast))


def clip_seconds(shot: dict) -> int:
    """How long a clip the shot asks Grok for: its own stretch, in whole seconds."""
    need = float(shot.get("t1") or 0) - float(shot.get("t0") or 0)
    import math
    return int(max(CLIP_MIN, min(CLIP_MAX, math.ceil(need if need > 0 else 5))))


def stills_off(project) -> set:
    """The scenes the user set back to still pictures (their clips are kept)."""
    return {str(x) for x in (project.data.get("toon_still") or [])}


def clip_fresh(root, key: str) -> bool:
    """A shot's clip was made from the drawing it has now. A shot drawn again after its clip was made shows its new
    drawing, still, until it is animated again (2026-12-18: every shot was redrawn with the new hands; the old
    clips would have played the old drawings)."""
    c, d = clip_path(root, key), path_of(root, key)
    try:
        return c.is_file() and (not d.is_file() or c.stat().st_mtime >= d.stat().st_mtime - 2)
    except OSError:
        return False


def clips_of(project, compiled: dict) -> dict:
    """{shot key: {"file", "seconds"}} for the shots whose clip is made and plays."""
    lens, off, out = project.data.get("toon_clips") or {}, stills_off(project), {}
    for s in shots_of(compiled):
        k = s["key"]
        if k in out or s["slide"] in off:
            continue
        if s.get("talk") and k in (project.data.get("toon_mouths") or {}):
            continue                # 👄 someone says a line here: the drawing stays and the app moves the mouth on the words
        if k in (project.data.get("toon_clip_off") or []):
            continue                # 🔎 its clip did not pass the check twice: the drawing stays
        p = clip_path(project.dir, k)
        if not clip_fresh(project.dir, k):
            continue                # (drawn again since its clip was made: the new drawing shows)
        if p.is_file() and not float(lens.get(k) or 0) > 0.5:       # (a clip made before its length was written down)
            secs = _probe_seconds(p)
            if secs > 0.5:
                with project.lock:
                    lens = project.data.setdefault("toon_clips", {})
                    lens[k] = round(secs, 3)
        if p.is_file() and float(lens.get(k) or 0) > 0.5:
            out[k] = {"file": str(p), "seconds": float(lens[k])}
    return out


def rate_for(clip_len: float, shot_len: float) -> float:
    """How fast the clip plays so it fills its shot (1 = as made)."""
    if shot_len <= 0.2 or clip_len <= 0.2:
        return 1.0
    return max(RATE_MIN, min(RATE_MAX, clip_len / shot_len))


def clip_payload(project, compiled: dict, url: Optional[Callable] = None) -> dict:
    """{key: {src, seconds}} for the page. `url(rel)`: the preview's file address (a render gets no address: its
    clips are laid under the page by ffmpeg, see under())."""
    out = {}
    for k, c in clips_of(project, compiled).items():
        p = Path(c["file"])
        out[k] = {"src": url(f"{DIR}/{p.name}") if url else "", "seconds": round(c["seconds"], 3)}
    return out


_SEC_OPEN_RE = re.compile(r"<section\b[^>]*>", re.I)
_SHOT_OPEN_RE = re.compile(r"<div\b[^>]*\bclass=\"[^\"]*\btoon-shot\b[^\"]*\"[^>]*>", re.I)


def _attrs(tag: str) -> dict:
    return {k.lower(): v for k, v in re.findall(r'([\w-]+)\s*=\s*"([^"]*)"', tag)}


def shot_windows(compiled: dict) -> list:
    """[{key, t0, t1, slide}] on the page's own clock: each drawn shot from its words to the next shot's, read
    from the compiled page itself (an intro, a video slide or a hidden scene moves the clock after the shots
    are written down, so the page is the one place that is always right)."""
    html, out = compiled.get("html") or "", []
    secs = list(_SEC_OPEN_RE.finditer(html))
    for n, m in enumerate(secs):
        a = _attrs(m.group(0))
        body = html[m.end(): secs[n + 1].start() if n + 1 < len(secs) else len(html)]
        shots = []
        for sm in _SHOT_OPEN_RE.finditer(body):
            sa = _attrs(sm.group(0))
            try:
                shots.append((float(sa.get("data-t", a.get("data-t0") or 0)), sa.get("data-key") or ""))
            except ValueError:
                continue
        if not shots:
            continue
        try:
            s0, s1 = float(a.get("data-t0") or 0), float(a.get("data-t1") or 0)
        except ValueError:
            continue
        shots.sort()
        for i, (t, key) in enumerate(shots):
            t0 = min(t, s0) if i == 0 else t
            t1 = shots[i + 1][0] if i + 1 < len(shots) else s1
            if key and t1 - t0 > 0.1:
                out.append({"key": key, "t0": round(t0, 3), "t1": round(t1, 3), "slide": a.get("id") or ""})
    return out


def under(project, compiled: dict) -> list:
    """What a render lays under the page: every animated shot's clip for the shot's stretch."""
    clips, out = clips_of(project, compiled), []
    for w in shot_windows(compiled):
        c = clips.get(w["key"])
        if c:
            out.append({"t0": w["t0"], "t1": w["t1"], "file": c["file"], "w": 1920, "h": 1080,
                        "rate": round(rate_for(c["seconds"], w["t1"] - w["t0"]), 4)})
    return out


def anim_state(project, compiled: dict) -> dict:
    """What the page shows about the animation: how many drawn shots move, what the rest would cost."""
    shots = {s["key"]: s for s in shots_of(compiled)}
    have = clips_of(project, compiled)
    spoken = {k for k, s in shots.items() if s.get("talk") and k in (project.data.get("toon_mouths") or {})}
    made_files = {k for k in shots if clip_fresh(project.dir, k)} | spoken
    can = [s for k, s in shots.items() if k not in made_files and path_of(project.dir, k).is_file()]
    secs = sum(clip_seconds(s) for s in can)
    errors = {k: v for k, v in (project.data.get("toon_anim_errors") or {}).items() if k in shots and k not in made_files}
    # 🎞️ Each scene's shots in the order they play, so one shot can be animated again by itself:
    # {slide: [{key, n, t0, t1, drawn, moving, spoken, off}]}.
    off = set(project.data.get("toon_clip_off") or [])
    by_slide: dict = {}
    for w in shot_windows(compiled):
        if w["key"] not in shots:
            continue
        rows = by_slide.setdefault(w["slide"], [])
        note = (project.data.get("toon_clip_checks") or {}).get(w["key"]) or {}
        rows.append({"key": w["key"], "n": len(rows) + 1, "t0": w["t0"], "t1": w["t1"],
                     "drawn": path_of(project.dir, w["key"]).is_file(), "moving": clip_fresh(project.dir, w["key"]),
                     "spoken": w["key"] in spoken, "off": w["key"] in off, "plays": w["key"] in have,
                     "still": w["slide"] in stills_off(project),
                     "note": (f"{float(note.get('score') or 0):g}/10: {str(note.get('why') or '')[:160]}" if note else "")})
    return {"shot_list": by_slide, "moving": len(have), "spoken": len(spoken), "can": len(can), "seconds": secs, "slides": sorted({s["slide"] for s in can}),
            "still": sorted(stills_off(project)), "low": round(secs * CLIP_PRICE_LOW, 2), "high": round(secs * CLIP_PRICE_HIGH, 2),
            "errors": [{"slide": shots[k]["slide"], "msg": v} for k, v in errors.items()]}


def _probe_seconds(path: Path) -> float:
    """A clip's length, read from the file itself (its mvhd box). No other program is started: starting one
    from a thread while Grok calls are open hung for a minute a clip (2026-12-18, 13 of 39 clips)."""
    try:
        data = Path(path).read_bytes()
        i = data.find(b"mvhd")
        if i > 0:
            import struct
            if data[i + 4] == 1:
                scale, dur = struct.unpack(">IQ", data[i + 24:i + 36])
            else:
                scale, dur = struct.unpack(">II", data[i + 16:i + 24])
            if scale:
                return dur / scale
    except (OSError, IndexError, ValueError, __import__("struct").error):
        pass
    import subprocess
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, timeout=60)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def film(prompt: str, image: bytes, out: Path, *, api_key: str, seconds: int) -> Path:
    """One Grok clip that starts on `image` (a JPEG) and moves as `prompt` says. A paid call."""
    try:
        import certifi
        import requests
        import xai_sdk
    except ImportError as e:
        raise DrawError(f"A library is missing: {e}")
    client = xai_sdk.Client(api_key=api_key.strip())
    resp, last = None, None
    for attempt in range(2):         # (a long wait can outlive the sign-in of the call: once more with a new one)
        try:
            resp = client.video.generate(prompt=prompt, model=VIDEO_MODEL, duration=int(seconds), aspect_ratio="16:9",
                                         resolution="720p",
                                         image_url="data:image/jpeg;base64," + base64.b64encode(image).decode("ascii"))
            break
        except Exception as e:       # noqa: BLE001 - the SDK raises its own kinds
            last = e
            if "expired" not in str(e).lower() and "unavailable" not in str(e).lower():
                break
            client = xai_sdk.Client(api_key=api_key.strip())
    if resp is None:
        raise DrawError("Grok could not animate the shot: " + " ".join(str(last).split())[:200])
    url = getattr(resp, "url", "") or ""
    if not url:
        raise DrawError("Grok returned no clip.")
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".part")
    with requests.get(url, stream=True, timeout=180, verify=certifi.where()) as dl:
        dl.raise_for_status()
        with open(tmp, "wb") as f:
            for chunk in dl.iter_content(chunk_size=65536):
                if chunk:
                    f.write(chunk)
    tmp.replace(out)
    return out


def _small_jpeg(data: bytes, width: int = 1280) -> bytes:
    from PIL import Image
    im = Image.open(io.BytesIO(data)).convert("RGB")
    if im.width > width:
        im = im.resize((width, round(im.height * width / im.width)), Image.LANCZOS)
    buf = io.BytesIO()
    im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


def animate(project, compiled: dict, *, slides: Optional[list] = None, again: bool = False, api_key: str = "",
            cancel=None, status=None, log=print, filmer: Optional[Callable] = None, only_people: bool = False,
            client=None, shots: Optional[list] = None, auto: bool = False) -> dict:
    """Animate the drawn shots that have a picture and no clip yet (`slides`: only theirs; `again`: new clips for
    those slides). `shots`: only the shots with these keys, each made anew, and every other shot of the scene
    keeps the clip it has (user, 2026-12-27: "some parts of the animations are fine and I don't want to re-render
    those spots"). `auto`: the build's own run, which nobody pressed. Paid: one Grok clip a shot. Returns
    {"made", "failed"}."""
    only = {str(k) for k in (shots or []) if k}
    if only:
        slides, again = None, True
    # A run the user pressed: every new clip plays, whatever the check says (user, 2026-12-27: "some i re-animate but
    # nothing changes": on that day the check refused 37 of 44 clips, the drawings stayed, and most were paid for
    # twice). The check looks once and its words go on the shot's line; no second clip is made. Only the build's own
    # run keeps the old rule: a clip the check refuses is made once more, and a shot whose second clip is refused
    # shows its drawing (the first clip is there to play from the shot's line).
    picked = not auto
    api_key = (api_key or xai_key() or "").strip()
    if not api_key and filmer is None:
        raise DrawError("There is no xAI (Grok) key. Add it under API keys.")
    filmer = filmer or film
    cast = cast_of(project)                 # (who is a real person: their arms stay real arms in a clip)
    todo, seen = [], set()
    for s in shots_of(compiled):
        if (slides and s["slide"] not in slides) or s["key"] in seen or (only and s["key"] not in only):
            continue
        seen.add(s["key"])
        if s.get("talk") and s["key"] in (project.data.get("toon_mouths") or {}):
            continue                # (a spoken line: no clip, the app moves the mouth)
        if only_people and s.get("shot") == "insert":
            continue
        if path_of(project.dir, s["key"]).is_file() and (again or not clip_fresh(project.dir, s["key"])):
            todo.append(s)
    if not todo:
        return {"made": 0, "failed": 0}
    done, failed, lens, lock = [0], {}, {}, threading.Lock()

    def one(s):
        if cancel is not None and cancel.is_set():
            return
        try:
            out = clip_path(project.dir, s["key"])
            filmer(act_prompt(s, cast), _small_jpeg(path_of(project.dir, s["key"]).read_bytes()), out, api_key=api_key,
                   seconds=clip_seconds(s))
            secs = _probe_seconds(out)
            if secs < 0.5:
                out.unlink(missing_ok=True)
                raise DrawError("the clip came back empty")
            with lock:
                lens[s["key"]] = round(secs, 3)
            with project.lock:           # (a clip plays as soon as it is made: the next look at the preview has it)
                project.data.setdefault("toon_clips", {})[s["key"]] = round(secs, 3)
        except Exception as e:       # noqa: BLE001
            with lock:
                failed[s["key"]] = str(e)[:200]
            log(f"⚠️ {s['slide']}: {str(e)[:160]}")
        with lock:
            done[0] += 1
            if status:
                status(message=f"Animating the cartoon: {done[0]} of {len(todo)} shots", progress=done[0] / len(todo))

    with ThreadPoolExecutor(CLIP_WORKERS) as ex:
        list(ex.map(one, todo))
    # 🔎 Every new clip is looked at (three frames side by side): one that changed the people, opened a mouth, put a
    # face on a thing or made a device see-through is made once more with the correction; if that one is not right
    # either, the shot keeps its still drawing.
    off, remade, notes, passed = [], 0, {}, set()
    if client is not None:
        for n_done, s in enumerate([x for x in todo if x["key"] in lens]):
            if cancel is not None and cancel.is_set():
                break
            if status:
                status(message=f"Checking the clips: {n_done + 1} of {len(lens)}", progress=0.9 + 0.1 * n_done / max(1, len(lens)))
            out = clip_path(project.dir, s["key"])
            for attempt in range(2):
                try:
                    res = check_picture(client, _clip_frames(out, lens[s["key"]]), s, cast, clip=True)
                except Exception as e:      # noqa: BLE001 - the clip is used unchecked
                    log(f"🔎 {s['slide']}: the clip was not checked ({str(e)[:100]})")
                    break
                if res["score"] >= CHECK_PASS:
                    notes.pop(s["key"], None)
                    passed.add(s["key"])
                    break
                notes[s["key"]] = {"score": res["score"], "why": str(res["why"] or "")[:240], "at": time.time()}
                if picked:
                    log(f"🔎 {s['slide']}: the new clip plays; the check gave it {res['score']:g}/10 ({res['why']})")
                    break
                log(f"🔎 {s['slide']}: clip {attempt + 1} scored {res['score']:g}/10 ({res['why']})"
                    + ("; made again" if attempt == 0 else "; the shot keeps its still drawing"))
                if attempt == 1:
                    off.append(s["key"])
                    break
                try:
                    notes.pop(s["key"], None)           # (its words were about the first clip)
                    filmer("IMPORTANT, a first clip got this wrong: " + (res["fix"] or res["why"]) + " " + act_prompt(s, cast),
                           _small_jpeg(path_of(project.dir, s["key"]).read_bytes()), out, api_key=api_key, seconds=clip_seconds(s))
                    lens[s["key"]] = round(_probe_seconds(out), 3)
                    remade += 1
                except Exception as e:      # noqa: BLE001
                    log(f"⚠️ {s['slide']}: {str(e)[:160]}")
                    notes[s["key"]] = {"score": res["score"], "why": str(res["why"] or "")[:240], "at": time.time()}
                    off.append(s["key"])
                    break
    with project.lock:
        # (only a shot with a new clip plays again by itself: one the user set to its drawing keeps it)
        project.data["toon_clip_off"] = [k for k in (project.data.get("toon_clip_off") or []) if k not in lens] + off
        # what the check said about a clip, for the shot's line on the page (a clip made again starts clean)
        said = {k: v for k, v in (project.data.get("toon_clip_checks") or {}).items() if k not in lens and k not in passed}
        said.update(notes)
        project.data["toon_clip_checks"] = said
        clips = dict(project.data.get("toon_clips") or {})
        clips.update(lens)
        project.data["toon_clips"] = clips
        errs = {k: v for k, v in (project.data.get("toon_anim_errors") or {}).items() if k not in seen}
        errs.update(failed)
        project.data["toon_anim_errors"] = errs
        if slides and lens:               # (a scene animated on purpose plays its clips again)
            project.data["toon_still"] = [x for x in (project.data.get("toon_still") or []) if x not in slides]
        if only and lens:                 # (so does the scene of a shot animated on purpose)
            theirs = {s["slide"] for s in todo if s["key"] in lens}
            project.data["toon_still"] = [x for x in (project.data.get("toon_still") or []) if x not in theirs]
        project.data["toon_draw_v"] = int(project.data.get("toon_draw_v") or 0) + 1
    project.save()
    return {"made": len(lens), "failed": len(failed), "remade": remade, "kept_still": len(off), "noted": len(notes) - len(off)}


def _clip_frames(path: Path, seconds: float) -> bytes:
    """Three frames of a clip (near its start, middle and end) side by side, as one JPEG."""
    import subprocess
    out = Path(path).with_suffix(".check.jpg")
    times = [max(0.0, seconds * f) for f in (0.2, 0.55, 0.92)]
    sel = "+".join(f"eq(n\\,{int(t * 24)})" for t in times)
    r = subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(path), "-vf", f"select='{sel}',scale=640:-1,tile=3x1",
                        "-frames:v", "1", "-q:v", "3", str(out)], capture_output=True, text=True, timeout=120)
    try:
        if r.returncode != 0 or not out.is_file():
            raise DrawError("the clip's frames could not be read")
        return out.read_bytes()
    finally:
        out.unlink(missing_ok=True)


def set_still(project, slides: list, still: bool) -> None:
    """Show these scenes' still pictures again (their clips are kept), or their clips."""
    with project.lock:
        cur = [x for x in (project.data.get("toon_still") or []) if x not in slides]
        project.data["toon_still"] = cur + (list(slides) if still else [])
        project.data["toon_draw_v"] = int(project.data.get("toon_draw_v") or 0) + 1
    project.save()


def set_clip_on(project, key: str, on: bool) -> bool:
    """This shot plays its clip, or shows its drawing (the clip is kept). The user's choice: it stands over what the
    check said about the clip (user, 2026-12-27: "some i re-animate but nothing changes": the clip was made, the
    check did not like it twice, and the drawing stayed with no word of it on the page). True when the shot has a clip."""
    key = str(key or "")
    if not key or not clip_path(project.dir, key).is_file():
        return False
    if on and not clip_fresh(project.dir, key):
        return False                    # (drawn again since: its clip shows the old drawing)
    with project.lock:
        off = [k for k in (project.data.get("toon_clip_off") or []) if k != key]
        project.data["toon_clip_off"] = off + ([] if on else [key])
        project.data["toon_draw_v"] = int(project.data.get("toon_draw_v") or 0) + 1
    project.save()
    return True


# ---------------------------------------------------------------------------------------------
# 🗺️ The places of a drawn cartoon video (user, 2026-12-18: "two scenes with basically the same setup ... are
# different when back to back ... sitting on different sides of the tables, it is darker"). The scenes are written
# side by side, so each described "the living room" in its own words. One Claude call reads the script and fixes
# the places first: a name and a staging for each (the room, the light, where each person is). Every scene writer
# gets them (explainer_toons.places_block), and every drawing of a place gets its staging.
STAGING_MODEL = os.environ.get("TOON_STAGING_MODEL", "claude-opus-5-5")


def plan_places(client, script: str, cast: list) -> list:
    """[{name, look}]: the places the script plays in, each with one staging. One Claude call."""
    import json
    people = "\n".join("- " + person_line(c) for c in cast) or "- (no named people)"
    msg = client.messages.create(
        model=STAGING_MODEL, max_tokens=3000,
        system=("You are the art director of a hand-drawn cartoon explainer video. From the narration, list the "
                "PLACES the story plays in, so that every illustrator draws each place the same way. Few places: "
                "one main place for the story's people, and one for each other location or imagined scene the "
                "narration spends more than two sentences on (at most 6). For each give `name` (2 to 4 plain "
                "lower-case words) and `look`: 45 to 80 words in plain present-tense English that fix the room and "
                "its light and time of day, 5 to 8 specific props with where they are, and WHERE EACH CAST MEMBER "
                "IS by name (which side of the frame, sitting or standing, at what). No brand names, no real named "
                "people, nothing lettered. Reply with JSON only: a list of {\"name\", \"look\"}."),
        messages=[{"role": "user", "content": "THE CAST\n" + people + "\n\nTHE NARRATION\n" + (script or "")[:24000]}])
    text = "".join(getattr(b, "text", "") for b in msg.content)
    m = re.search(r"\[[\s\S]*\]", text)
    rows = json.loads(m.group(0)) if m else []
    out = []
    for r in rows if isinstance(rows, list) else []:
        name, look = _place_name(str((r or {}).get("name") or "")), " ".join(str((r or {}).get("look") or "").split())
        if name and look and all(p["name"] != name for p in out):
            out.append({"name": name, "look": look[:700]})
    return out[:6]


def places_of(project) -> list:
    return [p for p in (project.data.get("toon_places") or []) if isinstance(p, dict) and p.get("name") and p.get("look")]


def ensure_places(project, client, log=print) -> list:
    """The video's places: planned once (one Claude call), then kept."""
    have = places_of(project)
    if have or client is None:
        return have
    with _PLACES_LOCK:              # (scene jobs side by side: one of them plans, the others read its places)
        return _ensure_places(project, client, log)


_PLACES_LOCK = threading.Lock()


def _ensure_places(project, client, log) -> list:
    have = places_of(project)
    if have:
        return have
    try:
        rows = plan_places(client, project.read("spoken.txt") or project.read("script.txt"), cast_of(project))
    except Exception as e:       # noqa: BLE001 - the scenes still name their own places
        log(f"🗺️ The places were not planned ({str(e)[:140]}): each scene names its own")
        return []
    if rows:
        with project.lock:
            project.data["toon_places"] = rows
        project.save()
        log("🗺️ The video's places: " + ", ".join(p["name"] for p in rows))
    return rows


# ---------------------------------------------------------------------------------------------
# 👄 A mouth that says the words (user, 2026-12-18: "the mouth needs to move less and when it is speaking words
# needs to match those words"). A shot in which someone says a line (a speech bubble) keeps its drawing; one
# Claude call looks at the drawing and says where the speaker's mouth is; the page lays a small drawn mouth over it
# that opens on every spoken word of the line and is shut between words and after it.
MOUTH_MODEL = os.environ.get("TOON_MOUTH_MODEL", "claude-opus-5-5")


def mouth_ok(shot: dict, cast: list) -> bool:
    """May the app move a mouth in this shot? Never in a picture that shows a real person (user, 2026-12-20, of
    Elon Musk's drawn mouth moving on the narrator's words: "elon's mouth should never be moving unless he is
    speaking one of his quotes in a post"). The mouth finder is shown the drawing and asked for the speaker's
    mouth; with a real person in the frame it took his. A line that IS his own quoted post is not marked in a shot
    yet, so for now a shot with a real person in it keeps a still mouth."""
    return not any(c.get("real") for c in people_of(shot, cast))


def speaker_of(shot: dict, cast: list) -> str:
    """Who says the line of a shot: the person its action says talks, else the first person in it."""
    people = _named(str(shot.get("draw") or ""), shot.get("who") or "", cast, bool(shot.get("said")))
    act = " " + re.sub(r"[^a-z0-9]+", " ", str(shot.get("act") or "").lower()) + " "
    for c in people:
        name = re.sub(r"[^a-z0-9]+", " ", str(c.get("name") or "").lower()).strip()
        if re.search(rf" {re.escape(name)} (?:talks|speaks|says|asks|answers|tells)\b", act):
            return c["name"]
    return people[0]["name"] if people else "the person"


def _skin_at(jpeg: bytes, x: float, y: float, w: float) -> str:
    """The face colour beside the mouth (the patch that hides the drawn mouth is this colour)."""
    from PIL import Image
    im = Image.open(io.BytesIO(jpeg)).convert("RGB")
    W, H = im.size
    pts = [(x - 0.95 * w, y), (x + 0.95 * w, y), (x - 0.8 * w, y - 0.35 * w * W / H), (x + 0.8 * w, y - 0.35 * w * W / H), (x, y - 0.75 * w * W / H)]
    cols = sorted(im.getpixel((max(0, min(W - 1, int(px * W))), max(0, min(H - 1, int(py * H))))) for px, py in pts)
    r, g, b = cols[len(cols) // 2]
    return f"#{r:02x}{g:02x}{b:02x}"


def _ask_json(client, jpeg: bytes, text: str) -> dict:
    import json
    msg = client.messages.create(
        model=MOUTH_MODEL, max_tokens=300,
        messages=[{"role": "user", "content": [
            {"type": "image", "source": {"type": "base64", "media_type": "image/jpeg", "data": base64.b64encode(jpeg).decode("ascii")}},
            {"type": "text", "text": text}]}])
    out = "".join(getattr(b, "text", "") for b in msg.content)
    m = re.search(r"\{[\s\S]*\}", out)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def _check_mouth(im, x: float, y: float, w: float) -> Optional[dict]:
    """(x, y) checked against the drawing: the place must be skin with a small dark mark on it (the drawn mouth);
    the mouth is then put on that mark. None when it is not: hair, glasses, clothes, background, or bare skin.
    `im`: the drawing (PIL RGB); x, y, w are shares of its width / height / width."""
    W, H = im.size
    half_w, half_h = max(14, int(1.05 * w * W)), max(11, int(0.8 * w * W))
    cx, cy = int(x * W), int(y * H)
    x0, x1, y0, y1 = max(0, cx - half_w), min(W, cx + half_w), max(0, cy - half_h), min(H, cy + half_h)
    if x1 - x0 < 8 or y1 - y0 < 8:
        return None
    px = im.crop((x0, y0, x1, y1)).load()
    light, dark, total = [], [], 0
    step = max(1, (x1 - x0) // 70)
    for j in range(0, y1 - y0, step):
        for i in range(0, x1 - x0, step):
            r, g, b = px[i, j]
            total += 1
            lum = 0.299 * r + 0.587 * g + 0.114 * b
            if lum < 100:
                dark.append((i, j))
            elif r - b > 22 and r >= g - 6 and r > 110:
                light.append((r, g, b))
    if len(light) < 0.55 * total:
        return None                                 # (not on bare face: hair, glasses, clothes or background)
    if not (0.003 * total <= len(dark) <= 0.30 * total):
        return None                                 # (no mouth mark here, or a block of ink)
    light.sort(key=lambda c: c[0] + c[1] + c[2])
    r, g, b = light[len(light) // 2]
    # The mark itself: the dark shape nearest the middle that does not run off the window (a glasses rim or the
    # chin line comes in from an edge; the mouth lies inside).
    left, groups = set(dark), []
    while left:
        todo, grp = [left.pop()], []
        while todo:
            i, j = todo.pop()
            grp.append((i, j))
            for di in (-step, 0, step):
                for dj in (-step, 0, step):
                    q = (i + di, j + dj)
                    if q in left:
                        left.remove(q)
                        todo.append(q)
        groups.append(grp)
    mid = ((x1 - x0) / 2, (y1 - y0) / 2)
    edge = lambda grp: any(i <= step or j <= step or i >= x1 - x0 - 2 * step or j >= y1 - y0 - 2 * step for i, j in grp)   # noqa: E731
    cent = lambda grp: (sum(i for i, _ in grp) / len(grp), sum(j for _, j in grp) / len(grp))                              # noqa: E731
    inside = [grp for grp in groups if len(grp) >= 3 and not edge(grp)] or [grp for grp in groups if len(grp) >= 3]
    if not inside:
        return None
    best = min(inside, key=lambda grp: (cent(grp)[0] - mid[0]) ** 2 + (cent(grp)[1] - mid[1]) ** 2)
    bx, by = cent(best)
    span = (max(i for i, _ in best) - min(i for i, _ in best) + step) / W
    return {"x": round((x0 + bx) / W, 4), "y": round((y0 + by) / H, 4),
            "w": round(max(0.012, min(0.09, max(0.7 * w, min(1.3 * w, span * 1.1)))), 4), "skin": f"#{r:02x}{g:02x}{b:02x}"}


_MOUTH_ASK = ("Find the MOUTH of {who}: the small dark line or shape on their face under the eyes (not the glasses, not the "
              "eyebrows, not the nose). Reply with JSON only: {{\"found\": true or false, \"x\": the mouth's centre as a share "
              "of the picture's width (0 at the left edge, 1 at the right), \"y\": its centre as a share of the picture's "
              "height (0 at the top), \"w\": the mouth's width as a share of the picture's width}}. found is false when "
              "their mouth is not in the picture (seen from behind or from the side, cut off, hidden, or not drawn).")


def find_mouth(client, jpeg: bytes, who: str) -> Optional[dict]:
    """{x, y, w, skin}: the middle of `who`'s mouth and its width, as shares of the picture. Two Claude calls
    (the whole drawing, then a close crop around the answer for a finer one), then the place is checked against
    the drawing itself: it must be bare skin with a small dark mark. None when the check fails (the user,
    2026-12-18: "her mouth on the side of her face and that is what is animating not her mouth"): no moving
    mouth is better than one in the wrong place."""
    from PIL import Image
    im = Image.open(io.BytesIO(jpeg)).convert("RGB")
    W, H = im.size
    first = _ask_json(client, _small_jpeg(jpeg, 1280), f"This cartoon drawing shows {who} (and maybe others). " + _MOUTH_ASK.format(who=who))
    try:
        x, y, w = float(first.get("x")), float(first.get("y")), float(first.get("w"))
    except (TypeError, ValueError):
        return None
    if not first.get("found") or not (0.02 < x < 0.98 and 0.02 < y < 0.98):
        return None
    w = max(0.012, min(0.09, w))
    side = max(0.09, 4.5 * w) * W                    # a square around the answer, in pixels
    bx0, by0 = max(0, int(x * W - side / 2)), max(0, int(y * H - side / 2))
    bx1, by1 = min(W, int(bx0 + side)), min(H, int(by0 + side))
    crop = im.crop((bx0, by0, bx1, by1))
    k = 800 / max(crop.size)
    buf = io.BytesIO()
    crop.resize((max(8, int(crop.width * k)), max(8, int(crop.height * k))), Image.LANCZOS).save(buf, "JPEG", quality=92)
    try:
        second = _ask_json(client, buf.getvalue(), "This is a close crop of a cartoon face. " + _MOUTH_ASK.format(who="this face")
                           + " Add \"eyes_y\": the height of the eyes as a share of the picture's height (null when no eye is in it).")
        if second.get("found"):
            cx, cy, cw = float(second.get("x")), float(second.get("y")), float(second.get("w"))
            try:
                eyes = float(second.get("eyes_y"))
            except (TypeError, ValueError):
                eyes = None
            if eyes is not None and cy < eyes + 0.06:
                return None                          # (a mouth is under the eyes: this answer is an eye or the glasses)
            if 0.0 < cx < 1.0 and 0.0 < cy < 1.0:
                x, y = (bx0 + cx * (bx1 - bx0)) / W, (by0 + cy * (by1 - by0)) / H
                w = max(0.012, min(0.09, cw * (bx1 - bx0) / W))
    except Exception:  # noqa: BLE001 - the first answer is checked instead
        pass
    return _check_mouth(im, x, y, w)


# ---------------------------------------------------------------------------------------------
# 🔢 A caption ON a thing of the drawing (user, 2026-12-19: "Have the number of posts show on the pile of post
# cards"). The writer cannot see the drawing, so a caption sits in a top corner. A caption that names a thing
# (data-on="the pile of post cards"), or the count caption of a shot about posts with a pile in it, is put on
# that thing: after the drawing is made Claude says where the thing is (one small call a caption), and the app
# letters the caption there, larger. Not found: the caption stays in its corner.
ON_PILE = "the pile of post cards"
_PILE_RE = re.compile(r"\b(?:pile|stack|heap|tower|mound)s?\b", re.I)
_COUNT_RE = re.compile(r"\d|\b(?:one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|"
                       r"sixty|seventy|eighty|ninety|hundred|thousand|million|billion|dozen)\b", re.I)


def cap_on(shot: dict, attrs: dict) -> str:
    """The thing of the drawing a caption sits on ("" = where the writer put it)."""
    what = " ".join(str(attrs.get("data-on") or "").split())[:80]
    if what:
        return what
    if about_posts(shot) and _PILE_RE.search(str(shot.get("draw") or "")) and _COUNT_RE.search(str(attrs.get("data-at") or "")):
        return ON_PILE
    return ""


_SPOT_ASK = ("Find {what} in this cartoon drawing. Reply with JSON only: {{\"found\": true or false, \"x0\": its left edge "
             "as a share of the picture's width (0 at the left edge, 1 at the right), \"x1\": its right edge, \"y0\": its top "
             "edge as a share of the picture's height (0 at the top), \"y1\": its bottom edge}}. The box holds the whole "
             "thing and nothing more. found is false when it is not in the picture.")


def find_spot(client, jpeg: bytes, what: str) -> Optional[dict]:
    """{x, y, w, h}: the middle of `what` in the drawing and its size, as shares of the picture. One Claude call."""
    got = _ask_json(client, _small_jpeg(jpeg, 1280), _SPOT_ASK.format(what=what))
    try:
        x0, x1, y0, y1 = (float(got.get(k)) for k in ("x0", "x1", "y0", "y1"))
    except (TypeError, ValueError):
        return None
    if not got.get("found") or not (0 <= x0 < x1 <= 1 and 0 <= y0 < y1 <= 1) or x1 - x0 < 0.04 or y1 - y0 < 0.04:
        return None
    return {"x": round((x0 + x1) / 2, 4), "y": round((y0 + y1) / 2, 4), "w": round(x1 - x0, 4), "h": round(y1 - y0, 4)}


def find_spots(project, compiled: dict, client, *, slides: Optional[list] = None, again: bool = False, log=print) -> int:
    """Find the things the captions of the drawn shots sit on, where none is known yet. Returns how many."""
    if client is None:
        return 0
    have, n = {k: dict(v) for k, v in (project.data.get("toon_spots") or {}).items()}, 0
    for s in shots_of(compiled):
        k = s["key"]
        if not s.get("on") or (slides and s["slide"] not in slides) or not path_of(project.dir, k).is_file():
            continue
        for what in s["on"]:
            if what.lower() in (have.get(k) or {}) and not again:
                continue
            try:
                got = find_spot(client, path_of(project.dir, k).read_bytes(), what)
            except Exception as e:       # noqa: BLE001 - the caption stays in its corner
                log(f"🔢 {s['slide']}: {what} was not looked for ({str(e)[:120]})")
                continue
            if got:
                have.setdefault(k, {})[what.lower()] = got
                n += 1
            else:
                log(f"🔢 {s['slide']}: {what} is not clear in the drawing; its caption stays in the corner")
    if n:
        with project.lock:
            project.data["toon_spots"] = have
            project.data["toon_draw_v"] = int(project.data.get("toon_draw_v") or 0) + 1
        project.save()
    return n


def find_mouths(project, compiled: dict, client, *, slides: Optional[list] = None, again: bool = False, log=print) -> int:
    """Find the speaker's mouth in every drawn shot where a line is said and none is known yet. Returns how many."""
    if client is None:
        return 0
    cast, have, n = cast_of(project), dict(project.data.get("toon_mouths") or {}), 0
    for s in shots_of(compiled):
        k = s["key"]
        if s.get("talk") and not mouth_ok(s, cast):         # (a real person is in the picture: no mouth moves)
            if have.pop(k, None) is not None:
                n += 1
            continue
        if not s.get("talk") or (slides and s["slide"] not in slides) or (k in have and not again) or not path_of(project.dir, k).is_file():
            continue
        try:
            got = find_mouth(client, path_of(project.dir, k).read_bytes(), speaker_of(s, cast))
        except Exception as e:       # noqa: BLE001 - the shot keeps its clip or its still
            log(f"👄 {s['slide']}: the mouth was not found ({str(e)[:120]})")
            continue
        if got:
            have[k] = got
            n += 1
        else:
            if have.pop(k, None) is not None:
                n += 1                              # (a mouth that was in the wrong place is taken off)
            log(f"👄 {s['slide']}: the speaker's mouth is not clear in the drawing; the shot plays as it is, with no moving mouth")
    if n:
        with project.lock:
            project.data["toon_mouths"] = have
            project.data["toon_draw_v"] = int(project.data.get("toon_draw_v") or 0) + 1
        project.save()
    return n
