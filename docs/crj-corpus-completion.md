# Typed completion at a fixed WDBench deadline

Both [full main controls](../bench/results/crj-corpus/order/deadline-controls.json)
complete 1,211 of the 2,658 attempts. Reporting a faster median among
completed queries alone can reward dropping difficult results.
Reporting the median across all request durations can reward failing
quickly. The [completion analysis](../bench/vldb/crj/corpus_completion.py)
keeps all 2,658 attempts in the denominator. A failed or capped
response never earns a typed completion.

```mermaid
flowchart LR
    subgraph Before
      T[Typed clocks on complete answers] --> Q[Conditional quantiles]
      A[All attempt clocks] --> W[Exchange duration]
    end
    subgraph After
      T --> Y[Typed answer indicator]
      W --> D[Completion by deadline]
      Y --> D
      R[Potential restart recipients] --> B[Sharp count bounds]
      D --> B
      D --> I[Restricted mean time to a typed answer]
      W --> J[Whole-job decomposition]
    end
```

Let $w_i$ be the outer request duration, which starts after worker
readiness and ends before client answer validation. Define $T_i=w_i$
when the response passed the typed checks and $T_i=+\infty$ otherwise.
Each deadline uses the same observed exchange. These are offline
sensitivity calculations. They do not simulate a new timeout
configuration or a new cache history.

| Deadline | Embedded typed by deadline | HTTP typed by deadline | HTTP including possible restart delay |
|---:|---:|---:|---:|
| 1 ms | 232 | 46 | 46 |
| 10 ms | 515 | 555 | 445–555 |
| 100 ms | 844 | 864 | 693–864 |
| 1 s | 1,153 | 1,165 | 929–1,165 |
| 10 s | 1,204 | 1,203 | 956–1,203 |
| 60 s | 1,211 | 1,211 | 1,163–1,211 |

The empirical completion fraction is
$F(t)=\sum_i [T_i\le t]/n$. Neither main control reaches a 50%
typed-completion fraction at any finite time. Their ordinary typed
and all-exchange quantiles remain useful and have separate denominators
in the [order study](crj-corpus-order.md).
At the original 60 s engine timeout $H$, define

$$
R(H)=\frac{1}{n}\sum_i \min(T_i,H)
    = H-\frac{1}{n}\sum_{i:T_i\le H}(H-T_i)
    = H-\int_0^H F(t)\,dt.
$$

In the middle expression, omitted terms contribute zero. The main
control restricted means are 32.822 s for embedded and 32.797 s for
HTTP. The latter ranges from 32.797 to 33.864 s under the restart
model. A query that returns a failure in 1 ms incurs the same
restricted wait as a timeout. Its actual 1 ms wall time still enters
the job accounting.

## What can restart costs change?

The [order analysis](crj-corpus-order.md) defines a relaxed allowance
$B$ for all unobserved launch overhead. It uses the job residual plus
one second for UTC truncation. Allow nonnegative nanosecond costs
summing to at most $B$ on the first request following each aborted
worker. The initial launch is outside this restart model. Client
checking, reaping, packaging and other overhead also contribute to
the residual. The resulting bounds are deliberately broad.

For a typed restart recipient meeting deadline $t$, the cheapest
delay that pushes it beyond the deadline is $t-w_i+1$ ns. Sorting
these costs and taking the longest prefix that fits $B$ removes the
largest possible number of completions. Every set of the same size
costs at least as much. Applying those delays gives the lower endpoint
and assigning zero gives the upper endpoint. For the integrated count
through $H$, a recipient can lose up to $\max(0,H-w_i)$ ns of area,
one unit per added nanosecond. The greatest total loss is the smaller
of $B$ and the sum of those slacks. Both constructions are attainable
in this model. Different deadlines need not share one attaining
allocation.

The paired report includes candidate minus control ranges under
independent allocations to the two jobs. It also evaluates the
observed count gap at every completion time through $H$, keeping
the first occurrence of each signed extreme and both signed
integrals. A direct sum of per-query restricted waits independently
checks the integral identity. The sign of an aggregate does not erase
losses on individual queries.

## Reconciling wall time

The candidate report splits the 2,658 slots into the ten
observer-selected cases and the 2,648 other cases. It preserves every
status transition and the duration of failures. For each pair,

$$
\Delta J=\Delta W_{\rm active}+\Delta W_{\rm outside}+\Delta U,
\quad U=J-\sum_i w_i,
$$

where $J$ is the whole job duration and $U$ is the measured residual.
The identity is exact on the published clocks. Whole-job differences
can have up to two seconds of truncation uncertainty. Changes outside
the selected cohort remain in the descriptive totals. There is no
randomized basis for attributing them to CRJ.

```sh
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus_completion.py" "$b" --verify "$b/order/deadline-controls.json"
python3 -B -m unittest discover -s "$c" -p 'test_corpus_completion.py'
```

For a policy with a published comparison, use the following commands
with that policy and interface. The full ledger can be regenerated
from the public receipts. Its SHA-256 appears in the paired report.
Blank typed deltas mean a pair lacked matching complete answers. The
ledger retains both statuses, wall clocks, known row counts, worker
and request positions, measured peaks, restart exposure and signed
deltas. Setting the completion flag requires both interfaces.

```sh
python3 -B "$c/corpus_completion.py" "$b" --policy "$policy" --verify "$b/order/deadline-$policy.json"
python3 -B "$c/corpus_completion.py" "$b" --policy "$policy" --rows "$mode" > "$ledger"
```
