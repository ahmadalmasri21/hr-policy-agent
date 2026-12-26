"""Do the sample PDFs show what ground_truth.json says? A font without Latin letters drops them silently."""

import json

import pytest
from pypdf import PdfReader

from hr_agent.config import ROOT

SAMPLES = ROOT / "data/raw/samples"
DOCS = json.loads((SAMPLES / "ground_truth.json").read_text(encoding="utf-8"))["documents"]


@pytest.mark.parametrize("doc", [d for d in DOCS if d["has_text_layer"]], ids=lambda d: d["doc_id"])
def test_codes_are_on_the_page(doc):
    text = PdfReader(SAMPLES / "pdfs" / doc["file"]).pages[0].extract_text()
    for field in ("certificate_no", "facility_license", "employee_id"):
        assert doc["fields"][field] in text
