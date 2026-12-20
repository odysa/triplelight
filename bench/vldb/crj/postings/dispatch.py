"""Project private worker runs to checked per-arm counts, never timings or local paths."""
import argparse
import json
from pathlib import Path
import re

from ...wdbench.prepare import digest
from ..prefixes.capture import reference

POLICIES = tuple(prefix + model for model in ("paired", "meeting") for prefix in ("", "memo-", "union-"))
WEIGHTED = tuple(f"weighted{a}-{model}" for model in ("paired", "meeting") for a in (1, 4, 16))
SHAPE = ("rows", "sources", "targets", "pairs")
CORE = ("events", "edges", "rounds")
SHARED = ("items", "edge_items", "reused", "reused_edges")
PROBES = ("seeks", "counts", "peak_bytes")


def _metrics(policy):
    if policy in WEIGHTED:
        return CORE + SHARED + ("alpha", "dual", "funded")
    return CORE + SHARED if "-" in policy else CORE


def _signature(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def validate(ledger, forecasts, weighted=False):
    """Verify the redacted public ledger against the independent model and HDT evidence."""
    ref = reference()["answers"]
    modes = WEIGHTED if weighted else POLICIES
    if (set(ledger) != {"version", "revision", "worker_sha256", "inputs", "runs"}
            or type(ledger["version"]) is not int or ledger["version"] != (2 if weighted else 1)
            or not re.fullmatch("[0-9a-f]{40}", ledger["revision"])
            or not _signature(ledger["worker_sha256"]) or set(ledger["inputs"]) != set(modes)
            or not all(map(_signature, ledger["inputs"].values()))):
        raise ValueError("invalid dispatch metadata")
    index = {(r["id"], r["model"], r.get("alpha")): r for r in forecasts}
    expected = {(ident, arm) for ident in ref for arm in modes}
    prices = (1, 4, 16) if weighted else (None,)
    keys = {(k, m, a) for k in ref for m in ("paired", "meeting") for a in prices}
    if len(index) != len(forecasts) or set(index) != keys:
        raise ValueError("incomplete forecast coverage")
    for row in ledger["runs"]:
        key, policy = row["id"], row["policy"]
        if (key, policy) not in expected:
            raise ValueError("unexpected or duplicate worker run")
        expected.remove((key, policy))
        fields = SHAPE + _metrics(policy) + PROBES
        if (set(row) != {"id", "policy", "typed", *fields}
                or any(type(row[k]) is not int or row[k] < 0 for k in fields)
                or row["typed"] != ref[key] or type(row["typed"][0]) is not int):
            raise ValueError("invalid counters or independent typed answer mismatch")
        model = policy.split("-")[-1]
        if weighted and f"weighted{row['alpha']}-{model}" != policy:
            raise ValueError("worker price disagrees with policy")
        forecast = index[key, model, row.get("alpha")]
        arm = forecast["union" if weighted or policy.startswith("union-") else "memo"]
        if (any(row[k] != forecast[k] for k in SHAPE)
                or any(row[k] != arm[k] for k in _metrics(policy) if k != "alpha")):
            raise ValueError("worker and posting replay disagree")
        # These particular inputs have no free domain probes or maximal
        # predecessor IDs. This equality is an observation about this cohort.
        if row["counts"] or row["seeks"] != row.get("items", row["events"]):
            raise ValueError("unexpected probe counts on frozen cohort")
    if expected:
        raise ValueError("missing worker runs")


def collect(forecasts, binary, prefix, revision, weighted=False):
    ledger = dict(version=2 if weighted else 1, revision=revision, worker_sha256=digest(binary.read_bytes()),
                  inputs={}, runs=[])
    for policy in (WEIGHTED if weighted else POLICIES):
        raw = prefix.with_name(f"{prefix.name}-{policy}.jsonl").read_bytes()
        ledger["inputs"][policy] = digest(raw)
        for attempt in map(json.loads, raw.splitlines()):
            if attempt["status"] != "ok" or attempt["id_rows"] != attempt["typed"][0]:
                raise ValueError("unsuccessful private answer")
            (batch,) = [b for b in attempt["batches"] if b["eligible"] is True]
            if (batch["strategy"] != policy or batch["fallback"] is not False
                    or batch["predicate_known"] is not True or batch["inverse"] is not False):
                raise ValueError("unexpected policy, orientation, or fallback")
            fields = SHAPE + _metrics(policy) + PROBES
            ledger["runs"].append(dict(id=attempt["id"], policy=policy, typed=attempt["typed"],
                                       **{k: batch[k] for k in fields}))
    validate(ledger, forecasts, weighted)
    return ledger


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("forecasts", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("--revision", required=True)
    parser.add_argument("--weighted", action="store_true")
    args = parser.parse_args()
    forecasts = list(map(json.loads, args.forecasts.read_bytes().splitlines()))
    result = collect(forecasts, args.binary, args.prefix, args.revision, args.weighted)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
