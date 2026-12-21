"""Audit terminal-support physical counters against the sealed forecast and old reader."""

import argparse
from collections import Counter
from itertools import product
import json
from pathlib import Path

from . import role_panels
from .role_costs import require
from .role_prices import digest, packet
from .role_support import BASELINE, DIRECTIONS, LEDGER, ORDER, PAIRED, parse


SCHEDULES = ("one", "either", "support", "last", "exhaust", "saturate")
SOURCE = "6f64b38af84820de1b9a3d2640c9e7550a7baa25"
BINARY = "be723a07132a1904f7680c07135d719c09d9dc872c0ba005021e4f1e1e78a465"
SEALED = "10f68eb2f6efd2c47f6cc6330949073a49701817589f814a8df5d7d22a5c28a5"
MANIFEST = "a591fdd017eb61494c88f0878c752d73284425a69f3de1a86750c8b91c082c19"


def read(path):
    return json.loads(path.read_bytes())


def without(value, *names):
    return {k: v for k, v in value.items() if k not in names}


def fixed(row):
    return dict(without(row, "ns", "open_ns", "residual", "support", "search", "prepare"),
                search=without(row["search"], "peak_records"),
                prepare=without(row["prepare"], "ns"))


def residual(actual, forecast, variant):
    fields = actual["residual"]
    expired = fields["expired_hits"]
    prepaid = fields["prepaid_pairs"]
    dropped = fields["skipped_hits"]
    last, end, full = fields["releases"]
    counts = [expired, prepaid, dropped, last, end, full]
    require(all(type(n) is int and n >= 0 for n in counts), "negative counter")
    search = actual["search"]
    arrivals = sum(search["events"]) - search["ends"]
    require(expired + prepaid + dropped <= arrivals, "double charge for delivery")
    if variant == "support":
        require(not (prepaid or last or end or full), "premature settlement")
    else:
        require(last + end + full == forecast["r_starts"], "reverse conservation")
        if variant == "last":
            require(not (prepaid or end or full), "early payment on last use")
        elif variant == "exhaust":
            require(not full and end == forecast["exhausted"], "wrong exhaustion count")
        elif variant == "either":
            require(end == forecast["exhausted"] and full == forecast["saturated"]
                    and prepaid == forecast["credited"], "wrong mixed prepayment")
        elif variant == "saturate":
            # A cursor satisfying both tests is categorized as exhausted.
            require(full == forecast["saturated"] and end <= forecast["exhausted"],
                    "wrong saturation count")
    return dropped, expired + prepaid


def paired_row(source, request, arm, price, variant):
    result = read(source / "stdout")
    resources = read(source / "resources.json")
    require(read(source / "request.json") == request, "request differs")
    require(read(source / "verdict.json") == resources["status"] == "ok"
            and resources["exit_code"] == 0 and "failure" not in result, "incomplete query")
    require(result["schema"] == "fiber-reach-v2" and result["arm"] == arm + "-fibers"
            and result.get("support") == request.get("support") and not result["defer"]
            and result["positions"] and result["retire"], "reader flags")
    require(result["projection"] == request["projection"] and result["policy"] == request["policy"]
            and result["mass"] == str(price["mass"]), "wrong query answer or choice")
    s = result["search"]
    events = [price["forward"], price["reverse"]]
    require(s["events"] == events and s["rounds"] == max(events)
            and s["starts"] == [price["f_starts"], price["r_starts"]]
            and s["diagonal"] == "0"
            and all(s[k] == price[k] for k in ("reuse", "pairs", "meetings")), "changed schedule")
    require(s["peak_records"] == price[variant] <= request["records"],
            f'{source}: predicted {price[variant]} observed {s["peak_records"]}')
    return result


def campaign(root, old, label, panel, previous, schedule, seen, partial):
    arm, name = label.split("-", 1)
    prior = "one" if schedule == "one" else "retire"
    variant = "support" if schedule == "one" else schedule
    source = root / schedule / label
    if partial and not (source / "plan.json").is_file():
        return Counter()
    reference = old / prior / label
    current, original = read(source / "plan.json"), read(reference / "plan.json")
    jobs = list(map(list, product(DIRECTIONS if schedule == "one" else PAIRED, ORDER)))
    require(current["schema"] == "fiber-campaign-v1" and current["arm"] == "G-" + arm
            and current["jobs"] == jobs and without(current, "flags", "pins") ==
            without(original, "flags", "pins"), "campaign settings changed")
    require(current["pins"]["binary"]["sha256"] == BINARY
            and original["pins"] == previous[prior + "/" + label]["pins"]
            and without(current["pins"], "binary") == without(original["pins"], "binary"),
            "image, packet or worker differs")
    require(current["flags"] == dict(original["flags"], support=variant), "different budgets")
    yago = "-" in name
    registry = name if yago else ("10m-adaptive" if name == "skew" else "pilot-" + name)
    q, checksum = packet(registry, yago)
    require(current["pins"]["packet"]["sha256"] == checksum == panel["request_sha256"],
            "packet changed")
    bags = {k: q[k] for k in ("left", "right", "predicate")}
    prices = parse("\n".join(panel["lines"]))
    totals = Counter()
    for slot, (policy, mode) in enumerate(jobs):
        current_slot = source / str(slot)
        if partial and not (current_slot / "verdict.json").is_file():
            continue
        price = prices[mode, policy]
        require(price["mass"] == q["positive"], "wrong mass forecast")
        request = dict(bags, **original["flags"], projection=mode, policy=policy)
        base = paired_row(reference / str(slot), request, arm, price, "base")
        row = paired_row(current_slot, dict(request, support=variant), arm, price, variant)
        require(fixed(row) == fixed(base), f"{current_slot}: physical counters changed")
        counts = residual(row, price, variant)
        key = label, policy, mode
        require(seen.setdefault(key, counts) == counts, "inconsistent support deliveries")
        totals.update(verified=1, reduced=int(price[variant] < price["base"]),
                      prepaid=row["residual"]["prepaid_pairs"], expired=row["residual"]["expired_hits"],
                      discarded=row["residual"]["skipped_hits"])
        if yago:
            totals["yago_extra"] += 1
        if price[variant] == price["base"]:
            totals["tied"] += 1
            totals["tied_without_discard"] += int(not counts[0])
            totals["tied_label"] += int(yago and name.endswith("-label"))
    return totals


def archive(root):
    names = {f"{s}/{label}" for s in SCHEDULES for label in read(LEDGER)["panels"]}
    return role_panels.load(root, MANIFEST, names)


def audit(root, old=None, partial=False):
    require(digest(LEDGER.read_bytes()) == SEALED, "different forecast")
    if (root / "index.json").exists():
        root = archive(root)
    else:
        require((root / "source").read_text().strip() == SOURCE, "different source")
    if old is None:
        old = role_panels.prior()
    cases = read(LEDGER)
    require(cases["baseline"] == digest(BASELINE.read_bytes()), "GR receipt changed")
    previous = read(BASELINE)["campaigns"]
    results = {}
    seen = {}
    for schedule in SCHEDULES:
        stats = Counter()
        for label, panel in cases["panels"].items():
            stats.update(campaign(root, old, label, panel, previous, schedule, seen, partial))
        results[schedule] = stats
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("old", type=Path, nargs="?", help="optional original GR directory")
    parser.add_argument("--partial", action="store_true")
    args = parser.parse_args()
    print(json.dumps(audit(args.root, args.old, args.partial), indent=2, sort_keys=True))
