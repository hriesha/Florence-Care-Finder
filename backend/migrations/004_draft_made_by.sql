-- 004_draft_made_by.sql
-- Who shaped each draft version: the standard template, Dana's own note, or Florence's own
-- second attempt after Dana said "change it" without saying how.

ALTER TABLE drafts
    ADD COLUMN made_by text NOT NULL DEFAULT 'template'
        CHECK (made_by IN ('template', 'dana', 'florence'));
