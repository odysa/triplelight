# When a one-comparison low key becomes impossible

The [live projection](role-live-hull.md) prices an immutable decision
tree on the surviving owner ranks. Its low-to-high median baseline
(Clipped) can violate the Finger allowance at one surprisingly deep
leaf even with just nine ranks. Dense protects that leaf, but sometimes
a later visit has already issued enough ranks that the protection is
unnecessary. Here we decide whether to bypass the table **before**
inspecting the incoming ID. The test needs only the existing live
bits and two spans.

```text
before   spans -> Dense code or implicit Clipped -> live projection
after    wide span -> same
         small span -> forced low penalty? -> yes -> same
                                           -> no  -> projected Clipped directly
```

The criterion is exact for the first-key objective below. It saves
comparisons in aggregate against projected Dense on the registered
panels. It loses against that rule on 212 ordinary requests and
still costs more in aggregate than projected Clipped.

## Model

As in the [two reference budgets](role-regret.md), let $D(x)$
and $F(x)$ be the costs of Dynamic and Finger on the same incoming
leader. Require $T(x)\le\min(D(x),F(x)+2)$ **for every input**
at that cut. A valid search returns the rank to issue, if any, and
the remaining live suffix immediately. It cannot inspect future
leaders. It sees the ordered physical ranks, the mask and no
prior comparisons with this new ID. Its only ID operation compares
the incoming ID with one physical key of the current suffix and
returns less, equal or greater. Every gap and every physical equality in the interval,
including inactive ones, must be supported. This excludes arithmetic
on ID differences, independent membership indexes, knowledge that
a particular gap is empty and richer state correlating successive
values. A previous strict lower cut remains available as usual.

Write $n$ for the physical width of the unseen hull and $m$ for the
physical width after restricting to the current ordered suffix.
Number the latter $0,\ldots,m-1$. The live mask $V$ has both
endpoints set. Test the following only with at least three candidates
and $3\le m\le n\le16$. If there are fewer candidates use Finger's
short rule. If $n>16$ keep projected Dense including its Clipped
fallback. Above 128 owners on either shore the earlier hash fallback
is unchanged. Width is independent of the number of set bits.

## Which masks force the penalty?

Let $k=\lfloor m/2\rfloor$. With these 105 span pairs, unprojected
Clipped exceeds a deadline only at equality to rank $k$, only for
the rows below. The first two tests there are 0 and $m-1$. The
four interior pivots are relative to $k$.

| $n$ | $m$ | Interior route, offsets from $k$ | Side requiring two marks | Near offsets |
|---|---|---|---|---|
| 11, 12 | 9, 10 | −1, +2, +1, 0 | upper | +1 |
| 13, 14 | 11, 12 | −1, +2, +1, 0 | upper | +1 |
| 15, 16 | 9, 10 | −3, +1, −1, 0 | lower | −1, −2 |
| 15, 16 | 13, 14 | −1, +3, +1, 0 | upper | +1, +2 |

This small table can be checked by taking upper midpoints recursively
in $[1+m-n,m-1)$ for Clipped, skipping pivots at or below zero,
and in $[1,m-1)$ for Finger. Dynamic uses the first interval but
checks the physical low $m-n$ instead of 0, with no skipped pivot.
For a gap between two keys the search price is the larger of the
neighboring equality prices. A lookup below 0 after dropping a
prefix still exceeds the old low by strict order. At least three
Dynamic tests are needed then. Compare all $2m+1$ outcomes as in
the [finite check](role_leaf_check.py). In the table the exceptional
equality costs six for Dynamic and Clipped and three for Finger.
Each of the three proper interior ancestor equalities is due under
Dynamic at its respective depth 3, 4 or 5.

**Rule.** Use projected Dense exactly if a table row applies, $k$
is live, at least one live interior rank lies on each side of $k$,
and on the indicated side at least two live interior ranks remain,
including at least one listed near offset. The endpoints 0 and
$m-1$ never count as interior marks. Otherwise bypass even the
schedule code and run projected Clipped. These tests reduce to
intersections and a test $b\mathbin{\&}(b-1)\ne0$ for a nonzero
mask $b$. Shift the live bits to relative rank 0 before applying
the masks. The [predicate](role_leaf.py) never consults the query value.


## Why this is the exact first-key obstruction

**Lemma.** Fix a singleton leaf $k$ of the original interior search.
A projected query equal to $k$ pays the entire original path exactly
when $k$ is live and the following two assignments exist. Take
the proper lower ancestors $u_1<\cdots<u_s<k$, append $u_{s+1}=k$
and set $u_0=0$. Assign strictly increasing live ranks $x_j$
satisfying $u_{j-1}<x_j<u_{j+1}$ to $j=1,\ldots,s$. Reflect ranks
to apply the same condition above $k$.

**Proof.** To pay for the last singleton, $k$ must be live. As long
as this live rank remains possible, an upper comparison continuing
toward $k$ cannot remove any candidate below it. Thus consider
the lower side alone, retaining the original order. At pivot $u_j$
take the least surviving lower mark $x_j$. If absent, the projected
test either skips this node or reaches $k$ early. Otherwise, provided
the old pivot was not forced, the test is at
$\max(u_j,x_j)$. For the next lower comparison to be paid, that
maximum must be strictly below $u_{j+1}$. The next mark must be
strictly above both $u_j$ and $x_j$. This is the greedy assignment
for the stated open intervals. Taking the earliest eligible mark
leaves every later assignment at least as feasible. Reflecting the
other side and interleaving gives the full path exactly. This
argument concerns singleton leaves. An internal equality can cost
a comparison even at an inactive rank.

For a two-mark side in the table, the nearer mark must lie strictly
between $k$ and the farther ancestor. The second must be a distinct
mark on that side. On the one-mark side any interior mark suffices.
Thus the predicate detects exactly the cases where projected Clipped
still costs six. Everywhere else Clipped meets the budgets because
projection can only remove comparisons.

**Theorem.** Among all deterministic comparison rules in this model
meeting both budgets, the least possible cost at equality to rank 0
is two on the detected masks and one on every other mask through
$n=16$. The same minima apply to the lower exterior gap.

**Proof.** A single comparison deciding either of these outcomes
must compare with rank 0 first. Any other pivot leaves low equality
indistinguishable from a lower miss. Having spent that comparison,
the rule must compare with $m-1$ next on the greater branch. Dynamic
decides high equality in two comparisons, and a different second pivot
cannot separate that live equality from a higher miss.

Assume a detected mask and follow the input equal to $k$. At each of
the three proper interior ancestors, inductively the alternative
rule's possible values on this branch contain the entire feasible
interval of the projected Clipped search. Consider the next old
pivot $i$ and projected pivot $q$. The full-path lemma ensures
that the test is paid and $q\ne k$. The order outcome toward $k$
must therefore continue on the same side of both $i$ and $q$.
The old equality at $i$ must be answered by this very comparison
under its Dynamic deadline.

If $i=q$ is live, testing it is compulsory to distinguish its
equality from a gap. If $i=q$ is inactive between live extremes,
any other pivot leaves that equality on the same branch as a live
candidate on one side. If $i<q$ then $q$ is the least remaining
live rank. The test must be somewhere in $[i,q]$ to separate
equality at $i$ from equality at $q$. A pivot outside that interval
leaves both on the same branch. The case $i>q$ is symmetric.
Consequently no valid alternative can cut away more of the current
interval on the branch toward $k$ than projected Clipped does.
This proves the induction, including when the alternative tests
an inactive rank.

After five tests the live equality at $k$ still has to be
distinguished from an adjacent gap. A sixth test exceeds Finger's
allowance of five. This excludes every low-first tree on these
masks. Projected Dense meets the deadlines and pays exactly two for
low equality and the lower exterior gap on all the detected masks.
Projected Clipped attains one elsewhere. The reference projection's
synchronization proof still applies after switching, including
different next targets and numerical cuts within inactive gaps.

The independent [interval solver](role_leaf.py) allows **any**
physical pivot. In an interval with no live candidate it stops.
Otherwise if any possible key or gap is already due it rejects
the state. It accepts if some pivot leaves two feasible open
children after one comparison. The equality branch is immediately
known. Under a forced first comparison with the low key, this
solver rejects precisely the same 5,108 of 16,880 masks on the
16 critical spans. The other spans follow from their original
budgets. The [check](../../bench/results/role-prefix-panels/leaf-check.json)
covers 453,776 key and gap outcomes on those 16 spans.


## Priced consequences

This objective does not minimize total comparisons. On $(n,m)=(11,9)$
with live ranks $\{0,1,8\}$, projected Dense tests rank 6 immediately.
An arrival equal to that inactive rank finishes after one comparison.
The rule above uses projected Clipped and tests 0, 8 and 1. Its cut
8 and Dense's cut 7 both leave only rank 8. On equality to rank 0
the comparison counts reverse from two to one.

The [forecast](../../bench/results/role-prefix-panels/leaf-forecast.json)
uses the earlier 46-input [leader histories](role-live-hull.md)
with the same per-request multiplicities. Counts below cover
779,210,832 lookups from the 1,248 ordinary requests. No worker
observations of this switch enter the prices.

| Logical charge | Projected Clipped | Projected Dense | First-key rule |
|---|---:|---:|---:|
| ID comparisons | 705,027,352 | 755,458,874 | 734,649,184 |
| Of which interior | 51,533,420 | 104,415,288 | 82,670,396 |
| Schedule code reads | 0 | 88,847,632 | 31,230,678 |
| Directory and node pairs | 0 | 110,267,658 | 65,354,842 |
| Table bytes read, with repetition | 0 | 750,453,580 | 423,359,730 |

Of 53,053,910 arrivals on critical spans, 21,823,232 switch back
to projected Clipped. The other 31,230,678 require the extra
first-key comparison. The projected Dense comparison count falls
by 20,809,690 overall, yet 64,308 individual arrivals become
dearer. At request granularity 244 improve, 212 regress and 792
tie. Against projected Clipped the new rule spends **29,621,832
more comparisons** overall, with 300 requests cheaper, 822 dearer
and 126 tied. The 960 supplemental requests tie on all three
rules at 6,156,084 comparisons. Sixteen of these use the unchanged
wide fallback and contribute no rank comparisons.

The new rule uses the same Dense payload. Only 187 distinct
table bytes are requested on this panel. A code costs one byte,
each directory record and node three bytes apiece. Forced branches
still read a node on the table path. The byte totals measure logical
accesses and cannot predict cache misses. They omit the extra
branch and mask operations needed to detect the leaf. This is
a pre-execution comparison forecast on previously observed masks,
without a timing or general workload claim.

### Replay

```sh
r=bench/results/role-prefix-panels
python3 -B -m docs.vldb.role_leaf_check | cmp - "$r/leaf-check.json"
python3 -B -m docs.vldb.role_leaf_profile | cmp - "$r/leaf-forecast.json"
python3 -B -m unittest docs.vldb.test_role_leaf
```
