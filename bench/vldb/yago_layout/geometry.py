"""Offline eligibility and charging for 256-row POS blocks backed by one or two OSP frames."""

from array import array
from collections import Counter
from hashlib import sha256

from terms import DUMPS, reference, require
from positive_packets import SPO
from verify_frames import BLOCK, REFERENCE


def v5_bytes(block):
    """Recompute the byte-price ceiling even when the selected encoding is adaptive."""
    p, o, s = zip(*block)
    gaps = max((b - a for a, b in zip(p, p[1:])), default=0)
    widths = [gaps.bit_length()]
    for column in (o, s):
        folded = [((v << 4) & ((1 << 64) - 1)) | (v >> 60) for v in column]
        widths.append(min(max(column) - min(column), max(folded) - min(folded)).bit_length())
    return 27 + sum((w * len(block) + 7) // 8 for w in widths)


def logical(rows):
    """Stable single-column sorts give PSO, OSP and POS and the exact POS-to-OSP rank map."""
    def prove(index, order):
        proof = sha256()
        for i in index:
            a, b, c = rows[i]
            proof.update(SPO.pack(*order(a, b, c)))
        return proof.hexdigest()

    index = range(len(rows))
    hashes = dict(pso=prove(sorted(index, key=lambda i: rows[i][1]), lambda s, p, o: (p, s, o)))
    osp = sorted(index, key=lambda i: rows[i][2])
    hashes["osp"] = prove(osp, lambda s, p, o: (o, s, p))
    inverse = array("I", [0]) * len(rows)
    for i, j in enumerate(osp):
        inverse[j] = i
    osp.sort(key=lambda i: rows[i][1])
    hashes["pos"] = prove(osp, lambda s, p, o: (p, o, s))
    contiguous = []
    for i in range(0, len(rows), BLOCK):
        pos = osp[i:i + BLOCK]
        first = inverse[pos[0]]
        if all(inverse[j] == first + offset for offset, j in enumerate(pos)):
            block = [(rows[j][1], rows[j][2], rows[j][0]) for j in pos]
            contiguous.append([i // BLOCK, first, len(pos), v5_bytes(block)])
    return dict(hashes=hashes, intervals=contiguous, rows=len(rows))


def graph(panel, scale, packets):
    words, rows = reference(panel, scale, packets)
    target = logical(rows)
    target["hashes"]["spo"] = DUMPS[scale]
    target["terms"] = len(words)
    return words, target


def selection(intervals, lengths, debit):
    """Yield exact candidate costs and refusal reasons. None removes the call and byte gate."""
    for rank, start, n, ceiling in intervals:
        first, skip = divmod(start, BLOCK)
        last = first + int(skip + n > BLOCK)
        require(last < len(lengths), "missing OSP donor")
        donors = list(range(first, last + 1))
        read = sum(lengths[j] for j in donors)
        price = read + REFERENCE.size
        if debit is None:
            reason = "selected"
        elif price + debit > 27 + 24 * n:
            reason = "raw_cap"
        elif price > ceiling:
            reason = "donor_charge"
        elif price + debit > ceiling:
            reason = "call_charge"
        else:
            reason = "selected"
        yield rank, start, n, donors, reason


def projected(target, lengths, expected, debit):
    reasons, usage = Counter(), Counter()
    rows = 0
    refs = {}
    for rank, start, n, donors, reason in selection(target["intervals"], lengths, debit):
        reasons[reason] += 1
        if reason == "selected":
            refs[str(rank)] = start
            usage.update(donors)
            rows += n
    require(refs == expected, "observed references differ from offline selection")
    reasons["non_contiguous"] = len(lengths) - len(target["intervals"])
    touches = sum(usage.values())
    unique = sum(lengths[j] for j in usage)
    billed = sum(lengths[j] * n for j, n in usage.items())
    return dict(reasons=reasons, rows=rows, references=len(refs), touches=touches, unique=len(usage),
                repeated_touches=touches-len(usage), donor_bytes=billed, distinct_donor_bytes=unique,
                repeated_bytes=billed-unique, overlap={str(k): v for k, v in Counter(usage.values()).items()})
