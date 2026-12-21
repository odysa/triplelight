# Searching only the unresolved direct owners

Skipping aliases leaves 778,468,736 failed demand lookups in the
ordinary [leader forecast](role-leaders.md). We price four ways
to exploit the increasing delivery order within one adjacency
list. This is a comparison model on that same tape. The first two
ways use no extra per-cursor information. The last two need a small
position that survives pauses in the current list.

```text
Before   positive class minimum -> lookup in demand map -> update two masks
After    positive class minimum -> compare two extrema
                                  -> answer outside, endpoint or empty gap
                                  -> search strict interior otherwise
                                -> update two masks, same charges and order
```

## Which ranks can still change the answer?

Use the [guarded product](role-guard-forecast.md) including the
original selection order, promotions and actual diagonal mass.
Count all demanded owner classes, including the empty one, toward
the 128-rank admission rule on each shore. Wider requests retain
the [hash policy](role-fold.md). A nonempty forward delivery has
a direct incoming class. The reverse statement uses the outgoing
class. Thus the sorted search array needs only the demanded
nonempty owners, each keyed by its minimum ID. Raw uses the IDs
themselves. In this note $m$ denotes the number of such keys
for one direction. Map ranks back to original factor ordinals
for accounting. A rank permutation never changes a payer or
the order in which a cursor is advanced.

Advance the cut on **every** delivered literal, even on an alias
or a key outside the array. Keep all discovery, meeting and
last-use actions. Register each class once, at its first positive
minimum. Neither the root seed nor a star identity registers it.
Let $S$ be the union of the previous-list and current-list masks
from the [packed rule](role-popcount.md), and $A$ all $m$ active
ranks. Three candidate sets suffice.

* Fixed uses $A$ and suppresses previously registered hits.
* Dynamic uses $A\setminus S$. It reuses the same $S$.
* Finger further drops every index below $p$, initially zero.
  On a positive minimum $x$ set $p$ to the next search position
  defined below. Reset $p$ to zero at the list end. Retain it
  across all interruptions. It ranges from zero through 128.

For an empty set skip both comparisons and advance the position
to $m$. Otherwise compare $x$ to the smallest candidate first.
Stop at once on equality or on a smaller key. If the largest
candidate differs, compare it next. A key between two candidates
when these are the only two has no matching rank. These outcomes
leave $p$ at the least remaining candidate above $x$ or at $m$.
Immediate successor positions after an equality are also safe,
including any already reached keys before that next candidate.

The remaining case is strict interior with at least three
candidates. Binary search the **original** array between the two
known boundaries. Include inactive interior positions and test
the reached mask on any exact result. Set $p$ to the insertion
point on a miss or one beyond the exact rank, whether active or
inactive. A fourth variant changes only this interior search,
using galloping with the same $p$ update.

**Invariant.** Every unseen candidate below $p$ has key at most
the latest processed minimum of the current list. Indeed each
update excludes only known ranks or keys at most $x$. No later
minimum in this list can equal an excluded key, since delivered
IDs strictly increase. When another list begins, the position
is reset and only $S$ can suppress registration. Consequently
all four rules add identical ranks at every step. Lookup tests
for an already registered class continue to use its cut and
selected literal. In particular a pending later literal of an
owner in $S$ can become certified after a registration **miss**.

## Comparison bounds

A shrinkage of the candidate set cannot turn an exterior,
boundary or two-key gap into a strict interior with at least
three keys. Thus the number of interior searches decreases
weakly from Fixed to Dynamic to Finger. The numbers of
**comparisons** need not obey this order. In particular finding
a new upper boundary may still require two comparisons.

Let $u$ be the number of unseen demanded keys at the start of
one list. Each Finger interior search permanently excludes its
current least candidate from that list. Once at most two remain,
no interior search is possible. The sharp bound for that list
is therefore $(u-2)_+$. It applies also to a partially served
list. For $m=u\ge3$ take keys $100,200,\ldots,100m$ and emit
$150,250,\ldots,100(m-2)+50$ from the root. Raw forward search
for the absent first target pays all $m-2$ interior searches.
Use an unrelated second predicate to keep all targets active
without revealing anything about the root list.
Three targets and $n$ judiciously spaced increasing misses in
the first gap give $n$ interior searches under Fixed and Dynamic
against one under Finger. Rescale the key range as needed.
The [tests](test_role_threshold.py) include the 128 boundary,
two lists hitting the same key and two lists missing in the same gap.

Each delivered minimum uses at most two boundary comparisons.
A binary interior search takes at most $\lceil\log_2(m-1)\rceil$
further comparisons when $m\ge3$. For galloping let $i$ be the
least current rank and $j$ the greatest. Probe offsets
$1,2,4,\ldots$ from $i$ while strictly below $j$. On equality
stop. At the first overshoot, or at $j$, search between the
two known brackets. For $\delta=p_{\rm new}-i\ge1$ this costs at
most $1+2\lceil\log_2\delta\rceil$ interior comparisons. In fact
the exponential phase through offset $2^{\lceil\log_2\delta\rceil}$
uses at most $1+\lceil\log_2\delta\rceil$ probes. The remaining
open interval holds fewer than $2^{\lceil\log_2\delta\rceil}$
keys and the binary phase fits in the remaining allowance.
The advances $\delta$ sum to at most $m$ on a single list.
By concavity of the log, $k>0$ such searches together cost
at most $3k+2k\log_2(m/k)$ interior probes.

**Scope of optimality.** Suppose only three-way comparisons of
opaque keys reveal order or equality. An increasing list of $n$
distinct arrivals must update its hit mask online at every step,
without access to any later delivery, with
$m\ge1$ previously unseen demand keys, arbitrary gaps and no prior
membership or rank index. Worst-case comparisons are of order
$n[1+\log_2(1+m/n)]$ for $n>0$. The upper bound follows from the
last display, using $k\le n$ and $k\log_2(n/k)=O(n)$.
For the lower bound, give $n$ successive keys below the least
demand key. At each step the current key could still equal that
demand key and the rest of the stream could follow above it.
At least one comparison is necessary before answering this step.
For $n\le m$, streams equal to different $n$-subsets of the
demands have different final hit masks. Ternary branching gives
another lower bound $\log_3\binom{m}{n}\ge n\log_3(m/n)$.
Together these give the claimed order. This is a worst-case
single-list bound. Cached graph metadata, hashing, numeric
IDs and batching without intermediate replies change the model.

Increasing-list intersection and exponential search have a
substantial literature, including [Demaine, López-Ortiz and
Munro](https://cs.uwaterloo.ca/~alopez-o/files/ASIUaD_2000.pdf)
and [Baeza-Yates and Salinger](https://cs.uwaterloo.ca/~ajsaling/papers/intersection_alg_app10.pdf).
The application here concerns which queries can be omitted
without perturbing the interrupted guarded search. These prices
exclude sorting the demand array, extracting the extrema,
rank-to-payer translation, mask manipulation and the traversal
itself. They do not compare an ID comparison to a hash lookup.

## A controlled implementation

Keep rank search and clock compression as separate switches.
For the first, retain the original two masks and last ID. Sort
nonempty demand keys once in each direction, keeping the original
factor order untouched. One possible representation stores two
inverse permutations of byte ordinals with 128 denoting an absent
rank. For $d\le128$ total owners including any empty class, this
uses at most $2d$ additional payload bytes per direction. Charge
the allocations, permutation setup and alignment separately.
Store both reached masks in sorted order. Direct tests translate
the original ordinal to a sorted bit. Folded scans translate each
set bit back. If exact visitation order is required, reconstruct
the encounter-order mask before walking it.

Compare Dynamic and Finger on this same representation. The
position $p$ needs one byte even at 128. Guard a shift by 128
explicitly to produce an empty suffix. Count all leader attempts,
including empty sets, and keep the number of first registrations
separate. An interior equality on a previously reached position
counts as an exact comparison but adds nothing. An exterior
decision under a reduced set need not prove that a full lookup
would have missed, so use distinct counters for these actions.
The primary Finger comparison uses binary interior search. Report
galloping separately because its aggregate ranking varies with
the input mix below.

## Removing the saved cut

Registration answers whether a class has arrived. Direct evidence
also needs a selected literal to be covered by that arrival. The
packed control saves the most recent ID. Each delayed obligation
has just one lifetime per cursor, even if its class occurs on many
lists. This gives another implementation.

Sort all selected literals strictly above their owner minimum
and give each its own slot. Let $r\le2m$ count these slots.
Keep $m$ reached bits $S$ and $r$ pending bits $P$. Both start
empty. Static data per direction translates the original
selected ordinal to an owner bit and an optional delayed slot.
For each owner keep a mask of its zero, one or two delayed slots.

1. On every positive return $x$, while $P$ is nonempty, find its
   least set slot. If that slot's literal is greater than $x$,
   stop. Otherwise clear it. Perform this even on an alias.
2. If $x$ is the minimum of a demanded owner $i$ outside $S$,
   add $i$ to $S$ and OR its delayed mask into $P$.
3. On a list end clear $P$, keeping $S$. On a direct test read
   $S_i$ and require either no delayed slot or a clear slot
   for the requested literal.

**Invariant.** A set slot identifies a selected literal whose
owner first occurred in the current list and whose threshold is
strictly above its last delivery. The first step clears exactly
the thresholds just crossed. The second adds only thresholds
strictly above $x$. No previously seen owner can reactivate them.
On a list end the first list containing each such owner has
finished, which suffices even if later aliases were filtered.
This proves the direct rule by induction. Apply the existing
identity and payer rules outside the register. The independent
Dynamic lookup uses the same reached set. If slot order differs
from demand order, leave the payment map in the latter order.

For $n>0$ deliveries, the loop makes at most $r$ successful
threshold comparisons over the whole cursor. It makes at most
$n-1$ unsuccessful comparisons since it starts empty. Each
comparison uses a constant number of word operations for at most
two 128-bit pending words. List ends clear both words directly.
These bounds omit registration itself. They also exclude the
static dictionaries and per-owner activation masks.

There is a sharp joint bound. Let $a$ count the slots actually
raised. At $a=0$ the comparison count is zero. Otherwise at most
$n+a-2$ threshold comparisons occur. If some raised slot never
crosses, at most $a-1$ successes are possible. If all cross,
the last successful event empties the pending mask. That event
cannot charge a failure and cannot be the first event. This proves
the bound in both cases. A full-member list with one late selected
alias, its leader first and unrelated fillers between attains it.

One later return can clear many slots. A stress test uses 128
target owners with two delayed literals each and forces all 256
slots live simultaneously. With Marks, 128 cross on delivered
literals and the list end discharges the other 128. The full-member
control crosses all 256 on 384 deliveries. Its first cursor uses
382 failed comparisons, reaching the joint bound. Its other
forward cursors encounter only empty lists.

The ideal register occupies $m+r$ bits. At 128 owners the
largest case needs three 128-bit words, the same byte count as
the two masks, last ID and padding on the proposed target.
When every selected literal is a leader, the pending word
disappears. Realizing smaller sizes requires selecting
physical widths and charging the metadata. There is no claim
that $m+r$ is minimum. This layout lets a direct test read
just two bits in arbitrary selection order.

## Replay

The [observer](role_threshold.rs) visits each delivered event
in the frozen selected control. A binary search with the full
array checks the active rank and insertion position on every
galloping interior probe. Both reduced sets must report precisely
the first hits they owe. Totals reconcile to the independent
[queue reconstruction](role-leaders.md) before pricing.
One line covers both Marks and Stream because they share the
same delivered events. Each contributes once to the totals.
Wide schedules contribute no threshold probes.

The [pending observer](role_pending.rs) checks direct verdicts
for the current pair on every acquired orientation after each
unfolded visit. Raised slots equal successful comparisons, slots
closed at list ends and still-open slots combined. These checks
sample query boundaries. The invariant covers intermediate cuts.
Separately, summing the final positive-set sizes of unretired
Meeting cursors predicts how many distinct per-cursor appends
the [chronological scan](role-overlap.md) makes, including on
the wide fallback. A retired root is never reopened in that scan.
The unretired oracle retains each root until the request ends,
so each final set contains exactly those first arrivals.

```sh
python3 -B -m unittest docs.vldb.test_role_threshold
python3 -B -m docs.vldb.role_threshold
python3 -B -m docs.vldb.role_threshold --table
python3 -B -m docs.vldb.role_threshold "$ROW_ROOT" > threshold.json
cmp threshold.json bench/results/role-prefix-panels/threshold.json
```

## Forecast and controls

Use 312 ordinary and 240 additional schedules per policy. Four of
each additional policy's 240 are wide fallbacks. The three interior
columns count searches after the extrema tests. Binary and Gallop
include the Finger extrema comparisons in both totals. The final
column counts inserted distinct positive literals retained by
chronological Meeting. The other policies omit the history.

| Inputs | Policy | Leaders | Fixed | Dynamic | Finger | Binary | Gallop | Appends |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Ordinary | Forward | 63,664,180 | 57,890,152 | 32,109,468 | 4,407,386 | 64,754,018 | 68,124,836 | 0 |
| Ordinary | Reverse | 635,162,772 | 595,099,244 | 296,711,526 | 10,298,760 | 561,946,970 | 565,489,952 | 0 |
| Ordinary | Paired | 66,146,502 | 61,144,604 | 43,613,720 | 5,511,410 | 82,733,558 | 82,276,218 | 0 |
| Ordinary | Meeting | 14,237,378 | 13,871,912 | 13,291,558 | 1,874,222 | 22,820,190 | 22,307,800 | 2,781,532 |
| Additional | Forward | 3,280,980 | 9,222 | 30 | 20 | 3,277,978 | 3,277,968 | 0 |
| Additional | Reverse | 810,128 | 3,172 | 3,072 | 3,072 | 29,860 | 29,860 | 0 |
| Additional | Paired | 2,409,631 | 3,190 | 3,102 | 3,092 | 1,626,361 | 1,626,351 | 0 |
| Additional | Meeting | 2,005,155 | 3,190 | 3,102 | 3,092 | 1,221,885 | 1,221,875 | 893,774 |

Among 779,210,832 ordinary minimum deliveries only 64,466 newly
register an owner. Total scalar comparisons are 4,421,423,844 for
Fixed, 2,732,363,202 for Dynamic and 732,254,736 for Finger with
binary search. Dynamic reduces this count on 936 ordinary schedules
and ties on 312. Finger reduces it again on 1,144 and ties on 104.

**Why this ordering can fail.** Take five equally spaced targets
100 through 500. Link the root to $n$ small children below 100
and to 100 itself. Each child points at 300. Keep all targets
active using unrelated edges. On Raw forward search the missing
target 200 forces exhaustion. The full interior search probes
300 first. Once 100 is seen the interior of the reduced bracket
probes 400 then 300. Even after reaching 300, the remaining
200, 400 and 500 still require an interior search and the
original array still includes 300. Dynamic loses $n$ comparisons.
Alternatively omit the edge to 100 and give each child an
additional first edge to 150. This time Dynamic retains the
original endpoints but Finger moves the lower endpoint to 200
after 150. Finger loses $n$ comparisons. The graph size can
grow arbitrarily by spacing the target IDs farther apart.

Galloping reduces the total on 384 ordinary schedules and
increases it on 864. Its 84,704,874 interior comparisons exceed
the 78,760,804 for Finger's binary search. The 96 skew schedules
account for 574,064,952 leader arrivals. Removing those schedules
flips the comparison, including extrema, to 235,663,936 against
237,051,236. On the 960 YAGO schedules alone galloping still
costs 3,401,828 against 3,038,148. These controls were chosen
for logical event coverage, without a statistical sampling claim.

The clock-free variant checks 368,108 ordinary direct verdicts
against the selection oracle at pivot boundaries. It raises
2,516 slots. Of those, 740 cross on delivery, 1,744 close at list
ends and 32 remain pending at termination. There are 12,936 failed
threshold comparisons. The largest ideal width $m+r$ is 31 bits
on ordinary axes and 128 on eligible additional axes. Across
95,146 additional checks the variant raises 530 slots and crosses
406. The direct test is distinct from the minimum lookup being
priced above. These costs exclude the shared rank arrays and the
time to build them.
