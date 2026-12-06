"""GitHub webhook handling: signature check and `push` / `repository` events.

The backend never calls the GitHub API while running; everything comes from
webhooks, so there is no rate limit to hit during the event.
"""

from __future__ import annotations

import hashlib
import hmac
import sqlite3
from datetime import UTC, datetime
from typing import Any

from .config import iso, parse_time


def verify_signature(body: bytes, secret: str, header: str | None) -> bool:
    if not header or not secret:
        return False
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, header)


def _time(value: Any, fallback: datetime) -> str:
    """GitHub sends repository timestamps as unix seconds in push payloads and ISO strings elsewhere."""
    if isinstance(value, int | float) and not isinstance(value, bool):
        return iso(datetime.fromtimestamp(value, UTC))
    if isinstance(value, str) and value:
        try:
            return iso(parse_time(value))
        except ValueError:
            pass
    return iso(fallback)


def _find_team(conn: sqlite3.Connection, repo: dict[str, Any], org: str) -> str | None:
    """Match a repo to a team by repo id first (survives renames), then by name."""
    owner = (repo.get("owner") or {}).get("login", "")
    if org and owner.lower() != org.lower():
        return None
    row = conn.execute("SELECT team_id FROM repos WHERE repo_id = ?", (repo.get("id"),)).fetchone()
    if row:
        return row["team_id"]
    row = conn.execute("SELECT id FROM teams WHERE repo_name = ?", (repo.get("name", ""),)).fetchone()
    return row["id"] if row else None


def _upsert_repo(conn: sqlite3.Connection, team_id: str, repo: dict[str, Any], now: datetime) -> None:
    conn.execute(
        """
        INSERT INTO repos (team_id, repo_id, full_name, html_url, clone_url, default_branch, language, created_at, deleted)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, 0)
        ON CONFLICT (team_id) DO UPDATE SET
            repo_id = excluded.repo_id, full_name = excluded.full_name, html_url = excluded.html_url,
            clone_url = excluded.clone_url, default_branch = excluded.default_branch,
            language = COALESCE(excluded.language, repos.language),
            created_at = COALESCE(repos.created_at, excluded.created_at), deleted = 0
        """,
        (
            team_id,
            repo.get("id"),
            repo.get("full_name"),
            repo.get("html_url"),
            repo.get("clone_url"),
            repo.get("default_branch") or repo.get("master_branch") or "main",
            repo.get("language"),
            _time(repo.get("created_at"), now),
        ),
    )


def _author(commit: dict[str, Any]) -> str:
    author = commit.get("author") or {}
    return author.get("username") or author.get("name") or author.get("email") or "unknown"


def handle_event(
    conn: sqlite3.Connection, event: str, payload: dict[str, Any], delivery_id: str, org: str, now: datetime
) -> str:
    """Apply one webhook delivery. Returns a short description of what happened."""
    if event == "ping":
        return "pong"
    if event not in ("push", "repository"):
        return f"event '{event}' ignored"

    if delivery_id:
        seen = conn.execute("SELECT 1 FROM webhook_deliveries WHERE delivery_id = ?", (delivery_id,)).fetchone()
        if seen:
            return "duplicate delivery ignored"

    repo = payload.get("repository") or {}
    team_id = _find_team(conn, repo, org)
    if not team_id:
        # Not marked as delivered, so it can be redelivered from GitHub once the team is registered.
        return f"repo '{repo.get('full_name')}' is not a registered team repo"

    if delivery_id:
        conn.execute(
            "INSERT INTO webhook_deliveries (delivery_id, event, received_at) VALUES (?, ?, ?)",
            (delivery_id, event, iso(now)),
        )

    if event == "repository":
        action = payload.get("action")
        if action == "deleted":
            conn.execute("UPDATE repos SET deleted = 1 WHERE team_id = ?", (team_id,))
        elif action in ("created", "renamed", "edited", "publicized", "privatized", "unarchived", "transferred"):
            _upsert_repo(conn, team_id, repo, now)
        return f"repository {action} for {team_id}"

    return _handle_push(conn, team_id, payload, delivery_id, now)


def _handle_push(conn: sqlite3.Connection, team_id: str, payload: dict[str, Any], delivery_id: str, now: datetime) -> str:
    repo = payload["repository"]
    _upsert_repo(conn, team_id, repo, now)
    pushed_at = _time(repo.get("pushed_at"), now)

    cur = conn.execute(
        """
        INSERT INTO pushes (delivery_id, team_id, ref, before_sha, after_sha, forced, deleted, pusher, pushed_at, received_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            delivery_id or None,
            team_id,
            payload.get("ref", ""),
            payload.get("before"),
            payload.get("after"),
            int(bool(payload.get("forced"))),
            int(bool(payload.get("deleted"))),
            (payload.get("pusher") or {}).get("name"),
            pushed_at,
            iso(now),
        ),
    )
    push_id = cur.lastrowid

    commits = list(payload.get("commits") or [])
    head = payload.get("head_commit")
    if head:
        commits.append(head)  # a new branch on an existing commit has an empty `commits` list
    for c in commits:
        sha = c.get("id")
        if not sha:
            continue
        # INSERT OR IGNORE keeps the first time a commit reached GitHub, so pushing an old
        # commit to a new branch after the deadline doesn't move it.
        conn.execute(
            """
            INSERT OR IGNORE INTO commits (team_id, sha, message, author, authored_at, pushed_at, push_id)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (team_id, sha, c.get("message", ""), _author(c), _time(c.get("timestamp"), now), pushed_at, push_id),
        )
    return f"push to {payload.get('ref')} recorded for {team_id} ({len(commits) - bool(head)} commits)"
