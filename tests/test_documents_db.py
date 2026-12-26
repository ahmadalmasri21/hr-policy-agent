"""The docs.chunks table and who may touch it. Nothing is kept: every test rolls back."""

from contextlib import contextmanager

import psycopg
import pytest

from hr_agent.config import get_settings
from hr_agent.db.connection import documents_session, employee_session, ingest_session

INSERT = """
INSERT INTO chunks (source, language, section, part, title, text, embedding)
VALUES (%(source)s, %(language)s, %(section)s, %(part)s, %(title)s, %(text)s, %(embedding)s::vector)
RETURNING chunk_id
"""


@pytest.fixture(scope="module", autouse=True)
def table_available(db_available):
    try:
        with documents_session() as cur:
            cur.execute("SELECT 1 FROM chunks LIMIT 1")
    except (psycopg.errors.UndefinedTable, psycopg.errors.InvalidSchemaName):
        pytest.skip("run hr_agent/db/documents.sql first")


@contextmanager
def trial():
    """ingest_session with an empty table, put back at the end."""
    with ingest_session() as cur:
        cur.execute("DELETE FROM chunks")
        yield cur
        raise psycopg.Rollback


def vector(*start):
    """A full-size vector that begins with these numbers and is zero after that."""
    dim = get_settings().embedding_dim
    return str(list(start) + [0] * (dim - len(start)))


def insert(cur, **changes):
    row = {"source": "handbook", "language": "en", "section": "4.3", "part": 1, "title": "Sick Leave",
           "text": "Employees are entitled to 90 days.", "embedding": vector(1)}
    cur.execute(INSERT, row | changes)
    return cur.fetchone()["chunk_id"]


def matches(cur, config, words):
    cur.execute("SELECT section FROM chunks WHERE keywords @@ plainto_tsquery(%s::regconfig, %s)", (config, words))
    return [row["section"] for row in cur]


def test_closest_vector_comes_first():
    with trial() as cur:
        insert(cur, section="1.1", embedding=vector(0, 1))
        insert(cur, section="1.2", embedding=vector(1, 0))
        cur.execute("SELECT section, 1 - (embedding <=> %s::vector) AS score FROM chunks ORDER BY score DESC",
                    (vector(0.8, 0.6),))
        rows = cur.fetchall()
        assert [r["section"] for r in rows] == ["1.2", "1.1"]
        assert rows[0]["score"] == pytest.approx(0.8)


def test_keywords_match_other_forms_of_a_word():
    with trial() as cur:
        insert(cur, section="4.3")
        insert(cur, section="4.2", language="ar", title="الإجازة السنوية", text="يستحق الموظف ثلاثين يوما.")
        assert matches(cur, "english", "employee entitlement") == ["4.3"]
        assert matches(cur, "arabic", "إجازة سنوية") == ["4.2"]


@pytest.mark.parametrize("changes, error", [
    ({"embedding": "[1, 2, 3]"}, psycopg.errors.DataException),
    ({"source": "blog"}, psycopg.errors.CheckViolation),
    ({"language": "fr"}, psycopg.errors.CheckViolation),
])
def test_bad_rows_are_refused(changes, error):
    with pytest.raises(error):
        with trial() as cur:
            insert(cur, **changes)


def test_same_part_twice_is_refused():
    with pytest.raises(psycopg.errors.UniqueViolation):
        with trial() as cur:
            insert(cur)
            insert(cur)


def test_agent_can_only_read():
    with pytest.raises(psycopg.errors.ReadOnlySqlTransaction):
        with documents_session() as cur:
            insert(cur)
    # read-only is only a default the role could switch off, so check the grants as well
    with documents_session() as cur:
        cur.execute("""SELECT p, has_table_privilege('chunks', p) AS allowed
                       FROM unnest(ARRAY['SELECT', 'INSERT', 'UPDATE', 'DELETE', 'TRUNCATE']) AS p""")
        assert [r["p"] for r in cur if r["allowed"]] == ["SELECT"]


def test_other_sessions_keep_their_own_search_path():
    with employee_session("GDS-10023") as cur:
        cur.execute("SHOW search_path")
        assert cur.fetchone()["search_path"] == "hr"
