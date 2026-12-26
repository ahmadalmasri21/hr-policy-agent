"""Lets the real model read the sample PDFs and compares the result with ground_truth.json.

    python -m evals.documents                     # all 9, about 20 cents
    python -m evals.documents --id SL-008 SL-009
    python -m evals.documents --show evals/results/....jsonl   # free

What matters most is the decision: was the certificate accepted or refused, and for the
right reason? The fields show where a wrong decision came from. The file keeps only what
the model read, so --show applies the rules as they are now.
"""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from evals.run import RESULTS_DIR, cost
from hr_agent.agents.document import read_fields
from hr_agent.config import ROOT
from hr_agent.llm import LLM
from hr_agent.rag.load import normalize
from hr_agent.schemas import Certificate
from hr_agent.tools.base import RequestContext
from hr_agent.tools.certificates import check_certificate

SAMPLES = ROOT / "data/raw/samples"

# the two with a wrong ID on them are uploaded by a real employee
UPLOADED_BY = {"SL-006": "GDS-10058", "SL-007": "GDS-10023"}


class Reading(BaseModel):
    doc_id: str
    model: str
    cert: Certificate | None = None
    error: str | None = None
    seconds: float = 0
    cost: float = 0


class Score(BaseModel):
    doc_id: str
    expected: list[str]
    problems: list[str]
    fields: int
    wrong: dict[str, str]   # field -> what was read and what is printed

    @property
    def right(self) -> bool:
        return sorted(self.problems) == sorted(self.expected)

    @property
    def accepted_by_mistake(self) -> bool:
        return bool(self.expected) and not self.problems

    @property
    def refused_by_mistake(self) -> bool:
        return bool(self.problems) and not self.expected


def load_samples() -> dict[str, dict]:
    docs = json.loads((SAMPLES / "ground_truth.json").read_text(encoding="utf-8"))["documents"]
    return {d["doc_id"]: d for d in docs}


def uploader(doc: dict) -> RequestContext:
    return RequestContext(UPLOADED_BY.get(doc["doc_id"], doc["fields"]["employee_id"]))


def read_sample(doc: dict, llm: LLM) -> Reading:
    result = Reading(doc_id=doc["doc_id"], model=llm.settings.llm_model)
    start = time.perf_counter()
    try:
        result.cert = read_fields((SAMPLES / "pdfs" / doc["file"]).read_bytes(), uploader(doc), llm)
    except Exception as e:   # carry on with the other files
        result.error = f"{type(e).__name__}: {e}"
    result.seconds = round(time.perf_counter() - start, 1)
    result.cost = cost(llm)
    return result


def score(doc: dict, cert: Certificate) -> Score:
    # every sample has a stamp
    printed = {"doc_type": doc["doc_type"], **doc["fields"], "signed_or_stamped": True}
    read = cert.model_dump(mode="json")
    wrong = {name: f"read {read[name]!r}, printed {value!r}"
             for name, value in printed.items() if _plain(read[name]) != _plain(value)}
    return Score(doc_id=doc["doc_id"], expected=doc["expected_errors"], fields=len(printed), wrong=wrong,
                 problems=check_certificate(uploader(doc), cert))


def _plain(value):
    """Spacing and Arabic vowel marks don't count as reading errors."""
    return " ".join(normalize(value).split()) if isinstance(value, str) else value


def report(readings: list[Reading], docs: dict[str, dict]) -> str:
    lines = [f"\n{'':10}{'decision':<16}fields"]
    scores = []
    for r in readings:
        if r.error:
            lines.append(f"{r.doc_id:10}ERROR  {r.error}")
            continue
        s = score(docs[r.doc_id], r.cert)
        scores.append(s)
        lines.append(f"{s.doc_id:10}{'ok' if s.right else 'WRONG':<16}{s.fields - len(s.wrong)}/{s.fields}")
        if not s.right:
            lines.append(f"    found {s.problems or 'no problems'}, expected {s.expected or 'none'}")
        lines += [f"    {name}: {detail}" for name, detail in s.wrong.items()]

    fields = sum(s.fields for s in scores)
    seconds = sorted(r.seconds for r in readings)
    lines += [
        "",
        f"right decisions      {sum(s.right for s in scores)} of {len(scores)}",
        f"accepted by mistake  {sum(s.accepted_by_mistake for s in scores)}",
        f"refused by mistake   {sum(s.refused_by_mistake for s in scores)}",
        f"right fields         {fields - sum(len(s.wrong) for s in scores)} of {fields}",
        f"errors {len(readings) - len(scores)}, typical wait {seconds[len(seconds) // 2]:g}s, "
        f"cost ${sum(r.cost for r in readings):.2f}",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> None:
    docs = load_samples()
    ap = argparse.ArgumentParser(description="Score the document agent on the sample PDFs.")
    ap.add_argument("--id", nargs="+", choices=docs, metavar="ID", help="only these, e.g. SL-008")
    ap.add_argument("--show", type=Path, help="score a saved run again, without calling the API")
    args = ap.parse_args(argv)
    wanted = args.id or list(docs)

    if args.show:
        saved = [Reading.model_validate_json(line) for line in args.show.read_text(encoding="utf-8").splitlines()]
        saved = [r for r in saved if r.doc_id in wanted]
        if not saved:
            ap.error("none of these are in that file")
        print(report(saved, docs))
        return

    llm = LLM()
    path = RESULTS_DIR / f"{datetime.now():%Y-%m-%d_%H%M}_documents.jsonl"
    path.parent.mkdir(parents=True, exist_ok=True)
    readings = []
    with path.open("w", encoding="utf-8") as file:
        for doc_id in wanted:
            r = read_sample(docs[doc_id], LLM(llm.settings, llm.client))
            readings.append(r)
            file.write(r.model_dump_json() + "\n")
            file.flush()
            print(f"[{len(readings)}/{len(wanted)}] {doc_id}", flush=True)
    print(report(readings, docs))
    print(f"saved to {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
