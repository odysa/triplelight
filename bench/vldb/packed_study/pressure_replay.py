"""Re-solve the full registered one-buffer and missing-run geometry and retain all refusals."""
import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path

from phase_replay import CASES, ROOT, load, same
from pressure_study import collect, require


FILE = ROOT / "pressure.json.gz"


def compare(record):
    forward, aligned, original, optimum, calls = record["original"]
    out = Counter(dict(cases=1, calls=calls, scratch=record["scratch"],
                       forward=forward, aligned=aligned, descriptors=original,
                       minimum_descriptors=optimum, lease=record["slot"]))
    for label, values in record["choices"].items():
        peak, desc, amount, table, temp, _ = values["plan"]
        out[label + "_jumps"] += values["jumps"]
        out[label + "_peak"] += peak
        out[label + "_temp"] += temp
        out[label + "_descriptors"] += desc
        out[label + "_calls"] += amount
        out[label + "_refused"] += not values["fits"]
        out[label + "_excess"] += max(0, peak-record["scratch"])
        out[label + "_more_descriptors"] += desc > optimum
        out[label + "_less_scratch"] += peak < forward
        out[label + "_more_scratch"] += peak > forward
        out[label + "_no_table"] += table == 0
    for (fixed, shrink, exact, count, jumps), decode in record["again"]:
        out.update(replays=1, replay_fixed=fixed, replay_shrink=shrink, replay_exact=exact,
                   replay_jumps=jumps, replay_calls=count, replay_decoder=decode,
                   replay_shrink_wins=int(shrink < fixed), replay_exact_wins=int(exact < shrink),
                   replay_empty=int(not count))
    return out


def summary(data):
    totals = defaultdict(Counter)
    for row in data["rows"]:
        kind = "ordinary" if row["case"] in CASES else "adversarial"
        for name in (kind, f"{kind}_{row['cap']}"):
            entry = totals[name]
            entry.update(compare(row))
            reference = max(row["heap"]["forward"])
            for model, prices in row["heap"].items():
                amount = max(prices)
                entry[model+"_max"] = max(entry[model+"_max"], amount)
                entry[model+"_sum_max"] += amount
                entry[model+"_better"] += amount < reference
                entry[model+"_worse"] += amount > reference
                entry[model+"_tied"] += amount == reference
                entry[model+"_peak_on_replay"] += max(prices[1:]) >= prices[0]
    return dict(totals)


def replay(data):
    actual = collect()
    require(same(actual, data), "different one-buffer schedule")
    return summary(data)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="?", default=FILE)
    print(json.dumps(replay(load(parser.parse_args().archive)), sort_keys=True, indent=2))
