"""Per-call admission, counter invariants and paired probe accounting on LP64."""

import re

import membership
from suite import require

import json
from pathlib import Path
from binding import PAIR, TRIAL

EXPECTED = json.loads(Path(__file__).with_name("predictions.json").read_bytes())
OBSERVED = ("edge_seeks", "fill_seeks", "order_seeks", "active_peak", "depth_peak")


ARMS = {"G": "sparse", TRIAL: "sparse", "U": None, "W": None}
CORE = "arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows".split()
FIELDS = CORE + membership.SPAN + membership.SPARSE
TRACE = re.compile(
    r"DIAGONAL342 mode=sparse status=(accepted|declined)"
    + "".join(rf" {k}=(0|[1-9][0-9]{{0,19}})" for k in FIELDS)
)
PROBES = ("count_seeks", "fill_seeks", "edge_seeks", "order_seeks")


def search(event):
    if not event or event["status"] != "accepted":
        return None
    ids = event["id_bytes"]
    return dict(
        candidate_id_bytes=ids, scc_bytes=event["scc_bytes"], search_array_bytes=ids + event["scc_bytes"]
    )


def interpretation(event, arm, q):
    if not event:
        return None
    charged = event["scc_bytes"]
    info = dict(
        candidates="exact" if event["domain_complete"] else "lower_bound",
        scc_bytes="peak_charge",
        search_reservation_bytes=event["id_bytes"] + charged if charged else None,
    )
    if charged:
        info.update(
            layout="paged_gabow",
            fixed_search_bytes=charged - event["stack_bytes"],
        )
        if q in EXPECTED and event["status"] == "accepted":
            pred = EXPECTED[q][arm]
            drift = {k: event[k] - pred[k] for k in OBSERVED}
            info.update(
                prediction=pred, observed_minus_predicted=drift, matches_model=not any(drift.values())
            )
    return info


def marker(job, case, stderr, memory_mib=64):
    """Each enabled arm has a closed, mode-specific grammar."""
    mode = ARMS[job["arm"]]
    lines = [line for line in stderr.splitlines() if b"DIAGONAL342" in line]
    policy = case["policy"] if mode and job["block"] == 0 else "off"
    if policy == "off":
        require(not lines, "unexpected trace")
        return None
    if not lines and policy == "observe":
        return None
    require(len(lines) == 1, "marker count")
    match = TRACE.fullmatch(lines[0].decode("ascii"))
    require(match, "trace grammar or arm")
    event = dict(mode=mode, status=match[1])
    fields = FIELDS
    event.update(zip(fields, map(int, match.groups()[1:]), strict=True))
    require(all(event[k] < (1 << 64) for k in fields), "counter overflow")
    n = event["candidates"]
    require(event["arms"] <= 8 and event["rows"] <= n, "trace bounds")
    membership.validate(event, case, memory_mib, job["arm"])
    if not n:
        require(event["edge_seeks"] == event["order_seeks"] == 0, "probe without candidates")
    if event["status"] == "declined":
        require(policy == "pressure" and not event["rows"], "unexpected decline")
        stats = case["stats"]
        require(event["arms"] == stats["arms"] and n <= stats["candidates"], "partial census bounds")
        if event["domain_complete"]:
            require(n == stats["candidates"], "partial count marked complete")
    else:
        if case["stats"]:
            require(all(event[k] == v for k, v in case["stats"].items()), "trace cardinality")
        require(event["edge_seeks"] >= n, "missing rank probe")
    return event


def accepted(records):
    groups = {}
    for row in records:
        e = row["event"]
        if e and e["status"] == "accepted":
            table = groups.setdefault((row["api"], row["case"]), {})
            require(row["arm"] not in table, "repeated preflight marker")
            table[row["arm"]] = e
    return groups


def compare_markers(records):
    """Both builds share the same column, domain enumeration and output operator."""
    issues = []
    for (api, case), table in accepted(records).items():
        if not ("G" in table and TRIAL in table):
            continue
        for field in (
            "arms",
            "candidates",
            "rows",
            "order_seeks",
            "id_bytes",
            "id_peak_bytes",
            "fresh_bytes",
            "output_bytes",
            "fill_seeks",
            "count_seeks",
        ):
            x, y = table["G"][field], table[TRIAL][field]
            if x != y:
                issues.append(dict(api=api, case=case, field=field, baseline=x, trial=y))
    return issues


def probes(e):
    values = {field: e.get(field, 0) for field in PROBES}
    return dict(**values, total=sum(values.values()))


def probe_deltas(records):
    rows = []
    matched = {(r["api"], r["case"], r["arm"]) for r in records if r.get("verdict") == "match"}
    for (api, case), table in accepted(records).items():
        if "G" not in table or TRIAL not in table:
            continue
        before, after = (probes(table[arm]) for arm in PAIR)
        delta = {field: value - before[field] for field, value in after.items()}
        delta.update(
            {
                field: table[TRIAL][field] - table["G"][field]
                for field in (
                    "scc_bytes",
                    "stack_bytes",
                    "component_peak_bytes",
                    "bucket_peak",
                    "active_peak",
                    "depth_peak",
                )
            }
        )
        rows.append(
            dict(
                api=api,
                case=case,
                baseline="G",
                compared=TRIAL,
                delta=delta,
                predicted_edge_delta=(
                    EXPECTED[case][TRIAL]["edge_seeks"] - EXPECTED[case]["G"]["edge_seeks"]
                    if case in EXPECTED
                    else None
                ),
                distinguishes=(
                    case in EXPECTED
                    and EXPECTED[case][TRIAL]["edge_seeks"] != EXPECTED[case]["G"]["edge_seeks"]
                ),
                signature_matches=(
                    case in EXPECTED
                    and all(
                        table[arm]["edge_seeks"] == EXPECTED[case][arm]["edge_seeks"] for arm in PAIR
                    )
                ),
                both_match=all((api, case, a) in matched for a in PAIR),
            )
        )
    return rows
