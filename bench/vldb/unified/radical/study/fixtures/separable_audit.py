"""Verify translated packets by reconstructing their role streams from source rows."""
from collections import Counter
from itertools import permutations
from operator import itemgetter
import struct

from separable_wire import AXES, ROLES, require
from translated_mask import cover, direct, solve

KEYS = tuple(itemgetter(*order) for order in permutations(AXES))
MODES = ("greedy", "anchors", "optimal", "leading", "leading-anchors", "leading-optimal")


def length(bits, n):
    return (bits*n+7)//8


def dense(mask, x):
    """Project by iterating the omitted positions. Skip a contiguous suffix."""
    out, i = 0, 0
    while mask:
        unit = mask & -mask
        if x & unit:
            out |= 1 << i
        mask ^= unit
        i += 1
    return out


def role(data, field, pos, header, rows, spans, axis, mode, sample, report):
    name = ROLES[axis]
    base, starts = struct.unpack_from("<QQ", data, header)
    values = [r[axis] for r in rows]
    packed = []
    flags = 0
    for lo, hi in spans:
        old = None
        for j, x in enumerate(sorted(values[lo:hi]), lo):
            if old != x:
                flags |= 1 << j
                packed.append(x)
                old = x
    require(flags == starts, "role starts")
    n = len(packed)
    minimum = min(packed)
    span = (max(packed) - minimum).bit_length()
    plain = length(span, n)
    allowed = mode not in ("leading", "greedy")
    eligible = allowed and plain > 8+length(1, n)
    totals = report["translation"]
    if allowed:
        totals["roles"] += 1
        totals["runs"] += n
    compare = plain
    direct_base = minimum
    if eligible:
        totals["anchors"] += 1
        width, shift = direct(packed)
        compare = min(plain, 8+length(width, n))
        direct_base = minimum-shift
    used = field > 64
    require(not used or eligible, "unpaid mask")
    bits = field-64 if used else field
    cost = 8*used + length(bits, n)
    require(cost <= compare and (not used or cost < plain), "objective regression")
    if mode.endswith("anchors"):
        require(compare == cost and (not used or base == direct_base), "anchor selection")
    if mode.endswith("optimal") and eligible:
        totals["searches"] += 1
        if sample:
            w, shift = solve(packed, 64, Counter())
            expected = min(plain, 8+length(w, n))
            require(expected == cost and (not used or minimum-shift == base),
                    "sampled optimum mismatch")
            report["sampling"]["optima"] += 1

    totals["chosen"] += int(used)
    totals["saved"] += plain-cost
    totals["beyond_anchors"] += compare-cost
    report["forest"][name + "_runs"] += n
    report["payload"][name] += cost
    report["payload"][name + "_plain"] += plain
    report["payload"][name + "_masks"] += int(used)
    if used:
        mask = struct.unpack_from("<Q", data, pos)[0]
        pos += 8
        require(base <= minimum and cover(packed, base) == mask and
                mask.bit_count() == bits, "active positions")
        codes = (dense(mask, x-base) for x in packed)
    else:
        require(base == minimum and bits == span, "ordinary projection")
        codes = (x-base for x in packed)
    word = sum(x << (j*bits) for j, x in enumerate(codes))
    end = pos+length(bits, n)
    require(data[pos:end] == word.to_bytes(end-pos, "little"), "packed IDs")
    return end


def rotations(rows, spans, commands, leading, sample, totals):
    """Verify every branch sign and sample exact segment permutations."""
    def visit(a, b, slot):
        if b == a+1:
            return 0
        command = commands[slot]
        if command == 0:
            require(not any(commands[slot:slot+b-a-1]), "hidden branch")
            require(all(x <= y for i in range(a+1, b)
                        for x, y in zip(rows[i-1], rows[i])), "hidden inversion")
            return 0
        m = a+(command & 63)
        require(a < m < b, "empty child")
        left, right = rows[a:m], rows[m:b]
        signs = (False, bool(command & 64), bool(command & 128))
        tied = []
        for k in AXES:
            u, v = [z[k] for z in left], [z[k] for z in right]
            if signs[k]:
                require(min(u) > max(v), "reversal")
                tied.append(None)
            else:
                x, y = max(u), min(v)
                require(x <= y, "nondecrease")
                if x == y and any(signs) and not leading:
                    require(min(u) == max(v), "partial legacy tie")
                tied.append(x if x == y else None)
        swap = []
        for x, y in ((0, 2), (1, 2), (2, 1)):
            if signs[y] and tied[x] is not None:
                lower = sum(r[x] == tied[x] for r in left)
                upper = sum(r[x] == tied[x] for r in right)
                if lower + upper < b-a:
                    totals["partial_" + ROLES[x]] += 1
                    totals["transposed"] += lower+upper
                swap.append((lower, upper))
            else:
                swap.append((0, 0))
        if sample:
            for j, key in enumerate(KEYS):
                p, q = sorted(left, key=key), sorted(right, key=key)
                if signs[j//2]:
                    proposed = q+p
                elif j % 2:
                    take, send = swap[j//2]
                    k = len(p)-take
                    proposed = p[:k] + q[:send] + p[k:] + q[send:]
                else:
                    proposed = p+q
                require(proposed == sorted(rows[a:b], key=key), "merged branch")
            totals["replayed"] += 1
        own = command >> 6
        live = own | visit(a, m, slot+1) | visit(m, b, slot+m-a)
        require(live, "redundant branch")
        totals["live"] += 1
        totals["p_live"] += int(bool(live & 1))
        totals["o_live"] += int(bool(live & 2))
        return live
    for i, (a, b) in enumerate(spans):
        visit(a, b, a-i)


def page(data, rows, mode, sample, report):
    n = len(rows)
    fields = data[:3]
    compact, monotone, single = (v >> 7 for v in fields)
    roots = 1 if single else struct.unpack_from("<Q", data, 3)[0]
    require(roots & 1 and roots < (1 << n) and single == (roots == 1), "roots")
    positions = [i for i in range(n) if roots >> i & 1]
    spans = list(zip(positions, positions[1:]+[n]))
    header = 3 + 8*(1-single)
    pos = header + 48
    for i in AXES:
        pos = role(data, fields[i] & 127, pos, header + 16*i, rows, spans, i,
                   mode, sample, report)
    payload = pos - header - 24
    slots = n-len(spans)
    if compact:
        mask = struct.unpack_from("<Q", data, pos)[0]
        pos += 8
        require(mask < 1 << slots, "occupancy")
    else:
        mask = 0 if monotone else (1 << slots)-1
    require(pos + mask.bit_count() == len(data), "page length")
    raw = iter(data[pos:])
    commands = [next(raw) if mask >> i & 1 else 0 for i in range(slots)]
    active = sum(x != 0 for x in commands)
    require(monotone == (active == 0) and compact == (0 < active < slots-8), "commands")
    require(not compact or active == len(data)-pos, "sparse filler")
    rotations(rows, spans, commands, mode.startswith("leading"), sample, report["branches"])
    report["forest"].update(dict(rows=n, pages=1, packets=len(spans), explicit=active,
                                 single=single, compact=compact, monotone=monotone))
    report["branches"].update(dict(internal=slots, slots=mask.bit_count(),
                                   roots=8*(1-single), occupancy=8*compact))
    report["size"].update(dict(payload=payload, navigation=len(data)-payload-3,
                                framing=3, replicas=0))


def verify(image, source, mode):
    require(mode in MODES, "mode")
    tag = b"TLSG0003" if mode.startswith("leading") else (
        b"TLSG0001" if mode == "greedy" else b"TLSG0002")
    require(image[-8:] == tag, "tag")
    n = struct.unpack_from("<Q", image, len(image)-16)[0]
    require(n*24 == source.stat().st_size, "rows")
    pages = (n + 63)//64
    top = len(image)-16-8*(pages+1)
    directory = struct.unpack_from(f"<{pages+1}Q", image, top)
    require(directory[0] == 0 and directory[-1] == top, "directory")
    report = {field: Counter() for field in
              ("sampling", "translation", "forest", "size", "payload", "branches")}
    report["size"].update(dict(framing=16, navigation=8*(pages+1)))
    previous = None
    with source.open("rb") as stream:
        for i, (lo, hi) in enumerate(zip(directory, directory[1:])):
            rows = list(struct.iter_unpack("<QQQ", stream.read(64*24)))
            require(lo < hi and len(rows) == min(64, n-64*i), "page")
            require(all(a < b for a, b in zip(rows, rows[1:])), "local order")
            require(previous is None or previous < rows[0], "source order")
            previous = rows[-1]
            sample = i % 97 == 0 or i+1 == pages
            report["sampling"]["pages"] += int(sample)
            page(image[lo:hi], rows, mode, sample, report)
    require(sum(report["size"].values()) == len(image), "whole image")
    branches = report["branches"]
    for name in ("live", "p_live", "o_live", "partial_s", "partial_p", "partial_o",
                 "transposed", "replayed"):
        branches[name] += 0
    for role_name in ROLES:
        branches[role_name + "_collapsed"] = branches["internal"]-branches[role_name + "_live"]
    for key in ("anchors", "searches"):
        report["translation"][key] += 0
    report["sampling"]["optima"] += 0
    return report
