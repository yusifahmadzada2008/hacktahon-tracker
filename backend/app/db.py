"""SQLite storage. One connection per request; WAL lets the board read while a webhook writes."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

STAGE_KEYS = ("ideaDefined", "repoCreated", "firstWorkingVersion", "mainFeatureDone", "demoReady", "submitted")

SCHEMA = """
CREATE TABLE IF NOT EXISTS teams (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    repo_name   TEXT NOT NULL UNIQUE COLLATE NOCASE,
    language    TEXT NOT NULL DEFAULT '',
    pin_hash    TEXT NOT NULL,
    sort_order  INTEGER NOT NULL DEFAULT 0
);

-- Manual milestones ticked by the team (PIN protected).
CREATE TABLE IF NOT EXISTS stages (
    team_id     TEXT NOT NULL REFERENCES teams(id),
    stage       TEXT NOT NULL,
    done        INTEGER NOT NULL DEFAULT 0,
    updated_at  TEXT,
    PRIMARY KEY (team_id, stage)
);

-- The team's GitHub repo, as reported by webhooks.
CREATE TABLE IF NOT EXISTS repos (
    team_id         TEXT PRIMARY KEY REFERENCES teams(id),
    repo_id         INTEGER,
    full_name       TEXT,
    html_url        TEXT,
    clone_url       TEXT,
    default_branch  TEXT,
    language        TEXT,
    created_at      TEXT,
    deleted         INTEGER NOT NULL DEFAULT 0
);

-- Every push webhook. pushed_at is GitHub's server time for the push, which
-- teams cannot fake (unlike commit timestamps), so the cutoff is based on it.
CREATE TABLE IF NOT EXISTS pushes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    delivery_id TEXT,
    team_id     TEXT NOT NULL REFERENCES teams(id),
    ref         TEXT NOT NULL,
    before_sha  TEXT,
    after_sha   TEXT,
    forced      INTEGER NOT NULL DEFAULT 0,
    deleted     INTEGER NOT NULL DEFAULT 0,
    pusher      TEXT,
    pushed_at   TEXT NOT NULL,
    received_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS pushes_team_time ON pushes (team_id, pushed_at);

-- Unique commits per team. pushed_at is when the commit first reached GitHub.
CREATE TABLE IF NOT EXISTS commits (
    team_id      TEXT NOT NULL REFERENCES teams(id),
    sha          TEXT NOT NULL,
    message      TEXT NOT NULL DEFAULT '',
    author       TEXT NOT NULL DEFAULT '',
    authored_at  TEXT,
    pushed_at    TEXT NOT NULL,
    push_id      INTEGER REFERENCES pushes(id),
    PRIMARY KEY (team_id, sha)
);

CREATE TABLE IF NOT EXISTS jury_scores (
    team_id          TEXT NOT NULL REFERENCES teams(id),
    jury_name        TEXT NOT NULL COLLATE NOCASE,
    working_product  INTEGER NOT NULL,
    creativity       INTEGER NOT NULL,
    presentation     INTEGER NOT NULL,
    updated_at       TEXT NOT NULL,
    PRIMARY KEY (team_id, jury_name)
);

-- Quality (0-20, from the quality CLI) and process (0-10, from the process script).
CREATE TABLE IF NOT EXISTS automated_scores (
    team_id        TEXT PRIMARY KEY REFERENCES teams(id),
    quality_score  REAL,
    process_score  REAL,
    updated_at     TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS webhook_deliveries (
    delivery_id  TEXT PRIMARY KEY,
    event        TEXT NOT NULL,
    received_at  TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS app_state (
    key    TEXT PRIMARY KEY,
    value  TEXT NOT NULL
);
"""


def hash_pin(team_id: str, pin: str) -> str:
    return hashlib.sha256(f"{team_id}:{pin}".encode()).hexdigest()


class Database:
    def __init__(self, path: str):
        self.path = path
        if path != ":memory:":
            Path(path).parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        """A connection inside one transaction: committed on success, rolled back on error."""
        conn = sqlite3.connect(self.path, timeout=10)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON")
        conn.execute("PRAGMA busy_timeout = 10000")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def init(self) -> None:
        with self.connect() as conn:
            conn.execute("PRAGMA journal_mode = WAL")
            conn.executescript(SCHEMA)

    def seed_teams(self, teams_file: str) -> int:
        """Upsert teams from a JSON list: [{id, name, repoName, language, pin}, ...]."""
        path = Path(teams_file)
        if not path.exists():
            return 0
        teams = json.loads(path.read_text(encoding="utf-8"))
        with self.connect() as conn:
            for order, t in enumerate(teams):
                conn.execute(
                    """
                    INSERT INTO teams (id, name, repo_name, language, pin_hash, sort_order)
                    VALUES (?, ?, ?, ?, ?, ?)
                    ON CONFLICT (id) DO UPDATE SET
                        name = excluded.name, repo_name = excluded.repo_name, language = excluded.language,
                        pin_hash = excluded.pin_hash, sort_order = excluded.sort_order
                    """,
                    (t["id"], t["name"], t["repoName"], t.get("language", ""), hash_pin(t["id"], str(t["pin"])), order),
                )
                conn.executemany(
                    "INSERT OR IGNORE INTO stages (team_id, stage, done) VALUES (?, ?, 0)",
                    [(t["id"], key) for key in STAGE_KEYS],
                )
        return len(teams)
