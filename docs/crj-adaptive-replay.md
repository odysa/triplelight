# The value of moving a probe inside one word

[Ordered split replay](crj-randomized-replay.md) has the same
minimax expected regret for two classes of policies. One fixes
an entire probe order before observing multiplicities. The
other may react to every reply while keeping incumbent probes
in increasing rank order. Does the equality survive if we
combine feedback with local reordering?

**No.** For the original even-group family a single possible
adjacent swap, together with adaptive stopping, gives a strict
improvement at the same hard cap. On the smallest binding
instance we also certify the unrestricted one-pass value.
With 128 labels and sign-word charges, the ordered optimum
is 57.097290 and the unrestricted optimum is 57.072973.
The gap of **0.024317 logical accesses** is small. This is a
distinction between strategy classes. We have no evidence of
an end-to-end speedup and add no query flag.

```text
Before
    private draw → fixed order or increasing responsive probes → decision

Analyzed here
    private draw → increasing probes → next pair in one word
                                            ↓
                  choose order and use the observed multiplicity
                                            ↓
                  stop incumbent probes or continue within cap
                                            ↓
                      certificate or mandatory-side exhaustion
```

## Rules and notation

The adversary fixes all hidden multiplicities before private
randomness is drawn. Let `E` denote the known total excess over
unit weights. An individual probe reveals a label's full
multiplicity. On this family, finding any excess on the
mandatory sign settles the decision. Otherwise the procedure
must account for all `E` units on the incumbent sign or exhaust
the mandatory side.

In the charged game all words are visited in index order,
using a single resident word. Finish mandatory labels in each
word before advancing, unless a certificate has already been
found. In the free game only probes count and labels may be
visited in arbitrary order. In both cases each draw has at
most `s` incumbent probes before mandatory exhaustion. If an
unresolved policy were to try one more, a completion placing
the remaining excess at the last mandatory probe would violate
the hard cap. This argument holds even if that completion
has zero probability under a proposed prior.

Use the notation of the [ordered result](crj-randomized-replay.md#an-exact-minimax-policy-for-arbitrary-splits).
The cost of the mandatory sweep alone is `B`. For incumbent
rank `i`, its word is `g(i)` and `D_i` counts mandatory labels
in prior words. Set `g(i)=D_i=0` for the free game. Define

$$
b_i=i+g(i),\qquad a_i=D_i+g(i),\qquad H_i=B-a_i .
$$

If all excess is on the incumbent side and its last occupied
rank is `i`, the original incumbent pays `b_i`. A length-`j`
prefix policy costs `a_i+i` when `i≤j` and `B+j` otherwise.
For a mandatory-side hit the proposed policy always costs less
than the incumbent. We compare worst expected additive regret
against that incumbent, with exact answer preservation required
on every input.

## A strict separation for every even group count at least four

Suppose the ordered optimum has positive mass at every length
`0,…,s` and `E≥s+1`. Choose `t` as the last rank through `s`
whose predecessor `u=t−1` lies in the same word. In the free
game take `t=s`. Put

$$
r=s-t,\quad h=H_t=H_u,\quad h'=H_{s+1},
\quad \delta=\frac{1}{E-1},\quad c=\frac{1+\delta}{h'}.
$$

We will use the sufficient inequality

$$
\delta>\frac{h}{(h-1)^2}+\frac{c(r+1)h}{h-1}.
\tag{1}
$$

### Three moves

Consider replacing probability mass `(2+c)ε` from prefix
length `t` by the following three moves. A decision to stop
incumbent probes initiates the ordinary mandatory sweep. Each
move stops immediately on obtaining a certificate.

* **A**, with mass `ε`, probes through rank `t−2` and then
  probes rank `t` first. Let `y` be its excess. If `y=0`, probe
  `u`. If `y>0`, skip `u` with probability `(E−y)/(E−1)` and
  probe it otherwise. End incumbent probes after this pair.
* **B**, with mass `ε`, probes through rank `u` in order.
  Let `R` be the remaining excess, observable by subtraction.
  Skip `t` with probability `(R−1)/(E−1)` when `R>0`. End
  incumbent probes after this decision.
* **C**, with mass `cε`, probes through rank `u`, skips `t`
  and continues through `s+1`. This uses exactly `s` incumbent
  probes if it runs to completion.

Only A may depart from increasing order. Its two labels share
a word, so the change needs no reread.

### Worst change per row

Measure the change against the displaced length-`t` policy,
per unit of `ε`. The following vector bounds all inputs with
the indicated last occupied rank `i≤s+1`,

$$
d_i =
\begin{cases}
0 & i<u,\\
1 & i=u,\\
h-1+(h+r)c & i=t,\\
-1-\delta+rc & i>t .
\end{cases}
$$

Earlier ranks finish unchanged. At `u`, A may pay one extra
probe. At `t`, the two skip probabilities sum to one because
`R=y>0`. A missed decisive rank costs at most `h−1` extra
when one probe is saved. Move C certainly misses `t` and pays
`B+s` instead of `a_t+t`. That surcharge is **`h+r`**.
Our first calculation erroneously subtracted one probe at this
step. C uses its full allowance on this row.

For `i>t` let `z≥1` be the excess after `t`. If `y>0`, A
and B together save `1+z/(E−1)≥1+δ` probes in expectation.
C can cost `r` extra. If `y=0`, C collects all remaining
excess by `i`. Its saving against `B+t` is at least `h'−r`.
Multiplying by `c` pays for the missing combined saving in this
case. These bounds are attained. For `i=t` put one unit at `t`
and the rest at `u`. For `i>t` put one unit at `i` and the
rest at `t`.

### Rebalancing the prefix probabilities

Let `p_j` and `w_i` be the ordered game's optimal probabilities
on lengths and last occupied ranks. The ordered equalities at
consecutive lengths imply, for `W=Σ_{i>t}w_i`,

$$
w_t=W/(h-1),\qquad w_u=hW/(h-1)^2 .
$$

Consequently the change against this adversary is

$$
\sum_i w_i d_i =
W\left(\frac{h}{(h-1)^2}
      +\frac{c(r+1)h}{h-1}-\delta\right)<0.
$$

A negative average alone would leave some rows worse. We now
equalize all row bounds. Write `F_j` for the cumulative mass
through length `j` **before** subtracting the replacement at
`t`. Differentiate the adjacent row equalities with the added
term `εd_i`. The required changes `Z_j` in `F_j` per unit
of `ε` satisfy

$$
Z_s=0,\qquad
Z_{i-1}=\frac{(H_{i+1}-1)Z_i+d_{i+1}-d_i}{H_i}
\quad (i=s,\ldots,1).
$$

Set `Z_{−1}=0`. The residual prefix mass at length `j` is
`p_j+εq_j` where

$$
q_j=Z_j-Z_{j-1}-(2+c)\mathbf 1_{\{j=t\}}.
$$

Take `ε=min_{q_j<0} p_j/(−q_j)`. It is positive and finite
because `Σq_j=−2−c` and every `p_j>0`. This produces a valid
distribution with the same upper bound on every row. Since
the ordered adversary equalizes all lengths, the new value is
the old value plus `εΣw_i d_i`. Ranks later than `s+1` save at
least one unit in the incumbent comparison and can add at most
`ε(1+δ)≤1` to the changed bound. Thus the improvement holds on
every placement. The [construction](../bench/vldb/crj/postings/group_swap.py)
checks all adjusted inequalities with rational arithmetic.

### Why the original family qualifies

For the original sign pattern let `m≥4` be even. The first half
of the words each contain 16 incumbent and 14 mandatory hidden
labels. We have `3≤s<m`, `E=floor(4m/3)+1` and

$$
h'=15.5m-1-15\lfloor s/16\rfloor>14m.
$$

Ranks `s−1,s` lie in the same word unless `s` starts a new
word. In that case use `s−2,s−1`, so `r≤1`. In the free game
`h'=14.5m` and `r=0`. Since `h≥h'>14m`, `1+δ≤1.2` and
`h/(h−1)≤56/55`, the right-hand side of (1) is less than
`3.5/h'`. This is below `1/(4m)` while `δ≥3/(4m)`.

For completeness consider the ordered cumulative probabilities
backward from `F_s=1`. In a word the decrease from `F_i` to
`F_{i−1}` is `F_i/H_i`. Across a word boundary the decrease
is `(16F_i−14)/H_i` before imposing nonnegativity. The sum
of all positive decreases is at most

$$
\frac{s+\lfloor s/16\rfloor}{h'}<\frac18.
$$

Hence all `F_i>7/8`, all proposed decreases are positive,
and every length has positive probability. Free probes also
give strictly positive probabilities by their closed form.
This proves the stated separation for both games. The [table
of exact fractions](../bench/results/crj-posting-oracle/sign-random/adaptive.json)
additionally checks the alternate sparse and reversed layouts at
24 and 28 groups directly.

## Exact value with unrestricted feedback at 128 labels

Here `s=3` and `E=6`. First restrict the adversary to the first
four incumbent ranks, all in one word. It has 84 possible weak
compositions of six excess units. Set `h=B−1=61` for charged
probes and `h=B=58` for free probes. An allocation whose last
occupied rank is `i` has regret

$$
h-i-L,\qquad
L=h\mathbf 1_{\{\text{all excess found}\}}-
\#\{\text{incumbent probes}\}.
$$

Mandatory probes and incumbent probes beyond the four ranks
always report zero excess under this restricted adversary.
Omitting the uninformative probes until mandatory exhaustion
cannot increase completion cost. A policy is still required to
work correctly on **all** placements. In particular, it cannot
conclude that the positive mass must be in these four ranks
simply because its opponent uses this distribution.

### Independent lower bound

For any proposed prior, a decision-tree response suffices.
At a node let `J` be the consistent allocations, `p(J)` their
total original mass and `U` the unused ranks. If all excess has
been found, return `h p(J)`. If the allowance is exhausted,
return zero. Otherwise the maximum remaining saving is

$$
L(J,U)=\max\left(0,\max_{j\in U}
\left[-p(J)+\sum_{x}L(J_{j=x},U\setminus\{j\})\right]\right).
$$

Each action includes the whole cost of its next probe. The
subproblems may choose **different** future actions for every
observed multiplicity. Private randomness cannot improve a
best response to a fixed prior. Subtract this saving from the
prior mean of `h−i` to get a lower bound on minimax regret.

### Matching strategy and certificate

We store [decision trees and basis rows](../bench/results/crj-posting-oracle/sign-random/trees.json).
Rows index the 84 compositions sorted by last occupied rank
and then lexicographically. In a tree, `0` stops incumbent
probes and `1,…,4` select a fresh rank. The encoding is
preorder, listing subtrees for replies from zero through one
less than the remaining excess. Complete hits and the end of
the probe allowance need no further tokens.

For each proposed tree and basis row form the gain `s+i+L`.
As in the [single-location certificate](crj-randomized-replay.md#exact-certificates-from-proposed-orders),
solve the matrix and its transpose with right-hand side one.
The [verifier](../bench/vldb/crj/postings/group_adaptive.py)
normalizes the resulting weights and prices the prior by the
recursion above. Separately it simulates the tree mixture on
all 84 compositions. For any later last occupied rank, a draw
that stops immediately uses no incumbent probes. All other
draws use at most three. Its expected regret is therefore at
most `h−5+3 Pr(start probing)`. Mandatory placements finish
below the old cost. We accept only if the full upper bound
matches the lower bound exactly.

| Weighing cost | Ordered optimum | Swap construction | Adaptive optimum | Later-rank bound | Trees | Positive prior entries |
|---|---:|---:|---:|---:|---:|---:|
| Probes | 54.102264 | 54.099683 | 54.076849 | 53.155621 | 61 | 57 |
| Probes and words | 57.097290 | 57.094797 | 57.072973 | 56.147953 | 62 | 57 |

These comparisons hold the accounting convention fixed within
each row. The [optional search](../bench/vldb/crj/postings/group_adaptive_search.py)
prices deterministic adaptive trees during a floating-point
simplex search. An initial attempt with a 10,000-pivot limit
did not finish the charged case. An early version also placed
a later occupied rank first in the initial basis, violating
the intended feasibility of the starting point. We sorted the
rows by rank and regenerated both certificates. The verifier
does not import the floating-point search code.

## Prior work and limitations

Lidbetter and Lin study [multiple objects at multiple
locations](https://arxiv.org/abs/1710.05332), including a regret
criterion against an informed searcher. Their multi-look model
extracts one object per successful inspection. Our probe reveals
the entire excess at once. We compare against an existing rank
order and may certify the result by completing the opposite
side. See also the [earlier search-game references](crj-randomized-replay.md#interpretation-and-prior-work).
We make no priority claim for adaptive search, decision-tree
pricing or minimax reasoning.

At 1,024 labels the charged swap construction reduces the
ordered value by only 0.00003843 logical accesses. Whether a
different adaptive policy makes the improvement substantial on
large instances remains open. The exact enumeration here handles
128 labels by restricting the prior and separately covering
later ranks. It does not establish an efficient solver for
general layouts. The model omits dispatch, random bits, tree
storage, branch prediction, cache traffic and graph traversal.
This evidence gives no reason to enable a runtime optimization.

## Reproduction

All steps use Python's standard library. The first two commands
suffice for verification. The [tests](../bench/vldb/crj/postings/test_group_adaptive.py)
simulate every split over the first five ranks in three games,
including a pair adjacent to a word boundary. They also check
malformed certificates and compare a separate tree generator
against the best-response calculation.

```sh
root=bench/results/crj-posting-oracle/sign-random
python3 -B -m unittest bench.vldb.crj.postings.test_group_adaptive
python3 -B -m bench.vldb.crj.postings.group_adaptive_report | cmp - "$root/adaptive.json"
```

Optional discovery can return different optimal supports. Compare
the verified fractions instead of requiring identical trees.

```sh
tmp="$(mktemp -d)"
python3 -B -m bench.vldb.crj.postings.group_adaptive_search > "$tmp/trees.json"
python3 -B - "$tmp/trees.json" <<'PY'
import json
from pathlib import Path
import sys
from bench.vldb.crj.postings.group_adaptive import verify
from bench.vldb.crj.postings.group_random_report import DIRECTORY
trees = json.loads(Path(sys.argv[1]).read_bytes())
reference = json.loads((DIRECTORY / "adaptive.json").read_bytes())
for name in ("charged", "free"):
    result = verify(name == "charged", trees[name])
    assert result["regret"] == reference[name]["exact_128_labels"]["regret"]
PY
```
