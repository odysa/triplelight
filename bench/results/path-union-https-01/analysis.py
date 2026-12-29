"""Paired effects. Publish complete slower-case lists for every registered stratum."""

from math import isclose

from binding_io import require
from validate import predictions, strict_checks


def effects(b, results):
    rows = []
    rates = b.measures["rates"]
    for family, section in sorted(results.items()):
        for panel, window in sorted(section["timing"].items()):
            api, phase = panel.split("_")
            names = sorted(window["cases"])
            groups = window["strata"]
            require(sorted(q for row in groups.values() for q in row["queries"]) == names, "partition")
            for label, row in sorted(groups.items()):
                cases = sorted(row["queries"])
                for clock, readings in sorted(row["clocks"].items()):
                    for comparison, ratio in sorted(readings["ratio"].items()):
                        ref, arm = comparison.split("_over_")
                        slower, lost = [], 0
                        sums = {ref: [0] * 8, arm: [0] * 8}
                        for case in cases:
                            cell = window["cases"][case]["clocks"][clock]
                            parts = cell["block_totals_ns"]
                            factor, _, loss, count = rates(parts[ref], parts[arm])
                            require(isclose(float(factor), cell["ratio"][comparison]["gm"], rel_tol=4e-15),
                                    "per-query ratio")
                            if loss:
                                slower.append(case)
                            lost += count
                            for side in sums:
                                sums[side] = [x + y for x, y in zip(sums[side], parts[side], strict=True)]
                        require(sums[ref] == readings["block_totals_ns"][ref]
                                and sums[arm] == readings["block_totals_ns"][arm], "stratum totals")
                        gm, change, loss, blocks = rates(sums[ref], sums[arm])
                        require(isclose(float(gm), ratio["gm"], rel_tol=4e-15), "stratum ratio")
                        rows.append([family, api, phase, ref, arm, clock, label, len(cases), sum(sums[ref]),
                                     sum(sums[arm]), f"{gm:.9f}", f"{change:+.6f}", loss, blocks, lost,
                                     len(slower), ",".join(slower) or "-"])
    return b.measures["tsv"](
        "profile api pass ref arm clock group cases ref_ns arm_ns ref_over_arm_gm change_pct loss "
        "slower_blocks slower_requests slower_cases slower_case_names", rows)


def derive(b, data, report):
    corrected, scores = predictions(b, report)
    args = (data,) if b.pair == "KG" else (data, corrected)
    _, files = b.measures["tables"](*args)
    files["strata.tsv"] = effects(b, report["results"])
    files["predictions.json"] = b.p.wire(scores)
    files.update(strict_checks(b, data))
    return files
