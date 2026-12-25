-- What the actions agent needs on top of schema.sql and roles.sql: reference numbers
-- for new requests and tickets, and pending days that follow the requests.
--
-- Run it as the admin after scripts/seed_hr_db.py. Reseeding drops the hr schema, so
-- run it again after that. Running it twice does no harm.

SET search_path TO hr;

-- Reference numbers. ghaf_actions only sees its own employee's rows, so it can't work
-- out the next number with max(). The sequences start after the seeded data and carry
-- on across years; a gap just means an insert was rolled back.
CREATE SEQUENCE IF NOT EXISTS leave_request_no;
CREATE SEQUENCE IF NOT EXISTS ticket_no;

SELECT setval('leave_request_no', coalesce(max(split_part(request_id, '-', 3)::int), 0) + 1, false)
FROM leave_requests;
SELECT setval('ticket_no', coalesce(max(split_part(ticket_id, '-', 3)::int), 0) + 1, false)
FROM tickets;

ALTER TABLE leave_requests ALTER COLUMN request_id
    SET DEFAULT 'LR-' || to_char(now(), 'YYYY') || '-' || lpad(nextval('leave_request_no')::text, 5, '0');
ALTER TABLE tickets ALTER COLUMN ticket_id
    SET DEFAULT 'HRT-' || to_char(now(), 'YYYY') || '-' || lpad(nextval('ticket_no')::text, 4, '0');

GRANT USAGE ON SEQUENCE leave_request_no, ticket_no TO ghaf_actions;

-- A new pending request reserves its days. SECURITY DEFINER because ghaf_actions has
-- no UPDATE on leave_balances and shouldn't get one.
CREATE OR REPLACE FUNCTION reserve_leave_days() RETURNS trigger
LANGUAGE plpgsql SECURITY DEFINER SET search_path = hr, pg_temp AS $$
DECLARE
    yr        int := extract(year FROM NEW.start_date);
    days_left numeric;
BEGIN
    -- the UPDATE locks the balance row, so two requests at once can't both take the last days
    UPDATE leave_balances
    SET pending = pending + NEW.days
    WHERE employee_id = NEW.employee_id AND year = yr AND leave_type = NEW.leave_type
    RETURNING available INTO days_left;

    IF NOT FOUND THEN
        RAISE EXCEPTION 'no % balance for %', NEW.leave_type, yr USING ERRCODE = 'check_violation';
    ELSIF days_left < 0 THEN
        RAISE EXCEPTION 'not enough % days in %: % requested, % available',
            NEW.leave_type, yr, NEW.days, days_left + NEW.days USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END $$;

DROP TRIGGER IF EXISTS reserve_leave_days ON leave_requests;
CREATE TRIGGER reserve_leave_days
    AFTER INSERT ON leave_requests
    FOR EACH ROW
    WHEN (NEW.status = 'pending' AND NEW.leave_type IN ('ANNUAL', 'SICK'))
    EXECUTE FUNCTION reserve_leave_days();
