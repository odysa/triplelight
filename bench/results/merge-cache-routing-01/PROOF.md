# Deleting distinct preparation reads in stable cache hierarchies

## Model

There are finitely many levels. A key has a fixed route consisting of one
cache at each level. Different caches have independent state and arbitrary
positive integer capacities. Requests are serial. A hit stops the request.
A miss inserts and continues to the next cache, without invalidations,
bypasses, promotions between caches, or additional traffic. Inserting on
the return path is equivalent in this serial model. Count misses at a
particular cache, including misses that hit farther down.

At each cache the slots have an eviction order, vacancies first. A miss
takes the first slot and appends the new key. A hit moves only that key
later in the order or leaves it in place. Call these rules *stable* here.
FIFO, LRU and second-chance CLOCK with cyclic vacancy filling and
marks set on insertion and hit satisfy them. These rules describe the
order of victims on future fresh misses.

Both runs start empty. One prepares by visiting a list $A$ of distinct
keys, the other by a subsequence $F$. Write $O=A\setminus F$. Both then
request $P\ge 1$ identical ordered passes of a subsequence $B$ of $A$.
All preparations miss at every level. Rank all keys by their order in
$A$. At cache $v$ use $c_v$ for capacity and $T_v$ for the full projection
of $B$ onto routes through $v$, including targets stopped upstream.
Write $t_v=|T_v|$. A cache fits its targets when $t_v\le c_v$.

For $x\in T_v$, let $M_{A,v}(x)$ and $M_{F,v}(x)$ count target misses,
excluding preparation. Let $H_v$ contain keys with no miss at $v$ on
the first baseline pass, including keys stopped before reaching it.
The desired simultaneous inequalities are

$$
M_{F,v}(x)\ \le\ M_{A,v}(x)+\mathbf{1}\{x\in O\cap H_v\}. \tag{1}
$$

They imply nonincrease including preparation at **every** cache and for
any fixed nonnegative weights per key and cache. Each omitted preparation
key saved exactly one miss at each cache on its route. This does not price
filter computation or equate a cache miss with physical I/O.

## 1. Two local facts

For insertion-marked CLOCK the victim list is vacancies, then unmarked
residents, then marked ones, each group in hand order. Marking a resident
moves only it later or leaves it fixed. A full miss clears the leading
marked run until the first unmarked victim. The cleared entries follow the
old unmarked survivors in the new victim order and precede the surviving
marked entries, just as before. If every entry was marked, a complete
sweep precedes eviction. In every case the victim list loses its head and
appends the entrant. From empty, fill vacancies in cyclic hand order,
advancing the hand after each fill. There are no arbitrary holes or external removals.

**Protection.** In a cache fitting a target set of size $t$, a resident
target with at most $c-t$ nontarget slots behind it in victim order cannot
be evicted on any future restricted to the targets. Vacancies count as
nontarget slots. Hits do not move nontargets behind it. If this resident
ever reaches the head, at most $c-t$ nontargets remain, so all targets
reside and no miss is possible. Every newly inserted target is protected,
so each target misses at most once in a fitting cache.

After the full preparation, protection at $v$ is equivalent to

$$
t_v+N_v(x)\le c_v, \qquad
N_v(x)=|\{a\in A\setminus B:a>x,\ v\text{ lies on the route of }a\}|.
\tag{2}
$$

Indeed at most $t_v-1$ other targets can follow $x$. This inequality
guarantees residence as well as the nontarget bound. It remains true for
a retained key after deletion since the number of later nontargets cannot
increase. Use *exposed* for the opposite strict inequality. Exposed keys
form a prefix of $T_v$.

**First ordered pass.** Let $L_v(x)$ count all preparation keys after $x$
at $v$. The initial position after $A$, from the oldest slot, is
$p_v(x)=\max(0,c_v-L_v(x))$. Position zero denotes absence. If the actual
first-pass requests arriving at $v$ form an ordered subset of $T_v$, their
$j$-th member $x$ misses exactly when $p_v(x)<j$. Before the first
qualifying hit all requests miss, consuming one old slot each. Once a key
qualifies, all later members qualify because resident positions increase
at least one per rank. They survive because a request advances any
untouched key at most one position toward eviction. In particular misses
are an initial segment of the *arriving* requests.

For a full projected pass or any prefix of it, $j$ is the rank in $T_v$.
Then $L_v(x)=N_v(x)+t_v-j$, so a miss is equivalent to exposure. For a
sparse arriving subset a hit on an exposed target is possible.

## 2. The refinement theorem

Suppose every pair of targets with a common cache at level $d$ shares
its entire route through level $d$. Equivalently the next partition
refines the previous one **on targets**. Nontargets may cross freely.

On the baseline first pass each first-level cache receives all its
targets. By the ordered-pass fact, it forwards a prefix. Projecting a
prefix onto a child with a unique target parent gives a prefix of the
child's target list. Induction gives this property throughout the tree.

For a key $x$ at any level $d$ let its route *so far* include the current
cache $v$. Exactly one of the following applies.

| Condition on the route so far | Baseline misses at $v$ on $x$ | Filtered upper bound |
| --- | ---: | ---: |
| Some cache protects $x$ after $A$ | 0 | $1$ if omitted, else $0$ |
| Every cache exposes $x$, some cache fits | 1 | 1 |
| No cache fits | $P$ | $P$ |

For the first row a protected cache stops every such request in the
baseline and for a retained key after filtering. An omitted key can miss
there at most once. In the second row the prefix property makes every
cache miss on pass one. A fitting cache permits at most one miss on that
key over every pass. In the third row, every ancestor of $v$ is oversized
and every target of $v$ traverses those same ancestors. At the first
level an oversized cache misses on its full projection, then misses
again on each repetition since the last $c_v$ keys of a longer ordered
scan cannot provide a qualifying hit. Induction down the route proves
full repeated passes at $v$.

This proves (1). The filtered columns of the table use no refinement,
no particular order and no repetition assumption on the continuation.
They hold for **any** continuation over $B$ if every key with a wholly
oversized route through the counted level occurs at most $P$ times.
For all levels simultaneously this cap need only be imposed on keys
whose first cache is oversized. If every first cache fits, the filtered
continuation can have arbitrary finite length. The baseline still uses
the prescribed passes. For stable caches the ordering assumptions can
also be stated separately on each cache's projection of the preparations
and targets. Only the relative orders of keys sharing a cache matter.

## 3. Exact check for saturation of the table on a fixed input

Allow arbitrary merging. For each cache $v$ define two ordered subsets
of $T_v$ using the complete projections, without executing the workload.

* $D_v$ consists of keys exposed at every cache through $v$ by (2).
* $R_v$ consists of keys with no fitting cache through $v$.

Thus $R_v\subseteq D_v$. The table predicts first-pass misses $D_v$
and subsequent miss sets $R_v$. These predictions are **simultaneously
exact at all nodes for all positive pass counts** if and only if

$$
p_v(x)<\operatorname{rank}_{D_v}(x)\quad(x\in D_v), \qquad
|R_v|=0\ \text{or}\ |R_v|>c_v \quad(\text{every }v). \tag{3}
$$

Ranks start at one. These tests certify (1). A particular pair of
traces may still satisfy (1) when they fail.

For the first test, protected ancestors cannot send a key beyond their
first protection. By induction, on pass one every $x\in D_v$ arrives.
All earlier arrivals at $v$ are in $D_v$, since they too are locally
exposed and no protective ancestor sent them. Thus the first test gives
precisely the desired misses. Conversely if first-pass sets are exact,
those ranks are the actual arrival ranks for $x\in D_v$, so the test is
necessary.

On later passes a fitting cache has no remaining misses under this
prediction. Every key exposed along its path already missed there and
is now protected. The other keys are stopped by initial protection.
For oversized $v$, by induction the arrivals after pass one are exactly
$R_v$. When $n=|R_v|>c_v$, all $n$ of these keys missed on pass one.
The $j$-th has at least $n-j$ later insertions on that pass. Its initial
position on pass two is thus less than $j$. They all miss again and
continue doing so. When $n=0$ no requests arrive. Conversely, if
$0<n\le c_v$ and all predicted misses occur on pass two, every one of
these $n$ keys is present at the end. Exact predictions are impossible
on pass three. Hence comparing through **three** baseline passes
suffices to check saturation of the table.

### Why a prefix on pass one alone is insufficient

Take first-level caches for $(b_1,b_2)$ and $(a,z)$ of capacities one
and two, respectively, feeding a common two-slot cache. Use
$A=(b_1,b_2,a,z)$, $B=(b_1,b_2,a)$, $F=(b_1,b_2,z)$. Every baseline
pass sends the prefix $(b_1,b_2)$ to the merge. The merged cache misses
twice, then zero times. After deletion it misses three times, then twice.
Both retained keys lose a hit even though all the first tests in (3)
succeed. The recurrent set at the merge has size two. The second test
in (3) is essential.

### Three passes can be necessary to check the table

Keep those two parents and the common two-slot cache. Give the second
parent $(a,z_1,z_2)$, still with only two slots. Take
$A=(b_1,b_2,a,z_1,z_2)$ and the same $B$. Now all three keys miss on
the first pass at the merge and the two $b$ keys miss on the second.
This agrees with the table for two passes. On pass three both $b$ keys
hit at the merge, contradicting its prediction of two misses. This
is a control-only test of the proposed miss sets. It does not require
a deletion.
