# Filtering positive closure and comparing paired work

This is a fixed-tape mathematical control, independent of storage and native measurements. All graphs are synthetic. Run from this directory with Node.js and a shell with pipefail.

    set -eo pipefail
    shasum -a 256 -c SHA256SUMS
    node trim.js | cmp trim.json -

## Conventions

Use one directed simple graph, positive closure, bound sources S, targets T, and any demand subset of S × T. Preserve the original term order in both orientations. A forward FIFO starts with its source already queued, emits every examined edge including repeats and loops, then END for that row even when empty. Enqueue each vertex at most once. A nonempty return to the root is a real discovery for positive closure. Reverse is the transpose with its corresponding fixed order. A label is a directed edge or END(row), not the previous neighbor, raw code, posting offset, exhausted flag, clock or storage address.

Affirmative direct proof is a first positive arrival at the opposite endpoint. Negative proof is full exhaustion. The mixed model additionally allows a common reached interior vertex, including every intersection of previously retained discoveries. A meeting at an endpoint is dominated by the opposite direct proof. Two empty walks at a common root are never a p+ proof. No pruning that changes a tape's order, reranking, target-specific shortcuts or omitted queues are included.

## Projection and exact tape embedding

Let K consist of vertices with both a nonself incoming and nonself outgoing edge. Take A=S ∪ K and B=T ∪ K. Retain edges u→v with u in A and v in B. A nonself edge itself supplies one required neighbor at each endpoint, so it needs only the tests u in S or nonself indegree(u)>0, and v in T or nonself outdegree(v)>0.

Every distinct-endpoint positive pair has a simple path. Each interior vertex has both required neighbors. A shortest nonempty diagonal witness is a loop or simple cycle, and all its interior vertices also qualify. The tested loop survives whenever its root belongs to both S and T. Filtering cannot create new paths.

For a forward root s, filter the old events by exactly two rules.

* Retain precisely the projected edges.
* Retain END(x) precisely for x=s or x in B.

This produces the new tape literally. A reachable nonroot x has a nonself incoming edge. If x is outside K, it can have no nonself successor. In particular every erased nonroot row is sterile. Every nonself arrival at a vertex in B comes from s or a reachable vertex with a nonself outgoing edge, hence a member of A. An omitted self-loop cannot change FIFO order, since its row is already discovered. Deleting sterile arrivals, their sterile row intervals, and unscheduled loops therefore commutes with first discovery, FIFO expansion and retained row completion. Equivalently the old waiting queue projected to surviving vertices evolves exactly like the new waiting queue. Reverse exchanges A,B and s,t.

All first target arrivals survive. The only exceptional first positive return is to the root itself, retained whenever it is a requested target. Any useful interior meeting vertex w has a nonself predecessor and successor along the two nonempty subpaths. Thus w lies in K, and its first positive discoveries in both directions survive. This preserves every nondominated direct or meeting certificate. It does not preserve every repeated target hit or every dominated endpoint meeting. For S={0}, T={1}, the graph 0→0, 0→1, 1→1 loses both loops. Vertex 1 is still discovered on 0→1. The last END may become a different row.

This statement concerns the full deterministic tape for a root, and also its prefix through the last required direct test. It does not concern the actually consumed prefix in two separate schedule runs. A projected run can reach a previously unused cursor.

## Feasibility and optimum

Let r_v(i) count retained events among the first i events of root v. This is a monotone integer map taking 0 to 0, with increments in {0,1}. Represent a positive demand's success region by upward closure of its direct corners (a,0), (0,b) and, for mixed, (f_w,r_w) for every useful interior meeting w. For a negative demand the two direct corners are the exhaustion lengths. The new region is exactly the upward closure of the old corners mapped in their two respective coordinates. Negative exhaustion maps correctly because a full original tape maps onto a full filtered tape.

Consequently mapping every component of any feasible prefix vector through its own rank function preserves all answers and never raises total private event cost. This proves OPT_new ≤ OPT_old separately for direct and for mixed. Any simultaneous extension below requires that the same procedure use the same kind of certificates in both runs.

## Stronger result for the fixed-order eager paired procedure

Advance both endpoints by one event per full paid round, even when the first delivery alone would settle the pivot. Preserve all progress. Process a common ordered list of distinct pairs, skipping already satisfied pairs. This includes rechecking prior intersections at each pivot. Each positive round can be assigned to one endpoint whose next ordinal the chosen feasible vector must include: otherwise that vector could not certify the currently unresolved pair. Assigned ordinals are distinct. Thus paired work is at most twice the matching prefix optimum.

In fact each cumulative demand prefix costs no more after projection. Let x,y be the old and new vectors so far, and define

    Φ = sum_v max(0, r_v(x_v) − y_v).

On one demand let d and e be old and new paired round counts, possibly zero. For each of the two coordinates the signed difference r_v(x_v)−y_v changes by at most d−e. Primes below mean after that demand.

* If d>e, at least one final signed difference is nonpositive. Otherwise a projected witness below both r_v(x'_v) would come from an original corner strictly below both x'_v, contradicting minimality of d. The positive part on that coordinate has no increase, and the other increases by at most d−e.
* If e>d, at least one final signed difference is nonnegative. Otherwise the old completing corner maps strictly below both y'_v, contradicting minimality of e. On the nonnegative coordinate the positive part falls by at least e−d. The other cannot increase.
* If equal, neither positive part increases.

Therefore ΔΦ ≤ d−e. Summing from zero bounds new paired rounds plus the ending potential by old paired rounds, for every demand prefix. This argument works for any two-coordinate upward success regions related by the exact same per-root rank contractions. It needs neither disjoint query components nor preselected endpoint orientations.

This gives paired_new ≤ min(paired_old, 2 OPT_new) ≤ 2 OPT_old. It does not compare a direct procedure to a mixed optimum. Twelve parallel two-hop intermediates give direct optimum 14, direct paired work 28, and mixed optimum and work 2. It does not price production costs, seeks, compressed dictionaries, page transfers or cache misses. Changing the common order also matters. In a two-leaf outward star, asking the later sorted goal first costs two paired events, and asking the earlier first costs four.

## Stronger filters and a boundary

All loops except those at demanded diagonals may be erased when only those demands and useful first hits matter. For full Cartesian preservation keep diagonal loops at S ∩ T. An interior first arrival never needs a loop. Repeat the local nonself filter to a fixed point if desired. Every pass has the stated contraction, and contractions compose. A queue of newly unsupported edges permits degree peeling without repeated global scans.

An optional stronger pass uses the forward cone F reachable from S including S itself, and the reverse cone R reaching T including T itself. Retain u→v precisely if u in F and v in R. The surviving edges are exactly those on some S-to-T walk, with both ends in F ∩ R. A discarded forward-reachable vertex cannot lead back into R. Its entire discarded branch has no effect on discovery of surviving vertices. The analogous reverse argument gives the same contraction.

Beware taking the union of individual demanded-pair walk corridors when the demand set is sparse. It does preserve all walks for each requested pair, and hence both prefix optima cannot increase. To see the latter, a retained witness's canonical shortest path from each root survives, since it extends to a requested walk. Sorted FIFO orders rows by shortest distance then the lexicographically first shortest path. A retained geodesic preserves its parent's order key, and deletion cannot improve any competing row's key. The witness arrival therefore cannot move later. Negatives have no new rows or edges. But irrelevant rows can be reached by different parents and move relative to one another. The sparse fixture removes only 0→3 and breaks subsequence order. Paired direct rounds change from 7,7,2,6 to 4,8,5,6, increasing total events from 44 to 46 despite the same direct optimum of 23. Merely proving componentwise nonincrease of individual thresholds is weaker than proving common rank contractions.

## Applicability to factorized demands

A list of rectangles or a bag of pairs can supply the common sequence without materializing the Cartesian products. The requirement is the same logical ordered expansion in both runs, up to ignoring an obligation whose direct or mixed certificate has already been obtained in that run. A repeated pair consumes zero after its first occurrence and stable deduplication preserves the prefix comparison, including the original occurrence index. The bound also holds at the end of each rectangle. No assumption is made that the order is sorted. It must be common. A procedure that chooses a new order from projected degrees, advances many roots in a joint round, discards progress, or certifies whole rectangles by additional rules needs its own analysis.

For a Boolean p+ filter, replay the original rows or factors with their original multiplicities against the committed endpoint decisions. This preserves accepted multiplicities because positive reachability agrees pairwise. There is no promise on numbers of walks, exact-length path bags, variable predicates, p* identity or domain membership after filtering, arbitrary queries on the projected graph, or unregistered endpoints.

## Price and execution boundaries

Only private logical events count here. Filtering and materialization, metadata, membership tests, factor traversal, queues, deduplication, output and memory are additional terms. With identical nonnegative fixed overhead C, adding C to both compared schedules preserves their order and the factor-two inequality against the comparator with the same C. An extra projection build on one side must be charged separately. The proof gives a gross event saving, not net speed or space.

If event prices are fixed, nonnegative and inherited by the retained labels, mapping prefixes also proves monotonicity of the corresponding weighted offline optimum. This argument alone does not extend the count-based paired scheduler. With S={0,1}, T={2,3}, a single loop at 0 and row-major demands, paired rounds per pivot change from (1,1,0,0) to (1,0,0,1). The projection activates forward root 1 for the first time. Keeping END(1) at price 100 and every other event at price one changes paired weighted work from 4 to 103 although the event totals remain four. An address-based posting price, persistent shared tickets, LRU misses or a different compressed layout can also change costs. A previous-neighbor seek token or an exhausted flag need not survive literally when its edge or END label does.

Changing order can arise even with the same heuristic. Add 3→1 to the outward star 0→1,0→2, use S={0}, T={1,2}, and sort by increasing reverse degree then target ID. The extra edge disappears. The original ordering 2 then 1 costs two events before and after filtering, while recomputing the order changes it to 1 then 2 and raises the cost to four. Prefix monotonicity also does not promise per-pivot or per-root monotonicity.

## Verification

The exhaustive control enumerates all 512 directed graphs including loops on three vertices and all 49 nonempty source/target set pairs per graph. It checks exact edge and END filtering, 186624 direct or interior-meeting corners, also checks loop stripping and a complete-cone pass, and checks the potential over 147456 demand transitions. There are 1708 individual round increases, yet no cumulative increase. On the 21504 set instances with at most four demands, an independent prefix-vector search checks both optima and both paired bounds. The sparse and changed-order controls deliberately retain counterexamples. Graph and event counters are synthetic only.

An additional 1024 seeded graphs exercise 2054 rectangles with 8371 pair occurrences, including 2279 repetitions. The verifier checks both models at every demand prefix and checks equality after first-occurrence deduplication. The explicit diagonal controls cover a self-loop, a length-two cycle and an isolated root. All checks operate only on the synthetic event semantics above.
