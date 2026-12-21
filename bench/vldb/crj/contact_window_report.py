"""Verify and render local CRJ ownership and cursor lifetime measurements."""

import argparse
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from statistics import median

from contact_activation_report import comparisons, latencies, quantile
import contact_admission as order
import contact_interleave as adjacent
from contact_demo import checksum, require, shape_bounds
from contact_report import table
from contact_rent_report import failures
from contact_rent_yago import read
import contact_window as window
import contact_yago_metrics as metrics
import contact_yago_timing as timing

DIGESTS = {
    "ledger": "cc501b8f92abeadf139a43a1f5984beb40f512e5bcc65fb86dbd77cd756207e5",
    "degrees": "23c17c3c0cf886e5e3344341133e6a6403ce6184d57a2b8f9a2cc0b8b211d265",
    "times": "c730d22ce2b1a3d807346dbfdb536423b1ee622aecfa704e5f7902e1123d7d41",
    "grid": "1a3622503f38377e48346851d3dd749d8f41bd49fe7c29bdd26e219c470c44d2",
    "validation": "afb2f796bb271fa5405f1d53850da6f819d72ae256b0f778f81c6d0c434e13f9",
    "paired": "afb04deadf525ecc3fcb6d2b14377bebfd21cbb121baa421e8c1759842b7e217",
}
OUTCOMES = "Mode Plan Sweep Attempts Typed Memory Timeout Memory-labels Timeout-labels".split()


def receipt(root, key):
    path = root / (key + ".json.gz")
    require(checksum(path.read_bytes()) == DIGESTS[key], "changed archive")
    return read(path)


def peak(data):
    by_key = defaultdict(dict)
    for r in data["rows"]:
        if r["status"] == "ok" and r["factor_path"] and r["mode"] == "ids" and r["call"] == 0:
            by_key[r["name"], r["sweep"]][r["plan"]] = r["dispatch_path"][0]
    for panel, names in metrics.panels(data).items():
        for sweep in ("row", "column"):
            common = [
                x
                for (label, side), x in by_key.items()
                if label in names and side == sweep and len(x) == len(window.ARMS)
            ]
            for plan in window.ARMS:
                measured = [x[plan] for x in common]
                ratios = [x["contact-retire"]["peak_bytes"] / x[plan]["peak_bytes"] for x in common]
                yield (
                    panel,
                    sweep,
                    plan,
                    len(common),
                    max(d["peak_bytes"] for d in measured),
                    sum(d.get("window_resumed", 0) for d in measured),
                    sum(d.get("window_released", 0) for d in measured),
                    f"{median(ratios):.3f}",
                    sum(r < 1 for r in ratios),
                    f"{min(ratios):.3f}",
                )


def pressure(data):
    by_key = defaultdict(list)
    for r in data["rows"]:
        by_key[r["name"], r["sweep"], r["plan"]].append(r)
    for label, sweep, plan in sorted(by_key):
        rows = by_key[label, sweep, plan]
        first = next(r for r in rows if r["mode"] == "ids" and not r["call"])
        d = next(iter(first["dispatch_path"]), {})
        counts = Counter(r["status"] for r in rows)
        yield (
            label,
            sweep,
            plan,
            counts["ok"],
            len(rows),
            counts["memory_limit"],
            counts["timeout"],
            first["status"],
            *(d.get(k, "—") for k in ("peak_bytes", "events", "pairs", "window_resumed")),
        )


def degree_times(data):
    groups = defaultdict(list)
    successful = Counter()
    for r in data["rows"]:
        groups[r["mode"], r["sweep"], r["plan"]].append(r)
        if r["status"] == "ok":
            successful[r["mode"], r["sweep"], r["name"], r["call"]] += 1
    for (mode, sweep, plan), rows in groups.items():
        shared = [
            r for r in rows if successful[mode, sweep, r["name"], r["call"]] == len(window.ARMS)
        ]
        complete = sum(r["status"] == "ok" for r in rows)
        wall = sum(r["wall_ns"] for r in rows)
        clocks = [r[mode + "_ns"] for r in shared]
        yield (
            mode,
            sweep,
            plan,
            complete,
            len(rows),
            len(shared),
            f"{complete * 1e9 / wall:.2f}",
            *(f"{quantile(clocks, p):.3f}" if clocks else "—" for p in (50, 95, 99)),
        )


def ownership(data):
    work = defaultdict(dict)
    for r in data["rows"]:
        k = r["name"], r["frame"], r["sweep"]
        state = work[k]
        if r["status"] == "ok":
            state[r["arm"]] = r["dispatch"][0]
    for (name, frame, sweep), state in work.items():
        events = next((d["events"] for d in state.values()), None)
        optimum = shape_bounds(name)
        restore = state.get("contact-restore", {})
        yield (
            name,
            frame,
            sweep,
            optimum,
            events or "—",
            f"{events / optimum:.4f}" if events is not None else "—",
            *(state.get(arm, {}).get("pairs", "—") for arm in order.ARMS),
            *(
                restore.get(k, "—")
                for k in (
                    "history_nominations",
                    "history_promotions",
                    "history_assignments",
                    "history_retired",
                )
            ),
        )


def report(root):
    diagnostic, expanded, times, grid = (
        receipt(root, k) for k in ("ledger", "degrees", "times", "grid")
    )
    results = window.verify(diagnostic)
    degree = window.verify(expanded, diagnostic)
    paired = receipt(root, "paired")
    adjacent_results = adjacent.verify(paired, diagnostic)
    warm = timing.verify(times, diagnostic, window.PANEL)
    trials = list(metrics.trials(times, metrics.panels(diagnostic), window.ARMS))
    matrix = order.verify(grid)
    validation = receipt(root, "validation")
    pilot = order.verify(validation, order.SMOKE)
    for key in ("binaries", "source", "tree", "compiler"):
        require(
            grid["meta"][key] == validation["meta"][key] == diagnostic["meta"][key],
            "different synthetic worker",
        )
    print("# Retaining reachability evidence across representation changes\n")
    print(f"Local worker `{order.SOURCE}`. All six archives include request-level results.")
    print("No filesystem cache flush or CPU reservation was used. The original clocks")
    print("and every timeout and budget refusal remain in the archives.\n")
    table("Archive SHA-256".split(), [(k + ".json.gz", v) for k, v in DIGESTS.items()])
    print("\n## Compact YAGO, 299,694 triples\n")
    print(
        f"Typed results on {results.get('ok', 0):,} of {sum(results.values()):,} diagnostic attempts"
    )
    print(f"and {warm.get('ok', 0):,} of {sum(warm.values()):,} warm attempts including warmups.")
    print("Both sweeps, both worker surfaces and all unsupported labels are retained.\n")
    table(OUTCOMES, metrics.outcomes(diagnostic, window.PANEL))
    print("\n### Peak reservation on matched queries\n")
    print("The first embedded attempt on each active label must finish on all five plans.")
    print("Peak is the largest path charge in bytes. Resumed counts restored row cursors.")
    print("Released sums initial row table refunds. Ratios divide the linked peak for each")
    print("query by its corresponding plan peak. A loss means a higher charge.\n")
    table(
        "Panel Sweep Plan Labels Peak-B Resumed Released-B Median Losses Worst".split(),
        peak(diagnostic),
    )
    print("\n### Warm measurements\n")
    print("Percentiles use the common completed labels in milliseconds. Rate divides correct")
    print("answers by wall seconds for every timed attempt. Warmups are excluded.\n")
    table(
        "Panel Mode Sweep Plan Attempts Typed Common Rate p50 p95 p99".split(),
        metrics.latency(trials),
    )
    print("\nEach ratio divides the left median by the right median over four calls on one")
    print("label and block. Blocks show geometric means. A loss means the right was slower.\n")
    table(
        "Panel Mode Sweep Left Right Block0 Block1 Losses Total Worst Label/block".split(),
        metrics.contrasts(trials, window.ARMS, tuple(combinations(window.ARMS, 2))),
    )
    print("\n### Adjacent paired follow-up\n")
    print(
        f"Typed results on {adjacent_results.get('ok', 0):,} of {sum(adjacent_results.values()):,} attempts including warmups."
    )
    print("This follow-up was chosen after seeing variation between the previous blocks.")
    print("Each candidate has a separate Retire control. Each pair remains resident.")
    print("Requests are serial and each label receives ABBA or BAAB timing in each block.")
    print("The second block reverses label order, treatment order and store assignment.\n")
    print("Rates and times show Retire/candidate. Rates count typed answers per timed")
    print("wall second. Times in ms use pairs that finished without worker restarts.")
    print("Matched counts label-blocks. Block ratios are geometric means of each label's")
    print("two-call Retire median divided by its candidate median. Losses count ratios")
    print("below one. Both counts losses in both blocks on the common label set.\n")
    table(
        "Panel Mode Sweep Candidate Matched Rate p50 p95 p99 Block0 Block1 Losses Both Worst Label/block".split(),
        adjacent.contrasts(paired, metrics.panels(diagnostic)),
    )
    print("\n## Endpoint degree products\n")
    print(f"Typed results on {degree.get('ok', 0)} of {sum(degree.values())} attempts at 128 MiB.")
    print("A completed result must match the prior 128 or 256 MiB control, including")
    print("the ordered demand, event and verdict digest. COUNT incorporates both degrees.\n")
    table(
        "Label Sources Targets Cells Reachable COUNT".split(),
        [
            (
                r["name"],
                r["sources"],
                r["targets"],
                r["sources"] * r["targets"],
                r["distinct"],
                r["scalar"],
            )
            for r in expanded["meta"]["requests"]
        ],
    )
    print("\nThe last five columns show only the first embedded attempt. A stopped attempt")
    print("can retain a partial path receipt, never a scalar answer.\n")
    table(
        "Label Sweep Plan Typed Attempts Memory Timeout First Peak-B Events Visits Resumed".split(),
        pressure(expanded),
    )
    print("\nDiagnostic mode records proofs. Rate uses every scheduled request. Times")
    print("in milliseconds use only requests completed by all plans. With at most")
    print("16 matched requests per row, both tail percentiles equal the maximum.\n")
    table(
        "Mode Sweep Plan Typed Attempts Common Rate p50 p95 p99".split(),
        degree_times(expanded),
    )
    print("\n## Compressed generated stores\n")
    passed = sum(v.get("ok", 0) for v in pilot["statuses"].values())
    print(f"The separate validation batch completed {passed} of {pilot['attempts']} requests.")
    print("Those requests are excluded from every timing and completion comparison below.")
    print(f"All {matrix['attempts']:,} attempts used adaptive blocks and POS sharing enabled.")
    print("The panel rotates the starting plan. The two calls share a worker. Dashes in")
    print("the work table indicate that the plan did not finish on that cell.\n")
    table(
        [*(p.removeprefix("contact-") for p in order.ARMS), "Matched"],
        [(*k.split("/"), v) for k, v in sorted(matrix["matched"].items())],
    )
    print("\n### Paid events and explicit visits\n")
    print("OPT is the arbitrary-meeting offline event price. Successful plans share")
    print("the observed event count. The final four columns describe Restore at the")
    print("conversion boundary. Retired counts proposals retained from closed columns.\n")
    table(
        "Shape Frame Sweep OPT Events Ratio Retire Switch Rent Paid Replay Full Restore Recover Proposed Promoted Owned Retired".split(),
        ownership(grid),
    )
    print("\n### Timing and failures\n")
    print("Common counts calls completed by all eight plans. Percentiles use those calls")
    print("and are in ms. Rate includes unsuccessful calls in total wall time.\n")
    table(
        "Mode Call Plan Total Typed Failed Rate Common p50 p95 p99 Scheduler-p50 Scheduler-p95".split(),
        latencies(grid["rows"], order.ARMS),
    )
    for candidate in ("contact-restore", "contact-full", "contact-recover"):
        print(f"\nTime ratios divide {candidate} by each listed control using matched complete")
        print("calls. Slower counts ratios above one. Recovered and lost compare completion.\n")
        table(
            "Mode Control Recovered Lost Matched Slower Median Worst".split(),
            comparisons(grid["rows"], order.ARMS, candidate),
        )
    print("\nFailures include the full shape, sweep, mode and repeat in the raw ledger.\n")
    table("Shape Frame Sweep Plan Surface Status Attempts".split(), failures(grid["rows"]))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    report(parser.parse_args().root)
