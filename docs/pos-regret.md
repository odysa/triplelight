# Regret certificates for shared predicate–object–subject frames

A POS frame can now borrow compressed object–subject–predicate (OSP)
data. This saves space but an unlucky set of repeated misses can make
the borrowed bytes costly. We ask how much a layout can lose relative
to a writer that knows the hot frames in advance and obeys the same
donor-call cap. We give a computable bound on this loss and on the gap
to the best static robust layout.

**This is an offline cost experiment.** On six sampled panels and six
budget combinations each, all 36 certificates separate the proposed
layout from the nominal optimum in worst-case regret. Read bytes for
one full pass fall 1.00–10.01% relative to nominal. Stored POS payloads
grow 3.42–41.10%. No deployment or default change follows. Time to
ingest, elapsed query time, hardware page traffic and cache behavior
require separate experiments.

```mermaid
flowchart LR
    subgraph Before
        A[Validated POS choices] --> B[One miss per frame]
        B --> C[Minimize storage plus read bytes under K calls]
    end
    subgraph After
        D[Same choices and cap] --> E[Cold and hot marginal gains]
        E --> F[One donor price and a uniform error bound]
        F --> G[Minimize upper bound on worst regret]
        G --> H[Reallocate on the witness hot set]
        G --> I[Check every threshold by dual sweeps and integer DP]
        H --> J[Regret interval and physical costs]
        I --> J
    end
```

## Evidence and limits

The [cost table](../bench/results/pos-regret-v1/pos-options.csv.gz) and
[export receipts](../bench/results/pos-regret-v1/pos-options.json)
are byte-identical to the
[existing menu experiment](https://github.com/odysa/triplelight/blob/7da53fd3cf5c066248557cb452ca611fdd4eb4e7/bench/vldb/pos_budget.md).
Its exporter and independent reader recorded 26,604 candidate encodings
and 4,086 additional coalesced choices. The replay pins both hashes,
matches POS and OSP directory identities to the
[original stores](adaptive-frames-v1/sources.json), and regenerates the
1,024 stratified POS block ranks per store at seed 44. The two codecs
use identical row ranks. The original graph sizes are 13,409,395 triples
for LUBM-100, 100,000,748 for BSBM and 1,253,567,798 for WDBench.
Each panel here covers 262,144 rows. The WDBench panel samples a
billion-triple index. The optimization and bounds only cover sampled
menus. The replay requires neither a live server nor the source graph.

Each menu has an inline fallback. Other choices include a full donor,
a partial prefix or suffix, two packed intervals and their coalesced
alternative when available. One application read may span two physical
OSP frames and the unused gap. Charged bytes include that gap. Shared
directory, dictionary and other index costs cancel across these choices.
We do not model cross-frame cache hits, concurrent queues, the cost of
changing layouts or decoding cost. A cap counts donor calls on one
full uncached POS pass. Additional hot misses can make additional calls.

## Model

Let `X` choose one action per frame with total calls at most `K`.
An action has stored bytes `s`, requested bytes `r` including the local
payload, and donor calls `c ∈ {0,1,2}`. We give equal weight to one
stored and one requested byte. Let `b` extra misses strike each of up
to `Γ` frames. Define

```text
F(x,H) = Σ_i [s_i(x) + (1 + b [i ∈ H]) r_i(x)]
Q(H)   = min_{y ∈ X} F(y,H)
R(x)   = max_{|H| ≤ Γ} [F(x,H) − Q(H)]
R*     = min_{x ∈ X} R(x).
```

The same worst regret applies if each extra miss count is anywhere in
`[0,b]` and total extra misses are at most `b Γ` for integral `Γ`.
For fixed `x` and comparator `y`, the difference is affine, so choosing
the largest positive coefficients attains a maximum at a binary hot set.
The maxima over `y` and the miss vector commute. This extension allows
fractional demand, with the same per-frame and total limits.

## Pricing the informed comparator

For a nonnegative donor price `p` define `m_i(h,p)` as the minimum of
`s + (1 + b h) r + p c` over frame `i`, where `h` is zero or one.
A relaxation of the comparator's cap gives

```text
L_p(H) = Σ_i m_i([i ∈ H],p) − p K  ≤  Q(H).
d_i(a) = max(0, b r_i(a) − m_i(1,p) + m_i(0,p))
U_p(x) = F(x,∅) − L_p(∅) + sum of the Γ largest d_i(x_i).
```

Indeed `U_p(x) = max_H [F(x,H) − L_p(H)]`. The adversary may avoid
negative increments. Unlike raw read volume, these increments subtract
the extra price the informed comparator must also pay for a hot frame.
For any uniform bound `Δ_p ≥ max_H [Q(H) − L_p(H)]`, taking maxima
and then minima yields

```text
U_p(x) − Δ_p ≤ R(x) ≤ U_p(x)
min_x U_p(x) − Δ_p ≤ R* ≤ R(x_p) ≤ min_x U_p(x),
```

where `x_p` exactly minimizes `U_p`. Thus its additive regret gap is at
most `Δ_p`. For each recorded plan we reoptimize the *integer* comparator
on the hot set attaining `U_p`. Its resulting regret is another lower
bound on that plan's worst loss. All physical costs and actual regrets
are integers. Bounds round outward by ceiling the lower bound and
flooring the upper bound. Fields ending in `_2` preserve twice a cost
or price to represent half units exactly.

## A uniform price-error certificate

For a frame and a fixed state let `f_j` be the cheapest unpriced cost
with at most `j` calls. An allowance can go unused. Gains
`a = f₀ − f₁` and `b′ = f₁ − f₂` are nonnegative. If `a ≥ b′`, keep
these two marginal slopes. Otherwise substitute two copies of their
mean `z = (a+b′)/2`. The line for one call lies above the chord in the
latter case and cannot lower a priced minimum. Therefore

```text
m_i(h,p) = f₀ − max(0, slope₁ − p) − max(0, slope₂ − p).
```

Choose `p` as the Kth highest nominal slope. In any scenario `H`, let
`q` be the Kth highest scenario slope. Selecting its top K slopes
achieves the relaxed value `L_q(H)`. To see this, order ties so first
increments precede second increments and both copies of a replaced
pair stay adjacent. Each selected slope strictly above `q` contributes
its excess in the formula for `m_i`. The term `q K` accounts for the
remaining value of the K selected units. At most one replaced pair
can straddle the cut. Keeping just its actual first action costs at
most `(b′−a)/2` more. Define `e(q)` as the largest such correction over
replaced pairs with mean `q` in either state, or zero if none exist.
This proves `Q(H) ≤ L_q(H) + e(q)`. Omitting this correction would
already fail with one frame, costs `(10,10,4)`, and `K=1`. The relaxed
value is 7 and the integral value 10.

Changing at most `Γ` frames replaces at most `2Γ` slopes. If `w_j` is
the jth largest nominal slope, then
`w_{K+2Γ} ≤ q ≤ w_{K−2Γ}`. A value outside this interval would require
changing more than `2Γ` rank positions across the cut. Use zero below
the last rank and the largest possible slope above the first. Let `P`
be all cold and hot slope values in this interval, including zero when
in range. With `δ_i(h) = m_i(h,q) − m_i(h,p)`, compute

```text
Δ_p = max over q in P of
      e(q) − (q−p)K + Σ_i δ_i(0)
      + sum of the Γ largest max(0, δ_i(1)−δ_i(0)).
```

This maximizes the dual change over all hot sets independently at each
price. Allowing sets whose actual cutoff differs can loosen the bound
but preserves validity. For `K=0` use the maximum possible slope and
for `K=2n` use zero. Both choices are exact in every scenario. At other
caps this is an additive certificate with no general multiplicative
guarantee.

**Counterexample to exactness.** Three frames each have an inline
option, a one-call merge and a two-call slice. The table gives stored
and requested bytes. At `K=3, Γ=1, b=3` the selected price is 2.

| Frame | Inline | Merge | Slice |
| --- | --- | --- | --- |
| 1 | 3 / 3 | 1 / 5 | 1 / 3 |
| 2 | 5 / 5 | 1 / 9 | 1 / 3 |
| 3 | 5 / 5 | 2 / 6 | 2 / 5 |

The priced plan chooses inline, slice, inline. Its actual worst regret
is 2. Switching frame 3 to merge achieves the true optimum of 1. The
unit tests retain this failure and the split-pair example.

## Two exact searches and an independent check

The standard top-Γ identity gives

```text
sum of largest Γ d_i = min_{t≥0} [Γt + Σ_i max(0,d_i−t)].
```

For fixed actions a minimizing threshold can be zero or an observed
increment, so the whole search uses only the union of these values.
At each threshold the remaining costs are additive under the original
call cap. The [reference solver](../bench/vldb/pos_regret.py) sorts
decreasing marginal gains as individual units, and increasing pairs by
total gain. Two half-used increasing pairs cannot be optimal. Moving the
partial unit with lower first gain to finish the other strictly improves
the solution. With k complete pairs and one partial, either add the
best unused first gain to the top k or drop the cheapest second gain
from the top k+1. Prefix and suffix extrema suffice. Trying all k and
filling the remaining slots from sorted units gives an exact integral
solution in `O(m + n log n)` time for m actions and n frames.

The reference search prunes an interval using a feasible plan. Its own
threshold objective reaches a minimum at the clipped Γth increment.
The difference between another action's hinge and the reference hinge
is monotone, so its minimum on the interval is attained at one endpoint.
Minimize the sum of those differences with one integral allocation and
add the reference minimum. This lower bound allows different actions to
use different endpoints, which makes pruning safe.

The [second solver and audit](../bench/vldb/pos_regret_audit.py) use
a different price for the threshold allocation. For any fixed secondary
price the cap relaxation gives a lower bound at every threshold. Each
priced action is a hinge `max(floor, intercept − t)`. Sort by increasing
intercept, breaking ties by lower floor, and keep only successively lower
floors. The first action starts at its intercept. Each next action starts
descending when its line hits the previous floor and stops at its own
floor. Earlier actions have higher floors and later actions have higher
intercepts. Summing the resulting slope changes and the linear `Γt`
term evaluates the lower envelope across the entire grid in one sweep.

The second search starts from the nominal secondary price. It retains
the largest lower bound at each threshold, evaluates the least bounded
threshold with an exact integral allocation, then adds that threshold's
marginal price to the sweep. Each step resolves a threshold or closes
the gap. With `D` thresholds and bounded menu size, a sweep and a
fixed-threshold solve each take `O(n log n)` time. The worst case still
permits `D` steps. The extra audit checks the first solver's result at
all thresholds using price envelopes and, for any uncovered point,
a separate capacity dynamic program. The DP tries each action at all
budgets in `O(Km)` time and `O(K)` memory. It uses no marginal sorting.

## Ablations

The [study](../bench/vldb/pos_regret_study.py) crosses three stores,
V5 and adaptive codecs, `K ∈ {512,1024,2048}` and `Γ ∈ {32,128}` with
`b=8`. These budgets are stress settings, with no claim that they fit
observed request frequencies. All comparisons below use the same
informed integer comparator. A certified win requires the proposed
upper bound to be strictly below the other plan's lower bound.

| Control plan | Objective | Certified wins out of 36 |
| --- | --- | ---: |
| Inline | No borrowing | 36 |
| Nominal | One miss per frame | 36 |
| Uniform | Same extra miss count evenly spread in expectation | 36 |
| Absolute | Minimize worst total cost | 36 |
| Excess | Minimize worst loss to inline | 34 |
| Free | Relax only the informed comparator at price zero | 10 |
| Priced | Minimize the proposed upper bound | — |

At `K=2048` the free and priced comparator coincide. Unseparated
intervals remain inconclusive. Even the weakest separation against the
nominal plan certifies a 39.12% reduction in worst regret. Across the
36 cases 14 optimum intervals collapse to a single integer. The widest
interval spans 12,569 byte equivalents on adaptive WDBench at
`K=512, Γ=128`, a 13.83% gap relative to the upper bound.

The following slice fixes `K=1024, Γ=32`. Payload and scan columns give
nominal then priced bytes. Loss columns use byte equivalents.

| Panel | POS payload | POS + OSP requested | Nominal loss ≥ | Priced loss interval | Optimum ≥ |
| --- | ---: | ---: | ---: | ---: | ---: |
| BSBM adaptive | 219,728 / 251,794 | 413,697 / 394,158 | 92,704 | 15,390–15,421 | 15,390 |
| BSBM V5 | 307,329 / 346,656 | 629,430 / 607,278 | 97,490 | 19,556–19,556 | 19,556 |
| LUBM adaptive | 178,621 / 237,986 | 361,882 / 325,666 | 61,774 | 24,256–24,662 | 24,241 |
| LUBM V5 | 243,385 / 303,553 | 634,110 / 591,827 | 84,181 | 40,305–40,305 | 40,305 |
| WDBench adaptive | 361,172 / 410,345 | 836,115 / 807,296 | 100,692 | 47,164–47,247 | 47,072 |
| WDBench V5 | 452,514 / 514,136 | 1,027,651 / 990,555 | 106,506 | 50,997–51,537 | 50,805 |

The four threshold objectives over 36 cases contain 193,802 grid
points. The reference search used 7,807 fixed-cap allocations including
interval bounds. The second used 199 exact point allocations and 271
price sweeps. Both returned the same optimum score for all 144 problems.
One tied result differed physically. For adaptive WDBench, `K=512`,
`Γ=128`, the second priced layout stored 138 more bytes and requested
32 fewer. The independent audit used 176 sweeps and 15 integral DP
checks. These are algorithmic work counts, separate from engine latency.

## Relation to prior work

[CliffGuard](https://barzanmozafari.com/files/papers/cliffguard_report.pdf)
studied robust physical database design under workload uncertainty.
[Bertsimas and Sim, Theorem 3](https://www.mit.edu/~dbertsim/papers/Robust%20Optimization/Robust%20Discrete%20optimization%20and%20Network%20Flows.pdf#page=8)
give the classical budgeted-uncertainty reduction to nominal problems.
[Goerigk and Hartisch](https://arxiv.org/abs/2111.12470) discuss regret
with limited deviations. [Wu and colleagues](https://pubsonline.informs.org/doi/10.1287/ijoc.2022.1189)
study dual substitution for min-max regret. The
[existing POS budget study](https://github.com/odysa/triplelight/blob/7da53fd3cf5c066248557cb452ca611fdd4eb4e7/bench/vldb/pos_budget.md)
already solves additive zero-, one- and two-call allocation. Our focus
is the joint certificate for a priced informed comparator, using the
bounded movement of its marginal rank, the split-pair correction and
independent verification on physical RDF menus. Priority beyond this
specific construction remains open.

## Replay

```sh
D=bench/results/pos-regret-v1
python3 -B -m unittest discover -s bench/vldb -p test_pos_regret.py
python3 -B bench/vldb/pos_regret_study.py | cmp "$D/summary.json" -
python3 -B bench/vldb/pos_regret_audit.py | cmp "$D/audit.json" -
```

The [tests](../bench/vldb/test_pos_regret.py) enumerate all assignments
and shock sets for 1,568 small games from six frame types, including
zero calls and full saturation. They check each dual gap and both
searches against brute force at up to three prices per game. Another
5,712 cap instances cover every multiset of three gain pairs in
`{0,1,2,3}²`.

The [summary](../bench/results/pos-regret-v1/summary.json) records every
comparison and the [audit](../bench/results/pos-regret-v1/audit.json)
records prices, threshold probes and DP checks. The
[witnesses](../bench/results/pos-regret-v1/witnesses.jsonl.gz) store
all 252 plans and adversarial sets. In increasing sampled frame rank,
digits 0 through 5 mean inline, whole, prefix, suffix, slice and merged
respectively. Shock lists use absolute logical frame numbers. A fresh
`--write-witnesses PATH` creates a new gzip file. Default replay compares
the decompressed stream byte by byte.
