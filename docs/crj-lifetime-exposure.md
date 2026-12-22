# When a sorted identity hole releases one column early

Use the [sparse ordered peak model](crj-lifetime-sparse.md).
The input is a public set of requested cells. Each row and column
serves partners in increasing order. Each cell reveals two fixed
nonnegative endpoint increments at commit. Both are billed before
either endpoint can drop to a permanent residue. There is no
unrelated transient scratch. Write `P` for the least peak of an
order respecting these constraints.

For the shape below, the ordinary two-arm policy is **exactly
3-competitive**. So is every variant that adaptively discounts
the early column in the comparison, even with random choices.
One fixed three-row family defeats them all. This is a statement
about a policy class. No lower bound on every possible online
controller follows. A different [fixed score](crj-lifetime-identities.md)
applies when the two axis maxima coincide.

## Support and score

Use zero-based indices in an `m×n` rectangle with `m≥2`.
Choose an interior column `0<h<n−1`. Require

* the whole final column,
* the entire final row except the absent cell `(m−1,h)`,
* column `h` filled through row `m−2`, and
* the cell `(m−2,h+1)`.

All other cells can be absent. For a sorted literal product with
zero-length star identities already counted, this happens if the
largest row ID occurs strictly inside the column IDs. Column `h`
is that occurrence. Later columns are complete since their IDs
exceed every row ID. Transpose the result for the opposite case.
An occurrence at index zero has no earlier column to overtake.
If the maximum is absent on the other axis and that axis has a
larger maximum, the ordinary linked-terminal guarantee applies.
These tests concern distinct literal IDs in a common order. Check
the actual support again if changing to shared role identifiers.

Run the [virtual order](crj-lifetime-sparse.md#model-and-implementation)
with zero-growth holes. Physical releases are at last real use.
The full virtual accounts defer release to the end of each strip.
At first unfinished row and column `x,y`, bill a fresh corner
first. With a served corner and both arms open, form

```text
S = prior row retentions    + live column charges right of y
T = prior column retentions + live row charges below x .
```

Discount just the contribution of column `h` by giving it any
weight in `[0,1]`. It is in `S` when `y<h`, absent at `y=h`
and a retention in `T` for `y>h`. Extend the row on the smaller
row score or the column on the smaller column score. Either tie is
legal. Allow a new discount and a new tie preference at every step.
Only the comparison receives discounts. A fixed score can skip runs
of unchanged holes. The adaptive theorem even allows changes at
dummy cells, which need not permit those jumps.

```mermaid
flowchart LR
    subgraph Before
        A[Full virtual clocks] --> B[Compare external sums]
        B --> C[Extend cheaper arm]
    end
    subgraph After
        D[Same full clocks] --> E[Give early column weight from zero to one]
        E --> F[Extend cheaper arm]
        D --> G[Bill full growth before release]
        G --> H[Audit exceptional cases at two offline cuts]
    end
```

## Upper bound

Let `Z=(m−2,h)` be the real release of the special column.
Every row release is ordered by the final column. All column
releases except `Z` are ordered by the final row. The required
neighbor makes `Z` precede column `h+1`'s release, and therefore
all later column releases. Only column `h` can finish while
earlier columns remain.

### Arm estimates

The [delayed refund inequality](crj-lifetime-sparse.md#price-of-delaying-refunds)
bounds the full virtual optimum by `P` plus at most the special
column's refund, hence by `2P`. A second virtual instance zeroes
this column's growth and retention. It has no pending refund of
positive size, so its virtual optimum is at most `P`. The same
online order runs on both sets of accounts.

Use the [dense notation and one-step bounds](crj-lifetime-balance.md#proof).
Let `A,B` be the full current capacities of the focal row and
column and `a,b` their respective capacities through their mutual
corner. At any served virtual corner, including a post-growth
cut before refunds, define

```text
D = a+b,    R = A−a+S,    C = B−b+T .
```

The full virtual total is `D+R+C`. Write `V` for the current
contribution of `h` to `S` before discount, zero when `y≥h`.
The liabilities satisfy

```text
R ≤ 2P,   C ≤ 2P,   and when y≤h,   R−V ≤ P .
```

For clarity, the dense arm proof is one-sided. If a row choice is
allowed by `S≤T` in some dense accounts, its external charge
`A+S` plus the two new increments is at most those accounts'
offline peak. It bounds both the new row liability before release
and the successor's after any immediate row retirement. An
opposite-arm step can only maintain or decrease the row liability,
including through a column promotion. The corner itself only
updates the base. A forced final-column corner leaving a new row
liability charges just completed row retentions. This argument
needs no hypothesis on earlier choices. The analogous statements
hold for the column.

While `y≤h`, every row choice is allowed in the zeroed accounts,
since zeroing can only reduce its score. Thus its zeroed row
liability `R−V` stays at most `P`. Adding `V≤P` gives the full
row bound. Every column choice in this part is allowed in full
accounts and gives `C≤2P`. Later, with `y>h`, every row choice
is allowed in full accounts. Every column choice is allowed in the
zeroed accounts, so its resulting full liability adds at most the
special retention to `P`. The carried column liability at the
transition might exceed `P` even after zeroing. It is already
bounded by `2P` in full and cannot rise until the next column
step. This proves all three estimates.

### One offline cut when the early release does not intervene

Fix an optimal sparse order. If `y>h`, the earlier of the releases
of `x,y` pays at least `D+min(R,C)`. At a row-first release it
pays `A+b+S` because all columns right of `y` have reached through
`x` and have not retired. At a column-first release it pays
`B+a+T` because all prior columns have retired and later rows
have reached through `y` without retiring. If both finish at their
common cell, charge before either drop. The same argument works
for `y≤h` when one of `x,y` retires **strictly before** `Z`.
At that early cut no later column could have retired if the row
went first. If the column went first, all prior columns are
ordinary and ordered. Constant prefixes on holes do not change
these comparisons. Thus the full price is at most `P+2P`.

### Two offline cuts when the special column ends first

It remains to consider `y≤h` when `Z` occurs by the releases of
both `x` and `y`. Include equality if `y=h`. Write the full price as

```text
(R−V) + (a+B+T+V).
```

The first term is at most `P`. Partition the second term as follows.

* At `Z` bill the row prefixes through `y` for rows `x` through
  `m−2`, the column `y` prefix of `B` excluding any last-row
  increment and the charge `V`. All these requests were required
  to finish column `h`. Every such row has progressed at least
  through `y` because it must have paid column `h`. None has
  retired, as row `x` has not yet done so. Column `y` has reached
  through row `m−2` and cannot have retired earlier either.
  When `y=h` the special charge is already in `B` and `V=0`.
  This part is bounded by `P`.
* Charge the prior column retentions, the final row's prefix in
  `a+T` and any last-row increment included in `B` together.
  When `y<h` the last row has processed columns strictly before
  `y` and possibly `y`. The same real prefix in the optimal
  schedule contains those retentions and the final row's charge.
  If the last payment is at `y` use the instant after growth
  before releasing `y`. When `y=h` stop after column `h−1`.
  The missing position contributes zero. This part also costs at
  most `P`. An empty prefix has zero cost.

All terms are covered, including `a` in the second part if
`x=m−1`. This proves the factor three. The real ledger only
drops sooner than the virtual one.

The neighbor hypothesis is needed in this proof. Drop cells
`(2,1)` and `(1,2)` from a `3×4` grid. Buy one on column two at
`(0,2)` and one on row one at `(1,1)`, no other costs or residues.
Column two can now finish before `(1,1)` for `P=1`. The dummy
corner `(1,2)` can have both fees in `D`. Both middle columns are
exposed. We retain this failure of the one-cut argument.

## Sharpness on three rows

Use a `3×4` rectangle missing only `(2,2)`. For example sorted
literal axes `[1,2,5]` and `[3,4,5,6]` give this omission.
For integer `K≥1` all charges vanish except

| Cell | Row increment | Column increment |
|---|---:|---:|
| `(0,1)` | 0 | 1 |
| `(0,2)` | 0 | `K` |
| `(0,3)` | `K` | 0 |
| `(2,0)` | `K+1` | 0 |

All retentions are zero. Before reaching column two on row zero,
the controller must take `(2,0)`. Indeed if the unit on column one
arrives first, the row score is strictly positive and the column
score stays zero up to that payment. When column zero retires,
serve the corner `(0,1)` if necessary. Now the row score remains
at most `K`, even after paying column two, while the column score
is `K+1`. Thus the algorithm reaches `(0,3)` with both earlier
column charges and the last row still live. The price is `3K+2`
on every path, independently of all weights and ties.

An offline order can fill the two rows through column two first,
releasing column two at `(1,2)`. Finish rows zero and one and then
run the last row. This costs `K+2`, forced since the row-two
charge and the unit on column one coexist at `(2,1)` before
release. Thus even an oblivious input gives limiting ratio three.
The missing action is access to an **interior** release. From
`(0,1)` the virtual policy cannot choose `(1,2)` while the top
row and column one remain unfinished. Merely reweighting the
special charge does not introduce that action. The [one-step
price experiment](crj-lifetime-offers.md) considers every legal
next cell and exposes a separate limitation.

## A different bound for narrow demands

For **any** sparse demand, a complete column sweep has factor
at most `m`. More precisely let `w` be the largest number of row
spans covering the same column, where the span is from first to
last requested partner inclusive. If all residues vanish the factor
is at most `w`. With residues it is at most `min(m,w+1)`. Exchange
axes for a row sweep.

In a column sweep assign completed column retentions to each
column's last row. At the current cell `(i,j)` temporarily charge
the full column `j` to row `i` as well. The bucket of row `i`
now consists of its own capacity, earlier column retentions
assigned to it and the full current column charge. Every feasible
offline schedule holds these simultaneously at `(i,j)` before
dropping either endpoint. After the step the current column leaves
this bucket or contributes only its residue, and the row may drop
to its residue. Thus each bucket is at most `P` by induction,
including untouched buckets. At most `w` buckets have row spans
covering `j`. Future ones are empty. Earlier ones contain only
permanent retentions, whose sum is at most `P` and vanishes in
the zero-residue case.

Both span prices are tight. Use `w` rows covering two common
columns. Each row acquires one at the first column and releases
at the second, all else zero. A row sweep costs one while the
column sweep holds all `w`. For the extra unit add one disjoint
singleton in its own earlier row and column, charging and keeping
one. An offline order processes this singleton last.

In particular a two-row instance always has a factor-two policy.
On the three-row obstruction above the column sweep pays `2K+1`,
strictly better than the two-arm price while preserving a
threefold guarantee for all profiles of that size. A column sweep
requires a column-major order with each column's partners sorted.
Computing spans takes two boundary updates per row and a prefix
sum. A density estimate or a throughput prediction does not follow
from this charge bound.

## Reproduction

The [independent checker](../bench/vldb/crj/rectangle_proof/lifetime_exposure.py)
enumerates every distinct pair of arm tips and focal endpoints
reachable by **any** legal discount at each step. A move need only
be legal at one extreme of the interval because the score is
affine in the current weight. The verifier reconstructs the
accounts from partner prefixes and checks both arm inequalities
and the two-cut estimate whenever the ordinary single-release
inequality fails. Real release is immediate in the measured price.
Exact sparse optima range over every legal downset. The original
streaming arm implementation with fixed row ties at full and zero
weights is checked against this interval.

| Profiles | Count | Offline sum | Full | Zero | Column sweep | Best reachable | Worst reachable |
|---|---:|---:|---:|---:|---:|---:|---:|
| Small interiors, variable fees and residues | 560 | 51,080 | 56,173 | 55,527 | 55,729 | 52,413 | 59,056 |
| Three unit increments on `3×4` | 3,080 | 5,347 | 6,327 | 6,272 | 6,266 | 5,470 | 7,140 |
| Sorted literal subsets | 450 | 58,515 | 66,085 | 64,995 | 68,365 | 63,324 | 67,695 |

There were 148,010 reachable transitions in those three panels.
The one-cut inequality failed 83 times. The narrow-demand check
separately tested 974 profiles and 22 tight cases. At `K=32,768`
the sharp family costs 98,306 against 32,770, with 65,537 for a
column sweep. These counts use constructed increments. Realizing
the support by sorted endpoint factors does not show that a
particular graph realizes these arbitrary prices.

```sh
work=$(mktemp -d)
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_exposure > "$work/exposure.json"
cmp "$work/exposure.json" bench/results/crj-rectangle-proof/lifetime-exposure.json
```
