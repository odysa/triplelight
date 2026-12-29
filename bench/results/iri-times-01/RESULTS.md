# Candidate order changes the next join

Generating candidates from postings sped up the three-query mix in panel A by **11.56–18.33×** across the six API and pass combinations, relative to the same binary with controls unset. Restoring subject order increased time in all 48 paired totals. In the separate merge experiment, linear, galloping and checked steps each improved all six aggregate geometric means over the legacy traversal. **Checked jumps had no consistent advantage over linear or galloping steps.**

[All 2,340 responses](panels.tsv) matched the typed and ordered references. The experiment used 1,170 fresh processes for 468 untimed guard calls and 1,872 measured requests. Every API has its own clock. Each table cell is the geometric mean of trial/control over eight paired sums, with one call to each of that panel's three queries per sum. Slower counts individual paired sums across the six columns. Max is the largest observed ratio. These 48 comparisons share a machine and schedule.

![Matched time ratios for embedded IDs, embedded owned and HTTP](ratios.svg)

## A · Avoiding the full type filter

| Duration ratio | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat | Slower | Max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| unset/stock | 1.016 | 0.998 | 1.008 | 1.020 | 0.998 | 0.995 | 31/48 | 1.097 |
| ids/unset | 0.177 | 0.164 | 0.189 | 0.172 | 0.198 | 0.172 | 0/48 | 0.236 |
| postings/ids | 0.469 | 0.344 | 0.430 | 0.316 | 0.438 | 0.346 | 0/48 | 0.534 |
| postings/unset | 0.083 | 0.057 | 0.081 | 0.055 | 0.087 | 0.060 | 0/48 | 0.095 |
| ordered/postings | 1.198 | 1.151 | 1.260 | 1.226 | 1.163 | 1.141 | 48/48 | 1.594 |

The [separate CLI observations](routes.tsv) show the IDs filter consuming 880,080 rows on each type query. Direct postings concatenate the selected predicate–object lists, yielding 44,000 or 33,000 product rows. The ordered variant instead takes the least remaining subject from the same lists. On types4, postings used a cursor for producer lookup. The ordered seed used a merge. Ordered/postings on that query ranged from 1.445–1.887, and the worst block reached 3.001. On types3 both used cursors. Restoring order still cost time, with ratios of 1.124–1.231. These are whole-plan differences. They cannot isolate the cost of interleaving the lists from the cost of the downstream merge.

Feature7 has no IN expression. Its postings/unset ratios were 0.993–1.060, with 28 losses out of 48 and a maximum of 1.407. The large weighted gain comes from the two slow type filters. It does not apply to all three queries. The candidate-unset to stock comparison is a distinct check on binary drift.

[Panel A quantiles and contributions](A/RESULTS.md) · [All A comparisons](A/effects.tsv)

## B · Holding the merge input fixed

| Duration ratio | IDs first | IDs repeat | Owned first | Owned repeat | HTTP first | HTTP repeat | Slower | Max |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| linear/plain | 0.987 | 0.899 | 0.936 | 0.911 | 0.946 | 0.888 | 5/48 | 1.447 |
| gallop/plain | 0.942 | 0.923 | 0.964 | 0.886 | 0.937 | 0.917 | 11/48 | 1.159 |
| checked/plain | 0.920 | 0.891 | 0.940 | 0.913 | 0.890 | 0.958 | 7/48 | 1.401 |
| checked/linear | 0.933 | 0.991 | 1.005 | 1.002 | 0.941 | 1.078 | 18/48 | 1.421 |
| checked/gallop | 0.977 | 0.965 | 0.975 | 1.030 | 0.950 | 1.044 | 20/48 | 1.392 |
| fence/plain | 0.968 | 0.765 | 0.969 | 0.775 | 0.925 | 0.761 | 6/48 | 1.340 |
| fence-checked/plain | 0.888 | 0.749 | 0.868 | 0.686 | 0.849 | 0.710 | 2/48 | 1.030 |
| fence-checked/fence | 0.917 | 0.979 | 0.896 | 0.885 | 0.918 | 0.933 | 5/48 | 1.386 |
| fence-checked/fence-linear | 1.002 | 1.047 | 0.994 | 0.949 | 1.010 | 1.027 | 23/48 | 1.309 |
| fence-checked/fence-gallop | 0.974 | 1.073 | 0.970 | 0.895 | 1.023 | 0.998 | 27/48 | 1.597 |

This panel fixes ID membership, replaces types3 with feature3 and compares the same keys within each query. Linear uses the batch interface. The checked strategy proposes a position from the ID distance, verifies the adjacent keys and falls back to a galloping search if needed. Compare checked with **both** linear and gallop. Comparing only with plain also changes the traversal interface.

For dispersed feature3, checked/linear was 0.932–0.953 and checked/gallop was 0.924–0.997. For clustered types4 the corresponding ranges were 0.914–1.150 and 0.941–1.081. One linear/plain types4 comparison took 2.243 times the control and added 54.81 ms. The full tables retain such reversals.

| Query | Trial / control | Six GMs | Slower calls | Leave one pair out |
|---|---|---:|---:|---:|
| types4 | checked/plain | 0.927–1.054 | 16/48 | 0.862–1.160 |
| types4 | checked/linear | 0.914–1.150 | 24/48 | 0.885–1.214 |
| types4 | checked/gallop | 0.941–1.081 | 21/48 | 0.909–1.164 |
| feature7 | checked/plain | 0.818–0.927 | 4/48 | 0.790–0.946 |
| feature7 | checked/linear | 0.891–1.023 | 21/48 | 0.880–1.042 |
| feature7 | checked/gallop | 0.930–1.004 | 24/48 | 0.894–1.051 |
| feature3 | checked/plain | 0.773–0.908 | 0/48 | 0.767–0.924 |
| feature3 | checked/linear | 0.932–0.953 | 9/48 | 0.905–0.969 |
| feature3 | checked/gallop | 0.924–0.997 | 15/48 | 0.901–1.017 |

The last column gives the range of 24 estimates per row. Each leaves out one of four adjacent mirror pairs in one of six API and pass combinations. The estimates overlap. On feature3, checked stayed below linear under every omission. Some estimates crossed parity against gallop. This sensitivity check is descriptive and gives no confidence bound.

On types4 the separate CLI diagnostics showed six accepted fence batches per request. They retained 1,091 of 3,443 considered logical block visits and skipped 2,352. The checked step proved 7,332 of 7,998 jumps when fencing was requested. Both feature queries declined every fence batch. With checked steps fixed, requesting the fence was slower in 31 of 48 feature7 comparisons and 32 of 48 feature3 comparisons. A proof count measures exact position predictions. It does not measure wall time or physical disk reads.

[Panel B quantiles and contributions](B/RESULTS.md) · [All B comparisons](B/effects.tsv) · [Fence by step interactions](B/interactions.tsv)

## Process lifetime changes the size of the gain

The clocks above exclude process startup. For another view, the next tables sum all three worker lifetimes within each block, including opening the store, readiness checks, both calls, export and shutdown. The ratio compares those paired sums. QPS divides all 48 measured calls per arm and API by summed worker lifetimes. Peak is the largest macOS worker RSS among those 24 processes. It includes cache and mapped pages. These are whole-worker costs for this specific two-call schedule.

### Membership and seed

| API | Trial / control | Worker GM | Slower blocks | Trial QPS | Control QPS | Trial peak MiB | Control peak MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| Rust IDs | postings/unset | 0.220 | 0/8 | 18.01 | 3.96 | 137.28 | 253.59 |
| Rust owned | postings/unset | 0.217 | 0/8 | 18.19 | 3.94 | 137.22 | 253.22 |
| HTTP | postings/unset | 0.240 | 0/8 | 16.09 | 3.87 | 139.25 | 255.78 |

### Merge steps and fence

| API | Trial / control | Worker GM | Slower blocks | Trial QPS | Control QPS | Trial peak MiB | Control peak MiB |
|---|---|---:|---:|---:|---:|---:|---:|
| Rust IDs | checked/linear | 0.989 | 4/8 | 14.00 | 13.84 | 253.20 | 253.16 |
| Rust IDs | checked/gallop | 0.993 | 2/8 | 14.00 | 13.90 | 253.20 | 253.36 |
| Rust IDs | fence-checked/plain | 0.931 | 1/8 | 14.53 | 13.54 | 247.94 | 253.41 |
| Rust owned | checked/linear | 0.997 | 3/8 | 13.93 | 13.89 | 253.20 | 253.11 |
| Rust owned | checked/gallop | 0.999 | 4/8 | 13.93 | 13.92 | 253.20 | 253.67 |
| Rust owned | fence-checked/plain | 0.898 | 0/8 | 14.85 | 13.34 | 248.06 | 253.31 |
| HTTP | checked/linear | 1.002 | 3/8 | 12.51 | 12.54 | 255.30 | 255.19 |
| HTTP | checked/gallop | 1.005 | 4/8 | 12.51 | 12.59 | 255.30 | 255.33 |
| HTTP | fence-checked/plain | 0.922 | 1/8 | 13.26 | 12.22 | 250.09 | 255.66 |

## Limits

The CLI observations cover 39 settings and query combinations separately from the timed processes. They support the proposed mechanisms without proving which route each timed worker took. A key-count comparison alone does not hold fixed ordering, join choice or cache effects. The schedule balances precedence but permits OS activity and warm pages. With eight blocks, nearest-rank P95 and P99 are both the maximum. These exploratory data on selected synthetic templates do not establish a default, a general workload speedup or a tail guarantee.

[Definitions, reproducibility and scope](README.md)
