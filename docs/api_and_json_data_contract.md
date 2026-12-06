# API & JSON Data Contract

This document defines the shared API endpoints and JSON payload structures between the **Backend** and **Frontend** teams. Frontend developers can use these exact structures as mock data immediately without waiting for the backend implementation to finish.

---

## 1. Live Progress Board (`GET /api/board`)

Used by the public live projection board (timer + team progress) and the team selection dropdowns.

### Response (`200 OK`)

```json
{
  "event": {
    "status": "RUNNING",
    "startTime": "2026-12-12T14:00:00Z",
    "endTime": "2026-12-12T16:00:00Z",
    "serverTime": "2026-12-12T15:12:30Z",
    "isLeaderboardVisible": false
  },
  "teams": [
    {
      "id": "team-1",
      "name": "Code Benders",
      "repoName": "code-benders",
      "repoUrl": "https://github.com/org-name/code-benders",
      "repoCreated": true,
      "language": "Python",
      "commitCount": 14,
      "lastCommit": {
        "hash": "a1b2c3d",
        "message": "feat: core feature completed",
        "author": "ahmetyilmaz",
        "timestamp": "2026-12-12T15:10:05Z"
      },
      "contributors": [
        "ahmetyilmaz",
        "aysekaya",
        "mehmetdemir"
      ],
      "stages": {
        "ideaDefined": true,
        "repoCreated": true,
        "firstWorkingVersion": true,
        "mainFeatureDone": true,
        "demoReady": false,
        "submitted": false
      }
    },
    {
      "id": "team-2",
      "name": "Syntax Error",
      "repoName": "syntax-error",
      "repoUrl": null,
      "repoCreated": false,
      "language": "TypeScript",
      "commitCount": 0,
      "lastCommit": null,
      "contributors": [],
      "stages": {
        "ideaDefined": true,
        "repoCreated": false,
        "firstWorkingVersion": false,
        "mainFeatureDone": false,
        "demoReady": false,
        "submitted": false
      }
    }
  ]
}
```

---

## 2. Team Stage Check-in (`PATCH /api/teams/:teamId/stages`)

Used by teams to update their manual milestone checkboxes using their assigned team PIN.

### Request Body

```json
{
  "pin": "4821",
  "stages": {
    "ideaDefined": true,
    "repoCreated": true,
    "firstWorkingVersion": true,
    "mainFeatureDone": true,
    "demoReady": true,
    "submitted": false
  }
}
```

### Responses

* **`200 OK` (Valid PIN):**
```json
{
  "success": true,
  "message": "Team stages updated successfully."
}
```

* **`401 Unauthorized` (Invalid PIN):**
```json
{
  "success": false,
  "message": "Invalid team PIN code."
}
```

---

## 3. Jury Scoring Form (`POST /api/jury/scores`)

Used by jury members to submit manual evaluation scores:
* `workingProduct`: 0–30 points
* `creativity`: 0–25 points
* `presentation`: 0–15 points

### Request Body

```json
{
  "teamId": "team-1",
  "juryName": "Jury Member 1",
  "workingProduct": 27,
  "creativity": 21,
  "presentation": 14
}
```

### Response (`201 Created`)

```json
{
  "success": true,
  "message": "Jury score recorded successfully."
}
```

---

## 4. Final Leaderboard & Visibility Lock (`GET /api/leaderboard`)

Combines average jury scores (70 pts), automated code quality score (20 pts), and process score (10 pts) into a 100-point total. While `isVisible` is `false`, the frontend must hide the standings until unlocked by the admin key.

### Response (`200 OK`)

```json
{
  "isVisible": false,
  "rankings": [
    {
      "rank": 1,
      "teamId": "team-1",
      "teamName": "Code Benders",
      "juryScore": 62.0,
      "qualityScore": 18.5,
      "processScore": 9.0,
      "totalScore": 89.5
    },
    {
      "rank": 2,
      "teamId": "team-2",
      "teamName": "Syntax Error",
      "juryScore": 55.0,
      "qualityScore": 16.0,
      "processScore": 8.0,
      "totalScore": 79.0
    }
  ]
}
```

---

## 5. Internal Endpoints (CLI & Admin Sync)

Admin-only endpoints take the admin key in the `X-Admin-Key` header and answer `401` without it.

### `GET /api/cutoff-commits`

The commit each team repo pointed at when time ran out, so the quality CLI evaluates the deadline snapshot. Only pushes GitHub received strictly before `endTime` count (GitHub's push time, not the commit's own timestamp, which teams can fake). `ref` is the default branch, or the most recently pushed branch if the default branch was never pushed. `locked` turns `true` once `endTime` has passed; before that the hashes are still moving.

```json
{
  "locked": true,
  "cutoffTime": "2026-12-12T16:00:00Z",
  "teams": [
    {
      "teamId": "team-1",
      "teamName": "Code Benders",
      "repoName": "code-benders",
      "language": "Python",
      "repoUrl": "https://github.com/org-name/code-benders",
      "cloneUrl": "https://github.com/org-name/code-benders.git",
      "ref": "refs/heads/main",
      "commitHash": "a1b2c3d4e5f6...(40 chars)",
      "pushedAt": "2026-12-12T15:58:41Z"
    },
    {
      "teamId": "team-2", "teamName": "Syntax Error", "repoName": "syntax-error", "language": "TypeScript",
      "repoUrl": null, "cloneUrl": null, "ref": null, "commitHash": null, "pushedAt": null
    }
  ]
}
```

### `POST /api/scores/automated` (admin)

Quality (`0–20`, from the quality CLI; convert the 0–100 score with `score100 / 5`) and process (`0–10`, from the process script). Both fields are optional; an omitted field keeps its stored value, so the two tools can post separately. Unknown `teamId` → `404`, out-of-range value → `422`.

```json
{
  "scores": [
    { "teamId": "team-1", "qualityScore": 18.5 },
    { "teamId": "team-2", "qualityScore": 16.0, "processScore": 8 }
  ]
}
```

### `PUT /api/admin/leaderboard` (admin)

`{ "visible": true }` makes the leaderboard public for everyone (also sets `isLeaderboardVisible` on the board). Without this, `GET /api/leaderboard` returns rankings only to requests carrying a valid `X-Admin-Key`; a wrong key gets `401`.

### `POST /api/github/webhook`

GitHub organisation webhook (`push` and `repository` events, JSON, signed with `X-Hub-Signature-256`). Not for manual use; see `backend/README.md`.

### Errors

Every error body has the same shape as the check-in errors: `{ "success": false, "message": "..." }`. A wrong team PIN five times within a minute gets `429` for that team.