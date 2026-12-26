"""Independent counterexamples for bounded reverse admission, without timings.

The fixtures are post-discovery candidates. Their sorted IDs determine exact
wire costs. Nominal base reads per hit and base image sizes are *inputs* to
this model, not measurements of a relation. The comparison policy minimizes
nominal full-request reads with the same persistent cap, knowing all tails
and request frequencies. It may choose no list. Each case fits at most one
entry plus the shared frame, so every nonempty directory costs one comparison.

For each block, normalized span minus (n-1)*step never exceeds the packed
slack span-(n-1). Thus stride cannot increase a residual width. Its maximum
extra cost is exactly one tag per nontrivial block. Perturbing the second
subject preserves both endpoints, makes the common divisor odd, and drops
the minimum gap below the mean. This attains the bound with 8-byte lanes.
"""

from dataclasses import dataclass
from fractions import Fraction
import json
from math import gcd


DEGREE = 1024
PROBE = 64
FRAME = 48
ENTRY = 40


def ids(slipped, offset):
    """One interior point per 256 subjects can break *both* predictors."""
    return [(1 << 60) + offset + (i << 33) + int(slipped and i % 256 == 1) for i in range(DEGREE)]


def block_bytes(block, stride):
    """Derive the cost from all residuals, independently of the streaming price pass."""
    gaps = [b - a for a, b in zip(block, block[1:])]
    unit = 1
    step = 1
    tag = 0
    if stride and len(block) > 2 and max(gaps) > 1:
        tag = 1
        divisor = gcd(*gaps)
        unit = divisor & -divisor
        mean = sum(gaps) // unit // len(gaps)
        if min(gaps) >= mean * unit:
            step = mean
    residuals = [(value - block[0]) // unit - i * step for i, value in enumerate(block)]
    assert residuals == sorted(residuals) and residuals[0] == 0
    width = next(w for w in (0, 1, 2, 4, 8) if residuals[-1] < 1 << (8 * w))
    return 24 + tag + width * max(0, len(block) - 2)


def price(subjects, stride):
    return ENTRY + sum(block_bytes(subjects[i : i + 256], stride) for i in range(0, len(subjects), 256))


@dataclass(frozen=True)
class Demand:
    requests: int
    head: int = 128
    tail: int = 128
    slipped: bool = True

    def describe(self, key, stride):
        subjects = ids(self.slipped, key)
        reads = [self.head] * PROBE + [self.tail] * (len(subjects) - PROBE)
        probe = sum(reads[:PROBE])
        return dict(
            key=key,
            requests=self.requests,
            geometry="slipped" if self.slipped else "aligned",
            entry_bytes=price(subjects, stride),
            probe_read_bytes=probe,
            head_bytes_per_hit=self.head,
            tail_bytes_per_hit=self.tail,
            forecast_read_bytes=probe * len(subjects) // PROBE,
            fixed_read_bytes=sum(reads),
        )


def case(name, demands, base_bytes, stride):
    items = [d.describe(key, stride) for key, d in enumerate(demands)]
    cap = base_bytes // 25
    assert len(items) == 1 or FRAME + sum(x["entry_bytes"] for x in items) > cap
    affordable = [x for x in items if FRAME + x["entry_bytes"] <= cap]
    eligible = [
        x
        for x in affordable
        if x["probe_read_bytes"] >= 128 * PROBE and x["forecast_read_bytes"] > x["entry_bytes"]
    ]
    chosen = min(
        eligible,
        key=lambda x: (-Fraction(x["forecast_read_bytes"], x["entry_bytes"]), x["key"]),
        default=None,
    )

    def reads(selected):
        total = 0
        for item in items:
            visited = item["entry_bytes"] - ENTRY + 8 if item is selected else item["fixed_read_bytes"]
            total += item["requests"] * (visited + (16 if selected else 0))
        return total

    best = min([None, *affordable], key=reads)
    return dict(
        scenario=name,
        codec="stride" if stride else "packed",
        base_bytes=base_bytes,
        cap_bytes=cap,
        candidates=items,
        selected=chosen["key"] if chosen else None,
        auxiliary_bytes=FRAME + chosen["entry_bytes"] if chosen else 0,
        best_key=best["key"] if best else None,
        fixed_read_bytes=reads(None),
        admitted_read_bytes=reads(chosen),
        best_read_bytes=reads(best),
        extra_over_best_bytes=reads(chosen) - reads(best),
    )


def report():
    # The first cap fits a packed entry exactly. The second fits the
    # more expensive slipped stride entry, but cannot fit two candidates.
    edge, room = 207_800, 207_900
    scenarios = [
        ("aligned", [Demand(4, slipped=False)], edge),
        ("single-slip", [Demand(4)], edge),
        ("below-probe-floor", [Demand(4, head=127, tail=8192)], room),
        ("same-prefix-different-tail", [Demand(1), Demand(1, tail=8192)], room),
        ("same-prefix-only-second-requested", [Demand(0), Demand(4)], room),
        *((f"repeat-{n}", [Demand(1), Demand(n)], room) for n in (1, 4, 64)),
    ]
    return dict(
        schema="reverse-pressure-model-v1",
        degree=DEGREE,
        probe_rows=PROBE,
        units="synthetic nominal read bytes and exact serialized list bytes",
        cases=[
            case(name, demands, base, stride) for name, demands, base in scenarios for stride in (False, True)
        ],
    )


if __name__ == "__main__":
    print(json.dumps(report(), indent=2))
