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
