"""Independent finite checks. This module does not implement the online scheduler."""

from collections import defaultdict
from fractions import Fraction as Q
from functools import lru_cache

from .game import Game, four_blocks, prior, solve
from .graph import Observation, natural, require
from .witness import profile


def _waits(game, tickets):
    """Replay each deterministic script on both possible winning arms."""
    n = len(game.reveal)
    require(1 <= len(tickets) <= n and sum(w for w, _ in tickets) == 1, "lottery size")
    waits = [[Q(0)] * n for _ in range(2)]
    for weight, ends in tickets:
        require(isinstance(weight, Q) and weight > 0 and ends and ends[-1] == n, "ticket")
        require(all(natural(t) and t for t in ends) and tuple(sorted(set(ends))) == ends,
                "partition cuts")
        for lead in (0, 1):
            rank, start = [0, 0], 0
            for stop in ends:
                for side in (lead, 1 - lead):
                    for i in range(start, stop):
                        rank[side] = game.reveal[i]
                        waits[side][i] += weight * rank[1 - side] / 2
                start = stop
            require(rank[0] == rank[1] == game.reveal[-1], "incomplete action")
    return waits


def verify_value(game, value, own, tickets=None):
    """Check a primal lottery and a feasible charging certificate in exact arithmetic."""
    n, transfer = len(game.finish), value.transfer
    require(0 < len(transfer) <= n and
            all(natural(j) and i <= j < n for i, j in enumerate(transfer)), "invalid transfer")
    mass = prior(game, value)
    require(sum(mass) == Q(1, 2) and min(mass) >= 0, "invalid prior")
    denominator = 2 * sum(g * game.finish[j] for g, j in zip(game.delta, transfer))
    baseline = 2 * sum(g * own[j] for g, j in zip(game.delta, transfer))
    require(value.randomized == Q(baseline + game.reveal[len(transfer) - 1] ** 2, denominator),
            "wrong lower ratio")
    waits = _waits(game, value.lottery if tickets is None else tickets)
    for arm in waits:
        observed = [(w + b) / c for w, b, c in zip(arm, own, game.finish)]
        require(max(observed) == value.randomized, "uncovered world")
        require(sum(p * cost for p, cost in zip(mass, observed)) * 2 == value.randomized,
                "slack on prior")
    return value


def grid(game, value, own):
    """Optimize over every single-cell interleaving on the reference stream.

    Minimize the normalized prior bill independently of feasibility at or
    strictly below the claimed deterministic maximum. Rolling O(T) memory.
    """
    end = game.reveal[-1]
    numerator = value.deterministic.numerator
    denominator = value.deterministic.denominator
    targets = defaultdict(int)
    for d, j in zip(game.delta, value.transfer):
        targets[j] += d
    # Crossing rank i charges the current opposite progress, weighted by
    # the lower prior divided by that world's normalizing cost.
    weights, allowance = [0] * (end + 1), [denominator * (end + 1)] * (end + 1)
    for i, d in enumerate(game.reveal):
        weights[d] = targets[i]
        allowance[d] = numerator * game.finish[i] - denominator * own[i]
    bills, possible = [0] * (end + 1), [3] * (end + 1)
    for f in range(1, end + 1):
        for r in range(1, end + 1):
            bills[r] = min(bills[r] + weights[f] * r, bills[r - 1] + weights[r] * f)
            # 01 = feasible at equality, 11 = also feasible with strict slack.
            up = allowance[f] - denominator * r
            left = allowance[r] - denominator * f
            a = 3 if up > 0 else int(up == 0)
            b = 3 if left > 0 else int(left == 0)
            possible[r] = (possible[r] & a) | (possible[r - 1] & b)
    require(bills[end] == game.reveal[len(value.transfer) - 1] ** 2, "grid prior mismatch")
    require(possible[end] == 1, "grid deterministic mismatch")
    return (end + 1) ** 2


def _legal(obs, f, r, meeting):
    events = (obs.words[0][:f], obs.words[1][:r])
    forward, reverse = ({y for _, _, y in part if y} for part in events)
    if obs.g in forward or obs.x in reverse or (meeting and not forward.isdisjoint(reverse)):
        return True
    if f == len(obs.words[0]) or r == len(obs.words[1]):
        return False
    return None


def posterior(family, meeting, infer=False, own_reference=False):
    """For small instances solve a decision tree on the actual observation words.

    All inputs remain in the information set until ruled out, including
    zero-probability worlds. A separate objective optimizes the worst fixed cost.
    """
    observed = [Observation(family.negative(s, length))
                for length in family.levels for s in (0, 1)]
    observed.append(Observation(family.positive()))
    positive = len(observed) - 1
    game = profile(family)
    own = game.reveal if infer else game.finish
    if own_reference:
        require(infer, "identification comparator requires free inference")
        game = Game(game.reveal, game.reveal)
    value = verify_value(game, solve(game, own), own)
    prior_mass = [p for p in prior(game, value) for _ in range(2)] + [Q(0)]
    opt = [obs.optimum(meeting) for obs in observed]
    if own_reference:
        opt = [c for c in own for _ in range(2)] + [2 * own[-1]]
    require(opt[:-1] == [v for v in game.finish for _ in range(2)], "world price mismatch")

    @lru_cache(None)
    def visit(active, f, r):
        if infer:
            verdict = (active == (positive,)) if (positive not in active or len(active) == 1) else None
        else:
            verdict = _legal(observed[active[0]], f, r, meeting)
            require(all(_legal(observed[j], f, r, meeting) == verdict for j in active),
                    "inconsistent terminal observation")
        if verdict is not None:
            require(all((j == positive) == verdict for j in active), "incorrect certificate")
            rates = [Q(f + r, opt[j]) for j in active]
            return sum(prior_mass[j] * rate for j, rate in zip(active, rates)), max(rates)
        choices = []
        for side, rank in enumerate((f, r)):
            children = defaultdict(list)
            for j in active:
                word = observed[j].words[side]
                require(rank < len(word), "unproved exhaustion")
                signal = word[rank], rank + 1 == len(word)
                children[signal].append(j)
            paths = [visit(tuple(ids), f + (side == 0), r + (side == 1))
                     for ids in children.values()]
            choices.append((sum(w for w, _ in paths), max(v for _, v in paths)))
        return min(w for w, _ in choices), min(v for _, v in choices)

    weighted, worst = visit(tuple(range(len(observed))), 0, 0)
    require(weighted == value.randomized, "posterior prior mismatch")
    positive_floor = Q(2 * own[-1], opt[-1]) if infer else Q(1)
    require(worst == max(value.deterministic, positive_floor), "posterior deterministic mismatch")
    count = visit.cache_info().currsize
    visit.cache_clear()
    return count, worst, max(weighted, positive_floor)


def verify_family(family):
    game = profile(family)
    value = verify_value(game, solve(game), game.finish)
    h = family.levels[-1]
    if family.levels == tuple(range(1, h + 1)):
        require(value.transfer == tuple(range(h)), "unexpected worst prefix")
        short = four_blocks(game, family.a)
        require(len(short) <= 4, "closed-form support")
        verify_value(game, value, game.finish, short)
    # The two-front fallback on the single positive world also fits the upper.
    pos = Observation(family.positive())
    for meeting in (False, True):
        require(Q(pos.optimum(meeting, game.reveal[-1]), pos.optimum(meeting))
                <= value.randomized, "positive alternative not covered")
    verify_value(game, solve(game, game.reveal), game.reveal)
    identified = Game(game.reveal, game.reveal)
    verify_value(identified, solve(identified), identified.finish)
    return grid(game, value, game.finish)
