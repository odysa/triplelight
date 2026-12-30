# When can an inverse index beat a first-hit scan?

[The full runs](README.md) bind two specific indexes to the same underlying permutation fields. This note derives separate page bounds using only the ordered [packing ledger](../incidence-coarse-01/evidence/pack.tsv) and the [aggregate stride histogram](strides.tsv). All comparisons charge **one independent local inversion for every possible target**, once per target. They exclude time, CPU work, physical page faults, the surrounding query and any cross-target reuse.

## Scan until the target

A lane contains `n` disjoint fields of width `b` bits beginning at byte offset `a`. With pages of `P` bytes write `D=8P` and `δ=8(a mod P)`. Every field holds a different slot. Over all inverse requests there is exactly one target ending its forward scan at each one-based position `j`. That request touches `ceil((δ+jb)/D)` pages. Thus

~~~text
A = sum over j=1..n of ceil((δ+jb)/D)
U = ceil((δ+nb)/D)
S = number of k in 1..U−1 with (kD−δ) mod b nonzero
~~~

`A` is the first-hit scan total, `U` the entire lane's page extent and `S` the number of fields split across page boundaries. [prefix](model.py) counts field ends per page. It reconstructs the offsets without a graph by summing frame lengths. For I the packed residual ends at the frame end. All complete blocks occupy a whole number of 64-bit words. The exact totals are 37,516,594,449 pages at 4 KiB and 10,188,665,152 at 16 KiB.

## Bound a whole lane

The [segment construction](../incidence-inverse-source-01/METHODS.md) partitions the lane into disjoint sets of fields. A segment of length `d` serves exactly `d` targets. Each of its targets checks all its fields, possibly in different order. Thus any field crossing a page boundary can add at most `d` page charges in the entire census. Set `T=min(14,n)`.

For an auxiliary payload bounded by `L` bytes, charge zero payload pages when `L=0`, else `ceil((P−8+L)/P)` pages. This allows the worst word-aligned offset. Take `L` from the [woven lane formula](../incidence-inverse-source-01/core/budget.py), which both arms obey. Assume a resident header, one aligned frame-base read and one aligned lane-offset read. The lane header and lane length determine the remaining extents. The model separates index charges from residual charges. Use any of these metadata allowances `H`.

| [Geometry table](geometry.tsv) | Per-request metadata charge |
|---|---|
| residual | Zero |
| lane | Entire index lane allowance |
| lane_plus_two | Entire index lane allowance plus two aligned directory reads |

For any admitted contents, residual pages across the lane cost at most `min(nU,T(n+S))`. Each request uses at most `min(U,2T)` residual pages because a field can straddle one boundary. At most `TS` requests can touch a split field. All other requests use at most `min(U,T)` residual pages.

Define `B(k)=max(0, n−floor((D(H+k)−δ)/b))`. This counts scans strictly longer than `H+k` pages. A lower bound on the number of strictly improved targets if the shortcut is always used is

~~~text
max(B(min(U,2T)), B(min(U,T))−TS)
~~~

With both directory charges these per-lane bounds sum to 450,118,298 at 4 KiB and 168,742,702 at 16 KiB. The counts are independent of the unknown permutation and index offsets under the admitted geometry. They are distinct from the recorded number of slots in losing lanes.

## A selector with only aggregate stride information

A lane's stride limits all its segment lengths. The released receipts contain stride totals by **slot**, without the stride of any particular lane. Consider a nominal stride `t` and a policy that chooses the shortcut for the entire lane exactly when

~~~text
Q(t) = nH + min(nU, nt + TS) < A.
~~~

Take `H` including both directory reads. Let `G` be the sum of `A−Q(t)` on the selected lanes. If the actual stride is `z`, the true page charge on one selected lane is at most `Q(t)+n max(0,z−t)`. Indeed, the total ordinary field visits are at most `nz`, extra crossings cost at most `TS`, and truncation at `nU` cannot increase the excess. Prefix scans on unselected lanes pay exactly `A`.

Let `h(z)` be the number of slots reported at stride `z` across all lanes. An upper bound on the total excess is `sum h(z) max(0,z−t)`. For a tighter bound let `m` and `M` be the shortest and longest selected lane. At most `floor(h(z)/m)` selected lanes can have stride `z`, since a lane has a single stride. Consequently

~~~text
penalty = sum over z of min(h(z), M floor(h(z)/m)) max(0,z−t)
savings ≥ G − penalty
~~~

An empty selection saves zero. This is valid for any assignment of strides consistent with the histogram. It uses neither the observed per-lane residual page counts nor a perfect per-target chooser.

We chose the most common recorded stride for each arm after seeing the histogram. The calculation uses fixed geometry and separately recorded contents. It is not a held-out evaluation.

| [Arm and page size](selection.tsv) | Nominal stride | Selected lanes | Selected slots | Gross modeled reduction | Excess allowance | Net lower bound |
|---|---:|---:|---:|---:|---:|---:|
| Weave, 4 KiB | 14 | 2,679 | 544,570,043 | 17,559,442,358 | 0 | 17,559,442,358 |
| Adaptive, 4 KiB | 12 | 2,679 | 544,570,043 | 18,648,582,444 | 456,763 | 18,648,125,681 |
| Weave, 16 KiB | 14 | 0 | 0 | 0 | 0 | 0 |
| Adaptive, 16 KiB | 12 | 1,475 | 386,662,400 | 99,898,224 | 262,144 | 99,636,080 |

For example, all 1,475 selected 16 KiB adaptive lanes have 262,144 slots each. Stride 13 has 456,763 slots across the whole image, enough for at most one such lane. Stride 14 has only 9,262 slots, too few for any. Charging the one possible stride-13 lane its full excess of 262,144 preserves a positive aggregate bound. The unconditional rule using stride 14 selects no lanes at that page size.

This result does not imply a pointwise improvement. An early target can stop on the first scan page. A workload concentrating on those targets changes the objective. Batch reuse also changes which segment costs can be charged once. The [small tests](tests.py) compare the accounting with literal page sets on synthetic partitions. An implemented selector and workload measurements remain separate work.
