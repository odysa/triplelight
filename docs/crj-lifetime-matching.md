# Missing a perfect matching

The [nominal allocation examples](crj-lifetime-release.md#four-archived-allocation-profiles)
have one exceptional partner per endpoint. This gives exact
sensitivity to the permutation of those partners. Identity minimizes
the optimal peak and reversal maximizes it. If only the exceptional
partner costs anything, the deterministic minimax ratio of picking
a **fixed** order before seeing the permutation is

```text
2h/(h+1),     h = ceil(n/2).
```

Even a randomized order fixed before the permutation has worst-case
expected ratio tending to two, using just two opposite cyclic shifts
as possible inputs. The fixed-order lower bounds leave open policies
that adapt to observations during execution.

```mermaid
flowchart LR
    subgraph Before
        A[One measured profile] --> B[One optimal release order]
    end
    subgraph After
        C[Clock charges and omission permutation] --> D[Count unmatched labels]
        D --> E[Min and max across permutations]
        D --> F[Fixed schedule against a hidden permutation]
        F --> G[One shift for each order]
        F --> H[Two shifts against randomization]
    end
```

## Charges and prefixes

Take an ordered `n×n` product, `n≥1`. Endpoint clocks grow by
`s` at their first partner. An omitted edge `(i,π(i))` adds
`p≥0` to **both** capacities, including when it is the first
partner. Each endpoint retains `r∈[0,s]` at completion, giving
refund `u+p` for `u=s−r`. Charge before refund. Common fixed fees
may be added separately. Costs are uniform on both sides.

Use the [dense release grid](crj-lifetime-monge.md). The first
`i` released rows and `j` released columns account for all cells
in their union. Write

```text
A(i,j) = |{a<i : π(a)<j}|
d(i,j) = i+j−2A(i,j).
```

The `d` open labels are omission pairs with exactly one endpoint
released. This is also the boundary count in the two-queue case
of the [FIFO stack-up model of Gurski, Rethmann and Wanke](https://arxiv.org/pdf/1509.07278#page=10)
with sequences `π(0),…,π(n−1)` and `0,…,n−1`. Here we must also
charge the move before its refund, including the retention
and opening terms.

* **One side only.** After `t≥1` releases on one axis and none
  on the other, the trial peak on that last move is

  ```text
  U_t = (n+1)s + (t−1)r + (t+1)p.
  ```

  All opposite clocks have opened, the previous `t−1` completed
  clocks keep their retentions and the current one is still live.
  The `t` open labels plus the just-completed endpoint give the
  surcharge.
* **Both sides started.** When `i,j≥1` all openings have occurred.
  At `(i,j)` the settled cost is `2ns−(i+j)u + p d(i,j)`. The
  trial price, in either incoming direction, is

  ```text
  V(i,j) = 2ns − (i+j−1)u + p(d(i,j)+1).
  ```

Thus larger prefix counts `A` can only help every fixed word.
Interchanging an ordered adjacent pair of values in `π` to create
an inversion decreases these counts by at most one, so the
optimum increases by between zero and `2p`. For all permutations

```text
max(0,i+j−n) ≤ A(i,j) ≤ min(i,j).
```

The left and right bounds are attained everywhere by reversal and
identity respectively. The optimal prices are ordered in the
opposite direction.

For a tighter comparison to identity, put
`D=max_t(t−A(t,t))`. The deficit `min(i,j)−A(i,j)` is at most
`D` by reducing the larger prefix to the smaller one. A word
optimal on identity therefore loses at most `2pD` against the
actual optimum for that permutation. This estimate assumes the
same basic charges and demand in each comparison. A physical
graph reorder may also change cursor behavior and allocations.

## Closed forms for both extremes

The worst optimum is `U_n`. For every permutation the word with
all rows first attains that word price, since `U_t` increases
weakly and the remaining releases buy no growth. For reversal
every word reaches `i+j=n` where the price is exactly `U_n`,
including if only one side has started. Expansion into real
steps can release the opposite clocks earlier. The sharp
statement concerns the optimum, which is the same over release
words and actual schedules.

For identity `d=|i−j|`. If `n=1` the answer is `U_1`. Otherwise
let `t` be the number of releases on the initial side before
starting the other side. By normalizing the last strip we may
assume `1≤t<n`. Define

```text
Q_t = 2ns + t(p−u)
C_t = max(U_t,Q_t)           for t≥2
C_1 = max(U_1,Q_1,Q_2).
```

The first mixed state `(t,1)` costs `Q_t`. From `(1,1)` the next
state necessarily costs `Q_2` as well. These are lower bounds
for this `t`. To attain them, equalize both prefixes at `t` and
then alternate. Each move toward equality lowers the mixed
price by `u+p`. The first move out of equality costs
`2ns−2tu+2p`, exceeding `Q_t` by `(2−t)p−tu`, which is
nonpositive for `t≥2`. Later cycles only improve this bound.
So the best optimum is `min C_t`.

It suffices to test `t∈{1,n−2,n−1}∩[1,n−1]`. If `p≥u`, both
`U_t` and `Q_t` are nondecreasing and `C_1≤C_t` for all `t≥2`.
Otherwise `Q_t` is decreasing and

```text
Q_t − U_t = (n−1−t)s + r − p ≥ 0   for t≤n−2.
```

Consequently only the last two choices can improve the minimum
in the decreasing case.

### Measured parameter examples

Use `u=2192`, `p=5440`, scalar `r=0` or proof `r=3216`.
These [recorded examples](crj-lifetime-release.md#four-archived-allocation-profiles)
provide nominal parameters and a fixed fee for each row of the
table. Hold both constant while changing the permutation in the
model. The alternative prices have no new native measurements.

| Product | Lowest optimum | Recorded permutation optimum | Highest optimum |
| --- | ---: | ---: | ---: |
| Scalar 4×4 | 95,046 | 103,734 | 109,174 |
| Scalar 8×8 | 120,526 | 120,526 | 147,646 |
| Scalar 32×32 | 336,126 | 336,126 | 441,198 |
| Proof 32×32 | 635,382 | 635,382 | 740,454 |

The side-eight input shows why a price bound does not identify
a schedule. Its optimum equals the identity minimum. The fixed
row-first alternation optimal on identity costs 124,750 on that
permutation.

## Sharp deterministic ratio with a hidden permutation

Now set `s=r=0, p=1` and omit any fixed fee. The policy commits
to the entire partner-ordered schedule before learning `π`.
It suffices to study release words. Any fixed legal schedule
determines a fixed word by recording completions and splitting
the final tie. Its price is at least the word price. Conversely
expanding a fixed word gives a fixed schedule of no higher price.
This works simultaneously for every permutation. The price
of a word is `1+max d`.

**Upper bound.** Take a diagonal cut at which the deficit is `D`.
There are `D` labels with early row and late column and `D` with
early column and late row. If `D>0`, consider the first moment at
which any of these labels closes. All labels of the opposite class
must already have opened because their earlier endpoints precede
this closing endpoint on the same axis. Immediately before closing,
the first label and the opposite class are open. Thus the optimum
is at least `D+2`. The bound also holds for `D=0` since the first
move opens one label.

Alternate releases throughout. At equality at most `2D` labels
are open, and one step away there are at most `2D+1`. Hence the
ratio is at most

```text
(1+min(n,2D+1))/(D+2) ≤ 2h/(h+1),   h=ceil(n/2).
```

For `D≤h−1` use the increasing function `2(D+1)/(D+2)`. For
`D≥h` use `n≤2h` and `(2h+1)/(h+2)≤2h/(h+1)`.

**Cyclic shift.** On any prefix of size `w` rotate the column
partners by `b` positions, `π(i)=(i+b) mod w` there, with identity
afterwards. The optimum is `min(b,w−b)+2` for `0≤b<w`.
Indeed for `0≤t≤w` the crossing count `d(t,t)` equals
`2 min(t,w−t,b,w−b)` by intersecting the rotated and unrotated
length-`t` prefixes. It vanishes thereafter, giving deficit
`min(b,w−b)`. For `b≤w/2` open the first
`b` columns, pair each of the first `w−b` rows immediately with
its own column, then close the last `b` rows. The open count
never exceeds `b+1`. Transpose for the other case and handle
the identity tail one pair at a time.

**Matching lower bound.** After `w=2h−1` moves in any proposed
word let `j` be the number of columns released. Rotate that prefix
by `b=j mod w`. The consumed rows' partners occupy exactly the
unconsumed columns of this prefix, so all `w` labels are open.
The price is at least `2h`. The shift optimum is at most `h+1`
because `min(j,w−j)≤h−1`. This also covers the unit-size case.

## Randomization against two shifts

Fix `1≤k<n/3`. Let the permutation be either full rotation by
`+k` or by `−k`, each with probability one half. Each has optimum
`k+2`. For this pair alone the exact randomized minimax ratio is

```text
(4k+3)/(2(k+2)).
```

For the lower bound fix **any** release word and inspect its state
`i+j=n`. Write `A_+,A_−` for the numbers of completed labels at
that cut. If `j<k` then `A_+≤k−j` by counting the wrapped part
of the row prefix, and `A_−≤j`. The sum is at most `k<n−2k`.
The same holds for `j>n−k` by transposition, which exchanges
the two permutations.

Otherwise `A_+≤j−k` and `A_−≤i−k`. Their sum is at most `n−2k`.
The two open counts therefore sum to at least `4k`, with at least
`4k+2` if the inequality is strict.

In the equality case each individual bound is tight. Since
`A_+≤i` and `A_−≤j`, both `i` and `j` lie in
`[(n−k)/2,(n+k)/2]`, strictly inside `(k,n−k)`.
If the next move is a row, its partner `i+k≥j` under the positive
shift is unconsumed. If the next move is a column, its partner
`j+k≥i` under the negative shift is unconsumed. Either way one
of the two peak open counts exceeds its value at the cut by at
least one. Thus the two peak prices sum to at least `4k+3`.

This bound survives averaging over any choice of fixed word.
The worse of the two *fixed* inputs attains at least the average
expected price. To match it on these two inputs, flip a fair coin
between strict alternations beginning with a row or a column.
For row-first alternation the positive shift has at most `2k+1`
open labels. The negative shift has at most `2k`. In a state
`(t+1,t)` of the latter, if `t≥k` then at least `t−k+1` labels
are already closed by columns `0,…,t−k`. If `t<k` there have
been fewer than `2k` steps. The transpose exchanges the two
bounds. This proves equality for that game.

For all hidden permutations choose `k=floor((n−1)/3)` when
`n≥4`. The randomized minimax ratio lies between
`2−5/(2(k+2))` and `2−2/(h+1)`. Its gap from two is
`Θ(1/n)`. This conclusion concerns fixed schedules only.

## Checks

Reproduce the [finite checks](../bench/results/crj-rectangle-proof/lifetime-matching.json)
from the repository root with

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_matching
```

The [verifier](../bench/vldb/crj/rectangle_proof/lifetime_matching.py)
compares the formulas with the exact sparse ledger solver.

* For sides 1 through 5 it checks 7,650 profiles, every permutation
  with `s=0,…,3`, `r=0,…,s`, `p=0,…,4`, including 14,150
  ordered adjacent inversions.
* For sides 6 through 8 it checks another 92,160 combinations
  using the two nominal price settings, plus the four archived
  examples above.
* Direct opening and closing of labels checks all 697,334
  word and permutation combinations through side 6. Opposite
  shifts use 250,924 words on sides 4 through 10 and all central
  cuts on those sides and 31, 64, 127 and 512. At side 512
  the two-input game has value `683/344`.

These checks concern nominal peak charges. They make no timing
or resident memory estimate.
