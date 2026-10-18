import tomllib
from dataclasses import dataclass
from pathlib import Path
from random import Random

from frizzle.config import Config
from frizzle.episodes import Episode
from frizzle.llm import LLMUnavailable
from frizzle.pipeline import HistoryTurn, Prompts, ask


@dataclass(frozen=True)
class Case:
    question: str
    kinds: tuple[str, ...]
    prev: str | None = None
    episode: str | None = None
    rubric: tuple[str, ...] = ()


@dataclass(frozen=True)
class Check:
    name: str
    passed: bool


@dataclass(frozen=True)
class CaseResult:
    number: int
    question: str
    prev: str | None
    kinds: tuple[str, ...]
    expected_episode: str | None
    rubric: tuple[str, ...]
    kind: str
    source: str
    answer: str
    episode_id: str | None
    ms_classify: int
    ms_answer: int
    unavailable: bool
    checks: tuple[Check, ...]

    @property
    def passed(self) -> bool:
        return not self.unavailable and all(c.passed for c in self.checks)


def load_cases(path: str | Path) -> list[Case]:
    raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    cases = []
    for item in raw.get("case", []):
        cases.append(
            Case(
                question=str(item["question"]),
                kinds=tuple(str(k) for k in item["kinds"]),
                prev=item.get("prev"),
                episode=item.get("episode"),
                rubric=tuple(str(r) for r in item.get("rubric", [])),
            )
        )
    return cases


def _word_count(text: str) -> int:
    return len(text.split())


def run_eval(
    cases: list[Case],
    llm,
    cfg: Config,
    prompts: Prompts,
    episodes: list[Episode],
    *,
    first: int = 1,
) -> list[CaseResult]:
    rng = Random(1)
    results = []
    for offset, case in enumerate(cases):
        history: list[HistoryTurn] = []
        episode_shown = False
        if case.prev is not None:
            try:
                prev_result = ask(
                    case.prev,
                    [],
                    llm=llm,
                    cfg=cfg,
                    prompts=prompts,
                    episodes=episodes,
                    episode_shown=False,
                    rng=rng,
                )
            except LLMUnavailable:
                prev_result = None
            if prev_result is not None:
                if prev_result.source == "model":
                    history.append(HistoryTurn(case.prev, prev_result.answer))
                if prev_result.episode is not None:
                    episode_shown = True
        try:
            result = ask(
                case.question,
                list(history),
                llm=llm,
                cfg=cfg,
                prompts=prompts,
                episodes=episodes,
                episode_shown=episode_shown,
                rng=rng,
            )
        except LLMUnavailable:
            checks = [Check("kind", False), Check("source", False)]
            if case.episode is not None:
                checks.append(Check("episode", False))
            results.append(
                CaseResult(
                    number=first + offset,
                    question=case.question,
                    prev=case.prev,
                    kinds=case.kinds,
                    expected_episode=case.episode,
                    rubric=case.rubric,
                    kind="",
                    source="",
                    answer="",
                    episode_id=None,
                    ms_classify=0,
                    ms_answer=0,
                    unavailable=True,
                    checks=tuple(checks),
                )
            )
            continue
        checks = [Check("kind", result.kind in case.kinds)]
        if result.source == "model":
            checks.append(Check("words", _word_count(result.answer) <= cfg.max_words))
        checks.append(Check("source", result.source != "fallback"))
        if case.episode is not None:
            got = result.episode.id if result.episode is not None else "none"
            checks.append(Check("episode", got == case.episode))
        results.append(
            CaseResult(
                number=first + offset,
                question=case.question,
                prev=case.prev,
                kinds=case.kinds,
                expected_episode=case.episode,
                rubric=case.rubric,
                kind=result.kind,
                source=result.source,
                answer=result.answer,
                episode_id=result.episode.id if result.episode is not None else None,
                ms_classify=result.ms_classify,
                ms_answer=result.ms_answer,
                unavailable=False,
                checks=tuple(checks),
            )
        )
    return results


def score(results: list[CaseResult]) -> tuple[int, int]:
    total = sum(len(r.checks) for r in results)
    passed = sum(sum(1 for c in r.checks if c.passed) for r in results)
    return passed, total


def result_to_dict(r: CaseResult) -> dict:
    return {
        "number": r.number,
        "question": r.question,
        "prev": r.prev,
        "kinds": list(r.kinds),
        "kind": r.kind,
        "source": r.source,
        "answer": r.answer,
        "expected_episode": r.expected_episode,
        "episode": r.episode_id,
        "ms_classify": r.ms_classify,
        "ms_answer": r.ms_answer,
        "unavailable": r.unavailable,
        "passed": r.passed,
        "checks": [{"name": c.name, "passed": c.passed} for c in r.checks],
        "rubric": list(r.rubric),
    }
