"""Keeps a draft between the request that prepared it and the one that confirms it.

The caller only gets an id to confirm. If the draft itself came back with the yes, it
could be a different one from what the employee was shown.
"""

from datetime import timedelta
from uuid import UUID

from psycopg.types.json import Jsonb
from pydantic import TypeAdapter

from hr_agent.db.connection import actions_session
from hr_agent.schemas import Draft, Receipt
from hr_agent.tools.actions import ActionError, insert_draft
from hr_agent.tools.base import RequestContext

LIFETIME = timedelta(hours=1)

ADD_SQL = "INSERT INTO app.drafts (employee_id, draft) VALUES (%s, %s) RETURNING draft_id"

# FOR UPDATE: a second click waits here until the first one is done, then finds its receipt
FIND_SQL = """
SELECT draft, receipt, created_at < now() - %s AS expired
FROM app.drafts WHERE draft_id = %s
FOR UPDATE
"""

DONE_SQL = "UPDATE app.drafts SET receipt = %s WHERE draft_id = %s"

_draft = TypeAdapter(Draft)


class DraftNotFound(LookupError):
    """There is no such draft, or it's someone else's. The caller isn't told which."""


def add(ctx: RequestContext, draft: Draft) -> UUID:
    with actions_session(ctx.employee_id) as cur:
        cur.execute(ADD_SQL, (ctx.employee_id, Jsonb(draft.model_dump(mode="json"))))
        return cur.fetchone()["draft_id"]


def confirm(ctx: RequestContext, draft_id: UUID) -> Receipt:
    """Submits the draft. Confirming it again returns the same receipt and submits nothing.

    The request and the receipt are saved in one transaction. If the request is refused
    the draft stays unconfirmed, so the employee can try again.
    """
    with actions_session(ctx.employee_id) as cur:
        cur.execute(FIND_SQL, (LIFETIME, draft_id))
        row = cur.fetchone()
        if row is None:
            raise DraftNotFound(draft_id)
        if row["receipt"]:
            return Receipt.model_validate(row["receipt"])
        if row["expired"]:
            raise ActionError("This draft has expired, please send your request again.",
                              "انتهت صلاحية هذه المسودة، يرجى إرسال طلبك من جديد.")
        receipt = insert_draft(cur, ctx, _draft.validate_python(row["draft"]))
        cur.execute(DONE_SQL, (Jsonb(receipt.model_dump()), draft_id))
        return receipt
