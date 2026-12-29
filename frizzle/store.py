import sqlite3
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from pathlib import Path

_SCHEMA = """
CREATE TABLE IF NOT EXISTS turns (
  id INTEGER PRIMARY KEY AUTOINCREMENT, conversation_id TEXT NOT NULL, created_at TEXT NOT NULL,
  question TEXT NOT NULL, answer TEXT NOT NULL, kind TEXT NOT NULL, source TEXT NOT NULL, reason TEXT NOT NULL,
  episode_id TEXT, model TEXT NOT NULL, ms_classify INTEGER NOT NULL, ms_answer INTEGER NOT NULL,
  flagged INTEGER NOT NULL);
CREATE INDEX IF NOT EXISTS turns_conv ON turns(conversation_id, id);
CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
"""

TURN_COLUMNS = (
    "id",
    "conversation_id",
    "created_at",
    "question",
    "answer",
    "kind",
    "source",
    "reason",
    "episode_id",
    "model",
    "ms_classify",
    "ms_answer",
    "flagged",
)


@dataclass(frozen=True)
class HistoryTurn:
    question: str
    answer: str


def _fmt(dt: datetime) -> str:
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc).replace(tzinfo=None)
    return dt.strftime("%Y-%m-%dT%H:%M:%SZ")


class Store:
    def __init__(self, path: str | Path):
        self._path = Path(path)
        self._path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)

    @contextmanager
    def _connect(self):
        conn = sqlite3.connect(self._path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    def add_turn(
        self,
        *,
        conversation_id: str,
        created_at: datetime,
        question: str,
        answer: str,
        kind: str,
        source: str,
        reason: str,
        episode_id: str | None,
        model: str,
        ms_classify: int,
        ms_answer: int,
        flagged: bool,
    ) -> int:
        with self._connect() as conn:
            cur = conn.execute(
                "INSERT INTO turns (conversation_id, created_at, question, answer, kind, source, reason,"
                " episode_id, model, ms_classify, ms_answer, flagged)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    conversation_id,
                    _fmt(created_at),
                    question,
                    answer,
                    kind,
                    source,
                    reason,
                    episode_id,
                    model,
                    ms_classify,
                    ms_answer,
                    int(flagged),
                ),
            )
            return cur.lastrowid

    def history(self, conversation_id: str, limit: int) -> list[HistoryTurn]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT question, answer FROM turns"
                " WHERE conversation_id = ? AND source = 'model'"
                " ORDER BY id DESC LIMIT ?",
                (conversation_id, limit),
            ).fetchall()
        return [HistoryTurn(r["question"], r["answer"]) for r in reversed(rows)]

    def episode_shown(self, conversation_id: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM turns WHERE conversation_id = ? AND episode_id IS NOT NULL LIMIT 1",
                (conversation_id,),
            ).fetchone()
        return row is not None

    def conversations(self, *, flagged_only: bool = False, limit: int = 50) -> list[dict]:
        sql = (
            "SELECT conversation_id, MIN(created_at) AS started_at, MAX(id) AS last_id, MAX(flagged) AS flagged"
            " FROM turns GROUP BY conversation_id"
        )
        if flagged_only:
            sql += " HAVING MAX(flagged) = 1"
        sql += " ORDER BY last_id DESC LIMIT ?"
        with self._connect() as conn:
            convs = conn.execute(sql, (limit,)).fetchall()
            result = []
            for c in convs:
                turns = [
                    dict(r)
                    for r in conn.execute(
                        "SELECT " + ", ".join(TURN_COLUMNS) + " FROM turns"
                        " WHERE conversation_id = ? ORDER BY id ASC",
                        (c["conversation_id"],),
                    )
                ]
                for t in turns:
                    t["flagged"] = bool(t["flagged"])
                result.append(
                    {
                        "conversation_id": c["conversation_id"],
                        "started_at": c["started_at"],
                        "flagged": bool(c["flagged"]),
                        "turns": turns,
                    }
                )
            return result

    def turns_since(self, since: datetime, limit: int) -> list[dict]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT " + ", ".join(TURN_COLUMNS) + " FROM turns"
                " WHERE source = 'model' AND kind IN ('learning', 'unclassified') AND created_at >= ?"
                " ORDER BY id ASC LIMIT ?",
                (_fmt(since), limit),
            ).fetchall()
        result = [dict(r) for r in rows]
        for t in result:
            t["flagged"] = bool(t["flagged"])
        return result

    def delete_all(self) -> int:
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM turns")
            return cur.rowcount

    def prune(self, now: datetime, days: int) -> int:
        cutoff = _fmt(now - timedelta(days=days))
        with self._connect() as conn:
            cur = conn.execute("DELETE FROM turns WHERE created_at < ?", (cutoff,))
            return cur.rowcount

    def answer(self, turn_id: int) -> str | None:
        """The stored answer text for one turn; only saved answers can be spoken."""
        with self._connect() as conn:
            row = conn.execute("SELECT answer FROM turns WHERE id = ?", (turn_id,)).fetchone()
        return row["answer"] if row is not None else None

    def get_setting(self, key: str, default: str | None = None) -> str | None:
        with self._connect() as conn:
            row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return row["value"] if row is not None else default

    def set_setting(self, key: str, value: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO settings (key, value) VALUES (?, ?)"
                " ON CONFLICT(key) DO UPDATE SET value = excluded.value",
                (key, value),
            )
