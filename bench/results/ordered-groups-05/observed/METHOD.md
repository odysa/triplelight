# Measurement and verification

## Scope of the guard

The outer relation supplies `g,h` and the inner relation supplies `a,b`. In the timed queries the
hidden outer order lane occurs between the two inner keys. An endpoint pair contributes the product
of witness multiplicities once if reachable. Multiple paths between that pair do not multiply the
result. The final answer is an ordered bag.

Fix a `g,a` block and use ranks in the requested directions. Full ordering sorts its hits by `h` then
`b`. Emission without the hidden lane sorts by `b`. These visible sequences agree exactly when there
are no two hits with strictly increasing `h` and strictly decreasing `b`. A crossing creates a
visible inversion. Conversely, every equal-height run already orders by `b`. If no crossing exists,
the last value of any earlier run is at most the first value of each later run. Repeating equal rows
preserves the argument.

This proof concerns the eligible layout. It requires conditioning on actual hits. An inversion
between two endpoint values that never co-occur in the block gives no reason to refuse. Equal `b`
ranks must be pooled for the test and their occurrences retained for emission. Exposing `h`,
exceeding the supported width, or requesting a page invokes other checks.

The four settings used the same candidate executables. F maps to `TL_GROUP_PROJECT=1`, V and S to
`visible`, and X to `observed`. Every arm requested one Rayon thread, a 128 MiB cache,
`TL_BRIDGE=bits-few` and `TL_ORDERED_PROJECT=1`. Each process received its own copy of the six-file
store. The four indexed orders plus dictionary and manifest occupied 199,939 bytes in this small
snapshot. There was no separate build of the main branch.

## Diagnostic boundary

The graph had 25,047 distinct triples. Before timing, strict Jena ARQ 5.4.0 commitments matched all
36 ordered cases. A separate full-store export was checked against the unordered graph, including RDF
term types. That export used no ordering selector and supplied no timing observation.

The diagnostic schedule used one process per arm and API for the 29 unpaged requests and another for
the seven page controls. Each ran its roster twice. A request therefore contributes 16 diagnostic
responses across two APIs, two passes and four arms.

| Case class | Requests | F | V and S | X |
|---|---:|---|---|---|
| Extra opportunities | 12 | Packed | Decline | Direct |
| Already visible | 4 | Packed | Direct | Direct |
| Strict crossing | 11 | Packed | Decline | Decline |
| Exposed hidden lane | 1 | Packed | Decline | Decline |
| Inner count 129 | 1 | Packed | Decline | Decline |
| Pagination | 7 | No marker | No marker | No marker |

A decline is an expected transition to ordinary execution. Each decline had the grouped producer
marker, the fallback marker and a packed ordering result. Direct execution had the expected producer
and terminal counters. Pagination controls ran separately so absence of markers was checkable. V and
S produced identical counters on all 144 matched requests. Timed sessions ran without these traces.

A two-edge swap in each timed pair replaces two complete keys with two others. It preserves both
degree sequences, the number of distinct complete keys, the projected multiset, the output length and
compact JSON byte length. The ordered answers differ. The
[source geometry](source/data/diagnostics.tsv) gives the first zero-based visible difference after
dropping the hidden lane. This is a logical output position. The crossing can be detected at a
different point in a physical scan.

| Profile | Outer × inner occurrences | Hit cells | Output rows | First wrong late row | Legal X emission positions |
|---|---:|---:|---:|---:|---:|
| Ridge | 1,024 × 128 | 1,024 | 16,384 | 16,352 | 1,024 |
| Fold | 1,024 × 128 | 512 | 8,192 | 8,132 | 1,024 |
| Dense | 216 × 128 | 6,784 | 20,352 | 20,346 | 1,024 |

### Why packed work changes

Packing combines adjacent equal complete keys before stable distribution. A distribution pass can be
skipped if the current lane is already monotone. In ridge and dense the initially smaller root set
and the order of active goals stay fixed across the pair. Each goal carries a single `b`. After
ordering by `b`, the legal `h` sequence is nondecreasing. Exchanging the two hit cells forces a
decrease between `b=14` and `b=15`. Both cases still require the tier and group passes. The
additional hidden-lane pass explains the change from three to four. In fold the inner endpoint is the
smaller set and the hidden key is an endpoint itself, so the same argument does not fix the pass
count. We measured two then four.

The [recorded counters](TABLES.md#work-observed-in-diagnostics) agreed in every API and diagnostic
pass. They count packed runs, distribution passes and direct emission positions. They leave
individual counter additions, cache accesses and physical check positions unmeasured. Even where the
two cases share a visible multiset and their F run counts agree, the interaction is a comparison of
whole strategies.

## Timing assignment

A single caller dispatched 24 serial blocks. Each block ran four fresh processes on each API. Each
process executed the same roster of six requests twice, giving 192 processes and 2,304 timed calls.
Pass 0 is the first traversal and pass 1 the repeat. Copying and verification can warm the OS cache.
Neither pass establishes a cold-cache result.

Start with the arm symbols `F V X S` and request labels
`ridgeok ridgelate foldok foldlate denseok denselate`. For adjacent pair number j, ranging from 0 to
11, the first block uses the following zero-based Williams rows.

* Rust uses arm indices `0,1,3,2` shifted by j modulo four. HTTP takes the reverse order.
* All processes use request indices `0,1,5,2,4,3` shifted by `j % 3` modulo six.
* The second block reverses both rows. The leading API is unchanged within each pair. Rust leads even
  j in the first six pairs and odd j in the last six.

Every arm row meets every request row once per API. Within the 12 blocks for a given leading API,
each arm occupies every position three times and each request occupies every position twice. The
corresponding directed predecessor counts are also balanced. These marginal balances cannot remove
every interaction between timing, processor load, request sequence and launch position.

V and S invoked the same implementation. Neither the command nor the environment supplied a sham
selector to the engine. Temporary paths and HTTP ports varied. The analyst knew the assignments. V
remains the primary denominator regardless of S.


### Clock boundaries and interference

* Embedded Rust measures native `query_ids` through complete row traversal. Export to SPARQL JSON and
  result destruction occur outside this clock. Destruction has a separate duration.
* HTTP measures a form-encoded POST to `/sparql` over a fresh loopback connection from connection
  construction through reading the complete response. The readiness probe issues no query. Response
  checks and close follow the query clock.
* Process wall time includes launch, statistics, both passes, native export or HTTP client work, and
  exit. It excludes store copying and post-exit receipt processing. Peak RSS comes from Darwin
  `wait4` for the engine child over both passes. The normal exit is 0 for embedded Rust and
  deliberate termination after all responses for HTTP.
* Each launch required a stable host boot, enough time before the absolute deadline and at least 1.5
  billion free bytes. The process alarm was bounded by 90 seconds. HTTP readiness and socket timeouts
  were 20 seconds each. Registration, diagnostics, timing and grading had no recorded errors.

**There was substantial background activity.** The pre-timing snapshot showed processes using 98.5%
and 76.7% CPU. The post-timing snapshot showed 99.6%, 85.3% and 83.0%. These are individual process
readings, with approximately 100% corresponding to one logical core. The two snapshots give no
continuous load history. The timing controller serialized the study without enforcing system-wide
isolation. The [order splits](TABLES.md#sensitivity-to-order) and S/V comparison show variation even
with balancing. Neither jitter nor shams were subtracted.

## How to read the estimates

For one API, pass and block, let T(X,G) be the summed query nanoseconds for arm X over request group
G. Form T(X,G) / T(Y,G) on the same group and block. The registered measure is the 24th root of the
product of these ratios. A single-request comparison uses the same calculation with one key. The same
six contrasts apply to the legal trio, late trio, all six requests and every individual request.
Interaction divides a legal ratio by the corresponding late ratio before taking the geometric mean.
Repeated observations, mirror pairs, order splits and contrasts sharing a process are dependent.

The replay multiplies exact fractions. To certify rounding to six decimal places it compares the
exact product to the corresponding powers of the two rounding boundaries, resolving ties toward the
even integer. The test suite separately verifies the four primary results by integer inequalities on
unrounded X and V clocks.

An action loss is a strict increase on a matched single request. A block loss is a strict increase on
a matched group total. The totals use 24 blocks × 2 APIs × 2 passes × 6 contrasts multiplied by six
actions or three groups. The six-request union overlaps both trios. Quantiles use one-based nearest
ranks. Serial throughput divides requests by summed query seconds. Whole-process throughput divides
by summed process seconds.

## What the release can verify

The source and timing packets are independently sealed. The timing replay reads the pinned source
manifest, request text, subset, geometry and expected answers. It checks the timing
[measurement manifest](measurements/SHA256SUMS) and rebuilds the complete session order. Untimed
evidence enters only the diagnostic and answer checks.

| File under `measurements/` | Unit |
|---|---|
| `calls.tsv` | 2,880 assigned observations with API, treatment, pass, position, query, receipt link, diagnostic marker link if applicable, query nanoseconds and drop nanoseconds |
| `receipts.tsv` | 70 unique API-specific answer records with exact body SHA-256, byte length, success flag and transport checks |
| `markers.tsv` | 38 distinct route and counter combinations from diagnostics |
| `sessions.tsv` | 208 process records with launch position, relative durations, peak bytes, counts and ordered file commitments |
| `references.tsv` | Row counts and SHA-256 commitments to eleven original result tables |
| `admission.json` | Recorded gates, census, failure counts and anonymized CPU readings |

The API labels `ids` and `http` distinguish native Rust and HTTP. Diagnostic blocks −2 and −1 cover
unpaged requests and pagination respectively. Nonnegative blocks are timed. Public positions and pass
indices start at zero. A blank field is inapplicable. The native transport requires the expected row
count. HTTP requires status 200 and the SPARQL JSON media type.

Each answer SHA-256 covers compact JSON with the variable header, typed bindings in order and all
repeated rows. The public check compares exact response commitments against the assignment, including
pairs with equal bags and differing order. It expands the compact links to the original chronological
sample records with sorted JSON keys, no extra whitespace and one line feed per record. The SHA-256
of each reconstructed stream must equal the originally indexed sample digest. The requests `knotlate`
and `knottwin` return identical bytes but have distinct assignments. This leaves 35 distinct response
bodies and 70 API-specific receipts across 36 requests.

For diagnostic records, the `bridge` field retains the twelve ordered numeric fields of the producer.
The `packed` tuple contains rows, runs, key count, distinct count, varying lanes and passes. The
`group` tuple gives rows, matches and encoded count, followed on direct execution by inner count,
emission positions and mixed prefix count. Each marker must match its registered pattern in the
[case definitions](source/data/expected.tsv). The replay also checks the exact digest of the filtered
marker sequence, including one final line feed per marker. It rejects a changed pass count even if
the new value is within the registered range.

The public files omit private paths, process identities, raw logs, absolute times and full response
bodies. Replay verifies the recorded commitments. It cannot recover the original host state or
reproduce runtime performance without a new experiment. See the
[source instructions](source/README.md) for reference answer generation.

### Expanded replay outputs

The optional `--out` export is written only after verification. Every listed table matches the
original analysis digest.

| Table | Rows | Contents |
|---|---:|---|
| `routes.tsv` | 128 | Observed diagnostic route counts by API, pass, arm, class and timing eligibility |
| `actions.tsv` | 3,456 | All paired single-case query clocks, positions and route predictions |
| `losses.tsv` | 2,253 | Every slower single-case comparison |
| `blocks.tsv` | 1,728 | All paired group totals |
| `block_losses.tsv` | 1,093 | Every slower matched group |
| `keys.tsv` | 144 | Per-case estimates, position splits and all twelve mirror results |
| `ratios.tsv` | 72 | Corresponding estimates for both trios and their union |
| `interaction.tsv` | 96 | Legal divided by late effects, per block and in aggregate |
| `latency.tsv` | 48 | Quantiles, maxima, totals and serial throughput by group |
| `key_latency.tsv` | 96 | The same distribution statistics for individual cases |
| `worker_ratios.tsv` | 12 | Both-pass peak RSS, wall and query ratios |

The `expected_candidate` and `expected_control` columns are predictions for timed calls. Only the
diagnostic traces establish observed execution routes. No competitor comparison, workload prevalence,
natural refusal rate or default dispatch decision follows from this panel.
