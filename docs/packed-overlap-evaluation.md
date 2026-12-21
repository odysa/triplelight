# Endpoint bounds reduce first reads and leave a repeated-read penalty

The [frozen protocol](packed-overlap-protocol.md) asked whether closed
tail bounds save physical reads **at the same input order**. They did on
this generated graph. The effect reversed against the scalar cursor
after one immediate repeat. All 336 fresh processes completed. The
672 calls matched independently reconstructed ordered ID digests and
counts. One pass over the 24 cases returned 11,660 IDs per arm.

## Results

The four-order graph holds 371,162 triples. These counters come from a
serial, debug-mode storage probe on a shared Darwin arm64 host. A first
call starts with a newly opened snapshot. The repeat uses the same
snapshot and process. The OS page cache was uncontrolled. Bytes and
calls denote POS reads issued by the application. A decoded-cache hit
does not issue a read. Paid credit sums temporary grants across separate
processes and excludes the existing decoded cache.

| MiB | Cumulative choice | Accepted / 24 | No-read exclusions | Paid B | First B | Calls | Repeat B | Repeat calls |
|---:|---|---:|---:|---:|---:|---:|---:|---:|
| 64 | Cursor | 0 | 0 | 0 | 787,169 | 2,565 | 0 | 0 |
| 64 | Off | 23 | 0 | 3,536,045 | 790,725 | 145 | 735,478 | 52 |
| 64 | Empty | 23 | 4 | 3,134,088 | 789,876 | 144 | 734,629 | 51 |
| 64 | Mask | 23 | 4 | 3,134,088 | 730,248 | 139 | 675,001 | 46 |
| 64 | Source | 23 | 4 | 2,884,857 | 718,191 | 138 | 662,944 | 45 |
| 64 | All | 23 | 4 | 1,930,924 | 718,191 | 138 | 662,944 | 45 |
| 64 | Words | 23 | 4 | 1,632,876 | 717,625 | 136 | 662,378 | 43 |
| 11 | Cursor | 0 | 0 | 0 | 791,070 | 2,572 | 550,944 | 1,842 |
| 11 | Off | 5 | 0 | 461,963 | 794,757 | 2,585 | 551,227 | 1,843 |
| 11 | Empty | 6 | 4 | 185,000 | 793,908 | 2,582 | 551,227 | 1,843 |
| 11 | Mask | 6 | 4 | 185,000 | 793,908 | 2,582 | 551,227 | 1,843 |
| 11 | Source | 8 | 4 | 377,440 | 790,338 | 2,446 | 588,593 | 1,845 |
| 11 | All | 13 | 4 | 464,023 | 766,964 | 2,126 | 662,171 | 1,857 |
| 11 | Words | 15 | 4 | 403,458 | 766,681 | 2,085 | 675,007 | 1,861 |

Accepted includes an exact empty result. The exclusions avoid any
**additional** direct reads after ordinary prefix discovery. Cursor
always uses the scalar procedure, including when compressed execution
would have been admitted. The 31-row control stayed below the filter
floor throughout.

At 64 MiB all selective arms solved the same 23 cases. Masking removed
59,628 B of first reads beyond empty proofs. Restricting the source
removed 12,057 B more. Narrowing target spans reduced credit by
953,933 B with identical reads. The final word bound saved another
298,048 B of credit and 566 B of first reads. Together they cut the
previous streaming debit by 53.82%. The direct frame count fell from
2,484 to 2,256 and the number of rows processed as packed masks from
635,648 to 577,280. Both streaming arms decoded another 218 rows inside
direct reads. They issued 32 scalar seeks and 31 scalar probes on the
declined 31-row case. Cursor issued 26,231 seeks and 29,121 probes.

| Panel | MiB | Cursor first B | Words first B | Smaller / tied / larger | Cursor repeat B | Words repeat B |
|---|---:|---:|---:|---:|---:|---:|
| Designed | 64 | 224,428 | 200,397 | 5 / 6 / 1 | 0 | 178,165 |
| Reserved | 64 | 562,741 | 517,228 | 7 / 3 / 2 | 0 | 484,213 |
| Designed | 11 | 225,031 | 200,685 | 5 / 6 / 1 | 86,286 | 180,171 |
| Reserved | 11 | 566,039 | 565,996 | 2 / 5 / 5 | 464,658 | 494,836 |

The aggregate 64 MiB first call saved 8.83% of cursor bytes and 94.70%
of cursor read calls. Two cases accounted for most of the byte saving.
`stride,middle,upper` avoided 20,204 B. `shifted,even,lower` avoided
41,430 B despite having no answer. The latter prunes the source before
reading a target that rejects every survivor. The reserved cases are
other conjunctions over the same graph. At 11 MiB the reserved panel
saved just 43 B on the first pass.

## Costs and missed forecasts

* Three 64 MiB words calls exceeded cursor bytes. Their exact requested
  frame sets were identical to the cursor's. Rolling execution repeated
  target ranks 624 and 752 in case 9 (+630 B), 633 in case 16 (+315 B),
  and 226 and 1,002 in case 23 (+566 B). The replay checks these ranks
  and sizes directly against the generated V5 encoding.
* Cursor keeps decoded frames. The streaming reader bypasses the cache
  for its direct interior frames. First plus repeat therefore cost
  1,380,003 B against cursor's 787,169 B at 64 MiB (+75.31%). At
  11 MiB the pair cost 1,441,688 B against 1,342,014 B (+7.43%).
  The additional admissions at the smaller budget increase repeated
  reads even relative to the former streaming policy.
* The original no-eviction model missed **70 of 672** observations.
  The disagreements were all in bytes, reads, misses and evictions.
  The model's other predictions, including the direct payloads and
  admission decisions, matched. Five cases at 11 MiB, numbered 9, 17,
  18, 21 and 23 from zero, each failed in both phases of all seven
  controls. Every affected call used the scalar path. In case 9 the
  cursor predicted 86,286 then zero bytes. It read 86,889 then 86,286.
* A separate **post hoc** model reconstructs the eight-entry thread
  memo, sixteen CLOCK queues, ordered point searches and failed posting
  attempts. The 11 MiB share leaves 15 frames per shard after the
  packed reservation. Case 9 requires 266 distinct frames, already more
  than the 240 slots combined. This model reproduced all 672 sets of
  observed bytes, reads, hits, misses and evictions. It reuses the
  registered direct frame model and leaves all original errors visible.

The probe tests the storage interface and ordinary V5 layout. It gives
no latency, RSS, throughput or full SPARQL comparison. The policy stays
disabled by default. The complete per-case signed differences and
prediction errors are recoverable from the
[receipt](../bench/results/vldb-packed-overlap/observations.json.gz).

## Reproduction

```sh
p=bench/vldb/packed_study
z=bench/results/vldb-packed-overlap/observations.json.gz
python3 -B "$p/overlap_release.py" "$z" > overlap-report.json
python3 -B "$p/overlap_clock.py" "$z"
shasum -a 256 "$z" overlap-report.json
python3 -B -m unittest discover -s "$p" -p 'test_overlap*.py'
```

The archive SHA-256 is
`1675279356394a2895270cb131c418c8a2ec7e1044c4c45b26ee66df88760a8f`.
The report SHA-256 is
`e6d90b1b60046075834c2f4a2b1c3a4d017af572a060748296358d190f81ce8a`.
`test_overlap_receipts.py` pins the worker, loader and response evidence.
Source registration `c7e7197ae8e240dc729e75171543c8f9923bca53` failed
to compile its probe because a SHA-256 byte array did not implement
hexadecimal display. The measured revision changed only the digest
formatter. No assignment ran on the failed build.

To recollect, fetch `codex/vldb-packed-overlap-worker` and
`codex/vldb-lease-preflight`, then use the following commands in a
repository containing both histories. Keep the new and original files
separate. Different compilers and hosts can change executable digests.

```sh
set -eu
src=$PWD
tmp=$(mktemp -d)
pin=92cd4f4a7c6fe1339e2a14b412554a9563d19b6a
git worktree add --detach "$tmp/load-src" 6970eab1b94a4c56be38da709698a2d6f0930c3f
git worktree add --detach "$tmp/fixture" cf750de224ce0d6e8a247a8ba2ee5eea54ba96da
git worktree add --detach "$tmp/work" "$pin"
mkdir "$tmp/worker" "$tmp/loader"
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RAYON_NUM_THREADS=1
export CARGO_PROFILE_DEV_DEBUG=0 CARGO_PROFILE_TEST_DEBUG=0
export CARGO_TARGET_DIR=$tmp/target
(
    cd "$tmp/load-src"
    cargo +1.100.0 build --locked --release --features server --bin triplelight
    cp "$CARGO_TARGET_DIR/release/triplelight" "$tmp/loader/"
    git rev-parse HEAD > "$tmp/loader/revision"
    cd "$tmp/loader"
    shasum -a 256 revision triplelight > checksums
)
(
    cd "$tmp/work"
    example=crates/triplelight-storage/examples/overlap_probe.rs
    mkdir -p "$(dirname "$example")"
    test ! -e "$example"
    cp bench/vldb/packed_study/overlap_probe.rs "$example"
    cargo +1.100.0 build --locked -p triplelight-storage --example overlap_probe
    cp "$CARGO_TARGET_DIR/debug/examples/overlap_probe" "$tmp/worker/"
    cd "$tmp/worker"
    echo "$pin" > revision
    shasum -a 256 revision overlap_probe > checksums
)
p=$src/bench/vldb/packed_study
python3 -B "$p/overlap_collect.py" "$tmp/fixture" "$tmp/loader" "$tmp/worker" \
    "$tmp/private" "$tmp/new.json.gz" --revision "$pin"
python3 -B "$p/overlap_release.py" "$tmp/new.json.gz" > "$tmp/report.json"
python3 -B "$p/overlap_clock.py" "$tmp/new.json.gz"
```
