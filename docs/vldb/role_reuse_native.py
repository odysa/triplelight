"""Recheck physical G11 trials against G10, G11 logical and G12 table prices."""

from collections import Counter
from itertools import product
import json

from . import role_capacity, role_reuse, role_seed, role_support_native as prior, role_worker
from .role_costs import require
from .role_prices import digest
from .role_support import DIRECTIONS, LEDGER, ORDER, PAIRED, parse
from .role_support_native import fixed, paired_row, read, without


SOURCE = "7c93e4f2b313f5d82bd84481211014674e12471a"
BINARY = "19875e2561f9209512159eabbf59fa410a10b9dc21b88b9283636786f3fe5bab"
SEED = "236c6b2365dfcae97e8b53294b568a9a941ebc3d72461376f9eefe56de5d2c29"


def tables(actual, method, forecast, prices, nrows, stats):
    policy = actual["policy"]
    meeting = policy == "Meeting"
    least = meeting and method not in ("baseline", "leader")
    data = actual["tables"]
    paid = actual["residual"]["prepaid_pairs"]
    require(all(type(v) is int and v >= 0 for v in data.values()), "bad table counters")
    require(data["inserted"] == (forecast["first"] if least else 0) and
            data["decreased"] == (forecast["decreases"] if least else 0), "minimum updates")
    require(meeting or not data["meeting_probes"], "unexpected meeting test")
    probes = data["payment_probes"]
    require(paid <= probes <= nrows * sum(actual["residual"]["releases"]),
            "unjustified reverse payment probes")
    if not paid:
        require(not probes, "probed an empty credit")
    inferred = ((actual["projection"] == "Raw" and method in ("leader", "raw", "joint", "epoch"))
                or (method == "leader" and meeting)
                or (actual["arm"] == "joint-fibers" and method in ("joint", "epoch")))
    if not inferred:
        require(probes == paid, "explicit payment repeated")
    occupied = data["peak_bytes"]
    capacity = data["peak_capacity_bytes"]
    require(occupied <= capacity, "occupied bytes exceed usable capacity")
    if meeting:
        price = prices[method]
        require(occupied == price["bytes"], (method, occupied, price["bytes"]))
        require(price["capacity_low"] <= capacity <= price["capacity_high"],
                (method, capacity, price))
        stats["different_from_ideal"] += int(price["capacity_ideal"] != capacity)
    stats.update(verified=1, payment_probes=probes, prepaid=paid,
                 inserts=data["inserted"], decreases=data["decreased"],
                 reduced=int(forecast[method] < forecast["baseline"]))


def profile(now, base, label, order, method, support, reuse, costs, known, stats, partial):
    folder = "separate" if method == "baseline" else method
    here = now / folder / order / label
    if partial and not (here / "plan.json").exists():
        return
    ref = base / order / label
    version, previous = (read(x / "plan.json") for x in (here, ref))
    policies = DIRECTIONS if order == "one" else PAIRED
    schedule = list(product(policies, ORDER))
    arm = label.split("-", 1)[0]
    require(version["jobs"] == list(map(list, schedule)) and
            previous["timeout"] == 180 and
            without(version, "pins", "flags") == dict(without(previous, "pins", "flags"), timeout=420) and
            version["flags"] == dict(previous["flags"], reuse=folder) and
            version["pins"]["binary"]["sha256"] == BINARY and
            previous["pins"]["binary"]["sha256"] == prior.BINARY and
            without(version["pins"], "binary") == without(previous["pins"], "binary"),
            "image, request or worker drift")
    for slot, (policy, mode) in enumerate(schedule):
        source, old = here / str(slot), ref / str(slot)
        if partial and not (source / "verdict.json").is_file():
            continue
        query = read(old / "request.json")
        forecast = reuse[mode, policy]
        prices = support[mode, policy]
        control = "support" if order == "one" else "either"
        baseline = paired_row(old, query, arm, prices, control)
        observed = paired_row(source, dict(query, reuse=folder), arm,
                              dict(prices, expected=forecast[method]), "expected")
        require(observed["reuse"] == folder and without(fixed(observed), "tables", "reuse")
                == fixed(baseline) and observed["residual"] == baseline["residual"],
                f"{source} changed work")
        counts = stats.setdefault(method, {}).setdefault(policy, Counter())
        tables(observed, method, forecast, costs[mode][1], len(query["left"]), counts)
        key = label, mode, policy
        occupied = observed["tables"]["peak_bytes"]
        capacity = observed["tables"]["peak_capacity_bytes"]
        probes = observed["tables"]["payment_probes"]
        if method == "baseline":
            known[key] = (occupied, capacity, probes)
        o, c, p = known[key]
        for axis, value, old_value in (("occupied", occupied, o), ("capacity", capacity, c),
                                       ("payment", probes, p)):
            counts[axis + "_less"] += int(value < old_value)
            counts[axis + "_more"] += int(value > old_value)
        if policy != "Meeting":
            require(occupied <= o and (method != "minimum" or occupied == o),
                    "nonmeeting discovery changed")
            if method == "leader":
                known["leader", key] = occupied, probes
            if method == "raw":
                require((occupied, probes) == known["leader", key], "unequal Raw and Leader")
            if method == "joint" and arm == "role":
                require((occupied, probes) == known["leader", key], "Joint on separate classes")


def stress(root, inputs):
    pins = read(role_reuse.PACKET.with_name("reuse-stress.json"))
    summary, attempts = role_capacity.profile(root, inputs, pins, role_reuse.VARIANTS, BINARY, True)
    seed = read(role_seed.PACKET)["stress"]
    stats = Counter()
    for key, data in attempts.items():
        arm, policy, mode, method = key.split("/")
        old = attempts[f"{arm}/{policy}/{mode}/baseline"]
        require(data["payment_probes"] == 0, "direct credits on one cell")
        if policy == "Meeting":
            common, row = role_seed.decode(seed[arm+"-separation"])[mode]
            expected = row[method]
            require(data["peak_bytes"] == expected["bytes"] and
                    data["peak_capacity_bytes"] == expected["capacity_low"] ==
                    expected["capacity_high"], "separation price")
            if method not in ("baseline", "leader"):
                require(data["inserted"] == common["canonical"] + common["exceptions"],
                        "separation map mismatch")
        else:
            require(not data["meeting_probes"] and not data["inserted"] and not data["decreased"],
                    "unexpected minimum fields")
            if method == "minimum":
                require(data == old, "Minimum changed non-Meeting")
            if method == "raw" or (method == "joint" and arm == "role"):
                require(data == attempts[f"{arm}/{policy}/{mode}/leader"], "inference mismatch")
            saved = int(method == "epoch")
            if mode == "Raw" and method in ("leader", "raw", "joint", "epoch"):
                saved = 1 + int(policy == "Paired")
            require(old["peak_bytes"] - data["peak_bytes"] == 16*saved and
                    old["peak_capacity_bytes"] - data["peak_capacity_bytes"] == 48*saved,
                    "non-Meeting terminal slot discrepancy")
            stats["unchanged_nonmeeting"] += int(data == old)
            stats["saved_terminal_keys"] += saved
    return dict(summary, **stats)


def audit(now, old, partial=False, manifest=None):
    if (old / "index.json").exists():
        old = prior.archive(old)
    else:
        require((old / "source").read_text().strip() == prior.SOURCE, "baseline protocol source")
    for path, checksum in ((LEDGER, prior.SEALED), (role_reuse.PACKET, role_seed.PARENT),
                           (role_seed.PACKET, SEED)):
        require(digest(path.read_bytes()) == checksum, "different forecast")
    support = read(LEDGER)["panels"]
    methods = ["separate" if k == "baseline" else k for k in role_reuse.VARIANTS]
    now = role_worker.load(now, SOURCE, BINARY, methods, ("one", "either"), support, manifest)
    reuse = read(role_reuse.PACKET)["panels"]
    seed = read(role_seed.PACKET)["panels"]
    known, stats = {}, {}
    for label, sample in support.items():
        before = parse("\n".join(sample["lines"]))
        prices = role_reuse.compare(reuse[label], before, label.startswith("joint-"))
        costs = role_seed.decode(seed[label])
        for method in role_reuse.VARIANTS:
            for order in ("one", "either"):
                profile(now, old, label, order, method, before, prices, costs, known, stats, partial)
    if not partial:
        require(all(stats[method][policy]["verified"] == 156
                    for method, policy in product(role_reuse.VARIANTS, (*DIRECTIONS, *PAIRED))),
                "incomplete discovery grid")
    return stats


if __name__ == "__main__":
    args = role_worker.options(__doc__)
    result = audit(args.results, args.baseline, args.partial, args.manifest)
    if args.stress:
        result["stress"] = stress(*args.stress)
    print(json.dumps(result, indent=2, sort_keys=True))
