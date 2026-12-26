"""Database access for the agents.

Every query runs in one transaction with app.employee_id set for that transaction
only. The RLS policies in roles.sql read that setting, so a query only ever sees
the current employee's rows.

    employee_session()   ghaf_agent_ro, read-only, for answering questions
    actions_session()    ghaf_actions, for saving a confirmed request or ticket

The law and the handbook are the same for everyone, so these two take no employee:

    documents_session()  ghaf_agent_ro, read-only, for searching
    ingest_session()     ghaf_admin, for filling the table
"""

from collections.abc import Iterator
from contextlib import contextmanager

import psycopg
from psycopg.rows import dict_row

from hr_agent.config import get_settings


@contextmanager
def _session(url: str, setting: str, value: str) -> Iterator[psycopg.Cursor]:
    with psycopg.connect(url, row_factory=dict_row) as conn:
        with conn.transaction(), conn.cursor() as cur:
            # Same as SET LOCAL, but SET can't take a bind parameter and set_config can.
            # The third argument (true) scopes it to this transaction.
            cur.execute("SELECT set_config(%s, %s, true)", (setting, value))
            yield cur


def employee_session(employee_id: str):
    return _session(get_settings().agent_database_url, "app.employee_id", employee_id)


def actions_session(employee_id: str):
    """Commits when the block ends, rolls back if it raises."""
    return _session(get_settings().actions_database_url, "app.employee_id", employee_id)


def documents_session():
    # public is where the vector type and its operators live
    return _session(get_settings().agent_database_url, "search_path", "docs, public")


def ingest_session():
    """Commits when the block ends, rolls back if it raises."""
    return _session(get_settings().database_url, "search_path", "docs, public")
