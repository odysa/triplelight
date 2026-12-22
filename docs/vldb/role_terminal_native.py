"""Reconstruct every G22 charge and pair sealed searches with the G20 worker."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from . import role_front_native as control, role_terminal as price
from . import role_guard_native as guard, role_lookup as lookup, role_rank_native as prior
from .role_costs import require
from .role_prices import digest


SOURCE = guard.Release("d90c8c1396d560fdddc05a2c38f34688811ae254",
                       "2c6b37b061b692cf953481c7806515a000538ed7bcb241a0d90a6c03702a28f7",
                       17_311_632)
DRIVERS = prior.DRIVERS | {"roles.py": "528356431db50555d9c6d42266de8e035c842d4cc7f52979b7580d170a6f1404"}
REGISTER = "a500d3780b65479c0dcdc0bc2679b442bf1733a2"
FORECAST = "0db74a311fb4f8d6bd371abe8887483ef15a5983"
LEDGER = "0af18840ab9ffd49fb0a107cd1f0c3667e509b228590ab0b0c7acff02d0f4760"
TERMINAL = ("ends", "records_returned", "bytes_returned", "capacity_returned", "present",
            "active", "closed", "boxed", "boxed_slots", "boxed_growth", "with_tables", "with_slots")
CAPACITY = ("boxed_slots", "boxed_growth", "with_slots")


def forecasts(archive):
    require(digest(price.PACKET.read_bytes()) == LEDGER, "changed signed forecast")
    data = guard.read(price.PACKET)
    price.verify(data)
    grid = control.forecasts(archive)
    for name, item in grid.items():
        costs = price.decode(data[item["family"]][name.split("/")[1]])
        require(costs.keys() == item["borrowed"].keys(), "different terminal roster")
        item["sealed"] = costs
    return grid


def expected(item, key):
    old = item["borrowed"][key]
    values, counts = price.prices(item["sealed"][key], item["trail"][key], old, key)
    fields = {k: values[k] for k in TERMINAL}
    active = bool(values["present"])
    wide = values["largest_axis"] > 128
    fields.update(pair_bytes=(424 if wide else 24+old["header"]) if active else 0,
                  body_bytes=336 if active and not wide else 0)
    return fields, counts


def restore(row, fields, counts):
    """Account separately for any observed map reservation drift. All other fields are exact."""
    require(row["guard"] == "sealed", "different release policy")
    measured = row["terminal"]
    require(set(measured) == set(fields) and all(type(v) is int and v >= 0 for v in measured.values()),
            "invalid terminal shape")
    require(measured["boxed"] <= measured["boxed_slots"] <= measured["boxed_growth"] and
            measured["with_slots"] >= max(measured["with_tables"], row["selection"]["extra_peak"],
                                          measured["boxed_slots"]+row["selection"]["capacity"]),
            "inconsistent terminal reservations")
    changed = {}
    for key in fields:
        if measured[key] != fields[key]:
            require(key in CAPACITY, (key, measured[key], fields[key]))
            changed[key] = [fields[key], measured[key]]
    for field, mark in (("search", "peak_records"), ("tables", "peak_bytes"),
                        ("tables", "peak_capacity_bytes")):
        key = {"peak_records": "records", "peak_bytes": "occupied", "peak_capacity_bytes": "usable"}[mark]
        prior.fields(row[field], {mark: counts[key+"_after"]})
    prior.fields(row["rank_mask"], dict(aligned=[counts["aligned_after"], counts["reserved_after"]]))
    normalized = dict(row, guard="borrowed",
                      search=dict(row["search"], peak_records=counts["records_before"]),
                      tables=dict(row["tables"], peak_bytes=counts["occupied_before"],
                                  peak_capacity_bytes=counts["usable_before"]),
                      rank_mask=dict(row["rank_mask"], aligned=[counts["aligned_before"],
                                                               counts["reserved_before"]]))
    del normalized["terminal"]
    return normalized, changed


def verify_row(row, request, partition, item, original):
    key = request["projection"], request["policy"], int(request["star"])
    require(request["guard"] == "sealed", "different request")
    fields, work = expected(item, key)
    normalized, changed = restore(row, fields, work)
    header = control.front.header
    control.previous.reserved(normalized, item, key, "borrowed", header)
    old, _ = control.previous.compact.verify_row(normalized, dict(request, guard="borrowed"),
                                                 partition, item, "borrowed", header)
    probe = lookup.compare(original, old)
    probes = [v["tables"]["meeting_probes"] for v in (original, old)] if probe["probe_changes"] else None
    work.update(probe_changes=int(bool(probes)), map_changes=int(bool(changed)))
    for field in CAPACITY:
        actual = row["terminal"][field]
        work[field+"_observed"] = actual
        work[field+"_excess"] = actual-fields[field]
        work[field+"_observed_more"] = int(actual > work[field+"_before"])
        work[field+"_observed_less"] = int(actual < work[field+"_before"])
    return work, probes, changed


def audit(root, reference, *, builds_file=lookup.builds.PINS, manifest=None,
          reference_manifest=None, partial=False):
    grid = forecasts(builds_file)
    first = prior.source(reference, reference_manifest, False, {f"borrowed/{n}" for n in grid},
                         worker=control.SOURCE, drivers=control.DRIVERS,
                         register=control.REGISTER, forecast=control.FORECAST)
    second = prior.source(root, manifest, partial, {f"sealed/{n}" for n in grid},
                          worker=SOURCE, drivers=DRIVERS, register=REGISTER, forecast=FORECAST)
    stats, probes, capacities = {}, {}, {}
    for name, item in grid.items():
        label = "sealed/"+name
        here = second/label
        if partial and not (here/"plan.json").is_file():
            continue
        plan = guard.plan(label, item["packet"], item["image"], SOURCE)
        require(guard.canonical(guard.read(here/"plan.json")) == guard.canonical(plan), label)
        baseline = control.previous.panel(first, "borrowed", name, item, control.SOURCE,
                                         header=control.front.header)
        for slot, job in enumerate(plan["jobs"]):
            path = here/str(slot)
            if partial and not (path/"verdict.json").is_file():
                continue
            try:
                trial = prior.capture(path, item, plan, job)
                result, diff, changed = verify_row(*trial, item, baseline[slot][0])
            except (ValueError, TypeError, KeyError) as exc:
                raise ValueError(f"{label} {' '.join(job)}: {exc}") from exc
            if changed:
                capacities[f"{name}/{slot}"] = changed
            if diff:
                probes[f"{name}/{slot}"] = diff
            family = item["family"]
            for group in (family, family+"/"+job[0], family+"/"+str(trial[0]["rank_mask"]["largest_axis"])):
                stats.setdefault(group, Counter()).update(result)
    count = sum(stats.get(family, {}).get("n", 0) for family in ("panels", "extras"))
    require(partial or count == 2208, "incomplete release replay")
    return dict(attempts=count, complete=not partial, source=SOURCE.source, forecast=FORECAST,
                control=control.SOURCE.source, register=REGISTER, groups=stats,
                exact_capacity=not capacities, capacity_changes=capacities, probe_changes=probes)


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--manifest")
    parser.add_argument("--reference-manifest")
    parser.add_argument("--builds-file", type=Path, default=lookup.builds.PINS)
    parser.add_argument("--partial", action="store_true")
    print(json.dumps(audit(**vars(parser.parse_args())), sort_keys=True, indent=2))
