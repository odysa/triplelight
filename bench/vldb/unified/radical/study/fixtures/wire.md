# Streaming a reverse grammar directly into its final image

The native paired builder consumes two same-snapshot streams. Its most
expensive late buffers can be the two unreserved packed label columns and
the final reversed-label permutation. The [census](census.md) can reduce
growth slack. The optional wire builder goes further by keeping those
three columns out of the construction heap, without requiring a count of
distinct (predicate, object) pairs. The existing format and readers apply.

```text
Before
  SPO → owner intervals ──┐
  POS → P, O, posting map ┴→ resident OP permutation → write image

After
  SPO → owner intervals ───┐
  POS → same posting map ──┴→ resident reverse grammar without P, O or OP
      └→ P run starts + packed O in private output file
               └→ move O backward to final address, write prefix and P
                            └→ buffered O runs → merge OP directly to file
```

## Invocation and trust

Build from the radical directory. A positive dimension is an upper
bound on distinct rows N, subjects S and predicates P respectively.
A bound of one also permits zero. Resources are whole bytes for
construction vectors and output disk. The CLI refuses inadequate budgets
before opening streams or output. Reserve overhead separately. For example,
the following uses a 20 GiB vector allowance and 43 billion output bytes.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings study/ingest.rs -o "$OUT/scan"
"$OUT/scan" wire-plan 65536 1253567798 92498623 8604
"$OUT/scan" pair-wire file input.spo 65536 input.pos-spo "$OUT/fresh.image" \
  1253567798 92498623 8604 21474836480 43000000000
```

The first stream is canonical [S,P,O] sorted by SPO. The second is
canonical [S,P,O] sorted by POS for `pair-wire`, or physical [P,O,S]
for `native-wire`. Each element is an unsigned 64-bit little-endian ID.
One input may be stdin, and either may be a named pipe. The inputs are
consumed in sequence. Producers must let the SPO stream drain without
waiting for POS consumption. Both feeds need the same immutable term IDs,
graph and snapshot, with consecutive duplicates permitted. The CLI calls
`sync_data` before reporting success. Give it a fresh path in a private
directory. A later error can leave a partial or shifted file. Never
publish the provisional file. Check each producer and consumer exit status.

As in native paired construction, POS determines the labels on actual
subject intervals. Comparing shape, counts and key extrema cannot detect
every disagreement between two independently supplied graphs. Check
the final image in a separate process against an independent trusted
SPO stream before accepting it, for example with
`scan walk-smaller-spo input.spo fresh.image 6442450944` given enough
memory for the image, validation and sweep. That sweep argument limits
its own work arrays. The construction bounds below do not imply that
reopening the worst-case result will fit. A producer failure after a
complete record is externally detectable only by supervising the producer
or comparing against a trusted source.

## Image equality and cost

1. Use the ordinary checked SPO outline. Its subject catalog, owner spans
   and by-subject offsets are identical. The same POS pass enforces
   sortedness, coalesces identical labels over consecutive ordinary owners
   and fills the same posting slots. A common catalog owns boundary
   checks, offsets and the cycle permutation. Only its key sink changes.
2. SPO supplies the full ID extrema for both label coordinates. Each new
   distinct POS key appends one O value at its final bit width to the
   beginning of the private output. Each predicate appears in a single
   run. Store the pair (predicate, first key ordinal) once. Extrema and
   posting counts must agree before sealing. With D keys the byte sizes
   and addresses of both key columns are now exact.
3. Move packed O to its final offset, reading from high addresses to low
   addresses in chunks of at most 1 MiB. A completed write ends above all
   still unread bytes. The current chunk is entirely buffered before its
   write. This handles overlapping ranges even if the displacement is
   one byte. Regenerate P from run lengths. Write the constant-size header,
   ordinary subject columns, P and the O header before that moved extent,
   checking the final address. Append the ordinary label offsets, posting
   order and interval links after O.
4. Each run in O is strictly increasing. Merge one head per run ordered
   by (object, predicate rank), writing its original label ordinal in
   the ordinary OP permutation width. Ties on object are broken in the
   same order as the resident builder since predicate rank is monotone.
   Fetch each run through a private window of at most 16 KiB. A shared
   boundary word can be read by both runs. Write the permutation in
   sequential batches of about 1 MiB. Append the unchanged incidence
   offsets and cycle samples. Constant and empty columns have zero
   payload. No residual tail survives because the final image contains
   the shifted extent in full.

Let B be final bytes, L the object payload bytes and D the label count.
The file length never exceeds B. File data writes are B+L, including
the provisional object area. Reads are L for the move and between L
and L+8(P−1) for the merge on a nonempty relation. A boundary splits at
most one packed word, even when several boundaries lie in the same word.
The log records `moved`, `object_reads`, and `refills` separately. Filesystem
block traffic, sparse allocation, metadata, buffering and OS caching
can differ. This method pays extra I/O. A resident or counted builder
can be preferable whenever its live arrays fit. Outside the shared
outline and posting work, the move costs O(L) byte operations, the
predicate expansion costs O(D) and merging takes O(D log(2+P)) time.

## Static inventory and refusal

`WirePlan` accepts 64-bit targets and positive bounds up to 2³²−1,
with S,P ≤ N and a star cap b between 1 and 2²⁰. The SPO adapter checks
N and S before admitting each distinct row. POS refuses a predicate
beyond P before growing the directory. The bound uses the same integer
proofs for the head ceiling H and cycle samples as the [paired
inventory](census.md#native-pair-inventory). It assumes no particular
values of D, coordinate ranges or actual token count C. Every valid
prefix of the input respects the same head bound.

Let A(n,x) be eight times ceil(n bit_length(x)/64), and G(n) the
smallest power of two at least max(n,4) for positive n, zero otherwise.
Define the following deliberately simultaneous upper bounds.

- B₀ = 8S + 2A(H,S−1) + A(H+1,N) covers subjects, starts, lengths and
  head offsets. I = B₀ + A(H,max(S,H)−1) adds interval links.
- W = ceil(N/64), M = floor(2N/17), Q = A(N,N−1) bound directory words,
  samples and posting payload.
- F = I + Q + A(N+1,N) + 8W + A(W,M) + A(M,N−1) covers all columns
  remaining resident after removing P, O and OP. The file ceiling is
  237 + F + 16N + Q. Overcounting a short subject column, offset widths
  and samples is intentional.
- The owner phase charges 16G(S) for IDs and starts, 12G(H) for cells,
  68G(b) for the current star, two active layers and touched ranks, and
  4G(min(S,floor(N/(b+1)))) for giant ranks. One previous allocation
  at the largest applicable doubling is also charged.
- Rank formation adds subject bytes and up to 12 ceil(16S/64) bytes
  for membership and prefix ranks. Geometry packing holds cells or
  the appended root sentinel allocation and includes the old starts
  allocation. Link construction can have a path of depth min(H,b).
  Every head active at one rank needs a distinct label there. A giant
  has an isolated span. The model includes stack vector growth and the
  next phase's slot lookup array as alternatives.
- The POS phase keeps I, root offsets, dense ranks if applicable, giant
  ranks, 4H bytes of consumed slots, Q, an 8W-byte marker array and a
  16P-byte run directory. Root lookups drop before label offsets and
  cycle construction. The cycle phase charges F + 16W + 8M + 16P.
  The merge phase charges F plus one directory entry, cursor, heap
  item and 16 KiB window per predicate.
- Each output phase allows one 1 MiB staging buffer. The implementation
  adds 4 KiB for minimum word allocations, short registration vectors
  and output padding. It uses the fixed 64-bit layouts and growth
  behavior of the pinned Rust toolchain. See
  [the phase formulas](../../stream/migrate/wire/budget.rs).

The maximum across these phases for the example bounds is
18,955,159,128 requested bytes. The file ceiling is 42,375,408,557 bytes.
These are static calculations without a full-data trial. A 24 GiB
address limit leaves room for overhead but is not guaranteed safe.
The estimate excludes input readers and pipes, other processes,
allocator rounding and retention, executable, stacks, page cache,
filesystem metadata and failure diagnostics. It describes requested
vector storage under the stated assumptions. Verify each environment
independently. In particular the allocator can abort the process.
An ordinary I/O error returns a failure, with the output still private.

## Verification

```sh
rustc +1.100.0 --edition=2021 -O --test -D warnings -C overflow-checks=on \
  study/ingest.rs -o "$OUT/test"
"$OUT/test" --test-threads=1
```

The targeted tests compare all 512 small edge subsets at two star
caps, all packed widths, both u64 endpoints, giant stars, splits in the
middle of a packed word and overlapping relocation across the 1 MiB
boundary. They compare every byte with the ordinary paired builder,
open the result through the streaming validator and independently
check six permutations on the small cases. Error checks cover bad
limits and dimensions, partial reads, decreasing keys, malformed pairs,
and a protected output. The external paper workload is separate.

## Independent frozen 10M trial

Use a worker compiled from `b0d7756e3f2c3268fa4f3c4d382a7c1345d7ddeb`
with the release command above. The verifier targets only the previously
published training control in `results/spans/scans/walk-large.jsonl`.
Both original SHA-256 digests must match before the build.

```sh
nice -n 19 python3 -B study/fixtures/wire.py "$OUT/trial.jsonl" \
  --exe "$OUT/scan" --rows "$SPO_SOURCE" --prior "$ARCHIVED_REVERSE_IMAGE"
python3 -B study/fixtures/wire.py "$OUT/trial.jsonl"
```

One child at a time runs the plan, generated POS preparation, native
wire conversion and independent ordered SPO replay. The harness checks
every generated POS tuple, derives O word ranges from literal run
boundaries and compares every output byte with the independent pinned
image before replay. Hashing, POS sorting, control reading and audit
passes are additional work. The scratch overlap limit is 310 decimal
MB with 15 GiB left free. OS file-size limits constrain the known
240,000,000-byte generated POS and the candidate file separately.
This control-specific guard uses knowledge of the archived image.
It must not be interpreted as a proportional storage bound on other
graphs. Process peaks are diagnostic. Partial logs survive any failure.

The [ordered verifier](replay.md) gives the predeclared size thresholds,
the finer 13-column admission predicate and independent SPO, POS and OPS
comparisons. The verifier runs separately from construction.
