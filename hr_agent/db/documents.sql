-- The law, the regulation and the handbook, split into chunks and ready to search.
--
-- Run it as ghaf_admin, then fill the table with hr_agent/rag/ingest.py. Running it again
-- empties the table, so ingest again after that.
--
-- It has a schema of its own because reseeding drops the hr one.

-- Only a superuser can add an extension like this one. If ghaf_admin isn't one, do it once with
--     sudo -u postgres psql -d ghaf_hr -c "CREATE EXTENSION vector"
-- and this line has nothing left to do.
CREATE EXTENSION IF NOT EXISTS vector SCHEMA public;

CREATE SCHEMA IF NOT EXISTS docs;
SET search_path TO docs, public;

DROP TABLE IF EXISTS chunks;

CREATE TABLE chunks (
    chunk_id   int GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    source     text NOT NULL CHECK (source IN ('labour_law', 'executive_regulation', 'handbook')),
    language   text NOT NULL CHECK (language IN ('en', 'ar')),
    section    text NOT NULL,              -- article number, or 4.3 / A in the handbook
    part       int  NOT NULL CHECK (part >= 1),
    title      text NOT NULL,              -- empty for the few articles without one
    text       text NOT NULL,
    embedding  vector(768) NOT NULL,       -- same size as embedding_dim in config.py
    -- word stems for the keyword search, a word in the title counts more than one in the text
    keywords   tsvector NOT NULL GENERATED ALWAYS AS (
        CASE language
            WHEN 'ar' THEN setweight(to_tsvector('arabic', title), 'A') || setweight(to_tsvector('arabic', text), 'B')
            ELSE setweight(to_tsvector('english', title), 'A') || setweight(to_tsvector('english', text), 'B')
        END
    ) STORED,
    UNIQUE (source, language, section, part)
);

-- No index on embedding or keywords. Reading all of the few hundred rows takes a few
-- milliseconds, and a vector index (hnsw) can miss the best match.

-- Everyone in the company may read these, so there is no row-level security here.
GRANT USAGE ON SCHEMA docs TO ghaf_agent_ro;
GRANT SELECT ON chunks TO ghaf_agent_ro;
