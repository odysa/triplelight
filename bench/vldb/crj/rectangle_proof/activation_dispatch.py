"""Exhaustively replay positive skips and charge the 64-bit native jump arrays."""
from collections import Counter


def fields():
    return Counter(ordinal_checks=0, local_hops=0, group_skips=0, direct_skips=0,
                   paid=0, preclosed=0, promotions=0, jump_bytes=0, jump_limited=False,
                   closed_rows=0, closed_columns=0, forward_pairs=0, future_pairs=0,
                   replaced_pairs=0, negative_pairs=0, index_bytes=0)


class _Observed:
    """Recover arrival IDs from delivery order, independently of retained layouts."""

    def __init__(self, job):
        self.left = {}
        self.right = {}
        self._reverse = "fr"[job.anchor]
        self._serial = 0
        self._next = 0
        self.feed(job.events)

    def feed(self, events):
        for _, _, _, role, root, _, vertex, _ in events[self._next:]:
            tape = self.right if role == self._reverse else self.left
            seen = tape.setdefault(root, {})
            if vertex is not None and vertex not in seen:
                seen[vertex] = self._serial
                self._serial += role == self._reverse
        self._next = len(events)

    def watermark(self):
        return self._serial


class _Pointers:
    """Account for compressed hops while checking even jumped-over cells."""

    def __init__(self):
        self._links = {}
        self._path = []
        self._capacity = 0

    def follow(self, index, arrival):
        self._path.append(arrival)
        self._capacity = max(self._capacity, 4, 1 << arrival.bit_length())
        return self._links.get(arrival, index + 1)

    def stop(self, index):
        for entry in self._path:
            self._links[entry] = index
        self._path.clear()

    def charge(self):
        return 4 * self._capacity


def replay(job, rows, columns, closure, policy):
    """Simulate a complete ordered grid. Every omitted cell needs a proof now."""
    if policy not in ("frontier", "pivot"):
        raise ValueError("unknown activation policy")
    result = fields()
    arrivals = _Observed(job)

    def pair(s, t):
        return (t, s) if job.row else (s, t)

    def done(key, side):
        return job._paths(key)[side].done(job._depths(key)[side])

    def omitted(key):
        proof = job._answer(key)
        if proof is None or proof[1] != (key[1] in closure[key[0]]):
            raise ArithmeticError("skipped an unknown or wrong cell")

    first = {t: next(iter(arrivals.right[t]), None) for t in columns}
    groups = {}
    for t, label in first.items():
        if label is not None:
            groups.setdefault(label, []).append(t)
    ordered = [t for group in groups.values() for t in group]
    width = 48 if policy == "pivot" else 36
    result["index_bytes"] = 512 + 16 * len(rows) + 8 * len(groups) + width * len(ordered)
    opened = [s for s in rows if arrivals.left.get(s)]
    prepaid = Counter()
    unlinked = set()

    def retire(t, future):
        unlinked.add(t)
        result["closed_columns"] += 1
        for v in future:
            if v in arrivals.right[t]:
                result["future_pairs"] += 1
                prepaid[v] += 1

    for t in ordered:
        if done(pair(rows[0], t), job.anchor):
            result["preclosed"] += 1
            retire(t, opened)

    layers = _Pointers(), _Pointers()
    pivot = None
    visits, decisions = [], []
    for i, s in enumerate(opened):
        row = arrivals.left[s]
        f = next(iter(row))
        until = 0
        skip_group = None
        closed = False
        for j, t in enumerate(ordered):
            key = pair(s, t)
            values = arrivals.right[t]
            hidden = pivot in row
            label = first[t]
            if (closed or j < until or label == skip_group or t in unlinked
                    or hidden and pivot in values):
                omitted(key)
                continue
            layer = layers[hidden]
            if f in values:
                omitted(key)
                until = layer.follow(j, values[f])
                result["local_hops"] += 1
                continue
            layer.stop(j)
            result["ordinal_checks"] += 1
            if label == s or label in row:
                omitted(key)
                result["group_skips"] += 1
                skip_group = label
                continue
            if t in row or s in values:
                omitted(key)
                result["direct_skips"] += 1
                continue
            previous = len(job.events)
            visits.append(key)
            decision = job.resolve(key)
            decisions.append(decision)
            arrivals.feed(job.events)
            result["paid"] += len(job.events) > previous
            if not decision[-1]:
                if not done(key, job.row) and not done(key, job.anchor):
                    raise ArithmeticError("uncertified negative")
                result["negative_pairs"] += 1
            elif policy == "pivot" and pivot is None and (
                    s not in values and t not in row and f not in values and label not in row):
                pivot = next(v for v in row if v in values)
                result["promotions"] += 1
            if done(key, job.anchor):
                retire(t, opened[i + 1:])
            if done(key, job.row):
                closed = True
                result["closed_rows"] += 1
                result["replaced_pairs"] += prepaid[s]
                result["forward_pairs"] += sum(t in row for t in columns)
        for layer in layers:
            layer.stop(len(ordered))
    result["jump_bytes"] = sum(layer.charge() for layer in layers)
    return visits, decisions, result
