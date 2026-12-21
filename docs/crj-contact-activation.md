# Dynamic certificates for positive exceptions

[Retirement](crj-contact-retire.md) limits explicit negative decisions
to a forest. Dense true exceptions can still force a quadratic number
of positive calls even when the searches buy only linearly many
events. This experiment shares proofs discovered **after** the
first-contact test. It separates purchased events, explicit calls,
positions inspected and the cost of jumping over certified positions.

The plans require `TL_CRJ=meeting` and a scalar weighted count over
an independent positive-length product. Force `TL_CRJ_FACTOR` to
`contact-frontier` for sparse first-label successors or `contact-pivot`
for one additional promoted witness. `contact-retire` is the control.
Force `TL_CRJ_SWEEP=row` or `column`. No defaults change.

## Structure

```mermaid
flowchart TB
  subgraph Before
    A[First-contact histogram] --> B[Mutable group and column links]
    B --> C[Retained paired search]
    C --> D[Retirement and weighted credits]
  end
  subgraph After
    E[Same histogram] --> F[Stable column ordinals]
    F --> G[Sparse local successors]
    H[Retained discovery directory] --> G
    I[Global deleted intervals] --> G
    J[Optional promoted witness] --> I
    G --> K[Group and direct tests]
    K --> L[Same retained paired search]
    L --> H
    L --> J
    L --> M[Retirement and weighted credits]
    M --> I
  end
```

The histogram provides ordered groups, stable positions within each
group and its active mass. Search handles provide membership,
discovery ordinals, exhaustion and deterministic meetings. The
successor layer owns deletions and path compression. The product
scheduler owns event commitments and weighted counting. Each claim
below is conditional on retaining the private traversal prefixes.

## Algorithm and accounting

Write $F_s$ and $R_t$ for the vertices reached by a nonempty forward
or reverse walk, and $f_s$ and $r_t$ for their first arrivals.
The source and target roles of an equal ID remain distinct. After
the unchanged opening phase, each nonempty reverse column has one
immutable position in group order by $r_t$. A prelude exhaustion is
retired before the first row. Unopened rows retain their independent
reverse accounting.

For each opened, nonempty row, start from its prepaid mass plus the
mass of all active columns. This is a provisional upper bound.
A negative decision subtracts the column mass. A column exhaustion
retires the position and prepays positives on later rows. A row
exhaustion replaces the provisional subtotal with the complete
forward projection. There is no scalar output before the last row.

1. Seek the first globally active position $t$ at or after the cursor
   for which $f_s \notin R_t$. A skipped local hit proves a genuine
   meeting with $F_s$ for every row with that first label.
2. If $r_t=s$ or $r_t\in F_s$, skip to the end of the group. All its
   columns have a reverse direct proof or a common witness.
3. If $s\in R_t$ or $t\in F_s$, skip this one position.
4. Otherwise call the retained solver. Pay for any new events and
   update the two retirement rules. Resume with all discoveries intact.

The promoted arm takes the first successful explicit visit that
still lacks a direct or first-label proof. Choose the earliest
forward discovery also in $R_t$. Call this vertex $h$. Scan all
columns once to build a second deletion layer. This layer also
hides every $t$ with $h\in R_t$. Record new reverse hits even when
a visit ends negatively by exhausting its row. A row uses the
second layer exactly when $h\in F_s$.

Every extra skipped cell is positive by concatenation of nonempty
walks. The control would have decided it immediately from retained
state. The residual order is a subsequence with the same purchases
and reservation redemptions. The baseline private-event competitive
bound therefore still holds. Neither the proof nor the two-competitive
ratio bounds whole-request latency.

### Sparse successors

Global deletions maintain disjoint intervals. Merging intervals
rewrites only the smaller side and the newly deleted position. Each
rewritten position joins a block at least twice as large, so there
are $O(n\log n)$ rewrites over $n$ columns. Each subsequent global
successor lookup is constant time.

For a local deletion, the existing reverse BFS directory already
maps $(t,f_s)$ to a distinct discovery ordinal. A lazily grown
array indexed by that ordinal stores one four-byte jump. There
is no additional hash table keyed by label and column. Every jump
only crosses local or global deletions and always points strictly
right. The forward pass temporarily reverses its private chain.
The second pass restores every pointer and compresses the chain to
the first surviving ordinal. Each deletion layer needs independent
links because a row may lack the promoted witness.

For a chain ending at $z$, consider a traversed pointer from $i$
to $j$. If $z-i\ge 2(j-i)$ its span doubles when compressed.
Otherwise the remaining distance $z-j$ is less than half the old
distance $z-i$. Global deletions can only shorten the remainder.
There are $O(\log n)$ doublings per link and $O(\log n)$ other hops
per query. The number of distinct local links per layer is bounded by
the number of reverse discoveries.

Let $m$ be the row count, $E$ total purchased events, and $D$ the
number of explicit visits decided without a purchase after all the
skips. Such visits still require a deeper retained meeting. There are
at most $E$ paid visits. Group skips charge a distinct row discovery
or the row's own key. Direct skips charge a distinct endpoint arrival.
Consequently, under expected constant-time membership and with the
link cache funded, scheduler bookkeeping apart from intersection
tests and traversal costs is $O((m+n+E+D)\log(2+n))$ in expectation.
A large $D$ remains possible.

With $g$ nonempty reverse first-label groups and $l$ initially live
columns the initial 64-bit charge is $512+16m+8g+36l$ bytes for
the sparse control. The promoted control reserves another $12l$
bytes. These charges include row credits, offsets, ordered entries
and global deletion spans. Local links grow by discovery ordinal
and charge both old and replacement capacities while growing. If a
link growth is denied, retained shortcuts remain valid and new hits
are checked individually. This can lose the hop bound. An initial
roster denial resumes streaming on the existing commitments.
An outer capacity failure discards the provisional result.

## Diagnostic results

The [report](../bench/results/crj-contact/activation/report.md)
preserves 936 attempts on 38 synthetic V6 shared bases. A projected
reader control adds one extra panel. Each panel uses both sweeps,
embedded Rust and HTTP, two calls per fresh worker and all three
plans. The arm order rotates across graphs, sweeps, readers and
surfaces. The timeout is two seconds and the query limit 128 MiB.
These local Apple arm64 observations use an uncontrolled OS cache.
A billion means $32{,}768^2$ implicit pairs in one count query.

| Plan | Correct / 312 | Timeout | First embedded p99, ms | First HTTP p99, ms |
| --- | --- | --- | --- | --- |
| Retirement | 272 | 40 | 257.728 | 294.747 |
| Sparse successors | 296 | 16 | 328.176 | 335.980 |
| One promoted witness | 304 | 8 | 168.606 | 170.254 |

The percentile columns use only 68 common first-call completions
per surface. With this sample size nearest-rank p99 is the maximum.
The completion columns use all attempts. Sparse successors alone
worsened this tail while rescuing 24 completions. Even the promoted
plan raises the peak charge for one disconnected source from
23,071,232 to at least 24,513,544 bytes at $n=32{,}768$. None of
these diagnostics establish a population speedup.

Across matched completions every plan bought the same events, edges,
seeks and frame advances. At $n=1{,}200$ on the private bridge
$s_i\to x_i\to H\to y_j\to t_j$, retirement and sparse successors
both needed 1,440,000 explicit calls. Promotion reduced this to 4,793.
At $n=32{,}768$ only promotion completed, with 131,065 explicit
decisions, 327,676 events and an exact prefix optimum of 196,608.
All eight such requests returned the typed integer 1,073,741,824.

Two further fixtures isolate limitations.

* **A persistent first-column barrier.** Every source reaches $A$
  first. $A$ reaches $g$ before ordinary targets $t_j$ for $j>0$.
  $g$ alone reaches $t_0$ directly. In reverse, $g$ has $2n$ private
  predecessors ordered before $A$, and ordinary targets see a private
  distractor $D$ before $A$. The first column keeps one shared prefix
  pointer from bypassing the remaining known hits. Sparse links needed
  65,535 row-sweep position checks and 65,533 local hops at
  $n=32{,}768$, with 262,142 events. Retirement timed out.
* **Two promoted labels needed.** Give each private $x_i$ two hubs
  ordered $H_0,H_1$. Each $y_j$ has exactly one hub as predecessor,
  chosen by $\lfloor 2j/n\rfloor$. One witness still took 723,592
  explicit calls at $n=1{,}200$, only 5,989 of them paid. All three
  plans timed out on every $n=32{,}768$ request. This motivates
  richer coverage with a separate budget.

### Exact offline costs

For the barrier, buying three events per forward role, one on $R_0$
and two on every other reverse role costs $5n-1$ and suffices. If
every forward role has at least three events, any missing second
ordinary reverse event forces all forward roles to reach that target
directly beyond their third event. For $n\ge2$ these disjoint hits
cover even two missing events. A missing first event of $R_0$ likewise
requires later forward work. If any forward role has fewer than three
events, $R_0$ must reach $A$ at cost at least $2n+3$ and all other
reverse roles need at least two events. Every source also has either
its own first event or a distinct direct hit from $R_1$ beyond its
second event. The cost in this case is at least $5n+1$.

For the two-hub fixture, buy four events to both hubs on each forward
role and three to its own hub on each reverse role. This costs $7n$.
When all forward roles have at least four events, any reverse role
short of three forces each forward search to reach its private
$y_j$ or $t_j$ beyond the initial four. These distinct hits pay for
the deficit. Otherwise let $q$ count forward roles short of four.
Every reverse role needs at least three events. Each of the
$\lfloor n/2\rfloor$ columns assigned to the last hub must also
reach those $q$ private $x_i$ beyond its hub. For $n\ge8$ this covers
even $4q$ missing forward events. The diagnostics use $n\ge127$.

## Reproduction

Use the [frozen worker build](crj-contact.md#reproduction) with
source `3ebbd05ed0fd5d7949d6c09d6bd1e1ab163ddc91`. From the evidence
checkout run the following commands, with `$B` and `$W` from that build.

```sh
d=bench/vldb/crj
p=bench/results/crj-contact/activation
python3 -B "$d/contact_activation.py" capture "$B" "$W/activation"
python3 -B "$d/contact_activation.py" pack "$W/activation" "$W/activation.json.gz"
python3 -B "$d/contact_activation.py" verify "$W/activation.json.gz"
python3 -B "$d/contact_activation_report.py" "$p/ledger.json.gz" | cmp - "$p/report.md"
python3 -B -m unittest discover -s "$d" -p 'test_contact*.py'
```

The report pins the published compressed receipt. The verifier for
new runs checks the worker source, all expected attempts in order,
regenerated graph hashes, typed counts, requested plan and sweep,
per-case work bounds, the roster and link charges, and cross-surface
agreement. The regression suite independently evaluates small closures
and reproduces 240 overlapping retirement completions.
