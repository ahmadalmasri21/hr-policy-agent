"""Tokens: only an unexpired one signed with our secret gets in, and its id is the one used."""

from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
import pytest
from fastapi import Depends, FastAPI
from fastapi.testclient import TestClient

from hr_agent.api import auth
from hr_agent.config import Settings
from hr_agent.tools.base import RequestContext

SECRET = "a-secret-that-only-the-tests-use-0001"
OTHER_SECRET = "a-secret-that-someone-made-up-000002"


def use_secret(monkeypatch, secret):
    monkeypatch.setattr(auth, "get_settings", lambda: Settings(_env_file=None, api_secret=secret))


@pytest.fixture(autouse=True)
def secret(monkeypatch):
    use_secret(monkeypatch, SECRET)


@pytest.fixture
def client():
    app = FastAPI()

    @app.get("/me")
    def me(ctx: Annotated[RequestContext, Depends(auth.current_employee)]):
        return ctx.employee_id

    return TestClient(app)


def get_me(client, token):
    return client.get("/me", headers={"Authorization": f"Bearer {token}"})


def signed(secret=SECRET, algorithm="HS256", **changes):
    """A token made by hand. A claim set to None is left out."""
    claims = {"sub": "GDS-10023", "exp": datetime.now(UTC) + timedelta(hours=1)} | changes
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, secret, algorithm=algorithm)


def test_the_id_comes_from_the_token(client):
    r = get_me(client, auth.create_token("GDS-10033"))
    assert (r.status_code, r.json()) == (200, "GDS-10033")


def test_expired(client):
    r = get_me(client, auth.create_token("GDS-10023", timedelta(seconds=-1)))
    assert r.status_code == 401
    assert "expired" in r.json()["detail"]


@pytest.mark.parametrize("token", [
    "not-a-token",
    signed(OTHER_SECRET),
    signed("", algorithm="none"),
    signed(exp=None),
    signed(sub=None),
    signed(sub="GDS-1' OR 1=1"),
], ids=["not a token", "other secret", "no signature", "never expires", "no id", "not an id"])
def test_refused(client, token):
    r = get_me(client, token)
    assert r.status_code == 401
    assert r.json()["detail"] == "The token is not valid"


def test_id_swapped_after_signing(client):
    """The CEO's id with Omar's signature."""
    header, _, signature = auth.create_token("GDS-10023").split(".")
    _, ceo, _ = signed(OTHER_SECRET, sub="GDS-10001").split(".")
    assert get_me(client, f"{header}.{ceo}.{signature}").status_code == 401


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Basic b21hcjpwYXNz"}])
def test_no_token(client, headers):
    r = client.get("/me", headers=headers)
    assert r.status_code == 401
    assert r.headers["WWW-Authenticate"] == "Bearer"


@pytest.mark.parametrize("secret", [None, "", "short"])
def test_a_weak_secret_is_not_used(monkeypatch, secret):
    use_secret(monkeypatch, secret)
    with pytest.raises(RuntimeError, match="API_SECRET"):
        auth.create_token("GDS-10023")


def test_command_line(capsys):
    auth.main(["GDS-10023"])
    assert auth.read_token(capsys.readouterr().out.strip()) == "GDS-10023"


def test_command_line_wrong_id(capsys):
    with pytest.raises(SystemExit):
        auth.main(["10023"])
    assert "should match pattern" in capsys.readouterr().err
