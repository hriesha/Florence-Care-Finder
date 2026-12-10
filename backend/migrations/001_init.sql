-- 001_init.sql
-- Core schema for Florence Care Finder.
-- Rules this schema enforces are listed in docs/ARCHITECTURE.md ("Key rules").

CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- People ---------------------------------------------------------------

CREATE TABLE families (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    parent_name  text NOT NULL,
    phone        text UNIQUE NOT NULL,          -- fake numbers only
    tz           text NOT NULL DEFAULT 'America/Los_Angeles',  -- IANA zone
    quiet_start  time NOT NULL DEFAULT '21:00', -- no proactive nudges after this
    quiet_end    time NOT NULL DEFAULT '08:00',
    created_at   timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE children (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id   uuid NOT NULL REFERENCES families(id),
    first_name  text NOT NULL,
    created_at  timestamptz NOT NULL DEFAULT now()
);

-- Messages: append only, never edited ----------------------------------

CREATE TABLE messages (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id    uuid NOT NULL REFERENCES families(id),
    direction    text NOT NULL CHECK (direction IN ('in', 'out')),
    body         text NOT NULL,
    turn_id      uuid,                          -- set when the burst buffer merges messages into one turn
    received_at  timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX messages_family_time ON messages (family_id, received_at);

-- Facts: what Florence knows, each with where it came from --------------

CREATE TABLE facts (
    id                 uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id          uuid NOT NULL REFERENCES families(id),
    child_id           uuid REFERENCES children(id),
    key                text NOT NULL,            -- e.g. 'insurance_plan', 'zip', 'diagnosis'
    value              text NOT NULL,
    source_message_id  uuid REFERENCES messages(id),
    source_quote       text,                     -- exact words the value came from
    superseded_by      uuid REFERENCES facts(id),-- corrections point old -> new
    created_at         timestamptz NOT NULL DEFAULT now()
);
-- Only one current value per key per child.
CREATE UNIQUE INDEX facts_current
    ON facts (family_id, coalesce(child_id, '00000000-0000-0000-0000-000000000000'::uuid), key)
    WHERE superseded_by IS NULL;

-- Providers: every field can be unknown, and says how fresh it is --------

CREATE TABLE providers (
    id                     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    name                   text NOT NULL,
    specialty              text NOT NULL,        -- e.g. 'pediatric orthopedics'
    subspecialties         text[],               -- e.g. {'neuromuscular scoliosis'}
    lat                    double precision,
    lng                    double precision,
    address                text,
    email                  text,
    phone                  text,
    accepted_plans         text[],               -- NULL = unknown, '{}' = none listed
    accepted_plans_verified_at date,
    accepting_new          boolean,              -- NULL = unknown
    accepting_new_verified_at  date,
    next_opening_days      int,                  -- NULL = unknown
    next_opening_verified_at   date,
    source                 text NOT NULL,        -- where the record came from (all synthetic)
    created_at             timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE provider_notes (
    id           uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    provider_id  uuid NOT NULL REFERENCES providers(id),
    note         text NOT NULL,                  -- synthetic parent feedback
    sentiment    smallint CHECK (sentiment BETWEEN -1 AND 1),
    created_at   timestamptz NOT NULL DEFAULT now()
);

-- Care requests: one search-to-appointment journey -----------------------

CREATE TABLE care_requests (
    id              uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    family_id       uuid NOT NULL REFERENCES families(id),
    child_id        uuid REFERENCES children(id),
    need            text NOT NULL,               -- what Dana asked for, in her words
    state           text NOT NULL DEFAULT 'searching' CHECK (state IN (
                        'searching', 'shortlisted', 'drafted', 'approved',
                        'sent', 'awaiting_reply', 'booked', 'closed', 'parked')),
    chosen_provider uuid REFERENCES providers(id),
    created_at      timestamptz NOT NULL DEFAULT now(),
    updated_at      timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE care_request_events (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    care_request_id  uuid NOT NULL REFERENCES care_requests(id),
    from_state       text,
    to_state         text NOT NULL,
    reason           text,
    message_id       uuid REFERENCES messages(id),  -- the message that caused it, if any
    created_at       timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE shortlists (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    care_request_id  uuid NOT NULL REFERENCES care_requests(id),
    provider_id      uuid NOT NULL REFERENCES providers(id),
    rank             int NOT NULL,
    score            numeric NOT NULL,
    breakdown        jsonb NOT NULL,             -- per-criterion scores and reasons
    unknowns         jsonb NOT NULL,             -- what Florence doesn't know about this provider
    created_at       timestamptz NOT NULL DEFAULT now()
);

-- Drafts and approvals: a yes is tied to one exact version ---------------

CREATE TABLE drafts (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    care_request_id  uuid NOT NULL REFERENCES care_requests(id),
    version          int NOT NULL,
    to_address       text NOT NULL,
    subject          text NOT NULL,
    body             text NOT NULL,
    fact_ids         uuid[] NOT NULL,            -- every fact used in the body
    approved_at      timestamptz,
    approved_by_message uuid REFERENCES messages(id),
    created_at       timestamptz NOT NULL DEFAULT now(),
    UNIQUE (care_request_id, version)
);

-- Outbox: simulated sending, one row per send ---------------------------

CREATE TABLE outbox (
    id          uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    draft_id    uuid NOT NULL UNIQUE REFERENCES drafts(id),  -- a draft is sent at most once
    sent_at     timestamptz NOT NULL DEFAULT now(),
    status      text NOT NULL DEFAULT 'sent' CHECK (status IN ('sent', 'failed'))
);

-- Follow-ups: fire once, enforced by the database ------------------------

CREATE TABLE followups (
    id               uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    care_request_id  uuid NOT NULL REFERENCES care_requests(id),
    kind             text NOT NULL CHECK (kind IN ('nudge_parent', 'chase_office')),
    due_at           timestamptz NOT NULL,       -- UTC
    due_local_date   date NOT NULL,              -- date in the family's zone, for the unique key
    tz               text NOT NULL,
    status           text NOT NULL DEFAULT 'pending' CHECK (status IN (
                         'pending', 'claimed', 'fired', 'cancelled')),
    claimed_at       timestamptz,
    fired_at         timestamptz,
    UNIQUE (care_request_id, kind, due_local_date)
);
CREATE INDEX followups_due ON followups (due_at) WHERE status = 'pending';
