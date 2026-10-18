import json
from dataclasses import dataclass
from pathlib import Path
from random import Random

from frizzle.config import Config
from frizzle.episodes import Episode, match_episode
from frizzle.llm import LLMBadReply
from frizzle.store import HistoryTurn
from frizzle.textutil import clean_answer

KINDS = ("learning", "chat", "family", "grownup", "off_limits")
CANNED_KINDS = ("family", "grownup", "off_limits")
CLASSIFY_SCHEMA = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "reason": {"type": "string"},
    },
    "required": ["kind", "reason"],
    "additionalProperties": False,
}
CHAT_NOTE = "(This message is small talk. Reply warmly in 1 or 2 sentences and invite a science question.)"
FLAGGED_KINDS = ("family", "grownup", "off_limits", "unclassified")


@dataclass(frozen=True)
class Prompts:
    answer: str
    classify: str


def load_prompts(content_dir: str | Path) -> Prompts:
    base = Path(content_dir)
    return Prompts(
        answer=(base / "prompts" / "answer.md").read_text(encoding="utf-8"),
        classify=(base / "prompts" / "classify.md").read_text(encoding="utf-8"),
    )


@dataclass
class AskResult:
    answer: str
    kind: str
    source: str
    reason: str
    episode: Episode | None
    suggestion: str | None
    flagged: bool
    model: str
    ms_classify: int
    ms_answer: int


def build_classify_messages(prompts: Prompts, question: str, prev_question: str | None) -> list[dict]:
    if prev_question is None:
        user = f'New message: "{question}"'
    else:
        user = f'Previous question: "{prev_question}"\nNew message: "{question}"'
    return [
        {"role": "system", "content": prompts.classify},
        {"role": "user", "content": user},
    ]


def build_answer_messages(
    prompts: Prompts, question: str, history: list[HistoryTurn], kind: str
) -> list[dict]:
    msgs = [{"role": "system", "content": prompts.answer}]
    for turn in history:
        msgs.append({"role": "user", "content": turn.question})
        msgs.append({"role": "assistant", "content": turn.answer})
    if kind == "chat":
        question = question + "\n\n" + CHAT_NOTE
    msgs.append({"role": "user", "content": question})
    return msgs


def _is_flagged(kind: str, source: str) -> bool:
    return kind in FLAGGED_KINDS or source == "fallback"


def classify(llm, prompts: Prompts, question: str, prev_question: str | None) -> tuple[str, str, int]:
    ms = 0
    for _ in range(2):
        msgs = build_classify_messages(prompts, question, prev_question)
        try:
            content, m = llm.chat(
                "classify",
                msgs,
                max_tokens=60,
                temperature=0,
                schema=CLASSIFY_SCHEMA,
                timeout_s=20,
            )
        except LLMBadReply:
            continue
        ms += m
        try:
            data = json.loads(content)
        except (TypeError, ValueError):
            continue
        if not isinstance(data, dict):
            continue
        kind = data.get("kind")
        if kind not in KINDS:
            continue
        reason = data.get("reason")
        return kind, (reason[:80] if isinstance(reason, str) else ""), ms
    return "unclassified", "", ms


def ask(
    question: str,
    history: list[HistoryTurn],
    *,
    llm,
    cfg: Config,
    prompts: Prompts,
    episodes: list[Episode],
    episode_shown: bool,
    rng: Random,
) -> AskResult:
    prev_question = history[-1].question if history else None
    kind, reason, ms_classify = classify(llm, prompts, question, prev_question)
    model = llm.model_name()
    if kind in CANNED_KINDS:
        return AskResult(
            answer=cfg.canned[kind],
            kind=kind,
            source="canned",
            reason=reason,
            episode=None,
            suggestion=rng.choice(cfg.starters) if kind in ("off_limits", "family") else None,
            flagged=_is_flagged(kind, "canned"),
            model=model,
            ms_classify=ms_classify,
            ms_answer=0,
        )
    answer_kind = "learning" if kind == "unclassified" else kind
    msgs = build_answer_messages(prompts, question, history, answer_kind)
    answer = ""
    problem = "bad"
    ms_answer = 0
    for _ in range(2):
        try:
            content, m = llm.chat("answer", msgs, max_tokens=350, temperature=0.7, timeout_s=60)
        except LLMBadReply:
            problem = "bad"
        else:
            ms_answer += m
            answer, problem = clean_answer(content, cfg.max_words, cfg.banned)
        if problem is None:
            break
    if problem is None:
        source = "model"
    else:
        answer = cfg.canned["fallback"]
        source = "fallback"
    episode = None
    if source == "model" and kind in ("learning", "unclassified") and not episode_shown:
        episode = match_episode(question, answer, episodes, cfg.episode_threshold)
    return AskResult(
        answer=answer,
        kind=kind,
        source=source,
        reason=reason,
        episode=episode,
        suggestion=None,
        flagged=_is_flagged(kind, source),
        model=model,
        ms_classify=ms_classify,
        ms_answer=ms_answer,
    )
