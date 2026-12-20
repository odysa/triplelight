# Wave 52 · Grouped scores with key-dependent eligibility

The [Wave 23](perf-vldb-wave23.md) control that tested `BOUND(?product)` took 65.514 ms over HTTP on this boot. It now takes 3.551 ms in the paired comparison through `2b5d2cc7`. A key that can vary across groups needs a different rule. Groups with identical counts can disagree about a string predicate. They can still share an arithmetic score.

## What the evaluator can reuse

```mermaid
flowchart TD
  subgraph Before
    A[Grouped counts] --> B[Count only predicate and score per pair]
    A --> C[Key in HAVING sends groups to general evaluator]
    B --> D[General value sort for descending keys]
  end
  subgraph After
    E[Intersect positive counts on bound key] --> F[Reduce proved conjuncts]
    F --> G[Count only gate cached by count]
    F --> H[Key test evaluated on each group]
    G --> I[Reuse accepted scores by count pair]
    H --> I
    I --> J[Certified key prefix or full comparator]
    J --> K[Materialize selected rows]
  end
```

* Positive counts and bound keys follow from the two matched edges. Removing a true conjunct preserves errors in the other operand. A pure key-only test shared by both sides is evaluated once. Other tests see their respective subquery rows. The count literal can be reused even if eligibility cannot. Score evaluation still requires a pure expression over the projected counts.
* The dictionary orders serialized IRIs. A suffix byte smaller than `>` can put a longer IRI below its proper prefix in dictionary order. For a descending cut of size `k` keep `2k + 16` candidates plus the first excluded serialized key. After removing the common opening bracket, every excluded value is strictly smaller than its own spelling with the closing bracket. If the kth retained value reaches the largest excluded spelling, no excluded row can tie or win. Otherwise the ordinary comparator decides. Retained ties use original positions. Small inputs, large cuts, unsuitable dictionaries and long candidate IRIs can also fall back.

## Isolated comparisons

The graph from `gen_bsbm` has 1.6 million reviews across 80,000 products. These are **synthetic grouped workloads**. All paired reports use one n2-highmem-4 boot, the same four-order manifest, four Rayon threads, statistics on and a 6,144 MiB cache. A mode starts A, B, B, A with two warmups and 13 measured executions per start for the 18 slices or seven for the eight filters. Each entry sums per-query means of the two process medians, in milliseconds. Each mode has a different boundary. HTTP drains SPARQL JSON over loopback, owned Rust decodes terms, and IDs stop before term decoding.

| Change | Suite | HTTP | Owned Rust | IDs |
|---|---|---:|---:|---:|
| `d516b087` → `17aa0f1c` descending cut | slices | 146.343 → 127.952 | 132.462 → 117.310 | 133.581 → 117.382 |
| `17aa0f1c` → `2b5d2cc7` separate eligibility | slices | 128.251 → 68.228 | 117.424 → 56.982 | 117.561 → 57.174 |
| `d516b087` → `2b5d2cc7` both | slices | 146.029 → 68.565 | 134.092 → 56.848 | 133.315 → 56.744 |
| `17aa0f1c` → `2b5d2cc7` separate eligibility | filters | 765.809 → 701.832 | 788.970 → 771.465 | 780.963 → 754.398 |
| `ade27897` → `c43b7c3a` dispatch once | slices | 76.409 → 76.074 | 57.058 → 52.487 | 56.855 → 53.229 |
| `c43b7c3a` → `57f499bd` reduce gates | slices | 76.163 → 75.353 | 53.474 → 53.522 | 53.397 → 52.983 |
| `ade27897` → `57f499bd` both | slices | 76.578 → 75.315 | 56.331 → 53.029 | 56.403 → 53.152 |
| `ade27897` → `57f499bd` both | filters | 713.155 → 260.697 | 720.544 → 259.486 | 734.105 → 264.174 |

Two queries account for the first large decrease. `key_desc` fell from 19.898 to 4.697 ms in the first HTTP comparison. In the combined comparison through `2b5d2cc7` only 5 of 18 owned and 4 of 18 ID queries got faster. The first filter implementation even slowed seven of eight owned queries, including `error` at 148.501 → 168.723 ms. Only `bound` brought the owned sum down. The later two changes together improved all eight filters in each mode. On the older slices, three owned queries still got slower, with the largest increase of 0.055 ms on `key_offset`. Two starts per binary provide limited evidence about small effects.

## Endpoints and validation

The following filter comparison spans intervening mainline changes (`d516b087` → `57f499bd`). Treat it as a direct endpoint measurement. The isolated pairs above provide the attribution.

| Query | Rows | http | owned | ids |
|---|---:|---:|---:|---:|
| both_suffix | 10 | 75.997 → 33.688 | 76.983 → 34.442 | 77.240 → 34.245 |
| one_suffix | 10 | 70.716 → 33.614 | 71.334 → 34.418 | 71.642 → 34.200 |
| complement | 10 | 86.449 → 38.683 | 86.096 → 39.511 | 85.491 → 38.850 |
| empty | 0 | 75.173 → 36.805 | 75.650 → 37.073 | 76.798 → 37.042 |
| error | 10 | 147.956 → 40.425 | 147.902 → 42.005 | 147.698 → 40.990 |
| descending | 10 | 80.123 → 33.555 | 80.788 → 33.910 | 80.153 → 33.716 |
| secondary | 20 | 147.476 → 38.961 | 146.421 → 38.703 | 145.874 → 38.777 |
| bound | 10 | 103.302 → 3.791 | 101.045 → 2.542 | 101.092 → 2.483 |
| Sum | | 787.191 → 259.521 | 786.219 → 262.604 | 785.989 → 260.303 |

[All twelve reports](../bench/results/vldb-wave52) retain both process samples, binary digests, query hashes and typed results. Filenames use `iribase`, `descending`, `keyed`, `scorebase`, `separated` and `countgate` for the six revisions above in order. The earlier pilot comparisons also include `base16` (`7f84ea8e`) and `packing` (`7960044d`), which span unrelated changes. Every slice matched the [Wave 23 report](../bench/results/vldb-wave23/direct.json). The [independent filter check](../bench/vldb/group_oracle.py) counts months from the review generation rule, selects products, ranks ties by lexical IRI and checks the complete ordered typed result including single-precision ratios. It also checks the disjoint predicates with no survivors and division errors in HAVING. Executor tests compare against the general evaluator.

Follow the [mode setup](../bench/vldb/README.md#compare-http-and-embedded-rust) with the synthetic `bsbm.nt` store. Use the current driver for both releases.

```sh
export RAYON_NUM_THREADS=4
python3 bench/vldb/modes.py synthetic:grouped-slices "$base" slices.json \
  --baseline baseline --release candidate --runs 13
python3 bench/vldb/modes.py synthetic:grouped-filters "$base" filters.json \
  --baseline baseline --release candidate --runs 7
python3 bench/vldb/mode_summary.py synthetic:grouped-slices slices.json \
  --reference bench/results/vldb-wave23/direct.json
python3 bench/vldb/mode_summary.py synthetic:grouped-filters filters.json
python3 bench/vldb/group_oracle.py filters.json
```
