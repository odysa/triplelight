"""Price the ordered aliases, compare every event, and retain negative controls."""
import argparse
from collections import Counter
from hashlib import sha256
from itertools import product
import json
from random import Random

from .guarded_cases import profiles, tiny
from .guarded_graph import MODES, fixture, scalar
from .guarded_holes import Completion
from .guarded_join import Indexed
from .guarded_scan import Control


PLANS = {
    "eager": dict(eager=True), "slice": {}, "notice": dict(notify=True),
    "lazy": dict(thresholds=False), "memo": dict(notify=True, memo=True),
}


def _verify(data, settings, *, detail=False):
    exact = scalar(*data, settings["star"])
    results = {}
    for name in ("selected", "combined", *PLANS, "complete0", "complete1", "complete2"):
        if name in PLANS:
            engine = Indexed(*data, **settings, verify=True, **PLANS[name])
        elif name.startswith("complete"):
            engine = Completion(*data, **settings, budget=int(name[-1]))
        else:
            engine = Control(*data, **settings, combined=name == "combined")
        row = engine.run()
        if row["count"] != exact or name != "selected" and engine.log != events:
            raise ArithmeticError(("answer or order changed", settings, name, row, exact))
        if name == "selected":
            events = engine.log
        row["heap_accesses"] = sum(row[k] for k in ("heap_reads", "heap_writes",
                                                    "position_reads", "position_writes"))
        results[name] = row
    base = results["combined"]
    for k in range(3):
        trial = results["complete"+str(k)]
        trial["more"] = int(trial["calls"] > base["calls"])
        trial["fewer"] = int(trial["calls"] < base["calls"])
        if trial["more"]:
            raise ArithmeticError("completion increased control calls")
    for name in PLANS:
        row = results[name]
        if (row["calls"]+base["reused"] != base["calls"]
                or row["events"] != base["events"] or row["tested"] != base["tested"]
                or row["rejected"] != base["rejected"]
                or row["explicit"] != row["calls"]+row["temp_lazy"]+row["direct_lazy"]):
            raise ArithmeticError(("unpriced alias", name, base, row))
        if name == "eager" and row["explicit"] != row["calls"]:
            raise ArithmeticError("eager rank test has no round")
    if not detail:
        return results
    raw = json.dumps(events, separators=(",", ":")).encode("ascii")
    return dict(**settings, chronology=sha256(raw).hexdigest(), arms=results)


def jobs():
    for projection, meeting, star in product(MODES, (False, True), (False, True)):
        yield dict(projection=projection, meeting=meeting, star=star)


def stress():
    for name, data in tiny():
        yield name, data
    for name, data in profiles(8).items():
        yield name, data


def exhaustive():
    bags = ([(1, 2), (2, 3), (3, 4)], [(3, 0), (2, 5), (1, 7), (2, 3), (3, 9)])
    for mask in range(512):
        arcs = [(1+k//3, 1+k%3) for k in range(9) if mask >> k & 1]
        for left, right in (bags, bags[::-1]):
            data = fixture(arcs, left, right)
            for settings in jobs():
                yield data, settings


def sampled():
    rng = Random(17)
    for case in range(5000):
        n = rng.randint(2, 12)
        ids = range(1, n+1)
        p = rng.randint(1, n)

        def terms():
            return [(rng.randint(1, n+2), rng.randint(0, 6))
                    for _ in range(rng.randint(n, 2*n+1))]

        edges = [e for e in product(ids, repeat=2) if rng.randrange(n) < p]
        data = fixture(edges, terms(), terms())
        yield data, dict(star=bool(case % 5), meeting=bool(case % 7), projection=rng.choice(MODES))


def audit(cases):
    totals = {}
    for data, settings in cases:
        for name, row in _verify(data, settings).items():
            total = totals.setdefault(name, Counter())
            total.update(instances=1)
            total.update(row)
    return totals


def series():
    for name, data in stress():
        for settings in jobs():
            yield dict(name=name, **_verify(data, settings, detail=True))
    for n in (127, 384):
        for name, data in profiles(n).items():
            yield dict(name=name, n=n, **_verify(data, dict(
                star=False, meeting=True, projection="Marks"), detail=True))


def compact(records):
    frames = list(records)
    fields = {}
    for key in frames[0]["arms"]:
        fields[key] = sorted({k for row in frames for k in row["arms"][key]})
    yield {"columns": fields}
    for row in frames:
        raw = row.pop("arms")
        row["arms"] = {k: [raw[k][f] for f in columns] for k, columns in fields.items()}
        yield row


def limits():
    totals = Counter()
    weight = (1 << 64)-1
    left = [(1, weight)]
    right = [(2, weight), (3, weight)]
    for mode in MODES:
        opts = dict(star=False, meeting=True, projection=mode)
        for label, data in (
                ("fallback", fixture([(1, 2), (4, 3)], left, right)),
                ("hidden", fixture([(1, 2), (4, 3)], left*2, right[1:])),
                ("addition", fixture([(1, 2), (1, 3), (4, 3)], left, right))):
            for choice in [Control, Indexed, Completion]:
                try:
                    trial = choice(*data, **opts).run()
                except OverflowError:
                    if label == "fallback" and choice != Indexed:
                        raise
                    totals[label+"_declines"] += 1
                else:
                    if (label != "fallback" or trial["count"] != weight*weight
                            or choice == Completion and not trial["completion_fallback"]):
                        raise ArithmeticError("completion hid overflow")
                    totals["checked"] += 1
    return totals


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--profiles", action="store_true")
    parser.add_argument("--raw", action="store_true")
    args = parser.parse_args()
    if args.profiles:
        for entry in series() if args.raw else compact(series()):
            print(json.dumps(entry, sort_keys=True, separators=(",", ":")), flush=True)
    else:
        print(json.dumps(dict(exhaustive=audit(exhaustive()), seed17=audit(sampled()),
                              limits=limits()),
                         sort_keys=True, indent=2))


if __name__ == "__main__":
    main()
