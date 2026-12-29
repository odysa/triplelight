# How much does sharing an RDF index save on two incoming stars?

The object-anchored layout cuts bytes per triple by 66–68% against four compressed V5 orders on these two predicate extracts. In the revised run it also builds faster and uses less builder memory. First open still takes longer. On case 158 the strongest single count including open is too close to call a consistent win. A stronger native page reader nearly eliminates the seven-page kernel gap on case 155.

## Check the evidence

Run from this directory with stock Python 3.12 or 3.14. Choose a fresh output directory. The replay verifies SHA-256 checksums before reading the data, recalculates the measurements, and compares the plans, process records, calls, page digests and center statistics. It runs offline.

```sh
set -eu
python3.12 -IBS -Werror replay.py reproduced
diff -r expected reproduced
python3.12 -IBS -Werror test.py
```

The [replay](replay.py) covers 100 index builds, 1,480 scalar or view records and 700 page requests in two five-arm panels. The [rank experiment](rank.py) adds 64 timed processes and 448 page requests. The tests change inputs deliberately and exercise median, denominator and pairing checks. See [the protocol](METHODS.md) for the timing boundaries and instructions for regenerating the public data from original captures. This packet recomputes statistics from recorded observations. It contains no graphs or executables.

## Workload

Both cases come from WDBench `multiple_bgps`. Each role binds its own subject variable and shares an object. Each matched center contributes the product of the two degrees. In case 155 the same edge can bind both roles. The results include these diagonal assignments.

| Case | Predicates | Unique input triples | Matched centers | Full bindings | Largest center's share |
|---|---|---:|---:|---:|---:|
| 155 | P106, P106 | 8,531,447 | 16,096 | 3,798,059,560,441 | 75.63% |
| 158 | P106, P279 | 11,659,405 | 4,500 | 368,869,491 | 28.49% |

Both use complete predicate extracts from the same underlying graph and share P106. The rankings refer to local numeric IDs in center, left, right order. The original requests are `SELECT *`. The experiment computes exact multiplicities and retrieves bounded slices. **It does not complete either original request.** A caller requesting every binding must still receive every row. The measured operators exclude HTTP, dictionary decoding and full SPARQL execution.

## First and revised results

Every layout rebuilt five times per case in each panel. The captures used the same boot and native controls. The later reader produced identical image digests for all ten case and layout combinations. Changes to construction and validation happened together. The two panels ran separately.

The initial adaptive dual-star layout used 1.90 times the builder RSS of A on both cases. In the [initial panel](data/initial/extract/runs.csv), the paired ratios of full page process elapsed time to A were 1.77 and 1.70. Including image open, the best four-call count elapsed ratio was 0.798 on 155 and 1.379 on 158. Restricting 158 to scan alone gives 0.666 and would hide the loss to native probe.

The table below gives **marginal medians** from the [revised panel](data/revised/extract/runs.csv). Time units are milliseconds and MB is decimal. Build rates cover sorted ID input through synced index output. A stores SPO, PSO, POS and OSP. B adds SOP and OPS. D denotes the object-anchored adaptive layout (`dual-stars-auto`). Count times include the open in the selected count process. Page wall includes process startup, restored or validated image, creation of a result directory, seven page requests, writing the small output files and shutdown.

| Case | Arm | Index B/triple | Build M rows/s | Build RSS MB | Open + 1 count | Open + 4 counts | Page wall |
|---|---|---:|---:|---:|---:|---:|---:|
| 155 | A | 13.78 | 2.27 | 282.7 | 167.43 | 499.33 | 239.43 |
| 155 | B | 20.39 | 1.46 | 286.5 | 197.33 | 544.94 | 260.97 |
| 155 | D | 4.64 | 21.47 | 236.0 | 117.28 | 118.39 | 128.59 |
| 158 | A | 14.45 | 2.16 | 361.5 | 158.26 | 377.44 | 278.85 |
| 158 | B | 21.79 | 1.40 | 364.9 | 203.23 | 407.79 | 339.69 |
| 158 | D | 4.59 | 21.30 | 303.1 | 155.92 | 160.18 | 169.55 |

[Paired ratios](expected/paired.csv) first divide D by the reference within each round, then take the median of five quotients. Dividing the table medians can give a different number. Higher build throughput is better. For the other metrics smaller ratios are better.

| Case | Reference | Index B/triple | Build rows/s | Build RSS | First open | Open + 1 count | Open + 4 counts | Page wall |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| 155 | A | 0.337 | 9.20 | 0.835 | 2.17 | 0.704 | 0.239 | 0.544 |
| 155 | B | 0.228 | 14.28 | 0.824 | 1.39 | 0.590 | 0.220 | 0.477 |
| 158 | A | 0.318 | 9.83 | 0.838 | 1.89 | 0.985 | 0.431 | 0.604 |
| 158 | B | 0.211 | 15.07 | 0.831 | 1.19 | 0.769 | 0.391 | 0.510 |

On 158 the strongest first count against A wins in three of five rounds, with ratios ranging from 0.625 to 1.021. Native probe is especially effective here. Charging two calls including open gives 0.688 with five wins. D also needs 40 bytes of live directory entries per matched center versus 24 in A and B. The newly encoded columns save space relative to plain dual stars, yet the strongest repeated counts take 1.34 and 1.46 times as long. The subject-anchored grouping (`forward-auto`) produces even smaller images at 4.57 and 4.30 B/triple. On 155 it needs 13,558,616 bytes of temporary sorting memory for the middle page.

## What changes with stronger native controls?

The original native programs already skip the Cartesian prefix. Their leaf access scans from the start of a touched list. The [rank experiment](data/rank/pages.csv) attaches each certified native image to another binary that can request exact relative ordinal intervals. It compares prefix scans, rank intervals, merging intervals for repeated roles, and adapting to contiguous runs of complete centers.

* On 155 a middle page of 127 triples exposes 1,716,224 rows to the prefix kernel and 128 to each rank variant. For all seven requests this is 1,740,904 rows versus 311 with rank access and 232 after merging. These are exposed batch rows. They do not measure physical block reads.
* On 158 the seven requests expose 46,429 rows versus 492 in each rank variant. The adaptive rule attempts to combine spans but accepts none here. The [paired rank table](expected/rank-paired.csv) records kernel gains alongside whole-process regressions. For B on 158 the adaptive whole-process ratio is 1.084, with two of four wins.
* Against the strongest fixed native A reader on 155, the seven-kernel totals are 48.83 µs for D and 51.02 µs for native coalescing. Against B the analogous totals are 48.83 and 50.17 µs. Taking the best B method independently in each round brings the ratio to 1.0004. On 158 D's middle-page kernel takes 23.75 µs versus 19.00 µs for A rank access.
* Including open, view construction and all seven kernels on 155 gives 117.76 ms for D versus 181.57 ms for the best fixed native A reader. On 158 these totals are 156.13 and 250.56 ms. The difference mainly reflects the cost of preparing the directory. These [cross-panel values](expected/unpaired.csv) compare separately collected medians. They have no common pairing or causal interpretation.

The experiment contains two deliberately demanding, overlapping inputs. Broader graphs, other join shapes, cold caches and deployed execution require separate measurements.
