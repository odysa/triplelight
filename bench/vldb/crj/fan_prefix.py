"""Independent ordered-prefix work accounting for equal-predicate two-arm fans."""
from collections import Counter, defaultdict

MAX64 = (1 << 64)-1
END = (1 << 32)-1
WIDTH = 8
MAX_GROUP = 65536


def varint_size(value):
    if type(value) is not int or not 0 <= value <= MAX64:
        raise ValueError("unsigned integer required")
    return max(1, (value.bit_length()+6)//7)


def validate_storage(t):
    """Check the independently recoverable bounds for the 64-bit growth model."""
    if not all(type(x) is int and x >= 0 for x in t.values()):
        raise ValueError("invalid count")
    nodes, centers = t["nodes"], t["centers"]
    records = max(4, 1 << (nodes-1).bit_length()) if nodes else 0
    slots = max(8, 1 << ((nodes*4-1)//3).bit_length()) if nodes else 0
    tape, capacity = t["tape"], t["tape_capacity"]
    kept = records*24 + slots*4 + capacity
    if (nodes > END or (records, slots) != (t["record_capacity"], t["slot_capacity"])
            or not centers <= t["delta_bytes"] <= 10*centers
            or not centers <= tape-t["delta_bytes"] <= 5*centers
            or capacity & (capacity-1) or capacity < tape or capacity//2 >= tape+13
            or bool(capacity) != bool(centers) or t["retained"] != kept
            or not kept <= t["peak"] <= kept + max(24*records, 4*slots, capacity)//2
            or not centers-t["unit_gaps"] <= t["runs"] <= centers
            or t["unit_gaps"] > centers or t["runs"] > t["run_packed"]
            or not tape <= t["packed"]+t["unit_gaps"] <= tape+centers):
        raise ValueError("inconsistent storage model")


def profile(groups, order, answers, *, normal=False, limit=MAX_GROUP):
    """Check the complete ordered demand table and price every exposed square."""
    if type(limit) is not int or not 0 <= limit <= MAX_GROUP:
        raise ValueError("invalid group limit")
    rank = {pair: i for i, pair in enumerate(order)}
    if (len(rank) != len(order) or rank.keys() != answers.keys()
            or any(type(v) is not bool for v in answers.values())):
        raise ValueError("expected distinct complete demand order")
    keys, accepted = {}, {}
    hist = defaultdict(Counter)
    totals = Counter(rows=0, edges=0, skipped=0, tape=0, delta_bytes=0)
    previous = position = capacity = 0
    records = slots = peak = 0
    unit_gaps = runs = packed = run_packed = live_tape = last_live = 0
    last_id, length = END, 0
    for center, members in groups:
        n = len(members)
        if not 0 < n <= limit or type(center) is not int or not 0 < center <= MAX64:
            raise ValueError("invalid center or over-budget width")
        if totals["rows"] + n*n > MAX64:
            raise OverflowError("row counter overflow")
        h = hist[n]
        h["centers"] += 1
        totals["rows"] += n*n
        totals["edges"] += n
        parent = END
        old = 0
        for d, value in enumerate(members, 1):
            if type(value) is not int or not 0 < value <= MAX64:
                raise ValueError("invalid member")
            key = parent, value
            parent = keys.get(key)
            if parent is None:
                parent = len(keys)
                if parent >= END:
                    raise OverflowError("prefix address exhausted")
                if parent >= slots//4*3:
                    new = max(8, slots*2)
                    peak = max(peak, 24*records + 4*(new+slots) + capacity)
                    slots = new
                if parent == records:
                    new = max(4, records*2)
                    peak = max(peak, 24*(new+records) + 4*slots + capacity)
                    records = new
                keys[key] = parent
                hist[d]["nodes"] += 1
            else:
                old = d
        gap = (center-previous) & MAX64
        delta = varint_size(gap)
        ordinal = varint_size(parent)
        previous = center
        if totals["tape"] + 15 > capacity:
            new = 1 << (totals["tape"]+14).bit_length()
            peak = max(peak, 24*records + 4*slots + capacity+new)
            capacity = new
        totals["tape"] += delta+ordinal
        totals["delta_bytes"] += delta
        # Counterfactual encodings. Low tag bits do not alter the
        # byte length of an ordinal shifted left by the tag width.
        unit_gaps += gap == 1
        gap_bytes = 0 if gap == 1 else delta
        packed += varint_size(parent << 1)+gap_bytes
        if parent == last_id and gap == 1:
            length += 1
            if length == 2 or (length-1).bit_length() != (length-2).bit_length():
                run_packed += 1 if length == 2 else varint_size(length-1)-varint_size(length-2)
        else:
            runs += 1
            last_id, length = parent, 1
            run_packed += varint_size(parent << 2)+gap_bytes
        totals["skipped"] += old*old
        if old < n:
            h["calls"] += n*n-old*old
            for i, x in enumerate(members):
                for y in members[old if i < old else 0:]:
                    result = rank.get((x, y) if normal else (y, x))
                    if result is None or result > position:
                        raise ValueError("unrecognized or reordered first occurrence")
                    position += result == position
        count = accepted.get(parent)
        if count is None:
            h["terminals"] += 1
            count = sum(answers[(x, y) if normal else (y, x)] for x in members for y in members)
            accepted[parent] = count
        if count:
            h["active"] += 1
            h["accepted"] += count
        if count or n > WIDTH:
            live_tape += varint_size((center-last_live) & MAX64) + ordinal
            last_live = center
    if position != len(rank):
        raise ValueError("incomplete first-occurrence coverage")
    totals.update(nodes=len(keys), centers=sum(h["centers"] for h in hist.values()), pairs=position,
                  tape_capacity=capacity, accepted=sum(h["accepted"] for h in hist.values()))
    totals.update(calls=sum(h["calls"] for h in hist.values()),
                  paint=sum((2*d-1)*h["nodes"] for d, h in hist.items() if d <= WIDTH),
                  wide=sum(d*d*h["centers"] for d, h in hist.items() if d > WIDTH))
    totals.update(record_capacity=records, slot_capacity=slots, peak=peak,
                  retained=24*records+4*slots+capacity, unit_gaps=unit_gaps, runs=runs,
                  packed=packed, run_packed=run_packed, live_tape=live_tape)
    if totals["calls"] != sum((2*d-1)*h["nodes"] for d, h in hist.items()):
        raise ArithmeticError("incremental square bound failed")
    return dict(totals=dict(totals), widths={str(d): dict(h) for d, h in hist.items()})


def summarize(record):
    """Derive operation counts independently from depth and terminal histograms."""
    t = record["totals"]
    validate_storage(t)
    widths = {int(k): Counter(h) for k, h in record["widths"].items()}
    if (len(widths) != len(record["widths"]) or len(widths) > MAX_GROUP
            or set(widths) != set(range(1, len(widths)+1))):
        raise ValueError("invalid trie depths")
    for d, h in widths.items():
        if (not all(type(v) is int and v >= 0 for v in h.values())
                or not 0 < h["nodes"] <= h["terminals"] + widths.get(d+1, {}).get("nodes", 0)
                or h["terminals"] > min(h["nodes"], h["centers"])
                or bool(h["centers"]) != bool(h["terminals"])
                or not h["active"] <= min(h["accepted"], h["centers"])
                or h["accepted"] > h["active"]*d*d
                or h["calls"] > h["centers"]*d*d):
            raise ValueError("invalid terminal histogram")
    cells = sum((2*d-1)*h["nodes"] for d, h in widths.items())
    wide = sum(d*d*h["centers"] for d, h in widths.items() if d > WIDTH)
    paint = sum((2*d-1)*h["nodes"] for d, h in widths.items() if d <= WIDTH)
    rows = sum(d*d*h["centers"] for d, h in widths.items())
    edges = sum(d*h["centers"] for d, h in widths.items())
    totals = sum(widths.values(), Counter())
    measured = dict(calls=cells, wide=wide, paint=paint, rows=rows, edges=edges,
                    skipped=rows-cells, nodes=totals["nodes"], centers=totals["centers"],
                    accepted=totals["accepted"])
    if (not measured.items() <= t.items() or totals["calls"] != cells
            or not 0 <= t["pairs"] <= cells <= rows <= MAX64):
        raise ValueError("inconsistent cell totals")
    # In wide groups, only old positions outside the fixed mask require
    # re-reading the verdict table. Subtract the once-exposed positions.
    wide_count = sum(h["centers"] for d, h in widths.items() if d > WIDTH)
    old_wide = wide - WIDTH**2*wide_count - (cells-paint)
    if old_wide < 0:
        raise ValueError("inconsistent wide prefix count")
    return dict(active=totals["active"], terminals=totals["terminals"],
                max_width=len(widths), wide_centers=wide_count,
                wide_active=sum(h["active"] for d, h in widths.items() if d > WIDTH),
                wide_output=sum(h["accepted"] for d, h in widths.items() if d > WIDTH),
                staged_lookups=paint+wide, online_lookups=old_wide,
                replay_terms=sum(d*h["active" if d <= WIDTH else "centers"]
                                 for d, h in widths.items()))
