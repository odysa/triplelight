"""Independent marker checks. Separate a private decline from a failed API request."""

import re
from truth import need, wire

MODES = dict(S=None, U=None, P="packed", C="compact", B="single", A="adaptive",
             L="plain", I="bits", T="span")
CORE = "arms candidates scc_bytes count_seeks fill_seeks edge_seeks order_seeks rows".split()
RANK = "id_capacity rank_bytes stack_capacity domain_complete".split()
MEMBERS = "id_capacity fresh_bytes stack_bytes domain_complete".split()
SPAN = "id_bytes id_peak_bytes fresh_bytes stack_bytes output_bytes component_peak_bytes domain_complete".split()
SUFFIX = dict(packed=[], compact=[], single=RANK, adaptive=RANK, plain=MEMBERS, bits=MEMBERS, span=SPAN)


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
    if arm in ("P", "C"):
        need(q == n * (28 if arm == "P" else 20), "requested SCC footprint")
        need(census > 0 if n else not fill, "fixed census")
        if yes:
            need((not n or fill == census) and q + 8*n <= budget, "fixed acceptance")
        return
    complete = e["domain_complete"]
    need(complete in (0, 1) and (complete or not yes), "completion flag")
    need(not n or census or fill, "unvisited candidates")
    if not q:
        need(not (yes and n) and not e["edge_seeks"] and not e["order_seeks"], "unpaid search")
    else:
        need(n > 0 and complete, "empty or partial search")
    if arm != "T":
        slots = e["id_capacity"]
        need(slots <= n*(1 + complete) and 8*slots + q <= budget, "ID capacity")
        need(not q or slots >= n, "insufficient IDs")
    if arm in ("A", "B"):
        r, k = e["rank_bytes"], e["stack_capacity"]
        need(not census and k <= n, "adaptive census or growth")
        need(r == ((2 if arm == "A" and n <= 65535 else 4) if q else 0), "rank transition")
        need(q == r*(3*n + 4*k) and (q or not k), "rank accounting")
        if q:
            need(slots == n or (r == 2 and 4*slots <= 7*n), "untrimmed IDs")
            need(arm != "B" or k == n, "single requires full stacks")
        if e["edge_seeks"]:
            need(k > 0, "rank edge without stack")
        if yes and n and budget >= 64 << 20:
            need(k == slots == n, "ample budget rank capacity")
        if yes and n:
            need(k == n or k >= depth + ((depth+1)//2 if depth > 4 else 0), "rank depth")
        return
    if arm == "T":
        span(e, budget)
    elif census and (q or yes):
        need(census == fill and slots == n, "counted refill drift")
    if q and arm != "T" and budget >= 64 << 20:
        need(slots == n, "ample budget ID slack")
    h, t = e["fresh_bytes"], e["stack_bytes"]
    need(h == (hierarchy(n) if q and arm != "L" else 0), "hierarchy charge")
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
        if yes or e.get("domain_complete") or (arm in ("P", "C") and n):
            need(n == shape["candidates"], "candidate domain")
    if not n:
        need(e["edge_seeks"] == e["order_seeks"] == 0, "spurious probes")
    if witness:
        need(witness["candidate_count"] == shape["candidates"] and witness["depth"] == case["depth"],
             "depth certificate")
    workspace(arm, e, memory << 20, witness["depth"] if witness else 1)
    return e["status"]


def compare(seen, api, key, arm, e):
    if not e or e["status"] != "accepted":
        return
    # Compact and plain revisit finished ranks. All other kernels have the
    # same successor skip policy. The two API runs are independent.
    counters = {k: e[k] for k in ("arms", "candidates", "rows", "order_seeks")}
    counters["domain"] = e["count_seeks"] if arm in ("P", "C") else e["fill_seeks"]
    counters["ordinary" if arm in ("C", "L") else "pruned"] = e["edge_seeks"]
    for field, value in counters.items():
        previous, target = seen.setdefault((api, key, field), (arm, value))
        need(value == target, f"{field} disagreement with {previous}")
