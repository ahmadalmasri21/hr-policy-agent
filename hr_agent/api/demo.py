"""Login for the demo page: pick one of a few made-up employees, no password.

Off unless DEMO_LOGIN=true is in .env. When it's off, both endpoints answer 404.

    GET  /demo/employees   who can be picked
    POST /demo/login       a token for one of them
"""

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from hr_agent.api.auth import create_token
from hr_agent.config import get_settings
from hr_agent.db.connection import employee_session
from hr_agent.schemas import EmployeeId

# an engineer, his manager, a data scientist with a certificate to upload, someone from HR
EMPLOYEES = ["GDS-10023", "GDS-10204", "GDS-10075", "GDS-10047"]

EMPLOYEES_SQL = """
SELECT employee_id, name_en, name_ar, job_title_en, job_title_ar
FROM directory WHERE employee_id = ANY(%(ids)s)
ORDER BY array_position(%(ids)s, employee_id)
"""


class DemoEmployee(BaseModel):
    employee_id: EmployeeId
    name_en: str
    name_ar: str
    job_title_en: str
    job_title_ar: str


class Login(BaseModel):
    employee_id: EmployeeId


class Token(BaseModel):
    token: str


def _demo_only() -> None:
    if not get_settings().demo_login:
        raise HTTPException(status_code=404)


router = APIRouter(prefix="/demo", tags=["demo"], dependencies=[Depends(_demo_only)])


@router.get("/employees")
def employees() -> list[DemoEmployee]:
    with employee_session(EMPLOYEES[0]) as cur:   # the directory is the same for everyone
        cur.execute(EMPLOYEES_SQL, {"ids": EMPLOYEES})
        return cur.fetchall()


@router.post("/login")
def login(body: Login) -> Token:
    if body.employee_id not in EMPLOYEES:
        raise HTTPException(status_code=403, detail="Not one of the demo employees")
    return Token(token=create_token(body.employee_id))
