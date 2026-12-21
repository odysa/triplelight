"""Meter sorted threshold queries on exact guarded cursor events."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_guard_prices as guard, role_leaders as leaders, role_overlap as overlap
from .role_costs import require
from .role_prices import digest


PACKET = guard.PACKET.with_name("threshold.json")
SOURCE = Path(__file__).with_suffix(".rs")
PENDING = SOURCE.with_name("role_pending.rs")
BASE = "42491060486ee8f4fd5d5168c87f5e7ff598649ff9c0e6d1ad80a749280549cb"
TRAFFIC = ("empty", "exterior", "boundary", "gap", "interior", "comparisons", "probes", "exact")
ARMS = ("fixed", "dynamic", "finger")
COMMON = (*leaders.CHECK, "wide", "target_limit", "source_limit", "leaders", "accepted", "issued",
          "aliases", "allowance", "gallops", "leaps", "gallop_limit", "pushes",
          "target_slots", "source_slots", "raised", "crossed", "closed", "open", "failed",
          "direct_checks")
FIELDS = (*COMMON, *(a+"_"+k for a in ARMS for k in TRAFFIC))


def compile_profiler(output):
    """Wrap delivery of the registered cursor without substituting any decision."""
    shared = guard.SHARED.read_text()
    graph = shared[shared.index("struct Graph {"):shared.index("struct Row {")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("    fn emit(mut self, demand: &Demand)")] + "}\n"
    for tag, edit in (("struct Cursor {", "struct Cursor {\n    position: Position,"),
                      ("struct Counters {", "struct Counters {\n    survey: Survey,"),
                      ("fn step(", "fn raw_step(")):
        require(cursor.count(tag) == 1, "different guard instrumentation point")
        cursor = cursor.replace(tag, edit)
    source = cursor + SOURCE.read_text() + PENDING.read_text() + base[base.index("fn main()"):] + graph
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=source.encode(), check=True)


def inputs():
    return {p.name: digest(p.read_bytes()) for p in (SOURCE, PENDING, guard.SOURCE, guard.SHARED)}


def generate(root):
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "threshold"
        compile_profiler(binary)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    return dict(inputs=inputs(), leaders=BASE, fields=FIELDS, panels=panels, extras=extras)


def decode(lines):
    result = {}
    for line in lines:
        mode, policy, star, *values = line.split()
        row = dict(zip(FIELDS, map(int, values), strict=True))
        require(mode != "Stream" and min(row.values()) >= 0, "invalid line")
        for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
            key = view, policy, int(star)
            require(key not in result, "duplicate job")
            result[key] = row
    return result


def traffic(row, arm):
    return {k: row[arm+"_"+k] for k in TRAFFIC}


def validate(row, earlier):
    require(all(row[k] == earlier[k] for k in (*leaders.CHECK, "wide")), "different tape")
    if row["wide"]:
        require(not any(row[k] for k in FIELDS[len(leaders.CHECK)+3:] if k != "pushes"),
                "changed fallback")
        return
    width = max(row["target_limit"], row["source_limit"])
    require(width <= 128 and row["leaders"] == earlier["outside"] + earlier["inside"]
            and row["accepted"] == earlier["inside"] and row["issued"] <= row["accepted"]
            and row["aliases"] == earlier["inside_alias"] + earlier["outside_alias"],
            "rank admission")
    calls = row["leaders"]
    maximum = calls
    for arm in ARMS:
        parts = traffic(row, arm)
        require(sum(parts[k] for k in TRAFFIC[:5]) == calls, "incomplete partition")
        require(calls-parts["empty"] <= parts["comparisons"] <= 2*(calls-parts["empty"]),
                "wrong boundary price")
        inner = parts["interior"]
        require(parts["exact"] <= inner <= maximum, "extra search")
        require(inner <= parts["probes"] <= inner*max(0, width-2).bit_length(), "probe depth")
        if arm == "fixed":
            require(parts["exact"]+parts["boundary"] == row["accepted"], "fixed rank miss")
        else:
            require(row["issued"] <= parts["exact"]+parts["boundary"] <= row["accepted"],
                    "unseen rank miss")
        maximum = inner
    require(maximum <= row["allowance"], "finger overrun")
    require(maximum <= row["gallops"] <= row["gallop_limit"], "galloping depth")
    lists = row["ends"] + row["f_starts"] + row["r_starts"]
    require(maximum <= row["leaps"] <= lists*width, "cursor rank increase")
    require(row["raised"] == row["closed"] + row["crossed"] + row["open"]
            and row["raised"] <= 2*row["issued"]
            and row["failed"] <= calls + row["aliases"], "pending-mask price")
    limit = calls + row["aliases"] + row["raised"] - 2 if row["raised"] else 0
    require(row["crossed"] + row["failed"] <= limit, "excess threshold comparisons")
    require(row["pairs"] <= row["direct_checks"] <= 2*row["pairs"], "missing cut checks")
    for kind in ("target", "source"):
        require(row[kind+"_slots"] <= 2*row[kind+"_limit"], "calendar width")


def verify(receipt):
    require(receipt["inputs"] == inputs() and tuple(receipt["fields"]) == FIELDS and
            receipt["leaders"] == BASE == digest(leaders.PACKET.read_bytes()), "changed source")
    previous = json.loads(leaders.PACKET.read_bytes())
    leaders.verify(previous)
    ranks = json.loads(overlap.PACKET.read_bytes())
    overlap.verify(ranks)
    totals = {}
    for family in ("panels", "extras"):
        require(receipt[family].keys() == previous[family].keys(), "different cases")
        for name, lines in receipt[family].items():
            old = leaders.decode(previous[family][name])
            witnesses = overlap.decode(ranks[family][name])
            rows = decode(lines)
            require(rows.keys() == old.keys(), "missing prices")
            for key, row in rows.items():
                validate(row, old[key])
                policy = key[1]
                if key[0] == "Raw":
                    require(row["target_slots"] == row["source_slots"] == 0, "raw delay")
                low = witnesses[key[0], key[2]]["occupied"] if policy == "Meeting" else 0
                high = guard.events(row) - row["ends"] if policy == "Meeting" else 0
                require(low <= row["pushes"] <= high, "wrong insertion count")
                summary = totals.setdefault(family, {}).setdefault(policy, Counter())
                summary.update(n=1, **{k: row[k] for k in FIELDS[len(leaders.CHECK):]
                                       if not k.endswith(("_limit", "_slots")) or k == "gallop_limit"})
                if not row["wide"]:
                    for k in ("target", "source"):
                        bits = row[k+"_limit"] + row[k+"_slots"]
                        summary["bits"] = max(summary["bits"], bits)
    return totals


def table(totals):
    for group, label in (("panels", "Ordinary"), ("extras", "Additional")):
        for policy in guard.POLICIES:
            row = totals[group][policy]
            counts = [row["leaders"], *(row[a+"_interior"] for a in ARMS),
                      row["finger_comparisons"]+row["finger_probes"],
                      row["finger_comparisons"]+row["gallops"], row["pushes"]]
            yield "| " + " | ".join([label, policy, *(f"{x:,}" for x in counts)]) + " |"


if __name__ == "__main__":
    if sys.argv[1:] == ["--table"]:
        block = "\n".join(table(verify(json.loads(PACKET.read_bytes()))))
        require(block in SOURCE.with_name("role-threshold.md").read_text(), "different price table")
        print(block)
        raise SystemExit
    if len(sys.argv) == 2:
        report = generate(Path(sys.argv[1]))
        verify(json.loads(json.dumps(report)))
    else:
        report = verify(json.loads(PACKET.read_bytes()))
    print(json.dumps(report, indent=2, sort_keys=True))
