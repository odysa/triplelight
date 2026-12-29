"""Per-call admission, counter invariants and paired probe accounting on LP64."""

import re

import membership
from suite import require

ARMS = {"S": None, "U": None, "I": "bits", "T": "span", "V": "survey", "K": "sparse"}
CORE = "arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows".split()
ROUTING = "survey_seeks singleton directed".split()
SUFFIX = {"bits": membership.RAW, "span": membership.SPAN,
          "survey": membership.SPAN + ROUTING, "sparse": membership.SPAN + membership.SPARSE}
TRACE = {
    mode: re.compile(
        rf"DIAGONAL342 mode={mode} status=(accepted|declined)"
        + "".join(rf" {k}=(0|[1-9][0-9]{{0,19}})" for k in CORE + suffix)
    )
    for mode, suffix in SUFFIX.items()
}
PROBES = ("count_seeks", "fill_seeks", "survey_seeks", "edge_seeks", "order_seeks")


def id_bytes(event):
    return event["id_bytes"] if "id_bytes" in event else 8 * event["id_capacity"]


def search(event):
    """Accepted-search payload including peak pair overlap. See interpretation for partial attempts."""
    if not event or event["status"] != "accepted":
        return None
    ids = id_bytes(event)
    return dict(
        candidate_id_bytes=ids,
        scc_bytes=event["scc_bytes"],
        search_array_bytes=ids + event["scc_bytes"],
        id_growth_bound_bytes=24 * event["candidates"] if "id_capacity" in event else None,
    )


def interpretation(event):
    if not event:
        return None
    charged = event["scc_bytes"]
    info = dict(candidates="exact" if event["domain_complete"] else "lower_bound",
                scc_bytes="peak_charge",
                search_reservation_bytes=id_bytes(event) + charged if charged else None)
    if event["mode"] == "sparse" and charged:
        cap = event["stack_bytes"] // 14
        info.update(stack_capacity=cap, at_slot_ceiling=cap == 65535,
                    active_slack=cap - event["active_peak"],
                    fixed_search_bytes=charged - event["stack_bytes"])
    return info


def routing(e):
    n = e["candidates"]
    survey, known, directed = (e[k] for k in ROUTING)
    require(e["arms"] == 2 or not (survey or known or directed), "not a binary union")
    # A domain hit already has at least one witnessed subject. At most
    # the other cursor can require an extra seek. Unknown is not absence.
    require(survey <= n and known <= n and directed <= e["edge_seeks"], "routing counter bound")
    require(known or not directed, "decision without a singleton")
    if e["status"] == "accepted":
        # Every admitted rank makes a first lookup. The residue option
        # retains at least a quarter of decisions. Short words are exact.
        floor = known if n <= 35 else (known + 3) // 4
        if known == n:
            # On a complete sign word the first 56 decisions always fit.
            # This is a count guarantee, not a guarantee of which ranks.
            floor = 56 * (n // 129) + min(n % 129, 56)
        require(directed >= floor, "lost guaranteed directions")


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
    membership.validate(event, case, memory_mib)
    if mode == "survey":
        routing(event)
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
    """Compare accepted stages independently of response correctness."""
    issues = []
    for (api, case), table in accepted(records).items():
        def compare(a, b, field, low=0, high=0):
            if a not in table or b not in table:
                return
            x, y = table[a][field], table[b][field]
            if not low <= y - x <= high:
                issues.append(dict(api=api, case=case, field=field, baseline=a, compared=b,
                                   expected=x, observed=y, delta_range=[low, high]))

        first = next(iter(table))
        spans = [arm for arm in "TVK" if arm in table]
        for arm in table:
            if arm != first:
                for field in ("arms", "candidates", "rows", "order_seeks"):
                    compare(first, arm, field)
        for arm in spans[1:]:
            for field in ("id_bytes", "id_peak_bytes", "output_bytes"):
                compare(spans[0], arm, field)
        plain = [arm for arm in "TIK" if arm in table]
        for arm in plain[1:]:
            compare(plain[0], arm, "fill_seeks")
            compare(plain[0], arm, "edge_seeks")
        # The survey can displace a later regular probe. Directed calls
        # can save at most one arm lookup each.
        if plain and "V" in table:
            compare(plain[0], "V", "fill_seeks", -table["V"]["survey_seeks"], 0)
            compare(plain[0], "V", "edge_seeks", -table["V"]["directed"], 0)
    return issues


def probes(e):
    values = {field: e.get(field, 0) for field in PROBES}
    return dict(**values, total=sum(values.values()))


def probe_deltas(records):
    """Keep the sign and every term of each counter difference, including regressions."""
    rows = []
    for (api, case), table in accepted(records).items():
        for ref, arm in (("I", "T"), ("T", "K"), ("V", "K"), ("T", "V")):
            if ref not in table or arm not in table:
                continue
            before, after = probes(table[ref]), probes(table[arm])
            delta = {field: value - before[field] for field, value in after.items()}
            rows.append(dict(api=api, case=case, baseline=ref, compared=arm, delta=delta))
    return rows
