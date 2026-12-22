"""Price sorted POS key batches from the public holdout counters, with a fair one-frame cache."""
import argparse
from dataclasses import dataclass
from itertools import product
from pathlib import Path

from frame_transfer import CAP, PRICES
from stream_certificate import MAX, require
from wd_holdout import ROOT, evidence, verify, wire

OUTPUT = ROOT/"carry.json"


def curve(cold, warm, batch):
    """Numerator and divisor of an expected additive cost. None means one unbroken sweep."""
    if batch is None:
        return warm, 1
    require(batch >= 1 and isinstance(batch, int), "positive integer batch required")
    return cold+(batch-1)*warm, batch


@dataclass(frozen=True)
class Placement:
    saved: int
    cold_bytes: int
    full_bytes: int
    cold_calls: int
    refs: int
    bit: int


class Sweep:
    def __init__(self, scans, masks):
        base = scans["inline"]
        self.overflow = base["ordered"] - base["prefixes"]
        self.histogram = {int(k): count for k, count in masks.items()}
        require(MAX*2 <= CAP and self.overflow >= 0 and len(self.histogram) == len(masks)
                and all(0 <= key < 1 << len(PRICES) and count > 0
                        for key, count in self.histogram.items()), "bad placement data")
        self.plans = {}
        for bit, name in enumerate(("inline", *PRICES)):
            row = scans[name]
            flag = 0 if not bit else 1 << (bit-1)
            refs = sum(n for mask, n in self.histogram.items() if mask & flag)
            require(refs == row["references"] <= row["requests"]
                    and row["prefixes"] == base["prefixes"] <= row["ordered"] <= base["ordered"]
                    and row["donor"] >= row["donor_once_per_descriptor"] >= 0,
                    "inconsistent multiplicities")
            self.plans[name] = Placement(
                base["stored"]-row["stored"],
                row["primary"]+row["donor"]-base["primary"],
                row["stored"]+row["donor_once_per_descriptor"]-base["stored"],
                row["ordered"]+row["requests"]-base["ordered"], refs, flag)

    def max_difference(self, a, b):
        """Full-sweep excess calls of a over b, including any primary savings of b."""
        extra = sum(n for mask, n in self.histogram.items() if mask & b.bit and not mask & a.bit)
        return a.refs - b.refs + min(self.overflow, extra)

    def calls(self, a, b):
        return -self.max_difference(b, a), self.max_difference(a, b)

    def region(self, arm, rate, batch, robust):
        """Integer call prices where this arm is certified best or has not been ruled out."""
        require(rate >= 0, "negative frequency")
        a = self.plans[arm]
        start, end = 0, None
        for b in self.plans.values():
            wire_bytes, scale = curve(a.cold_bytes-b.cold_bytes, a.full_bytes-b.full_bytes, batch)
            excess = self.calls(a, b)[int(robust)]
            calls, _ = curve(a.cold_calls-b.cold_calls, excess, batch)
            intercept = 1000*scale*(a.saved-b.saved)-rate*wire_bytes
            slope = rate*calls
            # Gain is intercept - slope * call_price, inclusive of ties.
            if slope < 0:
                start = max(start, -((-intercept)//slope))
            elif slope > 0:
                high = intercept//slope
                end = high if end is None else min(end, high)
            elif intercept < 0:
                return None
        return [start, end] if end is None or start <= end else None

    def winners(self, rate, batch, robust):
        return {name: interval for name in self.plans
                if (interval := self.region(name, rate, batch, robust)) is not None}

    def endpoints(self):
        base = self.plans["inline"]
        results = {}
        for name, (q, c) in PRICES.items():
            arm = self.plans[name]
            low, high = self.calls(arm, base)
            require(low >= 0, "invalid request bound")
            reversal = None
            if arm.cold_bytes < 0 < arm.full_bytes:
                reversal = 1 + (arm.full_bytes-1-arm.cold_bytes)//arm.full_bytes
            gain = 1000*arm.saved-q*arm.full_bytes
            results[name] = dict(bytes=[arm.cold_bytes, arm.full_bytes],
                                 cold_calls=arm.cold_calls, full_calls=[low, high],
                                 first_nonnegative_batch=reversal,
                                 full_gain=[gain-q*c*high, gain-q*c*low])
        return results


def derive(folder=ROOT):
    verify(folder)
    source = evidence(folder)["frames"]
    model = Sweep(source["scans"], source["masks"])
    frontiers = {}
    for q, batch in product((100, 1000), (1, None)):
        label = "single" if batch else "full"
        frontiers[f"{q}_{label}"] = dict(certified=model.winners(q, batch, True),
                                         outer=model.winners(q, batch, False))
    return dict(overflow=model.overflow, endpoints=model.endpoints(), prices=frontiers)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--record", type=Path, help="new output path, exclusive creation")
    args = parser.parse_args()
    raw = wire(derive()) + b"\n"
    if args.record:
        with args.record.open("xb") as f:
            f.write(raw)
    else:
        require(OUTPUT.read_bytes() == raw, "different price or batch evidence")
    print("verified all seven placements against the holdout ledger")
