# Subject grammar, first training run

[The protocol](../../../../../docs/unified-radical.md) and driver were
committed in 7a591bde54cb198036cb67b7ad0a791ccf6a2644. The original
[ledger](balanced-1m.gz) retains all process results and samples. The
[summary](balanced-1m.json) is generated directly from the ledger.

**Shared-host structural diagnostics.** All 48 processes completed and
each of 288 complete ordered scans on reopened images agreed with a
separately sorted input. Sampled answer sums also matched across all
three indexes. There were 42 synthetic processes and six structural-only
real observations. The synthetic controls use two mirrored starts. Small
timing samples and contention limit conclusions.

## Synthetic sets with one million triples

Columns give grammar token and production counts, serialized bytes per
triple for all three layouts, and median time in milliseconds to build
the balanced grammar from sorted IDs. The last two layouts are restarted
front-coded independent permutations. No term dictionary is included.

| Graph | Tokens | Productions | Grammar | Three | Six | Grammar build ms |
|---|---:|---:|---:|---:|---:|---:|
| identical | 16 | 1 | 0.00024 | 7.992 | 15.985 | 12.6 |
| cluster | 152,496 | 64,212 | 1.90602 | 9.049 | 18.055 | 31.3 |
| stripe | 1,000,000 | 62,500 | 5.24523 | 10.770 | 20.636 | 78.6 |
| five | 504,832 | 31,552 | 3.65358 | 9.542 | 18.845 | 52.2 |
| hub | 875,002 | 62,501 | 10.09596 | 13.860 | 27.841 | 122.0 |
| random | 1,000,000 | 62,500 | 9.90646 | 15.392 | 31.035 | 118.1 |
| wide | 1,000,000 | 62,500 | 15.40646 | 16.898 | 34.426 | 118.5 |

The identical-star case is an extreme. One rule covers 62,500 consecutive
subjects, giving a 243-byte index. Moving from clusters to stripes changes
token count by a factor of 6.56 while preserving the shared labels'
frequencies. No choice of ordered binary grouping can recover the stripes.
The random case shares no labels. Its space advantage over three front-coded
copies comes from the packed representation and navigation choices alone.
Wide IDs cost another 5.5 bytes per triple.

The grammar's costs can outweigh its storage reduction. On random data
its median build took 118 ms against 91 ms for three orders. Its full
PSO scan took 269 ms against 8.5 ms for six orders. The heap inserts a
position per returned row and may need hundreds of thousands of initial
streams. For clusters, forward access took a median 1,562 ns against
542 ns for either permutation control. In contrast, counting the
intersection of two reverse probes took a median 708 ns against 5,354 ns
for three orders. The largest whole-process peak for the grammar was
about 225 MiB, including the oracle. See the summary for all counters,
timing quantiles, first and repeat process outputs and cases that regress.

## Structural observations on training dumps

The supplied GO-basic subset has 71,496 triples. The citation graph has
352,807. Both use the same term IDs, dictionary bytes and duplicate
semantics as their supplied native store. Native totals count the
production manifest. The prototype adds only the unchanged dictionary
to its own complete image and lacks production transaction facilities.
Source and dictionary hashes are in the ledger. No real timing comparison
is made here.

| Graph | Tokens / triples | Grammar image B/t | Charged transpose B/t | Grammar + dictionary B/t | Native total B/t |
|---|---:|---:|---:|---:|---:|
| GO-basic subset | 0.92917 | 8.5863 | 2.7407 | 11.6568 | 15.4046 |
| Citations | 0.99290 | 4.5884 | 2.0349 | 5.0284 | 10.2387 |

Token reduction accounts for at most 7.08% and 0.71% of the original
edge count respectively. The byte savings cannot be attributed to
factoring from these comparisons. The next experiment needs a matched
flat layout with the same packed label catalog and no factoring.

Three two-arm aggregate calls produce total multiplicities 22,635 and
34,686,525. The grammar reconstructed zero full triples, but its logical
read meter recorded 17,866,104 and 8,542,776 bytes. The three-order
control reconstructed 214,488 and 1,058,421 triples and charged 2,946,129
and 4,336,248 logical bytes. The counters use different physical units
within each encoding and include repeated accesses. A low row count
does not imply low byte traffic.

```sh
cd bench/vldb/unified/radical
python3 -B study/ledger.py results/balanced-1m.gz | cmp - results/balanced-1m.json
```

## Matched grouping ablation

The second [ledger](local-1m.gz) and [summary](local-1m.json) cover the
same 48 processes and 288 ordered scans at revision
b07065fb0f1e300efeaaf1852676896c540b292b. All finished and agreed.
All layouts use the same dictionary, ID order, packed label catalog,
bidirectional posting maps and query code. Flat suppresses sharing.
Balanced intersects siblings. Local selects ordered trees within fixed
windows of up to 32 subjects. Selection and grouping are included in
each build. No layout reorders the triples to improve clustering.

| Graph | Flat B/t | Balanced B/t | Local B/t | Build ms flat / balanced / local |
|---|---:|---:|---:|---:|
| identical | 2.65653 | 0.00024 | 0.00024 | 65.5 / 16.5 / 22.8 |
| cluster | 5.24523 | 1.90602 | 1.84455 | 76.1 / 34.2 / 50.3 |
| stripe | 5.24523 | 5.24523 | 5.24523 | 75.8 / 86.3 / 97.8 |
| five | 5.85647 | 3.65358 | 2.29531 | 68.0 / 64.1 / 116.8 |
| hub | 10.37720 | 10.09596 | 10.09596 | 118.7 / 113.3 / 119.5 |
| random | 9.90646 | 9.90646 | 9.90646 | 116.7 / 119.5 / 129.6 |
| wide | 15.40646 | 15.40646 | 15.40646 | 108.4 / 122.2 / 127.7 |
| GO-basic subset | 7.19698 | 8.58626 | 8.37153 | structural only |
| Citations | 4.42831 | 4.58844 | 4.57606 | structural only |

Bytes per triple exclude the identical dictionary. Each synthetic build
time is the median across two process starts on a shared host.
The short runs of five subjects are the best case for changing grouping.
Local reduces 504,832 tokens to 226,176 while building 82% more slowly
than balanced. The random graph pays for grouping with no benefit.

**Both real layouts are smaller with sharing disabled.** Local reduces
the GO-basic token count from 71,496 to 62,025 and the citation count from
352,807 to 347,040. Introducing non-singleton groups makes their boundaries
and parent links explicit. The extra bytes outweigh the drop in token
count. The flat layout plus dictionary costs 10.26751 and 4.86822 B/t,
respectively. Minimizing token count alone is a poor storage objective
on these graphs.

```sh
cd bench/vldb/unified/radical
python3 -B study/ledger.py results/local-1m.gz | cmp - results/local-1m.json
```

## Single incidence mapping

At revision 8b645a5fffced97ff1c4fdc11a8093519c2375fa the third
[ledger](cycles-1m.gz) and [summary](cycles-1m.json) compare six variants.
All 96 processes and 576 full reopened scans succeeded. The two single
directions have identical serialized sizes in this sample. A permutation
and its inverse have the same cycle lengths. Packed shortcut distributions
can differ on other instances.

| Graph | Balanced two maps | Balanced single | Flat two maps | Flat single |
|---|---:|---:|---:|---:|
| identical | 0.00024 | 0.00028 | 2.65653 | 2.96297 |
| cluster | 1.90602 | 1.66475 | 5.24523 | 3.93278 |
| stripe | 5.24523 | 3.93277 | 5.24523 | 3.93277 |
| five | 3.65358 | 2.92300 | 5.85647 | 4.41902 |
| hub | 10.09596 | 8.61944 | 10.37720 | 8.68975 |
| random | 9.90646 | 8.21902 | 9.90646 | 8.21902 |
| wide | 15.40646 | 13.71900 | 15.40646 | 13.71900 |
| GO-basic subset | 8.58626 | 7.22408 | 7.19698 | 5.73108 |
| Citations | 4.58844 | 3.52389 | 4.42831 | 3.35621 |

Index B/t includes all framing and shortcuts. Adding the unchanged
dictionary to the flat single layout gives 8.80161 B/t for GO-basic
and 3.79612 for citations. Their sampled predecessor arrays consume
9,504 and 52,392 bytes, respectively. The flat single layout pays more
on identical neighborhoods, as predicted for a dense incidence matrix.

**Inverse lookup is expensive.** The following shared-host medians
use the balanced grammar. F and R indicate the direction of the direct
slot map. Forward and reverse report complete adjacency calls. The
intersection column counts common subjects without emitting them.

| Graph | Map | Forward ns | Reverse ns | Intersection ns | Star ms | Open ms |
|---|---|---:|---:|---:|---:|---:|
| cluster | both | 1,042 | 1,042 | 417 | 3.55 | 7.99 |
| cluster | F | 2,792 | 3,459 | 5,020 | 44.54 | 67.71 |
| cluster | R | 5,250 | 2,000 | 2,292 | 96.79 | 68.94 |
| stripe | both | 584 | 1,625 | 1,959 | 4.65 | 14.88 |
| stripe | F | 1,709 | 84,916 | 164,584 | 76.46 | 587.95 |
| stripe | R | 7,479 | 33,542 | 65,042 | 286.84 | 634.11 |
| random | both | 792 | 209 | 583 | 4.66 | 55.18 |
| random | F | 667 | 625 | 2,708 | 4.90 | 693.54 |
| random | R | 7,312 | 375 | 875 | 165.93 | 640.75 |

On stripes, the F map reduces bytes by 25% but reads 20,999,168
logical bytes for 127 reverse probes, against 748,200 with two maps.
Even the R version reads 8,764,392 bytes. Its direct slot lookup still
has to recover a head by binary search. Random labels each have exactly
one owner, removing this search for the forward direction. The F version
then reads exactly the same number of logical bytes as two maps on
forward probes and star counts, despite timing variation. Opening
validates every incidence, so the cost of an inverse walk is paid at
least once per token.

On the flat GO-basic layout, the F map raises logical reads for the
three two-arm counts from 13,629,552 to 97,040,016. The R map raises
them to 253,836,504. All three versions emit the same bag count and
reconstruct zero full triples. The storage reduction fails to guarantee
an execution benefit.

```sh
cd bench/vldb/unified/radical
python3 -B study/ledger.py results/cycles-1m.gz | cmp - results/cycles-1m.json
```

## Maximal runs and crossing spans

At c6d131051503932d359704755e9eab5ae11330ba the fourth
[ledger](runs-1m.gz) and [summary](runs-1m.json) add shifted
neighborhoods and complementary prefix and suffix labels. All 120
processes and 720 ordered scans of reopened images agreed.
Index bytes per triple below exclude the unchanged dictionary.
The single column gives the maximal-run layout with one incidence
mapping. Both orientations had identical bytes in this sample.

| Graph | Flat | Balanced | Local | Runs | Single |
|---|---:|---:|---:|---:|---:|
| identical | 2.65653 | 0.00024 | 0.00024 | 0.00024 | 0.00028 |
| cluster | 5.24523 | 1.90602 | 1.84455 | 1.55714 | 1.33650 |
| stripe | 5.24523 | 5.24523 | 5.24523 | 5.24523 | 3.93277 |
| five | 5.85647 | 3.65358 | 2.29531 | 1.80333 | 1.51262 |
| hub | 10.37720 | 10.09596 | 10.09596 | 10.09596 | 8.61944 |
| random | 9.90646 | 9.90646 | 9.90646 | 9.90646 | 8.21902 |
| wide | 15.40646 | 15.40646 | 15.40646 | 15.40646 | 13.71900 |
| shift | 4.55363 | 2.00088 | 1.96955 | 0.75042 | 0.64889 |
| cuts | 2.63871 | 0.04768 | 0.04768 | 0.01923 | 0.01700 |
| GO-basic subset | 7.19698 | 8.58626 | 8.37153 | 9.07233 | 7.69706 |
| Citations | 4.42831 | 4.58844 | 4.57606 | 4.67953 | 3.62629 |

For each selected synthetic family, the first value below is balanced
and the second is maximal runs. Each has two incidence maps. Times are
medians on a shared machine. Build and complete SPO scans use two
measurements per cell. The weighted star count uses six.

| Graph | Tokens | Build ms | Star ms | Forward ns | Full SPO ms |
|---|---:|---:|---:|---:|---:|
| cluster | 152,496 / 128,500 | 29.58 / 27.36 | 3.48 / 3.24 | 834 / 833 | 25.50 / 25.68 |
| five | 504,832 / 200,000 | 49.39 / 30.28 | 2.33 / 0.98 | 750 / 583 | 20.63 / 16.45 |
| shift | 243,039 / 58,838 | 40.72 / 19.28 | 6.15 / 2.24 | 980 / 1,062 | 31.38 / 55.78 |
| cuts | 9,977 / 1,999 | 7.73 / 5.94 | 0.14 / 0.13 | 6,250 / 27,542 | 24.05 / 59.20 |

Shift and cuts require crossing mode. On the cut construction every
subject participates in 1,000 runs. Its 127 forward probes inspect
12,489,336 logical bytes against 1,983,088 for balanced. Reverse
intersection counts took 167 ns against 250 ns and the weighted sweep
still uses no reconstructed triples. On wide, the sort of all one
million runs raises peak process RSS from 222 to 255 MiB.

**Real inputs again favor the flat layout.** On the ontology the run
count falls from 66,432 to 61,418. Navigation rises from 69,280 to
117,392 bytes. The citation graph saves only 3,705 tokens and spends
37,416 more navigation bytes. Three aggregate calls on GO-basic now
inspect 31,701,360 logical bytes against 17,866,104 for balanced.
The run token optimum is a poor default on these graphs. Layout
selection should price both link metadata and the cost of losing the
ancestor-only execution path.

```sh
cd bench/vldb/unified/radical
python3 -B study/ledger.py results/runs-1m.gz | cmp - results/runs-1m.json
```

## Positive reachability, including setup

The [weighted traversal ledger](path-weighted.gz) and
[summary](path-weighted.json) use e26bd03b84a26020d9a1d2e15719cc3a9d8151c4.
All 440 method observations from 70 processes matched independent
positive DFS. For each paired cell below the first number is indexed
BFS on the reopened maximal-run grammar, and the second is the
grammar-derived graph with SCC discovery and weighted propagation.
Both use two incidence maps. There are two starts per synthetic cell on
a shared machine. The method ordering reverses on the second start.
These small-sample medians characterize contrasting cases and cannot
establish production performance.

| Graph | One edge ms | Both sampled ms | One target ms | BFS rows, both | Direct tokens | Graph arcs |
|---|---:|---:|---:|---:|---:|---:|
| complete | 0.009 / 0.048 | 1.742 / 0.050 | 0.058 / 0.044 | 31,776 | 1,024 | 3 |
| layers | 0.009 / 0.423 | 261.755 / 0.431 | 7.098 / 0.448 | 8,505,345 | 8,192 | 637 |
| shift | 0.015 / 1.327 | 579.875 / 1.339 | 3.625 / 1.338 | 8,259,521 | 4,159 | 41,085 |
| islands | 0.009 / 0.211 | 4.876 / 0.203 | 0.056 / 0.213 | 131,072 | 4,096 | 318 |
| chain | 0.023 / 28.415 | 445.673 / 28.462 | 9.824 / 21.708 | 1,079,297 | 65,536 | 327,677 |
| sparse | 0.011 / 9.200 | 193.906 / 12.294 | 3.880 / 8.401 | 1,180,488 | 65,524 | 131,070 |

The direct solver reconstructed zero full triples and rebuilt its
graph for every request. Indexed BFS won every direct-edge query
above. The largest setup bound here was 48,759,768 bytes for the
sampled chain. Its segment graph has five times as many arcs as
original edges. On complete, the direct solver with flat storage
took **more** time than indexed BFS for the sampled endpoint product.
The complete source was already a single rule in the grouped layouts.

Disconnected island endpoints yielded zero with both methods. The
solver used 4,096 tokens and built 318 arcs, then retired all components
without mask propagation. Its median time was 0.320 ms against 3.823
ms for indexed BFS. With just one target on the same graph, the indexed
method answered the negative query faster.

In the real structural cases, sampling both sides produced 2,906
weighted matches on citations and none on GO-basic. The indexed
citation traversal reconstructed 3,862,414 triples and charged
697,258,016 logical bytes. The solver read 346,597 incidence tokens
and charged 14,593,688 index bytes. It built 460,531 arcs and applied
92,801 live mask ORs. On GO-basic the indexed traversal reconstructed
438 triples and charged 815,776 bytes. The direct projection read
48,312 tokens and charged 6,175,120 bytes. Its 231,823 arcs yielded no
live component. Logical reads omit temporary graph accesses and
therefore cannot establish elapsed-time improvements.

```sh
cd bench/vldb/unified/radical
python3 -B study/paths.py results/path-weighted.gz | cmp - results/path-weighted.json
```

## Exact paired citation demand

The [paired citation receipt](citations-demand.json) verifies the entire
352,807-row dump against 27,771 sorted bracketed IRIs. The two supplied
VALUES arms include duplicate and absent IDs. The 42 distinct demands
produce 30 distinct matching pairs with total multiplicity 42. Every
layout agrees with the independent Python and Rust oracles.
The balanced direct solver reads 350,302 stored tokens, constructs
462,347 arcs and propagates over 88,402 live arcs. It charges 14,606,320
logical index bytes and 44,038,440 bytes of scratch capacity. Indexed
BFS reconstructs 1,190,675 triples and charges 152,558,760 index bytes.
The direct route reconstructs no triples. Its substantial setup means
this comparison alone gives no reason to prefer it over a selective
bidirectional meet algorithm. No timing or HTTP result is inferred.

```sh
cd bench/vldb/unified/radical
rustc +1.100.0 --edition=2021 -O -D warnings study/paths.rs -o "$OUT/paths"
python3 -B study/paired.py "$SOURCE" "$OUT/paths" | cmp - results/citations-demand.json
```

## Stream construction and exact readback

The [one-million ledger](ingest/ingest-1m.gz), [one-million summary](ingest/ingest-1m.json),
[ten-million ledger](ingest/ingest-10m.gz) and [ten-million summary](ingest/ingest-10m.json)
use revision a12cd885f8aefaedb733e68d506a8ad533bf8b06. All 42 smaller
builds passed 252 complete order checks. In every dataset with a
monolithic build the stitched image had its exact SHA-256 digest. Four
additional ten-million builds passed 24 complete order checks, verifying
240 million emitted rows independently of the timed construction.
Only the smaller stage has a monolithic memory control. The subsequent
stage uses the identical executable.

The first table gives one-million throughput in millions of generated
sorted triples per second including the final synchronized image write.
Each rate uses the median elapsed time of two starts. Whole retains
the input. Cut limits the block size and breaks runs at boundaries.
Carry stitches them. RSS is the maximum of the two construction process
peaks in MiB. No dictionary, RDF parser or initial SPO sort is included.

| Graph | Whole rate | Cut rate | Carry rate | Whole RSS | Carry RSS | Continued runs |
|---|---:|---:|---:|---:|---:|---:|
| identical | 26.47 | 31.92 | 31.16 | 28.1 | 4.5 | 240 |
| cluster | 19.83 | 17.75 | 14.09 | 44.2 | 9.4 | 210 |
| stripe | 7.70 | 5.21 | 1.77 | 114.3 | 20.0 | 0 |
| shift | 22.96 | 23.18 | 21.66 | 36.4 | 11.1 | 225 |
| unique | 5.16 | 5.02 | 5.01 | 153.4 | 31.2 | 0 |
| wide | 5.26 | 4.81 | 4.77 | 156.5 | 38.0 | 0 |

The stripe outlier stays in the table. Its two stitched starts took
195 and 933 ms wall time but only 0.16 and 0.17 seconds of process
CPU. The host was shared. Even outside this case the approach usually
slowed the build despite its lower peak memory. It imposes spill
traffic where the whole-input version used no temporary disk.
The 240 continuations on identical refer to sixteen distinct patched
slots extended through fifteen boundaries. On the structural training
inputs the block size left only a single continuation in GO-basic and
zero in citations. No evaluated graph triggered a giant-star cut.

The next table describes single ten-million observations. Peak resident
memory covers the construction process alone. Verification uses a
separate process, with the full query runtime and query workspace.
The spill stays on disk beside the image until verification finishes.

| Graph | Tokens | Spill bytes | Image bytes | RSS MiB | CPU s | Build ms | Write ms | Rate M/s |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| cluster | 1,285,000 | 30,840,000 | 15,889,973 | 61.8 | 0.44 | 431.8 | 31.0 | 21.61 |
| shift | 588,250 | 14,118,000 | 7,978,437 | 45.1 | 0.33 | 323.0 | 37.0 | 27.78 |
| unique | 10,000,000 | 240,000,000 | 97,890,893 | 219.0 | 3.58 | 3,518.8 | 136.3 | 2.74 |
| wide | 10,000,000 | 240,000,000 | 147,890,893 | 260.4 | 3.79 | 4,000.6 | 337.0 | 2.31 |

The unique and wide builds merge 153 temporary runs each. Their
external label sort carries every row. At 14.79 B/t without a
dictionary, wide misses the proposed total-space target on this
synthetic graph. The largest measured allocation on disk was
394,375,168 bytes for the wide temporary file plus image. The single
ten-million observations do not establish a scalable ingestion speedup.

```sh
cd bench/vldb/unified/radical
python3 -B study/ingest.py results/ingest/ingest-1m.gz | cmp - results/ingest/ingest-1m.json
python3 -B study/ingest.py results/ingest/ingest-10m.gz | cmp - results/ingest/ingest-10m.json
```

## Fixed-order rectangle partitions

The [exhaustive receipt](rect/partitions.json) covers every 4×4 binary
matrix including holes, empty rows and diagonal contacts. Starting with
vertical runs and merging equal intervals across columns yields a
minimum-cardinality disjoint partition in 53,495 of the 65,536 cases.
Choosing the smaller of the two orientations raises that count to
64,114. The largest ratios were 5/3 and 4/3. The witness masks store
columns consecutively from the least significant bit. Larger combs
approach the general bounds of three and two. These counts concern
rectangles alone. A rare subject can defeat sharing of whole signatures,
and bytes also depend on interval endpoints and access directories.

```sh
cd bench/vldb/unified/radical
python3 -B study/bounds.py | cmp - results/rect/partitions.json
```

## Two-sided interval images

The [storage records](rect/axis.gz), [storage summary](rect/axis.json),
[positive path records](rect/paths.gz) and [path summary](rect/paths.json)
use 346f5de4bd7db7ac41de71080ed42257ef384c24. All 110 storage processes
passed the complete six-order checks and cross-layout answer comparisons.
All 560 method observations from 90 positive-path processes agreed with
independent traversal. Every direct traversal reconstructed zero triples.
The maximum measured synthetic process RSS across the storage study was
414.8 MiB. Timings use two starts per synthetic cell on a shared host.
Similar inputs and even identical serialized layouts can show substantial
timing variation. No policy was selected using these measurements.

**Reverse slot map, one million triples.** The first number in each
cell uses vertical runs and singleton label spans. The second pays to
construct both rectangle orientations and selects the smaller incidence
count. Durations are medians in milliseconds. The validation timer is
inside open, beginning after reading columns and checking permutation
shortcuts.

| Graph | Incidences | Bytes | Build | Open | Relation validation |
|---|---:|---:|---:|---:|---:|
| flip | 1,000,000 / 2,498 | 2,823,045 / 12,208 | 137.55 / 260.31 | 720.82 / 1.75 | 680.08 / 1.70 |
| comb | 400,006 / 400,006 | 3,346,581 / 3,346,581 | 75.20 / 246.01 | 219.17 / 259.86 | 209.24 / 249.17 |
| singleton | 1,000,000 / 1,000,000 | 7,500,237 / 7,500,237 | 122.56 / 445.96 | 92.98 / 89.41 | 84.06 / 80.66 |
| skew | 1,000,000 / 500,001 | 8,687,749 / 8,625,304 | 105.34 / 361.56 | 274.03 / 95.17 | 259.38 / 86.06 |
| identical | 16 / 1 | 277 / 312 | 21.09 / 21.00 | 0.40 / 0.39 | 0.39 / 0.39 |
| cluster | 128,500 / 63,500 | 1,336,501 / 1,267,432 | 49.95 / 74.39 | 72.70 / 32.79 | 66.26 / 31.34 |
| shift | 58,838 / 58,838 | 648,885 / 648,885 | 40.36 / 62.57 | 17.70 / 16.92 | 16.46 / 15.80 |
| hub | 875,002 / 812,501 | 8,619,437 / 10,318,760 | 232.72 / 717.09 | 1,421.43 / 1,072.70 | 1,374.64 / 1,032.26 |
| random | 1,000,000 / 1,000,000 | 8,219,021 / 8,219,021 | 266.17 / 999.49 | 1,430.45 / 1,494.94 | 1,342.35 / 1,454.63 |
| wide | 1,000,000 / 1,000,000 | 13,719,005 / 13,719,005 | 318.71 / 945.87 | 1,331.11 / 1,005.32 | 1,264.81 / 952.18 |

The flipping owner breaks complete-signature grouping on every column.
That layout retained 1,000,000 slots while either independent orientation
used 2,498. In the skew control the slot count almost halved but the
image saved less than one percent. On hub the explicit receiver directory
outweighed a reduction of 62,501 slots. On shift horizontal merging
alone yielded 102,943 slots and 1,297,968 bytes, almost twice the image
of the other direction. On random the extra construction produced
no sharing. Open can cost more than construction and the validation
loop accounts for most of the time on these inputs.

**Structural training sets.** With the same external dictionary, GO-basic
grew from 10.76760 to 12.08072 B/t and citations from 4.06620 to 4.31199.
On citations, three star counts inspected 45,307,776 logical index bytes
before and 3,160,599,648 after adding explicit receiver spans. With unit
spans a whole predicate can use the number of matching slots. Variable
widths require every covered slot to be recovered through the inverse
permutation and its width read, even when most slots have width one.
This is a serious reversal for an aggregate which returns one number.

### Positive-path projection

Both columns in each pair use the direct solver with both endpoint
lists sampled. They use the same layouts as above. The smaller skew
and flip cases have 65,536 and 262,144 triples respectively. The bound
is the conservative query-local scratch admission in bytes.

| Graph | Incidences | Graph arcs | Scratch bound | Logical index bytes |
|---|---:|---:|---:|---:|
| square | 1,000 / 1 | 3 / 4 | 113,640 / 1,776 | 141,200 / 12,632 |
| layers | 8,192 / 128 | 637 / 1,019 | 999,384 / 141,960 | 2,317,328 / 40,224 |
| shift | 4,159 / 4,159 | 41,085 / 41,085 | 3,554,088 / 3,554,088 | 847,040 / 847,040 |
| islands | 4,096 / 64 | 318 / 508 | 500,208 / 71,328 | 1,042,016 / 26,280 |
| chain | 65,536 / 65,536 | 327,677 / 327,677 | 48,759,768 / 48,759,768 | 12,063,984 / 12,063,984 |
| sparse | 65,524 / 65,524 | 131,070 / 131,070 | 15,730,096 / 15,730,096 | 19,057,776 / 19,057,776 |
| flip | 261,377 / 767 | 264,446 / 5,123 | 19,319,648 / 725,816 | 49,208,984 / 212,064 |
| skew | 65,536 / 32,769 | 229,377 / 393,216 | 38,012,216 / 56,099,984 | 27,784,216 / 6,164,296 |
| GO-basic | 48,312 / 48,157 | 231,823 / 278,161 | 31,976,008 / 41,033,960 | 19,313,496 / 18,565,560 |
| citations | 346,597 / 342,535 | 460,531 / 546,489 | 43,967,064 / 85,723,976 | 108,158,448 / 104,540,688 |

On flip the direct method went from 28.225 to 0.280 ms, including
building the query graph every time. Indexed BFS took 9.637 and 1.306
ms respectively. On skew the new graph took 18.435 ms against the
corresponding BFS at 17.750 ms, and one direct edge cost 20.577 ms
against 0.009 ms. The second segment tree can double memory on sparse
receiver groups. Citation scratch almost doubled for a 3.3% decrease
in logical reads. Work on temporary graph arrays is excluded from index
reads. No speed conclusion about the real graphs follows.

```sh
cd bench/vldb/unified/radical
python3 -B study/ledger.py results/rect/axis.gz | cmp - results/rect/axis.json
python3 -B study/paths.py results/rect/paths.gz | cmp - results/rect/paths.json
```

## Exact and query-weighted geometry

The [mixed-cut oracle](rect/mixed.json) covered 99,124 vertical-cut
subsets of all 65,536 four-by-four matrices. It found 54,029 with
multiple four-connected components, 41,678 diagonal contacts, 593
cases with holes under eight-connected exterior reachability, 256 with
strict chord crossings and 12,867 with shared chord endpoints.
The categories overlap. Mixed tilings improved over either fixed
orientation on exactly 1,422 inputs.

The [independent frontier check](rect/pareto.json) compared every
undominated pair of rectangle count and vertical seam positions.
The two constructions agreed on all grids. There were 53,495 inputs
with one such pair, 11,546 with two, 493 with four and two with five.
The first largest frontier has column-major mask 15,996. Reopening
this graph in all routing modes gives four rectangles with ten visits
for full row probes, or six rectangles with six visits when the price of
an incidence decreases. Its transpose exchanges the two roles.

```sh
cd bench/vldb/unified/radical
python3 -B study/mixed.py | cmp - results/rect/mixed.json
python3 -B study/pareto.py | cmp - results/rect/pareto.json
```

## Minimum and directionally priced layouts

The [small structural ledger](rect/small.jsonl) and
[main structural ledger](rect/structural.jsonl) use
d8bf1b61bdb17bf9a803f267a6bafc9663420f78. All 30 smaller images
and 40 main images passed six complete independent order checks each,
for 420 comparisons. Every minimum-cut loss identity agreed with the
actual matching-incidence counts on reopened images. Maximum process
RSS was 381.3 MiB. No timer selected a layout.

In the first table V and H denote the two fixed directions. Minimum
is exact for incidence count. The last three columns give complete
serialized image bytes for that count objective and the two independently
priced workload directions. All images use the same reverse slot map.
The RDF dictionary is unchanged and excluded.

| Graph | V / H | Minimum | Minimum bytes | Subject bytes | Label bytes |
|---|---:|---:|---:|---:|---:|
| steps | 500,000 / 500,000 | 400,000 | 6,750,288 | 7,791,992 | 7,791,992 |
| grid | 3,996 / 3,996 | 3,996 | 32,877 | 32,928 | 32,877 |
| comb | 400,006 / 400,006 | 200,008 | 3,179,096 | 3,243,776 | 3,243,784 |
| flip | 2,498 / 2,498 | 2,498 | 12,208 | 12,208 | 12,208 |
| shift | 58,838 / 102,943 | 58,838 | 648,885 | 1,297,968 | 648,885 |
| hub | 812,501 / 812,989 | 812,501 | 10,318,760 | 10,492,224 | 10,318,760 |
| GO-basic | 61,249 / 61,276 | 61,248 | 643,864 | 643,896 | 644,168 |
| citations | 342,535 / 342,536 | 342,533 | 1,366,024 | 1,366,024 | 1,366,088 |

The comb result approaches the factor-of-two fixed-direction bound,
yet the minimum-count image saves only 5.0% against the earlier
3,346,581-byte image. The grid has 997,996 pair conflicts. The entire
network took 6,160 vertices, 12,236 forward arcs and six blocking
phases. Steps has 300,000 conflicts and needed 450,002 vertices,
750,000 arcs and one phase. On that graph the implicit network
actually has more arcs than explicit conflicts. Compression depends
on overlap among the conflict neighborhoods.

Each score below charges three units per stored rectangle plus weighted
matching-incidence visits. A key at rank i costs five if floor(i/4)
mod 3 = 0 and one otherwise. Each cell reports three scores in order,
minimum count, subject pricing and label pricing.

| Graph | Subject objective | Label objective |
|---|---:|---:|
| steps | 2,833,352 / 2,600,014 / 3,433,364 | 2,833,352 / 3,433,364 / 2,600,014 |
| grid | 2,353,300 / 23,968 / 2,353,300 | 23,968 / 2,353,300 / 23,968 |
| comb | 2,266,696 / 2,133,368 / 3,133,380 | 1,866,724 / 2,200,044 / 1,733,388 |
| flip | 12,664 / 12,664 / 12,664 | 2,350,822 / 2,350,822 / 2,350,822 |
| shift | 2,510,018 / 995,154 / 2,510,018 | 313,808 / 857,881 / 313,808 |
| hub | 4,479,319 / 4,478,990 / 4,479,319 | 4,480,481 / 4,484,217 / 4,480,481 |
| GO-basic | 349,796 / 349,782 / 350,187 | 325,793 / 325,848 / 325,303 |
| citations | 1,837,337 / 1,837,337 / 1,837,660 | 1,839,363 / 1,839,363 / 1,838,992 |

On grid the unweighted cost tie hides a 98-fold difference in the
subject objective. The cost checker's single pass per key inspected
3,034,592 logical bytes before and 2,890,024 after pricing. On hub the
subject score improves by 329 but inspected bytes rise from 99,677,184
to 126,733,576. The objective counts matching rectangles and the
checker can count a long contiguous sequence using prefix boundaries.
Neither the score nor the read counters measure all costs of emitting
bindings. On GO-basic and citations the fixed-order incidence optimum
beats the better orientation by just one and two slots, respectively.

```sh
cd bench/vldb/unified/radical
python3 -B study/tilings.py results/rect/small.jsonl
python3 -B study/tilings.py results/rect/structural.jsonl
```

## Both probe directions on one image

The [small run](rect/small-joint.jsonl) and [large run](rect/joint.jsonl)
use 78643289ef8776756488f7924ce0bb8a73751220 with the previous
five-layout receipts pinned by hash. All 28 additional images verified
six independent complete ordered scans each. Both demand passes
on every reopened index recovered its objective using zero emitted
triples. Peak large-study process RSS was 428,490,752 bytes. These
are one-worker shared-host structural observations.

The [independent first-rectangle oracle](rect/certificate.json) checked
four costs on all 65,536 four-by-four grids. The geometric lower bound
was tight on 63,738 unit grids, every directional grid, 55,521 unequal
grids with α = 3 and 53,339 with α = 0. The largest gaps were three,
zero, eleven and eleven respectively. The transfer solver matched the
independent optimal cost on every mask under all four schedules.

Each score below counts three units per rectangle and weighted
matching visits in both directions. The control minimum uses the
same score for the five previous images. The next two columns allow
one million units of transition work, first with zero cache then with
65,536 occupied cells of cache. The final columns give the tightened
lower bound and serialized size for the second image.

| Graph | Best control | No reuse | Reuse | Lower | Bytes |
|---|---:|---:|---:|---:|---:|
| steps | 4,466,704 | 4,466,704 | 4,466,704 | 4,466,704 | 6,750,288 |
| grid | 2,365,280 | 2,365,280 | 2,365,280 | 40,619 | 32,928 |
| comb | 3,533,396 | 3,533,396 | 3,533,396 | 3,533,396 | 3,179,096 |
| flip | 2,355,992 | 2,355,992 | 2,355,992 | 2,355,992 | 12,208 |
| shift | 1,544,206 | 1,543,224 | 1,439,754 | 1,439,754 | 1,550,352 |
| hub | 6,522,297 | 6,522,297 | 6,522,297 | 6,522,297 | 10,318,760 |
| GO-basic | 491,746 | 491,645 | 491,645 | 491,645 | 644,024 |
| citations | 2,649,050 | 2,648,924 | 2,648,924 | 2,648,924 | 1,366,064 |

Shift consumed 264,099 transfer units for 41 distinct priced components
and reused 14,669 patches from 2,508 cached cells. Disabling reuse spent
999,493 units for 143 transfers and deferred 14,567. The cache lowers
the score by 6.7% but increases the image from 1,376,136 to 1,550,352
bytes for the same 102,943 rectangles. Steps used four exact solves
and 99,996 hits with no change in score. Grid exposed a large unresolved
gap because both strip directions penetrate its 998 by 998 solid core.
Its best transfer width of 999 exceeds the admitted mask size.

GO-basic has 61,029 regions and just 215 irregular ones. The cached
solver used 35 transfers and 180 hits. Citations has 342,393 regions
and 133 irregular ones, with 33 transfers and 100 hits. Their combined
scores improve by only 101 and 126, respectively, against the best
control. Neither the region count nor the objective certifies a
physical read or timing improvement.

```sh
cd bench/vldb/unified/radical
python3 -B study/tilings.py results/rect/small-joint.jsonl --controls results/rect/small.jsonl
python3 -B study/tilings.py results/rect/joint.jsonl --controls results/rect/structural.jsonl
```

## Peeling as a follow-up to the dense-grid failure

This [smoke trial](rect/small-fringe.jsonl) and [structural trial](rect/fringe.jsonl)
use b15615470b99e4d07826df14b1a007f37d9f3bc9 and the exact hashes
of both earlier studies. They redesign the solver on observed training
data. All six small and eight large images completed and passed six
independent complete sorted scans each. Both demand passes on each
reopened image recovered its objective. The largest process RSS was
433,766,400 bytes on the shared machine.

Peeling 1,996 leaves from the million-edge grid isolated the solid
998 by 998 center. Together with 2,000 disconnected singletons this
gave 3,997 rectangles. The combined score dropped from 2,365,280 to
40,619, reaching the earlier geometric certificate without any transfer
work. The two probe costs were 14,314 each, exclusive of the single
rectangle charge of 11,991. At the smaller size the mixed 1,600-cell
graph achieved 1,579 after peeling 76 leaves.

The larger image grew 26.3%, from 32,928 to 41,600 bytes. The checker
inspected 13,313,104 logical bytes in its two earlier passes, versus
7,156,416 after peeling, a ratio of 1.86. Forward reads increased while
reverse reads fell. Weighting the matched incidences gives a score ratio
of 58.23 for this constructed family. The reader can aggregate many
incidences at once, so score and read improvements differ. Duration
was outside the protocol.

The other seven large graphs retained their previous layouts' costs
and sizes. All eight final objectives equal the tightened certificates
on these demands. Transfer transitions, cache charges and geometric
bounds matched the earlier cached solver on every input. The checker
also retained the best earlier feasible score as an upper bound on
every reported certificate.

```sh
cd bench/vldb/unified/radical
python3 -B study/tilings.py results/rect/small-fringe.jsonl --controls results/rect/small.jsonl --pair results/rect/small-joint.jsonl
python3 -B study/tilings.py results/rect/fringe.jsonl --controls results/rect/structural.jsonl --pair results/rect/joint.jsonl
```

## Folded span directories

At ec86b918fce0a7234961b8cfef81c346e62083f2 all 36
[small images](spans/small-spans.jsonl) and 48
[full images](spans/spans.jsonl) completed. The 504 ordered scans
agreed with independent sorting. Every sampled seek and repeated-arm
count was checked against the input. The active weighted visits,
replica bytes and logical incidence counts matched within each
comparison. The earlier minimum-count image sizes and original
probe counters matched the pinned control ledger. Peak process
RSS on the full study was 350,027,776 bytes. None reached the
300-second process deadline.

The three size columns give complete serialized index bytes excluding
the RDF term dictionary. For scans, add nominal bytes inspected in
all six orders. Each ratio is relative to the same logical layout with
its original directory. Search and rank fold only axes that save space.

| Graph | Layout | Original | Search | Rank | Search scan ratio | Rank scan ratio |
|---|---|---:|---:|---:|---:|---:|
| steps | runs | 6,375,253 | 6,375,253 | 6,375,253 | 1.00 | 1.00 |
| steps | minimum | 6,750,288 | 6,412,850 | 6,441,046 | 1.49 | 1.11 |
| grid | runs | 32,877 | 25,790 | 26,192 | 1.00 | 1.00 |
| grid | minimum | 32,877 | 25,790 | 26,192 | 1.00 | 1.00 |
| comb | runs | 3,346,581 | 3,346,581 | 3,346,581 | 1.00 | 1.00 |
| comb | minimum | 3,179,096 | 3,179,096 | 3,179,096 | 1.00 | 1.00 |
| flip | runs | 2,823,045 | 2,823,045 | 2,823,045 | 1.00 | 1.00 |
| flip | minimum | 12,208 | 12,208 | 12,208 | 1.00 | 1.00 |
| shift | runs | 648,885 | 648,885 | 648,885 | 1.00 | 1.00 |
| shift | minimum | 648,885 | 648,885 | 648,885 | 1.00 | 1.00 |
| hub | runs | 8,619,437 | 8,244,446 | 8,244,976 | 1.02 | 1.04 |
| hub | minimum | 10,318,760 | 7,974,714 | 7,981,150 | 0.86 | 0.88 |
| GO-basic | runs | 550,309 | 458,614 | 464,504 | 1.20 | 1.05 |
| GO-basic | minimum | 643,864 | 461,018 | 470,446 | 1.19 | 1.01 |
| citations | runs | 1,279,381 | 1,197,830 | 1,201,864 | 1.31 | 1.08 |
| citations | minimum | 1,366,024 | 1,200,706 | 1,208,286 | 1.39 | 1.10 |

GO-basic minimum maps 38,185 subject and 24,422 receiver heads to
12,588 and 683 records. Citations maps 26,867 and 23,948 to 3,934
and 1,895. Both real examples retain a smaller image with ordinary
runs under either folding option. Measured bytes include repeated
inspections, with no cache-line or elapsed-time interpretation.

A smaller directory can increase other work. Steps minimum used
5.34 times as many logical read bytes for the repeated-arm witness
count with binary search and 1.76 times with rank. Citations runs
increased these reads by 44% and 12%, respectively. On comb, none
of the directories accepted folding. Each of the 1,024 sample
positions per order made two seeks. In the runs layout SOP
inspected 144,911,264,424 logical bytes and OSP 146,622,120,200.
POS inspected just 4,326,392 and OPS 4,308,880. The former pair
can scan a large subject neighborhood to check the object.
Changing only the interval directory leaves this cost intact.

```sh
cd bench/vldb/unified/radical
python3 -B study/tilings.py results/spans/small-spans.jsonl --spans --controls results/rect/small.jsonl
python3 -B study/tilings.py results/spans/spans.jsonl --spans --controls results/rect/structural.jsonl
```

## Periodic owners

Measured revision `fdbc31acb2cd648bfe23b8535d6e948ed598f9d9` used the
[fixed protocol](../../../../../docs/unified-radical.md#periodic-owners-in-original-subject-order).
The [small](spans/small-periodic.jsonl) and [structural](spans/periodic.jsonl)
ledgers retain every image. All 54 completed, including 324 full scans
and 54 weighted positive-closure checks. No solver budget refusals.
Largest structural process RSS was 319,307,776 bytes including oracles.
Inputs, peak, image sections and logical work are reported separately.
No timing or default policy was selected.

One million triples per synthetic graph. The last two rows use the
two structural training inputs. The last column gives vertices in
the query-local positive graph for runs, whole stride and splice.
Every selected synthetic step is 250. GO-basic selected 2 for whole
and 3 for splice, citations selected 2 for both.

| Graph | Runs bytes | Whole bytes | Splice bytes | Vertices across layouts |
|---|---:|---:|---:|---|
| cluster | 1,336,501 | 1,336,501 | 1,336,501 | 1,012 / 1,012 / 1,012 |
| stripe | 3,932,773 | 1,281,685 | 1,281,685 | 193,822 / 1,029 / 1,029 |
| scar | 4,081,197 | 4,081,197 | 1,534,813 | 193,821 / 193,821 / 3,065 |
| pure | 2,992,045 | 21,357 | 21,357 | 193,822 / 1,029 / 1,029 |
| mix | 1,767,045 | 22,045 | 22,045 | 194,822 / 2,541 / 2,541 |
| poly | 2,993,733 | 3,015,405 | 3,015,405 | 194,578 / 194,845 / 194,845 |
| random | 8,219,021 | 8,219,021 | 8,219,021 | 443,572 / 443,572 / 443,572 |
| shift | 648,885 | 648,885 | 648,885 | 62,184 / 62,184 / 62,184 |
| GO-basic | 550,309 | 560,053 | 587,061 | 181,416 / 181,427 / 182,939 |
| citations | 1,279,381 | 1,289,789 | 1,382,109 | 115,571 / 115,639 / 194,719 |

The coordinate swap in stripe changes the ordinary run count from
128,500 to 1,000,000. A single shared step restores 128,500, while
retaining 62,750 distinct heads because of the private objects.
The stripe intersection workload drops from 133,017,112 logical
bytes to 1,972,024, with repeated-arm witness reads falling from
379,067,664 to 62,258,760. The SPO seek workload increases from
14,542,656 to 15,259,544 bytes. On scar, two perturbed waves defeat
the whole-posting rule. Splicing reduces 999,986 tokens to 135,500,
but increases SPO seek work from 15,156,856 to 22,788,232 bytes.

For poly the shared step saves 62,250 occurrences while increasing
image size. On GO-basic the splice saves 1,126 tokens but adds 36,752
bytes. Citations saves 1,561 while adding 102,728 bytes. Closure graph
arc counts increase from 231,823 to 259,226 and 460,531 to 579,405
respectively. The two-arm event sweep reduces some read counts even
on the real data. That change includes an execution algorithm change
and cannot isolate a benefit of the physical layout. In particular
no rule here implies encoded-size, setup or runtime dominance.

```sh
cd bench/vldb/unified/radical
python3 -B study/tilings.py results/spans/small-periodic.jsonl --periodic
python3 -B study/tilings.py results/spans/periodic.jsonl --periodic
```

## Ordered shortest positive witnesses

Measured revision `8511ccd9c5b797f305d788f496d4ef629c6c989f`.
The [small replay](spans/small-proof.jsonl) checked 48 proofs.
The [structural replay](spans/proof.jsonl) checked 60 more including
both real training inputs and 5,097 positive occurrence pairs per
traversal mode summed over all layouts. The [10M use of an existing
image](spans/proof-large.jsonl) checked another two. All completed
under the requested solver cap. The proof check compared every
physical path edge and shortest positive distance, coverage, endpoint
weights, strip order and equality of witnesses across traversal modes.
The [protocol](../../../../../docs/unified-radical.md#ordered-witnesses-without-a-prebuilt-path-graph)
retains the previous 17 × 17 queries and image sizes. No elapsed
time claims. The earlier global SCC solver produces only a count.

All three data columns are nominal index bytes inspected. This table
shows the ordinary runs layout. Full results include all layouts.

| Graph | Earlier SCC | Literal head search | With jumps |
|---|---:|---:|---:|
| cluster | 493,920 | 1,044,264 | 1,085,040 |
| stripe | 76,366,048 | 64,411,344 | 65,769,536 |
| scar | 78,428,632 | 71,238,784 | 72,963,968 |
| pure | 76,364,200 | 57,566,824 | 58,819,616 |
| mix | 40,640,624 | 79,999,400 | 82,286,664 |
| poly | 76,365,912 | 73,856,608 | 75,505,504 |
| random | 114,901,056 | 491,552 | 146,104 |
| shift | 3,182,064 | 81,727,472 | 88,638,640 |
| GO-basic | 19,309,472 | 1,082,336 | 1,144,360 |
| citations | 108,154,304 | 11,785,980,488 | 12,373,133,488 |

Across the thirty graph and layout cases, literal inspection beats
the earlier projection on eleven. Jumps reduce logical reads versus
literal on only three, the random graph under each layout. With
periodic owners on pure, the projection inspects 330,800 bytes and
literal 33,340,456. On shift with runs, 1,042 nontrivial jumps skip
no actual candidate, leaving 17,671 probes. On citations with runs
the searches schedule 167,119 heads across classes. Jumping reduces
probes from 2,115,641 to 2,110,582 but adds navigation. A smaller
scratch requirement does not predict less traversal.

The shared 10M reverse runs image was read directly. The 42,515,517
image bytes match the independent build receipt's SHA-256 and the
240,000,000 input bytes match the generator manifest. The first SPO
predicate has 4,000,000 triples. All 289 pairs were positive with
weight 1,504. The proof used 256 class rectangles and 644 interior
links. Both variants scheduled 30,461 heads, expanded 8,013, probed
31,691 candidate objects and offered 64,011 transitions. There were
no nontrivial jumps. Literal inspected 290,854,624 bytes and jumping
302,951,488. The query allocation bound was 2,015,008 bytes in either
mode. Process peak including the physical oracle and proof checks
was 353,992,704 bytes. Earlier construction and the shared 755-query
experiment are separate and are not charged as new work here.

```sh
cd bench/vldb/unified/radical
python3 -B study/fixtures/witness.py results/spans/small-proof.jsonl --baseline results/spans/small-periodic.jsonl
python3 -B study/fixtures/witness.py results/spans/proof.jsonl --baseline results/spans/periodic.jsonl
python3 -B study/fixtures/witness.py results/spans/proof-large.jsonl
```

## Sharing terminal expansions

Measured revision `380829c4c9209735f843536c1256a1d30adc95ab`.
The [small replay](spans/small-shared.jsonl), [structural replay](spans/shared.jsonl)
and [10M replay](spans/shared-large.jsonl) retained all 55 input and
layout combinations with the previous literal control. Every pair of
proofs passed, with zero refusals, identical source and target classes,
queue lengths, concrete chains, shortest distances and weighted counts.
All previous literal observations except RSS remained identical.
All figures below use the predeclared reverse runs layout.

| Graph | Literal reads | Shared reads | Shared allocation bound |
|---|---:|---:|---:|
| cluster | 1,044,264 | 349,616 | 240,112 |
| stripe | 64,411,344 | 3,651,304 | 458,848 |
| scar | 71,238,784 | 4,537,448 | 586,856 |
| pure | 57,566,824 | 3,322,352 | 458,848 |
| mix | 79,999,400 | 2,272,608 | 466,080 |
| poly | 73,856,608 | 5,948,784 | 701,584 |
| random | 491,552 | 151,088 | 1,107,176 |
| shift | 81,727,472 | 18,209,216 | 4,370,912 |
| GO-basic | 1,082,336 | 576,328 | 779,392 |
| citations | 11,785,980,488 | 182,765,528 | 11,708,328 |
| 10M | 290,854,624 | 32,330,912 | 3,177,496 |

The shared algorithm reduces nominal index bytes inspected versus
literal in all 30 structural cases across layouts, and versus the earlier
count-only projection in 17 of 30. The repeated-shift case remains
above the count-only 3,182,064 bytes. On citations the shared mode
skips 1,947,046 repeated candidate occurrences and follows 2,039,144
successor links. Its 182,765,528 logical bytes remain above 108,154,304
for count-only projection. On random the earlier jumping mode uses
146,104 bytes versus shared's 151,088. Allocation costs grow on
every structural input. Metered index reads exclude query-local
cache accesses. No hardware-read or elapsed-time gain follows.

The independent 10M input and existing pinned image were verified
against the original receipt. The literal and shared runs both return
256 ordered class witnesses, 644 shared links and total weight 1,504.
The latter captures 3,001 heads with 11,858 incidence slots, coalescing
to 10,624 intervals. It loads 3,173 terminals and 6,414 successor IDs.
The literal search offered 64,011 transitions, the shared search 48,986.
The shared allocation bound increases from 2,015,008 to 3,177,496 bytes.
Whole process RSS including the physical oracle peaks at 352,436,224
bytes. Generation and ingestion were not repeated.

```text
6b78433760f3a1c8aa79f958fe34fc5f1925a1bfa1629299a4f57c17e5c56a8d  10M input
a81c1a01f0750dabdf7e58e7d24bcfbf30913609897626b914995ef6b577287c  10M image
```

```sh
cd bench/vldb/unified/radical
python3 -B study/fixtures/witness.py results/spans/small-shared.jsonl --baseline results/spans/small-periodic.jsonl --shared results/spans/small-proof.jsonl
python3 -B study/fixtures/witness.py results/spans/shared.jsonl --baseline results/spans/periodic.jsonl --shared results/spans/proof.jsonl
python3 -B study/fixtures/witness.py results/spans/shared-large.jsonl --shared results/spans/proof-large.jsonl
```
