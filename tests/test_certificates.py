"""The certificate rules, on the answers for the sample PDFs. No model involved."""

import json
from datetime import date

import pytest

from hr_agent.config import ROOT
from hr_agent.schemas import Certificate
from hr_agent.tools.base import RequestContext
from hr_agent.tools.certificates import check_certificate, last_day, same_person

SAMPLES = {
    d["doc_id"]: d
    for d in json.loads((ROOT / "data/raw/samples/ground_truth.json").read_text(encoding="utf-8"))["documents"]
}

# the samples whose printed ID isn't the uploader's
UPLOADED_BY = {"SL-006": "GDS-10058", "SL-007": "GDS-10023"}


def cert(doc_id="SL-001", **changes):
    doc = SAMPLES[doc_id]
    return Certificate(**{"doc_type": doc["doc_type"], "signed_or_stamped": True, **doc["fields"], **changes})


def check(certificate, employee_id="GDS-10023"):
    return check_certificate(RequestContext(employee_id), certificate)


@pytest.mark.usefixtures("db_available")
@pytest.mark.parametrize("doc_id", SAMPLES)
def test_samples(doc_id):
    doc = SAMPLES[doc_id]
    uploader = UPLOADED_BY.get(doc_id, doc["fields"]["employee_id"])
    assert check(cert(doc_id), uploader) == doc["expected_errors"]


@pytest.mark.usefixtures("db_available")
@pytest.mark.parametrize("changes, expected", [
    ({"facility_license": None}, ["missing_facility_license"]),
    ({"doctor_name": ""}, ["missing_doctor_name"]),
    ({"signed_or_stamped": False}, ["missing_signature"]),
    ({"end_date": None, "days": None}, ["missing_end_date"]),
    ({"end_date": None}, []),
    ({"days": None}, []),
    ({"employee_id": None}, []),
    ({"facility_license": "mohap-1234"}, []),
    ({"facility_license": "GMC-7054321"}, ["unknown_authority"]),
    ({"employee_id": "GDS-10047"}, ["other_employee"]),
    ({"patient_name": "Khalid Omar Saleh"}, ["name_mismatch"]),
    ({"start_date": None, "doctor_name": None}, ["missing_doctor_name", "missing_start_date"]),
])
def test_rules(changes, expected):
    assert check(cert(**changes)) == expected


@pytest.mark.usefixtures("db_available")
def test_someone_elses_certificate():
    assert check(cert("SL-002"), "GDS-10023") == ["other_employee"]
    assert check(cert("SL-002", employee_id=None), "GDS-10023") == ["name_mismatch"]


@pytest.mark.usefixtures("db_available")
@pytest.mark.parametrize("due, expected", [
    ("2026-07-01", []),   # 30 days after the first day of leave
    ("2026-07-02", ["too_early_for_maternity"]),
    (None, ["missing_expected_delivery_date"]),
])
def test_maternity(due, expected):
    assert check(cert("ML-003", expected_delivery_date=due), "GDS-10112") == expected


def test_other_documents_stop_there():
    assert check(cert(doc_type="other", start_date=None)) == ["not_a_certificate"]


def test_last_day_from_the_number_of_days():
    assert last_day(cert(end_date=None)) == date(2026, 3, 4)
    assert last_day(cert(end_date=None, days=1)) == date(2026, 3, 2)
    assert last_day(cert(end_date=None, start_date=None)) is None


@pytest.mark.parametrize("a, b, same", [
    ("OMAR AL-HASHIMI", "Omar Khalid Al Hashimi", True),
    ("Mr. Omar Khalid Al Hashimi", "Omar Khalid Al Hashimi", True),
    ("احمد طارق النعيمي", "أحمد طارق النعيمي", True),
    ("مريم عبد الله الكتبي", "مريم عبدالله الكتبي", True),
    ("Omar", "Omar Khalid Al Hashimi", False),
    ("Omar Saeed Al Hashimi", "Omar Khalid Al Hashimi", False),
    ("Fatima Saeed Al Mazrouei", "Omar Khalid Al Hashimi", False),
])
def test_same_person(a, b, same):
    assert same_person(a, b) is same
