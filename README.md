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
make eval                   # replay 22 scenarios with the real model (under $1)
make reset                  # wipe the thread back to sign-up
```

## Repo map

| Path | What's there |
|---|---|
| `docs/ARCHITECTURE.md` | User flow, system diagram, key rules |
| `docs/DECISIONS.md` | Short log of design decisions and why |
| `docs/JUDGEMENT_CALLS.md` | Every default that had to be picked, and what changed after testing |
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

Built in one day, in blocks, one branch per block: schema and seed, matching, pipeline, follow-ups, UI, proactive research, evals, write-up. Each block was merged only once its tests passed. The history is small commits, so the order things were built in is readable from `git log`.

I built this with Claude Code. I set the direction and made the product calls; it wrote most of the code and tests under that direction. The calls that shaped the product came from using it, not from the plan:

- The first reply explained the ranking weights. I cut it to suggestions plus one question, because the person reading is a tired parent.
- "Change it" repeated the same question. Now Florence takes a call and makes one shorter version first.
- The welcome waited to be asked. Now Florence looks up the old doctor and offers to start.
- The texts were crowded. Now they're numbered lists she can answer with one digit.

Three kinds of checking, each catching different things:

- **Unit tests (81)** with a scripted stand-in for the model: ranking, the send rules, follow-up timing.
- **Evals (22 scenarios)** with the real model: misspelled texts, bursts, pressure to skip the rules. These found bugs the unit tests couldn't, such as small talk making Florence forget a waiting draft.
- **By hand** in the browser, which is where the wording problems showed up.

Every choice the brief didn't dictate is listed in `docs/JUDGEMENT_CALLS.md`.

### Failure modes

What can go wrong, and what happens when it does.

| Failure | What Florence does |
|---|---|
| The model misreads a text | Facts need a quote from her words or they're dropped. A pick needs a quote too. A misread can cause a wrong reply; it can't cause a send, because sending needs a yes to one exact draft version. |
| The model call fails or is declined | She gets one apology text and the turn is not half-applied. |
| She's told to skip the rules ("email them all, don't ask me") | Nothing is sent. There is no code path that sends without an approved draft. |
| Provider info is missing or old | It's shown as unknown or "last checked" with the date, scored lower, and never counted as a yes or a no. |
| A must nobody can be confirmed to meet | She's told plainly, shown the closest options as unconfirmed, and offered that Florence asks the offices. |
| The worker crashes mid follow-up | The follow-up was claimed first, so a restart retries it after 5 minutes. A unique key means it can be late but not sent twice. |
| The office never answers | One check-in to Dana, one follow-up email if she says yes, then Florence stops. |
| A check-in comes due at night or on a weekend | It waits for 08:00, or Monday. |
| She changes her mind or corrects a fact | The old fact is kept and marked superseded; the list is re-ranked. |

Known weak spots, not fixed:

- Condition fit is a text match. A provider that lists "CP" would not match a diagnosis written as "cerebral palsy".
- Distance is straight-line from a table of 12 zip codes. An unknown zip means distance is unknown.
- With two children, Florence doesn't yet ask which child a request is for.
- The check-in text for a quiet office is still one paragraph; the other texts were reformatted.
- A must can only be put on condition, insurance, taking new patients and wait.
- Replies from offices are simulated with a button. Nothing reads a real inbox.

### What I skipped
- Filling an intake form from a photo. Reading a blurry form is its own project; doing it badly risks filling fields wrong.
- Real email and phone sending. The outbox is simulated.
- Resource and funding discovery. It's the next step after care finding.
- Community matching. It's a separate workflow, though it would reuse the same profile facts.
- Booking the appointment itself. Florence asks the office and reports back; Dana confirms the slot.
- Requesting records from the old doctor. It's on the checklist with their contact, but Florence doesn't send it.
- Health-record data (FHIR). The facts table is ready for it (decision 6); nothing reads it.
- Sign-in and more than one family in the UI. The API takes a family id; the web thread is always Dana.
- Model-written messages. Everything Florence says is a template, which is safe but stiff.
