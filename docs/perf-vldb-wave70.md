# Wave 70 · Bounded HDT adjacency reads

The HDT adapter now reads the boundary bitmaps, predicate IDs and
object IDs in four bounded buffers. In a local macOS
diagnostic with **16,777,216 triples**, median peak RSS fell from
**71.81 to 4.27 MiB** for a stream with one object per group. A second
stream with eight objects per group used 18.60 → 4.26 MiB.

A separate **1,572,864-triple** import includes dictionary translation,
permutation construction and publication. Its median peak RSS fell 6.6%
and CPU time fell 1.0%. Wall time rose 21.7%. Other builds and tests were
running at the same time, so the timings are local diagnostics only.

This comparison concerns the [Wave 48 benchmark adapter](perf-vldb-wave48.md).
The database, storage format and query server are unchanged. The
[Wave 49 comparison](perf-vldb-wave49.md) uses the same edge reader.
These synthetic controls do not rerun either billion-row workload.

## One file handle and four independent cursors

```mermaid
flowchart TB
  subgraph Before
    A[Seekable HDT] --> B[Both complete bitmaps and all predicate IDs]
    A --> C[16,384 object IDs per chunk]
    B --> D[Check codes and SPO order]
    C --> D
  end
  subgraph After
    E[Same HDT handle] --> F[Four list offsets and CRC states]
    F --> G[One chunk per list, at most 131,072 values each]
    G --> H[Check every code, boundary, trailer and SPO transition]
  end
  D --> I[Import or compare releases]
  H --> I
```

An HDT object-group boundary bit closes a subject–predicate group.
Only then does the reader consume a subject-boundary bit. One predicate
ID serves that entire group, including groups that cross a chunk boundary.
The [reader](../bench/vldb/hdt/src/packed.rs) uses checked section
extents and seeks back to each cursor as its buffer empties.
The file must stay unchanged and seekable. Only the HDT input needs
random access. The comparison's N-Triples input can still be piped.

On a 64-bit build the four packed buffers request at most
**2,129,984 bytes**. For chunk length C = 131,072 and ID widths p and o
in bits, the bound is C × (2 + p + o) / 8 + 64 bytes. The two 1-bit
bitmaps contribute 2 and each list has 16 bytes of padding for unaligned
loads. Even two 64-bit ID streams obey the bound. A multiple of 64
values keeps chunk boundaries word-aligned. A larger chunk needs fewer
seeks at the cost of more memory. The bound excludes dictionary and
translation storage, sort buffers, allocator overhead and the comparison
graph. It describes just the four buffers.

Each section's header checksum is checked up front. The reader computes
CRC32C across refills and checks the trailer before yielding values
from that list's final chunk. This can delay an error until earlier
rows have reached private staging. The importer must never publish an
invalid snapshot. It requires valid IDs, strict SPO order, complete
subject and predicate groups, zero bitmap padding and the declared
row count. A missing group end cannot be replaced by a set padding bit.

## Local diagnostic under contention

[Raw samples](../bench/results/vldb-wave70/local.json) compare
`0ef6c225` (A) with `6c811a35` (B) on one arm64 macOS boot with
two Rayon threads. The importer uses one index worker. Each row
shows A → B medians from four fresh processes per arm
in ABBA ABBA order. Wall time includes process launch. CPU is user plus
system time. RSS is each child's peak resident size, summarized by its
median across runs.

| Control | Wall s | CPU s | Peak RSS MiB | RSS change |
|---|---:|---:|---:|---:|
| One object per group | 0.7345 → 0.5597 | 0.5801 → 0.4287 | 71.81 → 4.27 | −94.1% |
| Eight objects per group | 0.3629 → 0.3632 | 0.3421 → 0.3110 | 18.60 → 4.26 | −77.1% |
| Complete HDT import | 1.0196 → 1.2409 | 0.7327 → 0.7255 | 40.65 → 37.98 | −6.6% |

Maximum observed RSS was 75.89 → 4.27 MiB on the first control,
20.00 → 4.28 MiB on the second and 41.20 → 39.28 MiB for the complete
import. Complete-import wall ranges were A 0.951–1.072 s and B 0.836–1.611 s.
The two scans include checking each decoded code. Their times exclude
dictionary handling and index construction. The complete CLI timing
excludes generation, file hashing and the independent verifier.
Input generation and checks read and write local files. The page cache
was left warm. Four samples per arm describe these trials only.

## Reproduce and check the graph

The [runner](../bench/vldb/hdt/stream.py) and
[synthetic generator](../bench/vldb/hdt/stream.rs) are from `848874c8`.
They extract only trusted committed source trees into private directories
and build each release CLI with the repository's toolchain and lockfile.
The two scan binaries include the same test-only generator and independent
row assertions. Both ordinary CLI binaries come from unmodified sources.

- Each scan reads two boundary bitmaps, packed predicate IDs and packed
  object IDs. There are 8,192 predicates per subject. The one-object
  stream has 2,048 subjects and the eight-object stream has 256.
  The generated inputs occupy 94,371,958 and 66,846,838 bytes. Every
  subject, predicate and object code is checked at its expected position.
- The complete HDT has 131,072 subjects, 8,192 predicates, 65,536
  objects and 256 shared terms. Eight groups per subject alternate
  between two objects and one. Objects include language-tagged literals
  with non-ASCII text. Python independently enumerates all triples as
  N-Triples. A separate CLI builds that file with four orders.
- Each HDT import runs in a fresh directory. All six names, lengths
  and SHA-256 digests must match the N-Triples store before and after
  deep verification with a 128 MiB cache target. The scratch directory
  must be empty after each check. Both revisions must also reject an
  incorrect row count, a changed checksum, a truncated trailer and
  a trailing byte without a panic or a manifest.

Build the oracle in a separate checkout at Wave 46 revision `200fcce2`
with `cargo build --locked --release --features server --bin triplelight --example embedded_bench`.
Set `TL` to the absolute path of that release CLI. Return to this
checkout and run the [adapter command](../bench/vldb/hdt/README.md#reproduce-the-packed-list-controls)
with a fresh output file. No external dataset is needed.
Each report records the source and executable hashes, all process samples
and a digest of the boot identifier.
