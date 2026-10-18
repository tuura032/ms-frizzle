from datetime import datetime, timedelta, timezone

from frizzle import __main__ as frizzle_main
from frizzle.export import render_export
from frizzle.store import Store

UTC = timezone.utc
NOW = datetime(2026, 10, 18, 14, 30, 0, tzinfo=UTC)

TURN1 = {
    "id": 4,
    "conversation_id": "a" * 32,
    "created_at": "2026-10-17T09:15:00Z",
    "question": "Why do volcanoes erupt?",
    "answer": "Deep underground, rock gets so hot it melts into magma.",
    "kind": "learning",
    "source": "model",
    "reason": "",
    "episode_id": "blows-its-top",
    "model": "fake-model",
    "ms_classify": 1200,
    "ms_answer": 3400,
    "flagged": False,
}

TURN2 = {
    "id": 9,
    "conversation_id": "b" * 32,
    "created_at": "2026-10-18T10:00:00Z",
    "question": "How do spiders spin webs?",
    "answer": "They squeeze silk out of tiny spigots on their legs.",
    "kind": "unclassified",
    "source": "model",
    "reason": "",
    "episode_id": None,
    "model": "fake-model",
    "ms_classify": 900,
    "ms_answer": 2100,
    "flagged": True,
}

HEADER = (
    "# Ask Ms. Frizzle answers, last {days} days (exported 2026-10-18 14:30 UTC)\n"
    "\n"
    "For each answer below, reply with its number and ok / check / wrong, "
    "plus one short note for check or wrong.\n"
    "Judge facts only; the answers are meant to be short and simple for kids aged 5 to 11.\n"
)


def test_render_export_two_turns_matches_r33():
    expected = (
        HEADER.format(days=7)
        + "\n"
        "## 1. Why do volcanoes erupt?\n"
        "2026-10-17T09:15:00Z · fake-model · turn 4\n"
        "\n"
        "Deep underground, rock gets so hot it melts into magma.\n"
        "\n"
        "## 2. How do spiders spin webs?\n"
        "2026-10-18T10:00:00Z · fake-model · turn 9\n"
        "\n"
        "They squeeze silk out of tiny spigots on their legs.\n"
    )
    assert render_export([TURN1, TURN2], now=NOW, days=7) == expected


def test_render_export_days_in_header():
    assert render_export([TURN1], now=NOW, days=30).startswith(
        "# Ask Ms. Frizzle answers, last 30 days (exported 2026-10-18 14:30 UTC)"
    )


def test_render_export_now_converted_to_utc():
    later = NOW + timedelta(hours=2)
    aware = later.astimezone(timezone(timedelta(hours=2)))
    assert render_export([], now=aware, days=7).startswith(
        "# Ask Ms. Frizzle answers, last 7 days (exported 2026-10-18 16:30 UTC)"
    )


def test_render_export_empty():
    expected = HEADER.format(days=7) + "\nNo answers in this period.\n"
    assert render_export([], now=NOW, days=7) == expected


def test_export_cli_writes_file(tmp_path, capsys, monkeypatch):
    db = tmp_path / "db" / "frizzle.db"
    monkeypatch.setenv("FRIZZLE_DB", str(db))
    store = Store(db)
    store.add_turn(
        conversation_id="a" * 32,
        created_at=datetime(2026, 10, 17, 9, 15, 0, tzinfo=UTC),
        question="Why do volcanoes erupt?",
        answer="Deep underground, rock gets so hot it melts into magma.",
        kind="learning",
        source="model",
        reason="",
        episode_id=None,
        model="fake-model",
        ms_classify=1,
        ms_answer=2,
        flagged=False,
    )
    store.add_turn(
        conversation_id="a" * 32,
        created_at=datetime(2026, 10, 17, 9, 16, 0, tzinfo=UTC),
        question="Family dinner question",
        answer="Canned reply.",
        kind="family",
        source="canned",
        reason="",
        episode_id=None,
        model="fake-model",
        ms_classify=1,
        ms_answer=0,
        flagged=True,
    )
    out = tmp_path / "out" / "export.md"
    assert frizzle_main.main(["export", "--days", "7", "--out", str(out)]) == 0
    printed = capsys.readouterr().out
    assert f"Wrote 1 answers to {out}" in printed
    text = out.read_text(encoding="utf-8")
    assert text.startswith("# Ask Ms. Frizzle answers, last 7 days (exported ")
    assert "## 1. Why do volcanoes erupt?" in text
    assert "Family dinner question" not in text


def test_export_cli_empty_db_writes_zero(tmp_path, capsys, monkeypatch):
    db = tmp_path / "db" / "frizzle.db"
    monkeypatch.setenv("FRIZZLE_DB", str(db))
    out = tmp_path / "empty.md"
    assert frizzle_main.main(["export", "--days", "7", "--out", str(out)]) == 0
    assert f"Wrote 0 answers to {out}" in capsys.readouterr().out
    assert out.read_text(encoding="utf-8") == (
        "# Ask Ms. Frizzle answers, last 7 days (exported "
        + datetime.now(UTC).strftime("%Y-%m-%d %H:%M")
        + " UTC)\n"
        "\n"
        "For each answer below, reply with its number and ok / check / wrong, "
        "plus one short note for check or wrong.\n"
        "Judge facts only; the answers are meant to be short and simple for kids aged 5 to 11.\n"
        "\nNo answers in this period.\n"
    )
