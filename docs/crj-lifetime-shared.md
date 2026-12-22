# Shared allocations on ordered endpoints

A payload allocated on the first of several visits and released
when its last designated clock retires can be priced exactly using
**two pairs of indices**. At most two suffix updates per allocation
suffice for the [one-frontier sweep](crj-lifetime-monge.md).
This includes frozen alias sets across both axes.

The release rule matters. Assuming private copies can give an
unbounded underestimate even for objects with two owners. Releasing
an object immediately at its last actual use can defeat the whole
strip reduction by an unbounded factor.

```mermaid
flowchart LR
    subgraph Before
        G[Independent growth records] --> H[One fixed refund per clock]
    end
    subgraph After
        A[Object triggers and owners] --> B[First row and first column]
        A --> C[Last owning row and column]
        B --> D[Charge on either first release]
        C --> E[Refund after both last releases]
        D --> F[One sweep with separate pre-refund prices]
        E --> F
    end
```

## Scope

When charges are hidden, the
[online schedules](crj-lifetime-visible.md) give sharp factors of
three with receipts alone and two with immediate purchase quotes.
A single ownership bit suffices for a broad class of paired tickets.

Every cell of an `m×n` product is mandatory. Both axes see their
partners in increasing order. There is a fixed set of objects.
An object has positive integer size `w`, permanent residue
`0≤t≤w`, a nonempty set of trigger cells and one or more designated
owner clocks from either or both axes. The first trigger buys `w`.
The last owner's retirement refunds `d=w−t`. A clock retires upon
visiting its last partner. All purchases of a cell are billed
together **before** any retirements there, including the final
two-clock tie. There are no other transient charges.

This models a request-local shared page held until a known set of
consumers completes, even across gaps in actual use. Size, triggers,
ownership and residue must be schedule invariant. For example each
additional size tier of a grow-only allocation can be its own object
with the same owners and all visits requesting at least that tier as
triggers. An adaptive cache that can evict or change these visits
requires a separate model.

Let `a,b` be respectively the minimum trigger row and column,
possibly from **different** triggers. Let `r,c` be the maximum
owning row and column with `−1` on an absent axis. Require every
trigger `(u,v)` to satisfy

```text
u ≤ r   or   v ≤ c.
```

This is exactly the condition for the last owner to finish no earlier
than the final trigger in **every** legal schedule. At retirement
all leading rows through `r` and all leading columns through `c` have
finished. Conversely, if some trigger violates the test, finish
these rows then these columns before touching the violating cell.
Thus even a trigger at a nonowner pair can be valid.

## Release prices

Write `(i,j)` for counts of leading rows and columns released.
Indices are zero based. The cells covered by those clocks are
exactly the union of their strips. For one object define

```text
buy(i,j)  = w [i>a or j>b]
paid(i,j) = d [i>r and j>c].
```

The first indicator tests whether any trigger has been covered.
The second tests whether every owner has retired. Sum each over
objects for `B` and `D`. The settled value and move prices are

```text
L(i,j)   = B(i,j)   − D(i,j)
V(i,j)   = B(i+1,j) − D(i,j)       complete next row
H(i,j+1) = B(i,j+1) − D(i,j)       complete next column.
```

In particular the refund on a row completion now depends on
the number of columns already completed.

**Why actual schedules and words have the same optimum.**
Read any legal schedule in retirement order, splitting the
terminal tie arbitrarily. Rows retire in increasing order and
so do columns. At the step that completes a clock, all triggers
in the new strip union have been visited. The price charged on
the word is therefore at most the actual pre-refund price.
The actual schedule may already have bought additional objects.
On the second half of a split tie the word may also have credited
an extra refund, which only decreases its trial price.

Conversely, expand a word by visiting the remaining partners of
each requested clock in order. Before each strip the cells
visited are exactly its old union. During the strip no purchase
falls outside the enlarged union. All old refunds are available
and additional forced retirements only decrease the charge.
So expansion costs no more than the word. Empty strips require
no visits. This proves both inequalities, even if an object is
bought and fully refunded on a single cell.

## Sparse sweep with conditional refunds

Each OR term of `B` and each negated AND term of `−D` is Monge.
Its difference between adjacent column prefixes is nonincreasing
as the row count rises. This remains true for `V`, which shifts
the row count by one only in `B`. Consequently the previous
[clamping proof](crj-lifetime-monge.md#why-the-previous-path-can-be-shortened)
applies directly. From rightmost reachable column `f` choose
the greatest `j≤f` passing the next row trial `V(i,j)` and advance
right until the first failing `H` trial. Reject an absent row
crossing. Take suffix minima of the recorded crossing positions
to attain the latest feasible positions simultaneously.

The [implementation](../bench/vldb/crj/rectangle_proof/lifetime_shared.py)
uses one range tree of `2n+1` leaves with minima, maxima and lazy
additions. In a settled row the even position `2j` represents
`L(i,j)`. The odd position `2j−1` immediately before it represents
`H(i,j)` for `j>0`, including amounts to be refunded there.
Initialize at `i=0` by a prefix sum, adding `w` at `2b+1` for
each object and subtracting `d` at `2c+2` if it has only column
owners. Begin with the longest affordable horizontal prefix.
For the next row `i` perform these steps.

1. For each `a=i` add `w` globally and subtract `w` from the suffix
   starting at `2b+1`. Only columns that have yet to buy this object
   see its new charge. Even leaves now give `V(i,j)`.
2. Choose the last affordable leaf through `2f`. It must be even
   whenever there is one. Each odd price is at least its following
   even price, and the current additions agree on those two leaves.
3. For each `r=i` subtract `d` from the suffix starting at `2c+2`.
   The all-row case uses index zero. Otherwise this reaches the
   first applicable settled leaf and preserves the preceding
   pre-refund leaf. The tree now represents the next settled row.
4. From the chosen leaf advance until the first over-budget leaf
   or the end. A blocker must be odd because the following even
   leaf costs no more. This gives the next frontier `f`.

With `q` objects described by `p` total trigger and owner
incidences, construction takes `O(m+n+p)` time and stores
`O(m+n+q)` words. Each threshold decision takes
`O(n+(m+q) log(2+n))` time and `O(n)` working words.
An executable word adds `m+n` symbols. Integer binary search
from total residue to total size adds a factor
`O(log(2+Σd))`. This counts the explicit incidences and the full
range-tree sweep. Delivering every cell in the resulting order
still takes `mn` visits.

## A restricted storage comparison

For unit tickets at publicly known matching positions, the
[hidden sharing game](crj-lifetime-pairing.md) gives an exact
ratio even when the schedule learns whether each object can
be shared only after committing to that visit.

Suppose a charged pair owns two equally priced copies of size `w`.
Both start at that pair and each drops when its own endpoint
retires. Consider replacing the copies by one object released when
**both** endpoints have finished. Allow any fixed set of such pairs
to share and keep all other charges unchanged. These objects have
no permanent residue.

At a settled release state, either representation charges `w`
exactly when one endpoint has completed. Thus every trial on a
fixed word saves just the total shared weight newly activated by
that move. Let `Δ` be the largest total such weight incident to
one clock over both axes. Then

```text
OPT_split − Δ ≤ OPT_shared ≤ OPT_split ≤ 2 OPT_shared.
```

The additive bound follows by taking optima of the word prices.
For the factor bound the shared trial itself already pays the
entire newly activated weight. A single charged cell attains both
bounds. With a perfect matching of unit omissions and no other
charges the gap is exactly one for every permutation. On any
word the shared trial gives the larger of the old and new counts
of open labels, whereas the [split peak](crj-lifetime-matching.md)
adds one to the maximum open count.

The following conditional examples use the same fixed fees,
permutations and nominal allocations as the
[archived controls](crj-lifetime-release.md#four-archived-allocation-profiles).
Only the 5,440-byte omission tickets are paired. Whether those
tickets actually permit reuse would require a separate physical
implementation and evaluation.

| Profile | Separate copies | Shared object | Difference |
| --- | ---: | ---: | ---: |
| Scalar 4×4 | 103,734 | 98,294 | 5,440 |
| Scalar 8×8 | 120,526 | 117,278 | 3,248 |
| Scalar 32×32 | 336,126 | 332,878 | 3,248 |
| Proof 32×32 | 635,382 | 632,134 | 3,248 |

## Three limits

**Overestimating copies can force a bad order.** For `n≥2` use
an `n×n` product. Each row buys a private size-`n` block at its
first partner. All columns jointly own a single size-`n+1` block
triggered at the first partner of any column. All residue is zero.
A row sweep attains the mandatory first-cell price `2n+1`.
Treating each column as buying its own block at its own first
partner prices the first completion
of a row at `n(n+1)+n` if no column has finished. A column sweep
costs only `n²+n+1` under that accounting. Every optimum for the
private model therefore finishes a column first. By that moment
all row blocks and the single column block really are live, so
the erroneous choice costs at least `n²+n+1` in the shared model.

**Waiting for an owner can reverse the error.** In a `2n×1`
product pair rows `i,n+i` for `0≤i<n`. Each pair uses one unit
object with both as owners and both of their cells as triggers.
The unique schedule attains peak `n` midway. Replacing each
object by two private copies predicts peak one. This gap persists
with just two owners per object because a reference can remain
live through an interval with no private copies.

**Last use can break strip optimality.** Instead release every
unit object after its last incident cell. In an `n×n` product all
cells with `i+j=d` share one object for each `d`. Increasing
anti-diagonal order respects both partner orders and costs one.
The first strip of any release word visits a whole row or column.
Its objects for `d=1,…,n−1` still have later cells and hence
overlap. This costs at least `n−1`. No constant approximation
by strips applies to this alternative release rule.

## Verification

Reproduce the [receipt](../bench/results/crj-rectangle-proof/lifetime-shared.json)
with

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_shared_cases
```

The [independent replay](../bench/vldb/crj/rectangle_proof/lifetime_shared_checks.py)
uses actual cell positions for first purchase and final owner
retirement. It checks every two-object trigger and owner shape
through 2×2 with charges `(size,keep)=(1,0),(2,1)` plus empty
inputs. It rejects 58 unsafe shapes. Random weighted cases through
4×4 and single axes through length 7 bring the total to 38,552
profiles, 347,106 legal schedules and 161,452 budgets. Every
successful witness reaches the latest feasible release positions
simultaneously after physical expansion.

The [additional cases](../bench/vldb/crj/rectangle_proof/lifetime_shared_cases.py)
include all 873 permutations through side six, the nominal examples,
and the failure families through `n=128`. Identity and reversed
matchings on 32,768² cells have shared optima one and 32,768.
Together the four decisions at those prices and one unit below use
4,030,436 range-search node probes and 4,522,043 node updates
after initialization. The input and witnesses stay sparse. These
are algorithmic counts only.
