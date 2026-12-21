"""Profile predicted capacity and capacity minus one for a frozen graph product."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

import roles
from resources import identity, run

SUPPORT = ("base", "support", "last", "exhaust", "saturate", "either")
DISCOVERY = ("baseline", "leader", "minimum", "raw", "joint", "epoch")


SEEDS = (
    "minseed",
    "epochseed",
    "minlate",
    "epochlate",
    "minunit",
    "epochunit",
    "minsplit",
    "epochsplit",
)


VECTORS = ("min8", "min64", "minall", "epoch8", "epoch64", "epochall")


def flags(variant, job):
    policy = job["policy"]
    opts = dict(
        policy=policy,
        projection=job["projection"],
        positions=True,
        retire=True,
        star=False,
        mask_words=2**19,
        owner_keys=2**20,
    )
    if variant in DISCOVERY + SEEDS + VECTORS:
        opts["reuse"] = "separate" if variant == "baseline" else variant
        opts["support"] = "support" if policy in ("Forward", "Reverse") else "either"
    elif variant != "base":
        opts["support"] = variant
    return opts


def grid(predictions, kind):
    if kind == "support":
        items = {"role": predictions}
        variants = SUPPORT
    else:
        items = predictions
        variants = {"seed": SEEDS, "vector": VECTORS, "discovery": DISCOVERY}[kind]
        roles.require(set(items) == {"role", "joint"}, "expected both quotients")
    for name, prices in items.items():
        policies = ("Meeting",) if kind in ("seed", "vector") else roles.ORDERS
        pairs = [(row["policy"], row["projection"]) for row in prices]
        roles.require(
            sorted(pairs) == sorted(product(policies, roles.MODES)),
            "incomplete forecast",
        )
        for job in prices:
            for variant in variants:
                peak = job[variant]
                roles.require(type(peak) is int and peak > 0, "peak")
                for limit in (peak, peak - 1):
                    yield name, job, variant, limit


def verify(row, request, job, variant, name):
    status = roles.check(row, request, job["mass"], name == "joint")
    if request["records"] < job[variant]:
        roles.require(status == "query-Budget", "unexpected below-bound outcome")
        return "refused"
    roles.require(status == "ok", "forecast failure " + status)
    fields = row["search"]
    roles.require(fields["peak_records"] == job[variant], "peak drift")
    roles.require(fields["events"] == [job["forward"], job["reverse"]], "events")
    roles.require(
        fields["meetings"] == job["meetings"] and fields["reuse"] == job["reuse"],
        "certificates",
    )
    if variant in DISCOVERY + SEEDS + VECTORS:
        counters = row["tables"]
        roles.require(
            0 <= counters["peak_bytes"] <= counters["peak_capacity_bytes"], "table fill"
        )
        if variant in SEEDS + VECTORS:
            prices = job["expected"][variant]
            roles.require(counters["peak_bytes"] == prices["bytes"], "occupied")
            roles.require(
                prices["capacity_low"]
                <= counters["peak_capacity_bytes"]
                <= prices["capacity_high"],
                "capacity envelope",
            )
            if variant in VECTORS:
                traffic = row["vector"]
                roles.require(
                    set(traffic)
                    == set(prices["traffic"])
                    | {
                        "discovery_bytes",
                        "discovery_capacity",
                        "transient_discovery",
                        "transient",
                    },
                    "vector schema",
                )
                roles.require(
                    all(traffic[k] == v for k, v in prices["traffic"].items()),
                    "vector movements",
                )
                roles.require(
                    all(
                        traffic[k] == prices[k]
                        for k in (
                            "discovery_bytes",
                            "discovery_capacity",
                            "transient_discovery",
                        )
                    ),
                    "discovery peak",
                )
                roles.require(
                    prices["transient_low"]
                    <= traffic["transient"]
                    <= prices["transient_high"],
                    "transient envelope",
                )
        if variant not in ("baseline", "leader") and job["policy"] == "Meeting":
            roles.require(counters["decreased"] == job["decreases"], "minima")
    return "exact"


def inputs(source, release):
    return {
        k: identity(source / k) for k in ("rows.bin", "packet.json", "prices.json")
    } | {"release": identity(release)}


def panel(source, release, target, kind, timeout):
    pins = inputs(source, release)
    packet = json.loads((source / "packet.json").read_bytes())
    bags = roles.validate(packet)
    rows = source / "rows.bin"
    roles.require(pins["rows.bin"]["bytes"] == packet["rows"] * 24, "rows")
    prices = json.loads((source / "prices.json").read_bytes())
    jobs = list(grid(prices, kind))
    roles.require(all(j["mass"] == packet["positive"] for _, j, _, _ in jobs), "mass")
    target.mkdir()
    roles.save(
        target / "plan.json",
        dict(
            schema="role-capacity-v1",
            kind=kind,
            pins=pins,
            timeout=timeout,
            settings=roles.FLAGS,
            jobs=len(jobs),
        ),
    )
    images = {}
    for name in sorted({x[0] for x in jobs}):
        image = target / (name + ".img")
        arm = "G-" + name
        meta = run(
            target / name,
            [release, arm, "build", rows, image],
            roles.FLAGS,
            timeout,
            sample=True,
        )
        roles.save(target / name / "resources.json", meta)
        roles.require(meta["status"] == "ok", "build")
        images[name] = identity(image)
        roles.save(target / name / "image.json", images[name])
    counts = Counter()
    for slot, (name, job, variant, limit) in enumerate(jobs):
        folder = target / str(slot)
        folder.mkdir()
        request = dict(bags, records=limit, **flags(variant, job))
        roles.save(folder / "request.json", request)
        command = [
            release,
            "G-" + name,
            "reach",
            target / (name + ".img"),
            folder / "request.json",
        ]
        meta = run(folder, command, roles.FLAGS, timeout)
        roles.save(folder / "resources.json", meta)
        status = meta["status"]
        if status == "ok":
            try:
                status = verify(
                    json.loads((folder / "stdout").read_bytes()),
                    request,
                    job,
                    variant,
                    name,
                )
            except (OSError, KeyError, TypeError, ValueError) as exc:
                status = "invalid: " + str(exc)
        counts[status] += 1
        roles.save(folder / "verdict.json", status)
        if status not in ("exact", "refused"):
            print(
                slot,
                name,
                job["policy"],
                job["projection"],
                variant,
                limit,
                status,
                flush=True,
            )
    roles.require(pins == inputs(source, release), "input drift")
    roles.require(
        all(identity(target / (k + ".img")) == v for k, v in images.items()),
        "image drift",
    )
    roles.save(target / "counts.json", counts)
    print(target.name, dict(counts), flush=True)
    return int(counts != dict(exact=len(jobs) // 2, refused=len(jobs) // 2))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("kind", choices=("support", "discovery", "seed", "vector"))
    for k in ("source", "release", "target"):
        p.add_argument(k, type=Path)
    p.add_argument("--timeout", type=int, default=180)
    a = p.parse_args()
    roles.require(a.timeout > 0, "missing limit")
    raise SystemExit(panel(a.source, a.release, a.target, a.kind, a.timeout))
