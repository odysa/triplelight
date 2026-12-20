#!/usr/bin/env python3
"""Compare eight same-worker residual search and shared posting policies on ten WDBench bags."""
import posting_crossover as prior
import posting_crossover_evidence as source
from corpus_deferred import ORDER, RESULTS, digest, encoded, fields, require, same, uint
from posting_envelope import envelope, interval
from posting_receipts import checked_runs, cli, read


REVISION = "b09ac5f90380ad13d1e87045fc55317ba410835f"
WORKERS = {"relay1": "f68dac41313af513914689b91aa9dcc5f9ea868c4c5123d02995ccc149655524"}
PRIOR_SHA = "d64f31d2bbf2daef3d301755eee736981727b7965a4fe3b8de4e7747b907b610"
MEETING = ("meeting", "closure-meeting", "relay-meeting")
PAIRED = ("paired", "closure-paired", "relay-paired")
SEALS = ("seal-meeting", "arena-seal-meeting")
GROUPS = {"relay1": MEETING + PAIRED + SEALS}
REPEATED = {"meeting": "union1", "paired": "union1", "seal-meeting": "seal1", "arena-seal-meeting": "arena1"}
SETTINGS = dict(protocol="crj-relay-v1", prior_sha256=PRIOR_SHA, **{
    k: source.SETTINGS[k] for k in ("manifest_sha256", "hdt_answers_sha256", "rayon_num_threads", "limits")
})
STAGING = ("input_bytes", "scratch_bytes")


def metrics(arm):
    if arm.startswith(("closure-", "relay-")):
        return source.metrics(arm.split("-")[-1]) + ("sealed", "relayed")
    return source.metrics(arm)


def redact(arm, attempts, log):
    names = metrics(arm)
    return source.redact(arm, attempts, log, counters=names + STAGING, fixed_counters=names)


def capture(args):
    return source.capture(args, settings=SETTINGS, groups=GROUPS, project_run=redact)


def staged(arm, key, row, baseline):
    names = metrics(arm)
    fields(row, (*names, *STAGING, "id", "policy", "typed"))
    require(row["id"] == key and row["policy"] == arm and same(row["typed"], baseline["typed"]),
            "HDT answer or slot")
    require(all(uint(row[k]) for k in names + STAGING)
            and all(row[k] == baseline[k] for k in source.dispatch.SHAPE), "counter or demand drift")
    require(row["input_bytes"] > 0 and row["scratch_bytes"] > 0
            and row["input_bytes"] + row["scratch_bytes"] == row["peak_bytes"], "staging accounting")
    require(row["counts"] == 0 and row["edges"] <= row["events"] and row["seeks"] == 2 * row["rounds"],
            "seek or round accounting")
    require(row.get("sealed", 0) + row.get("relayed", 0) <= row["pairs"]
            and (arm.startswith("relay-") or not row.get("relayed")), "invalid residual decision")
    if arm in SEALS:
        require(row["items"] == row["seeks"] and row["items"] + row["reused"] == row["events"]
                and row["edge_items"] + row["reused_edges"] == row["edges"]
                and row["edge_items"] <= row["items"] and row["reused_edges"] <= row["reused"],
                "shared posting accounting")
    else:
        require(row["seeks"] == row["events"], "unshared event accounting")
    return {k: v for k, v in row.items() if k not in STAGING}


def check(receipt):
    runs = checked_runs(receipt, SETTINGS, GROUPS, WORKERS)["relay1"]
    frozen = prior.check(read(RESULTS / "crj-posting-crossover/ledger.json.gz", PRIOR_SHA))
    for arm, run in runs.items():
        for i, (key, row) in enumerate(zip(ORDER, run["rows"], strict=True)):
            baseline = frozen["union1"][arm.split("-")[-1]]["rows"][i]
            active = staged(arm, key, row, baseline)
            require(row["input_bytes"] == runs["meeting"]["rows"][i]["input_bytes"], "different input charges")
            if arm in REPEATED:
                old = frozen[REPEATED[arm]][arm]["rows"][i]
                require(same(active, old) if receipt["original"] else same(prior.counts(active), prior.counts(old)),
                        "repeat counter drift")
    return runs


def by_charge(runs, table, totals):
    """Admissibility of fixed observed traces, with a common cap on each query."""
    charges = {a: [r["peak_bytes"] for r in runs[a]["rows"]] for a in totals}
    first = min(map(max, charges.values()))
    thresholds = sorted({n for values in charges.values() for n in values if n >= first})
    segments = []
    for limit in thresholds:
        feasible = {a: totals[a] for a, values in charges.items() if max(values) <= limit}
        # A rival can still beat a fixed choice locally when it exceeds the cap elsewhere.
        rivals = {key: {a: v for a, v in q.items() if charges[a][i] <= limit}
                  for i, (key, q) in enumerate(table.items())}
        segments.append(dict(min_bytes=limit, fixed=list(feasible),
                             best_total={a: interval(a, {"total": feasible}) for a in feasible},
                             best_even_against_local_choices={a: interval(a, rivals) for a in feasible}))
    return segments


def pricing(runs, alternatives):
    table = {}
    for i, key in enumerate(ORDER):
        choices = {a: runs[a]["rows"][i] for a in alternatives}
        table[key] = {a: [r["events"], r["seeks"]] for a, r in choices.items()}
    result = envelope(table)
    result["events_seeks"] = result.pop("events_items")
    result["charged_limit"] = by_charge(runs, table, result["totals"])
    if alternatives == MEETING + SEALS:
        sensitivity = {}
        for key, omitted in table.items():
            remaining = {a: [e - omitted[a][0], s - omitted[a][1]] for a, (e, s) in result["totals"].items()}
            sensitivity[key] = dict(totals=remaining, best_total={
                a: interval(a, {"remaining": remaining}) for a in alternatives
            })
        result["omit_one"] = sensitivity
    return result


def contrast(runs, before, after):
    rows = zip(runs[before]["rows"], runs[after]["rows"], strict=True)
    metrics = ("events", "edges", "seeks", "peak_bytes")
    diff = {a["id"]: {k: b[k] - a[k] for k in metrics} for a, b in rows}
    return dict(change=diff, increased={k: [key for key, d in diff.items() if d[k] > 0] for k in metrics},
                tied={k: [key for key, d in diff.items() if not d[k]] for k in metrics})


def report(receipt):
    runs = check(receipt)
    totals = {}
    for arm, run in runs.items():
        rows = run["rows"]
        work = {k: sum(r[k] for r in rows) for k in metrics(arm) if k != "peak_bytes"}
        totals[arm] = dict(checked=len(rows), result_rows=sum(r["typed"][0] for r in rows),
                           peaks={k: max(r[k] for r in rows) for k in ("peak_bytes", *STAGING)}, work=work)
    pairs = [(a, b) for sequence in (MEETING, PAIRED) for a, b in zip(sequence, sequence[1:])]
    pairs += [("relay-meeting", "seal-meeting"), ("seal-meeting", "arena-seal-meeting")]
    return dict(format=SETTINGS["protocol"], receipt_sha256=digest(encoded(receipt)),
                revision=REVISION if receipt["original"] else None, totals=totals,
                effects={f"{a}/{b}": contrast(runs, a, b) for a, b in pairs},
                pricing={"paired": pricing(runs, PAIRED), "meeting": pricing(runs, MEETING + SEALS)})


if __name__ == "__main__":
    cli(__doc__, capture, report)
