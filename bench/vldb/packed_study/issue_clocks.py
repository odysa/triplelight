"""Describe the paired local clocks without treating blocked calls as independent samples."""
from collections import defaultdict
import gzip
import json
from statistics import median

from dyadic_trial import TIMED, panels
from stream_certificate import require


def paired(samples, metric, mode):
    """Equal weight per graph and price after taking each arm's median over all orders."""
    ratios = {}
    for cell, arms in samples.items():
        def center(name):
            values = arms[name][metric]
            require(len(values) == 6, "wrong timing balance")
            return median(values)
        baseline = center("preserve")
        require(baseline > 0, "zero control clock")
        ratios[cell] = center(mode)/baseline
    worst = max(ratios, key=ratios.get)
    return dict(wins=sum(x < 1 for x in ratios.values()), losses=sum(x > 1 for x in ratios.values()),
                median=median(ratios.values()), worst=worst, maximum=ratios[worst], ratios=ratios)


def clocks(folder):
    samples = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
    runs = {}
    for name, order in panels():
        if name == "controls":
            continue
        by_arm = {m: {} for m in TIMED}
        with gzip.open(folder / (name + ".jsonl.gz")) as stream:
            for row in map(json.loads, stream):
                if row["kind"] != "output" or not row["files"]:
                    continue
                key, mode = row["graph"] + "/" + row["case"], row["mode"]
                event, = [e for e in row["events"] if e.startswith("pos_vector_time ")]
                values = dict(piece.split("=") for piece in event.split()[1:])
                issue, emit = int(values["issue_ns"]), int(values["emit_ns"])
                by_arm[mode][key] = issue
                for k, v in (("issue", issue), ("emit", emit), ("wall", row["wall_ns"])):
                    samples[key][mode][k].append(v)
        entries = {}
        for mode, series in by_arm.items():
            require(len(series) == 21, "missing admitted case")
            largest = max(series, key=series.get)
            entries[mode] = dict(position=1+order.index(mode), total_ns=sum(series.values()),
                                 peak_ns=series[largest], peak=largest,
                                 first_three_ns=sum(sorted(series.values(), reverse=True)[:3]))
        runs[name] = entries
    return dict(panels=runs, pairs={mode: {m: paired(samples, m, mode)
                                           for m in ("issue", "emit", "wall")}
                                    for mode in TIMED if mode != "preserve"})
