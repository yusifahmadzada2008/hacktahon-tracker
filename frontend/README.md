# Frontend

React + Vite + TypeScript. API shapes follow `../docs/api_and_json_data_contract.md`.

```sh
npm install
npm run dev      # http://localhost:5173
npm run build
```

## Screens

| Route | Screen |
|---|---|
| `#/` | Live progress board (projector) |
| `#/team` | Team milestone check-in (PIN) |
| `#/jury` | Jury scoring form (mobile) |
| `#/leaderboard` | Final standings, hidden until unlocked with the admin key |

## Mock mode

Mock mode is on by default and serves `public/mock/*.json`. Run with `VITE_MOCK=false` to call the real `/api` endpoints.

- Team PIN: `1234`
- Admin key: `admin`
- Team check-ins are kept in `localStorage`, so an open board tab picks them up on its next poll.
- Add `?skip=40` (minutes) to the board URL to preview other states: `40` final ten minutes, `60` time's up, `-80` before start.
