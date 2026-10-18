import json
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Episode:
    id: str
    display: str
    code: str
    topic: str
    keywords: tuple[str, ...]


def load_episodes(path: str | Path) -> list[Episode]:
    with open(path, encoding="utf-8") as f:
        data = json.load(f)
    return [
        Episode(
            id=e["id"],
            display=e["display"],
            code=e["code"],
            topic=e["topic"],
            keywords=tuple(e["keywords"]),
        )
        for e in data
    ]


def tokens(text: str) -> list[str]:
    return re.findall(r"[a-z0-9]+", text.lower())


def _keyword_in(kw_tokens: list[str], toks: list[str]) -> bool:
    n = len(kw_tokens)
    return any(toks[i : i + n] == kw_tokens for i in range(len(toks) - n + 1))


def score_episode(ep: Episode, q_tokens: list[str], a_tokens: list[str]) -> int:
    score = 0
    seen = set()
    for kw in ep.keywords:
        if kw in seen:
            continue
        seen.add(kw)
        kw_tokens = tokens(kw)
        if _keyword_in(kw_tokens, q_tokens):
            score += 2
        elif _keyword_in(kw_tokens, a_tokens):
            score += 1
    return score


def match_episode(
    question: str, answer: str, episodes: list[Episode], threshold: int
) -> Episode | None:
    q_tokens = tokens(question)
    a_tokens = tokens(answer)
    best: Episode | None = None
    best_score = 0
    for ep in episodes:
        s = score_episode(ep, q_tokens, a_tokens)
        if s > best_score:
            best, best_score = ep, s
    if best is not None and best_score >= threshold:
        return best
    return None
