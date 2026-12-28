"""Publish totals, omissions, tails and signed comparisons for every paired observation."""

from contextlib import ExitStack
import csv
import gzip
import io
from itertools import combinations, product

from criteria import EXCESS, FOLDS, TERMS, matrices
from observations import APIS, ARMS, BLOCKS, COUNTERS, FAMILIES, FORMS, check

CELL = "family forms api pass "
ARM = CELL + "arm "
CLOCKS = "sum_ns p50_ns p95_ns p99_ns"
HEADERS = {
    "gates": CELL + "primary panels N_direct M_direct N_held M_held M_vs_N M_stock_choice "
                    "M_average_vs_choice M_direct_omit_min M_direct_omit_max cell_pass joint_pass",
    "margins": ARM + "metric entries slower_calls ratio min_median median max_median "
                     "above_150 below_two_thirds omit_07 omit_16 omit_25 omit_34",
    "latency": ARM + "form panels " + CLOCKS + " sum_ratio p50_ratio p95_ratio p99_ratio "
                     "slower_blocks slower_calls slower_panels above_150 above_200 worst max_median",
    "ledger": ARM + "panel block D_ns I_ns N_D_ns N_I_ns selected N_selected D_minus_I "
                    "held stock_D stock_I primary_spelling stock_choice average_vs_choice",
    "folds": ARM + "panel fold D_ns I_ns N_selected_ns worst_ns ratio within_110",
    "usability": ARM + "omitted n histories within_100 within_105 within_110 within_125 "
                       "within_150 within_200 history_110 pooled p50 p95 p99 max",
    "deadlines": ARM + "budget_us both inverse_only direct_only neither",
    "throughput": "api arm sessions assigned query_qps session_qps peak_rss_bytes " + CLOCKS,
    "work": "family form arm panels " + " ".join(COUNTERS[:-1]) + " max_peak_bytes",
}
COMPRESSED = {"ledger", "folds"}


def path(folder, name):
    return folder / (name + (".tsv.gz" if name in COMPRESSED else ".tsv"))


def writer(stack, folder, name):
    raw = stack.enter_context(path(folder, name).open("xb"))
    if name in COMPRESSED:
        raw = stack.enter_context(gzip.GzipFile(filename="", mode="wb", mtime=0, compresslevel=6, fileobj=raw))
    stream = stack.enter_context(io.TextIOWrapper(raw, encoding="ascii", newline=""))
    table = csv.writer(stream, delimiter="\t", lineterminator="\n")
    header = HEADERS[name].split()
    table.writerow(header)

    def append(*fields):
        check(len(fields) == len(header), name)
        table.writerow(format(v, ".9g") if isinstance(v, float) else v for v in fields)

    return append


def sign(a, b):
    return (a > b) - (a < b)


def ledger(out, prefix, names, current, stock, training, baseline):
    # Reconstruct each comparison directly from the four raw times and two choices.
    totals = [0] * 7
    for j, name in enumerate(names):
        for b in BLOCKS:
            d, i = (g[j][b] for g in current)
            x, y = (g[j][b] for g in stock)
            own, incumbent = training[b][j], baseline[b][j]
            fast, slow = (i, d) if own else (d, i)
            preferred = y if incumbent else x
            signs = (sign(d, i), sign(slow, fast), sign(d, x), sign(i, y),
                     sign(d, preferred), sign(i if incumbent else d, preferred),
                     sign(d + i, 2 * preferred))
            out["ledger"](*prefix, name, b, d, i, x, y, own, incumbent, *signs)
            for h, v in enumerate(signs):
                totals[h] += v > 0
        for k, (a, b) in enumerate(FOLDS):
            direct, inverse = (g[j][a] + g[j][b] for g in current)
            chosen = stock[baseline[a][j]][j]
            target = chosen[a] + chosen[b]
            worst = max(direct, inverse)
            out["folds"](*prefix, name, k, direct, inverse, target, worst,
                         worst / target, int(10 * worst <= 11 * target))
    return totals


def measures(out, prefix, names, forms, row, losses):
    n = len(names)
    d, h, x, y, p, c, a = losses
    for term, loss in zip(TERMS, [d, h, x + y, p, c, a], strict=True):
        m = row[term]
        check(loss == sum(m["liability"]), "signed comparison count")
        entries = n * 8 * (2 if term == "vs_stock" else 1)
        out["margins"](*prefix, term, entries, loss, m["r"], m["min"], m["median"], m["max"],
                       m["above150"], m["below067"], *m["omission"])
    for form, loss in zip(forms, (x, y), strict=True):
        r = row["dist"][form]
        check(loss == r["slow"], "same-form losses")
        out["latency"](*prefix, form, n, *r["ns"], *r["speed"], r["loss_blocks"], loss, r["loss"],
                       r["n_above_150"], r["n_above_200"], r["worst"], r["max"])
    robust = row["robustness"]
    for idx, summary in enumerate([robust["full"], *robust["omitted"]]):
        omitted = "-" if idx == 0 else str(idx - 1)
        out["usability"](*prefix, omitted, summary["n"], summary["histories"],
                         *(summary["within"][str(b)] for b in EXCESS), summary["history_110"],
                         *(summary[k] for k in ("pooled", "p50", "p95", "p99", "max")))
    for us, counts in robust["deadline_us"].items():
        out["deadlines"](*prefix, us, *counts)


def cell(out, key, group, clocks, joint):
    family, forms, api, repeat = key.split("/")
    names, arms = group["cases"], group["arms"]
    prefix = family, forms, api, repeat
    n, m = arms["N"], arms["M"]
    primary = family == "review" and forms == "ti"
    omit = m["direct"]["omission"]
    out["gates"](*prefix, int(primary), len(names), n["direct"]["r"], m["direct"]["r"],
                 n["held"]["r"], m["held"]["r"], m["vs_stock"]["r"], m["stock_choice"]["r"],
                 m["average_vs_choice"]["r"], min(omit), max(omit), int(group["passed"]),
                 int(joint) if primary else "-")
    data = matrices(clocks, names, forms, api, int(repeat))
    for arm, row in arms.items():
        labels = *prefix, arm
        losses = ledger(out, labels, names, data[arm], data["N"], row["training"], n["training"])
        measures(out, labels, names, forms, row, losses)


def export(folder, counters, clocks, study):
    folder.mkdir()
    with ExitStack() as stack:
        out = {name: writer(stack, folder, name) for name in HEADERS}
        for api, arm in product(APIS, ARMS):
            r = study["rates"][api + arm]
            out["throughput"](api, arm, 8, 7584, r["native_qps"], r["wrapper_qps"],
                              r["peak"], *r["ns"])
        for family, form, arm in product(FAMILIES, FORMS, ARMS[1:]):
            rows = [r for k, r in counters.items() if k.startswith(f"{arm}-{form}-{family}-")]
            check(len(rows) == FAMILIES[family][1], "work denominator")
            out["work"](family, form, arm, len(rows),
                        *(sum(r[k] for r in rows) for k in COUNTERS[:-1]),
                        max(r["peak_bytes"] for r in rows))
        for key, group in study["group"].items():
            cell(out, key, group, clocks, study["gate"])


def expand(path, clocks):
    """Optional exhaustive strict losses for all 28 unordered policy pairs per question."""
    labels = sorted({(api, p, k) for api, _, p, k in clocks})
    losses = ties = 0
    with path.open("xb") as f, gzip.GzipFile(filename="", fileobj=f, mode="wb",
                                            mtime=0, compresslevel=4) as z:
        z.write(b"api\tpass\tquery\tblock\tslower\tfaster\tslower_ns\tfaster_ns\tdelta_ns\n")
        for api, p, k in labels:
            for a, b in combinations(ARMS, 2):
                for j, (x, y) in enumerate(zip(clocks[api, a, p, k], clocks[api, b, p, k])):
                    if x == y:
                        ties += 1
                        continue
                    slow, fast = (a, b) if x > y else (b, a)
                    text = f"{api}\t{p}\t{k}\t{j}\t{slow}\t{fast}\t{max(x,y)}\t{min(x,y)}\t{abs(x-y)}\n"
                    z.write(text.encode("ascii"))
                    losses += 1
    check(losses + ties == 424704, "pair count")
    return losses, ties
