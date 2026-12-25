-- Opens the ANNUAL and SICK balances for a new year. Run as the admin:
--
--     psql ... -v year=2027 -f hr_agent/db/open_leave_year.sql
--
-- Same rules as annual_entitlement() in scripts/seed_hr_db.py. Safe to run again: it
-- refreshes entitled and carried_forward and leaves used and pending alone. Run it once
-- more in January, since leave taken in late December changes what is carried forward.

SET search_path TO hr;

WITH months AS (
    SELECT (make_date(:year, m, 1) + interval '1 month - 1 day')::date AS month_end
    FROM generate_series(1, 12) AS m
),
accrued AS (
    -- handbook 4.2: 2 days a month in the first year, then 2.5, then 2.75 after five years
    SELECT e.employee_id,
           sum(CASE WHEN t.tenure < 12 THEN 2
                    WHEN t.tenure < 60 THEN 2.5
                    ELSE 2.75 END) AS days
    FROM employees e
    JOIN months m ON m.month_end >= e.hire_date
    CROSS JOIN LATERAL (
        SELECT (extract(year FROM m.month_end) - extract(year FROM e.hire_date)) * 12
             + extract(month FROM m.month_end) - extract(month FROM e.hire_date) AS tenure
    ) t
    WHERE e.status = 'active'
    GROUP BY e.employee_id
)
INSERT INTO leave_balances (employee_id, year, leave_type, entitled, carried_forward)
SELECT a.employee_id, :year, 'ANNUAL',
       round((a.days * 2)::float8) / 2,                       -- to the nearest half day
       least(10, greatest(0, coalesce(prev.available, 0)))    -- handbook 4.2.8
FROM accrued a
LEFT JOIN leave_balances prev
    ON prev.employee_id = a.employee_id AND prev.year = :year - 1 AND prev.leave_type = 'ANNUAL'
UNION ALL
-- sick leave starts after probation (4.3.2) and is never carried forward
SELECT employee_id, :year, 'SICK',
       CASE WHEN probation_end <= make_date(:year, 12, 31) THEN 90 ELSE 0 END, 0
FROM employees
WHERE status = 'active' AND hire_date <= make_date(:year, 12, 31)
ON CONFLICT (employee_id, year, leave_type) DO UPDATE
    SET entitled = EXCLUDED.entitled, carried_forward = EXCLUDED.carried_forward;
