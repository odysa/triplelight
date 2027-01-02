# How many probes does a small set of join keys induce?

The [guarded bridge study](../embedded-link-budget-01/) reversed
query 168 when a fixed type test admitted at most 512 candidate
keys. We tested the same rule on 16 previously unmeasured query
combinations. **It lost 22 of 48 completions in aggregate compared
with keeping the original direction.** The independent counts
explain why a small guard can coexist with wildly different demand.

These are generated embedded ID queries over the same local
1,253,567,798-edge Wikidata graph. Only the separately reported
168 control comes from the original WDBench corpus. Neither panel
estimates full-corpus throughput or cold-cache performance.

## Counting probe demand without enumerating bindings

The template has edges A(x,v), B(x,c), type(c,T) and R(c,w).
The first grid crosses A in {P1082, P625}, B in {P17, P131},
T in {Q6256, Q35657} and R in {P36, P150}. With the guarded side
driving, let C contain the keys satisfying the type test and
having a nonempty R posting. Write b(c) for the incoming B degree
and r(c) for the outgoing R degree. For this shape the number of
logical requests to the point cache in a complete traversal is

    D = sum over c in C of b(c).

For each surviving c, the operator visits each incoming bridge
rank once. The point probe on x supplies the A posting. Products
with the r(c) values and all A ranks are formed downstream of that
probe, so they do not multiply the request count. A cache hit still
counts as a request. This identity excludes partial walks and says
nothing about physical reads or elapsed time. The independent
[HDT counter](counts.cpp) also computes answer multiplicity as

    sum over c in C of r(c) times the sum of degree_A(x) over B(x,c).

At 50 type matches, the observed D is 171 for P17 and 217,035 for
P131. At 188 type matches it ranges from 78,139 to 12,512,431.
The type count bounds successful keys after reversal, not the
work saved by reversal.

## Two rules and their limitations

All arms use the previous compact short cache, delayed 32-bit pool
and guarded replay. Normal keeps the planner direction. Repeat
uses the earlier 2–512 type cardinality and 1 MiB availability
gates. On these templates repeat always requests reversal.

The new rules retain those gates. Let S be the smaller of the two
predicate edge counts for A and B. A preliminary guarded traversal
sums bridge widths and stops at the first crossing. It requests no
binding ranks and never emits a solution. The final plan starts
from scratch after the probe releases its workspace. A declined
or over-budget pilot keeps the original orientation. Read faults
propagate. The policy uses only a partial observation of D and the
two predicate counts. S is a proxy for the alternative driver,
not a bound on its storage traffic.

The [first rule](plan.md) reverses when D exceeds floor(S/16).
It assumed a point request was expensive relative to a scan step.
On the first grid it kept all 11 repeat completions and gained 14,
but still lost 13 and gained five against normal. For example, with
A=P1082, B=P131, T=Q6256 and R=P36, normal completed in 395 ms
in the relaxed pass. The rule took 5,008 ms. All four P1082/P131
combinations exceeded the trigger and missed all timed deadlines.

## Revision and separate test grid

After observing the P131 losses we [froze a second rule](parity/plan.md).
Parity compares D directly with S. We kept the same shape,
memory and guard checks. The original grid is now tuning data.
The second grid crosses {P569, P577}, {P27, P495} and the same
two type tests with P37 fixed. It includes both empty results.
All numbers below are from the second build, using the same
two-second cooperative deadline, 16 MiB tracked budget and three
rotations per query.

| Grid | Rule | Completed | Completions/s | Mean peak B | Max peak B |
| --- | --- | ---: | ---: | ---: | ---: |
| Original 16 | Normal | 33/48 | 0.62792 | 46,464 | 50,368 |
| Original 16 | Repeat | 12/48 | 0.14264 | 117,207 | 391,296 |
| Original 16 | Parity | 39/48 | 0.78780 | 93,121 | 391,296 |
| Additional 8 | Normal | 12/24 | 0.49907 | 34,752 | 108,096 |
| Additional 8 | Repeat | 18/24 | 0.63580 | 83,229 | 348,264 |
| Additional 8 | Parity | 12/24 | 0.49900 | 34,752 | 108,096 |

Parity preserved all normal completions on the tuning grid at
about twice the mean peak reservation. On the additional grid
it always chose normal. It missed nine completions that repeat
achieved and recovered three others. Median paired time among
common successes was 1.1243 times normal. The first-grid gains
did not generalize. Neither new rule should become the default.
For the separate 168 control, normal finished 0/3, repeat 3/3
and parity 3/3. Tail latency still reached the deadline on both
generated grids. Tracked reservations exclude process and graph
state. File cache state was uncontrolled.

## What the edge counts missed

For the reverse traversal the corresponding demand is the sum
of B outdegrees over subjects having an A edge. A subject with ten
A edges contributes its B outdegree just once. This is a directional
predicate co-occurrence statistic. It can differ radically from the
smaller predicate size because only subjects present on both sides
generate probe requests.

| A / B | S | Actual reverse requests | Distinct probe keys |
| --- | ---: | ---: | ---: |
| P1082 / P131 | 680,971 | 679,742 | 67,800 |
| P569 / P495 | 1,272,843 | 403 | 83 |
| P577 / P27 | 4,097,492 | 189 | 40 |
| P577 / P495 | 1,272,843 | 475,453 | 622 |

For P577/P27 under Q6256 the original direction issues 2,891,009
logical requests. Parity chose it because S exceeded this count.
The two fixed arms took 8.608 s and 0.969 s respectively on the
relaxed pass for the same 207 answers. A separate [HDT scan](overlap.tsv)
explains the discrepancy. S overstated the actual reverse request
count by over 21,000 times. This factor concerns requests only.

**Retrospective diagnostic.** Picking the smaller actual request
count per query and looking up its fixed-arm results gives 39/48
and 21/24 completions. Neither engine used the overlap statistic.
The calculation excludes its acquisition cost, makes no prediction
for new data and does not measure a speedup. A future test should
price a bounded set of directed predicate-pair statistics and check
its coverage, update cost and sensitivity to cache-key skew.

## Evidence

The [ledger](report.txt) covers 378 timed attempts and 75 relaxed
attempts. One 240 s relaxed run stopped after 158,700,512 rows.
An additional verification-only retry delivered all 193,478,240
rows and matched the other direction's bag digest. All completed
counts matched independent HDT enumeration. We checked 50
direction-specific binding digests across 25 queries. These digest
checks use the engine for bindings. They are weaker than independent
row-by-row RDF comparisons. See [reproduction and limits](reproduce.md).
