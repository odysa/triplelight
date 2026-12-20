"""Compare cut-and-branch order optimization to exhaustive literal order enumeration."""
from itertools import product
import json

from ..oracle.graph import Graph
from ..prefixes.refine import Budget
from .ground import GroundCut
from .model import run
from .sink_checks import orders, wheel


def solve(graph, rows, plus, inverse, width, *, budget=Budget(), **options):
    rows = list(dict.fromkeys(rows))
    observed = run(graph, rows, plus, inverse, meeting=True, advance=False)
    free = {p for p in rows if graph.free(*p, plus) is not None}
    cut = GroundCut(graph, observed.answers, inverse, width, free, observed.lengths, budget)
    return cut.solve(**options)


def check(graph, rows, plus, inverse, width):
    expected = min(plan.cost for _, plan in orders(graph, rows, plus, inverse, width))
    result = solve(graph, rows, plus, inverse, width)
    if not result["exact"] or result["lower"] != expected or result["upper"] != expected:
        raise ArithmeticError("wrong arbitrary-order optimum")
    if result["branches"] > 1:
        root = solve(graph, rows, plus, inverse, width, max_branches=1)
        if root["stopped"] != "branches" or not root["lower"] <= expected <= root["upper"]:
            raise ArithmeticError("invalid budget-limited lower bound")
    return result


def exhaustive(n, rows, fixed, arcs):
    instances = passes = branches = branched = 0
    for mask in range(1 << len(arcs)):
        graph = Graph(range(n), fixed + [e for i, e in enumerate(arcs) if mask >> i & 1])
        for inv, plus, width in product((False, True), (False, True), (1, 4)):
            result = check(graph, rows, plus, inv, width)
            instances += 1
            passes += len(result["history"])
            branches += result["branches"]
            branched += result["branches"] > 1
    return dict(instances=instances, passes=passes, branches=branches, branched=branched)


def audit():
    tiny = exhaustive(3, [(1, 2), (0, 0), (1, 0), (0, 2)], [], list(product(range(3), repeat=2)))
    joint = exhaustive(4, [(0, 2), (1, 3)], [(0, 1), (1, 0), (2, 3), (3, 2)],
                       [(i, i) for i in range(4)] + list(product((0, 1), (2, 3))))
    wheels = []
    for k in (2, 4, 8, 16):
        graph, rows = wheel(k, k*k, k-1)
        bound = solve(graph, rows, True, False, 1, budget=Budget(passes=512))
        root = [x for x in bound["history"] if x["branch"] == 1][-1]
        if not bound["exact"] or bound["lower"] != k*k+k-1 or root["cost"] != k:
            raise ArithmeticError("missed circular witness in hidden-exit case")
        wheels.append(dict(k=k, relaxed=root["cost"], cost=bound["lower"], branches=bound["branches"],
                           passes=len(bound["history"]), extra_events=bound["extra_events"]))
    return dict(exhaustive=tiny, coupled_cycles=joint, wheels=wheels)


if __name__ == "__main__":
    print(json.dumps(audit(), indent=2, sort_keys=True))
