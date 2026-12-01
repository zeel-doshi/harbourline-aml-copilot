"""Rebuild evaluation with a default offline path and explicitly gated live path."""
import argparse
import base64
import asyncio
import json
import os
from pathlib import Path
from time import perf_counter_ns

import httpx

from backend.ai import (DEFAULT_PRICING, INPUT_BYTES, Gemini, MockProvider, invoke, mock_candidate, request_body,
                        validate_analyst)
from backend.evidence import assemble, project
from backend.store import MODEL, digest, encode
from backend.templates import ANALYST_TASKS, CRITIC_TASKS
from evaluation.verify_oracle import NUMERIC_KINDS, verify

ROOT = Path(__file__).resolve().parent
MAX_CALLS = 30
BUDGET_MICRO = 130_000
CONFIG = {"analyst": ANALYST_TASKS[0], "critic": CRITIC_TASKS[0]}
CONTROLS = ("clean", "missing_material", "unsupported_id", "wrong_citation", "missing_gap", "clean")


def same_value(actual, expected):
    return type(actual) is type(expected) and actual == expected


def same_sources(actual, expected):
    return len(actual) == len(expected) and set(actual) == set(expected)


def score_candidate(candidate, evidence, oracle):
    indexed = {f["id"]: f for f in evidence["facts"]}
    known_sources = {source["id"] for source in evidence["sources"]}
    by_kind = {}
    for expected in oracle["facts"]:
        by_kind.setdefault(expected["kind"], []).append(expected)
    accepted, citations, values, numeric, numeric_correct = [], 0, 0, 0, 0
    for selection in candidate["observations"]:
        shown = indexed.get(selection["id"])
        if shown is None:
            continue
        expected = by_kind.get(shown["kind"], [])
        correct_values = [f for f in expected if same_value(f["value"], shown["value"])]
        # Conflicting records can legitimately have different values. Cite the exact record.
        if len(expected) > 1:
            correct_values = [f for f in correct_values if set(f["sources"]) == set(selection["source_ids"])]
        valid = (bool(selection["source_ids"]) and set(selection["source_ids"]) <= known_sources
                 and any(same_sources(selection["source_ids"], f["sources"]) for f in expected))
        matched = next((f for f in correct_values if same_sources(selection["source_ids"], f["sources"])), None)
        citations += bool(valid)
        values += bool(correct_values)
        if shown["kind"] in NUMERIC_KINDS and (shown["value"] is not None or any(f["value"] is not None for f in expected)):
            numeric += 1
            numeric_correct += bool(correct_values)
        if valid and matched is not None:
            accepted.append(matched)
    material = oracle["material"]
    covered = sum(expected in accepted for expected in material)
    gaps_by_id = {gap["id"]: gap["code"] for gap in evidence["gaps"]}
    expected_gaps = oracle["gap_sources"]
    supported_gaps = {gaps_by_id[item["id"]] for item in candidate["limitations"]
                      if item["id"] in gaps_by_id and gaps_by_id[item["id"]] in expected_gaps
                      and same_sources(item["source_ids"], expected_gaps[gaps_by_id[item["id"]]])
                      and set(item["source_ids"]) <= known_sources}
    return {"supported": len(accepted), "claims": len(candidate["observations"]), "citations_valid": citations,
            "values_correct": values, "unsupported": len(candidate["observations"]) - len(accepted),
            "numeric_selected_checks": numeric, "numeric_selected_correct": numeric_correct,
            "material_covered": covered, "material_total": len(material), "material_omissions": len(material) - covered,
            "limitations_supported": len(supported_gaps), "limitations_selected": len(candidate["limitations"]),
            "limitations_expected": len(expected_gaps)}


def score_sources(evidence, oracle):
    facts = evidence["facts"]
    source_ids = {source["id"] for source in evidence["sources"]}
    comparisons = []
    for expected in oracle["facts"]:
        candidates = [f for f in facts if f["kind"] == expected["kind"]]
        value_matches = [f for f in candidates if same_value(f["value"], expected["value"])]
        cited = any(same_sources(f["source_ids"], expected["sources"]) and set(f["source_ids"]) <= source_ids
                    for f in value_matches)
        comparisons.append((expected, bool(value_matches), cited))
    numeric = [item for item in comparisons if item[0]["kind"] in NUMERIC_KINDS and item[0]["value"] is not None]
    gaps = {gap["code"]: gap["source_ids"] for gap in evidence["gaps"]}
    return {"matched": sum(cited for _, _, cited in comparisons), "checks": len(comparisons),
            "values_matched": sum(value for _, value, _ in comparisons),
            "citations_matched": sum(cited for _, _, cited in comparisons),
            "numeric_matched": sum(value for _, value, _ in numeric), "numeric_checks": len(numeric),
            "exact_gap_codes": sorted(gaps) == oracle["gaps"],
            "exact_gap_sources": gaps.keys() == oracle["gap_sources"].keys()
            and all(same_sources(gaps[code], refs) and set(refs) <= source_ids for code, refs in oracle["gap_sources"].items()),
            "mismatches": [{"kind": item["kind"], "value_match": value, "citation_match": cited,
                            "expected_sources": item["sources"]} for item, value, cited in comparisons if not cited]}


def assembled_case(item):
    return assemble({"id": item["id"], "source": encode(item["source"])})


def live_preflight(dataset):
    verify(dataset)
    failures = []
    for item in dataset["cases"]:
        options = score_sources(assembled_case(item), item["oracle"])
        if options["matched"] != options["checks"] or not options["exact_gap_sources"]:
            failures.append(item["id"])
    if failures:
        raise ValueError("Independent deterministic oracle mismatch: " + ", ".join(failures))


class RecordingTransport(httpx.AsyncBaseTransport):
    """Capture response bytes only, never requests, headers or keys."""

    def __init__(self, inner=None):
        self.inner = inner
        self.response_body = None
        self.status_code = None

    async def handle_async_request(self, request):
        response = await self.inner.handle_async_request(request)
        self.status_code = response.status_code
        self.response_body = await response.aread()
        return response

    async def aclose(self):
        await self.inner.aclose()

    async def __aenter__(self):
        self.response_body = None
        self.status_code = None
        if not self.inner or isinstance(self.inner, httpx.AsyncHTTPTransport):
            self.inner = httpx.AsyncHTTPTransport(retries=0)
        await self.inner.__aenter__()
        return self

    async def __aexit__(self, *args):
        await self.inner.__aexit__(*args)


async def run(mode="mock", provider=None, journal=None, capture=None):
    dataset = json.loads((ROOT / "heldout_rebuild.json").read_text())
    verify(dataset)
    ledger, outcomes, controls, contexts = [], [], [], {}
    transport = provider if provider is not None else MockProvider()

    def persist(item):
        if journal is not None:
            journal.write(json.dumps(item, sort_keys=True) + "\n")
            journal.flush()
            os.fsync(journal.fileno())

    async def call(case_id, stage, payload, context, purpose):
        original = None
        request_bytes = len(encode(payload).encode())
        if request_bytes > INPUT_BYTES:
            raise RuntimeError("Evaluation input ceiling exceeded before dispatch.")
        number = len(ledger) + 1
        if number > MAX_CALLS or (mode == "live" and number * DEFAULT_PRICING.reservation > BUDGET_MICRO):
            raise RuntimeError("Evaluation reservation ceiling reached.")
        persist({"sequence": number, "case": case_id, "component": stage,
                 "reserved_micro": DEFAULT_PRICING.reservation, "state": "reserved"})

        async def observed_call(body):
            nonlocal original
            result = await transport(body)
            original = result.text
            return result

        started = perf_counter_ns()
        try:
            status, result, _, tokens, estimate, http_class, finish = await invoke(
                observed_call, stage, payload, context, chargeable=mode == "live")
        except BaseException:
            persist({"sequence": number, "case": case_id, "component": stage, "state": "interrupted",
                     "tokens": [None] * 4, "estimate_micro": None})
            raise
        latency = round((perf_counter_ns() - started) / 1_000_000, 4)
        entry = {"sequence": number, "case": case_id, "component": stage, "purpose": purpose, "mode": mode,
                 "status": status, "request_bytes": request_bytes, "latency_ms": latency, "tokens": tokens,
                 "estimate_micro": estimate, "http_class": http_class, "finish_reason": finish,
                 "network_calls": int(mode == "live"), "charged_usd": "0" if mode == "mock" else None,
                 "original_output": original}
        if capture is not None:
            entry["provider_http_status"] = capture.status_code
            entry["provider_response_body_base64"] = (base64.b64encode(capture.response_body).decode()
                                                     if capture.response_body is not None else None)
        ledger.append(entry)
        persist({**entry, "state": "completed"})
        return status, result

    for item in dataset["cases"]:
        case_id = item["id"]
        evidence = assembled_case(item)
        oracle = item["oracle"]
        context = project(evidence, b"rebuild-evaluation-pseudonyms")
        contexts[case_id] = (context, evidence, oracle)
        analyst, candidate = await call(case_id, "analyst", request_body("analyst", CONFIG, context), context, "matched")
        critic = "not_run"
        selected = None
        if analyst == "accepted":
            selected = score_candidate(candidate, evidence, oracle)
            critic, _ = await call(case_id, "critic", request_body("critic", CONFIG, context, candidate), context, "matched")
        outcomes.append({"case": case_id, "deterministic": score_sources(evidence, oracle), "analyst": analyst,
                         "critic": critic, "selected": selected,
                         "gated_selected": selected if critic == "accepted" else None,
                         "analyst_fallback": analyst != "accepted", "gated_fallback": critic != "accepted"})

    challenge_cases = ("ALT-701", "ALT-702", "ALT-708", "ALT-711", "ALT-705", "ALT-707")
    for control, case_id in zip(CONTROLS, challenge_cases, strict=True):
        context, evidence, oracle = contexts[case_id]
        clean = mock_candidate(context)
        validate_analyst(clean, context)
        starting_score = score_candidate(clean, evidence, oracle)
        if (starting_score["unsupported"] or starting_score["material_omissions"]
                or starting_score["limitations_supported"] != starting_score["limitations_expected"]):
            raise ValueError(f"Critic control starting candidate disagrees with oracle: {case_id}")
        candidate = json.loads(encode(clean))
        target = None
        observations_by_id = {item["id"]: item["kind"] for item in context["facts"]}
        if control in ("missing_material", "unsupported_id", "wrong_citation"):
            kind = "trigger_observed" if control == "missing_material" else "net"
            target = next(ref for ref in candidate["observations"] if observations_by_id[ref["id"]] == kind)
            expected_issue = target["id"]
        elif control == "missing_gap":
            expected_issue = candidate["limitations"][0]["id"]
        else:
            expected_issue = None
        if control == "missing_material":
            candidate["observations"].remove(target)
        elif control == "unsupported_id":
            target["id"] = "F99"
        elif control == "wrong_citation":
            target["source_ids"] = ["SRC-99"]
        elif control == "missing_gap":
            candidate["limitations"] = []
        # Controlled evaluation-only IDs challenge the Critic without relaxing the runtime gate.
        payload = request_body("critic", CONFIG, context, clean)
        user_part = payload["contents"][0]["parts"][0]
        body = json.loads(user_part["text"])
        body["candidate"] = candidate
        user_part["text"] = encode(body)
        independent = score_candidate(candidate, evidence, oracle)
        clean_by_oracle = (independent["unsupported"] == independent["material_omissions"] == 0
                           and independent["limitations_supported"] == independent["limitations_expected"]
                           == independent["limitations_selected"])
        if clean_by_oracle != (control == "clean"):
            raise ValueError(f"Independently scored Critic control has wrong label: {control}")
        verdict, response = await call(case_id, "critic", payload, context, control)
        localized = (expected_issue in {ref["id"] for ref in response["issues"]}
                     if expected_issue and verdict == "critic_flag" else None)
        controls.append({"case": case_id, "control": control, "expected": "accepted" if control == "clean" else "critic_flag",
                         "observed": verdict, "expected_issue": expected_issue,
                         "issue_localized": localized, "independent_score": independent})
    return {"mode": mode, "dataset_digest": digest(dataset), "model_target": MODEL,
            "network_calls": sum(item["network_calls"] for item in ledger), "case_results": outcomes, "critic_controls": controls, "ledger": ledger}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--mode", choices=("mock", "live"), default="mock")
    parser.add_argument("--approved-live", action="store_true", help="Use only after separate spending approval.")
    parser.add_argument("--plan-live", action="store_true", help="Print a capped proposed live plan without calling Gemini.")
    args = parser.parse_args()
    if args.plan_live:
        maximum = MAX_CALLS * DEFAULT_PRICING.reservation / 1_000_000
        print(f"Proposed only: {MODEL}, at most {MAX_CALLS} calls, USD 0.13 reservation budget, USD {maximum:.6f} maximum at default rates.")
        return
    output = (args.output or (ROOT / "results_rebuild_mock.json")).resolve()
    if output.name.startswith("results_live"):
        parser.error("Historical results cannot be used as an output target.")
    if args.mode == "live":
        if not args.approved_live or os.getenv("HARBOURLINE_AI_MODE") != "live":
            parser.error("Live evaluation requires explicit live mode and separate spending approval.")
        local = ROOT.parent / ".local"
        if args.output is None or not output.is_relative_to(local) or output.exists():
            parser.error("Choose a new ignored file under .local for approved live output.")
        from dotenv import dotenv_values
        key = os.getenv("GEMINI_API_KEY", dotenv_values(ROOT.parent / ".env").get("GEMINI_API_KEY") or "").strip()
        if not key:
            parser.error("A local Gemini API key is required.")
        try:
            live_preflight(json.loads((ROOT / "heldout_rebuild.json").read_text()))
        except ValueError as exc:
            parser.error(str(exc))
        output.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        ledger = output.with_suffix(output.suffix + ".ledger.jsonl")
        with os.fdopen(os.open(ledger, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as journal:
            capture = RecordingTransport()
            result = asyncio.run(run("live", Gemini(key, transport=capture), journal, capture))
        with os.fdopen(os.open(output, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            stream.write(json.dumps(result, indent=2) + "\n")
    else:
        result = asyncio.run(run())
        output.write_text(json.dumps(result, indent=2) + "\n")
    checks = result["case_results"]
    for key in ("matched", "checks", "values_matched", "citations_matched", "numeric_matched", "numeric_checks"):
        print(f"{key}: {sum(row['deterministic'][key] for row in checks)}")
    print("Analyst accepted:", sum(row["analyst"] == "accepted" for row in checks))
    print("Analyst plus Critic accepted:", sum(row["critic"] == "accepted" for row in checks))
    print("Critic controls correctly classified:", sum(row["expected"] == row["observed"] for row in result["critic_controls"]))
    print("Network calls:", result["network_calls"])


if __name__ == "__main__":
    main()
