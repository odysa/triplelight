# Checked endpoint factors on adaptive and shared indexes

The optional snapshot call `intersect_tails(lists, check, emit)` accepts
one through eight pairs of an RDF permutation and two fixed term IDs.
For example POS with `[predicate, object]` selects subjects. SPO with
`[subject, predicate]` selects objects. A missing materialized order
uses the stored twin with its first two IDs exchanged. The common tail
is a **set** of ascending IDs. A SPARQL operator remains responsible for
multiplicity, filters, graph scope and hidden witnesses. A weighted
factor can visit each surviving ID and separately retain its weight.

```mermaid
flowchart LR
  subgraph Before
    I[Two to eight lists] --> V[V5 masks or checked triple rows]
    V --> C[Intersection]
  end
  subgraph Extended
    U[One to eight lists] --> P[Exact physical prefix bounds]
    P --> F{Logical frame}
    F --> A[Unshared V5 offsets]
    F --> B[Local V6 or shared POS payload]
    F --> D[POS reference and one or two OSP donors]
    D --> E[Check both donor CRCs]
    B & E --> L[Validate one ordered lane]
    L -->|Mixed prefix| O[Ordinary checked rows]
    F -->|Boundary or unsupported| O
    A & L & O --> W[Aligned masks or sparse postings]
    W --> X[Count or visit sorted IDs]
  end
```

## Contract and integrity

A disabled backend, unsupported arity, overlay edit or failed admission
returns `None` before output. Ordinary execution remains available. A
storage error or cancellation invalidates **all** prior output. A
successful count equals the number of callbacks when emission is
requested. A nonresident singleton streams without building a posting.
It takes the filter pool's 1 MiB transient reservation, including reader
scratch. A resident singleton pins the complete posting. An isolated
nonresident scan can decline even on a nonempty pool if other live
charges leave less than 1 MiB available.

`TL_PACKED_TAIL=full TL_PACKED_LAYOUT=adaptive` enables the experimental
backend. Add `TL_PACKED_SOURCE=local` for local payloads on adaptive or
shared indexes, `shared` for OSP references only, or `all` for both.
Unset leaves those frames on the ordinary checked row reader. Normal
unshared V5 already has its own path. Prefix boundaries still use the
ordinary reader. The lower-level path cursor chooses its own policy.

A valid local fast case has two constant nonzero leading columns.
A donor fast case has constant first and third columns equal to the
object and predicate requested in POS order. Strictly ordered subjects
then occupy the middle column. The lane decoder shares the ordinary
overflow, restart, tag rotation, padding and length checks. Dictionary
coding uses fewer distinct symbols than rows and cannot represent a
strictly ascending lane. Mixed or unrecognized cases fall back. Every
accepted lane is strictly increasing and nonzero. The reader verifies
the descriptor checksum and both donor checksums before either callback.
Every selected subrange is copied in logical order. The cross-donor
boundary, previous index fence and final index fence are checked. A
checksum or ordering error fails the call. A projected lane uses up to
256 IDs, with one additional 256-ID donor buffer and at most two
6,171-byte raw donor frames on the shared path.

## Work measurements

Enable `TL_PACKED_TRACE=1` **only on diagnostic calls**. A successful
projection emits one `packed_access` line on standard error.
[The parser](wdbench/packed_dispatch.py) reports sums under `access.*`.
Missing zero-valued fields have count zero.

| Counter | Meaning |
| --- | --- |
| `frames`, `payload_bytes` | Requested logical frames and their on-disk lengths. A reference contributes 22 bytes. |
| `frame_rows`, `matched_rows` | Whole logical frames and the subset within the prefix bounds. |
| `mask_rows` | Logical rows consumed by a direct compressed mask kernel. |
| `lane_rows` | Logical rows delivered as one checked column. |
| `decoded_rows` | Logical rows materialized as full triples. |
| `gap_frames`, `shared_frames` | Successful local gap and OSP lane projections. |
| `references`, `donor_retries` | OSP references and repeat donor reads caused by declining mixed projections. |
| `donor_bytes`, `donor_rows` | Entire donor payloads and rows fetched, including repeats. |
| `donor_decoded_rows` | OSP triples materialized by the ordinary reader, additional to logical POS rows. |

`mask_rows + lane_rows + decoded_rows = frame_rows`. These are delivery
counts. A declined projection can inspect part of a lane before falling
back. The counters exclude prefix discovery, cache-only hits, caller
seeks and aborted folds. Additional bytes between selected V5 windows
are accounted separately by `packed_fetch`. Process reads, page-cache
misses and physical I/O need separate measurements. A single OSP read can
fetch two full donor frames. Mixed donors can also cause a reread.
Report these costs alongside compressed bytes on disk.

```sh
TL_PACKED_SOURCE=all TL_PACKED_TRACE=1 \
  cargo test --locked -p triplelight-storage --lib disk_index:: -- --nocapture
python3 -B -m unittest discover -s bench/vldb/wdbench -p 'test_packed*.py'
```

## Workspace for a complete posting

This accounting change follows the original layout and gap trials.
Earlier full-posting builds charged the retained posting. Their coalesced
read buffer, projected lane and donor scratch were additional transient
work. The new reader reserves the transient part and the posting together
from the same index pool. The ordinary query path remains the default.
This change applies only when a packed posting is requested.

```mermaid
flowchart LR
  subgraph Before
    A[Plan full posting] --> B[Charge retained payload]
    B --> C[Build with additional scratch]
    C --> D[Publish checked posting]
  end
  subgraph Accounted
    E[Plan full posting] --> F[Bound coalesced reads and frame scratch]
    F --> G{Retained and transient bytes fit together}
    G -->|No| H[Decline before output]
    G -->|Yes| I[Build under one charge]
    I -->|Success| J[Release transient bytes and publish]
    I -->|Error or cancellation| K[Drop entire charge]
  end
```

Let L be the allocation limit of the index pool after its directory
charge. Let B be the retained posting size, including its header.
Retain the rule B ≤ L/2. Use a read cap C equal to L/8 rounded down
and clamped to the interval [6,171, 262,144]. For at most 64 blocks
also cap C by the sum of their on-disk lengths. A shared POS directory
can permute physical frame locations. The sum is safe even then.
The read loop checks each constituent length and starts a new read
at any discontinuity or whenever the next block would exceed C.

| Requested buffer payload | Upper bound |
| --- | ---: |
| Coalesced local read | C |
| One frame of decoded triples | 6 KiB |
| Ordered lane | 2 KiB |
| One sparse repack frame | 2 KiB |
| Codec tables for a single frame | 2 KiB |
| OSP only, two raw donors, one decoded donor and one subject lane | 22 KiB |

The OSP allowance rounds up 2 × 6,171 + 6,144 + 2,048 bytes.
The extra charge therefore fits in 290 KiB. The bound covers the
requested payload of these buffers. Stack frames, allocator metadata,
ordinary cache misses during prefix discovery, shared static lookup
tables, result storage and caller state remain separate. A pool limit
alone cannot bound process RSS.

All admissions subtract from the pool under one mutex. A full build
reserves B plus its buffer charge in one operation. It cannot evict a
peer for a request that exceeds the entire pool. A completed build
returns the buffer part immediately after the reader exits. Subsequent
publication, cache clear or racing reuse releases B only with the last
reference. Earlier exits drop the whole reservation. Thus the sum of
live charges stays within L even across cancellation. Joins pin earlier
inputs as they build later ones. A subsequent refusal returns no output.
Pinned or already published complete postings remain valid.

The dense-target route needs a [second source reservation](../../docs/packed-target-source.md)
after this build or a resident hit. See the independent historical
recount for the earlier uncharged reader.

The narrow read cap can increase the number of positional reads on
small pools, and charging scratch can increase fallback. The diagnostic
line `packed_workspace` records admitted and declined requests with
retained and scratch bytes. Sums count requested work over time.
They cannot reconstruct concurrent usage. On a tiny two-input pool
the boundary test makes the first build fit exactly, observes a
second-input refusal with zero emissions, then admits both after adding
one posting's retained bytes. It also exercises one byte below first
admission, unwinding, pinned clear, and sparse and dense sinks. A
second test forces read caps of 6,171, 32,768 and 262,144 bytes for
the same 67-frame prefix in uncompressed, V5 and V6 storage.

```sh
cargo test --locked -p triplelight-storage --lib posting_
TL_PACKED_SOURCE=all TL_PACKED_GAPS=words TL_PACKED_TRACE=1 \
  cargo test --locked -p triplelight-storage --lib packed -- --nocapture
```

## Short endpoint lists

The optional `TL_PACKED_MIN_ROWS` lowers the per-list threshold for
complete posting construction. Set it to a decimal integer between
32 and 512 inclusive. An absent or invalid value keeps the original
threshold of 512. Read this setting when opening each packed pool.
Only explicit packed access reaches this threshold on small inputs
when the optimizer would otherwise choose cursors. The separate
singleton stream, skew filter, progressive coverage and automatic
cost policy keep their existing guards.

```mermaid
flowchart LR
  subgraph Before
    A[Complete posting candidate] --> B{At least 512 rows}
    B -->|No| C[Cursor]
    B -->|Yes| D[Dense or multi-frame sparse]
  end
  subgraph Lower_threshold
    E[Exact nonempty range] --> F{At least the chosen floor}
    F -->|No| G[Cursor before output]
    F -->|Yes| H[Dense or sparse with single-frame slices]
    H --> I{Span, skew and memory checks}
    I -->|No| G
    I -->|Yes| J[Checked build, intersection, count or sorted output]
  end
```

A single sparse frame can now cover a complete prefix. Its selected
rows may be a proper subrange. Let n be the exact number of selected
rows. The ordinary 32-bit relative-span check still applies, so the
sparse body needs at most 4n bytes plus the existing eight-byte read
padding. Charge one lane header. There are no interior lanes. Reading
the boundary uses the existing checksum, order and prefix checks.
A full aligned frame also fits this bound. This case was unreachable
when n had to exceed the 256-row frame size.

Enable `TL_PACKED_TRACE=1` in a separate diagnostic process. A
`packed_intersection inputs=3 rows=161` record certifies completion of
a three-input posting fold with 161 common IDs. Building three postings
is insufficient evidence for that conclusion. In a weighted COUNT the
161 IDs still require witness weights and reachability checks. A short
boundary slice may require full triple decoding even when the fold
completes. Repeated admission on small lists also risks cache pollution
and extra per-query work. Measure both first-use and retained costs.

```sh
TL_PACKED_TAIL=full TL_PACKED_LAYOUT=adaptive TL_PACKED_MIN_ROWS=32 \
  TL_PACKED_SOURCE=all TL_PACKED_GAPS=words TL_PACKED_TRACE=1 \
  cargo test --locked -p triplelight-storage --lib short_ -- --nocapture
```
