from datetime import datetime, timedelta, timezone

from frizzle.store import HistoryTurn, Store

UTC = timezone.utc

C1 = "a" * 32
C2 = "b" * 32


def make_store(tmp_path):
    return Store(tmp_path / "db" / "frizzle.db")


def add_turn(store, cid, ts, **kw):
    base = dict(
        conversation_id=cid,
        created_at=ts,
        question="q",
        answer="a",
        kind="learning",
        source="model",
        reason="",
        episode_id=None,
        model="m",
        ms_classify=1,
        ms_answer=2,
        flagged=False,
    )
    base.update(kw)
    return store.add_turn(**base)


def test_creates_parent_dir(tmp_path):
    path = tmp_path / "nested" / "dirs" / "frizzle.db"
    store = Store(path)
    assert path.exists()
    assert store.conversations() == []


def test_add_turn_returns_increasing_ids(tmp_path):
    store = make_store(tmp_path)
    assert add_turn(store, C1, datetime(2026, 10, 18, 12, 0, 0, tzinfo=UTC)) == 1
    assert add_turn(store, C1, datetime(2026, 10, 18, 12, 0, 1, tzinfo=UTC)) == 2


def test_created_at_stored_as_utc_iso_z(tmp_path):
    store = make_store(tmp_path)
    add_turn(store, C1, datetime(2026, 10, 18, 14, 3, 22, tzinfo=UTC))
    add_turn(store, C2, datetime(2026, 10, 18, 16, 3, 22, tzinfo=timezone(timedelta(hours=2))))
    add_turn(store, C2, datetime(2026, 10, 18, 9, 0, 0))
    convs = {c["conversation_id"]: c for c in store.conversations()}
    assert convs[C1]["turns"][0]["created_at"] == "2026-10-18T14:03:22Z"
    assert convs[C2]["turns"][0]["created_at"] == "2026-10-18T14:03:22Z"
    assert convs[C2]["turns"][1]["created_at"] == "2026-10-18T09:00:00Z"


def test_turn_dict_has_all_columns_and_bool_flagged(tmp_path):
    store = make_store(tmp_path)
    add_turn(
        store,
        C1,
        datetime(2026, 10, 18, 12, 0, 0, tzinfo=UTC),
        question="why?",
        answer="because",
        kind="off_limits",
        source="canned",
        reason="r",
        episode_id="ep-1",
        model="fake",
        ms_classify=11,
        ms_answer=22,
        flagged=True,
    )
    (turn,) = store.conversations()[0]["turns"]
    assert turn == {
        "id": 1,
        "conversation_id": C1,
        "created_at": "2026-10-18T12:00:00Z",
        "question": "why?",
        "answer": "because",
        "kind": "off_limits",
        "source": "canned",
        "reason": "r",
        "episode_id": "ep-1",
        "model": "fake",
        "ms_classify": 11,
        "ms_answer": 22,
        "flagged": True,
    }
    assert isinstance(turn["flagged"], bool)


def test_history_skips_non_model_r16_example(tmp_path):
    store = make_store(tmp_path)
    add_turn(store, C1, datetime(2026, 10, 18, 12, 0, 0, tzinfo=UTC), question="q1", answer="a1")
    add_turn(
        store,
        C1,
        datetime(2026, 10, 18, 12, 0, 1, tzinfo=UTC),
        question="q2",
        answer="a2",
        kind="family",
        source="canned",
    )
    add_turn(store, C1, datetime(2026, 10, 18, 12, 0, 2, tzinfo=UTC), question="q3", answer="a3")
    history = store.history(C1, 3)
    assert history == [HistoryTurn("q1", "a1"), HistoryTurn("q3", "a3")]


def test_history_keeps_last_n_oldest_first(tmp_path):
    store = make_store(tmp_path)
    for i in range(5):
        add_turn(
            store,
            C1,
            datetime(2026, 10, 18, 12, i, 0, tzinfo=UTC),
            question=f"q{i}",
            answer=f"a{i}",
        )
    history = store.history(C1, 3)
    assert [(t.question, t.answer) for t in history] == [("q2", "a2"), ("q3", "a3"), ("q4", "a4")]


def test_history_empty(tmp_path):
    store = make_store(tmp_path)
    assert store.history(C1, 3) == []


def test_episode_shown(tmp_path):
    store = make_store(tmp_path)
    assert store.episode_shown(C1) is False
    add_turn(store, C1, datetime(2026, 10, 18, 12, 0, 0, tzinfo=UTC))
    assert store.episode_shown(C1) is False
    assert store.episode_shown(C2) is False
    add_turn(
        store,
        C1,
        datetime(2026, 10, 18, 12, 0, 1, tzinfo=UTC),
        episode_id="spins-a-web",
    )
    assert store.episode_shown(C1) is True
    assert store.episode_shown(C2) is False


def test_conversations_newest_first_with_started_at_and_turns_oldest_first(tmp_path):
    store = make_store(tmp_path)
    add_turn(store, C1, datetime(2026, 10, 18, 9, 0, 0, tzinfo=UTC), question="old")
    add_turn(store, C2, datetime(2026, 10, 18, 10, 0, 0, tzinfo=UTC), question="new")
    add_turn(store, C1, datetime(2026, 10, 18, 11, 0, 0, tzinfo=UTC), question="newer")
    convs = store.conversations()
    assert [c["conversation_id"] for c in convs] == [C1, C2]
    assert convs[0]["started_at"] == "2026-10-18T09:00:00Z"
    assert [t["question"] for t in convs[0]["turns"]] == ["old", "newer"]
    assert convs[0]["flagged"] is False


def test_conversations_flagged_only_and_flag(tmp_path):
    store = make_store(tmp_path)
    add_turn(store, C1, datetime(2026, 10, 18, 9, 0, 0, tzinfo=UTC))
    add_turn(
        store,
        C2,
        datetime(2026, 10, 18, 10, 0, 0, tzinfo=UTC),
        kind="grownup",
        source="canned",
        flagged=True,
    )
    all_convs = store.conversations()
    assert [c["conversation_id"] for c in all_convs] == [C2, C1]
    assert all_convs[0]["flagged"] is True
    flagged = store.conversations(flagged_only=True)
    assert [c["conversation_id"] for c in flagged] == [C2]
    assert [t["flagged"] for t in flagged[0]["turns"]] == [True]


def test_conversations_limit(tmp_path):
    store = make_store(tmp_path)
    ids = [f"conv{i:028d}" for i in range(4)]
    for i, cid in enumerate(ids):
        add_turn(store, cid, datetime(2026, 10, 18, 12, i, 0, tzinfo=UTC))
    convs = store.conversations(limit=2)
    assert [c["conversation_id"] for c in convs] == [ids[3], ids[2]]


def test_delete_all_returns_count_and_keeps_settings(tmp_path):
    store = make_store(tmp_path)
    add_turn(store, C1, datetime(2026, 10, 18, 9, 0, 0, tzinfo=UTC))
    add_turn(store, C2, datetime(2026, 10, 18, 10, 0, 0, tzinfo=UTC))
    store.set_setting("provider", "llm-box")
    assert store.delete_all() == 2
    assert store.conversations() == []
    assert store.get_setting("provider") == "llm-box"
    assert store.delete_all() == 0


def test_prune_boundary(tmp_path):
    store = make_store(tmp_path)
    now = datetime(2026, 10, 18, 12, 0, 0, tzinfo=UTC)
    add_turn(store, C1, datetime(2026, 7, 20, 12, 0, 0, tzinfo=UTC), question="keep")
    add_turn(store, C1, datetime(2026, 7, 20, 11, 59, 59, tzinfo=UTC), question="delete")
    add_turn(store, C1, now, question="fresh")
    assert store.prune(now, 90) == 1
    (conv,) = store.conversations()
    assert [t["question"] for t in conv["turns"]] == ["keep", "fresh"]
    assert store.prune(now, 90) == 0


def test_settings_get_set_default(tmp_path):
    store = make_store(tmp_path)
    assert store.get_setting("provider") is None
    assert store.get_setting("provider", "llm-box") == "llm-box"
    store.set_setting("provider", "llm-box")
    assert store.get_setting("provider") == "llm-box"
    store.set_setting("provider", "claude")
    assert store.get_setting("provider") == "claude"


def test_turns_since_excludes_canned_chat_error_and_older(tmp_path):
    store = make_store(tmp_path)
    t0 = datetime(2026, 10, 18, 12, 0, 0, tzinfo=UTC)
    add_turn(store, C1, t0 - timedelta(minutes=1), question="old")
    add_turn(store, C1, t0, question="a-learning")
    add_turn(store, C1, t0 + timedelta(seconds=1), question="b-chat", kind="chat")
    add_turn(
        store,
        C1,
        t0 + timedelta(seconds=2),
        question="c-canned",
        kind="family",
        source="canned",
        flagged=True,
    )
    add_turn(store, C1, t0 + timedelta(seconds=3), question="d-error", kind="", source="error")
    add_turn(store, C1, t0 + timedelta(seconds=4), question="e-unclassified", kind="unclassified", flagged=True)
    add_turn(store, C2, t0 + timedelta(seconds=5), question="f-learning")
    turns = store.turns_since(t0, 10)
    assert [t["question"] for t in turns] == ["a-learning", "e-unclassified", "f-learning"]
    assert [t["id"] for t in turns] == [2, 6, 7]
    assert [t["conversation_id"] for t in turns] == [C1, C1, C2]
    assert all(t["source"] == "model" for t in turns)
    assert [t["flagged"] for t in turns] == [False, True, False]
    assert isinstance(turns[1]["flagged"], bool)


def test_turns_since_boundary_inclusive(tmp_path):
    store = make_store(tmp_path)
    t0 = datetime(2026, 10, 18, 12, 0, 0, tzinfo=UTC)
    add_turn(store, C1, t0 - timedelta(seconds=1), question="before")
    add_turn(store, C1, t0, question="at")
    assert [t["question"] for t in store.turns_since(t0, 10)] == ["at"]
    assert store.turns_since(t0 + timedelta(seconds=1), 10) == []


def test_turns_since_limit_keeps_oldest_first(tmp_path):
    store = make_store(tmp_path)
    t0 = datetime(2026, 10, 18, 12, 0, 0, tzinfo=UTC)
    for i in range(4):
        add_turn(store, C1, t0 + timedelta(seconds=i), question=f"q{i}")
    assert [t["question"] for t in store.turns_since(t0, 2)] == ["q0", "q1"]
    assert [t["question"] for t in store.turns_since(t0, 10)] == ["q0", "q1", "q2", "q3"]
