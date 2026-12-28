"""🖥️ Simulated demos for the explainer: a drawn app window that plays like the real thing.

A real demo needs a recording: a sign-in, a site that lets an automated browser in, and a page that shows
nothing private. The user (2026-12-15, after Grok refused every sign-in in the demo Chrome): "instead of
having to record an actual demo, can we simulate and show graphical windows ... I don't want to have to
create actual web site app demos but simulate them in graphics that are of a similar experience of the real
thing."

One slide's simulated demo is a SPEC: the app (its name, logo, address, colours) and a list of timed steps
(show a screen, glide and click, type, send, a streamed reply, log lines, a progress bar ...). Claude writes
the spec from the slide's words and the user's note; `clean_spec` checks it and gives every step its clock.
The page's player (static/explainer/appdemo.js) draws the window from the spec as a pure function of the
video time, so the preview and every render worker show the same frame.

Only the standard library is imported at load.
"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path
from typing import Optional

ASSET_DIR = Path(__file__).resolve().parent / "static" / "explainer"
STORE = "app_demos"
WRITE_MAX_TOKENS = 12000

# The clocks the player uses (appdemo.js reads them from each step: none is repeated there).
GLIDE = 0.55            # the cursor's way to a button, before the click
FADE = 0.30             # a screen coming on
TYPE_CPS = 20.0         # typed letters a second (faster when the words leave less time)
TYPE_CPS_MAX = 60.0
REPLY_WAIT = 0.6        # the three dots before a reply starts
REPLY_CPS = 55.0        # a streamed reply
LINE_GAP = 0.45         # between two log lines
GAP = 0.12              # a step ends this long before the next starts
MIN_STEP = 0.25
MAX_STEPS = 40
KINDS = ("signin", "chat", "form", "build", "site", "table", "phone", "mail")
DOES = ("screen", "click", "type", "send", "reply", "log", "add", "progress", "close", "highlight", "toast", "suggest")
BUILTIN = ("input", "send")

# Where the window sits on the 1920x1080 stage.
WINDOW_FULL = (120, 56, 1680, 968)
WINDOW_PIP = (56, 56, 1200, 968)       # a corner presenter keeps the bottom right
CAPTION_PIP = (1296, 96, 568, 560)     # the step's caption, above her
PIP_ZONE = (1296, 694, 544, 306)
INSET = 28
# A tweet or a post stays the picture (Christian, 2026-12-21, episode ld-23d0562794). The simulated demo
# is a corner inset, at most a quarter of the frame, never a half. 680x400 is about 13% of 1920x1080.
FRAME_W, FRAME_H = 1920, 1080
INSET_MAX_SHARE = 0.25
INSET_W, INSET_H = 680, 400
INSET_MARGIN = 56
# Presenter boxes on the stage (the same places explainer_video gives them). A pip on a laptop or a
# monitor fills the larger device box, still in the bottom-right corner.
_PRESENTER_BOX = {
    "full": (0, 0, 1920, 1080),
    "left": (0, 0, 800, 1080),
    "right": (1120, 0, 800, 1080),
    "pip": PIP_ZONE,
    "pip-off": (80, 694, 544, 306),
    "center-large": (192, 108, 1536, 864),
}
_PIP_DEVICE = (1204, 604, 652, 416)
_TWEET_RE = re.compile(r"\bxpost\b|post-fill|data-post=|has-post", re.I)
TWEET_SCENE_NOTE = (
    "TWEET SCENE: the post is the primary picture, a large X post card (class skeleton xpost, about 700px wide). "
    "Do not set data-kind=\"demo\" and do not cover the post. Leave the bottom-right corner clear: a simulated "
    "demo of a product in this beat is a small inset the app draws there."
)
_XPOST_CARD = (
    '<div class="card" style="position:absolute; left:140px; top:160px; width:1000px">'
    '<div class="skeleton xpost"><div class="sk-avatar"></div>'
    '<div class="sk-line"></div><div class="sk-line"></div><div class="sk-line"></div></div></div>'
)

SCHEMA = {"type": "object", "additionalProperties": False, "required": ["idea", "spec"],
          "properties": {"idea": {"type": "string"}, "spec": {"type": "string"}}}

GUIDE = """TASK: WRITE ONE SIMULATED APP DEMO
The video shows a drawn app window in place of a screen recording. You write what happens in it, step by
step, timed to the narration. The app draws it: a real-looking window, a cursor that glides and clicks,
letters typed one by one, replies that stream in. Viewers should feel they watch the real product in use.

Answer with JSON: {"idea": one sentence saying what the demo shows, "spec": a JSON STRING holding the spec}.

THE SPEC
{"app": {"name": "Grok", "brand": "grok", "url": "grok.com", "theme": "dark", "accent": "#f5b83d"},
 "steps": [ ... ]}
- app.name: the product's real name. app.brand: its lowercase key for the logo ("grok", "chatgpt",
  "claude", "github", "notion" ...), "" for an invented or private app. app.url: the address shown in the
  address bar. theme: "dark" or "light", as the real product looks. accent: its button colour.

EVERY STEP has "t" (seconds from the start of this slide, when the action BEGINS) and "do". Optional on any
step: "caption" (2 to 6 words that name the action for the viewer, such as "Create the bot").
- {"do":"screen","screen":{...}}  the window shows this screen (replaces the one before). Screens:
    {"kind":"signin","heading":"Sign in to Grok","fields":[{"id":"email","label":"Email"},
       {"id":"password","label":"Password","secret":true}],"buttons":[{"id":"signin","label":"Sign in","primary":true}],
       "providers":[{"id":"x","label":"Continue with X"}]}
    {"kind":"chat","title":"Homeschool","sidebar":{"heading":"Bots","items":[{"id":"hs","label":"Homeschool","active":true}],
       "button":{"id":"new","label":"New bot"}},"messages":[{"from":"user","text":"..."},{"from":"bot","text":"..."}],
       "placeholder":"Ask anything"}        (its message box has the id "input", its send button "send")
    {"kind":"form","over":true,"heading":"Create a bot","fields":[{"id":"name","label":"Name"},
       {"id":"rules","label":"Instructions","multiline":true}],"buttons":[{"id":"cancel","label":"Cancel"},
       {"id":"create","label":"Create","primary":true}]}      ("over": a dialog on top of the screen before)
    {"kind":"build","title":"Building the site","files":["index.html","lessons/physics.html"],"lines":[]}
    {"kind":"site","url":"oursite.com","title":"Our School","nav":["Today","Lessons","Reports"],
       "heading":"Good morning","cards":[{"id":"c1","title":"Physics","text":"Lesson 4 of 144"}]}
    {"kind":"table","title":"Status","columns":["Child","Today","Stars"],"rows":[["Daughter","3 of 4 done","12"]]}
    {"kind":"phone","title":"Family","subtitle":"4 people","messages":[{"from":"them","name":"Sis","text":"Are we still on for 5?"},
       {"from":"user","text":"Yes! Bring the pie."}],"placeholder":"iMessage","suggestions":["I","The","Thanks"]}
       A PHONE: a text-message thread as it looks on a phone, with the phone around it, the status bar, the person's
       or group's name on top, grey bubbles on the left (theirs, with "name" in a group) and coloured ones on the
       right (the user's), the message box (id "input", send button "send") and the keyboard with its row of three
       suggested words (ids "sug1", "sug2", "sug3"). USE THIS for anything the narration says happens in a text
       message, a group text or a messaging app on a phone.
    {"kind":"mail","account":"mom@example.com","folders":[{"id":"inbox","label":"Inbox","count":3,"active":true},
       {"id":"sent","label":"Sent"},{"id":"junk","label":"Junk","count":12}],"heading":"Inbox",
       "rows":[{"id":"m1","from":"Dr. Patel's office","subject":"Your appointment","preview":"See you Tuesday at 10.","time":"9:12 AM","unread":true}],
       "open":{"from":"Dr. Patel's office","subject":"Your appointment","time":"9:12 AM","body":"See you Tuesday at 10."},
       "notice":"Messages in Junk are deleted after 30 days"}
       AN EMAIL APP: the folder list on the left (with counts), the message list (sender, subject, a line of
       preview, the time, a dot when unread), and the open message on the right when "open" is given. "notice" is
       the app's own grey line over the list. USE THIS for anything the narration says happens in email: an inbox,
       a junk or spam folder, opening or sorting mail. A click on a folder changes nothing by itself: the next
       step is a "screen" with that folder active and its rows.
- {"do":"click","target":"<id>"}     the cursor glides to that button, field, list item or card and clicks.
                                    A click changes nothing by itself: the NEXT step shows the result.
- {"do":"type","target":"<id>","text":"..."}   letters appear in that field (or the chat's "input").
- {"do":"send"}                      the cursor clicks send: the typed message joins the chat as the user's.
- {"do":"reply","text":"...","steps":["Reading the lesson plan","Writing 12 pages"]}
                                    the bot answers: three dots, the optional work steps tick off, then the text streams.
- {"do":"log","lines":["Created index.html","Tests passed"]}   lines appear one by one (a build screen's log,
                                    or under the bot's last message in a chat).
- {"do":"add","list":"sidebar","item":{"id":"hs","label":"Homeschool","active":true}}   a new item appears in the side list.
- {"do":"progress","label":"Building","to":100}    a progress bar runs to that percent until the next step.
- {"do":"close"}                     closes the dialog that is over the screen.
- {"do":"highlight","target":"<id>"} a ring around that thing while it is spoken about.
- {"do":"toast","text":"Bot created"}  a short notice at the top.
- {"do":"suggest","words":["everyone","all","you"]}   (phone only) the keyboard's three suggested words change to
                                    these, as the phone guesses the next word. A click on "sug1", "sug2" or "sug3"
                                    then puts that word into the message box.

RULES
1. Follow the narration. You get every spoken word with its second. Put each action where its words are
   said; an action that takes time (typing, a reply) starts early enough to be done when the next begins.
2. The first step is a "screen" at t 0. When a demo on the slide before is given, start on ITS last screen,
   as it ended: the two slides must read as one continuous session.
3. Show what the user's note and the narration say happened. Do not invent results, numbers, names of
   people or features the product does not have. Children are never named: use "Daughter", "Son".
4. No real passwords, emails, phone numbers or keys: an email field gets a made-up address at example.com,
   a secret field any text (it is drawn as dots).
5. Text on screen is short and exact: what a person would really type, what the product would really answer,
   in at most 240 characters a message. Never copy an instruction or a production note onto the screen.
6. 4 to 14 steps for a slide. Give typing about 1 second per 20 letters and a reply about 1 second per 55.
   Leave the last second of the slide still.
7. Every "target" is the id of something on the screen at that moment.
8. LOOK LIKE THE REAL THING. Pick the screen that IS the app the narration names: a text message is a phone, email
   is an email app, a chatbot is a chat, a web page is a site. Fill it like a real, used app: an inbox has 5 to 8
   believable messages from different senders with times, a thread has 2 to 4 earlier messages, a junk folder has
   junk. Never an empty app with one item, and never grey placeholder bars.
"""


# ---------------------------------------------------------------------------
# The spec: checked, and every step given its clock
# ---------------------------------------------------------------------------
def _s(v, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()[:limit]


def _id(v) -> str:
    return re.sub(r"[^A-Za-z0-9_-]", "", str(v or ""))[:40]


def _color(v, default: str) -> str:
    v = str(v or "").strip()
    return v if re.fullmatch(r"#[0-9a-fA-F]{6}", v) else default


def _items(rows, *, limit: int = 12, text_key: str = "label", extra: tuple = ()) -> list:
    out = []
    for k, r in enumerate(rows or []):
        if isinstance(r, str):
            r = {text_key: r}
        if not isinstance(r, dict):
            continue
        text = _s(r.get(text_key), 80)
        if not text:
            continue
        item = {"id": _id(r.get("id")) or f"i{k + 1}", text_key: text}
        for key in extra:
            if key in ("active", "primary", "secret", "multiline"):
                if r.get(key):
                    item[key] = True
            elif r.get(key) not in (None, ""):
                item[key] = _s(r.get(key), 400)
        out.append(item)
        if len(out) >= limit:
            break
    return out


def clean_screen(raw) -> dict:
    """One screen, with only what the player draws. Raises ValueError for a screen it cannot draw."""
    if not isinstance(raw, dict):
        raise ValueError("a screen step needs a screen")
    kind = str(raw.get("kind") or "").strip().lower()
    if kind not in KINDS:
        raise ValueError(f"screen kind '{kind}' is not one of {', '.join(KINDS)}")
    out = {"kind": kind}
    if kind == "signin":
        out["heading"] = _s(raw.get("heading"), 80) or "Sign in"
        out["fields"] = _items(raw.get("fields"), limit=4, extra=("value", "secret"))
        out["buttons"] = _items(raw.get("buttons"), limit=3, extra=("primary",))
        out["providers"] = _items(raw.get("providers"), limit=4)
    elif kind == "chat":
        out["title"] = _s(raw.get("title"), 80)
        side = raw.get("sidebar") if isinstance(raw.get("sidebar"), dict) else {}
        button = side.get("button") if isinstance(side.get("button"), dict) else {}
        out["sidebar"] = {"heading": _s(side.get("heading"), 40),
                          "items": _items(side.get("items"), limit=9, extra=("active",)),
                          "button": ({"id": _id(button.get("id")) or "new", "label": _s(button.get("label"), 40)}
                                     if _s(button.get("label"), 40) else None)}
        msgs = []
        for m in raw.get("messages") or []:
            if isinstance(m, dict) and _s(m.get("text"), 600):
                msgs.append({"from": "user" if str(m.get("from")) == "user" else "bot", "text": _s(m.get("text"), 600)})
        out["messages"] = msgs[-8:]
        out["placeholder"] = _s(raw.get("placeholder"), 60) or "Message"
    elif kind == "form":
        out["over"] = bool(raw.get("over"))
        out["heading"] = _s(raw.get("heading"), 80)
        out["fields"] = _items(raw.get("fields"), limit=5, extra=("value", "secret", "multiline"))
        out["buttons"] = _items(raw.get("buttons"), limit=3, extra=("primary",))
    elif kind == "build":
        out["title"] = _s(raw.get("title"), 80)
        out["files"] = [_s(f, 60) for f in (raw.get("files") or []) if _s(f, 60)][:10]
        out["lines"] = [_s(x, 110) for x in (raw.get("lines") or []) if _s(x, 110)][:10]
    elif kind == "site":
        out["url"] = _s(raw.get("url"), 80)
        out["title"] = _s(raw.get("title"), 60)
        out["nav"] = [_s(n, 30) for n in (raw.get("nav") or []) if _s(n, 30)][:6]
        out["heading"] = _s(raw.get("heading"), 90)
        out["cards"] = _items(raw.get("cards"), limit=6, text_key="title", extra=("text",))
    elif kind == "phone":
        out["title"] = _s(raw.get("title"), 40) or "Messages"
        out["subtitle"] = _s(raw.get("subtitle"), 40)
        msgs = []
        for m in raw.get("messages") or []:
            if isinstance(m, dict) and _s(m.get("text"), 300):
                msgs.append({"from": "user" if str(m.get("from")) == "user" else "them", "name": _s(m.get("name"), 24), "text": _s(m.get("text"), 300)})
        out["messages"] = msgs[-7:]
        out["placeholder"] = _s(raw.get("placeholder"), 30) or "iMessage"
        out["suggestions"] = ([_s(w, 16) for w in (raw.get("suggestions") or []) if _s(w, 16)] + ["I", "The", "Thanks"])[:3]
    elif kind == "mail":
        out["account"] = _s(raw.get("account"), 60)
        out["folders"] = _items(raw.get("folders"), limit=8, extra=("active", "count")) or [{"id": "inbox", "label": "Inbox", "active": True}]
        out["heading"] = _s(raw.get("heading"), 40) or next((f["label"] for f in out["folders"] if f.get("active")), "Inbox")
        rows = []
        for n, r in enumerate(raw.get("rows") or []):
            if isinstance(r, dict) and (_s(r.get("from"), 40) or _s(r.get("subject"), 90)):
                rows.append({"id": _id(r.get("id")) or f"m{n + 1}", "from": _s(r.get("from"), 40), "subject": _s(r.get("subject"), 90),
                             "preview": _s(r.get("preview"), 120), "time": _s(r.get("time"), 14), "unread": bool(r.get("unread"))})
        out["rows"] = rows[:9]
        op = raw.get("open") if isinstance(raw.get("open"), dict) else None
        out["open"] = ({"from": _s(op.get("from"), 40), "subject": _s(op.get("subject"), 90), "time": _s(op.get("time"), 14),
                        "body": _s(op.get("body"), 600)} if op and (_s(op.get("subject"), 90) or _s(op.get("body"), 600)) else None)
        out["notice"] = _s(raw.get("notice"), 110)
    elif kind == "table":
        out["title"] = _s(raw.get("title"), 80)
        out["columns"] = [_s(c, 30) for c in (raw.get("columns") or []) if _s(c, 30)][:5]
        rows = []
        for r in raw.get("rows") or []:
            if isinstance(r, (list, tuple)) and r:
                rows.append([_s(c, 60) for c in r][:max(1, len(out["columns"]) or 5)])
        out["rows"] = rows[:8]
    return out


def screen_ids(screen: Optional[dict]) -> set:
    """Everything on a screen a step may point at."""
    if not screen:
        return set()
    ids = set()
    for key in ("fields", "buttons", "providers", "cards"):
        ids |= {i["id"] for i in screen.get(key) or []}
    side = screen.get("sidebar") or {}
    ids |= {i["id"] for i in side.get("items") or []}
    if side.get("button"):
        ids.add(side["button"]["id"])
    if screen.get("kind") == "chat":
        ids |= set(BUILTIN)
    if screen.get("kind") == "phone":
        ids |= set(BUILTIN) | {"sug1", "sug2", "sug3"}
    if screen.get("kind") == "mail":
        ids |= {i["id"] for i in screen.get("folders") or []} | {r["id"] for r in screen.get("rows") or []}
    return ids


def clean_spec(raw, dur: float) -> dict:
    """The spec as the player gets it: {"app", "steps": [{"t", "dur", "do", ...}]}, steps in order, each with the
    seconds it takes, none past the slide's end. Raises ValueError with a reason the writer can act on."""
    if isinstance(raw, str):
        try:
            raw = json.loads(raw)
        except ValueError as e:
            raise ValueError(f"the spec is not JSON ({e})")
    if not isinstance(raw, dict):
        raise ValueError("the spec is not an object")
    dur = max(1.0, float(dur))
    app = raw.get("app") if isinstance(raw.get("app"), dict) else {}
    theme = "light" if str(app.get("theme") or "").lower() == "light" else "dark"
    out_app = {"name": _s(app.get("name"), 40) or "App", "brand": _id(str(app.get("brand") or "").lower()),
               "url": _s(app.get("url"), 80), "theme": theme,
               "accent": _color(app.get("accent"), "#4f8cff")}
    rows = [r for r in (raw.get("steps") or []) if isinstance(r, dict)]
    if not rows:
        raise ValueError("the spec has no steps")

    def clock(r):
        try:
            return float(r.get("t") or 0)
        except (TypeError, ValueError):
            return 0.0
    rows = sorted(rows, key=clock)[:MAX_STEPS]
    steps, base, over, t_last = [], None, None, -1.0
    for k, r in enumerate(rows):
        do = str(r.get("do") or "").strip().lower()
        if do not in DOES:
            raise ValueError(f"step {k + 1}: '{do}' is not one of {', '.join(DOES)}")
        t = min(max(clock(r), 0.0, t_last + MIN_STEP if steps else 0.0), max(0.0, dur - MIN_STEP))
        step = {"t": round(t, 3), "do": do}
        cap = _s(r.get("caption"), 48)
        if cap:
            step["caption"] = cap
        now = over or base
        if do == "screen":
            scr = clean_screen(r.get("screen"))
            if scr["kind"] == "form" and scr.get("over") and base:
                over = scr
            else:
                scr.pop("over", None)
                base, over = scr, None
            step["screen"] = scr
        elif not base:
            raise ValueError("the first step must be a screen")
        elif do in ("click", "type", "highlight"):
            target = _id(r.get("target"))
            if target not in screen_ids(now):
                raise ValueError(f"step {k + 1}: nothing with the id '{target}' is on the screen then "
                                 f"(there: {', '.join(sorted(screen_ids(now))) or 'nothing'})")
            step["target"] = target
            if do == "type":
                text = _s(r.get("text"), 400)
                if not text:
                    raise ValueError(f"step {k + 1}: a type step needs text")
                step["text"] = text
        elif do == "send":
            if (now or {}).get("kind") not in ("chat", "phone"):
                raise ValueError(f"step {k + 1}: send works on a chat or a phone screen")
        elif do == "suggest":
            if (now or {}).get("kind") != "phone":
                raise ValueError(f"step {k + 1}: suggest works on a phone screen")
            step["words"] = [_s(w, 16) for w in (r.get("words") or []) if _s(w, 16)][:3]
            if not step["words"]:
                raise ValueError(f"step {k + 1}: a suggest step needs words")
        elif do == "reply":
            if (now or {}).get("kind") != "chat":
                raise ValueError(f"step {k + 1}: reply works on a chat screen")
            step["text"] = _s(r.get("text"), 600)
            step["steps"] = [_s(x, 70) for x in (r.get("steps") or []) if _s(x, 70)][:5]
            if not step["text"] and not step["steps"]:
                raise ValueError(f"step {k + 1}: a reply needs text")
        elif do == "log":
            step["lines"] = [_s(x, 110) for x in (r.get("lines") or []) if _s(x, 110)][:8]
            if not step["lines"]:
                raise ValueError(f"step {k + 1}: a log step needs lines")
        elif do == "add":
            item = r.get("item") if isinstance(r.get("item"), dict) else {}
            got = _items([item], extra=("active",))
            if not got or (base or {}).get("kind") != "chat":
                raise ValueError(f"step {k + 1}: add puts a labelled item in a chat screen's side list")
            step["item"] = got[0]
            base = {**base, "sidebar": {**base["sidebar"], "items": list(base["sidebar"]["items"]) + [got[0]]}}
        elif do == "progress":
            step["label"] = _s(r.get("label"), 50)
            try:
                step["to"] = max(0.0, min(100.0, float(r.get("to") if r.get("to") is not None else 100)))
            except (TypeError, ValueError):
                step["to"] = 100.0
        elif do == "close":
            over = None
        elif do == "toast":
            step["text"] = _s(r.get("text"), 80)
            if not step["text"]:
                raise ValueError(f"step {k + 1}: a toast needs text")
        steps.append(step)
        t_last = t
    if steps[0]["do"] != "screen":
        raise ValueError("the first step must be a screen")
    steps[0]["t"] = 0.0
    for k, st in enumerate(steps):
        room = (steps[k + 1]["t"] if k + 1 < len(steps) else dur) - st["t"] - GAP
        room = max(MIN_STEP - GAP, room)
        do = st["do"]
        if do == "screen":
            want = FADE
        elif do in ("click", "send"):
            want = GLIDE
        elif do == "type":
            want = max(0.3, len(st["text"]) / TYPE_CPS)
            if want > room:
                want = max(len(st["text"]) / TYPE_CPS_MAX, room)
        elif do == "reply":
            ticks = len(st["steps"]) * LINE_GAP
            want = REPLY_WAIT + ticks + len(st["text"]) / REPLY_CPS
            st["wait"] = REPLY_WAIT
            st["ticks"] = round(ticks, 3)
        elif do == "log":
            want = len(st["lines"]) * LINE_GAP
        elif do == "progress":
            want = max(0.5, room)
        elif do == "highlight":
            want = max(0.8, min(2.5, room))
        elif do == "toast":
            want = 2.4
        else:
            want = 0.3
        if do not in ("toast", "highlight"):
            want = min(want, max(0.12, room))
        if do == "reply" and want < st["wait"] + st["ticks"] + 0.2:      # little room: the answer still streams
            st["wait"] = round(min(st["wait"], want * 0.2), 3)
            st["ticks"] = round(min(st["ticks"], want * 0.3), 3)
        st["dur"] = round(max(0.05, want), 3)
    return {"app": out_app, "steps": steps}


def last_screen(spec: dict) -> dict:
    """The app as a demo leaves it: its base screen at the end (side list additions and sent messages in)."""
    base, typed = None, ""
    for st in (spec or {}).get("steps") or []:
        do = st.get("do")
        if do == "screen" and not (st["screen"].get("kind") == "form" and st["screen"].get("over")):
            base = json.loads(json.dumps(st["screen"]))
            typed = ""
        elif not base:
            continue
        elif do == "add" and base.get("kind") == "chat":
            if st["item"].get("active"):
                for it in base["sidebar"]["items"]:
                    it.pop("active", None)
            base["sidebar"]["items"].append(dict(st["item"]))
        elif do == "type" and st.get("target") == "input":
            typed = st.get("text") or ""
        elif do == "send" and base.get("kind") == "chat" and typed:
            base["messages"].append({"from": "user", "text": typed})
            typed = ""
        elif do == "reply" and base.get("kind") == "chat":
            base["messages"].append({"from": "bot", "text": st.get("text") or "; ".join(st.get("steps") or [])})
        elif do == "log" and base.get("kind") == "build":
            base["lines"] = (list(base.get("lines") or []) + list(st.get("lines") or []))[-10:]
    return base or {}


# ---------------------------------------------------------------------------
# The store: project.data["app_demos"][slide id]
# ---------------------------------------------------------------------------
def demos_of(data: Optional[dict]) -> dict:
    """{slide id: {"spec", "idea", "made", "on", "notes", "cost"}} for the simulated demos of a project."""
    raw = (data or {}).get(STORE) if isinstance(data, dict) else None
    return {str(k): dict(v) for k, v in (raw or {}).items()
            if isinstance(v, dict) and isinstance(v.get("spec"), dict) and v["spec"].get("steps")}


def save_demo(project, sid: str, rec: dict) -> dict:
    with project.lock:
        store = dict(project.data.get(STORE) or {})
        store[str(sid)] = rec
        project.data[STORE] = store
        project.save()
    return rec


def remove_demo(project, sid: str) -> bool:
    with project.lock:
        store = dict(project.data.get(STORE) or {})
        had = store.pop(str(sid), None) is not None
        if had:
            project.data[STORE] = store
            project.save()
    return had


def set_on(project, sid: str, on: bool) -> bool:
    """Play this slide's simulated demo, or not (it is kept either way). True when one is there."""
    with project.lock:
        store = dict(project.data.get(STORE) or {})
        rec = store.get(str(sid))
        if not isinstance(rec, dict) or not isinstance(rec.get("spec"), dict):
            return False
        if bool(rec.get("on", True)) != bool(on):
            store[str(sid)] = {**rec, "on": bool(on)}
            project.data[STORE] = store
            project.save()
    return True


# One demo on a slide, in a spot of its own (user, 2026-12-21, of a slide that played a simulated demo and a
# recorded one together, the simulated one over the post: "sim demos can be put anywhere -- same as regular demo
# but not on both screens"). A simulated demo has a `place`: "" is Auto (the whole window; on a post, the right
# half beside the post), "full" is the whole window, any other spot is where the Arrange panel's Demo row put
# it. A recorded clip on the same slide plays instead of it; `settle` makes that one or the other for good.
DEMO_SPOTS = ("upper-left", "middle-left", "lower-left", "upper-right", "middle-right", "lower-right",
              "left-half", "right-half", "left-tall", "right-tall", "full")
POST_SPOT = "right-half"            # on a post: the post is on the left, the demo on the right
RECORDED_LABEL = "\U0001F916 Demo"      # (explainer_video.DEMO_CLIP_LABEL: a recording the Demo tab made)


def place_of(rec: Optional[dict]) -> str:
    place = str((rec or {}).get("place") or "")
    return place if place in DEMO_SPOTS else ""


def set_place(project, sid: str, place: str) -> bool:
    """Where this slide's simulated demo plays: one of DEMO_SPOTS, or "" for Auto. True when one is there."""
    place = str(place or "")
    if place and place not in DEMO_SPOTS:
        raise ValueError("Pick one of the spots for the demo.")
    with project.lock:
        store = dict(project.data.get(STORE) or {})
        rec = store.get(str(sid))
        if not isinstance(rec, dict) or not isinstance(rec.get("spec"), dict):
            return False
        rec = dict(rec)
        if place:
            rec["place"] = place
        else:
            rec.pop("place", None)
        store[str(sid)] = rec
        project.data[STORE] = store
        project.save()
    return True


def spot_window(place: str) -> list:
    """The window's box in a spot: the spot's own area (a half keeps its margins)."""
    if place == "full":
        return list(WINDOW_FULL)
    import explainer_video as xv
    return [int(v) for v in xv.spot_inner(place)]


def clips_on(data: Optional[dict]) -> dict:
    """{slide id: clip record} for the ready clips that sit on a slide."""
    yt = (data or {}).get("youtube") if isinstance(data, dict) else None
    out = {}
    for c in (yt or {}).get("clips") or [] if isinstance(yt, dict) else []:
        if isinstance(c, dict) and c.get("slide") and c.get("status") == "ready":
            out[str(c["slide"])] = c
    return out


def settle(project, compiled: Optional[dict] = None) -> dict:
    """One demo on a slide. Where a simulated demo that is on and a clip share a slide, the one made last
    stays: an older simulated demo is turned off (it is kept), an older recorded demo comes off the slide (it
    stays in the clip list). A recorded demo with no spot of its own on a post goes to the right half, beside
    the post. Writes only when something changes: {"sim_off": [...], "clip_off": [...], "placed": [...]}."""
    out = {"sim_off": [], "clip_off": [], "placed": [], "post_video": [], "framed": []}
    data = getattr(project, "data", None) or {}
    clips = clips_on(data)
    if not clips:
        return out
    with project.lock:
        store = dict(project.data.get(STORE) or {})
        yt = dict(project.data.get("youtube") or {})
        rows = [dict(c) if isinstance(c, dict) else c for c in yt.get("clips") or []]
        for sid, clip in clips.items():
            rec = store.get(sid)
            row = next((c for c in rows if isinstance(c, dict) and c.get("id") == clip.get("id")), None)
            if row is None:
                continue
            if isinstance(rec, dict) and isinstance(rec.get("spec"), dict) and rec.get("on", True):
                recorded = str(row.get("label") or "").startswith(RECORDED_LABEL)
                if recorded and float(rec.get("made") or 0) > float(row.get("created") or 0):
                    row["slide"] = ""
                    out["clip_off"].append(sid)
                    continue
                store[sid] = {**rec, "on": False}
                out["sim_off"].append(sid)
            # 🎬 The post's own video beats a recording of the post's page (the user, 2026-12-21: "if the posts has
            # a video in it it should show the video in its own window and take the post as a quote on the same
            # scene"): the video the app pulled from that post goes on the slide, the recording stays in the list.
            if compiled is not None and str(row.get("label") or "").startswith(RECORDED_LABEL) and row.get("slide") == sid:
                try:
                    import explainer_postshots as _ps
                    shown = _ps._POST_ID_RE.search(section_html(compiled, sid))
                    vid = _ps.post_video_clips(project.data).get(shown.group(1)) if shown else None
                    mine = next((c for c in rows if isinstance(c, dict) and vid and c.get("id") == vid.get("id")), None)
                    if mine is not None and not mine.get("slide"):
                        tall = float(mine.get("height") or 0) > float(mine.get("width") or 0)
                        # (a portrait video fills the left half's framed pane: rounded corners, clear of the
                        # frame's edges; a wide one has the framed 16:9 window there)
                        mine["slide"], mine["place"] = sid, ("left-panel" if tall else _ps.POST_VIDEO_PLACE)
                        row["slide"] = ""
                        out.setdefault("post_video", []).append(sid)
                        continue
                except Exception:  # noqa: BLE001 - the recording stays
                    pass
            # (a post's own video that fills a bare half beside its quote is framed: the user, 2026-12-21)
            try:
                import explainer_postshots as _ps2
                if (row.get("slide") == sid and row.get("place") in ("left-half", "right-half")
                        and row.get("id") in {c.get("id") for c in _ps2.post_video_clips(project.data).values()}):
                    row["place"] = "left-panel" if row["place"] == "left-half" else "right-panel"
                    out.setdefault("framed", []).append(sid)
            except Exception:  # noqa: BLE001
                pass
            if (compiled is not None and not row.get("place") and str(row.get("label") or "").startswith(RECORDED_LABEL)):
                m = next((x for x in compiled.get("slides") or [] if str(x.get("id")) == sid), None)
                if m is not None and shows_post(compiled, m, project) and not presenter_boxes(compiled, m):
                    row["place"] = POST_SPOT
                    out["placed"].append(sid)
        if any(out.values()):
            project.data[STORE] = store
            yt["clips"] = rows
            project.data["youtube"] = yt
            project.save()
    return out


def set_tag(project, on: bool) -> None:
    """The small "Simulated" tag in the window's corner, for the whole video."""
    with project.lock:
        if bool(project.data.get("app_demo_tag")) != bool(on):
            project.data["app_demo_tag"] = bool(on)
            project.save()


def set_spec(project, sid: str, spec, *, idea: str = "", note: str = "") -> dict:
    """Put a spec on a slide by hand (no Claude call): checked against the slide's length first."""
    compiled = project.compile()
    m = next((x for x in compiled.get("slides") or [] if str(x.get("id")) == str(sid)), None)
    if m is None:
        raise ValueError("That slide is not in this version.")
    clean = clean_spec(spec, float(m["t1"]) - float(m["t0"]))
    before = demos_of(project.data).get(str(sid)) or {}
    rec = {"spec": clean, "idea": _s(idea, 300) or before.get("idea") or "", "made": time.time(), "on": True,
           "cost": before.get("cost") or 0.0,
           "notes": (list(before.get("notes") or []) + ([_s(note, 300)] if _s(note, 300) else []))[-8:]}
    return save_demo(project, str(sid), rec)


def playing(project, compiled: dict) -> dict:
    """{slide id: its record} for the simulated demos that play in this version: made, turned on, and on a
    slide that is there (not a video slide, not on a movie or TV screen)."""
    store = demos_of(project.data)
    if not store:
        return {}
    cinema = ((compiled.get("spots") or {}).get("cinema") or {})
    clips = clips_on(project.data)
    out = {}
    for m in compiled.get("slides") or []:
        sid = str(m.get("id"))
        rec = store.get(sid)
        if not rec or not rec.get("on", True) or sid in cinema or (m.get("insert") and not m.get("new_slide")):
            continue
        if sid in clips:                    # one demo on a slide: its clip plays (see settle)
            continue
        if float(m["t1"]) - float(m["t0"]) < 1.0:
            continue
        out[sid] = rec
    return out


# ---------------------------------------------------------------------------
# In the page
# ---------------------------------------------------------------------------
def _pip_on(compiled: dict, t0: float, t1: float) -> bool:
    for w in compiled.get("host_windows") or []:
        try:
            a, b = float(w.get("t0") or 0), float(w.get("t1") or 0)
        except (TypeError, ValueError):
            continue
        if str(w.get("layout") or "") == "pip" and min(b, t1) - max(a, t0) > 0.4:
            return True
    return False


def _articles(project) -> list:
    raw = getattr(project, "data", None) or {}
    arts = raw.get("articles") if isinstance(raw, dict) else None
    if isinstance(arts, dict):
        arts = arts.get("items")
    return arts if isinstance(arts, list) else []


_SECTIONS: dict = {}            # the last pages, each split into its sections once: {(len, hash): {slide id: section}}
_SECTION_ALL_RE = re.compile(r'<section\b[^>]*>.*?</section>', re.S)
_SECTION_ID = re.compile(r'<section\b[^>]*\bid="([^"]*)"')


def section_html(compiled: dict, sid: str) -> str:
    """The compiled <section> for one slide, or ''. (The page is split once and kept: this is asked for every
    slide on every answer the app gives.)"""
    html = (compiled or {}).get("html") or ""
    if not sid or not html:
        return ""
    key = (len(html), hash(html))
    got = _SECTIONS.get(key)
    if got is None:
        got = {}
        for m in _SECTION_ALL_RE.finditer(html):
            i = _SECTION_ID.match(m.group(0))
            if i and i.group(1) not in got:
                got[i.group(1)] = m.group(0)
        while len(_SECTIONS) >= 4:
            _SECTIONS.pop(next(iter(_SECTIONS)))
        _SECTIONS[key] = got
    return got.get(str(sid), "")


def _overlap_area(a, b) -> int:
    ax, ay, aw, ah = (int(v) for v in a)
    bx, by, bw, bh = (int(v) for v in b)
    w = min(ax + aw, bx + bw) - max(ax, bx)
    h = min(ay + ah, by + bh) - max(ay, by)
    return w * h if w > 0 and h > 0 else 0


def inset_corners() -> list:
    """Corner insets, bottom-right first: that corner sits clear of a post's main text."""
    m, w, h = INSET_MARGIN, INSET_W, INSET_H
    return [
        (FRAME_W - m - w, FRAME_H - m - h, w, h),
        (FRAME_W - m - w, m, w, h),
        (m, FRAME_H - m - h, w, h),
        (m, m, w, h),
    ]


def presenter_boxes(compiled: dict, m: dict) -> list:
    """Where a presenter sits during this slide, so the inset can take another corner."""
    try:
        t0, t1 = float((m or {}).get("t0") or 0), float((m or {}).get("t1") or 0)
    except (TypeError, ValueError):
        return []
    out = []
    for w in (compiled or {}).get("host_windows") or []:
        try:
            a, b = float(w.get("t0") or 0), float(w.get("t1") or 0)
        except (TypeError, ValueError):
            continue
        if min(b, t1) - max(a, t0) <= 0.4:
            continue
        lay = str(w.get("layout") or "")
        if lay == "pip" and str(w.get("frame") or "") in ("laptop", "monitor"):
            out.append(_PIP_DEVICE)
            continue
        box = _PRESENTER_BOX.get(lay)
        if box:
            out.append(box)
    return out


def inset_window(compiled: dict, m: dict) -> tuple:
    """A quarter-screen-or-smaller corner that does not sit on the presenter."""
    hosts = presenter_boxes(compiled, m)
    best, best_hit = None, None
    for box in inset_corners():
        hit = sum(_overlap_area(box, h) for h in hosts)
        if hit == 0:
            return box
        if best_hit is None or hit < best_hit:
            best, best_hit = box, hit
    return best or inset_corners()[0]


def window_area(box) -> int:
    return max(0, int(box[2])) * max(0, int(box[3]))


def within_quarter(box) -> bool:
    """True when the window is at most a quarter of the frame and not a half-width pane."""
    return window_area(box) <= int(FRAME_W * FRAME_H * INSET_MAX_SHARE) and int(box[2]) < FRAME_W // 2


def shows_post(compiled: dict, m: dict, project=None) -> bool:
    """The slide's own picture is a post: a post card or a post's screenshot is in its markup, or a post from X is
    the article on it. Stricter than has_tweet_content, which also takes a slide whose words are near a saved
    post's (in a weekly video about one person's posts that is nearly every slide)."""
    sid = str((m or {}).get("id") or "")
    if _TWEET_RE.search(section_html(compiled, sid)):
        return True
    for item in _articles(project) if project is not None else []:
        if not isinstance(item, dict) or str(item.get("slide") or "") != sid:
            continue
        src, style, url = str(item.get("source") or ""), str(item.get("style") or ""), str(item.get("url") or "")
        if src == "x" or style in ("post", "peek") or "x.com/" in url or "twitter.com/" in url:
            return True
    return False


def has_tweet_content(compiled: dict, m: dict, project=None) -> bool:
    """The slide shows a tweet or post, or a saved post screenshot matches it, so the demo must not cover it."""
    sid = str((m or {}).get("id") or "")
    html = section_html(compiled, sid)
    blob = " ".join(str((m or {}).get(k) or "") for k in ("text", "idea", "html"))
    if _TWEET_RE.search(html) or _TWEET_RE.search(blob):
        return True
    if project is None:
        return False
    for item in _articles(project):
        if not isinstance(item, dict) or str(item.get("slide") or "") != sid:
            continue
        src, style, url = str(item.get("source") or ""), str(item.get("style") or ""), str(item.get("url") or "")
        if src == "x" or style in ("post", "peek") or "x.com/" in url or "twitter.com/" in url:
            return True
    try:
        import explainer_postshots as ps
        store = ps.shots(project)
    except Exception:  # noqa: BLE001 - no screenshots, the slide's own markup already decided
        store = {}
    if not store:
        return False
    said = str(((compiled or {}).get("said") or {}).get(sid) or (m or {}).get("spoken") or "")
    shown = " ".join(str((m or {}).get(k) or "") for k in ("idea", "text", "at", "demo"))
    return bool(ps.pick(store, said, shown))


def layout(compiled: dict, m: dict, project=None, place: str = "") -> dict:
    """Where the window (and a step's caption) sit for one slide. `inset`: the window lies over the slide,
    which stays visible under and beside it.

    `place` is the spot the user gave it (the Arrange panel's Demo row): the window is that spot. On Auto, a
    slide with a tweet or post keeps the post on the left and plays the demo in the right half (user,
    2026-12-21: "that scene will have the post image on the left and either a simulated demo or real demo or
    large quote text on the right"); with a presenter in that half, a corner inset clear of her. A slide with
    nothing under it uses the arrangement's box, the window beside a corner presenter, or the full frame."""
    if place == "full":
        return {"window": list(WINDOW_FULL), "caption": None}
    if place in DEMO_SPOTS:
        return {"window": spot_window(place), "caption": None, "inset": True, "place": place}
    if shows_post(compiled, m, project):
        box = spot_window(POST_SPOT)
        if not any(_overlap_area(box, h) for h in presenter_boxes(compiled, m)):
            return {"window": box, "caption": None, "inset": True, "place": POST_SPOT}
        return {"window": list(inset_window(compiled, m)), "caption": None, "inset": True}
    if has_tweet_content(compiled, m, project):         # (its words are near a saved post's: a small corner inset)
        return {"window": list(inset_window(compiled, m)), "caption": None, "inset": True}
    sid = str(m.get("id"))
    box = ((compiled.get("spots") or {}).get("boxes3d") or {}).get(sid)
    if isinstance(box, (list, tuple)) and len(box) == 4:
        x, y, w, h = [float(v) for v in box]
        return {"window": [int(x + INSET), int(y + INSET * 2), int(w - INSET * 2), int(h - INSET * 4)], "caption": None}
    if _pip_on(compiled, float(m["t0"]), float(m["t1"])):
        return {"window": list(WINDOW_PIP), "caption": list(CAPTION_PIP)}
    return {"window": list(WINDOW_FULL), "caption": None}


def _logo_uri(project, app: dict) -> str:
    """The product's logo as a data URI ('' when it has none: the window shows the name's first letter)."""
    key = app.get("brand") or ""
    if not key:
        return ""
    try:
        import base64
        import explainer_brands as xb
        row = getattr(xb, "_BY_KEY", {}).get(key)
        known = (project.data.get("logos") or {}).get(key)
        if not row and not known:
            return ""
        ink = "#f2f4f8" if app.get("theme") == "dark" else "#111318"
        svg = xb.brand_svg(project, key, ink, app.get("name") or key)
        if not svg:
            return ""
        return "data:image/svg+xml;base64," + base64.b64encode(svg.encode("utf-8")).decode("ascii")
    except Exception:  # noqa: BLE001 - the letter stands in
        return ""


def _inline(js: str) -> str:
    return js.replace("</", "<" + chr(92) + "/")


def page_parts(project, compiled: dict) -> dict:
    """What the video's page adds for its simulated demos: {"sims": [{id, t0, t1}], "scripts", "css"} ({} when
    none plays)."""
    live = playing(project, compiled)
    if not live:
        return {}
    rows = []
    # 🖍️ In a cartoon video a demo is drawn as a cartoon too (user, 2026-12-18: "we need cartoon style demos with
    # cartoon iPhone and cartoon email simulations"): ink outlines, flat colours, hand lettering. A demo is a cartoon
    # one when the whole video is a cartoon, or when the scene before it or after it is a cartoon scene.
    order = [x for x in (compiled.get("slides") or []) if x.get("kind") not in ("intro", "end", "video")]
    toon_all = bool(project.data.get("cartoon_all"))
    for m in compiled.get("slides") or []:
        sid = str(m.get("id"))
        rec = live.get(sid)
        if not rec:
            continue
        at = order.index(m) if m in order else -1
        beside = [order[k] for k in (at - 1, at + 1) if at >= 0 and 0 <= k < len(order)]
        toon = toon_all or any(x.get("cartoon") for x in beside)
        t0, t1 = float(m["t0"]), float(m["t1"])
        try:
            spec = clean_spec(rec["spec"], t1 - t0)        # the slide may be shorter now: its steps still fit
        except ValueError:
            continue
        placed = layout(compiled, m, project, place_of(rec))
        rows.append({"id": sid, "t0": round(t0, 3), "t1": round(t1, 3), **placed,
                     "app": {**spec["app"], "logo": _logo_uri(project, spec["app"])}, "steps": spec["steps"],
                     "tag": bool(project.data.get("app_demo_tag")), "toon": toon})
    if not rows:
        return {}
    js = (ASSET_DIR / "appdemo.js").read_text(encoding="utf-8")
    # The player reads the window and `inset`. A tweet slide is not in the hide list: its post stays visible.
    payload = _inline(json.dumps(rows))
    sims = [{"id": r["id"], "t0": r["t0"], "t1": r["t1"], **({"inset": True} if r.get("inset") else {})} for r in rows]
    return {"sims": sims,
            "scripts": f"<script>window.__APPDEMOS = {payload};</script>\n<script>{_inline(js)}</script>",
            "css": (ASSET_DIR / "appdemo.css").read_text(encoding="utf-8")
            + hide_css([r["id"] for r in rows if not r.get("inset")])}


def hide_css(ids: list) -> str:
    """The flat drawing of a slide whose simulated demo fills the frame stays hidden.

    A slide that keeps its tweet or post is not passed here: the demo is a corner inset over that picture."""
    ids = [re.sub(r"[^A-Za-z0-9_-]", "", str(i or "")) for i in ids or []]
    ids = [i for i in ids if i]
    return ("\n" + ", ".join(f"#slides section#{i}" for i in ids) + " { opacity: 0 !important; }\n") if ids else ""


def keep_tweet_scenes(plan: dict, store: dict) -> dict:
    """A planned demo whose words match a saved post screenshot stays a tweet scene.

    The post is the picture. A simulated demo of a product in that beat is a corner inset, not its own scene.
    `store` is explainer_postshots' {status id: record}. The plan is returned unchanged when none match."""
    import explainer_postshots as ps
    slides = list((plan or {}).get("slides") or [])
    out, changed = [], False
    for s in slides:
        if not isinstance(s, dict) or str(s.get("kind") or "").lower() != "demo":
            out.append(s)
            continue
        said = " ".join(str(s.get(k) or "") for k in ("idea", "at", "spoken", "demo"))
        got = ps.pick(store or {}, said, said)
        if not got:
            out.append(s)
            continue
        s = dict(s)
        s["kind"] = "slide"
        s["tweet"] = str(got)
        s["demo"] = ""
        idea = str(s.get("idea") or "").strip()
        if "TWEET SCENE:" not in idea:
            s["idea"] = (idea + " " + TWEET_SCENE_NOTE).strip()
        out.append(s)
        changed = True
    if not changed:
        return plan
    return {**(plan or {}), "slides": out}


def compose_tweet_section(raw: str, entry: Optional[dict] = None) -> str:
    """A section the plan kept as a tweet scene is not written as a demo-only scene.

    data-kind becomes slide, the demo-only note comes off, and a post card is the primary picture when
    the section does not already show one."""
    if not (entry or {}).get("tweet") or not raw:
        return raw
    raw = raw.replace('data-kind="demo"', 'data-kind="slide"', 1)
    raw = re.sub(r'\sdata-demo="[^"]*"', "", raw, count=1)
    if not _TWEET_RE.search(raw):
        raw = raw.replace("</section>", _XPOST_CARD + "</section>", 1)
    return raw


# ---------------------------------------------------------------------------
# Claude writes one
# ---------------------------------------------------------------------------
def _typed(spec: dict) -> list:
    """What a demo's user types and sends: the part of it a viewer remembers."""
    out = []
    for st in (spec or {}).get("steps") or []:
        if st.get("do") == "type" and _s(st.get("text"), 120):
            out.append(_s(st.get("text"), 120))
    return out[:3]


def others_of(project, compiled: dict, sid: str, skip=()) -> list:
    """The video's other simulated demos, in order: [{"id", "idea", "typed"}]. The writer is shown them so
    that each demo shows its own slide's point (user, 2026-12-16: "the demo simulation keeps adding the same
    animation for different scenes - it needs to be relevent to the script in the scene"). `skip`: slides of
    this same run that are about to be written again."""
    store = demos_of(project.data)
    out = []
    for m in compiled.get("slides") or []:
        k = str(m.get("id"))
        rec = store.get(k)
        if k == str(sid) or k in skip or not rec or not rec.get("on", True):
            continue
        out.append({"id": k, "idea": _s(rec.get("idea"), 220), "typed": _typed(rec.get("spec") or {})})
    return out[-12:]


def demo_request(project, compiled: dict, sid: str) -> dict:
    """What the writer is told about one slide: {"id", "dur", "spoken", "words", "before", "after", "note",
    "prev"} (prev: the demo on the slide before, when one plays there)."""
    import explainer_freescene as _free
    req = _free.scene_request(project, compiled, sid)
    slides = list(compiled.get("slides") or [])
    k = next(i for i, m in enumerate(slides) if str(m.get("id")) == str(sid))
    store = demos_of(project.data)
    prev = None
    for m in reversed(slides[:k]):
        if m.get("insert") and not m.get("new_slide"):
            continue
        rec = store.get(str(m.get("id")))
        if rec and rec.get("on", True):
            prev = {"id": str(m.get("id")), "app": rec["spec"].get("app") or {}, "screen": last_screen(rec["spec"])}
        break
    return {"id": req["id"], "dur": req["dur"], "spoken": req["spoken"], "words": req["words"],
            "before": req["before"], "after": req["after"], "note": _s(slides[k].get("demo"), 180), "prev": prev}


def task_text(req: dict, *, notes: str = "", old: Optional[dict] = None, error: str = "") -> str:
    words = " ".join(f"{w}[{s:g}]" for w, s in req["words"])
    parts = [GUIDE,
             f"THE SLIDE: {req['id']}, {req['dur']:g} seconds.",
             f"ITS WORDS, each with its second from the slide's start:\n{words or '(no words)'}",
             f"SAID JUST BEFORE: {req['before'] or '(nothing)'}",
             f"SAID JUST AFTER: {req['after'] or '(nothing)'}"]
    if req.get("note"):
        parts.append(f"THE SCRIPT'S DEMO NOTE FOR THIS SLIDE: {req['note']}")
    if req.get("prev"):
        parts.append("THE DEMO ON THE SLIDE BEFORE ENDED LIKE THIS (same app; start on this screen):\n"
                     + json.dumps(req["prev"], ensure_ascii=False))
    if old:
        parts.append("THE DEMO AS IT IS NOW (change only what the notes ask):\n"
                     + json.dumps({"app": old["spec"].get("app"),
                                   "steps": [{k: v for k, v in st.items() if k not in ("dur", "wait", "ticks")}
                                             for st in old["spec"].get("steps") or []]}, ensure_ascii=False))
    if error:
        parts.append(f"YOUR LAST SPEC WAS REFUSED BY THE CHECK: {error}\nFix that and send the whole spec again.")
    if (notes or "").strip():
        parts.append(f"THE USER'S NOTES (what to show, or what to change):\n{notes.strip()[:1500]}"
                     + (f"\nThese notes were given once for {req['batch']} slides together. They say which app this is "
                        "and how it is set up. They are NOT the action of every slide: do what they describe only "
                        "where THIS slide's words are about it." if int(req.get("batch") or 0) > 1 and not old else ""))
    parts.append(
        "THIS SLIDE'S OWN POINT: the demo shows what THIS slide's words say, and nothing a viewer has already "
        "watched. Read ITS WORDS, find the one thing they describe (what is asked for, built, changed, checked, "
        "broken or reported in these sentences), and show that happening in the app. What the user types is a "
        "request about these sentences' subject in the script's own terms, never a general question that "
        "would fit any slide (\"what is the status today?\"). The reply, the log lines, the table rows or the built page carry this "
        "slide's own facts and names from the script. When the words are not about asking the bot, do not use a "
        "chat: use the screen that fits (a build log for work being done, a table for a report, a form for "
        "settings or a profile, a site for the finished page).\n"
        "WHAT IS TYPED IS NEVER THE SAME TWICE (the user, 2026-12-16: \"the same prompt is still being used almost "
        "every time 'status of the kids today?' make this prompt different ask a different question or make a "
        "command\"). Across the video the typed lines must differ in their words AND in their form: where the "
        "demo before asked a question, this one gives a command (\"Make physics 15 to 20 minutes.\", \"Show "
        "today's planner for my daughter.\", \"Rewrite the lazy quiz question.\", \"Run the walk-through "
        "test on his phone.\"), and the other way round. Never type a line that asks for a general status, an "
        "update or a summary unless THIS slide's own words are a status report; and never a line that shares "
        "its first three words with a line already typed in another demo.")
    if req.get("others"):
        rows = "\n".join(f"- {o['id']}: {o['idea']}" + (f" (typed: {'; '.join(o['typed'])})" if o.get("typed") else "")
                         for o in req["others"])
        parts.append("THE VIDEO'S OTHER SIMULATED DEMOS (already shown or about to be: do NOT repeat them). Yours "
                     "must differ from every one of these in what is typed, in what comes back, and where the app "
                     "allows it in the kind of screen. Do not open, sign in to or select the same thing again when "
                     "the slide before left the app there: start where it is and go straight to this slide's "
                     "action.\n" + rows)
    return "\n\n".join(parts)


def write_demo(client, context: list, req: dict, *, notes: str = "", old: Optional[dict] = None, error: str = "",
               cancel=None, progress=None) -> dict:
    import explainer_video as xv
    blocks = list(context) + [{"type": "text", "text": task_text(req, notes=notes, old=old, error=error)}]
    res = xv.claude_call(client, blocks, max_tokens=WRITE_MAX_TOKENS, schema=SCHEMA, progress=progress, cancel=cancel)
    answer = json.loads(res["text"])
    return {"idea": _s(answer.get("idea"), 300), "spec": answer.get("spec"), "usage": res.get("usage") or {}}


def make_demo(project, client, cancel, status, log, *, sid: str, notes: str = "", batch=()) -> dict:
    """Claude writes (or, with notes on a demo that is there, changes) the simulated demo of one slide. The
    spec is checked before it is saved; a refused one goes back once with the reason. Returns
    {"message", "changed", "cost", "idea"}."""
    import explainer_video as xv
    compiled = project.compile()
    req = demo_request(project, compiled, sid)
    # `batch`: every slide of this run. The ones after this slide are about to be written again, so their
    # old demos are not shown to the writer; the ones before it were just written and are.
    batch = [str(x) for x in batch or []]
    later = set(batch[batch.index(str(sid)) + 1:]) if str(sid) in batch else set()
    req["others"] = others_of(project, compiled, sid, skip=later)
    req["batch"] = len(batch)
    old = demos_of(project.data).get(str(sid))
    changing = bool(old and (notes or "").strip())
    context = xv._context_blocks(project, project.timeline())
    cost, error, got, spec = 0.0, "", None, None

    def prog(text):
        if str(text).startswith("__retry__"):
            status(message=f"{xv.model_label()}: {str(text)[10:]}")

    for attempt in (1, 2):
        status(message=f"Claude is writing the simulated demo for {sid}" + (" (fixing it)" if attempt == 2 else "") + " …")
        got = write_demo(client, context, req, notes=notes, old=old if changing else None, error=error,
                         cancel=cancel, progress=prog)
        project.add_usage(got["usage"])
        cost += xv.usage_cost(got["usage"])
        try:
            spec = clean_spec(got["spec"], req["dur"])
            break
        except ValueError as e:
            error = str(e)
            log(f"🖥️ Simulated demo {sid}: the spec was refused ({error[:160]})")
            if attempt == 2:
                raise RuntimeError(f"Claude's demo for {sid} could not be drawn: {error}")
    before = demos_of(project.data).get(str(sid)) or {}
    rec = {"spec": spec, "idea": got["idea"], "made": time.time(), "on": True,
           "cost": round(float(before.get("cost") or 0) + cost, 4),
           "notes": (list(before.get("notes") or []) + ([_s(notes, 300)] if _s(notes, 300) else []))[-8:]}
    save_demo(project, str(sid), rec)
    log(f"🖥️ Simulated demo {sid} {'changed' if changing else 'written'} (${cost:.2f}, {len(spec['steps'])} steps, "
        f"{spec['app']['name']}): {got['idea']}")
    return {"message": f"{sid}: {got['idea']}", "changed": [str(sid)], "cost": round(cost, 4), "idea": got["idea"]}
