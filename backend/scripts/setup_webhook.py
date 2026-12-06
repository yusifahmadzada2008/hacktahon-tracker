"""Create (or update) the organisation webhook that feeds the backend.

    python scripts/setup_webhook.py https://<public-backend-host>/api/github/webhook

Reads GITHUB_TOKEN, GITHUB_ORG and GITHUB_WEBHOOK_SECRET from backend/.env.
The token needs the `admin:org_hook` scope. Subscribes to `push` and `repository`
events and asks GitHub to send a ping, which the backend answers with "pong".
"""

from __future__ import annotations

import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

from dotenv import load_dotenv

API = "https://api.github.com"


def call(method: str, path: str, token: str, body: dict | None = None):
    req = urllib.request.Request(
        API + path,
        method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req) as res:
            raw = res.read()
            return json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        sys.exit(f"GitHub {method} {path} failed: {e.code} {e.read().decode(errors='replace')}")


def main() -> None:
    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    url = sys.argv[1]
    token, org, secret = (os.getenv(k, "").strip() for k in ("GITHUB_TOKEN", "GITHUB_ORG", "GITHUB_WEBHOOK_SECRET"))
    if not (token and org and secret):
        sys.exit("Set GITHUB_TOKEN, GITHUB_ORG and GITHUB_WEBHOOK_SECRET in backend/.env first.")

    config = {"url": url, "content_type": "json", "secret": secret, "insecure_ssl": "0"}
    hook = {"name": "web", "active": True, "events": ["push", "repository"], "config": config}

    existing = next((h for h in call("GET", f"/orgs/{org}/hooks", token) or [] if h["config"].get("url") == url), None)
    if existing:
        hook_id = existing["id"]
        call("PATCH", f"/orgs/{org}/hooks/{hook_id}", token, hook)
        print(f"Updated webhook {hook_id} on {org} -> {url}")
    else:
        hook_id = call("POST", f"/orgs/{org}/hooks", token, hook)["id"]
        print(f"Created webhook {hook_id} on {org} -> {url}")

    call("POST", f"/orgs/{org}/hooks/{hook_id}/pings", token)
    print("Ping sent. Check Recent Deliveries in the org's webhook settings for a 200 response.")


if __name__ == "__main__":
    main()
