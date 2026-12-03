"""Generate versioned JSONL summaries and save the raw Ollama responses."""

import argparse
import hashlib
import json
import tempfile
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from app.main import ROOT, Company, load_companies

from .facts import evidence

MODEL = "qwen3:4b-instruct-2507-q4_K_M"
VERSIONS = ("v1-baseline", "v2-evidence")
SAMPLE = ROOT / "evaluation" / "sample.json"
OPTIONS = {"temperature": 0, "seed": 21, "num_ctx": 4096, "num_predict": 280}

BASELINE_PROMPT = """Write a short, factual English summary for a team screening a potential supplier.
Use only this company's record. Cover what it does, ownership, financials and court cases as relevant.
Highlight important uncertainties or follow-up points without making a verdict. Aim for 85\u2013120 words.
Return only the summary in Markdown.

Company record:
"""

EVIDENCE_PROMPT = """Choose at most one extra fact to help a supplier reviewer decide where to read next.
The required lines will always appear. Choose the extra fact that adds the most relevant detail.
Prefer a documented open defendant case or judgment, then a meaningful financial change, then ownership context.
Choose none if the details add little. Return the key only in the JSON object.

"""


def json_rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def write_rows(path: Path, rows: list[dict]) -> None:
    """Replace the file atomically so an interrupted run can resume."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, encoding="utf-8", mode="w", delete=False) as temp:
        temp_path = Path(temp.name)
        for row in rows:
            temp.write(json.dumps(row, ensure_ascii=False) + "\n")
    try:
        temp_path.replace(path)
    finally:
        temp_path.unlink(missing_ok=True)


def request_for(company: Company, version: str, model: str) -> dict:
    payload = {"model": model, "stream": False, "options": OPTIONS, "keep_alive": "10m"}
    if version == "v1-baseline":
        payload["prompt"] = BASELINE_PROMPT + company.model_dump_json(by_alias=True)
        return payload

    required, optional = evidence(company)
    payload["prompt"] = EVIDENCE_PROMPT + json.dumps(
        {"required_lines": required, "optional_facts": optional}, ensure_ascii=False
    )
    payload["format"] = {
        "type": "object",
        "properties": {"highlight": {"type": "string", "enum": ["none", *optional]}},
        "required": ["highlight"],
        "additionalProperties": False,
    }
    return payload


def fingerprint(payload: dict) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode("utf-8")).hexdigest()


def call_api(api_url: str, payload: dict) -> dict:
    """Call the local, unauthenticated Ollama API. Save its response before rendering."""
    url = urlsplit(api_url)
    if url.scheme not in ("http", "https") or not url.netloc:
        raise ValueError("--api-url must be an HTTP(S) base URL")
    request = Request(  # noqa: S310
        f"{api_url.rstrip('/')}/api/generate",
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    for attempt in range(3):
        try:
            with urlopen(request, timeout=180) as response:  # noqa: S310
                return json.load(response)
        except HTTPError as exc:
            if exc.code not in {429, 500, 502, 503, 504} or attempt == 2:
                raise RuntimeError(f"Ollama HTTP {exc.code}: {exc.read().decode(errors='replace')}") from exc
        except (TimeoutError, URLError) as exc:
            if attempt == 2:
                raise RuntimeError(f"Could not reach the Ollama API at {api_url}: {exc}") from exc
        time.sleep(2 ** (attempt + 1))
    raise RuntimeError("Ollama retries exhausted")


def render(company: Company, version: str, raw: dict) -> tuple[str, bool]:
    if version == "v1-baseline":
        text = raw["response"].strip()
        if not text:
            raise ValueError(f"Ollama produced an empty summary for {company.registration_number}")
        return text, False

    required, optional = evidence(company)
    try:
        key = json.loads(raw["response"])["highlight"]
        fallback = not isinstance(key, str) or key not in (*optional, "none")
    except KeyError, TypeError, ValueError:
        key, fallback = "none", True

    paragraphs = [required["Profile"]]
    if not fallback and key != "none":
        paragraphs.append(f"**Review point.** {optional[key]}")
    paragraphs.extend(f"**{name}.** {line}" for name, line in required.items() if name != "Profile")
    return "\n\n".join(paragraphs), fallback


def generate(version: str, model: str, api_url: str, output_root: Path, split: str) -> None:
    sample = json.loads(SAMPLE.read_text(encoding="utf-8"))
    chosen = sample[split] if split != "all" else sample["development"] | sample["review"]
    companies = {company.registration_number: company for company in load_companies()}
    raw_path = output_root / "runs" / f"{version}.jsonl"
    summary_path = output_root / "summaries" / f"{version}.jsonl"
    raw_rows = {row["registrationNumber"]: row for row in json_rows(raw_path)}
    summaries = {row["registrationNumber"]: row for row in json_rows(summary_path)}

    for registration in chosen:
        company = companies[registration]
        payload = request_for(company, version, model)
        request_hash = fingerprint(payload)
        cached = raw_rows.get(registration)
        if cached is not None and cached["request_sha256"] != request_hash:
            raise ValueError(f"Cached request differs for {registration}. Choose a separate --output-root.")
        if cached is None:
            started = time.perf_counter()
            raw = call_api(api_url, payload)
            cached = {
                "registrationNumber": registration,
                "request_sha256": request_hash,
                "wall_seconds": round(time.perf_counter() - started, 3),
                "response": raw,
            }
            raw_rows[registration] = cached
            write_rows(raw_path, list(raw_rows.values()))
        summary, fallback = render(company, version, cached["response"])
        summaries[registration] = {"registrationNumber": registration, "summary": summary}
        write_rows(summary_path, list(summaries.values()))
        note = " (used required facts only)" if fallback else ""
        print(f"{version} / {registration}{note}", flush=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=VERSIONS)
    parser.add_argument("--split", choices=("all", "development", "review"), default="all")
    parser.add_argument("--model", default=MODEL)
    parser.add_argument("--api-url", default="http://127.0.0.1:11434")
    parser.add_argument("--output-root", type=Path, default=ROOT)
    args = parser.parse_args()
    generate(args.version, args.model, args.api_url, args.output_root, args.split)


if __name__ == "__main__":
    main()
