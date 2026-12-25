"""Reads the law, its executive regulation and the handbook as clean plain text.

The English PDFs extract well. The Arabic law comes out with loose brackets around the
numbers and a few broken words, which are repaired here. The Arabic regulation can't be
read from its PDF at all, so it's loaded from a text file made by
scripts/extract_regulation_ar.py.
"""

import re
import unicodedata
from collections import Counter
from pathlib import Path
from typing import NamedTuple

from pypdf import PdfReader

from hr_agent.config import ROOT
from hr_agent.schemas import Language, PolicySource

RAW_DIR = ROOT / "data" / "raw"

# listed one by one so nothing else in data/raw ends up in the index by accident
FILES: dict[tuple[PolicySource, Language], str] = {
    ("labour_law", "en"): "law/uae_labour_law_en.pdf",
    ("labour_law", "ar"): "law/uae_labour_law_ar.pdf",
    ("executive_regulation", "en"): "law/uae_executive_regulation_en.pdf",
    ("executive_regulation", "ar"): "law/uae_executive_regulation_ar.txt",
    ("handbook", "en"): "handbook/handbook_en.md",
    ("handbook", "ar"): "handbook/handbook_ar.md",
}


class Document(NamedTuple):
    source: PolicySource
    language: Language
    text: str


def normalize(text: str) -> str:
    """One spelling for each word. Questions go through this too, or they wouldn't match."""
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u064b-\u0655\u0670\u0640]", "", text)   # vowel marks and tatweel
    return text.replace("\u06be", "ه")


def load_all() -> list[Document]:
    return [Document(source, language, load(source, language)) for source, language in FILES]


def load(source: PolicySource, language: Language) -> str:
    path = RAW_DIR / FILES[source, language]
    if path.suffix == ".pdf":
        text = _read_pdf(path)
        if language == "ar":
            text = _repair_arabic(text)
    else:
        text = normalize(path.read_text(encoding="utf-8"))
        text = re.sub(r"\A---\n.*?\n---\n", "", text, flags=re.S)   # handbook front matter
    return re.sub(r"\n{3,}", "\n\n", text).strip() + "\n"


def _read_pdf(path: Path) -> str:
    pages = [
        [re.sub(r"\s+", " ", line).strip() for line in normalize(page.extract_text()).splitlines()]
        for page in PdfReader(path).pages
    ]
    # a line that's on most pages is a header, whatever page number is stuck to it
    seen = Counter(line for page in pages for line in {_without_page_number(ln) for ln in page})
    headers = {line for line, count in seen.items() if count > len(pages) / 2}
    text = "\n".join(ln for page in pages for ln in page if _without_page_number(ln) not in headers)
    return re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)   # words hyphenated at the end of a line


def _without_page_number(line: str) -> str:
    return re.sub(r"^\d+$| \d+$", "", line)


def _repair_arabic(text: str) -> str:
    return "\n".join(_repair_line(line) for line in text.splitlines())


def _repair_line(line: str) -> str:
    heading = re.fullmatch(r"المادة \(\s*(\d+)\s*\)", line)
    if heading:
        return f"المادة ({heading[1]})"

    # stretched letters come out as a row of alefs
    line = re.sub(r"ا{3,}(?=حب|ر\b)", "ا", line)
    line = re.sub(r"ا{3,}", "", line)
    # a final letter cut off from its word: "الأساس ي"
    line = re.sub(r"(?<=[سشصض]) (?=[يىئ]\b)", "", line)

    # "( تزيد على6 ) ستة" -> "تزيد على (6) ستة"
    clause, body = re.match(r"((?:\d+|[أ-ي])\. ?)?(.*)", line).groups()
    body = re.sub(r"^\( (?=[أ-ي])", "", body)
    body = re.sub(r"^([.:]) ?(.+)", r"\2\1", body)   # punctuation that landed at the wrong end
    body = re.sub(r"([( ]*)(\d+(?:[.,]\d+)*)([ .:%()]*)", _number, body)
    return ((clause or "") + body).strip()


def _number(m: re.Match) -> str:
    before, number, after = m.groups()
    if "%" in after:
        number += "%"
    if "(" in before or ")" in after:
        return f" ({number}) "
    return f" {number} " if after.strip() in ("", "%") else f" {number}{after}"
