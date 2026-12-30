# Design, checks and provenance

## Fixed experiment

The store has PSO, POS, SPO and OSP orderings, a unified dictionary and a
manifest. The six files total 26,451,598,094 bytes. This total describes
the input used by every arm. The [inventory](evidence/inventory.json)
records sizes and hashes. The original harness hashed the snapshot at
registration and closure and checked file identity during the run.

The fixed syntax is the original source body followed by the ASCII suffix
` LIMIT 127 OFFSET k`, with `k` in decimal. There is no imposed sort.
Only the two registered bodies were admitted. Both have two incoming
edges with a common object and distinct leaf variables. The projection
contains `x1, x2, x3` in that order, with multiplicities. Source digests,
the 13 request digests and the four orientation-specific boundary choices
are in [origin.json](evidence/origin.json). The two boundary choices for
155 coincide. For each orientation the storage oracle selected the first
outer edge with degree at least three whose exclusive end rank `B` is at
or beyond half the answer count rounded down and leaves at least 124
rows. Starting three rows before `B` tests a wrap in that orientation.

The Linux run used one boot, serial workers, one request in flight,
`RAYON_NUM_THREADS=1` and one fresh process per executed slot. The following
are invocation forms for the registered executables. Store and port
arguments are placeholders.

```sh
wdbench-ids "$STORE" 1024 30 1024 128 65536
wdbench-owned owned-v1 "$STORE" 1024 30 1024 128 65536
triplelight serve "$STORE" "$PORT" --disk --no-stats --cache-mb=1024 \
  --query-memory-mb=1024 --query-timeout=30
```

- `ids` runs Rust `query_with` with `raw_ids=true`. `owned` uses
  `raw_ids=false`. Both clocks include visiting the returned rows through
  `black_box`. The workers serialize to SPARQL JSON after the native API
  clock stops. The supervisor verifies the framed response and row count.
- `http` sends a fresh loopback `POST /sparql` with
  `Content-Type: application/sparql-query`, `Accept: application/sparql-results+json`
  and `Connection: close`. Its API clock runs through reading the response.
  Readiness uses a fixed COUNT over HTTP. Native workers check the graph
  count directly. All readiness checks require 1,253,567,798 triples.
- Cache and query budgets are each 1,024 MiB. The worker address-space
  limit is 12 GiB. The engine timeout is 30 seconds with a four-second
  supervisor allowance and a separate 140-second startup limit. The
  response checks allow 128 rows and 65,536 bytes. The scratch monitor
  checks 256 MiB of linked allocations and at least 4 GiB free. The file
  size limit is 64 MiB.

## Arms and physical work

| Arm | Binary | `TL_FACTOR_PAGE` | Requested behavior |
|---|---|---|---|
| stock | stock | unset | ordinary reader |
| off | candidate | unset | same executable as all enabled arms for that API |
| on | candidate | `1` | factorized clipping with scan access |
| rank | candidate | `rank` | try exact inner-rank intervals |
| adaptive | candidate | `adaptive` | also allow a merge cursor for clustered keys |
| profile | candidate | `profile` | also allow exact degree reuse for scattered keys |
| suffix | candidate | `suffix` | also allow a certified restart near the end |

A requested arm can fall back. The traced `page_mode` for `on` is `scan`.
`page_first` records the chosen outer edge, 0 on 155 and 1 on 158 here.
Two empty pages cannot distinguish orientation by answer alone.
`page_rank_reads` counts accepted provider visits. `page_rank_ids` counts
IDs returned by those visits before repeated projection. A zero count for
merge records no observed merge work in these diagnostics.

The profile can open after 64 lookups when the outer PSO traversal visits
scattered centers. It reserves at most 1 MiB of table slots per query.
A partial table answers known degrees and falls back to exact probes.
With complete inner support the sum over centers of the product of both
degrees certifies the answer total `N`. Only then can an unseen center
be treated as absent and an offset at or beyond `N` be certified empty.

For a small positive residual `r = N − offset` in 1 through 4,096, the
suffix implementation also checks relation size, metadata and memory.
It uses forward seeks to bound the last subject and proposes at most
two start keys. Numeric spacing is a hint. Each accepted restart requires
exact suffix weight `W ≥ r` from a complete traversal of that candidate
suffix. The omitted prefix weighs `N − W`, so the local offset is `W − r`.
Failure to certify resumes the ordinary profile path. Only admitted batches
increment `page_suffix_rows`, even when later work abandons a trial.
The value excludes rows already fetched in a rejected batch. It cannot
serve as a hard upper bound on decoded rows or device traffic.

## Admission and correctness

1. The fixed roster covers 13 cases × 3 APIs × 7 arms. One traced
   diagnostic per cell uses `TRIPLELIGHT_TRACE_PLAN=1` and natural cache
   state. Two subsequent timing blocks per cell have tracing disabled.
   Each admitted block contains exactly four calls and no explicit warmup.
   The second block reverses both case/API traversal and arm order. The
   deterministic rotation, assignment hashes and diagnostic links are
   reconstructed by `ledger.schedule`.
2. Admission is local to the case, API and arm. Failure blocks both
   scheduled timings in that cell. The run driver exited 2 for an incomplete
   roster. The archived export exited 0. The controls' diagnostic refusals
   remain visible as `memory_limit`. Blocked workers have no timing or
   resource estimates. An HTTP worker ending with signal 15 after service
   is the recorded teardown path. Native workers ended with status zero.
3. The storage oracle bypassed the SPARQL planner and evaluator. It
   reconciled the predicate slices across POS and PSO, merged object
   degrees for the logical cardinality, and derived each page for both
   outer-edge orientations. Decoding and witness checks covered 2,354
   projected rows across both orientations. The oracle shares the store,
   decoder and dictionary with the engine. Correlated storage bugs remain
   possible.
4. The original verifier bound actual request bytes and response framing
   to the sealed calls and checked ordered answers against the oracle.
   The portable ledger provides SHA-256 commitments to the response body,
   ordered projected rows and sorted multiset. Row commitments use compact
   JSON with a final newline. Sorting preserves duplicate rows. Every
   success matched a registered orientation and all successful calls for
   each case agreed across APIs and arms. The offline verifier also checks
   equality to each timing's diagnostic. It cannot reconstruct lexical
   answers from hashes alone.

## Clocks and resources

The controller's prelaunch hook recorded one successful cache pass for
each of the 390 issued timed workers. It reported zero resident pages
across the six files, covering 6,457,914 file pages of 4 KiB, **before**
process launch. Hook time for these workers sums to 573.157 seconds.
[cache.csv](evidence/cache.csv) has one record per launched slot.
A blank residence field denotes the diagnostic's natural state.
Startup can touch data before call one. Repeats share their process,
cache and request. Hardware cache state and repeat-call residency are
unknown.

| Field in the tables | Denominator or interpretation |
|---|---|
| `api` | Native engine and row consumption or HTTP through body read |
| `wall` | Outer call including transport and native JSON export |
| `exchange` | Controller interval bracketing each call, including bookkeeping |
| `window` | Selected exchanges plus gaps between selected calls inside a worker |
| `worker` | Process interval including startup, all calls and teardown |
| `elapsed` | Sum of slot intervals including preparation, excluding offline review |
| `rss_bytes` | Maximum process high-water RSS from worker resource records |
| `scratch_peak` | Maximum observed linked allocation by file blocks, sampled every 50 ms |

All rates count credited calls divided by the corresponding time in seconds.
Whole-worker and elapsed rates use all four calls on first and repeat rows
too. They include no run time for unissued slots. The elapsed rate includes
failed issued workers in the same timed arm. Diagnostic costs remain
separate. Resource summaries retain executed failures. CPU counters are
microseconds, clocks are nanoseconds, sizes are bytes, block and fault
counts are the OS counters. A process peak includes caches, mappings and
other memory outside the engine grant.

## Statistical units

`all` pools four positions, `first` uses call one and `repeat` uses
calls two through four. Per-case latency distributions have only eight,
two and six calls respectively. Nearest-rank p95 and p99 consequently
equal the observed maximum in each such cell. Pairing requires the same
case, API, block, cache policy, warmup, call count, projection, sequence
and bag. Every comparison uses the later arm in the table as trial.

For each period, sum durations over its selected positions on each side.
Divide the two sums to get one block ratio. Historical pair percentiles
use the nearest rank of the two block ratios, so p50 is their minimum.
The total divides pooled trial time by pooled control time. The added
`median_case` first divides the paired sums over both blocks for each
case and then takes the ordinary median of those case ratios. It differs
from dividing marginal medians. `both_blocks_slower` counts cases whose
trial lost in each order. `worst_case` indexes [cases.csv](results/cases.csv).

The added groups are descriptive and overlap. `head` covers zero offsets,
`tail` the four near-end pages, `beyond` the two empty pages, `interior`
the midpoint and boundary probes, and `non_tail` every page outside
`tail`. Group and pattern totals must not be added together.
Diagnostic work totals sum counters per API. In particular
`page_profile_bytes` adds allocations across queries and
`page_profile_total` repeats logical cardinalities for certified
requests. Neither field measures peak memory or returned rows.

## Reproduction boundary

The pinned [public release](evidence/archive/SHA256SUMS) is retained
byte-for-byte. Its manifest SHA-256 is
`139099bd55f78699f44b44969a9b06fdcb3142c3367f7d1ebe0ff2a71c5d221a`.
The private acquisition manifest SHA-256 is
`b11a355caadbadd8d4221c11d1710255701a77a25c93a59dd5faa4d642561376`.
The canonical gzip observation file SHA-256 is
`815cbe93397074d6d7555422568b655773aabce8723eed8319f417fb142d6cde`.

| Registered source | Revision | SHA-256 of tree manifest |
|---|---|---|
| Stock | `37569c4438a9cfeb98b6551814b034a64def9c1c` | `cbac2fde9e6249215ba422989893ffd22f7c248f374a5ae558afb972f3350eb0` |
| Candidate | `5ed7afa04a3c4dcaee989ec9961e6bb1d5e483a9` | `c0a43f75f9950696c289b5e5e6a2606a4170b355d59b83499fbccc18b5c597cc` |

These are historical source registrations. The six executable hashes
are in `builds` in the ledger. A source label alone cannot establish
binary reproducibility. This kit reproduces the observations' arithmetic
and consistency checks. A fresh acquisition needs the source trees,
registered graph, oracle and measurement harnesses.

`verify.sh` checks the package and runs mutation tests. `replay.py` creates
a new directory with five current CSVs and six historical tables under
`historical/`. Tests compare all eleven outputs byte for byte, rederive
percentiles and matched estimates and reject altered cache observations,
clock boundaries, answers, admission, counter certificates and assignments.
The archive README describes the original exporter. Use this kit's
[offline command](README.md#replay-and-inspect) for the portable replay.

### Optional audit for receipt holders

Only the original custodians need this step. Use trusted, sealed copies
of the inputs. The historical verifier and storage-oracle scripts execute
locally. The exporter checks the private manifest and original report,
reconstructs the ledger from individual receipts, replays the storage
reference and checks the six executable hashes against both artifact
manifests. It neither launches workers nor issues requests.

```sh
python3.12 -IBS -Werror extract.py \
  --capture "$RUN" --outside "$ACQUISITION_MANIFEST" \
  --kit "$SEVEN_ARM_KIT" --design "$ROSTER" \
  --oracle "$ORACLE_KIT" --reference "$REFERENCE" \
  --stock "$STOCK_ARTIFACT_MANIFEST" \
  --candidate "$CANDIDATE_ARTIFACT_MANIFEST" --out "$NEW_EXPORT"
diff -r evidence "$NEW_EXPORT"
```

The resulting export contains only the fixed public packet, file
inventory, reference and build commitments, and selected cache fields.
The private receipt tree and graph stay outside the report.
