"""Database access for the agents.

Every query runs in one transaction with app.employee_id set for that transaction
only. The RLS policies in roles.sql read that setting, so a query only ever sees
the current employee's rows.

    employee_session()   ghaf_agent_ro, read-only, for answering questions
    actions_session()    ghaf_actions, for saving a confirmed request or ticket
"""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from hr_agent.config import get_settings


@contextmanager
def _session(url: str, employee_id: str) -> Iterator[psycopg.Cursor]:
    with psycopg.connect(url, row_factory=dict_row) as conn:
        with conn.transaction(), conn.cursor() as cur:
            # Same as SET LOCAL, but SET can't take a bind parameter and set_config can.
            # The third argument (true) scopes it to this transaction.
            cur.execute("SELECT set_config('app.employee_id', %s, true)", (employee_id,))
            yield cur


def employee_session(employee_id: str):
    return _session(get_settings().agent_database_url, employee_id)


def actions_session(employee_id: str):
    """Commits when the block ends, rolls back if it raises."""
    return _session(get_settings().actions_database_url, employee_id)
