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

## CPU work for the same wire representation

Three follow-up changes leave the byte format unchanged. Commit `0da991b3`
groups the gap histogram into four independent counters. No sum exceeds
the 255 differences in a frame. It folds the first-column order check
into the width reduction, checks constant lanes before copying and stores
only symbol ordinals in the hash table, saving a 4 KiB array per dictionary
attempt. Commit `57b000cd` decodes dictionary ordinals directly from
two-byte windows. Every seven-bit ordinal fits even with seven preceding
bits. A zero sentinel bounds the final read. Commit `34002a85` unpacks
one-, two- and four-bit lanes in whole bytes and rejects nonzero tail bits.

The [paired release results](paired-codecs.csv) use the existing ignored
`adaptive_frame_ablation` test. Build the storage test executable with
`cargo test --locked --release -p triplelight-storage --lib --no-run`
at the previous codec and the new one. The before executable used the
storage implementation at `00898dcb` with the ignored price replay test
added during development of `43d3b602`. The after executable used
`34002a85`. The release test executable digests were
`d3c4d5e3a7ad7a7ba0525971c6884706bfcbbebf6b00f2b92429d88c7cef564e`
and `633128513be08df89b31ca52c34daaf25c92bd869d32f0e92168f10041c4fee3`.
For A = before and B = after, the process order was ABBA BAAB, with
LUBM-100, BSBM and WDBench in that order per position. Each invocation
uses `TL_FRAME_DIR=STORE` and arguments
`--exact disk_index::adaptive_bench::adaptive_frame_ablation --ignored --nocapture`.
Pair adjacent process positions at the same inner round. This gives 32
paired observations per arm, with repeated inputs on a shared host.

The table reports median nanoseconds per frame, **encode / decode**.
Each observation sums the four order timings and divides by 4,096. All
index bytes and selected lane counts were unchanged. The separate
`projected_pos_prices` replay also matched all 79,872 records exactly.

| Store | Codec | Before | After |
| --- | --- | ---: | ---: |
| LUBM-100 | V5 | 1,012 / 588 | 1,019 / 542 |
| LUBM-100 | Gap | 1,196 / 703 | 866 / 626 |
| LUBM-100 | Dictionary | 1,283 / 743 | 1,084 / 586 |
| LUBM-100 | Both | 1,731 / 802 | 1,297 / 620 |
| BSBM | V5 | 1,019 / 563 | 1,015 / 524 |
| BSBM | Gap | 1,234 / 657 | 863 / 592 |
| BSBM | Dictionary | 1,065 / 671 | 903 / 559 |
| BSBM | Both | 1,551 / 710 | 1,113 / 571 |
| WDBench | V5 | 1,084 / 616 | 1,085 / 577 |
| WDBench | Gap | 1,267 / 723 | 971 / 666 |
| WDBench | Dictionary | 1,252 / 765 | 1,088 / 625 |
| WDBench | Both | 1,709 / 818 | 1,331 / 677 |

All adaptive encoding and decoding arms and V5 decoding improved across
all 32 pairs per dataset. The V5 encoder was unchanged and its median
moved by −0.36% to +0.70%. The combined adaptive codec still costs more
CPU than the new V5 control. Gap-only encoding now has a lower median
than the new V5 encoder on all three samples, with a decoding penalty.

The [repeat builds](fast-builds.jsonl) and [repeat POS scans](fast-reads.csv)
used the same 91 small build configurations and 182 scans as the preceding
pilot. All output files matched by SHA-256, all native and independent
verifications passed and all probe digests matched. These repeats were
in separate batches and include considerable host variation. Wall time
rose on 36 of 91 builds, CPU time on 71 of 91 builds, and scan time on
40 of 91 first passes and 53 of 91 warm passes. The codec speedups alone
do not establish a build or query speedup.

The [exploratory screen](codec-screen.csv.gz) retains individual results
from provisional in-memory variants, including rejected directions. Rows
are repeat totals in ns over 1,024 frames drawn from each original index
using Python `random.Random(44).sample(range(block_count - 1), 1024)`.
Each Rust harness alternated baseline and candidate order over eight
rounds. These exploratory samples differ from the confirmation test above.
The following names describe the distinct operations in compound labels.

| Name | Change |
| --- | --- |
| control, v5control | Repeated baseline to measure harness variation |
| first, const, constfold | Accumulate sortedness, scan constant columns, reduce equality by XOR |
| split, branch | Copy three lanes in one pass or specialize the source column |
| hist4, hist8, histstep | Four or eight interleaved histograms or four unrolled increments |
| gen4, gen8 | Four or eight increments grouped through a fixed-size iterator |
| palette, card, maxdict, runs | Ordinal table, sampled cardinality bound, exact dictionary cap, repeated-ID branch |
| prefix | Accumulate prefix-sum overflow before rejecting |
| direct, direct8, direct16 | Lookup from 64-bit windows, groups of eight or 16-bit windows |
| small, small1, group | Whole-byte specialization, one-bit-only specialization, groups of eight fields |
| narrow, narrowgen, narrowslice | Runtime width, constant width, or separate padding validation |

Splitting all columns and branching on repeated IDs slowed encoding in
the standalone screen. The extra dictionary cost bounds gave little
improvement. These variants were dropped. Screening and confirmation
data both retain individual negative observations.

As a further sensitivity check, restrict the priced replay to choices
whose requested bytes never exceed the corresponding local frame. For
each frame take the smallest stored size among the local control and
the six `balance` prices that pass this test. On V5, this saves 7.11%,
5.75% and 4.34% of local POS bytes on LUBM-100, BSBM and WDBench. On
adaptive frames the savings drop to 0.12%, 0% and 0.04%. These are
achievable savings within a sampled menu. An unobserved candidate could
do better. No additional runtime switch was introduced for this policy.

### Follow-up on full-build variance

A [second, paired run](paired-builds.jsonl) directly followed up on the
71 CPU increases. It used the two release builders at `00898dcb` and
`34002a85`, alternating ABBA BAAB. In each position the order was BSBM
prefix, sparse grid and wide, each with V5, adaptive all and adaptive
balance at rate 1,000. Each position used a new build directory. Every
one of the 72 runs passed native verification and matched its earlier full
store byte for byte. For each mode, the following medians use the 12
after-to-before ratios at adjacent process positions with the same input.

| Mode | Wall time change | CPU time change | Peak RSS change | Sampled temp peak change |
| --- | ---: | ---: | ---: | ---: |
| V5 | −1.35% | +3.32% | −0.37% | 0% |
| Adaptive | −6.60% | +4.38% | −4.26% | 0% |
| Adaptive balance | +2.89% | +1.97% | +0.56% | 0% |

Every mode recorded higher CPU in eight of twelve pairs, including V5
whose encoding algorithm was unchanged. The small build pilot therefore
does not resolve a throughput benefit. Larger, dedicated ingestion trials
are needed to separate codec work from parsing, sorting, writing and host
load. The default and forced adaptive balance release suites both passed
all 252 active storage tests, with six ignored tests in each invocation.

## Borrowing subject bit ranges

Commit `e7ede45e` adds `TL_SHARED_POS=slice`. The
[wire specification and proof](../../bench/vldb/adaptive_frames.md)
describe its bounded two-frame window, gap rebasing, predicate bitmap
and independent verification. The [per-frame replay](sliced-prices.csv.gz)
contains the 36,864 additional choices from the same 1,024 POS samples
and six rates. The 79,872 existing records matched exactly. The
[summary](sliced-summary.csv) includes counts of sliced frames, those
requiring masks, and frames that improve both dimensions strictly.

At 1,000 reads per 1,000 POS frames, each dataset and codec combination
used fewer bytes for both storage and uncached reads than the corresponding
`balance` policy. Each pair below is **stored POS payload / requested POS
and OSP bytes**. The local baseline is the payload of the same frames
under the same codec. The unchanged directory is excluded.

| Store | Codec | Local | Balance | Slice | Slices | Masked |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| LUBM-100 | V5 | 572,288 | 318,122 / 676,990 | 240,318 / 627,716 | 559 | 82 |
| BSBM | V5 | 599,200 | 356,093 / 679,294 | 307,308 / 626,159 | 525 | 57 |
| WDBench | V5 | 955,776 | 569,136 / 1,103,202 | 445,692 / 1,018,220 | 648 | 323 |
| LUBM-100 | Adaptive | 319,490 | 235,492 / 364,450 | 178,815 / 361,565 | 478 | 128 |
| BSBM | Adaptive | 384,099 | 268,154 / 442,137 | 219,695 / 413,729 | 487 | 59 |
| WDBench | Adaptive | 773,182 | 466,739 / 902,313 | 351,821 / 834,430 | 662 | 294 |

The WDBench adaptive replay at rate 1,000 reduces local POS payload by
54.50% with 7.92% more requested bytes. Of the 662 sliced frames, 378
have both fewer stored bytes and fewer requested bytes than their
`balance` choice. Across the sweep, storage and reads trade off
monotonically. At zero price a complete 22- or 24-byte reference always
beats a slice, whose header alone needs 27 bytes.

| Reads per 1,000 | Stored B | Requested B | Sliced frames | Masked |
| ---: | ---: | ---: | ---: | ---: |
| 0 | 245,593 | 1,535,261 | 0 | 0 |
| 250 | 314,173 | 926,652 | 521 | 240 |
| 500 | 337,848 | 856,138 | 626 | 280 |
| 1,000 | 351,821 | 834,430 | 662 | 294 |
| 2,000 | 377,315 | 817,205 | 610 | 264 |
| 6,000 | 461,836 | 793,478 | 447 | 152 |

The [77 release builds](slice-builds.jsonl) repeat the seven 65,537-row
inputs with the environment values recorded for each variant. All
passed native verification, dictionary parity and complete Python
verification of 20,185,396 ordered row positions. The reused V5,
adaptive and balance controls matched their previous file hashes.
The [154 embedded scans](slice-reads.csv) had matching ordered digests.
Across all builds the POS and OSP byte counters and OSP read counts
matched the independently parsed descriptors. All second passes fit in
the decoded cache. The builds used 1,415 unmasked and 160 masked slices.

The small BSBM prefix exposes the cost omitted by the pricing rule.
At rate 1,000 on adaptive indexes, POS payload falls from 44,802 to
18,855 bytes and requests fall from 72,336 to 68,381 bytes. However
the number of OSP reads rises from 128 to 501. The first scan in this
single pilot took 596 µs for balance and 730 µs for slices. The LUBM
prefix stores 10 extra bytes while saving 43 requested bytes. The sparse
grid, interleaved, offset and wide inputs showed no additional savings
at this rate. The byte results motivate testing syscall cost and workload
skew before recommending any physical layout.

## Coalescing adjacent source reads

The [read-limit replay](slice-coalescing.csv.gz) holds the physical files
fixed and varies only the maximum tolerated gap between two borrowed
subject byte ranges. Run [the threshold harness](../../bench/vldb/pos_coalescing.py)
once per input and variant in the table with its default settings.
Each label concatenates the input and variant with a hyphen. Each limit
appears twice per rotation, for six rotations, with four index opens per
process and two passes per open. This yields 4,032 scans in total.
Every digest matched the earlier scan for the same store. First-pass
requests matched the predicted calls and bytes. All second passes
requested zero payload bytes.

The table shows first-pass values with coalescing disabled and with
a 128-byte limit. Times are medians of the six rotation medians, each
summarizing eight timed scans. The two BSBM adaptive variants use rates
1,000 and 500 respectively. V5 variants use 1,000.

| Store and variant | OSP reads | POS + OSP bytes | Median scan µs |
| --- | ---: | ---: | ---: |
| BSBM slice | 501 → 252 | 68,381 → 79,238 | 744 → 663 |
| BSBM slice500 | 483 → 252 | 70,797 → 80,672 | 758 → 677 |
| BSBM sliceV5 | 498 → 254 | 126,726 → 136,418 | 752 → 670 |
| Interleaved sliceV5 | 384 → 224 | 97,563 → 107,003 | 758 → 708 |
| LUBM sliceV5 | 376 → 285 | 152,660 → 155,373 | 775 → 780 |
| Offset slice | 256 → 256 | 117,635 → 117,635 | 817 → 817 |
| Wide slice6000 | 255 → 255 | 118,910 → 118,910 | 807 → 817 |

On all three BSBM stores the 128-byte threshold reduced the median of
each of six rotations. The aggregate LUBM V5 median rose slightly. The
two controls in the final rows had no eligible pairs. Noise remains
visible even without a change to the physical requests. The traces
measure repeated scans with an uncontrolled OS cache. A setting that
helps here can hurt random reads or force additional page faults.
Coalescing remains off by default.

## Local HTTP and embedded answer checks

The [first preflight](slice-query-preflight.jsonl.gz) includes 16 failed
worker starts. The CLI binary had been built without the server feature.
It exited before executing any timed SPARQL. That trial used four cases
per group and no duplicate UNION. Rebuilding with `--features server`
and replaying the final five cases per group passed 40 HTTP checks.
The embedded ID worker passed the same 40 checks. All subsequent
measurements use the corrected executables.

The [query harness](../../bench/vldb/pos_queries.py) reads the BSBM
prefix and interleaving inputs directly to compute expected result bags.
It tests 12 pairs per input, each with a lookup, COUNT, exclusion,
intersection and UNION. Six BSBM intersections return 75 distinct
subjects each. The other six and all interleaving intersections return
no rows. Each UNION adds one duplicate, so a set-only comparison would
miss an incorrect DISTINCT. The [replay instructions](../../bench/vldb/adaptive_frames.md#querying-shared-pos-stores)
describe the source restriction, exact commands, rotation and timing.

All [4,320 measured requests](slice-queries.jsonl.gz) completed and
matched the typed oracle, with 2,160 checks per mode and 5,659,632
projected bindings in total. The [full table](slice-query-summary.csv)
gives p50, p95, p99, summed clock time and reciprocal mean service time.
The summary below reports median microseconds over 120 requests per
cell. A first request follows a graph cardinality check in a new
process. A repeat immediately follows the same query in that process.

| Input | Arm | First HTTP | Repeat HTTP | First IDs | Repeat IDs |
| --- | --- | ---: | ---: | ---: | ---: |
| BSBM | v5 | 855.8 | 535.2 | 195.0 | 48.0 |
| BSBM | all | 860.5 | 562.2 | 195.8 | 44.6 |
| BSBM | balance | 809.6 | 559.5 | 201.8 | 46.7 |
| BSBM | slice | 839.8 | 557.3 | 206.0 | 47.5 |
| BSBM | slice@128 | 824.5 | 551.2 | 206.4 | 48.0 |
| Interleaved | v5 | 1,002.5 | 831.1 | 224.3 | 59.2 |
| Interleaved | balanceV5 | 1,032.4 | 828.0 | 254.3 | 56.3 |
| Interleaved | sliceV5 | 1,045.0 | 801.8 | 250.2 | 57.0 |
| Interleaved | sliceV5@128 | 1,030.6 | 821.4 | 246.7 | 56.5 |

The BSBM scan result does not transfer reliably to application latency.
Coalescing reduced the first HTTP median by 1.8% relative to the same
slice store and barely changed its embedded median. Relative to V5,
first embedded medians increased by 5.9% on BSBM and 10.0% on the
interleaved input with coalescing. The BSBM repeat HTTP p99 reached
3.99 ms for slice@128 versus 0.91 ms for V5. The slowest HTTP request
was 14.98 ms on a repeated balance lookup. These observations remain
in the table. The host was shared, query sizes are uneven, and p99
uses the second slowest request per cell. These measurements cannot
establish a tail regression rate or a safe default threshold.

## Isolated V5 control

The [raw V5 replay](v5-pairs.csv.gz) compares the original V5 codec from
main at `8627e703` with the V5 path at `d75ab79d`. The original source
also matches main at `48714dc2`. See the [reproduction instructions](../../bench/vldb/adaptive_frames.md#isolating-the-unchanged-v5-format)
for the independent input reader and Rust probe. This comparison
isolates the original format from the opt-in formats. V5 encoding now
groups values before packing. V5 decoding uses bounded word reads,
byte-grouped narrow lanes and the revised version dispatch. The separate
paired codec experiment above measured the incremental narrow-lane
change. There was no change to the wire format.

All 12,288 sampled frames re-encoded to the exact original bytes and
both probes recovered the same 3,145,728 ordered row positions as the
Python reader. Every source directory hash matches the earlier source
list. Summing payload and 36 directory bytes per frame reproduces every
V5 sample byte count in the earlier paired experiment.

The before and after process order was ABBA BAAB per input, with SPO,
OSP, POS and PSO in that order at each position. For each position and
round, sum all four times and divide by 4,096. The table reports medians
of those 32 observations per arm. Memory figures are medians of the 16
individual process peaks per input and arm, counting each process once
across its eight timing rounds.

| Input | Payload bytes, both | Encode ns/frame | Decode ns/frame | Peak RSS bytes |
| --- | ---: | ---: | ---: | ---: |
| LUBM-100 | 3,349,664 | 2,486 → 1,596 | 1,307 → 836 | 9,183,232 → 9,199,616 |
| BSBM | 3,825,120 | 2,378 → 1,633 | 1,194 → 800 | 9,338,880 → 9,330,688 |
| WDBench | 4,758,272 | 2,570 → 1,666 | 1,465 → 863 | 9,887,744 → 9,912,320 |

Pair adjacent process positions at the same inner round. Encoding was
faster on 95 of 96 four-order pairs and decoding on all 96. The slower
encode pair was on BSBM. At the individual order level 14 of 384 encode
comparisons and 11 of 384 decode comparisons slowed. Process RSS rose
in 37 of 48 pairs, with changes ranging from −212,992 to +196,608 bytes.
All output vector capacities matched. The decoded vector used 6,144
bytes and the largest encoded vector used 1,947 bytes. The repeated
rounds revisit the same frames in the same processes and are correlated.
The shared host and standalone compilation preclude a projection to
whole-store speed or memory, or to the server architecture.

## Direct reconstruction pilot

The [standalone screen](direct-screen.csv.gz) extracted all 860 sliced
frames from BSBM slice and sliceV5, interleaved sliceV5, LUBM sliceV5
and wide slice6000. A Rust release harness validated both implementations
against the independent Python row decoder before timing about 12,000
in-memory projections per observation. Each of eight rounds alternated
the order of old and new over the same frames. No actual file reads are
included in this screen.

The `direct` trial decoded unmasked subjects straight into the output
rows. It slowed the masked input. The next cases varied how they emitted
masked subjects. `indexed` and `cursor` advanced the destination or
source one position at a time. `bittake` enumerated set bits, `words`
and `iter` advanced iterators per mask byte, and `chunk` used groups of
eight source values. The `align` suffix added word-sized realignment,
and `raw` borrowed restart records directly. `refined` removed a separate
population count from `iter_raw`. It improved the in-memory median paired
time by 15–30% in all ten input/threshold combinations. The file-backed
pilot below shows how much less of this gain reached actual scans.

[All 3,456 scans](direct-subjects.csv.gz) matched the earlier digest,
bytes and read counts at their respective thresholds. The [driver](../../bench/vldb/pos_scan_pair.py)
runs three ABBA BAAB blocks per store, alternating the order of 0 and
128 byte limits. A process opens the same store four times, scanning
from a fresh decoded cache and then repeating immediately. For each arm,
take the median of its four first scans and pair adjacent process positions
within a block at the same threshold. The table reports the median time
change across 12 pairs for each threshold. The [guide](../../bench/vldb/adaptive_frames.md#direct-subject-reconstruction)
gives the revisions and command.

| Input and arm | 0 byte limit | 128 byte limit |
| --- | ---: | ---: |
| BSBM v5 | +0.3% | +0.2% |
| BSBM all | −0.3% | +0.9% |
| BSBM balance | +1.6% | −1.6% |
| BSBM slice | −6.4% | −9.2% |
| BSBM sliceV5 | −7.6% | −9.0% |
| Interleaved sliceV5 | −0.3% | −0.9% |
| LUBM sliceV5 | −3.5% | −4.2% |
| Wide slice6000 | −5.5% | −1.3% |
| Offset slice | −1.4% | −3.2% |

The two BSBM slice arms improved in 44 of 48 first-scan pairs. The
interleaved result is within the range of the unchanged controls, which
include the first three rows and the offset store with no sliced frames.
Median paired changes in repeat latency ranged from −4.0% to +5.5%.
Peak RSS changes ranged from −1.6% to +3.2% by the same calculation,
using one process peak per trial. Smaller temporary arrays did not
produce a consistent reduction in observed process memory. These results
do not establish a SPARQL benefit.

## Exact call budgets and scalar prices

The [method and proofs](../../bench/vldb/pos_budget.md) specify the
candidate menu, cost units, two independent allocation algorithms and
reproduction commands. The [export receipts](pos-options.json) and
[complete menu](pos-options.csv.gz) cover 6,144 POS frames across three
inputs and two codecs. Python validated 26,604 representations against
6,810,624 original POS row positions, plus all 3,139,072 copied OSP rows.
Another 4,086 combined-read choices had matching source bytes and call
counts. All 116,736 previously recorded costs and choices were reproduced.

At one forecast miss per frame the [price sweep](pos-prices.csv.gz) gives
the following totals on 1,024 sampled frames each. The two columns use
joint optimization with a per-call charge of zero and 128 byte equivalents.
Each cell shows stored POS bytes / requested POS plus OSP bytes / extra
OSP calls. Directory bytes are constant and excluded.

| Sample | Free calls | Price 128 |
| --- | ---: | ---: |
| LUBM V5 | 240,318 / 627,716 / 1,387 | 284,084 / 614,826 / 686 |
| LUBM adaptive | 178,815 / 361,565 / 1,046 | 233,814 / 339,470 / 267 |
| BSBM V5 | 307,308 / 626,159 / 1,156 | 318,417 / 634,643 / 628 |
| BSBM adaptive | 219,695 / 413,729 / 1,025 | 249,899 / 413,037 / 336 |
| WDBench V5 | 445,692 / 1,018,220 / 1,399 | 460,639 / 1,026,631 / 961 |
| WDBench adaptive | 351,821 / 834,430 / 1,398 | 376,667 / 846,421 / 713 |

Holding WDBench adaptive storage fixed and combining gaps up to 128 bytes
would request 865,986 bytes and make 931 extra calls. Joint optimization
reduces both, at a cost of 24,846 additional stored bytes. At price 1,024
the same input selects all local frames. These prices illustrate a tradeoff.
Actual syscall costs and cache behavior require separate measurements.

All [73,764 cap optima](pos-caps.csv.gz) agree with the independent
dynamic program. The [612 recovered plans](pos-plans.csv.gz) all met
their caps and exact objectives. Exhaustive enumeration also matched on
all 7,381 ordered instances through four frames with both gains in 0–2.
There were 3,055 positive dual gaps. The largest relative gap was only
18.14 parts per million, on BSBM adaptive at rate 6,000. For WDBench
adaptive at rate 1,000, 94 caps had positive gaps, reaching two scaled-back
byte equivalents at 752 calls. Integer optimality matters to an exact
oracle, but the small gaps limit the likely payoff of a more expensive
build purely for a better numerical objective.

## Capped writer and memory control

Commit `633d9747` implements the [exact selector and proof](../../bench/vldb/pos_budget.md#exact-selection-for-one-cap-during-ingestion).
The [allocator runs](cap-allocator.jsonl.gz) cover 73,764 assignments on the
six verified samples at six read rates, including all 3,055 unsupported
price points. Each Rust assignment matched the independent quadratic
optimum in both total allowance and benefit. The allocation microbenchmark
repeats the 1,024 WDBench adaptive gain pairs at rate 1,000. Each control
and treatment ran four times, in ABBA and BAAB order, in fresh release-test
processes. The only added allocator array consists of 4,096 u64 counters.

| Frames | Directory bytes | Control peak RSS | Selector peak RSS | Difference | Selection ms |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,024 | 36,864 | 3,219,456 | 3,276,800 | 57,344 | 0.041 |
| 65,536 | 2,359,296 | 5,537,792 | 5,586,944 | 49,152 | 1.306 |
| 1,048,576 | 37,748,736 | 40,935,424 | 40,992,768 | 57,344 | 20.812 |
| 4,896,750 | 176,283,000 | 179,470,336 | 179,519,488 | 49,152 | 104.097 |

RSS cells are medians in bytes. Observed increments include page rounding
and process variation. The final size matches the **directory count** of
the billion-triple dataset with 256-row frames. The test does not ingest
that dataset. It isolates the allocator after the records are populated.
The full writer also performs a second OSP scan and reserves a restart
rank per predicate.

### Complete tiny stores

The [menu receipts](cap-options.json) and [checked costs](cap-options.csv.gz)
cover seven 65,537-triple inputs in both V5 and adaptive form. Exact menu
enumeration checked 14,998 physical encodings, 2,142 merged variants,
3,828,778 POS row positions and 905,224 OSP row positions. We reused the
earlier [input definitions](#whole-store-parity-pilot) and the extra
interleaved, offset and wide cases from the sliced pilot. The independent
menu exporter was built at `605c7e58`. The [build archive](cap-builds.jsonl.gz)
retains 11 BSBM preflight builds using a cloned predicate map and 77 final
builds using the restart rank. Both versions emitted identical BSBM files.

The final builds have 11 arms per input. V5, adaptive local and adaptive
direct slices matched the earlier pilot byte for byte. Seven adaptive
caps range from 0 to 2,000 per thousand frames, with one V5 cap at 1,000.
All 77 passed native verification and independent comparison of every
ordered row in all four permutations, totaling 20,185,396 row positions.
All 56 capped plans matched their independent dynamic programs. The
observed cold POS and OSP request counts and sizes matched the predicted
plans with runtime gap limits 0, 128 and 65,535. All second scans fetched
zero payload bytes. These 336 observations test the decoded cache, with
OS pages uncontrolled.

The [separate scan traces](cap-reads.csv) show how many application
requests a full logical scan makes after reading each of the 257 POS
payloads once. Each cell gives additional OSP calls / combined POS and OSP
bytes. A 128-byte read gap on direct slices changes the read plan while
leaving store size fixed. The two caps reoptimize stored representations.

| Input | Direct | Direct gap 128 | Cap 500 | Cap 1,000 |
| --- | ---: | ---: | ---: | ---: |
| BSBM | 501 / 68,381 | 252 / 79,238 | 128 / 70,170 | 257 / 71,414 |
| Grid | 0 / 147,267 | 0 / 147,267 | 0 / 147,267 | 0 / 147,267 |
| Interleaved | 0 / 25,627 | 0 / 25,627 | 0 / 25,627 | 0 / 25,627 |
| LUBM | 35 / 30,358 | 34 / 30,427 | 35 / 30,358 | 35 / 30,358 |
| Offset | 256 / 117,635 | 256 / 117,635 | 128 / 112,099 | 256 / 117,635 |
| Single | 256 / 31,387 | 256 / 31,387 | 128 / 28,617 | 256 / 31,387 |
| Wide | 255 / 120,100 | 255 / 120,100 | 128 / 114,855 | 255 / 120,100 |

For the BSBM prefix, cap 500 reduces both reads and bytes relative to
direct gap 128 while adding 0.181 stored bytes per triple. Relative to
direct with no coalescing the requested bytes rise. The grid and
interleaved inputs give no storage or request improvement. On the other
four inputs cap 1,000 is slack. Storage, calls and requested bytes each
need separate reporting.

### Repeated ingestion

The [126 build observations](cap-pairs.jsonl.gz) use the controls in
`layout_trials.py` at `9a6bf04c`. On each input rotate direct, cap500 and
cap1000 over three blocks and append the reverse order within each block.
Use one builder, 64 MiB build budget, two Rayon threads, a fresh directory
per build and the 5 ms disk sampler. Every run had the same boot and
executable hashes and reproduced its earlier final output exactly. Each
cell below gives complete store B/triple, thousands of triples per second
using the median wall time, and median CPU milliseconds.

| Input | Direct | Cap 500 | Cap 1,000 |
| --- | ---: | ---: | ---: |
| BSBM | 6.417 / 651.2 / 53.98 | 6.597 / 650.8 / 56.68 | 6.460 / 658.0 / 55.43 |
| Grid | 16.633 / 622.3 / 60.66 | 16.633 / 609.5 / 62.35 | 16.633 / 611.9 / 62.95 |
| Interleaved | 7.546 / 681.0 / 54.10 | 7.546 / 658.2 / 57.30 | 7.546 / 657.0 / 55.82 |
| LUBM | 11.119 / 514.5 / 85.82 | 11.119 / 509.1 / 87.41 | 11.119 / 512.4 / 86.58 |
| Offset | 17.782 / 509.3 / 87.79 | 18.508 / 484.6 / 91.52 | 17.782 / 462.0 / 93.98 |
| Single | 1.885 / 785.8 / 38.73 | 2.037 / 779.2 / 40.24 | 1.885 / 771.2 / 41.91 |
| Wide | 18.129 / 533.2 / 80.51 | 18.887 / 531.4 / 83.73 | 18.129 / 533.4 / 82.89 |

All 14 capped comparisons increased median CPU cost by 0.9–8.2%.
The largest observed throughput regression was 9.3% on offset cap 1,000.
Median sampled peak temporary disk bytes were identical within each input.
Peak process RSS varied in both directions. The selector has a small
memory footprint, but neither that fact nor exact objective minimization
implies a net improvement. Both settings remain experimental.
To reproduce the comparisons and recheck every objective from the
archived menus, run

```sh
python3 bench/vldb/pos_cap_replay.py docs/adaptive-frames-v1
```

### Supplemental capped SPARQL checks

The [query receipts](cap-queries.jsonl.gz) use six BSBM prefix arms
from the final pilot, including the same direct file with two runtime
gap settings. All 2,880 HTTP and embedded ID answers matched the
independent typed bag computed from the IRI-only input, including
duplicate-preserving unions. This is the same 60-query protocol used in
the [earlier local checks](#local-http-and-embedded-answer-checks).
The [summary](cap-query-summary.csv) reports each fresh-worker and
repeat condition separately, including nearest-rank p50, p95, p99,
total service time and serial service rate. Fresh means an empty
decoded cache. OS pages were uncontrolled and other work ran on this host.
These are diagnostic measurements.

| Arm | Fresh HTTP p50 / p95 / p99 ms | Fresh embedded p50 / p95 / p99 µs |
| --- | ---: | ---: |
| V5 | 1.009 / 6.731 / 11.493 | 230 / 346 / 417 |
| Adaptive local | 0.975 / 4.052 / 8.353 | 226 / 347 / 553 |
| Direct | 0.974 / 3.329 / 5.121 | 235 / 351 / 462 |
| Direct gap 128 | 1.035 / 4.556 / 11.474 | 234 / 453 / 604 |
| Cap 500 | 0.968 / 4.244 / 6.474 | 224 / 334 / 452 |
| Cap 1,000 | 1.026 / 3.710 / 7.047 | 230 / 334 / 380 |

Relative to direct with separate reads, the median paired fresh embedded
change was −3.6% at cap 500 and −2.7% at cap 1,000. Against V5 the same
changes were −0.2% and +1.7%. Fresh HTTP paired medians increased by
2.2% and 3.8% against direct. Repeated HTTP paired medians increased by
6.2% and 2.6%. Lower scan request counts do not guarantee lower end-to-end
query latency. Every paired comparison uses the matching query and round.
The raw trial includes two rounds per query.

```sh
python3 bench/vldb/pos_queries.py "$RELEASE" bsbm.nt "$STORES/bsbm" \
  --label bsbm --arms v5 all slice slice@128 cap500 cap1000 > queries.jsonl
R=docs/adaptive-frames-v1
python3 bench/vldb/pos_query_summary.py "$R/cap-builds.jsonl.gz" "$R/cap-queries.jsonl.gz"
```

## Packed endpoint and three-resource guard

This [offline experiment](../../bench/vldb/pos_guard.md) adds two
physical variants to the verified menu. Each borrows one packed OSP
subject interval and retains the object sequence and remaining subjects
locally. The first prototype incorrectly interpreted the partial marker
at offset 24 as a predicate width. Its residual-length assertion failed
before recording results. Restoring the original zero width fixed the
split. The original action checksums, bytes, decoded identities and row
receipts all reproduced in the corrected run.

The [additional checksums and costs](endpoint-actions.csv.gz) include
12,271 physical candidates and 3,141,376 reconstructed row positions.
One additional WDBench adaptive candidate was unavailable because its
OSP subject lane used a local dictionary. Each sampled store contributes
1,024 stratified logical POS frames, covering the same ranks in V5 and
adaptive versions. These choices refer to compact copies of the original
OSP donors. The absolute offsets and CRCs are specific to that export.

The [full sweep](endpoint-guard.csv) covers three datasets, two codecs,
three candidate scopes, six read rates and three call caps, totaling
324 settings. Every setting retains four plans. Base uses the original
menu. Raw minimizes the same objective over the enlarged menu. Local
allows only per-frame replacements that preserve the three resources.
Guard searches for a feasible price at the actual baseline call count,
with fallback if necessary. The [scalar oracle audit](endpoint-oracles.csv.gz)
checks all 324 raw optima and all 1,720 guard probes against a separate
quadratic call-count dynamic program. The
[proof, limitations and replay commands](../../bench/vldb/pos_guard.md)
describe the deterministic price rule and its lower bound.

Each row below covers 108 settings. Last adds only a packed suffix. Window
also admits a packed prefix when the donor frames are adjacent. Both
preserves prefix information across arbitrarily distant OSP frames.
A resource regression increases at least one of stored POS bytes, total
requested bytes, or OSP calls over one POS cache miss per frame.

| Scope | Raw regressions | Guard score wins | Guard strict wins on all three | Exact by dual bound | Guard fallbacks | Local beats guard |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Last | 57 | 95 | 23 | 65 | 3 | 2 |
| Window | 53 | 95 | 29 | 67 | 3 | 2 |
| Both | 58 | 97 | 26 | 67 | 1 | 1 |
| Total | 168 | 287 | 78 | 199 | 7 | 5 |

The guard had zero resource regressions. It used a median of one oracle
evaluation and a maximum of 16. Seven price searches found no feasible
witness. Five of these cases improved with simple local replacement.
Taking the better protected plan yields a worst relative upper bound of
0.146% above the exact constrained optimum across all 324 settings,
0.025% for Window and 0.017% for Both. These are worst certified gaps,
not measurements of how far the integer optima actually lie.

Here are the adaptive results for Both at read rate 1,000. Cells give
stored POS payload bytes / requested bytes / donor calls over the sample.
K counts calls across 1,024 frames. Exclude the identical directory
cost from both byte totals.

| Store | K | Base | Guard | Selected price |
| --- | ---: | ---: | ---: | ---: |
| BSBM | 512 | 227,843 / 419,216 / 512 | 227,672 / 412,982 / 512 | 903 |
| BSBM | 1,024 | 219,728 / 413,697 / 1,023 | 214,656 / 413,596 / 966 | 1,055 |
| BSBM | 2,048 | 219,695 / 413,729 / 1,025 | 214,519 / 413,726 / 967 | 1,045 |
| LUBM | 512 | 204,580 / 350,361 / 512 | 200,860 / 340,543 / 512 | 1,000 |
| LUBM | 1,024 | 178,621 / 361,882 / 1,024 | 174,199 / 352,007 / 1,024 | 1,000 |
| LUBM | 2,048 | 178,815 / 361,565 / 1,046 | 173,600 / 352,562 / 1,046 | 1,000 |
| WDBench | 512 | 405,774 / 852,076 / 512 | 405,758 / 844,989 / 512 | 716 |
| WDBench | 1,024 | 361,172 / 836,115 / 1,024 | 360,136 / 823,957 / 1,024 | 1,000 |
| WDBench | 2,048 | 351,821 / 834,430 / 1,398 | 343,319 / 829,957 / 1,363 | 1,000 |

The raw WDBench plan at K = 512 stores 420,852 bytes while requesting
827,025. It improves the joint score and raises stored bytes by 15,078.
The protected alternative saves only 16 stored bytes on the same 262,144
sampled rows. Such a small saving is unlikely to pay for an expensive
search at build time. These samples omit page reuse, query skew, collector
overhead, and the ingestion and decoding costs of the proposed format.

## Guarded writer results

The [implementation and proof](../../bench/vldb/pos_guard.md#writer-and-reader)
extend the preceding offline menus to the actual store. These local
experiments used release builds on the same shared Apple M1 Max.
The writer is opt-in. We found little whole-store benefit and considerable
solver cost under a tight cap.

### Native menu audit

The [physical receipts and peak memory controls](guard-controls.json)
cover 12,271 actual packed endpoints over the stratified samples.
All 4,092 LUBM, 4,088 BSBM and 4,091 WDBench payloads matched the
independent Python calculations of stored bytes, request bytes,
counts and CRC-32C. These alternatives reconstruct 3,141,376 ordered
row positions. They are alternatives on overlapping blocks, not
3,141,376 distinct source triples.

The Rust solver consumed the independently validated menu table
and exported [all choices](guard-decisions.csv.gz) before persisting
the [replayed totals](guard-summary.csv.gz). Across six samples,
three allowed endpoint sets, six prices and three caps, each policy
made 331,776 frame choices. The base and raw plans matched every
scalar optimum. Six base resource totals differed from the offline
assignment at equal score. The local rule inherited these six ties.
The raw and price totals matched the offline values throughout.
Use the earlier dual certificates for their corresponding offline
resource limits only.

| Policy | Lower score | All three resources strictly lower | At least one resource worse |
| --- | ---: | ---: | ---: |
| Raw | 294/324 | 36/324 | 168/324 |
| Local | 288/324 | 194/324 | 0/324 |
| Price | 287/324 | 78/324 | 0/324 |
| Best of protected policies | 292/324 | 78/324 | 0/324 |

The local rule more often lowered all three coordinates. Choosing by
target score can favor a larger byte reduction at an unchanged call
count. Each protected variant remains within the realized base limits.

### Repeated directory stress

We repeated the adaptive WDBench menus to 4,896,750 logical frames,
allocating 176,283,000 bytes of directory entries in every process.
This isolates allocator scaling on repeated real menus. It does not
test end-to-end WD ingestion. Each cap used the process sequence
directory, base, best, best, base, directory. Timers start after
allocating and filling the directory. The control touches the directory
and runs no solver. Each cell reports both solver runs.

| Calls per 1,000 | Base seconds | Best seconds | Best peak RSS bytes |
| --- | ---: | ---: | ---: |
| 500 | 0.412 / 0.404 | 5.898 / 5.575 | 179,961,856 / 179,961,856 |
| 1,000 | 0.375 / 0.377 | 0.898 / 0.847 | 179,945,472 / 179,945,472 |

The largest difference from a directory-only control was 131,072 RSS
bytes. The time at cap 500 is a negative result for repeated price
search. The base here reprices the packed menu once. A single-purpose
capped writer can avoid the cost of the extra endpoints altogether.

### Complete build panel and failures

The [extra options](guard-options.csv.gz) extend the
[previous seven inputs](#complete-tiny-stores) with 5,720 endpoints.
Each input has 65,537 triples. The [196 successful builds](guard-builds.jsonl.gz)
include an initial implementation and a repeat after moving endpoint
ownership into donor construction. Every file and every independent
ordered-row receipt matched across the two versions. Both sets passed
native verification, independent comparison against ordinary V5 stores
across 51,381,008 ordered rows, and three pairs of first and repeated
POS scans with runtime gaps of 0, 128 and 65,535. All 1,176 scan digests
matched. First scans used the persisted requests, repeat scans fetched
zero payload bytes, and changing the runtime gap had no effect on
request counts. OS page residency was uncontrolled.

For each price of 1,000 we built 14 arms per input. Adaptive caps 500
and 1,000 each use five policies in sequence, measured original,
best, price, local and raw. Two further cases use V5 with best and raw
at cap 1,000. Two adaptive best cases exercise caps 0 and 2,000. This
fixed order precludes causal timing claims. The archive checker
recomputes every scalar optimum using the quadratic dynamic program
and verifies the persisted plans, query identities and request counters.

The [24 rejected preflight records](guard-stale.jsonl.gz) contain
14 BSBM and 10 LUBM attempts. Cargo reused a more recently built
storage library from a different worktree when both shared a target.
The CLI built 22 ordinary V6 indexes and two ordinary V5 indexes.
Four cap-control file checks failed and 20 guard audits rejected the
header. The run stopped before another store was built. For the
replacement build we forced storage recompilation and checked both
the linked formats and the store-open path. Keep separate targets
per source tree and check the actual on-disk version. A successful
compiler exit alone did not establish that the requested writer ran.
During development the independent verifier's test fixture also needed
a guard flag. An initial structure check rejected mutable attachment
of endpoint state. The implementation now constructs immutable donors
with their endpoint state and passes the existing structure gate.

Across the 35 best-policy comparisons with the original capped writer,
five lowered the joint score and three lowered all three resources.
The other 30 were unchanged. The table lists every score improvement.
Differences are absolute changes over each complete POS payload and
one full uncached traversal. Negative numbers denote savings.

| Adaptive fixture | Cap per 1,000 | Stored bytes | Requested bytes | Calls |
| --- | ---: | ---: | ---: | ---: |
| BSBM | 500 | −142 | −5 | 0 |
| BSBM | 1,000 | −174 | −1,399 | 0 |
| LUBM | 500 | −3 | −14 | −1 |
| LUBM | 1,000 | −3 | −14 | −1 |
| LUBM | 2,000 | −3 | −14 | −1 |

Across 21 raw runs, seven improved the score while eight worsened at
least one resource. At cap 500 the raw adaptive BSBM layout stored
2,387 additional bytes to save 4,096 requested bytes. The protected
choice saved just five requested bytes. The repeats covered 421
packed prefixes and 603 packed suffixes per implementation.

Relative to the measured cap control, the initial best implementation
showed median CPU changes of +1.35% and +0.35% at caps 500 and 1,000.
On the repeat these were +3.12% and −2.00%. Median wall changes ranged
from −10.63% to +6.68% over the four comparisons, with an individual
slowdown of 74.50%. The largest RSS and sampled temporary-space
increases were 13.35% and 82.75%. Disk samples at 5 ms intervals can miss
brief peaks. The results do not establish faster ingestion.

### Guarded HTTP and embedded answers

The [5,760 raw checks](guard-queries.jsonl.gz) and
[latency and service-rate summary](guard-query-summary.csv) cover
two input prefixes, 60 queries each, six layouts, two query interfaces,
two orderings and an initial and repeated execution per process.
The independent input parser computes the expected multiset of URI
bindings or the exact typed integer count. It preserves duplicate UNION
answers. All 5,760 checks passed, including 4,985,136 returned bindings.
The embedded worker also verified its ID count. There were no timeouts.

The table gives median percentage changes in service time for best
against the measured capped writer, paired by query and ordering.
Positive numbers denote slower execution. Each cell contains 120 pairs.
Each fresh worker starts with an empty decoded cache. OS pages were
uncontrolled. The host was shared with compilation jobs. The [replay
summary](guard-summary.json) retains the number of regressions and the
maximum slowdown in each group.

| Input | Cap | Fresh HTTP | Repeat HTTP | Fresh Rust IDs | Repeat Rust IDs |
| --- | ---: | ---: | ---: | ---: | ---: |
| BSBM | 500 | +3.35% | +1.71% | −0.21% | +9.39% |
| BSBM | 1,000 | −0.82% | −6.68% | +5.73% | −2.13% |
| LUBM | 500 | −4.34% | −0.03% | +0.63% | +1.06% |
| LUBM | 1,000 | +10.63% | +2.03% | +0.84% | −7.34% |

Several individual times increased by more than tenfold. Without
controlled scheduling and page residency these samples establish answer
parity and expose variability. They do not justify a default change.
To rerun, place each store under its arm name and `db` subdirectory,
then use the following command separately for `bsbm` and `lubm`.

```sh
python3 bench/vldb/pos_queries.py "$RELEASE" "$INPUTS/$LABEL.nt" "$STORES/$LABEL" \
  --label "$LABEL" --groups 12 --arms 500-measure 500-best 500-raw 1000-measure 1000-best rawV5 \
  > "$WORK/$LABEL-queries.jsonl"
```
