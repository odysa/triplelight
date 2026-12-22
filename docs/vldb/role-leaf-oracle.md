# Can a different tree beat the projected Clipped baseline?

On the 1,248 ordinary requests, **even choosing a new legal tree
in hindsight for every arrival costs at least 14,221,134 extra
ID comparisons** under the two pointwise deadlines. This is a
statement about the archived comparison inputs. It neither limits
numeric filters nor predicts elapsed time.

```text
leader frequencies -> group by spans and live bits -> interval program
     one tree per group <- weighted minimum             |
     lower bound per ID <- separate minimum on each path
```

## What may change

Use the [first-key model](role-leaf-guard.md) and the same
ordered leader arrivals, active owners, candidate masks and list
resets. At every cut a deterministic decision tree must identify a
newly issued rank and the surviving live suffix immediately. It
compares the incoming ID with individual ordered physical keys.
Every physical equality in the suffix and every gap between or
outside the keys is possible, including outcomes absent from the
trace. Both deadlines hold on **all** these possibilities. Previous
searches may affect which legal tree is selected. They may not rule
out a possible value at a new cut. A randomized choice among such
trees also obeys the bound.

The [input](../../bench/results/role-prefix-panels/mask-calls.json.gz)
is the original masked histogram, with expanded SHA-256
`d848baef867eff9bdb2ca5b05db067c8bb5a966f107085273dbc80367ff50954`.
It contains 779,210,832 ordinary lookups after counting Stream and
Marks separately. Of these, 332,100,076 have at least three live
candidates in the suffix. They fall into 2,118 tuples of physical
unseen width $n$, suffix width $m$ and relative mask $V$.
All have $n\le16$. In a tuple, frequency $w_y$ counts inputs equal
to rank $j$ at $y=2j+1$, or in gap $j$ at $y=2j$. The other
447,110,756 lookups have at most two candidates. The observer does
not retain their exact keys. We keep the short rule for the feasible
schedule and charge only one test on each of its 293,928,086 nonempty
calls for the lower bound. An empty suffix is free. The 960
supplemental requests lie outside these totals.

## Two minima in one interval program

Use the standard [weighted search-tree decomposition](role-selective.md)
with deadlines and early termination. For the interval $[i,j)$ of
possible keys and $d$ tests already spent, let
$Y=\{2i,\ldots,2j\}$. If the interval has no live key, all inputs
in $Y$ give the same miss and same surviving live suffix, at zero
additional cost. Otherwise some equality has a different outcome
from a neighboring gap. Reject this state if any deadline in $Y$
is at most $d$, even if the bucket is unobserved. A test is necessary
for **every** input reaching this state.

Try every physical pivot $p\in[i,j)$, including inactive ranks.
Both children $[i,p)$ and $[p+1,j)$ must be feasible at depth
$d+1$. Equality is settled at once. The additional weighted price
is the sum of the two child prices and $\sum_{y\in Y} w_y$.
Minimize it over feasible pivots. This computes the minimum for
one fixed tree per tuple by induction on the interval length.
With no feasible pivot the state is impossible.

Alongside, compute the cheapest additional depth of **each** $y$
over the same pivots. The vector for a given pivot concatenates the
left child's vector, a single zero for equality and the right child's
vector, adding one to every entry. Take minima coordinatewise.
These depths need not coexist in any one tree. Thus weighting and
summing them gives a lower bound even for a clairvoyant schedule
that chooses a different tree for each occurrence subject to
legality of the entire chosen tree.

Only comparisons, the old cut and rank order are visible. A
pivot already ruled out by a comparison gives no new information.
More generally, a physical pivot below the first possible live
key can be moved up to it. A smaller outcome settles a miss, an
equality settles a hit, and a larger outcome follows the old
larger child. This cannot increase any path length. The symmetric
argument applies above the last live key. Thus keys beyond the
active physical hull cannot improve the floor.


## Margins and scope

The [oracle result](../../bench/results/role-prefix-panels/leaf-oracle.json)
compares with projected Clipped at 705,027,352. Here a fixed tree
means the best one per tuple fitted to these very frequencies.
No cost is charged for tree storage, selection or training.

| ID comparison limits | Best fixed trees with the existing short rule | Individual minima with optimistic short rule |
|---|---:|---:|
| Dynamic and Finger + 2 | 731,460,464 | 719,248,486 |
| Dynamic, earlier low gap capped at 3 | 703,552,252 | 688,822,558 |
| Dynamic, earlier low gap unconstrained | 703,541,758 | 688,718,366 |

With both guards, long lookups alone need at least 425,320,400
comparisons. Adding the nonempty short calls proves the opening
claim. The [simple first-key predicate](role_leaf.py) at 734,649,184
is 3,188,720 comparisons above the fitted one-tree minimum.
The original 29,715,726 low arrivals on forced masks account for
one unavoidable extra comparison apiece against projected Clipped.
Faster interior searches can compensate for only part of that loss.

Without the Finger condition the earlier low gap needs care.
When $n>m$, the previous leader exceeded Dynamic's minimum,
and the next ID increases strictly. An input below the new low
therefore costs Dynamic at least three tests. Several absolute
positions can share that one relative bucket. Capping that bucket
at three gives a sufficient tree. Dropping its deadline gives
a relaxation. With both guards the exact cap there is three
because Finger costs one. The bracketing only affects the two
Dynamic-only rows. Hence the headroom over projected Clipped
with the short rule unchanged is between 1,475,100 and 1,485,594
comparisons, at most 0.211%, for a deterministic choice depending
only on $(n,m,V)$.

The lower bound assumes no arithmetic on ID gaps, vector tests,
cached membership answers, alternate list ordering, skipped leader
callbacks, deferred suffix decisions or advice restricting possible
values. Giving these more powerful operations the same unit cost
would change the problem. In particular the result supplies no
ordering of engines, memory traffic or processor cycles.

The [checker](role_leaf_oracle.py) validates the pinned input against
the first-key forecast. [Tests](test_role_leaf_oracle.py) enumerate
the complete trees up to seven keys under varied deadlines and
frequencies, including unobserved outcomes that bind.

```sh
r=bench/results/role-prefix-panels
python3 -B -m docs.vldb.role_leaf_oracle | cmp - "$r/leaf-oracle.json"
python3 -B -m unittest docs.vldb.test_role_leaf_oracle
```
