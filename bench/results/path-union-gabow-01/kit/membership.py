"""Admission checks for membership-only union probes on a 64-bit target."""

from suite import require

SPARSE = "active_peak depth_peak bucket_peak stack_full".split()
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


def stack(capacity, active):
    slots = min(capacity, 512 * max(1, (active + 511) // 512))
    return 2 * hierarchy(capacity) + 24 * ((capacity + 511) // 512) + 8 * slots


def feasible(n, active, observed, room, full):
    """Existence of a valid unlogged capacity, never an estimate from a rounded charge."""
    lo, hi = max(1, active), n
    if full and active % 512:
        hi = active
    while lo < hi:
        mid = (lo + hi) // 2
        if stack(mid, active) < observed:
            lo = mid + 1
        else:
            hi = mid
    return stack(lo, active) == observed and stack(lo, lo) <= room


def validate(e, case, memory_mib, arm):
    n, complete = e["candidates"], e["domain_complete"]
    q, h, t = e["scc_bytes"], e["fresh_bytes"], e["stack_bytes"]
    yes, memory = e["status"] == "accepted", memory_mib << 20
    require(complete in (0, 1) and (complete or (not yes and not q)), "incomplete domain")
    require(not n or e["fill_seeks"] > 0, "missing scan")
    retained = compressed(e, memory)
    if not q:
        require(not (yes and n) and not (t or h or e["edge_seeks"] or e["order_seeks"]), "unpaid search")
        require(not any(e[k] for k in SPARSE), "uncharged counters")
        return
    require(0 < n <= (1 << 31) - 3 and h == hierarchy(n), "rank or hierarchy")
    active, depth, bucket, full = (e[k] for k in SPARSE)
    require(full in (0, 1) and depth <= active <= n and bucket <= min(active, 64), "high water")
    require(bool(depth) == bool(active) and (depth or not (yes or e["edge_seeks"])), "unopened search")
    # This invariant distinguishes two layouts even when total charge happens to tie.
    fixed = 2 * h + (2 if arm == "K" else 4) * ((n + 63) // 64)
    require(q == fixed + t and q + retained <= memory, "sparse layout or charge")
    if arm == "K":
        cap, remainder = divmod(t, 14)
        require(not remainder and max(1, active) <= cap <= min(n, 65535), "lowlink slots")
        require(not full or active == cap, "false lowlink exhaustion")
        if memory_mib == 64:
            require(cap == n, "lowlink under ample memory")
    else:
        require(
            arm == "G" and feasible(n, active, t, memory - retained - fixed, full),
            "impossible paged charge",
        )
        if memory_mib == 64:
            require(t == stack(n, active), "Gabow under ample memory")
    if full:
        require(
            not yes
            and 0 < active < n
            and e["edge_seeks"] >= active
            and not (e["order_seeks"] or e["output_bytes"]),
            "invalid stack exhaustion",
        )
    if yes:
        require(active <= depth + e["rows"], "unaccounted unresolved vertices")
    if "depth" in case and (yes or full):
        target = case["depth"]
        if case["stats"]["rows"] == 1:
            require(
                active == depth and not bucket and (active < target if full else active == target),
                "chain search depth",
            )
        else:
            require((active, depth, bucket) == (n, target, n) and not full, "inverse walk")
