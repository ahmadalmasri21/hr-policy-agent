-- Drafts that wait for the employee's yes. The CLI shows a draft and asks in the same run,
-- but between two API requests it has to be kept somewhere.
--
-- Run it as ghaf_admin after scripts/seed_hr_db.py, which creates the roles. The table is in
-- a schema of its own, so reseeding doesn't drop it. Running it twice does no harm.

CREATE SCHEMA IF NOT EXISTS app;

CREATE TABLE IF NOT EXISTS app.drafts (
    draft_id     uuid PRIMARY KEY DEFAULT gen_random_uuid(),
    employee_id  text        NOT NULL,
    draft        jsonb       NOT NULL,   -- LeaveDraft or TicketDraft
    created_at   timestamptz NOT NULL DEFAULT now(),
    receipt      jsonb                   -- empty until it's confirmed
);

GRANT USAGE ON SCHEMA app TO ghaf_actions;
-- only the receipt can be filled in later, what the employee was shown can't change
GRANT SELECT, INSERT, UPDATE (receipt) ON app.drafts TO ghaf_actions;

ALTER TABLE app.drafts ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS own_rows ON app.drafts;
CREATE POLICY own_rows ON app.drafts TO ghaf_actions
    USING (employee_id = current_setting('app.employee_id', true));
