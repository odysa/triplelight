"""Project private worker runs to checked per-arm counts, never timings or local paths."""
import argparse
import json
from pathlib import Path
import re

from ...wdbench.prepare import digest
from ..prefixes.capture import reference

POLICIES = tuple(prefix + model for model in ("paired", "meeting") for prefix in ("", "memo-", "union-"))
WEIGHTED = tuple(f"weighted{a}-{model}" for model in ("paired", "meeting") for a in (1, 4, 16))
BALANCED = ("balanced-paired", "balanced-meeting")
SHAPE = ("rows", "sources", "targets", "pairs")
CORE = ("events", "edges", "rounds")
SHARED = ("items", "edge_items", "reused", "reused_edges")
PROBES = ("seeks", "counts", "peak_bytes")


def _metrics(policy):
    if policy in BALANCED:
        return CORE + SHARED + ("alpha", "alpha_max", "dual", "funded")
    if policy in WEIGHTED:
        return CORE + SHARED + ("alpha", "dual", "funded")
    return CORE + SHARED if "-" in policy else CORE


def _signature(value):
    return isinstance(value, str) and re.fullmatch("[0-9a-f]{64}", value)


def _protocol(weighted, balanced):
    if weighted and balanced:
        raise ValueError("choose a single ledger format")
    if balanced:
        return 3, BALANCED, (0,)
    if weighted:
        return 2, WEIGHTED, (1, 4, 16)
    return 1, POLICIES, (None,)


def check_runs(ledger, version, modes, metrics):
    """Check coverage, public shape, typed HDT identity and physical counts."""
    ref = reference()["answers"]
    if (set(ledger) != {"version", "revision", "worker_sha256", "inputs", "runs"}
            or type(ledger["version"]) is not int or ledger["version"] != version
            or not re.fullmatch("[0-9a-f]{40}", ledger["revision"])
            or not _signature(ledger["worker_sha256"]) or set(ledger["inputs"]) != set(modes)
            or not all(map(_signature, ledger["inputs"].values()))):
        raise ValueError("invalid dispatch metadata")
    expected = {(ident, arm) for ident in ref for arm in modes}
    for row in ledger["runs"]:
        key, policy = row["id"], row["policy"]
        if (key, policy) not in expected:
            raise ValueError("unexpected or duplicate worker run")
        expected.remove((key, policy))
        fields = SHAPE + metrics(policy) + PROBES
        if (set(row) != {"id", "policy", "typed", *fields}
                or any(type(row[k]) is not int or row[k] < 0 for k in fields)
                or row["typed"] != ref[key] or type(row["typed"][0]) is not int):
            raise ValueError("invalid counters or independent typed answer mismatch")
        # These particular inputs have no free domain probes or maximal
        # predecessor IDs. This equality is an observation about this cohort.
        if row["counts"] or row["seeks"] != row.get("items", row["events"]):
            raise ValueError("unexpected probe counts on frozen cohort")
    if expected:
        raise ValueError("missing worker runs")


def validate(ledger, forecasts, weighted=False, balanced=False):
    """Verify the redacted public ledger against the independent model and HDT evidence."""
    version, modes, prices = _protocol(weighted, balanced)
    check_runs(ledger, version, modes, _metrics)
    index = {(r["id"], r["model"], r.get("alpha")): r for r in forecasts}
    keys = {(k, m, a) for k in reference()["answers"] for m in ("paired", "meeting") for a in prices}
    if len(index) != len(forecasts) or set(index) != keys:
        raise ValueError("incomplete forecast coverage")
    for row in ledger["runs"]:
        key, policy = row["id"], row["policy"]
        model = policy.split("-")[-1]
        if weighted and f"weighted{row['alpha']}-{model}" != policy:
            raise ValueError("worker price disagrees with policy")
        if balanced and row["alpha"] != 0:
            raise ValueError("unexpected nonzero dynamic price sentinel")
        forecast = index[key, model, row.get("alpha")]
        arm = forecast["union" if weighted or balanced or policy.startswith("union-") else "memo"]
        if (any(row[k] != forecast[k] for k in SHAPE)
                or any(row[k] != arm[k] for k in _metrics(policy) if k != "alpha")):
            raise ValueError("worker and posting replay disagree")


def project(binary, prefix, revision, version, modes, metrics):
    """Read private probe files into a fixed allowlist of public fields."""
    ledger = dict(version=version, revision=revision, worker_sha256=digest(binary.read_bytes()),
                  inputs={}, runs=[])
    for policy in modes:
        raw = prefix.with_name(f"{prefix.name}-{policy}.jsonl").read_bytes()
        ledger["inputs"][policy] = digest(raw)
        for attempt in map(json.loads, raw.splitlines()):
            if attempt["status"] != "ok" or attempt["id_rows"] != attempt["typed"][0]:
                raise ValueError("unsuccessful private answer")
            (batch,) = [b for b in attempt["batches"] if b["eligible"] is True]
            if (batch["strategy"] != policy or batch["fallback"] is not False
                    or batch["predicate_known"] is not True or batch["inverse"] is not False):
                raise ValueError("unexpected policy, orientation, or fallback")
            fields = SHAPE + metrics(policy) + PROBES
            ledger["runs"].append(dict(id=attempt["id"], policy=policy, typed=attempt["typed"],
                                       **{k: batch[k] for k in fields}))
    return ledger


def collect(forecasts, binary, prefix, revision, weighted=False, balanced=False):
    version, modes, _ = _protocol(weighted, balanced)
    ledger = project(binary, prefix, revision, version, modes, _metrics)
    validate(ledger, forecasts, weighted, balanced)
    return ledger


def add_modes(parser):
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--weighted", action="store_true")
    group.add_argument("--balanced", action="store_true")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("forecasts", type=Path)
    parser.add_argument("binary", type=Path)
    parser.add_argument("prefix", type=Path)
    parser.add_argument("--revision", required=True)
    add_modes(parser)
    args = parser.parse_args()
    forecasts = list(map(json.loads, args.forecasts.read_bytes().splitlines()))
    result = collect(forecasts, args.binary, args.prefix, args.revision, args.weighted, args.balanced)
    print(json.dumps(result, indent=2, sort_keys=True))


if __name__ == "__main__":
    main()
