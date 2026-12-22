"""Apply both rank-only encodings to the frozen opaque comparison frequencies."""

from collections import Counter
from functools import lru_cache
import json

from . import role_regret_profile as prior, role_selective as model, role_selective_table as table
from .role_costs import require
from .role_prices import digest


PACKET = prior.PACKET.with_name("selective-profile.json")


def walk(book, n, m, y):
    node = book.root(n, m)
    if node is None:
        return 0, 0
    base, width, nodes, rights = 0, m, 0, 0
    while width:
        p, a, b = book.pivot(width, node)
        require(0 <= p < width, "bad pointer")
        x = 2*(base+p)+1
        nodes += 1
        if y == x:
            break
        if y < x:
            width, node = p, a
        else:
            base += p+1
            width, node = width-p-1, b
            rights += int(width != 0)
    return nodes, rights


def quotes():
    saved = json.loads(prior.PACKET.read_bytes())
    archive = prior.calls.unpack()
    require(digest(archive) == saved["calls"], "different histogram")
    data = json.loads(archive)
    require(data["inputs"] == prior.calls.inputs(), "different profiler")
    history = json.loads(prior.calls.threshold.PACKET.read_bytes())
    oracle = prior.table.generate()
    pool, _ = model.shapes()
    aligned, dense = (table.Table(table.encode(pool, v), v) for v in (False, True))

    @lru_cache(maxsize=65536)
    def quote(n, m, y, d, f):
        c, safe = prior.quote(oracle, n, m, y, d, f)
        nodes, right = walk(aligned, n, m, y)
        require((nodes, right) == walk(dense, n, m, y), "encoder disagreement")
        price = nodes or c
        require(price <= min(d, f+2, c+2), "deadline")
        return c, safe, price, nodes, right

    for family in ("panels", "extras"):
        for name, lines in data[family].items():
            reference = history[family][name]
            for line, sample in zip(reference, lines, strict=True):
                mode, policy, star, *values = line.split()
                work, worst = Counter(n=1), {}
                baseline = dict(zip(prior.calls.threshold.FIELDS, map(int, values), strict=True))
                work["wide"] = baseline["wide"]
                buckets = iter(map(int, sample.split()))
                for n, m, y, d, f, mult in zip(*(buckets,)*6, strict=True):
                    c, safe, price, nodes, right = quote(n, m, y, d, f)
                    work["calls"] += mult
                    work["selective"] += mult*price
                    work["checks"] += mult*int(model.possible(n, m))
                    work["uses"] += mult*int(nodes > 0)
                    work["nodes"] += mult*nodes
                    work["right"] += mult*right
                    for key, comparator in (("safe", safe), ("clipped", c), ("finger", f), ("dynamic", d)):
                        work[key] += mult*comparator
                        change = price-comparator
                        if key not in worst or change > worst[key][0]:
                            worst[key] = [change, [n, m, y, d, f]]
                        if change:
                            direction = "_gain" if change < 0 else "_loss"
                            work[key+direction] += mult
                require(work["calls"] == baseline["leaders"], "leader count")
                work["directories"] = work["uses"] + work["right"]
                work["aligned_bytes"] = work["checks"]+2*work["directories"]+4*work["nodes"]
                work["dense_bytes"] = work["checks"]+6*work["nodes"]
                for control in ("safe", "clipped", "finger", "dynamic"):
                    delta = work["selective"]-work[control]
                    category = "fewer" if delta < 0 else "more" if delta > 0 else "tied"
                    work[f"{control}_{category}"] = 1
                for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
                    yield family, name, (view, policy, int(star)), work, worst


def summary():
    saved = json.loads(prior.PACKET.read_bytes())
    groups, examples = {}, {}
    for family, name, key, work, worst in quotes():
        for label in (family, family+"/"+key[1]):
            groups.setdefault(label, Counter()).update(work)
        for tag, (value, shape) in worst.items():
            cases = examples.setdefault(family, {})
            if tag not in cases or value > cases[tag][0]:
                cases[tag] = [value, name, *key, shape]
    require(groups.keys() == saved["groups"].keys(), "missing sides")
    for key, row in groups.items():
        for arm in ("n", "wide", "calls", "safe", "dynamic", "finger", "clipped"):
            require(row[arm] == saved["groups"][key][arm], "different comparison")
    return dict(previous=digest(prior.PACKET.read_bytes()), groups=groups, worst=examples)


if __name__ == "__main__":
    print(json.dumps(summary(), sort_keys=True, indent=2))
