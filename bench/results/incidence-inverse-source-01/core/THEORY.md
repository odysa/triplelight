# Inverting an I lane within the numeric budget

One immutable TLCRS001 block has u PSO slots. Its I residual stores one permutation π in object order, then slot order within an object. Field i stores π(i). Given PSO slot x, we want index i. The ordinary forward scan stops at the hit. Here we bound the raw field count while leaving π unchanged. Label resolution still needs the coarse count samples and a histogram group. F and H remain unchanged. In particular P106 and P279 use H.

## Closing the rounding gap

Landmarks with preceding-landmark pointers are established in [Munro, Raman, Raman and Rao, section 3.1](https://arxiv.org/pdf/1108.1983#page=7). We charge finite lengths explicitly. A cycle of length k>T covered by arcs of length at most T needs `ceil(k/T)` landmarks under this particular per-cycle rule. Walk shorter cycles of length at most T without marks. Many cycles of size T+1 cost **two** landmarks each, so a blanket `ceil(u/T)` charge would fail.

Write u=a(T+1)+r with 0≤r≤T. The per-cycle maximum is zero for a=0, otherwise `2a+[r=T]`. A long cycle using h≥2 marks needs at least `T+1+(h−2)T` slots. For a fixed marker total this is minimized by using as many cycles as possible. Realize each pair with a cycle of length T+1, an extra mark by extending one cycle by T, and leftover slots as fixed points.

**Construction.** Set T=14. From each long cycle take 15 distinct labels, e.g. the first 15 starting at its minimum. Partition all labels into buckets of 15 consecutive integers with a possible short tail.

1. Any c long cycles supply 15c disjoint labels, meeting at least c buckets. By [Hall's theorem](https://deltadbu.github.io/UCAS_algorithm_course/Lectures/Hall1935.pdf#page=2) assign one distinct bucket per cycle and pick a pivot among its labels there. Greedy can fail. For example cycle A offers 8 labels in bucket 0 and 7 in bucket 2, B offers 7 in bucket 1 and 8 in bucket 2, C offers 7 in bucket 0 and 8 in bucket 1. Taking A and B's first choices blocks C. [buckets.rs](buckets.rs) uses [Hopcroft–Karp](https://web.eecs.umich.edu/~pettie/matching/Hopcroft-Karp-bipartite-matching.pdf#page=1) on the resulting multigraph with an explicit stack. Matching work is O((E+V)√V), scratch linear.
2. Let σ rotate the pivots in ascending bucket order cyclically, fixing all others. Store one nibble per bucket, zero for empty or 1 through 15 for position, plus summary bits for nonempty words. For at most one long cycle σ is identity and omitted.
3. Form g(i)=σ(π(i)) logically. The sole edge entering each pivot now enters the next pivot. All long cycles therefore form one cycle. Short cycles are unchanged. With M long-cycle labels, positions 0,14,28,… on the combined cycle need exactly `ceil(M/14)` landmarks. Point each landmark to its predecessor landmark in cycle order. Recover `π⁻¹(x)=g⁻¹(σ(x))`.

This works for general T with bucket width T+1. Choosing 14 admits four bits per bucket including emptiness.

## Point, batch and all-position work

Start at σ(x). On first reaching a mark, jump to its preceding mark before taking another step. At each step from v read y=π(v). If y=x return v, else continue at σ(y). Never jump twice.

On an unmarked cycle this returns in exactly its length d. Otherwise the transformed target lies on one arc `(p,m]` of length d between consecutive marks. Walking h steps to m, jumping to p and walking d−h more examines exactly the d distinct raw edges starting in `[p,m)`. This gives three useful consequences.

* **14 checked fields** suffice, including the confirming field. With fully validated immutable metadata, after 13 failed reads first perform any pending jump, then infer that the current index is the answer. This takes **13 fields** at most. At stride t the costs are d and `min(d,t−1)` respectively. Inferring the last edge cannot detect a subsequently corrupted file.
* Scatter each (y,v) as it is discovered to every matching request. For the inferred edge use x as y. Targets whose transformed values are in the same arc, or in one short cycle, thus solve one another. Query only unanswered keys. For k distinct targets, checked reads equal the sum of d over touched segments, at most `min(u,14k)`. Trusted reads sum `min(d,t−1)` and are at most `min(u,13k)`. A sorted request list gives O(k) scratch and O(log(2+k)) matching work per edge. The offline validator uses a temporary O(u) map.
* Across all u starting positions separately the exact costs are `∑d²` and `∑d·min(d,t−1)`. For each segment let h be the number of distinct file pages covering those d raw fields including straddles. Then `∑d·h` is the checked total of per-start page counts. One pass over segments suffices.

A join consumer that already has PSO slots can group requests by predicate and lane, retain duplicate destinations and then group recovered object-major positions by histogram group. Each needed group can be resolved once. This does not address choosing the outer positions on a weighted join without knowing their mass.

## Exact space

Write W(z)=8·ceil(z/64) bytes. Lanes of size u≤14 use no bytes. Others have a 16-byte header. For m>0 marks the sorted coordinates occupy

`W(4m) + W(m+ceil(u/16)) + W(16·(ceil(u/512)−1))`.

These are low nibbles, an Elias–Fano high vector with one delimiter per 16 labels, and prefix counts for interior 512-label boundaries. See [Vigna's monotone coding](https://vigna.di.unimi.it/ftp/papers/QuasiSuccinctIndices.pdf#page=4). Previous landmark **ordinals** need `W(m·ceil(log₂m))`. Omit these streams for m=0. Even u=524,288 gives m≤37,450 at stride 14 with pivot rotation. Adaptive mode checks m≤65,535.

For pivots r=ceil(u/240) words hold the nibbles. While r>1 append W(r) bytes and replace r by ceil(r/64). At most two summary levels suffice. A checked query makes at most 14 mark membership checks, one previous-marker select and at most 14 pivot tests. Only one pivot test can be positive, since the distinct rotated targets lie on one arc and successive pivots are separated by at least 15 edges. Each marker tile has at most 544 high bits. Rank also searches ≤16 low nibbles, select binary searches ≤1,024 sampled tiles. These are additional metadata reads.

[budget.py](budget.py) prices all 30,673 lanes separately. Charge `m=ceil(u/14)`, all pivot arrays and every independently rounded stream. These ceilings need not be simultaneously attained. The adaptive variant takes the smallest stride in 1 through 14 whose separate-cycle code without pivots fits the same lane cap, or uses the combined construction if none fit.

| Component | Bytes |
|---|---:|
| 128-byte header, 8-byte frame bases and 4-byte lane starts with terminators | 191,664 |
| Lane headers | 489,888 |
| Low nibbles, high vectors, prefix samples | 53,155,912 |
| Previous landmark ordinals | 112,885,416 |
| Pivot nibbles and successor summaries | 32,208,200 |
| Sidecar ceiling | **198,931,080** |
| Measured numeric image | 4,814,939,928 |
| Combined numeric ceiling | **5,013,871,008** |
| Remaining under four bytes per triple | **400,184** |

With the same marker streams and no pivot arrays the per-cycle controls require up to 316,156,080 bytes at stride 14, 200,216,760 at 22, and 192,347,344 at 23. Actual cycle lengths may favor the simple control. The guarantee uses the measured image length and its geometry. The original four-byte plan envelope alone gives no spare space. Dictionary, authentication, routing and runtime buffers are separate.

## Locality and a safe decision rule

Count distinct logical pages with the immutable header pinned. Charge one aligned frame-base read and one aligned lane-start read. The lane header determines all remaining widths. A word-aligned sidecar lane of c>0 bytes costs at most `ceil((c+P−8)/P)` pages of P bytes. Charge all of them. Each of 14 raw fields touches at most two pages, one when b divides 64. Axis and histogram work is common to both routes.

For every 262,144-slot lane at b=18 the raw slab occupies 589,824 bytes. The sidecar costs ≤58,808 bytes. With 16 KiB pages the bound is 2+5+28=35 versus at least 36 to scan the **entire** slab. With 4 KiB pages it is 2+16+28=46 versus at least 144. Across this image 386,662,400 slots at 16 KiB and 682,070,608 at 4 KiB belong to lanes with such a strict worst-case improvement. These counts are coverage by lane. An early-exit scan can win immediately.

[kit.py](kit.py) independently sums the first-hit prefix cost. For each possible ending field i charge pages from lane start through bit `(i+1)b−1`, including actual alignment. Every i is a first hit exactly once. The residual-only shortcut costs omit index reads and can be optimistic. The correctness worker actually receives complete lanes. No timing or physical I/O follows.

**Optional guard.** Let C≥1 be the known page ceiling for a shortcut query or batch. If C is at least the entire lane length in pages, scan only. Else scan at most C−1 distinct pages. Stop when all answers have been found. On a miss pay at most C more pages. For actual prefix cost F the cost is F if F<C, otherwise at most 2C−1. Therefore cost is at most `(2−1/C)·min(F,C)`. This compares with the better of an actual prefix and a known ceiling. It can sacrifice the pure shortcut's worst-case bound. Charge admission and eviction costs separately.

The specific experiment combines the matching, finite byte allocation and correlated query accounting. The underlying techniques have substantial precedent. Priority remains open.
