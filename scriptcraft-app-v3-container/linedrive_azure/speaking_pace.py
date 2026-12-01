"""Single speaking-pace clock for the HeyGen avatar.

Hook videos from four episodes ran 170 to 177 words per minute (measured
2026-10-22). Display durations, shorten-to-length targets, B-roll timecodes,
YouTube timestamp estimates, and writer word targets all use HEYGEN_WPM.

templates/index.html repeats this number as `const HEYGEN_WPM` because the
page cannot import this module. Change both together.
"""

HEYGEN_WPM = 175


def words_for_minutes(minutes: float) -> int:
    """Spoken words for `minutes` at HEYGEN_WPM."""
    return int(round(float(minutes) * HEYGEN_WPM))


def minute_word_band(low_minutes: int, high_minutes: int) -> str:
    """A length label such as '5-8 minutes (875-1400 words)' at HEYGEN_WPM."""
    return (
        f"{low_minutes}-{high_minutes} minutes "
        f"({low_minutes * HEYGEN_WPM}-{high_minutes * HEYGEN_WPM} words)"
    )
