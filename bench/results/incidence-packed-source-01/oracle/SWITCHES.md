# A probe lower bound with matching algorithms

This note concerns one constructed family of queries on a legal Coarse I frame. It does not predict the cost of the chosen encoding on real data. It identifies precisely where skipping can fail even with all margins known.

## Model

The query is COUNT(*) for the three occurrences of P in

~~~sparql
?x :P ?a . ?x :P ?y . ?b :P ?y .
~~~

Let B = 2^b with 9 ≤ b ≤ 19. Use q = 2 complete blocks, n = 2B, R = 64 and t = n/4. These dimensions allow mode I. We prescribe the mode and do not claim that a particular planner would choose it. The algorithm has the family description and all frame metadata for free, including the packed S, E and O axes, every histogram and navigation sample. Its only unknown input is the n-field main array. A probe returns exactly one contiguous 64-bit window inside that array, with origins at multiples of s bits, where s belongs to {64,8,1}. Every origin is measured from main bit zero. Exact computation between probes is free. Hashes, identities that leak an instance, extra indexes and precomputed query answers are unavailable.

## Construction

Give each switch i its own run of three subjects and three objects, in that order on each respective axis. Shift the following local row and column ordinals by 3i. Neither endpoint set is reused on its own axis by another switch.

| Bit | PSO pairs | POS-to-PSO local slots | Bag count |
|---|---|---|---:|
| 0 | 01, 02, 10, 20 | 2, 3, 0, 1 | 8 |
| 1 | 00, 02, 11, 20 | 0, 3, 2, 1 | 9 |

Here 01 denotes subject 0, object 1. Row and column degrees both equal (2,1,1). The rows are unique RDF pairs. Every query assignment stays in one switch because both shared variables are incident within that switch. Hence C = 8t + H where H is the number of one bits.

Each switch contributes four slots within exactly one block. The object counts per block do not vary, so every histogram, walk offset, sample and hot roster coincides. The S, E and O columns are identical. Use the same encoding choices across instances. The two inverse vectors differ only in local fields 0 and 2. Their block-local slot values have a common additive offset divisible by four, so each difference flips bit 1 exactly. With zero-based least-significant-bit packing, the only changed absolute bit positions are

~~~text
a_i = 4ib + 1
z_i = (4i + 2)b + 1.
~~~

This is a degree-preserving two-by-two switch. The special feature here is the location of its observable differences on the actual wire.

## Optimal exact reads

Since z_i − a_i = 2b < 64, reading either changed bit identifies the entire switch. Legal origin indices touching switch i form the integer interval

~~~text
L_i = max(0, ceil((a_i − 63)/s))
R_i = min((nb − 64)/s, floor(z_i/s)).
~~~

These endpoints are nondecreasing. On any deterministic exact execution, leaving an interval untouched permits changing just that switch. All responses on the observed path remain identical by induction over adaptive probes, yet C changes by one. Thus the probes made on every path must hit every interval. The same argument holds almost surely for zero-error randomized execution, by fixing randomness and using that the family is finite.

Conversely, any hitting set suffices on this promise family. Read its windows, compare against the known zero pattern and sum each recovered bit once. The optimal count is ordinary interval stabbing. Choose the right endpoint of the first untouched interval and continue. Every chosen interval in this procedure is disjoint from all earlier chosen intervals, which certifies the matching lower bound.

[The resulting counts](switches.tsv) include a family with 2,048 edges where 320 aligned reads are necessary, against 256 with any byte origin and 171 with any bit origin. At b = 16 there is one switch per aligned word and exactly half as many arbitrary-origin reads suffice. These are information probes. An unaligned physical load can require two hardware accesses.

## Relative error

Suppose a deterministic algorithm may return a real-valued estimate with relative error at most δ, 0 ≤ δ < 1, on every instance. The worst-case optimal cost is minimum partial interval stabbing with exactly this omission allowance

~~~text
U = min(t, floor(16δt / (1−δ))).
~~~

For necessity, run the algorithm on the all-zero instance. If u intervals are unhit, the same transcript also permits C = 8t + u. The allowed output ranges intersect only if (1−δ)(8t+u) ≤ (1+δ)8t, giving u ≤ U.

For sufficiency, use a fixed set of probes hitting all but u ≤ U intervals. Count the visible ones. The possible answers range from A = 8t + visible ones to A+u, with A ≥ 8t. The same inequality holds for A, so a common valid estimate exists. For example their harmonic mean has worst relative error u/(2A+u). Consequently adaptivity cannot reduce the deterministic worst-case cost on this family. No query probes are necessary at δ ≥ 1/17. Integer-only output and randomized approximation with a failure probability are separate models.

For general b define j(i) as the first later interval with L_j > R_i. Let D(i,k) denote minimum probes for intervals i onward with at most k misses. One option skips i. Otherwise move a probe covering i to R_i, which cannot lose any later interval previously hit by it because their right endpoints are at least R_i. This gives the familiar recurrence

~~~text
D(i,k) = min(D(i+1,k−1), 1 + D(j(i),k)).
~~~

Omit the first choice at k = 0. The value vanishes if the remaining number of intervals is at most k. At b = 16 the optimum is t−U aligned probes or ceil((t−U)/2) arbitrary-byte or arbitrary-bit probes. An unaligned probe can intersect two adjacent switches and cannot intersect three.

[The checker](switches.py) rederives changed bits from all 64 settings of six switches, enumerates literal bindings and verifies every allowance for 16 switches at each width and alignment against direct set cover over legal windows. It also checks exact rational tolerances on 1 through 32 switches. The toy subproblems test the argument independently of the two-block production geometry.

## Scope

These conclusions use a promise on the exact relation family. They do not limit indexes with extra summaries. In particular, storing H in ceil(log2(t+1)) bits would answer this one query without any probes, and at least that many bits are needed for a fixed-length summary to do so since t+1 distinct answers occur. Different predicates, term restrictions or richer workloads require a different analysis. The switch, greedy interval result and partial-cover recurrence are classical tools. The calculation applies them to this packing and to a specific RDF bag count.
