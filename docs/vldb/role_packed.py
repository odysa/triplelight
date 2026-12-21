"""Joint prices for deterministic literal order and its membership set."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_overlap as scans
from .role_costs import require
from .role_prices import digest

PACKET = scans.PACKET.with_name("packed-literals.json")
OVERLAP = "9468164ec23b9405d7f8e52a0a12b27c323a8a41f19b8518bc59146740b53299"
METER = Path(__file__).with_suffix(".rs")
COMMON = ("domain", "terms", "inserts", "max_cursor", "baseline", "ordinary", "default_growth")
COLUMNS = ("occupied", "steady", "staged", "hash_first", "hold_old", "grows", "moved",
           "copied_bytes", "lifts", "converted")
SCENARIOS = ("native", "last", "upper", "wide")


def profiler():
    """Share the preregistered traversal and only observe its storage operations."""
    guard = scans.guard
    source = scans.SOURCE.read_text()
    hooks = (
        ("struct Budget {", "struct Budget { storage:Monitor,"),
        ("struct Record {", "struct Record { literals:Slot,"),
        ("if self.c.labels.insert(x) {", "if !self.c.labels.contains(&x) {"
         "assert!(self.c.labels.insert(x));"),
        ("let mut budget = Budget::default();",
         "let mut budget=Budget{storage:Monitor::new(self.g),..Budget::default()};"),
        ("self.order.push(x);", "self.order.push(x);"
         "q.storage.append(&mut self.literals,x,self.c.labels.capacity(),self.order.capacity());"),
        ("budget.roots -= 1;",
         "budget.roots-=1;budget.storage.replace(record.literals,Slot::default());"),
        ("println!(", "print!("),
        ("q.headers, q.journals\n        );",
         "q.headers,q.journals);q.storage.report();"),
    )
    for before, after in hooks:
        require(source.count(before) == 1, "changed overlap source")
        source = source.replace(before, after)
    text = guard.SHARED.read_text()
    graph = text[text.index("struct Graph {"):text.index("struct Row {")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("impl Run<'_> {")]
    return cursor + source + METER.read_text() + base[base.index("fn main()"):] + graph


def inputs():
    return dict(program=digest(profiler().encode()), overlap=OVERLAP,
                common=list(COMMON), columns=list(COLUMNS), scenarios=list(SCENARIOS))


def compact(lines, expected):
    result = []
    for line, frozen in zip(lines, expected, strict=True):
        run, output = line.rsplit("|", 1)
        require(run == frozen, "different event counts or witness ranks")
        mode, star, *_ = run.split()
        result.append([mode, int(star), *json.loads(output)])
    return result


def generate(root):
    control = json.loads(scans.PACKET.read_bytes())
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "monitor"
        subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                        "-o", binary, "-"], input=profiler().encode(), check=True)
        panels = scans.guard.ordinary(binary, root)
        _, extras = scans.guard.tests(binary)
    data = inputs()
    for family, source in (("panels", panels), ("extras", extras)):
        data[family] = {k: compact(lines, control[family][k]) for k, lines in source.items()}
    return data


def decode(lines):
    rows = {}
    for mode, star, totals, profiles in lines:
        common = dict(zip(COMMON, totals, strict=True))
        choices = {k: dict(zip(COLUMNS, values, strict=True))
                   for k, values in zip(SCENARIOS, profiles, strict=True)}
        for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
            require((view, star) not in rows, "repeated trial")
            rows[view, star] = common, choices
    return rows


def capacity(n):
    """Only for the checked append-only distinct-insertion curve."""
    require(n >= 0, "negative cardinality")
    if n <= 3:
        return 3 if n else 0
    return 7 << ((n-1)//7).bit_length()


def movement(n, lift=None):
    """Old keys copied across vector growth and at most one width change."""
    result = max(0, capacity(n)-4)
    if lift is None:
        return result
    require(1 <= lift <= n, "impossible lift")
    return result + ((lift-1) if capacity(lift-1) == capacity(lift) else 0)


def check(common, choices, order):
    native, *_, wide = (choices[k] for k in SCENARIOS)
    require(all(type(x) is int and x >= 0 for x in common.values()) and
            common["domain"] & 0x0fff_ffff_f000_0000 == 0 and
            common["max_cursor"] <= order["occupied"] <= common["inserts"] and
            common["max_cursor"] <= common["terms"] and
            common["baseline"] == native["steady"] and 2*native["steady"] == wide["steady"] and
            common["ordinary"] <= 8*order["steady"]+common["baseline"] and
            common["default_growth"] <= 8*order["transient"]+common["baseline"] and
            common["baseline"] <= common["ordinary"] <= common["default_growth"] and
            11*common["baseline"] <= 7*common["ordinary"] and
            3*common["ordinary"] <= 7*common["baseline"] and
            native["occupied"] == order["occupied"]*8 and
            native["moved"] == wide["moved"] <= 2*common["inserts"] and
            native["grows"] == wide["grows"] <= common["inserts"] and
            native["copied_bytes"] == 4*native["moved"] and
            wide["copied_bytes"] == 8*wide["moved"] and
            native["lifts"] == 0 and wide["converted"] == 0,
            "inconsistent reference price")
    for p in choices.values():
        require(all(type(x) is int and x >= 0 for x in p.values()) and
                native["occupied"] <= p["occupied"] <= wide["occupied"] and
                native["steady"] <= p["steady"] <= wide["steady"] and
                p["occupied"] <= p["steady"] == p["staged"] <= p["hash_first"]
                <= p["hold_old"] <= 2*p["steady"] and
                p["converted"] <= p["moved"] <= 3*common["inserts"] and
                p["lifts"] <= p["grows"] <= common["inserts"] and
                4*p["moved"] <= p["copied_bytes"] <= 8*p["moved"],
                "invalid packing price")


def verify(data):
    require(digest(scans.PACKET.read_bytes()) == OVERLAP and
            all(data[k] == v for k, v in inputs().items()), "different packed observer")
    control = json.loads(scans.PACKET.read_bytes())
    scans.verify(control)
    summary = {}
    for family in ("panels", "extras"):
        require(control[family].keys() == data[family].keys(), "different panels")
        total = summary[family] = {k: Counter() for k in SCENARIOS}
        reference = total["reference"] = Counter()
        for name, lines in data[family].items():
            expected = scans.decode(control[family][name])
            for frozen in control[family][name]:
                for _, _, n, _, slots, *_ in json.loads(frozen.split("|")[1]):
                    require(capacity(n) == slots, "scan followed a different hash curve")
            prices = decode(lines)
            require(prices.keys() == expected.keys(), "changed trials")
            for key, (common, choices) in prices.items():
                check(common, choices, expected[key])
                reference.update(n=1, inserts=common["inserts"],
                                 ordinary_exceeds=int(common["ordinary"] > 2*common["baseline"]))
                for k in ("max_cursor", "baseline", "ordinary", "default_growth"):
                    reference[k] = max(reference[k], common[k])
                for case, row in choices.items():
                    count = total[case]
                    count.update(lifted=int(row["lifts"] > 0),
                                 excess=int(row["hash_first"] > row["steady"]))
                    for k, value in row.items():
                        count[k] = max(count[k], value) if k in COLUMNS[:5] else count[k]+value
    return summary


if __name__ == "__main__":
    if len(sys.argv) == 2:
        packet = generate(Path(sys.argv[1]))
        verify(packet)
        print(json.dumps(packet, sort_keys=True, separators=(",", ":")))
    else:
        print(json.dumps(verify(json.loads(PACKET.read_bytes())), indent=2, sort_keys=True))
