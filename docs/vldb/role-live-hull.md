# Comparing only the part of an ordered roster still in play

An earlier lookup can issue credit for a rank that lies
strictly between two possible future hits. Resolving that
rank's exact ID on every later visit is unnecessary. On the
other hand, an already issued rank can separate two sets of
candidates and provide a useful comparison. We give an online
rule for deciding which comparisons to skip, preserve or move.
The procedure adds no persistent cursor fields. It needs
temporary bit masks and a separate interval during one lookup.

```text
before   rank tree -> inspect pivot ID -> pay one comparison
after    rank tree -> query already settled? -> stop
                   -> forced old branch?    -> descend without an ID
                   -> clamp to live hull    -> pay one comparison
                                            -> follow old child if needed
```

Use either [Clipped](role-regret.md) or the exact
[Dense selective encoding](role-selective.md), including
its Clipped fallback. This is a model, proof and independent
forecast. The forecast combines new masks with earlier
raw rank frequencies. It does not use either new worker's
answers, timings or probe counters.

## What a cursor must preserve

Fix a strictly ordered immutable roster of IDs and one
monotone list. Only leader deliveries register an owner.
Let $U$ be the set of still unissued roster ranks. On
entering a list use cut zero. For a cut $p$, let
$V=U\cap[p,N)$ be the possible hits. The next leader ID $x$
can equal a previously issued rank anywhere in the current
suffix. The required answer is its rank if that rank is in
$V$, or no credit otherwise. A search also establishes the
next live suffix, consisting of the ranks of $V$ whose
IDs are strictly greater than $x$. A nonleader still updates
the actual last delivered ID. That ID controls the separate
[direct evidence clock](role-front.md). A search cut must
never synthesize a literal arrival or advance that clock.

If $V$ contains at most two candidates, keep the original
short search. Otherwise write $\ell=\min V$, $h=\max V$,
$n=h-\min U+1$ and $m=h-\ell+1$. Widths count physical
ranks including holes. Dense uses exactly the old shape
guard, root code and initial node. A shape without a tree
uses Clipped. In the latter case retain the ordinary low
and high comparisons. Only an interior query reaches the
original median tree. Both guards use the unchanged wide
fallback above 128 owners on either axis.

## A rule for each visited node

Maintain two intervals. The first belongs to the reference
tree and determines the next pivot and child layout. The
second, $[L,R)$, keeps ranks still possible after literal
comparisons. Initialize it to $[\ell,h+1)$ for a scheduled
tree and $[\ell+1,h)$ inside the Clipped boundaries.
The live candidates are $P=V\cap[L,R)$. In Clipped the
reference interval initially remains $[\min U+1,h)$,
which can extend below $L$.

1. If $P$ is empty, stop before reading another node. Give
   no credit and take cut $R$. At the top edge one can
   equivalently return the roster length.
2. Fetch the reference pivot $i$ and its child information.
   If $i<L$, take its right child. If $i\ge R$, take its left
   child. In either case skip the ID completely. Keep the
   feasible interval.
3. Otherwise compare $x$ with the ID at
   $q=\max(\min P,\min(i,\max P))$. Charge one comparison
   and, if $i\ne q$, one clamp. If equal, stop with cut
   $q+1$. Issue credit **only if** $q\in P$. A pivot strictly
   between the extremes can be inactive.
4. On a smaller value set $R=q$ and take the old left
   child. On a larger value set $L=q+1$ and take the old
   right child. When updating the reference interval,
   use $i$ and its reference offset throughout. The child
   need not be read if step 1 now applies.

In a 128-bit implementation avoid shifting by 128. An
upper limit equal to 128 has an all-ones low mask.
A zero candidate mask must stop before using a trailing
or leading zero count as an array index.

## Preserving all subsequent tests

**Theorem.** On every lookup the proposed rule identifies
the same issued rank and the same next live suffix as the
reference. It never pays more literal comparisons. Its
visited Dense records form a prefix of the reference reads.
The inequalities therefore hold at every boundary of the
same ordered stream.

**Proof.** Initially the candidate set is the set of live
IDs still possible under the comparisons performed. Whenever
a comparison sets $L$ or $R$, the new interval contains
exactly the ranks still possible, with all earlier excluded
live IDs known smaller and all later ones known larger.
A pivot outside this interval has its answer forced, even
when that bound came from a previous **moved** pivot.
The original median tree can also include a pivot at or below
the first live rank. That outcome was already forced by the
paid low comparison.

Consider a moved pivot with $i<\min P=q$. If $x$ is smaller
than the ID at $q$, all remaining live candidates are too
large. Equality issues $q$. Both outcomes are terminal.
Otherwise $x$ also exceeds the ID at $i$, so the old right
child is correct. The case $i>\max P$ is symmetric. If the
search continues, the retained live candidates therefore
belong to the chosen reference child. If $i=q$ the
comparison is the original one, whether or not that
rank is live. Induction shows that no live rank requiring
a test can survive at a reference leaf.

With $P$ empty, all excluded live ranks below $R$ are
known too small and those at or above $R$ are too large.
The numerical cut $R$ may skip untested inactive ranks but
discards no possible hit. An equality gives the same
conclusion for $q+1$. Every paid test uses a different
visited reference node. The terminal comparison can
disagree with the reference branch, but then incurs no
further reads. Thus paid comparisons inject into the
corresponding path. In Clipped the original free pivots
at or below the live minimum remain free. Dense reads a
directory and node even for a pivot whose outcome is
forced, but it reads no node beyond the reference path.

Now let the next probe ask for a **different** concrete
target. The two executions have the same delivered literal,
the same positive and pending bits, the same $U$ and the
same $V$ even if their cuts fall in different inactive
gaps. They answer that direct query identically. The next
leader in the same list exceeds all previous leader IDs.
Either execution reconstructs the same live suffix and the
same physical spans for its search. A new cut cannot decrease,
since the previous cut did not exceed the first candidate.
At a list end both reset the cut and retain issued ranks.
Nonleaders have no cut update in either arm. This induction
is independent for every root, including suspended and revisited
roots in a paired traversal. It preserves the order of
positive arrivals, class credit, final ends, the chosen
nonidentity payer, its weight and the separate free diagonal.
It assumes identical input order and the same delivery schedule.
`lookup.exact` counts paid interior equalities, including
some at already issued IDs. It can fall while all required
answers and activations are preserved.

## Pointwise optimality for a fixed comparison interface

Use an ordered comparison tree, with opaque IDs, all live
equalities and all intervening gaps possible, including exterior
gaps. An inactive roster key can also be compared. Its exact
equality must be possible whenever reached. Charge only ID
comparisons. A lookup must return the live hit and surviving
suffix immediately. Starting information consists of the
rank mask, order and outcomes above the current node. This
excludes a direct membership index, looking ahead at the
incoming list or exploiting numeric gaps.

**Claim.** For each fixed live mask the resulting comparison
tree is Pareto optimal. No other correct deterministic tree
is weakly cheaper for every input and strictly cheaper for
some input. This does not imply optimal expected cost at
particular frequencies.

Erase free branches. Every paid pivot is a live key or
an inactive key with live candidates on both sides. For
a live key, its equality must be settled in one comparison
from that node. Choosing a different pivot leaves the
equality indistinguishable from a neighboring miss on
the same side. For an inactive pivot, its own equality
also finishes in one comparison. Any other first comparison
leaves it indistinguishable from a live key on the farther
side. Both arguments force the root of any putative
dominating tree. Repeat in each nonterminal child after
subtracting the forced comparison. A child with no possible
live key costs zero. This proves the claim. The same
argument explains why removing every hole from the search
alphabet can increase a pointwise price.

### Deleting more candidates

There is a second monotonicity statement. Fix the **same**
reference tree and the same original endpoints. Let
$S\subseteq T$ be two live sets with those endpoints.
Shrinking $T$ to $S$ cannot increase the number of paid
comparisons or visited tree records on a given query.
In particular this applies to two masks with at least
three bits and identical $n,m$. Changing $n,m$ can choose
a different tree and is outside the assertion.

Run both restricted searches together until the smaller
one returns. Its feasible interval is contained in the
larger one's. Maintain the following additional witnesses.

* If $L_S>L_T$, the rank $L_S-1$ is still a candidate for
  $T$ and is known smaller than $x$ in the $S$ run.
* If $R_S<R_T$, rank $R_S$ is still a candidate for $T$
  and is known larger than $x$ in the $S$ run.

Initially these conditions are vacuous. A skipped pivot in
the larger run is also skipped in the smaller one. Suppose
only the smaller skips a low pivot. Its lower witness ensures
the larger paid test is at most $L_S-1$. It therefore takes
the same right branch and cannot finish while $S$ remains
nonempty. It either reaches the smaller lower bound or
leaves that witness intact. The upper case is symmetric.
If both pay, the smaller pivot is the larger pivot clamped
again to the smaller hull. Identical pivots preserve the
invariants directly. A strict upward clamp tests the least
remaining smaller candidate. Only a larger answer can
continue. That candidate then becomes the new lower
witness for $T$. A strict downward clamp gives the upper
witness. No step that continues the smaller computation
can terminate the larger one first. This proves both
claims. Clipped's two common extreme checks satisfy the
same coupling.

## Sharp examples and small checks

A width at most 128 gives Dynamic at most two boundary and
seven interior comparisons. Both reference rules respect
that bound. A scheduled tree first compares its unchanged
root since both original endpoints are live. An equality
already ends the reference search. If the reference
takes a nonempty child, that child contains one of the
original endpoints, still live at this point. Thus a
strictly improved path needs at least two paid comparisons.
A Clipped improvement needs at least three, since a change
can start only after both endpoint tests and with at least
one interior candidate. The sharp maximum savings are
therefore seven and six respectively.

Label ranks relative to the first live key. Notation such
as $24,57$ below lists comparison ranks in order.

| Reference | $(n,m)$ | Live ranks | Arrival | Old path | New path |
|---|---|---|---|---|---|
| Dense | $(67,58)$ | $0,1,57$ | rank 25 | 24,57,41,33,29,28,27,26,25 | 24,57 |
| Clipped | $(66,66)$ | $0,64,65$ | rank 1 | 0,65,33,17,9,5,3,2,1 | 0,65,64 |
| Dense | $(11,9)$ | $0,1,2,8$ | rank 4 | 6,0,3,5,4 | 6,0,2 |
| Dense | $(11,10)$ | $0,1,2,9$ | gap after 0 | 7,0,4,2,1 | 7,0,2,1 |
| Dense | $(47,37)$ | $0,24,36$ | rank 11 | 24,11 | 24,0 |

The first two examples attain the bounds. In the third the
cut changes from 5 to 6. Only rank 8 remains in both runs.
At rank 6 itself both would stop on an inactive equality
without credit. In the fourth, the rank 4 pivot moves to 2.
A smaller answer forces the next reference pivot 2 to go
left. Five records still supply the four comparisons.
The final row exchanges an interior comparison for an
endpoint comparison. Only the **sum** of comparison charges
has a general upper bound against the old sum.

The [witness generator](role_hull_examples.py) realizes the
examples in ordered breadth-first searches. Use targets
$100+2i$ for $0\le i<n$ in that order. Write $j=n-m$.
A fresh source leads to a smaller private vertex and to all
inactive targets from rank $j$ on. Its first requested
target is unreachable. The private vertex is expanded next.
It leads to a filler just below target $j$, the specified
arrival and the last target. The filler moves the cut to
$j$ without issuing credit. All targets are active in the
graph via a separate predicate. Each designated lookup
occurs in the independent Raw forward trace. This includes
the later distinct target after the changed inactive gap.

The [tests](test_role_live_hull.py) also compare a second
oracle on small alphabets. Given each input's price as a
deadline, the oracle minimizes total cost over all dominating
pivots recursively, terminating for free on any interval
without a live candidate. It checks the Pareto conclusion
and separately exercises nested masks, repeated list resets
and unequal subsequent arrivals.

## Two pre-execution forecasts

The [observer](role_mask_calls.py) adds the surviving mask
to each lookup in the frozen raw replay. It combines repeated
identical outcomes with their frequencies. Dropping the mask must
recover every earlier histogram, including its distinct direction,
mode, policy and closure. Stream and Marks count as separate
requests even when their logical histories agree. The dictionary
in [mask-calls.json.gz](../../bench/results/role-prefix-panels/mask-calls.json.gz)
shares repeated rows. Its expanded SHA-256 is
`d848baef867eff9bdb2ca5b05db067c8bb5a966f107085273dbc80367ff50954`.

The [price calculation](role_hull_profile.py) checks the projected
live suffix at every distinct sampled outcome and then applies the
original multiplicities. It uses identical inputs for both rules.
The 1,248 ordinary requests account for 779,210,832 leader lookups.
The 960 supplemental requests contribute another 8,505,894.
Sixteen of these take the unchanged wide fallback and have zero
rank comparisons. The full forecast is 2,208 requests per arm.

| Ordinary requests | [Clipped](../../bench/results/role-prefix-panels/hull-clipped.json) | [Dense](../../bench/results/role-prefix-panels/hull-forecast.json) |
|---|---:|---:|
| Original comparisons | 726,423,728 | 776,867,810 |
| Projected comparisons | 705,027,352 | 755,458,874 |
| Of which interior | 51,533,420 | 104,415,288 |
| Clamped paid comparisons | 9,118,100 | 9,106,200 |
| Forced branches, already free | 4,768,352 | 4,162,984 |
| Forced branches, newly free | 175,912 | 177,076 |
| Paid comparisons removed by early termination | 21,220,464 | 21,231,860 |
| Cuts advanced across holes | 10,755,882 | 10,756,414 |
| Ranks crossed by those advances | 23,426,698 | 23,403,078 |
| Largest saving at one lookup | 3 | 4 |

Both forecasts improve 768 ordinary requests and tie on 480.
Of 99,262 interior equalities, 72,000 already have credit.
Each projection keeps all 27,262 first hits and 6,544 inactive
equalities. All 960 supplemental requests tie, at 6,156,084
comparisons per rule. The supplements have no interior holes
in the observed search masks. Boundary totals agree with each
rule's own control on this sample. The last sharp example
shows why this is a check of these inputs only.

Dense still spends more comparisons than Clipped. Its selected
trees account for 1,670,508 of the 21,408,936 savings against
its own baseline. The rest come from projecting the fallback.
The model still charges 88,847,632 schedule codes, of which
53,053,910 select a tree. Each visited tree node also reads one
directory record. The projected rule visits 110,267,658 nodes
instead of 111,935,346, reducing modeled table reads from
760,459,708 to 750,453,580 bytes including codes. These logical
accesses do not measure cache traffic or elapsed time. They place
no cost on constructing masks, finding their extreme set bits
or testing the additional branches.

### Replay

From the repository root, Python alone checks the packaged mask
frequencies, compares both summaries and exercises the small
comparison trees. No worker output enters this replay.

```sh
r=bench/results/role-prefix-panels
python3 -B -m docs.vldb.role_mask_calls
python3 -B -m docs.vldb.role_hull_profile | cmp - "$r/hull-forecast.json"
python3 -B -m docs.vldb.role_hull_profile --clipped | cmp - "$r/hull-clipped.json"
python3 -B -m unittest docs.vldb.test_role_live_hull
```

Recomputing the observer itself requires the registered original
sorted input snapshots and Rust. Point `D` to their root as in the
[ordered search study](role-regret.md). Compare the expanded
content rather than compressed bytes across gzip versions.

```sh
python3 -B -m docs.vldb.role_mask_calls "$D" > calls.json
python3 -B -m docs.vldb.role_mask_calls --pack calls.json > masks.json.gz
gzip -dc masks.json.gz > masks.json
gzip -dc "$r/mask-calls.json.gz" | cmp - masks.json
```
