"""Summaries of the registered contrasts. Duration ratios below one favor the numerator."""
import csv
from fractions import Fraction
from io import StringIO
from math import prod, isclose


def table(rows):
    stream = StringIO()
    out = csv.DictWriter(stream, fieldnames=rows[0].keys(), delimiter="\t", lineterminator="\n")
    out.writeheader()
    for row in rows:
        out.writerow({k: format(v, ".8f") if type(v) is float else v for k, v in row.items()})
    return stream.getvalue().encode("ascii")


def mirror(ratios):
    """Independent geometric means via exact products, with one final root."""
    if len(ratios) != 6:
        raise ValueError("incomplete block sequence")
    means = {}
    omitted = []
    for a, b in ((0, 4), (1, 3), (2, 5)):
        means[f"mirror_{a}_{b}"] = float(ratios[a] * ratios[b]) ** 0.5
        rest = [x for i, x in enumerate(ratios) if i not in (a, b)]
        omitted.append(float(prod(rest)) ** 0.25)
    return dict(ratio=float(prod(ratios)) ** (1 / 6), **means, omit_min=min(omitted),
                omit_max=max(omitted), slower_blocks=sum(x > 1 for x in ratios))


def api_pair(record):
    values = record["aggregate"]
    blocks = record["blocks"]
    ratios = [Fraction(sum(b["b_ns"]), sum(b["a_ns"])) for b in blocks]
    calls = [Fraction(y, x) for b in blocks for x, y in zip(b["a_ns"], b["b_ns"], strict=True)]
    if sum(c > 1 for c in calls) != values["slower_calls"] or len(calls) != 24:
        raise ValueError("invalid call comparison")

    def split(key, value):
        rows = [b for b in blocks if b[key] == value]
        return sum(sum(b["b_ns"]) for b in rows) / sum(sum(b["a_ns"]) for b in rows)

    ref, cand = values["reference"], values["candidate"]
    return dict(layout=record["layout"], mode=record["mode"], pass_name=record["cache"],
                pair=record["candidate"] + "/" + record["reference"], **mirror(ratios),
                pooled=cand["total_ns"] / ref["total_ns"], slower_calls=values["slower_calls"],
                tied_calls=values["tied_calls"], worst_call=float(max(calls)),
                max_ratio=cand["p99_ns"] / ref["p99_ns"],
                numerator_first=split("candidate_first", True),
                denominator_first=split("candidate_first", False),
                adjacent=split("adjacent", True), separated=split("adjacent", False))


def placement(record):
    def fraction(key, block):
        v = record["placements"][key]
        return Fraction(v["fence_ns"][block], v["off_ns"][block])

    result = {}
    for key in ("alternate", "partial", "cluster"):
        result[key] = mirror([fraction(key, i) for i in range(6)])["ratio"]
    ratios = [fraction("cluster", i) / fraction("partial", i) for i in range(6)]
    check = mirror(ratios)
    registered = record["cluster_over_partial"]
    if not isclose(check["ratio"], registered["geometric_ratio"], rel_tol=1e-12):
        raise ValueError("placement ratio drift")
    if not all(isclose(check[k], registered["by_mirror"][i], rel_tol=1e-12)
               for i, k in enumerate(("mirror_0_4", "mirror_1_3", "mirror_2_5"))):
        raise ValueError("mirror ratio drift")
    return dict(degree=record["degree"], mode=record["mode"], clock=record["clock"],
                pass_name=record["cache"], **result, **check)


def arms(records, fields):
    unique = {}
    for row in records:
        for side in ("reference", "candidate"):
            key = (row["layout"], row["mode"], row[side], row.get("cache", "whole"))
            values = row["aggregate"][side]
            item = dict(zip(("layout", "mode", "arm", "pass_name"), key))
            item.update({f: values[f] for f in fields})
            if unique.setdefault(key, item) != item:
                raise ValueError("same arm disagrees across contrasts")
    return [unique[key] for key in sorted(unique)]


def render(analysis):
    latency = analysis["latency"]
    calls = arms(latency, ["n", "total_ns", "p50_ns", "p95_ns", "p99_ns", "active_qps",
                           "wire_wall_ns", "result_bytes"])
    workers = arms(analysis["lifetime"], ["n", "session_ns", "whole_session_qps", "startup_ns",
                                         "cpu_us", "median_peak_bytes", "max_peak_bytes", "majflt"])
    pairs = [api_pair(row) for row in latency]
    cross = [placement(row) for row in analysis["crossover"]["contrasts"]]
    if list(map(len, (calls, workers, pairs, cross))) != [72, 36, 72, 20]:
        raise ValueError("missing comparison")
    return {"calls.tsv": table(calls), "workers.tsv": table(workers),
            "pairs.tsv": table(pairs), "placement.tsv": table(cross)}
