# FIFO batches of posting intersections under hidden costs

A larger batch can avoid redundant searches on fixed postings. It can
also move many primary cursors through gaps that an owner checking
alone would have crossed in one step. The two effects give different
worst cases. For a particularly narrow FIFO model, an exact
deterministic strategy can choose between the smallest and largest
legal batches using only the two capacities. For supported instances
even extensive boundary metadata cannot give a static strategy a
finite competitive ratio.

The [registration](runtime-batch-plan.md) fixes the interface, the
[relationship to earlier work](runtime-batch-plan.md#interface) and
the finite checks. This analysis is separate from the implemented
[batching policies](runtime-flow-physical.md). It uses the same
full-exposure sweep while varying partition boundaries. All numerical
results below count abstract requests. They give no physical time,
memory or completion claim.

## Model and exact oracle

There are N immutable ordered primary lists in FIFO order. All batches
share k ≥ 1 sorted fixed postings. The readiness limit F(i) is
nondecreasing and satisfies i < F(i) ≤ N at each unfinished prefix.
Write f(i) = min(i+h,F(i)), with h ≥ 1. At i one can take [i,j) for
i < j ≤ f(i). An initially empty queue with no owner needs no probes.
An all-ready input can arise immediately after a forced anchor uncovers
a fan of N owners. Such a prefix adds the same startup cost to every
schedule.

The information restriction is important. A static rule knows N, h,
k and F. It fixes its cuts before seeing any list contents or lengths,
possibly using private randomness. The comparison knows the lists.
The input is fixed independently of the random coins. Both follow
the same execution interface with no clipping, prefetched probes or
sharing of state across batches. Both perform the following steps.

1. Pay one primary seek per batch member, even on an empty list.
2. If all heads are exhausted, finish this batch. Otherwise let x
   be the minimum head. Look up the first key ≥ x in **each** fixed
   posting, charging k. Let g(x) be their maximum with infinity for
   an exhausted posting.
3. Equality g(x) = x is support and ends the whole check. An infinite
   endpoint ends only this batch, free of further primary seeks.
   A finite g(x) > x moves every head below g(x) to its owner's first
   key ≥ g(x) at one primary seek apiece. Return to step 2.

Write b(i,j) for that batch's cost and w(i,j) for its support bit.
The [oracle](../bench/vldb/component_flow/batch.py) uses the suffix
recurrence

```text
D[N] = 0
D[i] = min over i < j ≤ f(i) of b(i,j) + (0 if w(i,j) else D[j]).
```

The first batch leaves a fixed suffix when it completes without a
witness. It makes every suffix irrelevant on a witness. This proves
the recurrence by induction. There are at most Nh batch evaluations.
The recurrence itself needs O(N) costs and cut choices beyond the
batch evaluator. The verifier caches interval and identical-list
bills for repeat comparisons. Its independent checker enumerates
distinct primary keys in each batch, skipping keys before the current
boundary and counting the owners with any key in the charged interval.

For the next four sections assume empty support. The competitive ratio
is the supremum over finite inputs of expected cost divided by D[0].
Randomness applies only to the learner's partition. Unit prices include
every startup in primary cost.

## Two charges for the largest-ready rule

Let G choose the farthest feasible cut f(i) at every step. Compare
with an arbitrary feasible partition T. A T batch beginning inside a
G batch ends by the end of the next G batch because f is nondecreasing.
Thus each T batch overlaps at most two G batches.

The T sweep partitions the relevant primary keys into intervals
I = [a,g(a)), one per fixed-posting turn. An owner participates if
it has a key in I. A finite turn with d participants pays k+d.
An infinite final turn pays k. For accounting we may attach to that
turn the d startups of its participants. Each owner has only one
such startup, and each batch has at most one infinite interval.

* **Fixed probes.** Assign each G turn at x to a minimizing owner and
  that owner's T interval containing x. In a given G batch at most
  one turn can be assigned to I, since g is nondecreasing and
  g(x) ≥ g(a). At most two G batches intersect the T batch.
* **Owner movements.** Assign each G movement to the T interval
  containing its owner's old key. A trigger strictly before a can
  charge I at most once for that owner. A charged crossing leaves
  the new head strictly past a. The next trigger in I cannot leave
  a key there because its endpoint reaches at least g(a). The
  owner belongs to only one G batch. Hence at most two movements
  per finite interval-owner pair, including triggers from owners
  outside the T batch.
* **Infinity.** A local trigger in an infinite interval cannot move
  any owner. One incoming crossing and one startup fit the two
  copies of the startup attached to this participant. All unrelated
  startups can be paid once.

Thus primary and fixed charges separately are at most twice T.
The bound survives any nonnegative constant prices on the two
classes if startups and movements share the primary price.

For k = 1, every gap ends at the next key in a single fixed posting.
Its endpoint is independent of which missing primary key initiates it.
Each participating owner makes exactly the same movements in any
partition. In an interval with d participants G therefore pays at
most d+min(2,d) against d+1, including startup accounting at infinity.
The maximum ratio is 4/3. Width one permits no choice and has ratio 1.

## Exact deterministic minimax value

The singleton schedule S pays at most d(k+1) against d+k per T
interval. Each participating singleton can trigger at most once
there. At infinity it pays at most k plus its startup. Other startups
are equal. Since d ≤ h the ratio is at most h(k+1)/(h+k).
Choose the better guarantee from S and G. With unit prices, the
following are **exact** over all static deterministic partitions,
even with arbitrary monotone readiness.

| Parameters | Ratio |
|---|---:|
| h = 1 | 1 |
| k = 1 and h ≥ 2 | 4/3 |
| k ≥ 2 and h ≥ 2 | min(2, h(k+1)/(h+k)) |

### Two adverse families

In the first family d active owners all contain the q even keys
0,2,…,2q−2. All k fixed postings contain the odd successors. Other
owners have empty lists. If the d active owners appear in d different
learner batches but fit one comparison batch, the costs are
N+qd(k+1) and N+q(d+k). Taking q large gives the singleton bound at d.

For the second family suppose k ≥ 2. For r = 0,…,q−1 with q even,
lay out four increasing keys

```text
xᵣ = 4r < aᵣ = 4r+1 < yᵣ = 4r+2 < sᵣ = 4r+3.
```

The first fixed posting contains sᵣ at even r and aᵣ at odd r.
The second does the opposite. Continue both through r=q to make
the last advances finite. Any further posting duplicates one of
these. Thus g(xᵣ) = sᵣ and g(yᵣ) = sᵣ₊₁. An E owner holds xᵣ at
even r and yᵣ at odd r. An O owner does the opposite.

In a mixed batch every xᵣ triggers, and each active owner advances
q times. An all-E batch triggers at x₀ then the odd yᵣ, making
q/2+1 turns. An all-O batch starts with y₀ and makes q/2 turns.
Every active owner moves on every turn in its batch. Empty owners
pay only their startups.

### Defeating any predetermined cuts

Work on a long all-ready suffix. For h = 2 or k = 1 choose two
adjacent owners across any interior learner cut and use the first
family with d = 2. For h ≥ 3 and k ≥ 2 there are two more cases.

* If h = 3 or k ≥ 3, any interior singleton batch and its two
  immediate neighbors give three consecutive owners in distinct
  learner batches. Use d = 3. This gives 9/5 when k = 2 and
  at least 2 otherwise.
* For k = 2 and h ≥ 4, two consecutive interior singleton batches
  and their immediate neighbors give d = 4 and ratio 2.

If the applicable configuration is absent, there are arbitrarily
many nonsingleton batches. At most one singleton separates two
successive ones, after ignoring a constant number of endpoint
batches. Assign opposite colors E and O to the first and last owner
of each nonsingleton batch, alternating orientation so that colors
match across boundaries. All other lists are empty. The learner
pays q(k+2) beyond startups per mixed batch. The comparison pairs
same-color endpoints across each boundary, including any intervening
empty singleton. These pairs span at most three owners, the intervals
are disjoint, and remaining owners may run alone. The unpaired outer
endpoints cost O(q) for fixed k. As both q and the number of mixed
batches grow, the ratio approaches 2. These adversaries depend only
on the revealed deterministic cuts. They do not observe random coins.

## All-ready random phases

For F(i) = N choose the first width uniformly from 1,…,h, then cut
every h owners, truncating the final batch if necessary. Call this
rule U. Its sharp ratio is

| Parameters | Ratio of U |
|---|---:|
| h = 1 | 1 |
| k = 1 | 1+(h−1)/(3h) |
| k,h ≥ 2 | 2−min(1/h, 2k/[h(k+h−1)]) |

For k = 1, an interval with one owner never splits its fixed probe.
At d ≥ 2 the expected additional charge is at most (h−1)/h, the
chance a grid cut falls inside the comparison batch. Divide by d+1.
For a matching lower bound, put an identical pair at distance h−1
in the first family. Only one phase combines them. More generally
any partition can combine at most ⌊N/h⌋ of the N−h+1 possible
placements. An independent uniform placement followed by N growing
and q/N growing gives the same lower bound against any randomized
static rule.

For k ≥ 2 and comparison width a, one interval's expected fixed
charge is at most k(1+(a−1)/h). Each intersecting grid batch can
be charged at most once. This holds also for a trigger whose
advancement was requested by another owner. Movement charges remain
at most 2d by the previous argument. At a = h, one phase in h matches
the comparison batch exactly, paying d movements or attached startups.
Hence the ratio is at most 2−1/h there. For a < h it is at most

```text
[k(1+(a−1)/h) + 2d] / (k+d)
 = 2 − k(h−a+1) / [h(k+d)]
 ≤ 2 − 2k / [h(k+h−1)].
```

Unused startups cost one each. To see sharpness use successive
alternating homogeneous runs of a owners from the parity family.
Group each run separately in T. If a = h then one phase in h aligns,
and all other complete grid batches are mixed. If a = h−1 every
complete grid batch is mixed. Let q and the number of runs grow.
These two examples attain the two limiting prices.

For k ≥ h this is minimax over all static randomized rules. Hide a
uniform offset of runs of length a = h. More generally a learner
block of width ℓ faces a mixed run with probability min(1,(ℓ−1)/a).
Its asymptotic price per owner relative to the homogeneous comparator
is

```text
R(ℓ,a) = min(2a,a+ℓ−1)(k+ℓ) / [ℓ(k+a)].
R(ℓ,h) − R(h,h) = (h−ℓ)[k(h−1)−hℓ] / [hℓ(k+h)].
```

For 1 ≤ ℓ < h the latter difference is nonnegative if k ≥ h.
The lower bound applies to every mixture of learner widths, weighting
by their numbers of owners. At most two truncated comparator runs
and the startup terms vanish in the limit. Averaging over the
hidden offsets gives some fixed input with at least this ratio
against the offline optimum. For 2 ≤ k < h we give a sharp price
for U and leave minimax optimality open.

## What changes when discovery is gradual

### Width two retains its minimax value

At h = 2 choose either parity of adjacent pairs uniformly and
split every infeasible pair. Unavailable edges may depend on F.
Every feasible edge is chosen with probability one half. This
argument does not require independent edge decisions.

Let S be the singleton cost. A feasible pair e has combined
singleton cost cₑ and saves gₑ on merging, possibly negative.
A partition is a matching of feasible pairs. Write A for the
maximum total saving, so D[0] = S−A. By the singleton comparison,

```text
gₑ ≤ γ cₑ,    γ = k/[2(k+1)].
```

When k = 1 a merge cannot increase cost. Each primary gap is
unchanged and the fixed probes can only coalesce. Expected cost
is therefore at most S−A/2, and A ≤ S/4 gives ratio 7/6.

For k ≥ 2, gₑ ≥ −λ cₑ with λ = 1/(k+1). To see this, suppose
the two singleton scans trigger Q turns in total, of which δ
end at infinity. They pay cₑ = 2+(k+1)Q−δ. Each merged trigger
can be assigned to a singleton interval of one minimizing owner.
No interval takes two triggers, as before. Thus merging costs at
most 2+(k+2)Q. If δ > 0 save at least two on this bound. Either
the merged scan reaches infinity and waives the last two possible
advances, or no trigger can be assigned to an infinite singleton
interval and at least one turn is unused. Since δ ≤ 2, in either
case the merged cost is at most (1+λ)cₑ.

The sum of cₑ over the path's feasible edges is at most 2S by
degree. An optimal matching accounts for at least A/γ of it.
Thus the sum of savings on the remaining edges is at least
−λ(2S−A/γ), giving

```text
E[cost] ≤ (1+λ)S − (1+λ/γ)A/2.
```

Dividing by S−A gives an increasing function of A/S on [0,γ].
At γ it equals 3/2. Both k regimes have matching all-ready lower
bounds. The split-pair construction is feasible under arbitrary F.

### Width three exposes a readiness obstruction

For h ≥ 3 set N = 2m+2 and F(i) = min(N,2⌈i/2⌉+2). Readiness
can come from a two-owner fan after an anchor, with alternating
expansions adding two new owners or none. Every batch increases
⌈i/2⌉ by at most one. At least m+1 batches are necessary.

Consider m candidate triples [2i+1,2i+4) for 0 ≤ i < m. Their
**interior cut positions** are disjoint and cover every interior
position except 1. Each triple can run as one batch after a
singleton prefix schedule. Hide a uniformly chosen triple with
the q identical finite misses from the first family. All other
owners are empty. The optimum pays N+q(k+3). Every internal cut in
the active triple adds qk. Any schedule has at least m−1 interior
cuts in the covered positions. Averaging over the hidden triple
forces some fixed input with ratio at least

```text
1 + (m−1)qk / [m(N+q(k+3))].
```

Taking q/m and m large gives 1+k/(k+3). For k > 3(h−1) this
exceeds the all-ready minimax value 2−1/h. The construction allows
two cuts inside one active triple. Activating only its endpoints
would fail to charge the second cut. An exact randomized price for
general readiness at h ≥ 3 remains open.

## Early witnesses make static guarantees impossible

Now permit support. Take two ready owners and h ≥ 2. Even reveal
their lengths, their first and last m keys and **all** fixed postings.
Choose q ≥ 2 and m ≥ 1. Put the same initial and final keys on each
owner surrounding one of the length-q bodies below.

```text
P = 1,3,…,2m−1                    common prefix
L = 2m+1                         low support
H = 2m+2q+2                      high support
Q = 2m+2,2m+4,…,2m+2q            q distinct misses
S = H+q,H+q+1,…,H+q+m−1          common suffix

                             owner 0 body      owner 1 body
A   high witness first        H,…,H+q−1        Q
B   low witness second        Q                L,H,…,H+q−2
```

Each fixed posting contains L, H and the immediate successors of
all keys in P and Q. All visible information is identical. Splitting
costs (m+1)(k+1) on A. Merging costs (m+1)(k+2) on B. The other
choice in each case pays at least q(k+1), since it encounters all
q finite misses before any supported key. These are two possible
actions. The learner has the same distribution on both inputs,
so the sum of its expected costs is at least q(k+1). The sum
of the two optimum costs is at most (m+1)(2k+3). Some fixed
input therefore forces ratio at least

```text
q(k+1) / [(m+1)(2k+3)].
```

This diverges even for m = o(q). A common forced anchor adds the
same constant to both costs. The example does not restrict an
adaptive scheduler that can probe, regroup or race alternatives.
It explains why the negative-only restriction matters for any
proposal to apply an empty-support guarantee to a full query.

## Verification and adverse cases

The design was frozen at `e8ad923b932fbaba54d4b71ad53a12492a72d1d9`.
The [generator](../bench/vldb/component_flow/batch_cases.py) and
[verification code](../bench/vldb/component_flow/batch_verify.py)
at `afd08852069dd41746fc96f24276e56c235382c2` produced all
22,118 registered records. An independent second derivation matched
the complete [ordered stream](../bench/results/runtime-accounting/flow/batch.jsonl.gz)
and [summary](../bench/results/runtime-accounting/flow/batch-summary.json).
The SHA-256 of the uncompressed JSON lines was
`3570d7cf41f65d8014d3487c1b184e96c1f99ffc126df3b3ac0b0f6194b7754d`.

The 20,560 exhaustive inputs covered all ready schedules and all
owner and fixed lists over two keys for up to three owners under
the registered grid. A direct scan checked 37,520 complete candidate
partitions there. A further 3,408 partition checks covered small
readiness traps. The 45 positive games contributed 180 more direct
checks. The attacked schedule for each deterministic opponent
also had its own direct bill check. Every support bit and minimum
agreed. The 669 deterministic
opponents, 548 phase instances, 264 readiness cases, 32 limiting
price curves and 45 two-input positive games use separate grids.
These generated counts carry no distributional interpretation.

| Cases | Inputs | Largest batch vs singleton, lower / equal / higher | Uniform phase vs largest batch, lower / equal / higher |
|---|---:|---:|---:|
| Exhaustive empty | 11,424 | 3,174 / 8,250 / 0 | 212 / 6,802 / 1,586 |
| Exhaustive supported | 9,136 | 450 / 6,076 / 2,610 | 1,772 / 4,586 / 482 |
| Deterministic opponents | 669 | 527 / 61 / 81 | 248 / 6 / 415 |
| Phase instances | 548 | 454 / 54 / 40 | 340 / 1 / 207 |
| Readiness traps | 264 | 264 / 0 / 0 | Inapplicable |

For the exhaustive grid the phase columns include 8,600 empty and
6,840 supported inputs. Other readiness sequences above width two
are outside the phase rule. These comparisons use the **exact
mean cost** over phases on each eligible input. In particular a
smaller worst ratio can coexist with many individual regressions.
The finite adversaries illustrate the limits proved above. Their
observed ratios need not match the limiting values.

For the positive games, let u and v be the excess ratios of merging
on A and splitting on B, respectively. Merging with probability
v/(u+v) equalizes their costs relative to optimum at 1+uv/(u+v).
The two regret lines have opposite slopes, so this is optimal
for the pair. With q = 512, m = 4, k = 1 the value is 1054/25,
despite equal lengths and identical four-key samples at both ends.
The finite checks include zero samples and one-key interiors as
boundary variants. For q = 1 the second body's high-key range is
empty. For m = 0 no final suffix requires an infinite seek.

Recompute the protocol at the frozen source revision with `OUT`
pointing to a fresh directory. On the evidence revision `verify`
checks the archived summary and `replay` regenerates every input.

```sh
set -eo pipefail
python3 -B -m unittest bench.vldb.component_flow.test_batch
python3 -B -m bench.vldb.component_flow.batch_receipts write "$OUT"
python3 -B -m bench.vldb.component_flow.batch_receipts replay "$OUT"
python3 -B -m bench.vldb.component_flow.batch_receipts verify
python3 -B -m bench.vldb.component_flow.batch_receipts replay
```
