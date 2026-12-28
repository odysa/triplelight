"""Verify grouped arithmetic and reproduce the public tables. Standard library only."""

import json
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from runs import plan

HERE = Path(__file__).resolve().parent

NAMES = {"rust": "Embedded Rust IDs", "http": "HTTP"}
RESCUE = {"rust": 2369725, "http": 2007742}
FLAGS = (
    "omissions_positive",
    "both_orders_positive",
    "primer_uniform_direction",
    "pooled_blocks_positive",
    "all_active_faster",
    "path_over_primer_positive",
    "path_minus_repeat_positive",
    "four_probes_positive",
)
FILES = ("mean_peak_worker_mib", "mean_peak_helper_kib")
FINE = (
    "bgp",
    "child",
    "delay",
    "helper",
    "path_wall",
    "repeat",
    "tail",
    "path_cpu",
    "helper_cpu",
    "worker_cpu",
    "host_cpu",
    "host_io",
    "host_memory",
)
COARSE = ("startup", "outer", "elapsed", "envelope")
ASSERTIONS = (
    "calibrated_both",
    "common_pre_spo",
    "common_spo_union",
    "worker_bytes_reconciled",
    "helper_bytes_reconciled",
    "placebo_not_newly_observed",
    "balanced_ordinal_design",
)


def require(x, reason):
    if not x:
        raise ValueError(reason)


def exact(d, names):
    require(type(d) is dict and set(d) == set(names), "field inventory")


def integer(n, minimum=0, maximum=10**7):
    require(type(n) is int and minimum <= n <= maximum, "integer range")
    return n


def unique(items):
    data = dict(items)
    require(len(data) == len(items), "duplicate field")
    return data


def read():
    return json.loads((HERE / "facts.json").read_text(encoding="utf8"), object_pairs_hook=unique)


def fields(d, keys):
    exact(d, keys)
    for x in d.values():
        integer(x)


def verify(data):
    exact(
        data,
        (
            *ASSERTIONS,
            "layout",
            "page_bytes",
            "pages",
            "single_runs",
            "double_runs",
            "all_spo_pages",
            "other_active_pages",
            "interfaces",
        ),
    )
    require(data["layout"] == "external-warmth-v1", "schema")
    require(all(data[k] is True for k in ASSERTIONS), "missing holder check")
    for field, n in (
        ("page_bytes", 4096),
        ("pages", 45),
        ("all_spo_pages", 60),
        ("single_runs", 17),
        ("double_runs", 14),
        ("other_active_pages", 0),
    ):
        require(integer(data[field]) == n, "page profile")
    require(data["single_runs"] + 2 * data["double_runs"] == data["pages"], "run total")
    exact(data["interfaces"], NAMES)
    for group in data["interfaces"].values():
        exact(group, ("labels", "cohorts", "coverage", "observations"))
        coverage = group["coverage"]
        exact(coverage, ("test", "calibrate"))
        for k, n in (("calibrate", 3), ("test", 16)):
            fields(coverage[k], ("ok", "jena", "supplement"))
            require(coverage[k] == dict(ok=5 * n, jena=4 * n, supplement=n), "coverage")
        obs = group["observations"]
        exact(obs, (*FLAGS, "geo_b_over_n_permille"))
        integer(obs["geo_b_over_n_permille"], 1)
        require(all(type(obs[k]) is bool for k in FLAGS), "incomplete checks")
        exact(group["labels"], "NSOB")
        for arm in group["labels"].values():
            fields(arm, ("n", "path", "primer"))
            require(arm["n"] == 4 and min(arm.values()) > 0, "arm means")
        exact(group["cohorts"], ("active", "placebo"))
        for k, v in group["cohorts"].items():
            exact(v, (*FILES, "n", "mean_10us", "mean_ms", "total_pages"))
            for f in FILES:
                integer(v[f], 1)
            require(integer(v["n"]) == 8, "exposure count")
            fields(v["mean_10us"], FINE)
            fields(v["mean_ms"], COARSE)
            fields(
                v["total_pages"],
                ("spo", "dictionary", "reads", "primer_reads", "bgp_reads", "repeat_reads"),
            )
            t = v["total_pages"]
            require(
                t["spo"] == 8 * (60 if k == "placebo" else 15)
                and t["reads"] == t["spo"] + t["dictionary"]
                and t["repeat_reads"] == 0
                and v["mean_10us"]["host_memory"] == 0,
                "read accounting",
            )
            fine, coarse = v["mean_10us"], v["mean_ms"]
            require(
                0 < fine["child"] <= fine["helper"] <= 150000 and fine["delay"] <= 1000,
                "helper bounds",
            )
            require(
                0 < coarse["startup"] < coarse["elapsed"] <= coarse["outer"] <= coarse["envelope"],
                "clock nesting",
            )
            require(coarse["elapsed"] - coarse["startup"] >= 2000, "waiting interval")


def derive(data, api):
    group = data["interfaces"][api]
    means = group["labels"]
    observations = group["observations"]
    n, s, o, b = [means[k]["path"] for k in "NSOB"]
    score, nodes = plan(data["single_runs"], data["double_runs"], 2)
    primary = n - b
    pooled = (n - s + o - b) / 2
    # The published means err by <= half a unit. Each difference errs by <= one.
    lo, hi = 10000 * (primary - 1), 10000 * (primary + 1)
    require(lo >= RESCUE[api] or hi < RESCUE[api], "insufficient threshold precision")
    passed = lo >= RESCUE[api] and observations["omissions_positive"]
    cohorts = {}
    for name, arms in (("placebo", "NO"), ("active", "SB")):
        v = group["cohorts"][name]
        row = {k: x / 100 for k, x in v["mean_10us"].items()}
        row.update(v["mean_ms"])
        row.update({k: sum(means[a][k] for a in arms) / 200 for k in ("primer", "path")})
        row["probes"] = sum(row[k] for k in ("path", "bgp", "repeat", "tail"))
        row["whole"] = row["probes"] + row["primer"]
        row["helper_plus_path"] = row["helper"] + row["path"]
        row["child_plus_path"] = row["child"] + row["path"]
        row["worker_read"] = v["total_pages"]["reads"] / 8
        row["spo"] = v["total_pages"]["spo"] / 8
        row["dictionary"] = v["total_pages"]["dictionary"] / 8
        row["read_including_helper"] = row["worker_read"] + data["pages"]
        for k in ("primer_reads", "bgp_reads", "repeat_reads"):
            row[k] = v["total_pages"][k] / 8
        row["all_reads"] = (
            row["read_including_helper"]
            + row["primer_reads"]
            + row["bgp_reads"]
            + row["repeat_reads"]
        )
        row.update({k: v[k] for k in FILES})
        cohorts[name] = row
    p, a = cohorts["placebo"], cohorts["active"]
    return dict(
        primary=primary / 100,
        pooled=pooled / 100,
        residual=(primary - pooled) / 100,
        excess=(s + o - n - b) / 100,
        lower=lo / 1e6,
        passed=passed,
        cohorts=cohorts,
        ratio=p["path"] / a["path"],
        additional_reads=a["read_including_helper"] - p["worker_read"],
        serial_deficit=a["child_plus_path"] - p["path"],
        required_hidden_pct=100 * (1 - pooled / (100 * a["child"])),
        share=score,
        placement=nodes,
        model_margin=pooled / 100 - float(score) * a["child"],
        curvature_floor=(pooled - 1) / 100,
    )


def row(*items):
    return "| " + " | ".join(str(i) for i in items) + " |"


def yn(v):
    return "yes" if v else "no"


def render(data):
    verify(data)
    calc = {m: derive(data, m) for m in NAMES}
    out = [
        "# Grouped replay",
        "",
        "All duration inputs are rounded group means. Fractional digits in derived means "
        "reflect arithmetic on the rounded inputs. The holder checked block predicates on unrounded records.",
        "",
        row(
            "Interface",
            "Calibration calls",
            "Test calls",
            "Jena tags",
            "Supplement tags",
            "Failures",
        ),
        row("---", "---:", "---:", "---:", "---:", "---:"),
    ]
    for m, label in NAMES.items():
        c = data["interfaces"][m]["coverage"]
        out.append(
            row(
                label,
                c["calibrate"]["ok"],
                c["test"]["ok"],
                sum(x["jena"] for x in c.values()),
                sum(x["supplement"] for x in c.values()),
                0,
            )
        )
    out.extend(
        [
            "",
            "## Prespecified first-path test",
            "",
            row(
                "Interface",
                "Mean N−B, ms",
                "Rounding lower bound, ms",
                "Threshold, ms",
                "Geometric B/N¹",
                "Omissions positive¹",
                "Both orders positive¹",
                "Pass",
            ),
            row("---", "---:", "---:", "---:", "---:", "---", "---", "---"),
        ]
    )
    for m, label in NAMES.items():
        a = calc[m]
        obs = data["interfaces"][m]["observations"]
        out.append(
            row(
                label,
                f"{a['primary']:.2f}",
                f"{a['lower']:.2f}",
                f"{RESCUE[m] / 1e6:.6f}",
                f"{obs['geo_b_over_n_permille'] / 1000:.3f}",
                yn(obs["omissions_positive"]),
                yn(obs["both_orders_positive"]),
                yn(a["passed"]),
            )
        )
    out.extend(
        [
            "",
            "¹ The retained private pairs supply these observations. The pass rule compares "
            "the arithmetic mean and requires all three-block means to be positive. "
            "Execution-order checks are descriptive.",
            "",
            "## Same physical reads within each pair of labels",
            "",
            row(
                "Interface",
                "Pooled gain, ms",
                "Drift bound¹, ms",
                "Ratio of means",
                "Empty-component contrast, ms",
                "Interaction, ms",
                "Every block positive¹",
                "Primer N−B sign uniform¹",
            ),
            row("---", "---:", "---:", "---:", "---:", "---:", "---", "---"),
        ]
    )
    for m, label in NAMES.items():
        a = calc[m]
        obs = data["interfaces"][m]["observations"]
        out.append(
            row(
                label,
                f"{a['pooled']:.3f}",
                f"{a['curvature_floor']:.3f}",
                f"{a['ratio']:.3f}",
                f"{a['residual']:.3f}",
                f"{a['excess']:.2f}",
                yn(obs["pooled_blocks_positive"]),
                yn(obs["primer_uniform_direction"]),
            )
        )
    out.extend(
        [
            "",
            "¹ The drift bound is a sensitivity calculation explained in README.md. "
            "The holder supplied the order and sign checks.",
            "",
            "Eight sessions per column and interface. Positive differences mean lower cost "
            "with active reads. The primer precedes the treatment. Startup and the enclosing "
            "clocks are rounded to whole milliseconds before subtraction.",
            "",
            row(
                "Metric",
                "Rust placebo",
                "Rust active",
                "Difference",
                "HTTP placebo",
                "HTTP active",
                "Difference",
            ),
            row("---", "---:", "---:", "---:", "---:", "---:", "---:"),
        ]
    )
    keys = {
        "primer": "Primer",
        "path": "First path",
        "path_wall": "First path wall",
        "bgp": "First pattern",
        "repeat": "Repeat path",
        "tail": "Repeat pattern",
        "probes": "Four probes",
        "whole": "Five native timers",
        "delay": "Delay beyond two seconds",
        "child": "Helper read phase",
        "helper": "Full helper",
        "path_cpu": "First path worker CPU",
        "helper_cpu": "Helper CPU",
        "worker_cpu": "Worker CPU through last exchange",
        "host_cpu": "Host CPU pressure",
        "host_io": "Host I/O pressure",
        "host_memory": "Host memory pressure",
        "startup": "Startup",
        "elapsed": "Worker bracket",
        "outer": "Service",
        "envelope": "Cold-check envelope",
        "spo": "New SPO pages",
        "dictionary": "New dictionary pages",
        "worker_read": "Worker read pages",
        "read_including_helper": "Worker and helper read pages",
        "primer_reads": "Primer read pages",
        "bgp_reads": "First pattern read pages",
        "repeat_reads": "Repeats read pages",
        "all_reads": "Five exchanges plus helper read pages",
        "mean_peak_worker_mib": "Worker peak, MiB",
        "mean_peak_helper_kib": "Helper peak, KiB",
    }
    for key, label in keys.items():
        values = []
        for m in NAMES:
            p, a = [calc[m]["cohorts"][k][key] for k in ("placebo", "active")]
            values.extend(format(v, ".3f").rstrip("0").rstrip(".") for v in (p, a, p - a))
        unit = "" if "pages" in label or "peak" in label else ", ms"
        out.append(row(label + unit, *values))
    out.extend(
        [
            "",
            "## Cost tests against the placebo worker alone",
            "",
            "These are hypothetical budgets. Every measured treatment used a helper. The trial already "
            "includes the complete helper inside the fixed pause.",
            "",
            row(
                "Interface",
                "Extra read pages",
                "Serial shortfall, ms",
                "Required overlap",
                "Two-lane residual budget, ms",
            ),
            row("---", "---:", "---:", "---:", "---:"),
        ]
    )
    for m, label in NAMES.items():
        a = calc[m]
        out.append(
            row(
                label,
                f"{a['additional_reads']:.3f}",
                f"{a['serial_deficit']:.3f}",
                f"{a['required_hidden_pct']:.1f}%",
                f"{a['model_margin']:.3f}",
            )
        )
    design = calc["rust"]
    out.extend(
        [
            "",
            f"The two-lane thought experiment assigns (single runs, double runs) "
            f"{design['placement'][0]} and {design['placement'][1]}. "
            f"Its worst normalized load is {design['share']}. This calculation assumes "
            "ideal overlap, no dependencies and no contention. It does not predict a speedup.",
        ]
    )
    return "\n".join(out) + "\n"


def main(args):
    text = render(read())
    if not args:
        require((HERE / "RESULTS.md").read_bytes() == text.encode("utf8"), "published tables")
        print("checked aggregate coverage of 190 assignments, four blocks per interface")
    elif args == ["--emit"]:
        print(text, end="")
    else:
        raise ValueError("argument")


if __name__ == "__main__":
    main(sys.argv[1:])
