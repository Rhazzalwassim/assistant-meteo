"""Historique SQLite (une ligne par jour, uniquement des messages validés)."""
from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import date, datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS messages (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    date                TEXT NOT NULL UNIQUE,
    city                TEXT NOT NULL,
    category            TEXT NOT NULL,
    weather_json        TEXT NOT NULL,
    weather_source      TEXT,
    text                TEXT NOT NULL,
    advice              TEXT NOT NULL,
    similarity_max      REAL,
    attempts            INTEGER,
    source              TEXT NOT NULL CHECK (source IN ('ai', 'fallback')),
    model               TEXT,
    channel             TEXT,
    provider_message_id TEXT,
    status              TEXT NOT NULL CHECK (status IN ('pending', 'approved', 'sent', 'failed')),
    created_at          TEXT NOT NULL,
    sent_at             TEXT
);
CREATE INDEX IF NOT EXISTS idx_messages_date ON messages(date);
"""


def _now() -> str:
    return datetime.now().isoformat(timespec="seconds")


class Storage:
    def __init__(self, db_path: str | Path):
        self.db_path = str(db_path)
        if self.db_path != ":memory:":
            Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._mem = sqlite3.connect(":memory:") if self.db_path == ":memory:" else None
        with self._conn() as con:
            con.executescript(SCHEMA)

    @contextmanager
    def _conn(self):
        con = self._mem or sqlite3.connect(self.db_path)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        finally:
            if self._mem is None:
                con.close()

    # ------------------------------------------------------------ écriture
    def save_message(self, rec: dict) -> int:
        """Insère (ou remplace si non encore envoyé) le message du jour."""
        existing = self.get_by_date(rec["date"])
        if existing and existing["status"] == "sent":
            raise ValueError(f"Un message a déjà été envoyé le {rec['date']}")
        row = {
            "date": rec["date"],
            "city": rec["city"],
            "category": rec["category"],
            "weather_json": json.dumps(rec["weather"], ensure_ascii=False),
            "weather_source": rec["weather"].get("source"),
            "text": rec["text"],
            "advice": rec["advice"],
            "similarity_max": rec.get("similarity_max"),
            "attempts": rec.get("attempts"),
            "source": rec["source"],
            "model": rec.get("model"),
            "channel": rec.get("channel"),
            "provider_message_id": rec.get("provider_message_id"),
            "status": rec.get("status", "pending"),
            "created_at": rec.get("created_at") or _now(),
            "sent_at": rec.get("sent_at"),
        }
        cols = ", ".join(row)
        marks = ", ".join(f":{k}" for k in row)
        with self._conn() as con:
            if existing:
                con.execute("DELETE FROM messages WHERE date = ?", (rec["date"],))
            cur = con.execute(f"INSERT INTO messages ({cols}) VALUES ({marks})", row)
            return cur.lastrowid

    def update_status(self, day: str, status: str, provider_message_id: str | None = None, channel: str | None = None):
        sent_at = _now() if status == "sent" else None
        with self._conn() as con:
            con.execute(
                "UPDATE messages SET status = ?, sent_at = COALESCE(?, sent_at), "
                "provider_message_id = COALESCE(?, provider_message_id), channel = COALESCE(?, channel) "
                "WHERE date = ?",
                (status, sent_at, provider_message_id, channel, day),
            )

    # ------------------------------------------------------------ lecture
    def get_by_date(self, day: str) -> dict | None:
        with self._conn() as con:
            r = con.execute("SELECT * FROM messages WHERE date = ?", (day,)).fetchone()
        return dict(r) if r else None

    def category_history(self, today: date, days: int = 30) -> list[dict]:
        start = (today - timedelta(days=days)).isoformat()
        with self._conn() as con:
            rows = con.execute(
                "SELECT date, category FROM messages WHERE date >= ? AND date < ? ORDER BY date",
                (start, today.isoformat()),
            ).fetchall()
        return [dict(r) for r in rows]

    def advices_since(self, today: date, days: int = 365) -> list[str]:
        start = (today - timedelta(days=days)).isoformat()
        with self._conn() as con:
            rows = con.execute(
                "SELECT advice FROM messages WHERE date >= ? AND date < ? ORDER BY date DESC",
                (start, today.isoformat()),
            ).fetchall()
        return [r["advice"] for r in rows]

    def last_advices(self, today: date, n: int = 20) -> list[str]:
        with self._conn() as con:
            rows = con.execute(
                "SELECT advice FROM messages WHERE date < ? ORDER BY date DESC LIMIT ?", (today.isoformat(), n)
            ).fetchall()
        return [r["advice"] for r in rows]

    def history(self, today: date, days: int = 30) -> list[dict]:
        start = (today - timedelta(days=days)).isoformat()
        with self._conn() as con:
            rows = con.execute(
                "SELECT * FROM messages WHERE date >= ? ORDER BY date DESC", (start,)
            ).fetchall()
        return [dict(r) for r in rows]

    def stats(self) -> dict:
        with self._conn() as con:
            total = con.execute("SELECT COUNT(*) FROM messages").fetchone()[0]
            by_cat = {r[0]: r[1] for r in con.execute(
                "SELECT category, COUNT(*) FROM messages GROUP BY category ORDER BY COUNT(*) DESC")}
            by_status = {r[0]: r[1] for r in con.execute("SELECT status, COUNT(*) FROM messages GROUP BY status")}
            fallback = con.execute("SELECT COUNT(*) FROM messages WHERE source = 'fallback'").fetchone()[0]
            avg_attempts = con.execute("SELECT AVG(attempts) FROM messages").fetchone()[0]
        return {
            "total": total,
            "by_category": by_cat,
            "by_status": by_status,
            "fallback_rate": (fallback / total) if total else 0.0,
            "avg_attempts": round(avg_attempts or 0.0, 2),
        }
