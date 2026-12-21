# Retaining packed files inside a spilled join

A [packed temporary record](runtime-packed.md) reduces accepted file
writes. Reopening the run as a flat array of decoded IDs still requires
`8nw` bytes for `n` build rows of width `w`. This experiment measures
the file before loading it and, when allowed, keeps its variable-width
records in memory through the last probe. The packed path checks binding
compatibility before constructing any decoded result.

```text
Before
  packed build file → decode all IDs → fixed-width array
                                    ↘ buckets of (ordinal, next)
  packed probe file → decode each row → compatible merge → ordered rows

After
  measure build file → exceeds flat payload or raw format → previous path
           ↓ fits
  validated build bytes → archive with no auxiliary offset directory
                        ↘ buckets of (byte offset, next)
  probe frame → folded keys and bindings → emit IDs only on success
```

The explicit combination is
`MemoryBudget::spilling(limit).with_streaming_join_spill().with_inline_packed_spills().with_packed_join_index()`.
The index switch requires a streaming join and an eligible file. It
does not force spilling, change encoding or affect the default server.
The [scratch reuse options](runtime-scratch.md) apply to the flat path.

## Admission and correctness

For the smaller side of a nonempty partition pair let `P` be its complete
file length and `b` the next power of two at least `n`. Both representations
use `b` tail indices and a circular link for each input occurrence.
The original table stores the sequence number beside the next link.
The retained table stores the frame offset in that same space and takes
the sequence from the head when it emits a match. On the measured 64-bit
target the two index charges are

$$
I_{flat}=8b+16n+8nw,\qquad I_{packed}=8b+16n+P.
$$

The [file plan](../crates/triplelight-exec/src/limits/spill/packed.rs)
requires matching packed codecs and widths and `P≤8nw`. The table charge
precedes allocation and includes the complete archive. If a file changes
length between the size check and the read, the loader rejects missing
or extra bytes before releasing a usable archive. It also rejects invalid
record boundaries. Equal-length data corruption is outside this check.
The ordinary path handles raw files and over-limit files as before.

The first implementation coupled the spill owner to the join plan and
the bit transformation to a frame. The structural gate reported two
cycles and a broad spill interface. In the measured revision the plan
alone coordinates two runs. A frame handles byte boundaries and code
access. The archive owns both the byte storage and the output transform.

The [probe](../crates/triplelight-exec/src/join/spilled/stream/retained.rs)
hashes the folded codes of columns bound in both inputs. Collisions are
checked by direct code equality. Each code is zero-extended from its
record's own width, so different widths need no conversion to RDF terms.
The rotation is bijective and maps the unbound sentinel to zero. Two
codes are compatible exactly when one is zero or both are equal. On
success their bitwise OR is the merged code. The archive inverts this
code once per output slot. No binding vector is decoded for a rejected
pair. A successful output takes a second pass over the two frames.

The bucket rings preserve file order. Restoring the two input ordinals
preserves multiplicities and the same deterministic order as the
[flat streaming path](runtime-stream.md), even with a reversed build.
Checks for interrupts include long chains of conflicting rows. Tests
cancel during loading and during probing, truncate a measured file,
verify abandoned bytes and successfully reuse the budget.

The same conservative reader charge is kept on both paths. A lower
index charge may make the reader's buffer larger. If the free space
after the index is `a`, this buffer uses
`min(65536,max(4096,floor(a/8)))`. Increasing `a` by an integer `d≥0`
raises this amount by at most `d`. Thus the room available for output
in this partition cannot decrease at the same starting output capacity.
This is a **per-partition** statement. A larger output array carried
into the next partition can change admission there. The byte gate alone
is insufficient to claim whole-query dominance. A [two-file witness and
repair](runtime-growth.md) establish when preserving output growth recovers
the stronger guarantee.

## Registered controls

The [plan](../bench/results/runtime-accounting/stream/retained-plan.tsv)
at `8bfeb1adc5e35f2a17547b9ab45e254f3f7c5106` covers six
[SPARQL fixtures](../tests/spill/retained.rs), four layout choices,
two result APIs and six caps. Every case has 513 build rows, three
variable slots, one contributing file pair and three compatible
occurrences. In the flipped case the right side has 514 rows, making
the left the build. One slot on the left is unbound for its last row,
and a different slot is unbound in every preceding row. The two
optional columns therefore test compatibility beyond the single key.

| Packed build contents | Bytes | Selection |
|---|---:|---|
| Narrow or flipped | 3,976 | retain |
| One seven-byte literal | 4,000 | retain |
| 347 seven-byte literals and one three-byte literal | 12,312 | retain at equality |
| 348 seven-byte literals and one three-byte literal | 12,336 | reopen flat |
| All seven-byte literals | 16,416 | reopen flat |

The narrow file has 32 four-byte records and 481 eight-byte records.
Replacing an eight-byte record with a long literal adds 24 bytes.
The three-byte string adds eight. The exact boundary is
`513×3×8 = 12,312` bytes. A single outlier therefore need not disable
retention for the entire file.

The limits are 24,576, 25,600, 30,720, 33,167, 33,168 and 36,864 bytes.
Each call forces spill after one row when its inputs pass the existing
size checks. The first cap rejects the 24,624-byte left input before
any run exists. On a direct flat file pair the charged index is 28,712
bytes, the metadata 40, and the reader workspace 4,224. Final growth
for the three rows needs 144 bytes plus 48 overlapping header bytes,
so the two adjacent caps straddle the exact threshold of 33,168 bytes.

| Layout, 72 calls each | Success | Input refusal | Index | Reader | Output add | Header overlap | Bytes written | Bytes abandoned |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Raw | 22 | 12 | 12 | 12 | 12 | 2 | 1,970,240 | 1,247,872 |
| Raw, retention requested | 22 | 12 | 12 | 12 | 12 | 2 | 1,970,240 | 1,247,872 |
| Packed | 22 | 12 | 12 | 12 | 12 | 2 | 768,800 | 477,200 |
| Packed, retention requested | 42 | 12 | 6 | 6 | 6 | 0 | 768,800 | 317,952 |

All [288 observed rows](../bench/results/runtime-accounting/stream/retained.tsv)
matched the forecast fields. Every success had exact RDF terms, order
and multiplicity, including decoded raw IDs. Every refusal was a resource
limit. Each call released all reservations and files. The first summary
script omitted the 96-byte simultaneous header reservation on a flipped
pair. The [report](../bench/vldb/spill/retained_report.py) now tracks
that stage separately. The registered predictions and captures were
unchanged.

The combined arm made 40 selections before reservation and 20 fallbacks.
Its other 12 calls stopped before indexing. It loaded a cumulative
193,392 bytes of validated build archives. File byte counts exclude
filesystem blocks. The input vectors pass individual size checks but do
not remain charged during file writes. These shared-host diagnostics make no claims
about latency, RSS or performance on a production workload.

## Reproduction

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
python3 -B bench/vldb/spill/retained.py | cmp - "$root/retained-plan.tsv"
python3 -B -m unittest bench.vldb.spill.test_retained
python3 -B -m bench.vldb.spill.retained_report | cmp - "$root/retained-summary.json"
tmp="$(mktemp -d)"
git worktree add --detach "$tmp/index" f322408406689206555d27e001c1ef98a9b380d3
(
    cd "$tmp/index"
    export CARGO_BUILD_JOBS=1 CARGO_TARGET_DIR="$tmp/target"
    export CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
    cargo +1.100.0 test --locked -p triplelight-exec --lib -- limits:: join::spilled::stream
    cargo +1.100.0 test --locked --test spill retained:: -- --nocapture --test-threads 1 \
        > "$tmp/index.log" 2>&1
)
git worktree remove "$tmp/index"
python3 -B -m bench.vldb.spill.retained_report --extract "$tmp/index.log" | cmp - "$root/retained.tsv"
```
