"""Matched graph pairs. Only the path predicate and its edge support change."""

from collections import Counter
from dataclasses import dataclass
from hashlib import sha256

from truth import require

PROFILES = ("ridge", "fold", "dense", "knot", "flat", "guard", "edge", "tile", "reset", "lex")
SPELL = dict(
    ridge="t", fold="s", dense="i", knot="r", flat="t", guard="i", edge="r", tile="s", reset="t", lex="r"
)


def ns(profile):
    return "urn:ox:" + profile[0] + profile[-1] + ":"


def sha(raw):
    return sha256(raw).hexdigest()


def compact(profile):
    """Outer (g,h,copies), inner (a,b,copies), edge support and optional crossing."""
    if profile == "knot":
        left = [(g, h, 3 if g else 1) for g in range(2) for h in range(3)]
        right = [(0, b, 1) for b in (0, 0, 1, 2, 4)] + [(1, b, 1) for b in (0, 1)]
        # The last group enables columns 0,1,3 with labels b=0,0,2.
        # Equal columns must be pooled, the inactive b=1 skipped.
        links = {(0, 0), (0, 1), (1, 1), (1, 2), (1, 3), (2, 4), (1, 5), (2, 6), (3, 1), (4, 0), (5, 3)}
        swap = (4, 0, 5, 3)
    elif profile in ("edge", "lex"):
        left = [(g, i, 1) for g in range(2) for i in range(128)]
        right = [(j // 64, j % 64, 1) for j in range(128)]
        links = {(x, x % 128) for x in range(256)}
        swap = (254, 126, 255, 127) if profile == "edge" else None
    elif profile in ("flat", "tile", "reset"):
        left = [(g, g if profile == "flat" else i, 1 + i) for g in range(2) for i in range(2)]
        right = [(a, b, 1) for a in range(2) for b in range(3)]
        links = {(x, y) for x in range(4) for y in range(6) if profile != "reset" or (x % 2) != (y // 3)}
        swap = None
    else:
        require(profile == "guard", "unknown profile")
        left = [(g, h, 2) for g in range(2) for h in range(2)]
        right = [(i // 64, i % 64, 1) for i in range(129)]
        links = {(2 * (j % 2) + int(j % 64 >= 32), j) for j in range(129)}
        swap = None
    return left, right, links, swap


def larger(profile):
    fold = profile == "fold"
    width, tiers = {"fold": (16, 4), "ridge": (8, 8), "dense": (9, 8)}[profile]
    left = []
    for g in range(8):
        for h in range(width):
            if fold:
                left.append((g, h, 1 + 2 * g))
            elif profile == "ridge":
                left.append((g, h, 16))
            else:
                left.append((g, int(h == 8), 3))
    right = [(a, b, 2 if fold else 1) for a in range(tiers) for b in range(16)]
    links = set()
    for g in range(8):
        for y, (_, b, _) in enumerate(right):
            if fold:
                owners = [b]
            elif profile == "ridge":
                owners = [6 if b == 14 else b // 2]
            else:
                owners = range(8 if b < 6 else 7) if b < 14 else [b - 7]
            for i in owners:
                links.add((g * width + i, y))
    # Exactly one strict inversion. These are the last two columns in the
    # last tier of the last g. Fold duplicates both columns via witnesses.
    swap = len(left) - 2, len(right) - 2, len(left) - 1, len(right) - 1
    return left, right, links, swap


def shifted(links, swap):
    x, y, u, v = swap
    update = {(x, v), (u, y)}
    remove = {(x, y), (u, v)}
    require(remove <= links and links.isdisjoint(update), "invalid switch")
    result = (links - remove) | update
    for i in (0, 1):
        require(Counter(t[i] for t in result) == Counter(t[i] for t in links), "changed endpoint degrees")
    return result


def triples(profile):
    base = ns(profile)
    left, right, links, swap = larger(profile) if profile in PROFILES[:3] else compact(profile)
    require(len(left) != len(right), "ambiguous physical direction")
    # Fold uses the endpoint as h. Reclaim one atom for a second witness.
    fold = profile == "fold"
    xs = [
        base + (f"x{h:02d}g{g}" if fold else f"x{(17 * i + 1) % len(left):03d}")
        for i, (g, h, _) in enumerate(left)
    ]
    ys = [base + f"y{(19 * j + 3) % len(right):03d}" for j in range(len(right))]
    require(len(set(xs)) == len(left) and len(set(ys)) == len(right), "endpoint permutation")
    yield base + "k", base + "kind", base + "scope"
    for x, (g, h, n) in zip(xs, left, strict=True):
        yield base + "k", base + "left", x
        yield x, base + "group", base + f"g{g:02d}"
        if not fold:
            yield x, base + "height", base + (f"h{h:03d}" if profile == "edge" else f"h{h:02d}")
        for i in range(n):
            yield x, base + "note", base + f"w{i:02d}"
    for y, (a, b, n) in zip(ys, right, strict=True):
        yield base + "k", base + "right", y
        yield y, base + "tier", base + f"a{a:02d}"
        yield y, base + "value", base + f"b{b:02d}"
        if fold:
            for i in range(n):
                yield y, base + "proof", base + f"v{i:02d}"
    alternatives = [links, shifted(links, swap)] if swap else [links]
    if profile == "knot":
        # Invert assignments of two equal visible columns while keeping
        # every endpoint degree, tie multiset and answer fixed.
        alternatives.append(shifted(alternatives[1], (3, 1, 5, 0)))
    for variant, cells in enumerate(alternatives):
        edges = {(xs[x], ys[y]) for x, y in cells}
        if profile == "knot":
            # A direct walk, two-hop walk and cycle for one endpoint pair.
            relay = base + "relay"
            edges.update({(xs[0], relay), (relay, relay), (relay, ys[0])})
        for x, y in sorted(edges):
            if SPELL[profile] in ("s", "r"):
                x, y = y, x
            yield x, base + f"p{variant}", y


def graph_bytes():
    triples_all = [row for name in PROFILES for row in triples(name)]
    require(len(set(triples_all)) == len(triples_all), "repeated RDF triple")
    lines = [f"<{s}> <{p}> <{o}> .\n" for s, p, o in triples_all]
    return "".join(sorted(lines, key=lambda t: sha(t.encode("ascii")))).encode("ascii")


@dataclass(frozen=True)
class Case:
    profile: str
    suffix: str
    category: str
    variant: int = 0
    order: str = "gahb"  # upper case denotes descending
    columns: str = "gab"
    page: tuple | None = None  # offset, limit
    timed: bool = False

    @property
    def name(self):
        return self.profile + self.suffix

    def text(self):
        profile = self.profile
        base = ns(profile)
        p = f"<{base}p{self.variant}>"
        path = {"t": f"?x {p}+ ?y", "s": f"?y {p}+ ?x", "i": f"?y ^{p}+ ?x", "r": f"?x ^{p}+ ?y"}[
            SPELL[profile]
        ]
        fold = profile == "fold"
        atoms = [
            f"?k <{base}kind> <{base}scope>",
            f"?k <{base}left> ?x",
            f"?x <{base}group> ?g",
            f"?x <{base}note> ?w",
            f"?k <{base}right> ?y",
            f"?y <{base}tier> ?a",
            f"?y <{base}value> ?b",
            f"?y <{base}proof> ?v" if fold else f"?x <{base}height> ?h",
            path,
        ]

        def label(c):
            return "?x" if fold and c.lower() == "h" else "?" + c.lower()

        shown = " ".join(map(label, self.columns))
        order = " ".join(f"DESC({label(c)})" if c.isupper() else label(c) for c in self.order)
        suffix = f" LIMIT {self.page[1]} OFFSET {self.page[0]}" if self.page else ""
        return "SELECT " + shown + " WHERE { " + " . ".join(atoms) + " . } ORDER BY " + order + suffix


def requests():
    for profile in PROFILES[:4]:
        yield Case(profile, "ok", "admit", timed=profile != "knot")
        yield Case(profile, "late", "cross", 1, timed=profile != "knot")
    for profile in ("ridge", "fold"):
        yield Case(profile, "back", "admit", order="GAHB")
        yield Case(profile, "early", "cross", order="gaHb")
    yield Case("edge", "ok", "admit")
    yield Case("edge", "late", "cross", 1)
    yield Case("lex", "trap", "cross")
    yield Case("reset", "ok", "admit")
    yield Case("tile", "full", "cross")
    yield Case("knot", "twin", "cross", 2)
    yield Case("knot", "rev", "admit", order="gaHB")
    yield Case("knot", "right", "cross", order="gahB")
    yield Case("knot", "only", "admit", columns="b")
    yield Case("knot", "ag", "admit", order="Gahb", columns="ba")
    yield Case("knot", "bg", "admit", order="gAhb", columns="bg")
    yield Case("knot", "show", "exposed", columns="ahbg")
    yield Case("knot", "hide", "visible", 1, columns="ag")
    yield Case("knot", "group", "visible", 1, order="ghab")
    yield Case("knot", "three", "visible", 1, order="gah", columns="ga")
    yield Case("flat", "same", "visible")
    yield Case("guard", "wide", "capacity")
    # Windows cross duplicates, the delayed inversion and end-of-stream.
    yield Case("knot", "dup", "page", page=(9, 6))
    yield Case("knot", "flip", "page", 1, page=(9, 6))
    yield Case("knot", "empty", "page", 1, page=(17, 3))
    yield Case("ridge", "win", "page", page=(16349, 9))
    yield Case("ridge", "inv", "page", 1, page=(16349, 9))
    yield Case("fold", "dup", "page", 1, page=(8129, 9))
    yield Case("fold", "tail", "page", 1, page=(8189, 11))
