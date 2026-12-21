# What a posting-price fit can hide

[Recomputed price tables](../bench/results/crj-corpus/v3/prices.md)

Two policies attained both endpoint minima on **every** eligible,
positive-work training query and held-out scale. A deterministic
choice between them mattered on a different family. On the fifteen
tail cases `union-meeting` spent 215,388 deliveries and
`seal-meeting` spent 76,296, at the same 76,296 distinct postings.
The per-query gap reached a factor of 32.81. Scaling up the original
training shapes did not expose this risk.

We consider a distribution over observed schedules fixed before
seeing a query or the relative price of an uncached read. This
quantifies a policy choice under model uncertainty. The comparator
can select the best **recorded alternative** independently on each
query at each price. It can be much more expensive than a minimum
feasible certificate from the [offline oracle](crj-posting-oracle.md).
The [offline study](crj-corpus-price-offline.md) uses a narrower
class of schedules to evaluate actual prefix optima. Here we make
no claim about unobserved traversals or elapsed time. All randomized
choices use expectations computed from the recorded schedules.

```mermaid
flowchart LR
    subgraph Before
      A[Per-query deliveries and purchases] --> B[Exact winner intervals by price]
    end
    subgraph After
      C[Synthetic training counts only] --> D[Fixed policy and all pure ties]
      D --> E[Held-out scales, tails and conflicting cases]
      D --> W[WDBench scoring on the same binaries]
      W --> L[All comparable arms for sensitivity]
      L --> F[Omit one ID, fit on the rest]
      F --> G[Score omitted ID with locked weights]
    end
```

## Scoring a fixed choice

For query \(q\) and alternative \(a\), let \(E_{qa}\) count charged
events delivered to roots. Let \(U_{qa}\) count distinct purchased
postings. One posting can feed several deliveries. At evaluation
price \(p\ge0\), its recorded work is \(E_{qa}+pU_{qa}\). The
evaluation price may differ from the parameter that produced the
trace. Repricing never changes a recorded schedule.

A fixed distribution \(x\) over alternatives yields expected
counts \(\bar E_q,\bar U_q\). A pure choice has unit mass on one
alternative. Denote the separate per-query minima by
\(e_q=\min_a E_{qa}\) and \(u_q=\min_a U_{qa}\). For a fixed
cohort, with each recorded query occurring once, the largest
possible ratio over all prices, interpreted as a supremum, is

\[
 \sup_{p\ge0}
 \frac{\sum_q(\bar E_q+p\bar U_q)}
      {\sum_q\min_a(E_{qa}+pU_{qa})}
 =\max\left\{\frac{\sum_q\bar E_q}{\sum_q e_q},
             \frac{\sum_q\bar U_q}{\sum_q u_q}\right\}.
\]

The denominator is at least \(\sum_q e_q+p\sum_q u_q\). Dividing by
that lower bound gives a weighted average of the two endpoint
ratios. The first endpoint is attained at price zero. The second
is the limit as price tends to infinity, since the alternative set
is finite. These arguments require positive denominators. We retain
ineligible, failed or zero-work observations outside comparisons
with an undefined endpoint.

Allowing **arbitrary frequencies on these same queries** changes
the right side to
\(\max_q\{\bar E_q/e_q,\bar U_q/u_q\}\). For any mixture of query
frequencies the total ratio at a fixed price is a weighted average
of the individual ratios, using each query's best cost as part of
its weight. Concentrating frequency on one query reaches the
desired endpoint or limit. The same formula holds for prices that
vary by query. The comparison uses expected counts. It assumes the
test distribution and prices do not react to the realized random
choice.

## Choosing a distribution and checking its optimum

A pure policy minimizes its larger normalized endpoint, with the
first policy in the registered order breaking ties. For pooled
counts, represent each policy by its two endpoint ratios. The
achievable pairs are their convex hull. Moving southwest from an
interior point improves both coordinates, so some optimum lies on
the boundary. On an edge the maximum of the two coordinates is
piecewise affine. It attains its minimum at a vertex or at an
intersection with the diagonal. It suffices to enumerate the pure
points and every pair straddling the diagonal. The
[solver](../bench/vldb/crj/corpus_v3_robust.py) also returns the
entire interval of supporting weights \(\lambda\in[0,1]\) for
which every recorded point \((x_a,y_a)\) satisfies
\(\lambda x_a+(1-\lambda)y_a\ge r\), where \(r\) is the reported
value. This inequality extends to every mixture and lower bounds
its maximum coordinate.

With arbitrary query frequencies, each query supplies two rows
of normalized costs in a matrix \(M\), one column per policy.
We solve the standard [finite matrix game](https://web.stanford.edu/class/msande211x/Lecture07LPML.pdf)
\(\min_x\max_i (Mx)_i\) over probability vectors. For the positive
matrix here, the packing program
\(\max\{\mathbf1^\top z: Mz\le\mathbf1,\ z\ge0\}\)
has reciprocal optimal value. Dividing a choice by its maximum
cost gives a feasible packing. Normalizing a nonzero feasible
packing by its mass gives a choice with maximum cost at most
the inverse mass.

The [exact tableau](../bench/vldb/crj/corpus_price_game.py) uses
[Bland's pivot rule](https://doi.org/10.1287/moor.2.2.103)
with rational arithmetic. A verifier checks probability vectors
\(x,y\) against the original matrix. The inequalities
\(Mx\le r\mathbf1\) and \(y^\top M\ge r\mathbf1^\top\)
prove both bounds directly. The pooled calculation is also
cross-checked against this solver. These are standard optimization
tools. The experiment tests how the choice of comparator and
evaluation workload changes the interpretation of recorded CRJ
traces.

### Why two policies and a good fitted ratio can both fail

Consider three queries and three alternatives. Every query costs
one purchase. Deliveries are four on the diagonal and one
elsewhere. This is an algebraic example with no claim of graph
realizability. Each alternative has pooled ratio two. If any
query can dominate, the ratio of a mixture is
\(1+3\max_i x_i\). The only way to attain two is to give all
three alternatives equal mass. If query \(i\) is held out, the
unique optimum on the other two queries places all mass on
alternative \(i\). Each omitted query then costs four times its
minimum at price zero. The [regression tests](../bench/vldb/crj/test_corpus_v3_robust.py)
also compare independent two-arm crossing enumeration with both
solvers over 625 small panels, verify that held-out values cannot
alter the training choice and reject corrupted certificates.

## Synthetic transfer with a fixed tie rule

The [training decision](../bench/results/crj-corpus/v3/training.json)
has SHA-256
`1359ee7ad0cb46449ac05346e979561d5ff5d71c10d07f9a409b259a0e7073ec`.
[Commit b2546716426db4ecc79324de197c5ac9cf6852f0](https://github.com/odysa/triplelight/commit/b2546716426db4ecc79324de197c5ac9cf6852f0)
froze that digest, the tie rule and the evaluation sets. The public
branch was pushed at 10:42:49 UTC on 2026-12-21. The first WD2
pricing run began at 10:55 UTC that day. The choice was
computed from the existing
[posting campaign](../bench/results/crj-posting-prices/) before
scoring the WD2 cost runs. Training reconstruction checks the
synthetic graph and query digests, typed results, controls, worker
fingerprints, per-event attribution and cross-interface counts.
Ten policies share these binaries across all evaluated cohorts.
Use both paired and meeting variants of union, seal and the three
weighted strategies. Memoized policies lack matching training
receipts. They enter only the separate WDBench sensitivity
analysis.

The fixed policy is `union-meeting` for both objectives and both
pure and randomized fits. The equally optimal pure choice
`seal-meeting` is retained as a sensitivity check. Since the
training optimum is exactly one, **every** optimal mixture is
supported on these two policies. Each normalized endpoint is at
least one, so a mixture with value one can put positive mass only
on policies minimizing every endpoint. The same proof works for
the pooled fit because all per-query excesses are nonnegative.

| Split | Included / assigned | Policy | Deliveries | Purchases | Pooled ratio | Worst ID ratio |
|---|---:|---|---:|---:|---:|---:|
| Training | 45/54 | Both | 39,975 | 5,592 | 1 | 1 |
| Held-out scales | 45/54 | Both | 149,679 | 11,022 | 1 | 1 |
| Tails | 15/15 | Union | 215,388 | 76,296 | 2.8231 | 32.8119 |
| Tails | 15/15 | Seal | 76,296 | 76,296 | 1 | 1 |
| Tradeoff | 6/6 | Union | 267,410 | 5,388 | 9.8089 | 10.9292 |
| Tradeoff | 6/6 | Seal | 27,262 | 5,388 | 1.0015 | 1.0317 |

On training and held-out scales, six cases each lacked an eligible
batch and three each had a zero endpoint. On the tails the two
training winners differed on twelve IDs. On the tradeoff cases
they differed on all six. At prices 1, 4 and 16, Seal's excess
work above per-query choice on the tradeoff family was respectively
0, 22 and 118. Equal training scores can conceal a material choice
even when the held-out scales agree. These synthetic families were
already available when designing this analysis. This is a transfer
diagnostic, with retrospective access to those earlier results.

## WDBench results

All ten core queries supplied complete, positive observations under
all ten transferable policies on each interface. The embedded and
HTTP counts agree. Each result below uses one observation per ID.
No tuning on WDBench changed the recorded training choice.

| Training tie | Deliveries | Distinct postings | Worst pooled ratio | Worst ID ratio | Excess at each of 1, 4, 16 |
|---|---:|---:|---:|---:|---:|
| Union meeting, selected | 602,923 | 70,890 | 1.070177 | 1.691252 | 31,229 |
| Seal meeting | 571,694 | 70,890 | 1.014747 | 1.015069 | 0 |

The price-zero comparator can choose the least delivery work on
each query, totaling 563,386 events. The limit at high prices uses
70,890 postings. Both pure training choices attain the latter. Their
largest ratios occur at the delivery endpoint.

### A relative loss and an absolute loss point to different IDs

[Sealing a covered frontier](crj-posting-prices.md#closed-frontier)
saved deliveries on nine IDs and tied on `c2rpqs/234`. It preserved
each query's posting count. On `/124` the change from 986 events to
583 accounts for the largest ratio, 1.691252. On `/143` the absolute
saving was 27,296 events, **87.4% of all saved deliveries**. The
price-4 policy generated the fewest events on this ID, 551,313
versus 559,621 for seal. This one query explains all 8,308 events
above per-query selection for the latter. The price-4 name describes
its internal setting. Evaluating that run at price zero charges
only its deliveries.

Sealing can also **increase** deliveries. Take three edges
$a \to s$, $a \to t$ and $t \to q$, one disjoint edge from $b$,
and a disjoint four-edge chain ending at $z$. Use positive reachability
demands $(a,z),(b,q),(s,z),(s,t)$ in that order. With one shared
posting cache and no evictions, both methods buy the same 20 postings
on the first two demands. Union next consumes the cached end marker
from $s$, settling the last demand too. Seal skips the third traversal
using the region closed by $a$. This region contains $t$, so that proof
no longer works on the last demand. Both next events are cached and
the scheduler delivers both before checking exhaustion. Total deliveries
increase from 21 to 22 even with identical purchases.

### When does the choice change?

Including memo in the six meeting schedules gives a pooled optimum
of 569,530 deliveries and 111,341 postings using weight 4 at the low
end. The crossing with seal is $2{,}164/40{,}451$, about 0.0535 per
posting. Above that point seal minimizes the **total**. Requiring it
to tie or win on **every ID** raises the threshold to
$4{,}675/14{,}137$, about 0.3307, set by weight 16 on `/143`.
The [exact price intervals](../bench/results/crj-corpus/v3/summary.json)
retain both endpoint ties. Aggregate savings at one price do not imply
the same per-query ranking.

A larger internal miss price can still buy more distinct postings
on individual queries. On `/129` the three weighted meeting schedules
bought 326, 330 and 322 postings. The same reversal appears on
`/125`, `/132` and `/133`. The offline minimum over feasible prefixes
is concave in price. This places no such monotonicity requirement on
the purchases of an approximate schedule.

### A small fitted improvement disappears out of sample

The following sensitivity refits on twelve measured schedules,
including the two memoized policies without synthetic training
receipts. The six meeting policies give the same fitted and held-out
ratios. All six paired-policy results stay in the
[recomputed tables](../bench/results/crj-corpus/v3/prices.md).

| Objective | Pure fit | Mixed fit | Pure held out | Mixed held out |
|---|---:|---:|---:|---:|
| Pooled, all prices | 1.014747 | 1.014648 | 1.014747 | 1.015026 |
| Arbitrary frequencies, all prices | 1.015069 | 1.014828 | 1.015069 | 1.017222 |

The pure fit selects seal meeting. Mixing in weight 4 meeting with
probability 2.567% for pooled counts or 1.600% for arbitrary
frequencies decreases the worst fitted ratio. The pooled mixture
also adds about 983, 4,098 and 16,559 expected work units at the
three finite evaluation prices, where the pure fit already minimized
every query. The held-out worst case for the mixture shifts to
`/127`. All folds draw on nine closely related queries from the same
snapshot. This is a sensitivity diagnostic. It does not imply that
randomization hurts other workloads or that the small fitted
differences would translate to latency.

## Replay

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus_v3_transfer.py" "$b" --train --verify "$b/v3/training.json"
python3 -B "$c/corpus_v3_transfer.py" "$b" --verify "$b/v3/transfer.json"
python3 -B "$c/corpus_v3_robust.py" "$b" --verify "$b/v3/risk.json"
python3 -B -m unittest discover -s "$c" -p 'test_corpus_v3*.py'
```

The training command reads only the registered training split and
binary contract. The second command first checks the complete
training artifact byte for byte. The third fits on the observed
panels and recomputes all leave-one-query-out choices. Exact
fractions are stored as pairs of numerator and denominator.
The accompanying [receipt protocol](crj-corpus-v3.md) documents
fallback handling, selection and the separate full-prefix oracle.
