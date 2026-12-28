#!/usr/bin/env python3
"""Rebuild the paper's current evidence tables from checked campaign reports."""
from collections import Counter
from hashlib import sha256
import gzip
import json
from pathlib import Path

if __package__:
    from . import recent
else:
    import recent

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


def role_storage(study):
    yield "## Which bytes disappear on YAGO?"
    yield ""
    yield ("The [file audit](role-components.md) adds one experimental relation image to the "
           "actual dictionary and manifest. Native includes all six original files. The delta is "
           "the packed component sum minus a twelve-byte budget per triple. Negative means it fits. "
           "These are file lengths in bytes on two projections. Temporary construction and worker "
           "memory are separate.")
    yield ""
    require(set(study["yago"]) == {"compact", "expanded"}, "YAGO projections")
    rows = []
    for graph, data in sorted(study["yago"].items()):
        base = data["native"]
        require(set(base) == {"MANIFEST", "dictionary.unified", "spo", "pso", "pos", "osp"}
                and sum(f["bytes"] for f in base.values()) == data["baseline_bytes"], "native total")
        terms = data["packed_terms"]
        require(set(terms) == {"MANIFEST", "dictionary.unified"}, "term charges")
        build = study["builds"][graph]
        image = data["images"]["G-role-span"]
        require(build["rows"] == data["rows"] and data["rows"]["bytes"] == 24 * data["triples"]
                and all(image[k] == build["image"][k] for k in ("bytes", "sha256")), "role image")
        sizes = (terms["MANIFEST"]["bytes"], terms["dictionary.unified"]["bytes"], image["bytes"])
        total = sum(sizes)
        delta = total - 12 * data["triples"]
        require(total == data["packed_role_total"] and delta == data["bytes_over_12"],
                "role component sum")
        rows.append([graph, *(f"{n:,}" for n in (data["triples"], data["baseline_bytes"], *sizes, total)),
                     f'{total / data["triples"]:.4f}', f"{delta:+,}"])
    yield from table("Graph/Triples/Native/Manifest/Dictionary/Role index/Sum/B per triple/Delta", rows)
    yield ("The packed [executor check](role-components.md#g4--did-those-components-run-together) "
           "keeps its two query panels separate. Its inputs can overlap. The following build peaks "
           "come from a later grouping experiment on sorted coded rows, without RDF parsing or "
           "dictionary assignment. Ranges in decimal MB cover two reference builds and six rank "
           "builds per graph on a shared host.")
    yield ""
    rows = []
    require(set(study["builds"]) == {"compact", "expanded", "citations", "ontology", "skew"},
            "grouping panel")
    for graph, data in sorted(study["builds"].items()):
        memory = data["max_rss_bytes"]
        require(set(memory) == {"reference", "independent", "subjects", "objects"} and
                all(len(pair) == 2 and min(pair) > 0 for pair in memory.values()), "grouping coverage")
        peaks = [n for k, values in memory.items() if k != "reference" for n in values]
        rows.append([graph, f'{data["rows"]["bytes"] // 24:,}', f'{data["image"]["bytes"]:,}',
                     *(f"{min(v) / 1e6:,.2f}–{max(v) / 1e6:,.2f}" for v in (memory["reference"], peaks))])
    yield from table("Graph/Triples/Image bytes/Reference RSS/Rank RSS", rows)


def role_execution(first, steps, release, later):
    yield "## Supplied endpoint products"
    yield ""
    yield ("These [weighted products](role-refinement.md) use two partitions of each graph and 17 "
           "occurrences on each side. Every completion passed the logical trace and weighted answer "
           "checks. All refusals were reverse-only scans of the skew input at a 4,194,304-record "
           "cap. The final row adds controls collected after the retirement runs. Neither membership "
           "tests nor process starts here measure a SPARQL dispatch rate.")
    yield ""
    base = {f"{p}-{g}" for p in ("role", "joint")
            for g in ("compact", "expanded", "skew", "citations", "ontology")}
    extra = {f"{g}-{q}" for g in ("compact", "expanded")
             for q in ("label", "location", "neighbors", "subClassOf")}
    extended = {f"{p}-{g}" for p in ("role", "joint") for g in extra}
    held = {f"steps/{p}": p for p in base}
    for g in extra:
        for prefix, p in (("yago", "role"), ("yago-joint", "joint")):
            for mode in ("seek", "resume"):
                held[f"{prefix}/{g}-{mode}"] = f"{p}-{g}"
    require(first.keys() == base and steps["campaigns"].keys() == held.keys() and
            later["campaigns"].keys() == extended, "retained panel coverage")
    runs = release["campaigns"]
    policies = {"one": "One-way", "retire": "Retire", "defer": "Defer", "both": "Both"}
    require(runs.keys() == {f"{policy}/{key}" for policy in policies for key in base | extended},
            "retirement panel coverage")
    rows, identities = [], {}

    def record(name, series):
        completed = refused = 0
        for case, sample, count, misses in series:
            pair = tuple(sample["pins"][k] for k in ("image", "packet"))
            require(identities.setdefault(case, pair) == pair, "role image or packet changed")
            require(sample["completed"] + len(misses) == count and sample["budget_slots"] == misses,
                    "role refusal denominator")
            completed += sample["completed"]
            refused += len(misses)
        rows.append([name, f"{completed + refused:,}", f"{completed:,}", refused])

    record("First reader", ((k, v, 25, list(range(20, 25)) if k.endswith("-skew") else [])
                            for k, v in first.items()))
    record("Positional", ((case, steps["campaigns"][k], 30 if case in base else 24,
                           list(range(24, 30)) if case.endswith("-skew") else [])
                          for k, case in held.items()))
    for policy, label in policies.items():
        record(label, ((k, runs[f"{policy}/{k}"], 12 if policy == "one" else 18, [])
                       for k in base | extended))
    record("Later Early controls", ((k, v, 6, []) for k, v in later["campaigns"].items()))
    yield from table("Campaign/Attempts/Completed/Refusals", rows)
    yield ("[Alias exposure](role-exposure.md) accounts for temporary records while decoding. "
           "The [retirement replay](role-retirement.md) also checks every predicted peak. "
           "Keep these logical records distinct from RSS, stored bytes and elapsed time.")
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
    yield ("These four historical runs precede the [seven-policy study](#wdbench-direction-policies). "
           "One attempt per query and arm limits causal interpretation. Latencies are nearest-rank "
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
           "builds. A [separate rescore](README.md#rescoring-the-four-full-wdbench-runs) checks each archived "
           "typed bag against the union of mapped-graph Jena and HDT references. It leaves the original "
           "failure and timing denominators unchanged.")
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


def sp2(summary, cube, requests, correction):
    yield "## SP²Bench on four-order stores"
    yield ""
    yield ("The [campaign](../../bench/results/system-sp2-v1/README.md) ran 17 variants "
           "on a shared M1 Max, with two mirrored builds per release. Timings are exploratory. "
           "The primary arms compare `3264a034` and `55fd50c1`. These queries lack variable-length paths.")
    yield ""
    yield from _primary_panels(summary["panels"])
    yield from _attribution(cube, requests, summary["panels"]["1000000"]["storage"])
    yield from _expression_checks(correction["matrix"])


def _primary_panels(panels):
    rows, ratios = [], []
    statuses = Counter()
    require(set(panels) == {"10000", "100000", "1000000"}, "SP²Bench scales")
    for scale in sorted(panels, key=int):
        panel = panels[scale]
        n = panel["triples"]
        for arm in ("main", "system"):
            store = panel["storage"][arm]
            require(sum(store["files"].values()) == store["bytes"] and
                    round(store["bytes"] / n, 4) == store["bytes_per_triple"], "SP²Bench storage")
            outcomes = Counter()
            for api in ("http", "ids", "owned"):
                for phase in ("prime", "repeat"):
                    record = panel["modes"][api][phase][arm]
                    require(sum(record["statuses"].values()) == record["attempts"] == 34,
                            "SP²Bench denominator")
                    outcomes.update(record["statuses"])
            require(not set(outcomes) - {"verified", "unexpected_result", "timeout", "memory_limit"},
                    "SP²Bench status")
            statuses.update(outcomes)
            rows.append([f"{n:,}", arm, f'{store["bytes_per_triple"]:.4f}', f'{store["triples_per_s"]:,}',
                         outcomes["verified"], outcomes["memory_limit"], outcomes["timeout"],
                         outcomes["unexpected_result"]])
        cells = []
        for api in ("ids", "owned", "http"):
            trials = panel["modes"][api]["repeat"]
            comparison = trials["comparison"]
            pairs = comparison["pairs"]
            require(0 < pairs <= 17 and all(2 * pairs <= trials[arm]["statuses"]["verified"]
                                             for arm in ("main", "system")), "SP²Bench pairs")
            cells.append(f'{comparison["median_ratio"]:.3f} ({pairs})')
        ratios.append([f"{n:,}", *cells])
    yield from table("Triples/Arm/B per triple/Build triples per s/Verified/Memory/Timeout/Unexpected", rows)
    yield (f'Of {statuses.total():,} primary requests, {statuses["verified"]:,} verified. '
           "Unexpected results retain ASK answers at SELECT-only embedded interfaces. "
           "The separate Boolean worker is excluded. Each repeat cell below shows the median "
           "of per-query system/main latency ratios with the number of verified pairs. "
           "A ratio above one means the system arm took longer.")
    yield ""
    yield from table("Triples/IDs/Owned/HTTP", ratios)


def _attribution(cube, requests, largest):
    yield "### Attributing stored bytes on the largest graph"
    yield ""
    files, terms = cube["files"], cube["bytes_saved"]
    require(set(files) == {"off", "A", "S", "T", "AS", "AT", "ST", "AST"}
            and set(terms) == set(files) - {"off"}, "SP²Bench factorial coverage")
    for cell, data in files.items():
        require(sum(v for k, v in data.items() if k != "total") == data["total"], "SP²Bench file sum")
    for cell in terms:
        for key, size in files["off"].items():
            saving = sum(v[key] for subset, v in terms.items() if set(subset) <= set(cell))
            require(saving == size - files[cell][key], "SP²Bench factorial interaction")
    require(all(files[cell][key] == value for arm, cell in (("main", "off"), ("system", "AST"))
                for key, value in largest[arm]["files"].items()), "SP²Bench independent builds")
    yield ("A is adaptive encoding, S is shared POS and T is term packing. "
           "The factorial experiment holds the system source fixed. "
           "Each contribution subtracts the savings of all its proper subsets.")
    yield ""
    yield from table("Contribution/Bytes saved", [[k, f'{terms[k]["total"]:,}']
                      for k in ("A", "S", "T", "AS", "AT", "ST", "AST")])
    direct, shared = (requests["layout"][k] for k in ("A", "AS"))
    debit = requests["debit"]
    for entry in (direct, shared):
        require(entry["payload"] + debit * entry["calls"] == entry["charged"], "SP²Bench request charge")
    require(direct["pos_payload"] - shared["pos_payload"] == terms["AS"]["pos"] and
            shared["payload"] - shared["pos_payload"] == requests["extra_bytes"] and
            shared["calls"] - direct["calls"] == requests["extra_calls"] ==
            cube["decoded"]["AS"]["references"], "SP²Bench donor traffic")
    yield (f'With adaptive coding, sharing requested {requests["extra_bytes"]:,} additional donor bytes. '
           f'At {debit} nominal bytes per call the single-pass charge rose by '
           f'{shared["charged"] - direct["charged"]:,} byte-equivalents. This model omits OS caching.')
    yield ""


def _expression_checks(matrix):
    yield "### Expression checks outside timing"
    yield ""
    rows = []
    for release in ("main", "system", "first", "second"):
        entry = matrix[release + "-http"]
        require(sum(entry.values()) == 612 and all(matrix[release + "-" + api] == entry
                                                   for api in ("ids", "owned")), "SP²Bench comparison")
        rows.append([release, entry["agrees"], entry["differs"], entry["reference_split"]])
    yield ("Count scalar decisions once per release because all three interfaces agreed. "
           "The two external references disagreed on the split column. Differences from consensus "
           "require semantic review. The two later corrections add no timing data to the primary study.")
    yield ""
    yield from table("Release/Agree with consensus/Differ from consensus/Reference split", rows)


def weighted_sources(data):
    yield "## Native weighted queries"
    yield ""
    yield ("The [first two registrations](example/README.md) compare two disk layouts. "
           "Each enabled query has independently checked arrival and decision traces. "
           "The eight shared-witness controls use explicit endpoint pairs. "
           "The remaining enabled texts use the product. The final column counts actual "
           "three-list admissions at the default posting floor among attempts at that floor.")
    yield ""
    require(data.keys() == {"tiny", "threshold"}, "example campaigns")
    rows = []
    for name, requests, pairs, enabled, coupled, admitted, declined in [
        ("tiny", 48, 8, 32, 8, 0, 8), ("threshold", 60, 10, 60, 0, 8, 12)
    ]:
        group = data[name]
        record = group["totals"]
        require(len(group["matched"]) == pairs and record["answers"] == requests and
                record["path"] == enabled and record.get("coupled", 0) == coupled and
                record["products"] + coupled == enabled and
                record.get("packed-3-Accepted", 0) == admitted and
                record["packed-3-Declined"] == declined, "example dispatch")
        require(0 < record["decisions"] <= record["events"]
                and 0 < record["optimum"] <= record["events"], "example trace")
        rows.append([name.title(), requests, enabled, record["products"],
                     f'{record["events"]:,}', record["decisions"], f"{admitted} of {admitted+declined}"])
    yield from table("CLI study/Answers/Path enabled/Product/Events/Decisions/Accepted", rows)
    yield ("[Figure 4](attribution.md#figure-4-and-the-native-query) checks a separate pair "
           "of owned calls on each fresh process. The [mirrored comparison](attribution.md#the-integrated-held-out-comparison) "
           "uses a different worker pair and held-out synthetic inputs. Its assignment includes "
           "serial, burst and diagnostic calls with separate priming.")
    yield ""


def ledger():
    sources = {}

    def read(filename):
        raw = (RESULTS / filename).read_bytes()
        sources[filename] = sha256(raw).hexdigest()
        return json.loads(gzip.decompress(raw) if filename.endswith(".json.gz") else raw)

    yield "# TripleLight experiment ledger"
    yield ""
    yield ("Each section is a distinct campaign. No row combines the fastest observations from "
           "different binaries. In a full checkout with Python 3.11 or newer, run "
           "`python3 -B bench/vldb/system/ledger.py`. "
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
    yield from role_storage(read("unified-hybrid/component-check.json"))
    yield from role_execution(*(read(f"role-prefix-panels/{name}.json")
                                for name in ("native-v1", "native-v2", "retirement", "held-early")))
    yield from recent.paths(RESULTS, table)
    yield from weighted_sources(read("vldb-integrated-example/summary.json"))
    yield from layouts(read("shared-layout-v2/summary.json"))
    yield from sp2(*(read(f"system-sp2-v1/{name}.json")
                     for name in ("summary", "factorial", "requests", "comparison")))
    yield from recent.ordered(RESULTS, table)
    yield from coverage(read("crj-corpus/summary.json"))
    yield from subgroup(read("crj-corpus/extensions/summary.json"))
    yield from recent.directions(RESULTS, table, read)
    yield from recent.saturation(RESULTS, table, read)
    yield from recent.crj_sweeps(RESULTS, table, read)
    yield from recent.merge_sip(RESULTS, table, read)
    yield "## Source manifests"
    yield ""
    yield from table("Campaign input/SHA-256", [[f"[{name}](../../bench/results/{name})", f"`{digest}`"]
                                             for name, digest in sources.items()])


if __name__ == "__main__":
    print("\n".join(ledger()).rstrip())
