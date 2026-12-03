"""Check saved outputs and print the paired review results without calling Ollama."""

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from statistics import median

from app.main import ROOT, SummaryLine, load_companies

from .generate import SAMPLE, VERSIONS, fingerprint, json_rows, render, request_for

WORD = re.compile(r"\w+(?:[.,'\u2019/-]\w+)*")


def by_id(rows: list[dict], expected: set[str], label: str) -> dict[str, dict]:
    result = {row["registrationNumber"]: row for row in rows}
    if len(rows) != len(result) or set(result) != expected:
        raise ValueError(f"{label} needs one row for each selected company")
    return result


def evaluate(output_root: Path) -> None:
    split = json.loads(SAMPLE.read_text(encoding="utf-8"))
    expected = set(split["development"]) | set(split["review"])
    companies = {company.registration_number: company for company in load_companies()}
    with (ROOT / "evaluation" / "review.csv").open(encoding="utf-8", newline="") as stream:
        reviews = by_id(list(csv.DictReader(stream)), set(split["review"]), "Source review")

    print("| Version | Saved | Median words | Grounded | Key fact covered | Input tokens | Output tokens |")
    print("| --- | ---: | ---: | ---: | ---: | ---: | ---: |")
    for version in VERSIONS:
        prefix = version.split("-")[0]
        summaries = by_id(json_rows(output_root / "summaries" / f"{version}.jsonl"), expected, version)
        responses = by_id(json_rows(output_root / "runs" / f"{version}.jsonl"), expected, f"{version} cache")
        input_tokens = output_tokens = 0
        words = []
        fallback_count = 0
        for registration, row in summaries.items():
            summary = SummaryLine.model_validate(row).summary
            company = companies[registration]
            saved = responses[registration]
            raw = saved["response"]
            if saved["request_sha256"] != fingerprint(request_for(company, version, raw["model"])):
                raise ValueError(f"{version} {registration} has a stale request fingerprint")
            regenerated, fallback = render(company, version, raw)
            if not summary.strip() or summary != regenerated:
                raise ValueError(f"{version} {registration} differs from its saved response")
            fallback_count += fallback
            input_tokens += raw["prompt_eval_count"]
            output_tokens += raw["eval_count"]
            if registration in reviews:
                digest = hashlib.sha256(summary.encode("utf-8")).hexdigest()
                if reviews[registration][f"{prefix}_sha256"] != digest:
                    raise ValueError(f"{version} {registration} differs from the reviewed summary")
                words.append(len(WORD.findall(summary)))

        marks = [(row[f"{prefix}_grounded"], row[f"{prefix}_fact"]) for row in reviews.values()]
        if any(value not in {"0", "1"} for pair in marks for value in pair):
            raise ValueError(f"{version} review scores must be 0 or 1")
        faithful = sum(int(mark[0]) for mark in marks)
        critical = sum(int(mark[1]) for mark in marks)
        count = len(reviews)
        print(
            f"| {version} | {len(summaries)} | {median(words):g} | {faithful}/{count} | "
            f"{critical}/{count} | {input_tokens:,} | {output_tokens:,} |"
        )
        if fallback_count:
            print(f"{version} used required facts only for {fallback_count} invalid highlight selections.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", type=Path, default=ROOT)
    args = parser.parse_args()
    evaluate(args.output_root)


if __name__ == "__main__":
    main()
