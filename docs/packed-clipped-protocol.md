# Reuse across differently bounded requests

The [endpoint experiment](packed-overlap-evaluation.md) saved first reads
at fixed order but reread compressed frames on every call. The optional
`TL_PACKED_OVERLAP=coverage` applies the same word and frame bounds when
using progressive target masks. It keeps an immutable identity for a
complete target prefix while bounding the physical read for each request.
All previous options and the disabled default retain their selection.
The experiment tests a combination of two existing mechanisms. It makes
no claim that range pruning or partial caching alone is new.

```mermaid
flowchart LR
  subgraph Earlier
    Q[Prefix ranks] --> W[Clipped windows without persistence]
    Q --> P[Persistent masks at original reader bounds]
  end
  subgraph Combined
    A[Canonical prefix ranks] --> I[Cache key and full mask origin]
    A --> D[Common closed tail extent]
    D --> R[Clipped owner ranks and reader charge]
    I --> B[Coverage bit per original rank]
    B --> C{Requested owner covered}
    R --> C
    C -->|Yes| J[Restrict candidates]
    C -->|No| V[Validate complete prefix fragment]
    V --> H[Publish masks then rank bit]
    H --> J
  end
```

## Why sharing a fragment is valid

Fix one immutable permutation instance and a two-term prefix. Let its
original half-open row interval be $F=[a,b)$. A physical rank $r$ owns
$R_r=[256r,256(r+1))$. Its logical fragment is exactly $F \cap R_r$.
For each request the common extent selects a row interval $S$ contained
in $F$. The new check requires each endpoint of $S$ to be either the
corresponding original endpoint or a multiple of 256. It also requires
every requested window to be an ordered, disjoint, nonempty subrange
of the ranks intersecting $S$. A request can have zero windows.

For every rank in such a window,

$$
S\cap R_r=F\cap R_r .
$$

Indeed, if a row of this rank was removed at the left edge, the new
start is an interior point of $F$, hence a rank boundary. Such a cut
removes the entire preceding rank and leaves the next rank intact.
The same argument applies at the right edge. Removing part of a rank
while keeping it is impossible. This remains true when a boundary frame
contains rows of several prefixes or the final physical frame is short.

The progressive entry uses $F$ for the payload origin, ownership bitmap,
end-rank history and storage charge. The frame reader uses $S$ for the
active byte allowance and validates the requested ranks before the first
access. A successful fill therefore contributes the **entire** prefix
fragment, including bits outside the request that initiated it. On a
cache hit a different original interval is rejected. The ephemeral
request never changes the meaning of an existing entry.

A candidate ID $x$ in a sorted, unique prefix can occur only in the
first physical rank whose fence reaches the full triple. Extrema of the
candidate word enclose this rank by monotonicity. Intersecting the source
with the common closed extent cannot discard a possible result. Every
candidate's possible owner is therefore included in the requested
windows, even when consecutive ranks contribute different fragments of
one 64-ID word. No owner beyond the last possible rank can contain $x$.

Each frame stages all word fragments privately. Validation must finish
before any mask update. Atomic ORs commute because the immutable prefix
fixes every positive bit. The writer releases the rank flag after those
updates. A reader either acquires this release or validates the owner
itself before consulting its bits. Concurrent writes to neighboring
fragments can only set other truthful bits. An error can leave previously
completed ranks resident. An incomplete rank never proves absence. The
cache stores target facts and does not store a query's answers. A clear
retires the generation. A still-pinned allocation retains its charge
until its final reader drops it.

Two counterexamples motivate the separation. Marking a rank after masking
away IDs outside the first request would report false negatives on a
broader request. Keying the ownership bitmap relative to a clipped start
could treat a later, disjoint physical rank as already covered. The
regression tests request two bits outside the initiating range in the
same frame, then cross ranks in both directions on V5, V6 and shared
POS. They also exercise cancellation, deliberately invalid intervals
and incomplete owners. The [ordinary endpoint proof](packed-overlap-protocol.md)
covers missing discovery values and unsigned endpoint arithmetic.

## Capacity and costs

On the measured 64-bit build a retained dense prefix costs
$176 + 8(w+\lceil f/64\rceil)$ bytes for $w$ words across its **full**
ID extent and $f$ intersecting physical ranks. Existing eligibility,
half-pool and free-balance checks apply. Scratch is reserved first,
with source and target allowances clipped by $S$ on eligible layouts.
The filter's existing missing-run and staging vectors are prepaid. A
failed coverage admission uses the same requested windows without
retention. A subsequent scratch refusal takes the ordinary fallback
before emitting any ID. Retention can therefore prevent a later
admission. Empty proofs and failed posting attempts can each involve
ordinary discovery work. The study counts that cost too.

In the registered workload a full posting cannot be built because every
eligible largest list exceeds 16 times the smallest. No unrelated reader
or cache clear runs inside a sequence. Thus retained credit accumulates
until the snapshot closes. Its live peak during a call is the retained
credit after that call plus its temporary grant. This is a credit ledger,
independent of heap usage, process RSS and the ordinary decoded block
cache. A 16-shard CLOCK simulation accounts separately for that cache.

## Fixed design and predictions

Use the same 371,162-triple V5 snapshot as the endpoint study. The
`same` panel repeats each of its 24 single conjunctions. The `cross`
panel has 12 pairs of previously untested conjunctions, each executed
in both directions. Within a pair the first target is shared, the
drivers differ, and the live candidate sets after closed-range masking
differ. The shared target's possible owner sets are equal, properly
nested, crossing or disjoint before batch splitting and feedback.
For each geometry choose one pair of binary queries and two pairs of
ternary queries by smallest SHA-256 of `coverage.v1/` followed by the
lexically ordered comma-joined query names separated by `/`.
The panels contain 47 distinct conjunctions. The graph is shared.
No inference to a new dataset follows from these transfers.

Every sequence opens a fresh snapshot and issues A, B, A, B. For
`same`, B equals A. Each call resolves exact prefix counts, validates
strictly increasing output and streams the IDs into SHA-256. The scalar
alternative uses the same driver and initial target order. Feedback
can reorder later batches of a three-input call.

| Arm | Pair | Multi | Clipping | Persistent masks |
|---|---|---|---|---|
| Cursor | Scalar | Scalar | None | None |
| Words | Fence | Window | Words | None |
| Feedback | Fence | Feedback | Words | None |
| Carry | Last rank | Last rank and feedback | Words | None |
| Progressive | Progressive | Progressive | None | Immediate |
| Combined | Progressive | Progressive | Words | Immediate |
| Second | Progressive | Progressive | Words | Second demand |
| Rank | Progressive | Progressive | Words | Repeated first rank |

The physical stage uses 768 isolated workers at 11 and 64 MiB for
3,072 calls. The model freezes per-call predictions before collection,
including the disputed replacement effects from the earlier experiment.
The primary outcomes are POS read bytes, call count and paid storage
credit. A smaller first read need not improve the repeated total.

| Panel | MiB | Arm | First A bytes | Next B bytes | Return A bytes | Last B bytes |
|---|---:|---|---:|---:|---:|---:|
| Same | 64 | Cursor | 787,169 | 0 | 0 | 0 |
| Same | 64 | Combined | 718,920 | 21,618 | 21,618 | 21,618 |
| Cross | 64 | Cursor | 462,260 | 413,732 | 0 | 0 |
| Cross | 64 | Combined | 440,245 | 392,785 | 17,980 | 17,980 |
| Same | 11 | Cursor | 791,070 | 550,944 | 550,469 | 550,944 |
| Same | 11 | Combined | 768,857 | 559,555 | 559,080 | 559,555 |
| Cross | 11 | Cursor | 463,973 | 421,221 | 271,050 | 271,050 |
| Cross | 11 | Combined | 442,871 | 400,589 | 283,148 | 283,463 |

Processing runs separately in release mode with both traces disabled.
There are eight cyclically rotated blocks of eight arms, two cache
budgets, two panels and two stages. Each worker runs a full panel of
24 fresh snapshots. One stage issues only the first A and the other
issues all four calls. This yields 512 workers and 30,720 calls. The
case order rotates by block. Every arm occupies each position once in
each cell. Each child has a 20-second process limit and runs serially.
Each failure retains its assigned cell. No failed cell is retried.

A monotone per-call wall timer starts before prefix counts and ends
after the ordered digest is finalized. It excludes snapshot opening,
term lookup and output formatting. Python measures user plus system
CPU across the child, including startup, 24 opens, term resolution,
output and shutdown. First and four-call stages use separate children.
Only the combined CPU of each whole stage is identified. Percentiles
use nearest ranks. The OS page cache and load on the shared Darwin
host are uncontrolled. This is exploratory processing evidence only.
No threshold will be changed in response to the crossed cases.

```sh
p=bench/vldb/packed_study
python3 -B "$p/clip_plan.py" | shasum -a 256
python3 -B -m unittest discover -s "$p" -p test_clip_plan.py
```

The registration SHA-256 is
`5af7ef6f50b8ac60ba28ee760cd1205e963df5a1a7f708edbc3af20417ecc6bf`.
The physical forecast SHA-256 is
`870c570e9254feb087b3e2c3cc559b423609592c3ed41d8cce61f8ae632f0d4b`.
