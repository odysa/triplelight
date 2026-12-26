"""Independent FIFO and prefix-price oracle for synthetic positive-length demands."""

from collections import Counter, defaultdict, deque
from hashlib import sha256
import json
from math import isqrt
import re


POLICY = {
    7: ("union-paired", "union-meeting"),
    8: ("union-watermark", "union-watermark-meeting"),
    10: ("union-balance", "union-balance-meeting"),
    11: ("union-harmonic", "union-harmonic-meeting"),
    13: ("union-ceiling-meeting",),
    14: ("union-online-meeting",),
    15: ("union-posting-meeting",),
}
VERSIONS = {
    "price-panel-1": (7, 8, 10, 11),
    "price-cap-1": (11, 13),
    "price-online-1": (13, 14, 15),
}
SIZE = {
    "price-panel-1": (995, 54, 104),
    "price-cap-1": (1010, 30, 68),
    "price-online-1": (1071, 42, 104),
}
CLOCK_FIELDS = ("watermark_", "balance_", "harmonic_", "ceiling_", "online_", "posting_")
IRI = re.compile(rb"<urn:mh:[a-zA-Z0-9_-]+>")


def expect(ok, why):
    if not ok:
        raise ValueError(why)


def unpack(items):
    obj = dict(items)
    expect(len(obj) == len(items), "duplicate JSON key")
    return obj


def load(data):
    def reject_nonfinite(value):
        raise ValueError(f"non-finite number {value}")

    return json.loads(data, object_pairs_hook=unpack, parse_constant=reject_nonfinite)


def encode(data):
    return json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False).encode()


def same(got, want, name):
    if encode(got) != encode(want):
        raise ValueError(f"{name} got {str(got)[:150]}, expected {str(want)[:150]}")


def subset(got, want, name):
    for key, value in want.items():
        same(got[key], value, name + "." + key)


def digest(data):
    return sha256(data).hexdigest()


def parse_graph(data):
    triples, terms = set(), set()
    for line in data.splitlines():
        s, p, t, stop = line.split(b" ")
        expect(stop == b"." and all(map(IRI.fullmatch, (s, p, t))), "non-fixture N-Triples")
        expect(p in (b"<urn:mh:shared>", b"<urn:mh:apart>"), "unknown predicate")
        expect((s, p, t) not in triples, "duplicate triple")
        triples.add((s, p, t))
        terms.update((s, p, t))
    ids = {term: (1 << 60) + n for n, term in enumerate(sorted(terms))}
    outgoing, incoming = defaultdict(list), defaultdict(list)
    for s, p, t in sorted(triples):
        if p == b"<urn:mh:shared>":
            outgoing[ids[s]].append(ids[t])
            incoming[ids[t]].append(ids[s])
    return dict(outgoing), dict(incoming), {v: k for k, v in ids.items()}


def walk(graph, seed):
    """Ordinary full FIFO in posting order, independent of racing and owner skips."""
    agenda, reached = [seed], {seed}
    for head in agenda:
        for v in graph.get(head, ()):
            yield head, v
            if v not in reached:
                reached.add(v)
                agenda.append(v)
        yield head, None


def prices(graph, opposite, roots, goal, meeting):
    """Enumerate the useful integer reverse cutoffs and explicitly union their paid cells."""
    back = list(walk(opposite, goal))
    rank = {}
    for i, (_, vertex) in enumerate(back, 1):
        if vertex is not None:
            rank.setdefault(vertex, i)
    publishers = set(roots) - rank.keys() - {goal}
    streams = {x: list(walk(graph, x)) for x in roots}
    old = set()
    fixed = {}
    for x in roots:
        fixed[x] = [(h, y) for h, y in streams[x] if h not in old]
        if x in publishers:
            old.update(h for h, _ in streams[x])
    closure = sum(1 + len(graph.get(h, ())) for h in old)
    end = len(back)
    best = {key: [end, end] for key in ("fixed", "reordered", "distinct")}
    boundaries = {0}
    for x, tape in fixed.items():
        if x in rank:
            boundaries.add(rank[x])
        if meeting:
            boundaries.update(rank[v] for _, v in tape if v in rank)
    for r in sorted(boundaries):
        charged, reordered, cells = r, r + closure, set()
        for x, tape in fixed.items():
            if rank.get(x, end) <= r:
                continue
            for h, y in tape:
                charged += 1
                reordered += h not in old
                cells.add((h, y))
                if y == goal or (meeting and rank.get(y, end) <= r):
                    break
        for name, cost in (
            ("fixed", charged),
            ("reordered", reordered),
            ("distinct", r + len(cells)),
        ):
            best[name] = min(best[name], [cost, r])
    return dict(best, opposite_end=end, union_vertices=len(old), closure_cost=closure), set(rank)


class Cursor:
    """One FIFO. Initial seeds have no positive path until a real arrival."""

    def __init__(self, graph, root):
        self.graph, self.root = graph, root
        self.pending, self.arrived = deque([root]), set()
        self.offset = self.paid = 0

    def cell(self):
        head = self.pending[0]
        return head, self.graph[head][self.offset - 1] if self.offset else None

    def pull(self):
        neighbors = self.graph.get(self.pending[0], ())
        self.paid += 1
        if self.offset == len(neighbors):
            self.pending.popleft()
            self.offset = 0
            return None
        y = neighbors[self.offset]
        self.offset += 1
        if y != self.root and y not in self.arrived:
            self.pending.append(y)
        self.arrived.add(y)
        return y


def bound(work, optimum, m):
    expect(work >= optimum > 0, "reported work below optimum")
    return (work - optimum) ** 2 <= m * optimum**2


def table_bytes(entries):
    """Logical 16-byte entries plus 32-bit slots under 3/4 occupancy."""
    if not entries:
        return 0
    minimum = (4 * entries + 2) // 3
    slots = max(8, 1 << (minimum - 1).bit_length())
    return 4 * slots + 16 * max(4, 1 << (entries - 1).bit_length())


def replay(graph, opposite, tape, version, policy, side, *, steps=None):
    expect(policy in POLICY[version] and side in ("forward", "reverse"), "unregistered mode")
    reverse, meeting = side == "reverse", policy.endswith("-meeting")
    tag = {7: "", 8: "", 10: "balance", 11: "harmonic", 13: "ceiling", 14: "online", 15: "online"}[
        version
    ]
    header = dict(
        v=version,
        strategy=policy + "-" + side,
        plus=True,
        inverse=reverse,
        predicate_known=True,
        zero=[],
    )
    fields = header.keys() | {"pairs", "events", "skips", "decisions"}
    if version == 10:
        fields.update(("balance_m", "balance_s"))
    if version >= 13:
        fields.add(tag + "_m")
    same(sorted(tape), sorted(fields), "tape schema")
    subset(tape, header, "header")
    for name in ("pairs", "events", "skips", "decisions"):
        expect(type(tape[name]) is list, "invalid tape." + name)
    pairs = tape["pairs"]
    expect(
        pairs
        and all(type(p) is list and len(p) == 2 and all(type(x) is int for x in p) for p in pairs),
        "invalid pair terms",
    )
    roots, goals = zip(*(p[::-1] if reverse else p for p in pairs))
    goal = goals[0]
    expect(len(set(roots)) == len(pairs) and set(goals) == {goal}, "invalid common goal")
    optimum, reachable = prices(graph, opposite, roots, goal, meeting)
    positions = Counter()

    def consume(name, want):
        i = positions[name]
        expect(i < len(tape[name]), f"missing {name}[{i}]")
        same(tape[name][i], want, f"{name}[{i}]")
        positions[name] += 1

    met = dict(
        certificate_roots=0,
        composed_roots=0,
        redundant_roots=0,
        pending_skips=0,
        positive_after_skip=0,
        sealed=0,
    )
    far = Cursor(opposite, goal)
    cells, owners, denied = set(), {}, []
    f = idle = repeats = paid = edges = visits = extensions = 0
    m = len(roots)
    stride = isqrt(m - 1) + 1
    if version == 10:
        subset(tape, dict(balance_m=m, balance_s=stride), "balance census")
    for x, pair in zip(roots, pairs):
        near = Cursor(graph, x)
        physical = [("f", far), ("r", near)] if reverse else [("f", near), ("r", far)]
        used = False
        extended = set()
        while True:
            if pair[1] in physical[0][1].arrived:
                reason = "forward"
                break
            if pair[0] in physical[1][1].arrived:
                reason = "reverse"
                break
            if not near.pending or not far.pending:
                reason = "seal" if used and not near.pending else "exhaust"
                break
            if meeting and not near.arrived.isdisjoint(far.arrived):
                reason = "meet"
                break
            head, previous = cell = near.cell()
            if previous is None and head in owners:
                near.pending.popleft()
                pending = int(bool(near.pending))
                consume("skips", [f, *pair, head, owners[head], pending])
                met["pending_skips"] += pending
                used = True
                continue

            f += 1
            paid += near.paid == 0
            visits += previous is None
            fresh = cell not in cells
            cells.add(cell)
            if fresh and head not in extended:
                extended.add(head)
                extensions += 1
            u, r = len(cells), far.paid
            if version >= 14:
                m = paid
            if version == 7:
                request = True
            elif version == 8:
                request = fresh
            elif version == 10:
                request = r < u or stride * r < f
            else:
                request = r * (r + 1) < f * u
            blocked = version >= 13 and request and (r + 1) ** 2 > m * u**2
            buy = request and not blocked
            if blocked:
                denied.append(f)
            if steps is not None:
                steps.append(
                    dict(
                        F=f,
                        U=u,
                        R_before=r,
                        paid_roots=paid,
                        root=x,
                        events_index=positions["events"],
                        selected_cell=cell,
                        fresh=fresh,
                        requested=request,
                        blocked=blocked,
                        opposite_cell=far.cell() if buy else None,
                    )
                )
            idle += fresh and not buy
            repeats += buy and not fresh
            for direction, cursor in physical:
                if cursor is far and not buy:
                    continue
                y = cursor.pull()
                edges += y is not None
                consume(
                    "events", [f, *pair, direction, cursor.root, cursor.paid, y, not cursor.pending]
                )
            r = far.paid
            expect(f <= paid * u and u <= r <= f and r == u + repeats - idle, "prefix prices")
            if version == 8:
                expect(r == u and idle == repeats == 0, "watermark prefix")
            if version == 10:
                expect(r == max(u, (f + stride - 1) // stride), "balance prefix")
            if version >= 11:
                expect(r * (r - 1) < f * u, "product prefix")
            if version >= 13:
                expect(r * r <= m * u * u, "cap prefix")

        answer = x in reachable
        same(reason in ("forward", "reverse", "meet"), answer, "reachability")
        consume("decisions", [f, *pair, reason, answer])
        met["positive_after_skip"] += used and answer
        met["sealed"] += reason == "seal"
        if not answer and not near.pending and x != goal:
            was = len(owners)
            for h in near.arrived | {x}:
                owners.setdefault(h, x)
            grew = len(owners) > was
            met["certificate_roots"] += grew
            met["composed_roots"] += grew and used
            met["redundant_roots"] += not grew

    for name in ("events", "skips", "decisions"):
        same(positions[name], len(tape[name]), "unconsumed " + name)
    r, u = far.paid, len(cells)
    met.update(
        events=f + r,
        rounds=f,
        edges=edges,
        counts=0,
        seeks=f + r,
        list_ends=f + r - edges,
        skipped_vertices=positions["skips"],
        union_vertices=len(owners),
    )
    heads = len({h for h, _ in cells})
    if version >= 8:
        met.update(
            watermark_misses=u,
            watermark_hits=f - u,
            watermark_entries=heads,
            watermark_bytes=table_bytes(heads),
            union_bytes=table_bytes(len(owners)),
        )
    if version >= 10:
        counters = dict(f=f, u=u, r=r, idle_fresh=idle, paid_repeat=repeats)
        if version == 10:
            counters.update(m=m, s=stride)
        if version >= 13:
            same(tape[tag + "_m"], m, "cap parameter")
            counters.update(m=m, blocked=len(denied))
        met.update({tag + "_" + k: v for k, v in counters.items()})
    if version == 15:
        met.update(posting_visits=visits, posting_commits=visits, posting_extensions=extensions)
    work = dict(
        F=f,
        U=u,
        R=r,
        charged=f + r,
        distinct=u + r,
        idle_fresh=idle,
        paid_repeat=repeats,
        blocked_at=denied,
        declared_roots=len(roots),
        paid_roots=paid,
    )
    if version >= 13:
        work["cap_m"] = m
    fixed, reordered, unique = [optimum[k][0] for k in ("fixed", "reordered", "distinct")]
    expect(fixed >= reordered >= unique > 0, "nested comparator classes")
    factor_m = {7: 1, 8: 1, 10: stride**2}.get(version, m)
    fits = dict(charged=bound(f + r, fixed, factor_m), distinct=bound(u + r, unique, factor_m))
    if version == 7:
        expect(fits["charged"], "paired vs fixed bound")
    elif version == 8:
        expect(fits["distinct"], "watermark vs distinct bound")
    elif version == 10:
        expect(all(fits.values()), "balance bounds")
    elif version >= 13:
        expect(meeting and all(fits.values()), "capped product bound")
    return dict(
        work=work,
        optimum=optimum,
        meter=met,
        posting_heads=heads,
        visits=visits,
        extensions=extensions,
        factor_m=factor_m,
        within_one_plus_sqrt=fits,
        reasons=dict(Counter(row[3] for row in tape["decisions"])),
    )


def fingerprints(graph, tape):
    """Preserve all evidence fields except the validated version and strategy."""
    outgoing, incoming, labels = graph
    numeric = {k: v for k, v in tape.items() if k not in ("v", "strategy")}
    named = numeric.copy()
    for section, term_columns in (
        ("pairs", (0, 1)),
        ("events", (1, 2, 4, 6)),
        ("decisions", (1, 2)),
        ("skips", (1, 2, 3, 4)),
    ):
        named[section] = [
            [
                labels[v].decode("ascii") if i in term_columns and v is not None else v
                for i, v in enumerate(row)
            ]
            for row in tape[section]
        ]
    # Compare every vertex and shared arc of every weak component containing a demand.
    members = {v for pair in tape["pairs"] for v in pair}
    pending = list(members)
    for u in pending:
        for index in (outgoing, incoming):
            for v in index.get(u, ()):
                if v not in members:
                    pending.append(v)
                    members.add(v)
    component = [
        [labels[u].decode("ascii"), [labels[v].decode("ascii") for v in outgoing.get(u, ())]]
        for u in sorted(members)
    ]
    return dict(
        numeric_sha256=digest(encode(numeric)),
        named_sha256=digest(encode(named)),
        component_sha256=digest(encode(component)),
    )


def check_meter(log, met, name):
    subset(log, met, name)
    extra = {k for k in log if k.startswith(CLOCK_FIELDS)} - met.keys()
    expect(not extra, f"{name} unexpected clock counters {sorted(extra)}")
