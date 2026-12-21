"""Compare observed whole-group cost to the full allowance and the earlier acquisitions."""
from collections import Counter
import json

from . import group_game, group_locations as groups, mask_locations as old
from .report import lines


def effects(path):
    _, *records = lines(path)
    _, *prior = lines(old.DIRECTORY / "locations.jsonl")
    previous = {item["id"]: item for item in prior}
    summary = {}
    for m in groups.PANEL.sizes:
        maximum = [0, 0]
        earlier = m in old.SIZES
        costs, tally = Counter(), Counter()
        worst = None
        for (_, size, i), observed in zip(groups.PANEL.locations(), records, strict=True):
            if size != m:
                continue
            if observed.get("id") != f"{m}-{i}" or observed.get("status") != "ok":
                raise ValueError("failed worker or order change")
            if earlier:
                previous_row = previous.pop(observed["id"])
                charges = previous_row.pop("probes")
                expected = previous_row | {"probes": [charges[0], charges[-1]]}
                current = observed | {"probes": observed["probes"][:2]}
                if current != expected:
                    raise ValueError("legacy arm, answer or traversal changed")
            certified, interleaved, complete = map(sum, observed["probes"])
            maximum[0] = max(maximum[0], interleaved-certified)
            maximum[1] = max(maximum[1], complete-certified)
            costs.update(dict(certified=certified, interleaved=interleaved, complete=complete))
            delta = complete-interleaved
            tally["higher" if delta > 0 else "lower" if delta < 0 else "same"] += 1
            if worst is None or delta > worst["additional"]:
                worst = dict(label=i, complete=complete, interleaved=interleaved, additional=delta)
        count, _, _, _, s = groups.parameters(m)
        regret, full, limited = group_game.prediction(30, count, s, 1, True)
        _, free, _ = group_game.prediction(30, count, s, 1, False)
        if maximum != [regret, regret]:
            raise ValueError("measured regret does not match the minimax witness")
        if (full, limited) != (costs["complete"], costs["interleaved"]):
            raise ValueError("observed sums disagree with the optimum calculation")
        summary[str(m)] = dict(previously_observed=earlier, totals=costs, complete_minus_interleaved=tally,
                               worst_regression=worst, minimax_regret=regret, unrestricted_prediction=free)
    if previous:
        raise ValueError("missing previous placements")
    return summary


if __name__ == "__main__":
    print(json.dumps(effects(groups.DIRECTORY / "locations.jsonl"), sort_keys=True, indent=2))
