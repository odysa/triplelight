"""Recompute adaptive multiplicity certificates without rerunning the optimizer."""
from fractions import Fraction as F
import json

from .group_adaptive import verify
from .group_random_report import DIRECTORY, panel
from .group_swap import strategy


def analyze(m, charged):
    instance = panel(m, charged)
    excess = 4*(32*m-2*sum(instance.counts))//3+1
    rule = strategy(instance, excess)
    if rule.ordered <= rule.bound:
        raise AssertionError("no strict separation")
    return dict(excess=excess, allowance=instance.s, t=rule.t, epsilon=str(rule.epsilon),
                ordered=str(rule.ordered), swap_bound=str(rule.bound))


def report():
    bases = json.loads((DIRECTORY / "trees.json").read_bytes())
    if set(bases) != {"charged", "free"}:
        raise ValueError("missing or unexpected games")
    sizes = (4, 6, 8, 10, 12, 14, 16, 18, 20, 24, 28, 32, 64, 128)
    results = {}
    for name, costs in (("charged", True), ("free", False)):
        exact = verify(costs, bases[name])
        samples = {str(m): analyze(m, costs) for m in sizes}
        if F(exact["regret"]) > F(samples["4"]["swap_bound"]):
            raise AssertionError("exact lower bound exceeds the constructive upper bound")
        results[name] = dict(exact_128_labels=exact, separators=samples)
    return results


if __name__ == "__main__":
    print(json.dumps(report(), indent=2, sort_keys=True))
