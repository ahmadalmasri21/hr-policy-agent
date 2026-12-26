"""Fills docs.chunks from data/raw. Run it again after changing a document, the chunking or the model.

    python -m hr_agent.rag.ingest
"""

import numpy as np
import psycopg

from hr_agent.db.connection import ingest_session
from hr_agent.rag.chunk import chunk
from hr_agent.rag.embed import embed_chunks
from hr_agent.rag.load import load_all
from hr_agent.schemas import Chunk

INSERT = """
INSERT INTO chunks (source, language, section, part, title, text, embedding)
VALUES (%(source)s, %(language)s, %(section)s, %(part)s, %(title)s, %(text)s, %(embedding)s::vector)
"""


def main() -> None:
    # the slow part comes first, so the old rows stay in use until the new ones are ready
    chunks, vectors = [], []
    for doc in load_all():
        found = chunk(doc)
        print(f"{doc.source} {doc.language}: {len(found)} chunks", flush=True)
        chunks += found
        vectors += embed_chunks(found)

    with ingest_session() as cur:
        replace_all(cur, chunks, vectors)
    print(f"saved {len(chunks)} chunks")


def replace_all(cur: psycopg.Cursor, chunks: list[Chunk], vectors: list[np.ndarray]) -> None:
    """Everything is replaced, so a section that was removed from a document goes away here too."""
    # not TRUNCATE, which would make searches wait until this is done
    cur.execute("DELETE FROM chunks")
    cur.executemany(INSERT, [
        c.model_dump() | {"embedding": v.tolist()} for c, v in zip(chunks, vectors, strict=True)
    ])


if __name__ == "__main__":
    main()
