# Less concentrated control weights for a future mirror trial

The [recorded design](crj-corpus-mirrors.md) rotated eight policies
between two mirrored blocks. Correcting common quadratic drift in log
latency then puts 28/29 of the main-versus-meeting weight on one block.
A different assignment with the **same 32 launches** bounds every
direct comparison to main or disabled at 3/4 per block. This is a
design result for a possible replication. The captured schedule and
all observed measurements remain unchanged.

```mermaid
flowchart LR
  subgraph Before
    A[Main first] --> B[Rotate by one for block two]
    B --> C[Meeting weight 28 of 29 on block two]
  end
  subgraph Proposed
    D[Controls fourth and fifth] --> E[Reverse first order for block two]
    E --> F[All direct control weights at most three quarters]
  end
```

Use the following first pass of each block. Run the reverse pass
immediately afterward within each block.

| Block | First pass |
| --- | --- |
| 0 | forward, reverse, heuristic, main, disabled, independent, paired, meeting |
| 1 | meeting, paired, independent, disabled, main, heuristic, reverse, forward |

## Minimax statement and proof

Consider exactly two blocks of eight policies, each with a forward
and reverse pass. Give each rival a direct contrast against a chosen
control with nonnegative weights summing to one, required to cancel
a common quadratic term in centered launch ordinal. Minimize the
largest block weight over all rivals. The optimum is **3/4** even
if two distinct controls must attain the bound simultaneously.

Number the first-pass positions from 0 to 7. Their squared centered
coordinates are \(v_j=(15-2j)^2\), decreasing strictly. Let the control
have first position \(r\). Write \(\sigma(j)\) for the second position
of the policy at \(j\). Since rivals cannot tie a control's squared
coordinate, cancellation requires opposite signs of their differences
from the control across blocks. Every rival preceding the control
must follow it in the next block and conversely. Counting positions
forces \(\sigma(r)=7-r\).

For a rival with absolute squared-distance gaps \(a,b>0\), the unique
canceling weights are \(b/(a+b)\) and \(a/(a+b)\). The larger weight is
an increasing function of \(\max(a/b,b/a)\). Consider the two sides
of the control separately. Matching each side's sorted gap magnitudes
in the same rank order minimizes the largest of these ratios. To see
this, take \(a\le b\) and \(c\le d\) paired crosswise. After switching
to \((a,c),(b,d)\), both forward ratios are at most \(b/c\), and both
inverse ratios are at most \(d/a\). Neither exceeds the previous
worst case. Removing inversions proves the claim.

Reflection \(\sigma(j)=7-j\) implements this matching on both sides
for every control rank. Under reflection the two gap magnitudes are
\(4|j-r|(15-j-r)\) and \(4|j-r|(1+j+r)\). Hence the worst weight for
rank \(r\) is

\[
 \max_{j\ne r}\frac{\max(15-j-r,\,1+j+r)}{16}.
\]

Evaluating ranks in order yields \(7/8,7/8,13/16,3/4,3/4,13/16,7/8,7/8\).
The middle ranks attain the single-control lower bound. Placing main
and disabled there simultaneously proves the two-control statement.

The [exact enumeration](../bench/vldb/crj/corpus_mirror_balance.py)
fixes anonymous policy labels in the first order and checks all 40,320
second orders, or 322,560 choices including a distinguished control.
It tests both gap signs directly. The frozen
[audit](../bench/results/crj-corpus/cohorts/balance.json) records
2,053 permutations in which some two controls can both form direct
comparisons against every rival. This count is over permutations,
without multiplying by the number of eligible control pairs.

## Scope

This objective concerns concentration of weights. If independent
launch log-errors have equal variance \(\sigma^2\), a direct contrast
with block weights \(w,1-w\) has variance
\(\sigma^2(w^2+(1-w)^2)\). The reflected design gives an upper bound
of \(5\sigma^2/8\), compared with \(785\sigma^2/841\) for the recorded
main-to-meeting weights under those assumptions. Observed noise could
be dependent or heteroscedastic. Reflection also repeats adjacency
relationships, so the design gives no protection against arbitrary
carryover or nonlinear elapsed-time effects. It does not establish a
runtime gain or an optimal schedule outside the stated class.

```sh
c=bench/vldb/crj
python3 -B "$c/corpus_mirror_balance.py" --verify bench/results/crj-corpus/cohorts/balance.json
python3 -B -m unittest discover -s "$c" -p 'test_corpus_mirror_balance.py'
```
