# Pricing hidden sharing with startup allocations

In the [hidden matching game](crj-lifetime-pairing.md), add the
[first-visit allocations and retention](crj-lifetime-matching.md)
from the nominal head-pair study. Two things change.

1. The exact deterministic cost of committing to an order can
   still be computed from full sharing and at most one extra
   optimization per ticket.
2. A policy allowed to switch direction inside an unfinished
   strip can now improve on **every** fixed order. This can
   happen at the nominal proof prices, though we find no such
   gain on the four archived permutations.

```mermaid
flowchart LR
    subgraph Before
        A[All hidden sharing assignments] --> B[Compare candidate orders]
    end
    subgraph After
        C[Full sharing optimum] --> D[Check expensive openings]
        D --> E[Single failure optima]
        E --> F[Adjust prices]
        F --> G[Robust fixed order]
        C --> H[Small independent decision game]
        H --> I[Can switching mid-strip help?]
    end
```

## Price of a fixed order

The [multiple-pair extension](crj-lifetime-regret.md) permits
arbitrary charged cells and distinguishes additive from relative
guarantees when the ticket amounts differ.

Take an ordered `n×n` product with a public matching. Each
endpoint pays `s≥0` on its first visit and retains `0≤r≤s` on
retirement. Each matching cell either activates one shared
ticket of price `p>0` or one such ticket for each endpoint.
The shared ticket expires when both endpoints retire. Separate
tickets expire at their own endpoints. Include an optional
constant `F≥0` in every price. All other visits have no extra
cost. The matching labels are the column indices. The hidden
set `S` consists of the labels with **separate** tickets.

Compare to the optimal peak on the *same* hidden input.
Optimize either additive regret (price minus optimum) or the
ratio to optimum. We first commit to an order before any
outcomes. Release words suffice, as their
[projection and expansion](crj-lifetime-shared.md#release-prices)
work simultaneously for all inputs.

For a fixed word let `B` be its price under full sharing and
`b_j` the trial price then on the first release of either
endpoint of label `j`. At all settled prefixes a label costs
`p` exactly when one endpoint has retired, independently of
sharing. The first release move alone pays the extra `p` for
a split. Each move opens at most one label. Thus the price
on `S` is

```text
max( B, max_{j∈S} (b_j+p) ).
```

Write `A` for the optimum with full sharing and `A_j` for
the optimum when only `j` is split. Always `A≤A_j≤A+p`.
If a worst trial uses no split, full sharing attains at least
as bad a comparison. Otherwise keep just that split. Its trial
price stays the same and the comparator can only get cheaper.
So the exact worst additive and relative prices are

```text
max( B−A, max_j (b_j+p−A_j) )
max( B/A, max_j (b_j+p)/A_j ).
```

This lower bound also applies to **adaptive whole-strip**
policies. On the full-sharing execution take the word of actual
retirements. For any label `j`, changing only its flag cannot
change any decision before its visit. The committed strip
containing that visit retires a first endpoint of `j` before
any further choice. Even if that strip is the forced tail,
its order is fixed. Therefore at the projected trial for that
retirement the physical peak has paid at least `b_j+p`. This
argument requires committing to all remaining partners in the
chosen strip.

## Optimizing with adjusted prices

For each label choose a premium `0≤e_j≤p`. Give it a shared part
of size `p−e_j` and a private part of size `e_j` per endpoint.
The resulting word peak is `max(B,max_j (b_j+e_j))`. Use the
[shared allocation solver](crj-lifetime-shared.md) on these
adjusted prices.

* For regret set `e_j=p+A−A_j` and subtract `A` from the
  new optimum.
* For a target ratio `ρ≥1` set
  `e_j=max(0,p−ρ(A_j−A))`. Test whether the adjusted peak
  can be at most `ρA`. Replacing a negative premium by zero
  preserves this test because `B≥b_j`. Scale all prices and
  the limit by the denominator for an integer test.

For integer inputs put `U=max_j A_j`. A full-sharing optimum
never loses a factor above two since its peak is at least `p`.
Search `[1,2]` in steps of `1/(U²+1)` by bisection. Distinct
attainable worst ratios differ by at least `1/U²`, so a word
at the smallest successful grid value is exactly optimal.
Replay it to recover the exact rational value.

Only run an extra optimization for `j` if no already known
full-sharing optimum has `b_j+p≤A`. Any such witness certifies
`A_j=A`. The [program](../bench/vldb/crj/rectangle_proof/lifetime_scenarios.py)
checks the returned optimum and both alternating orders if
optimal. For `k≤n` remaining labels and
`W=F+2n(s+p)` the total cost is
`O((1+k)n log(2+n) log(2+W))` arithmetic operations with
`O(n)` working words. The fixed constant is included in the
comparisons. With scaled integer tests intermediate charges
use `O(log(2+W))` bits. This bound concerns deterministic
policies. An expected peak does not generally reduce to one
worst label chosen before the policy's random bits.

## What changes when a visit can interrupt a strip

On side five let `π=(3,1,2,0,4)`, `s=r=p=1` and `F=0`. Every
clock retains its startup unit. Call the tickets

```text
a=(0,3), b=(3,0), c=(1,1), d=(2,2), e=(4,4).
```

The exact optimum is 13 when `d` and at least one of `a,b,c`
are shared. It is 14 otherwise.

**Lower bound.** Suppose peak at most 13. If three rows finish
before the first column, then either the first column at that
point opens a fourth ticket, or four tickets already overlap.
At the first mixed move all ten startup units are present, so
the price is at least 14. Transposition gives the same result
for columns first. Thus at most two releases occur on the initial
side. The first mixed move with two initial releases opens a
third ticket, requiring that ticket shared. With one initial
release, `a,b` are both open and the next release opens `c`,
which must be shared. Either way some trial costs at least 13.
When `d` opens both `a,b` are still live, as their closing moves
need to pass its row or column. This requires `d` shared too.

**Three fixed choices.** Finish the initial two rows and columns
in order `ccrr` if relying on a shared `a`, `rrcc` for `b`
or `rcrc` for `c`. Follow each by alternating rows and columns.
These attain 13 under the stated condition and at most 14
otherwise, proving the formula. Any fixed order relies on one
of the three choices. Make just a different one shared along
with `d` to force regret one or ratio `14/13`.

**A policy with early observations.** Start row zero through
`a`. Do the following, always preserving each clock's order.

1. If `a` is shared, finish columns zero and one, then rows
   zero and one.
2. Otherwise finish row zero and start column zero through
   `b`. If `b` is shared, finish row one and then columns
   zero and one. If `b` is split, finish column zero, then
   row one, then column one.
3. Visit the remaining 3×3 square in row order.

In the first two cases with a shared head, at most nine clocks
have started while `c` can require two units. The other head is
down to one unit then. When the tenth clock starts, all three
tickets cost at most one each. With both heads split, each has
been reduced to one before buying `c`. Only then can `c` raise
the price to 14, exactly when it is also split. Entering the
final square only `a,b` remain live. Ticket `d` costs one or
two. Both heads and `d` have expired before buying `e`.
This policy is optimal for **every** hidden input.

The example exploits the timing of the last startup charge.
One can learn whether a ticket is shared before the final clock
opens. The [unit-only argument](crj-lifetime-pairing.md#why-early-probes-cannot-improve-the-guarantee)
relied on every rise to the critical live count needing another
ticket activation.

## Finite game and controls

The [independent adaptive solver](../bench/vldb/crj/rectangle_proof/lifetime_adaptive.py)
records the nonincreasing row lengths of the visited ideal and
the subset of visited labels already split. These determine
the current charge, every available cell and which labels have
been seen. For each such action branch on the hidden answer at
a new ticket. Score the instant before any retirements against
the optimum assuming all unseen tickets stay shared. Take the
worse of that score and the continuation value. Maximize over
answers and minimize over actions.

The comparator used at a current trial is the cheapest compatible
one by monotonicity. The adversary can realize it by keeping all
future tickets shared, or pursue the worst continuation. Taking
the maximum of the two is therefore exact. For a deterministic
policy the adversarial path fixes one compatible static input.
The finite solver may use exponentially many states, bounded by
`binom(2n,n) 2^n` before pruning.

For the first four rows below retain the [archived nominal fees
and permutations](crj-lifetime-matching.md#measured-parameter-examples).
The last two rows use the synthetic permutation above, with no
fixed fee. The final row changes its prices to `s=5408,r=3216,p=5440`.
Each objective is optimized separately.

| Input | Extra optima | Fixed regret | Adaptive regret | Fixed ratio | Adaptive ratio |
| --- | ---: | ---: | ---: | ---: | ---: |
| Scalar 4×4 | 2 | 3,248 | 3,248 | 51,867/50,243 | 51,867/50,243 |
| Scalar 8×8 | 2 | 976 | 976 | 59,127/58,639 | 59,127/58,639 |
| Scalar 32×32 | 1 | 0 | 0 | 1 | 1 |
| Proof 32×32 | 1 | 0 | 0 | 1 | 1 |
| Delayed 5×5 | 1 | 1 | 0 | 14/13 | 1 |
| Proof prices 5×5 | 1 | 3,280 | 2,224 | 4,331/4,126 | 4,265/4,126 |

The second column counts unscreened single failures. For both
32×32 cases the fixed order already has zero regret. This
certifies the adaptive answer without exploring the large state
space. These are conditional storage calculations. They assume
the aliasing and observation model described above and make no
claim about executor timing or actual availability of sharing.

Reproduce the [receipt](../bench/results/crj-rectangle-proof/lifetime-scenarios.json)
from the repository root.

```sh
python3 -B -m bench.vldb.crj.rectangle_proof.lifetime_scenario_checks
```

The [direct check](../bench/vldb/crj/rectangle_proof/lifetime_scenario_checks.py)
uses actual cell positions on all legal interleavings through
side three and expansions of all words on side four. Across
165 profiles it compares 144,570 schedule and input combinations,
including every sharing subset. It also verifies each of the 32
outcomes of the interruptible example. Fourteen inputs cost
13 and eighteen cost 14.
