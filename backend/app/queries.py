"""Read models for the API. Everything GitHub-related is computed as of the cutoff:
only pushes GitHub received strictly before EVENT_END count, so later pushes are
stored (for audit) but never change the board, the cutoff commit or the scores.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from typing import Any

from .config import Settings, iso
from .db import STAGE_KEYS

JURY_MAX = 70
QUALITY_MAX = 20
PROCESS_MAX = 10


def event_status(settings: Settings, now: datetime) -> str:
    if now < settings.event_start:
        return "UPCOMING"
    if now >= settings.event_end:
        return "ENDED"
    return "RUNNING"


def leaderboard_visible(conn: sqlite3.Connection) -> bool:
    row = conn.execute("SELECT value FROM app_state WHERE key = 'leaderboard_visible'").fetchone()
    return bool(row and row["value"] == "1")


def set_leaderboard_visible(conn: sqlite3.Connection, visible: bool) -> None:
    conn.execute(
        "INSERT INTO app_state (key, value) VALUES ('leaderboard_visible', ?) "
        "ON CONFLICT (key) DO UPDATE SET value = excluded.value",
        ("1" if visible else "0",),
    )


def _stages(conn: sqlite3.Connection, team_id: str) -> dict[str, bool]:
    done = {r["stage"]: bool(r["done"]) for r in conn.execute("SELECT stage, done FROM stages WHERE team_id = ?", (team_id,))}
    return {key: done.get(key, False) for key in STAGE_KEYS}


def _team_git(conn: sqlite3.Connection, team_id: str, cutoff: str) -> dict[str, Any]:
    repo = conn.execute("SELECT * FROM repos WHERE team_id = ? AND deleted = 0", (team_id,)).fetchone()
    count = conn.execute(
        "SELECT COUNT(*) AS n FROM commits WHERE team_id = ? AND pushed_at < ?", (team_id, cutoff)
    ).fetchone()["n"]
    last = conn.execute(
        """
        SELECT c.sha, c.message, c.author, c.authored_at
        FROM pushes p JOIN commits c ON c.team_id = p.team_id AND c.sha = p.after_sha
        WHERE p.team_id = ? AND p.deleted = 0 AND p.pushed_at < ?
        ORDER BY p.pushed_at DESC, p.id DESC LIMIT 1
        """,
        (team_id, cutoff),
    ).fetchone()
    contributors = [
        r["author"]
        for r in conn.execute(
            """
            SELECT author, MIN(pushed_at) AS first FROM commits
            WHERE team_id = ? AND pushed_at < ? GROUP BY author ORDER BY first, author
            """,
            (team_id, cutoff),
        )
    ]
    return {
        "repo": repo,
        "commitCount": count,
        "lastCommit": {
            "hash": last["sha"][:7],
            "message": last["message"].split("\n", 1)[0],
            "author": last["author"],
            "timestamp": last["authored_at"],
        }
        if last
        else None,
        "contributors": contributors,
    }


def board(conn: sqlite3.Connection, settings: Settings, now: datetime) -> dict[str, Any]:
    cutoff = iso(settings.event_end)
    teams = []
    for t in conn.execute("SELECT * FROM teams ORDER BY sort_order, name"):
        git = _team_git(conn, t["id"], cutoff)
        repo = git["repo"]
        teams.append(
            {
                "id": t["id"],
                "name": t["name"],
                "repoName": t["repo_name"],
                "repoUrl": repo["html_url"] if repo else None,
                "repoCreated": repo is not None,
                "language": t["language"] or (repo["language"] if repo else None) or "",
                "commitCount": git["commitCount"],
                "lastCommit": git["lastCommit"],
                "contributors": git["contributors"],
                "stages": _stages(conn, t["id"]),
            }
        )
    return {
        "event": {
            "status": event_status(settings, now),
            "startTime": iso(settings.event_start),
            "endTime": cutoff,
            "serverTime": iso(now),
            "isLeaderboardVisible": leaderboard_visible(conn),
        },
        "teams": teams,
    }


def cutoff_commits(conn: sqlite3.Connection, settings: Settings, now: datetime) -> dict[str, Any]:
    """The commit each team's repo pointed at when time ran out (default branch, else the latest pushed branch)."""
    cutoff = iso(settings.event_end)
    result = []
    for t in conn.execute("SELECT * FROM teams ORDER BY sort_order, name"):
        repo = conn.execute("SELECT * FROM repos WHERE team_id = ? AND deleted = 0", (t["id"],)).fetchone()
        head = None
        if repo:
            head = conn.execute(
                """
                SELECT ref, after_sha, pushed_at FROM pushes
                WHERE team_id = ? AND deleted = 0 AND pushed_at < ?
                ORDER BY (ref = 'refs/heads/' || ?) DESC, pushed_at DESC, id DESC LIMIT 1
                """,
                (t["id"], cutoff, repo["default_branch"]),
            ).fetchone()
        result.append(
            {
                "teamId": t["id"],
                "teamName": t["name"],
                "repoName": t["repo_name"],
                "language": t["language"] or (repo["language"] if repo else None) or "",
                "repoUrl": repo["html_url"] if repo else None,
                "cloneUrl": repo["clone_url"] if repo else None,
                "ref": head["ref"] if head else None,
                "commitHash": head["after_sha"] if head else None,
                "pushedAt": head["pushed_at"] if head else None,
            }
        )
    return {"locked": now >= settings.event_end, "cutoffTime": cutoff, "teams": result}


def rankings(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT t.id, t.name, t.sort_order,
               (SELECT AVG(working_product + creativity + presentation) FROM jury_scores j WHERE j.team_id = t.id) AS jury,
               a.quality_score AS quality, a.process_score AS process
        FROM teams t LEFT JOIN automated_scores a ON a.team_id = t.id
        """
    ).fetchall()
    scored = []
    for r in rows:
        jury = round(r["jury"] or 0.0, 2)
        quality = round(r["quality"] or 0.0, 2)
        process = round(r["process"] or 0.0, 2)
        scored.append(
            {
                "teamId": r["id"],
                "teamName": r["name"],
                "juryScore": jury,
                "qualityScore": quality,
                "processScore": process,
                "totalScore": round(jury + quality + process, 2),
            }
        )
    scored.sort(key=lambda s: (-s["totalScore"], s["teamName"].lower()))
    # Standard competition ranking: equal totals share a rank (1, 2, 2, 4).
    for i, s in enumerate(scored):
        tied = i > 0 and s["totalScore"] == scored[i - 1]["totalScore"]
        s["rank"] = scored[i - 1]["rank"] if tied else i + 1
    return [{"rank": s.pop("rank"), **s} for s in scored]
