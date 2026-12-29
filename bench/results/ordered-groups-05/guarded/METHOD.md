# Measurement and verification

## Eligibility and correctness

A positive path contributes once per reachable endpoint pair. Suppose a hit connects an outer bag
with p witnesses to an inner bag with q witnesses. The hit contributes p × q logical rows. Every
witness carries a packed word containing **all** physical order lanes, including hidden keys.

If all outer words equal one value and all inner words equal another, the product is p × q copies of
one complete order tuple. Appending that tuple with weight p × q produces the same sequence of
adjacent runs and copy counts as appending it p × q times. If either bag varies, the weighted route
preserves the original nested order of the individual products. A cache of uniformity results can be
reused only within the same partition. The uniformity test includes singleton hits.

Checking only projected fields or the endpoints of a bag can give a wrong answer. For example, let
the hidden heights of one hit be 0, 2, 0 at visible value 0. A second hit has height 1 at visible
value 1. With the other lanes fixed, ordering by height then value and projecting away height gives
0, 0, 1, 0. Collapsing the first hit based on its first and last heights instead gives 0, 0, 0, 1.

For direct emission, consider the order `g,a,h,b` projected to `g,a,b`. Fold uses the endpoint itself
for the hidden lane. In a fixed group and tier `g,a`, ending with `b` alone preserves the visible
sequence exactly when no two actual hits have strictly increasing `h` and strictly decreasing `b` in
the requested rank directions. Within one height the values already sort by `b`. Without a crossing,
each height ends at or below the next height’s starting value. A crossing forces a visible inversion.
Equal values and repeated occurrences preserve this argument.

The five settings shared one measured build. The selector `TL_GROUP_PROJECT` was `1` for F and S,
`weighted` for T, `observed` for X and `guarded` for Z. Every arm set `TL_BRIDGE=bits-few`,
`TL_ORDERED_PROJECT=1`, `BENCH_CACHE_MIB=128` and `RAYON_NUM_THREADS=1`. There was one caller. F is
the existing packed alternative. No comparison with a separately built main branch is implied.

## Recovery and ceilings

Z tests for direct output and retains the grouped evidence. On a recoverable refusal it can enumerate
the retained hits in the original producer order and reuse the already validated packed words. The
sequence and count checks matter because adjacent coalescing depends on traversal order. A later
partition or another source block can also require a transfer to packing. This panel checks strict
crossings and the inner-width refusal. It does not establish coverage of every possible conversion or
hard failure.

| Guard | Constraint and scope |
|---|---|
| Candidate products | At most 524,288 across partitions. Both stride requests reach this limit. |
| Logical output | At most 1,048,576 rows before terminal expansion. Weighting preserves this check even if a single run would suffice. No timed query reaches this ceiling. |
| Direct mask | At most 128 inner occurrences. `singleok` has 127, stride and fringe have 128, and `tightwide` has 129. |
| Width | Up to four order lanes and four projected slots. This study projects three. |
| Other restrictions | Existing evaluation-mode and value checks remain. Pagination and active memory budgets are outside the tested execution path. |

A hard failure of shape, range, allocation or agreement checks can still decline the experimental
route. Guarded recovery can require additional retained bags, incidence words, sorting and
validation. Uniformity checks have their own scanning and cache costs. Logical ceilings bound
particular operations and do not specify process RSS or an allocator limit.

## Workload and gates

The single snapshot contained 73,976 triples. The four indexed orders, dictionary and manifest
occupied 680,486 bytes in this fixture. Before dispatch, the original gate checked twelve ordered
answers against strict Jena ARQ 5.4.0 and verified an unordered full-graph export, including RDF term
types. The graph export had the common bridge settings with the experimental ordering selector
absent. It supplied no latency observation.

The primary cohort consists of six synthetic holdout requests designed after the earlier
observed-order study. The secondary cohort repeats that study’s six timed request texts and ordered
commitments. The contexts differ because the new fixture contains additional data. The replay checks
the prior request digest and the ordered list of six reference digests. No earlier measurements enter
these ratios.

| Cohort | Requests | Purpose |
|---|---|---|
| Primary | strideok, stridelate | Maximum candidate count, highly variable outer witness multiplicities, mixed complete order words |
| Primary | fringeok, fringelate | Mixed words on both sides and the opposite path orientation |
| Primary | singleok | Singleton products only, with no redundant tuple pushes |
| Primary | tightwide | 524,256 candidate products and a 129th inner occurrence without any strict crossing |
| Secondary | ridgeok, ridgelate | Repeated evidence with 1,024 hit cells and 16,384 logical rows |
| Secondary | foldok, foldlate | 512 hits, 8,192 logical rows, a hidden endpoint and unequal multiplicities |
| Secondary | denseok, denselate | 6,784 hits and 20,352 logical rows with repeated complete keys |

For each of five paired profiles, the late case exchanges two edges. The projected multiset, row and
byte lengths, candidate and hit counts and weighted push counts stay fixed. Exactly one strict
support crossing changes the ordered result. Omitting the hidden key first changes zero-based row
16,068 on stride and 12,106 on fringe. The fringe exchange also changes the number of distinct
complete keys from 960 to 962. The other pairs preserve the count but can change the keys and sorting
work.

The terms legal and declined refer to the predicted outcome of X. Every query is valid SPARQL. Six
cases permit direct emission. Five strict crossings and one capacity control require another path.
The nonuniform primary subset contains the four stride and fringe requests. Its two halves overlap
the base legal and declined sets. Interactions compare only matched pairs, excluding the singleton
and capacity controls.

### Diagnostic observations

Ten separate diagnostic processes, one per arm and API, each executed both passes in the original
request order. All 240 responses matched. Every complete marker sequence had to satisfy its enrolled
expressions. The producer counters had to agree across treatments. When X emitted directly, Z had to
give the same emission statistics. When X declined, Z had to report T’s uniform hit and push counts
and finish by guarded packing without ordinary replay. Each arm had 48 responses across both APIs and
passes.

| Arm | Observed diagnostic outcomes |
|---|---|
| F | 48 packed |
| T | 48 weighted packed |
| X | 24 direct and 24 ordinary fallbacks |
| Z | 24 direct and 24 recoveries by weighted packing |
| S | 48 packed, no run or pass discrepancies with F |

The [diagnostic table](TABLES.md#observed-diagnostic-work) reports the recorded counters. All 48 T/F
observations agreed on packed run and distribution pass counts. So did all 24 Z/F observations where
Z packed. The ordinary X fallback matched F on those counts in only 4 of 24 observations. Matching
counters alone do not establish an equal cost. Ridge changed from three distribution passes to four
between its legal and crossing members, fold from two to four and dense from three to four. Those
differences remain confounders for the interaction estimates. On the two stride and two fringe
requests all three packed arms had four passes. T needed 41,921 pushes for the 89,721 primary rows
per pass and 16,640 for the 89,856 secondary rows. The push counts describe one loop. All visible
occurrences still reach the result.

The actual timing processes were separate and trace-free. The design can validate caller-visible
answers on each timed request. It cannot assign that request a branch outcome or identify its cache
accesses.

## Schedule and clocks

The controller dispatched 60 serial blocks on one macOS boot. Each block ran all five arms in fresh
processes on both APIs. A process used a fresh copy of the same snapshot and two identical traversals
of the twelve requests, for a total of 600 timed processes and 14,400 calls. The OS cache was left
intact. Copying and verification can warm system pages before the first pass.

Index the arms `F T X Z S` and the [request roster](source/data/timed.tsv) from zero. For mirror pair
i, with i from 0 through 29, let a be i modulo five and q be i modulo six.

1. Add a to the arm indices `0,1,4,2,3` modulo five. Reverse that row if q is at least three. Use
this row for Rust and its reverse for HTTP.
2. Add q to request indices `0,1,11,2,10,3,9,4,8,5,7,6` modulo twelve. Use this order for every
process in the block.
3. HTTP leads when q is odd, except that a equal to two or three inverts the rule.
4. Reverse both rows for the second block in the pair. The leading API stays the same.

Within each API, every combination of arm, arm position, query and query position occurs once per
pass. Each arm occupies every position twelve times, six per leading API. Every directed arm neighbor
occurs twelve times. Each query occupies each request position five times and every directed request
neighbor occurs five times, split two and three across leading APIs. F and S used the same engine
settings and order in separate processes. Temporary paths and HTTP ports varied. No command or
selector identified the sham to the child process. The analyst knew the labels.

* The embedded Rust clock covers `query_ids` through complete row traversal. Export and result
  destruction occur outside this clock. Destruction is timed separately.
* HTTP starts before constructing a fresh loopback connection for a pre-encoded form POST to
  `/sparql` and ends after reading the response body. The readiness probe issues no query. Validation
  and close follow the query clock.
* Whole-process wall time covers launch, statistics, both passes, native export or HTTP client work
  between calls, and exit. It excludes snapshot copying and post-exit native receipt processing. Peak
  resident bytes come from Darwin `wait4` for the engine child. A normal native exit is zero. HTTP is
  terminated deliberately only after all replies.
* Every launch required the enrolled boot, enough time before the deadline and at least 1.5 billion
  free bytes. The process alarm was at most 90 seconds. HTTP readiness and socket limits were 20
  seconds each. Bodies were capped at 64 MiB.

**Background activity was high at both timing boundaries.** The two visible high-CPU processes
measured 100.0% and 71.9% before timing, and 99.7% and 76.7% after timing. These are individual
process readings, where roughly 100% represents one logical core. They supply no continuous load
history. The schedule balances marginal order counts without enforcing system-wide isolation. The
analysis keeps every observation, including transient delays.

## Statistical definitions

The registered primary measures are T/F, Z/T and Z/X on totals for the six new queries. The study
retains ten fixed contrasts on both cohorts and every request. Within one cohort, API, pass and
selected set, sum each arm’s query durations for each block. Divide the two sums within the same
block. Take the geometric mean of the 60 matched ratios. Each individual case uses the same procedure
with a one-request set. The columns for the two packed controls use fixed denominators. Neither
process is selected for speed.

Exact integer comparisons determine losses and ties. Geometric estimates use the exact rational
product, rounded to six decimals with halfway ties to even. Replay checks a candidate rounding
against the corresponding integer powers of both rounding boundaries. The tests independently certify
all 80 six-request estimates from unrounded clocks.

The interaction divides each legal contrast by the matched crossing contrast in the same block, then
takes the geometric mean. The matched aggregate uses the two stride and fringe profiles in the
primary cohort and all three secondary profiles. A changed distribution of order keys can itself
change sorting work. These measurements compare complete strategies.

For every candidate T, X and Z, calibration counts blocks with strictly lower time than both F and S,
strictly higher time than both, or a time between the references or tied. The symmetric spread is the
geometric mean of max(S/F, F/S) across blocks. The tests rederive all 252 control summaries from the
per-call clocks. No adjustment subtracts a control process.

Earlier and later refer to relative arm launch position. The API lead and reversal orientation
provide separate order splits. Every split has 30 blocks. Adjacent blocks form 30 matched reversal
pairs. The additional omission check recomputes a contrast 30 times with a different pair excluded
each time. The registered estimates retain all 60 blocks. Blocks, passes and contrasts share
conditions and are dependent.

Nearest-rank quantiles use one-based rank ceil(q × n). The 60 measurements for an individual request
per API, pass and arm make its p99 equal to its maximum. Set-level quantiles pool the assigned calls
before ranking. Serial throughput divides calls by summed query seconds. Whole-process throughput
uses the sum of process wall times instead. Per-process peak RSS includes both cohorts and both
passes.

## Exploratory fixed-choice calculation

This analysis was added after the study. It asks how much room there is for a fixed choice of T or Z
assuming all observed timings remain unchanged. It never changes treatment assignments or reported
measurements. The calculation uses no X route decisions and keeps F and S separate.

For one cohort, API and pass, let each of six bits select Z instead of T for its request. Use that
choice for all 60 blocks. For choice m, let C(b,m) sum the six recorded times in block b. The
corresponding ratio over F is

```text
(product over b of C(b,m) / product over b of C(b,F)) ^ (1/60)
```

The denominator is a positive constant over all choices. Replacing F by S changes that constant
without changing the minimizing choice. Thus comparing exact products of C(b,m) finds the minimum for
both references. The enumerator breaks exact ties by the smaller mask. Bit zero selects the first
request in the cohort.

Two families are shown.

* **Case** permits all 64 assignments.
* **Counts** requires the same assignment for requests with identical candidate products, hit counts,
  logical rows, inner occurrences, uniform hits, weighted pushes and potential direct emission
  positions. Each legal and crossing pair matches on these fields. There are four distinct groups in
  the primary cohort and three in the secondary, leaving 16 and eight assignments respectively.

The omission check picks a choice from 58 blocks, applies it to the two withheld blocks and repeats
over all 30 pairs. Test/F and Test/S use the 60 resulting withheld totals. Training sets overlap and
every round uses the same six cases. The full-data minimum bounds only the fixed-choice calculation
under the recorded clocks. Selection, information gathering, changing execution context and cache
effects would have their own costs. These bounds neither predict unseen workloads nor prescribe a
dispatch policy.

`headroom.py --out NEW` emits 512 complete policy rows, 480 withheld-pair records and 16 summaries.
The tests independently enumerate all minima by multiplying the included blocks directly. The
implementation divides out the two omitted costs instead.

## Offline provenance and verification

The timing release has its own `SHA256SUMS`. The replay also pins the
[measurement manifest](measurements/SHA256SUMS) and the source data manifest. The diagnostic block is
−1. Timed block, arm position, sweep and request position indices start at zero. Times ending
in `_ns` are integer nanoseconds. The API label `ids` means embedded Rust. A missing marker on a
timed call is expected. Other blank fields indicate that the transport or
execution mode did not use the field.

| Measurement file | Unit |
|---|---|
| `calls.tsv` | 14,640 assigned observations with phase, block, API, arm, pass, position, case, receipt, optional diagnostic counters, query and destruction times |
| `sessions.tsv` | 610 processes with API lead, arm position, time, exit, child CPU and memory, cumulative counts and stream commitments |
| `receipts.tsv` | 24 distinct API-specific records with exact body SHA-256, byte length, success and transport fields |
| `markers.tsv` | 44 distinct diagnostic counter sequences |
| `references.tsv` | Counts and SHA-256 digests of twelve original table files |
| `admission.json` | Gate outcomes, denominators, failure counts, store footprint and boundary CPU readings |

Each source commitment covers compact SPARQL JSON with variable order, RDF term types, lexical
values, row order and repetitions. Every observed body digest and byte count must agree. Native
results require the expected count. HTTP requires status 200 and the SPARQL JSON media type.
Rebuilding each chronological sample stream as compact sorted-key JSON with one line feed per record
must reproduce its original indexed digest. The timed receipts represent 215,492,400 returned rows
and 28,230,310,800 complete response bytes. The packet stores commitments. It omits response
payloads.

The marker dictionary retains twelve numeric bridge fields in original order. The packed tuple gives
rows, runs, keys, distinct count, varying lanes and passes. The terminal group tuple begins with
rows, hit count and encoded witnesses. Weighted routes append uniform hits and pushes. Direct routes
append inner occurrences, emission positions and mixed prefix count. An ordinary fallback has no
grouped terminal tuple. Reconstructed sequences must satisfy the
[registered expressions](source/data/expected.tsv) and the exact per-session digest of the filtered
marker stream, with a line feed after every marker. An alternative pass count within an allowed range
still fails the archival digest.

Only the diagnostic markers establish routes. The expected action fields in the timing export follow
the preassigned case class and arm. Positions and exact ordered answer checks remain mandatory even
when a pair shares a projected multiset and response length.

### Expanded timing tables

Replay writes the optional export only after all twelve generated tables match the archived SHA-256
digests and row counts.

| Table | Rows | Contents |
|---|---:|---|
| `actions.tsv` | 28,800 | Every single-query pair with exact clocks, launch positions, request position and route predictions |
| `losses.tsv` | 13,467 | Slower single-query pairs |
| `blocks.tsv` | 21,600 | Matched set totals by block |
| `block_losses.tsv` | 10,335 | Slower set totals |
| `keys.tsv` | 480 | Per-query ratios, losses, ties, order splits and all mirror estimates |
| `ratios.tsv` | 360 | Corresponding set estimates |
| `interaction.tsv` | 280 | Matched profile and aggregate interactions with all underlying block ratios |
| `calibration.tsv` | 252 | Symmetric packed spread and candidate comparisons with both controls |
| `latency.tsv` | 180 | Set quantiles, totals, maxima and serial throughput |
| `key_latency.tsv` | 240 | Individual query distributions and rates |
| `routes.tsv` | 120 | Diagnostic action counts by cohort and eligibility |
| `worker_ratios.tsv` | 20 | Matched process RSS, wall and query totals across both passes |

Registration, diagnostics, timing and grading completed with no recorded phase failure, missing slot
or timeout. The [separate conformance history](source/history/README.md) retains a W3C decimal-cast
failure outside this twelve-query experiment. No response is imputed. The release excludes private
paths, process identities, raw logs, absolute clocks and host identifiers. The
[normalizer](source/normalize.py) permits comparison with an authorized archive. Offline replay
cannot reconstruct the original host state. A new performance study requires a fresh run.
