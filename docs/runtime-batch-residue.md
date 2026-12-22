# Random endpoint residues with a hidden allowance drop

One uniformly sampled residue is enough to attain the **exact
randomized minimax price** on negative instances with one fixed
posting. This holds for every finite maximum width h in the
[equal-budget reservation game](runtime-batch-cap.md), with
input fixed independently of the random seed. It also gives the
exact price for fixed probes alone with any number of fixed
postings.

At owner i, suppose every endpoint j with i < j ≤ f(i) is feasible,
where i < f(i) ≤ min(i+h,N). Intervals use exclusive ends.
The ceiling f depends on i and the fixed input only. For example
it can combine readiness with space for charged temporary heads.
Only f(i) is observed at dispatch. The **upper** bounds need no
monotonicity. Matching **lower** bounds require a domain permitting
the hidden-capacity inputs below. The upper bounds therefore also
hold for a known schedule, while those matching lower bounds may
cease to apply.

## Rule and result

```text
Sample C uniformly from 0,…,h−1 once.
At each batch start i
  j ← i + 1 + ((C − i − 1) mod h)
  if j ≤ f(i), run [i,j)
  otherwise run [i,i+1)
```

State beyond the underlying scan consists of the chosen color and
constant-size dispatch arithmetic. The important step is taking
**one** owner on a miss. Clipping to the largest feasible width
can destroy the bound.

Every batch starts one cursor per owner. Each turn seeks all fixed
postings at the minimum current key x and advances affected primary
cursors to g(x), the largest fixed successor including equality.
There is no support, so g(x) > x. An infinite successor ends
the batch without charging those final advances. Owner startup and
each charged movement cost one. Let p ≥ 0 be the total cost of all
fixed probes per turn, paid even on the final infinite gap.

With one fixed posting, the supremum of expected learner cost
divided by offline optimal cost is

```text
Dₕ(m) = (m−1)(2h−m) / (2h)
Rₕ(p) = max_{1≤m≤h} 1 + p Dₕ(m)/(p+m).
```

No randomized causal policy improves this value. The same statement
holds for any number of fixed postings when, for every pair of
primary keys x ≤ y < g(x), we have g(y) = g(x). This includes
coincident fixed postings. We call this condition constant successor
within each gap. With arbitrary fixed postings the exact ratio for
**fixed charges alone** is 1+max Dₕ(m) = (h+1)/2, excluding the
vacuous all-zero denominator. For that ratio no condition on g
beyond the original monotonicity is needed.

For p > 0 the sign of the derivative of the maximand in m is the
sign of p(2h+1)+2h−2pm−m². Clip the floor and ceiling of
√((p+1)(p+2h))−p to [1,h] and compare the two integer prices.
For p = 0 every m ties. At h = 16 and p = 1 the unique maximizer
is m = 7 and the ratio is 203/128. The deterministic equal-budget
price at unit charges is 32/17.

## Why the endpoint matters

Fix any feasible comparison batch T = [t,t+w). For each q from 2
to w, the color (t+q) mod h forces the learner batch containing
t to **end exactly at t+q**. Indeed, if this batch starts at t,
that endpoint is feasible. If it starts earlier it covers at least
two owners, so it must end with the sampled residue. Its endpoint
lies in [t+1,t+h−1]. The named endpoint is the only candidate of
that residue, with q = h making this earlier start impossible.
No property of future f values was used.

Consider m participating owner positions of T, in increasing order.
Position ℓ ends by t+w−m+ℓ. For ℓ ≥ 2 at least m−ℓ+1 distinct
colors place the first ℓ positions together. Each position after
the first can introduce at most one new learner batch, and only
when the prefix through that position is split. The expected excess
over one occupied batch is therefore at most

```text
Σ_{ℓ=2}^m [1−(m−ℓ+1)/h] = Dₕ(m).
```

This argument uses a single common color. Correlations across
comparison batches and across repeated gaps are unrestricted.

## Charging probes and primary movement

Assign a learner trigger to a minimizing owner, and then to the
comparison gap covering that owner’s triggering key. Every participating
owner has at least one primary key inside the comparison interval.
The owner’s keys are sorted, and the negative comparison scan
covers each key exactly once, including any infinite last interval.
If the learner trigger x belongs to [u,g(u)), then g(x) ≥ g(u).
Its own batch cannot trigger there again. Thus each participating
learner batch contributes at most one fixed turn to the comparison
gap. The expectation above bounds its total by 1+Dₕ(m), with
no restriction on the fixed postings. Maximizing over m gives the
fixed-only claim.

For the combined price, consider constant successor within each
gap. Each distinct value of g on the primary keys defines a
consecutive class. Indeed g is monotone, and starting at any
primary key x the remainder of its class ends exactly before the
first primary key ≥ g(x). No key of the class can reach g(x) or
higher since every primary key is a miss. A batch therefore pays
one turn per occupied class, one advance per occupied owner in
each finite class, and one startup per owner. Each owner’s
primary bill is independent of grouping. With one fixed posting,
successors are automatically constant before the next hit.

The comparison pays p+m for a finite gap with m owners. For an
infinite final gap attach those m owners’ startup charges instead.
Each such owner can be attached once only. The expected extra is
at most pDₕ(m) on that gap. Unattached startups are equal under
both schedules. Summing over the optimum partition gives Rₕ(p).

## Sharpness even against adaptive policies

Use the [sparse jump family](runtime-batch-cap.md#a-sparse-hidden-jump-against-randomized-policies).
For completeness, take M+h−1 owners ready, with ⌈h/2⌉ more
to discover. Each costs 16 bytes, each head costs eight, and the
budget covers exactly the final N retained owners. A uniform t
from 0,…,M−1 exposes the remaining owners *after* the batch
containing t has committed. Thus the comparison can take [t,t+h)
and only singletons fit afterward. Give its last m owners the
same q even keys. Give every fixed posting the successive odd keys.
Every other primary posting is empty. There is no support, every
gap is finite, and the optimum pays N+q(p+m).

Fix the learner’s random seed. Its behavior through the batch
containing t agrees with the corresponding prefix of the history
with empty owners and no jump. This is true even when it adapts
to all previous observations or knows the fixed lists. If r is
the number of owners from t through the end of the committed
batch, inclusive, the learner pays q p min(m−1,h−r) extra.
Over any full pre-jump batch of width b ≤ h the potential t’s
give all values of r from 1 to b. The mean of this decreasing
function is at least the mean at b = h, namely Dₕ(m) before
the factor qp. Omitting at most h−1 positions in the last
truncated batch leaves expected excess at least

```text
q p Dₕ(m) (1−(h−1)/M).
```

Average over seeds. Since the optimum is identical across t, at
least one fixed input has that much expected excess. Let M grow
and q/M grow. This gives every m in the claimed formula. For
fixed probes alone divide by qp with p positive and choose m = h.
The comparison uses the same dispatch restrictions in both proofs.

## Adverse controls

For h = 3 and feasible endpoints beginning (2,4,3,4), put the
comparison batch at [1,4) with all three owners active. In phase
zero, clipping first takes two owners and splits all three active
owners. A scalar fallback first takes one owner then takes through
endpoint three, keeping two active owners together. The other
phases have zero and two cuts inside the comparison batch. Across
the three phases the clipped rule incurs four excess turns per
pulse and the registered rule incurs three. This prefix is realizable
with six owners, readiness (2,4,6,6,6,6), 16-byte owners, eight-byte
heads and a budget of 96 bytes.

The alternating-posting control can violate movement invariance.
A turn triggered just before the current minimum of an owner can
move that owner to a shorter successor, forcing a later second
advance. Finally, [hidden positive examples](runtime-batch.md#early-witnesses-make-static-guarantees-impossible)
with two ready owners and one fixed posting can make a singleton
first owner find support immediately while a merged batch must
exhaust an arbitrarily long prefix on the other owner. Residue
selection at h = 2 merges with probability one half. Its expected
ratio is therefore unbounded even though the negative price is
only 7/6. The reverse construction defeats always splitting.

## Evidence and limitations

The [plan](runtime-batch-residue-plan.md) was frozen at
`0e3c8a5d0e2fd956c43f47a45fdc95c690128e48`. The
[rule](../bench/vldb/component_flow/batch_residue.py),
[checks](../bench/vldb/component_flow/batch_residue_checks.py)
and [scan inputs](../bench/vldb/component_flow/batch_residue_cases.py)
at `6b207532275a2882ffe098254653c41a4b7fb648` produced the
[ordered trace](../bench/results/runtime-accounting/flow/batch-residue.jsonl.gz)
and [summary](../bench/results/runtime-accounting/flow/batch-residue-summary.json).
The decompressed SHA-256 is
`50732607dbdf28505e007fc321aee6da2f4053f4e3c219d8a6612d0f560eefa1`.

For all 16,699 interval profiles up to seven owners the replay
checked 265,816 comparison intervals and 293,300 forced endpoints.
It verified the expected excess on 1,650,540 nonempty participant
subsets, with 760,872 equalities. The clipped control exceeded
the bound on 11,043 subsets across 2,653 profiles. A separate
arithmetic replay checks 768 width and tariff choices.

| Registered inputs | Count | Lower than saturation | Tied | Higher |
|---|---:|---:|---:|---:|
| Hidden jumps | 4,544 | 2,368 | 784 | 1,392 |
| Short initial readiness | 7 | 7 | 0 | 0 |
| Shifted unequal successors | 64 | 20 | 1 | 43 |
| Early support | 8 | 4 | 0 | 4 |

Each comparison uses the exact mean over residues. The clipped
control ties all 4,544 hidden jumps, loses on every short-readiness
case and wins on 56 of the 64 shifted inputs. In the shifted
controls, 320 color bills change primary charge relative to the
offline optimum. The largest observed early-support ratio is
133/4, on 128 hidden positions. Altogether 79,457 bills are
cross-checked by direct scans, including every optimum. None of
these synthetic counts estimates how often a dynamic capacity drop
occurs, or measures an engine runtime. Randomization for general
k with variable successors and both classes charged remains open.

```sh
python3 -B -m unittest bench.vldb.component_flow.test_batch_residue
python3 -B -m bench.vldb.component_flow.batch_residue_receipts replay
```

To produce a separate archive, use `write` and a fresh directory
instead of `replay`.
