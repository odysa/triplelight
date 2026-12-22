"""Phase inventory for native POS migration and independent buffered SPO replay.

No data access, allocation guarantee, or launch. Counts must come from
the immutable SPO and POS snapshots under the same ordinary star cap.
"""

import argparse
import json
from pathlib import Path

from sizing import ceildiv, growth

GIB = 1 << 30
MIB = 1 << 20
U32 = (1 << 32) - 1
U64 = (1 << 64) - 1
FRAMING = 237


def minimum_area(heads, subjects):
    """Balance the number of distinct head lengths among all first ranks."""
    q, r = divmod(heads, subjects)
    return subjects * q * (q + 1) // 2 + r * (q + 1)


def head_ceiling(rows, subjects, tokens=None):
    if not 0 < subjects <= rows <= U32 or tokens is not None and not 0 < tokens <= rows:
        raise ValueError("out of scope dimensions")
    lo, hi = 0, (rows if tokens is None else tokens) + 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        least = minimum_area(mid, subjects)
        if tokens is not None:
            least += tokens - mid
        if least <= rows:
            lo = mid
        else:
            hi = mid
    return lo


def words(n, extent):
    return ceildiv(n * extent.bit_length(), 64)


def packed(n, extent, capacity=False):
    w = words(n, extent)
    return 8 * (max(4, w) if capacity and w else w)


def growing(n, extent):
    return 8 * growth(words(n, extent))


def push_peak(labels, p, o):
    """Peak for ordered push(p), push(o), charging the old Vec too."""
    caps = [growing(labels, w) for w in (p, o)]
    overlap = 0
    for i, cap in enumerate(caps):
        if cap > 32:
            # Earliest key that requires the final doubling in this column.
            width = (p, o)[i].bit_length()
            at = (cap // 16) * 64 // width + 1
            other = growing(at - 1, o) if i == 0 else growing(at, p)
            overlap = max(overlap, cap + cap // 2 + other)
    return sum(caps), max(sum(caps), overlap)


def check(c, worst):
    n, s, t, h, d, p = (
        c[key]
        for key in ("rows", "subjects", "tokens", "heads", "labels", "predicates")
    )
    if not (
        1 <= s <= n <= U32
        and 1 <= p <= d <= t <= n
        and 1 <= h <= t
        and 1 <= c["span"] <= s
        and 1 <= c["cap"] <= 1 << 20
        and 0 <= c["giants"] <= min(s, n // (c["cap"] + 1))
        and all(0 <= c[k] <= U64 for k in ("s_range", "p_range", "o_range"))
        and s - 1 <= c["s_range"]
        and p - 1 <= c["p_range"]
        and (s > 1 or c["s_range"] == 0)
        and (p > 1 or c["p_range"] == 0)
        and d <= p * (1 + c["o_range"])
        and n <= min(s * d, t * c["span"])
    ):
        raise ValueError("invalid dimensions")
    if not worst and (
        h > head_ceiling(n, s, t) or (c["span"] == 1 and (s != h or n != t))
    ):
        raise ValueError("impossible interval counts")


def inventory(c, scan, worst=False):
    check(c, worst)
    n, s, t, h, d, p = (
        c[key]
        for key in ("rows", "subjects", "tokens", "heads", "labels", "predicates")
    )
    b, g = c["cap"], c["giants"]
    if scan <= 0:
        raise ValueError("invalid sweep budget")
    explicit = c["span"] > 1

    def columns(capacity):
        ids = packed(s, c["s_range"] - (s - 1), capacity)
        geometry = 0
        links = 0
        if explicit:
            geometry = packed(h, s - 1, capacity) + packed(h, c["span"] - 1, capacity)
            links = packed(h, max(s, h) - 1, capacity)
        heads = packed(h + 1, t if worst else t - h, capacity) + geometry + ids
        by_label = packed(d + 1, t if worst else t - d, capacity)
        positions = packed(t, t - 1, capacity)
        reversed_labels = packed(d, d - 1, capacity)
        m = 2 * t // 17
        w = ceildiv(t, 64)
        shortcuts = (
            packed(w, U64, capacity)
            + packed(w, m, capacity)
            + packed(m, t - 1, capacity)
        )
        return ids, heads, links, by_label, positions, reversed_labels, shortcuts

    _, h0, l0, d0, t0, o0, c0 = columns(False)
    logical = sum(packed(d, c[key]) for key in ("p_range", "o_range"))
    image = FRAMING + h0 + l0 + d0 + t0 + o0 + c0 + logical
    ids, head, link, offset, positions, opposite, samples = columns(True)
    index = head + link
    labels, peak = push_peak(d, c["p_range"], c["o_range"])
    # Native SPO phase. Grow one input vector at a time. Charge
    # coexistence of its prior capacity during each last doubling.
    raw_ids = 8 * growth(s)
    cell = 12 * growth(h)
    stars = 68 * growth(b)
    giant = 4 * growth(g)
    ranks = (
        12 * ceildiv(16 * s if worst else c["s_range"] + 1, 64)
        if worst or s <= c["s_range"] < 16 * s
        else 0
    )
    depth = 24 * growth(min(h, b)) if explicit else 0
    root = 4 * growth(s + 1)
    word = ceildiv(t, 64)
    markers = 8 * word
    assemble = 2 * raw_ids + cell + stars + giant
    live = dict(
        owner=assemble + max(raw_ids, cell, giant, 24 * growth(b)) // 2,
        rank=assemble + ids + ranks,
        geometry=4 * growth(s) + cell + head + giant + ranks + stars,
        sentinel=4 * growth(s) + root + head + giant + ranks + stars,
        links=index + root + giant + ranks + depth + stars,
        lookup=index + root + 4 * h + giant + ranks + stars,
        posting=index + root + 4 * h + giant + ranks + positions + markers + peak,
        offsets=index + positions + labels + markers + offset,
        cycles=index
        + positions
        + labels
        + offset
        + samples
        + 16 * word
        + 8 * (2 * t // 17),
        catalog=index
        + positions
        + labels
        + offset
        + samples
        + opposite
        + 48 * growth(p),
    )
    # A trusted exact label count would permit preallocated writers.
    exact = sum(packed(d, c[key], True) for key in ("p_range", "o_range"))
    fixed = dict(live)
    for stage in ("posting", "offsets", "cycles", "catalog"):
        fixed[stage] += exact - (peak if stage == "posting" else labels)
    carry = min(n - t, d)
    prepass = 0
    if worst:
        prepass = 4 * s
        buffers = max(4 * s, 16 * b) if prepass <= scan else 16 * d
    elif 4 * s < 16 * carry and 4 * s <= scan:
        prepass = 4 * s
        buffers = 16 * min(b, carry)
    else:
        buffers = 16 * carry
    layout = min(4 * t, 8 * d + 4 * ceildiv(t, 4096) + 4 * min(4096, t))
    sweep = max(prepass, buffers + layout)
    ready = 20 * word if worst or d < t else 8 * word
    verify = dict(
        walk=image + markers,
        intervals=image + int(explicit) * (8 * h + max(link, depth)),
        ready=image + (0 if h == t and not worst else ready),
        sweep=image + sweep,
    )
    return dict(
        head_ceiling=head_ceiling(n, s, None if worst else t),
        logical_label_bytes=logical,
        label_capacity=labels,
        growth_overlap=peak - labels,
        slack=labels - logical,
        wire_ceiling=image,
        native=live,
        preallocated=fixed,
        verify=verify,
        sweep=sweep,
        scan_limit=scan,
    )


def decide(c, address, headroom, scan, disk, worst=False):
    if not 0 <= headroom < address or disk < 0:
        raise ValueError("invalid resource contract")
    r = inventory(c, scan, worst)
    ceiling = address - headroom

    def assess(phases):
        phase = max(phases, key=phases.get)
        return dict(largest=phase, bytes=phases[phase], margin=ceiling - phases[phase])

    stages = {key: assess(r[key]) for key in ("native", "preallocated", "verify")}
    shared = (
        stages["verify"]["margin"] >= 0
        and r["sweep"] <= scan
        and r["wire_ceiling"] <= disk
    )
    return dict(
        schema="native-inventory-1",
        componentwise_worst=worst,
        dimensions=c,
        address=address,
        headroom=headroom,
        disk=disk,
        inventory=r,
        stages=stages,
        fits=shared and stages["native"]["margin"] >= 0,
        preallocated_fits=shared and stages["preallocated"]["margin"] >= 0,
    )


def stress():
    n, s = 1_253_567_798, 92_498_623
    return dict(
        rows=n,
        subjects=s,
        tokens=n,
        heads=head_ceiling(n, s),
        labels=n,
        predicates=8604,
        cap=65536,
        giants=n // 65537,
        s_range=U64,
        p_range=U64,
        o_range=U64,
        span=s,
    )


def paired(spo, pos):
    def read(path, required):
        values = {}
        for word in path.read_text().split():
            name, data = word.split("=", 1)
            if name in values or not data.isdecimal():
                raise ValueError("duplicate or invalid census value")
            values[name] = int(data)
        if (
            not required.union({"source", "rows"}).issubset(values)
            or values["source"] < values["rows"]
        ):
            raise ValueError("incomplete census")
        return values

    left = read(
        spo,
        {
            "cap",
            "subjects",
            "giants",
            "tokens",
            "heads",
            "span",
            "s_range",
            "p_range",
            "o_range",
        },
    )
    right = read(pos, {"labels", "predicates"})
    if left["rows"] != right["rows"] or left.keys() & right.keys() != {
        "source",
        "rows",
    }:
        raise ValueError("inconsistent census outputs")
    left["spo_source"] = left.pop("source")
    right["pos_source"] = right.pop("source")
    return left | right


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("spo", nargs="?", type=Path)
    parser.add_argument("pos", nargs="?", type=Path)
    parser.add_argument("--wd-stress", action="store_true")
    parser.add_argument("--address-gib", type=int, required=True)
    parser.add_argument("--headroom-mib", type=int, required=True)
    parser.add_argument("--scan-gib", type=int, required=True)
    parser.add_argument("--available-gib", type=int, required=True)
    a = parser.parse_args()
    if a.wd_stress:
        if a.spo or a.pos:
            parser.error("omit census paths for the componentwise bound")
        c = stress()
    else:
        if not a.spo or not a.pos:
            parser.error("provide both census outputs")
        try:
            c = paired(a.spo, a.pos)
            check(c, False)
        except ValueError as error:
            parser.error(str(error))
    print(
        json.dumps(
            decide(
                c,
                a.address_gib * GIB,
                a.headroom_mib * MIB,
                a.scan_gib * GIB,
                a.available_gib * GIB,
                a.wd_stress,
            ),
            sort_keys=True,
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
