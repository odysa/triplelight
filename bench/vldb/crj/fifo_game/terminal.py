"""Offline certificate and cost checks. The implementation in visible sees no plans."""

from dataclasses import dataclass
from math import gcd

from .graph import natural, require, walk


@dataclass(frozen=True)
class _Opposite:
    # Counts immediately before the next delivery, with one final sentinel.
    missing: int
    pending: int
    previous: int


def _exposures(reverse, roots, goal):
    reached, missed = {}, set(roots)
    active, previous = 1, 0
    observations = []
    for j, (_, last, y) in enumerate(reverse, 1):
        require(last == previous and active > 0, "opposite order")
        observations.append(_Opposite(len(missed), active, last))
        if y:
            active += int(y != goal and y not in reached)
            reached.setdefault(y, j)
            missed.discard(y)
        else:
            active -= 1
        previous = y
    require(active == 0, "opposite did not exhaust")
    observations.append(_Opposite(len(missed), 0, 0))
    return reached, tuple(observations)


@dataclass(frozen=True)
class Work:
    keys: tuple
    owners: tuple
    deadlines: tuple
    future: tuple
    ends: tuple
    remaining: tuple
    opposite: tuple

    def required(self, j):
        return {i for i, d in enumerate(self.deadlines) if j < d}

    def selected_price(self, tokens, p, q):
        return p * len(tokens) + q * len({self.keys[i] for i in tokens})

    def cuts(self, p, q):
        for j in range(len(self.opposite)):
            yield self.selected_price(self.required(j), p, q) + (p + q) * j


def compile_work(batch, meeting):
    """A suffix max below or equal to j permits a free tail after R prefix j."""
    require(type(meeting) is bool, "proof mode")
    outgoing, incoming = batch.adjacency()
    reverse = tuple(walk(incoming, batch.goal))
    length = len(reverse)
    reached, snapshots = _exposures(reverse, batch.roots, batch.goal)
    keys, owners, deadlines, closed = [], [], [], set()
    order = tuple(dict.fromkeys(batch.roots))
    future, ends = [], []
    for index, root in enumerate(order):
        limit = reached.get(root, length)
        arrivals = tuple(reached.get(y, length) for y in order[index + 1:] if y not in closed)
        seen = {root}
        success = False
        for head, last, y in walk(outgoing, root, batch.goal, closed):
            keys.append((head, last))
            owners.append(root)
            deadlines.append(limit)
            future.append(arrivals)
            ends.append(not y)
            if y:
                seen.add(y)
                success |= y == batch.goal
                if meeting:
                    limit = min(limit, reached.get(y, length))
        require(success == (root in reached), "closure invalidated a positive")
        if not success and root != batch.goal:
            closed.update(seen)
    remaining = [0] * (len(keys) + 1)
    for i in reversed(range(len(keys))):
        remaining[i] = max(deadlines[i], remaining[i + 1])
    return Work(tuple(keys), tuple(owners), tuple(deadlines), tuple(future), tuple(ends),
                tuple(remaining), snapshots)


@dataclass(frozen=True)
class _Tie:
    fresh: bool
    f_ok: bool
    r_ok: bool
    missing: int
    pending: int
    live: int
    # Which lead is prescribed under each explicit information permission?
    queue_lead: str
    degree_lead: str

    def gains(self, mode, p, q):
        lead = {"coin": "?", "queue": self.queue_lead, "degree": self.degree_lead,
                "closure": "?", "hybrid": self.degree_lead}[mode]
        # A separate reader must realize this oracle choice with at most one bit.
        if mode in ("closure", "hybrid") and self.live > 1:
            lead = "F" if self.f_ok else "R"
        if not self.fresh:
            lead = "F" if self.f_ok else "R"
        f_gain = (p + q) * self.f_ok
        r_gain = (p + int(self.fresh) * q) * self.r_ok
        if lead == "F":
            return f_gain, f_gain
        if lead == "R":
            return r_gain, r_gain
        return f_gain, r_gain


def _tie(work, i, fresh, reverse):
    info = work.opposite[reverse]
    # Against a proper cutoff an R-only proof must reach every input root,
    # even if the actual selected search already retired some of them.
    blocked = info.missing >= 2 or work.owners[i] <= info.previous
    nonfinal = "F" if blocked else "?"
    last = reverse + 2 == len(work.opposite)
    live = 1 + sum(reverse < j for j in work.future[i])
    f_ok = work.remaining[i + 1] <= reverse
    require(not (f_ok and live > 1) or work.ends[i], "unexpected free positive sharing")
    require(1 <= live <= info.missing, "unseen root accounting")
    return _Tie(fresh, f_ok, work.remaining[i] <= reverse + 1, info.missing, info.pending, live,
                nonfinal if info.pending > 1 else "?", "R" if last else nonfinal)


@dataclass(frozen=True)
class Bill:
    optimum: int
    strict: int
    ties: tuple
    last: _Tie | None
    p: int
    q: int

    def gains(self, mode):
        if self.last is None:
            return 0, 0
        return self.last.gains(mode, self.p, self.q)

    @property
    def equality(self):
        return self.optimum > 0 and self.strict == 2 * self.optimum


def _cuts(work, p, q, paid, splits, last_waiver, selected):
    """Verify prefix inclusion, waiver charges and equality splits for every cut."""
    k = p + q
    reverse = len(splits) - 1
    prices = tuple(work.cuts(p, q))
    opt = min(prices)
    require(max(selected, k * reverse) <= opt, "control bound")
    require(selected == work.selected_price(paid, p, q), "incremental price")
    for j, split in enumerate(splits):
        prefix, suffix = paid[:split], set(paid[split:])
        required = work.required(j)
        require(work.selected_price(prefix, p, q) <= k * j, "prefix bill")
        require(suffix <= required, "unnecessary suffix token")
        if j < reverse and last_waiver is not None:
            require(last_waiver in required - suffix, "last waived token")
        if opt and selected == k * reverse == prices[j] == opt:
            require(required == suffix, "extra mandatory tokens at equality")
    if selected < k * reverse:
        require(last_waiver is not None, "gap without waiver")
        require(work.selected_price(paid + [last_waiver], p, q) >= k * reverse,
                "unfunded last purchase")
    return opt, prices


def _guarantees(out, prices, reverse):
    k, d = out.p + out.q, gcd(out.p, out.q)
    if out.equality:
        last = out.last
        require(last is not None and (last.f_ok or last.r_ok), "no last lead")
        for j, price in enumerate(prices):
            if price == out.optimum:
                require(j <= reverse, "cut exceeds equality")
                require(last.r_ok if j == reverse else last.f_ok, "wrong minimizing lead")
        if last.missing >= 2 and reverse + 1 < len(prices):
            require(last.f_ok and prices[reverse] > out.optimum, "impossible R-only cut")
    base = out.gains("coin")
    for mode in ("coin", "queue", "degree", "closure", "hybrid"):
        gains = out.gains(mode)
        require(all(out.optimum <= out.strict - v for v in gains), "waiver below optimum")
        require(abs(sum(gains) - sum(base)) <= k, "expectation changed by over K/2")
        if mode in ("closure", "hybrid"):
            control = "coin" if mode == "closure" else "degree"
            require(all(a >= b for a, b in zip(gains, out.gains(control))), "paired regression")
            if out.last is not None and out.last.live > 1:
                require(min(gains) == max(base), "wrong live-tail orientation")
        if not out.optimum:
            continue
        require(2 * out.strict - sum(gains) <= 4 * out.optimum - 2 * d, "mean gap")
        if not out.equality:
            continue
        last = out.last
        fixed = (not last.fresh or mode == "queue" and last.queue_lead != "?"
                 or mode == "closure" and last.live > 1
                 or mode in ("degree", "hybrid") and (last.degree_lead != "?" or last.missing >= 2))
        if fixed:
            require(min(gains) >= (k if last.fresh else out.p), "pathwise gap")
        require(sum(gains) >= sum(base), "loss at equality")


def bill(work, p, q):
    """Trace selected-first strict control. A tie can stop early only at the end."""
    require(all(natural(x) and x for x in (p, q)), "bad price")
    k, selected, reverse = p + q, 0, 0
    keys, paid, splits, ties = set(), [], [0], []
    last = last_waiver = None
    for i, (key, deadline) in enumerate(zip(work.keys, work.deadlines)):
        if deadline <= reverse:
            continue
        require(last is None or not (last.f_ok or last.r_ok), "work after sufficient lead")
        fresh = key not in keys
        following = selected + (k if fresh else p)
        threshold = k * (reverse + 1)
        last = None
        if following == threshold:
            last = _tie(work, i, fresh, reverse)
            ties.append(last)
        if following >= threshold:
            splits.append(len(paid) + int(last is not None))
            reverse += 1
            last_waiver = None
            if following > threshold and deadline <= reverse:
                last_waiver = i
                continue
        selected = following
        keys.add(key)
        paid.append(i)
    opt, prices = _cuts(work, p, q, paid, splits, last_waiver, selected)
    out = Bill(opt, selected + k * reverse, tuple(ties), last, p, q)
    _guarantees(out, prices, reverse)
    return out
