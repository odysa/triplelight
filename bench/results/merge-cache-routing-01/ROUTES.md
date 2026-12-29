# When can merging cause amplification?

Use the stable model of [the proof](PROOF.md), including cold distinct
preparation, but allow arbitrary fixed routes. This note tests a whole
catalogue of permissible routes. For
necessity assume arbitrarily many distinct keys of each permitted route
can be chosen in any required order. Sufficiency needs no such freedom.
Each cache belongs to a single level. Capacities need not be equal or
monotone.

## The criterion

Take a route $r$ through a cache $v=r_d$ of capacity $q$ at level $d$.
Choose a multiset of permitted routes, one occurrence per distinct
auxiliary key. Split it into $Y$, the keys visiting $v$, and $Z$, the
rest. Let $n_u$ count the auxiliary keys visiting a cache $u$, from
**both** parts. Look for a choice with the following three properties.

1. $Y$ is nonempty.
2. $q+n_{r_i}>c_{r_i}$ at every earlier level $i<d$.
3. Every $y\in Y$ with route $s$ has some earlier level $i<d$ where
   $s_i\ne r_i$ and $n_{s_i}\le c_{s_i}$.

**Theorem.** The per-key bound (1) holds at every cache for every input
and pass count exactly when no such choice exists. If it fails, one
omitted preparation key and one target pass suffice to violate it.
Indeed at a shallowest violating level the construction below takes
the target misses at one $q$-slot cache from zero to exactly $q+1$.
The same witness works for all mixtures of the stable policies.

The criterion is finite for a finite route catalogue. From any successful
choice keep one member of $Y$ and, independently for each ancestor
$r_i$, keep $(c_{r_i}-q+1)_+$ auxiliary keys passing through it, taking
the union of these selections. This preserves all three conditions as
loads only drop and the required lower bounds still hold. Here
$(t)_+=\max(0,t)$. A failing preparation therefore needs at most

$$
q+1+\sum_{i<d}(c_{r_i}-q+1)_+
$$

keys. This is a bound on witness size. Searching subsets or multisets
can still take exponential time. The [forest algorithm](FOREST.md)
decides this universal test in polynomial time.

## Proof of sufficiency

If a static test in (3) of [the proof](PROOF.md) fails, we construct
the above choice using this same $v$. All counts below use the full
target projections, whether or not those requests actually arrive.

**First test.** Choose $x\in D_v$ with
$p_v(x)\ge j=\operatorname{rank}_{D_v}(x)$ and let $r$ be its route.
We have $j+L_v(x)\le q$. Take $Y$ to be the earlier keys of $T_v$
outside $D_v$. Take $Z$ to be the targets outside $T_v$, plus all
nontargets following $x$ in $A$ that do not visit $v$.

The count $t_v+N_v(x)$ is exactly $|Y|+j+L_v(x)$. It exceeds $q$
because $x$ is exposed, so $Y$ is nonempty. For any ancestor $u=r_i$,
the count $t_u+N_u(x)$ exceeds $c_u$ and is at most
$n_u+j+L_v(x)\le n_u+q$. The last inequality counts the labels visiting
$v$ that were left out of $Y$. They are the first $j$ members of $D_v$
and the later preparation keys at $v$. It follows that condition 2 holds.

Any $y\in Y$ is exposed at $v$ since $y<x$ and $x$ is exposed there.
It is outside $D_v$, so an earlier cache $w$ protects $y$. This cache
cannot lie on $r$ because it would also protect the later $x$.
All auxiliary labels at $w$ are targets or nontargets following $x$,
hence $n_w\le t_w+N_w(y)\le c_w$. This gives condition 3.

**Second test.** Suppose $0<|R_v|\le q$. Take $x\in R_v$, its route
$r$, $Y=T_v\setminus R_v$, and $Z$ all targets outside $T_v$.
The cache at $v$ is oversized, so $Y$ is nonempty. At every ancestor
$u$ on $r$ we have $c_u<t_u\le n_u+|R_v|\le n_u+q$. Each $y\in Y$
has a fitting earlier cache $w$ off $r$, since all caches on $r$
through $v$ are oversized. Thus $n_w\le t_w\le c_w$.

In the absence of any successful choice both tests must therefore hold.
They give the table of [the proof](PROOF.md) at every level, hence (1).
The argument at depth $d$ uses no tests from deeper levels.

## Proof of necessity

We use a monotonicity fact about one special deletion. Delete only the
first key of $A$, which is also the first key of $B$. Every first-pass
baseline miss persists, even with arbitrary merging.

To see this, the first key misses everywhere after deletion. Every later
target has identical initial position after $A$ and $F$ in each cache,
since the removed key was earlier. Induct in target order and then in
level order. A baseline miss on $x$ still arrives because all its
upstream misses persist. Every preceding arrival at this cache was a
baseline miss, by the initial-segment property of the ordered scan.
Those misses persist by induction. Each preceding miss advances $x$ one
position toward eviction if it is still present. Other intervening hits
cannot move the untouched $x$ later. Consequently $x$ still misses.
This argument is about the first pass and the first key. It does not
assert monotonicity under general deletion.

Now choose a successful multiset at the shallowest level admitting one.
Let $X$ be $q$ new distinct keys following $r$. Use the same order within
each group wherever it occurs, and take

$$
A=(Y,X,Z),\qquad B=(Y,X),\qquad F=A\text{ with its first key deleted}.
$$

Each $x\in X$ is exposed at every ancestor on its route. At such a cache
$u$, the count $t_u+N_u(x)$ equals $q+n_u$ because all $Z$ follow $X$.
At earlier levels the static tests hold by minimality of the level and
the sufficiency argument. Thus every $x$ reaches $v$ after $A$.
Each $y\in Y$ is stopped upstream since some cache $w$ off $r$ sees
only $n_w\le c_w$ preparation keys and can retain all of them.
The last $q$ preparation keys at $v$ are precisely $X$. Every arrival
hits, for zero first-pass misses.

After $F$ every $x\in X$ still reaches $v$ by the one-deletion fact.
The omitted first key misses all the way through $v$. The initial
contents of $v$ are still exactly $X$. All other $Y$ keys are retained
and still protected upstream, so exactly one miss precedes $X$. Each
$x$ now misses by one slot of displacement. The $q$ retained keys each lose a hit.
This proves necessity. Using a shallowest level is important, since a
choice at a deeper level alone need not force all its intended arrivals.

### Sharp cost on one pass

At a node $v$ in the first failing layer, any retained key newly missing
there must already have arrived there in the baseline. Indeed every
earlier cache satisfies (1) for one pass, so every miss of a retained
key upstream implies a baseline miss on that key. At $v$ each retained
key newly missing was therefore a baseline hit. These hits all used
distinct residents present just after preparation, since $B$ is distinct.
At most $q$ such keys exist. Omitted keys can add at most one each
when they avoided a first baseline miss. Consequently

$$
\sum_{x\in T_v}(M_{F,v}(x)-M_{A,v}(x))\le q+|O\cap H_v|
\qquad(P=1).
$$

The canonical example reaches the upper bound with one omission. This
argument concerns a single pass and a layer whose predecessors are safe.
It does not bound later cascades by $q$.

## Two exact consequences

### Two adjacent levels starting at the input

For any child $v$ of capacity $q$ with more than one parent, safety at
all nodes is equivalent to every parent of this child meeting both
conditions below, for every such child.

* Its capacity is at least $q$.
* It routes **only** to $v$.

A child with one parent is always admissible. Indeed no different parent
can protect a $Y$ key in the test. At a merge, fix a parent on $r$.
If it routes only to $v$, no auxiliary key can use this parent. A key
using it would belong to $Y$ and lack an off-route protecting cache.
A parent capacity at least $q$ thus prevents condition 2. Conversely a
smaller parent suffices with one $Y$ via another parent. A parent
routing elsewhere can always be filled by $Z$ on that other branch,
with one $Y$ via a different parent. This is exact for two levels.
Testing just adjacent levels separately is insufficient for longer chains.

For example, with two capacity-one parents and a common $q$-slot child,
take $A=B=(a,b_1,\ldots,b_q)$, route $a$ alone to one parent and the
$b$ keys to the other, and omit $a$. This gives $q+1$ extra child misses
for $q\ge2$. **It does not work at $q=1$** because the sole $b$ hits at
its parent. For unit capacities take $A=(a,b,z)$, $F=(b,z)$, $B=(a,b)$,
parents $\{a\},\{b,z\}$ and children $\{a,b\},\{z\}$. The merged child
incurs two additional misses. Here the split to $z$ matters.

To see the problem with composing adjacent tests, insert a common unit cache
between the two unit parents and the common two-slot child in the first
example with $q=2$. The unit merge passes the two-level test, and the
two-slot child has one immediate parent. The retained pair still loses
both hits at the child. The intermediate cache forwards every request
it receives in this example.

### One common cache, a split, then one common cache

Let the initial cache have capacity $s$, the intermediate caches have
capacities $p_1,\ldots,p_b$ with $b\ge2$, and the final common cache
have capacity $q$. Every branch can carry arbitrary distinct keys.
The exact safety condition for each branch $j$ is

$$
p_j\ge q \quad\text{or}\quad s\ge q+\sum_{i\ne j} p_i.
$$

Indeed there is no $Z$ since every key reaches the same final cache on
preparation. For route $j$ all $Y$ keys must use other branches and at
most $p_i$ may use branch $i$. A violation needs $p_j<q$ and enough
keys on the other branches to make $q+|Y|>s$. Both conditions are also
sufficient for a witness. Thus a large common upstream cache can make a
later merge safe even though the two-level test on the last pair alone
would reject it.

The existence of a merge is therefore neither a complete description
of the risk nor a reason to use the tree theorem. The route test gives
the exact universal answer under the stated freedom to choose keys.
