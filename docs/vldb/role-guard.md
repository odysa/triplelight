# When early class hits cost extra paired rounds

On an immutable snapshot, [role masks](role-masks.md) can keep
every literal meeting while delivering direct proofs too soon.
The [example with three demands](role-prefixes.md#what-can-improve-and-what-can-get-worse)
can nearly double the work of the paired schedule. There are two
ways to control this effect.

* **Guard a direct proof** until an actual queried ID could have
  arrived. One comparison on the currently open list suffices.
  The weighted product keeps one test per class pair for positive
  paths, in the original first-occurrence order.
* **Spend a bounded amount on early proof.** For each search class,
  count the union of retained positions between the class hit and
  the actual hits. The sum bounds the extra paired rounds at every
  demand prefix. The coefficient one is tight even on a two-layer
  directed graph for the queried predicate.

The second claim gives a checkable condition for using ordinary
class hits unchanged. The first does not require that condition.

```mermaid
flowchart LR
  subgraph before["Class hit"]
    A[Reached class C] --> B[Accept every future endpoint in C]
  end
  subgraph after["Guarded hit for a selected endpoint x"]
    A --> C[Record first list containing C]
    C --> D{That list finished?}
    D -- Yes --> E[Accept]
    D -- No --> F{Last returned ID at least x?}
    F -- Yes --> E
    F -- No --> G[Continue both cursors]
  end
```

## Model

A raw source has a forward FIFO traversal and a raw target a
reverse one. Even with the same ID these are different cursors.
Every neighbor and each list end costs one event. For an unknown
pair, advance **both** cursors once and test again. Count one
round for those two events even if the first event would suffice.
Retain evidence, and process a fixed sequence of already-bound
pairs. Handle genuine free answers first on original IDs. Use
direct hits, exhaustion or an optional unrestricted intersection
of **positive** arrivals by literal equality.

Use the sorted masks and expansion policies of
[the literal intersection lemma](role-masks.md#exact-equivalence-at-every-cut).
The same argument includes retaining all list entries while merging
duplicate expansions. Always expand the seed, including its list
end on an empty search. Every first occurrence of an opposite
role survives in each list. Every retained list ends explicitly.
The two orientations use one total term order. Neither early
half-round stopping, changing the schedule, nor an inferred
intersection via two different term IDs is covered.

For a raw cursor $i$, let $\pi_i(x)$ count the events retained
through raw position $x$. The image increases by zero or one,
from zero to the complete filtered length. Its filtered tape
depends only on the oriented class $c(i)$, so several raw starts
can share it. For any filtered depth $a$ write

$$
  \lambda_i(a)=\min\{x:\pi_i(x)=a\},\qquad
  \sigma_i(a)=\max\{x:\pi_i(x)=a\}.
$$

At the terminal depth take $\lambda_i=\sigma_i$ so both lift to
raw exhaustion. This handles deletion of trailing empty lists.
Both lifts are strictly increasing. The first retained event is
the first raw event, including for an empty seed, so both lifts
of zero are zero.

## Direct proof at each cut

For an endpoint $z$ reachable on tape $i$, let $r_i(z)$ be its
first raw arrival and $A_i(z)$ the first filtered arrival of
its opposite class. All members of an opposite class occur in
every list containing one of them. The first such list in the raw
search cannot be a deleted duplicate, since its earlier copy would
already have reached that class. It cannot be a deleted dead list.
Consequently its class hit is kept and

$$
 A_i(z)\ \le\ \pi_i(r_i(z)).
$$

**Exact criterion for the latest lift.** Using the immediate class
test, the filtered result at every pair of cuts equals the raw
result at their $\sigma$ lifts if and only if, for each nonfree
reachable demand and both orientations,

$$
 A_i(z)=\pi_i(r_i(z)).
 \tag{1}
$$

Indeed the raw direct proof at $\sigma_i(a)$ holds exactly when
$a\ge\pi_i(r_i(z))$. Meetings agree by the literal intersection
lemma, and exhaustion by the terminal convention. On an unreachable
pair neither direct nor meeting evidence can arise. Necessity
follows by setting the other depth to zero. Only the tested direct
hit can then prove a reachable demand early. A failed equality
refutes this particular lift, without excluding a different lift
or implying a scheduling regression.

Condition (1) is local to the **first** list reaching the class.
Between its first class member, excluded, and $z$, included, no
event may be retained. This permits an endpoint that is not a
class leader. It also explains why two joint twins can fail when
an unrelated ID retained between them separates the cuts.

**Guard for the earliest lift.** Keep the first list of each
registered opposite class and the last returned term $y$ of the
one open list. A direct test for $z$ succeeds exactly when its
class was registered and either that first list is finished or
$y\ge z$ within it. The end of the filtered list maps to a raw
prefix containing every member. On a partial first list the original IDs up to the
last retained term are precisely the raw prefix of that list at
$\lambda_i(a)$. Between lists only old registrations
can exist. Thus the guarded direct test equals raw direct evidence
at $\lambda_i(a)$. Combining the same meeting and exhaustion
arguments gives equality of the whole decision at every cut.
This proof covers positive returns through a seed's own class.

If $r_i(z)$ survives, its guarded threshold is $\pi_i(r_i(z))$.
Otherwise the next retained event, at worst the list end, gives
threshold $\pi_i(r_i(z))+1$. The guard looks at no future entry.
With the next retained ID available in advance, an alternative
uses the latest lift. On a partial first list accept when the next
retained event is the end or its ID strictly exceeds $z$. Count
any extra lookahead in the physical comparison.

## A bound that counts only the positions at risk

This refines the paired comparison for strict lifts in
`bench/vldb/unified/radical/study/fixtures/prefix_debt/README.md`.
The additional terms here exploit the event subsequence. They
apply even where an early class hit violates (1).

Initially track every raw cursor. For each oriented class $c$ let
$x_i$ be raw depths, $a_c$ actual filtered depth and

$$
 P_c=\max_{i:c(i)=c}\pi_i(x_i),\qquad
 D=\sum_c(P_c-a_c)^+.
$$

A maximum over no cursors is zero. At a request let $d$ and $k$
be raw and filtered rounds. Put $h=\max(\Delta P_F,\Delta P_R)$
on the two participating classes, so $h\le d$. Use $U_c$ for
the union of the following integer intervals over the **requests
so far**, once per direction on reachable nonfree requests.

$$
  (A_i(z),\ \pi_i(r_i(z))]\qquad (c(i)=c).
$$

With the ordinary immediate class test, at every whole request
boundary,

$$
 \sum k+D
 \ \le\ \sum h+\sum_c\left|U_c\cap[1,P_c]\right|
 \ \le\ \sum d+\sum_c|U_c|.
 \tag{2}
$$

With the earliest guard the simpler inequality is $\sum k\le
\sum d$. Its proof below uses the raw positions directly. The
two algorithms may have different exposure histories. Multiply
round counts by two to compare paid events.

*Proof of (2).* Primes denote the state after one request.
If $k>h$, at the prefinal filtered check the pair was unknown.
The raw final proof projects to a decision at the two $P'$ values.
Hence on at least one side $P'\ge a+k$. Its initial debt is at
least $k-h$, and its debt falls by at least $k-h$. No debt grows.

If $k\le h$, either debt can grow by at most $h-k$. If both grow,
$d>0$ and
on both sides the active raw cursor achieved a new maximum
$P'>a+k$. The raw pair just before its final round therefore
projects to depths at least $a+k$ on both sides. A filtered
literal meeting there would already prove a raw meeting. Neither
filtered cursor can have ended, since $P'$ is still higher.
The decisive filtered proof must be a direct class hit on at
least one side.

Choose that side. Its raw direct arrival cannot precede the
raw final step, so $P'\le\pi_i(r_i(z))$, while $a+k\ge A_i(z)$.
The debt increase is at most the number of fresh integer positions
in $(\max(P,a+k),P']$. Every one belongs to $U_c$. Since $P_c$
never decreases, no other request can charge the same position
in that class. The other side pays at most $h-k$. Summing proves
(2), also when $k=0$ or the same class occurs at many raw roots. ∎

### Equality with a positive excess

Let $k\ge2$ and put the disjoint groups in the following ID order.

$$
 W,\ x,\ C,\ t,\ y,\ B,\ Z,\ s,\ d,\qquad
 |W|=k,\ |C|=k-2,\ |B|=k-1,\ |Z|=k .
$$

For the tested predicate the only edges are

| Sources | Successors |
|---|---|
| $s$ | $x,C,t,y$ |
| $d$ | $W,x,t$ |
| Every member of $B$ | $x,t$ |
| Every member of $Z$ | $y$ |

Put a loop under another predicate on each ID except $x,t$ and
the first ID $w_0$ of $W$, and put $x\to s$ under a third.
If suppressing globally dead continuations, also put
$w_0\to s$ and $t\to s$ under a fourth predicate.
The only nontrivial equalities are $O(x)=O(t)$ and $S(t)=S(w_0)$.
Use Marks with every continuation charged. On the list of $s$,
$t$ survives as the first occurrence of its continuation class.
On the list of $d$, $w_0$ already supplies it, so $t$ is deleted.

| Request in order | Raw direct depths | Immediate class depths | Raw rounds | Class rounds |
|---|---|---|---:|---:|
| $(s,t)$ | $(k,k)$ | $(1,k)$ | $k$ | 1 |
| $(s,y)$ | $(k+1,k+1)$ | $(k+1,k+1)$ | 1 | $k$ |
| $(d,t)$ | $(k+2,k+1)$ | $(k+1,k+1)$ | 1 | $k$ |

There are no positive interior meetings. The union contains just
the $k-1$ retained positions after $x$ through $t$ on the list
of $s$. On $d$ the raw hit on $t$ still maps to $k+1$.
Thus $D=0$ at completion. The sum of maximum per-step advances
is $k+2$, equal to the raw rounds. The class schedule uses
$2k+1$ rounds. The additive excess is exactly $k-1$.
The earliest guard uses $k,1,1$ rounds.

For a weighted rectangular input identify $y=d$ by moving $y$ to
the final ID, give $s,d$ weights $2,3$ and $t,d$ weights $5,7$.
Use star on this two-by-two product. The three positive requests
encounter the same first lists in the relevant order. The last
cell is a free identity. Its mass 21 adds to the positive mass
39. This is the [registered lag test](role-guard-forecast.md).

## Guarded products in the original order

Use one selected occurrence per distinct selected ID. A selected
ID still owns just one raw clock per direction. For each class
retain a nonempty subset of its positive-weight terms. The new
sequence keeps the row-major subsequence of **selected sources
times selected targets**, omitting free pairs. A repeated original
ID may be collapsed to its first positive occurrence, as each
repeated pair is already decided. The grouping and all relative
orders refer to the same original product in both executions.

**Lemma.** For every prefix of the original requests, the guarded
filtered sequence executed so far costs at most the raw sequence
through that prefix. Releasing state with no remaining use has
the same bound.

*Proof.* Use the strict-lift comparison with lag

$$
 L_c=\max_{\text{selected }i:c(i)=c}
         (x_i-\lambda_i(a_c))^+ .
$$

For a selected request, both lifted coordinates increase by at
least $k$, and the guarded decision at every depth agrees with
raw at the lifts. If $k=d$ neither maximum increases. If $k<d$,
the lifted final cut reaches at least the raw final position on
one active side. Otherwise the raw prefinal pair would already be
decisive. That side's active lag is zero and all its other lags
cannot grow. The other maximum grows by at most $d-k$. If $k>d$,
at the prefinal filtered cut one lifted depth must be below the raw
final depth. That active lag began at least $k-d$ and falls by at
least that much. Every inactive alias in that class loses at least
$k$ lag down to zero, so the maximum also falls by at least $k-d$.
The opposite maximum cannot grow.

An omitted request touches at most one selected raw cursor, unless
it is a duplicate or free and costs zero. Its contribution to lag
growth is at most $d$, with $k=0$. This is why arbitrary omission
of selected pairs would invalidate the argument. In every case
$k+\Delta\sum L_c\le d$. Initial lag is zero. A physically
retired state can remain frozen in the mathematical comparison
if it would never have advanced again. ∎

For a single direction take the maximum required raw depth among
the selected requests on each raw cursor. The guard never asks
for more filtered steps than this, since every retained raw event
costs one and a deleted arrival can use at most the next retained
event. More precisely, the least $a$ with $\lambda_i(a)\ge r$
is at most $r$, since $\lambda_i(a)\ge a$. The depth of a
shared filtered cursor is the maximum over its selected requests.
This is bounded by the sum over its separate raw cursors.

### Selecting representatives and paying once

Combine duplicate positive weights on each ID, retaining first
occurrence. Ignore zero weights. Use the first remaining ID of each
source and target class in the original factor order. For `+`
the selected subsequence contains exactly one pair per class
cell. Its result applies to the whole cell by [role equivalence](role-classes.md).
Every other pair omitted by this selection has an unselected
endpoint or is a duplicate.

For `*` pay the original active diagonal once. In each cell
$(S,O)$ subtract from its factor product the entire original
identity mass, even for inactive diagonal terms. With aggregated
weights $u,v$, the mass due is

$$
 \left(\sum_{s\in S}u_s\right)\left(\sum_{t\in O}v_t\right)
 -\sum_{x\in S\cap O}u_xv_x .
$$

If the two chosen IDs coincide and the mass due is positive,
**add** a second distinct positive ID on one side of that cell.
Prefer another target, otherwise another source. At least one
exists because the remaining mass is positive. Each class has at
most one collision of its initial representative. Thus there are
at most two selected IDs in any class. Every positive-due cell now
contains a selected nonidentity pair.

Retain the original encounter order among all selected IDs,
including additions. Visit **every** selected nonidentity pair
in that order, at most four per cell. Pay the entire cell only
on its first selected nonidentity request, if true. Test later
selected pairs even if the scalar was already credited. The first
pair can be recognized by inspecting the at most four combinations
of the two small lists. No product-sized paid bitmap is needed.
An implementation supporting a single representative can instead
use the ordinary raw product when it detects a positive-due
collision. Detection must precede any search for that comparison.

## Implementation contract

1. Store each selected endpoint's actual ID and ordered factor
   position separately from its class leader and mass. Each cursor
   tracks the current list generation, whether it is open and the
   last retained neighbor on it. A unique nonempty expansion key
   can identify the generation when each such list opens once.
2. On first receipt of a pending opposite class, record its first
   generation and never overwrite it. This also applies to a first
   **positive** return to a seed. The initial queue item supplies
   no direct evidence. A list end closes the generation before
   the next decision. Use the guarded test above for direct proof.
   Explicit maps can store one generation per registered key.
   Account for that field and the new per-cursor and factor fields
   in byte and record reports. Existing membership-only
   representations need an equivalent indication of whether the
   hit originated in the open list.

   A sparse alternative keeps a set only for the current row.
   On the **first** registration of $C$, insert $C$ into this set
   if the hit ID is below the maximum selected member of $C$.
   Clear the set at the row end. A registered key outside the set
   qualifies all its selected IDs. For a key inside it still test
   $x\le y$. Later hits in another list must never reinsert a
   previously registered key. Charge any scratch storage and set
   operations separately.
3. Keep literal meeting marks, expansion state and direct
   registration separate. A direct class can be registered before
   its selected ID qualifies. Expiry must remove its registration
   even in that case. A pending key can be skipped only after its
   **last** selected use. An endpoint with two selected IDs can
   still need the same registration later.
4. Retire a row after its last selected source occurrence. A
   reverse column can retire at last use or exhaustion. At
   exhaustion all registered direct proofs are qualified. Early
   saturation is safe only if every remaining selected nonfree
   request would already be settled at the frozen cut. In particular,
   when using direct hits verify the guard for every required
   original source ID. Counting registered classes alone can close
   a column too soon. If prepaying before release, credit only
   previously unpaid positive cells and reserve their paid state
   until all corresponding visits are past. With two selected IDs
   per class it is simpler to use last-use retirement alone.
5. If an allocation fails, return no partial scalar. Keep the
   failed attempt's counters, discard its cursors, generations,
   stamps and prepayments, and retry from the original factors
   on the same immutable graph. A larger cap or a clean ordinary
   raw evaluator may finish. Checked arithmetic overflow remains
   an error unless a wider exact representation is used. The
   event inequality concerns **one completed execution**. Add the
   failed work separately when reporting a retry. Eviction with
   later re-expansion is outside the proof.

These results bound paid events under matchable orders. They
make no assertion about membership tests, encoded bytes, seeks,
allocation overhead, result throughput or wall time.

## Verification

```sh
python3 -B -m docs.vldb.test_role_guard
python3 -B -m unittest docs.vldb.test_role_guard
```

The [cursor model](role_guard.py) takes already prepared tapes.
It stops based on the open row and the observed prefix, with no
examination of a future neighbor. The [checks](test_role_guard.py)
enumerate 512 three-ID digraphs, both edge orientations, plus
and star, direct and literal meeting proofs, two masks and three
continuation policies. The global case also has an auxiliary
predicate loop. This gives 24,576 configurations.

| Check | Denominator | Result |
|---|---:|---|
| Earliest and latest lifts | 7,643,872 cut pairs | All guarded cuts agree, latest equivalence exactly classified |
| Latest condition by nonfree demand | 184,320 | 12,944 failures of (1) |
| Immediate schedules with three orders | 614,400 nonfree request boundaries | 64 higher round counts, all satisfy (2) |
| Selected products | 221,184 distinct-ID request boundaries | All satisfy the lag bound |
| Weighted amounts and row retirement | 24,576 products | All equal, 8,412 strictly fewer rounds |

The selected product totals are 122,904 guarded and 135,156 raw
rounds. The endpoint bags deliberately include an initial zero
weight, duplicates and different ID orders. The comparisons
against ordinary raw execution include omitted requests. Further
tests check the equality family through $k=128$, the two kinds
of second endpoint, an inactive ID, an absent predicate and an
empty bag. This evidence concerns exact finite models, separate
from the [pre-launch physical forecasts](role-guard-forecast.md).
