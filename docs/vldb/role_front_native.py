"""Pair every measured borrowed cut with the prior implicit charge and both independent forecasts."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from . import role_front as front, role_implicit_native as previous
from . import role_lookup as lookup, role_guard_native as guard, role_rank_native as prior
from .role_costs import require
from .role_prices import digest


SOURCE = guard.Release("c4facd55db5d9224d4b84c502e6739bdecdc8cbf",
                       "fa7e4480b0c53d6ea34923d3b2dfcae368579858e20930c018a2bdd75d3b6c57",
                       17_135_904)
DRIVERS = prior.DRIVERS | {"roles.py": "b17d3ebd418f57799bfd01179586b1f4a9da2e4412c8dd4faa698e5b33651bef"}
FORECAST = "eb9bebfbf4bab9e037943a1355f2698d6fb6a8a9"
REGISTER = "5d10c5591dbe5cbfaa2157643c04a623e057aab7"
LEDGER = "ef824921cf682db27087a25ab0b0142cbce178aba0aef49f04d3d8a4d7a586e8"


def forecasts(archive):
    require(digest(front.PACKET.read_bytes()) == LEDGER, "different borrowed forecast")
    packet = guard.read(front.PACKET)
    require(packet["implicit"] == previous.LEDGER and packet["cuts"] == front.prior.CUTS,
            "different prior rates")
    grid = previous.forecasts(archive)
    for name, item in grid.items():
        rates = front.prior.decode(packet[item["family"]][name.split("/")[1]])
        require(rates.keys() == item["implicit"].keys(), "different schedule")
        item["borrowed"] = rates
    return grid


def pair(old, new):
    (a, prior_work), (b, work) = old, new
    totals = lookup.compare(a, b)
    require(prior_work["width"] == work["width"] and prior_work["idle"] == work["idle"],
            "different live axes")
    off = work["width"] > 128 or bool(work["idle"])
    for kind in ("occupied", "capacity", "selection"):
        key = kind+"_saved"
        saving = work[key] - prior_work[key]
        require(saving == 0 if off else saving >= 0, "invalid borrowing delta")
        totals[key] = saving
        totals[kind+"_lower"] = int(saving > 0)
    require(off or totals["occupied_lower"], "missing occupied cut")
    search = b["search"]
    totals.update(skipped=int(bool(search["suppressed"])), reads=int(bool(search["alias_reads"])),
                  idle=work["idle"], fallback=int(work["width"] > 128))
    return totals


def audit(root, reference, *, builds_file=lookup.builds.PINS,
          manifest=None, reference_manifest=None, partial=False):
    grid = forecasts(builds_file)
    first = prior.source(reference, reference_manifest, False, {f"implicit/{n}" for n in grid},
                         worker=previous.SOURCE, drivers=previous.DRIVERS,
                         register=previous.REGISTER, forecast=previous.FORECAST)
    second = prior.source(root, manifest, partial, {f"borrowed/{n}" for n in grid},
                          worker=SOURCE, drivers=DRIVERS, register=REGISTER, forecast=FORECAST)
    stats, changed = {}, {}
    for name, item in grid.items():
        rows = previous.panel(second, "borrowed", name, item, SOURCE, partial, header=front.header)
        if not rows:
            continue
        baseline = previous.panel(first, "implicit", name, item, previous.SOURCE)
        for slot, observed in rows.items():
            result = pair(baseline[slot], observed)
            if result["probe_changes"]:
                changed[f"{name}/{slot}"] = [v[0]["tables"]["meeting_probes"]
                                             for v in (baseline[slot], observed)]
            family = item["family"]
            for key in (family, f"{family}/{observed[1]['width']}", f"{family}/{observed[0]['policy']}"):
                stats.setdefault(key, Counter()).update(result)
    count = sum(stats.get(family, {}).get("n", 0) for family in ("panels", "extras"))
    require(partial or count == 2208, "incomplete borrowed replay")
    return dict(attempts=count, complete=not partial, source=SOURCE.source,
                control=previous.SOURCE.source, register=REGISTER, forecast=FORECAST,
                groups=stats, probe_changes=changed)


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("--manifest")
    p.add_argument("--reference-manifest")
    p.add_argument("--builds-file", type=Path, default=lookup.builds.PINS)
    p.add_argument("--partial", action="store_true")
    print(json.dumps(audit(**vars(p.parse_args())), indent=2, sort_keys=True))
