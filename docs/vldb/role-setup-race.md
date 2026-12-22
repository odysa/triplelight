# Interleaving one-time setup and online minimum probes

Can we bound a comparison bill even if preparation never pays for
itself? Consider a pending lookup that can build the maps for all
later lookups in its direction. The work below adapts the ordinary
two-stream race to this setting. The crucial requirement is that a
lost lookup can restore the other stream's state **without another
ID comparison**. The final section prices the conversion, scans and
ordinal writes separately. All examples use synthetic histories
independent of the earlier 46 physical inputs.

```text
Before     initialize both permutations -> every lookup in sorted ranks
After      encounter scan + incremental setup
            -> convert active registers, even midway through one lookup
            -> ordered probe + limited encounter scan
            -> either winner advances the same literal guard
```

## Contract and bound

Fix a direction, partner order, visible increasing lists and the
same admission and retirement decisions. Keep all the ordered
guard's direct-test clocks. Only a minimum arrival can register
an unseen owner. List ends, aliases and pauses remain free in
the **registration** price. An alias can still advance a direct
verdict. The $m\le128$ distinct present owners have fixed, opaque,
totally ordered keys, in encounter order. A possibly missing owner
contributes no key and cannot receive a positive hit. Fixed maps
may translate between present and original factor positions. Neither
the factor order nor a promoted payment changes.

At an arrival, one unit compares two IDs with three possible
outcomes. Let $\ell$ count such comparisons on a
[Linear](role-startup.md) scan, in encounter order, of all
owners still unseen in that cursor until first equality or the
end. Let $f$ count the original [Finger](role-threshold.md)
comparisons. Let $H$ price binary insertion of both ordinal maps
for this direction, once. It excludes the other direction.
Write $L=\sum\ell$ and $F=\sum f$ through any completed event
boundary and $h\le H$ for actual setup comparisons so far.
If $A$ counts the interleaved strategy's lookup and setup
comparisons, then at every such boundary

$$
A \le 2\min(L,h+F)\le 2\min(L,H+F).
$$

Apply independently on the two directions and sum the separate
minima. The result assumes resumable setup and lookups, no loss
or eviction of live registers, a paid index lookup revealing only
its selected comparison, and no duplicated work on retry. It
allows arbitrary interleaved cursor lifetimes and many lists per
cursor. A stop halfway through an event may retain uncommitted
scratch and resume, but the inequality is asserted after complete
events. It gives no bound on CPU time, table probes, graph work or
memory. Statistical forecasts play no role.

## Conversion invariant

Store two masks $S,Q$ per open register. In either order $S$
contains reached owners and $R=S\cap Q$ those first reached on this
list. The last delivered literal remains available for the
ordinary direct tests. An end clears $Q$ only. Ignore aliases
while updating masks, and advance the last literal on them.

Before setup completes use encounter positions. On an arriving
minimum $x$, scan all unseen owners in encounter order until a
hit or exhaustion. Stage the lower keys seen by this scan in a
temporary bit mask. On a hit add the owner to $S$ and $Q$. In
either outcome also add the lower unseen keys actually tested
to $Q$. Some untested smaller keys may be outside $Q$ after a hit.

At conversion, permute set bits of $S\cup Q$ into sorted ranks,
preserving both memberships. For every still-unseen rank strictly
below the greatest rank in $R$, set its bit in $Q$. If $R$ is
empty there is nothing to add. This restores exactly the
[ordered register](role-finger-state.md).

**Proof.** All exclusions in $Q\setminus S$ correspond to
strictly smaller keys than some minimum observed in this list.
The extra filled bits have the same property because the greatest
recent rank has arrived as a minimum. Conversely, consider the
latest completed minimum lookup. On a miss the encounter scan
tested all unseen keys, including every smaller one. On a hit
the successful owner is the largest rank in $R$, so the fill
covers every smaller untested rank. If no lookup occurred since
the last list end there are no exclusions. Arrivals are strictly
increasing, so no excluded unseen key can equal another minimum
on this list. The resulting complement of $S\cup Q$ is precisely
the next ordered candidate set. In particular a later **alias**
above a still-eligible minimum does not justify excluding it.


### Interrupted scan

Do not install uncommitted bits while spending setup comparisons.
When setup completes mid-scan, restore the previous event's
state exactly. Keep the encounter scan position and its temporary
mask of lower keys in the original order. Start Finger on the
same minimum. Never move the literal clock again for that event.
Further encounter comparisons use the new inverse map and a
second, sorted temporary mask.

* If Finger decides, discard both temporary masks.
* If Linear wins by equality, use the winning owner's rank to
  exclude all unseen smaller keys. No temporary mask needs
  translation.
* If Linear exhausts, translate each set bit of the old temporary
  mask, union with the sorted temporary mask, and add the result
  to $Q$. Linear has tested every unseen owner. Thus even a
  losing partial Finger scan resumes next time with the exact
  ordered boundary. This case also handles a last unsuccessful
  linear comparison that completes setup simultaneously.

Count and pay the same first-hit admission before installing a
new reached bit. The per-event projection to $S,R$ and the
direct clock is invariant. This preserves every folded suffix
and charge decision. The lookups used to reach them may differ.


## Paying for a switch

Before setup completes, do one encounter comparison. On equality
finish this lookup. After each other comparison advance the ordinary
binary-insertion builder by one key comparison. Retain partial
insertions across lookup boundaries. Complete the adjacent ordinal
shifts, placements and inverse writes when due and charge them
separately. A finished setup can interrupt a still-pending scan.
No key comparison is needed for an empty or singleton order.

A completed lookup before activation with $\ell$ comparisons
pays $2\ell$ on a miss and $2\ell-1$ on an issue. It advances
the builder by $\ell$ or $\ell-1$, respectively. On an issue
$f\ge1$. Thus the cost is within twice the advances plus twice
$f$ in both cases. If setup finishes in the middle after $u$
miss comparisons, this initial segment pays exactly $2u$,
entirely charged to setup on the ordered side and to the first
$u$ scan comparisons on the Linear side. Start the next rule
with zero credit, the restored ordered state and the **remaining**
Linear scan.

### After conversion

Maintain a credit $b$ per direction, initially zero. The following
analysis works for any nonnegative cap. The experiments cap it
at nine, enough for the extremal and interior comparisons on any
128-owner probe.

1. Take up to $b$ ordered comparisons. If a verdict becomes
   known, finish immediately. This also handles a free verdict.
2. Otherwise alternate one ordered comparison and one remaining
   encounter comparison, ordered first, until the first verdict.
3. With $w$ paid in these two steps and $l$ the available length
   of this encounter scan, use any available lower estimate
   $\widehat l\le l$ that keeps $b+2\widehat l-w\ge0$.
   Set the next credit to that expression capped at nine.

When the scan wins, $\widehat l=l$ is known. When the ordered probe
wins by a miss, $l$ is the population of unseen owners at this
point minus any encounter probes made before conversion. When
it wins by a hit, use the number of scans already paid in this
stage plus one. The successful owner remains unseen and no
encounter test so far saw it.

If the ordered side finishes during the initial $b$ comparisons,
then $w=f\le b$. Otherwise if it wins at its $d$th post-credit
comparison, $w=b+2d-1\le2f$ and the scan length is at least $d$.
If Linear wins after $l$ comparisons, then $w=b+2l$ and Finger
had already made $b+l$ comparisons without concluding. Hence
$w\le2f$ in every case. The estimates above keep the balance
nonnegative. Summing $w+b_{\rm next}-b\le2l$ telescopes, and
summing the other side charges only actual setup comparisons
and the ordinary ordered probes. This proves the displayed bound.

Two keys 2, 4 and one arriving unrelated minimum 5 attain the
factor two against Linear for this rule. The first encounter miss
completes setup. One paid ordered comparison loses to the last
Linear comparison. This costs four against two, including the
one comparison for setup. No universal lower bound for all
strategies is asserted.


## Bookkeeping, movement and cut stress

The [simulation](role_setup_race.py) uses immutable owner keys.
No key moves. Two byte maps per present owner hold the sorted
permutation and inverse. During preparation the builder retains
the occupied prefix length and current binary interval. The
single credit value and readiness belong to the direction.
A partial insertion has no visible sorted readers. Every
comparison uses the same midpoint and every insertion shifts
exactly the corresponding inversions. A completed preparation
therefore writes $2m+\mathrm{inv}$ bytes including the final
inverse. It reads $\mathrm{inv}$ ordinal bytes for shifting,
$H$ during binary search and $m$ for inverse construction.
These counts exclude initializing storage and any intermediate
values held in registers.

For a fixed physical width $w\in\{16,32,64,128\}$ at least $m$,
the live cursor keeps two words of $w$ bits and the previous
literal. The in-flight lookup additionally needs old and new
lower-key temporaries plus probe and insertion positions.
At most one lookup runs at a time here. Preserving many suspended
lookups would require billing these fields per suspension. The
simulation counts one header visit on every open cursor at
activation. On each nonempty one it rewrites both words, $w/4$
bytes. It never charges an unopened or retired header for this
conversion.

**Sparse inverse reads.** Iterate the set bits of the union $S\cup Q$.
Each can be charged to a pre-activation Linear comparison in the
same cursor. Reaching a bit requires equality. A skipped bit
requires an earlier explicit smaller-key comparison. These
comparisons belong to completed lookups. Every inverse read for
a pending mask instead corresponds to its own earlier Linear
comparison in the interrupted lookup. Thus the total of the
two remapping terms is bounded by the number of pre-activation
Linear comparisons. Zero headers can still cost visits. An
ordered loss cannot force a second conversion or the repetition
of an earlier ID comparison just to rebuild $Q$.

**Tight interrupted mask.** With ordered keys $2,4,6,8$, send
2, 4, 6, list end and 9 to one cursor. It has already certified
the first three keys and just excluded the fourth. One of the
four setup comparisons is paid. Send 10 to a new cursor. Its
first three misses finish setup. The next ordered comparison
loses to its last Linear miss. There are four permanent inverse
reads and three pending inverse reads, exactly the seven
pre-activation Linear comparisons. The losing side's one
probe is paid. The new cursor now has no candidates left in
that list. The [audit](role_setup_checks.py) also checks this
state directly.

**Large activation.** Take 128 owners in encounter order
$64,\ldots,127,0,\ldots,63$ plus a common offset of 1,000.
Open 128 cursors. Give each the first 64 encountered keys
as an increasing list prefix. All issue immediately on the
first Linear test. No setup comparison is paid. Open one more
cursor and deliver six increasing unrelated minima below
1,000. The sixth miss completes setup and triggers conversion.
The other cursors have no candidates left in these lists.
The first half of the sorted ranks was never tested there.
The fill below the latest recent rank is essential.

| Quantity at this prefix | Price |
|---|---:|
| Registration comparisons, actual | 9,573 |
| Linear comparisons alone | 8,960 |
| Finger including binary setup | 9,144 |
| Insertion comparisons, subset of actual | 690 |
| Order and inverse bytes written | 4,352 |
| Ordinal bytes read during shifts | 4,096 |
| Ordinal bytes read during search and inverse construction | 818 |
| Headers visited at conversion | 129 |
| Inverse bytes read to remap | 8,192 |
| Register bytes rewritten | 4,096 |

All register remapping above occurs at **one** minimum. At a
fixed width, adding more of the first kind of cursor scales
this burst without increasing the insertion cost. A direct loop
over all encounter slots would perform 266,930 membership checks
before conversion. Using the low bit of the encounter unseen
suffix performs 8,882 extractions instead.

## When switching makes an index scan quadratic

After conversion the two masks use sorted positions. A backup
encounter scan can test each old index in order by reading its
inverse byte and inspecting $S$. Its first **key comparison**
can now follow many membership checks.

Take $m$ owners in encounter order $1,\ldots,m-2,0,m-1$,
again offset by 1,000. First activate the map on a separate
cursor with small misses. Retire that cursor. On a fresh cursor
deliver one intended interior key per list, in encounter order,
ending the list after each key. The minimum and maximum ranks
remain eligible. Each ordered probe requires at least three
comparisons, but Linear finds its first unseen owner immediately.
After at most nine initial paid advantages, the credit runs out.
Every remaining lookup pays a first ordered comparison and then
the successful Linear comparison. Starting each scan at encounter
position zero takes $\Theta(m^2)$ membership tests over this
suffix. This scaling statement uses the same rule at growing
width and fixed credit cap. The executable exercises up to 128.
A saved first-unseen position could fix this particular example
but would require its own update and storage rule.

### Shared bit slices

The second variant stores the encounter ordinal as a
[bit-sliced index](https://courses.cs.duke.edu/courses/spring03/cps216/papers/oneil-quass-1997.pdf#page=4)
over sorted ranks. It specializes the top-one selection of
[Rinfret, O'Neil and O'Neil, Algorithm 4.1](https://sigmodrecord.org/publications/sigmodRecord/0106/pdfs/Bit-Sliced%20Index%20Arithmetic.pdf#page=6)
to a minimum by preferring zeros. Put $d=\lceil\log_2 m\rceil$
for $m>0$ and zero for no owners. Use one $w$-bit mask per digit.
No extra per-cursor bit is needed.

Given currently unseen candidates, start at the high digit.
Intersect with its zeros when nonempty, otherwise keep the
remaining set. Repeat down to the last digit. Induction on the
digit prefix selects exactly the least encounter ordinal. This
leaves one rank because the ordinals are a permutation. Remove
it from the temporary scan set after its comparison. If setup
interrupted a scan, first restrict to ordinals at or after the
next position by a single high-to-low comparison of the slices
against that position. In this comparison preserve the already
greater ranks and refine only the still equal ranks.

Each post-activation Linear comparison now costs at most $d$
digit tests and one order byte read. The interrupted position
adds at most $d$ further digit tests once. The shared payload
is $dw/8$ bytes per prepared direction. The implementation
reads $m$ ordinal bytes to populate $md$ bits. It also needs
temporary words for candidate filtering. At 128 owners setup
costs a separate 112 bytes and 896 digit placements.

On the suffix just described, the 126 new issues cost 261 ID
comparisons, 136 ordered and 125 Linear. Of the ordered
comparisons, 127 are on losing probes. This suffix **begins
with nine units of credit**, so its charge can exceed twice
126. The guarantee holds on prefixes from the start.
The original implementation uses 8,000 membership tests and
8,000 inverse-byte reads. The bit-sliced one uses 875 digit
tests and 125 order-byte reads. Loading a 16-byte word for
each digit test would touch 14,000 logical bytes before ordinal
loads. Cache residency and elapsed time are unmeasured.

## Scope and checks

Interleaving paid computations is a standard strategy. Related
query work includes [partial execution of plan bouquets](https://dsl.cds.iisc.ac.in/~course/DBMS/papers/plan_bouquet.pdf).
Here both methods serve the same stream of direct-registration
calls. The setup can benefit every remaining call, while
conversion must preserve every pending rank and literal.
The comparison proof depends on that restoration. It cannot
substitute for a bound on all order accesses.

The independent checker recomputes both comparators from raw
arrival histories at every boundary. It checks both prefix
inequalities, the recovered candidate set, direct status,
inverse charges, comparison and movement prices, and the
identity of the sorted permutation. The [tests](test_role_setup_race.py)
exercise every pair of small lists and every key order through
three owners, all bit-sliced successors through five owners,
and seeded interleavings with retirement, alias arrivals and
different credit caps. All reported counts are synthetic
Python simulations. No access to the database is required.

```sh
python3 -B -m unittest docs.vldb.test_role_setup_race
python3 -B -m docs.vldb.role_setup_checks
```
