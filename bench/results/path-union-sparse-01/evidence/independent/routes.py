"""Independent marker checks. Separate a private decline from a failed API request."""

import re
from truth import need, wire
from sparse import MAX_SLOTS, SLOT, WIDTH, capacity, fixed, hierarchy, sufficient

MODES = dict(S=None,U=None,I="bits",T="span",V="survey",K="sparse")
CORE = "arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows".split()
ROUTED = "survey_seeks singleton directed".split()
MEMBERS = "id_capacity fresh_bytes stack_bytes domain_complete".split()
SPAN = "id_bytes id_peak_bytes fresh_bytes stack_bytes output_bytes component_peak_bytes domain_complete".split()
SPARSE = "active_peak depth_peak bucket_peak stack_full".split()
SUFFIX = dict(bits=MEMBERS, span=SPAN, survey=SPAN+ROUTED, sparse=SPAN+SPARSE)


def event_from_log(log, reported):
    lines = [line for line in log.splitlines() if b"DIAGONAL342" in line]
    if not lines:
        need(reported is None, "unbacked marker")
        return None
    need(len(lines) == 1, "marker count")
    marker, *tokens = lines[0].decode("ascii").split(" ")
    need(marker == "DIAGONAL342", "marker header")
    event = {}
    for part in tokens:
        key, text = part.split("=")
        need(key not in event, "duplicate trace field")
        if key not in ("mode", "status"):
            need(re.fullmatch("0|[1-9][0-9]{0,19}", text), "invalid trace count")
            text = int(text)
        event[key] = text
    mode = event.get("mode")
    need(mode in SUFFIX and list(event) == ["mode", "status"] + CORE + SUFFIX[mode], "marker grammar")
    need(wire(event) == wire(reported), "marker changed")
    return event


def span(e, limit):
    i, p, h, _, w, k, complete = (e[key] for key in SPAN)
    n, q = e["candidates"], e["scc_bytes"]
    blocks = (n + 128) // 129
    headers = 40 << (blocks - 1).bit_length() if blocks else 0  # LP64
    need(not e["count_seeks"], "span cannot refill")
    need(i % 8 == p % 8 == w % 8 == 0 and i <= p <= k <= limit, "span bytes")
    need(k == max(p, i + q, i + h + w), "component peak")
    if not complete:
        need(i == q == h == w == 0, "partial column")
        need(p <= headers + headers//2 + 8*(n - blocks) + 1536, "partial peak")
    else:
        need(headers <= i <= headers + 8 * (n - blocks), "ID retention bounds")
        need(p <= i + max(1536, headers//2 + 1024), "ID construction bound")
        if blocks >= 2:
            need(p >= headers + headers//2, "missing directory overlap")
    need(n or p == 0, "empty span")
    m = e["rows"]
    if e["status"] == "accepted":
        need((w == 0 if not m else w >= 32*m and w % (8*m) == 0), "output footprint")
    need(not w or (q and e["edge_seeks"]), "output before search")


def inverse(e, budget, witness):
    active, depth, bucket, full = (e[k] for k in SPARSE)
    slots, residual = divmod(e["stack_bytes"], SLOT)
    n, ids = e["candidates"], e["id_bytes"]
    yes = e["status"] == "accepted"
    if not e["scc_bytes"]:
        need(not any((slots, residual, active, depth, bucket, full)), "uncharged sparse search")
        return
    need(not residual and 0 < slots <= capacity(n, ids, budget), "sparse capacity")
    need(e["scc_bytes"] == fixed(n) + SLOT*slots, "sparse reservation")
    if budget >= 64 << 20:
        need(slots == min(n, MAX_SLOTS), "ample sparse stack")
    need(depth <= active <= slots and bucket <= min(active, WIDTH) and full in (0, 1), "sparse maxima")
    need(bool(active) == bool(depth) and (active or not (yes or e["edge_seeks"])), "sparse opening")
    if full:
        need(not yes and active == slots < n and e["edge_seeks"] >= active and
             not (e["rows"] or e["order_seeks"] or e["output_bytes"]), "stack exhaustion")
    if yes:
        need(active <= sufficient(n, depth, e["rows"]), "unresolved non-path vertices")
    if witness and "peaks" in witness and (yes or active):
        expected = witness["peaks"]
        if slots < expected["active_peak"]:
            need(full, "unwitnessed stack refusal")
            if witness.get("structure") == "chains":
                need(active == depth == slots and bucket == 0, "chain prefix")
        else:
            need(all(e[k] == v for k, v in expected.items()), "sparse high water differs from ordered DFS")


def workspace(arm, e, budget, depth, witness=None):
    n, q = e["candidates"], e["scc_bytes"]
    yes = e["status"] == "accepted"
    census, fill = e["count_seeks"], e["fill_seeks"]
    complete = e["domain_complete"]
    need(complete in (0, 1) and (complete or not yes), "completion flag")
    need(not n or census or fill, "unvisited candidates")
    if not q:
        need(not (yes and n) and not e["edge_seeks"] and not e["order_seeks"], "unpaid search")
    else:
        need(n > 0 and complete, "empty or partial search")
    if arm == "I":
        slots = e["id_capacity"]
        need(slots <= n*(1 + complete) and 8*slots + q <= budget, "ID capacity")
        need(not q or slots >= n, "insufficient IDs")
        if census and (q or yes):
            need(census == fill and slots == n, "counted refill drift")
        if q and budget >= 64 << 20:
            need(slots == n, "ample budget ID slack")
    else:
        span(e,budget)
    h, t = e["fresh_bytes"], e["stack_bytes"]
    need(h == (hierarchy(n) if q else 0), "hierarchy charge")
    if yes:
        need(e["edge_seeks"] >= n, "missing candidate seek")
    if arm == "K":
        inverse(e, budget, witness)
        return
    need(t % 4 == 0 and t <= 16*n and (q or not t), "membership stack")
    need(not q or q == 4*n + h + t, "membership charge")
    if n and (yes or e["edge_seeks"]):
        need(t >= 16 and fill, "missing initial stack or fill")
    if yes and n:
        need(t >= 16*depth, "membership depth")
        if depth > 4 and t != 16*n:
            need(t >= 16*((depth+1)//2) + 12*depth, "frame overlap")
        if budget >= 64 << 20:
            need(t == 16*n, "ample budget stacks")


def route(arm, phase, e, case, witness, memory):
    mode = MODES[arm]
    policy = case["policy"] if phase == "diagnostic" and mode else "off"
    if policy == "off" or (policy == "observe" and e is None):
        need(e is None, "unexpected marker")
        return "no_marker"
    need(type(e) is dict and e.get("mode") == mode and e.get("status") in ("accepted", "declined"),
         "missing or mismatched dispatch")
    counts = CORE + SUFFIX[mode]
    need(set(e) == {"mode", "status", *counts}
         and all(type(e[k]) is int and 0 <= e[k] < 1 << 64 for k in counts), "marker fields")
    yes = e["status"] == "accepted"
    n = e["candidates"]
    need(e["arms"] <= 8 and e["rows"] <= n, "bounds")
    need(yes or (policy == "pressure" and not e["rows"]), "unexpected decline")
    shape = case["stats"]
    if shape:
        need(e["arms"] == shape["arms"] and n <= shape["candidates"], "case support")
        if yes:
            need(e["rows"] == shape["rows"], "answer cardinality")
        if e["domain_complete"]:
            need(n == shape["candidates"], "candidate domain")
    if not n:
        need(e["edge_seeks"] == e["order_seeks"] == 0, "spurious probes")
    if arm == "V":
        extra, singleton, directed = (e[k] for k in ROUTED)
        need(e["arms"]==2 or not (extra or singleton or directed), "nonbinary dispatch")
        need(max(extra,singleton) <= n and directed <= e["edge_seeks"], "dispatch counters")
        need(singleton or not directed, "uncertified lookup")
        if yes:
            need(directed >= (singleton if n<=35 else (singleton+3)//4), "lost certified directions")
    if witness and "column" in witness and arm in "TVK" and e["domain_complete"]:
        need(all(e[k] == value for k, value in witness["column"].items()), "compressed ID reservation")
    if witness and "counters" in witness:
        expected = witness["counters"][arm]
        if yes:
            for key,target in expected.items():
                need(e[key] == target, f"model {key} expected {target}, received {e[key]}")
        elif e["domain_complete"] and arm in "TVK":
            # A sealed column can fail later. Count only endpoint work.
            for key in ("fill_seeks","survey_seeks","singleton","id_bytes","id_peak_bytes"):
                if key in expected:
                    need(e[key] == expected[key], "completed scan drift")
    depth = 1
    if witness and "depth" in witness:
        need(witness["candidate_count"] == shape["candidates"] and witness["depth"] == case["depth"],
             "depth certificate")
        depth = witness["depth"]
    workspace(arm,e,memory << 20,depth,witness)
    return e["status"]


def compare(seen):
    """Check accepted arms pairwise. A refusal supplies no paired saving."""
    mistakes, effects = [], []
    for (api, key), table in sorted(seen.items()):
        accepted = {a: x for a, (x, _) in table.items() if x["status"] == "accepted"}
        if "T" not in table and table:
            mistakes.append(dict(api=api, case=key, reason="missing span comparison"))
        for label, fields in (("ITVK", ["arms", "candidates", "rows", "order_seeks"]),
                              ("TVK", ["id_bytes", "id_peak_bytes", "output_bytes", "fresh_bytes"]),
                              ("ITK", ["fill_seeks", "edge_seeks"])):
            for field in fields:
                if len({x[field] for a, x in accepted.items() if a in label}) > 1:
                    mistakes.append(dict(api=api, case=key, reason="accepted mismatch", field=field))
        if "V" in accepted:
            event = accepted["V"]
            for a, base in accepted.items():
                if a == "V":
                    continue
                cost = event["survey_seeks"]
                shifted = base["fill_seeks"] - event["fill_seeks"]
                edge = base["edge_seeks"] - event["edge_seeks"]
                if not (0 <= shifted <= cost and 0 <= edge <= event["directed"]):
                    mistakes.append(dict(api=api, case=key, reason="survey accounting"))
        for ref, arm in (("T", "V"), ("T", "K"), ("V", "K"), ("I", "K")):
            if (ref not in accepted or arm not in accepted or not table[ref][1] or not table[arm][1]):
                continue
            base, event = accepted[ref], accepted[arm]
            probes = ("count_seeks", "fill_seeks", "edge_seeks", "order_seeks", "survey_seeks")
            delta = {k: event.get(k, 0) - base.get(k, 0) for k in probes}
            change = sum(delta.values())
            effects.append(dict(api=api, case=key, baseline=ref, arm=arm, delta=delta,
                                net_saved=-change, search_delta=event["scc_bytes"]-base["scc_bytes"],
                                change="gain" if change < 0 else "loss" if change else "tie"))
    return mistakes, effects
