"""Frame ownership and credit oracle for one fresh snapshot and four ordered calls."""
from collections import Counter
from fractions import Fraction

from batch_io import physical
from clip_plan import ARMS, schedule
from overlap_clock import Cache
from overlap_price import batches, selective
from role_checks import require
from role_cost import runs
from role_payload_plan import capacity


def shape(names, graph, policy):
    sides = [graph.lists[k] for k in names]
    n = len(sides[0].values)
    require(len(sides[-1].values) > 16*n, "posting route")
    if policy == "cursor" or n < 32:
        return dict(trace=None, asked=0)
    return selective(graph, sides, "off" if policy == "off" else "words")


class Session:
    def __init__(self, graph, members, cache, arm):
        self.arm = arm
        self.graph = graph
        self.members = members
        self.clock = Cache(cache, graph.sizes)
        self.limit = capacity(cache, "pos")
        self.retained = 0
        self.masks = {}
        self.history = {}
        self.pair, self.multi, self.policy, self.mode = ARMS[arm]

    def select(self, name, ranks, stats):
        """All immutable targets use full-prefix identities across changes to the driver's span."""
        if name in self.masks:
            stats["hit"] += 1
            return True
        if self.mode != "immediate":
            require(len(self.history) < 8, "history eviction outside this design")
            past = self.history.get(name)
            if ranks:
                self.history[name] = min(ranks)
            if not ranks or past is None or self.mode == "rank" and past not in ranks:
                stats["deferred"] += 1
                return False
        full = self.graph.lists[name]
        self.clock.request(full.start // 256)
        self.clock.request((full.end - 1) // 256)
        words = (full.values[-1] >> 6) - (full.values[0] >> 6) + 1
        require(512 <= len(full.values) and words <= len(full.values)//2, "dense coverage gate")
        need = 176 + 8 * (words + (len(full.frames()) + 63)//64)
        if need > self.limit//2 or self.retained + stats["paid"] + need > self.limit:
            return False
        self.masks[name] = set()
        self.retained += need
        stats["created"] += 1
        return True

    def physical(self, stats, side, ranks):
        saved = {k for k in sorted(side.edges() & ranks)
                 if self.clock.promote(k[1]) or k[1] in self.clock.reference}
        data = ranks - saved
        counts = physical(side, data, self.graph.sizes)
        stats.update(direct=counts["payload_bytes"], frames=counts["frames"],
                     masked=counts["mask_rows"], decoded=counts["decoded_rows"],
                     boundary=len(saved), boundary_bytes=self.graph.bytes(saved))
        self.clock.counters.update(bytes=counts["payload_bytes"], reads=runs(data))

    def groups(self, source, info):
        return batches(source, *info["domain"], info["single"])

    def direct(self, stats, info, names):
        sides = dict(zip(names, info["projected"], strict=True))
        source = sides[names[0]]
        self.physical(stats, source, source.frames())
        order = list(names[1:])
        previous, selected = {}, {}
        work, eliminated = Counter(), Counter()
        for step, group in enumerate(self.groups(source, info)):
            if step and self.multi != "window":
                first = order[0]
                order.sort(key=lambda t: Fraction(1+eliminated[t], 1+work[t]), reverse=True)
                stats["changes"] += int(first != order[0])
            live = set(group)
            for name in order:
                if not live:
                    break
                side = sides[name]
                ranks = side.words(live)
                work[name] += len(ranks)
                fresh = ranks
                if self.pair == "progressive":
                    if name not in selected:
                        selected[name] = self.select(name, ranks, stats)
                    if selected[name]:
                        fresh = ranks - self.masks[name]
                        self.masks[name].update(fresh)
                elif self.pair == "carry" and ranks:
                    if previous.get(name) == min(ranks):
                        fresh = ranks - {previous[name]}
                    previous[name] = max(ranks)
                if fresh:
                    self.physical(stats, side, fresh)
                stats["visits"] += len(fresh)
                stats["reused"] += len(ranks) - len(fresh)
                # Logical truth comes directly from the generator, even when
                # all physical references were answered by a prior mask.
                after = live & self.members[name]
                eliminated[name] += len(live) - len(after)
                live = after

    def invoke(self, names, info):
        ask = info["asked"]
        disjoint = info["trace"] == {"state": "empty"}
        packed = disjoint or 0 < ask <= self.limit - self.retained
        paid = ask * int(packed)
        info = dict(info, packed=packed, payload=0, calls=0)
        stats = Counter(asked=ask, packed=int(packed), paid=paid, excluded=int(disjoint))
        sides = [self.graph.lists[k] for k in names]
        self.clock.query(sides, self.arm, info)
        if paid:
            self.direct(stats, info, names)
        elif not packed:
            live = set(sides[0].values)
            stats["seeks"] = len(live) + 1
            for name in names[1:]:
                stats["probes"] += len(live)
                live.intersection_update(self.members[name])
        stats.update(self.clock.counters)
        stats.update(resident=self.retained, high=self.retained+paid)
        return {k: v for k, v in stats.items() if v}


def expectations(graph, cases, model=Session):
    members = {name: frozenset(s.values) for name, s in graph.lists.items()}
    known = {}
    rows = []
    for stage, cache, panel, arm, i in schedule():
        if stage != "diagnostic":
            continue
        session = model(graph, members, cache, arm)
        group = []
        for letter in "abab":
            names = tuple(cases[panel][i][letter])
            key = (names, session.policy)
            if key not in known:
                known[key] = shape(names, graph, session.policy)
            group.append(session.invoke(names, known[key]))
        rows.append(group)
    return rows
