"""An indistinguishable family for decisions after paid source observations."""

from dataclasses import dataclass

from .model import require

WORLDS = ("fan", "chain", "split", "earliest")


@dataclass(frozen=True)
class Instance:
    rows: tuple
    seeds: tuple
    target: int
    tail: tuple
    # Map each switched outgoing row to its unique fragment.
    owner: dict


class Builder:
    def __init__(self, guards):
        self.rows = []
        self.owner = {}
        self.destinations = set()
        self.lower = self.allocate(guards)
        self.from_below = self.allocate(guards)

    def allocate(self, n):
        labels = list(range(len(self.rows), len(self.rows) + n))
        self.rows.extend([] for _ in labels)
        return labels

    def pairs(self, n):
        # Private active source u, private unreachable source u+1.
        return self.allocate(2 * n)[::2]

    def route(self, clone, labels, sink, enabled):
        for u, v in zip(labels, labels[1:]):
            require(not self.rows[u] and not self.rows[u + 1], "reused switch source")
            require(v != sink, "self switch")
            self.owner[u] = self.owner[u + 1] = clone
            self.rows[u].append(v if enabled else sink)
            self.rows[u + 1].append(sink if enabled else v)
            self.destinations.update((sink, v))

    def finish(self, seeds, target, tail):
        higher = self.allocate(len(self.lower))
        from_above = self.allocate(len(self.lower))
        for u in self.owner:
            self.rows[u].extend(self.lower + higher)
        for u in self.from_below + from_above:
            self.rows[u].extend(self.destinations)
        for u, v in zip([target] + tail, tail):
            self.rows[u].append(v)
        rows = tuple(tuple(sorted(row)) for row in self.rows)
        require(all(len(set(row)) == len(row) for row in rows), "duplicate edge")
        return Instance(rows, tuple(seeds), target, tuple(tail), self.owner)


def build(q, clones, length, guards, active=None, phase=None):
    """A dormant reference or one active clone with a hidden continuation."""
    require(q >= 3 and clones > 0 and length >= 0 and guards >= 0, "bad dimensions")
    require(
        (active is phase is None) or (active in range(clones) and phase in WORLDS), "bad active clone"
    )
    b = Builder(guards)
    m = q - 2
    # D sees h_m,...,h_1 before its edge back to A.
    h = [b.pairs(m)[::-1] for _ in range(clones)]
    seeds = b.allocate(q)
    T, A, D = seeds[0], seeds[-2], seeds[-1]
    for s in seeds[1:]:
        b.rows[s].append(T)
    b.rows[D].append(A)
    # Earliest shortcuts must precede v. Fan shortcuts must follow v.
    early = [b.pairs(q) for _ in range(clones)]
    (target,) = b.allocate(1)
    b.rows[D].append(target)
    for i in range(clones):
        (sink,) = b.allocate(1)
        world = phase if active == i else None
        p, y, x = [b.pairs(m) for _ in range(3)]
        b.rows[D].extend(h[i])
        b.rows[A].extend(x)
        for j, s in enumerate(seeds[:-2]):
            b.rows[s].append(p[j])
            b.route(i, [p[j], h[i][j], y[j], x[j]], sink, world == "split")
        b.route(i, x + [target], sink, world == "split")

        b.rows[T].append(early[i][0])
        b.rows[D].extend(early[i][1:])
        b.route(i, early[i] + [target], sink, world == "earliest")
        for rank, s in enumerate(seeds[1:-1], 2):
            path = b.pairs(rank)
            b.rows[s].append(path[0])
            b.route(i, path + [target], sink, world == "earliest")

        for rank, s in enumerate(seeds[1:-1] + [T], 2):
            path = b.pairs(q)
            b.rows[s].append(path[0])
            b.rows[D].extend(path[1 : q + 2 - rank])
            b.route(i, path + [target], sink, world == "fan")

        line = b.pairs(q - 1)
        for s, v in zip(seeds[:-1], line, strict=True):
            b.rows[s].append(v)
        b.route(i, line + [target], sink, world == "chain")
    return b.finish(seeds, target, b.allocate(length))


def goal(q, phase):
    """Expected F, B, A, C pass counts on v and on each unary successor."""
    return dict(fan=[q, 2, q, 2], chain=[1, q, 1, q], split=[2, q, q - 1, q], earliest=[q - 1, q, 1, q])[
        phase
    ]
