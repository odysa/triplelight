"""Price four selected-product ablations from ordinary rows and the frozen guard model."""

from collections import Counter
from itertools import product
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_guard_prices as guard
from .role_costs import require
from .role_prices import digest

GUARD = "77aec3c33a7c16a4355c7d058d3fec0a7c22f053b9d2aa0a0a2e8b42e7863c37"
SOURCE = Path(__file__).with_suffix(".rs")
METER = SOURCE.with_name("role_fold_meter.rs")
PACKET = guard.PACKET.with_name("fold.json")
ARMS = ("selected", "narrow", "fold", "combined")
SKIPS = ("checks", "rows", "slots", "identities", "skipped_cells", "hits", "capacity",
         "credited", "amount")
FIELDS = (*guard.FIELDS, "rejected", *SKIPS, *("narrow_"+k for k in SKIPS),
          "peak", "stream", "narrow_peak", "narrow_stream")


def compile_profiler(output):
    """Extend the immutable selected control with a counterfactual suffix observer."""
    text = guard.SHARED.read_text()
    graph = text[text.index("struct Graph {"):text.index("struct Row {")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("    fn emit(mut self, demand: &Demand)")] + "}\n"
    row = text[text.index("struct Row {"):text.index("fn main()")]
    meter = "mod meter {\n" + METER.read_text() + row + "}\n"
    source = cursor + SOURCE.read_text() + base[base.index("fn main()"):] + graph + meter
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=source.encode(), check=True)


def inputs():
    return {p.name: digest(p.read_bytes()) for p in (SOURCE, METER, guard.SOURCE, guard.SHARED)}


def generate(root):
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "fold"
        compile_profiler(binary)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    return dict(guard=GUARD, inputs=inputs(), fields=FIELDS, panels=panels, extras=extras)


def decode(lines):
    result = {}
    for line in lines:
        mode, policy, star, *values = line.split()
        require(mode in set(guard.ORDER)-{"Stream"}, "unknown projection")
        fields = dict(zip(FIELDS, map(int, values), strict=True))
        for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
            key = view, policy, int(star)
            require(key not in result and min(fields.values()) >= 0, "extra or negative price")
            result[key] = fields
    require(result.keys() == set(product(guard.ORDER, guard.POLICIES, (0, 1))), "missing price")
    return result


def predict(mode, row, arm):
    """Expand one compact forecast. counts and fold map to native output."""
    require(arm in ARMS, "unknown ablation")
    narrow = arm in ("narrow", "combined")
    fold = arm in ("fold", "combined")
    prefix = "narrow_" if narrow else ""
    counts = {k: row[k] for k in guard.FIELDS}
    counts["peak_records"] = row[prefix+("stream" if mode == "Stream" else "peak")]
    removed = {k: row[prefix+k] if fold else 0 for k in SKIPS}
    skipped = removed["slots"] - removed["identities"]
    counts["pairs"] -= skipped
    counts["reuse"] -= skipped
    counts["cells"] -= removed["skipped_cells"]
    prices = {k: removed[k] for k in ("checks", "rows", "slots", "hits", "capacity", "credited")}
    prices["tested"] = (guard.events(row)-row["ends"]) if narrow else 0
    prices["rejected"] = row["rejected"] if narrow else 0
    return counts, prices, removed


def validate(policy, controls):
    a, b, c, d = (controls[k] for k in ARMS)
    for counts, stats, removed in controls.values():
        require(0 <= counts["cells"] <= counts["pairs"] and
                0 <= counts["reuse"] <= counts["pairs"], "unpaid controls")
        require(removed["credited"] <= removed["skipped_cells"] <= removed["slots"]-removed["identities"]
                and removed["amount"] <= counts["mass"]-counts["diagonal"]
                and bool(removed["credited"]) == bool(removed["amount"]), "bad suffix payment")
        require(stats["rows"] <= stats["checks"] and stats["hits"] <= stats["capacity"] and
                stats["capacity"]+2*stats["rows"] <= stats["slots"] and
                stats["rejected"] <= stats["tested"], "bad charge")
        require(policy != "Reverse" or (not any(removed.values())), "reverse fold")
    require(a[0] == b[0] | {"peak_records": a[0]["peak_records"]}, "different traversal")
    require(a[0]["peak_records"] == c[0]["peak_records"] >= b[0]["peak_records"]
            == d[0]["peak_records"], "bad peak")
    require(c[1]["checks"] == d[1]["checks"] and
            c[1]["rows"] <= d[1]["rows"] and c[1]["slots"] <= d[1]["slots"], "lost fold")


def variants(lines):
    for key, row in decode(lines).items():
        arms = {arm: predict(key[0], row, arm) for arm in ARMS}
        validate(key[1], arms)
        yield key, arms


def verify(receipt):
    require(receipt["guard"] == GUARD == digest(guard.PACKET.read_bytes()) and
            receipt["inputs"] == inputs() and tuple(receipt["fields"]) == FIELDS,
            "forecast changed")
    reference = json.loads(guard.PACKET.read_bytes())
    guard.verify(reference)
    result = {}
    for family in ("panels", "extras"):
        require(receipt[family].keys() == reference[family].keys(), "different cases")
        for name, lines in receipt[family].items():
            control = dict(guard.variants(reference[family][name]))
            for key, arms in variants(lines):
                selected = arms["selected"][0]
                require(all(selected[k] == v for k, v in control[key][2].items()),
                        (name, key, "selected baseline changed"))
                for arm, (counts, prices, removed) in arms.items():
                    table = result.setdefault(family, {}).setdefault(arm, Counter())
                    table.update(n=1, events=guard.events(counts), pairs=counts["pairs"],
                                 reuse=counts["reuse"], cells=counts["cells"],
                                 identities=removed["identities"], folded=int(prices["rows"] > 0),
                                 lower=int(counts["peak_records"] < selected["peak_records"]),
                                 **prices)
    return result


if __name__ == "__main__":
    if len(sys.argv) == 2:
        report = generate(Path(sys.argv[1]))
        verify(json.loads(json.dumps(report)))
    else:
        report = verify(json.loads(PACKET.read_bytes()))
    print(json.dumps(report, indent=2, sort_keys=True))
