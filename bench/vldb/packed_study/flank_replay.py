"""Recompute every capacity, adverse outcome and work count on anonymous local frames."""
import argparse
from collections import Counter
import json
from pathlib import Path

from flank_native import SEQUENCES, native, table
from flank_study import FILE, PIN, PROTOCOL, evaluate, read
from phase_replay import CASES, same
from pressure import require


def charge(p, cap):
    original, candidate = p["separate"], p["arena"]
    calls, desc, q, work = original
    local, arena_work = candidate[2:]
    temporary = q - table(desc)
    values = Counter(calls=calls, descriptors=desc, separate=q, arena=local,
                     payload=temporary, table=table(desc), heap_delta=local-temporary,
                     heap_higher=int(local > temporary), refused=int(q > cap),
                     rescued=int(local <= cap < q), arena_refused=int(local > cap),
                     excess=max(0, q-cap), arena_excess=max(0, local-cap),
                     smaller=int(local < q), direct=int(not work[0]),
                     probe_losses=int(work[2] > p["before"][2]))
    values[f"desc_{desc}"] += 1
    for name, counters in (("old", p["before"]), ("new", work), ("shared", arena_work)):
        for item, value in zip(("trials", "jumps", "probes"), counters, strict=True):
            values[f"{name}_{item}"] = value
    return values


def reprice(data, cap):
    base, plus = data["matched"], data["extra"]
    values = charge(base, cap)
    values.update({"extra_" + key: n for key, n in charge(plus, cap).items()})
    s, t = base["separate"], plus["separate"]
    a, b = base["arena"], plus["arena"]
    values.update(count=1, granted=cap, spend=t[0] - s[0], extra_helps=int(t[2] < s[2]),
                  extra_hurts=int(t[2] > s[2]), arena_extra_helps=int(b[2] < a[2]),
                  arena_extra_hurts=int(b[2] > a[2]), extra_rescue=int(t[2] <= cap < s[2]))
    return values


def again(item):
    calls, shrink, exact, work, simple = item
    return Counter(hits=int(calls == 0), replays=1, replay_calls=calls, shrink=shrink,
                   exact=exact, improved=int(exact < shrink), shrink_probes=simple[2],
                   exact_probes=work[2], replay_direct=int(not work[0]))


def synthetic(rows):
    controls = {}
    for row in rows:
        bucket = "ordinary" if row["case"] in CASES else "adverse"
        totals = controls.setdefault(bucket, Counter())
        totals.update(reprice(row, row["grant"]))
        for step in row["replay"]:
            totals.update(again(step))
        for tag, peak in row["peak"].items():
            totals[tag + "_max"] = max(totals[tag + "_max"], peak)
            totals[tag + "_sum_max"] += peak
        before, after = row["peak"]["both"], row["peak"]["arena"]
        totals.update(opening_growth=row["new"] - row["old"],
                      opening_increased=int(row["new"] > row["old"]),
                      sequence_higher=int(after > before), sequence_lower=int(after < before))
    return controls


def weighted(basis, answers, occurrences):
    rows = []
    for item, window in zip(answers, basis["windows"], strict=True):
        costs = reprice(item, window[-2])
        costs.update(again(item["replay"]))
        costs.update(fixed=item["fixed"])
        rows.append(costs)
    unique, weighted = {}, {}
    for (x, y), n in zip(basis["rows"], occurrences, strict=True):
        for label, idx in (("full", x), ("core", y)):
            cost = rows[idx].copy()
            if label == "core":
                for measure in ("separate", "arena", "exact"):
                    cost[f"{measure}_higher"] = int(rows[y][measure] > rows[x][measure])
                    cost[f"{measure}_lower"] = int(rows[y][measure] < rows[x][measure])
            unique.setdefault(label, Counter()).update(cost)
            weighted.setdefault(label, Counter()).update({k: n * v for k, v in cost.items()})
    return dict(unique=unique, occurrences=weighted)


def replay(data):
    require(set(data) == {"alignment", "protocol", "worker", "basis", "fixture", "answers"}
            and (data["protocol"], data["alignment"], data["worker"]) == (PROTOCOL, PIN, SEQUENCES),
            "unknown origins")
    require(same(data["fixture"], native()), "synthetic control mismatch")
    results, multiplicity = evaluate(data["basis"])
    require(same(results, data["answers"]), "different capacity, planning or admission result")
    stats = weighted(data["basis"], results, multiplicity)
    lengths = data["basis"]["lengths"]
    return dict(axes=len(lengths), widths=sum(map(len, lengths)), windows=len(results),
                minimum_frame=min(map(min, lengths)), native=synthetic(data["fixture"]), **stats)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", nargs="?", type=Path, default=FILE)
    print(json.dumps(replay(read(parser.parse_args().archive)), sort_keys=True, indent=2))
