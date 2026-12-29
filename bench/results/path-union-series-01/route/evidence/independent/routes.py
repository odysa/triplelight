"""Independent marker checks. Separate a private decline from a failed API request."""

import re
from truth import need, wire

MODES = dict(S=None,U=None,I="bits",T="span",R="route",V="survey")
CORE = "arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows".split()
ROUTED = "survey_seeks singleton directed".split()
MEMBERS = "id_capacity fresh_bytes stack_bytes domain_complete".split()
SPAN = "id_bytes id_peak_bytes fresh_bytes stack_bytes output_bytes component_peak_bytes domain_complete".split()
SUFFIX = dict(bits=MEMBERS, span=SPAN, route=SPAN+ROUTED, survey=SPAN+ROUTED)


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


def hierarchy(n):
    total = 0
    while n:
        n = (n + 63) // 64
        total += n * 8
        if n == 1:
            break
    return total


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


def workspace(arm, e, budget, depth):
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
    if arm in ("R","V"):
        extra, singleton, directed = (e[k] for k in ROUTED)
        need(arm=="V" or not extra, "extra scan in passive route")
        need(e["arms"]==2 or not (extra or singleton or directed), "nonbinary dispatch")
        need(max(extra,singleton) <= n and directed <= e["edge_seeks"], "dispatch counters")
        need(singleton or not directed, "uncertified lookup")
        if yes:
            need(directed >= (singleton if n<=35 else (singleton+3)//4), "lost certified directions")
    if witness and "counters" in witness:
        expected = witness["counters"][arm]
        if yes:
            for key,target in expected.items():
                need(e[key] == target, f"model {key} expected {target}, received {e[key]}")
        elif e["domain_complete"] and arm in "TRV":
            # A sealed column can fail later. Count only endpoint work.
            for key in ("fill_seeks","survey_seeks","singleton","id_bytes","id_peak_bytes"):
                if key in expected:
                    need(e[key] == expected[key], "completed scan drift")
    depth = 1
    if witness and "depth" in witness:
        need(witness["candidate_count"] == shape["candidates"] and witness["depth"] == case["depth"],
             "depth certificate")
        depth = witness["depth"]
    workspace(arm,e,memory << 20,depth)
    return e["status"]


def compare(seen):
    """Credit probe savings only to paired, accepted, answer-verified diagnostics."""
    mistakes, effects = [], []
    for (api,key),table in sorted(seen.items()):
        baseline = table.get("T")
        for arm in ("I","R","V"):
            if arm not in table:
                continue
            event, correct = table[arm]
            tag = dict(api=api,case=key,arm=arm)
            if not baseline:
                mistakes.append(dict(**tag,reason="missing span comparison"))
                continue
            base, matched = baseline
            together = base["status"] == event["status"] == "accepted"
            if arm=="I" and not together:
                continue
            equal = ["arms","candidates","rows","order_seeks"]
            if arm=="I":
                equal.extend(["fill_seeks","edge_seeks"])
            else:
                equal.extend(["status","scc_bytes",*SPAN])
                if arm=="R":
                    equal.append("fill_seeks")
            mismatch = [k for k in equal if base[k]!=event[k]]
            if mismatch:
                mistakes.append(dict(**tag,reason="invariant mismatch",fields=mismatch))
                continue
            if not together or arm=="I":
                continue
            edge = base["edge_seeks"]-event["edge_seeks"]
            shifted = base["fill_seeks"]-event["fill_seeks"]
            survey, directed = event["survey_seeks"],event["directed"]
            if not (0 <= edge <= directed and 0 <= shifted <= survey):
                mistakes.append(dict(**tag,reason="impossible probe savings"))
                continue
            if arm=="V" and "R" in table and table["R"][0]["singleton"]>event["singleton"]:
                mistakes.append(dict(**tag,reason="lost passive certificate"))
                continue
            if matched and correct:
                net = edge + shifted - survey
                effects.append(dict(**tag,singleton=event["singleton"],directed=directed,
                                    unsaved=directed-edge,edge_saved=edge,fill_shifted=shifted,
                                    survey=survey,net_saved=net,change="gain" if net>0 else
                                    "loss" if net<0 else "tie"))
    return mistakes,effects
