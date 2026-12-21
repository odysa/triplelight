"""Stream one factorized Cartesian demand. No dense demand or negative table."""
from collections import Counter, OrderedDict, defaultdict
from collections.abc import Mapping
from dataclasses import dataclass
from itertools import chain

from .graph import Cursor, identifier


def weights(factor):
    result = Counter(factor)
    for value, weight in result.items():
        identifier(value)
        if type(weight) is not int or weight <= 0:
            raise ValueError("witness weights must be positive integers")
    return result


def require_source_edge(graph, left, anchor, inverse):
    """Fixture validation outside the event model. All rows must witness the same edge."""
    identifier(anchor)
    _, reverse = graph.orient(inverse)
    if left.keys() - set(reverse.get(anchor, ())):
        raise ValueError("invalid source factor for this orientation")


@dataclass
class Result:
    count: int = 0
    work: int = 0
    inspected: int = 0
    scanned: int = 0
    bulk: int = 0
    probes: int = 0
    ordered: list | None = None


class _Output:
    def __init__(self, left, right, count_only):
        if not count_only and (isinstance(left, Mapping) or isinstance(right, Mapping)):
            raise ValueError("ordered replay requires occurrence sequences")
        self.left, self.right = weights(left), weights(right)
        self.by_target = None if count_only else defaultdict(list)
        self.result = Result()

    def point(self, s, t):
        self.result.count += self.left[s] * self.right[t]
        if self.by_target is not None:
            self.by_target[t].append(s)

    def finish(self, left, right):
        if self.by_target is not None:
            # Bucket by original target position, then source ID. Each
            # insertion corresponds to at least one actual output row.
            positions = defaultdict(list)
            for j, t in enumerate(right):
                for s in self.by_target.get(t, ()):
                    positions[s].append(j)
            self.result.ordered = [(i, j) for i, s in enumerate(left) for j in positions.get(s, ())]
            if len(self.result.ordered) != self.result.count:
                raise ArithmeticError("ordered replay lost witnesses")
        return self.result


class _Bucket:
    def __init__(self):
        self.members = OrderedDict()
        self.mass = 0
        self.paid = -1

    def add(self, t, weight):
        self.members[t] = None
        self.mass += weight


def _reached(cursor, graph, plus):
    yield from cursor.arrived
    if not plus and cursor.root in graph.nodes and cursor.root not in cursor.arrived:
        yield cursor.root


def rectangle(graph, left, right, *, plus=True, inverse=False, count_only=False, labels=False,
              matching=False, anchor=None):
    """Pair distinct keys online and retain multiplicities separately.

    Ordinary labels remember the first arrival outside the factors. An
    explicit anchor selects a single term instead, after an actual arrival.
    Only equal labels can certify a group. This restricts meetings so that
    the live target groups are disjoint even when walks overlap elsewhere.
    """
    if anchor is not None:
        identifier(anchor)
        labels = True
    if labels and not count_only:
        raise ValueError("labelled bulk discharge requires a count")
    if matching and not labels:
        raise ValueError("matching probes require labels")
    output = _Output(left, right, count_only)
    result = output.result
    if not graph.known or not output.left or not output.right:
        if not plus:
            for s in output.left.keys() & output.right.keys() & graph.nodes:
                output.point(s, s)
        return output.finish(left, right)

    def marks(v):
        if anchor is not None:
            return v == anchor
        return v is not None and v not in output.left and v not in output.right

    forward, reverse = graph.orient(inverse)
    ranks = {s: i for i, s in enumerate(output.left)}
    columns = {t: Cursor(t, reverse) for t in output.right}
    pending = _Bucket()
    groups = OrderedDict()
    live, visited = {}, {}
    warm, initial = {}, {}
    if matching:
        # Every probed pair has two previously untouched roots. Keep
        # their exact states even on a mismatch or an empty list.
        for s, t in zip(output.left, output.right):
            if graph.free(s, t, plus) is not None:
                continue
            f = Cursor(s, forward)
            a, b = f.step(), columns[t].step()
            warm[s] = f, a if marks(a) else None
            if marks(b):
                initial[t] = b
            result.work += 2
            result.probes += 1
    for t, weight in output.right.items():
        destination = pending
        if t in initial:
            destination = groups.setdefault(initial[t], _Bucket())
        destination.add(t, weight)
        live[t] = destination

    for s, row in ranks.items():
        if not live:
            break
        f, label = warm.pop(s) if s in warm else (Cursor(s, forward), None)
        empty = []
        # No classified column migrates. Only pending columns can move,
        # after all the classified groups have already been processed.
        for group_id, group in chain(groups.items(), ((None, pending),)):
            leaving = []
            suffix = group.mass
            for t in group.members:
                if label is not None and label == group_id:
                    contribution = output.left[s] * suffix
                    result.count += contribution
                    result.bulk += contribution
                    group.paid = row
                    break

                suffix -= output.right[t]
                result.inspected += 1
                visited[t] = row
                r, target_label = columns[t], group_id
                answer = graph.free(s, t, plus)
                while answer is None:
                    if t in f.arrived or s in r.arrived or (label is not None and label == target_label):
                        answer = True
                    elif f.done or r.done:
                        answer = False
                    else:
                        a, b = f.step(), r.step()
                        result.work += 2
                        if labels:
                            if label is None and marks(a):
                                label = a
                            if target_label is None and marks(b):
                                target_label = b

                if r.done:
                    # Retire the entire column, including the current cell.
                    for source in _reached(r, graph, plus):
                        result.scanned += 1
                        if ranks.get(source, -1) >= row:
                            output.point(source, t)
                    del live[t], columns[t]
                    leaving.append(t)
                else:
                    if answer:
                        output.point(s, t)
                    if target_label != group_id:
                        if target_label not in groups:
                            groups[target_label] = _Bucket()
                        destination = groups[target_label]
                        destination.add(t, output.right[t])
                        live[t] = destination
                        leaving.append(t)
                del r

                if f.done:
                    # A simultaneous reverse retirement was handled first.
                    # Exclude cells already paid individually or in bulk.
                    for target in _reached(f, graph, plus):
                        result.scanned += 1
                        bucket = live.get(target)
                        if bucket is not None and visited.get(target) != row and bucket.paid != row:
                            output.point(s, target)
                    break

            for t in leaving:
                del group.members[t]
                group.mass -= output.right[t]
            if group_id is not None and not group.members:
                empty.append(group_id)
            if f.done:
                break
        for key in empty:
            if not groups[key].members:
                del groups[key]
        del f
    return output.finish(left, right)
