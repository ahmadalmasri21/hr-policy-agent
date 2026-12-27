"""The endpoints, with a scripted model. Only the health check needs the database."""

from typing import get_args
from uuid import UUID, uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient

from hr_agent.agents import document
from hr_agent.api import app as api
from hr_agent.api import auth
from hr_agent.api.drafts import DraftNotFound
from hr_agent.config import Settings
from hr_agent.main import DISCLAIMER
from hr_agent.schemas import (
    Answer, Citation, LeaveType, Receipt, Reply, RoutedAgent, TicketCategory, TicketDraft, TicketPriority, TicketRequest,
)
from hr_agent.tools.actions import ActionError
from tests.fakes import final, make_llm, reply, tool_use

DRAFT_ID = UUID("11111111-1111-4111-8111-111111111111")
ROUTE_ACTIONS = final(agent="actions", language="en", reason="wants a certificate")
TICKET = {"category": "documents", "subject": "Salary certificate", "description": "For the bank"}


@pytest.fixture
def client(monkeypatch):
    settings = Settings(_env_file=None, api_secret="a-secret-that-only-the-tests-use-0001")
    monkeypatch.setattr(auth, "get_settings", lambda: settings)
    # not used as a context manager, so the lifespan doesn't run and no model is loaded
    client = TestClient(api.app, headers={"Authorization": f"Bearer {auth.create_token('GDS-10023')}"})
    yield client
    api.app.dependency_overrides.clear()


@pytest.fixture
def added(monkeypatch):
    calls = []

    def add(ctx, draft):
        calls.append((ctx.employee_id, draft))
        return DRAFT_ID
    monkeypatch.setattr(api.drafts, "add", add)
    return calls


def script(*replies):
    llm, model = make_llm(replies)
    api.app.dependency_overrides[api.get_llm] = lambda: llm
    return model


def test_question_and_answer(client, added):
    script(final(agent="other", language="ar", reason="a greeting"))
    r = client.post("/ask", json={"text": "مرحبا"})
    assert r.status_code == 200
    body = r.json()
    assert body["agent"] == "other" and body["answer"]["language"] == "ar"
    assert body["draft_id"] is None and body["disclaimer"] is None
    assert added == []


def test_draft_is_kept_under_an_id(client, added):
    script(
        ROUTE_ACTIONS,
        reply(tool_use("prepare_ticket", TICKET), stop="tool_use"),
        final(answer="Here is a draft.", language="en", citations=[]),
    )
    body = client.post("/ask", json={"text": "I need a salary certificate"}).json()
    assert body["draft_id"] == str(DRAFT_ID)
    assert body["draft"]["request"]["subject"] == "Salary certificate"
    assert added == [("GDS-10023", TicketDraft(request=TicketRequest(employee_id="GDS-10023", **TICKET)))]


@pytest.mark.parametrize("source, expected", [("labour_law", DISCLAIMER["en"]), ("handbook", None)])
def test_disclaimer_only_with_the_law(client, monkeypatch, source, expected):
    script()
    answer = Answer(answer="30 days.", language="en", citations=[Citation(source=source, reference="29")])
    monkeypatch.setattr(api, "ask", lambda question, llm: Reply(agent="policy", answer=answer))
    assert client.post("/ask", json={"text": "How much leave?"}).json()["disclaimer"] == expected


@pytest.mark.parametrize("body", [
    {},
    {"text": "   "},
    {"text": "x" * 2001},
    {"text": "What is my salary?", "employee_id": "GDS-10001"},
], ids=["no text", "blank", "too long", "someone else's id"])
def test_bad_question(client, body):
    model = script()
    assert client.post("/ask", json=body).status_code == 422
    assert model.calls == []


@pytest.mark.parametrize("path, body", [
    ("/ask", {"json": {"text": "hi"}}),
    ("/certificates", {"files": {"file": b"%PDF"}}),
    (f"/drafts/{DRAFT_ID}/confirm", {}),
])
def test_every_endpoint_wants_a_token(client, path, body):
    model = script()
    assert client.post(path, headers={"Authorization": ""}, **body).status_code == 401
    assert model.calls == []


def test_certificate_is_passed_on(client, added, monkeypatch):
    script()
    seen = []

    def read(pdf, employee_id, language, llm):
        seen.append((pdf, employee_id, language))
        return Reply(agent="document", answer=Answer(answer="ok", language=language))
    monkeypatch.setattr(api, "read_certificate", read)
    r = client.post("/certificates?lang=ar", files={"file": ("c.pdf", b"%PDF-1.7")})
    assert r.status_code == 200
    assert seen == [(b"%PDF-1.7", "GDS-10023", "ar")]


def test_big_file_never_reaches_the_model(client):
    model = script()
    r = client.post("/certificates", files={"file": ("c.pdf", b"x" * (document.MAX_BYTES + 100))})
    assert "larger than 5 MB" in r.json()["answer"]["answer"]
    assert model.calls == []


def test_confirm(client, monkeypatch):
    receipt = Receipt(kind="ticket", reference="HRT-2026-0077", status="open")
    monkeypatch.setattr(api.drafts, "confirm", lambda ctx, draft_id: receipt)
    r = client.post(f"/drafts/{DRAFT_ID}/confirm")
    assert (r.status_code, r.json()) == (200, receipt.model_dump())


@pytest.mark.parametrize("error, status, detail", [
    (ActionError("It has expired.", "انتهت صلاحيتها."), 409, "انتهت صلاحيتها."),
    (DraftNotFound(DRAFT_ID), 404, "There is no such draft"),
    (psycopg.OperationalError("connection refused on 10.0.0.5"), 503,
     "The HR database can't be reached, please try again later"),
], ids=["refused", "not found", "no database"])
def test_confirm_fails(client, monkeypatch, error, status, detail):
    def confirm(ctx, draft_id):
        raise error
    monkeypatch.setattr(api.drafts, "confirm", confirm)
    r = client.post(f"/drafts/{uuid4()}/confirm?lang=ar")
    assert (r.status_code, r.json()["detail"]) == (status, detail)


def test_model_error_stays_in_the_log(client, caplog):
    script(reply(stop="refusal"))
    r = client.post("/ask", json={"text": "hi"})
    assert r.status_code == 502
    assert "declined" not in r.text
    assert "declined" in caplog.text


def test_health(client, db_available):
    r = client.get("/health", headers={"Authorization": ""})
    assert (r.status_code, r.json()) == (200, {"status": "ok"})


def test_demo_page_only_runs_our_own_scripts(client):
    r = client.get("/", headers={"Authorization": ""})
    assert r.status_code == 200
    assert r.headers["Content-Security-Policy"] == "default-src 'self'"
    for path in ("/static/app.js", "/static/style.css"):
        assert path in r.text
        assert client.get(path).status_code == 200


@pytest.mark.parametrize("values", [
    (*get_args(RoutedAgent), "document"), get_args(LeaveType), get_args(TicketCategory), get_args(TicketPriority),
])
def test_demo_page_has_a_label_for_every_value(values):
    page = (api.STATIC / "app.js").read_text(encoding="utf-8")
    english, arabic = page.split("\n  ar: {")
    for value in values:
        assert f" {value}: " in english and f" {value}: " in arabic, value
