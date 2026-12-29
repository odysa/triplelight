# Proof of the width bound

Use the [model and notation](README.md). In particular $C=\sum_i k_i$,
$k=\min_i k_i$ and $L=C-k$. We bound $\sigma=\Delta-d$.
Since every deletion saves one preparation miss, the combined change
$\Delta-D$ is no larger. All lower bounds will use $D=d$.

Number the targets $1,\ldots,m$ in request order. A **call** is a memo
miss that reaches shared storage. A shared miss additionally requires
absence from the chosen shard. A target is **omitted** if it was deleted
from preparation. A retained target can still be absent at the end of
preparation. Unless specified, counts exclude preparation.

## Shared order and the baseline

We recall the [victim-order argument](../merge-cache-deletions-01/PROOF.md).
List each shard's slots in the order they would be used on successive
fresh misses, including vacancies first. A miss drops the head and appends
the entrant. A hit can move only the accessed key later, preserving the
order of the rest. For FIFO and LRU these are the queue rules. For
insertion-marked CLOCK list unmarked then marked residents, each group
in cyclic hand order. Clearing and rotating the leading marked run before
a replacement leaves the surviving victim order unchanged. If every
resident was marked, one rotation clears them all before the head goes.
A hit sets its bit. Thus in a shard of capacity $c$ an admitted target
needs at least $c$ intervening calls **in that shard** to miss again.

For a direct ordered pass after full preparation, suppose a shard has $t$
targets. Its $j$-th target misses exactly when its initial position from
oldest is below $j$, using zero for absence. Positions of present targets
increase strictly. Until the first qualifying hit, misses each remove one
slot. From that hit onwards each unrequested target starts far enough
back to survive, since it can advance at most one position toward eviction
per call.

* In an **oversized** shard, $t>c$, all requests miss. Every identical
  repetition also misses throughout.
* In a **fitting** shard, $t\le c$, a qualifying hit has at most $c-t$
  later preparation nontargets in the shard. If retained after filtering,
  the target stays resident with at most that many nontargets after it.
  It is protected on every future confined to these targets. No nontarget
  can move behind it, and if it reached the head all $t$ targets would
  already reside. Every newly admitted target has this protection too,
  so each target misses at most once.

The full-run memo forwards a prefix of the first target pass. If rank
$j$ has $a_j$ later nontargets in $A$, its initial memo position is
$\max(0,h-(m-j)-a_j)$. Before the first hit each request removes one
position. At that hit all later targets are present and swaps alone evict
nothing. Thus the forwarded prefix comprises exactly the ranks with
$a_j>h-m$. The direct shard test applies to this prefix since all earlier
targets in the same shard were called.

If $m>h$, every full-run pass reaches shared in full. In oversized shards
the filtered run cannot miss more often per target. In fitting shards a
retained first-pass hit stays protected and other targets can miss at
most once. Thus $\Delta\le d$.

For the rest assume $1\le m\le h$. The baseline memo holds all targets
after pass one, including the inserted prefix. Hence following the
filtered run to completion gives an upper bound for every positive pass
count. An empty target is trivial.

## The filtered memo

If $s>0$ targets are absent immediately after $F$, cut the memo after
the $s$-th blank from oldest. A blank is a vacancy or an unrequested
key outside the target set. There are $h-m+s$ blanks in the memo.
The initial prefix through the cut contains $s$ blanks and $r$ targets.
Call it active. Set

$$
W=s+r\le m,\qquad E=\text{largest initially active rank, or zero}.
$$

Keep $s,r,W,E$ fixed. The first request might swap a newest blank into
an earlier slot. Shorten the active prefix to the new $s$-th blank if
necessary. After this request the newest slot holds the preceding target
and lies outside the active prefix. Subsequent hits exchange two targets,
and a hit outside the prefix cannot change its labels. Each miss removes
its first slot. Dropping a blank reduces the number missing by one.
Dropping a target leaves that number unchanged. The remaining active
slots are a suffix of the possibly shortened initial prefix, with changed
labels. They end in a blank until empty, and the number of blanks in
them always equals the number of missing targets. Consequently the
filtered memo sends at most $W$ calls.

Every initially active target has more than $h-m$ blanks after it, all
real nontargets since vacancies precede residents. It lies in the
baseline call prefix. So does each retained but initially absent target,
since at least $h$ later keys were prepared. In particular the baseline
calls every rank through $E$. If $s=0$ there are no filtered calls. If
$E=0$ the active slots are all blanks and only initially absent targets
can miss. Neither case can give positive surplus.

**A single shard.** Here $L=0$ and $\sigma\le0$ regardless of capacity.
Let $\ell$ be the full-run memo call prefix length and $u$ the miss prefix
length if the entire first pass were sent directly to shared storage.
The baseline pays $\min(\ell,u)$. Among the $W$ initially absent or
active targets, each retained one belongs to the baseline memo prefix,
so the filtered run makes at most $\ell+d$ calls. If the shard fits,
each retained target beyond $u$ stays protected and all others can miss
at most once, giving at most $u+d$ shared misses. Otherwise $u=m$
and the call bound suffices. This proves the assertion.

## Where a hit leaves the preceding key

Assume $E>0$. Write $J$ for the ranks through $E$ that hit in the
filtered memo on pass one. If rank $j\ge2$ hits at an active position,
that position now holds $j-1$, the preceding request. These labels
increase in initial slot order. No label $j-1$ is requested again on
this pass.

There is one potential exception to this pattern. If $1\in J$ and the
initial newest entry is a target $x$, the first swap puts $x$ in the
first active target's position. Then $x>E$, since the initial active
prefix ends in a blank. The position of rank 1 is at most $s$ because
at most $s-1$ blanks precede it. All $s$ initially absent targets must
be requested, so this position is removed during pass one.

### Ordinary case

This covers no such swap and also a swapped $x$ that gets evicted
before its own request. That eviction adds one pass-one call on $x$.
A retained rank above $E$ can make no other call in this case.

At the end of pass one all missing keys are dropped labels $j-1$ for
$j\in J$, $j\ge2$. They precede every surviving active label. As each
missing key is requested, a blank drops or the oldest surviving label
becomes missing before its turn. The latter still precedes all remaining
active labels. While any active slots remain, at least one blank and
hence one missing key remains. No active target can hit before this
process ends. Pass two therefore calls at most once on each such $j-1$
in increasing order and no third pass matters.

### Late case

Suppose the swapped $x$ survives until its own turn. All retained targets
hit the filtered memo on pass one. Rank 1 was present, so every later
retained target was also present, and the slot now holding $x$ preceded
the others. The hit on $x$ puts $x-1$ there. A later omission must drop
it, so $x<m$. Every target after $x$ was omitted because $x$ was newest.
Alongside the ordinary dropped labels there is now one missing label
$x-1\ge E$.

On pass two the ordinary missing labels consume slots as above until only
the final active blank remains among the blanks. Remaining active labels
$j-1$ occupy consecutive slots before that blank and increase in order.
All are below $x-1$. They hit and put $j-2$ in their slots. If $j=2$
survives, the hit on rank 1 instead puts $m$ there, since $m$ ended pass
one. The miss on $x-1$ drops the first such slot or the final blank.
If it drops $m$, the request for $m$ on this pass misses and drops the
next slot. Otherwise there are no further misses on this pass. Any
remaining missing key precedes all surviving active labels and starts
the ordinary induction on pass three.

Thus, splitting the increasing list $J\setminus\{1\}$ into consecutive
segments $P,Q$ (either can be empty), all calls after pass one are

$$
(j-1:j\in P),\quad x-1,\quad (j-2:j\in Q),
$$

where zero in the last segment means $m$. The two segments can overlap
only at the boundary, the last label of the first and first of the last.
If zero becomes $m$, the first segment is empty and $m$ was the final
call of pass one. Either way **one call**, on $x-1$, separates the
repeated visits.

### Sharp pass count

For $1\le m\le h$ the latest possible pass with a memo miss, maximizing
over $m$ and the lists, is $\min(3,\lfloor(h+1)/2\rfloor)$. An ordinary
second-pass call needs an active hit $j\ge2$. Its slot cannot have been
oldest, since all smaller ranks would be absent and remove it before
its turn. A blank must follow it, giving $h\ge3$. The late case needs
$1<x<m$. A third pass requires a surviving label in the late case from some
$j\ge3$. If only $j=2$ survives, the drop of $m$ and ensuing call on $m$
consume the last blank on pass two. Hence $3\le E<x<m\le h$ is necessary.

For $h\le2$ omit a lone target. For $h=3,4$ prepare the filtered memo
oldest first as a blank, rank 2, then $h-2$ blanks. With three targets
the calls are $(1,3)$ then $(1)$. For $h\ge5$ use a blank, ranks 1 and
3, then $h-4$ blanks followed by rank 4. With five targets the calls
are $(2,5)$, then $(3)$, then $(1)$. Make each blank a distinct
nontarget and insert missing ranks into the full preparation in order.
Routing everything to one unit-capacity shard makes every listed call
miss at shared, even though the combined loss cannot be positive there.

## Charging the calls

For each target $y$ subtract its baseline shared misses and its omission
indicator from its filtered shared misses. These contributions sum to
$\sigma$. A fitting shard cannot give positive contributions from
omitted targets or retained targets in the baseline prefix. In an oversized
shard each target in the baseline prefix has one baseline miss.

### Ordinary contributions

Through $E$, the only possible positive contribution is a retained $y$
that misses at shared on pass one and again as the label of a hit
$y+1\in J$. An omitted target in this prefix already pays a deletion
and either has a baseline miss or cannot miss twice. Above $E$ the only
possible positive contribution is the exceptional eviction of $x$.
That key was newest in its shard, hence protected if it fits.
Every positive contribution therefore requires an oversized shard.

For each positive $y\le E$ select the run of consecutive hits in $J$
starting at $y+1$. For a positive $x$ select the run starting at 1.
Let $R$ count these selections. Each contributes one. Assume $R>0$,
since otherwise $\sigma\le0$. Each selection uses two distinct ranks,
either $y,y+1$ or $1,x$.

**Two omissions between selections.** For any selected run after the
first, let $j$ be the last hit in $J$ before its preceding miss $y$,
whether selected or not. Let $q$ be the first retained rank after $j$.
Then $q\le y$. It was initially present since $j$ was, yet must have
been evicted before its turn. If there had been $a$ misses before $j$,
the slot of $j$ was at least $a+1$ and the slot of $q$ at least $a+2$.
At least two omissions $j+1,j+2$ must precede $q$. Neither gets a
second call since $j+2$ and $j+3$ both lie outside $J$. These omitted
pairs are disjoint from every selected pair and each other. Hence

$$
d\ge2R-2,\qquad h\ge m\ge 2R+2(R-1)=4R-2.
$$

**Capacity of fitting shards.** The last hit of each selected run gets
no filtered calls, since its successor lies outside $J$. Together with
the gap omissions, these ending ranks give $3R-2$ distinct ranks of
the baseline prefix, all separate from the positively contributing keys.
Each on an oversized shard contributes minus one. A run end has no
filtered calls and a baseline miss. A gap omission has one filtered
call, a deletion and a baseline miss. Removing even one oversized shard
leaves at most $L=C-k$ slots for all fitting shards. Thus

$$
\sigma\le R-\max(0,3R-2-L)
       =\min(R,L+2-2R)\le\lfloor(L+2)/3\rfloor.
$$

**Intervening calls.** Let $g$ of the $2R-2$ gap omissions fall in
oversized shards. Then $\sigma\le R-g$. Among calls to oversized
shards, each positive event is the second shared miss on its key,
except possibly the first miss on $x$. Without this exception, the
earliest positive event has ordinal at least $k+2$. Thus at least
$k+R+1$ oversized-shard calls occur. With a positive $x$ at least
$k+R$ occur since $x$ started newest, but now $W\le m-1$ since $x$
was outside the initial cut. The other $2R-2-g$ gap omissions each
need a fitting-shard call. Either way,

$$
h\ge m\ge k+R+1+2R-2-g=k+3R-1-g\ge k+3\sigma-1.
$$

These three counts prove $\sigma\le N$ in the ordinary case.

### Late contributions

Every nonwrapped $j-1$ or $j-2$ label is below $E$ and in the baseline
prefix. In the late case all retained targets hit the filtered memo on
pass one. A retained label is therefore covered for one later shared
miss by a baseline miss or is protected. For an omitted label its
deletion pays for its pass-one miss. A first repeat is covered by a
baseline miss on an oversized shard, while on a fitting shard no second
miss is possible.

So only the overlap or the substitution of $m$ for zero can contribute
positively from the two segments. They are mutually exclusive. Either
needs two shared misses with just one intervening call. This forces
capacity one on that shard, hence $k=1$. With the call on $x-1$
the surplus is **at most two**.

To gain two, $x-1$ must exceed $E$. At equality it is a retained baseline
prefix rank, separate from the two segments. The overlap or substitution
also needs $E\ge2$. Thus $h\ge m\ge E+3\ge5$. Furthermore, a positive
overlap or substitution requires an oversized shard. When such a shard
exists, among the $W$ initially absent or active keys, omitted ones pay
a deletion and retained ones on oversized shards pay a baseline miss.
At most $L$ others remain since they must occupy fitting-shard slots.
There are at most $W$ filtered calls, so $\sigma\le L$ and two units
require $L\ge2$.

Even one positive unit requires $h\ge k+2$. This follows from $k=1$
and $m\ge3$ for an overlap or substitution. If $x-1$ was omitted,
its second shared miss requires $k$ intervening calls out of at most
$h$ total. Otherwise a positive unit there requires $x-1>E$.
Both $x-1$ and $x$ are outside the initial active prefix, giving
$W\le m-2$. After $x-1$ in $F$ there are at most $h-m$ nontargets
and just one target. Its initial shared position is at least
$k-(h-m+1)$, using zero for absence. To miss it needs at least that
many preceding calls, with at most $m-3$ available. This again gives
$h\ge k+2$. Together with the single-shard result this puts one
positive unit inside $N$.

For just one pass the only possible positive contribution is the
ordinary special $x$, so the surplus is at most one. The preceding
bounds require $L>0$ and $h\ge k+2$ for any positive result.

## Attaining the bounds

Key names denote distinct blocks. Each dot denotes a fresh nontarget.
For modulo routing with $b$ shards, assign preparation position $j$
of desired residue $i$ the ID $bj+i$. Thus every ordered construction
below is realizable on the stated shard capacities.

### Ordinary family

For $1\le n\le N$, put

$$
z=\max(0,k+1-n),\qquad \rho=h-(4n-2+z).
$$

The first two terms defining $N$ give $\rho\ge0$. Send $Y,Z$ and all
dots to one smallest shard. Place the keys $U,V,H$ in the other shards
without exceeding any capacity. There is room since $L\ge3n-2$.

```text
A = Y1 . H1   U2 V2 Y2 . H2   ...   Un Vn Yn . Hn   (n-1+z+padding dots)   Z1 ... Zz
F = A with every U, V and Z deleted
B = A with every dot deleted
```

Use $\rho$ for the padding count. For $n=1$ omit all groups starting
with a $U$. For $z=0$ omit the $Z$ suffix. Here $m=4n-2+z$. More than $h-m=\rho$ dots follow $H_n$ since
$n+z>k\ge1$. The baseline calls every rank through $H_n$ and no $Z$.
Only the $n$ keys $Y$ miss since the smallest shard is oversized and
the other shards contain only fitting targets.

The filtered preparation has $h+1$ keys, so $Y_1$ is absent from the
memo. Each $H_i$ starts at position $3i-1$, each $Y_i$ for $i\ge2$
at $3i-3$. The first pass misses on $Y_1$ and hits on $H_1$.
In each subsequent group, the misses on $U_i,V_i$ remove the previous
$H$ slot holding $Y_{i-1}$ and the slot holding $Y_i$. Then $Y_i$
misses and $H_i$ hits, moving $Y_i$ into its slot. Finally all $Z$ miss.

All $3n-2+z$ calls on this pass are shared misses. Each omitted key is
absent. After $Y_i$ in $F$ its shard has $n-i$ later $Y$ keys and at
least $z$ trailing dots. Thus even though the $Z$ keys were omitted,
the initial position of $Y_i$ is at most $i-1$ because $n+z>k$.
They miss in turn.

When $z=0$, $n\ge2$, and $Y_n$ now occupies the oldest memo slot.
The first request of pass two removes it. Otherwise all $Y$ have
already left the memo. Remaining slots through the cut are blanks
after removal of $Y_n$. Pass two calls exactly the $n$ keys $Y$.
At shared, the preceding sweep of $n+z>k$ keys $Y,Z$ leaves every
$Y$ missing on the next sweep. Both memos then hold all targets. Thus

$$
\sigma=(3n-2+z)+n-n-(2n-2+z)=n.
$$

### Late exception and one pass

For the exceptional two units take $h\ge5$, $k=1$, $L\ge2$. Prepare
ranks 1 and 2, then $h-4$ dots, then ranks 3, 4, 5. Assign ranks 1 and
2 to two slots outside a smallest shard. They can share a shard if
there is room. Route everything else to the smallest shard. Omit 5.
The baseline has no later shared misses. The filtered run misses on
5, then on 3 and 5. Both memos now hold all targets.

For one pass suppose $L>0$, $h\ge k+2$. Prepare $P$, then $h-2$ dots,
then $Y_1,\ldots,Y_k,X$. Send $P$ alone to another shard and all other
keys to a smallest shard. Target every key except dots. Omit all $Y$.
The baseline calls only $P$ and hits. The filtered memo swaps $X$ into
the oldest slot on the hit on $P$. The $k$ misses on $Y$ evict $X$
from both levels and $X$ misses, giving one extra unit.

Zero is always attainable by making no deletions.

## Prescribed deletions

For $d\ge2$ the gap count and the late bound give
$\sigma\le\lfloor d/2\rfloor+1$. For $d\ge2k$ write
$n=\lfloor d/2\rfloor+1$. This bound is sharp for $p\ge2$ when
$L\ge3n-2$ and $h\ge4n-2+(d\bmod 2)$. Use the ordinary family with
$z=d\bmod 2$ and adjust $\rho$ accordingly. Its proof uses $n+z>k$ and
the indicated padding. There are $2n-2+z=d$ omissions.

For $p\ge2$ and $d=1$ the exact maximum is zero if $L=0$ or $h<k+2$.
Omitting a lone target attains zero. Otherwise the maximum is one,
raised to two under exactly the late exception. The upper bounds follow
from $d\ge2R-2$ and the late case. For one unit prepare $P$, then
$h-k-1$ dots and $Y_1,\ldots,Y_k,Z$. Send $P$ alone to another shard
and all other keys to a smallest shard. The baseline calls only $P$
and hits in both examples.

* For $k=1$ target $P,Y_1,Z$ and omit $Y_1$. The swap on $P$ places
  $Z$ first in eviction order. The other two targets miss.
* For $k\ge2$ target $P,Y_1,Y_k,Z$ and omit $Z$. The first three hits
  put $Y_1$ in the oldest memo slot. The miss on $Z$ evicts it at both
  levels. Pass two misses once more on $Y_1$.

With $d=0$ both preparations contain every target. Deletion can only
shorten the first-pass memo call prefix. Every retained shared hit in
that prefix stays protected. No positive surplus is possible. This
also shows the one-deletion result holds for the combined change with
only $D=1$ prescribed.
