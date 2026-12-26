"""Finds the articles and handbook sections that answer a question.

Most of the score is meaning: how close the question's vector is to the text, in either
language. Keywords add a little on top, for the rare or exact words that vectors blur.

The numbers in a section are the same in English and Arabic, so a match in one language
can be returned in the other.
"""

import re

from hr_agent.db.connection import documents_session
from hr_agent.rag.embed import embed_question
from hr_agent.rag.load import normalize
from hr_agent.schemas import Chunk, Language, PolicySource, SearchHit

# Tried on 36 questions in both languages. 0.1 to 0.3 all do about as well, 1 is clearly worse.
KEYWORD_WEIGHT = 0.2

SEARCH = """
WITH candidates AS (
    SELECT * FROM chunks WHERE %(source)s::text IS NULL OR source = %(source)s
),
-- a word that few chunks have says more about what is being asked than a common one
words AS (
    SELECT word, ln((count(*) + 1.0) / (count(*) FILTER (WHERE word = ANY (tsvector_to_array(keywords))) + 1)) AS weight
    FROM unnest(tsvector_to_array(to_tsvector(%(config)s::regconfig, %(question)s))) AS word, chunks
    WHERE language = %(language)s
    GROUP BY word
),
-- the share of the question's words found in the chunk, 0 to 1
keyword_scores AS (
    SELECT chunk_id, sum(weight) / (SELECT nullif(sum(weight), 0) FROM words) AS score
    FROM candidates JOIN words ON word = ANY (tsvector_to_array(keywords))
    WHERE language = %(language)s
    GROUP BY chunk_id
),
best AS (
    SELECT source, section,
           max(1 - (embedding <=> %(vector)s::vector)) + %(weight)s * coalesce(max(k.score), 0) AS score
    FROM candidates LEFT JOIN keyword_scores k USING (chunk_id)
    GROUP BY source, section
    ORDER BY score DESC
    LIMIT %(limit)s
)
-- all parts of the section, because half an article can be misleading
SELECT source, language, section, title, string_agg(text, E'\\n' ORDER BY part) AS text, best.score
FROM chunks JOIN best USING (source, section)
WHERE language = %(language)s
GROUP BY source, language, section, title, best.score
ORDER BY best.score DESC
"""

SECTION = """
SELECT source, language, section, title, string_agg(text, E'\\n' ORDER BY part) AS text
FROM chunks
WHERE source = %s AND section = %s AND language = %s
GROUP BY source, language, section, title
"""


def search(question: str, source: PolicySource | None = None, limit: int = 5,
           weight: float = KEYWORD_WEIGHT) -> list[SearchHit]:
    """Whole sections, best first, in the language of the question."""
    question = normalize(question)
    language: Language = "ar" if re.search(r"[\u0621-\u064a]", question) else "en"
    with documents_session() as cur:
        cur.execute(SEARCH, {
            "question": question,
            "vector": embed_question(question).tolist(),
            "source": source,
            "language": language,
            "config": {"en": "english", "ar": "arabic"}[language],
            "weight": weight,
            "limit": limit,
        })
        return [SearchHit(**row) for row in cur]


def get_section(source: PolicySource, section: str, language: Language) -> Chunk | None:
    """One section by its number. search() can't do this, the numbers aren't in the text."""
    with documents_session() as cur:
        cur.execute(SECTION, (source, section, language))
        row = cur.fetchone()
    return Chunk(**row) if row else None
