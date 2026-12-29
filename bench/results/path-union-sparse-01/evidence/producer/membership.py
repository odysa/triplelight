"""Admission checks for membership-only union probes on a 64-bit target."""

from suite import require

SPARSE = "active_peak depth_peak bucket_peak stack_full".split()
RAW = "id_capacity fresh_bytes stack_bytes domain_complete".split()
SPAN = "id_bytes id_peak_bytes fresh_bytes stack_bytes output_bytes component_peak_bytes domain_complete".split()


def hierarchy(n):
    total = 0
    while n:
        n = (n + 63) // 64
        total += 8 * n
        if n == 1:
            break
    return total


def column(n):
    # The directory doubles, with a 40-byte Block per slot on LP64.
    blocks = (n + 128) // 129
    directory = 40 << (blocks - 1).bit_length() if blocks else 0
    return directory, directory + 8 * (n - blocks)


def compressed(e, memory):
    n, q, h = e["candidates"], e["scc_bytes"], e["fresh_bytes"]
    i, p = e["id_bytes"], e["id_peak_bytes"]
    w, k = e["output_bytes"], e["component_peak_bytes"]
    require(not e["count_seeks"], "span refill")
    require(i <= p and (i | p | w) % 8 == 0, "span byte alignment or ID peak")
    require(k == max(p, i + max(q, h + w)) <= memory, "span component peak")
    lower, upper = column(n)
    require(p <= upper + lower // 2 + 192 * 8, "span directory or staging bound")
    if not n:
        require(p == 0, "empty column peak")
    if e["domain_complete"]:
        require(lower <= i <= upper, "span retained bytes")
        require(p <= i + max(192 * 8, lower // 2 + 128 * 8), "span ID construction overlap")
        if n > 129:
            require(p >= lower + lower // 2, "missing directory overlap")
    else:
        require(i == 0, "unsealed column")
    if w:
        require(q and e["edge_seeks"], "output without search")
    if e["status"] == "accepted":
        # One or more live slots and a Vec header per staged row. The
        # plan can retain extra internal slots before projection.
        m = e["rows"]
        require((w >= 32 * m and w % (8 * m) == 0) if m else w == 0, "output width")
    return i


def raw(e, memory):
    n, i = e["candidates"], e["id_capacity"]
    require(i <= 2 * n and 8 * i <= memory, "raw capacity")
    if not e["domain_complete"]:
        require(i <= n, "incomplete retention")
    if e["scc_bytes"]:
        require(n <= i, "missing raw IDs")
        if e["count_seeks"] or memory >= (64 << 20):
            require(i == n, "slack after refill or with ample memory")
    if e["count_seeks"] and (e["status"] == "accepted" or e["scc_bytes"]):
        require(e["count_seeks"] == e["fill_seeks"], "refill probes")
    return 8 * i


def sparse(e, case, retained, memory):
    n, h, t = e["candidates"], e["fresh_bytes"], e["stack_bytes"]
    active, depth, bucket, full = (e[k] for k in SPARSE)
    yes = e["status"] == "accepted"
    capacity, residue = divmod(t, 14)
    require(full in (0, 1) and not residue and 0 < capacity <= min(n, 65535), "sparse slots")
    fixed = 2 * h + 2 * ((n + 63) // 64)
    require(e["scc_bytes"] == fixed + t and retained + fixed + t <= memory, "sparse charge")
    require(depth <= active <= capacity and bucket <= min(active, 64), "sparse high-water")
    require(bool(depth) == bool(active) and (depth or not (yes or e["edge_seeks"])), "unopened search")
    if full:
        require(not yes and active == capacity < n and e["edge_seeks"] >= active
                and not (e["order_seeks"] or e["output_bytes"]), "invalid stack exhaustion")
    if yes:
        require(active <= depth + e["rows"], "unaccounted unresolved vertices")
        if memory >= 64 << 20:
            require(capacity == min(n, 65535), "unexpected ample-memory capacity")
    if "depth" in case and (yes or full):
        target = case["depth"]
        if case["stats"]["rows"] == 1:
            # The chain fixtures have no back edges apart from the sole self-loop.
            require(known_chain(target, capacity, full) == active == depth and not bucket,
                    "unexpected chain behavior")
        else:
            require((active, depth, bucket) == (n, target, n) and not full, "inverse walk")


def known_chain(target, capacity, full):
    require(bool(full) == (capacity < target), "chain refusal")
    return min(target, capacity)


def validate(e, case, memory_mib):
    mode = e["mode"]
    n, d = e["candidates"], e["domain_complete"]
    q, h, t = e["scc_bytes"], e["fresh_bytes"], e["stack_bytes"]
    yes = e["status"] == "accepted"
    memory = memory_mib << 20
    require(d in (0, 1) and (d or (not yes and not q)), "incomplete domain")
    require(not n or e["fill_seeks"] + e["count_seeks"] > 0, "missing scan")
    retained = raw(e, memory) if mode == "bits" else compressed(e, memory)
    if not q:
        require(not (yes and n) and not (t or h or e["edge_seeks"] or e["order_seeks"]), "unpaid search")
        require(not any(e.get(k) for k in SPARSE), "uncharged sparse counters")
        return
    require(0 < n <= (1 << 31) - 3, "state ranks")
    require(h == hierarchy(n), "fresh hierarchy bytes")
    if mode == "sparse":
        sparse(e, case, retained, memory)
        return
    require(t % 4 == 0 and t <= 16 * n, "stack peak capacity")
    require(q == 4 * n + h + t and retained + q <= memory, "search overlap or state bytes")
    if yes or e["edge_seeks"]:
        require(t >= 16 and e["fill_seeks"] > 0, "no admitted stack")
    if yes:
        if memory_mib >= 64:
            require(t == 16 * n, "unexpected limited stack with ample budget")
        depth = case.get("depth", 1)
        if t != 16 * n:
            # Reaching d > 4 needs a prior capacity of at least ceil(d/2).
            # The 12-byte frames move before the four-byte active ranks.
            needed = 16 * depth if depth <= 4 else 16 * ((depth + 1) // 2) + 12 * depth
            require(t >= needed, "insufficient frame-move reservation")
