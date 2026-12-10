# Working in this repo

## Branches

One branch per build block, merged into `main` when its tests pass.

| Branch | Scope |
|---|---|
| `feat/schema` | Migrations, seed data |
| `feat/matching` | Ranking and explanations |
| `feat/pipeline` | Burst buffer, extraction, routing |
| `feat/followups` | Drafts, approvals, outbox, follow-up worker |
| `feat/ui` | Thread UI and linked pages |
| `feat/evals` | Scenarios and runner |
| `docs/writeup` | README write-up |

## Commits

Conventional commits, present tense, one change per commit.

```
feat(matching): explain each score component
fix(followups): skip rows already claimed after restart
test(pipeline): burst of five texts merges into one turn
docs: add failure modes
chore: scaffold repo
```

## Layout rules

- SQL lives only in `backend/app/store`.
- Routes in `backend/app/api` stay thin and call services.
- Every new behavior gets a test or an eval scenario.
- Migrations are numbered SQL files and never edited after merge; add a new one.
