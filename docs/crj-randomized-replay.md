# Randomized regret with a hard replay cap

The deterministic [whole-group result](crj-group-probes.md) keeps
the worst over all placements small, then minimizes the mean under
uniform placement. Here we allow private randomness and make an
adversarial choice **before** the draw. A hard cap still applies
to every realization. We obtain an exact free-probe formula and
a simple one-word strategy with a strict improvement in worst
expected regret. We also check exact equilibria on finite charged
games by independent pricing of all deterministic responses.

This is a theory and verification experiment. There is no change to
the query engine. The draws in this note are enumerated exactly.
A benchmark sample, a sampled confidence interval and an observed
speedup would all measure different quantities.

```text
Before
    one-heavy placement → fixed protected prefix → discovery or exhaustion
                              └─ same probing order on every invocation

Analyzed here
    placement fixed → private phase → selected incumbent ranks
                         │                     ↓
                         └─ per-draw cap → ordered group scan
                                               ↓
                                  evaluate expected regret
```

## Game

Use the [one-excess family](crj-mask-anchors.md). Fix a positive
even `m`. There are `D=32m` distinct labels. The first and last
entry of each complete group have known unit weight. There are
`P=31m/2` hidden incumbent labels and `Q=29m/2` hidden mandatory
labels. The old procedure probes the incumbent sign in order.
The first half of the groups have 16 incumbent labels each, the
rest have 15. All other interior labels are mandatory. All
excess weight is at one interior location. Until it is seen or
one sign is exhausted either decision remains possible.

Write `N=D+floor(4m/3)+1`, `C=ceil(N/32)` and
`B_low=D+2C+4P`. Let

$$
K=\lfloor 114 B_{\rm low}/565\rfloor-4m,\qquad s=K-Q.
$$

After reserving all `m` reads during weighing and `3m` accesses
to build and mark the index, there is room for `K` probes. A
policy must fit on every placement. Here `0<s<m` for even `m≥4`.
In fact `C=floor(25m/24)+1`, so

$$
(501m/565)-1\le s\le(501m+228)/565.
$$

There is an important exception. At `m=2` the allowance is
`s=2`, so `K=P` and retaining the incumbent order already
gives zero maximum regret. Our first test included this case
as a binding budget. The game's strict-cap guard rejected it.
All separation statements below exclude that 64-label input.

For a placement `x`, the regret is the new cost minus the
incumbent cost on `x`. Minimize

$$
\max_x\,\mathbb E_{\text{private draw}}[\,A(x)-A_{\rm old}(x)\,].
$$

The old procedure stops on finding the excess or upon running
out of incumbent labels. Every deterministic realization has
an all-unit branch that exhausts the mandatory sign first because
`P>K`. It can probe at most `s` incumbent labels there. A probe
on that branch is informative only if it inspects a fresh label.
Discovery immediately gives the correct sign. These facts reduce
an adaptive policy to a distribution over orders on a single
branch. Mandatory placements are harmless for the objective
because even exhausting the cap costs less than the old search.

The [verification code](../bench/vldb/crj/postings/group_random.py)
also handles the two different sign distributions at 24 and
28 groups from the [SPARQL panel](crj-group-probes.md). There
the old mandatory-placement cost includes only words through the
last incumbent. The verifier checks the strict inequality directly.
The general formula for `P,Q` and the triangular construction
below refer only to the original family.

## Exact value when only weight probes count

Keep the cap `K=Q+s` but omit word charges for both policies.
A probe may occur in any order. The incumbent costs `i` on
its `i`-th label and `P` on the opposite sign. Denote the
cap by `T` and write `d=Q+(s−1)/2`. The minimax expected
regret is

$$
R=\max_{1\le t\le P-s}\frac{t(2Q-t-1)}{2(s+t)}.
$$

To locate the maximum, define `R` equivalently by

$$
\sum_{i=1}^{P}(T-i-R)_+=s d.
$$

The left side is continuous and strictly decreasing up to its
zero. At `R=T−s` it is less than `sd`. At `R=T−8m` it
is `8m(8m−1)/2>sd`. Thus the number `k` of strictly positive
summands satisfies `s<k≤8m<Q`. For any prefix of length `j`,
the sum of its signed terms is at most `sd`. Equivalently

$$
R\ge T-(j+1)/2-sd/j,
$$

with equality at `j=k`. Substituting `j=s+t` yields the
maximum formula.

For the lower bound let the adversary choose a uniform location
among only the first `k` incumbent labels. If an all-unit branch
probes `r≤s` labels of this prefix, these placements require
at least `1,…,r` probes in some order. The rest need at least
`Q+r` each. The sum

$$
r(r+1)/2+(k-r)(Q+r)
$$

changes by `k−Q−r<0` when `r` increases by one. Therefore
its minimum occurs at `s`. Subtracting the incumbent prefix
average gives exactly `R`. This argument uses the critical short
prefix. Applying the same monotonicity claim to every `k≤P`
would be false.

For the matching upper bound prescribe

$$
p_i=(T-i-R)_+/d .
$$

These probabilities sum to `s` and are all below one since
the active prefix has at most `8m` labels and `d≥Q`. Lay
intervals of lengths `p_i` end to end on `[0,s)`. Draw one
uniform phase `u` from `[0,1)` and take the intervals containing
`u,u+1,…,u+s−1`. There are exactly `s` distinct selected
labels. Toss one independent fair bit to choose between their
forward and reverse orders. Probe those labels first, then the
mandatory sign. Conditional on selection, a label's expected
rank is `(s+1)/2` by reversal. Its expected cost is therefore
`T−p_i d≤i+R`. The two bounds agree.

This strategy uses the freedom to reorder probes. It does not
charge the word reads needed to realize that order on a physical
index. The next game accounts for them explicitly.

## One charged scan in index order

Charge one per weight probe and one per sign word visited
during weighing. The worker holds one word, visits each group
in order and finishes its mandatory labels before advancing.
The post-index cap is now `T=Q+s+m`. Let `g(i)` be the group
of incumbent label `i`. Define

$$
b_i = i+g(i),\qquad
a_i = g(i)+\#\{\text{mandatory labels in earlier groups}\}.
$$

An incumbent placement costs `b_i` for the old procedure.
If our policy plans to inspect `r` incumbent labels on the
all-unit branch, a missed location costs `T−s+r`. A selected
location at rank `j` among these probes costs `a_i+j` when
selected probes precede mandatory probes in each group.
This order is sufficient for minimax regret. Moving selected
probes earlier in their group cannot hurt an incumbent placement.
All mandatory placements still finish below the old cost.

### A uniform separation with one random phase

Use the first `L=4m` incumbent labels. Assign probabilities

$$
p_i=\frac{2s(L+1-i)}{L(L+1)},\quad 1\le i\le L .
$$

These sum to `s` and no probability exceeds one. Use the
systematic inclusion procedure above, now keeping the selected
labels in forward order. Its cumulative numerator through
label `i` is `s i (2L+1−i)`. A uniform integer offset below
`L(L+1)` suffices. The rule can stream in constant scalar
space with a counter and offset. It does not store a list of
probe locations.

The first `L` positions lie within the first `ceil(m/4)`
words. Conditional on selection, an incumbent placement there
costs at most `s+15ceil(m/4)−14`, since each earlier word
contains 14 mandatory labels. Its saving against `T` is at
least `47m/4` using even `m`. We have

$$
2s(47m/4)\ge4m(4m+1).
$$

For `m≥6` this follows from `s≥501m/565−1`. At `m=4` it
holds directly with `s=3`. Thus the expected saving on the
`i`-th active label is at least `L+1−i`. Since `b_i≥i+1`,
expected regret on every active label is at most `T−L−2`.
All later labels satisfy that bound even if never selected.

Consequently

$$
\max_x\mathbb E[\,A(x)-A_{\rm old}(x)\,]
\le T-4m-2 < 12.5m-2.
$$

The deterministic minimax value in this game is
`Q−1+m−g(s+1)≥14.5m−1`. Every draw retains the same cap. An
adversary observing that draw can force a larger regret than the
deterministic optimum. This is a separation in **worst expected
regret for an oblivious input**, with no improvement promised
for an individual draw.

### A tighter computation on a fixed phase grid

The [grid construction](../bench/vldb/crj/postings/group_random.py)
keeps `H=2³²` possible offsets and up to `sH` integer cells.
For a proposed target `R`, label `i` requests expected saving
`(T−b_i−R)_+`. Assign consecutive cells until their total
saving reaches `H(T−b_i−R)_+`. A zero-based cell `z` has
gain

$$
T-a_i-\lfloor z/H\rfloor-1
$$

because an offset selecting that cell has reached incumbent
probe `floor(z/H)+1`. Reject any construction that gives a
label more than `H` cells or exceeds the full grid. A partial
last strip may select fewer than `s` labels for some offsets.
This only lowers the cost on missed placements. A bisection
search finds one feasible target. We do not need to assume that
the search yields an optimal grid.

To check the expectation exactly, sort the interval endpoints
modulo `H`. Between consecutive endpoints the entire probe
order is constant. Use the interval length as its probability
numerator. This enumerates every offset by equivalence class
without running a Monte Carlo trial.

## Certifying an exact finite equilibrium

The preceding strategies give upper bounds. To verify both
sides of a finite game we need a lower bound that accounts
for all available deterministic orders. Put nonnegative
adversarial weight `w_i` on selected incumbent locations.
Unweighted locations need no probe in a best response. Removing
such a probe can only improve the cost on weighted placements.
For a fixed probe count `r`, a subset of incumbent locations
can be ordered within each group by decreasing weight. Swapping
an adjacent inverted pair improves or preserves the weighted
sum of completion ranks. Consider the resulting full list
ordered by word, then by decreasing weight within a word.

Use `T` as a common reference cost. A policy inspecting `r`
labels saves `s−r` on a miss. The additional saving when
hitting `i` at rank `j` is `T−s+r−a_i−j`. While scanning the
ordered list, the best total of these additional weighted
savings for `j` probes satisfies

$$
V_j \leftarrow \max(V_j,V_{j-1}+w_i(T-s+r-a_i-j)).
$$

Start with `V₀=0` and other entries infeasible. Update in
decreasing `j` so each label occurs at most once. Add
`(s−r)Σw_i` to `V_r` and maximize over `r=0,…,s`. Subtracting
this maximum from `Σw_i(T−b_i)` and normalizing by `Σw_i`
gives a lower bound against every randomized policy. This
[pricing pass](../bench/vldb/crj/postings/group_random.py)
also tests shorter strategies that leave some of the allowance
unused.

One way to propose weights is to assume a common conditional
probe rank `(s+1)/2`. Set `w_i=1/(T−a_i−(s+1)/2)` and choose
a level `L` that solves

$$
\sum_i w_i(T-b_i-L)_+ = s.
$$

Use only the positive terms as the proposed support. Price
this prior using the actual word and rank charges. To realize
the proposed marginals `p_i=w_i(T−b_i−L)_+` with probes confined
to one word per draw, give each word probability `Σp_i/s` over
its labels. If no marginal in a word exceeds its probability,
normalize the marginals within each nonempty word and use
systematic selection with fair reversal. This works at six
groups, where it matches the priced lower bound. Other group
counts in the table need a different construction.

### Exact certificates from proposed orders

For each finite panel we publish only a [list of deterministic
orders](../bench/results/crj-posting-oracle/sign-random/orders.json)
on the active prefix. A list length `k` proposes the first `k`
incumbent labels as adversary support. For each order `j` and
each such placement `i`, form the matrix

$$
G_{ji}=T-(A_j(i)-A_{\rm old}(i)).
$$

The [verifier](../bench/vldb/crj/postings/group_basis.py)
solves `G w=1` and `Gᵀ p=1` over the rationals and checks
signs and normalization. It then evaluates the proposed mixture
`p` directly on **all** placements, including all labels outside
the proposed prefix. The pricing pass computes the best response
to `w` independently. Only exact equality of these two values
establishes an equilibrium. The game values in the accompanying
[report](../bench/results/crj-posting-oracle/sign-random/report.json)
are rational strings.

The optional [basis discovery tool](../bench/vldb/crj/postings/group_columns.py)
uses a floating-point simplex search. It warms up from systematic
grid orders and can add a surplus column for an inactive tail
constraint. It does not certify optimality by a convergence
tolerance. A proposed basis is useful only when independently
verified. Initial cold starts at 32 groups exhausted pivot limits
of 5,000 and 50,000. The first warm start at 24 groups required
as many phase orders as active labels. It failed because the grid
left a tail label inactive. Keeping that constraint with a surplus
column allowed the search to continue.

## Failure under split excess

The one-location assumption matters. Keep the signs and total
mass, and now allow `E=floor(4m/3)+1` excess occurrences to
be split arbitrarily over the hidden labels. The anchor labels
still have unit weight. In the original orientation, if `x`
is the excess on the mandatory sign, the incumbent score minus
the mandatory score becomes

$$
3E-4m-6x.
$$

Because `3E−4m` is 1, 2 or 3, **one unit of mandatory excess**
settles the decision. When `x=0` the procedure needs all the
incumbent excess or a complete check of the mandatory side.
In particular, spreading the excess across the first `s+1`
incumbent labels defeats every protected subset of size `s`.
The same dichotomy holds on the sparse and reversed panels
after replacing `m` in the score gap by the appropriate label
imbalance `D−2P` and taking the matching excess.

At 32 groups the triangular law has worst expected regret below
387 on a single location. Spread the excess over just the first
two incumbent labels. Their inclusion probabilities sum to less
than one. The two adjacent systematic intervals can never both
be selected in one draw. The resulting regret is **521** with
probability one. This exceeds the deterministic minimax value
of 493 on individual locations. The exact one-location mixture
is also fragile. Its maximum expected regret under a split
is about 499.91, attained by filling the first 21 positions.

For evaluating a precommitted order it suffices to check full
prefixes through `s+1`. For a fixed last occupied rank `i` the
incumbent cost is fixed. Occupying every earlier rank can only
delay collection of the whole mass. This is feasible for every
`i≤s+1` since `E≥s+1`. Longer prefixes cannot hurt more because
even the `s+1` case already forces termination on the mandatory
side. The [checker](../bench/vldb/crj/postings/group_split.py)
evaluates every such prefix on every proposed distribution.

On every split, the cheaper marking cost is at least `4P` because
each side contains at least `P` labels and excess only raises
its cost. The denominator therefore stays at least `B_low`.
Paying the same allowance respects the original `679/565`
bound on modeled accesses for every draw.

## An exact minimax policy for arbitrary splits

The split result covers two classes of policies.

* A precommitted policy fixes the probe order after its private
  draw. It may terminate as soon as it has a certificate.
* An adaptive policy may also change future choices in response
  to observed weights, provided the incumbent labels it probes
  are in increasing rank order. Skipping a rank is permanent.

In the charged model both classes obey the same single pass
through words in index order as above. The free model omits
the word cost and the mandatory probes in preceding groups.
The adversary chooses the entire assignment before the draw.

Write `B=Q+m`, `D_i` for the number of mandatory labels before
word `g(i)`, and `H_i=B−g(i)−D_i`. For the free version set
`B=Q` and `D_i=g(i)=0` in these formulas. We derive a game
with rows `1≤i≤s+1` and columns `0≤r≤s`,

$$
M_{ir} =
\begin{cases}
D_i & r\ge i,\\
B+r-i-g(i) & r<i.
\end{cases}
$$

A column strategy probes the first `r` incumbent labels, then
only the mandatory side. In a charged scan it probes selected
incumbent labels before mandatory ones in each visited group.
This attains the matrix losses whenever all excess is on the
incumbent sign and the last occupied rank is `i`. Other inputs
are covered by the same bounds or finish below the old cost.

### Why the matrix lower-bounds adaptive search

For row `i`, put one unit at each of the first `i−1` incumbent
ranks and all the remaining excess at rank `i`. For a fixed draw
of a precommitted strategy, let `r` count the incumbent probes
planned before mandatory exhaustion. When `r<i`, some required
mass is missed and the strategy must spend at least `B+r`.
When `r≥i`, collecting all excess requires at least `i` probes
and the word and mandatory charges through rank `i`. If a
required probe was skipped, mandatory exhaustion also costs
at least that much.

For an adaptive strategy follow the row `s+1` trajectory.
Let `r` be the length of the contiguous incumbent prefix seen
before the first permanent skip, including a decision to make
no further incumbent probes. We have `r≤s`. On any row `i>r`
those first `r` replies are identical. Rank `r+1` cannot be
recovered. The unknown excess can still occur on either side until
mandatory exhaustion. The cap forbids even attempting an
`(s+1)`-st incumbent probe while some excess is missing. An
input matching all previous replies can put the remainder at
the last mandatory probe, forcing at least `B+s+1` accesses. The lower bound is `B+r`.
On any earlier row the same trajectory goes through the first
`i` incumbent probes, so it incurs at least the first matrix
entry. The distribution over this trajectory's `r` therefore
yields the claimed matrix lower bound for the entire adaptive
policy.

This proof does not cover adaptive reordering of incumbent
probes within a word. On the 128-label test, the best adaptive
response in increasing order costs exactly the dual value
`12,960,000/226,981` in expected regret. Allowing permutations
inside a word gives an expected regret of `12,535,381/226,981`
against this **particular** dual distribution. Thus this lower
bound cannot simply be reused. The [small decision-tree
test](../bench/vldb/crj/postings/test_group_split.py) branches
on the actual amount learned. The weaker response against a
known prior does not solve the unrestricted minimax problem.
A [subsequent construction](crj-adaptive-replay.md) proves a
strict improvement for the original family and certifies the
full adaptive optimum on this 128-label input.

### A backward recurrence and its dual

Choose `F_j=Pr(r≤j)` and denote the slack of row `i` below
the largest expected loss by `S_i`. Let `F_s=1` and
`S_{s+1}=0`. Subtracting the two adjacent row payoffs gives

$$
\mathbb E M_{i+1,r}-\mathbb E M_{i,r}
=(D_{i+1}-D_i)+(H_{i+1}-1)F_i-H_iF_{i-1}.
$$

For `i=s,s−1,…,1` use

$$
\begin{aligned}
c_i&=S_{i+1}+D_{i+1}-D_i+(H_{i+1}-1)F_i,\\
F_{i-1}&=\min(F_i,c_i/H_i),\\
S_i&=c_i-H_iF_{i-1}.
\end{aligned}
$$

Whenever the unconstrained equation demands negative probability
at length `i`, pooling the two CDF entries sets that probability
to zero. The slack is carried backward. Every other row binds.
The final value, computed on row `s+1`, is

$$
V=B+s-(s+1)-g(s+1)-\sum_{j=0}^{s-1}F_j .
$$

For the lower bound put positive weight on row `s+1`. Process
each positive-probability column `i>0` in reverse order. Let
`r<i` be the preceding positive-probability column and set

$$
w_i=\frac{(i-r)\sum_{j>i}w_j}{H_i-(i-r)}.
$$

Put zero weight on skipped rows and normalize. This equalizes
the active columns. Indeed row `i` changes by `i−r−H_i`
between columns `r` and `i`, all later weighted rows change
by `i−r`, and earlier weighted rows are unchanged. Every
skipped column between `r` and `i` is at least as expensive as
`r` against this adversary. The active rows all bind by the
slack recurrence, so the two strategies have the same value.

### Positive denominators and sparse groups

The recurrence is valid when `H_{s+1}>s` because `H_i`
is nonincreasing. This also makes `F₀` strictly positive.
There is a structural reason the condition holds. For equal
hidden width `b` per group with at least one mandatory label
per group, `P>Q+s` and `s<m`, at rank `s+1` at least
`P−s≥(bm−s+1)/2` incumbent labels remain including that rank.
They occupy at least `z=(P−s)/(b−1)` groups. The remainder
has at least `z` mandatory labels and `z−1` further word
charges. Therefore

$$
H_{s+1}\ge 2z-1
\ge m-1+(m-s+1)/(b-1)>m-1.
$$

Integrality gives `H_{s+1}≥m>s`. In the free case `H_i=Q≥m`.
The algorithm explicitly checks its domain. For example, a
toy game with hidden width 8, incumbent counts `(7,6)` and
`s=9` falls outside this sufficient condition.

Pooling is necessary on some sparse orders. At 32 groups with
incumbent counts `(1,0,0,19,17,…,17)`, where 17 occurs 28
times, the first two incumbent labels are three words apart.
The uncorrected recurrence assigns negative probability to
prefix length one. Setting that probability to zero and carrying
the slack gives value 463.0340. In the smaller game with
hidden width 6, counts `(1,5,5)` and `s=2`, the policy is
`(2/3,0,1/3)` and the adversary is `(0,2/3,1/3)`. The value
is `17/3`. The free version has no pooling and reduces to

$$
F_j=(1-1/Q)^{s-j},\qquad
V=(Q-1)(1-1/Q)^s .
$$

## Finite results

All entries below are additive logical accesses during weighing.
An exact column gives the value of the randomized game against
oblivious placements. The grid column is an upper bound. Split
values refer to the robust policy class defined above. The
last column evaluates the **specific** published one-location
mixture on arbitrary splits. It does not minimize over all its
possible equilibrium tie-breaks. Decimal values are rounded.

| Groups | Deterministic | Exact single location | 32-bit grid | Exact arbitrary split | Single-location policy on splits |
|---:|---:|---:|---:|---:|---:|
| 4 | 60 | 44.1057 | 44.1061 | 57.0973 | 62 |
| 6 | 91 | 65.9473 | 65.9600 | 86.1607 | 91 |
| 8 | 122 | 87.7867 | 87.8069 | 115.2240 | 126 |
| 10 | 153 | 109.7321 | 109.7627 | 144.2872 | 158 |
| 12 | 184 | 133.5814 | 133.6129 | 174.2925 | 187 |
| 14 | 215 | 155.4982 | 155.5393 | 203.3551 | 217 |
| 16 | 246 | 177.4533 | 177.5025 | 232.4177 | 248 |
| 24 | 368 | 270.9606 | 271.0216 | 347.7163 | 370 |
| 28 | 432 | 315.7085 | 315.7741 | 409.6638 | 437 |
| 32 | 493 | 356.8197 | 356.9055 | 465.8420 | 499.9146 |
| 64 | 987 | — | 715.7857 | 932.6945 | — |
| 128 | 1,975 | — | 1,431.7200 | 1,865.4582 | — |

At 32 groups, the 157-order equilibrium attains 356.8197 in
expectation but its worst individual draw loses 522 accesses.
The grid uses 158 phase intervals on this input. At 64 and
128 groups, exact pricing of a chosen prefix adversary gives
respective lower bounds of about 715.6093 and 1,431.3588.
We have no matching certificates at those sizes.

The [split tests](../bench/vldb/crj/postings/test_group_split.py)
verify 7,608 admissible game configurations with two through
five groups of width two through six. Thirty-three require
pooling. An additional test enumerates every precommitted order
and every nonempty support through three occupied labels in a
seven-incumbent game. The [single-location tests](../bench/vldb/crj/postings/test_group_random.py)
check the response dynamic program against complete enumeration
under nonuniform priors. They also test phase marginals, conditional
rank reversal and rejection of malformed orders and invalid draws.

## Interpretation and prior work

A sequential searcher facing a hidden target is a classical
zero-sum game. See Lidbetter's [review of minimum-cost box
search](https://arxiv.org/abs/2502.10551) and Fokkink, Lidbetter
and Végh on [submodular search and machine scheduling](https://arxiv.org/abs/1607.07598).
The price of information and the cost of deciding an answer are
also central to Charikar et al.'s [query strategies for priced
information](https://web.cs.ucla.edu/~sahai/work/web/2002%20Publications/J.CompSysSci2002.pdf).
Systematic inclusion using one random start is standard
[unequal-probability sampling](https://en-mig.eustat.eus/productosServicios/52.1_Unequal_prob_sampling.pdf#page=50).
We use these tools without asserting novelty for sampling,
minimax duality, dynamic programming or column generation.

Our questions are narrower. How much extra weighing can a
capped replay policy incur relative to a specific existing order?
What changes when the one occupied position becomes a hidden
support that must be covered? The comparison includes a mandatory
scan, the possibility of determining the other sign by subtraction,
and per-group access order. It excludes traversal, ingestion,
other representations and the cost of discovering or storing an
equilibrium. The triangular construction is small enough to
stream, but its arithmetic and sampling overhead have not been
measured in Rust. None of these tables implies an HTTP or
embedded latency improvement.

## Reproduction

All checks use Python's standard library. The committed orders
are sufficient. In particular the main verification does not
rerun a floating-point optimizer.

```sh
root=bench/results/crj-posting-oracle/sign-random
python3 -B -m bench.vldb.crj.postings.group_random_report | cmp - "$root/report.json"
python3 -B -m unittest bench.vldb.crj.postings.test_group_random
python3 -B -m unittest bench.vldb.crj.postings.test_group_split
```

Optional discovery for a single size may take considerably longer.
A different optimal support or order of basis columns is possible.
Compare the reconstructed exact values.

```sh
tmp="$(mktemp -d)"
python3 -B -m bench.vldb.crj.postings.group_columns 32 --limit 150000 > "$tmp/orders.json"
python3 -B - "$tmp/orders.json" <<'PY'
from pathlib import Path
import json
import sys
from bench.vldb.crj.postings.group_basis import certificate
from bench.vldb.crj.postings.group_random_report import DIRECTORY, panel
orders = json.loads(Path(sys.argv[1]).read_bytes())
lower, upper, *_ = certificate(panel(32), orders)
published = json.loads((DIRECTORY / "report.json").read_bytes())
assert lower == upper
assert str(lower) == published["cases"]["32"]["charged_exact"]["regret"]
PY
```
