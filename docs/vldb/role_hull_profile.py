"""Compare the live tree with Dense on identical leader arrivals and active masks."""

from argparse import ArgumentParser
from collections import Counter
from functools import lru_cache
import json

from . import role_live_hull as live, role_mask_calls as pulses, role_probe_book as previous
from .role_costs import require
from .role_prices import digest


PACKET = pulses.PACKET.with_name("hull-forecast.json")


class Meter:
    def __init__(self, payload):
        self.old = previous.Book("dense" if payload else "clipped", payload)
        self.new = live.Hull(payload)
        self.unit = lru_cache(maxsize=32768)(self._unit)

    def _unit(self, n, m, y, active):
        before = self.old.lookup(n, m, y)
        current = live.validate(self.new, n, m, y, active)
        old_boundary, old_inside = before.count(m)
        boundary = sum(i in (0, m-1) for i in current.path)
        probes = len(current.path)-boundary
        price = len(before.pivots)
        baseline = sum(k == "node" for k, _, _ in before.reads)
        require(current.nodes <= baseline and price >= len(current.path), "raised search cost")
        require(current.roots == before.scheduled and
                (not current.roots or current.nodes == len(current.path)+current.skipped),
                "unpaired tree reads")
        prior_cut = (y+1)//2
        require(prior_cut <= current.cut, "backward rounding")
        interior = 1 < y < 2*m-1
        exact = int(interior and current.equal)
        known = int(interior and y % 2 and not (active >> (y//2) & 1))
        saved = price-len(current.path)
        skipped = current.skipped-current.legacy
        require(saved >= skipped, "unpaid skip charged as saving")
        clipped = len(previous.clipped(n, m, y))
        return dict(comparisons=boundary, probes=probes, gain=saved, improved=int(saved > 0),
                    clamped=current.clamped, skipped=current.skipped, legacy=current.legacy,
                    suppressed_tail=saved-skipped, earlier_exact=int(interior and y % 2),
                    exact=exact, retained=int(interior and current.hit is not None),
                    inactive_equalities=known, cut_changes=int(prior_cut != current.cut),
                    cut_displacement=current.cut-prior_cut, codes=current.codes,
                    roots=current.roots, nodes=current.nodes, directories=current.nodes,
                    logical_bytes=current.codes+6*current.nodes, baseline_nodes=baseline,
                    baseline_bytes=sum(size for _, _, size in before.reads),
                    baseline_comparisons=old_boundary, baseline_probes=old_inside, clipped=clipped,
                    scheduled_gain=saved*current.roots, holes=int(active.bit_count() < m),
                    scheduled_skipped=current.skipped*current.roots,
                    scheduled_clamped=current.clamped*current.roots)

    def row(self, sample, traffic):
        bill = Counter(n=1, wide=traffic["wide"], calls=traffic["leaders"])
        total, extreme = 0, None
        for n, m, y, d, f, mask, mult in pulses.outcomes(sample):
            total += mult
            bill["finger"] += f*mult
            bill["dynamic"] += d*mult
            if not n:
                for name in ("comparisons", "baseline_comparisons", "clipped"):
                    bill[name] += f*mult
                continue
            prices = self.unit(n, m, y, mask)
            for key, value in prices.items():
                bill[key] += value*mult
            case = [prices["gain"], n, m, y, hex(mask)]
            if extreme is None or extreme[0] < case[0]:
                extreme = case
        require(bill["earlier_exact"] == traffic["finger_exact"], "different equalities")
        require(bill["retained"] + traffic["finger_boundary"] == traffic["issued"],
                "different credited ranks")
        require(total == bill["calls"] and
                bill["baseline_comparisons"] + bill["baseline_probes"] ==
                bill["gain"] + bill["comparisons"] + bill["probes"], "comparison imbalance")
        require(bill["gain"] == bill["skipped"]-bill["legacy"]+bill["suppressed_tail"],
                "duplicate skip")
        bill["lost_exact"] = bill["earlier_exact"]-bill["exact"]
        bill["lower"] = int(bill["gain"] > 0)
        return bill, extreme


def quotes(data, payload):
    history = json.loads(pulses.calls.threshold.PACKET.read_bytes())
    meter = Meter(payload)
    for family in ("panels", "extras"):
        for label, lines in data[family].items():
            previous_rows = history[family][label]
            prior = pulses.calls.threshold.decode(previous_rows)
            for sample, row in zip(lines, previous_rows, strict=True):
                mode, policy, star, *_ = row.split()
                key = mode, policy, int(star)
                work, case = meter.row(sample, prior[key])
                for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
                    yield family, label, (view, policy, int(star)), work, case


def report(data, payload):
    pulses.verify(data)
    groups, examples = {}, {}
    for family, label, key, work, case in quotes(data, payload):
        for group in (family, family+"/"+key[1]):
            groups.setdefault(group, Counter()).update(work)
        if case and (family not in examples or case[0] > examples[family][0]):
            examples[family] = case + [label, *key]
    origin = json.loads(previous.baseline.PACKET.with_name("selective-profile.json").read_bytes())
    for group, costs in groups.items():
        old = origin["groups"][group]
        for field in ("n", "wide", "calls", "dynamic", "finger", "clipped"):
            require(old[field] == costs[field], "changed baseline")
        if not payload:
            require(costs["baseline_comparisons"] + costs["baseline_probes"] == old["clipped"]
                    and not costs["nodes"] and not costs["codes"], "earlier Clipped price")
            continue
        require(costs["baseline_comparisons"] + costs["baseline_probes"] == old["selective"] and
                costs["baseline_bytes"] == old["dense_bytes"] and costs["codes"] == old["checks"] and
                costs["roots"] == old["uses"] and costs["baseline_nodes"] == old["nodes"],
                "earlier table price")
    archive = (json.dumps(data, sort_keys=True, indent=2)+"\n").encode()
    return dict(inputs=digest(archive), dense=digest(payload) if payload else None, groups=groups, maximum=examples)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--clipped", action="store_true")
    book = b"" if parser.parse_args().clipped else previous.generate("dense")
    print(json.dumps(report(pulses.payload(), book), sort_keys=True, indent=2))
