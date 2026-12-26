"""How often the search finds the section that answers a question.

    python -m evals.retrieval                    # as the agent uses it
    python -m evals.retrieval --weights 0 0.1 0.2 0.3

No LLM is involved, so it's free to run. The search gets the employee's own words here,
while the agent may put them differently.
"""

import argparse
from functools import lru_cache
from typing import NamedTuple

from evals.cases import Case, load_cases, options, split_ref
from hr_agent.rag import retrieve
from hr_agent.tools.policy import PER_SOURCE

DEPTHS = (1, PER_SOURCE, 3, 5)


class Lookup(NamedTuple):
    case: Case
    ref: str
    found: list[str]   # sections in the order the search returned them

    @property
    def rank(self) -> int | None:
        section = split_ref(self.ref)[1]
        return self.found.index(section) + 1 if section in self.found else None


def look_up(cases: list[Case], weight: float) -> list[Lookup]:
    """One search for every section that should be cited, in the document it comes from."""
    lookups = []
    for case in cases:
        for ref in (ref for item in case.cites for ref in options(item)):
            hits = retrieve.search(case.question, split_ref(ref)[0], limit=max(DEPTHS), weight=weight)
            lookups.append(Lookup(case, ref, [h.section for h in hits]))
    return lookups


def found_within(lookups: list[Lookup], depth: int) -> int:
    return sum(x.rank is not None and x.rank <= depth for x in lookups)


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Measure the document search on the eval questions.")
    ap.add_argument("--weights", type=float, nargs="+", default=[retrieve.KEYWORD_WEIGHT],
                    help="keyword weights to compare (default: the one the app uses)")
    args = ap.parse_args(argv)

    # every weight needs the same vectors
    retrieve.embed_question = lru_cache(maxsize=None)(retrieve.embed_question)

    cases = load_cases()
    results = {weight: look_up(cases, weight) for weight in args.weights}

    print("weight  searches" + "".join(f"{f'top {d}':>7}" for d in DEPTHS))
    for weight, lookups in results.items():
        print(f"{weight:<8g}{len(lookups):>8}" + "".join(f"{found_within(lookups, d):>7}" for d in DEPTHS))

    for weight, lookups in results.items():
        missed = [x for x in lookups if x.rank is None or x.rank > PER_SOURCE]
        print(f"\nweight {weight:g}, not in the {PER_SOURCE} sections the agent gets:")
        for x in missed:
            place = f"number {x.rank}" if x.rank else f"not in the first {max(DEPTHS)}"
            print(f"  {x.case.id:26}{x.ref:26}{place}")


if __name__ == "__main__":
    main()
