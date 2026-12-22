"""Non-Cartesian weighted endpoint requests with retained positive role clocks."""
from collections import Counter
from hashlib import sha256
from itertools import product
import json

from .guarded_graph import RoleGraph, checked, fixture
from .guarded_scan import Search
from .lifetime_sparse import Demand, Profile, run
from .lifetime_sparse_chains import solve
from .lifetime_sparse_forest import Plan
from .lifetime_sparse_tree import Tree


def _compile(g, pairs, mode, star):
    scene = RoleGraph(g, mode)
    owners = {}, {}
    cells = Counter()
    count = 0
    for s, t, value in pairs:
        if star and s == t:
            if s in scene.active:
                count = checked(count+value)
            continue
        a, b = scene.role(0, s), scene.role(1, t)
        owners[0].setdefault(a, s)
        owners[1].setdefault(b, t)
        cells[a, b] = checked(cells[a, b]+value)
    if not cells:
        return None, count
    axes = [sorted(side, key=side.get) for side in owners]
    left, right = [[(side[key], 1) for key in axis]
                   for side, axis in zip(owners, axes, strict=True)]
    x, y = [{key: i for i, key in enumerate(axis)} for axis in axes]
    weights = {(x[a], y[b]): v for (a, b), v in cells.items()}
    return (g, left, right, mode, weights, Demand(len(x), len(y), sorted(weights))), count


class _Trace:
    def __init__(self, job):
        g, a, b, mode, self.weights, self.grid = job
        self.engine = Search(g, a, b, star=False, projection=mode, meeting=True)
        self.trace = {}
        self.total = self.peak = self.live = 0

    def pay(self, i, j):
        worker = self.engine
        row, col = worker.p.a.slots[i], worker.p.b.slots[j]
        f, r = worker.tapes[0][row.owner], worker.tapes[1][col.owner]
        x, y = len(f.seen), len(r.seen)
        k = len(worker.log)
        yes = worker.claim(row, col)
        if yes:
            self.total = checked(self.total+self.weights[i, j])
        da, db = len(f.seen)-x, len(r.seen)-y
        self.trace[i, j] = (yes, da, db, tuple(worker.log[k:]))
        self.live += da+db
        self.peak = max(self.live, self.peak)
        refund = 0
        if j == self.grid.rows[i][-1]:
            refund += len(worker.tapes[0].pop(row.owner).seen)
        if i == self.grid.cols[j][-1]:
            refund += len(worker.tapes[1].pop(col.owner).seen)
        self.live -= refund
        return da, db, 0, 0, (x+da if j == self.grid.rows[i][-1] else 0), (
            y+db if i == self.grid.cols[j][-1] else 0)

    def complete(self):
        if self.live or any(self.engine.tapes) or len(self.trace) != len(self.weights):
            raise ArithmeticError("unreleased endpoint")
        return self.total


def _trial(g, pairs, mode, star, *, tree=None, hubs=0):
    direct = g.closure({s for s, _, _ in pairs}, True, False)
    active = set(g._edges[0]) | set(g._edges[1])
    total = checked(sum(w for s, t, w in pairs
                        if t in direct[s] or star and s == t and s in active))
    job, identity = _compile(g, pairs, mode, star)
    if not job:
        if total != identity:
            raise ArithmeticError("bad identity-only answer")
        return {"empty": 1}
    baseline = _Trace(job)
    d = baseline.grid
    for i, j in d.positions():
        baseline.pay(i, j)
    if baseline.complete()+identity != total:
        raise ArithmeticError(("bag closure", mode, pairs))
    record = baseline.trace
    values = {key: row[1:3] for key, row in record.items()}
    m, n = len(d.rows), len(d.cols)
    p = Profile(d, values, ((0,)*m, (0,)*n))
    stats = dict(rows=m, cols=n, real=len(values), inputs=len(pairs), true=total,
                 identity=identity, event_count=len(baseline.engine.log), row_peak=baseline.peak,
                 risk=p.risk(), exposed=len(d.exposed(d.rows))+len(d.exposed(d.cols)))
    if tree:
        if d.rows != tree.support.rows or d.cols != tree.support.cols:
            raise ArithmeticError("changed incidence order")
        # An isolated tag witness contributes one bag occurrence on this edge.
        tagged = checked(sum(w for (i, j), w in baseline.weights.items() if (i-j) % hubs == 0))
        if tagged != total:
            raise ArithmeticError("hub assignment")
        plan = Plan(d)
        trial = _Trace(job)
        for i, j in plan.cells:
            trial.pay(i, j)
        stats["centroid"] = plan.price(p)
        stats["plan"] = plan.stats
        order = []
        stats["block_opt"] = solve(p, order=order)
        offline = _Trace(job)
        for i, j in order:
            offline.pay(i, j)
        if (offline.complete()+identity != total or offline.trace != record
                or offline.peak != stats["block_opt"]):
            raise ArithmeticError("offline path order")
        if (trial.complete()+identity != total or trial.trace != record
                or trial.peak != stats["centroid"]["peak"]):
            raise ArithmeticError("centroid path order")
        if hubs == 1:
            for cell, (yes, x, y, history) in record.items():
                publish = tree.events[cell] > 0
                if not yes or (x, y, len(history)) != ((2, 2, 6) if publish else (0, 0, 0)):
                    raise ArithmeticError("exact activation")
            expected = 2*tree.h+4
            if (trial.peak != expected or stats["event_count"] != 4*len(values)
                    or stats["row_peak"] != tree.size+4):
                raise ArithmeticError("analytic tree price")
            stats["analytic_opt"] = expected
            if stats["block_opt"] != expected:
                raise ArithmeticError("closed form and offline prices disagree")
    if m*n <= 36:
        stats.update(optimum=p.oracle(), lifted=p.lifted().exact())
        if not stats["optimum"] <= stats["lifted"] <= stats["optimum"]+stats["risk"]:
            raise ArithmeticError("factor cut inequality")
    for order in ("column", "plain", "clip"):
        trial = _Trace(job)
        if order == "column":
            for j, line in enumerate(d.cols):
                for i in line:
                    trial.pay(i, j)
        else:
            replay = run(d, trial.pay, 0, clip=order == "clip")
            if trial.peak != replay["actual"]:
                raise ArithmeticError("peak discrepancy")
            stats[order+"_shadow"] = replay["shadow_peak"]
            stats[order+"_jumped"] = replay["jumped"]
        if trial.complete()+identity != total or trial.trace != record:
            raise ArithmeticError(("answer or cell history changed", order))
        stats[order+"_peak"] = trial.peak
    if tree and hubs == 1 and stats["column_peak"] != tree.size+4:
        raise ArithmeticError("analytic transpose")
    stats["sha256"] = sha256(json.dumps(list(record.values()), separators=(",", ":")).encode()).hexdigest()
    return stats


def _tiny():
    terms = (1, 2, 3)
    atoms = list(product(terms, repeat=2))
    totals = Counter()
    for bits in range(512):
        g = fixture((pair for i, pair in enumerate(atoms) if bits >> i & 1), [], [])[0]
        for mode, star in product(("Raw", "Marks"), (False, True)):
            pairs = [(i, j, i+j) for i, j in atoms if abs(i-j) <= 1]
            pairs += [(1, 1, 2), (2, 3, 1)]
            stats = _trial(g, pairs, mode, star)
            totals.update({k: v for k, v in stats.items() if type(v) is int})
            totals["cases"] += 1
    return totals


def _tagged(n):
    source, twin, x, y, target, alias = [range(2+k*n, 2+(k+1)*n) for k in range(6)]
    edges = set()
    for i in range(n):
        edges.update(((source[i], x[i]), (twin[i], x[i]), (x[i], 1),
                      (1, y[i]), (y[i], target[i]), (y[i], alias[i])))
    # Join distinct weighted endpoint factors on a single tag.
    # Consecutive buckets overlap, including repeated identical pairs.
    pairs = []
    for tag in range(n+1):
        group = range(max(0, tag-1), min(n, tag+1))
        left = [(bag[i], 1+i % 3+k) for i in group for k, bag in enumerate((source, twin))]
        right = [(bag[i], 1+i % 5+k) for i in group for k, bag in enumerate((target, alias))]
        pairs.extend((s, t, w*v) for s, w in left for t, v in right)
    return fixture(edges, [], [])[0], pairs


def tree_fixture(h, hubs):
    """One fixed-predicate p graph and exact A and B tag edges on the same IDs."""
    if h < 2 or hubs not in (1, 2):
        raise ValueError("height at least two with one or two hubs")
    tree = Tree(h)
    n = len(tree.support.rows)
    edges = set()
    for i in range(n):
        s, x, y, t = (i+3+k*n for k in range(4))
        mid = i % hubs+1
        edges.update(((s, x), (x, mid), (mid, y), (y, t)))
    w = 3+4*n
    left, right = [], []
    for i, j in tree.support.positions():
        for _ in range(1+(i+j) % 9):
            left.append((i+3, w))
            right.append((w, j+3+3*n))
            w += 1
    return tree, edges, left, right


def _profiles():
    for n in (3, 4, 5, 17, 63, 127):
        graph, pairs = _tagged(n)
        for mode in ("Raw", "Marks"):
            yield f"tag-{n}-{mode}", _trial(graph, pairs, mode, False)
        ring = fixture(((i+1, (i+1) % n+1) for i in range(n)), [], [])[0]
        all_pairs = [(i, j, i*j) for i, j in product(range(1, n+1), repeat=2)]
        yield f"star-{n}", _trial(ring, all_pairs, "Raw", True)
    for h, hubs in product((2, 3, 5, 7), (1, 2)):
        tree, edges, left, right = tree_fixture(h, hubs)
        graph = fixture(edges, [], [])[0]
        targets = dict(right)
        if len(targets) != len(left):
            raise ArithmeticError("tag ownership")
        tags = [(s, targets[w], 1) for s, w in left]
        yield f"tree-{h}-{hubs}", _trial(graph, tags, "Raw", False, tree=tree, hubs=hubs)


if __name__ == "__main__":
    print(json.dumps(dict(tiny=_tiny(), profiles=dict(_profiles())), sort_keys=True, indent=2))
