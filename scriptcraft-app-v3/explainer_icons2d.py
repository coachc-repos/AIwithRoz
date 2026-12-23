"""Flat glass icons for 2D scenes: the things a scene shows, drawn by the app in true 2D.

The user, 2026-12-16, of 2D scenes that showed cut-out pictures of 3D models: "the 2D
scenes are absolutely terrible now!! please go back to true 2D and remove the 3D
elements just have a more glassy look and feel from the old 2D."

A thing in a 2D scene is one of these icons: a flat shape of frosted glass with a
light rim, in one tint. Claude places it with data-ico="laptop" on an svg <image> or
an <img>; the compile puts the drawing in. Nothing here is 3D and nothing is a
picture of a model. An old scene's data-model name is matched to an icon by its
words (match); a name with no icon shows nothing, never a stand-in.

Each icon is drawn on a 96 x 96 grid with four classes: g (glass body), a (solid
tint), l (white line), t (tint line).
"""

import base64
import re
from typing import Optional

BLUE, GOLD, GREEN, RED, PURPLE, PINK, TEAL, GREY = (
    "#6ea8ff", "#f5b83d", "#5fd39a", "#f26d6d", "#a78bfa", "#f08fc0", "#5dbea3", "#b8c2d6")

# name: (tint, drawing)
ICONS = {
    "laptop": (BLUE, '<rect class="g" x="18" y="20" width="60" height="42" rx="5"/><rect class="a" x="25" y="27" width="46" height="28" rx="2" opacity=".55"/>'
                     '<path class="g" d="M8 66h80l-5 10H13z"/><path class="l" d="M40 71h16"/>'),
    "phone": (BLUE, '<rect class="g" x="30" y="8" width="36" height="80" rx="8"/><rect class="a" x="35" y="18" width="26" height="54" rx="3" opacity=".55"/><path class="l" d="M43 80h10"/>'),
    "tablet": (BLUE, '<rect class="g" x="20" y="10" width="56" height="76" rx="7"/><rect class="a" x="26" y="17" width="44" height="58" rx="3" opacity=".55"/><circle class="l" cx="48" cy="80.5" r="1.5"/>'),
    "computer": (BLUE, '<rect class="g" x="10" y="14" width="76" height="50" rx="5"/><rect class="a" x="17" y="21" width="62" height="36" rx="2" opacity=".55"/>'
                       '<path class="g" d="M42 64h12l3 14H39z"/><path class="l" d="M30 82h36"/>'),
    "tv": (PURPLE, '<rect class="g" x="8" y="18" width="80" height="50" rx="5"/><rect class="a" x="15" y="25" width="66" height="36" rx="2" opacity=".5"/><path class="l" d="M30 82l8-14M66 82l-8-14"/>'),
    "server": (TEAL, '<rect class="g" x="20" y="10" width="56" height="22" rx="4"/><rect class="g" x="20" y="37" width="56" height="22" rx="4"/><rect class="g" x="20" y="64" width="56" height="22" rx="4"/>'
                     '<circle class="a" cx="30" cy="21" r="3"/><circle class="a" cx="30" cy="48" r="3"/><circle class="a" cx="30" cy="75" r="3"/><path class="l" d="M42 21h26M42 48h26M42 75h26"/>'),
    "database": (TEAL, '<path class="g" d="M20 22v52c0 7 12 12 28 12s28-5 28-12V22"/><ellipse class="g" cx="48" cy="22" rx="28" ry="11"/>'
                       '<path class="l" d="M20 40c0 7 12 12 28 12s28-5 28-12M20 58c0 7 12 12 28 12s28-5 28-12"/>'),
    "cloud": (BLUE, '<path class="g" d="M26 72a17 17 0 0 1-2-34 22 22 0 0 1 42-6 19 19 0 0 1 6 40z"/>'),
    "document": (GREY, '<path class="g" d="M22 8h36l16 16v64H22z"/><path class="l" d="M58 8v16h16"/><path class="t" d="M32 42h32M32 54h32M32 66h20"/>'),
    "book": (PURPLE, '<path class="g" d="M48 22c-10-8-24-8-36-4v56c12-4 26-4 36 4 10-8 24-8 36-4V18c-12-4-26-4-36 4z"/><path class="l" d="M48 22v56"/><path class="t" d="M20 34c6-2 13-2 20 1M20 46c6-2 13-2 20 1M56 35c7-3 14-3 20-1M56 47c7-3 14-3 20-1"/>'),
    "calendar": (RED, '<rect class="g" x="12" y="18" width="72" height="68" rx="7"/><path class="a" d="M12 25a7 7 0 0 1 7-7h58a7 7 0 0 1 7 7v11H12z" opacity=".8"/>'
                      '<path class="l" d="M30 10v14M66 10v14"/><path class="t" d="M26 50h8M44 50h8M62 50h8M26 66h8M44 66h8M62 66h8"/>'),
    "clock": (GOLD, '<circle class="g" cx="48" cy="48" r="38"/><path class="t" d="M48 24v24l16 10"/><circle class="a" cx="48" cy="48" r="4"/>'),
    "envelope": (BLUE, '<rect class="g" x="8" y="22" width="80" height="54" rx="6"/><path class="l" d="M10 26l38 28 38-28"/>'),
    "coins": (GOLD, '<ellipse class="g" cx="34" cy="70" rx="24" ry="9"/><path class="g" d="M10 58v12M58 58v12"/><ellipse class="g" cx="34" cy="58" rx="24" ry="9"/><ellipse class="g" cx="34" cy="46" rx="24" ry="9"/>'
                    '<circle class="g" cx="66" cy="38" r="20"/><path class="t" d="M66 28v20M71 32c-3-3-10-2-10 2 0 5 10 3 10 8 0 4-7 5-10 2"/>'),
    "money": (GREEN, '<rect class="g" x="6" y="26" width="84" height="44" rx="5"/><circle class="g" cx="48" cy="48" r="13"/><path class="t" d="M48 41v14M52 44c-2-2-8-2-8 1 0 4 8 2 8 6 0 3-6 3-8 1"/><circle class="a" cx="18" cy="48" r="3"/><circle class="a" cx="78" cy="48" r="3"/>'),
    "card": (PURPLE, '<rect class="g" x="8" y="22" width="80" height="52" rx="7"/><rect class="a" x="8" y="34" width="80" height="10" opacity=".8"/><path class="l" d="M18 60h20M58 60h12"/>'),
    "price tag": (GOLD, '<path class="g" d="M10 48L46 12h34v34L44 82z"/><circle class="l" cx="66" cy="28" r="6"/><path class="t" d="M34 50l14 14M42 42l14 14"/>'),
    "chart": (GREEN, '<path class="l" d="M12 10v74h74"/><rect class="g" x="22" y="52" width="14" height="32" rx="2"/><rect class="g" x="42" y="36" width="14" height="48" rx="2"/><rect class="g" x="62" y="20" width="14" height="64" rx="2"/>'),
    "line chart": (GREEN, '<path class="l" d="M12 10v74h74"/><path class="t" d="M20 70l16-18 14 8 30-36"/><circle class="a" cx="80" cy="24" r="5"/>'),
    "checklist": (GREEN, '<rect class="g" x="16" y="8" width="64" height="80" rx="7"/><path class="t" d="M26 28l5 5 9-10M26 48l5 5 9-10M26 68l5 5 9-10"/><path class="l" d="M48 30h22M48 50h22M48 70h22"/>'),
    "gear": (GREY, '<path class="g" d="M42 8h12l2 11 8 4 10-6 8 9-6 10 3 8 11 3v12l-11 2-3 8 6 10-9 8-9-6-8 4-2 11H42l-2-11-8-4-10 6-8-9 6-10-4-8-10-2V46l10-3 4-8-6-10 9-8 9 6 8-4z"/><circle class="l" cx="48" cy="48" r="13"/>'),
    "lock": (GOLD, '<path class="l" d="M30 42V30a18 18 0 0 1 36 0v12"/><rect class="g" x="20" y="42" width="56" height="44" rx="7"/><circle class="a" cx="48" cy="60" r="6"/><path class="t" d="M48 64v10"/>'),
    "key": (GOLD, '<circle class="g" cx="30" cy="48" r="20"/><circle class="l" cx="26" cy="48" r="6"/><path class="g" d="M50 44h38v10h-8v10h-10V54H50z"/>'),
    "shield": (GREEN, '<path class="g" d="M48 8l34 12v26c0 20-14 34-34 42-20-8-34-22-34-42V20z"/><path class="t" d="M32 48l11 11 21-23"/>'),
    "chat": (BLUE, '<path class="g" d="M14 14h68a6 6 0 0 1 6 6v40a6 6 0 0 1-6 6H42L24 84V66H14a6 6 0 0 1-6-6V20a6 6 0 0 1 6-6z"/><path class="t" d="M24 32h48M24 46h32"/>'),
    "microphone": (RED, '<rect class="g" x="34" y="8" width="28" height="48" rx="14"/><path class="l" d="M22 44a26 26 0 0 0 52 0M48 70v16M34 86h28"/><path class="t" d="M42 22h12M42 32h12"/>'),
    "speaker": (PURPLE, '<path class="g" d="M10 36h18l24-20v64L28 60H10z"/><path class="t" d="M64 36a16 16 0 0 1 0 24M74 26a30 30 0 0 1 0 44"/>'),
    "camera": (GREY, '<path class="g" d="M10 28h18l6-10h28l6 10h18v52H10z"/><circle class="g" cx="48" cy="52" r="17"/><circle class="a" cx="48" cy="52" r="8" opacity=".8"/>'),
    "video": (RED, '<rect class="g" x="8" y="18" width="80" height="60" rx="8"/><path class="a" d="M40 34l22 14-22 14z"/>'),
    "trophy": (GOLD, '<path class="g" d="M28 10h40v26a20 20 0 0 1-40 0z"/><path class="l" d="M28 18H12c0 14 6 22 18 24M68 18h16c0 14-6 22-18 24"/><path class="g" d="M42 56h12v14H42z"/><rect class="g" x="28" y="70" width="40" height="14" rx="3"/>'),
    "medal": (GOLD, '<path class="g" d="M30 6h14l8 30H38zM66 6H52l-8 30h14z"/><circle class="g" cx="48" cy="60" r="26"/><path class="a" d="M48 46l4 9 10 1-7 7 2 10-9-5-9 5 2-10-7-7 10-1z"/>'),
    "lightbulb": (GOLD, '<path class="g" d="M48 8a28 28 0 0 0-16 51c3 3 4 6 4 9h24c0-3 1-6 4-9A28 28 0 0 0 48 8z"/><path class="l" d="M38 76h20M40 86h16"/><path class="t" d="M40 44l8 10 8-10"/>'),
    "house": (TEAL, '<path class="g" d="M8 46L48 10l40 36H76v40H20V46z"/><rect class="a" x="40" y="58" width="16" height="28" rx="2" opacity=".8"/>'),
    "school": (GOLD, '<path class="g" d="M10 44h76v42H10z"/><path class="g" d="M30 44l18-18 18 18v42H30z"/><path class="l" d="M48 26V8"/><path class="a" d="M48 8h16l-4 5 4 5H48z"/><rect class="a" x="42" y="66" width="12" height="20" opacity=".8"/><circle class="l" cx="48" cy="50" r="6"/>'),
    "building": (GREY, '<rect class="g" x="20" y="8" width="56" height="78" rx="3"/><path class="t" d="M32 22h8M56 22h8M32 38h8M56 38h8M32 54h8M56 54h8"/><rect class="a" x="42" y="68" width="12" height="18" opacity=".8"/>'),
    "table": (GOLD, '<rect class="g" x="4" y="30" width="88" height="12" rx="4"/><path class="g" d="M14 42h8v44h-8zM74 42h8v44h-8z"/>'),
    "desk": (GOLD, '<rect class="g" x="4" y="34" width="88" height="10" rx="3"/><path class="g" d="M10 44h8v42h-8z"/><rect class="g" x="56" y="44" width="30" height="42" rx="3"/><path class="l" d="M64 56h14M64 70h14"/>'),
    "chair": (GOLD, '<rect class="g" x="26" y="6" width="44" height="40" rx="8"/><rect class="g" x="20" y="46" width="56" height="12" rx="5"/><path class="l" d="M28 58v30M68 58v30M34 46V40M62 46V40"/>'),
    "whiteboard": (GREY, '<rect class="g" x="8" y="10" width="80" height="54" rx="4"/><path class="t" d="M20 26h30M20 38h44M20 50h20"/><path class="l" d="M30 88l10-24M66 88L56 64"/>'),
    "robot": (PURPLE, '<path class="l" d="M48 6v12"/><circle class="a" cx="48" cy="6" r="4"/><rect class="g" x="18" y="18" width="60" height="44" rx="12"/><circle class="a" cx="36" cy="38" r="6"/><circle class="a" cx="60" cy="38" r="6"/><path class="l" d="M38 51h20"/>'
                      '<rect class="g" x="28" y="66" width="40" height="22" rx="6"/><path class="l" d="M10 34v14M86 34v14"/>'),
    "chip": (PURPLE, '<rect class="g" x="22" y="22" width="52" height="52" rx="6"/><rect class="a" x="36" y="36" width="24" height="24" rx="3" opacity=".8"/>'
                     '<path class="l" d="M34 22V10M48 22V10M62 22V10M34 86V74M48 86V74M62 86V74M22 34H10M22 48H10M22 62H10M86 34H74M86 48H74M86 62H74"/>'),
    "network": (PURPLE, '<path class="l" d="M20 22l28 26M20 74l28-26M48 48l28-26M48 48l28 26M20 22v52M76 22v52"/><circle class="g" cx="20" cy="22" r="10"/><circle class="g" cx="20" cy="74" r="10"/><circle class="g" cx="76" cy="22" r="10"/><circle class="g" cx="76" cy="74" r="10"/><circle class="g" cx="48" cy="48" r="12"/>'),
    "globe": (BLUE, '<circle class="g" cx="48" cy="48" r="38"/><path class="l" d="M10 48h76M48 10c-14 12-14 64 0 76M48 10c14 12 14 64 0 76M16 28h64M16 68h64"/>'),
    "rocket": (RED, '<path class="g" d="M48 6c14 12 20 28 18 50H30C28 34 34 18 48 6z"/><circle class="l" cx="48" cy="32" r="7"/><path class="g" d="M30 46L16 62l14 2zM66 46l14 16-14 2z"/><path class="t" d="M40 66l8 20 8-20"/>'),
    "target": (RED, '<circle class="g" cx="46" cy="50" r="36"/><circle class="l" cx="46" cy="50" r="22"/><circle class="a" cx="46" cy="50" r="8"/><path class="t" d="M46 50L82 14M70 14h12v12"/>'),
    "magnifier": (BLUE, '<circle class="g" cx="40" cy="40" r="28"/><path class="t" d="M60 60l26 26"/><path class="l" d="M26 36a15 15 0 0 1 12-12"/>'),
    "pencil": (GOLD, '<path class="g" d="M62 10l24 24-50 50-28 4 4-28z"/><path class="l" d="M52 20l24 24M12 60l24 24"/>'),
    "star": (GOLD, '<path class="g" d="M48 6l12 27 30 3-22 20 6 30-26-15-26 15 6-30L6 36l30-3z"/>'),
    "heart": (PINK, '<path class="g" d="M48 84C22 64 8 50 8 32a20 20 0 0 1 40-6 20 20 0 0 1 40 6c0 18-14 32-40 52z"/>'),
    "bell": (GOLD, '<path class="g" d="M48 10a24 24 0 0 0-24 24v20L14 70h68L72 54V34a24 24 0 0 0-24-24z"/><path class="l" d="M38 78a10 10 0 0 0 20 0"/>'),
    "cart": (GREEN, '<path class="l" d="M6 14h12l10 44h46l8-30H24"/><path class="g" d="M24 28h58l-8 30H31z"/><circle class="g" cx="36" cy="76" r="7"/><circle class="g" cx="68" cy="76" r="7"/>'),
    "box": (GOLD, '<path class="g" d="M48 8l38 16v46L48 88 10 70V24z"/><path class="l" d="M10 24l38 16 38-16M48 40v48"/>'),
    "flask": (TEAL, '<path class="g" d="M38 8h20v26l22 42a8 8 0 0 1-7 12H23a8 8 0 0 1-7-12l22-42z"/><path class="a" d="M27 64h42l8 14a4 4 0 0 1-4 6H23a4 4 0 0 1-4-6z" opacity=".7"/><path class="l" d="M32 8h32"/>'),
    "graduation cap": (PURPLE, '<path class="g" d="M48 14L6 34l42 20 42-20z"/><path class="g" d="M24 46v20c12 12 36 12 48 0V46L48 58z"/><path class="t" d="M84 36v26"/>'),
    "puzzle": (TEAL, '<path class="g" d="M14 26h22a10 10 0 1 1 20 0h22v22a10 10 0 1 0 0 20v18H56a10 10 0 1 0-20 0H14V64a10 10 0 1 1 0-18z"/>'),
    "person": (BLUE, '<circle class="g" cx="48" cy="26" r="18"/><path class="g" d="M14 88c0-22 14-36 34-36s34 14 34 36z"/>'),
    "child": (PINK, '<circle class="g" cx="48" cy="34" r="20"/><path class="g" d="M22 88c0-18 10-30 26-30s26 12 26 30z"/><path class="t" d="M40 36a9 9 0 0 0 16 0"/>'),
    "people": (BLUE, '<circle class="g" cx="28" cy="34" r="13"/><path class="g" d="M4 84c0-18 10-28 24-28s24 10 24 28z"/><circle class="g" cx="64" cy="28" r="15"/><path class="g" d="M36 88c0-20 12-32 28-32s28 12 28 32z"/>'),
    "family": (PINK, '<circle class="g" cx="24" cy="24" r="13"/><path class="g" d="M4 84V60c0-10 8-18 20-18s20 8 20 18v24z"/><circle class="g" cx="72" cy="24" r="13"/><path class="g" d="M52 84V60c0-10 8-18 20-18s20 8 20 18v24z"/><circle class="g" cx="48" cy="50" r="10"/><path class="g" d="M34 88V74c0-7 6-12 14-12s14 5 14 12v14z"/>'),
    "check": (GREEN, '<circle class="g" cx="48" cy="48" r="40"/><path class="t" d="M28 50l14 14 28-32" stroke-width="8"/>'),
    "cross": (RED, '<circle class="g" cx="48" cy="48" r="40"/><path class="t" d="M32 32l32 32M64 32L32 64" stroke-width="8"/>'),
    "warning": (GOLD, '<path class="g" d="M48 8l42 76H6z"/><path class="t" d="M48 36v24" stroke-width="7"/><circle class="a" cx="48" cy="72" r="4.5"/>'),
    "question": (PURPLE, '<circle class="g" cx="48" cy="48" r="40"/><path class="t" d="M36 38a12 12 0 1 1 18 10c-4 3-6 5-6 10" stroke-width="7"/><circle class="a" cx="48" cy="70" r="4.5"/>'),
    "code": (TEAL, '<rect class="g" x="6" y="14" width="84" height="68" rx="7"/><path class="t" d="M34 38L22 50l12 12M62 38l12 12-12 12M54 32L42 68"/>'),
    "browser": (BLUE, '<rect class="g" x="6" y="12" width="84" height="72" rx="7"/><path class="l" d="M6 30h84"/><circle class="a" cx="17" cy="21" r="3"/><circle class="a" cx="28" cy="21" r="3"/><path class="t" d="M18 46h36M18 60h60M18 72h44"/>'),
    "headphones": (PURPLE, '<path class="l" d="M12 58V46a36 36 0 0 1 72 0v12"/><rect class="g" x="8" y="54" width="20" height="30" rx="8"/><rect class="g" x="68" y="54" width="20" height="30" rx="8"/>'),
    "game": (PURPLE, '<path class="g" d="M26 26h44a22 22 0 0 1 20 30l-4 18a10 10 0 0 1-18 2l-6-10H34l-6 10a10 10 0 0 1-18-2L6 56a22 22 0 0 1 20-30z"/><path class="t" d="M26 40v14M19 47h14"/><circle class="a" cx="64" cy="42" r="4"/><circle class="a" cx="74" cy="52" r="4"/>'),
    "unicorn": (PINK, '<path class="g" d="M30 86V58c-10-6-14-20-6-32l8-10 4 10c18-2 34 8 36 26l10 12-8 10-12-6v18z"/><path class="t" d="M30 16L20 2"/><circle class="a" cx="44" cy="40" r="3.5"/>'),
    "moon": (GOLD, '<path class="g" d="M62 8a40 40 0 1 0 26 54A32 32 0 0 1 62 8z"/>'),
    "sun": (GOLD, '<circle class="g" cx="48" cy="48" r="20"/><path class="t" d="M48 6v12M48 78v12M6 48h12M78 48h12M18 18l9 9M69 69l9 9M78 18l-9 9M27 69l-9 9"/>'),
    "flashlight": (GOLD, '<path class="g" d="M10 34h30l16-10h8v48h-8L40 62H10z"/><path class="t" d="M72 36l14-8M72 48h16M72 60l14 8"/>'),
}

# Words in a thing's name -> icon, for a scene written before the icons (its data-model name)
# and for a loose data-ico. The first row that matches wins, so the narrow words come first.
_WORDS = (
    ("laptop|notebook computer|macbook", "laptop"), ("smartphone|phone|iphone|mobile", "phone"),
    ("tablet|ipad", "tablet"), ("television|tv\\b", "tv"), ("monitor|desktop computer|computer|pc\\b|screen", "computer"),
    ("server rack|server|rack|data ?cent", "server"), ("database|hard drive|storage", "database"), ("cloud", "cloud"),
    ("coin|gold", "coins"), ("dollar bill|cash|banknote|money", "money"), ("credit card|debit card|wallet", "card"),
    ("price tag|\\btag\\b|label", "price tag"), ("line chart|graph|trend", "line chart"), ("chart|bars|dashboard", "chart"),
    ("checklist|to-?do|clipboard|test paper|quiz|report card", "checklist"),
    ("calendar|planner|schedule", "calendar"), ("clock|watch|timer|stopwatch|hourglass", "clock"),
    ("envelope|email|e-mail|letter|mail", "envelope"), ("textbook|workbook|book|notebook|binder", "book"),
    ("document|paper|page|contract|report|invoice|receipt|form|file", "document"),
    ("padlock|lock", "lock"), ("\\bkey\\b", "key"), ("shield", "shield"),
    ("speech bubble|chat|message", "chat"), ("microphone|\\bmic\\b", "microphone"),
    ("headphone|headset", "headphones"), ("speaker|megaphone|loudspeaker", "speaker"),
    ("video player|play button|video clip", "video"), ("camera|webcam", "camera"),
    ("trophy|cup\\b", "trophy"), ("medal|ribbon", "medal"), ("light ?bulb|idea", "lightbulb"),
    ("school|classroom", "school"), ("house|home\\b|cottage", "house"), ("office|tower|skyscraper|building|store|shop|bank", "building"),
    ("whiteboard|blackboard|chalkboard|easel", "whiteboard"),
    ("desk", "desk"), ("table|counter|bench", "table"), ("chair|armchair|stool|sofa|couch|seat", "chair"),
    ("robot|\\bbot\\b|android|agent", "robot"), ("neural|network", "network"), ("chip|processor|gpu|cpu|brain", "chip"),
    ("globe|world|earth|planet", "globe"), ("rocket", "rocket"), ("target|bullseye|dartboard", "target"),
    ("magnif|search", "magnifier"), ("pencil|\\bpen\\b|crayon|marker", "pencil"), ("star", "star"), ("heart", "heart"),
    ("bell|alarm", "bell"), ("shopping cart|cart|basket", "cart"), ("box|package|parcel|crate", "box"),
    ("flask|beaker|test tube|experiment", "flask"), ("graduation|mortarboard|diploma", "graduation cap"),
    ("puzzle", "puzzle"), ("unicorn", "unicorn"), ("moon|night", "moon"), ("\\bsun\\b", "sun"), ("flashlight|torch", "flashlight"),
    ("game|controller|joystick", "game"), ("code|terminal", "code"), ("browser|website|web ?page|web ?site", "browser"),
    ("gear|cog|settings|machine", "gear"), ("warning|alert|caution", "warning"),
    ("family|parents and", "family"), ("crowd|group|team|people|audience|students|kids|children", "people"),
    ("child|kid|boy|girl|son|daughter|toddler|baby|student", "child"),
    ("person|man|woman|parent|mother|father|mom|dad|teacher|worker|engineer|founder|ceo|presenter|user", "person"),
)
_WORD_RES = [(re.compile(rf"(?<![a-z])(?:{pat})", re.I), name) for pat, name in _WORDS]
_HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")


def names() -> list:
    return sorted(ICONS)


def match(text: str) -> Optional[str]:
    """The icon a name means: its exact name, or the first one its words point to."""
    text = re.sub(r"\s+", " ", str(text or "")).strip().lower()
    if not text:
        return None
    if text in ICONS:
        return text
    head = text.split(":")[0]            # "Full Name: how they look" is a person
    if ":" in text and len(head.split()) in (2, 3):
        return "person"
    for rx, name in _WORD_RES:
        if rx.search(text):
            return name
    return None


# A thing drawn as the real object, not as a glass symbol (user, 2026-12-20, of the flat blue circle with a
# line: "make this look like a real magnifying glass"): a chrome rim with its bevel, a clear lens that shows what is
# under it with a soft tint, reflections and an inner shadow, a chrome neck and a black grip, and a soft shadow.
REAL = {"magnifier": (
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="-6 -6 112 112"><defs>'
    '<linearGradient id="rim" x1="0" y1="0" x2="1" y2="1"><stop offset="0" stop-color="#ffffff"/><stop offset=".28" stop-color="#b9c1ca"/>'
    '<stop offset=".5" stop-color="#f4f7fa"/><stop offset=".74" stop-color="#7d8690"/><stop offset="1" stop-color="#d9dee4"/></linearGradient>'
    '<radialGradient id="lens" cx=".38" cy=".34" r=".8"><stop offset="0" stop-color="#ffffff" stop-opacity=".16"/>'
    '<stop offset=".62" stop-color="#bfe0ff" stop-opacity=".12"/><stop offset="1" stop-color="#6fa8e0" stop-opacity=".36"/></radialGradient>'
    '<radialGradient id="edge" cx=".5" cy=".5" r=".5"><stop offset=".8" stop-color="#000000" stop-opacity="0"/><stop offset="1" stop-color="#0b1a2c" stop-opacity=".42"/></radialGradient>'
    '<linearGradient id="grip" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#5a5e66"/><stop offset=".3" stop-color="#1c1d21"/>'
    '<stop offset=".72" stop-color="#0a0a0c"/><stop offset="1" stop-color="#34363c"/></linearGradient>'
    '<linearGradient id="neck" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fbfcfd"/><stop offset=".45" stop-color="#9099a3"/>'
    '<stop offset=".6" stop-color="#e7ebef"/><stop offset="1" stop-color="#6b737c"/></linearGradient>'
    '<filter id="sh" x="-30%" y="-30%" width="160%" height="160%"><feGaussianBlur stdDeviation="2.6"/></filter></defs>'
    '<g opacity=".45" filter="url(#sh)" transform="translate(5 7)"><circle cx="38" cy="38" r="27.4" fill="none" stroke="#000000" stroke-width="6"/>'
    '<rect x="62" y="32" width="46" height="12" rx="6" transform="rotate(45 38 38)"/></g>'
    '<g transform="rotate(45 38 38)"><rect x="63" y="34.6" width="8" height="6.8" fill="url(#neck)"/>'
    '<rect x="70" y="32.2" width="7" height="11.6" rx="1.4" fill="url(#neck)" stroke="#4d545c" stroke-width=".5"/>'
    '<rect x="76.4" y="31" width="33" height="14" rx="7" fill="url(#grip)"/>'
    '<rect x="80" y="32.6" width="25" height="1.6" rx=".8" fill="#ffffff" opacity=".28"/>'
    '<g stroke="#000000" stroke-opacity=".5" stroke-width=".9"><path d="M83 31.4v13.2M88 31.2v13.6M93 31.2v13.6M98 31.2v13.6M103 31.6v12.8"/></g></g>'
    '<circle cx="38" cy="38" r="25.2" fill="url(#lens)"/><circle cx="38" cy="38" r="25.2" fill="url(#edge)"/>'
    '<circle cx="38" cy="38" r="27.4" fill="none" stroke="url(#rim)" stroke-width="5.4"/>'
    '<circle cx="38" cy="38" r="30.1" fill="none" stroke="#3f464e" stroke-width=".7" opacity=".8"/>'
    '<circle cx="38" cy="38" r="24.7" fill="none" stroke="#1b2430" stroke-width=".9" opacity=".7"/>'
    '<path d="M19.5 33.5a19.5 19.5 0 0 1 16-14.4" fill="none" stroke="#ffffff" stroke-width="3.4" stroke-linecap="round" opacity=".85"/>'
    '<path d="M22.8 41.5a15.6 15.6 0 0 1-.9-4.6" fill="none" stroke="#ffffff" stroke-width="2" stroke-linecap="round" opacity=".55"/>'
    '<path d="M52 52.5a20 20 0 0 1-9.5 5" fill="none" stroke="#ffffff" stroke-width="1.6" stroke-linecap="round" opacity=".32"/>'
    '</svg>')}


# ✏️ Chalk (user, 2026-12-23, of the glass icons on the slate, then of a first rough pass: "these graphics look
# terrible they don't look drawn on - for example like chalk line drawings ... we need consistency. they need to be
# white chalk drawn"): on a board surface every icon is the same white chalk line drawing. One chalk line, drawn
# twice a little apart as a hand goes over a line; bodies are shaded with slanted chalk strokes, small solid parts
# with a tighter cross stroke; the line wobbles and the chalk is dry, with the board showing through. No colour:
# the tint is not used, so a red mark and a blue phone are the same chalk.
_CHALK = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="-4 -4 104 104"><defs>'
          '<pattern id="hx" width="6.4" height="6.4" patternUnits="userSpaceOnUse" patternTransform="rotate(-38)">'
          '<path d="M-1 1.7h9M-1 4.9h9" stroke="#fff" stroke-width="1.25" stroke-opacity=".5"/></pattern>'
          '<pattern id="hy" width="4.4" height="4.4" patternUnits="userSpaceOnUse" patternTransform="rotate(40)">'
          '<path d="M-1 1.2h7M-1 3.4h7" stroke="#fff" stroke-width="1.2" stroke-opacity=".78"/></pattern>'
          '<filter id="ck" x="-8%" y="-8%" width="116%" height="116%" color-interpolation-filters="sRGB">'
          '<feTurbulence type="fractalNoise" baseFrequency=".085" numOctaves="2" seed="4" result="w"/>'
          '<feDisplacementMap in="SourceGraphic" in2="w" scale="2.4" xChannelSelector="R" yChannelSelector="G" result="d"/>'
          '<feTurbulence type="fractalNoise" baseFrequency="1.25" numOctaves="2" seed="9" result="m"/>'
          '<feColorMatrix in="m" type="matrix" values="0 0 0 0 1  0 0 0 0 1  0 0 0 0 1  0 0 0 -1.7 1.72" result="h"/>'
          '<feComposite in="d" in2="h" operator="in"/></filter>'
          '<style>.g{fill:url(#hx);stroke:#fff;stroke-width:2.5;stroke-linejoin:round;stroke-linecap:round}'
          '.a{fill:url(#hy);fill-opacity:1;opacity:1;stroke:#fff;stroke-width:1.3;stroke-opacity:.8}'
          '.l,.t{fill:none;stroke:#fff;stroke-width:2.9;stroke-linecap:round;stroke-linejoin:round}'
          '.o .g,.o .a{fill:none}.o *{stroke-width:1.5;stroke-opacity:.6}</style></defs>'
          '<g filter="url(#ck)">@BODY@<g class="o" transform="translate(1.7 1.3)">@BODY@</g></g></svg>')


def svg(name: str, tint: str = "", toon: bool = False, chalk: bool = False) -> str:
    """The icon as a whole svg document (96 x 96), or "" when there is no such icon. `toon` is
    the same drawing for a cartoon scene: flat colour with a dark outline, no glass. `chalk` is the same drawing
    in white chalk, for a board surface (no tint)."""
    if chalk and name in ICONS:
        body = re.sub(r'\s(?:opacity|stroke-width)="[^"]*"', "", ICONS[name][1])       # (one chalk, one line weight)
        return _CHALK.replace("@BODY@", body)
    if name in REAL and not toon:
        return REAL[name]
    if name not in ICONS:
        return ""
    base, body = ICONS[name]
    c = tint if _HEX_RE.match(tint or "") else base
    if toon:
        ink = "#1b2233"
        return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="-4 -4 104 104"><defs><style>'
                f'.g{{fill:{c};stroke:{ink};stroke-width:4;stroke-linejoin:round;stroke-linecap:round}}'
                f'.a{{fill:#fff;fill-opacity:.82}}.l{{fill:none;stroke:{ink};stroke-width:4;stroke-linecap:round;stroke-linejoin:round}}'
                f'.t{{fill:none;stroke:{ink};stroke-width:4.4;stroke-linecap:round;stroke-linejoin:round}}</style></defs>'
                f'{body}</svg>')
    return ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="-4 -4 104 104"><defs>'
            f'<linearGradient id="gl" x1="0" y1="0" x2="0.35" y2="1"><stop offset="0" stop-color="#ffffff" stop-opacity=".5"/>'
            f'<stop offset=".45" stop-color="{c}" stop-opacity=".5"/><stop offset="1" stop-color="{c}" stop-opacity=".24"/></linearGradient>'
            '<style>.g{fill:url(#gl);stroke:#fff;stroke-opacity:.92;stroke-width:2.6;stroke-linejoin:round;stroke-linecap:round}'
            f'.a{{fill:{c}}}.l{{fill:none;stroke:#fff;stroke-opacity:.92;stroke-width:2.6;stroke-linecap:round;stroke-linejoin:round}}'
            f'.t{{fill:none;stroke:{c};stroke-width:4.4;stroke-linecap:round;stroke-linejoin:round}}</style></defs>'
            f'{body}</svg>')


_EMPTY = "data:image/svg+xml;base64," + base64.b64encode(
    b'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1 1"/>').decode("ascii")
_URIS: dict = {}


def uri(name: str, tint: str = "", toon: bool = False, chalk: bool = False) -> str:
    """A data URI of the icon; of an empty picture when there is no such icon."""
    key = (name, "" if chalk else (tint if _HEX_RE.match(tint or "") else ""), bool(toon), bool(chalk))
    if key not in _URIS:
        doc = svg(*key)
        _URIS[key] = ("data:image/svg+xml;base64," + base64.b64encode(doc.encode("utf-8")).decode("ascii")) if doc else _EMPTY
    return _URIS[key]


def empty_uri() -> str:
    return _EMPTY
