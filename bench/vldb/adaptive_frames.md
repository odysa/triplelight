# Experimental adaptive triple frames

`TL_ADAPTIVE` affects new triple indexes only. Leave it unset for the
existing `RDFIDX05` format. Set it to `gap`, `dict` or `all` to select the
candidate encodings during a build. A new reader follows the file header
regardless of the environment. Old readers reject the experimental versions.
Quad indexes and the term dictionary keep their original encoders.

## Architecture

Before the change, the index version selects one block representation.
A projected POS block may already reference an OSP interval.

```mermaid
flowchart LR
  I[Triple writer] --> V[V5 packer]
  P[POS scatter] --> V
  P --> R[22-byte OSP reference]
  V --> F[Frame CRC and directory]
  R --> F
  F --> B[V5 reader]
```

The experimental writer makes a bounded decision independently for each
column. A single format-aware decoder handles both local and referenced frames.

```mermaid
flowchart LR
  I[Triple writer] --> S[Choose per column]
  P[POS scatter] --> S
  P --> R[22-byte OSP reference]
  S --> V[V5 baseline]
  S --> G[Forward gaps and absolute restarts]
  S --> D[Packed local dictionary]
  V --> K[Shared bit packer]
  G --> K
  D --> K
  K --> F[Frame CRC and directory]
  R --> F
  F --> H[Read version from header]
  H --> B[Decode selected lanes]
  H --> O[Validate referenced OSP frames]
  O --> B
```

## Wire format and cost

`RDFIDX06` retains the 24-byte index header, up to 256 rows per frame,
36-byte directory entries with CRC-32C and a 32-byte SHA-256 digest of the
header and directory. The 27-byte frame header contains three little-endian
u64 bases and three one-byte lane descriptors. Each lane begins on a byte
boundary. Padding bits must be zero. The table uses
`P(n,w) = ceil(n × w / 8)` for the bytes of a tightly packed stream.

| Descriptor | Lane | Payload bytes |
| --- | --- | ---: |
| 0–64 | V5 initial-column deltas or offsets from minimum | `P(n,w)` |
| 128–192 | V5 offsets after four-bit tag rotation, columns 2 and 3 only | `P(n,w)` |
| 65–127 | Forward gaps of width `w = descriptor − 65` with `r` restarts | `1 + 9r + P(n,w)` |
| 193 | Dictionary of `d` symbols with offset width `w`, columns 2 and 3 only | `2 + P(d,w) + P(n,ceil(log₂ d))` |

The gap base is the first ID. The initial gap is zero. A one-byte count
precedes the strictly increasing list of restart positions. Each restart is
a one-byte row ordinal and an absolute little-endian u64 ID. The corresponding
gap is zero. Any negative difference and any difference outside the chosen
width needs a restart. Thus one ID outlier does not force wider gaps for all
256 rows. A histogram of differences prices every possible width up to 62.

The local dictionary stores a one-byte count from 2 to 128, then the V5
width byte, including its optional rotation bit. Packed symbol offsets use
the V5 base. Symbols receive contiguous first-occurrence ordinals, so hash
collisions cannot affect the wire order. The final stream stores those
ordinals. A larger alphabet falls back to a different lane encoding.

For a constant preceding key, the lane is sorted and only gap alternatives
are considered above a baseline width of one. On other lanes with at least
64 rows, the first 48 differences estimate how many absolute restarts a gap
encoding would require. Skip it if that estimate costs at least the lesser
of the baseline width and nine bits per row. Skip dictionary construction
when the sample covers at least half of 64 hash buckets. These fixed
heuristics can miss a useful encoding, especially on a nonstationary block.
They do not determine the output size. Every admitted candidate is priced
exactly, and the writer uses a new encoding only for a strict saving.

**Bound.** For the same sorted triples, the V5 lane is always available.
Each chosen payload length is at most the corresponding V5 length. Header
and directory lengths are unchanged, so the entire index is no larger than
V5. The `all` policy sees the same candidates as the independent arms and
therefore cannot produce more bytes than either one. This statement covers
storage only. Neither query latency nor ingestion time is bounded by it.

**Round trip.** For a gap lane, induction from the base or a restart recovers
each subsequent ID by checked addition. For a dictionary lane, every ordinal
selects the offset of the same original ID, with inverse rotation applied
once if necessary. Each column reconstructs its input independently. The
reader checks residual lengths, padding, overflow, ordinal bounds, restart
order, the final key, nonzero IDs and sorted uniqueness. The checksums
detect accidental corruption. A deliberately rewritten file is outside
this model.

`TL_SHARED_POS=transpose` and `TL_SHARED_POS=share` operate during external
construction. If the source OSP index uses V6, the projected POS header is
`RDFPOS02`. V5 sources use `RDFPOS01`. A 22-byte reference still names one
or two source frames with their lengths and checksums. It can require more
read bandwidth than a compact local POS lane, especially on sparse probes.
An adaptive lane also bypasses a packed-tail shortcut specialized for plain
V5 widths. Measure these interactions separately.

## Reproduction

For a byte-compatible packer control, compare the parent implementation with
the grouped packing and bounded-window decoder alone. Run the following
format ablations on the same binary, keeping existing stores immutable.
The example assumes `$TL` names the release executable, `$INPUT` is an
N-Triples file and `$WORK` is an empty working directory.

```sh
TL_ADAPTIVE=off TL_SHARED_POS=off "$TL" build-disk "$INPUT" "$WORK/v5" --build-external --orders=4
TL_ADAPTIVE=gap TL_SHARED_POS=off "$TL" build-disk "$INPUT" "$WORK/gap" --build-external --orders=4
TL_ADAPTIVE=dict TL_SHARED_POS=off "$TL" build-disk "$INPUT" "$WORK/dict" --build-external --orders=4
TL_ADAPTIVE=all TL_SHARED_POS=off "$TL" build-disk "$INPUT" "$WORK/all" --build-external --orders=4
TL_ADAPTIVE=all TL_SHARED_POS=share "$TL" build-disk "$INPUT" "$WORK/both" --build-external --orders=4
"$TL" verify "$WORK/both"
python3 bench/vldb/verify_frames.py "$WORK/v5" "$WORK/both"
```

The independent Python reader checks the exact term dictionary, the
complete directories, each compared triple, and all borrowed OSP frames
including skipped rows. Supply `--orders spo osp pos pso sop ops` for all
six orders. Use `--prefix-blocks 1024` or
`--sample-windows 1024 --window-blocks 2 --seed 44` for partial validation.
Sample windows are disjoint and stratified by logical block rank. The
result states the actual checked counts and whether coverage was full.
A sampled pass can miss corruption outside the selected windows.

The ignored Rust test separates codec cost from disk access and sorting.

```sh
TL_FRAME_DIR="$WORK/v5" cargo test --locked --release -p triplelight-storage --lib \
  adaptive_frame_ablation -- --ignored --nocapture
```

It selects one full frame per stratum in each order, up to 1,024 frames
per order. It verifies each decoded row against the source before timing.
Each of eight rounds rotates the position of the four arms. Byte counts
include 36 bytes per sampled directory entry and exclude the term dictionary,
file envelope and partial final frame. Encoding and decoding times are
in-memory totals in nanoseconds. The V5 control uses the same optimized
bit primitives as the experimental policies. Only whole-store builds and
queries can establish end-to-end gains.

## Predicate-filtered intervals

`TL_SHARED_POS=filter` retains the 22-byte contiguous references and adds
a second case during POS scatter. Consider a logical POS block of `n` rows
with a single predicate `p`. Let `a` and `b` be the OSP ranks of the first
and last rows contributing to the block. Restricted to `p`, OSP and POS
both order the pairs lexicographically by object and subject. Each row of
that predicate in the source interval therefore belongs to this block.
The two endpoints and predicate selection recover the block exactly.

The writer stores a 24-byte reference if the interval contains extra
predicates but fits in at most two source frames. Its first 22 bytes use
the contiguous reference layout for the entire source interval. Its final
little-endian u16 gives the inclusive span `b − a + 1`. The predicate is
implicit in the first selected row. The reader verifies both complete
source frame checksums, filters the span, checks the last predicate,
requires exactly `n` rows and verifies the directory's final key. The new
POS headers are `RDFPOS03` for V5 and `RDFPOS04` for V6. Earlier versions
reject the new descriptor. Mixed-predicate or wider interrupted blocks
retain their local payload.

A short descriptor can amplify reads. For a single lookup, the application
requests the descriptor and one or two entire source frames. Adjacent
references can read the same source frame again. To count qualifying
intervals independently, use the original unprojected POS and OSP indexes.
To measure actual read requests, scan the physical indexes in release mode.

```sh
python3 bench/vldb/pos_intervals.py "$WORK/v5" --samples 1024 --seed 44
TL_ADAPTIVE=all TL_SHARED_POS=filter "$TL" build-disk "$INPUT" "$WORK/filter" --build-external --orders=4
python3 bench/vldb/verify_frames.py "$WORK/v5" "$WORK/filter"
TRIPLELIGHT_TRACE_BLOCK_CACHE=1 cargo run --release --locked --example pos_projection_probe -- \
  "$WORK/v5" "$WORK/all" "$WORK/both" "$WORK/filter"
```

The probe scans the POS index twice per store in argument order with a
64 MiB decoded cache budget shared across snapshot components. It reports
requested payload bytes and reads separately for POS and OSP, with an
ordered row digest. The first pass starts with an empty decoded cache.
The second may still miss if the working set exceeds that cache. Neither
pass flushes the operating system page cache. Hashing and index opening
are excluded from scan time. This is an embedded storage probe. Measure
SPARQL latency and HTTP throughput separately.

## Pricing a POS projection

The `filter` policy minimizes POS payload bytes among complete references
and materialized frames. For a query workload, a second consideration is
the extra data requested on each decoded POS cache miss. Two more external
builder modes expose the trade-off without changing the query API.

* `TL_SHARED_POS=budget` compares the full reference with a local frame.
* `TL_SHARED_POS=balance` adds up to two choices, each borrowing part of
  a block from a single OSP frame and storing the rest locally.

Both read `TL_POS_READS_PER_K` as an unsigned 32-bit integer from 0 to
4,294,967,295. The default 1,000 assigns one uncached POS access per frame
over the chosen horizon. Zero prices storage alone. Other modes ignore the
setting. An invalid rate in these two modes fails the build. The rate is
a writer input. Reopening a store requires no matching environment setting.

### Candidates and correctness

For a homogeneous predicate spanning more than one OSP frame, scatter
counts how many rows come from the first and last contributing frames.
This needs two u16 counters and a u32 source block number per unfinished
POS frame. Of the two possible partial representations, one borrows the
prefix from the first frame and stores the suffix. The other stores the
prefix and borrows the suffix from the last frame. There may be arbitrarily
many intervening frames. A mixed-predicate block never uses a partial
reference. The existing rule for a complete contiguous reference still
applies to mixed blocks.

Before pricing, the selection considers only whether a complete
reference is representable.

```mermaid
flowchart LR
  S[Stable OSP scatter] --> D{Complete interval?}
  D -->|yes| R[Reference]
  D -->|no| L[Local POS frame]
```

With pricing, the inline fragment and referenced endpoint reconstruct a
single POS frame under the original logical directory key.

```mermaid
flowchart LR
  S[Stable OSP scatter] --> E[Endpoint counts]
  E --> P[Prefix donor and inline suffix]
  E --> T[Inline prefix and suffix donor]
  S --> W[Complete reference if eligible]
  S --> L[Local POS frame]
  P --> M[Minimum priced bytes]
  T --> M
  W --> M
  L --> M
  M --> C[POS payload CRC and logical directory]
```

The `budget` writer uses the existing filtered versions. The `balance`
writer uses `RDFPOS05` for V5 and `RDFPOS06` for adaptive sources. The
reader opens the sibling OSP for these two headers even if the chosen
payloads are entirely local. Partial frames encode the nonempty inline
fragment normally and replace its first lane width, necessarily zero for a
constant predicate, with 254 for a borrowed prefix or 255 for a borrowed
suffix. Both markers are invalid ordinary first-lane encodings. The final
17 bytes have the following little-endian layout.

| Offset in trailer | Type | Meaning |
| ---: | --- | --- |
| 0 | u64 | OSP source byte offset |
| 8 | u8 | First borrowed ordinal for a prefix or last for a suffix |
| 9 | u8 | Donor row count minus one |
| 10 | u16 | Donor payload length |
| 12 | u32 | Donor CRC-32C |
| 16 | u8 | Borrowed row count, at least one and less than the POS frame count |

The reader restores the constant lane width, decodes the inline fragment
and takes its predicate. After checking the complete donor CRC it selects
that predicate from the cut through the end of a prefix donor, or from the
start through the cut of a suffix donor. The cut itself must match the
predicate. A prefix donor must be a full source frame. For each fixed
predicate, POS and OSP impose the same order on object-subject pairs.
Thus every matching row from the cut to the interior boundary belongs to
this POS block, since its opposite endpoint is in a different physical
frame. Concatenating in the indicated order restores every row exactly
once. The decoder checks the count, nonzero IDs, strict order and final key.

### Scope of the optimum

Let `s` be the POS bytes of one candidate, including any descriptor or
trailer, `d` its requested OSP bytes per cache miss, and `r` the read rate.
The integer objective in units of one thousandth of a byte is

```text
C = 1000 s + r (s + d)
```

The writer compares exact encoded lengths. It can omit an alternative
when its minimum possible cost, using the required frame header and
trailer, cannot win. Ties favor fewer donor bytes and then the first
candidate in the order local, whole, prefix, suffix. The OSP source and
all directory sizes are fixed, so each choice affects just one summand.
Summing independent minima gives the exact optimum over this candidate
set. This argument also holds for a distinct rate per frame, though the
current experiment supplies a single rate for the entire POS index.

For local size `L`, every selected frame satisfies
`(1000 + r) s + r d ≤ (1000 + r) L`. Hence `s ≤ L`. For positive rates,
requested bytes per miss also satisfy `s + d ≤ L + (1000/r)(L − s)`.
To see monotonicity, compare the optima for `r₁ < r₂` at both prices.
Adding the two optimality inequalities cancels the storage terms and
gives `(r₂ − r₁)((s₂ + d₂) − (s₁ + d₁)) ≤ 0`. Thus requested bytes cannot
rise as the rate increases, and stored bytes cannot fall. The tests check
both properties on the actual encoded payloads.

The model prices bytes requested by the existing POS reader. It ignores
the per-read cost of seeking, CPU work for decoding, checksums and
filtering, hot predicates, page granularity, prefetch, shared page-cache
hits and any future reuse of decoded donors across requests. A uniform
rate does not predict query latency. The search excludes arbitrary
subsequences, interior donors, multiple donors for a partial reference,
joint cache placement and alternative block boundaries. These omissions
matter when a workload is skewed or scan-intensive.

### Reproduction

```sh
for policy in budget balance; do
  TL_ADAPTIVE=all TL_SHARED_POS="$policy" TL_POS_READS_PER_K=1000 \
    "$TL" build-disk "$INPUT" "$WORK/$policy" --build-external --orders=4
  "$TL" verify "$WORK/$policy"
  python3 bench/vldb/verify_frames.py "$WORK/v5" "$WORK/$policy"
done
TRIPLELIGHT_TRACE_BLOCK_CACHE=1 cargo run --release --locked --example pos_projection_probe -- \
  "$WORK/v5" "$WORK/budget" "$WORK/balance"
TL_FRAME_DIR="$WORK/v5" cargo test --locked --release -p triplelight-storage --lib \
  projected_pos_prices -- --ignored --nocapture
```

The ignored test uses the same logical frames as `pos_intervals.py` with
its default seed 44 and 1,024 strata. It locates each endpoint in the
original OSP index and re-encodes the unique contributing endpoint frames
into a small temporary OSP file for each codec. Remapping their offsets
never changes eligibility, since the original span determines whether
a complete reference is possible. It checks all decoded choices against
the actual POS rows. Its CSV rows report payload sizes, excluding the
unchanged directory. There is no timing inference from the sampled file.

## Subject bit slices

Set `TL_SHARED_POS=slice` to add a candidate to the priced `balance`
policy. It uses the same `TL_POS_READS_PER_K` and does not change any OSP
frame. POS headers `RDFPOS07` and `RDFPOS08` designate ordinary and
adaptive OSP sources. Earlier POS encodings remain readable. A new
candidate may borrow just part of a packed lane, even when the interval
contains rows for other predicates.

Previously the reader fetched and decoded every column of a contributing
OSP frame. An endpoint candidate could keep some rows local.

```mermaid
flowchart LR
  D[POS reference] --> F[Complete OSP payload]
  F --> A[Check CRC and decode O, S and P]
  A --> R[Project selected rows]
  L[Optional inline POS rows] --> R
```

For a sliced frame the directory supplies P and any constant O. A
nonconstant O lane is local. The reader requests the necessary byte
intervals of S directly and validates them before use.

```mermaid
flowchart LR
  K[POS last key] --> O[Predicate and object values]
  L[Inline object lane if needed] --> O
  D[Slice descriptors] --> B[Packed OSP subject bytes]
  B --> V[CRC, alignment and restarts]
  V --> M[Optional selection bitmap]
  O --> J[Combine in logical POS order]
  M --> J
  J --> C[Directory fences and sorted uniqueness]
```

### Scope and correctness

The extra candidate requires a single predicate and an OSP interval
contained in at most two source frames. The writer keeps the two latest
validated OSP payloads plus their decoded subject and predicate pairs.
It needs no extra source reads and stores no per-predicate lists of ranks.
For 256 triples per source frame, the extra live source data are at most
12,342 packed bytes and 8,192 bytes of subject and predicate IDs. Allocator
capacity, scratch arrays and the normal scatter data are additional.

For a source piece starting at row `a`, containing `m` rows at bit width
`w`, its byte range within the packed subject lane runs from
`floor(a w / 8)` to `ceil((a + m) w / 8)`, exclusive. The first
`a w mod 8` bits and any bits after the final field belong to neighbors.
After alignment and clearing unused bits, every remaining field has
exactly its original value. Ordinary and rotated offsets reuse their
original bases. For a gap lane, the first selected absolute subject
replaces the original base and the first gap is cleared. Interior
absolute restarts retain their values and have their positions rebased
by subtracting `a`. Induction within each resulting run recovers the
original subjects. A source dictionary lane declines this candidate.

The two pieces in physical order reconstruct the subjects of the full
interval, including any other predicates. When necessary, a bitmap keeps
exactly the positions of the target predicate. Stable filtering has the
same order as POS at fixed predicate. The local O lane therefore pairs
with the selected S values one for one. The projection reader enforces
valid bounds, restart order, selection cardinality and endpoints, and the
usual final-key and ordering checks. The old candidates remain available.
The slice wins only if it improves the same integer objective including
all its metadata and source bytes. Complete ties retain the prior choice.

### Wire representation

A sliced payload has marker 253 at offset 24, an otherwise invalid first
lane width. The first 24 bytes are the first source descriptor. Byte 25
contains the inline object lane flag or zero for a constant object.
Byte 26 is the piece count, one or two. The optional second descriptor
follows at byte 27.

| Descriptor offset | Type | Meaning |
| ---: | --- | --- |
| 0 | u64 | Absolute offset of the first requested subject byte in OSP |
| 8 | u64 | Original offset base or first absolute ID of the cropped gap lane |
| 16 | u32 | CRC-32C of the exact requested bytes, including neighboring bits |
| 20 | u8 | Covered source row count minus one |
| 21 | u8 | Source subject lane flag |
| 22 | u8 | Start row in the original source frame |
| 23 | u8 | Number of interior gap restarts |

All integers are little-endian. Restart records follow both descriptors
in piece order. Each is a one-byte position and an eight-byte absolute
ID. If the total covered row count exceeds the logical POS row count, a
bitmap follows with the first source row in the least significant bit.
Nonzero padding is invalid. The optional eight-byte object base and
unaltered packed object lane finish the payload.

The POS frame checksum binds its metadata, mask, restarts and any
inline object data. Slices checksum only the borrowed bytes of the OSP
payload. Mutating an unrelated OSP byte can leave the POS read valid.
Full-store verification still checks every OSP frame. The independent
Python verifier reads the complete original OSP frames, checks exact
offsets and CRCs, reconstructs bases and restarts, rebuilds the selection
bitmap from predicates and verifies the inline objects against OSP.
This stricter replay avoids relying on the Rust bit alignment algorithm.

```sh
TL_SHARED_POS=slice TL_POS_READS_PER_K=1000 TL_ADAPTIVE=all \
  "$TL" build-disk "$INPUT" "$WORK/slice" --build-external --orders=4
"$TL" verify "$WORK/slice"
python3 bench/vldb/verify_frames.py "$WORK/v5" "$WORK/slice"
TRIPLELIGHT_TRACE_BLOCK_CACHE=1 cargo run --release --locked --example pos_projection_probe -- \
  "$WORK/all" "$WORK/balance" "$WORK/slice"
```

The `projected_pos_prices` replay now also emits six `slice` rows per
codec and sampled POS frame. Two sliced source reads can cost more in
system calls and page faults than a single combined read of two adjacent
full frames. Masks, alignment and filtering add CPU work. The byte model
does not price these effects.

## Coalescing sliced reads

A sliced POS frame may refer to two nonempty subject byte ranges. Their
gap includes the end of the first donor and the beginning of the next.
Set `TL_POS_COALESCE_BYTES` at query time to read across gaps up to this
many bytes in a single positional read. The default zero disables the
experiment. This setting is an unsigned 16-bit integer, used only on
`RDFPOS07` and `RDFPOS08` indexes. It never changes stored bytes. The
reader accepts a combined interval only when it fits the maximum length
of two ordinary frames. A zero-width lane needs no source read.

For a pair of original ranges separated by a gap of `g` bytes, the new
read saves one syscall and requests exactly `g` additional bytes. The
two original CRCs are still checked separately. The intervening bytes
are discarded. The pricing proof above holds for disabled coalescing.
With limit `k`, a request can cost at most `k` further bytes than the
original prediction. The writer does not anticipate this query setting.

```sh
cargo build --release --locked --example pos_projection_probe
python3 bench/vldb/pos_coalescing.py target/release/examples/pos_projection_probe \
  "$WORK/slice" --label example > example.csv
```

The harness rotates the limit order and then reverses it within every
block. It reopens the same immutable index four times per process, each
time scanning with a fresh decoded cache and then immediately repeating.
It checks the full ordered digest, scans the actual slice descriptors
independently and verifies both the saved reads and additional bytes
against the counters. It leaves the OS page cache unchanged.

## Querying shared POS stores

The local [query harness](pos_queries.py) takes a file with one simple
IRI-only triple per line and matching stores under `STORES/ARM/db`.
It builds an independent mapping from fixed predicate/object pairs
to subject sets. For 12 groups it first takes the six largest sets and
then prefers six more with a nonempty intersection with another pair,
falling back to the largest unused sets. Ties use lexical order. Each
group yields a lookup, a count, an exclusion filter, an intersection
with a distinct pair and a UNION adding one deliberate duplicate.
Each projected bag is checked by type, count and SHA-256 of the sorted
values with duplicates retained. Count results must have the XSD integer
datatype. This narrow oracle does not implement general RDF parsing.

Use release builds from the same checkout. The `@128` suffix means
opening the original store with a 128-byte read coalescing limit.
Other arms set this limit to zero. The example assumes that the source
files and stores from the [slice pilot](../../docs/adaptive-frames-v1/README.md)
have already been prepared.

```sh
export CARGO_TARGET_DIR="$PWD/target" RAYON_NUM_THREADS=2
cargo build --release --locked --features server --bin triplelight
cargo build --release --locked --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids
python3 bench/vldb/pos_queries.py "$CARGO_TARGET_DIR/release" bsbm.nt "$STORES/bsbm" \
  --label bsbm --arms v5 all balance slice slice@128 > bsbm.jsonl
python3 bench/vldb/pos_queries.py "$CARGO_TARGET_DIR/release" interleaved.nt "$STORES/interleaved" \
  --label interleaved --arms v5 balanceV5 sliceV5 sliceV5@128 > interleaved.jsonl
python3 bench/vldb/pos_query_summary.py docs/adaptive-frames-v1/slice-builds.jsonl \
  bsbm.jsonl interleaved.jsonl
```

For each query the harness rotates the trial order, runs each arm once
and then repeats in reverse order. Each process serves one first request
and an immediate repetition, after a graph cardinality check. HTTP uses
local TCP with a new connection and includes getting the typed response.
The embedded Rust ID clock stops before conversion to typed JSON. Process
startup and verification are outside both clocks. The OS cache is
uncontrolled. The two passes characterize application state only.

The summary script accepts plain or gzip JSONL, checks source and POS
file hashes against the corresponding successful build receipts, and
requires complete HTTP and embedded pairs per observed variant. It
checks the typed answer digests, expected and observed counts and worker
IDs before emitting statistics. A failed request remains in the raw
stream and prevents a complete table. Each row uses nearest-rank
percentiles in nanoseconds. Its reciprocal mean is a serial service rate,
excluding the interval between requests, startup and answer checking.

## Isolating the unchanged V5 format

The [V5 driver](v5_replay.py) compiles one [small Rust probe](v5_replay.rs)
against each codec with `rustc --edition=2024 -O`. It uses the original
V5 source and the V5 path in the current source tree. The original file
is in main at `8627e703`. This probe is for macOS and Linux. It uses
`wait4` for the maximum resident set of each individual probe process.
Both executables use a tuple with the same representation as `TermId`.
Neither takes an adaptive writer option. The candidate decoder receives
the V5 format at runtime, matching ordinary version dispatch.

```sh
git show 8627e703a1f897a7360f9139994cb28000a8c15a:crates/triplelight-storage/src/block_codec.rs > "$WORK/original.rs"
python3 bench/vldb/v5_replay.py "$WORK/original.rs" "$LUBM" --label lubm > lubm-v5.csv
python3 bench/vldb/v5_replay.py "$WORK/original.rs" "$BSBM" --label bsbm > bsbm-v5.csv
python3 bench/vldb/v5_replay.py "$WORK/original.rs" "$WD" --label wd > wd-v5.csv
```

The independent Python reader checks the directory, frame CRCs, ordering
and fences. The same seed and integer rank strata as the adaptive Rust
experiment give 1,024 full frames per order. Each temporary input contains
the original frame bytes and all 256 independently decoded triples per
frame. Both probes require exact byte equality on encoding and row
equality on decoding before starting their timers. Each invocation runs
eight encode/decode rounds over one order and includes result vector
allocation in the encode clock. The decoder reuses its output allocation.
CRC, file reads, preparation and comparisons are outside these clocks.
Peak RSS includes the input sample and runtime. Allocation capacities
describe the returned vectors, excluding stack space and allocator
overhead. The sum of encoded capacities measures cumulative output
allocation across a pass. Only one encoded result is live at a time.

## Direct subject reconstruction

For `RDFPOS07` and `RDFPOS08`, commit `78912e40` leaves the writer,
on-disk data and source requests unchanged. Previously the gap path
copied restart records beside the packed bits. Every sliced subject
passed through a temporary one-column array.

```mermaid
flowchart LR
  A[POS restarts] --> B[Temporary gap stream]
  C[OSP subject bits] --> B
  B --> D[Temporary subjects]
  D --> E[Optional mask]
  E --> F[Final POS rows]
```

The revised gap decoder takes restart metadata and packed bytes
separately. The raw scratch array shrinks from 4,345 to 2,049 bytes.
An unmasked interval has exactly one subject per output row in the same
order. Those subjects are decoded directly into the final column. A
masked interval retains temporary subjects. One pass over the mask
advances the source cursor for each covered position and advances the
destination only on set bits. Exhausting the destination early or leaving
a slot unwritten is an error. Padding and endpoints are still checked.

```mermaid
flowchart LR
  A[POS restart records] --> D[Decode subject lane]
  B[Aligned OSP bits] --> D
  D -->|Contiguous| F[Final POS rows]
  D -->|Interrupted| M[Temporary subjects]
  M --> E[Consume mask and validate count]
  E --> F
```

Build the release `pos_projection_probe` example at `d75ab79d` and
`78912e40` and save the binaries as `BEFORE` and `AFTER`. The following
command runs one paired comparison.

```sh
python3 bench/vldb/pos_scan_pair.py "$BEFORE" "$AFTER" "$STORES/bsbm/slice/db" \
  --label bsbm-slice > direct-bsbm-slice.csv
```
