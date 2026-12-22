"""Replay fixed positive-demand contacts against the physical role receipts and price saved prefixes."""

from collections import Counter, defaultdict
import gzip
import json

from .. import role_archive, role_native, role_prices
from ..role_costs import require
from . import lattice
from .queues import Queues, Use
from .reference import execute


def snapshots(certs, observed, trim=False):
    """Assign exact contiguous event blocks to individual aggregate decisions."""
    trace = []
    fields = role_native.predict("Meeting", certs, trace)
    require(all(observed[k] == v for k, v in fields.items()), "different measured totals")
    levels, ends = Counter(), defaultdict(set)
    jobs = []
    require(len(trace) == 3*len(certs), "different cell count")
    for number, ((s, t), proof) in enumerate(sorted(certs.items())):
        active, df, dr = trace[3*number:3*number+3]
        roots = ((0, s), (1, t))
        levels[roots[0]] += df
        levels[roots[1]] += dr
        a = levels[roots[0]]
        b = levels[roots[1]] if active == 3 else 0
        require(active in (1, 3) and proof.decided(a, b), "invalid checkpoint")
        if trim:
            _, a, b = min((x+y, x, y) for x, y in proof.points if x <= a and y <= b)
        job = []
        for root, n in zip(roots, (a, b), strict=True):
            if n:
                ends[root].add(n)
                job.append((root, n))
        jobs.append((s, job))
    costs = {}
    for key, ticks in ends.items():
        last = 0
        for end in sorted(ticks):
            costs[key, end] = (end-last, end-last)
            last = end
    if not trim:
        require(sum(w for w, _ in costs.values()) == sum(fields["events"]), "delivery total")
    contacts = []
    for s, job in jobs:
        blocks = tuple((key, x) for key, n in job for x in sorted(ends[key]) if x <= n)
        require(sum(costs[b][0] for b in blocks) == sum(n for _, n in job), "broken block")
        contacts.append((s, Use(blocks)))
    return contacts, costs


def price(contacts, costs, lanes):
    queues = [[] for _ in range(lanes)]
    original = []
    for row, step in contacts:
        i = row % lanes
        original.append(i)
        queues[i].append(step)
    problem = Queues(queues, costs)
    row_order = execute(queues, costs, original)
    serial = execute(queues, costs, sorted(original))
    optimum, word = problem.optimum()
    require(lattice.peak(queues, costs) == optimum, "different independent full-grid peak")
    require(problem.decide(optimum-1) is None, "slack answer")
    require(execute(queues, costs, word) == optimum, "invalid execution order")
    require(optimum <= min(row_order, serial), "exceeded feasible schedule")
    return dict(row_order=row_order, serial=serial, optimum=optimum,
                projected=problem.states, longest=len(problem.cost)-1,
                path="".join(map(str, word)))


def compare(certificates, observed, lanes=(2, 3)):
    for trim in (False, True):
        contacts, costs = snapshots(certificates, observed, trim)
        denominator = sum(w for w, _ in costs.values())
        single = max(sum(costs[x][0] for x in step.labels) for _, step in contacts)
        orders = {str(k): price(contacts, costs, k) for k in lanes}
        for case in orders.values():
            require(single <= case["optimum"] <= case["row_order"] <= denominator, "bad price")
        yield "shortest" if trim else "checkpoint", dict(blocks=len(costs), events=denominator,
                                                          mandatory=single, orders=orders)


def verify():
    archive = role_archive.ARCHIVE.read_bytes()
    capture = json.loads(gzip.decompress(archive))
    role_archive.verify(capture)
    reports = {}
    for yago in (False, True):
        data = json.loads(gzip.decompress(role_prices.archive(yago).read_bytes()))
        role_prices.verify(data, yago=yago)
        for key, record in data["graphs"].items():
            label = "skew" if key == "10m-adaptive" else key.removeprefix("pilot-")
            folder = f"yago/{key}-resume" if yago else f"steps/role-{label}"
            raw = [json.loads(a["stdout"]) for a in capture["panels"][folder]["attempts"]]
            packet, pin = role_prices.packet(key, yago)
            require(record["packet"] == pin, "different graph")
            modes = dict(role_prices.profiles(record["events"], packet))
            for mode in ("Raw", "Marks"):
                observed, = [s for s in raw if s["projection"] == mode and s["policy"] == "Meeting"]
                require(observed["mass"] == str(packet["positive"]), "missing proof mass")
                digests = dict(compare(modes[mode]["literal"], observed["search"]))
                reports[f"{key}/{mode}"] = dict(packet=pin, contacts=observed["search"]["pairs"],
                                                  mass=packet["positive"], **digests)
    require(len(reports) == 26, "incomplete paired input")
    return dict(panels=reports, capture=role_prices.digest(archive))


if __name__ == "__main__":
    print(json.dumps(verify(), sort_keys=True, indent=2))
