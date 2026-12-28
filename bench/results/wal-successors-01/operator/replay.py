"""Replay a fixed, complete POS successor experiment using only Python's standard library."""
import argparse
import hashlib
import json
import math
import re
import sys
from bisect import bisect_left
from collections import Counter
from fractions import Fraction
from pathlib import Path
from statistics import median

ROOT = Path(__file__).resolve().parent
KINDS = "upper lower zip tie pristine unrelated sparse skew".split()
CELLS = {f"{k}-{n}": (k, n) for k in KINDS
         for n in ((64, 128, 256, 257, 512, 1024) if k in ("upper", "lower")
                   else (128, 257, 1024))}
ARMS = "ABCD"
PRIMARY = ("upper-1024", "sparse-1024")
CONTRASTS = ("D/A", "A/B", "B/A", "C/B", "D/C", "C/A", "D/B")
ENDPOINTS = ("first_ns", "warm_ns", "open_ns", "rss_B", "wall_ns")
LABELS = "i kind n arm block slot status".split()
RESOURCE = ("wall_ns user_ns system_ns rss_B minor_faults major_faults "
            "in_blocks out_blocks preload_ns preload_B").split()
CALLS = "logical direct merged untouched base_seek base_count".split()
TRACE = "pos_hits pos_misses pos_reads pos_bytes pos_evictions dir0 dir1 dir2".split()
WALKS = ["first_ns"] + [f"repeat{i:02}_ns" for i in range(1, 21)]
EXTRA = {"build": ["base_rows", "delta_rows"],
         "check": ["outputs", *CALLS, *TRACE], "timing": ["open_ns", *WALKS]}


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def encode(row):
    return (json.dumps(row, sort_keys=True, separators=(",", ":"), allow_nan=False)+"\n").encode()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def rank(prefix, labels):
    return sorted(labels, key=lambda v: sha(f"wal-ops-176-v1/{prefix}/{v}".encode()))


def schedule():
    phases = {"build": [], "check": [], "timing": []}

    def add(phase, cell, arm, slot, block=-1):
        k, n = CELLS[cell]
        i = 1+sum(map(len, phases.values()))
        phases[phase].append((i, k, n, arm, block, slot, "ok"))

    for cell in CELLS:
        add("build", cell, "A", 0)
    for cell in CELLS:
        for slot, a in enumerate(ARMS):
            add("check", cell, a, slot)
    for b in range(12):
        for cell in rank(f"cases/{b}", CELLS):
            shift = rank(f"rows/{cell}/{b//4}", range(4))[b % 4]
            for slot, j in enumerate((0, 1, 3, 2)):
                add("timing", cell, ARMS[(j+shift) % 4], slot, b)
    return phases


def model(kind, n, arm):
    # Project the rank classes directly, without any dictionary representation.
    base, survive, added, deleted = [], [], [], set()
    tails = 0
    for i in range(n):
        y = n+2*i
        prior = {"upper": 3*n+i, "lower": i, "zip": y+1}.get(kind, y)
        if ((kind == "sparse" and i % 32 == 7)
                or (kind == "skew" and i % 64 in (15, 39))):
            prior += 1
        partial = {0: 256, 9: 15}.get(i % 64, 0) if kind == "skew" else 0
        tails += partial
        base.append(prior)
        changed = (prior != y or kind == "tie" or partial > 0
                   or (kind == "sparse" and i % 32 == 19))
        if changed:
            added.append(y)
            deleted.add(prior)
        if not changed or partial > 0:
            survive.append(y)
    total = 6*n+258+tails
    delta = 2*(len(added)+(n if kind == "unrelated" else 0))
    seeks, counts = n+1, 0
    direct = n+1 if kind == "pristine" else 0
    skip = n+1 if kind == "unrelated" else 0
    if not direct and not skip:
        end = 8*n
        survive.append(end)
        added.append(end)
        for j in range(n+1):
            t = n+2*j-1 if j else 0
            old = survive[bisect_left(survive, t)]
            new = added[bisect_left(added, t)]
            require(min(old, new) == (n+2*j if j < n else end), "projected successor")
            ceiling = new if arm in "CD" else end
            hidden = bisect_left(base, min(old, ceiling))-bisect_left(base, t)
            seeks += hidden
            counts += hidden + int(old < ceiling and (arm != "D" or old in deleted))
    return (total, delta), (n+1, direct, n+1-direct, skip, seeks, counts)


def parse(phase, expected, raw):
    require(len(raw) <= 1 << 20 and raw.endswith(b"\n"), "length or terminator")
    lines = raw[:-1].decode("ascii").split("\n")
    values = RESOURCE + EXTRA[phase]
    require(lines[0].split("\t") == LABELS + values, "schema")
    require(len(lines) == len(expected)+1, "denominator")
    records = []
    for line, job in zip(lines[1:], expected):
        fields = line.split("\t")
        require(fields[:len(LABELS)] == list(map(str, job)), "assignment or status")
        rest = fields[len(LABELS):]
        require(len(rest) == len(values) and all(re.fullmatch(r"0|[1-9][0-9]{0,19}", v)
                and int(v) < 1 << 64 for v in rest), "invalid counter")
        row = dict(zip(LABELS, job))
        row.update(zip(values, map(int, rest)))
        require(0 < row["wall_ns"] < (45 if phase == "build" else 180)*10**9
                and row["rss_B"] > 0, "process resource")
        if phase == "build":
            require(row["preload_B"] == row["preload_ns"] == 0, "build preload")
        else:
            require(min(row["preload_B"], row["preload_ns"]) > 0, "reader preload")
        if phase != "timing":
            population, work = model(row["kind"], row["n"], row["arm"])
            predicted = population if phase == "build" else (row["n"], *work)
            require(predicted == tuple(row[k] for k in EXTRA[phase][:len(predicted)]),
                    "population or base call model")
        else:
            clocks = [row[k] for k in EXTRA["timing"]]
            require(min(clocks) > 0 and sum(clocks) <= row["wall_ns"], "native duration")
        records.append(row)
    return records


def doubled(row):
    # Retain exact half-nanoseconds and use the same scale on every endpoint.
    warm = sorted(row[k] for k in WALKS[1:])
    return dict(first_ns=2*row["first_ns"], warm_ns=warm[9]+warm[10],
                open_ns=2*row["open_ns"], rss_B=2*row["rss_B"], wall_ns=2*row["wall_ns"])


def square(values):
    ordered = sorted(values)
    return ordered[(len(ordered)-1)//2]*ordered[len(ordered)//2]


def bounds(values):
    ratios = sorted(values)
    return [float(ratios[1]), float(ratios[-2])]


def analyze(pairs, metric):
    left = [p["numerator_x2"][metric] for p in pairs]
    right = [p["denominator_x2"][metric] for p in pairs]
    vals = [Fraction(x, y) for x, y in zip(left, right)]
    sq = square(vals)
    leave = [square(vals[:i]+vals[i+1:]) for i in range(12)]
    order = {}
    for flag in (False, True):
        group = [v for v, p in zip(vals, pairs) if p["numerator_first"] == flag]
        require(len(group) == 6, "order balance")
        order["numerator_first" if flag else "denominator_first"] = {
            "n": len(group), "median_ratio": math.sqrt(square(group))}
    info = dict(n=len(vals), median_ratio=math.sqrt(sq),
                median_ratio_squared=[sq.numerator, sq.denominator],
                numerator_median=median(left)/2, denominator_median=median(right)/2,
                lower=sum(x < 1 for x in vals), higher=sum(x > 1 for x in vals),
                ties=vals.count(1), min_ratio=float(min(vals)), max_ratio=float(max(vals)),
                sign_interval=bounds(vals), order=order,
                cycle_medians=[math.sqrt(square(vals[i:i+4])) for i in range(0, 12, 4)],
                omit_one_range=[float(sorted(vals)[5]), float(sorted(vals)[6])])
    require(min(leave) == sorted(vals)[5]**2 and max(leave) == sorted(vals)[6]**2,
            "leave-one extrema")
    if metric in ("first_ns", "warm_ns"):
        info["median_ns_per_request"] = [info[k]/pairs[0]["requests"]
                                         for k in ("numerator_median", "denominator_median")]
    return info


def contrast(table, cell, label):
    x, y = label.split("/")
    rows = []
    for b in range(12):
        a, d = table[b, x], table[b, y]
        u, v = doubled(a), doubled(d)
        rows.append(dict(block=b, case=cell, contrast=label, requests=a["n"]+1,
                         numerator_first=a["slot"] < d["slot"],
                         numerator_x2=u, denominator_x2=v,
                         primary=label == "D/A" and cell in PRIMARY,
                         states=[a["status"], d["status"]], jobs=[a["i"], d["i"]],
                         ratio={m: u[m]/v[m] for m in ENDPOINTS},
                         losses=[m for m in ENDPOINTS if u[m] > v[m]]))
    return rows, {m: analyze(rows, m) for m in ENDPOINTS}


def score(cells):
    warm = {k: v["D/A"]["warm_ns"] for k, v in cells.items()}
    exact = {c: Fraction(*v["median_ratio_squared"]) for c, v in warm.items()}
    u = PRIMARY[0]
    adverse = [c for c, v in exact.items() if c != u and v > Fraction(21, 20)**2]
    below = exact[u] < Fraction(1, 4)
    faster = warm[u]["lower"] == 12
    return dict(evaluable=True, upper_warm_below_half=below, upper_warm_all_faster=faster,
                over_five_pct=adverse, passed=below and faster and not adverse)


def sensitivity(cells):
    # All tests below are descriptive. Never substitute these for the original screen.
    result = {}
    for c in CONTRASTS:
        result[c] = {}
        for m in ENDPOINTS:
            report = {k: v[c][m] for k, v in cells.items()}
            item = {k: sum(s[k] for s in report.values()) for k in ("n", "lower", "ties", "higher")}
            exact = {k: Fraction(*s["median_ratio_squared"]) for k, s in report.items()}
            item["median_higher"] = [k for k, v in exact.items() if v > 1]
            item["median_lower"] = [k for k, v in exact.items() if v < 1]
            item["median_equal"] = [k for k, v in exact.items() if v == 1]
            item["worst"] = max(exact, key=exact.get)
            item["best"] = min(exact, key=exact.get)
            item["interval_spans_one"] = [k for k, s in report.items()
                                          if s["sign_interval"][0] <= 1 <= s["sign_interval"][1]]
            result[c][m] = item
    control = {k: v["D/A"]["warm_ns"] for k, v in cells.items() if k != PRIMARY[0]}
    tests = {"one_block_omitted": lambda s: s["omit_one_range"],
             "relative_order": lambda s: [p["median_ratio"] for p in s["order"].values()],
             "four_block_cycle": lambda s: s["cycle_medians"],
             "sign_interval": lambda s: s["sign_interval"]}
    # Comparisons here use unrounded floats, exact rational squares decide the gate.
    flags = {name: [k for k, s in control.items() if max(probe(s)) > 1.05]
             for name, probe in tests.items()}
    return dict(totals=result, warm_above_control_limit=flags)


def work_groups(cells, checks):
    # Retrospective grouping on independently checked diagnostic work only.
    actual = {(f"{r['kind']}-{r['n']}", r["arm"]): (r["base_seek"], r["base_count"])
              for r in checks}
    groups = {}
    for label in ("B/A", "C/B", "D/C", "D/A"):
        x, y = label.split("/")
        buckets = {"fewer": [], "same": []}
        for cell in CELLS:
            u, v = actual[cell, x], actual[cell, y]
            require(u[0] <= v[0] and u[1] <= v[1], "unexpected work increase")
            buckets["same" if u == v else "fewer"].append(cell)
        groups[label] = {}
        for change, cases in buckets.items():
            if not cases:
                continue
            item = {"cells": cases}
            for m in ("first_ns", "warm_ns"):
                stats = [cells[c][label][m] for c in cases]
                counters = {k: sum(s[k] for s in stats) for k in ("n", "lower", "ties", "higher")}
                counters["higher_medians"] = sum(Fraction(*s["median_ratio_squared"]) > 1
                                               for s in stats)
                item[m] = counters
            groups[label][change] = item
    return groups


def replay(payload):
    plan = schedule()
    phases = {p: parse(p, plan[p], payload[p]) for p in EXTRA}
    sizes, tables = {}, {c: {} for c in CELLS}
    for p in ("check", "timing"):
        for r in phases[p]:
            cell = f"{r['kind']}-{r['n']}"
            require(sizes.setdefault(cell, r["preload_B"]) == r["preload_B"], "changed preload")
            if p == "timing":
                tables[cell][r["block"], r["arm"]] = r
    cells, pairs = {}, []
    for cell in CELLS:
        table = tables[cell]
        slots = Counter((r["slot"], r["arm"]) for r in table.values())
        require(len(table) == 48 and len(slots) == 16 and set(slots.values()) == {3},
                "slot balance")
        adjacency = Counter()
        for b in range(12):
            order = sorted(ARMS, key=lambda a: table[b, a]["slot"])
            adjacency.update(zip(order, order[1:]))
        require(len(adjacency) == 12 and set(adjacency.values()) == {3}, "neighbor balance")
        cells[cell] = {}
        for label in CONTRASTS:
            records, cells[cell][label] = contrast(table, cell, label)
            pairs.extend(records)
    counts = {p: len(v) for p, v in phases.items()}
    require(counts == dict(build=30, check=120, timing=1440) and len(pairs) == 2520,
            "study denominator")
    report = dict(assigned=counts, accepted=counts, primary=list(PRIMARY), paired=cells,
                  screen=score(cells), sensitivity=sensitivity(cells),
                  diagnostic_split=work_groups(cells, phases["check"]))
    return report, pairs, phases


def render(report, phases):
    cells, extra = report["paired"], report["sensitivity"]
    control = extra["warm_above_control_limit"]
    gate = report["screen"]
    verdict = "passed" if gate["passed"] else "failed"

    def num(x):
        return f"{x:,.2f}".rstrip("0").rstrip(".")

    def ratio(x):
        return f"{x:.6g}"

    def span(values):
        return "–".join(map(ratio, values))

    def show(names):
        return ", ".join(names) or "none"

    lines = [
        "# POS successor walks with durable updates", "",
        "The complete study covers 30 builds, 120 diagnostic checks and 1,440 timing "
        "processes. Each timing process performs one first walk and 20 repeated walks "
        "over the same synthetic fixture. All assignments passed the acquisition checks.",
        "",
        "A is the original reader, B uses stack storage, C also bounds search by the next "
        "insertion and D also skips counts for groups without deletions. A smaller ratio "
        "favors the numerator. All values below come from the released rows.", "",
        "## Primary comparison", "",
        f"The registered warm D/A screen **{verdict}**. It requires a central ratio below "
        "0.5 and 12 faster blocks at upper-1024, plus a central ratio at most 1.05 in "
        "the other 29 cells, including sparse-1024. This rule covers warm walks only. "
        "It provides no statistical noninferiority guarantee or deployment recommendation.", "",
        "| Fixture | Endpoint | A median | D median | D/A | Sign interval | Lower / tie / higher |",
        "|---|---|---:|---:|---:|---:|---:|"]
    for case in PRIMARY:
        for end in ENDPOINTS:
            s = cells[case]["D/A"][end]
            lines.append(f"| {case} | {end} | {num(s['denominator_median'])} | "
                         f"{num(s['numerator_median'])} | {ratio(s['median_ratio'])} | "
                         f"{span(s['sign_interval'])} | {s['lower']} / {s['ties']} / {s['higher']} |")
    lines += ["", "Durations are in ns and peak process RSS in bytes. The absolute columns "
              "are separate medians of process endpoints. The paired estimate is the "
              "geometric midpoint of ranks 6 and 7 among twelve within-block ratios. "
              "The sign interval uses ranks 2 and 11. Open includes replay. The first "
              "walk follows replay, dictionary preparation and file preloading. "
              "Storage residency was unverified.", "",
              "## All 30 fixture and size combinations", "",
              "The two A columns give absolute walk durations. The next four columns "
              "after A warm show the individual changes and the complete change. "
              "The last column counts higher D than A times among 12 pairs, first and warm.", "",
              "| Fixture | A first ns | D/A first | A warm ns | B/A warm | C/B warm | "
              "D/C warm | D/A warm | D/A open | D/A RSS | D/A wall | Slower first / warm |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
    for case, m in cells.items():
        da = m["D/A"]
        first, warm = da["first_ns"], da["warm_ns"]
        changes = [m[c]["warm_ns"] for c in ("B/A", "C/B", "D/C", "D/A")]
        changes += [da[k] for k in ("open_ns", "rss_B", "wall_ns")]
        values = [case, num(first["denominator_median"]), ratio(first["median_ratio"]),
                  num(warm["denominator_median"])]
        values += [ratio(s["median_ratio"]) for s in changes]
        values += [f"{first['higher']} / {warm['higher']}"]
        lines.append("| " + " | ".join(values) + " |")
    lines += ["", "## Losses and control sensitivity", "",
              "Each contrast has 360 process pairs per endpoint. Each fixture size supplies "
              "12 of those pairs. The table includes positive, tied and adverse effects. "
              "The largest ratio is taken across the 30 paired central estimates.", "",
              "| Contrast | Endpoint | Lower | Tied | Higher | Higher medians / 30 | "
              "Largest ratio | Fixture |", "|---|---|---:|---:|---:|---:|---:|---|"]
    for c in ("B/A", "C/B", "D/C", "C/A", "D/B", "D/A"):
        for end in ENDPOINTS:
            item = extra["totals"][c][end]
            worst = item["worst"]
            high = cells[worst][c][end]["median_ratio"]
            lines.append(f"| {c} | {end} | {item['lower']} | {item['ties']} | {item['higher']} | "
                         f"{len(item['median_higher'])} | {ratio(high)} | {worst} |")
    lines += ["", "Among the 29 cells subject to the 1.05 limit, the following warm D/A "
              "diagnostics crossed that limit. These are descriptive sensitivity checks "
              "outside the decision rule.", ""]
    probes = {"one_block_omitted": "After one block was omitted",
              "relative_order": "Within either relative order",
              "four_block_cycle": "Within a four-block cycle",
              "sign_interval": "At the upper sign interval endpoint"}
    for k, msg in probes.items():
        lines.append(f"* {msg} — {show(control[k])}.")
    marked = set(PRIMARY).union(*map(set, control.values()))
    lines += ["", "Both primaries and every flagged warm fixture are detailed below. "
              "The order columns use six pairs each. The omission range covers all 12 "
              "single-block deletions. Each cycle uses four consecutive blocks.", "",
              "| Fixture | D before A | A before D | Omission range | Cycles 1 / 2 / 3 | Sign interval |",
              "|---|---:|---:|---:|---:|---:|"]
    for case in CELLS:
        if case in marked:
            d = cells[case]["D/A"]["warm_ns"]
            a, b = (d["order"][k]["median_ratio"] for k in ("numerator_first", "denominator_first"))
            cycles = " / ".join(map(ratio, d["cycle_medians"]))
            lines.append(f"| {case} | {ratio(a)} | {ratio(b)} | {span(d['omit_one_range'])} | "
                         f"{cycles} | {span(d['sign_interval'])} |")
    lines += ["", "## Which fixtures saved base operations?", "",
              "This retrospective split uses only the diagnostic walk to group fixtures. "
              "Fewer means a reduction in seeks or counts with neither increasing. "
              "Same means both totals matched. Lower / tie / higher counts are "
              "within-block comparisons of walk duration. The final column counts cells "
              "with a warm central ratio above one.", "",
              "| Contrast | Base calls | Cells | Pairs | First lower / tie / higher | "
              "Warm lower / tie / higher | Higher warm medians |",
              "|---|---|---:|---:|---:|---:|---:|"]
    for label, groups in report["diagnostic_split"].items():
        for change, group in groups.items():
            warm = group["warm_ns"]
            totals = [" / ".join(str(group[ep][k]) for k in ("lower", "ties", "higher"))
                      for ep in ("first_ns", "warm_ns")]
            lines.append(f"| {label} | {change} | {len(group['cells'])} | {warm['n']} | "
                         f"{totals[0]} | {totals[1]} | {warm['higher_medians']} |")
    lines += ["", "Only sparse and skew fixtures reduce the count total from C to D. "
              "Equal totals do not imply equal execution costs. Fixture construction, "
              "allocation and code layout can covary with the groups. "
              "The split is descriptive and was outside the decision rule.", "",
              "## Mechanism checks at 1,024 visible ranks", "",
              "Each diagnostic walk includes 1,025 requests. Each entry in the final three "
              "columns gives base seeks / base counts for that walk. A and B coincide. "
              "Counts describe logical work. Physical device reads are outside this measurement.", "",
              "| Fixture | Base rows | Update records | A and B | C | D |",
              "|---|---:|---:|---:|---:|---:|"]
    for build in phases["build"]:
        if build["n"] != 1024:
            continue
        kind = build["kind"]
        counters = [f"{r['base_seek']:,} / {r['base_count']:,}" for r in phases["check"]
                    if r["kind"] == kind and r["n"] == 1024 and r["arm"] != "B"]
        lines.append(f"| {kind} | {build['base_rows']:,} | {build['delta_rows']:,} | "
                     + " | ".join(counters) + " |")
    lines += ["", "A single study of constructed operator inputs cannot estimate prevalence, "
              "ingestion performance, concurrent service throughput or SPARQL latency. "
              "Changes in paths that bypass the modified code deserve scrutiny. "
              "See the README for the measurement boundary and replay limitations.", ""]
    return "\n".join(lines)


def check_packet():
    names = ("README.md", "SUMMARY.md", "build.tsv", "check.tsv", "replay.py", "timing.tsv")
    data = {}
    for name in names:
        p = ROOT/name
        require(not p.is_symlink() and p.is_file() and p.stat().st_size <= 1 << 20,
                "release inventory")
        data[name] = p.read_bytes()
    expected = "".join(f"{sha(data[k])}  {k}\n" for k in names)
    require((ROOT/"SHA256SUMS").read_bytes() == expected.encode("ascii"), "manifest mismatch")
    return {k: data[k+".tsv"] for k in EXTRA}, data["SUMMARY.md"]


def challenge(payload, report):
    # Challenge typed rows in memory after the positive replay. No files are written.
    plan = schedule()

    def reject(phase, raw):
        try:
            parse(phase, plan[phase], raw)
        except ValueError:
            return
        raise ValueError("negative control accepted")

    tests = (("build", "base_rows", "0"), ("build", "status", "other"),
             ("check", "base_count", "0"), ("check", "arm", "D"),
             ("timing", "wall_ns", "1"), ("timing", "open_ns", "00"),
             ("timing", "repeat20_ns", "-1"), ("timing", "rss_B", "0"))
    for phase, field, bad in tests:
        lines = payload[phase].decode("ascii").splitlines()
        row = lines[1].split("\t")
        row[lines[0].split("\t").index(field)] = bad
        lines[1] = "\t".join(row)
        reject(phase, ("\n".join(lines)+"\n").encode("ascii"))
    lines = payload["timing"].splitlines(keepends=True)
    reject("timing", b"".join(lines[:-1]))
    reject("timing", b"".join([lines[0], lines[1], *lines[1:]]))
    # Exact boundary rules, independent of the measured outcome.
    def sample(x):
        return {"D/A": {"warm_ns": {"median_ratio_squared": x, "lower": 12}}}
    cells = {c: sample([441, 400]) for c in CELLS}
    cells[PRIMARY[0]] = sample([1, 4])
    require(not score(cells)["passed"], "strict improvement boundary")
    cells[PRIMARY[0]] = sample([249, 1000])
    require(score(cells)["passed"], "inclusive control boundary")
    cells[PRIMARY[1]] = sample([442, 400])
    require(not score(cells)["passed"], "control regression")
    require(report["screen"] == score(report["paired"]), "gate mismatch")


def main():
    p = argparse.ArgumentParser(description=__doc__)
    f = p.add_mutually_exclusive_group()
    f.add_argument("--json", action="store_true", help="complete aggregate metrics")
    f.add_argument("--pairs", action="store_true", help="all individual contrasts, JSON Lines")
    f.add_argument("--markdown", action="store_true", help="regenerated study summary")
    f.add_argument("--self-test", action="store_true", help="also run in-memory negative controls")
    options = p.parse_args()
    payload, expected = check_packet()
    report, pairs, phases = replay(payload)
    markdown = render(report, phases).encode("utf8")
    require(markdown == expected, "regenerated summary mismatch")
    if options.json:
        sys.stdout.buffer.write(encode(report))
    elif options.pairs:
        for pair in pairs:
            sys.stdout.buffer.write(encode(pair))
    elif options.markdown:
        sys.stdout.buffer.write(markdown)
    else:
        if options.self_test:
            challenge(payload, report)
        result = dict(verified=True, assigned=report["assigned"], contrasts=len(pairs),
                      screen=report["screen"], negative_tests=options.self_test)
        sys.stdout.buffer.write(encode(result))


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, TypeError, ArithmeticError):
        sys.exit("Replay rejected. Check the packet seal, records and study design.")
