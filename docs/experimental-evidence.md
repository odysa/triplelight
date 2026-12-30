# Experiments and replay guides

The reports below use different source revisions, graphs and query limits.
A replay checks the published records. A fresh measurement also requires the inputs
and engine builds in the corresponding protocol.

## Comparing answers and time

| Interface | What the timer covers | What to check |
| --- | --- | --- |
| Rust IDs | Query execution through creation of SELECT IDs | Decode against the same snapshot outside this clock |
| Owned Rust terms | Execution and conversion into owned RDF terms | Check the typed rows, including duplicates |
| HTTP | Request through receipt of the complete response | Check status and body completeness before grading |
| Language bindings | The operations named by the binding harness | Iterator consumption and JSON conversion vary across suites |

See the [interface protocol](../bench/vldb/wdbench/result-interfaces.md) for the individual clocks.
Compare policies on the same interface and the same verified query IDs. Count every attempt in
the completion table. Keep missing references, timeouts, resource refusals and answer disagreements
separate. Agreement between two TripleLight interfaces checks consistency only.

For supported SELECT responses, the [offline verifier](../bench/vldb/verify_select.md) checks
duplicate solution counts, unbound positions, lexical forms, datatypes and language tags.
It compares unordered bags by default. Require sequence equality only when the protocol fixes
a deterministic order. Blank nodes and RDF 1.2 terms need separate comparison rules.
The [earlier development tables](benchmarks-development.md) include policy-compatible answers
under their own rules. Keep those separate from strict matches.

## Can a developer ask about dependencies in either direction?

[Reviewing dependency changes](../bench/results/dependency-history-01/)
tests equivalent positive paths on 30 states from one project. On 37
review panels the default direct spelling cost 2.069 times the inverse on
repeat Rust IDs. With meeting CRJ the two timings were within 0.2% and
their combined time fell by 38.8%. The repeat HTTP spelling ratio missed
its 5% limit. The study preserves every delay, the stronger controls and
the exact limits of pricing rewrites from previously observed work. A
second acquisition passed both embedded conditions again. First-pass
HTTP missed its held-out direction criterion. The joint test failed
in both acquisitions.

## WDBench on Linux

The [verified import](../bench/results/wd-linux-import-01/README.md) contains 1,253,567,798 triples.
The [mapping](../bench/vldb/wdbench/README.md) replaces 55 objects affecting 56 triples. The four
indexes, dictionary and manifest occupy 26,451,598,094 logical bytes, or 21.1011 bytes per triple.
This one build took 1,787.28 seconds. Input, scratch and logs are extra.

Each full pass attempted 2,658 queries under a 12 GiB worker limit, with a 6 GiB cache and a
1 GiB query budget. The engine deadline was 60 seconds. Output was capped at 100,000 rows
and 32 MiB. The primary V3 reference covers 1,249 queries.

### Does less work mean lower latency?

The [synthetic path series](../bench/results/path-union-series-01/README.md)
tests several ways to find vertices that can return to themselves. On the
larger graph, routing cut predicate seeks from 26,545 to 25,040. Total
time increased in all eight comparisons with the unrouted search.

A [separate study](../bench/results/path-union-peers-01/README.md)
compares Oxigraph, stock TripleLight and two settings of the same adaptive
build. All 4,224 timed answers matched. The [chart](../bench/results/path-union-peers-01/comparison.svg)
separates HTTP from embedded Rust. Two earlier imports failed the graph
check and contribute no timings.

### Which memory refusals became answers?

#### Active vertices on Wikidata

We tested one query that asks which vertices lie on a cycle formed
by edges from either of two relations. The 1.25-billion-triple WDBench
snapshot had 179,616 candidate vertices for this query. At most 75 were
unresolved at once. In the [initial budget sweep](../bench/results/path-union-wd-budget-01/README.md),
a dense search first answered at 2 MiB among the tested settings.
[Sparse tracking](../bench/results/path-union-wd-sparse-01/README.md)
produced all 235 reference rows at 1 MiB on twelve fresh starts per
interface. A [paged stack](../bench/results/path-union-wd-bits-01/README.md)
then cut the peak charged to the component by 53.12% at 1 MiB. These are
query allowances and component charges. The process also holds a database
and caches.

What does the extra search bookkeeping buy? On the same selected query,
[tracking the oldest active entries](../bench/results/path-union-wd-age-01/README.md)
saved 374 of 717,598 edge seeks. Rust repeats took 3.56% longer and first
HTTP requests took 2.18% longer. A [three-window factorial experiment](../bench/results/path-union-age-factorial-01/README.md)
on separate synthetic graphs isolates two further changes. Skipping
aligned directory entries consistently helped nested cases. Remembering
exhausted ranges added little to that optimization. The results include
every memory refusal and slower block. No policy here changes the default.

#### Related search experiments

For a path that must return to its starting vertex, the search can often
skip successors that belong to the current component. On [synthetic graphs
with strict RDF identifiers](../bench/results/path-union-https-01/README.md),
tracking active ranks sped up nested cases by 9.33–13.71× over the
two-stack search. It lost 22 of 44 ordinary comparisons. A
[follow-up on the same graph families](../bench/results/path-union-probes-01/README.md)
found that remembering exhausted lists cut nested seeks by 27.2% while
repeated HTTP requests took 5.57% longer. These selectors remain experimental.
An [exact probe bound](../bench/results/path-union-certificate-01/README.md)
applies to reproducing a fixed ordered traversal. Computing only the final
answer can cost less.
A [longer Jena run](../bench/results/path-union-https-jena-01/README.md)
resolved three reference timeouts. Across the five trials, 13,982 calls
matched the reference sequence or multiset, 80 returned different legal
slices and 82 hit memory limits.

A [separate positive path study](../bench/results/path-union-wd-01/README.md)
selected one repeated-endpoint query and three controls. The two enabled
variants each answered the target on all 16 calls. Both baselines exhausted
the query budget on every target call. The [source checks](../bench/results/path-union-source-01/README.md)
identify the measured versions. In a [synthetic test](../bench/results/path-union-sparse-01/README.md),
sparse membership helped at 1 MiB but incurred 52 losses in 88 ordinary
timing comparisons. All path-union selectors remain off by default.

The [guarded WDBench comparison](../bench/results/wdbench-guard-coverage-01/README.md)
accounts for all 2,658 requests per setting and interface. Verified
answers rose from 1,236 to 1,247 in both embedded Rust and HTTP. The
same eleven memory refusals became verified answers. No verified
answer was lost. Sixteen complete answers outside the frozen reference
set and 1,395 incomplete requests still received no credit.

The ten settings ran as a bundle on a frozen build. The aggregate
replay counts coverage and changes of outcome. It cannot isolate
one setting, estimate latency or regrade the private answer bodies.

[Adding path reducers to the bundle](../bench/results/wdbench-guard-coverage-02/README.md)
on #766 also gave 11 gains and zero losses against stock on each
interface. The aggregate tables leave the overlap with the earlier
gains unknown. No reducer fired in the separate traced diagnostic,
so these counts give no evidence that reducers caused the gains.

[A separate response limit check](../bench/results/wdbench-guard-wide-01/README.md)
allowed 2,000,000 rows and 512 MiB for two selected reference answers.
With the ten guard settings, all four Rust and HTTP responses matched.
Stock timed out on all four attempts. Every match exceeded both original
limits. The full-sweep counts above keep their original limits.

### How long should a speculative join run?

A [four-policy follow-up](../bench/results/wdbench-pivot-limit-01/README.md)
cut the work limit for an experimental join from 67,108,864 to 65,536 units.
Both limits preserved the same 33 reference matches among 83 selected
requests per interface. The other 50 comprised 14 unverified responses,
six memory refusals and 30 output limits. Across four repeats of the
33 reference cases, both limits delivered all 132 matches per interface.
With the join disabled and the other controls retained, eight repeats
per interface hit the memory limit.

On the three selected regressions, all six paired median time ratios
for the original limit divided by the shorter limit exceeded three.
The shorter attempt was still slower than stock in all six comparisons.
The 2,624 assignments include gates and diagnostics. Only the repeated
calls enter those ratios. This panel cannot estimate a corpus speedup.

### Three expensive paths and three controls

[Six WDBench queries](../bench/results/wdbench-path-reducers-01/README.md)
isolate three opt-in operators on the same billion-triple Linux store.
The first-pass sums on the three selected expensive requests fell by
97.5% in Rust IDs and 97.0% over HTTP. Sums on the three controls rose
by 6.5% and 4.6%. Each ratio combines six paired blocks. The experiment
predates the final cancellation and trace checks. The archive preserves
the earlier blocked run and reconstructs the exact measured tree.

[A second run on merged revisions](../bench/results/wdbench-path-reducers-02/README.md)
verified 864 of 864 timed requests on the same six cases. First-pass
geometric means of paired target-time ratios were **39.55× in Rust and 34.31× over HTTP**
for #765 divided by #766 with all three reducers. The same comparison
on the three controls gave increases of about 4.3% and 5.1%. Within #766 the controls together showed
a small gain while [one short query](../bench/results/wdbench-path-reducers-02/controls/README.md)
still slowed down. Each experiment uses its own paired blocks. Neither
estimates the gain on all 2,658 requests.

[Holding the probe at position two](../bench/results/wdbench-path-reducers-03/README.md)
showed how much the first request mattered on #766. After a costly path,
enabling all reducers added 4.739 ms in Rust and 4.015 ms over HTTP to
the next query on average. After a short path, the changes were
+0.366 ms and −1.210 ms. All 24 diagnostic calls and 360 timed calls
matched. In the sessions with the costly first request, the five calls
together still finished much sooner with reducers enabled. The experiment
varies only the preceding request within each setting at this position.
It leaves the mechanism open.

### Does the next query benefit from those reads?

A [page residency experiment](../bench/results/wdbench-path-residency-01/README.md)
held the reduced plan fixed and changed which 45 pages a helper read.
Across equivalent treatments, the first path query averaged about 4.5 ms
less in Rust IDs and 3.9 ms less over HTTP. The helper's own read time
exceeded those savings. The next graph pattern was slower on both
interfaces, and the whole HTTP session was slower. All 190 calibration
and test calls matched stored references. Every arm used a helper.

The [proposed alternative](../bench/results/wdbench-path-residency-01/QUERY.md)
overlaps independent reads the current query must make. Its scheduling
bound assumes no contention. Whether enough reads are ready together
remains an open measurement question.

### Enabling saturated CRJ across the full corpus

[Six later sweeps](../bench/results/wd-linux-crj-01/README.md) compared earlier stock (M),
trial stock (N) and saturated CRJ (S). N and S used the same binary. Enabling CRJ with
saturated meeting cut summed native time on 1,236 primary matches by 10.54% on Rust IDs
and 11.47% on HTTP. Measured p95 increased by 0.72% and 2.51% respectively.

![Four path queries supplied 89% of the saving on both interfaces. Each sweep retained 1,406 incomplete attempts.](../bench/results/wd-linux-crj-01/wdbench-full.svg)

Removing the four leaves time ratios N/S of 1.013 on Rust IDs and 1.015 on HTTP.
For M/S, HTTP reverses to 0.985. The [tables](../bench/results/wd-linux-crj-01/RESULTS.md)
show the full failure counts. Incomplete requests accounted for over half the
[driver-time saving](../bench/results/wd-linux-crj-01/SERVICE.md). A separate diagnostic
observed eligible work on ten queries. Private traces recorded no saturation. Only the policy comparison
uses the full roster. The [selected-query study](#opt-in-prices-for-shared-reads)
addresses the narrower question of how two prices compare.

### Seven direction policies

The [direction study](../bench/results/wd-directions-01/README.md) kept the binary fixed
within each interface. A baseline and six competitive reachability join (CRJ) policies each ran once
on Rust IDs and once over HTTP, for **37,212 attempts**. Every pass returned the same 1,236 primary
matches and 16 further answers checked against supplementary references. Only the primary
matches enter the figure. The [outcomes](../bench/results/wd-directions-01/tables.md)
retain all 1,406 remaining assignments per pass, including memory refusals, output caps,
timeouts and cases outside the blank-node protocol.

![All six alternatives saved time on four path queries. On the remaining 1,232 primary matches each saved time in Rust and took longer over HTTP.](../bench/results/wd-directions-01/contrast.svg)

Negative differences mean less time than the baseline on that interface. An earlier run
identified the four queries. Removing them is a sensitivity check. For example, requesting
meetings saved 26.334 s over HTTP across all primary matches but cost an extra 9.580 s
on the remaining 1,232. The timed passes had no dispatch trace. Compare
[latency, individual regressions and whole-pass rates](../bench/results/wd-directions-01/metrics.md)
within an interface. The [release check](../bench/results/wd-directions-01/README.md#verify-the-release)
verifies the records and regenerates the diagram.
[Separate checks](#checking-wdbench-answers-and-traces) examine activation and answer verification.

### Ten selected path queries

An earlier observer found eligible pairs of bound endpoints in [ten queries](../bench/vldb/wdbench/paired_cases/crj.json).
The [rotation study](../bench/results/wd-rotations-01/README.md) used a different revision and
raised the output limits to one million rows and 512 MiB. Each policy occupied each of seven
slots once per interface. All [196 sessions](../bench/results/wd-rotations-01/protocol.md)
started fresh processes. Cold starts had no resident pages in the six monitored files before
launch. The runner skipped eviction before repeats.

![In each panel the baseline matched 63 of 70 attempts at 0.085–0.086 verified queries per second. Each opt-in policy matched 70 of 70 at 0.375–0.489 per second.](../bench/results/wd-rotations-01/throughput.svg)

[Verified throughput](../bench/results/wd-rotations-01/throughput.md) divides matches by total
session time, including startup, answer checks and all 28 baseline timeouts on `c2rpqs/143`.
Each successful answer to that query had 709,993 rows. The baseline omitted `--crj`.
The timed sessions did not record operator dispatch. Replay uses the recorded V3 grades.

[Paired latency](../bench/results/wd-rotations-01/report.md) uses the nine queries every policy
answered correctly in every block. For cold Rust IDs, the geometric mean of seven block ratios
of heuristic time to meeting time was 1.002 on those nine and [0.988 on all ten](../bench/results/wd-rotations-01/sensitivity.tsv)
in a post hoc check. Both are close to parity. This selected panel cannot predict performance
across all 2,658 queries.

### Capping the price of reuse

When several searches share a posting, a price can stop rising after the last possible copy.
Does that earlier cutoff improve response time? A [separate eight-policy study](../bench/results/wd-saturation-01/README.md)
varied the cutoff while keeping the certified copy budget fixed in the primary comparison.
All 2,560 requests matched their registered typed bag references. The frozen reference set
uses Jena for `c2rpqs/234` and HDT for the other nine cases. A
[later full-graph Jena check](../bench/results/wd-saturation-01/answers/README.md)
confirmed all ten bags, including five earlier timeouts.

![Cumulative divided by saturated policy time for ten WDBench path queries. Seven of eight blocks favor cumulative pricing on each Rust start. Removing query 143 reverses both HTTP means.](../bench/results/wd-saturation-01/figure/sat8-primary.svg)

Summed Rust ID time with saturation was 3.04% higher after eviction and 2.86% higher on repeat,
using geometric means over eight blocks. On HTTP it won five of eight blocks under
each start condition, but the losses were larger. Removing `/143` reversed both HTTP
averages. [The slower tail](../bench/results/wd-saturation-01/analysis/README.md#wall-throughput-and-tails)
appears in all four comparisons. These ten queries had already reached the path operator.
The arms occupied disjoint physical run positions. The differences are descriptive
and give no estimate of savings across WDBench as a whole.

### Combined policies

Two other comparisons varied several controls at once. Each ran its own P control.

| Comparison | Policies | Rust ID matches | HTTP matches |
| --- | --- | ---: | ---: |
| [W1](../bench/results/wd-linux-full-01/README.md) | Historical main A → experimental P | 1,236 → 1,239 | 1,236 → 1,239 |
| [W4](../bench/results/wd-linux-expanded-01/README.md) | P → expanded policy X | 1,239 → 1,246 | 1,239 → 1,246 |

Under X, each interface returned another 16 complete typed answers without a primary reference.
The 16 agreed with later independent checks and stay outside the primary timing set. The
remaining 1,396 outcomes per interface included 739 memory refusals, 651 output caps, three
timeouts and three cases outside the blank-node comparison rules. All seven new matches
came from P memory refusals. Six settings changed together. Operator activation requires
a separate trace.

On W4's 1,239 shared matches, total native time fell from 361.912 to 323.734 seconds for Rust IDs
and from 333.707 to 301.017 seconds for HTTP. The median and p99 of each latency series rose.
Removing the slowest 13 pairs per interface leaves only 0.870 and 0.335 seconds saved,
respectively. See the [full dispositions and sensitivity analysis](../bench/results/wd-linux-expanded-01/review/results.md)
for the single ordered pass per policy, timing definitions and output caps.

Run these offline checks from the root of a full checkout with Bash and Python 3.11 or later.

```sh
bash bench/vldb/wdbench/w1_replay.sh
bash bench/vldb/wdbench/w4_replay.sh
bash bench/results/wd-directions-01/check.sh
bash bench/results/wd-rotations-01/check.sh
bash bench/results/wd-prices-01/check.sh
```

The [Oxigraph 0.5.14 control](../bench/results/wd-linux-oxigraph-01/README.md) had 39,672 fewer
triples after import. The audit traced the deficit to decimal spellings. The graph check
blocked all query dispatch, so this run supplies no peer latency comparison.

A [later comparison of paid pivots](../bench/results/wd-unsealed-01/README.md)
recorded 11,040 lines, including four 2,658-query sweeps. The independent closing
digest is missing, so all 12 sessions remain unscored. None enter the comparisons above.

### Checking WDBench answers and traces

Two diagnostics revisited [ten registered queries](../bench/vldb/wdbench/paired_cases/crj.json).
These traces cannot establish which operators ran in the timed passes or how often CRJ
runs across the corpus.

[Activation counters](../bench/results/wd-activation-01/README.md) show 140 eligible
batches across Rust IDs and HTTP. The observer counted demand in 20 batches and left
evaluation to the ordinary engine. The six executing policies recorded traversal in the
remaining 120. Nine queries yielded 126 typed matches.
Query `c2rpqs/143` hit 12 output limits and two observer timeouts. On both interfaces,
the heuristic used fewer events than forward search overall. Forward search used fewer
across the nine verified queries alone.

The [independent Jena check](../bench/results/wd-arq-01/README.md) used
Apache Jena ARQ 4.3.2 on these ten queries. The control and four of nine targets
matched on the full mapped HDT graph. Five reached 900 seconds. On query-specific
projections the control and all nine targets matched. The original timing cohorts,
V3 grades and five full-graph timeouts are unchanged.
A [second full-graph check](../bench/results/wd-saturation-01/answers/README.md)
indexed all edges of seven predicates, kept HDT for other lookups and raised
the time allowance to 1,800 seconds. The control and all nine targets matched,
including the 709,993-row result for `/143`. The two changes make this an
answer check. Their individual effects on runtime are unknown.

The [Rust IDs study](../bench/results/wd-tape-01/README.md) varied response and recorder
limits independently. Of 80 attempts, 76 matched the typed reference, 76 matched the
historical event transcript and **74 passed both checks**.

![Query 143 needed both higher limits to pass both checks. Query 124 used 1,092 deliveries against 602 and 202 distinct cells against 98.](images/wd-answers-and-traces.svg)

**E** counts each neighbor or list end delivered to a search root, including repeats.
**U** counts [distinct posting cells](crj-posting-oracle.md#frozen-wdbench-comparison) by direction,
list and resume position within a request. On the verified empty answer for `c2rpqs/124`,
both policies used less than twice the optimum in E and more than twice the optimum in U.
The [historical minima](../bench/vldb/crj/prefixes/subset.md) apply separately to each
policy and cost on matching transcripts from the registered snapshot.

[Separate answer checks](../bench/results/wd-recovery-01/README.md) verified all six
comparisons on three queries by consistently renaming blank nodes across each answer.
For two large queries, six of eight attempts passed with limits of 1,250,000 rows,
512 MiB and 180 seconds including verification. Both baseline attempts on one
query timed out, one after an HTTP success header.

Use Python 3.11 or later from the root of a full checkout to verify the counts and digests.
The bundles omit private responses and event streams. Earlier counts remain unchanged.

```sh
python3 -IB bench/results/wd-activation-01/replay.py
python3 -IB bench/results/wd-tape-01/replay.py
python3 -IB bench/results/wd-recovery-01/verify.py
```

### Opt-in prices for shared reads

With the [six newer policies](../bench/vldb/wdbench/paired_subset.md#fixed-width-bids-for-two-way-search),
roots searching in the same direction can reuse a posting read. A result shared by
`k` roots counts as one distinct position (**U**) and `k` deliveries (**E**). The scheduler
charges a private price per delivery and a shared price once. These prices guide traversal.
They do not estimate time.

In the [subset runner](../bench/vldb/wdbench/paired_subset.md#package-and-run), compare
`--crj calibrated0-meeting` with `--crj calibrated-meeting`. Both reuse reads and allow
the two frontiers to meet. The first sets the shared price to zero. The second uses distinct
endpoint counts. Omit `--crj` for the default. The full passes and ten-query rotations
predate these policies.

The later [12-policy pricing experiment](../bench/results/wd-prices-01/README.md)
repeated the ten selected queries on the [mapped graph](../bench/results/wd-linux-import-01/README.md).
Of 5,760 calls, 5,712 matched their typed reference. Every [timeout](../bench/results/wd-prices-01/failures.tsv)
came from stock on `c2rpqs/143`. The reference was Jena for `/234` and HDT for the other
nine queries. Each successful call to `/143` returned 709,993 rows.

**The set of queries changes the conclusion.** The main test compared unit and
subadditive bids with sharing and meeting enabled in both. It used the nine queries
all 12 policies answered correctly in every block. The two pricing policies also
completed `/143`. Including it favors subadditive bids in all four comparisons.
On the nine common queries, only the repeated embedded run favored them.

| Interface and start | Nine common | Both policies, all ten | `/143` alone |
| --- | ---: | ---: | ---: |
| Embedded Rust IDs, cold | 0.9903 | 1.0044 | 1.0432 |
| Embedded Rust IDs, repeat | 1.0067 | 1.0117 | 1.0262 |
| HTTP, cold | 0.9919 | 1.0025 | 1.0216 |
| HTTP, repeat | 0.9932 | 1.0173 | 1.0660 |

Values above one favor subadditive bids. Each entry is the geometric mean of 12
ratios of elapsed query time summed within a block, unit divided by subadditive.
The [results](../bench/results/wd-prices-01/report.md) include every policy,
the peak worker memory charge and the effect of removing each block. On `/125`,
one cold embedded call took 1.501 times as long with subadditive bids. Another block
favored that policy by more than 1.5 times. The [protocol](../bench/results/wd-prices-01/protocol.md)
defines cold at process start. No operator trace was collected during timing.
In a [separate sensitivity check](../bench/results/wd-prices-01/sensitivity.md),
removing one block reversed the repeated embedded result. These small, mixed
changes leave the default in place.

Two more opt-in modes, `concave-paired` and `concave-meeting`, race a shared reserve
and retain partial private service per cursor. Their [integer clock and proof](../bench/results/crj-ticks-01/README.md)
cover a common hidden concave price. A [negative fan](../bench/results/crj-ticks-01/proof.md#one-graph-that-approaches-both-worst-cases)
can approach both endpoint bounds on one graph. The arithmetic and native worker
checks are separate from the earlier timings. Neither mode changes the default.

## Reachability and grouped counts

- [When does a projection pay for itself?](../bench/results/bi-pair-fold-01/README.md)
  compares two counts of reviews per product. When the snapshot could
  retain only one ordinary column at generated BI scale 11, sharing
  the product and date values reduced the time for six Q3 calls by
  a factor of 3.08–3.55 against the same program with the option unset.
  At scale 1 both ordinary columns fit. Forcing a projection lost all
  eight comparisons. Each total includes construction on the second call.
- [Can the engine use the columns it already has?](../bench/results/bi-pair-adaptive-01/README.md)
  tests that decision in a separate experiment. Compared with leaving
  the feature off in the same executable, the adaptive policy sped up
  six calls by 3.33–3.68× at scale 11 but lost six of eight comparisons
  at scale 1. Each Rust or HTTP estimate has two paired observations
  per opening condition.
- [Waiting for cold columns](../bench/results/bi-pair-probation-01/README.md)
  shows why two misses can mean different things. Giving a cold
  column one more probe avoided an unnecessary build at 3 of 64
  starting offsets in a controlled trace. A separate 7 MiB test
  still admitted a useful projection. These tests do not establish a time
  saving or explain the small-graph slowdown.
- [A seven-triple test for floating-point averages](../bench/results/bi-q4-float-01/README.md)
  isolates a separate numerical difference. For three equal prices,
  TripleLight returned 5592407.0 and Jena returned 5592406.5. Both
  studies retain all 80 scale-11 Q4 failures apiece, including baseline
  failures. Neither reports a speedup for the entire workload.
- [How much can input order change the answer?](../bench/results/bi-q4-orders-01/README.md)
  reconstructs all 40 price groups on the larger graph. Both recorded
  top tens can arise from stepwise binary32 addition if each group
  chooses its own order. This construction establishes possibility.
  It does not identify either engine’s actual input order. The equal
  prices in the small examples remove that source of variation.

- [When an ordered page exceeds one word](../bench/results/ordered-recovery-01/README.md)
  follows three trials from sorting tied prefixes to indexing endpoint
  groups. On twelve deliberately wide pages, median first-pass HTTP
  time dropped from 28.04 to 1.28 ms. All 164 slower comparisons against
  the earlier rank selector were narrow pages. Two launches of identical
  code differed by 18.96% at first-pass HTTP p99.
- [How much randomness does a plan need?](../bench/results/crj-price-lattice-01/README.md)
  uses a chain of minimum cuts to certify the smallest uniform draw in
  all 20 archived games. In the meeting game for query 143, three plans
  require at least 60,679,682,819 equal slots. Their cumulative endpoints
  fit in 24 bytes. An optimal sampler needs about 2.985 fresh fair bits
  on average. The claims depend on recorded projections.
- [Which choices require integer counts?](../bench/results/crj-price-free-01/README.md)
  shows why a reuse cap can matter even when the optimal price assigns
  it zero weight. With two such constraints, feasibility can already be
  NP-hard with no changes to positively priced costs.
- [How big can an optimal table get?](../bench/results/crj-price-precision-01/README.md)
  gives matching powers of total search work for fixed cap count. Even
  on paths, an integral optimal mean may require more than one slot.
  These bounds concern logical work on known search transcripts.
- [How many reachability plans must a planner retain?](../bench/results/crj-price-support-01/README.md)
  separates the number of distinct plans from the precision of a random
  draw. It proves sharp loss bounds for both restrictions. At small budgets,
  searching beyond the support of the recorded optimum improved 88 of 180
  finite comparisons. Only 22 values are certified over all plans.
- [Competitive reachability joins](optimizer.md#competitive-reachability-joins) were tested
  on [15 selected stress queries](../bench/results/crj-interfaces-1/README.md). A combined
  opt-in policy raised completion from 40/60 to 56/60 on each of Rust IDs, owned terms and HTTP.
  All 288 completed responses matched typed references. The other 72 hit memory limits.
- [When to keep a reachability answer](../bench/results/shared-scan-rentals-01/README.md)
  gives a proof and independent replay for a cache with paid forward and reverse scans.
  The model allows missed price predictions. The lowest-threshold admission policy cost 3,598
  units across eight synthetic traces versus 3,105 for fresh joint service.
  The experiment measures logical work and leaves the engine unchanged.
- [Repeating a subscription after an update](../bench/results/repeated-subscriptions-01/README.md)
  compares compiling one schedule against knowing exactly which answers change.
  Clearing all 64 slots between editions costs 193 extra units across 40 emulated
  rosters. Reading the direct schedule costs another 8,704. The study includes
  integer certificates, changed answers and counterexamples under different updates.
- [Operator traces](../bench/results/crj-visible-01/README.md) describe ten registered requests.
  A separate [pending-bit experiment](../bench/results/crj-packed-01/README.md) saved eight
  charged bytes on 180 of 432 requests. The maximum remained 2,184 bytes. These are internal
  memory charges. Process memory and elapsed time require separate measurements.
- [Grouped counts over ordered strings](optimizer.md#grouped-counts-over-ordered-strings) have an
  [independent checker for eight derived queries](../bench/vldb/sp2/group_counts.md).
  It verifies counts of matching solutions, distinct partners and distinct shared keys.
  The [serial comparison](../bench/vldb/sp2/ordered/README.md) covers 524 processes and
  4,192 successful calls. It predates the spill and empty-prefix checks. Only the
  [HTTP peer study](competitors.md#grouped-counts-over-http) compares engines.
  [Original SP²Bench results](../bench/results/system-sp2-v1/README.md) use different projections.
- [Positive-path counts](vldb/experiments.md#positive-path-count-replays) start from supplied
  weights. The [position table](../bench/results/role-first-01/links/README.md) and
  [gap pages](../bench/results/role-first-01/pages/README.md) used the same development products.
  With the same 128 KiB budget, 10-bit pages and the `fill` rule took less total count
  time than single entries on both layouts in every ordinary block. Removing the citations
  product reversed the median comparison on both layouts.

### Which vertices can connect two path steps?

For a two-edge pattern with fixed predicates and three distinct,
unbound variables, multiply the two directional degrees at each
possible pivot and sum the products to count bindings. On 1.25
billion mapped Wikidata triples, a [1.30 MB summary](../bench/results/pivot-counts-01/moments/README.md)
settled the 100,000-row test for 13 of 32 eligible whole queries.
A separate [exact count experiment](../bench/results/pivot-counts-01/README.md)
matched the HDT reference for 308 fragments in all 36 batches.
Deferring products at pivots wider than 16 features cut median build
time from 178.1 to 145.0 seconds. The file grew from 12.04 to
125.54 MiB and the median cold batch rose from 2.38 to 6.72 seconds.
Both cutoffs (16 and 64) slowed every paired cold and reopened batch.
These costs cover statistics built over an existing snapshot.

[Projection before a paired search](reachability-projection.md) filters
each ordered traversal without changing the first useful hits. Across
384 predicates the two projected readers used the same 32,436 events.
On a wavelet matrix, scanning cost 1.774 times full CRJ and seeking
cost 0.864. Every positive primary answer had a direct edge. On 28
predicates with deliberately included intermediate vertices, projected
forward search beat projected CRJ on all three layouts. The
[receipt and tail tables](../bench/results/reachability-projection-01/README.md)
include a 90% increase in the wavelet maximum. These are resident Rust
operator measurements. They exclude the cost of constructing the rank
sidecar and do not change the production planner.

## Skipping PSO blocks during merge joins

### When can a short list of IRIs change the next join?

Testing IDs on a PSO stream preserves its order. Reading one POS list
per object may remove most of the scan but changes the next join's
input. Restoring order can help a later merge. An observable callback
can also make a changed order a correctness error.

- [Source overlays and a failing test](../bench/results/iri-lanes-01/README.md)
  reconstruct both candidates. In the first, a stateful callback chose
  s1 instead of s0 despite a final ORDER BY. Its replacement keeps
  the stream for a pattern that fails the purity check. The latter
  candidate still failed the structure gate. Both diffs are historical.
- [Independent controls](../bench/results/iri-semantics-01/README.md)
  separate reference disagreements, bag multiplicity and named-graph
  support. The answer comparison retains the first Jena configuration
  and the separate runs after changing its optimizer switches.
- [The initial BI11 experiment](../bench/results/iri-times-01/RESULTS.md)
  reports 2,340 calls across IDs, owned RDF terms and HTTP. All agreed
  on this synthetic family. The result cannot rule out the callback
  error found by the separate test. The three-query comparison with
  the same executable's switches unset ranged from 11.56× to 18.33×
  for posting lists. Restoring order lost all 48 paired totals.
- [Guarded validation](../bench/results/iri-verified-01/README.md)
  matched 648 of 666 disk SELECTs. It keeps 18 unsupported GRAPH
  requests separate from ten successful N-Quads checks. A second
  model reconciles 16 counters on each of 45 activated plans.
- [Four panels after the repair](../bench/results/iri-cross-01/RESULTS.md)
  matched all 4,860 requests. When both orders could request direct
  extraction, merging by subject beat the simpler order on 38 of 48
  types4 pairs but on just 18 of the 48 three-query totals. The requested
  treatment is distinct from the operator observed in separate plans.
- [Replication protocol](../bench/results/iri-protocol-01/README.md)
  binds fresh builds and a separately checked six-file image. A fresh
  trial cannot establish byte equality to every historical working file.

The comparisons use fresh processes and repeated requests with an
uncontrolled OS page cache. They do not measure cold storage or
establish the use of an operator inside a timed worker.

### When can one omission cost several later misses?

A filter can leave a block out of a scan, then send more work to a
downstream cache. Two results separate the effects of capacity and
routing. Both start cold with a serial scan of distinct blocks. A fixed
ordered subset of the full scan is then read repeatedly.

- [Changing memo width](../bench/results/merge-cache-width-01/README.md)
  gives the exact maximum net loss in a two-level model. With 16 one-slot
  shards the worst loss rises from two shared misses at width eight to
  five at width 18. A single omission contributes at most two net misses
  in this two-level model.
- [Changing routes](../bench/results/merge-cache-routing-01/README.md)
  explains why the same intuition can fail deeper in a hierarchy. If
  downstream partitions only split, a saved read pays for any later miss
  at each stable cache. The route test also handles partitions that merge.
  With unrestricted supplies of distinct keys, the first unsafe merge
  into a cache of capacity q admits q + 1 extra target misses on one
  pass after a single omission.

The model counts misses at a specified cache. Concurrent traffic,
pre-existing contents, repeated keys in the first scan and wall-clock
latency need separate evidence.

### Can two more MiB change the cost of a skipped read?

- [Three cache sizes](../bench/results/merge-capacity-01/README.md)
  kept a Rust ID query fixed while changing whether the preceding
  merge could skip blocks. With a 162 MiB cache target, the next query
  took 8.2% less time. At 164 MiB it took 39.6% longer. The relative
  cost rose in all 16 matched blocks. Much of the change came from a
  faster baseline. These times describe the next query in isolation.
- [A forecast from the scan order](../bench/results/merge-capacity-model-01/README.md)
  matched 432 cache counters in separate diagnostic runs. At 162 MiB
  a held-out query incurred 1,120 fewer misses yet took 1.4% longer.
- [Apache Jena checks](../bench/results/merge-jena-01/README.md)
  compare 3,036 recorded responses across three experiments with four
  independently computed ordered answers. All RDF terms and duplicate
  counts matched. Jena supplied a check after the timed experiments.
- [When can an omission add two misses?](../bench/results/merge-cache-deletions-01/README.md)
  considers a simpler model. A cold scan of distinct blocks prepares
  a thread memo and shared shards. Repeated target scans use a subsequence
  of the original order. With an eight-entry memo and at least seven
  slots per shard, skipping a preparation read costs at most one later
  miss in total for that block.
- [Exact bounds for eight memo entries](../bench/results/merge-cache-eight-01/README.md)
  show how the conclusion fails on smaller shards. With a single slot,
  skipping one read can add three later misses. The synthetic database
  experiments do not meet all the assumptions of the proof.

### What did the skipped read cost the next query?

- [Three merge queries](../bench/results/merge-request-01/README.md)
  test Rust IDs, owned Rust terms and HTTP on 101,277,080 generated
  triples. With clustered keys the filter skipped 2,352 of 3,443
  candidate block visits. Request times fell by 1.96–2.75%. The
  dispersed query declined the filter and took 7.13–15.46% longer.
  A separate generator checked all 1,008 answers.
- [A split by request order](../bench/results/merge-predecessor-01/README.md)
  shows that all 30 paired calls to the dispersed query lost immediately
  after the clustered query. This exploratory analysis reuses the same
  observations. The policy applied to the whole process.
- [Changing the two policies separately](../bench/results/merge-crossover-01/README.md)
  isolates the effect of the previous request on a fresh Rust ID worker.
  At 256 MiB the earlier filter saved 3.29% on that request. The next
  query took 34.53% longer. The two times together fell by 1.20%.
  These are geometric means over 16 matched blocks.
- [A prediction at three cache capacities](../bench/results/merge-forecast-01/README.md)
  reproduced 1,152 raw counter values. At 128 MiB the target missed
  855 fewer times after the filtered request. At 256 and 384 MiB it
  missed 2,353 and 2,352 more times. The forecast was fixed locally
  before those diagnostics and covers neither bytes nor elapsed time.

### What does the filter do?

With `TL_MERGE_SIP=fence`, an eligible merge join uses sorted subject IDs
to skip compressed predicate–subject–object blocks. It tests the existing
directory before reading payloads. The exact join still checks the decoded
subjects. An equality at the last key can continue in the next block.

[Two matched synthetic experiments](../bench/results/merge-sip-01/README.md)
held the driving size, answer count and response bytes fixed across three
degree distributions. Each verified 864 full response bags. For the skewed
predicate, repeated Rust ID totals fell 34.77% and 36.88% relative to the same
binary with the switch off. Corresponding HTTP totals fell 0.59% and 6.62%.
HTTP repeat p99 rose in both. Dense repeat time increased on both interfaces.
At 24 calls per comparison, each p99 is the largest observed time.

![Separate rerun of the PSO comparison with both clocks and all slower pairs](../bench/results/merge-sip-01/repeat-paired.svg)

EXPLAIN on separate processes reported 384 skipped logical blocks per skewed
query. Dense and mixture declined. Measurements include the cost of trying a
filter that declines. No timed call records a physical read count. The studies
share binaries and used no page eviction. See the [original analysis](../bench/results/merge-sip-01/RESULTS.md)
and [rerun](../bench/results/merge-sip-01/REPEAT.md) for tails, throughput,
memory and order effects. The filter stays off by default.

A [placement experiment](../bench/results/merge-placement-01/README.md)
then moved only irrelevant rows. With the filter requested, all 96 admitted
block comparisons improved relative to the same build with the switch unset.
Paired ratios ranged from 0.558 to 0.639 on Rust IDs and 0.865 to 0.898 on
HTTP. Skipping 398 instead of 348 logical blocks improved six of eight
comparisons. On the alternating layout the filter declined and the request
lost 32 of 48 blocks. All 1,728 timed answers matched. The
[per-call summaries](../bench/results/merge-placement-01/calls.tsv) and
[paired results](../bench/results/merge-placement-01/pairs.tsv) include
the 23 slower calls out of 384 on admitted layouts and the rejected cases.

## Storage and construction

### Can one compressed graph recover both predicate orders?

The [1.25 billion triple conversion](../bench/results/incidence-billion-01/README.md)
uses 6.385 numeric bytes per triple, 23.17% less than PSO and POS together.
Both ordered streams match the input store byte for byte. Construction
starts from numbered PSO triples. The measurement excludes the dictionary,
parsing and producing the source stream's index.

[Segmented storage](../bench/results/incidence-segments-01/README.md),
[streamed writes](../bench/results/incidence-stream-01/README.md) and
[bounded reads](../bench/results/incidence-reader-01/README.md) are
independently reproducible. None changes the default engine.

### Can that same image produce all six RDF orders?

The [six-order audit](../bench/results/incidence-six-01/README.md) checks
1,253,567,798 rows per order. SPO, OSP, SOP and OPS matched live V5
reference streams byte for byte. PSO and POS matched the lengths and
SHA-256 digests from the earlier conversion. V5 derived SOP and OPS
by sorting groups from SPO and OSP. Its OPS reference sort wrote
596,487,456 temporary bytes even though the sampled directory stayed
empty. The shared reader held all predicates and peaked at 8.01 GB RSS.
These pipelines include reference work and backpressure, so their
durations cannot establish an isolated scan speedup.

### Can a compressed graph serve an ordered join page?

The [read-only guide](incidence.md) covers opening a verified image,
switching layouts and choosing an operator independently. The default
store and the default executor keep their existing behavior.

The [semantic checks](../bench/results/incidence-semantics-01/README.md)
cover 234 executions of 39 SPARQL requests on three views, each with ID
and owned-term results. The replay also checks ordered scans, prefix
lookups, seeks and 672 weighted pages. These are small correctness
fixtures. Their timings say nothing about throughput on the large graph.

### How much of a join must the engine read for a page?

The [Linux comparison](factor-pages.md) separates the cost of the index
from the cost of finding the first requested match. On 1,253,567,798
triples the read-only SEG1 image used 8.85 bytes per triple with the
dictionary, versus 21.10 for four-order V5. At fixed rank access, summed
API time fell about 47%. At fixed suffix access it more than doubled.

Within SEG1, weighted selection cut API time by 37–38% versus suffix.
Against V5 suffix, it won 76 of 78 repeat blocks but took 30–37% more
API time including the first request. The [ten-arm study](../bench/results/factor-pages-cross-01/README.md)
covers 13 bounded pages of two WDBench patterns through Rust IDs, Rust
owned values and HTTP. Both page-disabled controls hit the memory limit.
[Apache Jena checked the terms](../bench/results/factor-pages-jena-01/README.md)
on a reduced witness graph. Full-image offsets came from independent
HDT and V5 ranks.

The [synthetic macOS panels](../bench/results/factor-pages-mac-01/README.md)
isolate the cost of expanding skipped rows. The separate
[V5 study](../bench/results/factor-pages-linux-01/README.md) shows why
suffix access helps near the end but can lose on other pages. Use the
[historical source catalogue](../bench/results/factor-pages-source-01/README.md)
to identify each measured build.

### What does one bidirectional index cost at 100 million rows?

[Linux measurements](../bench/results/incidence-linux-01/README.md)
show 7.07 numeric bytes per triple against 20.76 and 31.88 for four
and six V5 orders. Full exports remain slower. Two exports failed
the original gate and stayed excluded after an independent check.
[The follow-up](../bench/results/incidence-rank-01/README.md)
holds bytes fixed across seven builders and tests four readers.
See the [sample](../bench/results/incidence-raw-kit-01/README.md),
[sources](../bench/results/incidence-history-01/README.md)
and [collection scripts](../bench/results/incidence-linux-kit-01/README.md).

### Which costs disappear when a join returns only a page?

[Two incoming joins on complete Wikidata predicate slices](../bench/results/incidence-pages-01/README.md)
compare the shared index with four and six physical V5 orders.
A compressed directory skips pairs before the requested interval.
Tests replay 1,148 ordered pages including empty and partial results.
The [paired protocol](../bench/results/incidence-panel-kit-01/README.md)
and [native readers](../bench/results/incidence-native-01/README.md)
separate directory construction from ordinal access. Faster native
access closes most of the gap on individual pages. The full logical
outputs were never materialized. These are numeric operators on two
slices, with neither an HTTP client nor a SPARQL optimizer.

### Can scans and joins share the same compressed memberships?

[One incidence image for six orders and two kinds of joins](../bench/results/incidence-joins-01/README.md)
builds disjoint products by predicate. Two incidence streams and a
reverse directory support six ordered scans. The same lists give
two-edge counts, indexed pages and weighted three-edge cycles.
The [mixed-direction analysis](../bench/results/incidence-joins-01/orientation/PROOF.md)
explains why keeping one term bounds preparation. An [accelerated
planner](../bench/results/incidence-joins-01/refinement/PROOF.md)
bounds retained two-edge extensions on that fixed support.
The corpus preserves a storage win that breaks an earlier elimination
plan. These are ID-level checks. No default engine path changes.

- [Compact validation strategies](../bench/results/slim-reader-modes-01/README.md)
  compare eight treatments over the same 36 original requests and 280 COUNT
  rewrites. All 161,792 calls matched. Only one of 16 settings cleared the
  stability screen against stock. The [guarded reader](persistence.md#experimental-compact-v5-directories)
  differs from the timed revision and has no measurement in that study.
- [Compact directories on WDBench](../bench/results/slim-wd-queries-01/README.md)
  cut cold readiness time by 34.6–35.4% for Rust terms and HTTP with
  statistics off. Request time rose in 15 of 16 comparisons. The
  [chart](../bench/results/slim-wd-queries-01/overview.svg) keeps 36 original
  queries separate from 280 derived counts. The default startup failed
  before any queries ran. A separate read-only registration verified
  all 45,504 calls.
- [Compact frame directories](../bench/results/slim-directories-01/README.md)
  saved 385,256,902 bytes across four index orders on the mapped WDBench
  graph. Storage fell from 21.1011 to 20.7937 logical bytes per triple.
  Reconstructing the original image reproduced all six reference digests.
  One import reached 637,374 triples/s without a paired control. Two separate
  synthetic studies disagreed on the direction of three of four query effects.
  HTTP p99 rose on both passes with range reuse in the second study.
- [Parallel file ingestion on macOS](../bench/results/positional-file-input-01/README.md)
  reproduced the reference image in 24 of 24 builds with the positional reader and
  16 of 24 with the original reader. The original rejected all eight builds reading
  a redirected regular file with two or four workers. With two workers and a named
  path the paired wall ratio was 0.9934. Omitting one of four blocks can change
  the sign. The file was read before each build. The image took 13.353 bytes per
  distinct triple.
- [Successor search after durable updates](../bench/results/wal-successors-01/README.md)
  compares two histories with identical query answers. With `TL_WAL_SEEK=bounded`,
  median paired warm time relative to the same binary with the switch unset was
  0.003669 on upper-1024 and 0.958931 on lower-1024. All 12,960 measured native calls
  matched the references. The enabled reader lost 409 of 2,880 warm pairs and
  increased time on pristine stores by 1.05% (geometric mean). The switch stays off.
- [Balanced builds](../bench/results/value-builds-local-01/README.md) cover one synthetic
  graph of 9,207,080 distinct triples. Holding the value layout and lag codec fixed, switching
  from `lag-source` to `lag-shared` saved 9.71% of store bytes and increased paired median
  build time by 5.48%. All 65 structural checks passed. The experimental V24 build had
  separate CLI and storage trace test failures. This study measured no query answers.
- [Ordered value IDs](../crates/triplelight-core/src/value_id.rs) and
  [numeric filter boundaries](numeric-filter-cuts.md) are core primitives. The default disk
  writer still assigns dictionary IDs. Historical [value-ID runs](../bench/results/value-ids-local-01/README.md)
  used experimental builds. In a separate [aggregate challenge](../bench/results/value-folds-local-01/README.md),
  V10 agreed with the historical main build on all 120 fixed cases and with Jena on 40.
  Disagreements included floating-point evaluation order and integer overflow.
- [Compact relations](../bench/results/unified-scale-01/README.md) use a 100-million-row
  projection of opaque IDs. Their sizes exclude the RDF dictionary. All four compact readers
  in the [reverse-list follow-up](../bench/results/unified-reverse-01/tier.md) timed out on
  both broad-scan proofs. These tests bypass SPARQL planning and result conversion.
- [Foreground reads during WAL updates and compaction](../bench/vldb/wal_replay/README.md)
  separate absolute latency from the increase over each baseline. The replay retains the
  ineligible pilot.

### Sharing the subject partition across predicate groups

The [university graph experiment](../bench/results/university-shared-01/README.md)
asks how many bytes disappear when several groups share one subject partition.
On 9,720,000 synthetic triples, grouped storage used 1,182,147 index bytes.
Sharing reduced that to 1,160,834. The same dictionary and rank map bring the
shared total to 1.620 bytes/triple. Independent compressed pages needed 2.670.
This graph has deliberately regular populations and is separate from LUBM UBA.

The [native reader](../bench/results/university-shared-01/timing/README.md)
checked 1,162,752 timed answers. Shared support used 51.95% of the batch time
of pages and 96.64% of grouped storage, by median paired ratio. Fifteen checks
against pages missed their targets. The 3.36% reduction against groups also
fell short of the required 5%. The [failed comparisons](../bench/results/university-shared-01/timing/README.md#which-requests-missed-the-limits)
include short scans. Both decisions remain on hold. These measurements cover
prebuilt rank indexes. SPARQL latency, loading and updates are outside the study.

## Reader costs on ranked triples

Two BSBM-BI lists of 17,345 and 677 subjects had no subject in common. To count
that intersection, A116 band-lift took **0.657×** the time of band and **21.844×**
the time of cross. Both median paired ratios describe the same request
(`s_miss1_r` in the extended set). Band uses the same layout without batch inversion.
Cross changes both layout and execution.

The [two intersection studies](../bench/results/batch-inverse-01/README.md)
each timed six readers on one million ranked triples per dataset. A116 reused
all six A115 request sets. The three A115 extensions were secondary. Each study
retained 196,992 calls, including repeats. For the [packet comparisons](../bench/results/batch-inverse-01/overview.tsv)
below, take the median of 12 paired ratios per direction on 16-call intervals.
Compare the geometric mean of those 24 medians with the ratio of summed times.
On frozen BSBM-BI, LUBM and WatDiv, the total-time ratios against cross were
0.759, 3.324 and 2.990 for A115 lift and 0.799, 2.536 and 2.483 for A116 band-lift.

![Four of twelve packet comparisons change sign with weighting. A118 loses to Auto on extra POS intersections. B126 saves query time and loses time on the measured pipeline in all six primary comparisons.](images/reader-costs.svg)

- **Same layout.** All 30 eligible directions favored A116 band-lift over band by
  median paired ratio. Eligibility follows from the requests and encoding.
  The study did not count activations. The other 114 directions had 34 wins,
  50 losses and 30 ties.
- **Different requests.** In [A119](../bench/results/matched-readers-01/README.md#a119-reader-comparison),
  A118 and A117 read identical images. A118/A117 ratios on 160 targeted object seeks
  were 0.398 and 0.308 on compact and expanded YAGO, respectively. On the 5,136-request
  mix they were 0.970 and 0.984. Auto used a different representation. A118 lost
  [all 12 extra POS cases](../bench/results/matched-readers-01/tables/A119-pressure.tsv)
  per projection to Auto by geometric mean. The 12 extra PSO cases favored A118
  in aggregate. POS fixes predicate and object. PSO fixes predicate and subject.
  Operand sizes also differed between the two groups.
- **Different phases.** In the [B126 predicate-body study](../bench/results/matched-readers-01/README.md#b126-predicate-body-comparison),
  the trial saved query time and cost more over the measured pipeline in every
  primary block against each control. Eight of 16 individual kernel medians were
  slower in each comparison. The [phase tables](../bench/results/matched-readers-01/tables/B126-overview.tsv)
  retain all 11 cases, including three writer fallbacks.

One A119 launch failed an [identity check](../bench/results/matched-readers-01/PROTOCOL.md)
before timing. The archive retains every timed process. The gate against A117 qualified
A118 for further testing only. These warm native measurements cover selected inputs.
End-to-end SPARQL, HTTP and cold starts require separate measurements. Replay checks
assignments and arithmetic. Independent answer checks require the omitted graphs and operands.

Run the offline checks at the root of a full checkout with Python 3.11 or later.
For the middle panel, use `join` and `pressure/pos` in the last command's output.

```sh
python3 -IB bench/results/batch-inverse-01/report.py
python3 -IB bench/results/matched-readers-01/replay.py verify
python3 -IB bench/results/matched-readers-01/replay.py A119 --view pairs
```

## Cross-engine comparisons

[View the charts, full counts and first-call results](competitors.md).

The [BSBM Explore comparison](../bench/results/bsbm-peer-01/README.md) separates
[owned Rust rows](../bench/results/bsbm-peer-01/figures/README.md#embedded-rust)
from [HTTP responses](../bench/results/bsbm-peer-01/figures/README.md#loopback-http).
The [opening measurements](../bench/results/bsbm-peer-01/startup/README.md)
reconcile the same Rust workers, adding no new starts.

The [eight embedded suites](../bench/results/embedded-controls-01/README.md) retain 792 assignments
across implementations and layouts. Of these, 752 matched strictly, 32 differed, four failed
and four were blocked. The [six-configuration HTTP studies](../bench/results/system-peers-01/README.md)
used seven small training graphs. Only eight of 63 cases qualified across all six configurations
in the second study. These were six intersection SELECTs and two inverse path SELECTs.
The admission deadline left 148 requests unattempted, including graph probes. Use each report's matched subset for latency comparisons.
