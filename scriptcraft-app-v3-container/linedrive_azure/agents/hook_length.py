"""Shared hook-length options for the Hook agent and the Pro writer.

Christian is flexible on hook duration; both ranges are acceptable and the
final length can be tuned per episode.

Feature 1 (the hook enforcer) should import this module. Do not copy a single
word count into another prompt.

HOOK_RANGE_AGENT (25-35 spoken words) is the Hook-and-Summary agent's default.
HOOK_RANGE_PRO (40-55 spoken words) is the Pro writer's FINAL HOOK default.

Pass hook_words on a call to pick either option, or any other low-high pair,
for that episode. Omit it and each path keeps its own default.
"""

from __future__ import annotations

from typing import Sequence, Tuple, Union

# Christian is flexible on hook duration; both ranges are acceptable and the final length can be tuned per episode.
HOOK_DURATION_NOTE = "Christian is flexible on hook duration; both ranges are acceptable and the final length can be tuned per episode."

HOOK_RANGE_AGENT: Tuple[int, int] = (25, 35)
HOOK_RANGE_PRO: Tuple[int, int] = (40, 55)

# Named options. Import these; do not hardcode one strict length in a prompt.
HOOK_LENGTH_OPTIONS = {
    "agent": HOOK_RANGE_AGENT,
    "pro": HOOK_RANGE_PRO,
}

HookWords = Union[str, Sequence[int], None]


def format_hook_range(bounds: Tuple[int, int]) -> str:
    low, high = bounds
    return f"{int(low)}-{int(high)}"


def resolve_hook_words(
    hook_words: HookWords = None, *, default: Tuple[int, int]
) -> Tuple[int, int]:
    """The episode's spoken-word range, or `default` when hook_words is omitted.

    hook_words may be "agent", "pro", "25-35", "40-55", or a (low, high) pair.
    """
    if hook_words is None or hook_words == "":
        return (int(default[0]), int(default[1]))
    if isinstance(hook_words, str):
        key = hook_words.strip().lower()
        if key in HOOK_LENGTH_OPTIONS:
            return HOOK_LENGTH_OPTIONS[key]
        parts = key.replace(" ", "").split("-")
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            low, high = int(parts[0]), int(parts[1])
        else:
            names = ", ".join(sorted(HOOK_LENGTH_OPTIONS))
            raise ValueError(
                f"Unknown hook length {hook_words!r}. "
                f"Use {names}, or a low-high pair such as 25-35."
            )
    else:
        low, high = int(hook_words[0]), int(hook_words[1])
    if low <= 0 or high < low:
        raise ValueError(
            f"hook_words must be a positive low-high pair, got {(low, high)}"
        )
    return (low, high)


def hook_length_prompt_clause(selected: Tuple[int, int]) -> str:
    """The sentence both prompts share, so they document the same options.

    `selected` is the range this episode should hit. The other documented
    option stays visible so the prompts do not contradict each other.
    """
    agent = format_hook_range(HOOK_RANGE_AGENT)
    pro = format_hook_range(HOOK_RANGE_PRO)
    chosen = format_hook_range(selected)
    return (
        f"Acceptable hook lengths, in spoken words: {agent} "
        f"(Hook-and-Summary agent option) or {pro} (Pro writer FINAL HOOK option). "
        f"{HOOK_DURATION_NOTE} "
        f"For this episode, write {chosen} spoken words."
    )
