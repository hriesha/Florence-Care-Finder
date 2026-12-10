-- 002_search_state.sql
-- What a care request is searching for, how Dana wants it ranked, and shortlist versions.

ALTER TABLE care_requests
    ADD COLUMN specialty   text,                          -- NULL until Dana says what kind of specialist
    ADD COLUMN preferences jsonb NOT NULL DEFAULT '{}';   -- matching.preferences.Preferences as JSON

-- A re-rank adds a new version instead of rewriting the old one. Highest version is current.
ALTER TABLE shortlists ADD COLUMN version int NOT NULL DEFAULT 1;
CREATE INDEX shortlists_current ON shortlists (care_request_id, version, rank);

-- A correction points the old fact at the new one before the new one exists in the same
-- transaction, so the check has to wait until commit.
ALTER TABLE facts ALTER CONSTRAINT facts_superseded_by_fkey DEFERRABLE INITIALLY DEFERRED;
