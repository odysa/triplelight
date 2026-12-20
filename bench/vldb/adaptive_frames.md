# Experimental adaptive triple frames

`TL_ADAPTIVE` affects new triple indexes only. These controls are process
environment variables. The CLI and embedded Rust API are unchanged.
Leave the variable unset for the existing `RDFIDX05` format. Set it to
`gap`, `dict` or `all` to select the
candidate encodings during a build. A new reader follows the file header
regardless of the environment. Old readers reject the experimental versions.
Quad indexes and the term dictionary keep their original encoders.

`TL_FAST_V5=1` independently enables grouped packing and narrow field
extraction for V5 triple frames. Unset and all other values select the
original single-value accumulator. The switch is read once per index
when building or opening a store. For a same-binary ablation set it
explicitly to 0 or 1 at **both** stages. A V5 store written in either
mode opens with either reader, including a projected `RDFPOS01`.
Older formats and quads always use the original algorithms. The
experimental `RDFIDX06` and `RDFPOS02` paths always use grouped packing,
independent of this switch.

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
Measure these interactions separately.

## Reproduction

For a byte-compatible packer control, compare the parent implementation with
the grouped packing and bounded-window decoder alone. Run the following
format ablations on the same binary, keeping existing stores immutable.
The example assumes `$TL` names the release executable, `$INPUT` is an
N-Triples file and `$WORK` is an empty working directory.

```sh
TL_FAST_V5=0 TL_ADAPTIVE=off TL_SHARED_POS=off "$TL" build-disk "$INPUT" "$WORK/v5" --build-external --orders=4
TL_FAST_V5=1 TL_ADAPTIVE=off TL_SHARED_POS=off "$TL" build-disk "$INPUT" "$WORK/fast" --build-external --orders=4
for file in MANIFEST dictionary.unified spo osp pso pos
do
  cmp "$WORK/v5/$file" "$WORK/fast/$file"
done
TL_FAST_V5=1 "$TL" verify "$WORK/v5"
TL_FAST_V5=0 "$TL" verify "$WORK/fast"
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

## Isolating the unchanged V5 format

The [V5 driver](v5_replay.py) compiles one [small Rust probe](v5_replay.rs)
against each codec with `rustc --edition=2024 -O`. It uses the original
V5 source and the explicitly fast V5 path in the current source tree. The original file
is in main at `a9fcc931`. This probe is for macOS and Linux. It uses
`wait4` for the maximum resident set of each individual probe process.
Both executables use a tuple with the same representation as `TermId`.
Neither takes an adaptive writer option. The candidate decoder receives
the V5 format at runtime, matching ordinary version dispatch.

```sh
git show a9fcc93125a960fb1989b057f2ddee5eea88ae0a:crates/triplelight-storage/src/block_codec.rs > "$WORK/original.rs"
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

## Paired Linux layout trial

Use two dedicated build targets for the baseline and candidate. Each
release directory must contain its own `triplelight` and `wdbench-ids`.
The candidate executable pair is reused for both `--fast` and `--adaptive`.
Use a synthetic benchmark name matching the input file. For example,

```sh
RAYON_NUM_THREADS=4 python3 bench/vldb/layout_trials.py "$INPUT" synthetic:lubm "$TRIPLES" "$OUTPUT" \
  --main "$BASE" --fast "$CANDIDATE" --adaptive "$CANDIDATE" --work "$WORK" \
  --arms main packing_control packing gap dictionary adaptive combined --frame-windows 1024
python3 bench/vldb/layout_report.py "$OUTPUT"
```

The driver clears inherited `TL_*` and `TRIPLELIGHT_*` options. Both the
build and fresh process environments set `TL_FAST_V5=1` only for
`packing` and explicitly use 0 in all other arms. The V6 codec always
uses grouped bit operations. Thus compare `packing_control` with `packing`
to isolate the V5 change. Compare `packing` with each adaptive writer
to isolate encoding, and `adaptive` with `combined` to isolate projection.
The setup records both switches and executable hashes. The driver requires
separate main executables and identical candidate binaries for all six
arms. The report checks all file hashes on both V5 controls against main,
index headers on every build, independent ordered samples after timing,
and the typed answer comparisons. Preserve the build revisions and
compiler commands alongside the report. A binary hash alone does not
identify its source revision.
