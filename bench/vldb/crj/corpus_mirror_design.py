"""Exact contrasts for two rotated forward/reverse blocks, on ordinal worker position."""
from collections import defaultdict
from dataclasses import dataclass
from fractions import Fraction
from math import ceil, floor, gcd, lcm, prod

from corpus_pack import require, uint


@dataclass(frozen=True)
class Ratio:
    """Represent a positive rational raised to the reciprocal of an integer."""
    value: Fraction
    degree: int

    def relative(self, denominator):
        n = lcm(self.degree, denominator.degree)
        return Ratio(self.value ** (n // self.degree) / denominator.value ** (n // denominator.degree), n)

    def ppm(self):
        """Floor the root in millionths without using rounded estimates to rank policies."""
        n = self.degree
        power = self.value.numerator * 1_000_000**n // self.value.denominator
        low, high = 0, 1 << ((power.bit_length() + n - 1) // n)
        while high - low > 1:
            mid = (low + high) // 2
            if mid**n <= power:
                low = mid
            else:
                high = mid
        return low

    def direction(self):
        return "faster" if self.value > 1 else "slower" if self.value < 1 else "tied"


def design(schedule):
    """Center every arm's positions and choose nonnegative quadratic-canceling weights."""
    arms = list(dict.fromkeys(a for _, a in schedule))
    width = 2 * len(arms)
    require(arms and arms[0] == "main" and len(schedule) == 2 * width, "expected two complete blocks")
    positions = {}
    for arm in arms:
        slots = []
        for block in (0, 1):
            pair = [i for i, (b, name) in enumerate(schedule) if b == block and name == arm]
            local = [p - block * width for p in pair]
            require(len(pair) == 2 and min(local) >= 0 and sum(local) == width - 1, "unmirrored worker")
            slots.append(pair)
        positions[arm] = slots
    model = {}
    for arm, slots in positions.items():
        def distance(a, block):
            x, y = positions[a][block]
            return (y - x)**2

        gap = [distance("main", b) - distance(arm, b) for b in (0, 1)]
        if arm == "main":
            weights = [1, 1]
        else:
            require(gap[0] > 0 > gap[1], "rotation fails to bracket the control")
            common = gcd(*gap)
            weights = [-gap[1] // common, gap[0] // common]
        require(sum(d * w for d, w in zip(gap, weights)) == 0, "quadratic imbalance")
        model[arm] = dict(workers=slots, squared_distance_gap=gap, weights=weights)
    return model


def effects(main, alternative, weights):
    """Return ratios main/alternative. Four clocks are in block-major then half order."""
    require(len(main) == len(alternative) == 4 and all(uint(v, 1) for v in (*main, *alternative)),
            "expected four complete pairs")
    half = [Fraction(a, b) for a, b in zip(main, alternative)]
    blocks = [half[i] * half[i+1] for i in (0, 2)]
    adjusted = Ratio(prod(b**w for b, w in zip(blocks, weights, strict=True)), 2 * sum(weights))
    return dict(blocks=[Ratio(v, 2) for v in blocks], ordinary=Ratio(prod(blocks), 4), adjusted=adjusted)


def contrast(control, alternative):
    """Matched half, block and rotated estimates. All clocks belong to the same query."""
    base, raw = control
    other, test = alternative
    plain = test["ordinary"].relative(raw["ordinary"])
    adjusted = test["adjusted"].relative(raw["adjusted"])
    blocks = [s.relative(t) for s, t in zip(test["blocks"], raw["blocks"], strict=True)]
    return dict(meter_delta_ns=sum(other) - sum(base), half_deltas_ns=[y - x for x, y in zip(base, other)],
                block_ppm=[b.ppm() for b in blocks], block_signs=[b.direction() for b in blocks],
                ordinary_ppm=plain.ppm(), ordinary=plain.direction(),
                adjusted_ppm=adjusted.ppm(), adjusted=adjusted.direction())


def coefficients(model, control, arm, adjusted):
    """Linear coefficients of the log-ratio, indexed by launch ordinal."""
    result = defaultdict(Fraction)
    for policy, sign in ((arm, 1), (control, -1)):
        weights = model[policy]["weights"] if adjusted else (1, 1)
        for block, weight in enumerate(weights):
            part = Fraction(sign * weight, 2 * sum(weights))
            for position in model["main"]["workers"][block]:
                result[position] += part
            for position in model[policy]["workers"][block]:
                result[position] -= part
    for power in range(3 if adjusted else 2):
        require(sum(v * k**power for k, v in result.items()) == 0, "uncancelled ordinal drift")
    return {k: v for k, v in result.items() if v}


def elapsed_gap(measured_starts, weights, residual):
    """Bound a weighted start-time difference with unobserved serial overhead anywhere."""
    require(residual >= 0 and sum(weights.values()) == 0, "invalid elapsed gap")
    prefix = sum(weights[k] * measured_starts[k] for k in weights)
    suffix = [Fraction()]
    for k in sorted(weights, reverse=True):
        suffix.append(suffix[-1] + weights[k])
    return [floor(prefix + min(suffix) * residual), ceil(prefix + max(suffix) * residual)]
