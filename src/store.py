"""SQLite storage: comments, DMs, short links, clicks, conversions."""

from __future__ import annotations

import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS comments (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    platform    TEXT NOT NULL,
    comment_id  TEXT NOT NULL,
    media_id    TEXT,
    user_id     TEXT NOT NULL,
    username    TEXT,
    text        TEXT NOT NULL,
    campaign    TEXT,
    status      TEXT NOT NULL,
    reason      TEXT,
    created_at  TEXT NOT NULL
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_comments_unique ON comments(platform, comment_id);
CREATE TABLE IF NOT EXISTS dms (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    campaign    TEXT NOT NULL,
    platform    TEXT NOT NULL,
    user_id     TEXT NOT NULL,
    username    TEXT,
    comment_id  TEXT,
    body        TEXT NOT NULL,
    link_token  TEXT,
    status      TEXT NOT NULL,
    error       TEXT,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_dms_user ON dms(campaign, platform, user_id, created_at);
CREATE TABLE IF NOT EXISTS links (
    token       TEXT PRIMARY KEY,
    campaign    TEXT NOT NULL,
    platform    TEXT NOT NULL,
    user_id     TEXT NOT NULL,
    destination TEXT NOT NULL,
    created_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS clicks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    token       TEXT NOT NULL,
    ip          TEXT,
    user_agent  TEXT,
    clicked_at  TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversions (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    token        TEXT NOT NULL,
    value        REAL,
    currency     TEXT,
    note         TEXT,
    converted_at TEXT NOT NULL
);
"""


class Store:
    def __init__(self, path: Path | str) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._local = threading.local()
        self._connections: list[sqlite3.Connection] = []
        self._conn  # open the first connection and create the schema

    @property
    def _conn(self) -> sqlite3.Connection:
        """One connection per thread: the webhook server handles requests in parallel."""
        conn = getattr(self._local, "conn", None)
        if conn is None:
            conn = sqlite3.connect(self.path, check_same_thread=False)
            conn.row_factory = sqlite3.Row
            conn.execute("PRAGMA journal_mode=WAL")
            conn.executescript(SCHEMA)
            conn.commit()
            self._local.conn = conn
            self._connections.append(conn)
        return conn

    def close(self) -> None:
        for conn in self._connections:
            conn.close()
        self._connections.clear()

    # --------------------------------------------------------------- comments
    def record_comment(self, comment, campaign: str | None, status: str, reason: str = "") -> bool:
        """Store a comment. Returns False when this comment was already seen."""
        try:
            self._conn.execute(
                """INSERT INTO comments
                   (platform, comment_id, media_id, user_id, username, text, campaign, status, reason, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (comment.platform, comment.comment_id, comment.media_id, comment.user_id,
                 comment.username, comment.text, campaign, status, reason,
                 comment.created_at.isoformat(timespec="seconds")),
            )
            self._conn.commit()
            return True
        except sqlite3.IntegrityError:
            return False

    def comment_seen(self, platform: str, comment_id: str) -> bool:
        row = self._conn.execute(
            "SELECT 1 FROM comments WHERE platform = ? AND comment_id = ? LIMIT 1",
            (platform, comment_id),
        ).fetchone()
        return row is not None

    # -------------------------------------------------------------------- dms
    def last_dm_at(self, campaign: str, platform: str, user_id: str) -> datetime | None:
        row = self._conn.execute(
            """SELECT created_at FROM dms
               WHERE campaign = ? AND platform = ? AND user_id = ?
               ORDER BY created_at DESC LIMIT 1""",
            (campaign, platform, user_id),
        ).fetchone()
        return datetime.fromisoformat(row["created_at"]) if row else None

    def count_dms_since(self, campaign: str, since: datetime) -> int:
        row = self._conn.execute(
            "SELECT COUNT(*) AS n FROM dms WHERE campaign = ? AND status = 'sent' AND created_at >= ?",
            (campaign, since.isoformat(timespec="seconds")),
        ).fetchone()
        return int(row["n"])

    def record_dm(self, campaign: str, platform: str, user_id: str, username: str,
                  comment_id: str, body: str, link_token: str, status: str,
                  error: str = "", now: datetime | None = None) -> None:
        now = now or datetime.now()
        self._conn.execute(
            """INSERT INTO dms (campaign, platform, user_id, username, comment_id, body,
                                link_token, status, error, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (campaign, platform, user_id, username, comment_id, body, link_token, status,
             error, now.isoformat(timespec="seconds")),
        )
        self._conn.commit()

    # ------------------------------------------------------------------ links
    def create_link(self, token: str, campaign: str, platform: str, user_id: str,
                    destination: str, now: datetime | None = None) -> None:
        now = now or datetime.now()
        self._conn.execute(
            "INSERT INTO links (token, campaign, platform, user_id, destination, created_at) VALUES (?, ?, ?, ?, ?, ?)",
            (token, campaign, platform, user_id, destination, now.isoformat(timespec="seconds")),
        )
        self._conn.commit()

    def link(self, token: str) -> sqlite3.Row | None:
        return self._conn.execute("SELECT * FROM links WHERE token = ?", (token,)).fetchone()

    # ------------------------------------------------------- clicks and sales
    def record_click(self, token: str, ip: str = "", user_agent: str = "", now: datetime | None = None) -> None:
        now = now or datetime.now()
        self._conn.execute(
            "INSERT INTO clicks (token, ip, user_agent, clicked_at) VALUES (?, ?, ?, ?)",
            (token, ip, user_agent, now.isoformat(timespec="seconds")),
        )
        self._conn.commit()

    def record_conversion(self, token: str, value: float | None = None,
                          currency: str = "EGP", note: str = "", now: datetime | None = None) -> bool:
        if self.link(token) is None:
            return False
        now = now or datetime.now()
        self._conn.execute(
            "INSERT INTO conversions (token, value, currency, note, converted_at) VALUES (?, ?, ?, ?, ?)",
            (token, value, currency, note, now.isoformat(timespec="seconds")),
        )
        self._conn.commit()
        return True

    # ----------------------------------------------------------------- report
    def report(self) -> list[dict]:
        rows = self._conn.execute(
            """
            SELECT c.campaign AS campaign,
                   COUNT(*) AS comments,
                   SUM(CASE WHEN c.status = 'sent' THEN 1 ELSE 0 END) AS matched
            FROM comments c
            WHERE c.campaign IS NOT NULL
            GROUP BY c.campaign
            """
        ).fetchall()
        report = []
        for row in rows:
            campaign = row["campaign"]
            sent = self._conn.execute(
                "SELECT COUNT(*) AS n FROM dms WHERE campaign = ? AND status = 'sent'", (campaign,)
            ).fetchone()["n"]
            failed = self._conn.execute(
                "SELECT COUNT(*) AS n FROM dms WHERE campaign = ? AND status = 'failed'", (campaign,)
            ).fetchone()["n"]
            clicks = self._conn.execute(
                """SELECT COUNT(DISTINCT k.token) AS n FROM clicks k
                   JOIN links l ON l.token = k.token WHERE l.campaign = ?""", (campaign,)
            ).fetchone()["n"]
            conversions = self._conn.execute(
                """SELECT COUNT(DISTINCT v.token) AS n FROM conversions v
                   JOIN links l ON l.token = v.token WHERE l.campaign = ?""", (campaign,)
            ).fetchone()["n"]
            revenue = self._conn.execute(
                """SELECT COALESCE(SUM(v.value), 0) AS s FROM conversions v
                   JOIN links l ON l.token = v.token WHERE l.campaign = ?""", (campaign,)
            ).fetchone()["s"]
            report.append({
                "campaign": campaign,
                "comments": int(row["comments"]),
                "dms_sent": int(sent),
                "dms_failed": int(failed),
                "clicks": int(clicks),
                "conversions": int(conversions),
                "revenue": float(revenue or 0),
                "click_rate": round(clicks / sent, 3) if sent else 0.0,
                "conversion_rate": round(conversions / sent, 3) if sent else 0.0,
            })
        return sorted(report, key=lambda item: item["conversions"], reverse=True)

    def counts_by_status(self) -> dict[str, int]:
        rows = self._conn.execute(
            "SELECT status, COUNT(*) AS n FROM comments GROUP BY status"
        ).fetchall()
        return {row["status"]: int(row["n"]) for row in rows}

    def reset(self) -> None:
        for table in ("comments", "dms", "links", "clicks", "conversions"):
            self._conn.execute(f"DELETE FROM {table}")
        self._conn.commit()


def hours_ago(hours: float, now: datetime | None = None) -> datetime:
    return (now or datetime.now()) - timedelta(hours=hours)
