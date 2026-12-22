"""Compare a reached-owner mask with the registered combined suffix policy."""

from collections import Counter
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory

from . import role_fold as fold, role_guard_prices as guard
from .role_costs import require
from .role_prices import digest


PACKET = guard.PACKET.with_name("popcount.json")
BASE = "652a49fa6acb0cbf4166196ac1ab72ba617734b8bdc60ac6efcb739324c19f09"
SOURCE = Path(__file__).with_suffix(".rs")
WIDTHS = ("sources", "targets")
FIELDS = (*guard.FIELDS, *WIDTHS, *fold.SKIPS[1:])


def compile_profiler(output):
    shared = guard.SHARED.read_text()
    graph = shared[shared.index("struct Graph {"):shared.index("struct Row {")]
    base = guard.SOURCE.read_text()
    cursor = base[:base.index("    fn emit(mut self, demand: &Demand)")] + "}\n"
    source = cursor + SOURCE.read_text() + base[base.index("fn main()"):] + graph
    subprocess.run(["rustc", "--edition=2021", "-O", "-Dwarnings", "-C", "overflow-checks=yes",
                    "-o", output, "-"], input=source.encode(), check=True)


def inputs():
    return {p.name: digest(p.read_bytes()) for p in (SOURCE, guard.SOURCE, guard.SHARED)}


def generate(root):
    with TemporaryDirectory() as directory:
        binary = Path(directory) / "popcount"
        compile_profiler(binary)
        panels = guard.ordinary(binary, root)
        _, extras = guard.tests(binary)
    return dict(inputs=inputs(), fold=BASE, fields=FIELDS, panels=panels, extras=extras)


def decode(lines):
    out = {}
    for line in lines:
        mode, policy, star, *values = line.split()
        require(mode != "Stream", "Stream charges derive from the same marks")
        row = dict(zip(FIELDS, map(int, values), strict=True))
        for view in ("Marks", "Stream") if mode == "Marks" else (mode,):
            key = view, policy, int(star)
            require(key not in out and min(row.values()) >= 0, "bad price")
            out[key] = row
    return out


def variants(lines, frozen):
    newer, older = decode(lines), fold.decode(frozen)
    require(newer.keys() == older.keys(), "different schedules")
    for key, row in newer.items():
        mode, policy, star = key
        left, right = (row[i] for i in WIDTHS)
        for m, n in ((left, row["left"]), (right, row["right"])):
            require(m <= n <= m*(1+star), "invalid selected count")
        packed = max(left, right) <= 128
        base = older[key]
        require(all(row[k] == base[k] for k in guard.FIELDS), "different event tape")
        merged = base | {"narrow_"+k: row[k] for k in fold.SKIPS[1:]}
        controls = {arm: fold.predict(mode, merged, arm) for arm in fold.ARMS}
        fold.validate(policy, controls)
        previous, new = fold.predict(mode, base, "combined"), controls["combined"]
        require(packed or previous == new, "fallback drift")
        require(not packed or row["capacity"] == row["hits"], "incorrect mask charge")
        before, after = previous[2], new[2]
        require(all(before[k] <= after[k] for k in fold.SKIPS if k != "capacity"),
                "missing earlier suffix")
        delta = {k: after[k]-before[k] for k in fold.SKIPS}
        require(delta["slots"] >= delta["hits"]+2*delta["rows"], "overpriced new fold")
        require(delta["amount"] <= row["mass"]-row["diagonal"] and
                bool(delta["amount"]) == bool(delta["credited"]), "credit discrepancy")
        yield key, (left, right), packed, previous, new


def verify(receipt):
    require(digest(fold.PACKET.read_bytes()) == receipt["fold"] == BASE and
            inputs() == receipt["inputs"] and tuple(receipt["fields"]) == FIELDS, "changed pin")
    source = json.loads(fold.PACKET.read_bytes())
    fold.verify(source)
    totals = {}
    for family in ("panels", "extras"):
        refs = source[family]
        require(refs.keys() == receipt[family].keys(), family)
        for name, lines in receipt[family].items():
            for (mode, policy, star), widths, packed, previous, new in variants(lines, refs[name]):
                item = totals.setdefault(family, {}).setdefault(policy, Counter())
                counts, stats, skipped = new
                old, charges, _ = previous
                item.update(n=1, eligible=int(packed), changed=int(old["pairs"] > counts["pairs"]),
                            events=guard.events(counts), pairs=counts["pairs"], before=old["pairs"],
                            old_capacity=charges["capacity"], old_slots=charges["slots"],
                            old_credited=charges["credited"], old_hits=charges["hits"],
                            old_rows=charges["rows"], identities=skipped["identities"], **stats)
    return totals


if __name__ == "__main__":
    if len(sys.argv) == 2:
        report = generate(Path(sys.argv[1]))
        verify(json.loads(json.dumps(report)))
    else:
        report = verify(json.loads(PACKET.read_bytes()))
    print(json.dumps(report, indent=2, sort_keys=True))
