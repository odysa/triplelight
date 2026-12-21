# Incidence router diagnostics

These fixed controls use revision `f13a69a4b37da3cae21358f5e0046c8c9168565c`.
One worker ran on a shared host. The observer counts memory addresses of
metered packed-data reads. The counts cannot identify hardware misses or
latency. Protocol, costs and proof are in
[the grammar specification](../../../../../../../docs/unified-radical.md#a-bounded-crossing-between-head-and-posting-slots).

| Ledger | Graphs | Images | Ordered scans | Address and answer probes |
| --- | ---: | ---: | ---: | ---: |
| [Small](small.jsonl) | 8 | 16 | 96 | 61,540 |
| [Panel](panel.jsonl) | 10 | 20 | 120 | 81,920 |
| [Large](large.jsonl) | 1 | 2 | 2 | 8,192 |

All probes passed. The panel repeats the eight million-row synthetic
inputs and both real training inputs. For each, compare the sum across
requests in the grid layout to the reverse layout for the same operation.
The median ratio over the ten graphs was 0.373 for wire pages in SPO seeks
and 1.754 in POS seeks. For wire lines it was 0.526 and 1.626. The live
address model gave 0.326 and 1.662 for pages, 0.513 and 1.587 for lines.
The direction of all four comparisons held on every graph in that panel.
Grid images grew by 4.8% to 22.8%, with median factor 1.165. The full SPO
scan read more logical bytes in all ten cases. For the 1,600-row graphs
the grid never saved any wire pages on either SPO or POS.

## Ten million triples

The sorted input digest was
`6b78433760f3a1c8aa79f958fe34fc5f1925a1bfa1629299a4f57c17e5c56a8d`.
The ordinary streamed image exactly matched the archived monolithic
runs-reverse SHA-256
`a81c1a01f0750dabdf7e58e7d24bcfbf30913609897626b914995ef6b577287c`.
The grid image digest was
`fccf1b39ddefb13627cb6817db838e51fd1732fabf2830296cb3d3a69da5263c`.
The separate census confirmed 8,094,746 tokens, 530,218 provisional
heads, 530,219 final heads, 489 extensions and 489 patched slots.
Both builds used 124 sorted runs and exactly 194,273,904 temporary
bytes. The existing 240,000,000-byte input remained additional.

| Quantity | Reverse | Grid |
| --- | ---: | ---: |
| Index bytes without dictionary | 42,515,517 | 48,160,197 |
| Build process peak RSS bytes | 86,638,592 | 98,484,224 |
| Census peak RSS bytes | 2,981,888 | 2,981,888 |
| Separate readback and oracle peak RSS bytes | 594,477,056 | 596,541,440 |
| Complete SPO logical bytes | 9,844,353,112 | 14,464,975,960 |
| 512 SPO seeks, wire pages | 165,927 | 76,137 |
| 512 SPO seeks, wire lines | 255,128 | 195,230 |
| 512 SPO seeks, logical bytes | 7,788,888 | 10,958,024 |
| 512 POS seeks, wire pages | 28,922 | 41,794 |
| 512 POS seeks, wire lines | 58,326 | 103,964 |
| 512 POS seeks, logical bytes | 1,689,080 | 4,334,256 |

Each operation starts with an empty address set. A repeated address across
two operations counts twice. Even a single slot-to-label operation shows
why the metric matters. The grid reduces its total wire pages from 21,108
to 15,457 while increasing wire lines from 28,227 to 31,558. A complete
subject-side seek amortizes some extra lines across multiple local
accesses in the same row block. No general speedup follows from this.
Keep the original reverse layout available for posting-heavy operations.

From `bench/vldb/unified/radical`, verify the ledgers without rebuilding.

```sh
python3 -B study/fixtures/locality.py results/spans/routing/small.jsonl --baseline results/spans/small-periodic.jsonl
python3 -B study/fixtures/locality.py results/spans/routing/panel.jsonl --baseline results/spans/periodic.jsonl
python3 -B study/fixtures/locality.py results/spans/routing/large.jsonl
```

The last command also accepts `--rows` and `--image` to rehash the
sorted SPO dump and archived monolithic build when present.

## Sizing the reverse build at larger scales

[The phase model](../../../study/fixtures/sizing.py) takes independent
[SPO and POS counts](../../../study/fixtures/census.md). Recreate the
[synthetic sizing table](sizing.json) from the radical directory with

```sh
python3 -B study/fixtures/sizing.py --scenarios results/spans/routing/large.jsonl | cmp results/spans/routing/sizing.json -
python3 -B study/fixtures/sizing.py spo-census.txt pos-census.txt
```

These are projections, except for the measured 10M input counts. No WDBench
query or full WDBench graph has been opened for this analysis. File sizes
below exclude dictionary and filesystem overhead. Retaining the distinct
SPO dump costs another 24N bytes. Temporary run data are exactly 24C bytes.
A destination image and the temporary data can coexist during persistence.

| Scenario | Input GiB | Scratch GiB | Image ceiling GiB | Largest phase by length GiB | Largest phase by capacity GiB |
| --- | ---: | ---: | ---: | ---: | ---: |
| Observed 10M counts | 0.224 | 0.181 | 0.041 | 0.047 | 0.062 |
| Ten disjoint copies | 2.235 | 1.809 | 0.475 | 0.526 | 0.555 |
| WD-size, singleton heads, 400M labels | 28.019 | 28.019 | 12.944 | 13.831 | 16.567 |
| WD-size, singleton heads, 700M labels | 28.019 | 28.019 | 18.299 | 20.327 | 27.615 |
| WD-size, singleton heads, N labels | 28.019 | 28.019 | 23.862 | 27.946 | 45.180 |
| WD-size, split heads, 400M labels | 28.019 | 25.952 | 14.073 | 15.016 | 17.752 |

The disjoint 100M construction shifts both subject and object IDs by
500,000 per copy of the observed 10M graph while retaining predicate IDs.
No label crosses a copy boundary. S, H, D and C therefore scale by ten.
Every subject has degree 20. With b=65,536 each full batch holds 3,276
stars. Budget 20 extensions per possible seam, a separate patch for
each, and use H−1 provisional heads for the head-array growth scenario.
The actual number of extensions can be smaller. Other graph distributions
at the same N need their own census. Scratch cannot exceed 2.4 GB at 100M.

The WD-size cases take N=1,253,567,798, S=92,498,623 and P=8,604 from
the import domain report as scenario inputs. The source has 305,877,616
object codes and 33,580,954 shared codes, potentially including aliases.
These counts do not determine D, the number of distinct (p,o) values, or
C, the number of distinct maximal label runs. The 29-bit predicate and
subject ranges and 63-bit object range are *assumptions*. The
[frame measurements](../../../../../../../docs/adaptive-frames-v1/README.md)
do not give the full census. The singleton cases set C=N and H=S.
The split case sets C=N−S, H=2S−1, a maximum span of two, and budgets
19,200 changes. These sensitivity examples are not estimates of frequencies
on the real graph. With a 31 GiB host even the 700M-label capacity scenario
leaves little room for transient buffers. Count before launching.

**Bounds independent of degree estimates.** A head of length l owns at
least l triples and there are at most S distinct intervals of each length.
Thus N≥5H−(4+3+2+1)S, giving H≤435,710,805 at these scenario counts.
Every nonsingleton head also consumes at least one extra triple relative
to the token count, so H≤S+N−C. Every continuation adds an incidence
beyond its original token and each changed slot needs a continuation.
Consequently K≤min(C,J) and J≤N−C. These inequalities allow large
changes on adversarial inputs. A laminar active stack is bounded by b
because every covering interval contributes a separate label and giants
always have one isolated head.

**Inventory.** The image ceiling uses the measured column ranges where
available, the maximum possible endpoint or parent delta, at most 2C/17
cycle samples, 64-bit rounding for each column and 237 bytes of framing.
For H0 provisional heads, the correction pass can simultaneously hold
24H0 bytes of heads, 16J bytes of extensions, 32K bytes of moves and
three eight-byte arrays over H while retaining the subject column.
Later the merge can retain the complete subject catalog, move records,
packed (p,o) labels, packed posting slots and 8(D+1) bytes of label
boundaries. At cycle construction the label boundaries are packed but
temporary cycle masks, ranks and sample lists coexist with them.

The length column uses logical lengths. Capacity models doubling from
four entries on append, or from the preallocated H0 and H0+1 for
head vectors. It allows twice the subject count for bulk ID copies.
Both include 512b bytes as the local-batch allowance, including rule
records, labels, input buffers and local sorting. The merge model adds
128 bytes per run for descriptors and heap entries beyond the sliding
windows. These planning allowances do not bound the allocator.
Neither column includes temporary old-plus-new copies on reallocation,
fragmentation, retained pages, stack, libraries, page cache, the input
producer or a validation process. Actual 10M construction peak was
86,638,592 bytes against 66,730,432 modeled by capacity. Scaling that
ratio to another graph or allocator is unjustified.

**Disk access.** With R=⌈C/b⌉ sorted runs, the current implementation
fills at most min(2048,max(1,⌊8 MiB/(24R)⌋)) records at a time from
each. Count a refill for each partial final window too. The model predicts
3,953 refills at 10M and 287,793 on the disjoint 100M example. At C=N
in the WD-size cases 19,128 runs get only 432 bytes each, for 69,644,781
refills and the same number of explicit logical seeks. Filesystem caching
can alter device traffic. This is a separate scalability risk even where
the memory estimate fits.

## Using native SPO and POS scans

The [migration protocol](../../../../../../../docs/unified-radical.md#migrating-a-pair-of-existing-ordered-scans)
ran from `822ba9e75c3a145b9e08485fb417a847f67f5b93`. The
[eight-input panel](dual-panel.jsonl) passed all 48 ordered scans and
the [ten-million input](dual-large.jsonl) passed full streaming SPO
equality. All nine images had exactly the previously archived reverse
image hashes, byte counts and disjoint size fields.

| Graph | POS preparation peak RSS B | Conversion peak RSS B | Output B |
| --- | ---: | ---: | ---: |
| Identical | 27,721,728 | 3,571,712 | 277 |
| Cluster | 27,721,728 | 5,750,784 | 1,336,501 |
| Stripe | 27,721,728 | 8,634,368 | 3,932,773 |
| Shift | 27,721,728 | 5,046,272 | 648,885 |
| Unique | 27,721,728 | 13,893,632 | 8,719,021 |
| Wide | 27,721,728 | 20,103,168 | 13,719,021 |
| GO terms | 5,554,176 | 4,784,128 | 550,309 |
| Citations | 12,304,384 | 4,472,832 | 1,279,381 |
| Split-skew 10M | 243,843,072 | 56,950,784 | 42,515,517 |

On 10M, the converter used no temporary file. It scanned both
240,000,000-byte ordered streams once. The archived single-input
builder had used 194,273,904 temporary bytes and 86,638,592 peak
resident bytes. The distinction matters if POS is missing. Sorting
the raw input into POS here required a separate 240,000,000-byte file
and a process whose peak exceeded both index builders. On the
identical graph even the single-input builder's entire temporary file
was just 384 bytes for 16 tokens.

For the 10M case, the original SPO and final image retain the hashes
above. The temporary physical POS file SHA-256 was
`eeff8684bbaa6495a1ef72e3d6f7577b5d4612287906b640d1d3ede97e2f8e8d`.
The separate final verifier peaked at 113,098,752 resident bytes.
These are single local starts on a shared host. No isolated timing
or physical device measurements are inferred.

The recorded `rank_bytes` counts the accelerator and giant-rank list.
A consecutive subject domain uses neither. `lookup_bytes` counts
nominal packed reads for domain and head lookup during the POS phase.
It excludes direct accesses to plain arrays and all other phases.
Verify from the radical directory with

```sh
python3 -B study/fixtures/migration.py results/spans/routing/dual-panel.jsonl
python3 -B study/fixtures/migration.py results/spans/routing/dual-large.jsonl --large
```

## One raw SPO pass with an ordinal log

The [expiration-order construction](../../../../../../../docs/unified-radical.md#a-single-sequential-ordinal-log-from-spo-alone)
ran from `3681d05470be79c1e1c7b57aa4aef0ea68669057`.
The [panel](journal-panel.jsonl) passed 48 ordered scans. The
[10M build](journal-large.jsonl) passed a full independent SPO
comparison. Every image matched its prior hash and all component sizes.
The temporary log occupied 4C bytes even on the rows with D=C unique
labels. The earlier merge wrote 24C. The tradeoff is the resident label
dictionary and scattered updates to the posting array.

| Graph | Labels D | Tokens C | Earlier merge peak B | Log build peak B | Log B | Log + image B |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Identical | 16 | 16 | 4,767,744 | 3,555,328 | 64 | 341 |
| Cluster | 128,500 | 128,500 | 9,863,168 | 12,861,440 | 514,000 | 1,850,501 |
| Stripe | 128,500 | 1,000,000 | 20,922,368 | 15,122,432 | 4,000,000 | 7,932,773 |
| Shift | 58,838 | 58,838 | 11,632,640 | 8,503,296 | 235,352 | 884,237 |
| Unique | 1,000,000 | 1,000,000 | 32,702,464 | 65,175,552 | 4,000,000 | 12,719,021 |
| Wide | 1,000,000 | 1,000,000 | 39,845,888 | 74,022,912 | 4,000,000 | 17,719,021 |
| GO terms | 24,252 | 61,418 | — | 5,865,472 | 245,672 | 795,981 |
| Citations | 23,180 | 346,597 | — | 6,897,664 | 1,386,388 | 2,665,769 |
| Split-skew 10M | 1,390,632 | 8,094,746 | 86,638,592 | 127,696,896 | 32,378,984 | 74,894,501 |

Earlier peaks are [maximum RSS over two synthetic starts](../../ingest/ingest-1m.json)
or [one 10M start](large.jsonl). The earlier summary omits the two
public graphs' peaks. Each log build ran once on a shared host,
including footprint diagnostics. Peaks vary with allocator behavior.
Log and image lengths coexist before the log is removed for verification.
They exclude the input, filesystem overhead and the shared RDF dictionary.

For 10M, file traffic through image persistence was 347,273,485 B from
one raw SPO scan, one log write and read, and one image write. The prior
merge used 671,063,325 B on this measure. Migration from two existing
ordered raw dumps requires 522,515,517 B and had the lowest conversion
peak of these three. Native compressed store scans have different
physical traffic. The 10M log verifier ran separately at 110,837,760 B
peak RSS. Its 9,844,353,112 nominal packed read bytes are a reminder that
reconstructing all SPO from the reverse image is expensive.

During the 10M log replay, the cursor pairs, head ranges, log and
10,877,315 output word updates account for 199,522,280 logical read
bytes including the final capacity checks. The cursor advances and word
updates account for 119,397,504 logical write bytes. These quantities
overlap with file traffic and omit dictionary lookups in the first
pass. The separate cold aligned eight-way LRU models report line fills
as follows.

| Replay array | Distinct lines | 32 KiB misses | 2 MiB misses | 2 MiB misses / distinct |
| --- | ---: | ---: | ---: | ---: |
| Cursor | 173,829 | 6,423,710 | 1,372,589 | 7.90 |
| Output | 363,632 | 8,191,796 | 5,387,089 | 14.81 |

In the panel the 2 MiB output ratio ranges from 1 on both public
graphs to 11.44 on Wide. For Citations the entire array fits in 2 MiB
but the ratio for 32 KiB is 20.46. These are modeled replay accesses
only. No hardware miss rate, elapsed speedup or performance ranking
follows. Check the receipts from the radical directory with

```sh
python3 -B study/fixtures/journal.py results/spans/routing/journal-panel.jsonl
python3 -B study/fixtures/journal.py results/spans/routing/journal-large.jsonl --large
```
