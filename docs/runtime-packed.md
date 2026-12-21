# Encoding spill records in ordinal lanes

Temporary files for [the streaming join](runtime-stream.md), ordinary
partitioned joins, grouped aggregates and external sorts share a
[run owner](../crates/triplelight-exec/src/limits/spill.rs). This experiment
changes the byte layout of its records. Neither the persistent database nor
the SPARQL terms change. The default writes fixed-width words. Each of the
two alternative codecs is an explicit query-local option. They work with or
without the streaming join switch.

```text
Before    join | group | order → Spill → fixed 64-bit words → locked run
After     join | group | order → Spill → selected record codec → locked run
                                           ├─ raw words
                                           ├─ tag rotation
                                           └─ tag and inline-length rotation
Read      run owner → matching decoder → original ordinal and IDs → operator
```

For example, supply `MemoryBudget::spilling(limit).with_packed_spills()`
for tag rotation or `.with_inline_packed_spills()` for the inline variant.
The second call replaces the first if both are present. The budget must
also have a scratch directory and the operator must choose to spill.
`.with_streaming_join_spill()` and `.with_accounting()` are independent.
No HTTP default or environment variable enables these modes.

## A per-record bound

A record contains input ordinal `s` and `w` term IDs. The owner already
knows `w`, the number of records and the codec. It does not store another
directory of offsets. The [codec](../crates/triplelight-exec/src/limits/record.rs)
uses the following transformations.

1. Rotate each 64-bit ID left by four. Its RDF tag moves to the low nibble.
   In the inline variant alone, for an inline ID, rotate left by eight and
   swap the two low nibbles instead. This moves the inline length next to
   the tag. The low nibble remains the tag in both branches. Each operation
   is inverted using that nibble. Every bit of a dictionary, scratch, delta,
   unbound or inline value survives.
2. Put `s` in bits 3 through 63 of a word `H`. The existing row-vector
   sources fit within the 61-bit bound. A source exceeding it receives an
   input error before its record is emitted.
3. For transformed IDs `c₁,…,c_w` let `b` be the least positive number of
   whole bytes containing `H OR c₁ OR … OR c_w`. Write the low `b` bytes
   of `H OR (b−1)` and then the low `b` bytes of each ID, little endian.
4. The first byte gives `b` from its low three bits. Zero-extend the words,
   shift the head right by three, and invert each ID transformation. Check
   the minimum width and, after the last packed record, require end of file.

The extra three marker bits never increase the chosen width because
`1≤b≤8`. The payload is exactly `(w+1)b≤8(w+1)` bytes. Every nonzero
bit must survive, so this is the shortest **common whole-byte width**
for these transformations. The bound applies only to this class of
formats. One large term can still force every lane in its row to
eight bytes. High input positions can also dominate. The packed path
adds a scan of each row before writing it.

The record buffer retains the same raw maximum size. File byte counts
measure accepted writes, including a partial run. They exclude filesystem
blocks, locks, directory entries, writeback behavior and cache occupancy.
The legacy operators' partial reservation coverage is unchanged. No bound
on process RSS or CPU cost follows.

## Controls

The [byte and status forecasts](../bench/results/runtime-accounting/stream/packed-plan.tsv)
were frozen at `93dad4a07997fe473b4d87f807b28e2d8ac2ff01` before
the candidate was run. The [Rust controls](../tests/spill/packed.rs) use
seven planted cases, 22 calls per codec. Both skew orientations cross
the two join paths with owned SPARQL solutions and raw IDs decoded
after execution. The dense case crosses the two joins at 64, 128 and
512 KiB using owned answers. The sort and group cases check both result
modes at 1 MiB. One right-heavy input reaches the spill threshold
naturally. The other cases force a spill at one row. Every successful
answer is compared against independently constructed ordered term
vectors including multiplicity. A refusal must be a resource limit.
Each call checks peak reservations against the cap, the abandoned prefix,
no retained reservations, no live spill bytes and an empty scratch
directory.

All [66 observed calls](../bench/results/runtime-accounting/stream/packed.tsv)
matched the registered status, row count and byte forecast. There were
16 successes and six refusals per codec. Each refusal retained its full
abandoned-byte count. The original logical peaks and materialization
counts remained identical within each matched triple. The [replay
checker](../bench/vldb/spill/packed_report.py) independently recomputes
these from the join model, sort run lengths and group partition size.

| Per-call payload in bytes | Raw | Tag rotation | Inline-aware |
|---|---:|---:|---:|
| Skewed join, either orientation | 98,400 | 24,495 | 24,495 |
| Dense join, including refused runs | 2,304 | 384 | 384 |
| Sort, two small IDs | 49,272 | 12,222 | 12,222 |
| Sort, one-byte inline literal | 49,272 | 49,272 | 12,318 |
| Sort, seven-byte inline literal | 49,272 | 49,272 | 49,272 |
| Group, four slots | 82,120 | 20,370 | 20,370 |

The tag-only codec misses the one-byte string because the length nibble
remains high. Moving it next to the tag reduces those records to six
bytes each. A seven-byte string still forces the entire row to full
width. The small-ID sort has 32 records at three bytes and 2,021 records
at six bytes. Their sum is independent of the order in which sorting
writes the input ordinals. The six refused cases per codec are the four
nonstreaming skewed calls and both dense calls at 64 KiB.

Summing the fixed 22-call panel gives 1,260,896 raw bytes, 460,536 for
tag rotation and 386,628 for the inline variant. Of these, 398,208,
98,748 and 98,748 bytes respectively were abandoned on refusal. These
totals include repeated calls and failures. The differing number of
calls per shape gives more weight to skewed joins. Neither codec
rescues a refused query by itself.

The [serializer tests](../crates/triplelight-exec/src/limits/record/tests.rs)
cover all eight widths, zero ID slots, 256 high bytes crossed with 115
payload patterns and malformed frames. Short reads, noncanonical widths
and trailing bytes on the last packed record are rejected. Arbitrary bit
corruption may still be undetectable. A
[forced cancellation](../crates/triplelight-exec/src/limits/tests.rs) after
4,096 short-string writes charges 65,536 abandoned bytes for tag rotation
and 16,384 for the inline variant. Rejecting a later ordinal that would
overflow its field still accounts for the preceding two-byte record.
The interrupted writers release their workspace and remove the files.

A [separate retained-index ablation](runtime-retained.md) runs compatibility
checks on the encoded records and measures exact file admission.

## Reproduction

The diagnostics were collected on a shared local ARM64 host with a debug
test build. There are no throughput, latency, cache or GCP claims here.
The original writer-layout model is host and toolchain specific.

```sh
set -eo pipefail
root=bench/results/runtime-accounting/stream
python3 -B bench/vldb/spill/packed.py | cmp - "$root/packed-plan.tsv"
python3 -B -m unittest bench.vldb.spill.test_verify bench.vldb.spill.test_packed
python3 -B -m bench.vldb.spill.packed_report | cmp - "$root/packed-summary.json"
tmp="$(mktemp -d)"
git worktree add --detach "$tmp/packed" 71141d2ca6cf9c0eff83a063d54427a77c57aaaf
(
    cd "$tmp/packed"
    export CARGO_BUILD_JOBS=1 CARGO_TARGET_DIR="$tmp/target"
    export CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0 CARGO_PROFILE_DEV_DEBUG=0
    cargo +1.100.0 test --locked -p triplelight-exec --lib limits::
    cargo +1.100.0 test --locked --test spill packed:: -- --nocapture --test-threads 1 \
        > "$tmp/packed.log" 2>&1
)
git worktree remove "$tmp/packed"
python3 -B -m bench.vldb.spill.packed_report --extract "$tmp/packed.log" | cmp - "$root/packed.tsv"
```
