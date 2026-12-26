# Two comparison trees for the same delivery

A delivered minimum enters the [ordered registration](role-threshold.md)
only after the caller has decided to probe it. Dynamic and Finger see
the same ranked owner keys. Their upper midpoint can differ by one
rank, enough to turn one comparison into a logarithmic search.

**Finite result.** Through width 128 one can keep every Dynamic
comparison ceiling and pay at most two more than Finger on each
arrival. Two is optimal in the opaque comparison model, even when
both comparators may lose by two. Requiring the same first two
boundary probes changes these numbers. The best additive allowance
against the cheaper of both becomes three. If Dynamic may never
lose, Finger instead needs allowance six. These are per-arrival
comparison prices. They omit setup, rank arithmetic, pivot schedule
reads, decoding and time.

```text
before    unseen hull -> boundary and midpoint search
          live suffix -> boundary and midpoint search
after     two span lengths -> tree index -> arrival comparisons
          seen and live bits ------------> issued key and next cut
```

## State and scope

Number distinct sorted keys starting at zero. A positive arrival
can certify a key. Subsequent queries in that ordered list cannot
go backwards. Dynamic uses the hull from the first unseen key to
the last. Finger intersects the unseen set with a list-local
suffix. It resets only the suffix at a new list. Each policy
compares against its least candidate, then its greatest if needed.
With at least three candidates a strict interior arrival enters
binary search on all physical ranks strictly between the two,
including already known keys. Choose the upper of two middle
keys. An exact match with a known key issues no credit.

Call the two inclusive physical spans $n$ and $m$. They have the
same right endpoint whenever Finger has a candidate. If Finger
has at most two candidates, follow it directly. Its comparisons
cannot exceed Dynamic's. An empty suffix costs zero. A single
candidate costs one. Needing the second comparison implies an
arrival strictly greater than the minimum in both sets, with
at least two candidates in both.

Otherwise $3\le m\le n$. A comparison returns less, equal or
greater. The tested values are opaque ordered keys. The observer
must resolve the current hit before seeing any later arrival.
A scheduled tree may depend on the current rank sets and all
past replies. Numeric addressing, advance knowledge of the
remaining list and direct membership indices are excluded.

* **Free** may choose any first pivot.
* **Fixed** compares Finger's low and high endpoints first
  whenever needed, and chooses the interior tree.
* **Safe** imposes every Dynamic deadline on Free.
* **Anchored** imposes every Dynamic deadline on Fixed.

The worker's **Clipped** policy preserves Finger's boundary probes.
In the original Dynamic interior tree it omits pivots at or below
Finger's lower rank. The arrival already exceeds those keys.
This proves the Dynamic ceiling and reproduces the Finger cut.
It can still be much more expensive than Finger on an interior hit.

## From deadlines to a tree

For each physical key in the live span, let $D_i,F_i$ be its two
comparison counts. Include neither the fixed endpoints nor the
two mandatory charges in the interior version. With allowances
$\beta,r$ impose deadlines

$$d_i=\min(D_i+\beta,F_i+r).$$

The symmetric case has $\beta=r$. The protected case has
$\beta=0$. The problem of fitting ordered key depths is classical
node-oriented alphabetic minimax search. See
[Evans and Kirkpatrick](https://doi.org/10.1016/S0196-6774(03)00094-4)
and [Gagie, chapter 5, especially sections 5.2–5.4](https://www.cs.toronto.edu/dcs/theses/MSc/2002-03/Gagie.msc.pdf#page=60).
With root depth zero, weights $1-d_i$ impose the same deadlines
at minimax value at most zero. The related
[Kirkpatrick and Klawe problem](https://doi.org/10.1137/0214039)
assigns ordered leaf weights. We claim no priority for the
general tree optimization, depth feasibility or dyadic search.

Here is a self-contained implementation criterion. Start at
$x_0=0$. In key order let $x_i$ be the least multiple of
$2^{-d_i}$ strictly greater than $x_{i-1}$. A tree exists exactly
when the last number is **strictly below one**.

Necessity follows by mapping the root to one half and every
successive child to its half-interval midpoint. A successful
search costing $j$ comparisons has coordinate an odd multiple of
$2^{-j}$. The sorted coordinates witness feasibility. Greedy
placement leaves each coordinate at most the corresponding witness.
Conversely, divide the unit interval in half and use the largest
assigned key at or left of the midpoint as pivot. If none lies
there, take the smallest key on the right. Recurse on the remaining
keys in their respective half intervals. A key lying at the
midpoint must be taken. Thus every key is selected no later than
its grid depth. No empty comparison level needs to be materialized.

On adding the same integer to all deadlines each greedy coordinate
scales by its inverse power of two. Thus if $x$ is the last
coordinate at zero symmetric allowance, the least nonnegative
allowance is $\max(0,1+\lfloor\log_2 x\rfloor)$. For asymmetric
deadlines use monotonicity in $r$ to bisect while holding $\beta$
fixed. The [constructor](role_regret.py) uses integer shifts.

**Why misses obey the same bound.** In an ordered search tree
two adjacent keys are ancestor and descendant. An unsuccessful
search in their gap costs the greater of their two comparison
counts. Thus bounding both keys separately also covers that gap
in both input trees. The same reasoning covers the two exterior
gaps of an interior search. At the rightmost exterior Finger and
Dynamic both cost two. On the left an unexpired low endpoint
costs one in both. When the two lower ranks differ the Dynamic
low endpoint has already been passed on this list. Earlier ranks
inside the gap can include seen keys. For a symmetric bound
Finger's one-comparison exterior is sufficient. For Safe through
128, a left exterior costs at most three by the deadline on the
first key. Dynamic must spend at least three there, since it has
at least three candidates and the arrival is strictly inside its
two extremes. Fixed and Anchored require only one.

Return the first physical rank strictly above the arrival inside
the open interval. For an exact match issue its rank only if the
live bit is set. Below the least candidate retain its rank. At
the upper endpoint or beyond use the end of the entire roster.
These rules preserve Finger's next cut even when the pivoted
key has already been seen. A reader may choose a different policy
on each new arrival while maintaining that same cut.

## Sharp symmetric bound for all maximum widths

**Theorem.** Let $W\ge5$ be the largest permitted total span and
$k=\lfloor\log_2(W-1)\rfloor$. The worst, over states through this
width, of the smallest pointwise additive allowance against
$\min(D,F)$ is

$$
 R_{\rm fixed}=\lfloor\log_2(k-1)\rfloor+1,\qquad
 R_{\rm free}=\lfloor\log_2((k+2)/4)\rfloor+1.
$$

Through width four both are zero.

**Upper bound.** Set $h=\lceil\log_2(n-1)\rceil$. Each midpoint
interior tree has at most $h$ levels. Its complete height-$h$
extension has $2^h-1$ keys. Assign weight $2^{-j}$ to comparison
level $j$, starting at one. Each complete level contributes
one half. If $u=m-2$ interior ranks survive, each tree restricted
to these ranks contributes at most
$h/2-(2^h-1-u)2^{-h}$. This counts missing nodes and ranks
outside the common interior. In summing the larger of the two
weights, subtract at least $u2^{-h}$ for the shared part. For
$m<n$ the result is at most

$$h-2+(u+2)2^{-h}\le h-2+(n-1)2^{-h}\le h-1.$$

For identical spans use their common tree. The greedy last
coordinate is at most the sum of the weights because no step
exceeds its grid size. Adding both endpoints as movable keys
raises the bound to $3/4+(h-1)/4$ by their two deadlines and
the two-comparison shift of all interior costs.

When $h\le k$ this yields the stated allowances. Otherwise
$h=k+1$ and $n-1<2^h$, making both bounds strict. The respective
coordinates are strictly below $k$ and $(k+3)/4$. These cannot
cross a new integral power of two beyond $k-1$ and $(k+2)/4$
respectively.

**Matching lower bound.** Choose $n=2^k+1$ distinct ranked
owners and pass just the first without hitting any. For instance,
space all keys four IDs apart. On a raw one-way positive search
let the opening adjacency list have two increasing entries.
First deliver the ID one above the least key. The demand for
the least key is still unresolved. Every remaining key and every
adjacent gap is possible at the second delivery. An unrelated
predicate can keep all terms active. There are no membership
hints. A distinct successful hit must identify each key
by comparison because either neighboring gap could be a miss.

Number the original interior keys $1,\ldots,2^k-1$. The suffix's
lower boundary is key 1. On $j=2,\ldots,2^k-1$ the interior
comparison costs in the two trees are $k-\nu_2(j)$ and
$k-\nu_2(j-1)$, where $\nu_2$ counts trailing zero bits.
The second tree is the complete tree with its last key removed
and its ranks shifted by one. For each pair $2t,2t+1$ both
greedy steps have size $2^{1+\nu_2(t)-k}$.

Each such pair starts at a multiple of its step size.
Indeed if $a=\nu_2(t)$, partition earlier indices $1,\ldots,t-1$
into complete blocks of length $2^{a+1}$ and a last prefix of
length $2^a-1$. In units $2^{-k}$, each complete block contributes
a multiple of $2^{a+1}$ by grouping indices by valuation. The
last prefix contributes $a2^{a+1}$. Thus greedy takes the full
step each time. Summing gives one unit of total distance per
valuation $0,\ldots,k-2$, or $k-1$. With movable boundaries the
initial half is aligned with every scaled step and the final
quarter advances from a multiple of one quarter. This gives
$(k+2)/4$ exactly. The strict endpoint condition proves both
lower bounds.

## Finite cross-check

On all 8,001 span pairs $3\le m\le n\le128$ the
[interval oracle](role_regret_study.rs) independently minimizes
the maximum deadline violation. It computes the two searches by
direct comparisons on odd keys and even gaps. For any interval
of keys, try every pivot. Its available slack is the minimum
of its deadline and both children's best slack, minus one.
A keyless interval uses the corresponding gap's deadline.
Nonnegative slack at the root is necessary and sufficient.
This includes both exterior gaps and unsuccessful interior searches.

| Policy | 0 | 1 | 2 | 3 | 4 | 5 | 6 |
|---|---:|---:|---:|---:|---:|---:|---:|
| Free | 1,786 | 6,202 | 13 | 0 | 0 | 0 | 0 |
| Fixed | 1,786 | 2,075 | 3,855 | 285 | 0 | 0 | 0 |
| Safe | 1,786 | 3,622 | 2,593 | 0 | 0 | 0 | 0 |
| Anchored | 1,786 | 677 | 983 | 1,016 | 916 | 1,599 | 1,024 |
| Clipped | 762 | 171 | 755 | 1,269 | 1,909 | 2,111 | 1,024 |

Each column gives a comparison allowance. The last three rows
require no loss to Dynamic. Clipped reports the cost of the
specified pruning policy. Every other row gives optimal values
under the named restriction. The first Free two is at $(65,64)$,
the first Fixed three at $(33,32)$ and the first Anchored six at
$(67,65)$. A smaller additive ceiling can cost many extra probes
on a common boundary. The table is a census of search shapes and
contains no assumption about their workload frequencies.

## The complete shift with asymmetric prices

The cap of two with no Dynamic loss uses the width limit. In
the same one-rank shift family $n=2^k+1$, $m=2^k$, $k\ge2$,
let $0\le\beta\le r$ be integer allowances on Dynamic and
Finger respectively. Put $t=1+r-\beta$. Exact feasibility is

$$
\begin{array}{ll}
\text{boundary first} &
  \lfloor(k-1)/t\rfloor<2^\beta,\\
\text{arbitrary pivots} &
  \lfloor(k+1)/t\rfloor\le 2^{\beta+2}-2 .
\end{array}
$$

In particular if $\beta=0$ the least $r$ on this family is $k-1$
with fixed boundaries and $\lceil(k-1)/3\rceil$ otherwise.
Thus even with free pivots, full protection for Dynamic can
require an additive price logarithmic in the width. Dynamic
alone trivially attains this order. The family has every
remaining key live, so a miss before the low key lies between
the first two Dynamic keys and obeys the same deadline as its
right neighbor.

**Derivation.** Measure the common interior in integer units
of $2^{-k-\beta}$ after the two mandatory probes, or in units of
$2^{-k-\beta-2}$ if choosing all pivots together. Write
$s=t-1$ and $d_a=2^{\max(0,a-s)}$. For even $j$ the greedy
step moves to the next multiple of $2^{\nu_2(j)}$. For odd
$j>1$ it moves to the next multiple of $d_{\nu_2(j-1)}$.
These are precisely the coarser grids from the two deadlines.

Let $T_a(d)$ be the coordinate at index $2^a-1$ from starting
value $x_1=d$ under those rules. Define
$F_a(d)=\lfloor T_a(d)/2^a\rfloor$ and $J_a=F_a(d_a)$.
Initially $F_1(d)=\lfloor d/2\rfloor$. The midpoint at $2^{a-1}$
rounds strictly up to a multiple of $2^{a-1}$. Every later
step divides that scale, and the same rule repeats in the right
half starting at relative coordinate $d_{a-1}$. Consequently

$$
 T_a(d)=2^{a-1}\bigl(F_{a-1}(d)+1\bigr)
          +T_{a-1}(d_{a-1}),\qquad
 F_a(d)=\left\lceil\frac{F_{a-1}(d)+J_{a-1}}{2}\right\rceil .
$$

Collapsing the nested ceilings gives

$$F_a(d)=\left\lceil\frac{\lfloor d/2\rfloor+
  \sum_{j=1}^{a-1}2^{j-1}J_j}{2^{a-1}}\right\rceil.$$

Inductively $J_a=\lfloor a/t\rfloor$. Indeed for
$p=\lfloor(a-1)/t\rfloor$ the preceding sum becomes
$p2^{a-1}-S$ with $S=\sum_{j=1}^p 2^{jt-1}$.
If $p>0$, $2^{pt-1}\le S<2^{pt}$, and $S=0$ otherwise.
The added term $\lfloor d_a/2\rfloor=\lfloor 2^{a-t}\rfloor$
exceeds $S$ exactly when $a=(p+1)t$. The resulting ceiling
adds one in precisely that case.

For fixed boundaries start at zero. The same formula gives
$F_k(0)=\lfloor(k-1)/t\rfloor$. The interior must end strictly
below $2^{k+\beta}$. With free pivots the low key gives
$x_1=d_{k+1}$. In the formula for $F_k$, the added term is now
$\lfloor 2^{k+1-t}\rfloor$. For $t\ge2$ the ceiling increments
$p$ when $k+1\ge(p+1)t$. For $t=1$ it increments $p$ by two.
Thus $F_k(d_{k+1})=\lfloor(k+1)/t\rfloor$. Finally the high key
advances to the next multiple of $2^k$, which must be strictly
below $2^{k+\beta+2}$. This proves both conditions.

## Reconstructing Safe

A movable first pivot can use separate schedules for each
$(n,m)$ without a per-cursor table. Deduplicate identical
comparison subtrees across all shapes in increasing $n$ then $m$
and left-before-right postorder. The [generator](role_safe_table.py)
rebuilds one immutable 88,977-byte object. In contrast, the raw
preorders use 357,378 bytes before addressing. Both exclude the
roster and input storage.

* Use ordinary Finger when at most two keys remain live.
* Otherwise set $h$ to the highest live rank and $l$ to the
  lowest. Let $u$ be the first unseen rank even if below the
  suffix. Use $n=h-u+1$ and $m=h-l+1$. Fetch a little-endian
  unsigned 16-bit root at byte $2((n-3)(n-2)/2+m-3)$.
* Set the search base to $l$. For each nonzero node $v$ fetch
  five bytes at $16{,}002+5v$. The first byte holds the pivot
  offset relative to the current base. The next two little-endian
  unsigned 16-bit integers are the left and right child.
  On a smaller arrival follow the left child, preserving the
  base. On a larger arrival follow the right child and move the
  base just past this pivot.
* Equality terminates and issues the pivot only if live.
  Use its successor as the next cut. On reaching a zero child
  use the current base. In either case replace a cut above $h$
  with the full roster length.

Each scheduled call therefore adds one root fetch and a node
fetch per key comparison. A shorter comparison path need not
justify these accesses. The 14,594 distinct nonempty nodes and
one zero sentinel fit the encoding. Regenerate the byte stream
or independently check its shape, deadlines and hash with

```sh
python3 -B -m docs.vldb.role_safe_table >safe.bin
python3 -B -m docs.vldb.role_safe_table --check safe.bin
python3 -B -m unittest docs.vldb.test_role_regret
python3 -B -m docs.vldb.role_regret_study | cmp - bench/results/role-prefix-panels/regret.json
```

The Safe SHA-256 is
`5a7cf50cb361290d63cc6212bb320a7457e679a79cba5adf7a9ba12736b05f27`.
The [shape ledger](../../bench/results/role-prefix-panels/regret.json)
includes the other encodings and the hash of all 32,004 independent
interval optima. The model tests include gaps, previously known
owners, all unseen subsets through width nine and both complete
shift formulas through $k=13$.
