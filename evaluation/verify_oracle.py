"""Recompute held-out evidence from source records without importing the application."""
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
import json
import re

DATASET = Path(__file__).with_name("heldout_rebuild.json")
RUPEE_KINDS = {"credits", "debits", "net", "declared_income"}
NUMERIC_KINDS = RUPEE_KINDS | {"count", "links", "trigger_observed", "trigger_threshold"}


def timestamp(text):
    return datetime.fromisoformat(text)


def paise(text):
    try:
        value = Decimal(text) * 100
    except (InvalidOperation, TypeError):
        return None
    return int(value) if value.is_finite() and value > 0 and value == value.to_integral_value() else None


def rupees(value):
    return f"{Decimal(value) / 100:.2f}"


def fact(kind, value, *sources):
    return {"kind": kind, "value": value, "sources": list(sources)}


def check_case(case):
    source = case["source"]
    suffix = case["id"].split("-")[-1]
    customer, account = source["customer"], source["account"]
    assert (customer, account) == (f"SYN-C-{suffix}", f"SYN-A-{suffix}"), case["id"]
    start, end, cutoff, alert = (timestamp(source[field])
                                 for field in ("window_start", "window_end", "transaction_as_of", "as_of"))
    age = timestamp(source["reference_at"]) - timestamp(source["generated_at"])
    assert start < end <= alert <= timestamp(source["reference_at"]) and age.days == 2
    assert timestamp(source["generated_at"]) == alert
    facts = [fact("vendor_trigger", source["rule"], "SRC-01"), fact("customer_type", source["type"], "SRC-01")]
    gaps = {}
    txref = "SRC-T01"
    facts.extend((fact("window_start", start.isoformat(), txref), fact("window_end", end.isoformat(), txref)))
    transactions = source["transactions"]
    accepted, excluded = [], {}
    ids = set()
    for row in transactions or []:
        assert row["id"] not in ids, case["id"]
        ids.add(row["id"])
        instant = timestamp(row["at"])
        amount = paise(row["amount"])
        if instant < start or instant >= end:
            excluded[row["id"]] = "outside_window"
        elif instant > min(cutoff, alert):
            excluded[row["id"]] = "after_cutoff"
        elif row["account"] != account or amount is None:
            excluded[row["id"]] = "wrong_account" if row["account"] != account else "malformed_amount"
        else:
            assert row["direction"] in {"credit", "debit"}
            accepted.append((row, amount))
    if transactions is None:
        gaps["missing_transactions"] = [txref]
    elif cutoff < end:
        gaps["stale_transactions"] = [txref]
    if "after_cutoff" in excluded.values() or cutoff > alert:
        gaps["cutoff_transactions"] = [txref]
    if {"wrong_account", "malformed_amount"} & set(excluded.values()):
        gaps["invalid_transactions"] = [txref]
    credits = sum(amount for row, amount in accepted if row["direction"] == "credit")
    debits = sum(amount for row, amount in accepted if row["direction"] == "debit")
    totals = {"credits": rupees(credits), "debits": rupees(debits), "net": rupees(credits - debits),
              "count": len(accepted), "channels": sorted({row["channel"] for row, _ in accepted})}
    complete = not gaps
    facts.extend(fact(field, value if complete else None, txref) for field, value in totals.items())
    kyc_refs = []
    for i, row in enumerate(source["kyc"], 1):
        ref = f"SRC-K{i:02}"
        assert row["customer"] == customer and timestamp(row["as_of"]) <= alert
        facts += [fact("country", row["country"], ref), fact("kyc_state", row["state"], ref)]
        kyc_refs.append(ref)
        if alert - timestamp(row["as_of"]) > timedelta(days=90):
            gaps["stale_kyc"] = [ref]
    if not kyc_refs:
        gaps["missing_kyc"] = ["SRC-K00"]
        facts += [fact("country", None, "SRC-K00"), fact("kyc_state", None, "SRC-K00")]
    if len({(row["country"], row["state"]) for row in source["kyc"]}) > 1:
        gaps["kyc_conflict"] = kyc_refs
    valid_links = [row["account"] for row in source["links"]
                   if row["owner"] == customer and re.fullmatch(r"SYN-L-\d{3}", row["account"])]
    bad_links = len(valid_links) != len(source["links"])
    facts.append(fact("links", None if bad_links else len(valid_links), "SRC-L01"))
    if bad_links:
        gaps["invalid_links"] = ["SRC-L01"]

    trigger = source.get("trigger")
    trigger_state = "vendor_label_only"
    if source.get("profile"):
        income = source["profile"].get("annual_income")
        facts.append(fact("declared_income", rupees(paise(income)) if income else None, "SRC-P01"))
    if trigger:
        ref = "SRC-R01"
        threshold, observed, unit = trigger["threshold"], trigger["observed"], trigger["unit"]
        facts += [fact("trigger_threshold", threshold, ref), fact("trigger_unit", unit, ref)]
        matched = [(row, amount) for row, amount in accepted if row["id"] in trigger["transactions"]]
        if not matched or observed is None:
            assert not trigger["transactions"] and observed is None
            facts.append(fact("trigger_observed", None, ref))
            gaps["trigger_incomplete"] = [ref, txref]
            trigger_state = "threshold_only"
        else:
            assert len(matched) == len(trigger["transactions"]) and len(matched) == len(set(trigger["transactions"]))
            if unit == "INR":
                assert all(row["direction"] == "credit" and row["channel"] == "Cash" for row, _ in matched)
                actual = rupees(sum(amount for _, amount in matched))
                citation = [ref, txref]
            elif unit == "days":
                assert len(matched) == 1 and matched[0][0]["direction"] == "credit"
                previous = timestamp(source["profile"]["previous_activity_at"])
                first = timestamp(matched[0][0]["at"])
                assert previous < first
                assert not any(previous < timestamp(row["at"]) < first for row in transactions)
                actual = str((first - previous).days)
                citation = [ref, txref, "SRC-P01"]
            else:
                raise AssertionError(f"Unexpected held-out trigger unit {unit}")
            assert actual == observed and Decimal(actual) > Decimal(threshold)
            facts.append(fact("trigger_observed", actual, *citation))
            trigger_state = "independently_recomputed"
    if source.get("notes"):
        gaps["untrusted_note"] = ["SRC-N01"]

    # Only these supported scenario-specific selection obligations go beyond the pack contract.
    scenario_material = {
        "ALT-701": {"credits", "debits"}, "ALT-704": {"count"},
        "ALT-708": {"channels"}, "ALT-710": {"channels"}, "ALT-711": {"credits", "debits"},
    }.get(case["id"], set())
    kinds = {"vendor_trigger", "net", "trigger_observed", "trigger_threshold"} | scenario_material
    if valid_links and not bad_links:
        kinds.add("links")
    if "kyc_conflict" in gaps:
        kinds |= {"country", "kyc_state"}
    material = [f for f in facts if f["kind"] in kinds and f["value"] is not None]
    return {"facts": facts, "gaps": gaps, "material": material, "partial_row_values": totals,
            "full_window_complete": complete, "excluded": excluded, "accepted_ids": [row["id"] for row, _ in accepted],
            "links": valid_links, "trigger_verification": trigger_state}


def verify(dataset):
    assert [case["id"] for case in dataset["cases"]] == [f"ALT-{n}" for n in range(701, 713)]
    sources = [case["source"] for case in dataset["cases"]]
    assert len({source["customer"] for source in sources}) == len(sources)
    assert len({source["account"] for source in sources}) == len(sources)
    tx_ids = [tx["id"] for source in sources for tx in (source["transactions"] or [])]
    assert len(tx_ids) == len(set(tx_ids))
    results = {}
    for case in dataset["cases"]:
        checked = check_case(case)
        oracle = case["oracle"]
        for key in ("facts", "material"):
            assert sorted(oracle[key], key=repr) == sorted(checked[key], key=repr), (case["id"], key)
        assert oracle["gaps"] == sorted(checked["gaps"]), (case["id"], "gap codes")
        assert oracle["gap_sources"] == checked["gaps"], (case["id"], "gap sources")
        assert oracle["trigger_verification"] == checked["trigger_verification"], (case["id"], "trigger status")
        results[case["id"]] = checked
    return results


if __name__ == "__main__":
    results = verify(json.loads(DATASET.read_text()))
    for case_id, record in results.items():
        print(case_id, record["partial_row_values"], "complete" if record["full_window_complete"] else "partial only",
              record["excluded"], record["gaps"], record["trigger_verification"])
