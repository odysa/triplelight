# Design and verification

## Questions and controls

The Linux experiment uses **one release**, three interfaces, a fixed
query workspace and the same 1,253,567,798-triple graph. The segment (SEG)
is an experimental read-only snapshot. V5 is the retained four-order store.
The design estimates the effects of these two implementations on two
incoming-star patterns. It does not include a six-index arm, other
engines, ingestion or general SPARQL coverage.

| Contrast family | What changes | What stays fixed |
|---|---|---|
| Layout | V5 → SEG | Reader policy, executable and API |
| Reader | One policy → another | Layout, executable and API |
| Combined | Layout and policy | Executable and API |

All contrasts also fix the registered request, block, cache treatment,
warmups and call count. A combined contrast cannot separate the two
changes. A fixed-policy layout contrast includes its storage implementation,
cache behavior and any changes in which optional operations can execute.

Every request uses `LIMIT 127 OFFSET k` appended to a registered WDBench
source. Each source projects the two leaves and the common object. There
is no imposed `ORDER BY`. Cases appear in the [index](results/cases.csv).

| Offset selection | Source 155, P106 with P106 | Source 158, P106 with P279 |
|---|---|---|
| Head | 0 | 5 |
| Half the logical row count, rounded down | 1 | 6 |
| 127 rows before the end | 2 | 7 |
| 17 rows before the end | 3 | 8 |
| 29 rows past the end | 4 | 9 |
| Inner-list boundary probes | 10 | 11, 12 |

The last row uses the first qualifying outer-edge end position in each
orientation at or beyond the midpoint. Its degree must be at least three
and there must be at least 124 rows remaining. The request starts three
rows before that boundary. The two choices for source 155 coincide.
A boundary targeted in one orientation need not occur at the same
position in the other.

### Three-arm accounting

[decomposition.csv](results/decomposition.csv) follows a single page
through three measured arms. Let A be a V5 reader, B the same policy
on SEG and C one weighted policy on SEG. It retains an offset only when
all three pairs qualify in both block orders. For any one API and clock
the total durations satisfy

`C / A = (B / A) × (C / B)` and `C − A = (B − A) + (C − B)`.

B can use rank, profile or suffix. Changing B changes the split, even
when the endpoints are identical. A ratio above one on a single step can
therefore coexist with an end-to-end gain. The identities apply to pooled
times on this common set. Products of marginal medians or unrelated
subsets do not have this interpretation.

## Arm identities

| Reader | V5 | SEG | `TL_FACTOR_PAGE` |
|---|---|---|---|
| Ordinary | `off` | `inc_off` | unset |
| Clipped rectangles with rank access | `rank` | `inc_rank` | `rank` |
| Bounded degree table | `profile` | `inc_profile` | `profile` |
| Profile plus certified suffix | `suffix` | `inc_suffix` | `suffix` |
| Weighted address selection | — | `inc_weighted` | `weighted` |
| Sparse weighted address selection and continuation | — | `inc_sparse` | `weighted-sparse` |

SEG sets `TL_SEGMENT_STORE=1`. V5 leaves it unset. The arm names identify
the requested policy. Use the separate diagnostics to identify actual
routes. Timing workers have tracing disabled.

- **Rank** clips runs of outer occurrences using an exact count of
  matching inner rows. The two rank intervals of a page can wrap. An
  accepted provider visit is counted in `page_rank_reads`.
- **Profile** tries a bounded table of exact inner degrees. If it covers
  the inner support it can certify the join total by summing products of
  degrees across matching centers. Otherwise unseen keys still require
  exact lookups.
- **Suffix** uses that total for a bounded trial near the end. Given a
  positive residual `r = total − offset` and verified suffix weight
  `W ≥ r`, the local offset equals `W − r`. The counters distinguish
  rows returned in storage batches, admitted after checks and examined
  for degree lookup. The invariant is
  `page_suffix_examined ≤ page_suffix_rows ≤ page_suffix_fetched`.
  An accepted suffix requires equality. In a failed trial an oversized
  batch can contribute fetched rows without admission. The counts can
  include repeated visits, and exclude the later output scan.
- **Weighted** treats each outer occurrence as an interval whose length
  is the matching inner degree. For each shared object the inverse from
  POS ordinals to PSO positions is sorted. The reader can use direct
  walks, an exact total, a common weight with exceptions, or median
  pivots over inverse intervals. At a pivot it compares the requested
  rank with the exact mass to its left and the pivot's own mass.
  `page_weighted_windows` counts selection rounds and
  `page_weighted_slots` counts inverse selections and split probes.
- **Weighted-sparse** changes the choice of exceptions and can reuse
  address-selection scratch for a continuation heap across sparse gaps.
  It reserves 16 bytes per cursor. A nonzero scratch charge alone cannot
  establish use of that heap. `page_frontier_rows` counts outer
  occurrences delivered by it. The two P106 aliases of 155 share a
  relation, so that shape cannot take the continuation path.
  Successful direct execution stays in the denominator. The two weighted
  policies differ at multiple points and cannot isolate the effect of
  the heap alone.

## Acquisition

The x86-64 Linux build used Rust 1.100.0. The recorded source revision is
`878a8e66e08b491d126a86a05e0a9b02c3742bdb`. Its source tree manifest
SHA-256 is `a421a169f84eef2c305ea97ea48fb48ba424a51d346b30de99cbdf8920a698bb`.
Each public ledger carries SHA-256 values for the three executables, both
store inventories and the registration and closure receipts. The source
label alone cannot prove reproducible compilation.

The following show the invocation forms. Each executable receives only
the selected store. The variables stand for deployment-specific values.

```sh
wdbench-ids "$STORE" 1024 30 1024 128 65536
wdbench-owned owned-v1 "$STORE" 1024 30 1024 128 65536
triplelight serve "$STORE" "$PORT" --disk --no-stats --cache-mb=1024 \
  --query-memory-mb=1024 --query-timeout=30
```

With `RAYON_NUM_THREADS=1` the harness processes one request at a time.
Rust ID and owned workers each check the graph count during startup.
HTTP uses a fixed COUNT for readiness and a new loopback connection for
each `POST /sparql` with `Content-Type: application/sparql-query` and
`Accept: application/sparql-results+json`.

The controller limits startup to 140 seconds. A 30-second engine timeout
has four seconds of outer grace. Limits are 128 rows, 65,536 response
bytes, a 1 GiB query budget, a 1 GiB disk cache option and a 12 GiB process
address-space cap. The scratch monitor checks 256 MiB of linked file
allocations and at least 4 GiB free. The file size limit is 64 MiB.

The V5 budget divides into seven shares, three for the dictionary and
four for numeric indexes. SEG uses the same dictionary share but retains
each touched predicate's entire validated compressed relation for the
life of the process. Those frames live outside V5's evictable numeric
block cache. Equal settings allow different process memory use. A
two-predicate test cannot bound resident memory on many predicates.

The two directories contain physically distinct copies of one dictionary.
Each layout's total includes exactly one dictionary. File lengths are
logical bytes. The segment already includes its metadata. Inventory
hashes and file identity checks cover both layouts, including the
independently pinned segment. Digests identify files. Equivalence beyond
the checked pages requires separate full-graph evidence.

## Order, cache and admission

The pilot uses only cases 1, 7 and 12 with a traced diagnostic per API
and arm. It supplies zero timing blocks. The full run repeats its own
diagnostics for every case, without inheriting pilot admissions. Each
round checks the registered boot at closure. No timing estimate combines
different rounds.

The full schedule has two reversed timing blocks per case and API. Cases
and APIs are ordered by the digest of their registered labels and arms
follow a rotation of one ten-position sequence. The second block reverses
cell and treatment order. `contract.schedule` reconstructs the exact
plan, including the rotated diagnostics, and checks its digest. A linked
diagnostic failure blocks only the corresponding case, API and arm. The
two scheduled timing slots remain in the ledger with unissued calls.

Only diagnostics enable `TRIPLELIGHT_TRACE_PLAN=1`. Their OS cache state
is natural. Before each issued timing worker the controller checks cold
residency across both stores, including both dictionary copies. The
[cache records](evidence/full/cache.csv) retain pass counts, time, address
cap and final resident pages per file. Empty columns indicate a diagnostic.
Readiness can touch data between that observation and the first measured
call. There are no explicit warmups. Calls two to four use the same
request and process. No separate experiment primes a warm OS cache or
measures device cache residency.

## Correctness boundary

A separate storage oracle uses the V5 dictionary and PSO and POS slices.
It checks that enumerating each predicate in one order consumes exactly
the postings in the other. Merging center groups with checked degree
products gives logical cardinalities of 3,798,059,560,441 for 155 and
368,869,491 for 158. It derives each page in both outer-edge orientations
without expanding the full product. The reference replay verifies 2,354
projected rows across both orientations of the 13 pages. This check
bypasses the query planner and executor. It shares the V5 storage decoder
and dictionary, so correlated bugs remain possible.

The original private verifier binds request and response bytes to each
call, including native frame lengths and HTTP status. It compares the
ordered projection and a sorted multiset preserving duplicates. Portable
commitments hash compact JSON rows in `x1, x2, x3` order with a final
newline. The bag commitment sorts the rows first. Compared answers must
also have the same projection header and body digest. This physical
reproducibility check is stricter than unordered SPARQL slicing.

The published packet retains closed-vocabulary factor-page diagnostics
and hashes. It excludes query text, answer values, arbitrary logs,
service addresses, private file names and machine identifiers. The
offline replay checks those commitments and the recorded counter schema.
Original frame capture and independent derivation of the reference
require the retained private receipts.

## Reading the estimates

- **API** uses native query execution through visiting ID or owned rows
  before JSON export. HTTP counts a new loopback request through reading
  its body. **Wall** also covers framing and transport. **Exchange**
  adds surrounding controller work. **Window** includes gaps between
  selected exchanges inside a worker.
- **Worker** covers startup, readiness, process probes, four calls and
  teardown. **Elapsed** also includes the slot's preparation. It excludes
  offline analysis. Diagnostics are separate. Whole-worker fields in
  `arms.csv` and `latency.csv` repeat across call periods. Process fields
  in the new comparisons appear only on `all` rows.
- QPS divides credited calls by the matching summed duration in seconds.
  All rates are serial. A failed gate has no issued timing, duration,
  throughput or ratio. Native successful exits are zero. The recorded
  HTTP shutdown after serving is signal 15.
- Latency percentiles are nearest ranks. Per arm, case and API, two
  workers provide two first calls, six repeats and eight pooled calls
  when both orders pass. Per-case p95 and p99 coincide with the observed
  maximum. Calls sharing a process are dependent.
- The [comparisons](results/comparisons.csv) count both sides' failures,
  which may overlap. A checked pair requires matching successful workers
  and answers. For the new ratios, exclude any provider fallback and
  require both orders of the case. A missing reverse observation removes
  that case on both sides. The historical tables also retain otherwise
  successful fallback comparisons.
- For each period, sum selected durations within a worker. Total ratios
  divide summed trial durations by summed control durations. The median
  case ratio gives each case equal weight after pooling its two blocks.
  Losses count trial durations strictly above control. `both_slower` counts
  cases losing in both orders. Historical pair quantiles are nearest
  ranks over block ratios and their two-block p50 equals the lower ratio.
- The added groups overlap. `155` and `158` identify source patterns.
  `head`, `interior`, `tail` and `beyond` partition the cases by offset.
  The last four groups omit combined contrasts. All 45 registered
  contrasts appear for each source and the full set.
- RSS is a worker process high-water mark from resource accounting. The
  ready and last process probes bracket the timed loop. Their deltas
  include unrelated allocations and I/O. Anonymous RSS growth is a proxy
  for retained heap. `io_read` tracks OS storage read bytes and `rchar`
  tracks bytes returned through reads. They differ from compressed payload
  sizes. A linked-file sample every 50 ms can miss brief or unlinked writes.
  Durations are in nanoseconds except CPU counters in microseconds.
- [Work totals](results/work_totals.csv) sum traced diagnostics per API.
  Table and scratch charges across calls describe cumulative work. The
  resource table separately reports peak memory. A trace cannot confirm
  that an untraced timed worker took the same route.

## What can be reproduced

Use [the offline commands](README.md#offline-replay) to verify the package.
The two `original.sha256` files are the acquisition manifests. Each also
names archival files omitted from this compact release. The replay
regenerates all fourteen historical CSV and JSON outputs per round and
verifies every one against those manifests. The original acquisition
README and compressed packet are outside the fourteen tables. The packet
is retained byte-for-byte. [anchors.json](anchors.json) records the
separate release and private manifest commitments.

The offline `historical.py` and `observed.py` modules adapt the original
table formulas and diagnostic checks. `audit.py` independently replays the
outcomes of these fixed runs. It checks their realized failures, so a
different experiment needs its own enrollment and verifier. `rollup.py`
adds balanced estimates and the resource split.

For custodians with trusted copies of the sealed inputs only, the optional
export executes the original private verifier and oracle replay. Run it
once per round with the appropriate input locations and a new output
directory. It does not start workers or read the graph.

```sh
python3.12 -IBS -Werror export.py --run "$ROUND" \
  --capture "$CAPTURE" --outside "$PRIVATE_MANIFEST" \
  --kit "$MEASUREMENT_KIT" --oracle "$ORACLE_KIT" \
  --reference "$REFERENCE" --artifacts "$ARTIFACTS" --out "$NEW_EXPORT"
diff -r "evidence/$ROUND" "$NEW_EXPORT"
```

`ROUND` is `pilot` or `full`. The private export checks sealed artifacts,
the storage reference, actual calls and hook observations against the
recorded commitments. The public archive alone cannot repeat acquisition
or certify external provenance.
