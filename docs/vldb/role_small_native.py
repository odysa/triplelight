"""Verify compact dispatch and aligned guard peaks against the simultaneous cut tape."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from . import role_lookup as lookup, role_guard_native as guard, role_rank_native as prior
from . import role_small as small
from .role_costs import require
from .role_prices import digest


SOURCE = guard.Release("ddefb5d39539837e1625949ccd6fc0e40bd3f8fb",
                       "1e98e807fb611d5e9bbaaa01d2ab5853742364cdbdca4bd25ac8416120e3fb52",
                       16_956_512)
DRIVERS = prior.DRIVERS | {"roles.py": "558122c5499514c72f9a490a8cc33d6fcb58a0423ce535efd8d119ec18d1bf4b"}
FORECAST = "4541120293140c1b32196486147079824b49605f"
REGISTER = "d62c1cb98ee3ab3f14c1428eae0c3a9dd4d422cf"
CUTS = "20f7a0d932ced9681db64594cc4e52ff4952cca96e6cc57b252be054608f917e"


def forecasts(archive):
    grid = lookup.forecasts(archive)
    require(digest(small.PACKET.read_bytes()) == CUTS, "different simultaneous prices")
    packet = guard.read(small.PACKET)
    small.verify(packet)
    for name, item in grid.items():
        item["cuts"] = small.decode(packet[item["family"]][name.split("/")[1]])
    return grid


def predicted(item, key, header):
    width = small.owners(item["axes"], key[0])
    row, cuts = item["trail"][key], item["cuts"][key]
    size = header(width)
    # Above 128 the registered worker uses direct maps. They are excluded
    # from columns 2 and 3 of the table tape, so read 0 and 1 instead.
    column = 0 if width > 128 else 2
    pair = [small.peak(row, cuts, column + i, size) for i in range(2)]
    selection = dict(cursor_extra=size if row["live"] else 0, extra_peak=small.selection(row, size))
    return dict(largest_axis=width, aligned=pair), selection


def normalize(row, item, key, arm="small", header=small.cursor_bytes):
    """Only the verified payload fields may change in translation back to Finger."""
    mask, fields = predicted(item, key, header)
    old, baseline = predicted(item, key, lambda width: small.cursor_bytes(width, False))
    require(row["guard"] == arm, "different policy")
    prior.fields(row["rank_mask"], mask)
    prior.fields(row["selection"], fields)
    bits = {k: v for k, v in row["rank_mask"].items() if k not in mask}
    selection = dict(row["selection"], **baseline)
    work = Counter(occupied=mask["aligned"][0], capacity=mask["aligned"][1],
                   selection_saved=baseline["extra_peak"] - fields["extra_peak"],
                   idle=int(not fields["cursor_extra"]), width=mask["largest_axis"])
    for i, name in enumerate(("occupied", "capacity")):
        saved = old["aligned"][i] - mask["aligned"][i]
        require(saved >= 0, "unexpected increase against Finger")
        work[name + "_saved"] = saved
        work[name + "_lower"] = int(saved > 0)
    return dict(row, guard="finger", rank_mask=bits, selection=selection), work


def verify_row(row, request, partition, item, arm="small", header=small.cursor_bytes):
    require(request["guard"] == arm, "wrong requested arm")
    key = request["projection"], request["policy"], int(request["star"])
    raw, work = normalize(row, item, key, arm, header)
    old, _ = lookup.verify_row(raw, dict(request, guard="finger"), partition, item)
    return old, work


def compare(root, reference, grid, partial, *, source=SOURCE, arm="small", header=small.cursor_bytes):
    stats = {}
    changed = {}
    for name, item in grid.items():
        label = f"{arm}/{name}"
        here = root / label
        if partial and not (here / "plan.json").is_file():
            continue
        spec = guard.plan(label, item["packet"], item["image"], source)
        require(guard.canonical(guard.read(here / "plan.json")) == guard.canonical(spec),
                ("panel contract", label))
        original = f"finger/{name}"
        control = guard.plan(original, item["packet"], item["image"], lookup.SOURCE)
        prior_jobs = lookup.panel(reference, original, control, item)
        for slot, job in enumerate(spec["jobs"]):
            path = here / str(slot)
            if partial and not (path / "verdict.json").is_file():
                continue
            try:
                row = prior.capture(path, item, spec, job)
                result, work = verify_row(*row, item, arm, header)
                first = prior_jobs[slot][0]
                work.update(lookup.compare(first, result))
            except (KeyError, TypeError, ValueError) as exc:
                raise ValueError(f"{label} {' '.join(job)}: {exc}") from exc
            if work["probe_changes"]:
                changed[f"{label}/{slot}"] = [r["tables"]["meeting_probes"] for r in (first, result)]
            family = item["family"]
            width = work.pop("width")
            for group in (family, f"{family}/{width}", f"{family}/{job[0]}"):
                stats.setdefault(group, Counter()).update(work)
    count = sum(stats.get(family, {}).get("n", 0) for family in ("panels", "extras"))
    require(partial or count == 2208, "incomplete compact replay")
    return dict(attempts=count, complete=not partial, groups=stats, probe_changes=changed)


def audit(root, reference, *, builds_file=lookup.builds.PINS, manifest=None,
          reference_manifest=None, partial=False):
    grid = forecasts(builds_file)
    control = {f"{arm}/{name}" for arm in lookup.ARMS for name in grid}
    reference = prior.source(reference, reference_manifest, False, control, worker=lookup.SOURCE,
                             drivers=lookup.DRIVERS, register=lookup.REGISTER, forecast=lookup.FORECAST)
    root = prior.source(root, manifest, partial, {f"small/{name}" for name in grid}, worker=SOURCE,
                        drivers=DRIVERS, register=REGISTER, forecast=FORECAST)
    return dict(source=SOURCE.source, control=lookup.SOURCE.source, register=REGISTER,
                forecast=FORECAST, **compare(root, reference, grid, partial))


if __name__ == "__main__":
    p = ArgumentParser(description=__doc__)
    p.add_argument("root", type=Path)
    p.add_argument("reference", type=Path)
    p.add_argument("--manifest")
    p.add_argument("--reference-manifest")
    p.add_argument("--builds-file", type=Path, default=lookup.builds.PINS)
    p.add_argument("--partial", action="store_true")
    print(json.dumps(audit(**vars(p.parse_args())), indent=2, sort_keys=True))
