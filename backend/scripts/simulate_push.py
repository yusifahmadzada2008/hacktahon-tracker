"""Send a signed, GitHub-shaped push webhook to a running backend. For rehearsals
with fake teams when no real org/webhook is wired up yet.

    python scripts/simulate_push.py code-benders "feat: add login" --author aysekaya
    python scripts/simulate_push.py code-benders "late fix" --pushed-at 2026-12-12T16:00:05Z

--pushed-at fakes GitHub's push time, so you can check that pushes at or after
EVENT_END are ignored.
"""

from __future__ import annotations

import argparse
import hashlib
import hmac
import json
import os
import secrets
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path

from dotenv import load_dotenv


def main() -> None:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("repo", help="team repo name, as in teams.json")
    p.add_argument("message", help="commit message")
    p.add_argument("--author", default="tester")
    p.add_argument("--branch", default="main")
    p.add_argument("--pushed-at", help="ISO time GitHub received the push (default: now)")
    p.add_argument("--url", default="http://localhost:8000/api/github/webhook")
    args = p.parse_args()

    org = os.getenv("GITHUB_ORG") or "test-org"
    secret = os.environ["GITHUB_WEBHOOK_SECRET"]
    pushed = datetime.fromisoformat(args.pushed_at.replace("Z", "+00:00")) if args.pushed_at else datetime.now(UTC)
    sha = secrets.token_hex(20)
    commit = {
        "id": sha,
        "message": args.message,
        "timestamp": pushed.isoformat(),
        "author": {"name": args.author, "email": f"{args.author}@example.com", "username": args.author},
        "distinct": True,
    }
    payload = {
        "ref": f"refs/heads/{args.branch}",
        "before": "0" * 40,
        "after": sha,
        "created": False,
        "deleted": False,
        "forced": False,
        "commits": [commit],
        "head_commit": commit,
        "pusher": {"name": args.author},
        "repository": {
            "id": int(hashlib.sha256(args.repo.encode()).hexdigest()[:8], 16),
            "name": args.repo,
            "full_name": f"{org}/{args.repo}",
            "owner": {"login": org},
            "html_url": f"https://github.com/{org}/{args.repo}",
            "clone_url": f"https://github.com/{org}/{args.repo}.git",
            "default_branch": "main",
            "created_at": int(pushed.timestamp()),
            "pushed_at": int(pushed.timestamp()),
        },
    }
    body = json.dumps(payload).encode()
    req = urllib.request.Request(
        args.url,
        data=body,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "X-GitHub-Event": "push",
            "X-GitHub-Delivery": str(uuid.uuid4()),
            "X-Hub-Signature-256": "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest(),
        },
    )
    with urllib.request.urlopen(req) as res:
        print(res.status, res.read().decode())


if __name__ == "__main__":
    main()
