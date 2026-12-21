# Compressing a release order with bounded excess bytes

The [monotone clock model](crj-lifetime-balance.md) admits a shorter
description of a good offline order. Mark selected terminal refunds.
Keep the order of **only the markers**, and complete consecutive strips
up to each marker. The peak increases by at most the largest total
refund in any one contiguous run of unmarked positions on one axis.
Refunds can include arbitrary nonnegative terminal retentions via the
net amount actually released. This bound uses a truthful ordering of
the markers. It makes no unit-capacity or single-active-clock promise.

```mermaid
flowchart LR
    subgraph Before
        A[Known complete release word] --> B[Strip-by-strip execution]
    end
    subgraph After
        C[Marker interleaving] --> D[Release one strip on the requested side]
        D --> E[Observe net refund after billing]
        E --> F{Threshold exceeded}
        F -->|no| D
        F -->|yes| G[Advance to next symbol]
        G -->|more symbols| D
        G -->|done| H[Finish both unmarked tails]
    end
```

This is a separate additive guarantee. The
[exact randomized advice result](crj-lifetime-markers.md) uses a
different adaptive decoder and a narrower model.

## A release word and its cost

Assume `m,n≥1`. Count releases **from one** in this note. Let `R_i`
be the `i`th row release for `1≤i≤m−1` and `C_j` the corresponding
column releases for `1≤j≤n−1`. The final row and column finish
together at the last cell and have no symbols. A release may refund
zero. Write `r_i,c_j` for nonnegative refunds, each the live endpoint
capacity less any terminal residue. Cell acquisitions include all
nonnegative clock increments and permanent cell outputs.

For each prefix with `i` released rows and `j` released columns define
`U(i,j)` as the union of those leading rows and columns. Let `P(i,j)`
be the acquisitions on that union, counting overlaps once. For a strip
order issuing the next row release `R_i` at state `(i,j)` the peak
within that strip occurs just before its refund, at

```text
P(i,j) − sum_{a<i} r_a − sum_{b≤j} c_b .
```

The transposed formula holds for a column release. The final joint
payment is all acquisitions less all earlier refunds. Its amount is
independent of the release word. All these formulas charge the last
acquisition on each strip **before** taking the strip's own refund.

For any partner-order-preserving schedule, extract its release word.
At the same step its purchased cells include `U(i,j)` and its prior
refunds agree. Replacing its execution by the strip order therefore
never increases its peak. The joint last cell is unchanged. This gives
an optimum among release words and the usual monotone lattice dynamic
program. A full word requires at most
`ceil(log₂ binom(m+n−2,m−1))` bits by ranking fixed-multiplicity strings.

## Projection lemma

Choose any row and column markers. Let `H` be the maximum total refund
of an uninterrupted run of **unmarked** endpoints on a single axis,
including the initial run, the final tail or the entire axis if
unmarked. An empty run contributes zero.

Project the reference word onto those markers. For each next row
marker, release all rows from the current boundary through that marker.
Likewise for columns. Once all markers are done either tail can go
first. Let `L` and `L'` be the old and new peaks. Then

```text
L' ≤ L + H .
```

**Proof.** Look at a new payment immediately before refunding `R_i`,
with `j` columns already released. Find the earliest reference prefix
containing the same `i` rows and `j` columns. It has at least the
acquisitions we need. Its last endpoint is either `R_i` or `C_j`.
Compare to its charge before that last refund.

* If the reference releases `R_i` last, let `v≥j` be the number of
  columns completed there. It has already deducted the extra column
  refunds `c_(j+1),…,c_v`. No such column is marked. Within a row
  block, the next uncompleted column marker follows the marker ending
  that row block in the reference. In a tail all markers are already
  covered. The extra deducted amount is at most `H`.
* If the reference releases `C_j` last, `j≥1` and it has completed
  `u≥i` rows. Its extra prior deductions, relative to the new payment,
  equal

  ```text
  r_i + … + r_u − c_j .
  ```

  The first term is **the very row being released now**. It cannot
  be omitted. In a full row block, the previous column position `j`
  is a completed column marker. The row marker ending the current
  block follows `C_j` in the reference. Thus every position from
  `i` through `u` is unmarked. In an unmarked row tail there are
  no more marked rows, regardless of which tail goes first. The
  extra deduction is again at most `H`.

The column argument interchanges the two roles. The last cell is
identical. No order need be inferred among simultaneous final drops.
This proves the lemma even for nonoptimal references.

On `2×2`, let rows cost zero and both columns cost one throughout.
Drop all charges on completion, with no markers. Use `CR` as the
reference and `RC` as the reconstruction. At its `C` payment the new
order holds two while the reference at the covering `R` payment holds
one. The missing correction is precisely the current column refund.

**Fixed stride.** Mark every `h`th release separately on each axis,
for any integer `h≥1`. All runs have length at most `h−1`. In
particular `H≤(h−1) max(r_i,c_j)` with maximum zero if no refunds
exist. The word requires at most

```text
a = floor((m−1)/h)      b = floor((n−1)/h)
bits = ceil(log₂ binom(a+b,a)) .
```

For a sharp example take `m=n=h≥2`, zero-cost rows, all columns one
from first use and full refunds. No nonfinal marker exists. A column
sweep costs one. Taking the row tail first activates all `h` columns
before any can drop. The difference is exactly `h−1`. Transpose for
the opposite fixed tail preference.

## Fewest markers under a refund budget

Given a permitted excess `D≥0`, process refunds independently on each
axis, keeping their running sum since the last marker. If the next
refund would put this sum **strictly above** `D`, mark that endpoint
and reset the sum to zero. Otherwise leave it unmarked. A tie does not
create a marker. The remaining tail always fits. An individual refund
larger than `D` is itself marked.

Each marker ends an interval of weight greater than `D` beginning
immediately after the previous marker. Any feasible placement must
hit every such interval, which are disjoint. This is the classical
[interval piercing argument](https://faculty.sites.iastate.edu/zerbib/files/inline-files/Topological_Methods_in_Combinatorics%20%2816%29.pdf#page=1).
The construction attains the lower bound. The first mark is the latest
possible first mark, because missing it without any earlier mark
leaves an over-budget prefix. Apply the same argument after a tie to
obtain the lexicographically latest minimum-cardinality placement.

The two separate minima minimize the number of possible interleavings
for fixed marker counts because the binomial count is nondecreasing
in both counts. This is optimality for the stated **run-sum certificate**.
An input may admit a better code by exploiting its acquisition schedule,
its answers or other structural promises.

### The decoder needs the order, not the positions

Give the decoder the marker word and `D`. On a row symbol finish row
strips one at a time, adding each observed refund **after** charging
all its acquisitions. Stop this symbol immediately after the first
sum exceeding `D`. The oracle applied the same test to the same
axis-local sequence, so this identifies the correct endpoint exactly.
Reset before taking another symbol. Columns work the same way.
No refund estimate or position directory is necessary during execution.

The marker order is still advice. For unknown counts `a,b` an explicit
header of `ceil(log₂ m)+ceil(log₂ n)` bits suffices, followed by a
fixed-count rank as above. If upper counts `a',b'` are already known,
append dummy symbols after the genuine projection to fill the two
counts. An extra symbol can consume an entire remaining tail or no
strip if that axis has already finished. It cannot terminate at
another genuine marker, and either tail order is safe. Thus a rank
among `binom(a'+b',a')` choices needs no header or dummy delimiter.

For integer bytes, a public upper bound `F` on one axis's total refunds
gives the upper count `floor(F/(D+1))`, capped by the number of its
nonfinal endpoints. Indeed every disjoint interval used by the greedy
lower bound costs at least `D+1`. Using only the dimensions as upper
counts can eliminate the compression benefit.

## Verification

The [standalone checker](../bench/vldb/crj/rectangle_proof/lifetime_stride_checks.py)
compares all release words, all marker subsets on each axis and both
tail directions for 75 grids with each dimension from one to five.
It reconstructs strip charges independently by issuing each cell, and
checks the best against the dynamic program over all legal progress
states. The [receipt](../bench/results/crj-rectangle-proof/lifetime-stride.json)
contains 753 original paths, 188,286 projections and 1,387,992 local
comparisons. Of those, 323,166 compare to an opposite-side refund
and 144,389 of the opposite-side comparisons have a strictly larger
reconstructed charge. There are 10,400 positive tight gaps.

The weighted test compares all subsets on 5,461 refund vectors of
length zero through six, with entries from zero to three and all integer
budgets through each vector's total. All 51,883 comparisons verify
both the minimum count and the tie rule. A second test reconstructs
4,914 words from actual refunds alone and checks 19,656 padded decodes.
Padding changes the tail order 1,728 times without breaking the bound.

The seeded profiles add 100,000 reconstructions, including positive
output and arbitrary retained fees. The analytic tight family runs at
all strides from two through seventeen. This concerns charged live
storage only. It does not establish a latency advantage or assume a
learned ordering is accurate.

```sh
work=$(mktemp -d)
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_stride_checks > "$work/stride.json"
cmp "$work/stride.json" bench/results/crj-rectangle-proof/lifetime-stride.json
```
