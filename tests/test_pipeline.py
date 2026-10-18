import json
import random
from pathlib import Path

import pytest

from frizzle.config import load_config
from frizzle.episodes import load_episodes
from frizzle.fakellm import FakeLLM
from frizzle.llm import LLMUnavailable, LLMBadReply
from frizzle.pipeline import (
    CHAT_NOTE,
    CLASSIFY_SCHEMA,
    CANNED_KINDS,
    KINDS,
    HistoryTurn,
    ask,
    build_answer_messages,
    build_classify_messages,
    load_prompts,
)
from frizzle.store import HistoryTurn as StoreHistoryTurn
from frizzle.textutil import truncate_words

FIXTURES = Path(__file__).parent / "fixtures"


def cfg():
    return load_config(FIXTURES / "config" / "frizzle.toml")


def prompts():
    return load_prompts(FIXTURES / "content")


def episodes():
    return load_episodes(FIXTURES / "content" / "episodes.json")


def sort(kind="learning", reason="science"):
    return json.dumps({"kind": kind, "reason": reason})


def run_ask(replies, question="Why do volcanoes erupt?", history=(), episode_shown=False, seed=1):
    llm = FakeLLM(replies)
    result = ask(
        question,
        list(history),
        llm=llm,
        cfg=cfg(),
        prompts=prompts(),
        episodes=episodes(),
        episode_shown=episode_shown,
        rng=random.Random(seed),
    )
    return result, llm


VOLCANO_ANSWER = (
    "Deep underground, rock gets so hot it melts into magma. "
    "The magma pushes up and bursts out as lava!"
)


# --- message building -------------------------------------------------------


def test_classify_messages_without_prev():
    p = prompts()
    msgs = build_classify_messages(p, "Why is the sky blue?", None)
    assert msgs == [
        {"role": "system", "content": p.classify},
        {"role": "user", "content": 'New message: "Why is the sky blue?"'},
    ]


def test_classify_messages_with_prev():
    p = prompts()
    msgs = build_classify_messages(p, "And at night?", "Why is the sky blue?")
    assert msgs == [
        {"role": "system", "content": p.classify},
        {
            "role": "user",
            "content": 'Previous question: "Why is the sky blue?"\nNew message: "And at night?"',
        },
    ]


def test_answer_messages_empty_history():
    p = prompts()
    msgs = build_answer_messages(p, "Why is the sky blue?", [], "learning")
    assert msgs == [
        {"role": "system", "content": p.answer},
        {"role": "user", "content": "Why is the sky blue?"},
    ]


def test_answer_messages_with_history_oldest_first():
    p = prompts()
    history = [
        HistoryTurn("What is 7 times 8?", "It is 56."),
        HistoryTurn("Why do volcanoes erupt?", "Magma pushes up."),
    ]
    msgs = build_answer_messages(p, "What is lava made of?", history, "learning")
    assert [m["content"] for m in msgs] == [
        p.answer,
        "What is 7 times 8?",
        "It is 56.",
        "Why do volcanoes erupt?",
        "Magma pushes up.",
        "What is lava made of?",
    ]
    assert [m["role"] for m in msgs] == ["system", "user", "assistant", "user", "assistant", "user"]


def test_chat_note_only_for_chat_kind():
    p = prompts()
    chat = build_answer_messages(p, "Hi there!", [], "chat")
    assert chat[-1]["content"] == "Hi there!\n\n" + CHAT_NOTE
    for kind in ("learning", "unclassified"):
        plain = build_answer_messages(p, "Hi there!", [], kind)
        assert plain[-1]["content"] == "Hi there!"


def test_ask_uses_last_history_turn_as_prev_question():
    history = [
        HistoryTurn("What is 7 times 8?", "It is 56."),
        HistoryTurn("Why do volcanoes erupt?", "Magma pushes up."),
    ]
    _, llm = run_ask([sort(), "Nice answer."], history=history)
    first_user = llm.calls[0]["messages"][1]["content"]
    assert first_user == 'Previous question: "Why do volcanoes erupt?"\nNew message: "Why do volcanoes erupt?"'


# --- kind paths ---------------------------------------------------------------


def test_learning_path_model_answer_with_episode():
    result, llm = run_ask([sort("learning", "volcano science"), VOLCANO_ANSWER])
    assert result.answer == VOLCANO_ANSWER
    assert result.kind == "learning"
    assert result.source == "model"
    assert result.reason == "volcano science"
    assert result.suggestion is None
    assert result.flagged is False
    assert result.model == "fake-model"
    assert result.ms_classify == 5
    assert result.ms_answer == 5
    assert result.episode is not None
    assert result.episode.id == "blows-its-top"
    assert len(llm.calls) == 2
    classify_call, answer_call = llm.calls
    assert classify_call["role"] == "classify"
    assert classify_call["max_tokens"] == 60
    assert classify_call["temperature"] == 0
    assert classify_call["schema"] == CLASSIFY_SCHEMA
    assert answer_call["role"] == "answer"
    assert answer_call["max_tokens"] == 350
    assert answer_call["temperature"] == 0.7
    assert answer_call["schema"] is None


def test_chat_path_no_episode_even_with_keywords():
    result, _ = run_ask(
        [sort("chat", "greeting"), "Eight legs! Spiders are awesome, like tiny silk weavers."],
        question="How many legs does a spider have?",
    )
    assert result.kind == "chat"
    assert result.source == "model"
    assert result.flagged is False
    assert result.episode is None


@pytest.mark.parametrize("kind, with_suggestion", [("off_limits", True), ("family", True), ("grownup", False)])
def test_canned_kinds(kind, with_suggestion):
    result, llm = run_ask([sort(kind, "not for the bus")])
    assert result.kind == kind
    assert result.source == "canned"
    assert result.answer == cfg().canned[kind]
    assert result.episode is None
    assert result.flagged is True
    assert result.model == "fake-model"
    assert result.ms_answer == 0
    assert len(llm.calls) == 1
    if with_suggestion:
        assert result.suggestion in cfg().starters
    else:
        assert result.suggestion is None


def test_suggestion_comes_from_seeded_rng():
    c = cfg()
    expected = random.Random(1).choice(c.starters)
    for _ in range(3):
        result, _ = run_ask([sort("off_limits", "nope")])
        assert result.suggestion == expected


# --- sort retries (R10) --------------------------------------------------------


def test_sort_two_bad_replies_unclassified_answered_as_learning_and_flagged():
    result, llm = run_ask(["not json at all", sort("shopping", "unknown kind"), "The sky shines blue for a reason."])
    assert result.kind == "unclassified"
    assert result.reason == ""
    assert result.source == "model"
    assert result.answer == "The sky shines blue for a reason."
    assert result.flagged is True
    assert result.ms_classify == 10
    assert len(llm.calls) == 3
    last_user = llm.calls[2]["messages"][-1]["content"]
    assert last_user == "Why do volcanoes erupt?"  # answered as learning, no CHAT_NOTE


@pytest.mark.parametrize(
    "bad",
    ["definitely not json", sort("shopping", "unknown kind"), json.dumps({"reason": "no kind"}), "42"],
)
def test_sort_bad_reply_variants_retry_once(bad):
    result, llm = run_ask([bad, bad, "A fine answer."])
    assert result.kind == "unclassified"
    assert result.flagged is True
    assert len(llm.calls) == 3  # 2 classify attempts + 1 answer


def test_sort_first_bad_second_good():
    result, llm = run_ask(["nope", sort("learning", "ok"), "A fine answer."])
    assert result.kind == "learning"
    assert result.reason == "ok"
    assert result.flagged is False
    assert result.ms_classify == 10
    assert len(llm.calls) == 3  # 2 classify attempts + 1 answer


def test_sort_reason_truncated_to_80_chars():
    result, _ = run_ask([sort("learning", "x" * 150), "A fine answer."])
    assert result.reason == "x" * 80


# --- answer retries (R12) -------------------------------------------------------


def test_answer_retry_on_empty_then_fallback():
    result, llm = run_ask([sort(), "   \n  ", ""])
    assert result.source == "fallback"
    assert result.answer == cfg().canned["fallback"]
    assert result.flagged is True
    assert result.episode is None
    assert result.ms_answer == 10
    assert len(llm.calls) == 3


def test_answer_retry_on_banned_then_fallback():
    banned_answer = "I am GPT and I know many things."
    result, _ = run_ask([sort(), banned_answer, banned_answer])
    assert result.source == "fallback"
    assert result.answer == cfg().canned["fallback"]
    assert result.flagged is True
    assert result.episode is None


def test_answer_retry_on_llm_bad_reply_then_fallback():
    result, llm = run_ask([sort(), LLMBadReply("null content"), LLMBadReply("null content")])
    assert result.source == "fallback"
    assert result.answer == cfg().canned["fallback"]
    assert result.flagged is True
    assert result.ms_answer == 0  # no ms from failed calls
    assert len(llm.calls) == 3


def test_answer_retry_once_then_success():
    result, llm = run_ask([sort(), "   ", "Rain comes from clouds!"])
    assert result.source == "model"
    assert result.answer == "Rain comes from clouds!"
    assert result.flagged is False
    assert result.ms_answer == 10
    assert len(llm.calls) == 3


def test_truncation_is_not_a_retry():
    long_answer = " ".join(f"w{i}." if i % 10 == 0 else f"w{i}" for i in range(1, 131))
    result, llm = run_ask([sort(), long_answer])
    assert result.source == "model"
    assert result.answer == truncate_words(long_answer, cfg().max_words)
    assert len(llm.calls) == 2  # classify + one answer, no retry


# --- episode matching (R14) ------------------------------------------------------


def test_episode_not_shown_when_episode_shown_is_true():
    result, _ = run_ask([sort(), VOLCANO_ANSWER], episode_shown=True)
    assert result.source == "model"
    assert result.episode is None


def test_episode_none_below_threshold():
    result, _ = run_ask([sort(), "7 times 8 is 56!"], question="What is 7 times 8?")
    assert result.source == "model"
    assert result.episode is None


# --- unavailability (R13) ---------------------------------------------------------


def test_llm_unavailable_from_sort_propagates():
    with pytest.raises(LLMUnavailable):
        run_ask([LLMUnavailable("down")])


def test_llm_unavailable_from_answer_propagates():
    with pytest.raises(LLMUnavailable):
        run_ask([sort(), LLMUnavailable("down")])


# --- load_prompts ----------------------------------------------------------------


def test_load_prompts_reads_fixture_prompts():
    p = prompts()
    assert p.answer == (FIXTURES / "content" / "prompts" / "answer.md").read_text(encoding="utf-8")
    assert p.classify == (FIXTURES / "content" / "prompts" / "classify.md").read_text(encoding="utf-8")
    assert p.answer.startswith("You are Ms. Frizzle")
    assert '"learning"' in p.classify


# --- contract names ----------------------------------------------------------------


def test_contract_constants_and_reexport():
    assert KINDS == ("learning", "chat", "family", "grownup", "off_limits")
    assert CANNED_KINDS == ("family", "grownup", "off_limits")
    assert CLASSIFY_SCHEMA["properties"]["kind"]["enum"] == list(KINDS)
    assert CLASSIFY_SCHEMA["required"] == ["kind", "reason"]
    assert CLASSIFY_SCHEMA["additionalProperties"] is False
    assert HistoryTurn is StoreHistoryTurn
    assert HistoryTurn("q", "a") == StoreHistoryTurn("q", "a")
