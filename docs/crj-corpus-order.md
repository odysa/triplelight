# WDBench request order and HTTP restarts

The [full control receipts](../bench/results/crj-corpus/order/controls.json)
show **531 HTTP restarts** in 2,658 serial attempts. The 531 exchanges
stopped at the byte cap took 1,150.079 s inside the request timers.
Another 2,836.217 s across the job fell outside all request timers.
Assigning that entire residual to process startup would also charge
answer checking, cgroup accounting, shutdown and packaging to startup.

The [coverage study](crj-corpus.md) defines the one-boot store, software
and budgets. The [analysis](../bench/vldb/crj/corpus_order.py) uses only
its public receipts. Complete typed answers and all other dispositions
keep their original positions.

```mermaid
flowchart TD
    subgraph Before
      A[One serial request at a time] --> C[Per-request wall and typed clocks]
      A --> E[Worker end markers and peaks]
      A --> T[Whole-job UTC envelope]
    end
    subgraph After
      C --> S[Original and reversed prefix sums]
      E --> F[Locate requests after aborts]
      F --> Q[Quantile bounds on possible restart cost]
      T --> Q
      C --> Q
      C --> P[Four-way typed comparison]
      T --> P
    end
```

## Three timing populations

| Frozen control | Embedded IDs | HTTP |
|---|---:|---:|
| Complete typed answers / attempts | 1,211 / 2,658 | 1,211 / 2,658 |
| Typed clock p50 / p95 / p99 in ms | 2.235 / 669.096 / 5,117.980 | 13.356 / 774.453 / 3,728.806 |
| All exchange wall p50 / p95 / p99 in ms | 48.331 / 3,675.344 / 18,805.488 | 53.063 / 3,756.847 / 13,947.126 |
| Process starts / restarts | 1 / 0 | 532 / 531 |
| Maximum worker cgroup peak in bytes | 12,884,901,888 | 8,144,588,800 |
| Whole job in seconds | 2,796 | 5,547 |
| Attempted / typed requests per job second | 0.950644 / 0.433119 | 0.479178 / 0.218316 |

The typed clock measures embedded execution through ID visitation or
HTTP through the last body byte. The outer request clock includes the
supervisor exchange even on failure. Both start after worker readiness.
The job clock includes all starts and checkers. Rates are serial. Worker
peaks cover the entire lifetime of one cgroup, which can serve multiple
queries. HTTP worker peaks at p50, p95 and p99 were 3,161,030,656,
5,936,046,080 and 7,115,218,944 bytes respectively. The embedded control
hit the 12 GiB cgroup limit with 9,949 memory.max events. Neither control
had a worker OOM kill.

A fresh HTTP process verifies cardinality before its first measured
request. Of the 531 requests after a restart, 248 completed with typed
answers, 155 hit the memory budget, 97 triggered another byte overrun,
24 exceeded the row limit and seven involved unsupported blank nodes.
Ninety-seven workers served just one attempt. None of the ten observed
CRJ cases immediately followed a restart.

| HTTP typed completions | Cases | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|---:|
| First request after a restart | 248 | 15.458 | 954.800 | 7,715.495 |
| All other slots | 963 | 13.261 | 761.573 | 3,113.887 |

The groups contain different queries. Their tail gap cannot identify
a causal cold-cache penalty. Even a freshly started process can read
pages retained by the OS.

## Head-of-line effects

Consider the submitted list as one serial batch available at time zero.
Let $w_i$ be the measured wall time of exchange $i$, using one-based
positions among $n$ attempts. The earlier exchanges contribute
$\sum_{j<i}w_j$ to the time before exchange $i$ can begin. Summing over
all recipients gives

$$
 B=\sum_{i=1}^{n}(n-i)w_i .
$$

For the typed recipients alone, replace $n-i$ with the number of later
typed completions. All predecessors still contribute, including every
failure. These are measured service contributions to batch delay. The
closed-loop driver submits one query at a time and supplies no arrival
trace for a concurrent queue.

| Predecessor outcome | Cases | Wall s | Mean contribution per attempt s | Per typed recipient s |
|---|---:|---:|---:|---:|
| Byte cap | 531 | 1,150.079 | 554.442 | 551.415 |
| Memory limit | 752 | 776.471 | 416.101 | 413.212 |
| Typed | 1,211 | 353.252 | 194.587 | 192.905 |
| Row cap | 116 | 150.101 | 74.597 | 74.254 |
| Timeout | 4 | 240.088 | 62.443 | 64.042 |
| Unsupported blank nodes | 44 | 40.791 | 20.012 | 19.815 |
| Total | 2,658 | 2,710.783 | 1,322.183 | 1,315.642 |

Reversing the list **arithmetically**, holding each outcome and duration
fixed, raises the HTTP mean contribution to 1,387.580 s per attempt and
1,394.849 s per typed recipient. The identity
$B+B_{\rm reverse}=(n-1)\sum_i w_i$ checks both directions. A second
check for $t$ typed recipients gives $t\sum_i w_i-\sum_{i\ {\rm typed}} w_i$.

Holding the abort set fixed while reversing adjacency changes restart
exposure for 854 query IDs. Both orders would expose 531 slots, only 104
in common. Two eligible IDs, `c2rpqs/234` and `c2rpqs/123`, would now
immediately follow an abort. A physical reversal could also change query
times, cache contents and outcomes. This exercise measures sensitivity
to position under fixed service.

## Sharp bounds with unobserved restart time

One cannot reconstruct individual restart durations from aggregate job
markers. A useful question is how far the reported quantiles *could*
move under a specified allocation of unmeasured time.

Let $T$ be the difference between two whole-second UTC markers. Assuming
no clock jump, a conservative residual budget in seconds is
$U=T+1-\sum_i w_i$. For the HTTP control this gives 2,837.217 s, or at
most 5.3432 s **on average** across 531 restarts. The lower bound is zero
because the receipts do not itemize other costs.

Allow nonnegative increments $d_i$ on an eligible set $S$, with
$\sum d_i\le U$. For launch costs let $S$ contain only the immediate
successors of worker aborts. For a broader sensitivity include the
aborted exchanges too, allowing cleanup there. The initial launch is
outside these models. So is general per-response typed checking.

For nearest-rank percentile $p$ let $k=\lceil pn/100\rceil$. To reach a
target $q$ at rank $k$, at most $k-1$ values may stay below it. At least

$$
 m=\max(0,\ |\{i:w_i<q\}|-k+1)
$$

entries must rise. If fewer than $m$ eligible values are below $q$, the
target is impossible. Otherwise choose the $m$ largest eligible values
below $q$. Exchanging any chosen smaller value for an unchosen larger
one weakly reduces the cost. Thus the minimum required budget is
$m q$ minus their sum. Raising exactly those entries to $q$ attains
the bound. Binary search over integer nanoseconds gives the largest
feasible target. Setting all increments to zero attains the lower
bound. Each percentile is optimized separately and the maxima need
not hold simultaneously.

| HTTP service model | p50 ms | p95 ms | p99 ms |
|---|---:|---:|---:|
| Observed wall, all attempts | 53.063 | 3,756.847 | 13,947.126 |
| Upper bound with restarts | 239.279 | 26,570.475 | 114,804.553 |
| Upper bound with cleanup and restarts | 248.589 | 28,121.355 | 120,144.269 |

These are sharp for the relaxed allocation constraints. Finite startup
times, checking and collection narrow what a real run can attain. In
particular, the loose upper tail can exceed the query deadline since
startup and cleanup occur outside that deadline. The
[tests](../bench/vldb/crj/test_corpus_order.py) exhaust all allocations
of at most three integer units on every restart mask for one to four
slots with costs drawn from one, two and four.

## Reversed interface order

The control ran embedded IDs first, then an embedded observer, then
HTTP. Embedded query clocks for the 1,202 completed cases outside the
active set fell from 284.490 to 271.809 s between control and observer.
The nine completed active clocks rose from 45.927 to 47.387 s. The
observer also used a different binary and emitted diagnostics. This
contrast illustrates background variation without estimating a pure
order effect.

The per-policy replay reports positions, restart exposure and all
attempt statuses. It compares identical typed bags separately in each
interface. A joint sensitivity calculation restricts **both** interfaces
to the same four-way typed intersection and uses their separate sums.
When the candidate runs HTTP before IDs, the two orders cross. Suppose
the later interface in the control pair incurs multiplier $a$ and the
later interface in the candidate pair incurs $b$. If $\theta_H$ and
$\theta_I$ are the respective control-to-candidate ratios absent order
effects, the two observed ratios become $a\theta_H$ and $\theta_I/b$.
Their geometric mean is

$$
 \sqrt{\theta_H\theta_I}\sqrt{a/b}.
$$

Only a common multiplicative order effect cancels. Unequal intervening
work, cache residency, restarts and interface-specific costs make this a
sensitivity diagnostic. A single pass cannot isolate an order effect or
justify pooling the underlying engine and HTTP clocks. The verifier
omits this geometric mean for equal interface orders.

## Reproduce

```bash
b=bench/results/crj-corpus
c=bench/vldb/crj
python3 -B "$c/corpus_order.py" "$b" --verify "$b/order/controls.json"
python3 -B "$c/corpus_order.py" "$b" --rows full-crjmain-http-base > http-control.tsv
python3 -B "$c/corpus_order.py" "$b" --policy meeting
python3 -B -m unittest discover -s "$c" -p test_corpus_order.py
```

`--rows` retains every query ID, status, exchange clock, available
typed clock and known result size, with both worker slot and cgroup
peaks. Blank cells mean unavailable measurements. Add `--complete` to
a policy report to require both interfaces. Until then its `pending`
field names the missing sweeps.
