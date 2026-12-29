"""Small synthetic model. Each packed body or page is one integer."""

from itertools import accumulate
from struct import pack


def words(*items):
    return pack(f"<{len(items)}Q", *items)


def packed(items, low=None, width=None):
    base = min(items, default=0) if low is None else low
    if width is None:
        width = (max(items, default=base) - base).bit_length()
    bits = sum((value - base) << (i * width) for i, value in enumerate(items))
    size = 8 * ((width * len(items) + 63) // 64)
    return words(len(items), base, width) + bits.to_bytes(size, "little")


def sequence(items):
    if len(items) < 2 or any(v != items[0] + i for i, v in enumerate(items)):
        raise ValueError("invalid sequence fixture")
    return words(len(items), items[0], 65)


def paged(items, shift=6, slopes=None):
    """The optional slope list can force intentionally suboptimal predictors."""
    body = bytearray()
    directory = bytearray()
    span = 2 ** shift
    for first in range(0, len(items), span):
        values = items[first:first + span]
        if slopes is None:
            slope = int(all(v >= i for i, v in enumerate(values)))
        else:
            slope = slopes[first // span]
        residuals = [v - slope * i for i, v in enumerate(values)]
        base = min(residuals)
        width = (max(residuals) - base).bit_length()
        meta = (len(body) // 8) * 256 + slope * 128 + width
        directory.extend(words(base, meta))
        body.extend(packed(residuals)[24:])
    return words(len(items), len(body) // 8, 128 + shift) + directory + body


def mixed(items):
    if not items:
        return packed(items)
    if len(items) > 1 and all(v == items[0] + i for i, v in enumerate(items)):
        return sequence(items)
    return paged(items)


def side(bags):
    pairs = sorted((term, i) for i, bag in enumerate(bags) for term in bag)
    labels = [i for _, i in pairs]
    inverse = sorted(range(len(labels)), key=labels.__getitem__)
    return [
        [term for term, _ in pairs],
        labels,
        list(accumulate(map(len, bags))),
        [] if labels == sorted(labels) else inverse,
    ]


def section(p, mode, subjects, objects):
    rows = sum(len(s) * len(o) for s, o in zip(subjects, objects, strict=True))
    return [[p, rows, len(subjects), mode], side(subjects) + side(objects)]


def image(*sections, policy=None):
    text = (b"TLRECT01" if policy is None else b"TLRECT02") + words(len(sections), sum(h[1] for h, _ in sections))
    for header, columns in sections:
        text += words(*header)
        for values in columns:
            text += (policy or packed)(values)
    return text


def encode(rows, modes, reverse=False, policy=None):
    sections = []
    for p in sorted({p for _, p, _ in rows}):
        mode = modes[p]
        neighborhoods = {}
        for s, pred, o in rows:
            if p == pred:
                key, neighbor = (s, o) if mode < 2 else (o, s)
                neighborhoods.setdefault(key, set()).add(neighbor)
        ordered = sorted(neighborhoods, reverse=reverse)
        if mode in (1, 2):
            classes = {}
            for anchor in ordered:
                key = frozenset(neighborhoods[anchor])
                classes.setdefault(key, []).append(anchor)
            anchors = list(classes.values())
            neighbors = list(classes)
        else:
            anchors = [[term] for term in ordered]
            neighbors = [neighborhoods[term] for term in ordered]
        s, o = (anchors, neighbors) if mode < 2 else (neighbors, anchors)
        sections.append(section(p, mode, s, o))
    return image(*sections, policy=policy)


def ordered(rows, name):
    """Sort physical fields through explicit projection from source triples."""
    projected = []
    for s, p, o in rows:
        triple = {"S": s, "P": p, "O": o}
        projected.append(tuple(triple[k] for k in name))
    return sorted(projected)


def records(rows, name):
    return b"".join(words(*r) for r in ordered(rows, name))
