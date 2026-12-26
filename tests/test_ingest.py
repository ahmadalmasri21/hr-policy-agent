"""The model is faked and nothing is kept: every test rolls back."""

from contextlib import contextmanager

import numpy as np
import psycopg
import pytest

from hr_agent.config import get_settings
from hr_agent.db.connection import documents_session, ingest_session
from hr_agent.rag import ingest
from hr_agent.rag.load import Document
from hr_agent.schemas import Chunk

SICK = Chunk(source="handbook", language="en", section="4.3", title="Sick Leave", text="90 days.")
HOTELS = Chunk(source="handbook", language="en", section="6.4", title="Hotels", text="Travel desk.")


@pytest.fixture(scope="module", autouse=True)
def table_available(db_available):
    try:
        with documents_session() as cur:
            cur.execute("SELECT 1 FROM chunks LIMIT 1")
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        pytest.skip("run hr_agent/db/documents.sql first")


@contextmanager
def trial():
    with ingest_session() as cur:
        yield cur
        raise psycopg.Rollback


def vectors(n):
    return [np.eye(1, get_settings().embedding_dim, i, dtype=np.float32)[0] for i in range(n)]


def sections(cur):
    cur.execute("SELECT section FROM chunks ORDER BY chunk_id")
    return [row["section"] for row in cur]


def test_every_field_is_saved():
    with trial() as cur:
        ingest.replace_all(cur, [SICK], vectors(1))
        cur.execute("SELECT source, language, section, part, title, text, embedding::text FROM chunks")
        row = cur.fetchone()
        assert row.pop("embedding").startswith("[1,0,0,")
        assert Chunk(**row) == SICK


def test_old_chunks_are_replaced():
    with trial() as cur:
        ingest.replace_all(cur, [SICK, HOTELS], vectors(2))
        ingest.replace_all(cur, [HOTELS], vectors(1))
        assert sections(cur) == ["6.4"]


def test_failed_ingest_keeps_the_old_chunks():
    with trial() as cur:
        ingest.replace_all(cur, [SICK], vectors(1))
        with pytest.raises(psycopg.errors.UniqueViolation):
            with cur.connection.transaction():
                ingest.replace_all(cur, [HOTELS, HOTELS], vectors(2))
        assert sections(cur) == ["4.3"]


def test_missing_vector_is_an_error():
    with pytest.raises(ValueError):
        with trial() as cur:
            ingest.replace_all(cur, [SICK, HOTELS], vectors(1))


def test_main_goes_from_document_to_table(monkeypatch, capsys):
    text = "## 4. Leave\n\n### 4.3 Sick Leave\n\n90 days.\n\n### 4.4 Maternity Leave\n\n60 days.\n"
    with trial() as cur:
        @contextmanager
        def session():
            yield cur

        monkeypatch.setattr(ingest, "load_all", lambda: [Document("handbook", "en", text)])
        monkeypatch.setattr(ingest, "embed_chunks", lambda chunks: vectors(len(chunks)))
        monkeypatch.setattr(ingest, "ingest_session", session)
        ingest.main()
        assert sections(cur) == ["4.3", "4.4"]
    assert "saved 2 chunks" in capsys.readouterr().out
