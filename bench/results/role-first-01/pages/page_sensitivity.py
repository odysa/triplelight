"""Post hoc comparisons. No exclusions affect the registered report."""

from statistics import median

from first_stats import BLOCKS, describe
from page_models import ARMS

BASES = tuple(a for a in ARMS if a != "fill")
CLOCKS = ("count_ns", "open_prepared_ns", "process_wall_ns", "process_cpu_ns")


def outcome(base, fill):
    """Always divide each matched baseline by fill, including the wider page variants."""
    ratios = [x / y for x, y in zip(base, fill, strict=True)]
    return dict(describe(ratios), wins=sum(r > 1 for r in ratios),
                losses=sum(r < 1 for r in ratios), pooled=sum(base) / sum(fill))


def costs(calls, names, blocks):
    """Each clock has its own sums. CPU covers the full child process."""
    result = {}
    for metric in CLOCKS:
        totals = {
            a: [sum(calls[n, a, b][metric] for n in names) for b in blocks] for a in ARMS
        }
        result[metric] = {
            "totals": totals,
            "ratios": {a: outcome(totals[a], totals["fill"]) for a in BASES},
        }
    return dict(included=sorted(names), blocks=list(blocks), **result)


def losses(measured):
    """A slow slot can contribute to more than one comparison."""
    calls = {(r["panel"], r["arm"], r["block"]): r for r in measured if r["block"]}
    result = []
    for (name, a, b), row in calls.items():
        fill = calls[name, "fill", b]
        if row["count_ns"] < fill["count_ns"]:
            result.append(dict(panel=name, block=b, baseline=a, base_slot=row["slot"],
                               fill_slot=fill["slot"], base_ns=row["count_ns"],
                               fill_ns=fill["count_ns"], loss_ns=fill["count_ns"] - row["count_ns"]))
    return result


def clock_record(row, item):
    process = row["process"]
    cpu = round((process["user_s"] + process["system_s"]) * 1e9)
    return dict(slot=item["slot"], block=item["block"], panel=item["panel"], arm=item["arm"],
                count_ns=item["count_ns"], open_prepared_ns=item["open_prepared_ns"],
                process_wall_ns=item["process_wall_ns"], process_cpu_ns=cpu,
                wall_minus_cpu_ns=item["process_wall_ns"] - cpu, major_faults=process["major_faults"])


def group_report(calls, names):
    all_blocks = costs(calls, names, BLOCKS)
    results = {"all": all_blocks}
    omitted_block = [b for b in BLOCKS if b != 4]
    results["without_block_4"] = costs(calls, names, omitted_block)
    rest = [n for n in names if not n.endswith("-citations")]
    if len(rest) != len(names):
        results["without_citations"] = costs(calls, rest, BLOCKS)
        results["without_citations_or_block_4"] = costs(calls, rest, omitted_block)
        citations = next(n for n in names if n not in rest)
        results["citation_share"] = {
            a: [calls[citations, a, b]["count_ns"] / total
                for b, total in zip(BLOCKS, all_blocks["count_ns"]["totals"][a], strict=True)]
            for a in ARMS
        }

    # Equal-weight product counts and all leave-one-out medians are separate checks.
    count = all_blocks["count_ns"]
    results["without_one_block"] = {
        a: [median(values["blocks"][:i] + values["blocks"][i+1:]) for i in range(len(BLOCKS))]
        for a, values in count["ratios"].items()
    }
    results["without_one_product"] = {}
    for omitted in names:
        other = {
            a: [value - calls[omitted, a, b]["count_ns"]
                for b, value in zip(BLOCKS, count["totals"][a], strict=True)] for a in ARMS
        }
        results["without_one_product"][omitted] = {
            a: outcome(other[a], other["fill"])["median"] for a in BASES
        }
    return results


def diagnostics(rows, measured, report):
    scored = [clock_record(row, item) for row, item in zip(rows, measured, strict=True) if item["block"]]
    calls = {(r["panel"], r["arm"], r["block"]): r for r in scored}
    groups, products = {}, {}
    for key, aggregate in report.items():
        if "/" in key:
            groups[key] = group_report(calls, aggregate["included"])
        else:
            data = aggregate["count_ns"]
            products[key] = {a: outcome(data[a]["blocks"], data["fill"]["blocks"]) for a in BASES}
    for g in groups.values():
        names = g["all"]["included"]
        g["median_losses"] = {
            a: [n for n in names if products[n][a]["median"] < 1] for a in BASES
        }
    return dict(
        groups=groups,
        products=products,
        block_4_joint_citations=[v for v in scored if v["panel"] == "joint-citations" and v["block"] == 4],
        largest_wall_minus_cpu=sorted(scored, key=lambda v: -v["wall_minus_cpu_ns"])[:10],
    )


def show(report):
    print("Median count sums in ms by arm and pool")
    pools = [k for k in report if "/" in k]
    print(f"{'arm':10}", *[f"{k:20}" for k in pools])
    for arm in ARMS:
        print(f"{arm:10}", *[f"{report[k]['count_ns'][arm]['median']/1e6:<20.4f}" for k in pools])
    print("Median matched baseline / fill ratios followed by fill wins in ten scored blocks")
    print(f"{'baseline':10}", *[f"{k:20}" for k in pools])
    for a in BASES:
        fields = []
        for name in pools:
            counts = report[name]["count_ns"]
            r = outcome(counts[a]["blocks"], counts["fill"]["blocks"])
            fields.append(f"{r['median']:.5f} ({r['wins']}/10)")
        print(f"{a:10}", *[f"{v:20}" for v in fields])
