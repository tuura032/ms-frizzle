import re
from typing import Sequence
THINK_OPEN = '<think>'
THINK_CLOSE = '</think>'

_SENT_END = re.compile(r"[.!?][\"')]?$")
_MARKER = re.compile(r"^\s*(#{1,6}\s+|[-*•]\s+|\d+[.)]\s+)")
_EMPHASIS = re.compile(r"\*(\S[^*]*?)\*")


def normalize_question(text: str) -> str:
    return re.sub(r"\s+", " ", text.strip())


def find_banned(text: str, banned: Sequence[str]) -> str | None:
    for phrase in banned:
        pattern = re.compile(r"(?<![A-Za-z0-9])" + re.escape(phrase) + r"(?![A-Za-z0-9])", re.IGNORECASE)
        if pattern.search(text):
            return phrase
    return None


def truncate_words(text: str, max_words: int) -> str:
    words = list(re.finditer(r"\S+", text))
    if len(words) <= max_words:
        return text
    first = words[:max_words]
    for i in range(len(first) - 1, -1, -1):
        if _SENT_END.search(first[i].group()):
            if i + 1 >= max_words // 2:
                return text[: first[i].end()]
            break
    return text[: first[-1].end()] + "…"


def clean_answer(text: str, max_words: int, banned: Sequence[str]) -> tuple[str, str | None]:
    text = re.sub(re.escape(THINK_OPEN) + r".*?" + re.escape(THINK_CLOSE), "", text, flags=re.DOTALL)
    if THINK_CLOSE in text:
        text = text.rsplit(THINK_CLOSE, 1)[1]
    lines = [_MARKER.sub("", line) for line in text.split("\n")]
    t = "\n".join(lines)
    t = t.replace("**", "").replace("__", "").replace("`", "")
    t = _EMPHASIS.sub(r"\1", t)
    paragraphs: list[str] = []
    current: list[str] = []
    for line in t.split("\n"):
        line = re.sub(r" {2,}", " ", line).strip()
        if line:
            current.append(line)
        elif current:
            paragraphs.append(" ".join(current))
            current = []
    if current:
        paragraphs.append(" ".join(current))
    text = "\n\n".join(paragraphs)
    if not text:
        return "", "empty"
    if find_banned(text, banned) is not None:
        return text, "banned"
    return truncate_words(text, max_words), None
