"""Check on-demand rank construction against the previously fixed first-answer boundary."""

from collections import Counter
import json
from pathlib import Path
import sys

from . import role_prepare as prep, role_startup as replay
from .role_costs import require
from .role_prices import digest


SOURCE = Path(__file__).with_suffix(".rs")
PACKET = replay.PACKET.with_name("prelude.json")
FIELDS = ("issued", "in_use", "saved", "prepared", "extra", "cursors")


def extend(text):
    hooks = (
        ("struct OwnerOrder {", "permutation: Vec<usize>,"),
        ("Self {\n            sorted,", "permutation: { let mut p: Vec<_> = (0..through.len()).collect();"
         "p.sort_by_key(|&i| through[i].count_ones()); p },"),
        ("struct Work {", "stages: [Prelude; 2],"),
        ("self.active[d] -= 1;", "let gate = &mut self.costs.stages[d];"
         "if gate.prepared == 0 { gate.in_use -= cursor.saved.seen.count_ones() as usize; }"),
        ("self.probes.ask(live, &order.sorted, x);",
         "let increment = (self.probes.comparisons + self.probes.probes) as usize - self.costs.finger;"
         "self.costs.stages[d].arrive(increment, self.costs.leaders, order, state, self.active[d], live, new, x);"),
        ("        println!();", ""),
    )
    for old, new in hooks:
        require(text.count(old) == 1, "different observation point")
        if new:
            text = text.replace(old, old + "\n" + new)
        else:
            text = text.replace(old, 'print!(" |");for v in [self.costs, first.1] {'
                                ' for phase in v.stages { phase.print(); }} println!();')
    return text + SOURCE.read_text()


def generate(root):
    receipt = replay.generate(root, extend)
    for family in ("panels", "extras"):
        groups = {}
        for label, rows in receipt[family].items():
            before, late = [], []
            for line in rows:
                original, work = line.split(" | ")
                before.append(original)
                late.append(" ".join(original.split()[:3]) + " " + work)
            groups[label] = late
            receipt[family][label] = before
        receipt["new_"+family] = groups
    result = {kind: receipt.pop("new_"+kind) for kind in ("panels", "extras")}
    require(json.loads(json.dumps(receipt)) == json.loads(replay.PACKET.read_bytes()),
            "different first or last boundary")
    return dict(inputs=inputs(), **result)


def inputs():
    return {"observer": digest(SOURCE.read_bytes()), "first": digest(replay.PACKET.read_bytes())}


def decode(lines):
    result = {}
    for line in lines:
        view, schedule, star, *fields = line.split()
        n = len(FIELDS)
        require(len(fields) == 4*n and view != "Stream", "bad activation stream")
        records = [dict(zip(FIELDS, map(int, fields[i:i+n]), strict=True)) for i in range(0, 4*n, n)]
        for mode in ("Marks", "Stream") if view == "Marks" else (view,):
            key = mode, schedule, int(star)
            require(key not in result, "duplicate activation")
            result[key] = records[:2], records[2:]
    return result


def snapshot(baseline, stages, axes, prefix):
    n = baseline[prefix+"leaders"]
    oracle = baseline[prefix+"finger"]
    linear = baseline[prefix+"linear"]
    selected = []
    savings = misses = opened = comparisons = 0
    summary = Counter(n=1, original=oracle+baseline["setup"], linear=linear)
    for phase, axis, starts in zip(stages, axes, ("f_starts", "r_starts"), strict=True):
        step, cost = phase["prepared"], phase["extra"]
        hits = phase["issued"]
        require(min(phase.values()) >= 0 and phase["in_use"] <= hits and
                step <= n and cost <= int(bool(step)) and
                bool(step) == bool(phase["cursors"]) and phase["cursors"] <= baseline[starts],
                "impossible activation")
        comparisons += hits + phase["saved"]
        savings += phase["saved"]
        misses += cost
        summary["accepted"] += hits
        if step:
            require(step > hits, "activation before previous hits")
            opened += 1
            selected.append((step, axis))
            summary.update(scanned=phase["cursors"], remapped=phase["in_use"], moves=axis[1])
    require(summary["accepted"] <= baseline[prefix+"issued"] and comparisons <= oracle and
            summary["accepted"]+opened <= n and len({s for s, _ in selected}) == opened,
            "different minimum population")
    used = [axis for _, axis in sorted(selected)]
    summary.update(activated=opened, empty=int(not opened), extra=misses, saved=savings)
    for rule in ("binary", "budget", "shared"):
        fee = prep.charge(used, rule)
        total = fee + oracle - savings + misses
        overhead = {"binary": 0, "budget": opened, "shared": 1}[rule]
        require(total <= summary["original"] + opened + overhead, "activation regret")
        summary.update({rule: total, rule+"_setup": fee})
        replay.compare(summary, rule+"_linear", total, linear)
        replay.compare(summary, rule+"_eager", total, summary["original"])
        replay.compare(summary, rule+"_cold", total, oracle+prep.charge(axes, rule))
    return summary


def verify(receipt):
    require(receipt["inputs"] == inputs() and receipt["inputs"]["first"] == prep.STARTUP,
            "different activation price inputs")
    reference = json.loads(replay.PACKET.read_bytes())
    replay.verify(reference)
    orders = json.loads(replay.lineup.PACKET.read_bytes())
    result = {}
    for family in ("panels", "extras"):
        require(receipt[family].keys() == reference[family].keys(), "activation roster")
        for name, lines in receipt[family].items():
            rows = replay.decode(reference[family][name])
            cases = decode(lines)
            require(rows.keys() == cases.keys(), "missing activation")
            orders_here = replay.lineup.decode(orders[family][name])
            ranks = {key: prep.axis(order, width) for key, (width, order) in orders_here.items()}
            for key, (complete, early) in cases.items():
                row, _ = rows[key]
                wide = max(row["left"], row["right"]) > 128
                require(not wide or not any(any(r.values()) for r in complete+early), "wide activity")
                if wide:
                    continue
                for now, before in zip(complete, early, strict=True):
                    require(now == before if before["prepared"] else
                            (not now["prepared"] or now["prepared"] > row["first_leaders"]) and
                            now["issued"] >= before["issued"] and now["saved"] >= before["saved"],
                            "phase changed across first payment")
                kind = "Raw" if key[0] == "Raw" else "Group"
                axes = [ranks[kind, d] for d in (1, 0)]
                for prefix, view in (("", complete), ("first_", early)):
                    if prefix and not row["positive"]:
                        require(not any(any(r.values()) for r in view), "spurious initial verdict")
                        continue
                    summary = snapshot(row, view, axes, prefix)
                    for label in (family, family+"/"+key[1]):
                        result.setdefault(prefix+label, Counter()).update(summary)
    return result


if __name__ == "__main__":
    if len(sys.argv) == 2:
        data = generate(Path(sys.argv[1]))
        verify(data)
    else:
        data = verify(json.loads(PACKET.read_bytes()))
    print(json.dumps(data, indent=2, sort_keys=True))
