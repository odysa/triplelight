"""Price mandatory SPO/POS reads independently of query execution.

The fixture fits in every measured decoded cache. SPO and POS are used
only by mandatory restrictions. The OPTIONAL arm consults PSO.
"""
import argparse
import json
from pathlib import Path

from role_checks import require
from role_layout import Layout
import role_release


def runs(ranks):
    """The entire synthetic order is below one 256 KiB cap."""
    return sum((order, index - 1) not in ranks for order, index in ranks)


def price(layout, ordinary, direct=()):
    result = {}
    for order in ("spo", "pos"):
        misses = {r for r in ordinary if r[0] == order}
        packed = [ranks for side, ranks in direct if side.order == order]
        result[order] = dict(misses=len(misses), reads=len(misses) + sum(runs(r) for r in packed),
                             bytes=layout.bytes(misses) + sum(layout.bytes(r) for r in packed),
                             packed=sum(layout.bytes(r) for r in packed), frames=sum(map(len, packed)))
    return result


def total(cost):
    return {k: cost["pos"][k] + cost["spo"][k] for k in cost["pos"]}


def first(sides):
    chosen = min(range(len(sides)), key=lambda i: len(sides[i].values))
    return sides[chosen], sides[:chosen] + sides[chosen + 1:]


def choose(sides, policy):
    source, rest = first(sides)
    n = len(source.values)
    largest = max(len(p.values) for p in rest)
    if n < 32 or largest < 512:
        return "scalar"
    if n >= 512 and largest <= n * 16:
        return "postings"
    if policy == "full":
        return "scalar"
    if len(rest) > 1:
        return "adaptive" if policy == "hybrid" else "window"
    if policy == "fence":
        return "fence"
    probe, = rest
    # The upper endpoint may be beyond the prefix. Then the clipped
    # span extends to the end, provided the lower endpoint is in range.
    begin, end = source.values[0], source.values[-1]
    lo, hi = probe.select([begin]), probe.select([end])
    span = 0 if not lo else max(hi or probe.frames())[1] - min(lo)[1] + 1
    length = len(probe.frames())
    if 2 * span >= length and 4 * n >= length:
        return "target"
    return "fence" if n >= 4 * span else "scalar"


def charge(layout, sides):
    """Fixed masks and carries with the existing source and a full prefix limit per target."""
    source, rest = first(sides)
    source_bytes = layout.bytes(source.frames())
    largest = max(layout.bytes(p.frames()) for p in rest)
    return (84 << 10) + source_bytes + largest


def scalar(layout, sides):
    anchor, targets = first(sides)
    reads = set.union(*(side.bounds() for side in sides)) | anchor.frames()
    live = set(anchor.values)
    visits = len(sides) + len(live) + 1
    for target in targets:
        visits += len(live)
        reads.update(target.exact(live))
        live.intersection_update(target.values)
    return dict(cost=price(layout, reads), live=len(live), probes=visits)


def packed(layout, sides, policy, mode, warm=False):
    """One batch, one rank stream per input. A cached boundary is priced once only."""
    route = choose(sides, policy)
    if route == "scalar":
        return dict(route=route, cost=price(layout, ()) if warm else scalar(layout, sides)["cost"])
    discovered = set.union(*(side.bounds() for side in sides))
    source, targets = first(sides)
    clipped = 0
    if route == "postings":
        discovered.update(*[p.edges() for p in sides])
        requests = [(p, p.frames()) for p in sides]
    else:
        require(len(source.values) <= 512, "more than one batch possible")
        if policy == "hybrid" and len(targets) == 1:
            discovered.update(source.edges())
        if route == "target":
            target, = targets
            discovered.update(target.edges())
            requests = [(target, target.frames()), (source, source.frames())]
        else:
            clipped = charge(layout, sides)
            requests = [(source, source.frames())]
            live = set(source.values)
            for target in sorted(targets, key=lambda t: len(t.values)):
                if not live:
                    break
                owners = target.select(live)
                require(owners == target.words(live), "candidate word changes physical ranks")
                requests.append((target, owners))
                live.intersection_update(target.values)
    if warm and policy != "fence":
        # Full retention. Repeated complete requests need only resident
        # postings. A large dense target still consumes its source.
        if route == "postings":
            requests = []
        elif route == "target":
            requests = requests[1:]
    direct = []
    for side, ranks in requests:
        reused = set()
        if mode == "partial":
            # Optimistic. A thread-local memo can evict a trailing
            # boundary before the callback that actually consults it.
            reused = side.partial()
        if mode == "edges":
            reused = side.edges()
        direct.append((side, ranks - (discovered & reused)))
    return dict(route=route, cost=price(layout, () if warm else discovered, direct), clipped=clipped)


def study(data):
    rows = role_release.replay(data)
    verified = Layout(data["setup"]["snapshot"])
    result = []
    for i, question in enumerate(data["registration"]["queries"]):
        sides = [verified.prefixes[k] for k in question["terms"]]
        control = scalar(verified, sides)
        require(control["live"] == question["live"], "scalar result")
        record = dict(i=i, scalar=control)
        for policy in ("full", "hybrid", "fence"):
            fixture = rows[i, f"256-{policy}-fixed"]
            for mode in ("raw", "partial", "edges"):
                forecast = packed(verified, sides, policy, mode)
                route = "decline" if forecast["route"] == "scalar" else forecast["route"]
                require(fixture["route"] == route, "selected kernel")
                if mode == "raw":
                    aggregate = total(forecast["cost"])
                    require((aggregate["packed"], aggregate["frames"]) ==
                            (fixture["payload"], fixture["frames"]), "raw access mismatch")
                record[policy + "-" + mode] = forecast
        result.append(record)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("ordinary", type=Path)
    args = parser.parse_args()
    print(json.dumps(study(role_release.read(args.ordinary)), sort_keys=True, indent=2))
