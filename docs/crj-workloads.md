# Competitive reachability join workloads

These experiments ask where a join supplies both endpoint columns to a property path, and how much search work can be shared across the resulting pairs. The static census uses no engine timings. It predicts opportunities. An observation pass records which opportunities reach the operator. Separate timing runs compare execution strategies.

```mermaid
flowchart TD
  A[Pinned WDBench files] --> B[TripleLight SPARQL parser]
  B --> C[All 2658 site classifications]
  C --> D[28 fixed cases and controls]
  A --> E[Diagnostic run with the original path evaluator]
  E --> F[Joined dispatch and outcome records]
  C --> F
  F --> G[Eligible union across observed APIs]
  D --> H[Fresh timed blocks with tracing off]
  G --> H
  I[Generated training graphs] --> J[Freeze admission policy]
  J --> H
  J --> K[Held-out generated sizes]
```

## Freeze the WDBench selection

Use a private checkout of [WDBench](https://github.com/MillenniumDB/WDBench/tree/6767ee2612ad0cde510c3e2791f4ad7acf7794ab). The [existing protocol](../bench/vldb/wdbench/README.md) pins all five files and wraps each record in a SELECT. The classifier receives one line per query. It emits counts, path classes and endpoint binding states. It never prints the parser input or parser error text.

From the repository root, with `src` set to the private checkout, run

```sh
work=$(mktemp -d)
c=bench/vldb/crj/classification
g=bench/vldb/crj/workloads
cargo build --locked --manifest-path "$c/Cargo.toml" --target-dir "$work/build"
python3 -B "$c/freeze.py" "$src" "$work/frozen" --parser "$work/build/debug/crj-classify"
cmp "$c/cohort.json" "$work/frozen/cohort.json"
```

The parser lowers simple links and some sequences into basic graph patterns. Count the remaining algebraic Path sites. Traverse joins left to right, carrying bindings supplied by earlier triple patterns and paths. An OPTIONAL can inspect bindings from its left side. Its right-only bindings are not guaranteed afterward. A candidate requires distinct endpoint slots already bound and a single directed link under `+` or `*`. The checker accounts for inversion inside or outside the closure. It fails on algebra outside the pinned fragment.

| Family | Queries | Queries with a Path site | Sites | Candidate queries |
|---|---:|---:|---:|---:|
| `single_bgps` | 280 | 0 | 0 | 0 |
| `multiple_bgps` | 681 | 0 | 0 | 0 |
| `opts` | 498 | 0 | 0 | 0 |
| `paths` | 660 | 625 | 680 | 2 |
| `c2rpqs` | 539 | 524 | 639 | 15 |
| **All** | **2,658** | **1,149** | **1,319** | **17** |

The [28-case list](../bench/vldb/crj/classification/cohort.json) contains all 17 candidates, all four other two-bound-column cases with unsupported expressions and the fixed alternative `c2rpqs/222`. Six controls are the first cases by frozen hash rank in the two path families with the following shapes. Five contain exactly one simple closure with a fixed endpoint, one repeated slot, only the source bound, only the target bound or neither bound. The sixth contains no remaining path operator. The list preserves manifest order. The four nominated `c2rpqs` cases 143, 133, 132 and 129 all contain a simple plus site after a BGP.

| File | SHA-256 |
|---|---|
| Full query manifest | `29e281fee6dd4002e6dfa561afade14c37754ac20996f8edaf96fceb633ef44e` |
| `static.json` | `737100c1afa2a9c7948f046bf35e4066f266f70587db5ef9538e648885ffc0f1` |
| `cohort.json` | `3f38ac67e8811ed010fb59c6919974db5cb143cf280b45eee6b02593915edcb3` |

## Record actual dispatch separately

Run the WDBench gate and full protocol with the observation build, one API at a time, with `--crj observe --dispatch-log`. Keep the verified `derived-55-v1` snapshot, limits and query order fixed. Analyze complete receipts offline. Substitute the two private observation directories and an audited same-graph answer pack. Each directory must contain `receipt.json`, `samples.jsonl`, `coverage.json`, `cgroups.jsonl`, `crj.jsonl` and `crj-checksums.json`.

```sh
python3 -B "$c/observe.py" "$work/frozen/static.json" "$work/observed" \
    --campaign "$ids_observe" --campaign "$http_observe" --prior "$prior_ids"
```

One campaign also works. Repeat `--prior` to add an independent same-graph Jena pack or HTTP answers. Each prior mode must be unique and cover all selected IDs. Original-HDT controls use the separate [WDBench comparison](../bench/vldb/wdbench/audit.md). For a private exploratory 28-case embedded probe only, replace the campaign options with `--probe FILE`. A probe contains one JSON object per line with `id`, `batches` and the embedded outcome fields. It has no independent campaign receipt and cannot establish full coverage.

The classifier joins each batch list to its exact attempt by ID and position. Worker failures, validation caps, timeout and refusal statuses stay in the denominator. A query with an eligible batch remains eligible even if execution fails. The observation records contain source, target and distinct pair counts plus the ratio of input rows to distinct pairs. A declined batch or an exhausted observation allocation has unknown counts. The latter still qualifies for the active set. Distinct counts sum **within** batches only. A pair appearing in two batches counts twice. A missing dispatch record can reflect earlier failure, empty input, or an earlier shortcut. Its absence alone cannot identify the cause.

* `classification.json` preserves every outcome, dynamic versus static discrepancies, transition counts and mismatched typed IDs. A mismatch stops active-set publication.
* Each `*-observations.json` includes the sanitized batch list, binary hash, budgets and input checksums for an official campaign.
* `active.json` is the manifest-ordered union of eligible cases across the supplied full observation passes. Gate and probe runs emit only `provisional.json`. Freeze the active list once, before measuring alternatives. Retain the original 28-case cohort and the entire coverage run alongside it.

The observer sorts row indices under the query budget. That extra work can perturb a deadline. Use separate runs with logging disabled for latency and throughput. Compare verified completions within API, boot, process protocol and cohort. Keep unsuccessful attempts and control regressions alongside those paired measurements.

## Generate synthetic demands

Use the [registered sizes and digests](../bench/vldb/crj/workloads/registration.json) for a complete run. Each split produces a single immutable graph, one-line queries under `queries/` and a manifest. Smaller checks may use `--sizes` with an ascending subset of registered sizes.

```sh
for split in tiny train held rectangle; do
    python3 -B "$g/generate.py" "$work/$split" --split "$split"
done
```

| Split | Size parameter | Triples | Queries | Purpose |
|---|---|---:|---:|---|
| tiny | 4 | 61 | 18 | Graph replay and independent oracle |
| train | 8, 32, 128 | 19,479 | 54 | Choose admission thresholds |
| held | 16, 64, 256 | 73,911 | 54 | Interleaved, unseen sizes |
| rectangle | 4, 16 | 122 | 8 | Separate demand production comparison |

Training and held-out sizes differ by a factor of two at adjacent points. Freeze the admission code and all thresholds using only training measurements. Held-out results test scaling within these families. They cannot establish generalization to unseen graph families. The rectangle comparison is a separate extension.

| Cases | Test |
|---|---|
| `empty-column`, `empty-row` | Empty probes on both ends. One shared failure certifies every pair in the column or row. Both steps of a paired round must run. |
| `cross` | A full row and column of n × n demands with empty probes. Their common pair comes first. |
| `mixed`, `mixed-late-center` | Each center exhausts a star. Degree-one alternatives lead into long chains. The common demand moves from first to last. |
| `dense`, `one-slot` | A directed clique without self-loops and a disconnected node. Equal values require real return walks for plus. One repeated slot is a control. |
| `disjoint`, `direct` | Distinct roots on both sides, either separated or joined by a single edge. |
| `duplicates`, `sorted` | Four demanded pairs repeated in interleaved order with witness tags and exact duplicate rows. The sorted control orders by every projected column. |
| `geometric`, `long-inverse` | Increasing powers of two from both ends of a chain, then inverse searches over nested spans. |
| `hub`, `anchor` | A high-degree root in reverse target order, plus a missed target. The fixed-source version tests the existing anchored shortcut. |
| `nonempty-return`, `identity`, `absent-link` | Self-loop, two-edge return, non-returning active node and absent graph ID. Identity on two bound columns requires active-graph membership. |

An independent one-sided fixed point supplies Boolean reachability for each distinct source. A separate test reconstructs the tiny graph and VALUES rows from their serialized inputs and computes all-pairs reachability by Floyd–Warshall. Every manifest includes the typed multiset digest and a distinct ordered-row digest under [the benchmark canonicalization](../bench/vldb/run_queries.py). The latter tests stable replay for a fixed plan. Across engines an unordered SELECT has no guaranteed row order. Root degree sums count the initial directed adjacency lengths once per distinct endpoint. They do not measure traversal events, decoded edges or seeks.

The tiny fixture's `graph.json` and `batches.jsonl` use synthetic integer labels. `oracle_index` points into the JSONL from zero. The 15 known-predicate two-column batches preserve input duplicates. The other three cases are a same-slot control, a fixed anchor and an absent predicate. For a database trace, map IRIs using the actual snapshot, including the off-graph value. Local labels are not storage IDs. Keep raw mappings, query text, demand IDs and traces private for real data. Compare traversal work to an oracle only under matching adjacency order, event definition and certificate policy.

The rectangle extension compares two independent unary relations with explicit VALUES for the same n × (n+1) demands. Each source has three walks to two targets. The Boolean closure therefore returns 2n rows and `COUNT(*)` returns the integer 2n. This measures the effect of producing the demands and of consuming rows versus counts. It does not by itself demonstrate lazy enumeration.

## Check the tools

```sh
cargo test --locked --manifest-path "$c/Cargo.toml" --target-dir "$work/build"
cargo clippy --locked --manifest-path "$c/Cargo.toml" --target-dir "$work/build" --all-targets -- -D warnings
python3 -B -m unittest discover -s "$c" -p 'test_*.py'
python3 -B -m unittest discover -s "$g" -p 'test_*.py'
```

## Public evidence and independent whole answers

The [static ledger](../bench/results/crj-reference/static.json) records all 2,658 classifications in hash order. Regenerate it with the command above and compare bytes. It includes structural information and case identifiers. The underlying WDBench files and the data remain separate downloads.

The [independent answers](../bench/results/crj-reference/independent-v1.json) cover ten locally observed CRJ cases. This is an additional diagnostic set. The original outcome, including any timeout or cap, stays in each full sweep. The ten bags contain 732,075 rows including duplicates, one empty answer and 709,993 rows from `c2rpqs/143` alone. This last bag exceeds the primary 100,000-row limit. The check establishes full reference fingerprints at a larger resource limit. It makes no elapsed-time comparison.

[HdtClosure](../bench/vldb/crj/reference/HdtClosure.java) uses ARQ to parse each pinned query and reads the checked derived-55-v1 view of the original HDT. It joins positive link atoms using its own numeric edge tables, expands sequences through fresh hidden positions and computes complete one-direction closures. It does not share the TripleLight planner, ID order, traversal cursors or meeting rules. It rejects syntax beyond this narrow fragment and non-IRI result cells. It requires all closure slots to be bound by links. A positive path starts with an empty set of arrivals. The seed appears only after a cycle. Each row of the link join contributes once when all its path conditions succeed. The Python reader expands the dictionary and hashes sorted typed rows with multiplicity, including the variable names. Common dependencies include the source snapshot, mapping of 55 terms and fingerprint convention.

The [development record](../bench/results/crj-reference/development.json) includes a configuration error and the stopped first attempt at `c2rpqs/126`. That attempt treated a repeated constant as a join key and explored unrelated bindings. The final join ordering uses shared slots for connectivity. All completed earlier bags match the final check.

Use the existing [HDT setup](../bench/vldb/wdbench/README.md) for the Java tool, private HDT and reverse index. Set `src` to the same WDBench checkout as above. A JDK is required. The checker builds the extra classes in a temporary directory. Java receives a 4 GiB heap by default. The checksums include both the pinned tool and the sources compiled for this run.

```sh
python3 -B bench/vldb/crj/reference/closure_check.py "$hdt" "$work/answers.json" \
  --source "$src" --tool "$tool" --index "$index"
python3 - "$work/answers.json" <<'PY'
import json, sys
from pathlib import Path
reference = json.loads(Path("bench/results/crj-reference/independent-v1.json").read_bytes())
actual = json.loads(Path(sys.argv[1]).read_bytes())
for key in ("answers", "query_sha256", "mapping_sha256", "hdt_sha256", "index_sha256"):
    if actual[key] != reference[key]:
        raise SystemExit(f"reference mismatch in {key}")
PY
```

## Paired trials and product counts

Use the tested release directories for `main` and `candidate`. Each needs `triplelight` and `wdbench-ids` from the same revision. Diagnostics require the experimental CRJ implementation. An ordinary release does not emit CRJ events. The baseline explicitly clears these controls. A disabled arm runs the candidate executable with all CRJ controls off.

```sh
export RAYON_NUM_THREADS=4
driver=bench/vldb/crj
python3 -B "$driver/workloads/products.py" "$work/products"
"$main/triplelight" build-disk "$work/products/graph.nt" "$work/store" --build-external
"$main/triplelight" verify "$work/store"
for mode in ids http; do
  python3 -B "$driver/trials.py" "$work/products" "$work/store" "$work/$mode" \
    --main "$main" --release "$candidate" --mode "$mode" \
    --policies main disabled paired meeting filter retire hub matching \
    --warmups 1 --blocks 2 --runs 3 --memory-mb 256 --timeout 8
  python3 -B "$driver/check_trials.py" "$work/$mode"
done
```

For a separate work ledger use new output paths and add `--diagnostics`. Inspect the emitted strategy and the factor statistics to confirm dispatch before interpreting a policy. Product fixtures include common hubs, misleading first neighbors, two disjoint hubs, diagonal positives, disconnected negatives, skewed axes and inverse paths. Construction uses linear space and a sort of the generated edges. Expected counts follow directly from each graph construction. Small odd and even fixtures are checked independently by explicit closure.

Each block starts an independent process for every arm and then in reverse order. The next block rotates the starting arm. Every diagnostic and warmup record remains in the sample stream. A query enters the common completed set only when all attempts pass, including warmups. Percentiles use nearest rank on the retained requests. Serial throughput divides their count by summed client drain time. The sum of medians aggregates two starts per block and takes the median over blocks for each query. Process high-water marks are cumulative for that worker. Resource failures, incomplete evaluations and disagreement remain visible. Any disagreement prevents a verified summary.
