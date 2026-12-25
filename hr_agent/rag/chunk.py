"""Splits the documents into chunks that can be searched and cited.

The law and the regulation are split by article, the handbook by section, because that's
how people cite them. A long article is split again between its numbered clauses.
"""

import re
from collections.abc import Iterator

from hr_agent.rag.load import Document
from hr_agent.schemas import Chunk

# about 300 tokens in English and 500 in Arabic
MAX_CHARS = 1500

ARTICLE = re.compile(r"^(?:Article|المادة) ?\((\d+) ?\)$", re.M)
SECTION = re.compile(r"^### (\d+\.\d+) (.+)$|^## (?:Appendix|الملحق) \(?([ABأب])\)?: (.+)$", re.M)
CHAPTER = re.compile(r"^(?:---|## .*)$", re.M)
APPENDIX = {"أ": "A", "ب": "B"}

# the names and dates under the last article
SIGNATURE = re.compile(r"^(?:Khalifah? Bin Zayed|Mohammed bin Rashid|خليفة بن زايد|محمد بن راشد)", re.M)

CLAUSE = r"(?:\d+|[a-zأ-ي])\. "
DEFINITION = r"[^\n:]{1,40}:? : "
# where a long text may be cut, best place first
CUTS = [
    r"\n(?=\d+\.\d+\.\d+ )",   # 4.3.1 in the handbook
    r"\n(?=\d+\. )",
    r"\n(?=[a-zأ-ي]\. )",
    r"\n",
    r"(?<=[.،,;]) ",
]


def chunk(doc: Document) -> list[Chunk]:
    sections = _handbook_sections(doc.text) if doc.source == "handbook" else _articles(doc.text)
    return [
        Chunk(source=doc.source, language=doc.language, section=section, title=title, text=text, part=part)
        for section, title, body in sections
        for part, text in enumerate(split(body), start=1)
    ]


def _articles(text: str) -> Iterator[tuple[str, str, str]]:
    # what comes before Article 1 is the list of older laws, nobody asks about it
    for heading, body in _bodies(ARTICLE, text):
        signature = SIGNATURE.search(body)
        if signature:
            body = body[:signature.start()]
        title, _, rest = body.strip().partition("\n")
        if not _is_title(title):   # the articles on fines start without one
            title, rest = "", body
        elif len(title) > 65 and re.match(r"[^\n.]{1,40}\n", rest):   # title runs onto a second line
            second, _, rest = rest.partition("\n")
            title = f"{title} {second}"
        yield heading[1], title, _unwrap(rest.strip())


def _handbook_sections(text: str) -> Iterator[tuple[str, str, str]]:
    for heading, body in _bodies(SECTION, text):
        number, title, appendix, appendix_title = heading.groups()
        body = CHAPTER.split(body)[0].strip()   # the next chapter's heading isn't part of this section
        if number:
            yield number, title, body
        else:
            yield f"Appendix {APPENDIX.get(appendix, appendix)}", appendix_title, body


def _bodies(heading: re.Pattern, text: str) -> Iterator[tuple[re.Match, str]]:
    found = list(heading.finditer(text))
    ends = [m.start() for m in found[1:]] + [len(text)]
    for m, end in zip(found, ends):
        yield m, text[m.end():end]


def _is_title(line: str) -> bool:
    return len(line) < 80 and not re.match(CLAUSE, line) and line[-1] not in ".,:،"


def _unwrap(text: str) -> str:
    """Joins the PDF's line breaks. Clauses and "term : meaning" rows keep their own line."""
    # in the definitions a term often sits on its own line above the colon
    text = re.sub(
        r"(?<=\.)\n((?:[^\n.:]{1,30}:?\n){1,2}): ",
        lambda m: "\n" + " ".join(m[1].replace(":", "").split()) + " : ",
        text,
    )
    return re.sub(rf"\n(?!{CLAUSE}|{DEFINITION})", " ", text)


def split(text: str) -> list[str]:
    """Pieces of at most MAX_CHARS, each filled up before the next one starts."""
    merged: list[str] = []
    for piece in _cut(text, CUTS):
        if merged and len(merged[-1]) + len(piece) <= MAX_CHARS:
            merged[-1] += piece
        else:
            merged.append(piece)
    return [piece.strip() for piece in merged]


def _cut(text: str, cuts: list[str]) -> list[str]:
    if len(text) <= MAX_CHARS or not cuts:
        return [text]
    starts = [0, *(m.start() for m in re.finditer(cuts[0], text)), len(text)]
    return [piece for a, b in zip(starts, starts[1:]) if a < b for piece in _cut(text[a:b], cuts[1:])]
