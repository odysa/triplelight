# Filtering skewed compressed tails

The [complete-posting path](packed_tail.md) declines very uneven lists to avoid converting an entire index interval for a handful of seeks. This separate, disabled-by-default experiment tests whether locality can justify a bounded filter or a single retained target. It accepts a pair with at least 32 candidates, at least 512 target rows, and either fewer than 512 candidates or a size ratio above 16.

```mermaid
flowchart LR
  subgraph Before
    D[Both postings admitted] --> I[Intersection]
    U[Uneven pair] --> O[Original cursor]
  end
  subgraph After
    A[Uneven pair] --> H[Estimate candidate span in target directory]
    H -->|compressed target available| T[Build or reuse target words]
    H -->|local span| F[Select target blocks by fences]
    H -->|low expected reuse| C[Original cursor]
    T --> M[AND candidate masks]
    F --> M
    M --> E[Count or emit surviving IDs]
  end
```

## Block selection

For a candidate ID `x` under the target prefix, let `b(x)` be the index of the first upper fence at least as large as the composite key ending in `x`. If `x` is present it belongs to block `b(x)`, by strict ordering and the definition of an upper fence. The map is monotone. The smallest and largest set bits of any candidate word therefore delimit an interval of blocks covering every possible hit in that word. The search clips intervals to the exact target prefix, merges adjacent windows and skips uncovered blocks. Selected blocks pass normal integrity checks. Skipping a block makes no statement about that block's physical integrity. Offline whole-file verification remains necessary.

At most 1,024 nonempty candidate masks are held at once. The filter flushes only between checked source frames, leaving space for the next frame's 256 words. A word split across two frames contains disjoint bits on each side because source IDs are unique. The filter can revisit a boundary target frame across batches without duplicating a match. Within a batch, candidate and target words are both ascending. The algorithm retains a candidate word until the next target word so a word spanning multiple callbacks cannot lose a bit. AND gives exact membership and population count gives exact cardinality. The same order supports emission without a sort.

The two-window algorithm first charges 1 MiB of the existing target projection pool for the bounded read buffers, optional OSP windows, masks, ranges and frame workspace. It declines if the charge would require evicting existing postings. Release also occurs on cancellation and read errors. This is a logical charge. It does not replace measuring RSS. The target-only algorithm uses the ordinary complete-posting reservation and streams the other side by frame. No partial posting or query result enters the cache.

| `TL_PACKED_FILTER` | Physical strategy |
| --- | --- |
| Unset | Existing two-posting operator or ordinary cursor. |
| `sweep` | Coalesce the entire target span of each batch, including gaps. |
| `fence` | Coalesce only overlapping or adjacent block windows. |
| `target` | Build or reuse one complete dense target and intersect the source one word at a time. |
| `adaptive` | Reuse a resident dense target. Otherwise select from the span estimate and retention setting. |

For the adaptive decision, let `n` be the candidate count, `B` the target block count and `S` the span in blocks between the first and final candidate. When retention is available, `2S >= B` and `4n >= B`, attempt a target posting. A local or transient scan uses fences when `n >= 4S`. Otherwise the normal plan applies. The constants are experimental heuristics. They affect plan choice only. The arithmetic identity of every admitted strategy is independent of them.

## Reproduction and negative controls

Using the two release directories from the [core ablation](packed_tail.md), generate a distinct fixture with the additional predicates. At 262,144 centers it contains 1,402,467 triples. Tests 20 and 21 both admit exactly 257 candidates, one every 1,021 IDs in the generator and one contiguous group. Their actual numeric ID locality depends on dictionary assignment.

```bash
h=bench/vldb/packed_tail.py
python3 "$h" prepare "$work/probes" --items 262144 --needles
"$a/triplelight" build-disk "$work/probes/input.nt" "$work/probe-base" --build-external
for strategy in sweep fence target adaptive
do
  python3 "$h" bench "$work/probes" "$work/probe-base" "$work/$strategy.json" \
    --release "$b" --layouts adaptive --arms off decoded stream full --filter "$strategy" \
    --modes http owned ids --passes 2 --runs 7 --diagnostics \
    --only 03-strided 13-sparse 14-skew 15-tiny 20-scattered 21-clustered 22-half 23-reverse 24-misses
  python3 bench/vldb/packed_report.py "$work/$strategy.json" "$work/$strategy-summary.json"
done
```

Repeat the selected strategies with `--isolated` and fresh output names to compare first requests independently of warmed probes. The report separates HTTP, owned and ID execution, records failed attempts, and computes per-turn latency ratios against `off`. Values above one are regressions. Percentiles use nearest ranks for p95 and p99. With fewer than 20 or 100 samples respectively these estimates collapse to the largest observation. Serial query rate uses only the sum of timed latencies. It cannot estimate throughput under concurrency.

In the development replay, the fence filter visited 257 of 1,024 target blocks on the scattered case and two on the clustered case. Fewer blocks did not guarantee a faster query. Many individual positional reads lost to warm cursor lookups. Scanning the full target every time also lost on the clustered case. Retaining the verified target helped repeated scattered probes but consumed cache budget. For less extreme skew, adjacent batches sometimes reread boundary blocks and the recorded visit count exceeded the number of distinct target blocks. Keep both negative controls, report warm and first-request results separately, and leave these switches off until independent tests establish their scope.

## Diagnosing memory limits

A low execution count can reflect an unsuitable physical operator or a query whose final result exceeds the evaluation cap. The [component diagnostic](wdbench/packed_components.py) separates these by counting independent components of a basic graph pattern. It never gives credit for completing a SELECT from a COUNT.

For a BGP, connect two triple patterns whenever their variable sets intersect, including predicate variables. Keep each occurrence of a pattern. Two resulting connected components have disjoint variable sets. Every solution of one is compatible with every solution of the other. The cardinality of their multiset join is the product of the component cardinalities, including the case where a ground triple contributes zero or one. Multiplication uses unbounded integers in the diagnostic. A missing component count leaves the result unknown unless some other verified component count is zero.

This reasoning requires a pure inner-join BGP. The diagnostic only tokenizes the pinned multiple-BGP family. It rejects unrecognized syntax and uses the original query order within each component. Its count request is a separate optimizer workload on the same store and may fail. Counts from this engine do not constitute independent answer verification. Any disagreement with a known embedded result size is retained as a failure. The row cap alone cannot guarantee a response fits the byte cap.

```bash
v=bench/vldb/wdbench
python3 "$v/packed_components.py" "$WDBENCH_SOURCE" bench/results/vldb-packed-dispatch/pairs.json \
    "$WDBENCH_BASE" "$work/components.json" --http "$b/triplelight"
```

Use `--screen-only` to inspect structure without worker execution. The default run considers disconnected patterns only. `--include-connected` additionally counts connected patterns as one component apiece.
