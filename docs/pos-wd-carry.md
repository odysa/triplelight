# One retained frame changes the POS result

Both placements that reduce requested bytes in the [held-out
journal](pos-wd-holdout.md) **lose those savings** when every
layout can keep the last decoded frame between sorted keys. Under
the model below, the transfer arm first loses its advantage at
batches of two keys in expectation. Heavy first loses at seven.
Under full retention every shared placement spends more read bytes
and makes more calls than inline. Every placement still wins at
its own combined price once storage is counted.

This is a secondary analysis of the earlier public aggregates.
The six proposals and comparator are unchanged. No new store read,
timing experiment or physical implementation is involved. The
result concerns one ordered sweep of the 369,686,747 nonempty
predicate-object keys. It is not a latency or hit-rate estimate
for WDBench query execution.

```mermaid
flowchart LR
  subgraph Separate
    A[Request key j] --> B[Discard terminal frame]
    B --> C[Request key j+1 including any overlap]
  end
  subgraph Both layouts with carry
    D[Request key j] --> E[Keep last complete decoded frame]
    E --> F{Batch cut or different first rank}
    F -->|Yes| G[Request full interval]
    F -->|No| H[Use held rows and request remaining suffix]
    G --> I[Keep new terminal frame]
    H --> I
  end
```

## Exact expectation

Each key needs all frames on a closed rank interval. Read them
in order, grouping adjacent whole primary frames up to 262,144 B.
Do not read across key boundaries. Each use of a 22 B descriptor
requires its complete donor once, regardless of any adjacent
descriptor. A held frame serves all its rows without reading its
descriptor or donor again. The holder needs up to 256 triples of
three 64-bit IDs, or 6,144 B of row data, plus metadata. Active
decoder, read and result storage are separate.

Order keys by their physical lexicographic order. Two successive
key intervals overlap in at most one rank. If so, this rank ends
the earlier interval and starts the later one. A frame intersecting
`m` distinct keys occurs in a consecutive interval of `m` key
positions. Thus a batch must fetch each intersecting rank at least
once under the stated full-frame model, and a single terminal frame
suffices to meet that lower bound. The holder remains valid when a
whole key is served from it.

For a fixed integer batch size `H ≥ 1` choose the starting phase
uniformly among its `H` possibilities. The two edge batches may be
short. Each of the frame's `m−1` internal boundaries is cut with
probability `1/H`. Expected fetches equal `1 + (m−1)/H`. No
independence assumption is needed. Write `F₁` for independent scans
and `F∞` for the same sweep with no resets. Every additive charge
for a frame obeys

```text
E[F_H] = F∞ + (F₁ − F∞) / H.
```

This also holds for the number of primary reads. A key retaining
its first rank always requests the same remaining suffix,
independently of earlier cuts. Its clipped and full primary
counts can be priced separately. The endpoint formula is exact
for expected counts even when the suffix fits a different number
of capped reads.

The full-sweep byte endpoint is stored POS payload plus the
sum of donor lengths **once per descriptor**. All terms were
recorded before this analysis. Other file bytes and calls are
outside the model. For each row let `Δ` denote excess over the
equally cached inline comparator.

| Placement | Δ bytes separate | Δ bytes full | Δ calls separate | Δ calls full, inclusive |
|---|---:|---:|---:|---:|
| Unpriced | +87,466,444,676 | +1,413,537,861 | +119,016,168 | 1,934,324–1,935,431 |
| Light | +1,211,727,049 | +729,405,023 | +1,705,244 | 1,138,638–1,139,745 |
| Heavy | −42,368,493 | +7,566,988 | +292,262 | 22,379–23,486 |
| High call | +422,607 | +513,880 | +5,348 | 3,625–4,732 |
| Light transfer | +1,453,018,414 | +761,512,274 | +2,211,954 | 1,171,633–1,172,740 |
| Transfer | −14,274,159 | +35,633,890 | +342,824 | 72,897–74,004 |

The reversal occurs where `Δ₁ + (H−1)Δ∞ ≥ 0`. A specific phase
can have a different sign. For example, let three keys intersect
ranks `[0], [0,1], [1]`. At cap 128 the local lengths are 40
and 60. Each donor costs 27. With both ranks shared and `H=2`,
the two phases cost −13 and +7 extra bytes respectively, despite
a mean of −3. This is an abstract accounting example.

## Bounding the unknown primary counts

The aggregate evidence lacks primary counts for the clipped
suffixes. The following comparison needs just the original
overflow and a histogram of descriptor decisions. Write `A_X` for
full-retention primary calls of layout X, `R_X` for its set of
shared ranks and `N` for the original inline calls minus the number
of keys. Here `N = 369,687,854 − 369,686,747 = 1,107`.

For each key, every layout either has an empty suffix or all
layouts need at least one primary call. In the latter case, the
original inline count is an upper bound on its clipped count by
deletion and shrinking. Therefore `A_X − A_Y ≤ N`. This argument
works for any common subset of retained boundaries. In particular,
every placement makes at least `|R_X| − N` extra calls for **every
batch phase** compared with inline, since every descriptor is
requested at least once. Even the smallest arm has 4,732 descriptors.

For full retention we can also bound the difference by
`|R_Y ∖ R_X|`. Compare against the layout using the union. Length
decreases preserve every legal partition. Expanding a single
descriptor back to the X length can add at most one capped
primary request by the [half-cap lemma](pos-stream.md). The
pieces to its left and right in the old request have total
size below the cap. The smaller piece fits with the expanded
frame since each frame is at most half a cap. With full retention
this expansion is paid exactly once. Consequently

```text
A_X − A_Y ≤ min(N, |R_Y ∖ R_X|)
calls_X − calls_Y ≤ |R_X| − |R_Y| + min(N, |R_Y ∖ R_X|).
```

Swap X and Y to get the lower bound. The inclusion bound requires
the half-cap premise. With cap 80, lengths 29, 54, 29 take three
calls and shortening only the middle to 22 takes one.

## Which price changes the choice?

Use the [original objective](pos-ordered.md) and nonnegative
integer call price `c`. The gain of X over Y in thousandths of a
byte equivalent is

```text
1000 (saved_X − saved_Y) − q (bytes_X − bytes_Y + c (calls_X − calls_Y)).
```

For each candidate, intersect the nonnegative half-lines of gain
against the six others using the upper call differences. A surviving
price certifies that candidate as a minimum among these seven
placements. Using lower differences instead gives an outer interval.
This latter test need not be jointly attainable. The lower envelope
uses ties inclusively. Below, gaps mean the aggregates cannot certify
a choice. The [full results](../bench/results/vldb-pos-wd-v1/carry.json)
include outer intervals and the bounds for each arm at its own price.

| Sweeps per thousand | Separate keys, exact | Full retention, certified |
|---:|---|---|
| 100 | Light transfer 0–171, light 172–2,909, high call 2,910–5,067, inline ≥5,068 | Unpriced 0–6,825, inline ≥7,452 |
| 1,000 | Transfer 0–28, heavy 29–192, high call 193–435, inline ≥436 | Unpriced 0–21, transfer 22–28, heavy 30–291, high call 310–473, inline ≥618 |

The storage term matters. With full retention at `q=1000, c=0`,
the unpriced plan's 1,462,377,987 B storage saving outweighs its
1,413,537,861 B transfer loss. At `q=1000, c=64`, heavy still
wins among the seven choices, but the lower bound on its gain
falls to 6,197,802 B equivalents from the independent-key gain
of 38,931,619. A single cold-scan estimate can misprice a plan
even when the ranking at one operating point survives.

## Redesign implication

For the same independent donor model replace key multiplicity
`m` in the [per-rank test](pos-stream.md) by `μ = 1 + (m−1)/H`.
For local width `L` and donor length `d` its strict test is

```text
1000 (L−22) + q μ (L−22−d−c) > 0.
```

Every optimum for the **expected** score contains those ranks.
Shrinking them strictly improves the separable term, and never
increases the optimal primary count for any phase. Some optimum
lies within the same test with `c=0` by the half-cap lemma applied
once per actual descriptor use before taking expectations. The
strict set grows monotonically with `H`. If the coefficient of
`μ` is nonnegative, the test already passes. Otherwise the score
increases when `μ` decreases. At zero call price this gives an
exact descriptor selector. It does not optimize arbitrary overlapping
workloads, shared donor batches or real cache replacement.

This explains how greater reuse can permit **more** sharing under
a combined objective while reversing a read-only advantage at a
fixed placement. The next physical comparison should give both
layouts identical boundary retention, instrument actual suffix
requests, and distinguish resets from donor cache misses.

## Replay

```sh
p=bench/vldb/packed_study
python3 -B "$p/wd_carry.py"
python3 -B -m unittest discover -s "$p" -p 'test_wd*.py'
```

The [independent tests](../bench/vldb/packed_study/test_wd_carry.py)
cover 1,792 small layout families with exact partition enumeration
for each key, all shift choices for batch sizes two through five,
pairwise request bounds, price crossings, the opposing phase signs
and the half-cap counterexample. They require only the public ledger.
