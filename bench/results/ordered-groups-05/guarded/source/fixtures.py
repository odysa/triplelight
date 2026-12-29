"""Four held-out profiles and three previously timed controls in disjoint RDF namespaces."""

from dataclasses import dataclass
from hashlib import sha256

from truth import require


def sha(raw):
    return sha256(raw).hexdigest()


PRIMARY = ("stride", "fringe", "single", "tight")
SECONDARY = ("ridge", "fold", "dense")
SPELL = dict(stride="t", fringe="r", single="s", tight="i", ridge="t", fold="s", dense="i")
EXTRA = dict(
    stride="left", fringe="right", single="left", tight="left", ridge="outside", fold="both", dense="outside"
)


def namespace(profile):
    if profile in PRIMARY:
        return "urn:wt:" + profile[:2] + ":"
    return "urn:ox:" + profile[0] + profile[-1] + ":"


def variants(links, swap):
    yield links
    if swap is None:
        return
    x, y, u, v = swap
    remove = {(x, y), (u, v)}
    add = {(x, v), (u, y)}
    require(remove <= links and links.isdisjoint(add), "invalid exchange")
    yield (links - remove) | add


def values(base, n, mixed):
    # In witness-label order. Encounter order can differ in an engine.
    return tuple(base + ((0, 1, 0, 2)[i % 4] if mixed else 0) for i in range(n))


def stride():
    # 4,096 outer occurrences. Some endpoints supply several hidden levels.
    sizes = (1, 3, 8, 24, 64, 96, 158, 158)
    left = [(g, values(3 * i, n, i in (2, 4, 5))) for g in range(8) for i, n in enumerate(sizes)]
    right = [(a, (b,)) for a in range(8) for b in range(16)]
    links = {
        (8 * g + i, 16 * a + 2 * i + (g // 2) % 2)
        for g in range(8)
        for i in range(8)
        for a in range(g % 2, 8, 2)
    }
    return left, right, links, (62, 125, 63, 127)


def fringe():
    # Three positions vary on the left, three other positions on the right.
    # No admitted hit varies on both sides. Repeated projected values can
    # be interrupted by a different value within one inner endpoint.
    left = []
    links = set()
    for g in range(16):
        for i in range(8):
            for j in range(20):
                links.add((len(left), 8 * (j % 4) + i))
                left.append((g, values(3 * i, 2 if i in (0, 1, 4) else 1, True)))
    right = [
        (a, values(3 * i, n, i in (2, 3, 5)))
        for a in range(4)
        for i, n in enumerate((1, 1, 2, 2, 4, 4, 9, 9))
    ]
    return left, right, links, (2539, 30, 2559, 31)


def single():
    # Each producer hit already costs one push. The last tier is shorter.
    left = [(g, (i,)) for g in range(16) for i in range(8) for _ in range(8)]
    right = [(j // 8, (j % 8,)) for j in range(127)]
    links = {(x, 8 * a + h) for x, (_, (h,)) in enumerate(left) for a in range(16) if 8 * a + h < 127}
    return left, right, links, None


def tight():
    # No crossing. The 129th active position alone prevents mask emission.
    sizes = (1, 3, 5, 9, 17, 33, 65, 121) * 2
    left = [(g, (i,) * n) for g in range(8) for i, n in enumerate(sizes)]
    right = [(j // 16, (j % 16,)) for j in range(128)] + [(8, (15,))]
    links = {(16 * g + i, 16 * a + i) for g in range(8) for i in range(16) for a in range(g % 2, 8, 2)}
    links.add((127, 128))
    return left, right, links, None


def controls(profile):
    """The six timed cases from the previous observed-order panel."""
    fold = profile == "fold"
    width, tiers = {"ridge": (8, 8), "fold": (16, 4), "dense": (9, 8)}[profile]
    left = []
    for g in range(8):
        for i in range(width):
            if fold:
                left.append((g, (i,) * (1 + 2 * g)))
            elif profile == "ridge":
                left.append((g, (i,) * 16))
            else:
                left.append((g, (int(i == 8),) * 3))
    right = [(a, (b,) * (2 if fold else 1)) for a in range(tiers) for b in range(16)]
    links = set()
    for g in range(8):
        for y, (_, bs) in enumerate(right):
            b = bs[0]
            if fold:
                owners = [b]
            elif profile == "ridge":
                owners = [6 if b == 14 else b // 2]
            else:
                owners = range(8 if b < 6 else 7) if b < 14 else [b - 7]
            for i in owners:
                links.add((g * width + i, y))
    return left, right, links, (len(left) - 2, len(right) - 2, len(left) - 1, len(right) - 1)


def triples(profile):
    base = namespace(profile)
    extra = EXTRA[profile]
    if profile in PRIMARY:
        left, right, links, swap = dict(stride=stride, fringe=fringe, single=single, tight=tight)[profile]()
    else:
        left, right, links, swap = controls(profile)
    xs = [
        base + (f"x{hs[0]:02d}g{g}" if extra == "both" else f"x{(17 * i + 1) % len(left):03d}")
        for i, (g, hs) in enumerate(left)
    ]
    ys = [base + f"y{(19 * j + 3) % len(right):03d}" for j in range(len(right))]
    require(len(set(xs)) == len(left) and len(set(ys)) == len(right), "endpoint permutation")
    yield base + "k", base + "kind", base + "scope"
    for x, (g, hs) in zip(xs, left, strict=True):
        yield base + "k", base + "left", x
        yield x, base + "group", base + f"g{g:02d}"
        if extra == "outside":
            yield x, base + "height", base + f"h{hs[0]:02d}"
        for i, h in enumerate(hs):
            if extra == "left":
                w = x + f":w{i:03d}"
                yield x, base + "note", w
                yield w, base + "height", base + f"h{h:02d}"
            elif extra == "right":
                yield x, base + "height", base + f"h{h:02d}"
            else:
                yield x, base + "note", base + f"w{i:02d}"
    for y, (a, bs) in zip(ys, right, strict=True):
        yield base + "k", base + "right", y
        yield y, base + "tier", base + f"a{a:02d}"
        if extra != "right":
            yield y, base + "value", base + f"b{bs[0]:02d}"
        for j, b in enumerate(bs):
            if extra == "right":
                v = y + f":v{j:02d}"
                yield y, base + "proof", v
                yield v, base + "value", base + f"b{b:02d}"
            elif extra == "both":
                yield y, base + "proof", base + f"v{j:02d}"
    for variant, cells in enumerate(variants(links, swap)):
        for i, j in cells:
            x, y = xs[i], ys[j]
            if SPELL[profile] in ("s", "r"):
                x, y = y, x
            yield x, base + f"p{variant}", y


def graph_bytes():
    lines = [
        f"<{s}> <{p}> <{o}> .\n".encode("ascii")
        for profile in PRIMARY + SECONDARY
        for s, p, o in triples(profile)
    ]
    require(len(lines) < 100000 and len(lines) == len(set(lines)), "triple count / duplicate")
    return b"".join(sorted(lines, key=sha))


@dataclass(frozen=True)
class Case:
    profile: str
    suffix: str
    category: str
    variant: int = 0

    @property
    def cohort(self):
        return "primary" if self.profile in PRIMARY else "secondary"

    @property
    def name(self):
        return self.profile + self.suffix

    def text(self):
        profile = self.profile
        base = namespace(profile)
        p = f"<{base}p{self.variant}>"
        path = {"t": f"?x {p}+ ?y", "s": f"?y {p}+ ?x", "i": f"?y ^{p}+ ?x", "r": f"?x ^{p}+ ?y"}[
            SPELL[profile]
        ]
        extra = EXTRA[profile]
        atoms = [
            f"?k <{base}kind> <{base}scope>",
            f"?k <{base}left> ?x",
            f"?x <{base}group> ?g",
            f"?x <{base}height> ?h" if extra == "right" else f"?x <{base}note> ?w",
            f"?k <{base}right> ?y",
            f"?y <{base}tier> ?a",
            f"?y <{base}proof> ?v" if extra == "right" else f"?y <{base}value> ?b",
            {
                "left": f"?w <{base}height> ?h",
                "right": f"?v <{base}value> ?b",
                "outside": f"?x <{base}height> ?h",
                "both": f"?y <{base}proof> ?v",
            }[extra],
            path,
        ]
        hidden = "?x" if extra == "both" else "?h"
        return "SELECT ?g ?a ?b WHERE { " + " . ".join(atoms) + f" . }} ORDER BY ?g ?a {hidden} ?b"


def requests():
    for profile in PRIMARY + SECONDARY:
        if profile == "tight":
            yield Case(profile, "wide", "capacity")
        else:
            yield Case(profile, "ok", "admit")
            if profile != "single":
                yield Case(profile, "late", "cross", 1)
