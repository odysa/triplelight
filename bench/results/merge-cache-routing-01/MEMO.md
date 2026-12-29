# One front memo that swaps on hits

Now put one memo of width $h\ge1$ before the stable levels. A miss
drops the oldest slot, appends the key and calls the first stable level.
A hit swaps its slot with the newest slot and stops. The model otherwise
remains that of [the proof](PROOF.md). Count misses only from the first
stable level onward. The full order of the single memo matters.

## Exact universal test

Under the freedom of keys in [the route criterion](ROUTES.md), the
per-key bound (1) holds at all stable caches for all inputs and pass
counts if and only if both conditions hold.

1. Each reachable cache immediately after the memo has at least
   $\max(1,h-1)$ slots.
2. The route criterion admits no witness when the memo is replaced by a
   **stable** first cache of the same width and all routes include it.

In particular the second condition is automatic under refinement. For
a single input, keep condition 1 and replace condition 2 by tests (3)
of [the proof](PROOF.md) on the stable replacement. Passing those tests
alone is insufficient. In the filtered run a swap can drop an otherwise
protected key.

## Baseline and large targets

Put $m=|B|$. The front memo and its stable replacement have identical
miss streams after the full preparation. Both send an initial prefix
of $B$ on pass one. Before the first hit each consumes one old slot
per request. At the first hit all later targets are already resident
because of the common order. Swaps cannot evict any of them.

For $m>h$ every pass goes through in full. The stable proof applies to
the resulting control, and the filtered memo can only send a subsequence
of the repeated passes. The stable proof's upper bounds tolerate even a
different order of this continuation, subject to its occurrence limits.
No width condition is needed in this case.

For $m\le h$ the entire target fits after the first baseline pass. The
miss prefix and the remaining target residents coexist at its end.
There are no more baseline calls to the stable levels.

## A bound on the filtered memo for $m\le h$

Just after $F$, let $s$ of the $m$ targets be absent. For $s=0$ put
$W=0$. Otherwise count through the $s$-th nontarget slot in eviction
order, counting vacancies as nontargets, and call that position $W$.
There are $h-m+s$ nontarget slots. If $u$ residents from $B$ precede
the cut, $W=s+u\le m$. Precisely $m-W$ targets are after it. Those
residents are characterized by having at most $h-m$ later nontargets.

A hit cannot move a nontarget later, even under the swap rule because
the only nontarget that can move is already newest. Thus the corresponding
cut position never increases on a hit. A miss reduces it by one. If a
target head is removed, $s$ is unchanged. If a nontarget head is removed,
$s$ decreases by one, including the transition to zero. In both cases
the new target goes last. The filtered run therefore makes at most $W$
calls across the whole first stable level, on **any** continuation over
$B$. Every later cache receives at most this many too.

At a stable cache with $c\ge h-1$, two misses of one key would require
at least $c$ intervening calls to that same cache after the first
insertion. This would require $c+2>h\ge W$ calls. Hence each key misses
at most once there and at all later levels of its route.

## Why retained baseline hits are safe

Consider a retained key $x$ whose first baseline hit is at a stable cache.
In the saturated control of the stable replacement this cache protects
$x$. Indeed it received the key, so earlier caches did not protect it,
and an exposed key there would have missed by the first-pass test. This
protection persists after $F$ for arbitrary target-only requests.

For a retained key $x=b_j$ whose first baseline hit is in the memo,
write $e$ for the number of omitted targets later than $x$. At most
$h-m$ nontargets follow $x$ in $A$. Hence $x$ and every later retained
target are among the $m-W$ initially resident targets after the
filtered cut. There are $m-j+1-e$ such residents, giving
$W\le j-1+e$. At most $h-j-e$ keys of any kind follow $x$ in $F$.
Thus the initial position of $x$ at any stable cache on its route with
$c\ge h-1$ satisfies

$$
p_F(x)\ \ge\ c-(h-j-e)\ \ge\ j-1+e\ \ge\ W.
$$

If $W=0$ there are no calls. Otherwise at most $W-1$ calls can precede
a visit. The first visit hits and cannot be followed by a miss, since
even a hit cannot move its own key earlier and there are fewer than
$W$ other requests. Thus a baseline memo hit, if retained, incurs no
miss at such a stable cache or farther down.

Combining these cases proves (1). For $m\le h$ the filtered continuation
can be any finite stream over $B$, against a complete first baseline pass.

### Smaller capacities on a particular trace

Continue to assume baseline saturation in (3) for the stable replacement
through the counted level. For $m\le h$, it suffices to have **one** stable
cache with $c\ge h-1$ anywhere up to and including the counted cache on
each route being charged.
This does not certify levels before that cache. The argument only uses
the bound $W$ on arrivals and the cold position inequality there. More
precisely, route by route for $m\le h$,

* A retained first hit at a stable cache is already protected there.
* For a retained first hit in the memo it suffices that $W=0$ or that
  some stable cache through the counted level has $p_F(x)\ge W$.
* For an omitted key or a baseline miss through the counted level,
  it suffices that some stable cache up to that level fits its targets
  or has capacity at least $W-1$.

These are sufficient conditions on the individual contributions. In the
first two bullets the first hit must be no later than the counted cache.

## Necessity and sharpness

**Insufficient first stable capacity.** Let one reachable first cache
have $1\le k\le h-2$. Use distinct keys all on a single route to it.
Take $h-1$ initial keys starting at $z$, then $T=(y_1,\ldots,y_k,x)$.
Use $B=(z,T)$ and omit the $k$ keys $y_i$ in $F$. In the baseline only
$z$ reaches the stable cache. The first memo miss evicts a filler and
all of $T$ hit. After $F$ the initial $z$ hits and swaps $x$ to the
oldest occupied slot. The first $y_i$ evicts it from the memo. The $k$
misses displace $x$ from the stable cache too. The retained $x$ incurs
a new miss. **A single route suffices for per-key failure.** The lost
baseline miss on $z$ can mask the increase in the unweighted total. With
a separate shard for $z$ the aggregate can increase as well.

One omission suffices within two passes. For $k=1$ the preceding example
already uses one. For $k\ge2$ take $A$ to be $z$, then $h-k-1$ fillers,
then $y_1,\ldots,y_k,w$. Omit only $w$ and use
$B=(z,y_1,y_k,w)$. In the baseline only $z$ goes through. In the
filtered memo the first three swaps move $y_1$ to the oldest slot.
The miss on $w$ evicts $y_1$ at both levels. On pass two the retained
$y_1$ incurs its first stable miss, compared with none in the baseline.
This construction uses a single route too.

**A route witness despite adequate first capacities.** Choose the
shallowest witness in the stable replacement. Use its canonical
$A=(Y,X,Z)$, $B=(Y,X)$ and omit the first key. Since all routes include
the root, condition 2 of the witness gives $|A|>h$. The whole target
is a prefix of $A$ and misses in the memo on the baseline first pass.
Deleting the first key preserves exactly the final $h$ preparation keys,
so the whole first filtered pass also misses in the memo. The swap rule
does nothing in either first pass. The stable witness therefore works
unchanged. This completes the necessity proof.
