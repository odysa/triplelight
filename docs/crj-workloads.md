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
