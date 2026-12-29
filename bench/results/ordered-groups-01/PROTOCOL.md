# Protocol and receipt format

This experiment asks whether a grouped path join can produce a complete ordered
projection more cheaply when matching groups reach the order operator intact.
Prior ranking experiments informed the design. All ratios here compare observations
from the same new trial.

## Workload and controls

Each of 20 adjacent lockfile transitions has a drop action on the old state and an
add action on the new state. Each event binds one supplier `?y`. Each candidate local
package `?x` is tested for a path of **positive length** to that supplier. Order by
`?action ?event ?x ?y` and return the full four-column projection. For a stored predicate
P and its physical transpose Q, the four spellings are `t: ?x P+ ?y`, `i: ?y ^P+ ?x`,
`r: ?x ^Q+ ?y` and `s: ?y Q+ ?x`. The [generator](source/README.md) specifies the other
patterns, edge encoding, selector IDs and complete 258,028-triple graph.

Every action key has the form `review-uv-01-drop`, with a project code, adjacent transition
number and sign. A request adds its spelling prefix, as in `t-review-uv-01-drop`.
The primary panel uses all 40 actions. The `strict` column is a sensitivity calculation
on 36 actions, excluding Rust transitions 04 and 05 for their lockfile source ambiguity.
It never decides a screen.

All workers used a clean environment with `LANG=C`, `RAYON_NUM_THREADS=1`,
`BENCH_CACHE_MIB=128`, `TL_EXPORT_PIPE=1` and `TL_BRIDGE=bits-few`.
The disk server also used `--disk --cache-mb=128`. A dash means unset.

| Arm | `TL_ORDERED_PROJECT` | `TL_GROUP_PROJECT` | Ordered output in diagnostics |
|---|---|---|---|
| A | – | – | ordinary sort after expanding matches |
| W | 1 | – | packed lexical ranks after expanding matches |
| F | 1 | 1 | encode successful groups once, combine matching lanes, then use the packed sort |
| M | 1 | mask | encode successful groups once, rank and stream matches from a mask |

The host was one Apple M1 Max, arm64, ten logical CPUs, 64 GiB RAM, macOS 27.0,
Python 3.12.12. The controller checked the boot, [immutable store](source/observed-store.sha256),
two executables and full plan across phases. These SHA-256 values identify the measured
executables. A later build can differ even if the source algorithm is unchanged.

| Artifact | Observed SHA-256 |
|---|---|
| `embedded_bench` | `a3d0f7c9ca2a38ab79866ff76fd1f65ca4e41f9e09df01181c932f182ee0cc74` |
| `triplelight` | `6fd8e4c9fa95a91ba6ec84bd8f9a15e65ce3f9e2881c1753781e064d20a22331` |
| Original experiment plan | `f3a7c2333267892e1efcf8198ee34f89dea34d41a2825634dbecacbfca127921` |
| Jena ARQ 5.4.0 ordered status table | `34c4c66235145391a1dcd4c95181c93b7b451e8fd936718df8e72a7d7ca4dd1b` |

## Denominators and order

Each worker runs a 160-request pass and then the identical order again. It gets a fresh
process and a fresh copy of the same store. A single caller submits serial requests.
The first pass is the first traversal of this panel in that worker. It includes warmed
queries and related forms. The second pass reuses the process. There is no cache flush.

| Stage | Workers | Scheduled calls | Observed and matched | Errors, refusals, timeouts or missing calls |
|---|---:|---:|---:|---:|
| Pilot with five sentinel actions first | 8 | 2,560 | 2,560 | 0 |
| Full diagnostic in reference order | 8 | 2,560 | 2,560 | 0 |
| Timed first pass | 64 | 10,240 | 10,240 | 0 |
| Timed repeat in the same 64 workers | 64 reused | 10,240 | 10,240 | 0 |

Both diagnostics cover the full panel on both APIs and all four arms. They require a
bridge marker on every request. W and F additionally require packed rank markers, F a
packed group marker and M a direct mask marker. Diagnostics set `TL_BRIDGE_TRACE=1`
and, except in A, `TL_ORDERED_PROJECT_TRACE=1`. All arms agreed on producer work.
No W/F scatter counts differed. An independent audit checked the two diagnostics before
timing. Timed runs had tracing disabled and no observed activation markers. The
instrumented calls cannot establish the internal path of each uninstrumented request.

Timed workers follow an eight-block mirrored Williams design. Rust IDs arm orders
are `AWMF WFAM FMWA MAFW MAFW FMWA WFAM AWMF`. HTTP reverses each order. IDs starts
even-numbered blocks, counting from zero. Within an API, each arm occupies each
position twice, and each ordered pair of distinct successive arms appears twice.
A rotation by quarters, balanced spellings and reversal control the query order.
Every arm sees exactly the same request sequence in a given block.

[receipts.py](receipts.py) computes this assignment before comparing observations.
`replay.py --output NEW` exports `NEW/assignments.tsv` in dispatch order. For a fresh
worker use its pass-0 keys, append `.rq` in `inputs/q` and run that entire list twice.
The Rust `passes` command performs both passes given the list once. Apply the arm
switches above to the [example commands](source/README.md). For HTTP open a fresh
loopback connection on each query. Reusing timing records from another run,
selectively retrying observations or replacing failed cells is outside this design.

## Measurement boundaries

- **Rust IDs** measures the native `query_ids` call and iteration over all row slices.
  Sorting and writing the returned ID vectors occur on this path. Serialization to
  SPARQL JSON and the pipe export come afterward. The native program then measures
  destruction separately in `drop_ns`. The caller checks the frame and the native
  row count. See [the benchmark entry point](../../../examples/embedded_bench.rs)
  and [the pass clock](../../vldb/passes.rs).
- **HTTP** uses a pre-encoded form POST to `/sparql` with `Connection: close`.
  The timer starts before constructing the loopback connection and stops after
  reading the full response body. Require HTTP 200, SPARQL Results JSON and a
  complete body of at most 32 MiB. Request encoding and client-side answer validation
  are outside the interval. The server is stopped by SIGTERM after the final response.
- A worker wall clock includes making the store copy, startup, statistics readiness,
  both passes, exports, qualification and cleanup. Peak memory is child process
  `wait4` maximum RSS in bytes on this host. It covers both passes and outside-clock
  operations. The experiment did not measure allocation peaks for individual queries.
- The query guard was 150 s, the HTTP socket timeout 120 s and the worker guard
  1,800 s. The protocol rejects incomplete coverage, validation errors, unexpected
  exits and leakage of instrumentation. A failed primary or secondary speed screen
  remains observable after validation.

## What the small files preserve

[workers.tsv](workers.tsv) has 80 rows, one per worker. Its `run` is a zero-based
index. `child_exit` is 0 for the embedded process and −15 for the planned HTTP shutdown.
`launch_offset_ns` uses the first timed dispatch as its origin. Timed worker intervals
do not overlap. Diagnostic timing fields are absent by design.

[responses.tsv.gz](responses.tsv.gz) expands to 25,600 tab-separated observations.
Join on `run`. The pass, index and request key must match the computed schedule.
`offset_ns` is relative to the worker's own request loop. `ns` is the request clock,
and `drop_ns` is the separate destructor clock, zero for HTTP. Blank measurements
and inapplicable counters are marked `-`. Per-worker query and drop sums reconcile
with the worker table. All measurements are integer nanoseconds.

[answers.tsv](answers.tsv) contains 40 unique ordered references in action order.
The four spellings agree exactly. Each response records `typed_id` and `wire_id`
as separate zero-based row numbers into this dictionary. The compacting step looked
up each **observed** SHA-256 independently and checked the row and byte counts.
A reference permutation, wrong code or altered response breaks replay. The typed
digest covers four ordered, bound IRI strings per row with tab separators and LF.
The wire digest covers the exact compact JSON bytes. A different valid serialization
would fail this stricter check.

`route` reports how the original verifier handled that action. In diagnostics the
first occurrence received a literal comparison with the reconstructed response.
In timing the first occurrence used the pinned digest. All subsequent occurrences
within the worker are marked `repeat` and still require the same answer. Each worker
has 40 first occurrences and 280 repeats. These are independent of the pass label.
Each pass covers 2,349,092 rows and 462,782,164 body bytes. The release includes
commitments and counters, omitting the original answer bodies and machine logs.

The default replay checks the two digest dictionaries, trial sequence, every result
receipt and the original reference table hash. `--source` also checks the generated
files and reconstructs the answers from triples using [proof.py](proof.py).
That verifier seeds one bit per supplier on the transpose and accepts it at a
local node only after traversing at least one edge. A cycle can therefore witness
self-reachability. It verifies the sorted tuples, full JSON, endpoint counts, grouped
encodings and lexical variation. It bounds the stable sort passes using inversions
across supplier and event boundaries. Edge visits come from diagnostic counters.
The original binary and plan hashes are provenance records. The packet does not
authenticate the trial independently of the producing machine.

## Work and speed calculations

[diagnostics.tsv](diagnostics.tsv) gives counts per action and per spelling in either
pass. Multiply the sum of any count column by four for a 160-request pass.

- `bridge_counts` in the response table gives the inverse flag, rectangle count,
  witness slots, two ordered endpoint counts, endpoint product, flipped flag,
  matching endpoint cells, result rows, edge visits, reserved zero and propagation
  block count. After normalizing orientation, all arms and spellings agree.
  The pass contains 4,808,212 slots, 1,769,228 endpoint pairs, 530,508 matching
  cells and 713,440 edge visits.
- `sort_counts` gives W and F rows, runs, sort keys, distinct IRIs, varying keys
  and scatter passes. This workload has a unique projected tuple per matching slot.
- `group_counts` gives F or M mode, rows, matching cells and encoded entries.
  Each entry is an active event or a distinct active local within the action.
  M adds the active local count and emitted runs. Per pass, F and M each report
  80,776 encodings, of which 8,344 represent locals. These counts describe
  grouped input records. Both paths emit the full output.

[latency.tsv](latency.tsv) pools 1,280 clocks within each API, arm and pass.
Nearest rank uses the sorted element at one-based rank `ceil(n × p / 100)`.
`serial_qps` divides 1,280 by summed request seconds. `worker_qps` divides 2,560
by the eight worker wall times summed in seconds. The worker rate and RSS values
are shared by both pass rows.

[screens.tsv](screens.tsv) uses pairs in candidate–control order. Each entry is
a geometric mean of eight **within-block** ratios. `total` uses the sum of 160
request clocks. Project columns use their 40 clocks. `p99` uses rank 159 per
block, so dividing pooled p99 values in the latency table gives a different
statistic. `wins` counts faster total blocks. A screen passes if and only if

- total time ratio is strictly below 0.90,
- every project time ratio is strictly below 1.05, and
- p99 and worker peak RSS ratios are both at most 1.05.

[summaries.py](summaries.py) tests exact rational products against each threshold
raised to the number of included blocks. Six-decimal values are for display.
F/W and M/W must each pass separately on IDs first, IDs repeat, HTTP first and
HTTP repeat. M/F, W/A, F/A and M/A are descriptive. [blocks.tsv](blocks.tsv)
retains every paired total and the `without_total` and `without_failed` values
after removing that block alone. The replay reapplies the screen to each set of seven
blocks. `loo_failed` counts those failures. For example,
`rg` names a failed project bound. A dash means all bounds held. The deletion
analysis measures sensitivity and does not change the registered decisions.

[symmetry.tsv](symmetry.tsv) compares form totals with geometric means of paired
block ratios within the same arm. `within_5pct` requires both t/i and r/s in
`[1/1.05, 1.05]`. The further t/r and i/s ratios compare physical transposition.

[losses.tsv](losses.tsv) reports a form whenever the median of eight paired time
ratios is greater than one. For an even number of blocks the median averages the
two central ratios. `severe` counts medians above 1.5 and `worst` is the highest
median. [spikes.tsv](spikes.tsv) retains all individual ratios above 1.5, including
those with a fast median. The denominator for `slower_observations` and
`observations_over_1_5` is 1,280 per comparison. [action-losses.tsv](action-losses.tsv)
uses a different criterion. It reports each action where total candidate time
exceeds control time across its four spellings and eight blocks. `b0` through
`b7` are signed differences in ns. Positive `excess_ns` means net time lost.
The optional output also contains the complete `all-forms.tsv` and `all-actions.tsv`.
The two APIs and passes stay separate throughout the comparison.

The measurement manifest covers files in this directory. The source directory has
its own manifest.
