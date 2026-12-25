"""Writes data/raw/law/uae_executive_regulation_ar.txt from the Arabic regulation PDF.

The PDF looks fine on screen, but its font table has no letter for 58 of the glyphs,
so every extractor leaves gaps in about a quarter of the words. GLYPHS fills them in;
each one was worked out from the words it appears in.

load.py reads the .txt, so this only has to run again if the PDF changes.

    pip install pymupdf
    python scripts/extract_regulation_ar.py
"""

import re
import unicodedata
from pathlib import Path

import pymupdf

LAW_DIR = Path(__file__).resolve().parents[1] / "data" / "raw" / "law"
SOURCE = LAW_DIR / "uae_executive_regulation_ar.pdf"
TARGET = LAW_DIR / "uae_executive_regulation_ar.txt"

HEH_NOON = "\u06ff"   # stand-in for one glyph that draws two letters, swapped back at the end
TATWEEL = "\u0640"

GLYPHS = {
    "ي": [0x287, 0x288, 0x28F, 0x608, 0x655, 0x671],
    "ل": [0x6B2, 0x6B4, 0x74D, 0x74F],
    "ب": [0x20A, 0x20B, 0x20C, 0x604, 0x651, 0x66D, 0x6D7],
    "ت": [0x216, 0x605, 0x652, 0x66E, 0x6D8],
    "ن": [0x272, 0x654, 0x670, 0x6DA],
    "ه": [0x688, 0x6C2, 0x8BC],
    "ف": [0x869, 0x8AD],
    "ك": [0x260, 0x262],
    "ص": [0x638, 0x735, 0x736],
    "ض": [0x63A, 0x737],
    "س": [0x61F, 0x726],
    "ش": [0x727, 0x728],
    "ع": [0x6A4, 0x6A5, 0x73F],
    "ى": [0x284],
    "ر": [0x641],
    "ز": [0x642],
    "ث": [0x606],
    "م": [0x5FF],
    "إ": [0xB52],
    "ح": [0x68D],
    "ق": [0x8AE],
    "غ": [0x6A7],
    "\ufccc": [0x75D],   # lam-meem ligature
    HEH_NOON: [0x6F6],
    TATWEEL: [0x565, 0x6DC],   # a tanween and a connecting stroke, both dropped below
}
LETTER = {glyph: letter for letter, glyphs in GLYPHS.items() for glyph in glyphs}

# words the PDF itself splits in two
SPLIT_WORDS = {
    "يف وضه": "يفوضه", "والض وابط": "والضوابط", "اعتبا رية": "اعتبارية",
    "الإجا زات": "الإجازات", "بالد ولة": "بالدولة", "وأ ربعون": "وأربعون",
}


def fill_font_table(doc: pymupdf.Document) -> None:
    def letter(m: re.Match) -> str:
        return f"<{m[1]}> <{ord(LETTER[int(m[1], 16)]):04X}>"

    for xref in range(1, doc.xref_length()):
        if not doc.xref_is_stream(xref):
            continue
        stream = doc.xref_stream(xref) or b""
        if b"beginbfchar" in stream and b"<FFFD>" in stream:
            fixed = re.sub(r"<([0-9A-F]{4})> <FFFD>", letter, stream.decode("latin-1"))
            doc.update_stream(xref, fixed.encode("latin-1"))


def page_lines(page: pymupdf.Page) -> list[str]:
    """Rebuilds each line from character positions, right to left."""
    chars = [
        (*c["origin"], c["c"])
        for block in page.get_text("rawdict")["blocks"]
        for line in block.get("lines", [])
        for span in line["spans"]
        for c in span["chars"]
    ]
    rows: list[list] = []
    for char in sorted(chars, key=lambda c: c[1]):
        if rows and char[1] - rows[-1][0][1] < 4:   # same baseline, give or take
            rows[-1].append(char)
        else:
            rows.append([char])
    return [clean("".join(c[2] for c in sorted(row, key=lambda c: -c[0]))) for row in rows]


def clean(line: str) -> str:
    line = unicodedata.normalize("NFKC", line)
    line = re.sub(r"[\u064b-\u0655\u0670\u0640]", "", line)
    line = line.translate(str.maketrans({"(": ")", ")": "(", "\u06be": "ه", HEH_NOON: "هن"}))
    line = re.sub(r"\d[\d.,/]*\d", lambda m: m[0][::-1], line)   # numbers read left to right
    line = line.replace("ىى", "ى")
    line = re.sub(r" ا(?=[ .،]|$)", "ا", line)
    line = re.sub(r"\s+", " ", line).strip()
    line = re.sub(r"^ه\.ا ل", "ه. ال", line)
    for wrong, right in SPLIT_WORDS.items():
        line = line.replace(wrong, right)
    return line


def main() -> None:
    doc = pymupdf.open(SOURCE)
    fill_font_table(doc)
    # reopen, the fonts are cached from the first read
    doc = pymupdf.open(stream=doc.tobytes(), filetype="pdf")
    footer = re.compile(r"^قرار مجلس الوزراء لسنة 2022 .* \d+$")
    lines = [ln for page in doc for ln in page_lines(page) if ln and not footer.match(ln)]
    TARGET.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"{len(lines)} lines -> {TARGET}")


if __name__ == "__main__":
    main()
