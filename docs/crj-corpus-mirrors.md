# What mirrored CRJ trials control

[Measured timings and worker generations](crj-corpus-mirror-results.md) ·
[A minimax schedule for follow-up trials](crj-corpus-balance.md)

The [cohort verifier](crj-corpus-cohorts.md) checks starts, failures,
typed bags and traversal counts. The [mirror analysis](../bench/vldb/crj/corpus_mirrors.py)
asks two additional questions. Do per-query latency differences persist
under the reversed policy order? How much elapsed-time skew can remain
when launch positions are balanced?

## Design

The timing driver selects the ten eligible slots from the earlier
embedded observer. Each of eight policies runs the ten queries once
in frozen order per launch. It issues no warmup. Each block consists
of one policy order followed by its reverse. The second block rotates
the starting policy by one. This gives two passes per block and four
per policy, with 320 scheduled requests per interface.

```mermaid
flowchart LR
  subgraph Before
    A[Ordered trial archive] --> V[Verify schedule and typed bags]
    V --> M[Arithmetic medians within blocks]
  end
  subgraph After
    V --> P[Four matched clocks per query and policy]
    P --> H[Half and block losses]
    P --> C[Order sensitivity]
    P --> S[Prefix clocks and restart skew]
    V --> D[Separate larger-cap diagnostics]
  end
```

The control `main` runs the frozen main binary. The `disabled` policy
uses the same release binary as the six CRJ policies with traversal
optimization disabled. Contrasts with `main` include build differences.
Contrasts with `disabled` isolate the release policy switch more
closely. The cases that yield complete, matching typed answers for all
eight arms in all four passes form the timing intersection. The slot
ledger retains every exclusion, wall clock and recorded failure.
A query that changes from timeout to a cap failure contributes no
successful latency comparison.

The earlier report takes the median of two timings per arm in a block.
The new diagnostic takes a geometric ratio of matched clocks to study
multiplicative drift. Both are retained. For control \(r\), alternative
\(a\), block \(b\) and query \(i\), let

\[
 G_{i,a|r,b}=\sqrt{\frac{T_{i,r,b,0}T_{i,r,b,1}}
                         {T_{i,a,b,0}T_{i,a,b,1}}}.
\]

A value above one favors the alternative. The ordinary contrast is the
geometric mean across both blocks. Four individual differences use
alternative minus control, in chronological block then pass order.
The output records all-pass wins and losses, block disagreements and
changes of sign under the sensitivity adjustment below.

## A check for nonlinear position drift

Within a block number policy launches \(j=0,\ldots,15\) and center
their positions at \(x=2j-15\). The reverse pass uses \(-x\).
Consider a sensitivity model for a fixed query,

\[
  \log T_{a,b}(x)=\theta_a+c_b+f_b(x)+\kappa x^2,
  \qquad f_b(-x)=-f_b(x).
\]

Here \(\theta_a\) is stable across blocks. The offset \(c_b\) and odd
drift \(f_b\) may differ between blocks. The quadratic coefficient must
be common to both. Averaging the two mirrored logs removes every odd
component. Subtracting the alternative from main removes the block
offset and leaves

\[
  \log G_{a|m,b}=\theta_m-\theta_a+\kappa D_{a,b},
  \qquad D_{a,b}=x_{m,b}^2-x_{a,b}^2.
\]

Main occupies the outermost pair in block zero and the innermost
pair in block one. Thus \(D_{a,0}>0>D_{a,1}\) for every rival.
Positive weights proportional to \((-D_{a,1},D_{a,0})\), normalized
to sum to one, remove that common quadratic term. The verifier derives
the reduced integer weights directly from the checked schedule.

| Rival | Block zero weight units | Block one weight units |
| --- | ---: | ---: |
| disabled | 4 | 1 |
| forward | 21 | 13 |
| reverse | 5 | 6 |
| heuristic | 5 | 11 |
| independent | 6 | 25 |
| paired | 1 | 9 |
| meeting | 1 | 28 |

For the adjusted comparison to disabled, divide each adjusted main
ratio by the adjusted main-to-disabled ratio. This retains the same
interpretation under the model. Main contributes to that adjustment.
The ordinary disabled comparison uses its own four direct pairs.
The [design code](../bench/vldb/crj/corpus_mirror_design.py) checks
the resulting coefficients against the constant, linear and quadratic
moments of launch ordinal. It evaluates each ratio as an integer root
of a rational number. Signs use exact integer comparisons. Printed
ratios are rounded down to millionths.

Large imbalances matter. The meeting adjustment puts 28/29 of the
weight on the second block. A block-specific shock can dominate that
estimate. The two blocks do not establish a stable policy effect or
a shared quadratic trend. No randomized assignment identifies a
causal speedup. This is an order sensitivity check.

## Elapsed time and unobserved overhead

A mirrored launch order balances position. A long timeout can still
place the next policy much later in elapsed seconds. For each query
and each reported log contrast let \(c_j\) be the coefficient on the
observation at chronological position \(j\), with zero elsewhere.
Let \(p_j\) be the sum of recorded request walls before that slot.
The actual start is \(t_j=p_j+\sum_{k\le j} u_k\) up to a common
origin, with \(u_k\ge0\) denoting unclocked work before slot \(k\).
The common origin cancels because \(\sum c_j=0\). Therefore

\[
 \sum_j c_j t_j=\sum_j c_j p_j+\sum_k u_k\sum_{j\ge k} c_j.
\]

Let \(U\) equal the interval from receipt to job end plus one second
for timestamp truncation, less all recorded request walls. Under
\(\sum u_k\le U\), multiply the smallest and largest coefficient
suffix sums, including zero, by \(U\). Adding these to the known
prefix term gives the extremal start differences. Concentrating
the budget at a single maximizing or minimizing gap attains each
endpoint under that relaxation. The implementation rounds outward
to whole nanoseconds. If a linear trend in log latency were driven by
elapsed seconds, its slope times this imbalance would enter the
contrast. Real launch, checking and cleanup costs are unobserved.

The ledger also retains worker generation, slot since the latest
start, read and memory counters, and differences in cumulative process
CPU ticks between adjacent observations in the same live worker.
An initial request, an abort without a sample or a restart can prevent
a meaningful tick difference. Missing values remain empty. Process
CPU differences include any intervening background work and are
quantized at the recorded tick rate. The memory high-water mark is
cumulative over the worker.

## Larger-cap controls

The [completed controls](crj-corpus-expanded.md) compare all 160
answers to HDT, including the previously capped rows.

The separate diagnostic run allows 1,000,000 rows and 512 MiB with a
180 s timeout. The standard arm keeps 100,000 rows, 32 MiB and 60 s.
The comparison retains both dispositions and checks complete typed
signatures independently against the ten HDT results. It compares
eligible event, edge, round, seek and count-probe counters where the
same policy appears in both diagnostics. The release worker for
larger answers is a different build, so changed behavior cannot be
assigned to the caps alone. Matching has no standard counterpart and
disabled has no larger-cap counterpart. These runs have diagnostics
enabled and supply correctness and work evidence only.

## Reproduction

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus_cohort.py" "$b" --complete --verify "$b/cohorts/summary.json"
python3 -B "$c/corpus_mirrors.py" "$b" --complete --verify "$b/cohorts/mirrors.json"
python3 -B "$c/corpus_mirrors.py" "$b" --rows ids > mirror-ids.tsv
python3 -B "$c/corpus_mirrors.py" "$b" --rows http > mirror-http.tsv
python3 -B -m unittest discover -s "$c" -p 'test_corpus*.py'
```

The mirror report binds the checked cohort summary and the regenerated
slot ledgers by SHA-256. The tests exercise all 32 launch positions
under known odd and quadratic drift, verify exact roots near ties,
enumerate extremal overhead placements, and reject reordered or
missing observations. Absent phases remain pending and fail
`--complete`.
