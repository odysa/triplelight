# Compressed intersections of RDF index tails

This experimental operator applies to a list of two-key lookups producing the same variable. For example, two POS prefixes can constrain the subject of a star, while a fixed subject and predicate in SPO constrain its object. All experiments require explicit opt-in. The operator writes no files, changes no stored bytes and contributes no ingestion speedup on its own.

## Execution structure

The original path materializes complete triples during block decoding, even if the query needs a single column.

```mermaid
flowchart LR
    B[Star or count] --> A[Scan first prefix]
    A --> C[Probe remaining prefixes]
    C --> D[Decoded triple cache]
    D --> E[Count or emit]
```

The optional path operates on immutable, verified prefixes. Admission precedes output. A backend can decline the entire request and preserve the original plan. Any I/O failure aborts the operation.

```mermaid
flowchart LR
    B[Star or count] --> S[Snapshot intersection]
    S -->|unavailable| F[Original scan and probes]
    S -->|admit| P[Prefix projection]
    P -->|resident| J[Intersection]
    P -->|miss| R[Verified frame reader]
    R -->|plain FOR| L[Packed offsets or words]
    R -->|shared OSP or gap| V[Checked single column]
    R -->|other layout| T[Normal checked decoding]
    V --> L
    T --> L
    L --> J
    J -->|count| C[Cardinality]
    J -->|emit| E[Ascending IDs]
```

Each participating ordered tail must contain unique IDs. A complete RDF triple occurs at most once in an index, so a fixed prefix has this property. Overlay prefixes with visible changes use the existing overlay algorithm. The joining layer remains responsible for multiplicity from other patterns, hidden variables and projection. A membership test over one ID per prefix cannot replace an arbitrary bag join.

## Why the intersection is exact

The reader first locates the exact interval of the prefix. A direct frame must cover all 256 positions and have a verified checksum. A plain frame must have the two constant widths zero, a final width between 8 and 32, an offset of zero at its first value, valid constants and a payload of the advertised length. The final ID must equal the upper fence and the first must follow the preceding fence. The reader validates strict order and rejects integer overflow. Width eight permits one ordered sequence of 256 distinct unsigned offsets. Its byte-for-byte check permits a whole frame to emit four or five aligned masks. Wider widths still require inspecting individual packed offsets.

The dense representation sets bit `x % 64` in word `x / 64` for every verified ID `x`. The same ID always chooses the same bit across prefixes. Wordwise AND followed by population count or bit enumeration therefore gives the exact intersection. A jump directory indexes groups of 64 words for seeks over long gaps.

The sparse representation retains the packed frame-of-reference payload where possible and repacks boundary fragments and fallback frames. Every lane records relative low and high values, byte offset, width and cardinality. For an interior frame with preceding upper fence `p` and current upper fence `h`, the minimum is at least `p + 1`. Its largest offset is at most `h - p - 1`. Thus `32 * bit_length(h - p - 1)` bytes suffice for its 256 offsets. This bound requires both fences to belong to the same prefix, which holds for interior frames. Boundary frames reserve at most four bytes per retained ID, and the final unaligned load has eight bytes of padding. The complete prefix span must fit in 32 unsigned bits. A lane takes 16 bytes on the tested 64-bit build. The lower-bound search first skips lanes by their last ID and then seeks within the packed lane. Monotone leapfrog advances past values proven absent. A key is accepted only if it belongs to every sparse and every dense list.

A projection starts with a fixed prefix, permutation and immutable file identity. It cannot be reused across generations of a writable store. No query answers enter the cache. Shared POS frames can read subject IDs from a referenced OSP block only when the reference covers an unfiltered contiguous span and its source columns certify the expected object and predicate. Both descriptors and source blocks are verified. A gap-coded frame can bypass full triple materialization when the first two columns are constant. Those paths decode one column. Every other encoding and every clipped boundary uses the standard checked decoder.

## Memory and admission

The intersection considers two to eight lists with at least 512 rows apiece. It declines when projecting any uncached list would require scanning more than 16 times as many rows as the smallest list. Dense admission bounds the number of 64-bit words to half the number of rows. Adaptive admission tries dense and then sparse. A single posting may claim up to half a pool. Held references keep their byte charges through eviction and cache clears. A stale or absent hint simply chooses the regular probe.

Each enabled physical index reallocates whole groups from its existing decoded block budget. A group on a three-column index has 16 shards, 256 rows per block and 24 bytes per decoded row, or 98,304 bytes. The pool takes at most one sixteenth of the existing per-shard capacity in groups, capped at 341 groups or 33,521,664 bytes per index. The pool accounts for 32 resident slots and fixed overhead. On the tested 64-bit build, diagnostic charges were 384 bytes for the pool and 168 bytes per posting before payload, both including explicit headroom. A short cache can admit no pool. Streaming modes use the same reservation rules and keep no resident postings.

These values bound charged persistent storage. They exclude allocator rounding, current decoded blocks held by readers, query output, a bounded 256 KiB input window, optional OSP source window and frame workspace. Report process or cgroup peaks separately. The operator adds no global per-block directory.

For the 1,253,567,798-row plain WDBench POS order, the existing directory has 4,896,750 frames. Its payload costs 176,283,000 bytes on disk and 195,870,000 bytes as last-key tuples and block metadata on this 64-bit build. The footer-only screen found 141,365 prefixes spanning at least two end fences. At most 3,612 pass optimistic dense bounds and at most 141,364 pass optimistic sparse bounds. These are structural upper bounds. Query shape, exact cardinality, competing pins and visible overlays further restrict use.

```bash
python3 bench/vldb/packed_profile.py "$WDBENCH_BASE/pos"
```

## Controlled ablations

| Control | Interpretation |
| --- | --- |
| Unset | Standard engine. No projection pool. |
| `TL_PACKED_TAIL=decoded` | Decode all columns, then build transient word or lane representations. |
| `TL_PACKED_TAIL=stream` | Project compatible frames directly. Discard the transient projections after the intersection. |
| `TL_PACKED_TAIL=reuse` | Retain complete postings for later intersections. |
| `TL_PACKED_TAIL=full` | Also make resident postings available to ordinary cursor seeks, visits, collection, counts and filtering. |
| `TL_PACKED_LAYOUT=dense`, `sparse`, `adaptive` | Fix the representation or select by span. The default with projections enabled is dense. |
| `TL_PACKED_SOURCE=osp`, `gap`, `all` | Additionally allow direct projection of shared OSP, adaptive gap frames or both. Unset allows only direct plain FOR frames. |
| `TL_PACKED_TRACE=1` | Log aggregate charges, builds, hits and directly projected frame counts. Use a separate untimed replay. |

Compare decoded to streaming for the cost of projection, streaming to reuse for posting retention, and reuse to full for ordinary probes. Compare every arm to the standard plan, since projection, memory repartitioning and admission overhead can outweigh the savings. Compare storage versions separately with all query flags unset before combining them.

Use one checkout per revision and one dedicated benchmark host. The shell fragment assumes a clean environment and a fresh output directory. Keep the main binary on the original storage format for compatibility.

```bash
set -eu
export RAYON_NUM_THREADS=2
work=$(mktemp -d)
h=bench/vldb/packed_tail.py
cargo build --release --locked --bin triplelight --example embedded_bench --features server --target-dir "$work/candidate"
(cd "$MAIN" && cargo build --release --locked --bin triplelight --example embedded_bench --features server --target-dir "$work/main")
a="$work/main/release"
b="$work/candidate/release"
python3 "$h" prepare "$work/fixture" --items 131072
"$a/triplelight" build-disk "$work/fixture/input.nt" "$work/plain" --build-external
python3 "$h" bench "$work/fixture" "$work/plain" "$work/core.json" --release "$b" --baseline "$a" \
  --modes http owned ids --layouts dense sparse adaptive --runs 7 --passes 2 --diagnostics
TL_SHARED_POS=share TL_ADAPTIVE=all "$b/triplelight" build-disk "$work/fixture/input.nt" "$work/shared" --build-external
python3 bench/vldb/verify_frames.py "$work/plain" "$work/shared" > "$work/verified.json"
for source in plain osp gap all
do
  TL_PACKED_SOURCE="$source" python3 "$h" bench "$work/fixture" "$work/shared" "$work/source-$source.json" \
    --release "$b" --modes http owned ids --layouts adaptive --runs 7 --passes 2 --diagnostics
done
```

The graph has 700,997 distinct triples and 19 arithmetic-oracle queries, including disjoint lists, reverse direction, irregular holes, repeated restrictions, hidden leaves, duplicate answers, DISTINCT, mixed densities and skew. HTTP drains the full wire response. Embedded owned mode visits every materialized row, while embedded ID mode visits every encoded row. Both export typed answers for independent checks outside their timing windows. The synthetic harness uses 6144 MiB configured cache, optimizer statistics and no explicit engine deadline, row cap, byte cap or query budget. A client HTTP request has a 180 second timeout. Embedded subprocesses have 1800 seconds per suite.

Two warmup samples precede each timed group. Alternating the arm order reduces drift. With `--isolated`, the first recorded warmup of each query comes from a fresh engine process. File-system pages remain uncontrolled. This does not measure a cold operating-system page cache. The additional HTTP diagnostic replay covers dispatch on its own worker. Embedded timing and HTTP diagnostics must remain separate.

The approach combines established frame-of-reference coding, bitmap operations and ordered intersection. Its empirical question is whether verified, query-selected representations justify conversion and retained space. A single first-use query can lose to an existing cursor. The flag stays off by default.
