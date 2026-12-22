"""Reprice the terminal cut of each owned FIFO, retaining unserved direct claims."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_fold as fold, role_front as front, role_guard_prices as guard, role_trail as trail
from .role_costs import require
from .role_prices import digest


SOURCE = Path(__file__).with_name("role_terminal_meter.rs")
PACKET = trail.PACKET.with_name("terminal.json")
FIELDS = ("largest_axis", "ends", "records_returned", "bytes_returned", "capacity_returned",
          "present", "active", "closed", "refundable", "records", "stream", "occupied", "usable",
          "aligned", "reserved", "stored", "boxed", "with_tables", "old_with_tables",
          "stored_slots", "boxed_slots", "with_slots", "old_with_slots",
          "stored_growth", "boxed_growth")


def compile_profiler(output):
    """Use the archived independent simulator with a second observer at each existing cut."""
    text = guard.SHARED.read_text()
    graph = text[text.index("struct Graph {"):text.index("struct Row {")]
    row = text[text.index("struct Row {"):text.index("fn main()")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("    fn emit(mut self, demand: &Demand)")] + "}\n"
    meter = trail.SOURCE.read_text()
    for anchor, replacement in (
        ("const N: usize = 20;", "const N: usize = 26;"),
        ("prices[19] = 1;", "prices[19] = 1;\nself.terminal(&mut prices);"),
        ("pub(super) struct Replay {", "pub(super) struct Replay {\nbody: Body,"),
        ("cursors: Default::default(),", """cursors: Default::default(),
          body: Body {width: goals[0].rank.len().max(goals[1].rank.len()),
          peak: std::array::from_fn(|i| if i == 4 || i == 5 { peak[i-4] } else { 0 }),
          ..Default::default()},"""),
        ("self.peak[j] = self.peak[j].max(self.live[j] + extra);\n        }",
         "self.peak[j] = self.peak[j].max(self.live[j] + extra);\n        }\n"
         "self.body.observe(&self.live, &before, &after);")):
        require(meter.count(anchor) == 1, "different cut placement")
        meter = meter.replace(anchor, replacement)
    meter = "mod meter {\n" + meter + SOURCE.read_text() + row + "}\n"
    block = fold.SOURCE.read_text().replace("for price in meter.peak {", "for price in &meter.peak[..20] {")
    block = block.replace("println!();", "meter.emit_bodies(); println!();")
    source = cursor + block + base[base.index("fn main()"):] + graph + meter
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=source.encode(), check=True)


def inputs():
    return {p.name: digest(p.read_bytes()) for p in
            (SOURCE, trail.SOURCE, fold.SOURCE, guard.SHARED, guard.SOURCE, trail.PACKET, front.PACKET)}


def condense(lines, controls, prices):
    jobs = {tuple(s.split()[:3]): s.split()[:-4] for s in controls}
    old = {tuple(s.split()[:3]): s.split()[3:] for s in prices}
    result = []
    for line in lines:
        words = line.split()
        key = tuple(words[:3])
        require(words[:-len(FIELDS)] == jobs[key] + old[key], "different traversal or original prices")
        result.append(" ".join((*key, *words[-len(FIELDS):])))
    return result


def generate(root):
    before = json.loads(fold.PACKET.read_bytes())
    costs = json.loads(trail.PACKET.read_bytes())
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "terminal"
        compile_profiler(binary)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    cases = {family: {name: condense(lines, before[family][name], costs[family][name])
                      for name, lines in cases.items()}
             for family, cases in (("panels", panels), ("extras", extras))}
    return dict(inputs=inputs(), fields=FIELDS, **cases)


def decode(lines):
    out = {}
    for line in lines:
        view, policy, star, *values = line.split()
        row = dict(zip(FIELDS, map(int, values), strict=True))
        require(min(row.values()) >= 0 and view != "Stream", "invalid body price")
        for mode in ("Marks", "Stream") if view == "Marks" else (view,):
            key = mode, policy, int(star)
            require(key not in out, "duplicate release")
            out[key] = dict(row, records=row["stream"] if mode == "Stream" else row["records"])
    return out


def prices(item, old, previous, key):
    width = item["largest_axis"]
    wide = width > 128
    count = item["present"]
    require(width == previous["largest_axis"] and count == old["live"], "wrong width or live census")
    require(max(item["closed"], item["active"]) <= count <= item["closed"]+item["active"]
            and item["closed"] <= item["ends"], "inconsistent cursor counts")
    prices = Counter(item)
    prices["aligned"] += old["occupied"]
    prices["reserved"] = max(old["growth"], old["capacity"]+item["reserved"])
    prices["with_tables"] += old["occupied"]
    prices["old_with_tables"] += old["occupied"]
    for field in ("with_slots", "old_with_slots"):
        prices[field] = max(old["growth"], old["capacity"]+item[field])
    old_records, (base_bytes, base_usable, _) = trail.price(old, key[0], wide, False)
    old_slot = 424 if wide else 352 + front.header(width)
    require(prices["stored"] == old_slot*count and prices["stored"] <= prices["stored_slots"]
            and prices["boxed"] <= prices["boxed_slots"], "inconsistent map model")
    require(item["records"] <= old_records <= item["records"] + item["refundable"]
            and item["refundable"] <= item["records_returned"]
            and item["bytes_returned"] <= item["capacity_returned"], "different record prices")
    costs = (("records", old_records), ("occupied", base_bytes), ("usable", base_usable),
             ("aligned", previous["occupied"]), ("reserved", previous["capacity"]),
             ("boxed", item["stored"]), ("boxed_slots", item["stored_slots"]),
             ("boxed_growth", item["stored_growth"]), ("with_tables", prices["old_with_tables"]),
             ("with_slots", prices["old_with_slots"]))
    work = Counter(n=1, wide=int(wide), empty=int(not count), ends=item["ends"],
                   positive=int(item["ends"]>0))
    for field, control in costs:
        change = prices[field] - control
        if field in ("records", "occupied", "usable", "aligned", "reserved"):
            require(change <= 0, "core release expanded direct or discovery costs")
        if wide:
            require(not change, "changed wide fallback")
        work[field+"_before"] = control
        work[field+"_after"] = prices[field]
        work[field+"_more"] = int(change > 0)
        work[field+"_less"] = int(change < 0)
    return prices, work


def verify(report):
    require(report["inputs"] == inputs() and tuple(report["fields"]) == FIELDS,
            "changed terminal oracle")
    previous = json.loads(front.PACKET.read_bytes())
    history = json.loads(trail.PACKET.read_bytes())
    totals = {}
    for family in ("panels", "extras"):
        require(report[family].keys() == history[family].keys(), "different panels")
        for name, lines in report[family].items():
            old = trail.decode(history[family][name])
            control = front.prior.decode(previous[family][name])
            data = decode(lines)
            require(old.keys() == data.keys() == control.keys(), "different trials")
            for key, item in data.items():
                _, cost = prices(item, old[key], control[key], key)
                for label in (family, family+"/"+key[1]):
                    totals.setdefault(label, Counter()).update(cost)
    return totals


if __name__ == "__main__":
    if len(sys.argv) == 2:
        snapshot = generate(Path(sys.argv[1]))
        verify(snapshot)
        print(json.dumps(snapshot, sort_keys=True, indent=2))
    else:
        print(json.dumps(verify(json.loads(PACKET.read_bytes())), sort_keys=True, indent=2))
