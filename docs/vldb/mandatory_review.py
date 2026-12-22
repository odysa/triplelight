"""Check the bounded existence experiment against typed bags and preserve every assignment."""

import argparse
from collections import Counter
import json
from pathlib import Path

from . import diagonal_score as history, mandatory_panel as trial
from audit_pack import sha, uint
from factor_compressed_receipts import read
from factor_compressed_verified import distribution
from factor_diagnostic import encoded, write
from factor_scope import digest, require
from run import check_body, unique_object

EVENT = "strategy=mandatory-existence"
VERDICT = "strategy=disjoint-mandatory"
MODES = ("off", "mandatory", "minimal")


def observation(tokens):
    require(len(tokens) == 11 and tokens[:4] == ["plan_trace", EVENT, "patterns=0", "in=1"])
    pairs = [x.split("=", 1) for x in tokens[4:]]
    require(all(len(p) == 2 for p in pairs))
    fields = dict(pairs)
    require(len(fields) == len(pairs))
    require(fields.keys() == {"out", "us", "mandatory_outcome", "mandatory_seeks", "mandatory_pivots",
                              "mandatory_linked", "mandatory_trials"})
    outcome = fields.pop("mandatory_outcome")
    require(outcome in ("Empty", "Witness", "Cutoff") and all(v.isdecimal() for v in fields.values()))
    require(fields["out"] == ("0" if outcome == "Empty" else "1"))
    seeks, pivots, linked, trials = (int(fields[f"mandatory_{k}"]) for k in ("seeks", "pivots", "linked", "trials"))
    require(pivots in (1, 2) and linked in (0, 1) and linked < pivots)
    require(1 <= seeks <= 4096 and (outcome != "Cutoff" or seeks == 4096))
    require(trials <= seeks and (linked or trials == 0))
    require(not linked or outcome != "Witness" or trials > 0)
    return outcome, seeks, linked, trials


def trace(path, mode):
    """An empty nested BGP is a local event. It never labels the entire SELECT empty."""
    events = Counter()
    routes = []
    require(mode in MODES)
    with path.open("rb") as file:
        for line in file:
            if not line.startswith(b"plan_trace strategy="):
                continue
            tokens = line.split(b" | ", 1)[0].decode().split()
            if tokens[1] == EVENT:
                require(mode == "mandatory")
                outcome, seeks, linked, trials = observation(tokens)
                routes.append(outcome)
                events.update(checks=1, seeks=seeks, linked=linked, trials=trials)
                events[outcome] += 1
                events[f"seeks_{outcome}"] += seeks
            elif tokens[1] == VERDICT:
                require(mode == "mandatory" and "out=0" in tokens)
                events["confirmed_empty"] += 1
                require(events["confirmed_empty"] <= events["Empty"])
            elif tokens[1] == "strategy=disjoint-minimal":
                require(mode == "minimal" and "out=0" in tokens)
                events["confirmed_minimal"] += 1
            elif tokens[1].startswith("strategy=disjoint-"):
                raise ValueError("unexpected disjoint control")
            else:
                require(not any(t.startswith("mandatory_") for t in tokens))
            for entry in tokens:
                if entry.startswith("support_seeks="):
                    value = entry.removeprefix("support_seeks=")
                    require(mode == "minimal" and value.isdecimal() and int(value) <= 32)
                    events["minimal_seeks"] += int(value)
                    events["minimal_checks"] += 1
    if mode == "off":
        return "off", {}
    if mode == "minimal":
        require(events["confirmed_minimal"] <= events["minimal_checks"])
        return ("minimal" if events else "unreported"), events
    return (routes[0] if len(routes) == 1 else "multiple" if routes else "unreported"), events


def identity(job, packet):
    """Only valid, fully delivered SELECTs enter the typed comparison."""
    reply = packet["reply"]
    n = reply.get("id_rows")
    if reply["status"] != "ok":
        return "unavailable", None
    if not uint(n):
        return "invalid_answer", None
    try:
        body = bytes.fromhex(packet["body"])
        result = check_body(body, job.variables, trial.LIMITS["max_rows"], n)
        if result["status"] != "ok":
            return result["status"], None
        required = set(job.required)
        rows = json.loads(body, object_pairs_hook=unique_object)["results"]["bindings"]
        if any(not required <= r.keys() for r in rows):
            return "missing_required", None
    except (TypeError, ValueError, KeyError, UnicodeError, RecursionError):
        return "invalid_answer", None
    return "valid", result["typed"]


def compare(job, packet, exact=None):
    """Accept an external zero as a complete bag only after checking the original projection."""
    reply = packet["reply"]
    expected = job.expected
    if exact is not None:
        require(type(exact) is int and exact >= job.lower and (expected is None or expected[0] == exact))
        if exact == 0:
            expected = history.empty_signature(job.variables)
    elif expected is not None:
        exact = expected[0]
    status = reply["status"]
    if status not in ("ok", "oversized_bytes", "oversized_rows"):
        return "unavailable", None
    n = reply.get("id_rows")
    if not uint(n) or n < job.lower or (exact is not None and n != exact):
        return "different_rows", None
    if status == "oversized_rows" and n <= trial.LIMITS["max_rows"]:
        return "unexpected_cutoff", None
    if status != "ok":
        return ("count_only" if exact is not None else "unverified_size"), None
    state, signature = identity(job, packet)
    if state != "valid":
        return state, None
    if expected is None:
        return ("count_only" if exact is not None else "unverified_bag"), signature
    return ("typed" if signature == expected else "different_bag"), signature


def score(folder, packet, job, mode, exact=None):
    row = history.observed_attempt(folder, packet, job, mode, inspect=trace)
    if row["status"] == "ok" and row["shutdown"] == "complete" and mode == "mandatory":
        work = row["logical"]
        require(work.get("Empty", 0) == work.get("confirmed_empty", 0))
    agreement, signature = compare(job, packet, exact)
    if row["shutdown"] != "complete" and agreement in ("typed", "count_only"):
        agreement = "shutdown_failure"
    row.update(agreement=agreement, signature=signature)
    return row


def replay(folder, jobs, plan, lengths):
    require(read(folder / "schedule.json") == plan)
    meta = read(folder / "complete.json")
    worker = meta["worker"]
    require(worker["revision"] == trial.WORKER and sha(worker["sha256"]))
    require(meta["source"] == dict(triples=trial.TRIPLES, manifest=trial.STORE))
    records = {}
    for i, (_, mode, item) in enumerate(trial.order(jobs, tuple(plan["controls"]))):
        packet = read(folder / f"{i:03}.json")
        records[mode, item.key] = score(folder / f"{i:03}", packet, item, mode, lengths.get(item.key))
    require(len(records) == plan["attempts"])
    return worker, records


def contrast(pairs):
    transitions, replies, comparison, pairs_ok = Counter(), Counter(), Counter(), 0
    metrics = {k: [] for k in ("peak_reserved_bytes", "materialized_rows", "flat_rows")}
    for a, b in pairs:
        transitions[a["status"] + " to " + b["status"]] += 1
        replies[a["agreement"] + " to " + b["agreement"]] += 1
        if all(r.get("signature") is not None for r in (a, b)):
            comparison["same" if a["signature"] == b["signature"] else "different"] += 1
        else:
            comparison["unavailable"] += 1
        if a["agreement"] == b["agreement"] == "typed" and a.get("memory") and b.get("memory"):
            pairs_ok += 1
            for key in metrics:
                metrics[key].append(b["memory"][key] - a["memory"][key])
    changes = {
        k: dict(less=sum(x < 0 for x in v), more=sum(x > 0 for x in v),
                tied=v.count(0), net=sum(v), **distribution(v)) for k, v in metrics.items()
    }
    return dict(status=transitions, agreement=replies, typed_comparison=comparison,
                verified_pairs=pairs_ok, verified_ledger_changes=changes)


def panel(records, keys, modes):
    rows = {mode: [records[mode, key] for key in keys] for mode in modes}
    paired = {tag: contrast(zip(rows["off"], rows[tag], strict=True)) for tag in modes if tag != "off"}
    return dict(assigned=len(keys), modes={k: history.panel(v) for k, v in rows.items()}, paired=paired)


def all_panels(jobs, records, modes):
    batches = {"all": [j.key for j in jobs]}
    for job in jobs:
        batches.setdefault(job.cohort, []).append(job.key)
        category = "control" if job.cohort.endswith("_control") else "refused"
        batches.setdefault(category, []).append(job.key)
        batches.setdefault(category + "_" + job.shape, []).append(job.key)
    return {tag: panel(records, keys, modes) for tag, keys in batches.items()}


def summarize(checkout, folder, lengths=None):
    jobs = trial.inputs(checkout)
    frozen = trial.register(jobs)
    if lengths is None:
        lengths = {}
    require(lengths.keys() <= {j.key for j in jobs if j.expected is None})
    worker, records = replay(folder / "primary", jobs, frozen["primary"], lengths)
    policy = read(folder / "policy.json")
    require(policy["primary"] == Counter(r["status"] for r in records.values()))
    blocked = policy["supplement_blocked"]
    require(blocked in (None, "incomplete", "window", "space"))
    require((blocked == "incomplete") == bool({"window", "space"} & policy["primary"].keys()))
    primary = all_panels(jobs, records, trial.CONTROLS["primary"])
    supplement = dict(blocked=blocked, assigned=len(jobs))
    if blocked is None:
        same, extra = replay(folder / "supplement", jobs, frozen["supplement"], lengths)
        require(worker == same and records.keys().isdisjoint(extra))
        records.update(extra)
        supplement["comparison"] = all_panels(jobs, records, ("off", "minimal"))
    else:
        require(not (folder / "supplement").exists())
    files = [(str(p.relative_to(folder)), digest(p.read_bytes())) for p in sorted(folder.rglob("*")) if p.is_file()]
    return dict(schedule=digest(encoded(frozen)), worker=worker, archive=digest(encoded(files)),
                native=digest(encoded(list(records.values()))), extra_references=len(lengths),
                reference=digest(encoded(sorted(lengths.items()))), primary=primary, supplement=supplement)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("checkout", "private", "output"):
        parser.add_argument(name, type=Path)
    args = parser.parse_args()
    write(args.output, summarize(args.checkout, args.private))
