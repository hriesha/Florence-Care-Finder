-- 005_checklists.sql
-- A starter checklist Florence builds for a family, only when asked. One per family; a rebuild replaces it.

CREATE TABLE checklists (
    family_id   uuid PRIMARY KEY REFERENCES families(id),
    content     jsonb NOT NULL,                 -- what she told us, what Florence found, what to do
    message_id  uuid REFERENCES messages(id),   -- the text where she asked for it
    created_at  timestamptz NOT NULL DEFAULT now(),
    updated_at  timestamptz NOT NULL DEFAULT now()
);
