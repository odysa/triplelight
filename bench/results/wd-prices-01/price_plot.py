"""Recompute the primary WDBench price ratios from public session clocks."""
import argparse
import csv
import hashlib
from html import escape
import json
from pathlib import Path
from statistics import geometric_mean
from typing import NamedTuple

HERE = Path(__file__).resolve().parent
PIN = "aaf89f22fdda49dc29d61a20d62c5846bb0545c0036201f24d6618224bd7e3f5"
PANELS = [(api, cache) for api in ("ids", "http") for cache in ("cold", "repeat")]
BLOCKS = range(12)
UNIT, SUB = "calibrated0-meeting", "calibrated-meeting"
CASES = [f"c2rpqs/{n}" for n in (234, 129, 133, 125, 126, 143, 124, 132, 127, 123)]
FOCAL = "c2rpqs/143"


class Row(NamedTuple):
    pairs: int
    mean: float
    low: float
    high: float
    wins: int


def check(ok, label):
    if not ok:
        raise ValueError(f"Unexpected pricing data ({label})")


def records(root, name):
    with (root / f"{name}.tsv").open(encoding="utf8", newline="") as src:
        return list(csv.DictReader(src, delimiter="\t"))


def clock_index(root):
    data = (root / "sessions.jsonl").read_bytes()
    check(hashlib.sha256(data).hexdigest() == PIN, "session digest")
    clocks = {}
    missing = set()
    for line in data.splitlines():
        s = json.loads(line)
        panel = s["mode"], s["cache"]
        label, b = s["policy"], s["block"]
        check(panel in PANELS and b in BLOCKS, "session")
        check([v["case"] for v in s["samples"]] == CASES, "query order")
        for v in s["samples"]:
            k = panel, label, b, v["case"]
            check(k not in clocks, "duplicate call")
            if (v["status"], v["reference"]) == ("ok", "match"):
                clocks[k] = v[s["mode"] + "_ns"]
            else:
                check((label, v["case"], v["status"], v["reference"]) ==
                      ("stock", FOCAL, "timeout", "incomplete"), "unmatched")
                missing.add(k)
                clocks[k] = None
    failures = records(root, "failures")
    failures_set = {((r["api"], r["cache"]), r["arm"], int(r["block"]), r["case"])
                    for r in failures if r["status"] == "timeout"}
    check(len(clocks) == 5760 and len(missing) == len(failures) == 48 and
          failures_set == missing, "failure ledger")
    arms = records(root, "arms")
    names = {r["arm"] for r in arms}
    check(len(names) == 12 and len(arms) == 48, "arm count")
    for p in PANELS:
        rows = [r for r in arms if (r["api"], r["cache"]) == p]
        check({r["arm"] for r in rows} == names, "arm roster")
        for r in rows:
            calls = [clocks[p, r["arm"], b, q] for b in BLOCKS for q in CASES]
            good = [t for t in calls if t is not None]
            check(int(r["verified"]) == len(good) and int(r["assigned"]) == len(calls)
                  and int(r["verified_ns"]) == sum(good), "arm totals")
    return clocks, names


def compute(root):
    clocks, names = clock_index(root)

    def primary(table, field):
        rows = [r for r in records(root, table) if (r["control"], r["candidate"]) == (UNIT, SUB)]
        index = {((r["api"], r["cache"]), r[field]): r for r in rows}
        check(len(index) == len(rows), table)
        return index

    contrasts = primary("contrasts", "scope")
    cases = primary("cases", "case")
    result = {}
    for p in PANELS:
        def shared(arms):
            return [q for q in CASES if all(clocks[p, a, b, q] is not None
                                             for a in arms for b in BLOCKS)]
        common, paired = shared(names), shared([UNIT, SUB])
        check(paired == CASES and common == [q for q in CASES if q != FOCAL], "support")
        for q in paired:
            r = cases[p, q]
            check(int(r["both"]) == 12 and int(r["common"]) == (q in common), "case support")
            for a, col in ((UNIT, "control_ns"), (SUB, "candidate_ns")):
                check(int(r[col]) == sum(clocks[p, a, b, q] for b in BLOCKS), "case times")

        def sums(a, qs):
            return [sum(clocks[p, a, b, q] for q in qs) for b in BLOCKS]
        share = sum(sums(UNIT, [FOCAL])) / sum(sums(UNIT, paired))
        rows = []
        for scope, queries in (("common", common), ("pair_specific", paired), ("focal", [FOCAL])):
            ratios = [x / y for x, y in zip(sums(UNIT, queries), sums(SUB, queries), strict=True)]
            wins = sum(r > 1 for r in ratios)
            gm = geometric_mean(ratios)
            omit = [geometric_mean(ratios[:i] + ratios[i+1:]) for i in BLOCKS]
            r = contrasts[p, scope]
            n = len(BLOCKS) * len(queries)
            check(int(r["pairs"]) == n and int(r["wins"]) == wins and
                  int(r["ties"]) == ratios.count(1) == 0, "paired outcomes")
            fields = ["geomean", "omit_low", "omit_high"] + [f"b{i}" for i in BLOCKS]
            values = [gm, min(omit), max(omit)] + ratios
            check([r[k] for k in fields] == [f"{v:.9f}" for v in values], "block ratios")
            rows.append(Row(n, gm, min(omit), max(omit), wins))
        result[p] = share, rows
    return result


def figure(panels):
    ink, muted, unit, sub = "#102d40", "#435d70", "#91420f", "#00675e"
    names = ("9 shared", "All 10", "/143 only")
    flips = sum((nine.mean < 1) != (ten.mean < 1) for _, (nine, ten, _) in panels.values())
    stable = [p for p, (_, rows) in panels.items() if rows[1].low > 1]
    check(flips == 3 and stable == [("http", "repeat")] and
          all(ten.mean > 1 and focal.mean > 1 for _, (_, ten, focal) in panels.values()),
          "caption and sensitivity")
    title = f"Including /143 reverses the lead in {flips} of 4 panels"
    desc = ["Unit time divided by subadditive time, geometric mean across 12 blocks.",
            "Ratios above one favor subadditive bids. Ranges omit one block at a time.",
            "Stock alone timed out on /143. Both price rules matched all ten queries.",
            "Wins count blocks with lower subadditive time. Only repeat HTTP keeps the ten-query ratio above 1",
            "after every single-block omission. Rust visits result IDs. HTTP reads the complete response."]
    out = []

    def rect(x, y, w, h, fill):
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{fill}"/>')

    def text(x, y, s, size=19, color=ink, weight=400, anchor="start"):
        out.append(f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" '
                   f'font-weight="{weight}" text-anchor="{anchor}">{escape(s)}</text>')

    def scale(v):
        check(.968 < v < 1.086, "axis")
        return round(484 + 3820 * (v - 1), 2)

    rect(0, 0, 1216, 980, "#ffffff")
    text(30, 34, "WDBench on Linux   /   10 selected path queries", 20, sub, 700)
    text(1186, 34, "5,712 of 5,760 calls matched", 19, muted, 700, "end")
    text(30, 82, title, 36, ink, 700)
    text(30, 119, "Stock timed out on /143 in all 48 of its sessions. All 12 policies matched the other nine queries.", 21)
    text(30, 150, "Both price rules matched 120/120 calls per panel. The ten-query rows include /143 once per block.", 21)
    rect(24, 172, 1168, 68, "#edf3f7")
    text(40, 199, "Ratio = unit-bid time ÷ subadditive-bid time. Above 1 favors subadditive bids.", 20, ink, 700)
    text(40, 226, "Each block uses summed times. Dots mark 12-block geometric means. Lines span the 12 leave-one-out means.", 19)
    for x, label, align in [(30,"Panel","start"),(174,"Queries","start"),(339,"Pairs","end"),
                            (897,"Ratio","end"),(1013,"Omit one block","middle"),(1186,"Wins","end")]:
        text(x, 297, label, 18, muted, 700, align)
    text(471, 266, "Unit faster", 17, unit, 700, "end")
    text(499, 266, "Subadditive faster", 17, sub, 700)
    for t in (.98, 1., 1.02, 1.04, 1.06, 1.08):
        text(scale(t), 297, f"{t:.2f}", 17, ink if t == 1 else muted, 700 if t==1 else 400, "middle")

    for i, ((api, cache), (share, rows)) in enumerate(panels.items()):
        y = 311 + 125 * i
        mode = "Rust IDs" if api == "ids" else "HTTP"
        rect(24, y, 1168, 1, "#adc0cb")
        rect(24, y+1, 130, 123, "#f1f6fa" if api == "ids" else "#ebf5f4")
        rect(154, y+43, 1038, 40, "#eef3f7")
        text(36, y+37, mode, 22, ink, 700)
        text(36, y+65, cache.capitalize(), 20, ink)
        text(36, y+100, f"{share:.1%}*", 18, muted, 700)
        desc.append(f"{mode} {cache}. Query /143 share of unit time {share:.1%}.")
        for t in (.98, 1., 1.02, 1.04, 1.06, 1.08):
            rect(scale(t)-1, y+1, 2, 124, "#647f8e" if t == 1 else "#d8e3e9")
        for j, (n, gm, lo, hi, wins) in enumerate(rows):
            cy = y+23+40*j
            color = sub if gm > 1 else unit
            weight = 700 if j == 1 else 400
            text(174, cy+7, names[j], 20, ink, weight)
            text(339, cy+7, str(n), 20, ink, weight, "end")
            a, b, x = scale(lo), scale(hi), scale(gm)
            rect(a, cy-2, round(b-a, 2), 4, color)
            for edge in (a, b):
                rect(round(edge-1, 2), cy-8, 2, 16, color)
            out.append(f'<circle cx="{x}" cy="{cy}" r="7" fill="{color}" stroke="white" stroke-width="1.5"/>')
            text(897, cy+7, f"{gm:.4f}", 20, color, 700, "end")
            text(1013, cy+7, f"{lo:.4f}–{hi:.4f}", 19, ink, weight, "middle")
            text(1186, cy+7, f"{wins}/12", 20, ink, weight, "end")
            desc.append(f"{names[j]}, {n} pairs, ratio {gm:.4f}, range {lo:.4f} to {hi:.4f}, {wins} wins.")
    rect(24, 811, 1168, 1, "#adc0cb")
    text(30, 844, "Only repeat HTTP keeps the ten-query ratio above 1 after dropping any one block.", 22, ink, 700)
    text(30, 874, "* Share of total unit-bid time spent on /143. Wins count blocks with lower subadditive time. No ties occurred.", 18, muted)
    text(30, 901, "Rust stops after visiting result IDs, before typed export. HTTP includes the full loopback response.", 18, muted)
    text(30, 928, "Cold starts with zero resident pages observed in six store files. Repeat uses a fresh process without eviction.", 18, muted)
    text(30, 955, "Requests used calibrated0-meeting (unit) and calibrated-meeting (subadditive). Search choices were not traced.", 18, muted)
    return ('<svg xmlns="http://www.w3.org/2000/svg" width="1216" height="980" viewBox="0 0 1216 980" '
            'role="img" aria-labelledby="title desc">\n'
            f'<title id="title">{escape(title)}</title>\n<desc id="desc">{escape(" ".join(desc))}</desc>\n'
            '<g font-family="Arial, Helvetica, sans-serif" style="font-variant-numeric:tabular-nums">\n'
            + "\n".join(out) + "\n</g>\n</svg>\n").encode("utf8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data", type=Path, default=HERE, help="folder containing the published ledgers")
    parser.add_argument("--write", action="store_true", help="regenerate prices.svg beside this script")
    args = parser.parse_args()
    drawing = figure(compute(args.data))
    path = HERE / "prices.svg"
    if args.write:
        path.write_bytes(drawing)
    check(path.read_bytes() == drawing, "stale prices.svg")
    print("Verified pricing figure and 12 ratios across four panels.")
