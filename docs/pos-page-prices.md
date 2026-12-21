# A page-space certificate for forward POS writes

On the [artificial 96-chain trace](pos-forecast-results.md#artificial-pressure-case),
the original pooled writer forecasts 526,558 pairs. We certify a
minimum of **520,415 pairs** under its separate page allocation and
terminal staging rules. Allowing an encoded terminal to join the
output vector directly changes the bound to **519,318**. A periodic
schedule then uses **521,016 pairs**, within 0.327% of the unknown
optimum for this precise allocator and trace.

The [certificate](../bench/results/vldb-pos-pages-v1/certificate.json)
describes synthetic schedules. The general byte-only
[departure lower bound](pos-departure-proof.md) of 451,583 pairs on
the same input allows a wider class of buffer organizations. The new
certificate needs disjoint, page-rounded prefixes. No change to the
engine, store representation or default policy is proposed here.

## The allocation rule

Each arriving frame has a known logical rank. One output pair writes
a contiguous sequence of logical ranks that arrive in increasing time.
For a run whose first k payload sizes are $w_i$, let its number of
resident pages be

$$
q(k)=\left\lceil\frac{\sum_{i=1}^k w_i}{512}\right\rceil+
     \left\lceil\frac{36k}{512}\right\rceil.
$$

The first term stores the payload, the second stores directory
entries. Runs have disjoint pages. There are $B=496$ pages and 96
prefix slots. We may relax the slot limit for lower bounds. The
witness schedules respect both constraints.

A completed run can be released at its last arrival. If the actual
writer waits for a later eviction, moving this release to the last
arrival only reduces subsequent occupancy. Pending prefixes stay
resident until that event. A singleton goes directly to output.

* In **staged** mode a nonsingleton must fit its last append before
  the writer releases the completed run.
* In **direct** mode the terminal can use a view of the encoded
  source, plus one view of its directory entry. The writer keeps
  the earlier prefix in the pool. Both sources must remain valid
  until the two output operations finish.

```mermaid
flowchart LR
    subgraph Staged
      A[Earlier prefix] --> B[Grant any extra pages]
      T[Final frame and entry] --> C[Copy both into pages]
      B --> C --> D[Submit two spans and release]
    end
    subgraph Direct
      E[Earlier prefix] --> F[Submit prefix with final views]
      G[Final frame and entry] --> F
      F --> H[Release after submission completes]
    end
```

## A separable inequality

Write $D$ for the vacant pages before one event, $D'$ for the vacancy
after it and $\Delta=D-D'$ for the change in occupied pages. A retained
append has $\Delta=q(k)-q(k-1)$ and needs at least $\Delta$ free pages.
A terminal has $\Delta=-q(k-1)$. Its minimum starting vacancy $e$ is
zero for a singleton or a direct terminal, and $q(k)-q(k-1)$ for a
staged nonsingleton.

For any function $H$ on the integer vacancies $0,\ldots,B$ define

$$
r(\Delta,e)=\min_{\substack{e\le d\le B\\0\le d-\Delta\le B}}
             \{d+H(d-\Delta)-H(d)\}.
$$

An empty domain excludes the interval. Otherwise add $r$ to the
occupied pages $B-D$ before the event. Because the actual vacancy
is a candidate in the minimum,

$$
(B-D)+r(\Delta,e)\le B+H(D')-H(D).
$$

The potential terms telescope between the initially empty and finally
empty pool. For $n$ events, including any explicit idles, the sum of
all charges is at most $Bn$. A retained prefix of length $i$ contributes
$q(i)(t_{i+1}-t_i)$ to the occupancy sum. Its local contribution
therefore depends only on the run. This gives a shortest path on
intervals, even though the pool is shared.

The [general verifier](../bench/vldb/packed_study/page_prices.py)
charges each interval a positive ticket $b$ plus the occupancy and
transition fees above. Let $W$ be the minimum path charge. Any feasible
schedule with $R$ output pairs satisfies $W\le bR+Bn$, giving the lower
bound $\lceil(W-Bn)/b\rceil$. We also retain the minimum number of
intervals with only per-run capacity. This protects against a weak
ticket, as exposed by the [initial small-case failure](../bench/results/vldb-pos-pages-v1/pilot.txt).
The shortest path scans each legal interval once. The fee table is
lazy and each new transition takes at most $B+1$ vacancy checks.

## The finite 96-chain certificate

The stress trace contains $N=4{,}896{,}750$ records, each with a 512-byte
body and 36-byte entry. The first 95 chains have 51,008 records each.
The last has 50,990. Append 18 idle events at its missing positions.
This pads the trace to $n=96\cdot51{,}008$, a relaxation that debits
the extra events and makes every intra-chain gap exactly 96.

Here $q(k)=k+\lceil9k/128\rceil$. Retained steps consume one or two
pages. Choose $H(0)=0$, $H(1)=1$ and for $d\ge2$ choose

$$
H(d)=d+\min\{H(d-1),8+H(d-2)\}.
$$

Consequently the one-page fee is at least zero and the two-page fee
is at least $-8$. At a terminal, the checker explicitly minimizes over
the legal starting vacancies. Write $C(m)$ for the total charge of a
run of length m. Its occupancy term is $96\sum_{i=1}^{m-1}q(i)$.

| Terminal rule | Legal lengths | C(9) | C(10) | Supporting line for every length m |
|---|---:|---:|---:|---:|
| Direct | 1–464 | 4,261 | 5,230 | $969m-4460$ |
| Staged | 1–463 | 4,270 | 5,240 | $970m-4460$ |

The [independent checker](../bench/vldb/packed_study/page_check.py) enumerates
every length up to the respective cap. For slope $a$ in the last column,
summing over all runs proves

$$
R\ge\left\lceil\frac{aN-2{,}428{,}796{,}928}{4460}\right\rceil.
$$

### Why the stationary fees cannot give a better bound here

Fix the padded grid and permit arbitrary vacancy potentials, constant
over time. Consider the relaxation that tests only the aggregate
inequalities above and legal interval partitions. For a run length
$m$ equal to 9 or 10, take an artificial cycle of vacant-page states.

1. Start at $s=0$ for direct service or $s=1$ for staged service.
   The terminal frees $m$ pages since $q(m-1)=m$.
2. Take a two-page step followed by $m-2$ one-page steps. The cycle
   returns to $s$.

Each local transition is legal in the fee minimization. Its order in
this artificial cycle does not need to match physical time. We are
bounding a **sum of local minima**. For every $H$, the sum of these
fees is at most the sum of starting vacancies along the cycle, by
telescoping. The direct ceilings are 37 and 46. Staging adds $m$ to
each. Adding the occupancy term gives exactly the C(9) and C(10)
entries in the table. The chosen potential attains both ceilings.

A chain of length $L$ admits any number of runs between
$\lceil L/10\rceil$ and $\lfloor L/9\rfloor$ using lengths 9 and 10.
For $k$ such runs take $L-9k$ tens. The checker constructs the following
partitions across all 96 chains.

| Rule | Nines | Tens | Pairs | Slack under the aggregate budget |
|---|---:|---:|---:|---:|
| Direct | 296,430 | 222,888 | 519,318 | 4,458 |
| Staged | 307,400 | 213,015 | 520,415 | 328 |

These partitions satisfy **every** aggregate stationary vacancy test
simultaneously. They show exactly where this class of lower bounds
stops. The partitions can still violate capacity at particular events.
The argument leaves room for time-varying prices, constraints coupling
different runs, and a stronger treatment of the 18 idle positions.

## Constructive comparison

Index grid positions from zero. For modulus $P$, stride $b$ and offset
$o$, set $a=96b\bmod P$. Close a run at its chain end or when

$$
(bt+o)\bmod P<a.
$$

A chain's phase advances by $a$ at each visit. Between wraps the
steady-state retained length after an event is the phase divided by
$a$ and rounded down. All runs have at most ten frames. Starting
from an empty pool or truncating a chain can only decrease occupancy.
We verify all phases and replay all 4,896,750 nonidle events using the
earlier generator and input hash.

The [exploratory search](../bench/vldb/packed_study/page_cycle.py)
examined 2,646 coprime stride and period pairs with $P\le1500$ and
$9.20<P/a<9.54$. We chose the lowest long-run release frequency within
each budget, then minimized the finite count over offsets. This search
does not establish an optimum over all periods. Every span has fewer
than 64 views, including any final view, so the forecast takes exactly
two calls per pair plus the header and footer.

| Policy | (P,b,o) | Peak pages | Pairs | Calls | Page grants | Staged bytes |
|---|---|---:|---:|---:|---:|---:|
| [Original size0](pos-admission-results.md) | — | 496 | 526,558 | 1,053,118 | 5,423,290 | 2,683,414,068 |
| Staged | (121,14,16) | 495 | 526,182 | 1,052,366 | 5,422,892 | 2,683,408,040 |
| Direct | (47,26,5) | 496 | 521,016 | 1,042,034 | 4,896,730 | 2,397,902,232 |

Both periodic schedules peak at 86 slots. Forcing the direct schedule
through the staged allocator would require 497 pages at **104,135
arrivals**. The terminal assumption determines feasibility. A source
lifetime problem, a partial write or an inability to submit the
extra views can invalidate a physical implementation.

## Reproduction and related work

```sh
p=bench/vldb/packed_study
python3 -B "$p/page_check.py" --verify bench/results/vldb-pos-pages-v1/certificate.json
python3 -B -m unittest discover -s "$p" -p 'test_page*.py'
```

The small verifier enumerates all 3,840 five-frame traces from every
permutation and two payload widths. For both terminal modes and two
potentials it replays every possible split and independently checks
the dynamic program and the aggregate inequality.

The potential argument uses standard [dynamic programming inequalities](https://proceedings.neurips.cc/paper_files/paper/2001/file/cd4bb35c75ba84b4f39e547b1416fd35-Paper.pdf).
Staggering periodic replenishments under a shared space constraint
has extensive [prior work](https://web.math.princeton.edu/~nalon/PDFS/staggering1.pdf).
The [earlier departure comparison](pos-departure-proof.md#scope-and-antecedents)
discusses related inventory peak bounds. Our claims are confined to the
finite page-rounded rule, the stationary ceiling and the two explicit
schedules above. This synthetic geometry establishes no claim about
RDF data distributions, end-to-end speed, filesystem behavior or
billion-triple query latency.
