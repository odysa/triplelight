#!/usr/bin/env python3
"""Reconstruct POS costs and schedules from one bounded compressed journal."""
import argparse
from array import array
from bisect import insort
from collections import Counter
import gzip
from hashlib import sha256
import json
from pathlib import Path
from struct import iter_unpack

from pos_stream import WD_ROWS
from stream_certificate import require

# Explicit journal parameters, intentionally independent of the Rust worker.
PRICES = {
    "unpriced": (0, 0), "light": (100, 256), "heavy": (1000, 64),
    "highcall": (1000, 256), "light_transfer": (100, 0), "transfer": (1000, 0),
}
CAP = 262144
MASK = (1 << 23)-1
CHUNK = 131072


def load(source, rows):
    require(0 <= rows <= 256*((40 << 20)//8), "unsupported journal size")
    frames = (rows+255)//256
    before = source.stat()
    require(before.st_size <= 41 << 20, "oversized compressed journal")
    wire, raw = sha256(), sha256()
    by_rank = array("Q", [0])*frames
    order = array("I", [0])*frames
    require(by_rank.itemsize == 8 and order.itemsize == 4, "unsupported counter widths")
    masks = Counter()
    arrival = 0
    with source.open("rb") as fp:
        while chunk := fp.read(CHUNK):
            wire.update(chunk)
        size = fp.tell()
        fp.seek(0)
        with gzip.GzipFile(fileobj=fp) as inp:
            while arrival < frames:
                want = min(CHUNK, 8*(frames-arrival))
                part = inp.read(want)
                require(len(part) == want, "short journal")
                raw.update(part)
                for (word,) in iter_unpack("<Q", part):
                    rank = word & MASK
                    require(rank < frames and not by_rank[rank], "invalid rank permutation")
                    n = min(256, rows-256*rank)
                    local = word >> 23 & 8191
                    keys = (word >> 36 & 255)+1
                    donor = word >> 45 & 16383
                    require(27 <= local <= 27+24*n and keys <= n
                            and (rank or not (word >> 44 & 1)), "invalid frame geometry")
                    require(not donor or 27 <= donor <= 12342, "invalid donor length")
                    decisions = 0
                    if donor:
                        for flag, (q, call) in enumerate(PRICES.values()):
                            if (local-22)*(1000+keys*q) > keys*q*(donor+call):
                                decisions |= 1 << flag
                    require(decisions == int(bool(donor)) + 2*(word >> 59),
                            "changed descriptor selection")
                    masks[decisions] += 1
                    # Replace the redundant rank field by the inverse permutation.
                    by_rank[rank] = (word & ~MASK) | arrival
                    order[arrival] = rank
                    arrival += 1
            require(not inp.read(1), "trailing journal data")
    after = source.stat()
    require(before.st_size == size == after.st_size and before.st_ino == after.st_ino
            and before.st_dev == after.st_dev and before.st_mtime_ns == after.st_mtime_ns
            and before.st_ctime_ns == after.st_ctime_ns, "changed compressed journal")
    journal = dict(raw=dict(bytes=8*frames, sha256=raw.hexdigest()),
                   gzip=dict(bytes=size, sha256=wire.hexdigest()))
    return by_rank, order, masks, journal


def widths(by_rank, arm):
    result = array("H", [0])*len(by_rank)
    for i, word in enumerate(by_rank):
        donor = word >> 45 & 16383
        use = bool(donor) if arm == 0 else arm > 0 and word >> (58+arm) & 1
        result[i] = 22 if use else word >> 23 & 8191
    return result


def work(by_rank, widths):
    total = primary = donor_bytes = requests = references = keys = continues = 0
    bodies = chains = 0
    sorted_spans = scattered = local_used = scattered_used = 0
    last_arrival = -1
    for word, body in zip(by_rank, widths, strict=True):
        count = (word >> 36 & 255)+1
        prev = bool(word >> 44 & 1)
        arrival = word & MASK
        if body == 22:
            charge = word >> 45 & 16383
            bodies += charge
            donor_bytes += charge*count
            references += 1
            requests += count
        keys += count
        continues += int(prev)
        total += body
        primary += count*body
        # A mixed frame participates in several key scans. The next
        # frame can only continue the last of those scans.
        reuse = prev and local_used+body <= CAP
        fetch = prev and arrival == last_arrival+1 and scattered_used+body <= CAP
        sorted_spans += count-int(reuse)
        scattered += count-int(fetch)
        local_used = body + (local_used if reuse and count == 1 else 0)
        scattered_used = body + (scattered_used if fetch and count == 1 else 0)
        chains += int(last_arrival < 0 or arrival < last_arrival)
        last_arrival = arrival
    return dict(stored=total, primary=primary, references=references, requests=requests,
                donor=donor_bytes, ordered=sorted_spans, scatter=scattered,
                donor_once_per_descriptor=bodies, prefixes=keys-continues, chains=chains)


def original(order, sizes):
    runs = length = used = 0
    previous = -2
    for i in order:
        body = sizes[i]
        if previous+1 != i or used+body > 196608 or length == 1820:
            runs += 1
            length = used = 0
        used += body
        length += 1
        previous = i
    return runs


def schedule(order, by_rank, sizes, limit):
    """Discard the latest deadline, using a sorted list of at most 33 entries."""
    cap = CAP//limit-64
    boundary = len(order)-1
    runs = len(order)
    pending = []
    cuts = 0
    for t, i in enumerate(order):
        prior = 0
        if pending and pending[-1][0] == -t:
            _, prior = pending.pop()
            runs -= 1
        if i < boundary:
            future = by_rank[i+1] & MASK
            if t < future:
                length = prior+sizes[i]+36
                if length+sizes[i+1]+36 <= cap:
                    insort(pending, (-future, length))
                    if len(pending) > limit:
                        pending.pop(0)
                else:
                    cuts += 1
    require(not pending, "unclosed pending interval")
    return cap, runs, cuts


def price(scan, label, q, debit):
    return 1000*scan["stored"]+q*(scan["primary"]+scan["donor"]+
                                 debit*(scan[label]+scan["requests"]))


def lines(scans, plans, rows):
    results = []
    local = scans["inline"]
    for name, (q, debit) in PRICES.items():
        selected = scans[name]
        baseline = price(local, "ordered", q, debit)
        accepted = [str(not q or price(selected, k, q, debit) < baseline).lower()
                    for k in ("ordered", "scatter")]
        results.append(f"pos_price scenario={name} ordered={accepted[0]} scatter={accepted[1]}")
        for label in ("independent", "scatter", "ordered"):
            row = local if label == "independent" else selected
            key = "ordered" if label == "independent" else label
            results.append(
                f"pos_cost arm={label} stored={row['stored']} primary={row['primary']} "
                f"extents={row[key]} references={row['references']} donor={row['donor']} "
                f"requests={row['requests']} score={price(row,key,q,debit)}")
    for name in PRICES:
        for count, (cap, runs, cuts) in plans[name].items():
            results.append(f"pos_buffers scenario={name} slots={count} cap={cap} "
                           f"runs={runs} cuts={cuts}")
        runs, count = min((v[1], k) for k, v in plans[name].items())
        results.append(f"pos_choice scenario={name} slots={count} runs={runs}")
    all_refs = scans["unpriced"]
    results.append(f"pos_verified rows={rows} references={all_refs['references']} "
                   f"donor={all_refs['donor_once_per_descriptor']} payload={local['stored']} "
                   f"blocks={(rows+255)//256}")
    require(len(results) == 73, "incomplete transfer transcript")
    return results


def reconstruct(source, rows):
    by_rank, order, masks, journal = load(source, rows)
    cache, scans, plans = {}, {}, {}
    for arm, name in enumerate(("inline", *PRICES), start=-1):
        # Two arms using exactly the same descriptor ranks have the same
        # sizes and schedules. Only their output prices can differ.
        signature = tuple(m for m in sorted(masks) if arm >= 0 and (m >> arm) & 1)
        if signature not in cache:
            sizes = widths(by_rank, arm)
            candidates = {0: (CAP, original(order, sizes), 0)}
            for limit in (1, 2, 4, 8, 16, 32):
                candidates[limit] = schedule(order, by_rank, sizes, limit)
            cache[signature] = work(by_rank, sizes), candidates
            del sizes
        scans[name], plans[name] = cache[signature]
    return dict(rows=rows, journal=journal, scans=scans,
                masks={str(k): masks[k] for k in sorted(masks)},
                distinct_placements=len(cache), compact_array_bytes=len(order)*14,
                records=lines(scans, plans, rows))


def authenticate(report, receipt):
    from buffer_audit import check
    expected = json.loads(receipt.read_bytes())
    _, transcript = check(expected)
    require(expected["snapshot"]["rows"] == report["rows"]
            and all(value == expected["journal"][key] for key, value in report["journal"].items())
            and transcript == report["records"], "different snapshot or counter transcript")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("--rows", type=int, default=WD_ROWS)
    parser.add_argument("--receipt", type=Path)
    dest = parser.add_mutually_exclusive_group(required=True)
    dest.add_argument("--record", type=Path)
    dest.add_argument("--verify", type=Path)
    args = parser.parse_args()
    output = reconstruct(args.source, args.rows)
    if args.receipt:
        authenticate(output, args.receipt)
    if args.record:
        with args.record.open("x") as f:
            json.dump(output, f, indent=2)
    else:
        require(output == json.loads(args.verify.read_bytes()), "transfer report changed")
    print("frames", output["journal"]["raw"]["bytes"]//8, "checked", len(output["records"]))
