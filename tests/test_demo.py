"""The demo login: closed by default, and only for the employees on its list."""

import pytest
from fastapi.testclient import TestClient

from hr_agent.api import auth, demo
from hr_agent.api.app import app
from hr_agent.config import Settings


def client_with(monkeypatch, **settings):
    values = Settings(_env_file=None, api_secret="a-secret-that-only-the-tests-use-0001", **settings)
    monkeypatch.setattr(auth, "get_settings", lambda: values)
    monkeypatch.setattr(demo, "get_settings", lambda: values)
    return TestClient(app)


@pytest.fixture
def client(monkeypatch):
    return client_with(monkeypatch, demo_login=True)


def test_off_by_default(monkeypatch):
    monkeypatch.delenv("DEMO_LOGIN", raising=False)
    client = client_with(monkeypatch)
    assert client.get("/demo/employees").status_code == 404
    assert client.post("/demo/login", json={"employee_id": "GDS-10023"}).status_code == 404


def test_the_token_is_for_the_employee_picked(client):
    r = client.post("/demo/login", json={"employee_id": "GDS-10204"})
    assert r.status_code == 200
    assert auth.read_token(r.json()["token"]) == "GDS-10204"


@pytest.mark.parametrize("employee_id, status", [
    ("GDS-10001", 403),   # the CEO
    ("GDS-99999", 403),
    ("omar", 422),
])
def test_nobody_else_can_be_picked(client, employee_id, status):
    r = client.post("/demo/login", json={"employee_id": employee_id})
    assert r.status_code == status
    assert "token" not in r.json()


def test_employees_in_both_languages(client, db_available):
    people = client.get("/demo/employees").json()
    assert [p["employee_id"] for p in people] == demo.EMPLOYEES
    assert people[0]["name_en"] == "Omar Khalid Al Hashimi"
    assert people[0]["name_ar"] == "عمر خالد الهاشمي"
