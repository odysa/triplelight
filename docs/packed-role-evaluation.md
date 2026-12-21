# Cache thresholds for compressed OPTIONAL sources

On a 38,497-triple generated graph, combining
[per-reader sizing](packed-roles.md) and [split admission](packed-split.md)
recovered the same 12 of 13 packed routes at a 12 MiB cache as the
fixed 1 MiB local reservation at 256 MiB. The two readers had fewer
scalar probes and requested more compressed bytes when a declined
query switched to a filter. The controls measured logical work only.
All experimental switches stay off by default.

## Design

The [original registration](https://github.com/odysa/triplelight/blob/cf750de224ce0d6e8a247a8ba2ee5eea54ba96da/docs/packed-role-protocol.md)
froze a 468-request development panel. We used one new embedded Rust
ID worker process per request, one thread, a 128 MiB query limit,
a three-second deadline and a separate packed-pool budget carved out
of the configured cache. The graph is a four-order V5 snapshot
(347,576 B including a 44,289 B dictionary). File digests, planner
decisions, budget reports, typed results and all physical packed
events are in the [archives](../bench/results/vldb-packed-roles).
No filesystem cache drop was attempted.

Thirteen mandatory two- or three-way posting intersections each feed
two OPTIONAL arms with different variables. Independent replay enumerates
integer IDs 0 through 8,224 and tests membership in every required
arithmetic progression. For each survivor i the two optional arms
contribute `max(1, i mod 4)²` to COUNT. The replay compares the exact
typed XML Schema integer, the root cardinality, packed dispatch, every
callback and every recorded credit change. A successful zero-row
intersection differs from a declined operation. A 31-row input stays
below the experimental 32-row threshold.

Within each reader we vary only workspace policy. All arms use
the [repaired dense-target source charge](packed-target-source.md).
The full control materializes eligible postings. Hybrid permits a retained
dense target or selective reads. Fence streams selective target frames
and uses windowed multi-input filtering. We cross hybrid and fence with
fixed or role-sized reservations, then local-only or split borrowing.
Each test starts with no prior residents. No shared references or
grouped overread occur on this panel.

| Cache MiB | Full | Fixed local | Fixed split | Sized local | Sized split |
|---:|---:|---:|---:|---:|---:|
| 16 | 3 | 8 / 3 | 8 / 3 | 8 / 3 | 12 / 12 |
| 32 | 3 | 8 / 3 | 12 / 12 | 8 / 3 | 12 / 12 |
| 64 | 3 | 8 / 3 | 12 / 12 | 12 / 12 | 12 / 12 |
| 256 | 3 | 12 / 12 | 12 / 12 | 12 / 12 | 12 / 12 |

Entries give packed completions out of 13 as hybrid / fence. Ordinary
seeks resolve all declines. At 16 MiB each pool has 97,664 B after
directory costs. Every selective filter needs 348,667 to 349,617 B
when sized. A fixed split attempt temporarily debits all 390,656 B
then returns them. Thirteen such failures refund 5,078,528 B total.
At 32 MiB the sized split uses two pools, the fixed split four. At
64 MiB a single owner can pay the sized debit. At 256 MiB both
amounts fit on one order.

## Trade-offs

At 16 MiB these sums cover all 13 queries. Probe counts include
plan-level seeks and counts. Packed bytes cover only the source and
target frame visits reported by `packed_access`. They exclude
ordinary fallback I/O, metadata and dictionary reads. The reported
peak is the largest simultaneous sum of per-order packed debits,
including posting build, retention and workspace. It excludes
directories and ordinary caches.

| Reader | Strategy | Probes | Packed B | Mask rows | Decoded rows | Peak debit B |
|---|---|---:|---:|---:|---:|---:|
| Full | Fixed local | 13,640 | 44,329 | 32,256 | 3,328 | 24,539 |
| Hybrid | Fixed local | 11,011 | 98,224 | 73,472 | 6,753 | 24,539 |
| Hybrid | Sized split | 9,343 | 123,573 | 89,600 | 9,154 | 349,526 |
| Fence | Fixed local | 13,640 | 44,329 | 32,256 | 3,328 | 24,539 |
| Fence | Sized split | 9,343 | 117,524 | 85,504 | 8,386 | 349,617 |

The nine additional fence admissions replace 4,297 probes and add
73,195 packed bytes. The four additional hybrid admissions replace
1,668 probes and add 25,349 packed bytes. Both increase peak debit
relative to declining those filters. Compared with the fully admitted
256 MiB fixed-local reader, however, the combined policy at **every**
tested primary budget matches each query's route, probe count, payload,
frames, mask rows, decoded rows and callbacks. Its maximum debit falls
from 1,048,576 to 349,617 B. Adding four 640 B directories and the
query's own peak reservation gives conservative per-request accounting
envelopes of 1,051,328 and 352,337 B. These categories exclude other
engine allocations. No spill bytes were reported.

## Prespecified capacity transfer

A [second registration](packed-role-thresholds.md) froze the exact
worker, cases and per-request prediction at commit
`91e5d6a297185ae60ec3dd3eb0cb6a03df408a77` before the 208 additional
requests. Seven cache sizes were unseen. The eighth, 32 MiB, checks
repetition. All 26 repeated logical and physical records match.
Every predicted bypass, kernel, scratch amount, split size and refund
matches, including the failed 31 MiB split. All upper points admit
three empty intersections per reader.

| Panel | Typed COUNTs correct | Packed | Empty accepted | Emitted keys | Sum of live B over emissions | Rolled back B |
|---|---:|---:|---:|---:|---:|---:|
| Primary | 468 / 468 | 318 | 60 | 214,372 | 12,224,105,536 | 5,078,528 |
| Transfer | 208 / 208 | 129 | 24 | 84,590 | 5,406,543,200 | 10,190,336 |

The sum over emissions is a cross-check over repeated observations of
the same memory. It measures neither allocations nor transferred bytes.
A serial benchmark guard records order balances after a debit, retention,
refusal or release, immediately before each callback, and before exit.
Replaying ownership independently checks every resulting six-order
vector, including declines before emission. Cancellation and unwind
are covered by separate Rust tests. A serial probe cannot certify
concurrent observations of shared pools.

At 11 MiB PSO has no packed pool, so all 26 attempts bypass the reader
before the first ledger entry, even when a posting would fit in POS.
Both readers need 24,397 probes each. At 12 MiB both need 9,343. This
is a global admission discontinuity on this worker. A different
posting directory layout or number of kept orders changes the model.

## Failed check and limitations

The initial verifier assumed a selective input always logged its
access last. It first stopped on case 2, `16-fence-both`, expecting
17,355 B while the actual source debit was 12,795 B. Reapplying that
rule to all 468 records reproduces 78 false mismatches. Here every
selective source has at most 512 rows, below the intermediate flush
threshold of 768 candidate words, so the final target flush follows
the source log. A retained dense target uses the opposite order. The
corrected replay uses both invariants and checks input cardinalities.
No measured request was replaced.

Both captures used the same ARM64 Darwin 27 shared host, Rust 1.100.0
and Python 3.14.5. Separate `*-memory.json.gz` files retain ordered
`[resident, footprint]` byte samples from the owned child process
before and after each query and at 10 ms polling intervals. Of 676
requests, 674 only have the two endpoint samples. The largest observed
resident value was 5,505,024 B. This is insufficient to infer peak
RSS. No timing, throughput, held-out graph or HTTP result is inferred.
The measured worker is a pinned instrumented branch with its earlier
posting directory, separate from the production integration. No
admission threshold is portable without recalculating that geometry.

## Replay

From the repository root, standard-library Python suffices for archived
checks. The report lists all failed attempts, signed per-case changes,
all transfer mismatches and any changed repeated records.

```sh
p=bench/vldb/packed_study
z=bench/results/vldb-packed-roles
python3 -B "$p/role_release.py" "$z/ordinary.json.gz" "$z/boundary.json.gz" > report.json
shasum -a 256 report.json
python3 -B -m unittest discover -s "$p" -p test_role_release.py
```

Expected report SHA-256 is
`ce81e7bd2c8d756f65ccaa565b91e9917a6d4f8d241b2c6153b9e1172ab6bfe0`.
For a new capture the original meter requires Darwin. Use clean
checkouts at the specified revisions. Each release directory contains a
binary, the full revision in `revision` and SHA-256 stamps in `checksums`.

```sh
set -eu
repo=$PWD
root=$(mktemp -d)
loader=$root/loader
worker=$root/worker
pin=$root/source
git worktree add --detach "$root/load-src" 6970eab1b94a4c56be38da709698a2d6f0930c3f
git worktree add --detach "$pin" cf750de224ce0d6e8a247a8ba2ee5eea54ba96da
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 RAYON_NUM_THREADS=1
export CARGO_TARGET_DIR=$root/target
mkdir "$loader" "$worker"
(
    cd "$root/load-src"
    cargo +1.100.0 build --locked --release --features server --bin triplelight
    cp "$CARGO_TARGET_DIR/release/triplelight" "$loader/"
    git rev-parse HEAD > "$loader/revision"
    cd "$loader"
    shasum -a 256 revision triplelight > checksums
)
(
    cd "$pin"
    cargo +1.100.0 build --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml \
        --bin wdbench-ids --features runtime-probe
    cp "$CARGO_TARGET_DIR/release/wdbench-ids" "$worker/"
    git rev-parse HEAD > "$worker/revision"
    cd "$worker"
    shasum -a 256 revision wdbench-ids > checksums
)
p=$repo/bench/vldb/packed_study
python3 -B "$pin/bench/vldb/wdbench/packed_role_capture.py" \
    "$loader" "$worker" "$root/ordinary" --free-bytes 16106127360
python3 -B "$p/role_transfer.py" "$pin" --rebuilt \
    --capture "$loader" "$worker" "$root/boundary"
for phase in ordinary boundary
do
    python3 -B "$p/role_archive.py" "$root/$phase" "$root/$phase.json.gz" \
        --memory "$root/$phase-memory.json.gz"
done
python3 -B "$p/role_release.py" "$root/ordinary.json.gz" "$root/boundary.json.gz"
```

The rebuild flag permits a new executable hash from the pinned worker
source. The two phases must still match on all binaries and six store
files. Their memory samples can differ. The recorded capture used
the original worker hash check.
