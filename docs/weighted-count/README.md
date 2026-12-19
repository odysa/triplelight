# Computing grouped SPARQL counts without materializing the join

**Development result.** On a 10,096,064-triple BSBM graph, the four existing BI Q3 texts together ran **3.74× faster** in the median paired process. The operator combines overlapping work in two grouped subqueries. It requires no new persistent index, precomputed answers, or dataset-specific rewrite. This is a warm embedded experiment against TripleLight's own execution paths.

## Where the work went

A review can have multiple dates and products. Q3 asks for the ratio of counts in adjacent windows, per product. It sorts by that ratio and product and returns ten rows. The [original query](../../bench/profile/v4/queries/bi100/m002_p01_q3.rq) has separate GROUP BY subqueries and a HAVING clause. The old global star shortcut could multiply degrees, but rejected grouped joins. Even the optimized flat COUNT operator first materialized bindings at the width of the entire query. HAVING can also introduce a second copy of the same aggregate in the algebra.

| Before | After |
|---|---|
| Plan the two subqueries independently | Prove that both count the same star and expose the same key |
| Read and filter matches in each branch | Evaluate a mask for each candidate date ID using SPARQL expressions |
| Build full bindings and group them twice | Accumulate one vector of multiplicities per center, then per key |
| Project and join group rows on the product | Keep keys present in both groups and apply each local HAVING |
| Compute ratio, order and limit | Use the original ratio, ordering and limit operators |

In the [12 GiB development sweep](../development-results/matched-12g.tsv), four Q3 texts accounted for 1,816 of 3,104 ms summed BI medians. That historical server workload motivated this experiment. It used a different build, dataset scale, and timing boundary.

## Exactness

Let `D(r,d)` and `P(r,p)` denote membership in the date and product relations, and let `F(d,i)` be 1 exactly when the real filter accepts date d in subquery i, including SPARQL errors as rejections. For each product and lane the result is

```text
W(r,i) = sum_d D(r,d) F(d,i)
C(p,i) = sum_r P(r,p) W(r,i)
```

Each binding has one center, one product edge and one accepted date edge. Distributing over the sum counts each binding exactly once. Distinct RDF date terms can pass the same filter and both must count. Overlapping windows can increment both lanes. If one review contributes only to January and a different review only to February, the product must still survive. This is why intersecting the reviews themselves would be wrong.

For a general admitted star, conditioned on the center, all non-key leaves are independent. Multiply their filtered run lengths and add the product once per surviving key edge. When the center is the key, multiply all run lengths. Every counted variable must be bound, so a zero count means there was no group. The proof does not apply to COUNT(DISTINCT), OPTIONAL or repeated leaf variables. Oversized intermediate products saturate above the u64 result domain until all factors are known. A later zero annihilates them. A final overflow produces an error.

## Two execution paths

The [executor](../../crates/triplelight-exec/src/agg/weighted.rs) needs only the two predicate-first orders already present in the four-order disk format. PSO sorts by predicate, subject, object. POS swaps the last two columns.

* **Streaming merge.** Open each spoke in center order, using PSO or POS according to its direction. Cursors cross storage batches. Reduce filtered runs in place, keeping the key spoke last. A bounded memo per filtered spoke amortizes repeated term tests. For fixed query width the work is linear in input edges scanned plus output groups, independent of the size of the join product, assuming constant-time group lookup and filter evaluation. For variable star width add the cost of visiting each spoke per candidate center.
* **Tiled transpose.** For a two-spoke star with a range on the non-key object, reuse the [existing interval proof](../../crates/triplelight-exec/src/range.rs). Union at most 128 candidate object IDs across the windows. Recheck every object against each lane, then open one POS list per accepted object. Data outside the ordered base dictionary, including overlay terms, must be included in the proof or the plan declines. Each list contains a given subject at most once under RDF set semantics. **The number of lists certifies the byte width of the counters**, even on arbitrarily high-degree subjects. Scatter each object's mask into a tile of 32,768 consecutive center IDs and read the tile while scanning key edges in center order. The two-lane tile takes 64 KiB. It is separate from posting buffers, the group hash table, term caches and result rows.

Let K denote key edges, H the postings visited, L the open lists, T the tile width and B the number of tiles. Excluding range proof and index positioning, the tiled work for a fixed lane count is O(K + H + B(T + L)). Only key-bearing regions start tiles. After `4 + 4 ceil(K/T)` tiles, the next untouched center becomes the inclusive lower bound of the streaming merge. The prefix and suffix never share a center and feed the same group table. In particular, groups spanning that boundary need no deduplication. The cap bounds clearing work even for widely scattered IDs. This is a work bound, not a latency guarantee.

The prototype declines stars with more than 64× imbalance in predicate cardinalities. When nonempty candidate postings total less than 1/64 of key edges, it retains the existing probe plan. There are also fallbacks for a selective range on a larger star, explicit wide-table modes, active dataset views, forced spill, and input bindings. Low tile memory can trigger the streaming path. These constants are heuristics, not universal crossover points. The merge can still lose on sparse data. The ordinary range plan remains essential.

The shared plan requires two direct projected count subqueries with identical pattern lists, one shared grouping variable, distinct output aliases, and optional pure HAVING. COUNT(*) and COUNT of a bound variable are supported. Filters must decompose into pure, single-leaf conjuncts. The existing order proof excludes sensitive enclosing aggregates and slices without provably unique ordering. No general subquery equivalence check is attempted. Named graph, inferred view and wide-table execution retain their existing paths when these guards decline. Use EXPLAIN to inspect `count-weighted` or `count-weighted-pair`. A `postings` note indicates selected object lists, `hits` counts their full lengths before center pruning, and `merge=1` indicates that a merge ran for some or all of the domain.

## Measurements

Median milliseconds across five fresh processes per dataset. Each process contributed a median of four timed queries per arm and text. The Q3 sum is computed **within each process** before taking medians. Speedups are medians of paired baseline/fused ratios, so dividing the displayed columns need not give the reported ratio.

| Input | Baseline | Shared merge | Separate groups | Fused | Speedup | Paired range |
|---|---:|---:|---:|---:|---:|---:|
| BSBM m000 | 15.69 | 61.34 | 10.77 | 6.59 | 2.42× | 2.33–2.52× |
| BSBM m001 | 32.11 | 41.96 | 21.00 | 13.73 | 2.35× | 2.11–2.58× |
| BSBM m002 | 105.22 | 50.16 | 30.20 | 21.46 | 4.64× | 4.35–5.70× |
| BSBM m003 | 66.21 | 42.20 | 24.42 | 16.65 | 4.12× | 3.79–4.53× |
| **Four BSBM texts** | **224.98** | **196.10** | **88.14** | **60.04** | **3.74×** | **3.58–3.95×** |
| Low fanout | 135.38 | 76.90 | 57.17 | 33.06 | 4.07× | 3.73–4.32× |
| Sparse dates | 8.61 | 40.84 | 9.84 | 6.43 | 1.41× | 1.27–1.85× |
| High fanout | 219.50 | 54.04 | 67.87 | 40.41 | 4.72× | 4.40–7.07× |

The **shared merge alone regressed m000**. Its early filtering still scanned a broad date predicate covering non-review subjects. The tiled plan used 56 lists across both windows and only 15,943 candidate postings on that case. On m002 the same number of lists covered 413,652 postings, yet the result had just 15,153 joined products before slicing. The performance gap between separate and fused counts shows the additional benefit of sharing work even after per-branch optimization. The high-fanout fixture produced 2,040,176 qualifying bindings across both baseline branches from 640,000 input triples. None of these observations establishes a full-suite speedup.

### Measurement contract

* The [driver](../../examples/weighted_count.rs) times Rust `query_with` through decoded results, including parsing and planning. It excludes opening the snapshot, building statistics, serialization, and transport. Linux x86-64 cloud VM, AMD EPYC 9V74, four CPU quota, 16 GiB cgroup, four Rayon workers, stock release settings without default features. No other engine was timed. Shared hardware, no CPU pinning or cache eviction.
* Baseline disables count pushdown in the same binary. Q3 previously had no applicable index count shortcut. Shared merge disables range pushdown. Separate swaps the two triple patterns in the second subquery to break exact pattern matching without changing variables or answers. This is a query rewrite control and may affect planning. On the sparse fixture both separate branches reverted to ordinary range probes. Fused runs the unchanged query with default options.
* Each process runs a baseline warm-up and one traced warm-up per arm, then a balanced four-round Latin square. The BSBM text sequence reverses in even processes. Every timed result is compared to the serialized baseline, including order and term encodings. Independent Python checks enumerate the counts and verify all returned product IDs, their order, and float ratios. These are generator-specific checks, not an independent general SPARQL implementation.
* The three controlled graphs use the m002 text. Low and sparse have 500,000 reviews with one date and product each, drawn over 140 and 2,800 days respectively. High fanout has 20,000 reviews with 16 dates and 16 products each. None of these three graphs is BSBM.
* Base revision `e5f0b33ae2a8cbd405d75c1bb2b8ab5e77cb5343`. The measured prototype preceded one guard limiting optional filter memo growth under an explicit memory budget. The runs used no such budget. Raw samples, traces and checked answers accompany the patch. This is exploratory work on cases used during tuning, with no held-out or cross-engine claim.

See [reproduction instructions](../../bench/weighted_count/README.md) and the [research agenda](research.md).

## Validation

The final build passed all 178 tests across the query, explain, plan_trace and spill targets. The tests include a center spanning batches, overlapping windows, HAVING on a repeated count, overlay changes, a fragmented-ID switch mid-scan, low memory, and a 2^63 count without enumerating the join. The pinned W3C SPARQL 1.1 query suite passed 352 of 353 on both stock and candidate. Both failed cast-decimal. Workspace Clippy passed with all CI features. The structure gate reported the same six field leaks in RDFS and wide tables on both checkouts. The allowlist is unchanged.

A separate one-block confirmation after the optional memo limit gave 245.23 ms baseline and 63.45 ms fused across the four texts (3.87×). It passed the same answer checks and is excluded from the five-block statistics.

## Comparison after merging main

Revision `8229174` introduced a separate shared-count executor. After merging it, the same five-process harness compared the weighted path with the existing shared-count path, which remains active with count pushdown disabled. The trace confirmed that the existing plan used `shared-count-join-dense` for all four BSBM texts. On the same warm disk snapshots, the sum of per-process medians was 135.19 ms for the existing path and 52.17 ms for the weighted path. The median paired speedup was 2.53×, with a range of 1.89–3.23×. All outputs passed the independent checks. This was a development run on a shared VM with concurrent compilation and tests.
