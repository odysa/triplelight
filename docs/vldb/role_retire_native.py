"""Verify record forecasts for root retirement and reverse preflight on the GR panels."""

from collections import Counter
import gzip
from itertools import product
import json
from pathlib import Path
import sys

from .role_costs import require
from .role_isolated import DIRECTIONS
from .role_native import check, predict
from .role_native_v2 import STEPS, VARIANTS, YAGO
from .role_prices import DEFAULT, archive, cases, digest, packet, profiles, verify
from .role_retirement import PAIRED, peaks


ORDER = ("Marks", "Stream", "Cells", "Coalesced", "Group", "Raw")
PLAIN = DEFAULT.with_name("isolate-plain.json")
MARKED = DEFAULT.with_name("isolate.json")
COUPLED = DEFAULT.with_name("row-prices.json.gz")


class Forecast:
    def __init__(self):
        self.plain = json.loads(PLAIN.read_bytes())
        self.marked = json.loads(MARKED.read_bytes())
        self.coupled = json.loads(gzip.decompress(COUPLED.read_bytes()))

    def one(self, graph, arm, order, mode):
        source = self.marked if mode in {"Marks", "Stream"} else self.plain
        return source[graph][arm][order][mode]

    def paired(self, graph, arm, order, mode):
        return self.coupled[graph][arm]["rows"][mode][order]

    def check(self, graph, arm, grid, stats):
        for mode in ORDER:
            certs = grid["Marks" if mode == "Stream" else mode]
            for axis, order in enumerate(DIRECTIONS):
                vector = self.one(graph, arm, order, mode)
                require(len(vector) == len({key[axis] for key in certs["direct"]}),
                        "wrong root count")
                require(all(type(n) is int and n > 0 for n in vector), "bad peak")
                stats["isolated_peaks"] += len(vector)
                stats["one_way"] += 1
            for order in PAIRED:
                matrix = certs["literal" if order == "Meeting" else "direct"]
                records = self.paired(graph, arm, order, mode)
                steps = []
                prediction = predict(order, matrix, steps)
                n, width = prediction["starts"][0], 1 + max(t for _, t in matrix)
                require(len(records) == n, "missing row forecast")
                for i, row in enumerate(records):
                    require(row[0] == any(steps[i*3*width+1:(i+1)*3*width:3]),
                            "wrong idle indicator")
                pred = peaks(records)
                require(all(row[2] >= 3 for row in records), "missing sampled incidence")
                require(pred["both"] == pred["retire"], "lost sampled peak")
                stats["rows"] += n
                stats.update(paired=1, strict_retire=int(pred["retire"] < pred["held"]),
                             strict_defer=int(pred["defer"] < pred["held"]),
                             strict_both_vs_retire=int(pred["both"] < pred["retire"]),
                             saved_starts=pred["unopened"])


def inputs():
    for yago, joint in product((False, True), repeat=2):
        bundle = json.loads(gzip.decompress(archive(yago, joint).read_bytes()))
        verify(bundle, yago=yago, joint=joint)
        for graph in cases(yago):
            ref, checksum = packet(graph, yago)
            grid = dict(profiles(bundle["graphs"][graph]["events"], ref))
            arm = "joint" if joint else "role"
            label = "skew" if graph == "10m-adaptive" else graph.removeprefix("pilot-")
            yield graph, arm, f"{arm}-{label}", ref, checksum, grid


def one_session(folder, order, plans, graph, arm, ref, checksum, grid):
    orders = DIRECTIONS if order == "one" else PAIRED
    schedule = tuple(product(orders, ORDER))
    expected = {}
    forecasts = {}
    retired = order != "defer"
    deferred = order in {"defer", "both"}
    for policy, mode in schedule:
        physical = "Marks" if mode == "Stream" else mode
        cells = grid[physical]["literal" if policy == "Meeting" else "direct"]
        answer = predict(policy, cells)
        if order == "one":
            prediction = max(plans.one(graph, arm, policy, mode))
        else:
            predicted = peaks(plans.paired(graph, arm, policy, mode))
            prediction = predicted[order]
            if deferred:
                answer["starts"][0] -= predicted["unopened"]
        expected[policy, physical] = answer
        forecasts[policy, mode] = prediction
    data = {}
    report = check(folder, arm, ref, checksum, expected, schedule=schedule,
                   positions=True, detail=data)
    require(report["completed"] == len(schedule), "incomplete retirement panel")
    for key, row in data.items():
        require(row["retire"] is retired and row["defer"] is deferred, "wrong policy flags")
        require(row["search"]["peak_records"] == forecasts[key],
                f"{folder.name}: incorrect peak for {key}")
    summary = [forecasts[key] for key in schedule]
    report["peaks"] = summary
    return report


def original(root, plans, graph, arm, label, ref, checksum, grid):
    """Compare predictions of the old peaks with every applicable G6 schedule."""
    yago = graph in cases(True)
    if yago:
        group = "yago-joint" if arm == "joint" else "yago"
        folders = [(group + "/" + graph + "-" + suffix, suffix == "resume")
                   for suffix in ("seek", "resume")]
    else:
        folders = [("steps/" + label, True)]
    jobs = tuple(product(YAGO if yago else STEPS, VARIANTS))
    expected = {}
    for policy, mode in jobs:
        physical = "Marks" if mode == "Stream" else mode
        cells = grid[physical]["literal" if policy == "Meeting" else "direct"]
        expected[policy, physical] = predict(policy, cells)
    panel = {}
    for name, positions in folders:
        detail = {}
        report = check(root / name, arm, ref, checksum, expected, schedule=jobs,
                       positions=positions, detail=detail)
        prices = {}
        for (policy, mode), row in detail.items():
            peak = row["search"]["peak_records"]
            if policy in PAIRED:
                held = peaks(plans.paired(graph, arm, policy, mode))["held"]
                require("failure" not in row and peak == held, "wrong held peak")
            elif "failure" not in row:
                require(peak >= max(plans.one(graph, arm, policy, mode)), "bad lower bound")
            else:
                continue
            prices[policy, mode] = peak
        panel[name] = (report, prices)
    return panel


def audit(root=None, control=None):
    forecast = Forecast()
    stats = Counter()
    runs = {}
    baselines = {}
    for graph, arm, label, ref, checksum, grid in inputs():
        forecast.check(graph, arm, grid, stats)
        if control is not None:
            controls = original(control, forecast, graph, arm, label, ref, checksum, grid)
            for name, (report, prices) in controls.items():
                stats["held_agreements"] += sum(policy in PAIRED for policy, _ in prices)
                stats["held_refusals"] += len(report["budget_slots"])
                for (policy, mode), price in prices.items():
                    if policy in DIRECTIONS:
                        lower = max(forecast.one(graph, arm, policy, mode))
                        stats["one_way_controls"] += 1
                        stats["strict_one_way"] += int(price > lower)
                baselines[name] = dict(completed=len(prices), budget_slots=report["budget_slots"],
                                       peaks=list(prices.values()))
        if root is not None:
            for order in ("one", "retire", "defer", "both"):
                folder = root / order / label
                run = one_session(folder, order, forecast, graph, arm, ref, checksum, grid)
                if control is not None:
                    for previous, _ in controls.values():
                        require(previous["pins"]["image"] == run["pins"]["image"],
                                "different data image")
                runs[f"{order}/{label}"] = run
    hashes = {p.name: digest(p.read_bytes()) for p in (MARKED, PLAIN, COUPLED)}
    return dict(forecasts=hashes, summary=stats, campaigns=runs, controls=baselines)


if __name__ == "__main__":
    print(json.dumps(audit(*map(Path, sys.argv[1:])), indent=2, sort_keys=True))
