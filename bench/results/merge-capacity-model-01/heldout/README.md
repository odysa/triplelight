# Feature3 after types4 on the BI11 supplier workload

This public note summarizes the conditional model behind the [frozen Feature3 table](predictions.tsv). The [comparison](../README.md) reports what the two diagnostic sweeps actually recorded.

**Conditional, frozen diagnostic forecast.** Each arm, capacity and sweep starts a fresh persistent IDs process. OO requests types4 with Off. FO requests types4 with Fence. Both then issue Feature3 twice with Off. Only the prior policy changes. No benchmark, graph, timing or held-out observation enters this calculation.

The first Feature3 miss contrast should change sign between 162 and 163 MiB. The repeat should still incur fewer misses after FO at all three capacities. Each cell below gives shared decoded PSO hits / misses. For each target and repeat the model predicts reads = evictions = misses. Deltas are FO minus OO.

| MiB | Target OO | Target FO | Δ misses | Repeat OO | Repeat FO | Δ misses | Δ misses across all three |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 162 | 32 / 3,903 | 1,152 / 2,783 | −1,120 | 22 / 3,912 | 1,816 / 2,118 | −1,794 | −5,266 |
| 163 | 1,345 / 2,590 | 1,152 / 2,783 | +193 | 22 / 3,912 | 1,895 / 2,039 | −1,873 | −4,032 |
| 164 | 3,288 / 647 | 1,154 / 2,781 | +2,134 | 22 / 3,912 | 2,022 / 1,912 | −2,000 | −2,218 |

The prior alone predicts 2,877 / 6,921 for OO and 2,855 / 4,569 for FO at all capacities. [The prediction table](predictions.tsv) freezes 120 rows, SHA-256 `11c1dd95a1befa7cb25b823fde758f7268cd2bbc938d572db6dd7888e85ea2e6`. Compare by phase, cache_mb, panel, role and metric in diagnostics.tsv, restricted to heldout and these four metrics. Score exact OO, FO and FO_minus_OO integers separately for each sweep, including zeros and sums. Flag any missing, duplicate, extra or unequal cells. The primary check is individual requests. No refitting, alternate path substitution or tolerance. Diagnostic agreement is independent of correctness and timing gates. The logical layout does not determine compressed lengths, so byte counts, physical I/O and latency are outside this forecast.

## Why the terminal join changes

The held-out query substitutes `ex:Feature3` for the sole `ex:Feature7` in the earlier Feature7 template. SHA-256 of the 464 raw bytes is `b967637c0301a3d4b3add0ece99fec975287a7e8471d0b04819ef82e931ab6ab`.

1. In `bench/vldb/workload.py:6–70`, BI11 gives 880,000 products, 11,000 makers and 110,000 reviewers. The feature set per product p consists of p, 7p+3 and 13p+11 modulo 40 after deduplication. Feature3 selects residues 0, 3 and 24, giving 66,000 distinct products. The maker is (7p+1) mod 11,000. The expected groups in lexical order are CH, DE and GB with 22,000 products and 275 makers apiece.
2. The inner POS scan emits increasing product IDs. The projections preserve each binding. In `triplelight-exec/src/bgp/mod.rs:352–454` producer qualifies for an ordered PSO merge because 880,000 ≤ 20 × 66,000. It runs in eight chunks of 8,192 and one of 464. The Off diagnostic should report one completed PSO merge and zero fence counts. It cannot identify those nine chunks or the terminal operator on its own (`bgp/scan/merge_sip.rs:197–224`).
3. The modeled maker keys have 7,636 descents. Ordered merge therefore declines. Sort-merge excludes whole-table hash cases. Before GROUP BY there are **66,000 input rows**, even though they contain only 825 distinct makers. The 121,000 country rows fit both the 2 × 66,000 and 2²⁴ limits. The caller builds a hash table with a full PSO country scan before expanding the input rows in memory (`bgp/mod.rs:137–142,632–671,723–728`). Feature7 has just 44,000 inputs and follows a sorted cursor path.
4. The prior types4 keeps products with floor(p/1,000) mod 80 in {0,20,40,60}. The PSO type scan yields 44,000 survivors after filtering. The producer merge qualifies at equality. Its six fenced chunks select 1,091 of 3,443 blocks, 1,086 distinct, with 176 fence equalities. Country exceeds 2 × 44,000. There is no pushed range. With 682 descents within the 687 allowance, the cursor retains input order.

## Cache assumptions and checks

Under the model, the standard four-order RDFIDX05 layout uses decimal IRI tails, with digit extensions before the closing angle bracket. Zero-based PSO rows begin at 35,200,000 for type, 36,080,080 for country and 53,801,080 for producer. Each ordinary producer chunk probes the lower subject and predicate bounds, then materializes batches of 4,096 rows through the first row above the inclusive high subject or predicate end. The hash scan reads full batches from the first country row, clipping the last. See `triplelight-storage/src/disk_snapshot/mod.rs:315–370,829–837,897–936`.

Assume one caller and one Rayon worker processing ascending chunks with separate eight-entry triple memos, a 1 GiB request budget, no functional-column or packed-tail shortcut, no PSO startup reads, no clears and one complete traced read per miss. Each POS seed replaces the caller memo. The hash scan runs on the caller, preserving the worker's last producer frames into the repeat. Memo hits swap with slot zero and bypass shared counters and reference bits. A memo miss shifts entries down and inserts at zero. The shared second-chance CLOCK sets a reference bit on each hit and insert, clearing and skipping referenced victims. Shard = block ID mod 16. Slots per shard = floor(MiB × 2²⁰ / (8 × 16 × 256 × 24)), yielding 216, 217 or 218. See `disk_index/mod.rs:462–470,707–710,769–876,984–1021,1052–1086`.

[Geometry](geometry.json) hashes normalized decimal block IDs with trailing line feeds. Each modeled Feature3 touches 4,232 frames before memo suppression, split across two producer bounds, 3,725 producer visits, two country bounds and 503 country visits. This covers 3,438 distinct producer blocks and 474 country blocks. After memo suppression [simulated stage counts](stages.tsv) total 3,935 shared references on target and 3,934 on repeat. All shards are full after the prior.

[Miss partitions](partition.tsv) separate initially absent blocks, initially resident blocks later missed and extra reloads. At 162 MiB, OO starts with 3,456 useful blocks but misses 3,447 of them. FO starts with just 1,131 and misses two of those. At 164 MiB the OO target loses only 217 initially resident blocks. On repeat both arms start with 3,488 useful blocks, yet their replacement order and bits differ. Aggregate counters alone cannot prove the particular victim history.

[Sensitivity deltas](sensitivity.tsv) list only changed cells. Forcing the sorted cursor would subtract 429 target misses throughout and give four OO repeat misses at 164 MiB versus the primary 3,912. Resetting the worker memo adds one repeat hit. Sharing a single memo adds one target miss in 163 OO. Extra SPO estimate pressure and immediately repeating caller country bounds leave the scored counts unchanged.

## Reproduction

Use [the parent verifier](../verify.py) with the two public sibling packets. The retained [engine file hashes](source.sha256) and [earlier protocol hashes](protocol.sha256) document the inputs used to derive the model. The original query text is identified by the experiment's [kit inventory](../record/kit.sha256). Source paths above are relative to the original tree, with the crate paths under `crates/`.

The [public checks](checks.py) compare the primary normalized streams and arm totals with the [reference forecast](../../merge-forecast-01/frozen/forecast.py), extended with the full country scan. The separate implementation counts decimal ranks by length, computes batch endpoints arithmetically and replaces the queue with fixed circular slots. Short exhaustive schedules check CLOCK flags after every reference. The original local instructions and tests are represented by their [committed hashes](commitment.sha256). Verification can run without the original source checkout or protocol directory.
