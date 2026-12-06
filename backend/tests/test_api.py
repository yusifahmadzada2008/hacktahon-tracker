from __future__ import annotations

import hashlib
import hmac
import json
from datetime import datetime

import pytest
from fastapi.testclient import TestClient

from app.config import Settings, parse_time
from app.main import create_app

SECRET = "test-secret"
ADMIN = "test-admin"
ORG = "gdg-hack"
START = parse_time("2026-12-12T14:00:00Z")
END = parse_time("2026-12-12T16:00:00Z")

TEAMS = [
    {"id": "team-1", "name": "Code Benders", "repoName": "code-benders", "language": "Python", "pin": "4821"},
    {"id": "team-2", "name": "Syntax Error", "repoName": "syntax-error", "language": "TypeScript", "pin": "1937"},
]


class Clock:
    def __init__(self, t: datetime):
        self.t = t

    def __call__(self) -> datetime:
        return self.t


@pytest.fixture
def clock():
    return Clock(parse_time("2026-12-12T15:00:00Z"))


@pytest.fixture
def client(tmp_path, clock):
    teams_file = tmp_path / "teams.json"
    teams_file.write_text(json.dumps(TEAMS))
    settings = Settings(
        event_start=START,
        event_end=END,
        webhook_secret=SECRET,
        admin_key=ADMIN,
        github_org=ORG,
        db_path=str(tmp_path / "test.db"),
        teams_file=str(teams_file),
    )
    with TestClient(create_app(settings, clock)) as c:
        yield c


def repo_payload(name: str, pushed_at: str, repo_id: int = 1, owner: str = ORG) -> dict:
    return {
        "id": repo_id,
        "name": name,
        "full_name": f"{owner}/{name}",
        "owner": {"login": owner},
        "html_url": f"https://github.com/{owner}/{name}",
        "clone_url": f"https://github.com/{owner}/{name}.git",
        "default_branch": "main",
        "language": None,
        "created_at": int(parse_time("2026-12-12T14:01:00Z").timestamp()),
        "pushed_at": int(parse_time(pushed_at).timestamp()),
    }


def commit(sha: str, message: str, author: str, ts: str = "2026-12-12T14:30:00+03:00") -> dict:
    return {"id": sha, "message": message, "timestamp": ts, "author": {"name": author.title(), "username": author}}


def send(client, event: str, payload: dict, delivery: str = "", secret: str = SECRET):
    body = json.dumps(payload).encode()
    sig = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return client.post(
        "/api/github/webhook",
        content=body,
        headers={"X-GitHub-Event": event, "X-GitHub-Delivery": delivery, "X-Hub-Signature-256": sig,
                 "Content-Type": "application/json"},
    )


def push(client, repo: str, commits: list[dict], pushed_at: str, ref: str = "refs/heads/main", delivery: str = "",
         repo_id: int = 1, owner: str = ORG):
    payload = {
        "ref": ref,
        "before": "0" * 40,
        "after": commits[-1]["id"],
        "deleted": False,
        "forced": False,
        "commits": commits,
        "head_commit": commits[-1],
        "pusher": {"name": "x"},
        "repository": repo_payload(repo, pushed_at, repo_id, owner),
    }
    return send(client, "push", payload, delivery)


def team(client, team_id: str) -> dict:
    return next(t for t in client.get("/api/board").json()["teams"] if t["id"] == team_id)


# --- Board & webhooks -------------------------------------------------------


def test_board_shape_before_any_push(client):
    board = client.get("/api/board").json()
    assert board["event"] == {
        "status": "RUNNING",
        "startTime": "2026-12-12T14:00:00Z",
        "endTime": "2026-12-12T16:00:00Z",
        "serverTime": "2026-12-12T15:00:00Z",
        "isLeaderboardVisible": False,
    }
    assert [t["id"] for t in board["teams"]] == ["team-1", "team-2"]
    t = board["teams"][0]
    assert t["repoCreated"] is False and t["repoUrl"] is None and t["commitCount"] == 0 and t["lastCommit"] is None
    assert t["stages"] == dict.fromkeys(
        ["ideaDefined", "repoCreated", "firstWorkingVersion", "mainFeatureDone", "demoReady", "submitted"], False
    )


def test_event_status_follows_clock(client, clock):
    clock.t = parse_time("2026-12-12T13:00:00Z")
    assert client.get("/api/board").json()["event"]["status"] == "UPCOMING"
    clock.t = END
    assert client.get("/api/board").json()["event"]["status"] == "ENDED"


def test_webhook_rejects_bad_signature(client):
    res = send(client, "push", {"repository": {}}, secret="wrong")
    assert res.status_code == 401
    assert res.json() == {"success": False, "message": "Invalid webhook signature."}


def test_ping(client):
    assert send(client, "ping", {"zen": "hi"}).json()["message"] == "pong"


def test_repository_created_event_marks_repo(client):
    send(client, "repository", {"action": "created", "repository": repo_payload("code-benders", "2026-12-12T14:01:00Z")})
    t = team(client, "team-1")
    assert t["repoCreated"] is True
    assert t["repoUrl"] == f"https://github.com/{ORG}/code-benders"
    assert t["commitCount"] == 0


def test_repository_deleted_event(client):
    send(client, "repository", {"action": "created", "repository": repo_payload("code-benders", "2026-12-12T14:01:00Z")})
    send(client, "repository", {"action": "deleted", "repository": repo_payload("code-benders", "2026-12-12T14:01:00Z")})
    assert team(client, "team-1")["repoCreated"] is False


def test_push_tracks_commits_last_commit_and_contributors(client):
    push(client, "code-benders", [commit("a" * 40, "init", "ahmet"), commit("b" * 40, "feat: login\n\nbody", "ayse")],
         "2026-12-12T14:30:00Z")
    push(client, "code-benders", [commit("c" * 40, "fix", "ahmet", "2026-12-12T15:10:05Z")], "2026-12-12T15:10:06Z")
    t = team(client, "team-1")
    assert t["repoCreated"] is True
    assert t["commitCount"] == 3
    assert t["lastCommit"] == {"hash": "ccccccc", "message": "fix", "author": "ahmet", "timestamp": "2026-12-12T15:10:05Z"}
    assert t["contributors"] == ["ahmet", "ayse"]


def test_commit_timestamp_is_normalised_to_utc(client):
    push(client, "code-benders", [commit("a" * 40, "init", "ahmet", "2026-12-12T17:30:00+03:00")], "2026-12-12T14:30:00Z")
    assert team(client, "team-1")["lastCommit"]["timestamp"] == "2026-12-12T14:30:00Z"


def test_same_commit_on_two_branches_counts_once(client):
    c = commit("a" * 40, "init", "ahmet")
    push(client, "code-benders", [c], "2026-12-12T14:30:00Z")
    push(client, "code-benders", [c], "2026-12-12T14:31:00Z", ref="refs/heads/feature")
    assert team(client, "team-1")["commitCount"] == 1


def test_duplicate_delivery_is_ignored(client):
    push(client, "code-benders", [commit("a" * 40, "init", "ahmet")], "2026-12-12T14:30:00Z", delivery="d-1")
    res = push(client, "code-benders", [commit("b" * 40, "again", "ahmet")], "2026-12-12T14:31:00Z", delivery="d-1")
    assert res.json()["message"] == "duplicate delivery ignored"
    assert team(client, "team-1")["commitCount"] == 1


def test_unknown_repo_and_foreign_org_are_ignored(client):
    res = push(client, "not-a-team", [commit("a" * 40, "x", "y")], "2026-12-12T14:30:00Z", repo_id=99)
    assert "not a registered team repo" in res.json()["message"]
    push(client, "code-benders", [commit("b" * 40, "x", "y")], "2026-12-12T14:30:00Z", owner="someone-else")
    assert team(client, "team-1")["repoCreated"] is False


def test_repo_matched_by_id_after_rename(client):
    push(client, "code-benders", [commit("a" * 40, "init", "ahmet")], "2026-12-12T14:30:00Z", repo_id=7)
    push(client, "code-benders-v2", [commit("b" * 40, "more", "ahmet")], "2026-12-12T14:40:00Z", repo_id=7)
    t = team(client, "team-1")
    assert t["commitCount"] == 2
    assert t["repoUrl"].endswith("/code-benders-v2")


# --- Cutoff -----------------------------------------------------------------


def test_pushes_after_end_are_ignored_even_with_backdated_commits(client, clock):
    push(client, "code-benders", [commit("a" * 40, "on time", "ahmet")], "2026-12-12T15:59:59Z")
    # Commit timestamps can be faked; GitHub's push time cannot.
    late = commit("b" * 40, "sneaky", "ahmet", "2026-12-12T15:00:00Z")
    push(client, "code-benders", [late], "2026-12-12T16:00:00Z")
    clock.t = parse_time("2026-12-12T16:05:00Z")

    t = team(client, "team-1")
    assert t["commitCount"] == 1
    assert t["lastCommit"]["message"] == "on time"

    cut = client.get("/api/cutoff-commits").json()
    assert cut["locked"] is True and cut["cutoffTime"] == "2026-12-12T16:00:00Z"
    entry = next(e for e in cut["teams"] if e["teamId"] == "team-1")
    assert entry["commitHash"] == "a" * 40
    assert entry["cloneUrl"] == f"https://github.com/{ORG}/code-benders.git"


def test_cutoff_prefers_default_branch(client):
    push(client, "code-benders", [commit("a" * 40, "main work", "ahmet")], "2026-12-12T15:00:00Z")
    push(client, "code-benders", [commit("b" * 40, "wip", "ahmet")], "2026-12-12T15:30:00Z", ref="refs/heads/wip")
    entry = client.get("/api/cutoff-commits").json()["teams"][0]
    assert (entry["ref"], entry["commitHash"]) == ("refs/heads/main", "a" * 40)


def test_cutoff_falls_back_to_other_branch_and_handles_no_repo(client):
    push(client, "code-benders", [commit("b" * 40, "wip", "ahmet")], "2026-12-12T15:30:00Z", ref="refs/heads/dev")
    teams = client.get("/api/cutoff-commits").json()["teams"]
    assert teams[0]["commitHash"] == "b" * 40
    assert teams[1]["commitHash"] is None and teams[1]["cloneUrl"] is None


# --- Stages -----------------------------------------------------------------


def test_stage_update_with_pin(client):
    res = client.patch("/api/teams/team-1/stages", json={"pin": "4821", "stages": {"ideaDefined": True, "demoReady": True}})
    assert res.status_code == 200
    assert res.json() == {"success": True, "message": "Team stages updated successfully."}
    stages = team(client, "team-1")["stages"]
    assert stages["ideaDefined"] and stages["demoReady"] and not stages["submitted"]


def test_stage_update_wrong_pin_and_unknown_team(client):
    res = client.patch("/api/teams/team-1/stages", json={"pin": "1937", "stages": {"ideaDefined": True}})
    assert res.status_code == 401
    assert res.json() == {"success": False, "message": "Invalid team PIN code."}
    assert team(client, "team-1")["stages"]["ideaDefined"] is False
    assert client.patch("/api/teams/nope/stages", json={"pin": "1", "stages": {}}).status_code == 404


def test_pin_guessing_is_throttled(client):
    for _ in range(5):
        assert client.patch("/api/teams/team-2/stages", json={"pin": "0000", "stages": {}}).status_code == 401
    assert client.patch("/api/teams/team-2/stages", json={"pin": "1937", "stages": {}}).status_code == 429


# --- Jury & leaderboard -----------------------------------------------------


def score(client, team_id, jury, wp, cr, pr):
    return client.post("/api/jury/scores", json={"teamId": team_id, "juryName": jury, "workingProduct": wp,
                                                 "creativity": cr, "presentation": pr})


def test_jury_score_validation(client):
    assert score(client, "team-1", "J1", 30, 25, 15).status_code == 201
    res = score(client, "team-1", "J1", 31, 25, 15)
    assert res.status_code == 422 and res.json()["success"] is False
    assert score(client, "nope", "J1", 1, 1, 1).status_code == 404
    assert score(client, "team-1", "   ", 1, 1, 1).status_code == 422


def test_leaderboard_hidden_until_admin(client):
    score(client, "team-1", "J1", 20, 20, 10)
    hidden = client.get("/api/leaderboard")
    assert hidden.json() == {"isVisible": False, "rankings": []}
    assert client.get("/api/leaderboard", headers={"X-Admin-Key": "wrong"}).status_code == 401
    revealed = client.get("/api/leaderboard", headers={"X-Admin-Key": ADMIN}).json()
    assert revealed["isVisible"] is True and len(revealed["rankings"]) == 2


def test_admin_can_make_leaderboard_public(client):
    assert client.put("/api/admin/leaderboard", json={"visible": True}).status_code == 401
    assert client.put("/api/admin/leaderboard", json={"visible": True}, headers={"X-Admin-Key": ADMIN}).status_code == 200
    assert client.get("/api/leaderboard").json()["isVisible"] is True
    assert client.get("/api/board").json()["event"]["isLeaderboardVisible"] is True


def test_leaderboard_totals_and_ranking(client):
    score(client, "team-1", "J1", 30, 20, 10)  # 60
    score(client, "team-1", "J2", 20, 20, 10)  # 50 -> avg 55
    score(client, "team-1", "j2", 26, 20, 10)  # same juror (case-insensitive) corrects: 56 -> avg 58
    score(client, "team-2", "J1", 25, 20, 13)  # 58

    auth = {"X-Admin-Key": ADMIN}
    assert client.post("/api/scores/automated", json={"scores": [{"teamId": "team-1", "qualityScore": 18.5}]}).status_code == 401
    client.post("/api/scores/automated", headers=auth, json={"scores": [
        {"teamId": "team-1", "qualityScore": 18.5},
        {"teamId": "team-2", "qualityScore": 16.0},
    ]})
    # Process score arrives later from a different script; quality must survive.
    client.post("/api/scores/automated", headers=auth, json={"scores": [
        {"teamId": "team-1", "processScore": 9},
        {"teamId": "team-2", "processScore": 10},
    ]})
    rows = client.get("/api/leaderboard", headers=auth).json()["rankings"]
    assert rows[0] == {"rank": 1, "teamId": "team-1", "teamName": "Code Benders", "juryScore": 58.0,
                       "qualityScore": 18.5, "processScore": 9.0, "totalScore": 85.5}
    assert rows[1]["teamId"] == "team-2" and rows[1]["totalScore"] == 84.0 and rows[1]["rank"] == 2


def test_tied_totals_share_rank(client):
    score(client, "team-1", "J1", 10, 10, 10)
    score(client, "team-2", "J1", 10, 10, 10)
    rows = client.get("/api/leaderboard", headers={"X-Admin-Key": ADMIN}).json()["rankings"]
    assert [r["rank"] for r in rows] == [1, 1]


def test_automated_scores_validate_range_and_team(client):
    auth = {"X-Admin-Key": ADMIN}
    assert client.post("/api/scores/automated", headers=auth,
                       json={"scores": [{"teamId": "team-1", "qualityScore": 21}]}).status_code == 422
    assert client.post("/api/scores/automated", headers=auth,
                       json={"scores": [{"teamId": "ghost", "qualityScore": 5}]}).status_code == 404
