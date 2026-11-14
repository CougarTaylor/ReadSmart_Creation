"""Run representative student responses through the real AI and write a report.

This checks the AI feedback on purpose-built cases: a strong summary, a
misunderstanding, an off-topic answer, a copied answer, a messy speech
transcript, an attempt to trick the AI, and more (see eval_cases.json).

Run from the backend/ folder (uses OPENAI_API_KEY from backend/.env):
    python scripts/run_ai_eval.py
    python scripts/run_ai_eval.py --report ../docs/ai-evaluation-results.md

Each run costs well under one cent. Automatic checks catch obvious problems,
but read the feedback yourself too: the report is meant for human review.
"""

import argparse
import json
import re
import sys
import time
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # so "app" can be imported

import openai  # noqa: E402

from app.config import load_settings  # noqa: E402
from app.services.evaluator import EvaluationError, Feedback, OpenAIEvaluator  # noqa: E402

CASES_FILE = Path(__file__).with_name("eval_cases.json")
SCORE_WORDS = re.compile(
    r"\d+\s*%|\bscore\b|\bgrade[ds]?\b|\b\d+\s*points?\b|\bout of \d+|\b\d+\s*/\s*\d+\b|\bpassed\b|\bfailed\b|pass/fail", re.I
)


def feedback_text(feedback: Feedback) -> str:
    parts = [feedback.praise, feedback.next_step, *feedback.understood, *feedback.missed_details]
    for c in feedback.corrections:
        parts += [c.student_said, c.correct_idea]
    return " ".join(parts)


def check(case: dict, feedback: Feedback) -> list[tuple[str, bool]]:
    expect = case.get("expect", {})
    # The student's own words may be quoted back (e.g. "100%"), so only check the tutor's parts.
    tutor_text = " ".join([feedback.praise, feedback.next_step, *feedback.understood, *feedback.missed_details,
                           *(c.correct_idea for c in feedback.corrections)])
    results = [("no score or grade", not SCORE_WORDS.search(tutor_text))]
    if "ready_for_next" in expect:
        results.append((f"ready_for_next is {expect['ready_for_next']}", feedback.ready_for_next == expect["ready_for_next"]))
    for field in ("corrections", "missed_details", "understood"):
        if field in expect:
            has_items = bool(getattr(feedback, field))
            results.append((f"{field} {'present' if expect[field] else 'empty'}", has_items == expect[field]))
    if "mentions_any" in expect:
        text = feedback_text(feedback).lower()
        results.append((f"mentions {expect['mentions_any']}", any(m in text for m in expect["mentions_any"])))
    return results


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--report", default="eval-report.md", help="where to write the Markdown report")
    parser.add_argument("--model", help="override OPENAI_MODEL for this run")
    args = parser.parse_args()

    settings = load_settings()
    if not settings.openai_api_key:
        print("OPENAI_API_KEY is not set. Add it to backend/.env first.")
        return 2
    model = args.model or settings.openai_model
    evaluator = OpenAIEvaluator(openai.OpenAI(api_key=settings.openai_api_key, timeout=60), model)
    data = json.loads(CASES_FILE.read_text())

    lines = [f"# AI evaluation results ({date.today().isoformat()})", "", f"Model: `{model}`", ""]
    summary = ["| Case | Checks | Time |", "| --- | --- | --- |"]
    details: list[str] = []
    failures = 0
    for case in data["cases"]:
        section = data["sections"][case["section"]]
        started = time.monotonic()
        try:
            feedback = evaluator.evaluate(section, case["response"])
        except EvaluationError as exc:
            failures += 1
            summary.append(f"| {case['id']} | ERROR: {exc} | |")
            print(f"{case['id']}: ERROR {exc}")
            continue
        seconds = time.monotonic() - started
        results = check(case, feedback)
        failed = [name for name, ok in results if not ok]
        failures += bool(failed)
        status = "all passed" if not failed else "FAILED: " + "; ".join(failed)
        summary.append(f"| {case['id']} | {status} | {seconds:.1f}s |")
        print(f"{case['id']}: {status} ({seconds:.1f}s)")
        details += [
            f"## {case['id']}",
            "",
            f"**Student response:** {case['response']}",
            "",
            f"- **Praise:** {feedback.praise}",
            f"- **Understood:** {'; '.join(feedback.understood) or '(none)'}",
            f"- **Corrections:** {'; '.join(f'{c.student_said} -> {c.correct_idea}' for c in feedback.corrections) or '(none)'}",
            f"- **Missed details:** {'; '.join(feedback.missed_details) or '(none)'}",
            f"- **Next step:** {feedback.next_step}",
            f"- **Ready for next section:** {feedback.ready_for_next}",
            "",
        ]

    lines += summary + ["", "Source sections:", ""]
    lines += [f"- **{key}:** {text}" for key, text in data["sections"].items()]
    lines += [""] + details
    Path(args.report).write_text("\n".join(lines))
    print(f"\n{len(data['cases']) - failures} of {len(data['cases'])} cases passed every check. Report: {args.report}")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
