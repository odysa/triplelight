# Projected adjacency and search policy on one GCP boot

**The smaller image is the strongest result.** On 177,152 synthetic triples
the combined layout reduced physical storage from 8.911 to 6.005 bytes per
triple, including dictionary and manifest. Holding that layout and the
meeting schedule fixed, carrying an explicitly projected ID lane changed
warm timings by only a few percent and the direction reversed between
blocks on **both** interfaces. These results do not justify enabling the
reader by default.

The [complete tables](../bench/results/crj-projection/report.md) retain
failures, case names, rates, worker high-water memory, p50/p95/p99, paired
ratios, scheduler time and charged work. The [lossless
ledger](../bench/results/crj-projection/ledger.json.gz) contains every
attempt, instrumented dispatch, job receipt and execution-site checksum.
This study uses synthetic queries only. The held set was already visible
during research. It supplies a replay population without a generalization
claim. WDBench, larger stores and comparisons to other systems require
separate experiments.

## Controls and architecture

The measured candidate resides at
`b7ce0ab2cc8c7d0e78b462b85eaecebd4783a729`
(`codex/vldb-crj-project-measured`). Its pinned main comparison was
`3277b5eb5cfcefe8a07dbd938090fbd392db7e01`. Later changes to main are
outside this comparison. The candidate joins the packed storage reader,
POS sharing with OSP, adaptive encoding, a projected lane API and native
root-cover and matching controls. This evidence change only adds offline
verification. It neither switches the current runtime to that candidate
nor changes query defaults.

```mermaid
flowchart LR
  subgraph Before
    Q1[Query and graph] --> D1[Frozen campaign driver]
    D1 --> S1[Per-job summaries]
    D1 --> R1[Original worker receipts]
  end
  subgraph After
    R1 --> A[Digest-pinned archive]
    A --> V[Independent registration and trial checks]
    G[Regenerated fixed points and unit-cost cuts] --> V
    V --> C[Interface and layout agreement]
    C --> M[Matched timings and all refusals]
  end
```

Logical search buys one event per edge and one per exhausted adjacency
list. The physical ablation changes how the next event is obtained. The
control pays for a seek, while a continuation can advance in a retained
frame. Where admissible, the projected reader checks the source,
decodes one ordered ID lane from an adaptive frame or from the OSP
donor of a shared POS reference, and carries the lane between steps.
Unsupported blocks take the ordinary path. An accepted lane proves
neither reachability nor an additional paid event. Each candidate must
retain its control's demand digest, logical event totals and typed bag.
For root-cover and matched controls it must also retain matching and
opened-role counts. The verifier derives those counts separately with
unit-capacity minimum cuts over active demand pairs.

## Experimental units

One Linux x86-64 boot, one pinned CPU, one Rayon thread, 128 MiB cache,
30 s request limit and fresh workers per start. The archive pins the four
worker hashes, boot digest, placement, limits, every graph and query hash,
and every store member. The driver rechecked the snapshot files at
completion. Both interfaces received identical work in the diagnostics,
after excluding clock fields. Warm trials disabled diagnostics. IDs
measures the embedded Rust worker and HTTP uses the server. Percentiles
use their respective request clocks. Serial throughput divides successes
by all timed worker wall seconds.

* The search panel uses four fixture sets, a separate 1 MiB held replay,
  and 54 held cases for warm timing. Each of two mirrored blocks gives
  each policy two fresh starts. Each start has one warmup and two timed
  calls per case.
* The physical panel uses 36 cases on four layouts. Each mirrored block
  again has two starts per arm, now with three timed calls after warmup.
  Diagnostic runs use 1 and 32 MiB. An additional combined-layout panel
  crosses three search policies with two readers, at 32 MiB, with
  instrumentation only.
* The cache panel uses a single registered miss, `woven-miss-16384`.
  Before each worker launch the driver requests eviction of the store
  files and checks residency. Only zero-resident starts and a repeat
  served by the same worker qualify. Startup is timed separately.
  Metadata, executable pages and host caches can remain warm.

Of **65,756** calls including warmups, diagnostics and first requests,
**65,436** returned the independent typed fingerprint. The remaining
**320** hit memory limits, all in the 1 MiB frame diagnostics. Per
surface and layout, main and the disabled candidate each lost six cases.
Each of the other seven arms lost four. A dispatch refusal may still
return an exact result through fallback. Both counts are reported.
There were no timeouts or answer mismatches. Failures can occur before
a typed result is available and cannot certify answer equivalence.

## Layout and physical reader

The following builds used one external builder and a 256 MiB requested
build budget. Each variant was built once, in fixed order, then checked
with `triplelight verify`. Every build reported the same high-water RSS
of 123,060,224 B and sampled peak temporary space of 11,636,736 B.
The former may reflect inherited process high water, and the 5 ms
scratch sampler can miss short peaks. Neither establishes equal
instantaneous resource use.

| Build | Store bytes | B/triple | Triples/s |
|---|---:|---:|---:|
| Main V5 | 1,578,548 | 8.911 | 631,062 |
| Candidate V5 | 1,578,548 | 8.911 | 771,061 |
| Adaptive only | 1,100,220 | 6.211 | 795,632 |
| Shared only | 1,380,848 | 7.795 | 784,403 |
| Combined | 1,063,712 | 6.005 | 808,111 |

Main and candidate V5 files match byte-for-byte. Combining the formats
saves a further 36,508 B over adaptive alone. The single build per format
and fixed order leave ingestion speed unresolved.

For each surface on the combined layout, unframed meeting used 577,608
seeks for 577,608 events. With continuation the same work required 211,113
seeks and 366,495 advances. Projecting without carrying the lane tried
3,726 reads, including 126 declines. With carry, 1,298 reads split into
711 shared donor and 587 gap-coded lanes, with zero declines. No plain
adaptive projection was exercised in that cell. Charged peak operator
memory grew from 1,705,288 to 1,728,276 bytes. The same reader also
preserved work under matching-first, forward-tied cover and reverse-tied
cover. Their accepted shared/gap lane counts were 711/587, 711/0 and
316/395, respectively.

For each case and block divide the left median by the right median,
pooling its two mirrored starts. Ratios below one favor the left arm.
Entries report geometric means and counts of slower right-hand
case-blocks among 72. Fixed layout means combined.

| Left → right | IDs block 0 / 1 | Losses | HTTP block 0 / 1 | Losses |
|---|---:|---:|---:|---:|
| Main → projected carry | 2.361 / 2.521 | 30 | 2.286 / 2.254 | 28 |
| Candidate carry → projected carry | 0.976 / 1.039 | 31 | 1.024 / 0.982 | 40 |
| V5 → combined, projected carry fixed | 1.042 / 1.120 | 15 | 1.092 / 1.058 | 11 |

The first contrast changes search, cursor and worker together. Only the
second isolates the extra projection. Its p99 improved from 5.924 to
5.748 ms for IDs and 7.510 to 6.697 ms over HTTP, but HTTP median latency
rose from 1.656 to 1.734 ms and observed worker RSS rose from 45,989,888
to 54,349,824 B. Its worst HTTP block ratio was 0.856. Cross-layout
ratios also include run-order effects because layouts ran sequentially.
The blocks are repeated observations on one machine.

On the cold miss, all four positions per arm qualified. In the combined
layout, projected carry took 8.327 ms for the first request and 6.098 ms
for its repeat on IDs. Main took 6.738 and 4.265 ms. HTTP gave 9.582 and
6.611 ms versus 7.074 and 5.411 ms on main. These are medians of request
wall times. A single deliberately selected miss cannot characterize a
cold workload.

## Cover cost and certificate cost

On the 48 eligible held decisions per interface at 32 MiB, paired search
spent 500,136 events, meeting 149,682, matching-first 151,152 and each
minimum-root cover 17,191,371. One dense case accounts for 16,777,216
cover events. For this family the exact unrestricted meeting-prefix
price is `2n+2`, while the minimum-root cover incurs `n³`. At `n=256`
meeting paid 516 against the optimum 514. The [derivation and model
limits](crj-native-cover.md) explain why minimizing opened roles alone
can be arbitrarily costly. The replay reports exact ratios only where
that price applies. Held HTTP p99 increased from 188.462 ms under meeting
to 1,058.530 ms under forward-tied cover. Matching-first reached
192.380 ms. A small change in aggregate events does not imply a uniform
latency gain.

## Reproduction

Verify the published bytes without a compiler, network or VM from this
checkout with Python 3.11 or newer.

```sh
python3 -B -m unittest discover -s bench/vldb/crj -p test_project_ledger.py
python3 -B bench/vldb/crj/project_report.py bench/results/crj-projection/ledger.json.gz |
  cmp - bench/results/crj-projection/report.md
```

The archive expands into a JSON map of relative path to exact text.
The verifier checks its digest, all 467 execution-site file hashes,
the independent registration, 46 trial schedules, starts, call order,
conditional outcomes, typed bags, logs, logical work, build accounting
and cross-surface equality. The original transport tarball had SHA-256
`f031b75274918779353128c9e8137149d1de47014aeee860d36788e7eecee00d`.
Its filesystem metadata is omitted in the portable receipt.

To run a new Linux experiment, check out each source pin in a separate
directory and build each with an independent absolute `CARGO_TARGET_DIR`.

```sh
cargo build --locked --release --features server --bin triplelight --example embedded_bench
(cd bench/vldb/wdbench && cargo build --release --locked --features spool --bins)
```

Set `MAIN` and `CANDIDATE` to their respective release directories.
From the measured candidate checkout run the original driver with
`CPU` set to one allowed CPU and `WORK` and `RESULTS` to unused paths.

```sh
RAYON_NUM_THREADS=1 taskset -c "$CPU" python3 -Bu bench/vldb/crj/project_matrix.py \
  "$MAIN" "$CANDIDATE" "$WORK" "$RESULTS" \
  3277b5eb5cfcefe8a07dbd938090fbd392db7e01 \
  b7ce0ab2cc8c7d0e78b462b85eaecebd4783a729
```

The driver emits its own campaign and completion records. A fresh run
has different timing, machine and worker receipts. The published verifier
deliberately rejects replacing the frozen archive with a new measurement.
