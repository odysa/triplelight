# A sharp score for a missing terminal pair

Take the [sparse live-charge problem](crj-lifetime-sparse.md).
Assume at least two rows and two columns. Require every real cell
in the last row and column **except** the missing lower-right
corner. All interior positions are optional. This includes the case
of a sorted product of distinct literal IDs with equal maxima after
handling star equalities separately.

Change only the score used to choose the next virtual arm. Give
the two final endpoint capacities weight `α∈[0,1]` in that score.
The worst-case peak ratio is exactly

```text
2 + max(α, (1−α)/(1+α)).
```

The best fixed weight is `√2−1`, with ratio `1+√2`. Counting
both at full weight or ignoring both gives ratio three. This
comparison optimizes one policy family. It is not a lower bound
against arbitrary online strategies.

```mermaid
flowchart LR
    subgraph Before
        A[Actual growth] --> B[Full scalar charges]
        B --> C[Extend cheaper external sum]
    end
    subgraph After
        D[Actual growth] --> E[Same scalar charges]
        E --> F[Discount the two terminal clocks for comparison only]
        F --> G[Extend cheaper adjusted sum]
        G --> H[Pay full cost before any retirement]
    end
```

## Rule

Number the two axes from zero. Run the sparse skip mechanism and
the same virtual release order as in the
[dense proof](crj-lifetime-balance.md). The two final endpoints
can be physically released at their last real requests, even
though their charges remain in the virtual accounts through the
last dummy. The corner is always paid first when missing.
Write `x,y` for the current focal row and column. At a choice
both are nonfinal. Use

```text
A, B       = current focal charges
a, b       = focal charges at their mutual corner
u, v       = charges of the final row and final column
S = S₀ + v = prior row retentions plus all column charges right of y
T = T₀ + u = prior column retentions plus all row charges below x.
```

Extend the row if `S₀+αv≤T₀+αu`, otherwise the column. Either
fixed tie preference is allowed. In particular, it is the final
**column** charge that appears in the row score. Always charge full
capacity in the objective. Indexing the two current final capacities
uses the same arrays. A score does not change on a dummy step before
retirement, so the sparse jumps are still valid.

The [verifier](../bench/vldb/crj/rectangle_proof/lifetime_identities.py)
computes the sign at the optimal weight by forming
`U=S−T−2(v−u)` and `V=v−u`. When signs oppose, compare
`U²` and `2V²` to determine the sign of `U+√2 V`. There is no
floating-point tie. A fixed-width implementation would need to
budget the full products or another exact comparison.

## Proof against the unrestricted sparse optimum

Let `P` be the least peak over all partner-order-preserving
schedules of the real requests. All nonfinal row terminals are in
the last column, in order. Nonfinal column terminals are in the
last row, in order. Only the last endpoint on each side may be
released early relative to that order.

First consider a cut with a served virtual corner, including the
post-growth instant of a real payment before any drops. Define

```text
D = a+b,    R = S+A−a,    C = T+B−b.
```

The full virtual price is `D+R+C`. We claim `D+min(R,C)≤P`.
For nonfinal `x,y` consider whichever of these two clocks an
optimal real schedule releases first. If `x` finishes first,
that instant holds the current row charge or more, all earlier row
retentions and at least the corner's charge on column `y`.
Columns to the right have reached through `x`. Nonfinal ones
cannot retire before `y`, and even the last column cannot
retire before `x`, since its own terminal includes the last
nonfinal row. Hence `D+R≤P`. Exchange axes if `y` finishes
first. Holes can only make a prefix constant between requests.

If `x` is the final row but `y` is nonfinal, the payment
`(x,y)` is the terminal of `y`. Earlier columns have finished.
The last row has just paid at least its corner charge, even on a
simultaneous release. This gives `D+C≤P`. Apply the transpose
when only `y` is final. The common last position is a dummy with
no new charges. It cannot raise the peak.

### Modified external estimate

Put `ε=max(α,(1−α)/(1+α))`. Suppose the row is chosen and
the next cell `(x,j)`, `j>y`, has total growth `δ`. Use
pre-step values of the symbols in the rule. We show

```text
A + S + δ ≤ (1+ε)P.
```

If `x` finishes first offline, the preceding release argument on
the new state covers the left side in full. Suppose instead that
`y` finishes first. Until `x` finishes, no later nonfinal row can
have retired. At the release of `x` the later nonfinal rows have
seen their partners through `y`, and earlier column retentions
have accrued. The last column has acquired at least `v`, even if
it drops at that very payment. Thus

```text
T₀ + v ≤ P.
```

For a real payment examine the later of the offline time of
`(x,j)` and the release of `y`. This cut pays `A` and both
increments. The row cannot have retired earlier. If the new column
was charged first it survives through the release of `y`, since
a nonfinal column to the right ends later, and a payment in the
last column would itself finish `x`. The cut also holds `T₀`.
A dummy arm step has zero increments and cannot be in the last
column. Use the time of the release of `y` or when `x` reaches
the real prefix through `j`, whichever is later.

There are two cases.

* If the final row still holds its charge at this cut, the
  comparator pays at least `A+δ+T₀+u`. The excess in our target
  is then at most `S−T≤(1−α)(v−u)` by the choice rule.
  When `v>u` the same rule gives `T₀≥α(v−u)`, hence
  `(1+α)(v−u)≤T₀+v≤P`. This costs at most
  `(1−α)P/(1+α)`.
* If the final row has retired, `j` must be the final column.
  Otherwise every needed real prefix through `j` was already
  paid by that retirement, including the earlier release of
  `y`. Now `(x,j)` charges the final column itself, paying its
  earlier `v` in addition to both new increments. Therefore
  `A+δ+T₀+v≤P`. The excess is at most
  `S₀−T₀≤α(u−v)≤αP`.

Both estimates use capacities at the charged instant before any
refund. In particular `v` counts only the amount *before* a new
last-column increment. It is disjoint from `δ`. The column case
is symmetric.

### Promotion

Inductively `R,C≤(1+ε)P` at every charged real cut. They start
at zero. A row choice increases `R` by `δ` with
`R_new+a=A+S+δ`, and leaves `C` unchanged. On immediate row
retirement, the successor row has at most its corner prefix. Its
new liability is the old external sum plus the new column growth
and the retiring row's residue. This is at most the same row
estimate. The opposite liability loses the promoted row's existing
charge and cannot rise when the column baseline advances.

If the next corner is absent, its forced payment changes only
the base. On forced retirement of a corner in the last column,
the successor row liability consists just of prior row retentions.
These are bounded by the common final retention sum. Exchange axes
for column promotion. At the final dummy there is no further choice.
This proves the induction, including runs of compressed dummy
positions. Combining it with the release bound yields

```text
D + min(R,C) + max(R,C) ≤ (2+ε)P .
```

## Two opposing lower families

Use all cells except the final corner. All unlisted increments
and all terminal retentions vanish. Let `K` be a large integer and
`t=floor(αK)`.

**Waiting too long on the final row.** For `α>0` take two rows
and `t+2` columns with `t≥2`. The last row acquires `K` at
column zero. Each of the `t` interior columns acquires one
at row zero, and the last column acquires `K+1` there.
A column sweep pays `K+1`, forced by the last column. After the
first interior column or the first retirement, both tie choices
reach the state with column zero retired and the last row held.
The row score before the final column is at most `t−1<αK`
because the first unfinished column itself is excluded. The policy
therefore bills `2K+t+1`, a limiting ratio of `2+α`.

**Waiting too long on the final column.** Use four rows and
three columns. Put `z=t+2`. These are the nonzero increments

| Cell | Row | Column |
|---|---:|---:|
| `(2,0)` | `z` | `K` |
| `(0,1)` | 0 | 1 |
| `(0,2)` | 0 | `K` |
| `(1,1)` | 0 | `K` |

Both ties reach `(2,0)` before `(0,2)`. Thereafter the row
finishes since the regular external charge of one is below `z`.
At row one the adjusted score `1+αK` remains below `z`.
Paying `(1,1)` brings the total to `3K+z+1`. A column sweep
pays `K+z+1`, unavoidable at the real cell `(2,1)`. The ratio
tends to `2+(1−α)/(1+α)`.

The two curves cross exactly at `α=√2−1`. Since one increases
and the other decreases, these examples match the upper bound at
every weight, for either tie rule. The ordinary full-price rule
still reaches its example if purely terminal jumps are clipped.
The first such release leaves a single forced column or row of
real work. Scoring changes after that release cannot affect the
remaining real order.

### A local continuation lower bound

Changing the last decision to use a richer policy can face a
separate obstruction. The following condition is important. We
**start from a particular paid prefix**, reachable by the optimal
fixed weight. A different policy from the start may avoid it.

Let `t=floor((√2−1)K)≥2` and `j=t+1`. Use four rows with real
partner lists

```text
0        all columns 0 through j
1 and 2  just 0,1,j
3        columns 0 through t.
```

Take the common paid state comprising row zero through `t` and
all of column zero. Its only charges are `K` on row three at
column zero and a unit on each interior column at row zero. No
positive charge has yet dropped. For either tie the optimal
fixed-weight policy reaches this state. Its next candidate is
`T=(0,j)`. The only other eligible cell is `M=(1,1)`.

Two fixed continuations agree on the entire prefix.

* Input A gives row zero `K+1` at `T`. A column sweep attains
  the exact optimum `K+1`.
* Input B gives each of rows zero, one and two `K` on its own
  request at `T,M,(2,1)` respectively. A row sweep attains
  `K+t`. At `T` all interior columns have been purchased. If any
  has already retired, row three has processed column one. This
  requires rows one and two to hold their units of size `K`,
  since neither can finish before `T`. Thus `K+t` is necessary.

The least possible peaks conditional on each next cell, even
allowing the scheduler to know which continuation it has **after**
the decision, are

| Input | `T` first | `M` first |
|---|---:|---:|
| A | `2K+t+1` | `K+t` |
| B | `2K+t` | `3K+t` |

The `T` column is forced by the next payment and attained by
finishing rows one, two and three in turn. For A after `M`,
finish column one, finish row three, then process the last column.
For B after `M`, the only next actions are `T` and `(2,1)`.
Either bills another `K` before any positive charge can drop.
Taking `T` next allows the held rows to finish in order.
Thus even an arbitrary deterministic decision from this prefix
has limiting worst ratio `1+√2` on these two continuations.

Divide each input row by its own offline price. Call the resulting
entries `AT,AM,BT,BM`. Choosing `T` with probability
`(BM−AM)/(AT−AM+BM−BT)` equalizes the expected rows. The
dual distribution putting probability `K/(2K+t)` on A equalizes
the columns. Both give

```text
2 − (K+t)/[(K+1)(2K+t)] .
```

The two futures reveal themselves at the first new step.
This is the exact oblivious randomized value of the **local**
two-input decision, tending to two. It is neither a general
randomized guarantee nor a lower bound on controllers that could
choose a different prefix. The [checker](../bench/vldb/crj/rectangle_proof/lifetime_identity_game.py)
uses rational arithmetic and enumerates the complete continuation
set for the small cases.

## Other literal products

When the two axis maxima differ, the [sorted identity
lemma](crj-lifetime-sparse.md#sorted-identity-holes)
permits at most one exposed endpoint. With none, use the ordinary
factor-two rule. With one, there is a simple factor-three policy.
Set every virtual charge and virtual retention of that endpoint
to zero. Still pay its full physical price. In the remaining
instance all pending refunds vanish, and the sparse optimum is at
most `P`. Thus the virtual peak is at most `2P`. Adding back
one endpoint costs at most another `P`. The same reasoning applies
to any support with just one exposed endpoint. This policy makes
no claim of optimality in that case. A [single-column analysis](crj-lifetime-exposure.md)
shows a sharp factor three for adaptive discounts on the sorted
support. Remove empty terms after the
identity prepayment. If either axis has length one, just process
its unique legal order.

## Checks, including regressions

The small sorted sweep covers all 3,249 pairs of ordered subsets
of six IDs with at least two per side. Each gets three profiles
and both ties. Unrestricted sparse optima are computed over all
downsets. The equal-maximum subset has 3,735 profiles. The check
also covers 682 arbitrary interior masks through `4×4` with the
specified last row and column. At every real payment it checks
both the release lower bound and the arm inequality.

| Cases, both ties | Plain peak sum | Chosen peak sum | Wins | Losses |
|---|---:|---:|---:|---:|
| Equal maxima, optimal fixed weight | 1,427,589 | 1,431,680 | 380 | 606 |
| Arbitrary interiors, same weight | 59,725 | 60,108 | 44 | 124 |
| One exposure, virtual omission | 998,563 | 993,262 | 766 | 509 |

The stronger worst-case theorem does not translate to a general
observed gain. In the raw weighted directed-ring test from the
[sparse path replay](crj-lifetime-sparse.md#path-and-bag-transfer)
with 127 positions, the two ordinary peaks of 930 and 937 arrivals
both become 929. At 17 positions both rise from 64 to 65. The
tests with unequal maxima drop the largest source or target from
the input factors. Every variant checks the weighted count and all
per-cell events. None measures traversal speed, process memory
or actual bytes. These alternative rules are proof controls.

```sh
work=$(mktemp -d)
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_identities > "$work/identity.json"
cmp "$work/identity.json" bench/results/crj-rectangle-proof/lifetime-identities.json
```
