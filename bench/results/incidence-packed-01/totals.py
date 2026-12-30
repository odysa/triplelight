"""Paper-table inputs derived from the independently checked disaggregated rows."""

import csv
from evidence import DATA, csv_bytes, require


def read(name):
    with (DATA / (name + ".csv")).open("r", encoding="ascii", newline="") as handle:
        return list(csv.DictReader(handle))


def reports():
    groups = read("timing")
    counted = ("guard_ns", "joint_ns", "delta_ns", "wins", "ties", "losses", "saved_ns", "added_ns")
    sums = {}
    for name in dict.fromkeys(x["cohort"] for x in groups):
        part = [r for r in groups if r["cohort"] == name]
        require(len(part) == 4 and len({(r["predicates"], r["n"]) for r in part}) == 1, "cohorts")
        sums[name] = [int(part[0][k]) for k in ("predicates", "n")]
        sums[name].extend(sum(int(r[k]) for r in part) for k in counted)
    for partition in (("few_labels", "mixed", "many_labels"), ("smaller", "large")):
        require(
            sums["all"] == list(map(sum, zip(*(sums[k] for k in partition), strict=True))),
            "margins",
        )

    workers = read("clocks")
    stages = []
    for arm in ("guard", "joint"):
        subset = [row for row in workers if row["job"].endswith(arm)]
        require(len(subset) == 2, "jobs")

        def total(*keys):
            return sum(int(r[k]) for r in subset for k in keys)

        kernels = total("first_kernels_ns", "repeat_kernels_ns")
        other = total("first_other_ns", "repeat_other_ns")
        passes = total("first_pass_ns", "repeat_pass_ns")
        outside = total("outside_passes_ns")
        processes = total("worker_ns")
        require(kernels + other == passes and passes + outside == processes, "timers")
        require(kernels == sums["all"][2 + (arm == "joint")], "kernel census")
        stages.append((kernels, other, passes, outside, processes))
    times = zip(
        ("kernels", "other_in_pass", "passes", "outside_pass", "processes"), *stages, strict=True
    )
    return {
        "cohorts": csv_bytes(
            "cohort predicates n " + " ".join(counted), [(k, *v) for k, v in sums.items()]
        ),
        "elapsed": csv_bytes(
            "scope guard_ns joint_ns delta_ns", [(s, g, j, j - g) for s, g, j in times]
        ),
    }
