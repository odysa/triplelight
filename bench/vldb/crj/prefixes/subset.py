"""Audit untimed WDBench diagnostics against the applicable operator objective.

No graph calls. Exact costs come only from identical historical event bytes
on the registered graph. A digest attests to what the collector read. Supply
the private stream locally to verify the bytes again.
"""
import argparse
from collections import Counter
from fractions import Fraction
import hashlib
import json
from pathlib import Path

from ...wdbench.prepare import digest
from . import stages
from .capture import BUILDS, MANIFEST, POLICIES, REFERENCE, reference
from .report import check, fingerprint, natural, report

PANEL = Path(__file__).resolve().parents[2] / "wdbench/paired_cases/crj.json"
PIN = "2c8085b0604c0a6ba47d00ceac0c0c2a0b8236d5c5c2bbaf8df82a2cce440811"
PRODUCT_PANELS = {
    "anchors-forced": "74ac43d2bbb354898aaf2ae232ebea29c5ea4a4b0ef98e0df90458541a44df61",
    "bindings": "75e2e2af1139e9b0d5c2f5fb1067aed26b549af04b94ad96c7479eb91622bdc7",
}
HISTORY = {
    "original": "8db28cf070ca550984cce5d6cbd4d4a1b0d7616eff8bc7478697cb8017936ba5",
    "expanded": "700fb6ff0ca7775b7d5f890a86934faba9bcbf1c66756df519a71345d907822c",
}
COUNTS = ("rows", "sources", "targets", "pairs", "events", "edges", "rounds")
METERS = ("scheduler_ns", "probe_ns", "counts", "seeks", "events", "edges", "rounds")


def certified(policy):
    root = REFERENCE.parents[1] / "crj-prefixes"
    check(policy in POLICIES, "unpriced policy")
    report(root)  # Recheck exact cut histories, HDT outcomes and ordered demand identities.
    rows = {}
    for build in BUILDS:
        raw = (root / f"{build}.jsonl").read_bytes()
        check(digest(raw) == HISTORY[build], "changed historical prefix evidence")
        for old in map(json.loads, raw.splitlines()[1:]):
            if old["strategy"] == policy and not old["trace_omitted"]:
                rows[old["id"]] = old
    return rows


def unique(pairs):
    data = dict(pairs)
    check(len(data) == len(pairs), "duplicate ledger field")
    return data


def load(folder):
    summary = json.loads((folder / "summary.json").read_bytes(), object_pairs_hook=unique)
    names = ["receipt.json", "samples.jsonl", "coverage.json"]
    if (folder / "cgroups.jsonl").exists():
        names.append("cgroups.jsonl")
    data = {name: (folder / name).read_bytes() for name in names}
    check(summary["inputs_sha256"] == {name: digest(raw) for name, raw in data.items()}, "changed ledger")
    meta = json.loads(data["receipt.json"], object_pairs_hook=unique)
    name = meta["panel"]
    check(meta["format"] == "wdbench-subset-v1" and meta["suite"] == "subset"
          and meta["phase"] == "diagnostic" and list(meta["binaries"]) == ["ids"]
          and fingerprint(meta["binaries"]["ids"]), "expected IDs-only diagnostics")
    if name == "crj":
        check(meta["crj"] in POLICIES and meta["dispatch_log"] is True
              and meta["crj_tape"] == "private-events-v1", "expected paired or meeting tape")
    else:
        check(name in PRODUCT_PANELS and meta.get("physical", {}).get("product") == "anchors"
              and not any(k in meta for k in ("crj_tape", "crj", "dispatch_log")), "expected product-only panel")
    check(digest(REFERENCE.read_bytes()) == "8137214ea35e989659e3e8205b624ed244a4c79a59ebe356b948a3cf1a8b81da",
          "changed mapped reference")
    ref = reference()
    panel_bytes = PANEL.with_name(name + ".json").read_bytes()
    panel = json.loads(panel_bytes)
    check(meta["case_list_sha256"] == PRODUCT_PANELS.get(name, PIN) == digest(panel_bytes)
          and meta["full_manifest_sha256"] == panel["full_manifest_sha256"]
          and meta["query_sha256"] == panel["query_sha256"]
          and (name != "crj" or meta["query_sha256"] == ref["query_sha256"])
          and all(meta[k] == ref[k] for k in ("source_commit", "source_sha256", "mapping_sha256",
                                              "dataset", "graph_variant", "expected_triples"))
          and meta["source_hdt_sha256"] == ref["hdt_sha256"]
          and meta["manifest_sha256"] == MANIFEST, "different queries or snapshot")
    raw = data["samples.jsonl"]
    rows = [json.loads(line, object_pairs_hook=unique) for line in raw.splitlines()]
    check(raw.endswith(b"\n") and summary["all_attempted"] is True
          and [r["case"] for r in rows] == list(meta["query_sha256"]) == list(panel["query_sha256"]),
          "incomplete or reordered requests")
    check(all(natural(meta[k]) and meta[k] > 0 for k in ("max_rows", "max_bytes", "memory_mib", "cache_mib")),
          "invalid limits")
    controls = dict(meta.get("physical", {}))
    if "crj_disjoint" in meta:
        controls["disjoint"] = meta["crj_disjoint"]
    for row in rows:
        if row["status"] == "ok":
            check(natural(row["id_rows"]) and row["id_rows"] <= meta["max_rows"]
                  and natural(row["bytes"]) and 0 < row["bytes"] <= meta["max_bytes"], "typed result outside caps")
        trace = row["trace"]
        check(("physical" in trace) == bool(controls), "missing or unexpected physical observations")
        for event in trace.get("physical", ()):
            check(event["mode"] == controls.get(event["axis"], "off"), "unexpected physical stage")
    return meta, rows


def verify_bytes(stream, item):
    state = hashlib.sha256()
    remaining = item["bytes"]
    lines = 0
    while remaining:
        chunk = stream.read(min(1 << 20, remaining))
        check(chunk, "truncated private tape")
        lines += chunk.count(b"\n")
        remaining -= len(chunk)
        state.update(chunk)
    check(state.hexdigest() == item["sha256"] and lines == item["records"]
          and (not item["bytes"] or chunk.endswith(b"\n")), "private tape changed")


def classify(row, old):
    trace, item = row["trace"], row["crj_tape"]
    check(old["id"] == row["case"] and (row["status"] != "ok" or row["typed"] == old["typed"]), "HDT mismatch")
    observed = stages.observe(row)
    check(set(item) == {"offset", "bytes", "sha256", "records", "batches"}, "malformed tape receipt")
    active, expanded = [], []
    for dispatch, clocks in zip(trace["batches"], item["batches"], strict=True):
        fields = {"scheduler_ns", "probe_ns", "trace_omitted", "predicate_known"}
        if "trace_profile" in clocks or "trace_status" in clocks:
            fields.update(("trace_profile", "trace_status"))
            state = clocks.get("trace_status")
            expanded.append(state)
            check(clocks.get("trace_profile") == "expanded-v1"
                  and state in ("complete", "declined", "event_limit", "pair_limit", "omitted",
                                "incomplete", "write_error")
                  and (state == "declined") == (dispatch["reason"] != "eligible")
                  and clocks["trace_omitted"] is (state != "complete"), "invalid expanded trace status")
        check(set(clocks) == fields
              and dispatch["strategy"] == old["strategy"] and type(dispatch["eligible"]) is bool
              and type(dispatch["fallback"]) is bool and type(clocks["trace_omitted"]) is bool
              and type(clocks["predicate_known"]) is bool and type(dispatch["plus"]) is bool
              and type(dispatch["inverse"]) is bool, "dispatch mismatch")
        values = {**dispatch, **clocks}
        fallback = dispatch["reason"] in ("capacity", "policy", "staging", "producer")
        eligible = fallback or dispatch["reason"] in ("eligible", "observe_capacity")
        check(dispatch["fallback"] is fallback and dispatch["eligible"] is eligible
              and (eligible or dispatch["reason"] in ("fixed", "same", "unbound", "unsupported", "strip_only",
                                                      "empty", "invalid")), "inconsistent dispatch")
        check(all(natural(values[k]) for k in (*METERS, *COUNTS, "peak_bytes")), "bad counters")
        check(values["edges"] <= values["events"], "more neighbors than events")
        if values["eligible"]:
            active.append(values)
    if expanded:
        check(len(expanded) == len(item["batches"]) and item["records"] == expanded.count("complete"),
              "trace record count")
    result = dict(id=row["case"], status=row["status"], eligible=len(active),
                  stages=observed, ratio=None,
                  **{k: sum(b[k] for b in active) for k in METERS})
    result["list_ends"] = result["events"] - result["edges"]
    if stages.outside_prefix(observed):
        return dict(result, evidence="outside_prefix_model")
    if len(active) != 1:
        return dict(result, evidence="no_single_batch")
    batch, = active
    result.update({k: batch[k] for k in ("rows", "sources", "targets", "pairs", "peak_bytes")})
    if "trace_profile" in batch:
        result.update(trace_profile=batch["trace_profile"], trace_status=batch["trace_status"])
    if batch["fallback"] or batch["reason"] != "eligible":
        return dict(result, evidence="declined")
    if batch["trace_omitted"]:
        return dict(result, evidence="omitted")
    if item["records"] != 1 or not item["bytes"]:
        return dict(result, evidence="missing_or_multiple")
    if item["sha256"] != old["trace_sha256"]:
        return dict(result, evidence="different_transcript")
    # The pinned observer census has one direct p* site (234) and nine
    # direct p+ sites. Both predicates are present in this mapped graph.
    check(batch["plus"] is (row["case"] != "c2rpqs/234") and not batch["inverse"] and batch["predicate_known"],
          "matched tape and path flags disagree")
    check(all(batch[k] == old[k] for k in COUNTS), "matched tape and dispatch disagree")
    bound = old["bound"]
    opt, paid = bound["lower"], result["edges"] + result["list_ends"]
    check(bound["exact"] is True and opt == bound["upper"] and bound["strategy"] == batch["strategy"]
          and bound["work"] == paid == 2 * batch["rounds"] and opt <= paid <= 2 * opt,
          "different prefix objective or open cut")
    ratio = str(Fraction(paid, opt)) if opt else None
    check(ratio == bound["ratio"], "wrong paid work ratio")
    return dict(result, evidence="identical_transcript", demand_sha256=old["demand_sha256"],
                trace_sha256=item["sha256"], opt=opt, ratio=ratio,
                repeated_demands=batch["rows"] - batch["pairs"], positive_pairs=bound["positive"])


def costs(rows):
    events = sum(r["events"] for r in rows)
    optimum = sum(r["opt"] for r in rows)
    totals = ("rows", "pairs", "positive_pairs", "repeated_demands", "edges", "list_ends")
    return dict(requests=len(rows), events=events, opt=optimum if rows else None,
                ratio=str(Fraction(events, optimum)) if optimum else None,
                **{k: sum(r[k] for r in rows) for k in totals})


def audit(folder, tape=None):
    meta, rows = load(folder)
    common = dict(panel=meta["panel"], ids_sha256=meta["binaries"]["ids"], graph_manifest=MANIFEST,
                  limits={k: meta[k] for k in ("max_rows", "max_bytes", "memory_mib", "cache_mib")})
    if meta["panel"] in PRODUCT_PANELS:
        check(tape is None, "a product has no paired role/root transcript")
        result = [stages.unpriced(row) for row in rows]
        return dict(common, objective=None, ratio=None, stages=stages.summary(result),
                    evidence=Counter(r["evidence"] for r in result), requests=result)
    old = certified(meta["crj"])
    offset = 0
    result = []
    for row in rows:
        item = row["crj_tape"]
        check(all(natural(item[k]) for k in ("offset", "bytes", "records")) and item["offset"] == offset
              and fingerprint(item["sha256"]), "invalid transcript range")
        if not item["bytes"]:
            check(not item["records"] and item["sha256"] == digest(b""), "invalid empty tape")
        offset += item["bytes"]
        if tape is not None:
            verify_bytes(tape, item)
        result.append(classify(row, old[row["case"]]))
    check(tape is None or not tape.read(1), "unclaimed private bytes")
    matched = [r for r in result if "opt" in r]
    totals = costs(matched)
    return dict(common, strategy=meta["crj"], objective="role_root_prefix_events", stages=stages.summary(result),
                ratio=totals["ratio"] if len(matched) == len(result) else None,
                private_bytes_checked=tape is not None, evidence=Counter(r["evidence"] for r in result),
                all_eligible={k: sum(r[k] for r in result) for k in METERS},
                identical_batches=totals,
                identical_with_verified_answer=costs([r for r in matched if r["status"] == "ok"]),
                requests=result)


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--private", type=argparse.FileType("rb"), help="optional local events.trace")
    args = cli.parse_args()
    print(json.dumps(audit(args.folder, args.private), indent=2))
