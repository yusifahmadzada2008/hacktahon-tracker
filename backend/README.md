# Backend

FastAPI + SQLite. API shapes follow `../docs/api_and_json_data_contract.md`.

```sh
pip install -r requirements-dev.txt
cp .env.example .env              # fill in secrets
cp teams.example.json teams.json  # real team list + PINs
uvicorn app.main:create_app --factory --port 8000
python -m pytest
```

The frontend dev server proxies `/api` to port 8000, so `VITE_MOCK=false npm run dev` in `../frontend` talks to this backend.

`.env` (token, secrets) and `teams.json` (PINs) are git-ignored. Never commit them.

## Teams

`teams.json` is loaded on every start and upserted by `id`, so editing it and restarting is how teams are added, renamed or given new PINs. `repoName` must match the team's repo name in the organisation. Board order follows the file.

## GitHub tracking: webhooks only

The running backend never calls the GitHub API, so there is no rate limit to hit during the event. Everything comes from one organisation webhook:

1. Deploy the backend somewhere GitHub can reach over HTTPS (for local testing, a tunnel such as `ngrok http 8000` or smee.io).
2. Fill in `GITHUB_TOKEN` (scope `admin:org_hook`), `GITHUB_ORG` and `GITHUB_WEBHOOK_SECRET` in `.env`.
3. `python scripts/setup_webhook.py https://<host>/api/github/webhook` creates the hook (events `push` and `repository`), or updates the existing one with the same URL, and sends a ping.

What it handles:

- **Signature:** every delivery is checked against `X-Hub-Signature-256`; unsigned or wrongly signed requests get `401`.
- **Repo created:** a `repository` `created` event, or the first push, marks the team's repo as created. A repo is matched to its team by `repoName` the first time, then by its GitHub repo id, so renames keep working. Repos outside `GITHUB_ORG` or not in `teams.json` are ignored.
- **Commits:** each push stores its commits once per team (the same commit on two branches counts once). The board shows the commit count, the head commit of the latest push, and the distinct authors (GitHub username if linked, otherwise the git author name).
- **Duplicates:** deliveries are de-duplicated by `X-GitHub-Delivery`, so redelivering from GitHub's UI is safe.

**Limitation:** with webhooks only, anything that happened before the webhook existed or while the backend was down is not seen. Set the webhook up before teams create repos. If the backend was down, open the org webhook's *Recent Deliveries* on GitHub and redeliver the failed ones; they are applied with their original push time.

## Cutoff lock

The deadline is judged by **GitHub's push time** (`repository.pushed_at` in the push payload), not by commit timestamps, which teams can set to anything. Only pushes GitHub received strictly before `EVENT_END` count:

- The board freezes at the deadline: commit count, last commit and contributors ignore later pushes.
- `GET /api/cutoff-commits` returns, for each team, the default branch head as of the deadline (or the latest pushed branch if the default branch was never pushed). The quality CLI checks out exactly that hash.
- Late pushes are still stored, for audit, but never change any of the above. A late redelivery of an on-time push still counts, because its push time is on time.

## Rehearsal with fake teams

`scripts/simulate_push.py` sends a signed, GitHub-shaped push to a running backend, no GitHub needed:

```sh
python scripts/simulate_push.py code-benders "feat: login" --author aysekaya
python scripts/simulate_push.py code-benders "too late" --pushed-at 2026-12-12T16:00:05Z  # must not show up
```

## Scores

- Jury: one score per jury name per team; resubmitting replaces it. The jury score on the leaderboard is the average over jurors of `workingProduct + creativity + presentation` (max 70).
- Quality (max 20) and process (max 10): posted by the quality CLI and the process script to `POST /api/scores/automated` with the admin key.
- Total = jury + quality + process. Equal totals share a rank.
- The leaderboard stays hidden (no rankings in the response) until a request carries the admin key, or an admin runs `PUT /api/admin/leaderboard {"visible": true}`.

## Settings (`.env`)

| Key | Meaning |
|---|---|
| `EVENT_START`, `EVENT_END` | Event window, ISO 8601 UTC. Restart after changing. |
| `GITHUB_WEBHOOK_SECRET` | Webhook signing secret (required). |
| `ADMIN_KEY` | Admin key for the leaderboard and automation endpoints (required). |
| `GITHUB_ORG` | Only this org's repos are tracked. |
| `GITHUB_TOKEN` | Used only by `scripts/setup_webhook.py`. |
| `DATABASE_PATH`, `TEAMS_FILE` | Default `hackathon.db`, `teams.json`, relative to `backend/`. |
| `CORS_ORIGINS` | Comma-separated browser origins, if the frontend is served from another host. |
