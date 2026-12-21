# Reusing translated runs during external construction

These construction experiments are disabled by default. They produce the
same published files as a build with the same dictionary, logical orders,
codec and sharing policy. The experiments change private scratch and the
work required to produce each order. Physical storage savings require a
separate layout or codec experiment.

```mermaid
flowchart TD
  subgraph Before
    A[Source dictionary] --> A1[Sort text assignments]
    A1 --> A2[Raw text dictionary then unified dictionary]
    A1 --> B[Full-width code table]
    B --> C[Raw translated triples]
    C --> D[Separate SPO sort or globally ordered scan]
    C --> E[Other independent order sorts]
    D --> F[Unique rows and checked index writer]
    E --> F
  end
  subgraph After
    G[Source dictionary] --> G1[Front-code bounded term runs]
    G1 --> G2[Count distinct literals and merge by ID kind]
    G2 --> G3[Checked unified dictionary]
    G2 --> H[Checked compact or wide translation]
    H --> I[Sort bounded SPO chunks during translation]
    I --> J[One private run file with checksummed pages]
    J --> K[Chain disjoint ranges and merge SPO]
    J --> L[Physical replay for other orders]
    L --> M[Permute, sort chunks and merge]
    K --> N[Same unique rows and checked writer]
    M --> N
    N --> O[Optional OSP to POS projection]
  end
```

## Independent controls

| Environment setting | Scope | Fallback |
|---|---|---|
| `TL_BUILD_CODES=compact` | Dictionary-coded inputs, including the [HDT adapter](../bench/vldb/hdt/README.md) | Full-width entries for more than 2²⁹ source codes or a recursive triple term |
| `TL_BUILD_TERMS=stitch` | Front-coded term runs and direct dictionary construction for dictionary-coded inputs | Replay into the ordinary text sorter on a recursive term or excessive merge width |
| `TL_BUILD_RUNS=plain` | Generate sorted SPO scratch with checksummed raw pages, then replay that file for other orders | Existing external builder for wide IDs and staging budgets below 1 MiB |
| `TL_BUILD_RUNS=packed` | Same as plain with adaptive raw or bit-packed pages | Raw page on cost ties or expansion |
| `TL_BUILD_TRACE=1` | Translation width, run counts, chain counts, encoded bytes and fallback decisions on stderr | Leave unset for uninstrumented timings. Use consistently and disclose instrumented runs |

Unset and unknown strategy values keep the existing paths. Graph-first
quad sorts retain full width. A requested POS transpose or projection
still receives the same OSP and PSO files. If it declines, POS uses the
selected construction strategy. Neither existing V5/V6 readers nor the
manifest need to interpret scratch bytes.

## Why the remap is safe

Every dictionary code contributes at most one canonical term unless a
triple term contributes extra components. The compact path excludes that
exception. For at most 2²⁹ codes the largest possible ordinal fits in 29
bits, including duplicate terms with different source codes. Every ID
is checked before packing. The three retained tag bits preserve order
and the inverse restores the full identifier. Zero remains reserved
for a missing assignment. Both widths share the checks for duplicate
assignments, unused codes, illegal RDF positions and unknown ordinals.

For D source codes the table and usage bitmap occupy
`w D + 8 ceil(D / 64)` data bytes, with w equal to four or eight.
For [364,803,889 source codes](../bench/results/vldb-wave48/import.json)
these are 1,504,816,044 and 2,964,031,600 bytes respectively.
These calculated allocation sizes exclude the parser, sorter, dictionary
writer, directories, allocator overhead and all other process memory.

## Writing the unified dictionary directly

The existing importer sorts text assignments, materializes a temporary
`RDFDIC01` dictionary and reads its kind ranges in a different order to
write `dictionary.unified`. The stitched importer keeps just a tape of
sorted term runs and the output dictionary. The tape has one range per
kind present in a chunk. Each page starts with an absolute term and
continues with front-coded terms. The fields are a four-byte source
code, common prefix length, suffix length and suffix. Lengths below 255
take one byte each and larger ones take five. An eight-byte header
records payload length and CRC-32C. A page closes after the first record
that reaches 128 KiB. Hence the page buffer for a stream whose longest
term is M needs at most 128 KiB + M + 14 bytes of payload.

For these three kinds, the leading bytes in canonical text order are
`"` (literal), `<` (IRI) and `_` (blank node). The ID tags order them as
IRI, blank node and literal. Let L be the number of distinct literals.
When emitting the first two kinds jointly, the zero-based position j
has global lexical ordinal L+j. For the final kind the ordinal is the
position within the literal range. Equal texts are contiguous in a
sorted merge, so duplicate source codes for one term get the same ID
and advance the ordinal once. This constructs the same mapping and the
same ID-ordered stream as the staged importer. Recursive RDF 1.2 terms
have another tag and can introduce terms without source codes. They
force a replay of all earlier ranges into the ordinary text sorter.

The writer sums per-run literal counts only when consecutive ranges of
a single chain are strictly disjoint. Otherwise it performs a distinct
literal merge before the emitting pass. The range summaries retain at
most 64 text bytes. A truncated prefix with a following zero or 255
brackets all its possible valid UTF-8 continuations. This may increase
merge width or trigger an extra count pass. It cannot certify a false
separation. Each stream reserves a page, its longest term and 512 bytes
for fixed state. A kind exceeding 512 streams or the smaller of 128 MiB
and the requested budget falls back before constructing the dictionary.
Replay can coexist temporarily with the old sort files.

The new path shares canonical text validation, block boundaries and
identity checking with the existing writer. It builds the dictionary
inside the private sort directory and installs it by a same-filesystem
hard link only after all source codes pass validation. A link failure
aborts the build without overwriting the destination or installing a
manifest. Translation memory and dictionary encoding overlap in this
path, so lower scratch bytes alone say little about peak RSS.

## Minimum merge width for indivisible runs

Fix a set of nonempty runs of complete keys. A stream may concatenate
whole runs in any order if the last key of each is at most the first
key of the next. Boundary equality is legal because the final index
writer collapses duplicate triples. Sort the runs by increasing
`(first, last)`. Append each to the stream with the smallest last key
if admissible. Otherwise open a new stream.

**Claim.** This greedy algorithm creates the fewest such streams.

**Proof.** On opening a stream for an interval [a,b], all previous
stream tails end strictly after a and start at or before a. Every two
of those tails are incompatible. If b exceeds a, the incoming interval
is incompatible with every tail as well. For b equal to a, the tie rule
ensures that no previous tail both starts at a and ends after it, so the
incoming point lies strictly inside each tail. Each of these pairwise
incompatible runs requires a separate stream. At every increase in width
this lower bound equals the width attained. The result follows. ∎

This is the classical interval partitioning argument with a boundary
convention. It applies to the chosen indivisible runs. It gives no
minimum over run splitting, asynchronous schedules or other sorting
algorithms. The cost is O(R log R) for R ranges, O(R) descriptors and
O(N log(K+1)) comparisons for a merge of N rows in K streams.

A nondecreasing leading key permits independent sorting of its
equal-key groups. Otherwise the same radix sort used by the baseline
orders the entire bounded chunk. The heap then merges stitched runs by
full byte order. All permutations replay the same multiset before their
own final deduplication. Any permutation with too many overlapping ranges
replays the complete tape through the existing bounded sorter before
creating the index. This can cost extra CPU, scratch and I/O.

One file per active order supports positional reads through buffers of
128 KiB per chain. Admission includes each cursor and caps chains at 512.
The build budget remains advisory. Run descriptors, the output writer,
active workers, transient buffers and previously built indexes must be
included when measuring peak usage. Simultaneous order builds may exceed
one final store in scratch even if each individual order is compact.

## Scratch format and checks

Each run comprises pages of at most 256 rows. On each packed page,
column one stores a base and unsigned gaps, and columns two and three
store minima and offsets. Three 32-bit bases and three one-byte widths
precede byte-aligned lanes. The encoder keeps the packed image only if
its length is strictly below 12 times the row count. Each raw or packed
page adds a two-byte length and four-byte CRC-32C. For N rows in R runs
the tape therefore occupies at most `12 N + 6 (ceil(N / 256) + R - 1)`
bytes when R is positive. This excludes other temporary files.

The builder keeps independent row counts, byte extents and key bounds
in memory. Readers check file and run lengths, CRCs, valid widths,
padding, first delta, overflow, page order and exact run bounds. Failed
workers are joined before returning an error and a partial build never
publishes a manifest. CRC-32C detects accidental corruption. The scratch
directory must remain private to the process.

## Verification

```sh
cargo test --locked -p triplelight-storage --lib -- external_build block_codec
TL_BUILD_CODES=compact TL_BUILD_TERMS=stitch TL_BUILD_RUNS=packed TL_ADAPTIVE=all TL_SHARED_POS=share \
  cargo test --locked -p triplelight-storage --lib -- external_build block_codec
TL_BUILD_CODES=compact TL_BUILD_TERMS=stitch TL_BUILD_RUNS=plain \
  cargo test --locked -p triplelight-storage --features rdf-12 --lib external_build
cargo clippy --locked -p triplelight-storage --all-targets -- -D warnings
ci/deslop.sh
```

The finite check enumerates 7,776 ordered lists of five intervals over
three keys, including point and duplicate ranges. An exhaustive subset
search computes the largest incompatibility clique for each list. A
separate 113-way merge compares every key with a direct in-memory sort.
The 112,001-row spill fixture checks all six complete index files in
plain and packed modes against the ordinary builder. The first version
of its assertion predicted two chains for nine runs. The final repeated
point lies strictly inside two ranges and requires a third chain.
The test now checks both the eight-run prefix and this point explicitly.

The dictionary tests derive each ordinal independently from a sorted
set of canonical texts. They compare all six order files, the unified
dictionary and the manifest for ordinary, direct and forced-replay
builds with aliases across chunks. Additional checks cover directional
literals, recursive fallback, page corruption, extra bytes, missing
source codes and an occupied destination.

This generated fixture's SPO tape occupies 513,258 packed bytes or
1,346,658 raw framed bytes. The keys include synthetic tag mixtures and
duplicates. Those byte counts describe one intermediate file only.
They do not measure end-to-end ingestion, total temporary disk, peak
RSS, query performance or a billion-triple build.
