-- 003_draft_kind.sql
-- A draft is either the first request to an office or the one follow-up after it goes quiet.

ALTER TABLE drafts
    ADD COLUMN kind text NOT NULL DEFAULT 'request' CHECK (kind IN ('request', 'follow_up'));
