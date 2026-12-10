# Architecture

Florence Care Finder: Dana texts Florence to find a specialist for Sam. Florence ranks nearby providers, says why and what it doesn't know, drafts the request, waits for Dana's yes, sends it, and follows up exactly once if the office goes quiet.

## User flow

```mermaid
flowchart TD
    S[Dana signs up: where she moved from, who Sam saw] --> R[Florence looks up the old doctor]
    R --> O{'What should I start with?'}
    O -- '2' --> T[Starter checklist page, built on request]
    T -- taps an item --> D
    O -- '1' or yes --> D
    A[Dana texts: 'need a scoliosis doc for sam, takes our insurance'] --> B{Enough to search?}
    B -- no --> C[One clarifying question]
    C --> A
    B -- yes --> D[Rank providers]
    D --> E[Short numbered text: top 3 + link to shortlist page]
    E --> F{Dana picks one?}
    F -- 'not now' --> Z[Request parked, no nudges]
    F -- yes --> G[Draft request + link to preview page]
    G --> H{Dana approves?}
    H -- edits --> G
    H -- yes --> I[Send to office via outbox]
    I --> J[Awaiting reply]
    J -- reply arrives --> K[Tell Dana, update status]
    J -- promised date passes --> L[One nudge: 'want me to follow up?']
    L -- yes --> I
    L -- no --> Z
    K --> M[Booked or closed]
```

## System

```mermaid
flowchart LR
    subgraph Client
        UI[Web thread UI<br/>phone width, iMessage style]
        PG[Linked pages<br/>shortlist, draft preview]
    end

    subgraph Backend [FastAPI]
        IN[POST /messages] --> BUF[Burst buffer<br/>merge texts within quiet window]
        BUF --> EX[Extractor<br/>Claude structured output<br/>quoted or missing, never guessed]
        EX --> RT[Router<br/>intent + state machine]
        RT --> MT[Matching<br/>filter, score, explain, unknowns]
        RT --> CR[Care requests<br/>draft, approve, send]
        CR --> OB[Outbox<br/>simulated email]
        SCH[Follow-up worker<br/>polls due rows<br/>FOR UPDATE SKIP LOCKED] --> RT
    end

    subgraph Postgres
        T1[(messages<br/>append only)]
        T2[(facts<br/>with source + superseded_by)]
        T3[(providers<br/>fields with verified_at + source)]
        T4[(care_requests + events)]
        T5[(followups<br/>unique key per request/kind/day)]
        T6[(outbox)]
    end

    UI <--> IN
    PG <--> CR
    IN --> T1
    EX --> T2
    MT --> T3
    CR --> T4
    OB --> T6
    SCH --> T5
```

## Key rules

1. **Nothing goes out without Dana's yes.** Every outbound message to a third party passes through `care_requests.state = approved` first. The approval is tied to an exact draft version, so an edited draft needs a new yes.
2. **Florence never invents a fact.** Every extracted value is either quoted from a message (`source_message_id`) or recorded as missing. Provider fields with no data are `NULL` and shown as "unknown", never filled from a guess.
3. **Follow-ups fire once.** The database enforces it: a unique key on `(care_request_id, kind, due_local_date)` plus a claim-then-send worker. A restart can delay a follow-up, never duplicate it.
4. **Time is stored in UTC, scheduled in Dana's zone.** `due_at` is UTC; `tz` is the IANA name. Quiet hours and "by Friday" are resolved in Dana's zone, so DST shifts are handled by the zone database.
5. **History is never overwritten.** Messages are append-only. Corrections create a new fact row and point the old one at it with `superseded_by`.

## Modules

| Path | Responsibility |
|---|---|
| `backend/app/api` | HTTP routes. Thin: validates input, calls services. |
| `backend/app/pipeline` | Burst buffer and extraction from messy text. |
| `backend/app/matching` | Provider filtering, scoring, explanations, unknowns. |
| `backend/app/care` | Care request state machine, drafts, approvals, outbox. |
| `backend/app/followups` | Scheduling and the follow-up worker. |
| `backend/app/store` | Database access. The only place SQL lives. |
| `backend/migrations` | Plain SQL migrations, numbered. |
| `web` | Thread UI and linked pages. |
| `scripts` | Seed data generator, conversation replay. |
| `evals` | Scenario files and the eval runner. |
