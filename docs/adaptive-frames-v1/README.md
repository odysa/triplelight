# Adaptive triple frames, local pilot

The [format and reproduction guide](../../bench/vldb/adaptive_frames.md)
describes the encoder, decoding argument, ablations and checks. These are
development measurements on an Apple M1 Max running macOS 27.0, Rust 1.100.0,
release profile. The host was shared. Use these data for correctness,
storage and hypothesis selection. End-to-end latency and throughput claims
require isolated paired runs.

## Stratified frame experiment

[Source identities](sources.json) cover LUBM-100 (13,409,395 triples),
BSBM (100,000,748) and WDBench (1,253,567,798). The executable sampled
1,024 full frames per permutation on each store, seeded at 44. No partial
last block was sampled. Each arm decoded the same 1,048,576 ordered rows
per store across the four indexes and checked them against the originals.
These are **sampled index bytes per triple**, including the 36-byte directory
entry per block. The term dictionary, manifest and fixed file envelope are
excluded. To reproduce the table, sum one round's four byte totals and
divide by 262,144. Across all eight rounds the sizes were deterministic.

| Store | V5 | Gap | Dictionary | Both | Reduction |
| --- | ---: | ---: | ---: | ---: | ---: |
| LUBM-100 | 13.3405 | 10.7080 | 10.2908 | 7.8234 | 41.36% |
| BSBM | 15.1542 | 12.4620 | 11.8483 | 9.5222 | 37.16% |
| WDBench | 18.7139 | 16.6271 | 16.7552 | 15.1073 | 19.27% |

[Raw timings](frames.csv) contain all 384 observations. The table below
uses the median of the eight per-round sums across the four permutations,
divided by 4,096 frames. Each cell gives **encoding / decoding ns per frame**.
V5 includes the grouped packer and bounded window extraction in this binary.
The adaptive policy costs more CPU than this control on all three datasets.
Both comparisons matter because reduced I/O may offset that cost on a cold
scan while a memory-resident query may see the CPU penalty directly.

| Store | V5 | Gap | Dictionary | Both |
| --- | ---: | ---: | ---: | ---: |
| LUBM-100 | 1007 / 572 | 1186 / 686 | 1272 / 678 | 1715 / 745 |
| BSBM | 1026 / 559 | 1246 / 662 | 1072 / 637 | 1562 / 682 |
| WDBench | 1069 / 603 | 1248 / 705 | 1232 / 695 | 1689 / 765 |

## Whole-store parity pilot

The [32 build records](builds.jsonl) contain executable and source hashes,
all file hashes and byte counts, build and native verification times, peak
RSS, a 5 ms sample of peak temporary and total allocated file bytes and the
independent Python reader's comparison receipts. The first BSBM control was
unusually slow and remains in the data. The runs used a fixed order with a
single build per arm, which precludes a speedup inference. A 5 ms sample can
miss short disk peaks.

Each input has 65,537 distinct triples, including a one-row final frame.
The first two inputs are fixed prefixes of local **synthetic** benchmark
files, separate from the large stores above. Their exact SHA-256 digests
are in the records. The last two use the repository's deterministic
generator.

```sh
head -n 65537 "$SYNTHETIC/bsbm.nt" > bsbm.nt
head -n 65537 "$SYNTHETIC/lubm.nt" > lubm.nt
python3 bench/vldb/build_ordered.py grid.nt --pattern sparse-predicates --predicates 17 --rows 65537
python3 bench/vldb/build_ordered.py single.nt --pattern random --rows 65537
```

The binary used storage commit `91637c0e` and the independent verifier
used `0e172da8`. Set `RAYON_NUM_THREADS=2`. For each input, run the arms
in the following order with separate directories and the environment values
given by the records' `share` and `adaptive` fields. Use the flags
`--build-external --parallel-load=1 --build-memory-mb=64`. The local pilot
used the build, controls and space-monitoring functions in the layout trials
harness at `53e43980`. Run `verify` for every store and compare it to its
V5 control with `verify_frames.py` in full mode. All 32 stores passed,
including equality of 8,388,736 ordered rows across the four permutations
and exact dictionary equality within each input.

| Arm | BSBM prefix | LUBM prefix | Sparse grid | Single predicate |
| --- | ---: | ---: | ---: | ---: |
| V5 | 9.929 | 18.007 | 21.082 | 5.785 |
| Gap | 7.430 | 13.132 | 19.102 | 2.192 |
| Dictionary | 9.553 | 16.027 | 18.613 | 5.785 |
| Both | 7.066 | 11.160 | 16.633 | 2.192 |
| Transpose | 9.929 | 18.007 | 21.082 | 5.785 |
| Share | 8.248 | 16.103 | 21.082 | 4.642 |
| Both + transpose | 7.066 | 11.160 | 16.633 | 2.192 |
| Both + share | 6.235 | 10.821 | 16.633 | 1.884 |

These are **complete store bytes per triple**. Transposing without borrowing
frames changes physical order and costs the same space as its corresponding
control. Sharing brought no additional storage benefit on the sparse grid.
Local dictionaries alone brought no benefit on the single-predicate grid.
No one encoding wins on all columns.

## Failure found outside the pilot

A named-graph regression reproduced with `TL_SHARED_POS=share TL_ADAPTIVE=all`
on `0e172da8`. The storage test `dataset_base_matches_its_source_and_a_row_model`
failed while opening the manifest with `UnexpectedEof`. The triple projection
had removed the named-graph GPOS job too. The correction applies the
projection exclusion only to the default graph's triple jobs. The local
pilot stores above have no named graphs.

## Follow-up on interrupted predicate runs

The independent census command `python3 bench/vldb/pos_intervals.py STORE`
selects 1,024 stratified POS frames from the original V5 index. For each
homogeneous predicate whose endpoints fall in one or two OSP frames it
checks that stable filtering yields exactly the POS rows. The percentages
below are potential **POS payload** savings. They use the original POS
payload as denominator and exclude its unchanged directory. The final
column compares source frame bytes plus 24-byte descriptors against local
payload bytes for the interrupted subset alone.

| Store | Contiguous blocks | Interrupted blocks | Contiguous saving | Additional saving | Interrupted read ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| [LUBM-100](intervals-lubm.json) | 525 | 165 | 43.13% | 12.78% | 2.32× |
| [BSBM](intervals-bsbm.json) | 555 | 66 | 46.11% | 8.51% | 2.13× |
| [WDBench](intervals-wd.json) | 397 | 339 | 31.62% | 31.99% | 2.53× |

Commit `41a88c1d` enables `TL_SHARED_POS=filter` as a separate experiment.
The [30 additional builds](filtered-builds.jsonl) repeat the four small
inputs and add a 65,537-row interleaving control. Its construction is
deterministic.

```python
with open("interleaved.nt", "w") as stream:
    for i in range(65537):
        p = 2 if i % 8 == 0 else 1
        stream.write(f"<urn:s{i:05}> <urn:p{p}> <urn:o{i // 4096:02}> .\n")
```

The release [POS probe](../../examples/pos_projection_probe.rs) ran in
the order V5, adaptive, contiguous sharing, filtered sharing, adaptive
with contiguous sharing, adaptive with filtered sharing. All 30 native
verifications and complete Python comparisons passed. All 60 POS scan
digests agreed within inputs. [Read traces](reads.csv) include one pass
from an empty decoded cache and a second pass with zero payload reads on
these small stores. Operating-system cache state was uncontrolled.

| Interleaving control | Complete store B | POS file B | First scan POS + OSP bytes |
| --- | ---: | ---: | ---: |
| V5 | 665,838 | 92,023 | 82,715 |
| Adaptive | 494,574 | 34,935 | 25,627 |
| Contiguous | 665,833 | 92,018 | 82,737 |
| Filtered | 600,649 | 26,834 | 158,673 |
| Adaptive + contiguous | 494,569 | 34,930 | 25,649 |
| Adaptive + filtered | 479,337 | 19,698 | 51,633 |

Filtering reduced POS storage by 43.6% relative to adaptive contiguous
sharing but doubled application-requested bytes on the first scan.
The other four pilot inputs had no additional space savings over contiguous
sharing. The layout stays experimental.

Two tests initially failed when the entire RDF 1.2 storage suite was run
with both experimental writers enabled. A compatibility fixture required
V5 even when the selected writer emitted V6. A permutation corruption
fixture changed a referenced OSP frame and hit the shared checksum before
its intended logical consistency check. The compatibility test now checks
the exact version requested. The corruption test first materializes the
same POS contents independently, leaving the original logical rejection
assertion intact. The projection tests separately exercise stale donors.

## Pricing complete and partial donors

Commit `00898dcb` adds two optional policies. The [format guide](../../bench/vldb/adaptive_frames.md)
gives their cost, proof, limitations and replay commands. The
[raw per-frame choices](price-sample.csv.gz) and
[aggregate counts](price-summary.csv) cover 1,024 POS frames selected with
the same seed and strata as the interval census above. For each codec
the replay re-encoded the unique endpoint frames and verified all 12
policy/rate combinations against the actual POS rows. The compressed CSV
contains 73,728 such choices and 6,144 local controls. File offsets in the
temporary OSP sample differ from the original file, but the source frame
lengths and checksums used for each alternative are exact. Eligibility
uses the original interval boundaries. This experiment samples an existing
billion-triple store. It does not rebuild that store in alternate formats.

At one expected decoded-cache miss per POS frame, `budget` chooses between
local and complete references. `balance` also admits a single borrowed
endpoint. Each table cell gives **stored POS bytes / requested POS + OSP
bytes** across the selected frames, excluding the unchanged directory.
The rightmost column counts partial donors selected from spans too wide
for a complete reference.

| Source | Codec | Local | Budget | Balance | Partial donors | Of which wide |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| LUBM-100 | V5 | 572,288 / 572,288 | 487,955 / 628,614 | 318,122 / 676,990 | 669 | 139 |
| BSBM | V5 | 599,200 / 599,200 | 481,871 / 684,351 | 356,093 / 679,294 | 583 | 14 |
| WDBench | V5 | 955,776 / 955,776 | 777,392 / 1,087,497 | 569,136 / 1,103,202 | 547 | 17 |
| LUBM-100 | Adaptive | 319,490 / 319,490 | 312,227 / 324,355 | 235,492 / 364,450 | 279 | 63 |
| BSBM | Adaptive | 384,099 / 384,099 | 379,821 / 387,469 | 268,154 / 442,137 | 387 | 8 |
| WDBench | Adaptive | 773,182 / 773,182 | 737,946 / 804,414 | 466,739 / 902,313 | 553 | 13 |

On BSBM V5 the partial policy improves both dimensions relative to the
complete-reference control. On the other five combinations the extra
storage reduction costs more requested bytes. Every selected frame obeyed
the expected monotonicity in price, and every `balance` choice matched or
improved the objective of `budget` at the same price.

On WDBench the adaptive local POS payload is 773,182 bytes. Taking every
complete reference stores 289,789 bytes and requests 1,338,343 bytes. A
rate of 250 in the partial policy improves both of these totals. A higher
price makes the trade-off milder. The table reports the whole sweep, using
the adaptive local payload as denominator.

| Reads per 1,000 | Stored bytes | Requested bytes | Space reduction | Extra requested bytes |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 245,593 | 1,535,261 | 68.24% | 98.56% |
| 250 | 280,454 | 1,237,631 | 63.73% | 60.07% |
| 500 | 337,369 | 1,078,628 | 56.37% | 39.51% |
| 1,000 | 466,739 | 902,313 | 39.63% | 16.70% |
| 2,000 | 572,071 | 825,313 | 26.01% | 6.74% |
| 6,000 | 716,735 | 779,115 | 7.30% | 0.77% |

### Complete pilot builds and actual read counters

The [91 build receipts](balanced-builds.jsonl) repeat the five preceding
inputs and add two adversarial ones. To regenerate the extra inputs, run
this Python fragment in a scratch directory.

```python
for name in ["offset", "wide"]:
    with open(name + ".nt", "w") as stream:
        for i in range(65537):
            j = i % 768
            selected = i > 0 if name == "offset" else (1 <= j <= 255 and j != 128 or 512 <= j <= 513)
            p = 1 if selected else 2
            stream.write(f"<urn:s{(i * 1009) % 65537:05d}> <urn:p{p}> <urn:o{i:05d}> .\n")
```

Use the same build flags, monitoring interval and verification procedure
as above, with `layout_trials.py` at `7aa175b3`. The `share`, `adaptive` and
`reads_per_k` fields give the environment values for every build. An
absent rate means the policy ignores it. Each input runs in the order
recorded, followed by one invocation of the POS probe over all 13 stores.
All native verifications passed. The independent Python reader checked
all four permutations, 23,855,468 ordered row comparisons and dictionary
equality against matching V5 controls. All [182 scan digests](balanced-reads.csv)
agreed within input. Every first-pass request count in bytes matched the
predicted totals from the POS descriptors and trailer lengths. Every
second pass fit in the decoded cache and requested no payload bytes.

| Input and codec | Policy | POS payload B | Requested B | Complete store B | First scan µs |
| --- | --- | ---: | ---: | ---: | ---: |
| Wide, V5 | Local | 211,995 | 211,995 | 1,487,824 | 596 |
| Wide, V5 | Budget 1,000 | 78,035 | 229,080 | 1,353,864 | 762 |
| Wide, V5 | Balance 1,000 | 11,228 | 162,273 | 1,287,057 | 808 |
| Offset, adaptive | Local | 106,635 | 106,635 | 1,260,739 | 530 |
| Offset, adaptive | Budget 1,000 | 106,249 | 106,683 | 1,260,353 | 566 |
| Offset, adaptive | Balance 1,000 | 11,269 | 117,635 | 1,165,373 | 804 |

The wide V5 case improves both space and request bytes but **still took
longer** in this single first scan. The extra donor reads, CRCs, decoding
and recombination are outside the byte objective. On the sparse grid the
zero-price adaptive policy buys just 2,406 bytes of POS savings while
raising requests from 147,267 to 290,653 bytes. At rate 250 and above it
chooses entirely inline frames. These examples justify exposing the rate
as an explicit experimental control. They do not justify a default change.
