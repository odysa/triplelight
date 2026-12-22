"""Forecast the cost of a forced slow first key on the ordered leader panels."""

from collections import Counter
from functools import lru_cache
import json

from . import role_hull_profile as hull, role_leaf as leaf
from .role_costs import require

PACKET = hull.PACKET.with_name("leaf-forecast.json")
FIELDS = (
    "comparisons",
    "probes",
    "exact",
    "retained",
    "clamped",
    "skipped",
    "legacy",
    "cut_changes",
    "cut_displacement",
    "codes",
    "roots",
    "nodes",
    "directories",
    "logical_bytes",
)


def relation(diff):
    return "more" if diff > 0 else "less" if diff < 0 else "tie"


def price(result):
    return result["comparisons"] + result["probes"]


class Forecast:
    def __init__(self, payload):
        self.clip = hull.Meter(b"")
        self.dense = hull.Meter(payload)
        self.reads = set()
        self.unit = lru_cache(maxsize=32768)(self._unit)

    def _unit(self, n, m, y, mask):
        narrow = n <= 16
        exposed = narrow and leaf.shape(n, m)
        forced = exposed and leaf.forced(n, m, mask)
        a = self.clip.unit(n, m, y, mask)
        b = self.dense.unit(n, m, y, mask)
        if narrow:
            require(exposed == bool(b["roots"]), "different critical shapes")
        chosen = b if not narrow or forced else a
        bill = {name: chosen[name] for name in FIELDS}
        bill.update(
            exposed=int(exposed),
            forced=int(forced),
            switched=int(exposed and not forced),
            bypassed=b["codes"] - bill["codes"],
            clipped=price(a),
            dense=price(b),
            old_codes=b["codes"],
            old_nodes=b["nodes"],
            old_bytes=b["logical_bytes"],
        )
        if bill["codes"]:
            reads = self.dense.old.lookup(n, m, y).reads[: 1 + 2 * bill["nodes"]]
            require(sum(v for _, _, v in reads) == bill["logical_bytes"], "invalid address set")
            self.reads.update(reads)
        for old in ("clipped", "dense"):
            diff = price(chosen) - bill[old]
            bill[old + "_arrivals_" + relation(diff)] = 1
        return bill

    def row(self, sample, traffic):
        bill = Counter(n=1, wide=traffic["wide"], calls=traffic["leaders"])
        total = 0
        for n, m, y, d, f, mask, mult in hull.pulses.outcomes(sample):
            total += mult
            if not n:
                for name in ("comparisons", "dense", "clipped"):
                    bill[name] += mult * f
                for old in ("clipped", "dense"):
                    bill[old + "_arrivals_tie"] += mult
                continue
            unit = self.unit(n, m, y, mask)
            require(price(unit) <= min(d, f + 2), "missed budget")
            for name, value in unit.items():
                bill[name] += mult * value
        for old in ("clipped", "dense"):
            bill[old + "_rows_" + relation(price(bill) - bill[old])] = 1
        require(bill["retained"] + traffic["finger_boundary"] == traffic["issued"], "different hits")
        require(total == bill["calls"], "lost multiplicity")
        return bill


def quotes(data, meter, family):
    history = json.loads(hull.pulses.calls.threshold.PACKET.read_bytes())
    for label, lines in data[family].items():
        rows = history[family][label]
        prior = hull.pulses.calls.threshold.decode(rows)
        for sample, row in zip(lines, rows, strict=True):
            mode, policy, star, *_ = row.split()
            bill = meter.row(sample, prior[mode, policy, int(star)])
            for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
                yield label, (view, policy, int(star)), bill


def report():
    data = hull.pulses.payload()
    hull.pulses.verify(data)
    dense = hull.previous.generate("dense")
    groups, addresses = {}, {}
    for family in ("panels", "extras"):
        meter = Forecast(dense)
        for _, (_, policy, _), bill in quotes(data, meter, family):
            for group in (family, family + "/" + policy):
                groups.setdefault(group, Counter()).update(bill)
        addresses[family] = sum(size for _, _, size in meter.reads)
    for old, name in (("clipped", "hull-clipped.json"), ("dense", "hull-forecast.json")):
        baseline = json.loads(PACKET.with_name(name).read_bytes())
        for group, cost in groups.items():
            prior = baseline["groups"][group]
            require(cost[old] == price(prior), "old comparisons")
            for field in ("n", "wide", "calls", "retained"):
                require(cost[field] == prior.get(field, 0), "old controls")
            if old == "dense":
                require(
                    cost["old_bytes"] == prior["logical_bytes"]
                    and cost["old_nodes"] == prior["nodes"]
                    and cost["old_codes"] == prior["codes"],
                    "old table bytes",
                )
    inputs = hull.digest((json.dumps(data, sort_keys=True, indent=2) + "\n").encode())
    require(inputs == baseline["inputs"], "different masks")
    return dict(inputs=inputs, table=hull.digest(dense), groups=groups, distinct_bytes=addresses)


if __name__ == "__main__":
    print(json.dumps(report(), sort_keys=True, indent=2))
