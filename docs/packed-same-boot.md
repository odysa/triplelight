# Same-boot tests of ordered RDF intersections

On this 1,402,467-triple synthetic graph, **the independent V5 reader
was fastest on the five-query mix**. The smallest store combined V6
encoding and shared POS. It used 3.798 bytes per triple and improved
aggregate warm throughput over the frozen main, but lost on two warm
HTTP queries in both trial orders. Its cold HTTP maximum also rose.
The two ingestion measurements per layout cannot establish a rate
improvement. All switches stay experimental.

[Integrated raw records](../bench/results/vldb-packed-same-boot/integrated)
and [progressive raw records](../bench/results/vldb-packed-same-boot/progressive)
include every build, call and diagnostic. The
[regression analysis](packed-reuse-limits.md) separates cold-start
and repeated-target costs.

## Sources and scope

Both jobs used the same Google Cloud VM, boot and main executables.
The host was an n2-highmem-4 with Intel Cascade Lake, 32,859,684 KiB
reported memory, one 50 GiB pd-ssd and x86-64 Linux 7.0.0-1021-gcp.
The measurements began on 2026-12-21 at 15:07 and 15:13 UTC. Four
Rayon threads, four builders, 256 MiB build memory, 6,144 MiB store
cache, 1,024 MiB query memory and a 30 s query timeout were fixed.
The captures record kernel, architecture, invocation settings and
executable hashes. Machine and volume descriptions were checked on
the same boot. Each checkout pins Rust 1.100.0.

| Role | Exact source | Relationship |
|---|---|---|
| Frozen main | [520cb5ef](https://github.com/odysa/triplelight/commit/520cb5ef7187cb621f71f8efd825181b8f973f03) | Main at freeze, including #505 and #518 |
| Layout and execution | [dad8f8e1](https://github.com/odysa/triplelight/commit/dad8f8e1d377169cbc193a1fb2bf33f8d47a625f) | Experimental line originally based on #493, with checked V5 and grouped reads |
| Cross-query reuse | [e7e42a6c](https://github.com/odysa/triplelight/commit/e7e42a6c542065b804a0f3ede5eb3a46feab10f7) | Previous candidate plus progressive masks and runner |

Main and the candidates diverged after `c3d6fdcd`. Main comparisons
include intervening changes. Same-binary contrasts hold the remaining
code fixed. The [integrated protocol](packed-integrated.md), coverage
[plan](../bench/vldb/packed_study/progress_plan.py) and replay dependencies
landed through #505, #518 and #541. These two jobs used the exact pins
above, before the later direct V6 and shared readers in the experimental
series. The evidence patch needs no later storage code.

Previously each study checked an individual completion seal and replayed
its own schedule.

```mermaid
flowchart LR
    I[Integrated records] --> A[Storage and query replay]
    P[Progressive records] --> B[Cycle and target replay]
```

The additional audit links the studies and keeps the two temporal orders
separate.

```mermaid
flowchart LR
    I[Integrated records] --> A[Storage and query replay]
    P[Progressive records] --> B[Cycle and target replay]
    A --> C[Same boot and executable hashes]
    B --> C
    C --> D[Identical inputs and V5 files]
    D --> E[Per-worker latency and resource profiles]
    E --> F[Earlier and later order ratios]
    E --> G[Cumulative costs through each observed cycle]
```

## Checks and clocks

All 16,320 timed calls succeeded, split equally between embedded IDs
and HTTP. The first job checked 3,808 calls and 80 untimed embedded
probes. Its diagnostic answers were checked during execution. Only
their events are archived. The second checked 12,512 calls and 515
diagnostic answers with retained digests. Replay independently
regenerates the graph and compares the arithmetic and enumerated
typed answers. Repeated-pattern bags and ordered slices participate.
All snapshots passed the engine verifier. The first job additionally
checked 128 blocks and 32,768 rows per order per candidate against
main using an independent decoder. Sampling cannot prove equivalence
for all stored rows or other queries.

Before each fresh worker the driver requested eviction of the six
store files. Linux `mincore` reported zero resident store pages for
all 476 and 320 workers, respectively. The worker can warm pages
before the first query. Startup is separate. The cold designation
describes that pre-start check, with device caching and other files
uncontrolled. Each worker runs a first request or cycle then seven
repetitions. The progressive job can include a seven-query prologue.

Embedded IDs measure the native Rust interval through numeric result
consumption. HTTP measures local request wall time through response
drain. Rates are serial calls divided by total corresponding time.
Wall rates for both include output and IPC. Percentiles use nearest
rank. The small number of independent worker pairs precludes tail
or throughput guarantees. All timings are single-host observations.

## Four-order builds

Each layout in the integrated job was built twice in opposite orders from
the just-generated and hashed input. File sizes include the dictionary
and manifest. Main and candidate V5 produced identical files across
all builds, including the second job.

| Layout | Whole store bytes | Bytes/triple | First triples/s | Second triples/s | Median triples/s |
|---|---:|---:|---:|---:|---:|
| Main V5 | 11,970,080 | 8.535 | 1,841,217 | 2,029,449 | 1,935,333 |
| Candidate V5 | 11,970,080 | 8.535 | 1,963,073 | 2,031,542 | 1,997,308 |
| Shared V5 | 11,546,665 | 8.233 | 1,907,175 | 1,691,505 | 1,799,340 |
| V6 | 5,411,891 | 3.859 | 2,049,655 | 2,048,287 | 2,048,971 |
| Shared V6 | 5,326,078 | 3.798 | 1,962,567 | 1,936,746 | 1,949,657 |

Shared V6 saved 85,813 bytes over V6 alone. Its median rate was below
both candidate V5 and independent V6. Every first-job build reported
176,291,840 B peak child RSS and 37,306,368 B peak sampled temporary
allocation. Even the separate verifier had the same peak RSS, so
this measure cannot distinguish builder memory. The 10 ms disk sampler
can miss shorter peaks. The second job built V5 only, one observation
each for main and candidate, with 176,336,896 B reported RSS and
37,306,368 B sampled temporary allocation.

## Joint panel

There are ten first calls and 70 repeat calls per row. Each latency cell
reports p50 / p95 / p99 in milliseconds. The maximum first call is both
p95 and p99. HWM is peak process high-water memory observed through
the repeats, in MiB. Off uses the integrated binary without the
experimental switches. The remaining candidate rows enable the same
integrated settings on their own layout.

| Interface and layout | First latency | First calls/s | Repeat latency | Repeat calls/s | HWM |
|---|---:|---:|---:|---:|---:|
| IDs main | 10.750 / 18.878 / 18.878 | 99.8 | 1.901 / 6.112 / 6.823 | 436.0 | 43.9 |
| IDs off | 10.876 / 26.330 / 26.330 | 94.2 | 2.038 / 5.828 / 6.601 | 436.7 | 41.5 |
| IDs V5 | 4.590 / 7.057 / 7.057 | 227.5 | 0.219 / 1.300 / 1.483 | 2,125.2 | 29.2 |
| IDs shared V5 | 9.603 / 12.615 / 12.615 | 104.6 | 0.229 / 5.234 / 5.339 | 599.6 | 27.2 |
| IDs V6 | 5.281 / 7.727 / 7.727 | 173.9 | 0.224 / 4.181 / 4.221 | 730.3 | 27.1 |
| IDs shared V6 | 7.825 / 9.902 / 9.902 | 129.8 | 0.213 / 5.116 / 5.194 | 597.6 | 26.9 |
| HTTP main | 17.858 / 38.091 / 38.091 | 52.2 | 3.491 / 7.011 / 8.066 | 303.0 | 68.2 |
| HTTP off | 17.320 / 36.681 / 36.681 | 53.6 | 3.328 / 7.222 / 7.458 | 302.7 | 70.1 |
| HTTP V5 | 5.940 / 35.781 / 35.781 | 77.5 | 1.337 / 2.684 / 3.168 | 729.2 | 56.1 |
| HTTP shared V5 | 11.265 / 48.012 / 48.012 | 53.5 | 1.315 / 6.846 / 7.128 | 372.9 | 52.2 |
| HTTP V6 | 8.756 / 36.415 / 36.415 | 69.8 | 1.204 / 5.508 / 5.912 | 434.2 | 51.9 |
| HTTP shared V6 | 9.449 / 43.280 / 43.280 | 60.1 | 1.369 / 6.735 / 7.616 | 371.0 | 52.2 |

Warm embedded wall rates including IPC were 399.6 calls/s on main,
1,606.5 on enabled V5, 648.4 on V6 and 540.0 on shared V6.
Enabled independent V5 beat main on every query in both temporal
orders, phases and interfaces. The effect is specific to this panel.
The other layouts lose direct execution on these keys.

## Reproduce the release

The public verifier needs Python 3.11 or later and no network. Run
from the repository root with a fresh destination.

```sh
p=bench/vldb/packed_study
raw=bench/results/vldb-packed-same-boot
python3 -B "$p/same_boot.py" "$raw" --details "$fresh"
python3 -B -m unittest discover -s "$p"
```

The two compressed streams are byte-preserving after decompression.
The packer validates the original seals and boot IDs and substitutes
a common pseudonym for the boot token only. The verifier checks
the public seals, source pins, binary identities and V5 inventories.
Each `*-profile.json` contains per-worker clocks, high-water memory
and incremental reads. `*-orders.json` retains every original contrast
with both order ratios. Supplements add adjacent integrated comparisons
and progressive cumulative ratios. CI replays both archives.

For a fresh experiment prepare separate clean checkouts at the three
source pins. Save their paths in `MAIN`, `INTEGRATED` and `PROGRESSIVE`,
and use fresh absolute directories `BIN` and `RUN`. The original
compilation jobs used a common target and refreshed tracked Rust
sources. This example isolates each release. The manifest records
the actual measured executables. Compare fresh runs using the generic
checkers, since the public seal verifier is for this capture only.

```sh
set -eu
export RAYON_NUM_THREADS=4
mkdir "$BIN" "$RUN"
build_release() {
  tree=$1
  out=$2
  mkdir "$out"
  (
    cd "$tree"
    export CARGO_TARGET_DIR="$out/target"
    cargo build --release --locked --features server --bin triplelight --example embedded_bench
    (cd bench/vldb/wdbench && cargo build --release --locked --features spool --bins)
    cp "$CARGO_TARGET_DIR/release/triplelight" "$CARGO_TARGET_DIR/release/wdbench-ids" "$out/"
  )
}
build_release "$MAIN" "$BIN/main"
build_release "$INTEGRATED" "$BIN/integrated"
build_release "$PROGRESSIVE" "$BIN/progressive"
run_study() {
  tree=$1
  arm=$2
  driver=$3
  checker=$4
  src="$tree/bench/vldb/packed_study"
  python3 -B "$src/$driver.py" "$BIN/main" "$BIN/$arm" "$RUN/$arm-work" "$RUN/$arm" \
    "$(git -C "$MAIN" rev-parse HEAD)" "$(git -C "$tree" rev-parse HEAD)"
  python3 -B "$src/$checker.py" "$RUN/$arm" > "$RUN/$arm.json"
}
run_study "$INTEGRATED" integrated compare check_comparison
run_study "$PROGRESSIVE" progressive progress_trial check_progress
```
