"""Render and verify the compact reader study tables and comparison figure."""
import argparse
from pathlib import Path
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from chart import chart
from pairing import ARMS, PAIRS, load


def name(key):
    suite, launch, api, *phase = key.split("/")
    return " ".join(["COUNT" if suite == "counts" else "Mini", launch,
                     "Rust" if api == "embedded" else "HTTP", *phase])


def report(cells, processes):
    lines = []

    def section(heading, legend, headers, rows):
        lines.extend([heading, "", legend.strip(), "", f"| Setting | {headers} |",
                      "|---|" + "---:|" * (headers.count("|") + 1)])
        for k, values in rows:
            lines.append("| " + name(k) + " | " + " | ".join(map(str, values)) + " |")
        lines.append("")

    def ratios(v, fields):
        return [f'{v[p]["gm"]:.4f}' + (" ✓" if p in PAIRS[:3] and v[p]["stable"] else "")
                for p in fields.split()]

    section("# Eight readers, sixteen query settings", """
Every time ratio is candidate divided by control. Lower is faster. For each of eight
blocks, divide the sum of the candidate's query times by the matching control sum.
Take the geometric mean of these eight ratios. The [reader definitions](README.md)
also apply to the tables below. ✓ marks a primary ratio below 0.98 with all ten
sensitivity estimates below one, evaluated before rounding. B/S max gives their
largest value. The H/D sham falls outside 0.98–1.02 only on Mini cold HTTP repeat.
""", "O/S | B/S | B/O | B/D | D/O | H/D | B/S max",
            ((k, ratios(v, "OS BS BO BD DO HD") + [f'{v["BS"]["max_split"]:.5f}']) for k, v in cells.items()))

    section("## Validation components", """
F/D combines order and domain checks. G/F adds prefix specialization. C/D changes
only endpoint checks. B/G adds endpoints to grouped validation, B/C adds grouped
validation to the endpoint change. The interaction (B/G)/(C/D) compares those
endpoint effects on a multiplicative scale. No arm pairs F alone with C.
""", "F/D | G/D | G/F | C/D | B/G | B/C | Interaction",
            ((k, ratios(v, "FD GD GF CD BG BC") + [f'{v["BG"]["gm"] / v["CD"]["gm"]:.4f}']) for k, v in cells.items()))

    def doubles(values):
        return " / ".join(f"{x:.5f}" for x in values)

    main = {k:v["BS"] for k, v in cells.items()}
    section("## B/S timing sensitivity", """
The first four columns cover the ten stability checks. Each split keeps four blocks.
Forward and reverse are even and odd blocks. Each deletion drops both blocks of
one mirrored pair. The column shows the minimum and maximum over four deletions.
First call and rest split each pass by position. The query in that position varies.
Serial queries/s divides all calls by summed query seconds for each arm, excluding
startup and collection gaps. It weights blocks differently from the primary ratio.
""", "Rust / HTTP leads | B earlier / later | Forward / reverse | Delete pair | First / rest | S / B queries/s",
            ((k, [doubles(z["lead"]), doubles(z["launch"]), doubles((z["forward"], z["reverse"])),
                 doubles(z["delete_pairs"]), doubles((z["first"], z["later"])),
                 " / ".join(f'{cells[k]["qps"][a]:.2f}' for a in "SB")]) for k, z in main.items()))

    def losses(v):
        ranks = [f'{v[p]["p99"]:.4f}' for p in PAIRS[:3]]
        fields = ("slower_calls", "ties", "slower_cases", "slower_blocks")
        return ranks + [" / ".join(str(v[p][field]) for p in PAIRS[:3]) for field in fields]

    def largest(v):
        row = []
        for p in PAIRS[:3]:
            q, total = v[p]["worst"]
            delta, case, _ = v[p]["worst_call"]
            row.extend([f"{q} ({total / 1e6:+.3f})", f"{case} ({delta / 1e6:+.3f})"])
        return row

    alerts = [f'{"/".join(p)} on {name(k)} ({v[p]["p99"]:.4f})'
              for k, v in cells.items() for p in PAIRS if v[p]["p99"] > 1.10]
    section("## Tails and unconditional losses", """
Each p99 divides two arm percentiles. Each percentile uses nearest rank over
all eight blocks of a single setting. The only increases above 10% across all
12 comparisons were """ + " and ".join(alerts) + """.

All remaining columns give triples in order **B/S, B/O, B/D**. Slower calls
and exact ties count all 2,240 COUNT or 288 Mini pairs without filtering. Slower
labels compare summed clocks per query over the eight blocks, out of 280 or 36
labels. Slower blocks compare the totals in each of eight blocks.
""", "p99 B/S | p99 B/O | p99 B/D | Slower calls | Ties | Slower labels | Slower blocks",
            ((k, losses(v)) for k, v in cells.items()))

    section("## Largest losses", """
Each entry gives the public label and additional milliseconds in parentheses.
Label sums all eight differences for a query. Call uses one matched pair.
Both columns select the largest signed difference among all observations.
""", "B/S label | B/S call | B/O label | B/O call | B/D label | B/D call",
            ((k, largest(v)) for k, v in cells.items()))

    def parts(pair):
        return " / ".join(f"{x:+.4f}" for x in pair["points"])

    section("## How much of the change came from the focus queries?", """
These retrospective pairs show **focus / rest** in signed percentage points for
COUNT 165 or Mini 16 and 22 together. Add the two values to recover the plotted
change before rounding. Each block uses the same scale for both groups.

For a block with candidate and control totals X and Y, let r = X/Y. Write R
for the eight-block geometric mean and L(t) = (t − 1)/ln(t), with L(1) = 1.
For either group, multiply its signed time difference by 100 L(R)/(8 Y L(r))
and sum over blocks. This works because the two differences sum to X − Y.
Dividing by Y L(r) gives ln(r), whose block average is ln(R). This is one
additive accounting convention. It preserves the original estimator and
cannot isolate causal effects of individual queries on later calls.
""", "O/S | B/S | B/O | B/D",
            ((k, [parts(v[p]) for p in ("OS", "BS", "BO", "BD")]) for k, v in cells.items()))

    def focus_rows(suite, individual=False):
        for k, z in main.items():
            if not k.startswith(suite + "/"):
                continue
            common = [f'{z["share"]:.2%}', f'{z["focus"]:.5f}', f'{z["others"]:.5f}']
            if individual:
                common.extend(doubles((q["gm"], q["omit"])) for q in z["targeted"])
            else:
                common.extend(doubles((cells[k][p]["focus"], cells[k][p]["others"]))
                              for p in ("OS", "BO", "BD"))
            ends = [f"{val:.5f} ({q})" for q, val in z["fewer"]]
            yield k, common + ends + [z["flips"]]

    section("## COUNT influence", """
The share uses total S nanoseconds for public label 165 divided by total S nanoseconds.
The other columns reuse the eight-block estimator on the selected sets. To test
sensitivity, remove each possible label from both arms in every block. Min and max
give the extreme B/S estimates with the omitted label in parentheses. Flips counts
single omissions that move the estimate strictly across one. Deletions only change
the accounting. The recorded execution and the primary results stay intact.
""", "S share | B/S 165 | B/S rest | O/S 165 / rest | B/O 165 / rest | B/D 165 / rest | Min | Max | Flips",
            focus_rows("counts"))

    section("## Mini influence", """
The same calculations use labels 16 and 22 together as the focus. Each solo
column gives B/S on that label alone and B/S with just that label removed.
Min, max and flips cover all 36 possible omissions. Public labels are zero-based
positions in the first block of their own suite.
""", "S share | B/S focus | B/S rest | 16 solo / omit | 22 solo / omit | Min | Max | Flips",
            focus_rows("mini", True))

    def launch(data):
        rows = [data[ARMS[a]] for a in "SOB"]
        def triple(metric):
            return " / ".join(f"{metric(r):.2f}" for r in rows)
        return [triple(lambda r:r["startup_ns"]["p50"] / 1e6),
                triple(lambda r:r["process_wall_ns"]["p50"] / 1e6),
                triple(lambda r:r["lifecycle_qps"]),
                f'{rows[2]["lifecycle_qps"] / rows[0]["lifecycle_qps"] - 1:+.2%}',
                triple(lambda r:r["max_rss_B"] / 2**20)]

    section("## Process lifecycle", """
Triples list **S / O / B**. Readiness and process wall use the fourth sorted
observation among eight. Process wall includes launch, open, both passes,
checks, collection, export and shutdown. Lifecycle queries/s divides all calls
in both passes by total process seconds across the eight launches. RSS is the
largest individual process peak among eight runs. The process fields come from
the summary and cannot be recovered from per-query clocks alone.
""", "Ready ms | Wall ms | Lifecycle queries/s | B vs S | Peak RSS MiB",
            ((k, launch(processes[k])) for k in sorted(processes)))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--summary", type=Path, required=True)
    ap.add_argument("--pairs", type=Path, required=True)
    action = ap.add_mutually_exclusive_group(required=True)
    action.add_argument("--output", type=Path, help="new directory for generated files")
    action.add_argument("--check", action="store_true", help="compare with this directory")
    args = ap.parse_args()
    cells, processes = load(args.summary, args.pairs)
    outputs = {"RESULTS.md":report(cells, processes), "screen.svg":chart(cells)}
    if args.output:
        args.output.mkdir()
    for key, content in outputs.items():
        raw = content.encode("utf-8")
        if args.check:
            if (HERE / key).read_bytes() != raw:
                raise SystemExit("replay differs in " + key)
        else:
            (args.output / key).write_bytes(raw)
    print("16 cells, 192 contrasts, 30,336 single omissions, 64 process groups")


if __name__ == "__main__":
    main()
