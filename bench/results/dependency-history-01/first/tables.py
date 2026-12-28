"""Tabulate the paired analysis. Write strict losses with both original clocks."""

from contextlib import ExitStack
import csv
import gzip
import io
from itertools import product
from statistics import median

from analysis import BLOCKS, PAIRS, geometric, labels, matrix, panel_ratios
from readings import APIS, ARMS, FAMILIES, FORMS, check

CELL = "family form api pass "
RATIOS = ("candidate reference panels paired_calls total_ratio p50_ratio p95_ratio "
          "p99_ratio slower_blocks slower_calls slower_panels worst_panel max_median ")
COUNTERS = "rows sources targets pairs events seeks edges rounds"
HEADERS = {
    "primary": CELL + RATIOS + "cell_pass joint_pass",
    "contrasts": CELL + RATIOS + "thresholds_met primary "
                 "omit_block_min omit_block_max omit_mirror_min omit_mirror_max "
                 "omit_transition_min omit_transition_max",
    "latency": CELL + "arm panels total_ns p50_ns p95_ns p99_ns",
    "throughput": "api arm sessions assigned ok query_qps session_qps peak_rss_bytes",
    "work": "family form arm panels " + COUNTERS + " max_peak_bytes",
    "panel_ratios": CELL + "candidate reference query slower_blocks median_ratio "
                    + " ".join(f"b{b}" for b in BLOCKS),
    "losses": CELL + "candidate reference query block candidate_ns reference_ns delta_ns ratio",
}
COMPRESSED = {"losses", "panel_ratios"}


def path(folder, name):
    return folder / (name + (".tsv.gz" if name in COMPRESSED else ".tsv"))


def writer(stack, folder, name):
    raw = stack.enter_context(path(folder, name).open("xb"))
    if name in COMPRESSED:
        raw = stack.enter_context(gzip.GzipFile(filename="", mode="wb", mtime=0, fileobj=raw))
    stream = stack.enter_context(io.TextIOWrapper(raw, encoding="ascii", newline=""))
    table = csv.writer(stream, delimiter="\t", lineterminator="\n")
    header = HEADERS[name].split()
    table.writerow(header)

    def append(*fields):
        check(len(fields) == len(header), name)
        table.writerow(format(v, ".9g") if isinstance(v, float) else v for v in fields)

    return append


def omissions(cases, names, left, right, blocks):
    values = [v[0] for v in blocks]
    single = [geometric(v for j, v in enumerate(values) if j != i) for i in BLOCKS]
    mirror = [geometric(v for j, v in enumerate(values) if j not in (i, 7 - i))
              for i in range(4)]
    # Drop all actions of one represented change, preserving both paired arms.
    transitions = [cases[k[2:]]["transition"] for k in names]
    ratios = []
    for t in sorted(set(transitions)):
        omit = [j for j, u in enumerate(transitions) if u == t]
        ratios.append(geometric((sum(x) - sum(x[j] for j in omit)) /
                                (sum(y) - sum(y[j] for j in omit))
                                for x, y in zip(left, right, strict=True)))
    return (min(single), max(single), min(mirror), max(mirror), min(ratios), max(ratios))


def summaries(out, diagnostics, study):
    for api, arm in product(APIS, ARMS):
        r = study["rates"][api + arm]
        out["throughput"](api, arm, 8, 3792, 3792, r["native_qps"], r["wrapper_qps"], r["peak"])
    for family, form, arm in product(FAMILIES, FORMS, "PMS" if diagnostics else ""):
        rows = [r for (a, k), r in diagnostics.items()
                if a == arm and k.startswith(f"{form}-{family}-")]
        out["work"](family, form, arm, len(rows),
                    *(sum(r[k] for r in rows) for k in COUNTERS.split()),
                    max(r["peak_bytes"] for r in rows))
    for key, measures in study["absolute"].items():
        group = key.split("/")
        for arm in ARMS:
            out["latency"](*group, arm, FAMILIES[group[0]][1], *measures[arm])


def contrast(out, cases, clocks, decisions, key, record):
    family, form, api, p, pair = key.split("/")
    a, b = pair
    names = labels(cases, family, form)
    left, right = (matrix(clocks, api, arm, int(p), names) for arm in pair)
    group = family, form, api, p, a, b
    n = record["n"]
    summary = (*group, n, 8 * n, *record["speed"], record["loss_blocks"], record["slow"],
               record["loss"], record["worst"], record["max"], int(record["passed"]))
    primary = family == "review" and pair in PAIRS
    if primary:
        out["primary"](*summary, int(decisions[f"{form}/{pair}"]))
    out["contrasts"](*summary, int(primary), *omissions(cases, names, left, right, record["blocks"]))
    losses = 0
    ties = 0
    for j, (label, ratios) in enumerate(zip(names, panel_ratios(left, right), strict=True)):
        out["panel_ratios"](*group, label, sum(v > 1 for v in ratios), median(ratios), *ratios)
        for block, ratio in enumerate(ratios):
            x, y = left[block][j], right[block][j]
            if x > y:
                out["losses"](*group, label, block, x, y, x - y, ratio)
                losses += 1
            elif x == y:
                ties += 1
    check(losses == record["slow"], key)
    return losses, ties


def export(folder, cases, diagnostics, clocks, study):
    folder.mkdir()
    with ExitStack() as stack:
        out = {name: writer(stack, folder, name) for name in HEADERS}
        summaries(out, diagnostics, study)
        counts = [contrast(out, cases, clocks, study["primary"], key, row)
                  for key, row in study["contrasts"].items()]
    losses, ties = (sum(col) for col in zip(*counts))
    check(2 * losses + ties == 3 * len(clocks), "ordered comparisons")
    return losses, ties // 2
