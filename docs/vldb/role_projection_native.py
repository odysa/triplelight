"""Check rank projections, optional lookup filters and prior native receipts together."""

from argparse import ArgumentParser
from collections import Counter
import json
from pathlib import Path

from . import role_guard_native as guard, role_lookup as lookup, role_rank_native as prior
from . import role_probe_native as campaigns, role_projection_model as model
from .role_costs import require


RELEASES = {
    "g28": campaigns.Batch(
        guard.Release(
            "e4a0d207dcece359cc35d0c470cc199dd8cb9b72",
            "afe7f571fe4cd3650f247898a5deabc7da91e33eba3028d0b0751c921a6c7525",
            17_587_120,
        ),
        "3b58ea0b095631494253c989ee86c2f5d553af62bfd83324ffebd2187e35655e",
        "1b0001c56e3c5c7a1b4baefa0525d41d808d040b",
        "0e5570e26cb0161a1f827dbbd270be5875949206",
        ("byte-hull",),
    ),
    "g26": campaigns.Batch(
        guard.Release(
            "fc47de29a77552e2ceebdbf68f55993695b2edf2",
            "729f11c8d92ba19611d90bf8514ffa1874a90881cda12a602bc20c48b3fe2579",
            17_563_600,
        ),
        "161afdd993b0281afee30f3830a41ef486c0590dcc960e6a66dc81da555cbf29",
        "7f8a7ce1e17d906c66cf46b3fe04c2808f1d9246",
        "e68d3911922e3cdfb5a8531ccfef03539c4732a4",
        ("hull", "dense-hull"),
    ),
}


def reference_plan(reference, checksum, names):
    return prior.source(
        reference,
        checksum,
        False,
        {f"{a}/{n}" for a in lookup.ARMS for n in names},
        worker=lookup.SOURCE,
        drivers=lookup.DRIVERS,
        register=lookup.REGISTER,
        forecast=lookup.FORECAST,
    )


def inputs(batch, root, manifest, grid, table, partial):
    labels = {f"{arm}/{name}" for arm in batch.arms for name in grid}
    tree = prior.source(
        root,
        manifest,
        partial,
        labels,
        worker=batch.worker,
        drivers=prior.DRIVERS | {"roles.py": batch.driver},
        register=batch.register,
        forecast=batch.forecast,
    )
    payload = b""
    if "dense-hull" in batch.arms:
        payload = table.read_bytes() if table else campaigns.books.generate("dense")
        if not manifest:
            require(payload in (root / "launch").read_bytes(), "table absent from pinned worker")
    return tree, payload


def strip(row, arm, forecast, finger, expected):
    """Check each new wire field exactly before normalizing to the historical schema."""
    require(row["guard"] == arm, "wrong requested policy")
    require(
        guard.canonical(row["lookup"]) == guard.canonical(expected),
        ("different lookup charges", row["lookup"], expected),
    )
    reduced = dict(row, guard="finger", lookup=finger)
    for field, value in forecast.extra.items():
        actual = reduced.pop(field)
        require(guard.canonical(actual) == guard.canonical(value), (field, actual, value))
    require(not reduced.keys() & {"hull", "decision_table", "bytes_filter", "residue"}, "unexpected counters")
    return reduced


def panel(root, name, arm, batch, item, forecasts, partial):
    label = f"{arm}/{name}"
    folder = root / label
    if partial and not (folder / "plan.json").is_file():
        return
    spec = guard.plan(label, item["packet"], item["image"], batch.worker)
    require(
        guard.canonical(guard.read(folder / "plan.json")) == guard.canonical(spec), ("changed plan", label)
    )
    for slot, job in enumerate(spec["jobs"]):
        path = folder / str(slot)
        if partial and not (path / "verdict.json").is_file():
            continue
        try:
            row, request, partition = prior.capture(path, item, spec, job)
            key = job[1], job[0], int(request["star"])
            token = item["family"], name.split("/")[1], key
            estimate = forecasts[arm][token]
            finger, expected = model.expected(item, key, estimate)
            reduced = strip(row, arm, estimate, finger, expected)
            checked, _ = lookup.verify_row(reduced, dict(request, guard="finger"), partition, item)
        except (KeyError, ValueError, TypeError) as exc:
            raise ValueError(f"{label} {' '.join(job)}: {exc}") from exc
        yield slot, checked, estimate.counts


def audit(
    version,
    root,
    reference,
    *,
    builds_file=lookup.builds.PINS,
    manifest=None,
    reference_manifest=None,
    table=None,
    partial=False,
):
    batch = RELEASES[version]
    grid = lookup.forecasts(builds_file)
    previous = reference_plan(reference, reference_manifest, grid)
    current, payload = inputs(batch, root, manifest, grid, table, partial)
    predictions = model.index(batch.arms, grid, payload)
    stats, deltas = {}, {}
    for name, item in grid.items():
        base = None
        for arm in batch.arms:
            for slot, row, price in panel(current, name, arm, batch, item, predictions, partial):
                if base is None:
                    tag = "finger/" + name
                    spec = guard.plan(tag, item["packet"], item["image"], lookup.SOURCE)
                    base = lookup.panel(previous, tag, spec, item)
                old = base[slot][0]
                diff = lookup.compare(old, row)
                if diff["probe_changes"]:
                    deltas[f"{arm}/{name}/{slot}"] = [r["tables"]["meeting_probes"] for r in (old, row)]
                family = item["family"]
                costs = price.copy()
                costs.update(probe_changes=diff["probe_changes"])
                costs["n"] = 1
                costs["tests"] = costs["comparisons"] + costs["probes"]
                for label in (family, family + "/" + row["policy"]):
                    stats.setdefault(label, {}).setdefault(arm, Counter()).update(costs)
    attempts = sum(row["n"] for k in ("panels", "extras") for row in stats.get(k, {}).values())
    require(partial or attempts == 2208 * len(batch.arms), "incomplete schedule")
    return dict(
        attempts=attempts,
        complete=not partial,
        source=batch.worker.source,
        register=batch.register,
        forecast=batch.forecast,
        control=lookup.SOURCE.source,
        table=guard.identity(payload) if payload else None,
        groups=stats,
        probe_changes=deltas,
    )


if __name__ == "__main__":
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("version", choices=RELEASES)
    parser.add_argument("root", type=Path)
    parser.add_argument("reference", type=Path)
    parser.add_argument("--manifest")
    parser.add_argument("--reference-manifest")
    parser.add_argument("--table", type=Path, help="optional pinned dense.bin")
    parser.add_argument("--builds-file", type=Path, default=lookup.builds.PINS)
    parser.add_argument("--partial", action="store_true")
    print(json.dumps(audit(**vars(parser.parse_args())), indent=2, sort_keys=True))
