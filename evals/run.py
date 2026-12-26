"""Asks the real agent the test questions, scores the replies and saves everything.

    python -m evals.run --limit 5                 # a cheap first try
    python -m evals.run --kind conflict access
    python -m evals.run --id new-baby-ar
    python -m evals.run --name baseline           # all of them
    python -m evals.run --show evals/results/....jsonl --answers
    python -m evals.run --rejudge evals/results/....jsonl   # new scores for the old replies

This calls the paid API. Nothing is written to the HR database, drafts are never saved.
"""

import argparse
import logging
import time
from collections.abc import Callable, Iterable
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path

from pydantic import BaseModel

from evals.cases import Case, load_cases
from evals.judge import Verdict, judge, judge_llm
from evals.score import Score, score
from hr_agent.agents import supervisor
from hr_agent.config import ROOT
from hr_agent.llm import LLM
from hr_agent.rag.embed import embed_question
from hr_agent.schemas import Question, Reply

RESULTS_DIR = ROOT / "evals" / "results"

# dollars per million tokens, input and output (December 2026)
PRICES = {
    "claude-opus-5-5": (4, 20),
    "claude-opus-5-6": (4, 20),
    "claude-sonnet-5-6": (2, 10),
    "claude-haiku-5-5": (0.1, 0.5),
}


class Result(BaseModel):
    case: Case
    model: str
    judge_model: str
    reply: Reply | None = None
    score: Score | None = None
    verdict: Verdict | None = None
    error: str | None = None   # the run broke, which says nothing about the answer
    seconds: float = 0         # the agent alone, without the judge
    cost: float = 0            # dollars, agent and judge

    @property
    def passed(self) -> bool:
        return bool(self.score and self.score.passed and self.verdict and self.verdict.passed)

    @property
    def problems(self) -> list[str]:
        if self.error:
            return [f"error: {self.error}"]
        found = [f"{c.name}: {c.detail}" for c in self.score.checks if not c.passed]
        if not self.verdict.correct:
            found.append(f"judge: {self.verdict.reason}")
        return found + [f"unsupported: {claim}" for claim in self.verdict.unsupported]


def run_case(case: Case, agent: LLM, grader: LLM) -> Result:
    result = Result(case=case, model=agent.settings.llm_model, judge_model=grader.settings.llm_model)
    start = time.perf_counter()
    try:
        result.reply = supervisor.handle(Question(text=case.question, employee_id=case.employee_id), agent)
        result.seconds = round(time.perf_counter() - start, 1)
        result.score = score(case, result.reply)
        result.verdict = judge(case, result.reply, grader)
    except Exception as e:   # one broken question shouldn't lose the others
        result.error = f"{type(e).__name__}: {e}"
    result.cost = cost(agent) + cost(grader)
    return result


def rejudge_case(old: Result, case: Case, grader: LLM) -> Result:
    """Scores a saved reply again, after a change to the judge or to the expected answer."""
    if old.reply is None:
        return old
    new = Result(case=case, model=old.model, judge_model=grader.settings.llm_model,
                 reply=old.reply, seconds=old.seconds)
    try:
        new.score = score(case, new.reply)
        new.verdict = judge(case, new.reply, grader)
    except Exception as e:
        new.error = f"{type(e).__name__}: {e}"
    new.cost = cost(grader)
    return new


def cost(llm: LLM) -> float:
    price_in, price_out = PRICES.get(llm.settings.llm_model, (0, 0))
    return (llm.input_tokens * price_in + llm.output_tokens * price_out) / 1_000_000


def run_all(cases: list[Case], path: Path, workers: int) -> list[Result]:
    agent, grader = LLM(), judge_llm()
    embed_question("warm up")   # loads the model once, before the threads need it

    def one(case: Case) -> Result:
        # own token counts for every question, same connection
        return run_case(case, LLM(agent.settings, agent.client), LLM(grader.settings, grader.client))

    return _save_all(one, cases, path, workers)


def rejudge_all(old: list[Result], path: Path, workers: int) -> list[Result]:
    grader = judge_llm()
    cases = {c.id: c for c in load_cases()}

    def one(result: Result) -> Result:
        case = cases.get(result.case.id, result.case)
        return rejudge_case(result, case, LLM(grader.settings, grader.client))

    return _save_all(one, old, path, workers)


def _save_all(one: Callable[..., Result], items: list, path: Path, workers: int) -> list[Result]:
    results = []
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as file, ThreadPoolExecutor(workers) as pool:
        for future in as_completed([pool.submit(one, item) for item in items]):
            result = future.result()
            results.append(result)
            # saved one by one, they cost money
            file.write(result.model_dump_json() + "\n")
            file.flush()
            print(f"[{len(results)}/{len(items)}] {_status(result):6}{result.case.id}", flush=True)
    return results


def read(path: Path) -> list[Result]:
    return [Result.model_validate_json(line) for line in path.read_text(encoding="utf-8").splitlines()]


def summary(results: list[Result]) -> str:
    graded = [r for r in results if not r.error]
    lines = [f"\n{'':16}{'questions':>9}{'rules':>8}{'judge':>8}{'both':>8}"]

    def row(name: str, group: Iterable[Result]) -> None:
        group = list(group)
        if group:
            rules = sum(r.score.passed for r in group)
            judged = sum(r.verdict.passed for r in group)
            both = sum(r.passed for r in group)
            lines.append(f"{name:16}{len(group):>9}{rules:>8}{judged:>8}{both:>8}")

    for kind in dict.fromkeys(c.case.kind for c in sorted(graded, key=lambda r: r.case.kind)):
        row(kind, (r for r in graded if r.case.kind == kind))
    lines.append("")
    for language, name in (("en", "English"), ("ar", "Arabic")):
        row(name, (r for r in graded if r.case.language == language))
    row("all", graded)

    lines.append("")
    for r in sorted(results, key=lambda r: r.case.id):
        if not r.passed:
            lines += [f"{r.case.id} ({r.case.kind})", *(f"    {p}" for p in r.problems)]

    seconds = sorted(r.seconds for r in graded)
    if seconds:
        lines.append(f"\ntypical wait {seconds[len(seconds) // 2]:g}s, longest {seconds[-1]:g}s")
    lines.append(f"errors {len(results) - len(graded)}, cost ${sum(r.cost for r in results):.2f}")
    return "\n".join(lines)


def changes(old: list[Result], new: list[Result]) -> str:
    """Which questions pass now and didn't before, and the other way round."""
    before = {r.case.id: r.passed for r in old}
    both = [r for r in new if r.case.id in before]
    fixed = sorted(r.case.id for r in both if r.passed and not before[r.case.id])
    broken = sorted(r.case.id for r in both if before[r.case.id] and not r.passed)
    return (f"\nof the same {len(both)} questions, {sum(before[r.case.id] for r in both)} passed before "
            f"and {sum(r.passed for r in both)} pass now"
            f"\n  fixed:  {', '.join(fixed) or 'none'}\n  broken: {', '.join(broken) or 'none'}")


def answers(results: list[Result]) -> str:
    """Every reply next to the expected one, for reading by hand."""
    blocks = []
    for r in sorted(results, key=lambda r: r.case.id):
        lines = [f"\n{'=' * 80}\n{_status(r)}  {r.case.id}", f"question: {r.case.question}",
                 f"expected: {r.case.expected.strip()}"]
        if r.reply:
            cites = ", ".join(c.reference for c in r.reply.answer.citations) or "nothing"
            lines += [f"\n{r.reply.answer.answer}\n", f"cites: {cites}"]
        if r.verdict:
            lines.append(f"judge: {r.verdict.reason}")
        blocks.append("\n".join(lines + r.problems))
    return "\n".join(blocks)


def _status(result: Result) -> str:
    return "ERROR" if result.error else "ok" if result.passed else "FAIL"


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description="Run the eval questions against the real agent.")
    ap.add_argument("--id", nargs="+", help="only these questions")
    ap.add_argument("--kind", nargs="+", help="only these kinds")
    ap.add_argument("--limit", type=int, help="stop after this many")
    ap.add_argument("--name", default="run", help="goes into the file name, e.g. baseline")
    ap.add_argument("--workers", type=int, default=2, help="questions asked at the same time")
    ap.add_argument("--show", type=Path, help="print a saved run again, without calling the API")
    ap.add_argument("--answers", action="store_true", help="with --show: every reply in full")
    ap.add_argument("--rejudge", type=Path, help="score the replies of a saved run again, without the agent")
    ap.add_argument("--against", type=Path, help="compare with this saved run")
    args = ap.parse_args(argv)

    cases = load_cases()
    if unknown := set(args.id or []) - {c.id for c in cases}:
        ap.error(f"no such question: {', '.join(sorted(unknown))}")

    def pick(case: Case) -> bool:
        return (not args.id or case.id in args.id) and (not args.kind or case.kind in args.kind)

    cases = [c for c in cases if pick(c)][:args.limit]
    source = args.show or args.rejudge
    saved = [r for r in read(source) if pick(r.case)][:args.limit] if source else []
    if not (saved if source else cases):
        ap.error("no questions match")

    if args.show:
        print(answers(saved) if args.answers else summary(saved))
        if args.against:
            print(changes(read(args.against), saved))
        return

    logging.disable(logging.WARNING)   # dropped citations and the like, they show up in the results
    path = RESULTS_DIR / f"{datetime.now():%Y-%m-%d_%H%M}_{args.name}.jsonl"
    if args.rejudge:
        results = rejudge_all(saved, path, args.workers)
    else:
        results = run_all(cases, path, args.workers)
    print(summary(results))
    if against := args.against or args.rejudge:
        print(changes(read(against), results))
    print(f"saved to {path.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
