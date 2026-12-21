# Physical controls for ordered POS

**Physical order alone eliminated 3,991 primary read boundaries**
in the long-key synthetic V6 scan model. It preserved the shared
file size, every payload checksum and every decoded rank. Across
all keys, however, unpriced sharing on that same graph requested
13,079,808 extra donor bytes. Keeping a smaller subset reduced that
to 186,368 bytes. The priced plan rejected sharing in nine of 24
cells. These are byte and work comparisons on a shared Darwin host.
The measurements do not establish a latency or ingestion win.

[Raw receipts](../bench/results/vldb-pos-order-v1), the
[builder and protocol](pos-ordered.md) and the
[bound, exact oracle and counterexample](pos-order-bound.md)
are separate. The experiment was motivated by the sparse POS loss
on the earlier GCP gap trial. The synthetic independent and shared
controls reproduced all six permanent file hashes on each layout.

## Design and scope

A single ARM64 Darwin 27.0.0 boot on 2026-12-21 ran
[5b40ae90](https://github.com/odysa/triplelight/commit/5b40ae905eef961b4dbcee5cfb9d0ba921b8ce25),
based on `7bac01f9`. The archived driver revision is `005a2a8b`.
The late interval checker leaves the capture unchanged. Builds used
one Rayon thread, one external loader, 128 MiB and four orders.
Each arm got a fresh directory and native verification.

```mermaid
flowchart LR
    subgraph Before
        S[Source] --> I[Independent sort]
        S --> A[Immediate scatter]
    end
    subgraph After
        S --> T[One checked rank assignment]
        T --> L[Local only]
        T --> U[Every eligible interval]
        T --> W[Weighted interval subset]
        L & U & W --> P[Scatter vs logical placement]
        U --> R[Forced second pass]
        P & R --> C[Ordered payload and row audit]
        C --> D[Exact oracle and primary bound]
        C --> Q[Embedded, HTTP and diagnostic checks]
    end
```

The [plan](../bench/vldb/packed_study/pos_plan.py) freezes eleven arms
per panel. Independent and immediate are existing controls. Local only
and unpriced projection each appear in scatter and logical order. A
forced replay must reproduce the staged ordered file exactly. Two
price pairs each use the same tentative references in both physical
orders. Vetoed plans produce independent files. The program charges
the input and rejects changed graphs, dictionaries, other indexes,
unplanned references, payload drift and unexplained cost differences.

All 66 builds passed. The Python decoder checked every logical POS
frame of each actual candidate against independent POS, each inline
encoding against its original bytes and each reference against its
original donor descriptor. It captured prefix degrees and anonymized
rank costs. The original graph and upstream query texts are absent.
The synthetic V5 and V6 workers each ran ten questions twice on all
eleven stores, both with the cursor and the direct reader, plus a
separate direct diagnostic. All 880 embedded ID calls, 880 loopback
HTTP calls and 440 diagnostics agreed with the arithmetic and graph
enumeration oracles. The traces for immediate, planned scatter,
ordered and replayed payloads matched on all reported logical counts.
These worker clocks were collected with uncontrolled OS residency
and concurrent unrelated local work. They are retained for audit
only. There are no SP²Bench or YAGO query-time claims.

## Separating placement and references

A long scan reads each (P,O) prefix with at least 512 rows once.
Count adjacent requested extents up to 256 KiB, and distinct 4 KiB
pages separately inside each prefix. Below, each cell is extents /
summed pages for **primary POS payloads**. The independent and local
scatter bodies have identical logical encodings. The final two
columns have identical logical encodings and identical references.
Cold device reads and startup may differ from these modeled charges.

| Panel | Long keys | Independent | Local scatter | All references, scatter | All references, ordered |
|---|---:|---:|---:|---:|---:|
| Synthetic V5 | 11 | 14 / 406 | 4,003 / 2,003 | 4,002 / 1,918 | 13 / 320 |
| Synthetic V6 | 11 | 11 / 110 | 4,002 / 580 | 4,002 / 564 | 11 / 94 |
| SP² V6 | 28 | 28 / 49 | 32 / 50 | 32 / 41 | 28 / 35 |
| Citations V6 | 18 | 18 / 27 | 18 / 27 | 18 / 18 | 18 / 18 |
| Ontology V6 | 0 | — | — | — | — |
| YAGO compact V6 | 12 | 12 / 21 | 18 / 27 | 18 / 20 | 12 / 17 |

The local control shows that fragmented physical order alone suffices
for the synthetic extent increase. Citations has one predicate, so the
same ordering already arises during scatter. There is no long-key
evidence on the ontology graph.

## Accounting for every key

For one whole scan per nonempty key, even a short request touching a
descriptor pays for the complete associated donor interval. Every
overlap pays again. The saved bytes are permanent increments relative
to the independent same-codec store, including a check on all other
files. The following uses every eligible descriptor in logical order.

| Panel | Keys | Independent store B | Saved B | References | Donor requests | Donor B |
|---|---:|---:|---:|---:|---:|---:|
| Synthetic V5 | 52,443 | 11,970,080 | 423,415 | 1,483 | 53,504 | 13,678,080 |
| Synthetic V6 | 52,443 | 5,411,891 | 85,813 | 1,483 | 53,504 | 13,079,808 |
| SP² V6 | 504,415 | 17,788,846 | 246,737 | 1,748 | 76,154 | 57,744,584 |
| Citations V6 | 23,180 | 3,266,634 | 694,633 | 1,379 | 24,465 | 13,366,104 |
| Ontology V6 | 24,252 | 994,279 | 15,970 | 28 | 985 | 1,280,352 |
| YAGO compact V6 | 143,756 | 8,052,742 | 61,041 | 114 | 13,688 | 17,791,799 |

The next table uses the ordered policy. For each fixed (q,c) pair it
shows permanent bytes saved, accepted references and complete donor
bytes requested for one scan of every key. The first pair prices
100 scans per thousand at 256 bytes per call, the second 1,000 at 64.
Neither price is calibrated to a particular device.

| Panel | (100,256) saved / refs / donor B | (1000,64) saved / refs / donor B |
|---|---:|---:|
| Synthetic V5 | 350,587 / 1,279 / 757,248 | 73,180 / 204 / 12,785,388 |
| Synthetic V6 | 65,005 / 1,279 / 186,368 | 0 / 0 / 0 |
| SP² V6 | 115,590 / 1,096 / 335,625 | 751 / 3 / 1,221 |
| Citations V6 | 388,380 / 796 / 4,840,926 | 49,780 / 150 / 147,290 |
| Ontology V6 | 1,769 / 4 / 13,553 | 0 / 0 / 0 |
| YAGO compact V6 | 11,761 / 33 / 40,461 | 0 / 0 / 0 |

On synthetic V5 the second policy accepted fewer references yet
requested far more donor bytes. Those descriptors touch many keys
and also displace larger local payloads for each key. The policy
prices the difference, including primary traffic and calls. Neither
reference count nor raw donor bytes alone is a safe decision statistic.

The synthetic V6 (100,256) experiment exhibits a placement reversal.
The tentative references save 65,005 permanent bytes. In units of
one byte after dividing the scaled objective by 1,000, independent
POS costs 2,468,665.7. Scatter costs 2,550,748.1 and ordered placement
2,448,552.9. The extra 3,992 primary calls cost exactly 102,195.2.
Scatter vetoes the same reference selection that succeeds in logical
order. The ontology at (100,256) and SP² at (1000,64) show the same
sign change. On SP² that accepted plan saves just 89 modeled bytes.

The complete 24-cell priced grid retained six scatter and nine ordered
layouts. Nine reverted to the ordinary independent store. Every choice
matched the optimal objective for its own placement with independent
fallback. The a posteriori lower and upper bounds coincided without
dynamic programming in 21 cells. The three unresolved certificates
were synthetic V5. This does not prove universal optimality. The
additional [constructed witness](pos-order-bound.md) disproves it.

## Resources and limitations

The largest observed process RSS was 72,351,744 bytes, and the largest
temporary allocation sample was 81,252,352 bytes on SP². The 10 ms
sampler can miss peaks. The largest requested staging allowance was
33,810,909 bytes for either synthetic encoding. The V6 shared body
itself used 345,480 bytes. The forced replay used zero staged bytes
and reproduced its file. These runs do not exercise a billion-row
workspace limit, saturation or long-lived cache behavior. A veto
still pays the full plan and an independent sort. The source file
inventory and fixed-control repetitions establish reproducible
bytes. Builder speed remains untested here.

## Reproduction

```sh
p=bench/vldb/packed_study
python3 -B "$p/pos_release.py" bench/results/vldb-pos-order-v1 --details "$NEW_DIR"
python3 -B -m unittest discover -s "$p"
```

The offline replay checks the decompressed raw hashes, re-enumerates
fixture answers, reconstructs every control, calculates the cost bound
and solves the exact oracle. Regenerating the independent row and file
evidence requires a fresh build. In a clean checkout of `5b40ae90`,
use Rust 1.100.0 and a fresh `RELEASE` directory. The driver runs from
a checkout containing this evidence release.

```sh
cargo build --locked --release --manifest-path bench/vldb/wdbench/Cargo.toml --bin wdbench-ids
cargo build --locked --release --features server --bin triplelight
cp bench/vldb/wdbench/target/release/wdbench-ids target/release/triplelight "$RELEASE/"
git rev-parse HEAD >"$RELEASE/revision"
```

Use [the fixture generator](../bench/vldb/packed_study/fixture.py) via
`packed_tail.prepare(path, 262144, True)`, the [SP² graph recipe](../bench/vldb/sp2/README.md),
[citations and ontology projections](../bench/vldb/unified/graphs.py)
and the [YAGO compact recipe](../bench/vldb/yago/README.md). The
[panel definitions](../bench/vldb/packed_study/pos_plan.py) require
the exact resulting source SHA-256 before opening a build. Set
`GRAPH` to synthetic, sp2, citations, ontology or compact and `CODEC`
to v6, adding a separate synthetic v5 pass. Use fresh paths each time.

```sh
python3 -B "$p/pos_trial.py" "$RELEASE" "$SOURCE" "$WORK" "$LOG" "$GRAPH" "$CODEC"
python3 -B "$p/check_pos.py" "$LOG" "$GRAPH" "$CODEC"
python3 -B "$p/pos_tie.py" "$RELEASE" "$OTHER_WORK"
```

The private runs used a common Cargo target directory and separately
copied both binary outputs. With `CARGO_TARGET_DIR` set, take both
executables from its `release` subdirectory.
