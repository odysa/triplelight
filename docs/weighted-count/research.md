# A research direction for TripleLight

**Working title** — Shared, bounded-memory evaluation of grouped graph queries over bidirectional RDF indexes

The compelling question is how an embedded RDF engine can adapt the *orientation and representation* of a join while evaluating multiple aggregates, using the indexes it already needs for lookup. The prototype answers a small part of that question. It deliberately leaves SPARQL operators outside the proven fragment to the existing evaluator.

## The paper's main experiment

Consider two queries with the same number of matching dates. In one, those matches are concentrated on reviews that point at a few products. In the other, most dates belong to unrelated offers and the matching review IDs are scattered. A global selectivity threshold cannot distinguish these cases. The engine needs information about **which center ranges are shared**, the cost of moving between the two index orders, and how much independent fanout the next operator will discard.

Construct a controlled experiment holding predicate counts, date selectivity, output groups and result size fixed while varying ID locality and overlap. Apply an order-preserving renaming within the RDF term domain only when appropriate. To destroy locality while preserving equality, instead randomly relabel center IRIs and use queries that never compare their strings or order them. Keep type tags and query constants valid. If the advantage disappears after relabeling, the paper must explain how to handle fragmented IDs. That is a more informative result than another favorable average.

## From a special case to an architecture

1. **Compile a counted region.** Root a fixed-predicate acyclic BGP at the single grouping variable. A child returns a map from the separator variable's ID to a vector of counts. Local deterministic filters are masks. Sibling messages multiply pointwise, and eliminating a variable sums along matching predicate edges. Prove that the child subtrees are independent given the separator. Start with COUNT of always-bound variables. Keep DISTINCT, partially bound keys, correlated expressions, volatile expressions and order-sensitive operations outside this rewrite until separate proofs exist.
2. **Share physical edges across subqueries.** Canonicalize private variables and independent pattern order, preserving distinct graph scopes, result aliases and grouping keys. A lane is one subquery's component in the vector. Compile the common subtrees into a DAG and place masks at the earliest safe node. Materialize the projected variables only at its boundaries. Merge overlapping filters by term ID. Account for extra live state and refuse sharing where materialization costs more than repeated streaming. The present implementation recognizes two syntactically identical lists only.
3. **Choose a direction for each range.** For each edge compare a small set of operations on the same read snapshot. Sparse incoming IDs favor ordered prefix probes. Dense ones favor center-ordered merge. A bounded set of qualifying objects favors transposing their posting lists into a local counter array. Charge for compressed blocks decoded, retained posting buffers, key edges scanned, clearing counters and group lookups. Use exact prefix counts and the first occupied center as starting signals. Sample occupancy and rejection rate as the streams advance.
4. **Use a certificate for every narrow counter.** The current byte proof follows from RDF triple uniqueness and the number of accepted lists. Deeper messages are weighted, so a count of lists alone no longer bounds the product. Track a conservative sum of per-list upper bounds for addition and a product bound for independent children. When this bound is too loose, use a narrow tile with a full-width exception table or widen before an operation can overflow. Test the exception rate and the cost of promotion. Never truncate a result.
5. **Switch plans without restarting.** Treat a complete center range as the unit of progress. All lanes commit contributions for centers below the frontier exactly once. When changing orientation, reopen all required indexes from the same snapshot at the first untouched center. Keep the group table. Multiple centers can contribute to a key on either side of the switch. This invariant is already used for the tiled-to-merge transition. Generalizing it to joins of multiple edges and partially aggregated spill runs is still open.

For one range, a useful theoretical baseline is rent-or-buy. Let S be the cost of a complete sequential pass and P the accumulated cost of all sparse probes. Probe in ascending order until cost reaches S, then scan the unprocessed suffix. Under additive costs, suffix cost at most S, and maximum indivisible probe cost b, total work is at most `2 min(P,S) + b`. If P is below S the algorithm pays P, otherwise probes cost at most S+b and the suffix costs at most S. This familiar argument is a starting point for analysis. It does not cover cache interactions, misestimated S or switching among three access methods, and it is not a theorem about the prototype's heuristics.

## What to implement next

**First target — [BI Q1](../../bench/profile/v4/queries/bi100/m002_p00_q1.rq).** It tests whether the approach extends beyond one star. For each product p, compute

```text
A(p) = number of matching producer edges whose producer has the requested country
B(p) = sum over reviews of p of the number of matching reviewer edges
       whose reviewer has the requested country
count(t) = sum over products of type t of A(p) × B(p)
           restricted to t typed as ProductType
```

Do not assume one producer, one reviewer, or exactly one type. Use compact membership sets for the two country restrictions when appropriate, aggregate reviewer counts by review, carry them through reviewFor, and multiply only at products surviving both sides. A country filter selecting a single producer may justify starting at that producer and probing reviews instead. Compare the two directions. Q1 and Q3 together represented about 77% of summed BI medians in the repository's historical 12 GiB sweep. Only Q3 has been measured with this work.

**Second target — cyclic regions with trees attached.** Peel independent acyclic branches down to their join keys. Retain the existing leapfrog or binary operator inside a cyclic core and attach only weights whose dependencies are satisfied. On LUBM Q9 separately test whether building small lookup tables for low-degree edges beats repeated seeks. Observed functional dependencies are workload hints. A safe implementation must check uniqueness on the current snapshot or represent exceptions. Defer cyclic generalization if plain tree queries already provide broad evidence.

## Prior work and rejection risks

| Existing line of work | What it already explains | Necessary comparison |
|---|---|---|
| Neumann and Weikum, RDF-3X, PVLDB 2008 | Multiple permutations and aggregated indexes | Global star counts, ordinary prefix counts and ordered scans |
| Abo Khamis, Ngo and Rudra, FAQ, PODS 2016 | Variable elimination over joins and aggregates | Fixed-order elimination on the same relations |
| Bakibayev et al., Aggregation and Ordering in Factorised Databases, PVLDB 2013 | Aggregation without flat cross products | Same factorization without index switching or sharing |
| Neumann and Moerkotte, characteristic sets, ICDE 2011 | RDF star correlations | The repository's planner with exact counts and characteristic statistics |
| Tentris and sparse tensor RDF execution | Joins as tensor operations | Sparse contraction with equivalent index-build and memory accounting |
| Shared scans, multi-query optimization, and predicate masks | Reusing reads across consumers | Shared merge, separate tiled groups, and fused tiled groups |

These are related-work leads, not a novelty clearance. In particular, neither degree products, sparse multiplication, sharing a scan, nor the rent-or-buy bound alone is a defensible novelty claim. Search recent work on join-aggregate algorithms, graph pattern aggregation, adaptive sparse matrix kernels and shared execution before settling the contribution. The proposed contribution to investigate is a costed, resumable **physical** operator for shared bag counts with provable bounds on state and no new persistent index. The existing demonstration manuscript describes packaging. A research submission needs a separate argument and evidence.

## Experiments that could falsify the claim

* **Freeze the rule and the query set first.** Include every BI template, aggregate WatDiv and LUBM, as well as real logged queries over Wikidata such as WDBench. Report syntactic eligibility, actual use, fallbacks and share of baseline time. Include unaffected queries, empty answers, ties, failures and regressions. Avoid extrapolating the speed of four texts to a suite.
* **Measure the entire cost.** Pair a stock build with the candidate and the ablations on identical snapshots. Compare with tuned QLever and at least one embedded SPARQL engine such as RDF Fusion or Oxigraph. Keep embedded and server results separate. Include a well-indexed, predicate-partitioned DuckDB translation with the same aggregation rewrite. Prove result equivalence before timing against independently frozen answers. Compare complete ordered results under a total order and multisets otherwise.
* **Explain crossovers.** Sweep selectivity, masks per query, list overlap, degree skew, ID fragmentation, predicate imbalance, group cardinality and overlay churn. Compare fixed plans, adaptive decisions, and a per-range offline oracle. Report candidate and actual edges, compressed bytes decoded, L2/LLC misses, groups, spill bytes, peak RSS and counter promotions. The prototype trace's hits field is not an I/O measurement.
* **Test resource limits.** Run at 10M, 100M and, if available, billion-triple scale, with warm and controlled cold caches, constrained memory and 1–N threads. Account separately for load time, any auxiliary data, time to first query, and the first-use dictionary proof. The new loops are serial. Compare parallel baseline execution at each setting. Parallelize by disjoint center intervals only after measuring how much merging local group tables costs.
* **Report uncertainty.** Use independent fresh-process blocks, counterbalance arm order, and publish paired per-query and suite ratios with uncertainty over blocks. Five blocks here are exploratory. Use the repository's [evaluation plan](../eval-plan/PLAN.md) for the dedicated run. Keep the checked timing boundary explicit.

**Decision rule.** If most natural queries miss the rewrite, or gains vanish against fixed-direction factorized plans, present this as a targeted optimization. A stronger paper would show that the adaptive choice reliably captures most of the oracle benefit on held-out graphs and stays close to the generic engine when the rewrite is unsuitable.
