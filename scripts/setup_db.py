"""Fills an empty database with everything the app needs.

    python -m scripts.setup_db

docker compose runs this before the API starts. What's already there is skipped, so
starting again keeps the requests and tickets that were saved.

--fake-vectors saves random numbers instead of loading the embedding model (1.2 GB). The
unit tests are fine with that, but a real search won't find anything useful.
"""

import argparse
import subprocess
import sys
from pathlib import Path

import numpy as np
import psycopg

from hr_agent.config import ROOT, get_settings
from hr_agent.db.connection import ingest_session
from hr_agent.rag import ingest
from hr_agent.rag.chunk import chunk
from hr_agent.rag.load import load_all

SQL = ROOT / "hr_agent" / "db"
NEXT_YEAR = "2027"   # the seed fills 2025 and 2026


def run_sql(*names: str) -> None:
    """All of them in one transaction, so a file that fails leaves nothing half done."""
    with psycopg.connect(get_settings().database_url) as conn:
        for name in names:
            print("running", name, flush=True)
            # psql fills in :year, psycopg doesn't
            conn.execute((SQL / name).read_text(encoding="utf-8").replace(":year", NEXT_YEAR))


def missing(name: str) -> bool:
    with psycopg.connect(get_settings().database_url) as conn:
        return conn.execute("SELECT to_regclass(%s) IS NULL", (name,)).fetchone()[0]


def no_chunks() -> bool:
    with ingest_session() as cur:
        cur.execute("SELECT NOT EXISTS (SELECT FROM chunks) AS empty")
        return cur.fetchone()["empty"]


def fake_ingest() -> None:
    chunks = [c for doc in load_all() for c in chunk(doc)]
    vectors = np.random.default_rng(42).normal(size=(len(chunks), get_settings().embedding_dim))
    with ingest_session() as cur:
        ingest.replace_all(cur, chunks, list(vectors))
    print(f"saved {len(chunks)} chunks with fake vectors")


def main() -> None:
    ap = argparse.ArgumentParser(description="Fill an empty database.")
    ap.add_argument("--fake-vectors", action="store_true", help="for the unit tests, doesn't load the model")
    args = ap.parse_args()

    if missing("hr.employees"):
        subprocess.run([sys.executable, Path(__file__).with_name("seed_hr_db.py")], check=True)
    if missing("hr.leave_request_no"):
        run_sql("actions.sql", "open_leave_year.sql")
    if missing("docs.chunks"):
        run_sql("documents.sql")
    run_sql("drafts.sql")   # safe to run again
    if no_chunks():
        fake_ingest() if args.fake_vectors else ingest.main()
    print("database is ready")


if __name__ == "__main__":
    main()
