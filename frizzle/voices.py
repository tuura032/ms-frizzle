"""The server voices you can pick between, best candidates first.

Kept here rather than in config/frizzle.toml so the list can be tested and reordered
without touching owner content. Labels are what the grown-ups page shows.
"""

DEFAULT_VOICE = "af_heart"

VOICES = (
    ("af_heart", "Warm and friendly"),
    ("af_sky", "Bright and cheerful"),
    ("af_bella", "Soft and calm"),
    ("af_nicole", "Steady and clear"),
    ("bf_alice", "British, warm"),
    ("bm_george", "British, gentle"),
)

DEFAULT_VOICE = "af_heart"

ALL_IDS = tuple(v for v, _ in VOICES)


def is_known(voice: str) -> bool:
    return voice in ALL_IDS


def label(voice: str) -> str:
    for v, text in VOICES:
        if v == voice:
            return text
    return ""


def as_options() -> list[dict]:
    return [{"id": v, "label": text} for v, text in VOICES]