# Measurement and replay

## What the two comparisons test

The twelve synthetic requests and their order commitments come from the
[weighted and guarded experiment](../ordered-groups-05/guarded/README.md).
Both cohorts helped shape this implementation. The study specified two mechanism
tests before collecting the timings. It carried forward the cohort labels.

| Question | Fixed requests | Primary ratio | Companion checks |
|---|---|---|---|
| Can local ordering handle inversions efficiently? | stridelate and fringelate | B/T | B/Z, S/T and B/S |
| Does dense scatter improve the local algorithm? | strideok, stridelate, fringeok and fringelate | D/B | D/T, S/T and D/S |

The first set is `nonuniform_declined`. The second is `nonuniform`. A hit is a
reachable endpoint pair. It is nonuniform when its outer or inner bag has more
than one complete order word. Each request in these sets has some such hits.
All other requests in the study have only uniform hits.

The primary cohort includes those four requests plus `singleok` and `tightwide`.
They produce 89,721 logical rows per pass. The six secondary requests cover
each legal and late form of ridge, fold and dense. They produce 89,856 rows.
All requests are valid SPARQL. The design labels a request legal if Z can
emit directly, and declined if Z needs to recover. `nonuniform_legal` contains
the two matching legal forms of the first set. Each six-query cohort has a
three-query legal and three-query declined subset. These sets overlap the
mechanism tests. Their clocks are shared.

All ten pair orientations are fixed throughout. Each request has a complete
record as well as contributing to each applicable set. The original acquisition
plan and report commitments are in [admission.json](measurements/admission.json)
and [index.json](measurements/index.json). Reusing a graph and its earlier
request names introduces no earlier timings into this report.

## Correctness and limits of the ordering shortcut

For the alternating order `g,a,h,b`, an outer occurrence supplies `g,h` and an
inner occurrence supplies `a,b`. These symbols denote directed rank order.
The caller sees `g,a,b`, including every copy. Reachability contributes each
endpoint pair once. Distinct witnesses incident on that pair multiply its
contribution. Multiple paths between the same endpoints give no extra copies.

The outer order is `g,h` and the inner order is `a,b`. Within a fixed `g`,
the join can count support for each sorted inner position in each `h` group.
A unique `h` needs no reordering. When several `h` groups tie on `g`, traversing
them in order yields a sequence sorted by `h,a,b`. Appending to a bucket
identified by `a` leaves each bucket in `h,b` order by stability. Draining the
buckets in `a` order therefore yields `a,h,b` for this `g`. Finishing one `g`
before moving on gives the required total order.

Once a row has its final position in a bucket, adjacent equal projected values
may share a count. Values separated by a different projection must stay
separate. For example, a single `g,a` with increasing hidden heights and
visible values 0, 1, 0 must preserve 0, 1, 0. Grouping by the entire inner key
would give 0, 0, 1. A fifth alternating field is outside the argument. See the
[source verifier](source/verify.py) for layout checks and executable evidence.

The five alternatives use one measured build and the same producer. The
selector `TL_GROUP_PROJECT` was `weighted` for T and S, `guarded` for Z,
`banded` for B and `binned` for D.

* T pushes one complete tuple with its multiplicity on a uniform hit. A mixed
  hit retains all its witness products. Sorting still sees the hidden key.
* Z requires an order certificate for direct emission. In this layout two
  supported positions with increasing `h` and decreasing `b` within one `g,a`
  force a visible inversion if `h` is dropped. A recoverable refusal transfers
  the evidence to weighted packing.
* B orders the two factors by comparison and partitions tied prefixes as
  above. Its innermost order can differ from Z even on a legal case.
* D changes how an eligible outer factor is ordered. Let R be the number of
  distinct ranks and A the number of outer occurrences. In the strict four-lane
  alternation with R² ≤ A, the dense address `rank(g) × R + rank(h)` preserves
  lexicographic order. Counting, prefix summing and scattering stably by this
  address orders the complete outer keys. Other admitted shapes retain the
  comparison sort. In this panel stride uses 46² = 2,116 slots for 4,096 outer
  occurrences and fringe uses 43² = 1,849 for 3,520.

The R² rule bounds the 32-bit offset directory by four bytes per outer
occurrence. It gives no latency crossover. The directory is only part of the
workspace. In particular a single tied prefix can keep a linear number of
records live. Give A−1 distinct hidden heights to one prefix and reserve
one row for a second prefix. At every height support the same I inner
positions with two alternating visible values per bucket. No adjacent
copies coalesce. The first prefix holds (A−1)I records, or 524,160 records
at A = 4,096 and I = 128. This is a constructed upper-pressure example.
The panel's largest **modeled** live count was 128. Reserved capacity,
output rows and the engine contribute to actual peak memory.

The producer permits at most 524,288 candidate products. Stride reaches that
ceiling. The terminal result limit is 1,048,576 logical rows before expansion.
No timed request reaches it. The incidence mask accommodates 128 inner
occurrences. `singleok` has 127 and no redundant weighted pushes.
`tightwide` has 524,256 candidates and 129 inner occurrences. It takes
weighted recovery even without a strict inversion. More than one active
partition and an out-of-range source ordinal can also require conversion.
Hard refusals remain possible. The study covers neither all shapes nor
paging, active memory budgets or every error path.

## Answers, diagnostics and controls

Before timing, strict Apache Jena ARQ 5.4.0 agreed with the twelve ordered
answer commitments. A full unordered export of the snapshot matched
all 73,976 input triples with RDF term types intact. The export used the
shared producer settings without a group ordering selector or tracing.
The four indexes, dictionary and manifest totalled 680,486 bytes. This is
a fixture footprint. This study did not time loading or measure temporary
disk usage.

For each of the five late forms, the paired visible multisets and response
lengths agree. The ordered hashes differ. The late form has one strict
support crossing. Dropping the hidden key first gives a wrong row at
zero-based index 16,068 on stride and 12,106 on fringe. Matching the visible
bag does not preserve all work. Fringe has 960 complete keys on the legal
form and 962 on the crossing form. Redistribution counts for T and S
changed from three to four passes on ridge and dense and from two to four
on fold. The interaction estimates cannot separate those effects.

Diagnostic workers ran separately with both bridge and ordered projection
traces enabled. Every arm made 48 calls across two APIs and two passes of
the twelve requests. Producer counters agreed per request. All 240 final
actions matched the assigned class and every tracked marker sequence passed.

| Arm | Observed actions over 48 diagnostic calls |
|---|---|
| T | 48 weighted |
| Z | 24 direct, 24 recovered |
| B | 44 local, 4 recovered |
| D | 16 scatter, 28 comparison sort, 4 recovered |
| S | 48 weighted, zero marker differences from T |

T, S and every recovery agreed on weighted hit and push counts. The
observed packed run counts equalled those push counts. Every pair of
successful B and D local actions matched on final runs and mixed groups.
There were eight positive-bin traces each on stride and fringe, counting
both forms, and no other positive-bin traces. Zero bins indicate the D
comparison route. The bin field is absent on D capacity recovery.

The [model](measurements/predictions.tsv) predicts direct and queued
positions, live records, run counts, mixed groups and histogram slots.
The trace measures only certain fields. Modeled direct positions were
zero throughout. Modeled peak records are separate from measured RSS.
The expanded call tables include predictions even when a different
strategy ran. Timed processes emitted no tracked markers. Their action
labels encode the expected path and establish no per-call route or cache
access.

All 14,400 timed replies passed. The trials recorded no premature exit,
missing process, timeout, incomplete response, marker failure or admission
failure. Nothing was retried, replaced or trimmed. The conformance record
is separate. Its [353 outcomes](measurements/w3c.tsv) for each of base,
weighted, guarded, banded and binned retain the decimal-cast failure.
The historical floor of 352 passed even with that failure. An earlier
development patch failed Clippy on an indexed range loop. The corrected
revision passed Clippy and the structure check. The execution suite reported
773 passed and 15 ignored. These development checks add no timing sample.

## Assignment and clocks

Each timed block ran both APIs and five fresh processes per API. The
controller serialized 60 blocks on one macOS boot, giving 600 timed
processes. Each process used a fresh copy of the store and executed its
twelve requests twice in the same order. No operating system cache flush
was attempted. Store copying and earlier passes can warm pages. Ten other
processes supplied the diagnostics in the original request order.

All processes requested one Rayon thread, a 128 MiB cache, `TL_BRIDGE=bits-few`
and `TL_ORDERED_PROJECT=1`. There was one caller. The T and S environments
were identical. Temporary paths and loopback ports varied. The child
received no explicit sham label. The analyst knew the assignments.

Index the arms `T Z B D S` and the
[request roster](../ordered-groups-05/guarded/source/data/timed.tsv) from zero.
For reversal pair i from 0 through 29, set a = i modulo five and q = i modulo six.

1. Add a modulo five to `0,1,4,2,3`. Reverse the row if q is at least
   three. Use that order for Rust and its reverse for HTTP.
2. Add q modulo twelve to `0,1,11,2,10,3,9,4,8,5,7,6`. Both APIs use the
   resulting request order.
3. HTTP leads if q is odd. Invert this decision when a is two or three.
4. Reverse both the arm and request orders in the second block of the
   pair. The leading API stays the same.

Each arm occupies each launch position twelve times per API and each
request occupies each position five times. Every directed arm neighbor
occurs twelve times. Every directed request neighbor occurs five times.
The lead splits are six and six for arms and two and three for requests.
Within an API and pass, each combination of arm, launch position, request
and request position occurs once.

* Embedded Rust times `query_ids` through full traversal. The worker exports
  results after this clock and measures destruction separately.
* HTTP starts immediately before creating a fresh loopback connection for a
  pre-encoded form POST to `/sparql`. It ends when the full body has been
  read. Validation and close follow. The readiness probe has no query.
* Whole-process time includes launch, statistics, both passes, native export
  or HTTP inter-call work and exit. Copying the store and post-exit native
  validation are outside this clock. Darwin `wait4` measured child peak RSS
  across all 24 calls. Normal native exit was zero. HTTP terminated by design
  after all replies, yielding exit status −15.
* Dispatch checked the same boot, time remaining and at least 1.5 billion
  free bytes. The worker alarm was at most 90 seconds. HTTP readiness and
  socket limits were 20 seconds each. The body cap was 64 MiB.

**Background load was high at both boundaries.** Two visible processes
showed 100.0% and 77.0% before timing and 100.0% and 79.6% after timing.
About 100% represents one logical core. Boundary readings give no
continuous load history. The balanced order cannot remove all transient
effects.

## Estimands

Within each fixed cohort, set, API and pass, sum each arm's query durations
in each block. Divide the two sums within a block, then take the geometric
mean over the 60 paired ratios. Individual requests use a single duration
per arm and block. Earlier and later split by the numerator's relative launch
position. The other splits use API lead and order within the reversal pair.
Each split has 30 blocks. In addition the report recomputes the estimate 30
times, omitting one complete reversal pair at a time. The main estimates
retain every observation.

Replay uses an exact rational product. A floating-point initial guess is
checked against integer powers of both six-decimal rounding boundaries.
Halfway values round to even. Loss and tie counts use integer times.
The tests certify all 360 set estimates, 480 individual estimates and 252
control summaries directly from integer clocks.

For interactions, divide each legal contrast by its matched crossing
contrast within the block, then take the geometric mean. Matched totals
use stride and fringe in the primary cohort and ridge, fold and dense
in the secondary. The singleton and capacity controls have no crossing
partner. Changes in the sorting inputs can contribute to interactions.

Nearest-rank percentiles take one-based rank ceil(q × n). A single request
has 60 calls per arm, API and pass, so its p99 equals the maximum. A set
pools its calls before ranking. Serial throughput is calls divided by total
query seconds. Whole-process throughput uses summed worker wall seconds.
Block totals, arm contrasts, passes and reverse orders are dependent.

## Paired sham sensitivity

The registered calibration compares each of B, D and Z with T and S
separately on every block. A candidate can beat both, lose to both or
lie between the controls or tie. The geometric mean of max(S/T, T/S)
reports the symmetric control spread. No calibration changes a timing.

Two further descriptive calculations use complete reversal pairs. First
multiply the two block ratios of a primary contrast in a pair. Let s be
the product of the two S/T ratios. Count how often the contrast product
lies strictly below min(s, 1/s), strictly above max(s, 1/s), or inside
those boundaries. The same counts follow from taking square roots.
These are magnitudes of observed time differences. They do not assign a
sampling probability to the result.

Second, for comparisons with weighted packing, keep the numerator fixed
and consider all mixtures of T and S obeying these restrictions.

1. Use a single denominator for both blocks of a reversal pair.
2. In each of the five arm shifts choose three S pairs and three T pairs.
   This keeps each control in every launch position six times.
3. Within each shift give S one or two pairs with Rust leading and the
   remainder with HTTP leading. Over all shifts S must get seven or eight
   Rust-leading pairs. T then has the complementary counts.

Every shift contains three pairs per lead. At a fixed lead quota there
are three ways to choose the single assignment and three ways to choose
the double assignment. There are 20 choices of which two or three shifts
use the larger Rust quota. The number of mixtures is therefore
20 × 9⁵ = 1,180,980. The original all-T and all-S comparisons stay visible
and are outside this family.

To see why the bounds are exact, let xᵢ and yᵢ be the products of the
two block totals for T and S in pair i. Switching the pair from T to S
multiplies the 60-block product of ratios by xᵢ/yᵢ. All factors are positive.
For fixed shift and lead quotas, the minimum uses the smallest factors
in each cell and the maximum uses the largest. Exchanging any out-of-order
choice can only improve the corresponding endpoint. Check both extremes
over the 20 quota patterns. The endpoints are independent of the numerator
before scaling by its times. The tests independently enumerate each
shift's three-of-six assignments and combine their exact denominator
products by dynamic programming.

This stress test makes no independence, randomization or confidence
claim. It cannot account for host state or new clocks if a schedule were
rerun. Its balance constraints preserve arm position totals and bound
the imbalance in API lead. They do not preserve every request position
within each selected control. D/B keeps B as its denominator and has no
T/S replacement.

## Files and audit boundary

The measurement manifest has its own digest pinned in `evidence.py`.
`measurements/index.json` is the original report index. It commits to the
two private process tables as well as every reproduced analysis file.
The privacy-safe process digests omit exactly the process ID and the
absolute monotonic start. A generated slot label denotes an ordinal from
the known schedule. It carries no system identifier. Other than the
diagnostic block marker −1, ordinal and position numbering starts at zero.

| Measurement | Records | Fields |
|---|---:|---|
| `calls.tsv` | 14,640 | Phase, assignment, sweep, request position, receipt and optional marker, query and destruction nanoseconds |
| `sessions.tsv` | 610 | Phase, arm and launch position, API lead, exit, wall and CPU times, peak resident bytes, query and destruction totals, throughputs and stream commitments |
| `receipts.tsv` | 24 | One observed transport signature per request and API with body length, SHA-256, success, native count or HTTP status and media type |
| `markers.tsv` | 38 | Distinct diagnostic counter sequences in first-appearance order |
| `predictions.tsv` | 12 | Independent work estimates and expected body digests |
| `references.tsv` | 14 | Row counts and digests of original query and analysis tables |
| `w3c.tsv` | 353 | Separate historical outcomes for five configurations |

The ordered JSON commitments cover variable sequence, term types, lexical
values, multiplicities and row order. HTTP also required status 200 and the
SPARQL JSON media type. Native receipts required exact row counts. Timed
answers represented 215,492,400 rows and 28,230,310,800 response bytes.
The packet retains commitments and omits payloads. Reconstructing each
session's chronological compact JSON sample stream, including the final
line feed per record, must give its archived SHA-256 digest.

The diagnostic dictionary stores the twelve numeric bridge counters,
the optional packed counters in order (rows, runs, keys, distinct,
varying, passes) and the final group counters. Every group begins with
rows, hits and encoded occurrences. Weighted and recovered groups append
uniform hits and pushes. Other groups append inner occurrences, runs and
mixed groups. D's successful local route additionally appends the bin
count. The filtered marker stream must match the expected expressions
and its per-session digest. Timed calls have an empty marker field.

### Optional exports

| Output | Rows | Purpose |
|---|---:|---|
| `diagnostic.tsv` and `timed.tsv` | 240 and 14,400 | Original measured clocks, assignments, predictions and observed diagnostic counters |
| `actions.tsv` and `losses.tsv` | 28,800 and 13,397 | Every paired request and its strictly slower subset |
| `blocks.tsv` and `block_losses.tsv` | 21,600 and 8,917 | Every paired set total and its strictly slower subset |
| `keys.tsv` and `ratios.tsv` | 480 and 360 | Per-query and set estimates, order splits and 30 reversal pairs |
| `interaction.tsv` | 280 | Legal-to-crossing ratios with all 60 block values |
| `calibration.tsv` | 252 | Comparisons with both weighted controls and symmetric spread |
| `latency.tsv` and `key_latency.tsv` | 180 and 240 | Set and single-request quantiles, maxima and serial throughput |
| `routes.tsv` | 112 | Counts by diagnostic class, action and bins |
| `worker_ratios.tsv` | 20 | Matched peak RSS, query totals and whole-process ratios |
| `diagnostic_processes.tsv` and `timed_processes.tsv` | 10 and 600 | Performance fields after the two privacy redactions |
| `paired.tsv` and `balance.tsv` | 8 and 24 | Additional sham calculations and pair indices attaining each bound |

The first fourteen TSVs, `summary.json` and `errors.json` reproduce the
original bytes. The next two TSVs verify against separate redacted digests.
The last two come from `sensitivity.py`. Raw query durations end in `_ns`
or use `ns`. Empty fields indicate inapplicable quantities. The replay
also accepts `--source DIR` for a relocated guarded source packet containing
the exact `data` files. No assertion about a different boot, dataset, cold
cache, concurrent server or default engine follows from this replay.
