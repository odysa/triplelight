# Reconstructing checked subject intervals

`TL_PACKED_CERTIFICATE=ends` is an opt-in execution policy. Its target
is a complete shared POS rank, one 256-row logical block of subjects
for a fixed predicate and object. After a successful read the reader
can sometimes represent all 256 subjects by one validity bit plus
existing directory fences. The bit is volatile. The store and
ingestion procedure are unchanged.

The [prior-art review](packed-access-proof.md#prior-art-and-scope)
covers the POS/OSP precedent and the existing idea of implicit full
chunks. The question here is when a cross-permutation reader can
reconstruct an ordered answer from previously checked data and bound
the remaining physical reads.

## Before and after

The [earlier reader](packed-boundaries.md) could reuse clipped endpoints.
Complete borrowed ranks still needed a descriptor and checked OSP inputs
whenever the consumer did not already hold a resident posting.

```mermaid
flowchart LR
    P[POS prefix] --> W[Selected intervals]
    W --> E[Use any clipped endpoint hits]
    E --> R[Read remaining POS records]
    R --> V[Validate ordinary rows or donor lanes]
    V --> M[Ordered masks and IDs]
```

The new reader admits a bitmap from the existing packed pool. Only
checked whole ranks at the ends of each selected interval can replace
physical reads. A covered interior rank stays in the residual read to
avoid splitting a request.

```mermaid
flowchart LR
    P[POS prefix] --> E[Use any clipped endpoint hits]
    E --> T[Trim consecutive checked ranks at each end]
    B[Epoch bitmap] --> T
    T -->|Covered ranks| F[Directory fence to four or five masks]
    T -->|Residual interval| R[Read POS and validate OSP]
    R --> V[Verify order and deliver to consumer]
    V -->|Tight fences and successful delivery| B
    F --> O[Ordered intersection, stream or count]
    V --> O
```

The integrated reader keeps the proof state behind the same boundary
as physical validation. Only the reader can publish or trim a rank.
The packed pool can account for, allocate and pin the opaque marks,
then discard them on an epoch change. The earlier measured builds
exposed the proof operations to the whole disk index. The narrower
interface changes no charge, check or stored byte.

## Validity and memory

Let consecutive directory entries end with $(p,o,a)$ and $(p,o,b)$.
A complete reference for this key supplies 256 strictly increasing
subjects greater than $a$ and ending at $b$. If $b-a=256$, the subjects
are exactly $a+1,\ldots,b$. The directory alone cannot establish this
fact. Publication requires the existing descriptor and donor checksum,
order, prefix and endpoint validation, followed by a successful consumer
callback. The ordinary decoder can establish the same proof after a
projected lane declines. A partial delivery and rank zero never qualify.

A later fold checks the same immutable index identity, complete selected
range, key and published bit. The output starts at $b-255$ and ends at
$b$. The dense path emits four or five 64-bit masks, including the
maximum representable subject without a successor. The sparse posting
sink repacks the same sequence. Each selected window is trimmed
separately. Cancellation is polled during long bitmap walks and on the
usual delivery schedule.

For $N$ POS ranks the bitmap uses $8\lceil N/64\rceil$ bytes. In the
64-bit build the charged allocation adds 112 bytes for ownership and
overhead. A pointer in the packed pool header is also accounted against
its pre-existing cache share. Allocation must fit the smaller of 1 MiB
and one eighth of the available pool limit and cannot evict postings.
A miss, missing pool or failed reservation follows ordinary access.
The advisory bitmap can be evicted when idle. Release/acquire
publication is monotone while pinned. Clearing the cache detaches the
allocation, keeps it charged while pinned and rejects installations
from an older generation. As for any cached decode, concurrent changes
to supposedly immutable files are outside the contract. A clear and
subsequent read recheck the bytes.

## Trimming bound

Use the conditions of the [two-donor theorem](packed-access-proof.md#ordered-two-donor-partition-theorem).
Fix a single physical POS chain and its original incoming proof.
A trim removes a prefix, a suffix or both. If its first rank is
removed, the new first descriptor has no incoming lane.

**Claim.** On this chain the remaining grouped OSP calls and bytes,
including normal fallback, cannot increase. Any whole POS records
removed also save their own 22 bytes.

**Proof.** Restrict an optimal raw partition to the surviving interval.
Dropping a suffix only shortens groups. If the first surviving
descriptor $q$ begins inside an original group, its first donor was
already required by the preceding descriptor in that group. The
restricted group therefore fits. At an original cut the same reasoning
works when there was no incoming lane. The only remaining case is a
cut before $q>1$ where the original group used a lane from $q-1$.

In that case put $q$ in a singleton group. At least one earlier group
disappeared, so this costs at most the original number of calls. The
first donor of $q$ was the second donor of $q-1$, charged to the
discarded prefix. If any further descriptor survives, $q$ is interior
in the original chain. Both donors are then uniform by the two-donor
theorem. Its successful projection donates a lane to $q+1$, so the
second donor of $q$ need only be fetched once. All other cuts are
unchanged. The resulting partition costs no more bytes and every
remaining fallback has the same cost. The two-donor theorem makes
greedy at least as good on both objectives.

The bound assumes the same physical chain boundaries. It excludes
changed coalescing across POS buffers, other chains' incoming proofs,
cache pressure, cancellation, query planning, memory traffic and time.
Skipping an interior rank can break even the call bound. With three
references to four 100-byte donors, one group reads all 400 bytes.
Removing only the middle reference leaves two separate requests totaling
the same 400 bytes. The [independent checker](../bench/vldb/packed_study/rank_theorem.py)
enumerates 159,516 intervals over 8,676 scaled canonical instances,
including empty intervals, both incoming states, and binding byte and
rank budgets. All agree. It also reproduces the interior counterexample.

## Shared-host evidence

The [compressed archive](../bench/results/packed-ranks-darwin/manifest.json)
contains the private SP² fixture's file identities and pseudonymized
counters, two early failed code-structure gates and the passing checks.
All execution variants use one release per interface. Darwin was shared
and OS pages were uncontrolled. First and repeat refer to application
state within a fresh worker. No timing, RSS or cold-disk inference is
made from these runs.

A is independent V6 adaptive. AS adds shared POS at a 64-byte call
charge. The 1,000,206-triple stores have 17,788,846 and 17,716,215 bytes,
respectively, including the common dictionary. Exact ordered results
come from independent ordinary SPO decoding. The checker also verifies
A and AS POS against each other and computes expected rank eligibility
by comparing every integer in a complete frame.

### All 3,808 prefixes touching a shared reference

Count and ordered streaming used the same physical work. The 167,552
native probes include fresh cursor controls and two passes through
the complete population. Every probe passed. Entries below give
positional calls and requested bytes including prefix discovery.

| Reader | First calls | First bytes | Repeat calls | Repeat bytes |
|---|---:|---:|---:|---:|
| A cursor | 1,277 | 111,625 | 0 | 0 |
| AS cursor | 2,509 | 237,669 | 0 | 0 |
| A stream, clipped endpoints | 419 | 111,625 | 25 | 61,025 |
| AS grouped stream | 8,799 | 1,166,580 | 8,034 | 1,067,462 |
| AS grouped stream plus bits | 8,799 | 1,166,580 | 8,034 | 1,067,462 |
| AS grouped stream, clipped endpoints | 865 | 183,500 | 100 | 84,382 |
| AS grouped stream, clipped endpoints plus bits | 865 | 183,500 | 39 | 22,878 |

The charged bitmap used 608 bytes for 3,908 logical ranks. It marked
733 complete references. With clipped endpoint reuse it could skip 732.
Without that reuse the clips blocked every mark on the full-prefix
replay. A retained decoded cursor needed zero repeated reads.

Across 24 independent physical chains with no incoming lane, the
partition oracle predicts 69 primary OSP requests for 60,762 bytes and
six retries for 1,172 bytes. On repeat, 17 chains remain, with 19
primary requests for 16,192 bytes and one retry for 342 bytes. The
remaining 19 POS reads cost 6,344 bytes. Both count and streaming
measurements match these predictions. The fixture concentrates 723
eligible ranks in three chains, limiting generalization.

### Paired count queries

All 276 unordered pairs with repetition over 23 directly projectable
keys were retained, including 202 zero answers. There were 48,576
ordinary HTTP and embedded Rust ID requests over mirrored fresh
workers and repeat passes. All matched the typed count oracle. Separate
serial HTTP diagnostics produced 6,072 per-request traces across all
index and dictionary slots. All 6,072 matched comparisons reconciled.
The table covers one serial diagnostic pass per arm.

| Reader | Calls | Requested bytes |
|---|---:|---:|
| A cursor | 913 | 75,745 |
| AS cursor | 1,783 | 154,135 |
| A retained, clipped endpoints | 706 | 125,096 |
| AS grouped stream, clipped endpoints | 2,543 | 930,590 |
| AS grouped stream, clipped endpoints plus bits | 1,830 | 656,870 |
| AS grouped retained, clipped endpoints | 1,420 | 205,466 |
| AS grouped retained, clipped endpoints plus bits | 1,063 | 176,242 |

The retained grouped comparison improved 12 queries and tied on 264
for both measures. The streaming comparison improved 84 and tied on
192. Selection of partial windows also exposed some reusable ranks
without clipped endpoints. Relative to the AS cursor, the retained
combined arm used more bytes on 56 queries and more calls on 33.
Aggregate bytes remained 22,107 higher. A's retained arm also used
fewer calls and bytes. These observations argue for leaving the policy
disabled by default.

## Reproduction

Use Python 3.10 or newer. The optional details directory must be fresh.
The offline replay needs neither the input graph nor network access.

```sh
study=bench/vldb/packed_study
python3 -B "$study/rank_archive.py" check bench/results/packed-ranks-darwin \
  --details "$details"
python3 -B -m unittest discover -s "$study"
cargo test --locked -p triplelight-storage --lib -- certified::tests certificates::tests --nocapture
```

For a fresh measurement, use the reader and ingestion revisions in the
manifest with [the build instructions](packed-donor-runs.md#reproduction).
The protocol revision freezes the drivers and the audit revision
identifies the standalone interval checker. The graph, generated
queries, term IDs and terms stay private.

```sh
python3 -B "$study/donor_prefixes.py" --certificates "$candidate" "$A" "$AS" "$prefixes"
python3 -B "$study/check_prefixes.py" "$prefixes" > "$prefix_report"
python3 -B "$study/rank_theorem.py" "$AS" "$prefix_report" "$chains"
python3 -B "$study/donor_pairs.py" --certificates "$candidate" "$A" "$AS" "$pairs"
python3 -B "$study/check_pairs.py" "$pairs"
```

`rank_archive.py package` takes reviewed build, chain, prefix, pair,
failure and passing-check receipts plus a fresh archive directory.
It checks the common boot, substitutes a random UUID and replays all
evidence before acceptance.
