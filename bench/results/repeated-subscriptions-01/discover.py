"""Optional search for plans and dual witnesses. Verification has no solver dependency."""

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

from scipy.optimize import linprog
from scipy.sparse import coo_matrix

sys.path.insert(0, str(Path(__file__).resolve().parent))
from certificates import Instance
from compile_plans import checked
from replay import HERE, records, table
from subscriptions import rosters


class Search:
    """Build the relaxation in >= form, preserving constraint order for price extraction."""

    def __init__(self, instance):
        self.problem = instance
        self.cost = []
        self.rows = []
        self.stays = {}
        cuts = [[] for _ in instance.batches]
        incoming = {}
        self.prices = []
        for i, (j, fee) in instance.intervals.items():
            start, end = instance.events[i][0], instance.events[j][0]
            stay = self.var(fee)
            self.stays[stay] = i
            incoming[j] = stay
            for t in range(start, end):
                cuts[t].append((stay, -1))
            terms = [(self.var(1), 1), (stay, -1)]
            if i in incoming:
                terms.append((incoming[i], 1))
            self.add(terms, 0, "write", i)
        for t, crossings in enumerate(cuts):
            if len(crossings) > instance.slots:
                self.add(crossings, -instance.slots, "cut", t)
        i = 0
        for batch in instance.batches:
            rows = self.offers(batch, instance.width, True)
            cols = self.offers(batch, instance.height, False)
            for word in batch:
                y, x = divmod(word, instance.width)
                terms = [(self.var(2), 1)]
                if y in rows:
                    terms.append((rows[y], 1))
                if x in cols:
                    terms.append((cols[x], 1))
                if i in incoming:
                    terms.append((incoming[i], 1))
                self.add(terms, 1, "rent", i)
                i += 1
        self.nodes = 0

    def offers(self, batch, size, rows):
        # Tied or dearer scans have an equivalent or cheaper singleton replacement.
        counts = defaultdict(int)
        for word in batch:
            y, x = divmod(word, self.problem.width)
            counts[y if rows else x] += 1
        return {k: self.var(size + 1) for k, n in counts.items() if 2 * n > size + 1}

    def var(self, cost):
        self.cost.append(cost)
        return len(self.cost) - 1

    def add(self, terms, rhs, kind, t):
        self.rows.append((terms, rhs))
        self.prices.append((kind, t))

    def solve(self, path=(), integral=False):
        rows = self.rows + [([(k, 2 * v - 1)], v) for k, v in path]
        ri, ci, values, bounds = [], [], [], []
        for r, (terms, b) in enumerate(rows):
            for k, a in terms:
                ri.append(r)
                ci.append(k)
                values.append(-a)
            bounds.append(-b)
        matrix = coo_matrix((values, (ri, ci)), shape=(len(rows), len(self.cost)))
        result = linprog(
            self.cost,
            A_ub=matrix.tocsr(),
            b_ub=bounds,
            bounds=(0, 1),
            method="highs",
            integrality=int(integral),
            options={"mip_rel_gap": 0.0, "time_limit": 25.0},
        )
        if not result.success:
            raise RuntimeError(result.message)
        return result

    def certificate(self, sol):
        packed = bytearray(len(self.problem.events))
        cuts = []
        # Ignore the branch constraints. The checker directly substitutes fixed variables.
        for (kind, i), m in zip(self.prices, sol.ineqlin.marginals[: len(self.rows)], strict=True):
            price = max(0, round(-8 * m))
            if kind == "cut":
                if price:
                    cuts.append([i, price])
            elif kind == "rent":
                packed[i] += 9 * min(16, price)
            else:
                packed[i] += min(8, price)
        return dict(labels=packed.hex(), cuts=cuts)

    def fractional(self, sol):
        return {k: min(sol.x[k], 1 - sol.x[k]) for k in self.stays if 1e-6 < sol.x[k] < 1 - 1e-6}

    def tree(self, sol, path, target):
        self.nodes += 1
        if self.nodes > 255:
            raise RuntimeError("unclosed proof tree")
        proof = self.certificate(sol)
        value = self.problem.bound(proof, {self.stays[k]: v for k, v in path})
        if -(-value // 8) >= target:
            return proof
        choices = self.fractional(sol)
        if not choices:
            raise RuntimeError("insufficient price precision or suboptimal candidate")
        k = max(choices, key=choices.get)
        children = []
        for v in (0, 1):
            fork = path + [(k, v)]
            children.append(self.tree(self.solve(fork), fork, target))
        return dict(start=self.stays[k], branches=children)

    def find(self):
        from controls import execute

        relaxed = self.solve()
        candidate = self.solve(integral=True) if self.fractional(relaxed) else relaxed
        selected = sorted(i for k, i in self.stays.items() if candidate.x[k] > 0.5)
        cost = execute(self.problem, selected)["cost"]
        record = dict(keep=selected, root=self.certificate(relaxed))
        proof = self.tree(relaxed, [], cost)
        if "branches" in proof:
            record["partition"] = proof
        checked(self.problem, record)
        return record


def main():
    args = argparse.ArgumentParser(description=__doc__)
    args.add_argument("mode", choices=["reset", "carry"])
    args.add_argument("output", type=Path)
    task = args.parse_args()
    inputs = rosters(HERE)
    views = records("tables.jsonl") if task.mode == "carry" else [None] * len(inputs)
    with task.output.open("x", encoding="ascii") as f:
        for sub, pair in zip(inputs, views, strict=True):
            dirty = None
            if pair is not None:
                before, after = [table(sub, s) for s in pair]
                dirty = {j for j, (a, b) in enumerate(zip(before, after, strict=True)) if a != b}
            plan = Search(Instance(sub, dirty)).find()
            print(json.dumps(plan, sort_keys=True, separators=(",", ":")), file=f, flush=True)


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("enable assertions")
    main()
