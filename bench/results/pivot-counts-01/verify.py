"""Verify the exact four component releases and their shared observations."""

from hashlib import sha256
import json
from pathlib import Path
import re
from statistics import median

ROOT = Path(__file__).resolve().parent
PINS = {
    "moments": "d29022a5e2df8782f788d04c85a4a287c1a3e008fd468206f74b93fcea9e072d",
    "gram": "5b229e9e1867976dd6d51827fda676ad57596e1f6dcc49de3f472fc6b409ae2b",
    "source": "0f638f63148340dbebcb3d7a065e783ec297eac6128478b58be848fbb8cecf44",
    "fold": "3f0cb4b379205f7ebca78721bf29edb72d4edb3110f07d256bb13d030ca3e4e1",
}


def check(condition, label):
    if not condition:
        raise ValueError(label)


def inventory():
    expected = {f"{name}/SHA256SUMS": pin for name, pin in PINS.items()}
    for name, pin in PINS.items():
        root = ROOT / name
        raw = (root / "SHA256SUMS").read_bytes()
        check(sha256(raw).hexdigest() == pin, "changed release " + name)
        for record in raw.decode().splitlines():
            digest, path = record.split("  ", 1)
            key = name + "/" + path
            check(key not in expected, "repeated path")
            expected[key] = digest
    for name in ("README.md", "tradeoff.svg", "verify.py", "test_cross.py", "verify.sh"):
        expected[name] = sha256((ROOT / name).read_bytes()).hexdigest()
    paths = set()
    for f in ROOT.rglob("*"):
        check(not f.is_symlink(), "linked entry")
        if f.is_dir():
            continue
        key = f.relative_to(ROOT).as_posix()
        if key != "SHA256SUMS":
            check(f.is_file() and key in expected, "unexpected entry " + key)
            check(sha256(f.read_bytes()).hexdigest() == expected[key], "file mismatch " + key)
            paths.add(key)
    check(paths == expected.keys(), "missing release files")
    return "".join(f"{expected[key]}  {key}\n" for key in sorted(paths))


def load(path):
    return json.loads((ROOT / path).read_bytes())


def compare(moment, exact, fold, lineage):
    """Check relationships that none of the standalone packets can verify."""
    graph, screen = moment["graph"], moment["screen"]
    layer = moment["layers"][graph["bits"]]
    geometry, coverage = exact["geometry"], exact["coverage"]
    for key in ("triples", "predicates", "pivots", "peak", "sparse_entries", "diagonal_slots",
                "diagonal_products", "diagonal_sum", "disjoint_pairs", "forced_pairs", "pair_count_bounds"):
        check(geometry[key] == fold[key], "fold disagreement " + key)
    check(not fold["arms"] and fold["ok"], "expected the moment-only reference")
    check(graph["retained"] == geometry["predicates"] == graph["examined_predicates"]
          and graph["pivots"] == geometry["pivots"] and graph["peak_touched_features"] == geometry["peak"]
          and graph["triples"] == geometry["triples"] == graph["scanned_spo"] == graph["scanned_osp"]
          and layer["records"] == geometry["sparse_entries"], "moment census")

    acq = moment["acquisition"]
    stages = [acq["build"], acq["query"]]
    check(exact["moments"] == dict(
        file_bytes=graph["file_bytes"], matrix_bytes=graph["matrix_bytes"],
        peak=acq["snapshots"][-1]["peak"], max_events=acq["snapshots"][-1]["events"][2],
        outer_ns=[x["wall_ns"] for x in stages], trace_ns=[x["trace_ns"][-1] for x in stages]),
        "earlier run attribution")
    check(screen["totals"] == [coverage[k] for k in ("requests", "eligible", "occurrences", "whole")]
          and screen["cap"] == coverage["cap"] and screen["pairs"] == coverage["pairs"]
          and screen["repeated_pairs"] == coverage["repeated"]
          and coverage["missing_pairs"] == screen["pairs"] - layer["tracked"]
          and screen["checks"][0] == coverage["historical_lengths"], "workload overlap")
    p, w = coverage["moments_panel"], coverage["moments_whole"]
    check([sum(row) for row in layer["hist"]] == [p[0], p[1], p[2]+p[3]]
          and sum(row[0] for row in layer["hist"]) == p[4], "earlier panel screen")
    check(layer["whole"][:2] == w[:2] and w[1]+w[3] == screen["over"]
          and 0 <= w[4]-layer["whole"][2] <= screen["checks"][1], "whole request split")
    check(moment["exploration"]["subsets"][48][2:5] == [*p[:2], p[4]], "projected flags")

    check(sum(w[:4]) == coverage["whole"]
          and sum(p[:4]) == coverage["pairs"], "screen populations")
    check(geometry["pair_count_bounds"][0] <= geometry["strict_products"] <= geometry["pair_count_bounds"][1],
          "observed strict work outside moment bounds")
    check(all(a["explicit_pairs"] + a["deferred_pairs"] == geometry["strict_products"]
              for a in exact["arms"]), "conservation of strict products")

    order = [[lineage["cutoffs"][arm] for arm in block] for block in lineage["schedule"]]
    check(order == exact["schedule"], "source and observation schedules")
    check(sorted(lineage["cutoffs"].values()) == [a["cutoff"] for a in exact["arms"]], "arm tags")
    check(len(exact["trials"])*2 == coverage["gram_batches"], "batch coverage")
    rows = {cutoff: {} for cutoff in lineage["cutoffs"].values()}
    for trial in exact["trials"]:
        rows[trial["cutoff"]][trial["block"]] = trial
    for arm in exact["arms"]:
        block = rows[arm["cutoff"]]
        check(set(block) == set(range(len(order))), "block coverage")
        check(arm["requests"] == coverage["pairs"], "fragment panel")
        for idx, trial in block.items():
            check(trial["build"]["output"][1] == arm["file_bytes"], "retained file")
            for stage in ("build", "cold", "reopen"):
                value = trial[stage]["total_ns"]
                control = rows[0][idx][stage]["total_ns"]
                if arm["cutoff"]:
                    check(value < control if stage == "build" else value > control, "paired outcome")


def display(exact):
    rows = []
    for arm in exact["arms"]:
        cutoff = arm["cutoff"]
        trials = [r for r in exact["trials"] if r["cutoff"] == cutoff]
        times = [median(t[k]["total_ns"] for t in trials)/1e9 for k in ("build", "cold", "reopen")]
        rows.append(({0: "E0", 16: "H16", 64: "T64"}[cutoff], *times, arm["file_bytes"] / 2**20))
    return rows


def chart(rows):
    labels = ("Build (s)", "Cold batch (s)", "Reopen batch (s)", "File (MiB)")
    ceilings = (200, 8, 6, 140)
    svg = [
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 980 256" role="img" aria-labelledby="title desc">',
        '<title id="title">Build time, batch time and storage for exact two-edge counts</title>',
        '<desc id="desc">H16 builds fastest. E0 gives the shortest cold and reopened batches and smallest file. '
        'Each panel starts at zero and has its own scale.</desc>',
        '<rect width="980" height="256" fill="white"/>',
        '<g fill="#151515" font-family="Arial, sans-serif" font-size="16">',
        '<text x="18" y="30" font-size="20" font-weight="bold">Exact counts on 1.25 billion triples</text>',
        '<text x="960" y="30" text-anchor="end">Six blocks · 308 fragments per batch</text>',
    ]
    for i, heading in enumerate(labels):
        x = 97 + i * 222
        svg.append(f'<text x="{x}" y="66" font-weight="bold">{heading}</text>')
        svg.append(f'<path d="M{x} 79v123" stroke="#555"/>')
        for j, values in enumerate(rows):
            y = 97 + j * 42
            if i == 0:
                svg.append(f'<text x="18" y="{y+5}" font-weight="bold">{values[0]}</text>')
            n = values[i+1]
            width = n / ceilings[i] * 138
            svg.append(f'<rect x="{x}" y="{y-10}" width="{width:.2f}" height="20" fill="#343434"/>')
            value = f"{n:.3f}" if i != 3 else f"{n:.2f}"
            svg.append(f'<text x="{x+width+7:.2f}" y="{y+5}">{value}</text>')
    svg.append('<text x="18" y="235" font-size="15">Median trace times. Each scale starts at zero. '
               'Shorter bars indicate lower cost within each column.</text>')
    return "\n".join(svg + ["</g>", "</svg>", ""])



def check_intro(text, exact, moment):
    for label, build, cold, reopen, size in display(exact):
        row = f"| {label} | {build:.3f} | {cold:.3f} | {reopen:.3f} | {size:.2f} |"
        check(text.count(row) == 1, "summary table " + label)
    times = {(r["block"], r["cutoff"]): r for r in exact["trials"]}
    for cutoff in (16, 64):
        for stage in ("build", "cold", "reopen"):
            paired = [times[k, cutoff][stage]["total_ns"] - times[k, 0][stage]["total_ns"]
                      for k in range(len(exact["schedule"]))]
            check(f"**{abs(median(paired))/1e9:.3f} s**" in text, "paired difference")
    coverage = exact["coverage"]
    for key, label in (("moments_panel", "fragments"), ("moments_whole", "whole queries")):
        a, b, c, d, _ = coverage[key]
        row = f"| {a+b+c+d} {label} | {a} | {b} | {c+d} | {c} / {d} |"
        check(text.count(row) == 1, "decision table")
    screen = moment["screen"]
    solved = sum(coverage["moments_panel"][:2])
    extra = screen["repeated_occurrences"] - screen["repeated_pairs"]
    unresolved = coverage["pairs"] - solved
    least = solved + extra
    most = coverage["occurrences"] - unresolved
    check(0 <= extra and least <= most and screen["repeated_pairs"] <= coverage["moments_panel"][4]
          and f"{least} and {most} of {coverage['occurrences']}" in text, "occurrence bounds")
    # Mask 48 retains outbound directions for ranks three and four.
    subset = moment["exploration"]["subsets"][48]
    projected = 53 + 16 * moment["graph"]["retained"] + 8 * 12 + 4 + 24 * subset[1] + 32
    check(f"widened {subset[8]} intervals" in text and f"{projected:,} bytes" in text,
          "exploratory projection")

    for study in ("moments", "gram"):
        report = f"{study}/RESULTS.md"
        headings = re.findall(r"^## (.+)$", (ROOT / report).read_text(encoding="utf-8"), re.M)
        for heading in headings:
            anchor = heading.lower().replace(",", "").replace(" ", "-")
            check(f"]({report}#{anchor})" in text, "unlinked section " + heading)


def main():
    check(inventory().encode() == (ROOT / "SHA256SUMS").read_bytes(), "inventory order")
    moment = load("moments/aggregates.json")
    exact = load("gram/aggregates.json")
    compare(moment, exact, load("fold/moment-only.json"), load("source/lineage.json"))
    rows = display(exact)
    check(chart(rows).encode() == (ROOT / "tradeoff.svg").read_bytes(), "chart reproduction")
    intro = (ROOT / "README.md").read_text(encoding="utf-8")
    check_intro(intro, exact, moment)
    print("Verified component inventory, workload, geometry, schedule, cross-study tables and chart.")


if __name__ == "__main__":
    main()
