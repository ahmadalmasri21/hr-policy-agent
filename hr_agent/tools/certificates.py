"""Checks a medical certificate against the handbook, after the model has read it.

check_certificate() returns the problems it finds, or an empty list. They are short
codes, the wording for the employee belongs to the document agent.

Sick leave certificates follow Handbook 4.3.5, maternity ones 4.4.2.
"""

import re
from datetime import date, timedelta
from typing import Literal

from hr_agent.db.connection import employee_session
from hr_agent.rag.load import normalize
from hr_agent.schemas import Certificate
from hr_agent.tools.base import RequestContext

Problem = Literal[
    "not_a_certificate",
    "missing_facility_name", "missing_facility_license", "missing_doctor_name",
    "missing_patient_name", "missing_issue_date", "missing_start_date", "missing_end_date",
    "missing_expected_delivery_date", "missing_signature",
    "unknown_authority",
    "end_before_start", "days_mismatch", "too_early_for_maternity",
    "invalid_employee_id_format", "unknown_employee_id", "other_employee", "name_mismatch",
]

REQUIRED = ("facility_name", "facility_license", "doctor_name", "patient_name", "issue_date", "start_date")

# How licence numbers start: Dubai, Abu Dhabi, and the ministry for the other emirates.
# A certificate from abroad can be valid too once it's attested, but only HR can judge that.
AUTHORITIES = ("DHA", "DOH", "MOHAP")

MATERNITY_LEAD = timedelta(days=30)

OWN_NAMES_SQL = "SELECT name_en, name_ar FROM employees WHERE employee_id = current_setting('app.employee_id')"
IN_DIRECTORY_SQL = "SELECT 1 FROM directory WHERE employee_id = %s"


def check_certificate(ctx: RequestContext, cert: Certificate) -> list[Problem]:
    if cert.doc_type == "other":
        return ["not_a_certificate"]
    return [*_missing(cert), *_authority(cert), *_dates(cert), *_owner(ctx, cert)]


def last_day(cert: Certificate) -> date | None:
    """The end date, or the one that follows from the number of days. The handbook accepts either."""
    if cert.end_date is None and cert.start_date and cert.days:
        return cert.start_date + timedelta(days=cert.days - 1)
    return cert.end_date


def _missing(cert: Certificate) -> list[Problem]:
    problems = [f"missing_{name}" for name in REQUIRED if not getattr(cert, name)]
    if cert.end_date is None and not cert.days:
        problems.append("missing_end_date")
    if cert.doc_type == "maternity_leave_certificate" and not cert.expected_delivery_date:
        problems.append("missing_expected_delivery_date")
    if not cert.signed_or_stamped:
        problems.append("missing_signature")
    return problems


def _authority(cert: Certificate) -> list[Problem]:
    licence = (cert.facility_license or "").strip().upper()
    if licence and not licence.startswith(AUTHORITIES):
        return ["unknown_authority"]
    return []


def _dates(cert: Certificate) -> list[Problem]:
    start, end = cert.start_date, last_day(cert)
    if not start or not end:
        return []
    if end < start:
        return ["end_before_start"]
    problems = []
    # certificates count calendar days, and both the first and the last one
    if cert.days is not None and cert.days != (end - start).days + 1:
        problems.append("days_mismatch")
    due = cert.expected_delivery_date
    if cert.doc_type == "maternity_leave_certificate" and due and start < due - MATERNITY_LEAD:
        problems.append("too_early_for_maternity")
    return problems


def _owner(ctx: RequestContext, cert: Certificate) -> list[Problem]:
    """Is it about the person who uploaded it? The ID is optional on a certificate, the name isn't."""
    printed = (cert.employee_id or "").strip()
    if printed and not re.fullmatch(r"GDS-[0-9]{5}", printed):
        return ["invalid_employee_id_format"]

    with employee_session(ctx.employee_id) as cur:
        if printed and printed != ctx.employee_id:
            cur.execute(IN_DIRECTORY_SQL, (printed,))
            return ["other_employee" if cur.fetchone() else "unknown_employee_id"]
        cur.execute(OWN_NAMES_SQL)
        me = cur.fetchone()

    if cert.patient_name and not (me and any(same_person(cert.patient_name, name) for name in me.values())):
        return ["name_mismatch"]
    return []


def same_person(a: str, b: str) -> bool:
    """Clinics leave out middle names, so the shorter name has to be part of the longer one."""
    a, b = _name_words(a), _name_words(b)
    return len(a & b) >= 2 and (a <= b or b <= a)


def _name_words(name: str) -> set[str]:
    name = normalize(name).lower()
    name = re.sub("[أإآ]", "ا", name).replace("ى", "ي")
    name = re.sub(r"\bعبد ", "عبد", name)   # عبد الله and عبدالله
    return set(re.findall(r"\w+", name)) - {"al", "mr", "mrs", "ms"}
