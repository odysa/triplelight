"""A fixed-window charge per copied acquisition and the price of avoiding it."""
from heapq import heappop, heappush
from typing import NamedTuple

from audit_pack import require
from credit import BYTES, VECTORS, Problem, deficits, fit


class Bill(NamedTuple):
    copied: int
    copies: int
    extras: int
    descriptors: int
    vectors: int
    peak: int


class Quote(NamedTuple):
    problem: Problem
    volume: tuple
    price: tuple

    def robust(self):
        credit = tuple(max(0, x - 1) for x in self.problem.credit)
        return self._replace(problem=self.problem._replace(credit=credit, reserve=0))

    def account(self, direct):
        copied = copies = descriptors = vectors = 0
        peak = self.problem.peak
        paid = []
        answer = []
        for op, take, n, price in zip(self.problem.openings, direct, self.volume, self.price, strict=True):
            if not take:
                copied += n
                copies += 1
                paid.append(0)
                answer.append("-")
            else:
                d = op.menu[price]
                descriptors += d
                vectors += VECTORS[d]
                peak = max(peak, op.held + BYTES[d])
                paid.append(price)
                answer.append(str(price))
        cost = Bill(copied, copies, sum(paid), descriptors, vectors, peak)
        return dict(path="".join(answer), bill=cost, deficits=deficits(self.problem, paid))

    def causal(self, policy):
        """Fallback before issue. A spendable virtual balance can later be withdrawn."""
        require(policy in ("keep", "protected", "greedy"), "unknown route")
        spent = 0
        route = []
        for op, price in zip(self.problem.openings, self.price, strict=True):
            allowed = policy == "greedy" or (policy == "protected" and op.at == len(self.problem.credit)-1)
            available = max(0, self.problem.credit[op.at] - 1 - spent) if allowed else 0
            take = price <= available
            route.append(take)
            if take:
                spent += price
        return route

    def solve(self):
        """Maximize bypassed bytes and direct openings, then minimize extra submissions."""
        scores = {0: (0, 0, 0)}
        for i, ((op, limit), width, price) in enumerate(zip(
                self.problem.limits(), self.volume, self.price, strict=True)):
            nxt = {}
            for prior, (saved, count, mask) in scores.items():
                if prior <= limit:
                    nxt[prior] = max(nxt.get(prior, ()), (saved, count, mask))
                paid = prior + price
                if paid <= limit:
                    candidate = (saved + width, count + 1, mask | (1 << i))
                    nxt[paid] = max(nxt.get(paid, ()), candidate)
            scores = nxt
        saved, count, negative, bits = max((s, k, -p, m) for p, (s, k, m) in scores.items())
        require((saved, count, negative) == self.enumerate_pairs(), "weighted solver disagreement")
        return [bool(bits & (1 << i)) for i in range(len(self.price))]

    def enumerate_pairs(self):
        """Condition on the rare double charges. Independently select unit jobs by weight."""
        doubles = [i for i, n in enumerate(self.price) if n == 2]
        require(len(doubles) <= 10, "double-job verification limit")
        positions = {op.at: i for i, op in enumerate(self.problem.openings)}
        fixed = [n for n, p in zip(self.volume, self.price, strict=True) if not p]
        best = ()
        for mask in range(1 << len(doubles)):
            mandatory = {v for j, v in enumerate(doubles) if mask & (1 << j)}
            used = 0
            selected = []
            for pos, cap in enumerate(self.problem.credit):
                if pos == len(self.problem.credit) - 1:
                    cap -= self.problem.reserve
                if (i := positions.get(pos)) is not None:
                    if self.price[i] == 1:
                        heappush(selected, self.volume[i])
                    if i in mandatory:
                        used += 2
                if used > cap:
                    break
                while used + len(selected) > cap:
                    heappop(selected)
            else:
                amount = sum(fixed) + sum(selected) + sum(self.volume[i] for i in mandatory)
                count = len(fixed) + len(selected) + len(mandatory)
                best = max(best, (amount, count, -used - len(selected)))
        return best


def quote(instance, ceiling, header):
    instance.validate()
    widths = tuple(op.held - header for op in instance.openings)
    price = tuple(fit(instance, ceiling, True))
    for width, d, op in zip(widths, price, instance.openings, strict=True):
        require(0 < width <= ceiling - header, "invalid paid payload")
        if d:
            require(ceiling - header - 47 <= width, "width lower bound")
        if d and op.menu[0] != 3:
            require(ceiling - header - 31 <= width, "ordinary width lower bound")
    return Quote(instance, widths, price)
