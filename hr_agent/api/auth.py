"""Who is asking, taken from the signed token that comes with every API request.

In a company the login page (SSO) hands out the tokens. There is no login page here, so
this prints one for testing:

    python -m hr_agent.api.auth GDS-10023

The API only checks the signature and the expiry date, and takes the employee id from
inside the token. That id becomes the RequestContext, like --as does in the CLI.
"""

import argparse
import logging
from datetime import UTC, datetime, timedelta
from typing import Annotated

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import TypeAdapter, ValidationError

from hr_agent.config import get_settings
from hr_agent.schemas import EmployeeId
from hr_agent.tools.base import RequestContext

log = logging.getLogger(__name__)

ALGORITHM = "HS256"
LIFETIME = timedelta(hours=8)   # one working day
MIN_SECRET = 32   # characters, a short secret can be guessed offline from any token

_employee_id = TypeAdapter(EmployeeId)
_bearer = HTTPBearer(auto_error=False, description="Token from python -m hr_agent.api.auth")


def _secret() -> str:
    secret = get_settings().api_secret
    if secret is None or len(secret.get_secret_value()) < MIN_SECRET:
        raise RuntimeError(f"API_SECRET in .env has to be at least {MIN_SECRET} characters")
    return secret.get_secret_value()


def create_token(employee_id: str, lifetime: timedelta = LIFETIME) -> str:
    now = datetime.now(UTC)
    claims = {"sub": _employee_id.validate_python(employee_id), "iat": now, "exp": now + lifetime}
    return jwt.encode(claims, _secret(), algorithm=ALGORITHM)


def read_token(token: str) -> str:
    """The employee id, or jwt.InvalidTokenError."""
    # the algorithm is fixed here, the one named in the token is the sender's choice
    claims = jwt.decode(token, _secret(), algorithms=[ALGORITHM], options={"require": ["sub", "exp"]})
    try:
        return _employee_id.validate_python(claims["sub"])
    except ValidationError as e:
        raise jwt.InvalidTokenError("sub isn't an employee id") from e


def current_employee(
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> RequestContext:
    """FastAPI runs this before any endpoint that asks for it."""
    if credentials is None:
        raise _unauthorized("Send a token in the Authorization header")
    try:
        return RequestContext(employee_id=read_token(credentials.credentials))
    except jwt.ExpiredSignatureError:
        raise _unauthorized("The token has expired")
    except jwt.InvalidTokenError as e:
        log.info("token refused: %s", e)
        raise _unauthorized("The token is not valid")


def _unauthorized(detail: str) -> HTTPException:
    return HTTPException(status_code=401, detail=detail, headers={"WWW-Authenticate": "Bearer"})


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Print an API token for testing.")
    ap.add_argument("employee_id", help="e.g. GDS-10023")
    args = ap.parse_args(argv)
    try:
        print(create_token(args.employee_id))
    except ValidationError as e:
        ap.error(e.errors(include_url=False)[0]["msg"])
    except RuntimeError as e:
        ap.error(str(e))


if __name__ == "__main__":
    main()
