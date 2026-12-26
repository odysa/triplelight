"""Wall-time sensitivity on the nine matched cases, by interface."""

from collections import Counter


def resample_bounds(values):
    """Exact nearest-rank 2.5th and 97.5th percentiles of paired resampled sums."""
    weights = {0: 1}
    for _ in values:
        nxt = Counter()
        for partial, weight in weights.items():
            for delta in values:
                nxt[partial + delta] += weight
        weights = nxt
    n = len(values) ** len(values)
    if sum(weights.values()) != n:
        raise ValueError("resample count")
    bounds, acc = [], 0
    for subtotal, weight in sorted(weights.items()):
        acc += weight
        while len(bounds) < 2 and 40 * acc >= (1, 39)[len(bounds)] * n:
            bounds.append(subtotal)
    return bounds


def paired(arm, ref):
    """Signed wall differences in ms per request. Preserve the three repeats as a cluster."""
    def delta(field):
        return [a - b for a, b in zip(arm[field], ref[field], strict=True)]

    cases = delta("warm_case_wall_ns")
    rounds = delta("warm_round_wall_ns")
    if sum(cases) != sum(rounds):
        raise ValueError("paired margins")
    total = sum(cases)
    size, repeats = len(cases), len(rounds)
    return dict(
        mean=total / (size * repeats * 1e6),
        shorter=sum(x < 0 for x in cases), ties=cases.count(0),
        by_case=[x / (repeats * 1e6) for x in cases],
        by_round=[x / (size * 1e6) for x in rounds],
        leave_one_out=[(total - x) / ((size - 1) * repeats * 1e6) for x in cases],
        resample=[x / (size * repeats * 1e6) for x in resample_bounds(cases)],
    )


def band(series):
    return f"{min(series):+.2f} to {max(series):+.2f}"


def quantiles(values):
    return " / ".join(f"{x / 1e6:.2f}" for x in values[1:])


def render(panel):
    arms = panel["arms"]
    cap = panel["reference_rows"][panel["cases"].index("c2rpqs/143")]
    n = Counter()
    for arm in arms.values():
        n.update(arm["counts"])
    text = [
        "# WDBench CRJ thermal panel",
        "",
        f"**{n['verified']} of {n['planned']} scheduled slots matched V3.** "
        f"The {n['attempted']} attempts include {n['oversized_rows']} IDs row refusals and "
        f"{n['oversized_bytes']} HTTP byte refusals. The latter blocked {n['blocked']} repeats. "
        f"There were {n['timeouts']} request timeouts. All {n['zero_page_starts']} launches had zero "
        "observed resident store pages before startup.",
        "",
        f"All missing answers belong to c2rpqs/143. Each IDs arm made four attempts, with {cap:,} rows "
        "reported each time. Each HTTP arm stopped on its first request. "
        "Only the other nine cases enter the matched timings.",
        "",
        "## Matched request wall time",
        "",
        "Times are nearest-rank p50 / p95 / p99 in ms. Each arm has nine first requests and 27 warm repeats. "
        "Rates divide verified calls by their summed request seconds for that window. "
        "All-wall/s uses 36 verified answers over all attempted request seconds, including refusals. "
        "Startup is separate. Peak is the largest worker cgroup peak across all ten cases, including refusals.",
        "",
        "| Arm | Startup p50 ms | First ms | First/s | Warm ms | Warm/s | All-wall/s | Peak MiB |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for tag, x in arms.items():
        first, warm = x["first_wall_ns"], x["warm_wall_ns"]
        first_n = len(x["warm_case_wall_ns"])
        verified = x["counts"]["verified"]
        text.append(
            f"| {tag} | {x['startup_ns'][1] / 1e6:.2f} | {quantiles(first)} | {first_n * 1e9 / first[0]:.2f} "
            f"| {quantiles(warm)} | {(verified - first_n) * 1e9 / warm[0]:.2f} "
            f"| {verified * 1e9 / x['all_requests_wall_ns']:.2f} | {x['peak_bytes'] / 2**20:.1f} |"
        )
    text.extend([
        "",
        "## Warm differences against forward within the same interface",
        "",
        "Signed mean request wall differences in ms. Positive means more elapsed time. "
        "Shorter counts cases with a smaller sum over three repeats. The ranges show sensitivity "
        "to omitting one case, using one repeat ordinal, or resampling nine paired cases. "
        "They describe this fixed panel only.",
        "",
        "| Arm | Mean | Shorter / 9 | Omit one | By repeat | Case resampling 2.5% to 97.5% |",
        "|---|---:|---:|---:|---:|---:|",
    ])
    differences = {}
    for tag in arms:
        if tag.endswith("-forward"):
            continue
        d = differences[tag] = paired(arms[tag], arms[tag[:2] + "-forward"])
        text.append(f"| {tag} | {d['mean']:+.2f} | {d['shorter']} | {band(d['leave_one_out'])} "
                    f"| {band(d['by_round'])} | {band(d['resample'])} |")
    text.extend([
        "", "## Warm differences by case", "",
        "Mean ms per request against forward. Columns use the C2RPQ case numbers in panel order.",
        "", "| Arm | " + " | ".join(k.split("/")[1] for k in panel["shared"]) + " |",
        "|---|" + "---:|" * len(panel["shared"]),
    ])
    for tag, d in differences.items():
        text.append("| " + tag + " | " + " | ".join(f"{v:+.3f}" for v in d["by_case"]) + " |")
    return "\n".join(text) + "\n"
