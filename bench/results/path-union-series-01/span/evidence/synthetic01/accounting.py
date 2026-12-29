"""Independent admission checks for union probes. Array counts exclude cursor and result charges."""

import re
from suite import require

import membership

ARMS = {
    "S": None, "U": None, "P": "packed", "C": "compact", "B": "single",
    "A": "adaptive", "L": "plain", "I": "bits", "T": "span",
}
CORE = "arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows".split()
EXTRA = "id_capacity rank_bytes stack_capacity domain_complete".split()
SUFFIX = {
    "packed": [], "compact": [], "single": EXTRA, "adaptive": EXTRA,
    "plain": membership.RAW, "bits": membership.RAW, "span": membership.SPAN,
}
TRACE = {
    mode: re.compile(
        rf"DIAGONAL342 mode={mode} status=(accepted|declined)"
        + "".join(rf" {k}=(0|[1-9][0-9]*)" for k in CORE + suffix)
    )
    for mode, suffix in SUFFIX.items()
}


def id_bytes(event):
    return event.get("id_bytes", 8 * event.get("id_capacity", event["candidates"]))


def search(event):
    """Accepted-search payload including peak pair overlap. See interpretation for partial attempts."""
    if not event or event["status"] != "accepted":
        return None
    n = event["candidates"]
    ids = id_bytes(event)
    return dict(
        candidate_id_bytes=ids,
        scc_bytes=event["scc_bytes"],
        search_array_bytes=ids + event["scc_bytes"],
        id_growth_bound_bytes=(24 * n if "id_capacity" in event else None),
    )


def interpretation(event):
    """Separate a proven reservation from a request, even on a declined search."""
    if not event:
        return None
    if "domain_complete" not in event:
        domain = "exact" if event["status"] == "accepted" or event["candidates"] else "unknown"
        return dict(candidates=domain, scc_bytes="requested")
    return dict(
        candidates="exact" if event["domain_complete"] else "lower_bound",
        scc_bytes="peak_charge",
        search_reservation_bytes=(
            id_bytes(event) + event["scc_bytes"] if event["scc_bytes"] else None
        ),
    )


def two_pass(event):
    n = event["candidates"]
    require("rank_bytes" not in event, "extra fields on two-pass")
    require(event["scc_bytes"] == (28 if event["mode"] == "packed" else 20) * n, "scc payload")
    if n:
        require(event["count_seeks"] > 0, "missing census")
        if event["status"] == "accepted":
            require(event["count_seeks"] == event["fill_seeks"], "second pass")
    else:
        require(event["fill_seeks"] == 0, "spurious second pass")


def one_pass(event, memory_mib):
    require("rank_bytes" in event and not event["count_seeks"], "missing suffix or extra pass")
    n = event["candidates"]
    ids, r, k, complete = (event[name] for name in EXTRA)
    require(complete in (0, 1), "invalid domain completion flag")
    if not complete:
        require(event["status"] == "declined" and ids <= n and not r, "incomplete domain")
    yes = event["status"] == "accepted"
    single = event["mode"] == "single"
    width = 4 if single or n >= 65536 else 2
    require(ids <= 2 * n and (not n or event["fill_seeks"] > 0), "one-pass collection")
    require(8 * ids <= memory_mib << 20, "retained IDs exceed budget")
    if not r:
        require(
            not (yes and n) and k == event["scc_bytes"] == event["edge_seeks"] == event["order_seeks"] == 0,
            "before-search counters",
        )
        return
    require(n > 0 and r == width and k <= n, "rank width or stack capacity")
    require(
        ids == n or (not single and width == 2 and n < ids and 4 * ids <= 7 * n), "retained ID capacity"
    )
    require(event["scc_bytes"] == r * (3 * n + 4 * k), "stack overlap or mark bytes")
    # A charged overlap survives in the counters even if realloc then fails.
    require(8 * ids + event["scc_bytes"] <= memory_mib << 20, "array payload exceeds budget")
    if single:
        require(k == n, "single requires full packed search")
    if yes:
        require(k > 0, "no active stack")
        # Exact fit and full stacks are required on these tiny ample-budget controls.
        if memory_mib >= 64:
            require(k == ids == n, "unexpected slack with ample memory")
    if event["edge_seeks"]:
        require(k > 0, "no stack at first edge")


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
    match = TRACE[mode].fullmatch(lines[0].decode("ascii"))
    require(match, "trace grammar or arm")
    event = dict(mode=mode, status=match[1])
    fields = CORE + SUFFIX[mode]
    event.update(zip(fields, map(int, match.groups()[1:]), strict=True))
    require(all(event[k] < (1 << 64) for k in fields), "counter overflow")
    n = event["candidates"]
    require(event["arms"] <= 8 and event["rows"] <= n, "trace bounds")
    if mode in {"adaptive", "single"}:
        one_pass(event, memory_mib)
    elif mode in {"plain", "bits", "span"}:
        membership.validate(event, case, memory_mib)
    else:
        two_pass(event)
    if not n:
        require(event["edge_seeks"] == event["order_seeks"] == 0, "probe without candidates")
    if event["status"] == "declined":
        require(policy == "pressure" and not event["rows"], "unexpected decline")
        stats = case["stats"]
        require(event["arms"] == stats["arms"] and n <= stats["candidates"], "partial census bounds")
        if "domain_complete" in event:
            if event["domain_complete"]:
                require(n == stats["candidates"], "partial count marked complete")
        else:
            require(n in (0, stats["candidates"]), "partial domain in completed census")
    else:
        if case["stats"]:
            require(all(event[k] == v for k, v in case["stats"].items()), "trace cardinality")
        if "depth" in case and mode == "adaptive":
            d = case["depth"]
            # A growth reaching d>4 needed old>=ceil(d/2), still charged
            # while the new pair of stacks was being admitted.
            needed = d + ((d + 1) // 2 if d > 4 else 0)
            require(
                event["stack_capacity"] == n or event["stack_capacity"] >= needed,
                "insufficient charged depth",
            )
        require(search(event)["search_array_bytes"] <= memory_mib << 20, "array payload exceeds budget")
    return event


def compare_markers(records):
    """Deterministic successful probes must match within the same API, case and graph."""
    observed = {}
    issues = []
    for row in records:
        e = row["event"]
        if not e or e["status"] != "accepted":
            continue
        counters = dict(
            arms=e["arms"],
            candidates=e["candidates"],
            rows=e["rows"],
            domain=e["fill_seeks"] if "domain_complete" in e else e["count_seeks"],
            order_seeks=e["order_seeks"],
        )
        key = "compact_edge_seeks" if e["mode"] in {"plain", "compact"} else "packed_edge_seeks"
        counters[key] = e["edge_seeks"]
        for key, value in counters.items():
            coord = row["api"], row["case"], key
            first, expected = observed.setdefault(coord, (row["arm"], value))
            if expected != value:
                issues.append(
                    dict(
                        api=row["api"],
                        case=row["case"],
                        field=key,
                        baseline=first,
                        compared=row["arm"],
                        expected=expected,
                        observed=value,
                    )
                )
    return issues
