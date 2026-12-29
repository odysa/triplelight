"""Project every minimum cut onto the milestone nodes, ignoring auxiliary ties."""

from collections import deque
from dataclasses import dataclass


def expect(ok, message):
    if not ok:
        raise ValueError(message)


def flood(graph, residual, seed, backwards=False, blocked=None):
    """An arc and its reverse use consecutive even and odd indices."""
    seen = bytearray(len(graph.edges))
    seen[seed] = 1
    queue = deque([seed])
    while queue:
        for i in graph.edges[queue.popleft()]:
            v = graph.to[i]
            if not seen[v] and residual[i ^ backwards] and not (blocked and blocked[v]):
                seen[v] = 1
                queue.append(v)
    return seen


@dataclass
class Face:
    source: bytes
    sink: bytes
    classes: tuple
    forces: tuple

    def sides(self, limit):
        """Enumerate forward-closed sets of classes exactly once."""
        todo = [(0, (1 << len(self.classes)) - 1)]
        produced = 0
        while todo:
            keep, available = todo.pop()
            unknown = available ^ keep
            if not unknown:
                produced += 1
                expect(produced <= limit, "projection limit reached")
                side = bytearray(self.source)
                for j, group in enumerate(self.classes):
                    if keep >> j & 1:
                        for v in group:
                            side[v] = 1
                yield side
                continue
            bit = unknown & -unknown
            pred = sum(1 << i for i, mask in enumerate(self.forces) if mask & bit)
            expect(not (keep & pred), "chosen predecessor")
            todo.append((keep, available & ~pred))
            must = self.forces[bit.bit_length() - 1]
            expect(not (must & ~available), "forbidden successor")
            todo.append((keep | must, available))

    def possible(self, role, vertex):
        # Forward prefixes pay on the sink side, reverse on the source side.
        return not (self.source if role == "f" else self.sink)[vertex]

    def describe(self):
        return dict(forced_source=sum(self.source), forced_sink=sum(self.sink),
                    group_sizes=list(map(len, self.classes)), closure=list(self.forces))


def project(graph, residual, stop, max_classes=128):
    """Nodes [2,stop) are purchases. Paths may use auxiliary nodes >= stop."""
    expect(2 <= stop <= len(graph.edges), "bad projection boundary")
    expect(len(residual) == len(graph.to), "wrong residual size")
    start = flood(graph, residual, 0)
    end = flood(graph, residual, 1, True)
    expect(not start[1], "residual path from source to sink")
    blocked = bytes(a or b for a, b in zip(start, end, strict=True))
    live = [i for i in range(2, stop) if not blocked[i]]
    classes, forward = [], []
    done = set()
    for v in live:
        if v in done:
            continue
        expect(len(classes) < max_classes, "too many free classes")
        # Each search keeps auxiliary vertices. A path between free vertices
        # cannot pass through a vertex forced onto either terminal side.
        f = flood(graph, residual, v, blocked=blocked)
        b = flood(graph, residual, v, True, blocked)
        group = tuple(u for u in live if f[u] and b[u])
        expect(v in group and done.isdisjoint(group), "overlapping free classes")
        done.update(group)
        classes.append(group)
        forward.append(f[:stop])
    masks = tuple(sum(1 << j for j, g in enumerate(classes) if row[g[0]])
                  for row in forward)
    return Face(bytes(start[:stop]), bytes(end[:stop]), tuple(classes), masks)


def propose(binary, graph, source, sink):
    """Request a flow from the pinned proposer used by the original study.

    Distinct from the min-cut solver, the residual verifier inspects capacities
    and conservation before any refinement. Only the integral arc flows cross
    this boundary. No reachability or closure decisions are accepted here.
    """
    from array import array
    import subprocess
    import sys

    data = array("Q", (len(graph.edges), source, sink))
    expect(data.itemsize == 8 and sys.byteorder == "little", "native proposal ABI")
    for i in range(0, len(graph.to), 2):
        data.extend((graph.to[i + 1], graph.to[i], graph.capacity[i]))
    out = subprocess.run([str(binary)], check=True, input=data.tobytes(), stdout=subprocess.PIPE)
    sent = array("Q")
    sent.frombytes(out.stdout)
    return sent


class Capture:
    """Keep the residual graph of a verified max flow for one objective."""

    def __init__(self, stop, verify_flow, native=None):
        self.native = native
        self.stop = stop
        self.verify_flow = verify_flow
        self.face = None

    def __call__(self, graph, source, sink):
        expect((source, sink) == (0, 1), "unexpected terminals")
        if self.native:
            sent = propose(self.native, graph, source, sink)
            checked = self.verify_flow(graph, source, sink, sent)
            residual = graph.capacity.copy()
            for j, amount in enumerate(sent):
                residual[2 * j] -= amount
                residual[2 * j + 1] = amount
        else:
            original = graph.capacity.copy()
            value, side = graph.cut(source, sink)
            residual, graph.capacity = graph.capacity, original
            sent = residual[1::2]
            checked = self.verify_flow(graph, source, sink, sent)
            expect(checked == (value, side), "flow commitment")
            for i, flow in enumerate(sent):
                expect(residual[2 * i] + flow == original[2 * i], "wrong residual")
        # Refinement needs only the two terminal closures. Early optimistic
        # networks can have many minimizers which disappear on refinement.
        self.graph, self.residual = graph, residual
        start = flood(graph, residual, source)
        end = flood(graph, residual, sink, True)
        expect(not start[1], "augmenting path in dual")
        self.face = Face(bytes(start[:self.stop]), bytes(end[:self.stop]), (), ())
        return checked

    def finish(self):
        return project(self.graph, self.residual, self.stop)
