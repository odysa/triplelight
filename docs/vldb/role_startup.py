"""Price first positive contributions and a per-direction compact register from the original files."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_guard_prices as guard, role_lineup as lineup, role_small as small
from . import role_threshold as threshold
from .role_costs import require
from .role_prices import digest


SOURCE = Path(__file__).with_suffix(".rs")
PACKET = small.PACKET.with_name("startup.json")
BASE = "20f7a0d932ced9681db64594cc4e52ff4952cca96e6cc57b252be054608f917e"
WORK = ("deliveries", "leaders", "issued", "dynamic", "finger", "linear")
COSTS = ("right", "left", "setup", "writes", "positive", "first_f", "first_r",
         "break_code", "stable_code", *WORK, *("first_"+x for x in WORK))
FIELDS = guard.FIELDS[:-2] + COSTS


def compile_profiler(output, extension=None):
    shared = guard.SHARED.read_text()
    graph = shared[shared.index("struct Graph {"):shared.index("struct Row {")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("    fn emit(mut self, demand: &Demand)")] + "}\n"
    for old, new in (("struct Cursor {", "struct Cursor {\n    saved: Saved,"),
                     ("struct Counters {", "struct Counters {\n    observer: Observer,"),
                     ("fn step(", "fn raw_step("), ("fn acquire(", "fn raw_acquire(")):
        require(cursor.count(old) == 1, "changed meter hook")
        cursor = cursor.replace(old, new)
    original = threshold.SOURCE.read_text()
    lookup = original[original.index("use std::cmp"):original.index("    fn print(")] + "}\n"
    meter = SOURCE.read_text()
    if extension is not None:
        meter = extension(meter)
    source = cursor + lookup + meter + base[base.index("fn main()"):] + graph
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=source.encode(), check=True)


def inputs():
    paths = (SOURCE, guard.SOURCE, guard.SHARED, threshold.SOURCE, threshold.PACKET,
             small.PACKET, lineup.PACKET, guard.PACKET)
    return {p.name: digest(p.read_bytes()) for p in paths}


def generate(root, extension=None):
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "startup"
        compile_profiler(binary, extension)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    return dict(inputs=inputs(), fields=FIELDS, panels=panels, extras=extras)


def decode(lines):
    result = {}
    for line in lines:
        name, policy, star, *raw = line.split()
        costs = list(map(int, raw))
        row = dict(zip(FIELDS, costs[:len(FIELDS)], strict=True))
        require(min(costs) >= 0 and name != "Stream", "invalid price")
        cuts = {}
        values = costs[len(FIELDS):]
        for i in range(0, len(values), 4):
            a, b, x, y = values[i:i+4]
            require(a+b > 0 and (a, b) not in cuts and 2*(a+b) <= x <= y, "invalid active set")
            cuts[a, b] = (8*x, 8*y)
        for view in ("Marks", "Stream") if name == "Marks" else (name,):
            key = view, policy, int(star)
            require(key not in result, "duplicate schedule")
            result[key] = row, cuts
    return result


def validate(key, row, frontier, ordinary, hosts, tape, cuts):
    mode, policy, _ = key
    price = ordinary[key[0], policy, key[2], 1]
    require(all(row[k] == price[k] for k in guard.FIELDS[:-2]), "different selected schedule")
    wide, setup = lineup.setup(hosts, mode)
    shape = "Raw" if mode == "Raw" else "Group"
    require((row["left"], row["right"]) == tuple(hosts[shape, d][0] for d in (0, 1)), "axis widths")
    require((row["setup"], row["writes"]) == (setup["comparisons"], setup["moves"]), "startup")
    require(row["deliveries"] == row["forward"] + row["reverse"] - row["ends"], "list ends")
    require(row["positive"] == int(row["mass"] > row["diagonal"]), "positive witness")
    require(row["first_f"] <= row["forward"] and row["first_r"] <= row["reverse"]
            and all(row["first_"+k] <= row[k] for k in WORK), "late contribution")
    require(bool(row["first_f"] + row["first_r"]) == bool(row["positive"]), "first event")
    require(row["first_deliveries"] <= row["first_f"] + row["first_r"], "early billing")
    require(row["first_issued"] <= row["first_leaders"] <= row["first_deliveries"], "early issues")
    require(set(k for k in range(1, len(cuts)+1)) == {a+b for a, b in frontier}, "missing cuts")
    for k, (_, _, occupied, capacity) in enumerate(cuts, 1):
        candidates = [r for (a, b), r in frontier.items() if a+b == k]
        require([occupied, capacity] == [max(v) for v in zip(*candidates)], "different cut")
    require(wide == bool(tape["wide"]) and row["leaders"] == tape["leaders"] and
            row["issued"] == tape["issued"], "different registrations")
    for arm in ("dynamic", "finger"):
        require(row[arm] == tape[arm+"_comparisons"] + tape[arm+"_probes"], "ordered lookup price")
    if wide:
        require(not any(row[k] for k in ("linear", "break_code", "stable_code")), "wide startup")
        return
    first, stable = row["break_code"], row["stable_code"]
    require(first <= row["leaders"]+1 and (not stable or 0 < first <= stable <= row["leaders"]+1),
            "invalid break-even positions")
    require(bool(stable) == (row["finger"]+row["setup"] <= row["linear"]), "missed final crossing")


def header(width, merged):
    require(width <= 128, "hash fallback")
    if not merged:
        return 16 if width <= 16 else 48
    return 16 if width <= 32 else 24 if width <= 64 else 40


def mixed(usage, cuts, sizes, capacity):
    start = usage["growth" if capacity else "occupied"]
    table = usage["capacity" if capacity else "occupied"]
    curve = (x*sizes[0] + y*sizes[1] + v[capacity] for (x, y), v in cuts.items())
    return max(start, table + max(curve, default=0))


def compare(values, label, x, y):
    values[label + ("_less" if x < y else "_more" if x > y else "_equal")] += 1


def compare_work(row):
    f, d, plain, setup = (row[k] for k in ("finger", "dynamic", "linear", "setup"))
    stats = Counter(n=1, finger=f, dynamic=d, setup=setup, linear=plain, writes=row["writes"],
                    reached=int(bool(row["positive"])), diagonal=int(bool(row["diagonal"])),
                    never=int(not row["break_code"]), temporary=int(bool(row["break_code"])
                                                                    and not row["stable_code"]),
                    stable=int(bool(row["stable_code"])),
                    recurrent=int(bool(row["stable_code"]) and row["stable_code"] > row["break_code"]))
    compare(stats, "full", f+setup, plain)
    compare(stats, "steady", f, plain)
    if row["positive"]:
        first = row["first_finger"] + setup
        compare(stats, "first", first, row["first_linear"])
        stats.update(first=first, first_linear=row["first_linear"],
                     first_events=row["first_f"]+row["first_r"])
    return stats


def compare_headers(row, frontier, usage):
    widths = (row["right"], row["left"])
    first = (header(max(widths), False),)*2
    shared = (header(max(widths), True),)*2
    separate = tuple(header(w, True) for w in widths)
    results = Counter(n=1, mixed=int(separate[0] != separate[1]))
    for field, axis in enumerate(("occupied", "capacity")):
        a, b, c = (mixed(usage, frontier, sizes, field) for sizes in (first, shared, separate))
        require(c <= b <= a, "header regression")
        compare(results, axis+"_uniform", b, a)
        compare(results, axis+"_split", c, b)
        results[axis+"_uniform_saving"] += a-b
        results[axis+"_split_saving"] += b-c
    return results


def verify(receipt):
    require(receipt["inputs"] == inputs() and tuple(receipt["fields"]) == FIELDS and
            digest(small.PACKET.read_bytes()) == BASE, "different startup observer")
    axes = json.loads(lineup.PACKET.read_bytes())
    tickets = json.loads(threshold.PACKET.read_bytes())
    original = json.loads(guard.PACKET.read_bytes())
    prices = json.loads(small.PACKET.read_bytes())
    payload = json.loads(small.trail.PACKET.read_bytes())
    small.verify(prices)
    groups = {}
    for family in ("panels", "extras"):
        require(receipt[family].keys() == prices[family].keys(), "different jobs")
        for label, lines in receipt[family].items():
            controls = guard.decode(original[family][label])
            tape = threshold.decode(tickets[family][label])
            hosts = lineup.decode(axes[family][label])
            cuts = small.decode(prices[family][label])
            costs = small.trail.decode(payload[family][label])
            rows = decode(lines)
            require(tape.keys() == rows.keys(), "missing request")
            for key, (row, frontier) in rows.items():
                validate(key, row, frontier, controls, hosts, tape[key], cuts[key])
                if tape[key]["wide"]:
                    groups.setdefault("wide", Counter()).update(n=1)
                    continue
                metrics = compare_work(row)
                header_prices = compare_headers(row, frontier, costs[key])
                cohorts = [family]
                if family == "panels" and not label.endswith("-skew"):
                    cohorts.append("without_skew")
                if header_prices["mixed"]:
                    cohorts.append("mixed")
                for cohort in cohorts:
                    groups.setdefault(cohort, Counter()).update(metrics)
                    groups.setdefault(cohort+"/"+key[1], Counter()).update(metrics)
                    groups.setdefault(cohort+"/headers", Counter()).update(header_prices)
    return groups


if __name__ == "__main__":
    if len(sys.argv) == 2:
        data = generate(Path(sys.argv[1]))
        verify(data)
    else:
        data = verify(json.loads(PACKET.read_bytes()))
    print(json.dumps(data, indent=2, sort_keys=True))
