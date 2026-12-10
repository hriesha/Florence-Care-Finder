# Florence Care Finder

Text Florence to find a specialist for your kid. Florence ranks nearby providers, says why and what it doesn't know, drafts the request, sends it only after you say yes, and follows up once if the office goes quiet.

Interface: texting (web thread). Workflow: finding care (matching and following up).

## Run it

```bash
cp .env.example .env        # add ANTHROPIC_API_KEY
make up                     # Postgres in Docker
make setup                  # install, migrate, seed fake data
make dev                    # API on :8000, web on :5173
```

Open http://localhost:5173 and text as Dana.

```bash
make test                   # unit tests
make eval                   # replay scenarios, print pass/fail
```

## Repo map

| Path | What's there |
|---|---|
| `docs/ARCHITECTURE.md` | User flow, system diagram, key rules |
| `docs/DECISIONS.md` | Short log of design decisions and why |
| `backend/` | FastAPI app, migrations, tests |
| `web/` | Thread UI and linked pages |
| `scripts/` | Seed data and conversation replay |
| `evals/` | Scenarios and eval runner |

## Write-up

### User flow
See `docs/ARCHITECTURE.md#user-flow`.

### System architecture
See `docs/ARCHITECTURE.md#system`.

### Development process
TODO

### Failure modes
TODO

### What I skipped
- Filling an intake form from a photo. Reading a blurry form is its own project; doing it badly risks filling fields wrong.
- Real email and phone sending. The outbox is simulated.
- Resource and funding discovery. It's the next step after care finding.
- Community matching. It's a separate workflow, though it would reuse the same profile facts.
- TODO
