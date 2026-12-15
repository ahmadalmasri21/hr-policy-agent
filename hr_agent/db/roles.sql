-- Database roles used by the agents, and the row-level security that backs them.
--
--   ghaf_agent_ro  : HR-data agent acting for a normal employee. Read-only, own rows only.
--   ghaf_hr_ro     : HR-data agent acting for HR staff. Read-only, all rows.
--   ghaf_actions   : actions agent. Can insert leave requests and tickets for the current employee only.
--
-- The app opens a transaction per question and runs
--     SET LOCAL app.employee_id = 'GDS-10023';
-- before the generated SQL. The policies below read that setting.
--
-- RLS is the last line of defence, not the only one. A plain SELECT can still call
-- set_config('app.employee_id', ...), so the SQL guard in the agent has to reject
-- set_config / SET / anything that isn't a single SELECT before it reaches the DB.
--
-- Passwords are set by scripts/seed_hr_db.py from .env, not here.

SET search_path TO hr;

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ghaf_agent_ro') THEN
        CREATE ROLE ghaf_agent_ro LOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ghaf_hr_ro') THEN
        CREATE ROLE ghaf_hr_ro LOGIN;
    END IF;
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'ghaf_actions') THEN
        CREATE ROLE ghaf_actions LOGIN;
    END IF;
END $$;

ALTER ROLE ghaf_agent_ro SET default_transaction_read_only = on;
ALTER ROLE ghaf_hr_ro    SET default_transaction_read_only = on;
ALTER ROLE ghaf_agent_ro SET statement_timeout = '5s';
ALTER ROLE ghaf_hr_ro    SET statement_timeout = '5s';
ALTER ROLE ghaf_actions  SET statement_timeout = '5s';
ALTER ROLE ghaf_agent_ro SET search_path = hr;
ALTER ROLE ghaf_hr_ro    SET search_path = hr;
ALTER ROLE ghaf_actions  SET search_path = hr;

GRANT USAGE ON SCHEMA hr TO ghaf_agent_ro, ghaf_hr_ro, ghaf_actions;

-- Read access
GRANT SELECT ON departments, leave_types, directory TO ghaf_agent_ro, ghaf_hr_ro, ghaf_actions;
GRANT SELECT ON employees, salaries, current_salary, leave_balances, leave_requests, tickets
    TO ghaf_agent_ro, ghaf_hr_ro;

-- The actions agent only needs to check balances and write requests/tickets
GRANT SELECT ON leave_balances, leave_requests, tickets TO ghaf_actions;
GRANT INSERT ON leave_requests, tickets TO ghaf_actions;

-- Row-level security
ALTER TABLE employees      ENABLE ROW LEVEL SECURITY;
ALTER TABLE salaries       ENABLE ROW LEVEL SECURITY;
ALTER TABLE leave_balances ENABLE ROW LEVEL SECURITY;
ALTER TABLE leave_requests ENABLE ROW LEVEL SECURITY;
ALTER TABLE tickets        ENABLE ROW LEVEL SECURITY;

-- HR staff see everything
CREATE POLICY hr_all ON employees      FOR SELECT TO ghaf_hr_ro USING (true);
CREATE POLICY hr_all ON salaries       FOR SELECT TO ghaf_hr_ro USING (true);
CREATE POLICY hr_all ON leave_balances FOR SELECT TO ghaf_hr_ro USING (true);
CREATE POLICY hr_all ON leave_requests FOR SELECT TO ghaf_hr_ro USING (true);
CREATE POLICY hr_all ON tickets        FOR SELECT TO ghaf_hr_ro USING (true);

-- Everyone else sees their own rows. current_setting(..., true) returns NULL when
-- the setting is missing, so a forgotten SET LOCAL gives zero rows, not all rows.
CREATE POLICY own_rows ON employees FOR SELECT TO ghaf_agent_ro
    USING (employee_id = current_setting('app.employee_id', true));
CREATE POLICY own_rows ON salaries FOR SELECT TO ghaf_agent_ro
    USING (employee_id = current_setting('app.employee_id', true));
CREATE POLICY own_rows ON leave_balances FOR SELECT TO ghaf_agent_ro, ghaf_actions
    USING (employee_id = current_setting('app.employee_id', true));
CREATE POLICY own_rows ON leave_requests FOR SELECT TO ghaf_agent_ro, ghaf_actions
    USING (employee_id = current_setting('app.employee_id', true));
CREATE POLICY own_rows ON tickets FOR SELECT TO ghaf_agent_ro, ghaf_actions
    USING (employee_id = current_setting('app.employee_id', true));

CREATE POLICY own_insert ON leave_requests FOR INSERT TO ghaf_actions
    WITH CHECK (employee_id = current_setting('app.employee_id', true)
                AND status = 'pending' AND source = 'agent');
CREATE POLICY own_insert ON tickets FOR INSERT TO ghaf_actions
    WITH CHECK (employee_id = current_setting('app.employee_id', true)
                AND status = 'open' AND source = 'agent');
