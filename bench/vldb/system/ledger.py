#!/usr/bin/env python3
"""Rebuild the paper's current evidence tables from checked campaign reports."""
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path

RESULTS = Path(__file__).resolve().parents[2] / "results"
AXES = ("ids_cold", "ids_warm", "http_cold", "http_warm")


def require(condition, why):
    if not condition:
        raise ValueError(why)


def table(columns, rows):
    yield "| " + " | ".join(columns.split("/")) + " |"
    yield "|" + "---|" * (1 + columns.count("/"))
    for row in rows:
        require(len(row) == 1 + columns.count("/"), "table width")
        yield "| " + " | ".join(map(str, row)) + " |"
    yield ""


def pareto(panel):
    """A simultaneous comparison requires every registered query to succeed."""
    vectors = {}
    queries = panel["typed"].keys()
    for arm, costs in panel["builds"].items():
        clocks = [panel[axis][arm] for axis in AXES]
        if any(x["outcomes"] != {"ok": x["attempts"]} or x["query_ms"].keys() != queries for x in clocks):
            continue
        require(costs["builds"] == 2 and costs["triples_per_s"] > 0, "layout repetitions")
        vectors[arm] = [costs["store_bytes"], -costs["triples_per_s"], costs["peak_rss_bytes"],
                        costs["peak_temporary_bytes"], *(x["sum_query_medians_ms"] for x in clocks)]

    def dominates(x, y):
        return all(a <= b for a, b in zip(x, y, strict=True)) and x != y

    return {name for name, row in vectors.items() if not any(dominates(x, row) for x in vectors.values())}


def unified(store):
    """Budget arithmetic on a complete historical build, without a prototype observation."""
    files = store["files_bytes"]
    require(files.keys() == {"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"}
            and all(type(size) is int and size > 0 for size in files.values())
            and sum(files.values()) == store["bytes"], "complete file charges")
    n = store["triples"]
    total = store["bytes"]
    metadata = files["dictionary.unified"] + files["MANIFEST"]
    retained = metadata + files["spo"]
    yield "## Level 4 storage budgets"
    yield ""
    yield ("These are conditional budgets for the [registered comparison](roadmap.md), derived "
           f'from the same import. Its {files["dictionary.unified"]:,}-byte dictionary and '
           f'{files["MANIFEST"]:,}-byte manifest leave {total - metadata:,} bytes of index '
           f'({(total - metadata) / n:.3f} B/triple). Keeping those two files and SPO '
           f"unchanged costs {retained:,} bytes ({retained / n:.3f} B/triple). "
           "The last column gives the remaining budget for every other byte in that case. "
           "A negative entry rules out that particular reuse strategy.")
    yield ""
    rows = []
    for label, cap in (("40% smaller", total * 60 // 100), ("12 B/triple", 12 * n),
                       ("60% smaller", total * 40 // 100), ("8 B/triple", 8 * n)):
        rows.append([label, f"{cap:,}", f"{cap / n:.3f}", f"{100 * (total - cap) / total:.2f}%",
                     f"{cap - metadata:,}", f"{cap - retained:+,}"])
    yield from table("Goal/Total byte cap/B per triple/Reduction/After dictionary and manifest/After SPO too", rows)
    yield (f'Doubling the historical coded-input rate would require {2 * n / store["build"]["wall_s"]:,.1f} '
           "triples/s. A throughput comparison still needs a matched current control. "
           "The sorted-ID prototype boundary excludes input sorting and dictionary construction. "
           "These targets contain no prototype measurements.")
    yield ""


def layouts(study):
    yield "## Storage and execution on synthetic fixtures"
    yield ""
    t = study["totals"]
    yield (f'The completed rerun contains {t["builds"]} builds and {t["answers"]:,} independently '
           f'checked answers. The [stopped attempt](../shared-layout-study.md) retains another '
           f'{study["partial"]["builds"]} builds. Each dataset name below identifies a generated fixture.')
    yield ""
    yield ("Frontier membership uses the unrounded point estimates for total bytes, build rate, peak RSS, "
           "sampled temporary disk and four sums of per-query medians. The last four columns give those "
           "sums in milliseconds with cold then warm measurements on each interface. The table includes "
           "the frozen control and every nondominated layout. Identical vectors may tie. Two builds "
           "cannot distinguish a small mean difference from machine variation.")
    yield ""
    rows = []
    for name in ("watdiv", "bsbm", "lubm"):
        panel = study[name]
        front = pareto(panel)
        for a in panel["builds"]:
            if a != "main" and a not in front:
                continue
            b = panel["builds"][a]
            rows.append([name, a, "yes" if a in front else "no", f'{b["bytes_per_triple"]:.3f}',
                         f'{b["triples_per_s"]:,.0f}', f'{b["peak_rss_bytes"] / (1 << 20):.1f}',
                         f'{b["peak_temporary_bytes"] / b["store_bytes"]:.2f}×',
                         *(f'{panel[v][a]["sum_query_medians_ms"]:.1f}' for v in AXES)])
    yield from table("Fixture/Arm/Frontier/B per triple/Triples per s/RSS MiB/Temp ÷ store/ID cold/ID warm/HTTP cold/HTTP warm", rows)


def coverage(corpus):
    yield "## All WDBench queries"
    yield ""
    yield ("One attempt per query and arm limits causal interpretation. Latencies are nearest-rank "
           "percentiles of successful request clocks, in ms. The rate divides completed typed requests "
           "by total elapsed job time including failures. The arms use the same boot. See "
           "[the order and I/O analysis](../crj-corpus-meeting.md) before attributing changes to CRJ.")
    yield ""
    rows = []
    excluded = []
    for mode in ("ids", "http"):
        key = f"full-crj1-{mode}-meeting"
        comparison = corpus["pairs"][key]
        cohort = comparison["all"]
        counts = cohort["counts"]
        require(not any(counts[x] for x in ("mismatch", "left_only", "right_only")), "typed cohort drift")
        require(counts["match"] + counts["neither"] == 2658, "corpus size")
        for arm in (comparison["control"], key):
            sample = corpus["full"][arm]
            values = sample["all"]
            status = Counter(values["statuses"])
            c = values["typed_clock"]
            require(c["n"] == counts["match"] == status["ok"] == values["complete"], "typed denominator")
            require(status.total() == values["selected"] == 2658, "dispatch denominator")
            shared = sample["subsets"]["active"]
            require(shared["selected"] == len(corpus["observation"]["active"]), "selected subset")
            name = arm.removeprefix("full-")
            rows.append([name, f'{status["ok"]:,}', f'{shared["complete"]}/{shared["selected"]}',
                         *(f'{c[f"p{x}_ns"] / 1e6:.2f}' for x in (50, 95, 99)),
                         f'{sample["typed_per_s"]:.3f}', sample["resources"]["starts"],
                         f'{sample["resources"]["peak_bytes"] / (1 << 30):.2f}',
                         cohort["slower"] if arm == key else "—"])
            status.pop("ok")
            excluded.append([name, f'{status.total():,}', ", ".join(f"{k} {v}" for k, v in sorted(status.items()))])
    yield from table("Worker/Complete of 2,658/Active complete/p50/p95/p99/Typed per s/Starts/Cgroup GiB/Slower than control", rows)
    yield from table("Worker/Incomplete/All other outcomes", excluded)
    yield ("The active column uses the earlier observer's frozen IDs. Agreement here compares two TripleLight "
           "builds. [Independent Jena checks](../perf-vldb-wave75.md) refer to the separate wave 75 "
           "executables. Keep these denominators separate.")
    yield ""


def subgroup(study):
    yield "## Fifteen selected producer queries"
    yield ""
    yield ("Four scheduled passes per arm repeat fifteen assignments per interface. The HTTP byte cap can force extra process starts. The selected timing panel "
           "is only part of the [850-assignment producer study](../crj-corpus-extensions-results.md). "
           "It excludes the interrupted prefix, replacement diagnostics and expanded output protocol. "
           "The full study retains them separately.")
    yield ""
    rows = []
    for mode in ("ids", "http"):
        panel = study["campaigns"][f"timing-crj6-crj9-{mode}"]
        for arm, data in panel["arms"].items():
            outcomes = Counter(data["statuses"])
            require(outcomes.total() == data["attempts"] == 60 and data["starts"] >= 4, "restart plan")
            n = outcomes.pop("ok", 0)
            require(n == data["hdt_matches"], "independent comparison")
            rows.append([mode, arm, data["starts"], n, outcomes.total(), ", ".join(f"{k} {v}" for k, v in sorted(outcomes.items())),
                         f'{data["process_hwm_bytes"] / (1 << 20):.1f}'])
    yield from table("API/Worker/Starts/HDT matches of 60/Incomplete/Other outcomes/Peak RSS MiB", rows)


def ledger():
    sources = {}

    def read(filename):
        raw = (RESULTS / filename).read_bytes()
        sources[filename] = sha256(raw).hexdigest()
        return json.loads(raw)

    yield "# TripleLight experiment ledger"
    yield ""
    yield ("Each section is a distinct campaign. No row combines the fastest observations from "
           "different binaries. Regenerate with `python3 -B bench/vldb/system/ledger.py`. "
           "See the [research roadmap](roadmap.md) for the registration of new experiments.")
    yield ""
    yield "## Billion-triple build"
    yield ""
    store = read("vldb-wave48/import.json")
    build = store["build"]
    require(store["triples"] == 1_253_567_798 and store["graph"] == "derived-55-v1" and
            sum(store["files_bytes"].values()) == store["bytes"] and build["exit_code"] == 0, "build receipt")
    yield (f'The [dictionary-coded import](../perf-vldb-wave48.md) processed {store["triples"]:,} '
           f'triples of `{store["graph"]}` at {store["triples"] / build["wall_s"]:,.0f} triples/s. '
           f'The six files, including the dictionary and manifest, occupied {store["bytes"]:,} bytes '
           f'({store["bytes"] / store["triples"]:.3f} B/triple). Peak RSS was '
           f'{build["peak_rss_kib"] / (1 << 20):.3f} GiB. CPU time was '
           f'{build["user_s"] + build["sys_s"]:,.2f} s. This receipt lacks a sampled temporary-disk peak.')
    yield ""
    yield from unified(store)
    yield from layouts(read("shared-layout-v2/summary.json"))
    yield from coverage(read("crj-corpus/summary.json"))
    yield from subgroup(read("crj-corpus/extensions/summary.json"))
    yield "## Source manifests"
    yield ""
    yield from table("Campaign input/SHA-256", [[f"[{name}](../../bench/results/{name})", f"`{digest}`"]
                                             for name, digest in sources.items()])


if __name__ == "__main__":
    print("\n".join(ledger()).rstrip())
