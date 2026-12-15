-- HR database for Ghaf Digital Systems LLC.
-- Everything lives in the "hr" schema so the agent's search_path can be pinned to it.

DROP SCHEMA IF EXISTS hr CASCADE;
CREATE SCHEMA hr;
SET search_path TO hr;

CREATE TABLE departments (
    dept_code      text PRIMARY KEY,
    name_en        text NOT NULL,
    name_ar        text NOT NULL,
    location       text NOT NULL CHECK (location IN ('Dubai', 'Abu Dhabi')),
    head_id        text            -- FK added after employees exists
);

CREATE TABLE employees (
    employee_id      text PRIMARY KEY CHECK (employee_id ~ '^GDS-[0-9]{5}$'),
    name_en          text NOT NULL,
    name_ar          text NOT NULL,
    email            text NOT NULL UNIQUE,
    phone            text,
    gender           char(1) NOT NULL CHECK (gender IN ('M', 'F')),
    nationality      char(2) NOT NULL,           -- ISO 3166 alpha-2
    date_of_birth    date NOT NULL,
    dept_code        text NOT NULL REFERENCES departments(dept_code),
    job_title_en     text NOT NULL,
    job_title_ar     text NOT NULL,
    grade            text NOT NULL CHECK (grade IN ('G1','G2','G3','G4','G5','G6','M1','M2','M3','E1','E2')),
    manager_id       text REFERENCES employees(employee_id),
    work_location    text NOT NULL CHECK (work_location IN ('Dubai', 'Abu Dhabi')),
    hire_date        date NOT NULL,
    probation_end    date NOT NULL,
    status           text NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'resigned')),
    end_date         date,
    CHECK (probation_end > hire_date),
    CHECK ((status = 'resigned') = (end_date IS NOT NULL))
);

CREATE INDEX ON employees (manager_id);
CREATE INDEX ON employees (dept_code);

ALTER TABLE departments
    ADD CONSTRAINT departments_head_fk FOREIGN KEY (head_id) REFERENCES employees(employee_id);

-- One row per change. The current package is the row with the latest effective_from.
CREATE TABLE salaries (
    salary_id        serial PRIMARY KEY,
    employee_id      text NOT NULL REFERENCES employees(employee_id),
    effective_from   date NOT NULL,
    basic            numeric(10,2) NOT NULL CHECK (basic > 0),
    housing          numeric(10,2) NOT NULL DEFAULT 0,
    transport        numeric(10,2) NOT NULL DEFAULT 0,
    other_allowance  numeric(10,2) NOT NULL DEFAULT 0,
    total            numeric(10,2) GENERATED ALWAYS AS (basic + housing + transport + other_allowance) STORED,
    currency         char(3) NOT NULL DEFAULT 'AED',
    change_reason    text NOT NULL CHECK (change_reason IN ('joining', 'annual_increment', 'promotion')),
    UNIQUE (employee_id, effective_from)
);

CREATE TABLE leave_types (
    leave_type        text PRIMARY KEY,
    name_en           text NOT NULL,
    name_ar           text NOT NULL,
    paid              boolean NOT NULL,
    counts_weekends   boolean NOT NULL,    -- false = only Mon-Fri are deducted
    requires_document boolean NOT NULL,
    handbook_ref      text NOT NULL
);

INSERT INTO leave_types VALUES
    ('ANNUAL',      'Annual leave',      'إجازة سنوية',      true,  false, false, '4.2'),
    ('SICK',        'Sick leave',        'إجازة مرضية',      true,  true,  true,  '4.3'),
    ('MATERNITY',   'Maternity leave',   'إجازة وضع',        true,  true,  true,  '4.4'),
    ('PARENTAL',    'Parental leave',    'إجازة والدية',     true,  false, true,  '4.5'),
    ('BEREAVEMENT', 'Bereavement leave', 'إجازة حداد',       true,  true,  true,  '4.6'),
    ('STUDY',       'Study leave',       'إجازة دراسية',     true,  false, true,  '4.7'),
    ('HAJJ',        'Hajj leave',        'إجازة الحج',       true,  true,  true,  '4.8'),
    ('UNPAID',      'Unpaid leave',      'إجازة بدون أجر',   false, true,  false, '4.9');

-- Only ANNUAL and SICK are tracked as yearly balances. The rest are event based
-- and checked against the handbook when a request is made.
CREATE TABLE leave_balances (
    employee_id      text NOT NULL REFERENCES employees(employee_id),
    year             int  NOT NULL,
    leave_type       text NOT NULL REFERENCES leave_types(leave_type),
    entitled         numeric(5,1) NOT NULL,
    carried_forward  numeric(5,1) NOT NULL DEFAULT 0,
    used             numeric(5,1) NOT NULL DEFAULT 0,
    pending          numeric(5,1) NOT NULL DEFAULT 0,
    available        numeric(5,1) GENERATED ALWAYS AS (entitled + carried_forward - used - pending) STORED,
    PRIMARY KEY (employee_id, year, leave_type),
    CHECK (leave_type IN ('ANNUAL', 'SICK')),
    CHECK (carried_forward BETWEEN 0 AND 10)
);

CREATE TABLE leave_requests (
    request_id     text PRIMARY KEY,                -- LR-2026-00042
    employee_id    text NOT NULL REFERENCES employees(employee_id),
    leave_type     text NOT NULL REFERENCES leave_types(leave_type),
    start_date     date NOT NULL,
    end_date       date NOT NULL,
    days           numeric(4,1) NOT NULL CHECK (days > 0),
    status         text NOT NULL CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled')),
    reason         text,
    approver_id    text REFERENCES employees(employee_id),
    submitted_at   timestamptz NOT NULL,
    decided_at     timestamptz,
    document_ref   text,                            -- certificate number, if one was uploaded
    source         text NOT NULL DEFAULT 'portal' CHECK (source IN ('portal', 'agent')),
    CHECK (end_date >= start_date)
);

CREATE INDEX ON leave_requests (employee_id, start_date);

CREATE TABLE tickets (
    ticket_id      text PRIMARY KEY,                -- HRT-2026-0007
    employee_id    text NOT NULL REFERENCES employees(employee_id),
    category       text NOT NULL CHECK (category IN ('payroll', 'leave', 'documents', 'benefits', 'visa', 'other')),
    subject        text NOT NULL,
    description    text NOT NULL,
    priority       text NOT NULL DEFAULT 'normal' CHECK (priority IN ('low', 'normal', 'high')),
    status         text NOT NULL CHECK (status IN ('open', 'in_progress', 'resolved', 'closed')),
    assigned_to    text REFERENCES employees(employee_id),
    created_at     timestamptz NOT NULL,
    updated_at     timestamptz NOT NULL,
    source         text NOT NULL DEFAULT 'portal' CHECK (source IN ('portal', 'agent', 'email')),
    CHECK (updated_at >= created_at)
);

CREATE INDEX ON tickets (employee_id);

-- Public company directory: no salary, DOB, phone or nationality.
-- Owned by the admin role, so it is not filtered by RLS and everyone can see
-- who works where and who reports to whom.
CREATE VIEW directory AS
SELECT e.employee_id, e.name_en, e.name_ar, e.email, e.job_title_en, e.job_title_ar,
       e.grade, e.dept_code, d.name_en AS dept_name_en, d.name_ar AS dept_name_ar,
       e.manager_id, e.work_location
FROM employees e
JOIN departments d USING (dept_code)
WHERE e.status = 'active';

-- security_invoker so the salaries RLS policy still applies through the view.
CREATE VIEW current_salary WITH (security_invoker = true) AS
SELECT DISTINCT ON (employee_id) *
FROM salaries
ORDER BY employee_id, effective_from DESC;

COMMENT ON TABLE employees IS 'One row per employee, including people who have left (status = resigned).';
COMMENT ON TABLE salaries IS 'Monthly salary history in AED. Use the current_salary view for the latest package.';
COMMENT ON TABLE leave_balances IS 'Yearly ANNUAL and SICK balances. available = entitled + carried_forward - used - pending.';
COMMENT ON TABLE leave_requests IS 'Leave requests. days counts working days for ANNUAL, PARENTAL and STUDY, calendar days otherwise.';
COMMENT ON TABLE tickets IS 'HR helpdesk tickets raised by employees.';
COMMENT ON VIEW directory IS 'Company directory visible to every employee. No personal or pay data.';
