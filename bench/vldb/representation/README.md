# Choosing an implementation for a fixed RDF prefix

This experiment tests how storage layout changes the physical choice for
the same SPARQL algebra. All new choices are opt-in. The existing plan,
reservation checks, query cancellation and checked reads remain authoritative.
The selector never infers an empty answer from directory metadata.

## Structure

Previously, each eligible consumer called the reader directly. Count,
projection and nested seeding had separate control paths. An overlay tested
for edits in several methods.

```mermaid
flowchart LR
  A[Count] --> R[Snapshot reader]
  B[Projection] --> R
  C[Nested seed] --> R
  R --> T[Validated postings or masks]
  R --> U[Ordered cursor]
  O[Overlay] --> D[Per method edit checks]
  D --> R
```

Now the BGP consumer checks the algebra, retains already measured counts
and asks the planner to compare two implementations. The storage layer
controls the actual representation and may refuse admission before output.
The star and rectangle selectors share the profile and decision interface.
Their callers decide when these alternatives are legal.

```mermaid
flowchart LR
  A[Count or projection] --> G[Intersection admission]
  B[Nested seed] --> G
  G --> P[Representation planner]
  S[Factorized count] --> P
  C[Reachability rectangle] --> P
  P --> L[Opt-in decision and outcome log]
  P --> G
  G --> R[Validated posting reader]
  G --> U[Ordered cursor]
  R -->|declined before output| U
  O[Overlay] --> D[Delta prefix check]
  D -->|untouched| F[Directory profile]
  F --> P
  D -->|edited| M[Merged view]
```

These arrows describe runtime calls and results. The crate dependencies
remain one-way. Both storage and planning depend on the snapshot interface
in core. The executor calls the planner and snapshot.

## Directory bounds

A block stores its exact final key. For a prefix of length k, let a and b
be the first fences whose first k components are at least, respectively
strictly greater than, the prefix. The sentinel after the last block is
allowed. Only blocks in [a,b) and possibly block b can match. If a < b,
the final row of block a matches and every row from that point through the
last row of block b−1 matches by monotonicity. This gives a lower bound
without fetching a payload. The upper bound counts all covered rows except
the known nonmatch at the end of block b. Full keys are unique. Empty
prefixes have exact cardinality. A derived two-key order exchanges the
first two IDs. A one-key request on a derived order has no such mapping.

Adjacent payload offsets give the exact local byte count for sequential
orders. For a permuted directory, the midpoint of each of at most 64
equal-index strata estimates local bytes and descriptor counts. Every
stratum is weighted by its width. The sampled flag marks this approximation.
It can be biased on periodic layouts. A descriptor counts local bytes once.
Reading its donor may require two adjacent OSP frames. The shared flag
describes the whole physical order, including references outside the
requested prefix. Neither the byte count nor its implied decode cost
guarantees that a direct lane is usable.

## Interfaces and controls

- `Snapshot::prefix_profile` returns optional bounds and physical statistics.
  Unsupported readers and edited prefixes supply no profile.
- `TL_REPR_INTERSECT=cursor|packed|auto` chooses a cursor, requests the
  packed reader, or applies a work estimate. Unset preserves the previous
  reader controls. Forced packed access still requires an enabled pool.
- `Star` compares an unfolded row estimate against the cost of input scans
  and a weighted root stream. A budget miss or missing automatic profile
  keeps the existing implementation. `Rectangle` compares root-probe work
  in the two orientations. Unknown layouts use endpoint counts. The sweep
  and matching algorithm remain responsible for traversal guarantees.
- `TL_REPR_LOG` names a private, append-only JSON-lines diagnostic file.
  Tracing is disabled during timings. Planned cursor fallback, accepted
  packed work, declines and errors remain distinguishable. Logging a choice
  cannot establish that a downstream algorithm completed.

The initial analytical work vector counts local bytes, estimated decoded
triple bytes, external references, seeks, comparisons, materialized rows
and setup operations. Its weights are [2, 1, 8192, 192, 8, 64, 8192].
Scores are relative work units. The rectangle uses exact distinct counts
before weighting. Star fanout estimates can fail under correlations. A
nested seed without measured counts uses the midpoint of its fence bounds.

## Training protocol

Use Python 3.10 or later. Build each pinned source separately with Rust
1.100.0, one build job and a fresh target directory. In each release folder
place the CLI, `examples/embedded_bench` and `source.txt` containing the
full source commit ID. The source root should be clean when collecting
binaries. A separate clean harness revision may drive the replay.

```sh
cargo +1.100.0 build --locked -p triplelight --no-default-features \
  --features server --release --bin triplelight --example embedded_bench
git rev-parse HEAD > "$CARGO_TARGET_DIR/release/source.txt"

python3 -B -m unittest discover -s bench/vldb/representation
H=bench/vldb/representation
python3 -B "$H/run.py" "$OUT/train.jsonl.gz" --main "$MAIN" --candidate "$CANDIDATE" --work "$WORK"
python3 -B "$H/receipt.py" "$OUT/train.jsonl.gz" > "$OUT/summary.json"
python3 -B "$H/fit.py" "$OUT/train.jsonl.gz" > "$OUT/fit.json"
```

Each run creates a new receipt and refuses to overwrite prior evidence.
Generation, verification and hashing of the immutable base precede each
layout. Every arm reads the same files or a disposable byte copy. After
all requests, the file inventory must match. The four layouts cross V5
and adaptive compression with plain and projected POS. Each graph starts
from the same N-Triples generator and independent set matcher. The matcher
parses the generated restricted query patterns and enumerates the graph.
It preserves duplicate rows, hidden witnesses, IRI types, language-tagged
literals and the XSD integer type of COUNT.

The control and candidate with all switches unset are separate arms.
Forced cursor uses the same stream pool configuration as forced packed.
The full pool enables retention across queries. Each mode uses four fresh
processes per arm in mirrored order. Each start executes a complete first
pass and a repeat pass in the same query order. Alternate starts reverse
the query and arm orders. Statistics are ready before measuring. The first
pass does not imply a cold OS page cache or an empty cache for each query.
The harness controls one Rayon worker. This small synthetic study does
not estimate production speedups.

A separate loopback HTTP replay records storage counters, probes, packed
dispatch, spill bytes and planner logs. It sends one request at a time.
Untimed embedded replays verify the entire ordered decision stream against
that diagnostic trace. Trace disagreement prevents a model fit. A bypass
has no selector event, a decline has one. A failed attempt records its
error and missing calls. The validator refuses to fit incomplete schedules
or mismatched answers. Diagnostics and timed observations have separate
denominators. Every reported elapsed ratio is a median over starts for one
query, layout, API and pass divided by the corresponding control median.
Ratios above one indicate regressions.

### Prespecified calibration

For each exact-count, single-decision pair with successful packed admission
and complete metadata, compare the two forced medians. Both modes, both
passes and both retention policies receive equal weight. Exclude bypasses,
declines, estimated counts and cases outside the automatic cardinality
guard from fitting only. Retain their results in the full report. Search
180 nonnegative coefficient vectors over the decode, seek, comparison and
setup terms. Keep the other weights fixed. Break a tied mean log regret
by worst log regret, then distance from the analytical vector. The loss
is log of the chosen forced time divided by the better forced time.
A second search sets local, decode and donor coefficients to zero. It
tests whether physical information matters beyond cardinality features.
Leaving out each layout in turn tests transfer under the same graph.
Training fit and these internal checks are exploratory.

The synthetic held split uses independently hashed clusters and a separate
namespace. Before collecting any held answers, freeze the policy and the
complete execution protocol, including the candidate binaries, scripts,
flags, turn count and training receipt digest. The runner requires
`--split held --freeze FILE` with unchanged protocol, training SHA-256 and
policy SHA-256 fields. This verifies consistency with the supplied file.
Review and commit of the freeze before evaluation establish chronology.
The fitter refuses held receipts. Evaluation on other graph families and
full workloads is separate from this training experiment.

## Calibrated decisions and bounded runtime feedback

The [initial training receipt](../../results/vldb-representation/initial/README.md)
fixes the physical price vector [2, 1, 8192, 128, 4, 64, 32768] and
the cardinality vector [0, 0, 0, 128, 4, 64, 32768]. These prices apply
only to explicitly selected intersection modes. The star, rectangle and
original automatic policy retain analytical prices.

| `TL_REPR_INTERSECT` | Predicate and operator decisions |
|---|---|
| unset | Preserve pre-existing reader experiment controls |
| `cursor` | Use the ordinary implementation |
| `packed` | Attempt admission even with unknown statistics |
| `auto` | Initial physical model with unshared V5 interior projection |
| `cardinality` | Fit using cardinalities and setup with compatible reader required |
| `calibrated` | Physical fit with directory-visible local and donor capabilities |
| `adaptive` | Same physical fit with sampled decoded blocks and complete posting hits |

Each of the three new modes permits singleton endpoint delivery and checks
whether the pool is available. The previous automatic policy requires two
through eight inputs. Nonresident automatic choices use the same minimum
input of 32 and maximum of at least 512. A resident posting can serve a
singleton without revisiting disk. The reader still admits or declines
the request and must validate all bytes on a cache miss. The planner
never uses an observed posting as the query answer.

The prefix first reports two independent classes of information. Physical
fields describe the directory, while operational fields reflect the enabled
reader and currently loaded data. When an opt-in posting pool is available,
each two-key profile tries at most eight read locks, independently on
stratified indices. The sampled offset rotates across sixteen cache shards
to avoid revisiting the same shard at power-of-two strides. An unavailable
lock counts as a miss. The estimator never sets a CLOCK reference bit,
loads payloads or populates the thread memo. A per-pool bitset can reject
a posting before querying the bounded 32-entry directory under a nonblocking
lock. Only complete checked postings can be reported resident. The signal
can be stale immediately after observation. It provides no guarantee about
admission, eviction, contention, or the next query.

The adaptive score scales the cursor's logical frame visits by the sampled
fraction of uncached blocks. It discounts posting construction for complete
resident arms. If every requested arm is resident, it asks the reader for
the packed operator. The caller retains the existing fallback on refusal
before output. The calibrated score uses the same direct-lane capabilities
and ignores the two cache signals. Both policies count the eligible fraction
of provably interior rows as prospective direct accesses. Boundary frames
and actual codecs can change this prediction. The original V5 predictor
does not apply the newer adaptive and donor capabilities.

```mermaid
flowchart LR
  subgraph Initial
    I[Directory] --> A[Analytical cold prices]
    A --> S[Storage admission]
  end
  subgraph Calibrated
    D[Directory and projection capabilities] --> C[Physical prices]
    B[Nonblocking decoded block sample] --> M[Adaptive prices]
    R[Complete posting directory] --> M
    C --> M
    C --> T[Storage admission]
    M --> T
    T -->|decline before output| U[Existing operator]
  end
```

The log adds the price vector and the number of available, reusable and
resident arms. Cached and projectable block counts are estimates. Ordered
replays can expose different decisions under different cache histories.
A mismatch must be investigated before attributing a particular measured
choice to a separate diagnostic run.

Use `--grid adaptive` for the additional controls and
`python3 -B bench/vldb/representation/audit.py RECEIPT` to verify scores,
compare selections and sum diagnostic work. The packed access counters
cover successful reader folds as defined in [the reader contract](../packed_access.md).
Their decoded rows, projected lanes, mask rows and donor work are separate.
Whole-request triple pread bytes count the six triple orders, excluding
dictionary and quad reads. The feedback experiment uses the same training
graph and does not provide external validation.

## Optional directional degree information

`Stats::predicate_degree(p, reverse)` reads the existing per-predicate
summary. The forward domain is the exact number of subjects participating
in the predicate. Reverse uses the distinct object count from Misra–Gries
when no decrement occurred. Any decrement certifies at least 65 distinct
objects. After that point the reverse estimate is the rounded HyperLogLog
distinct count clipped to [65, triples], marked inexact. The triple count
is exact in both directions. The rounded-up mean degree divides by the
number of participating roots. This summary uses the existing wire
format and performs one tree lookup, optional register inspection and
constant-size arithmetic. It adds no scan or retained statistics.

The opt-in has two separate consumers. A star estimator may refine the
root domain of a binary arm. A rectangle may price the initial adjacency
reads in each direction. The executor must ask only for a matching
statistics snapshot on the active graph. It must exchange forward and
reverse domains for inverse paths. A directory-only choice builds no
degree summary. The selector accepts an optional pair of values by copy,
with no snapshot handle or allocation. The switch belongs to each caller.

```mermaid
flowchart LR
  subgraph Before
    A[Endpoint counts] --> B[Orientation]
    D[Prefix bounds and payload bytes] --> B
  end
  subgraph With_optional_degrees
    S[Existing SPO statistics] --> G[Predicate domains]
    G --> F[Star root estimate]
    G --> H[Check totals against both profiles]
    P[Prefix bounds and payload bytes] --> H
    H -->|consistent| R[Price initial adjacencies]
    H -->|missing or inconsistent| Q[Directory price]
    E[Distinct endpoint counts] --> R
    E --> Q
    R --> O[Sweep orientation]
    Q --> O
  end
```

For a single predicate, let R be the number of requested distinct
endpoints, D the estimated participating domain in the direction under
consideration and T the predicate cardinality. The heuristic prices
`ceil(T × min(R,D) / D)` initial adjacency entries, assuming full overlap
up to the smaller domain and mean degree among participating roots. Each
root incurs a seek. Each estimated entry after the first per participating
root contributes the mean frames per decoded row to the expected frame
count. The score caps total frame visits at the covered prefix size. This
is a workload hypothesis. Overlap, clustered degrees and cache reuse can
invalidate it. It says nothing about later reachability rounds, certificate
reuse or competitive bounds.

Both directional triple totals must agree and lie within both directory
bounds. Otherwise the existing orientation rule applies. Forced directions
retain their previous behavior, including the memory guard. The log keeps
the original unweighted endpoint counts in `inputs` and both directional
triples, domains and exactness flags in `degree` when a pair was supplied.
The `Degree` reason identifies a decision that used the estimate. In the
absence of degrees, the directory and cardinality fallbacks remain
available. Unit tests cover transposition, asymmetric fanout, mismatched
totals, missing statistics, forced direction and budget refusal.
