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
    # R5: question keyword hits rank first, then score; ties keep file order.
    best: Episode | None = None
    best_key = (0, 0)
    for ep in episodes:
        s = score_episode(ep, q_tokens, a_tokens)
        q_hits = sum(1 for k in set(ep.keywords) if _keyword_in(tokens(k), q_tokens))
        if (q_hits, s) > best_key:
            best, best_key = ep, (q_hits, s)
    if best is not None and best_key[1] >= threshold:
        return best
    return None
