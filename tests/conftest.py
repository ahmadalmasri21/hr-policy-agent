import psycopg
import pytest

from hr_agent.config import get_settings


@pytest.fixture(scope="session")
def db_available():
    try:
        psycopg.connect(get_settings().agent_database_url, connect_timeout=3).close()
    except psycopg.OperationalError as e:
        pytest.skip(f"database not reachable: {e}")
