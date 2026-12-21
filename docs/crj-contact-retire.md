# Retirement after complete reachability traversals

The immutable [first-contact groups](crj-contact.md) avoid visits to
many positive cells. A false cell can still force a scan of an entire
group even though a traversal just proved the rest of that group
negative. This experiment asks how much explicit work can be removed
without altering the purchased prefixes.

Use `TL_CRJ=meeting`, `TL_CRJ_FACTOR=contact-retire` and
`TL_CRJ_SWEEP=row` or `column`. The experiment runs only for
independent endpoint factors under a positive-length closure and a
single scalar bag count. It changes no default. All proofs below
assume sufficient memory to admit the optional index and complete the
run. A denied roster falls back to the retained cell stream. A later
outer refusal yields no partial scalar.

## Physical plan

```mermaid
flowchart LR
  subgraph Before
    A[Failed first-contact certificate] --> B[Immutable label groups]
    B --> C[Visit every exception]
    C --> D[Count]
  end
  subgraph After
    E[Same failed certificate and cursors] --> F[Live groups and row credits]
    F --> G[Visit next live exception]
    G --> H{Column exhausted}
    H -->|yes| I[Detach column and credit future rows]
    H -->|no| J{Row exhausted}
    I --> J
    J -->|yes| K[Replace entire row with forward arrivals]
    J -->|no| L[Keep provisional subtotal]
    K --> M[Count]
    L --> M
  end
```

The opening schedule still matches distinct roots, probes extra rows,
reserves successful probes and redeems prepaid anchors. A column group
orders its members as in the original factor. The groups follow the
first appearance of their reverse labels. A direct reverse label or a
meeting with the row's first arrival contributes the active group mass.
A direct forward singleton outside these groups contributes its own
weight. Other live positions call the same retained meeting solver.
Only these explicit calls can trigger the two new actions.

* When a column exhausts, remove its link and subtract its entire
  weight from the active group. Unlink a newly empty group. Visit
  the column's distinct positive reverse arrivals. For each strictly
  later **opened** row in the factor, credit the column's weight to
  that row once.
* When a row exhausts, project its distinct positive forward arrivals
  against the opposite factor. This result replaces the whole
  provisional subtotal, including any credit for earlier closed
  columns. Stop the row. Both actions may fire at one visit.

A column's position must be removable independently even inside a
long run of equivalent labels. The retirement arm therefore pays for
individual links. If the logical dimensions after orientation are
$m \ge n$ and there are $g$ distinct live first labels, this version
charges $516 + 28g + 4n + 16m$ bytes on the tested 64-bit host. This
includes the group links and one weighted credit with an incidence
count per row. Both opening and residual structures coexist while
the index is built. The earlier histogram is then dropped under the
same memory exchange rule as the immutable grouped plan.

## Correctness and cost

Each demand is one pair of distinct-role IDs. The answer is the sum
of $a_s b_t$ over pairs with a nonempty directed walk. The same ID on
both sides requires a real cycle. Multiple paths to one endpoint
count once.

Before visiting an opened row, previously removed columns and active
columns partition its nonempty opposite factor. The previous columns
have complete reverse proofs. Each positive one has credited this row
exactly once because arrivals are distinct and the rank test is
strict. Removed columns are absent from subsequent group masses and
direct singleton checks. The remaining live columns are partitioned
by the ordinary disjoint first-contact credits and explicit decisions.
A newly closed column pays nothing extra to the current row. If the
row closes, its forward arrivals independently give the exact answer
for all columns and replace the partitioned sum. The result multiplied
by $a_s$ is therefore exact in either case. Empty lists are negative.
The opening phase already accounts for unstarted rows from distinct
reverse arrivals, so they never receive an additional column credit.

A closed row or column certifies every subsequent incident demand.
The earlier grouped solver would decide those positions without a
purchase. The new plan removes only these zero-purchase visits while
preserving the order of all others. It retains the same roots,
obligations and paired events. Thus the existing two-competitive proof
for retained private prefixes with arbitrary meetings still applies.

### The explicit negative decisions form a forest

Form a bipartite graph on the $m+n$ oriented root roles. Insert an
edge for each **explicit negative**. A negative proof requires at
least one fully exhausted role. The plan removes that row, column
or both before another decision. If a cycle existed, consider its
earliest edge. The removed endpoint would need a later incident edge
on that cycle, a contradiction. Consequently there are at most
$m+n-1$ explicit negatives for any nonempty product.

Let $U^+$ count true exceptions to the immutable first-contact test.
At most $U^+ + m + n - 1$ cells enter the solver. Scanning the
active lists costs at most a constant number of additional groups
and one direct singleton per opened row. Each column leaves once.
Projecting the closed roles examines at most one copy of each
directional discovery. With $E$ purchased events this gives expected
$O(m+n+E+U^+)$ bookkeeping under expected constant-time hash lookups,
separate from the work of finding or extending a meeting. The bound
allows quadratic work on dense, true exceptions.

### Two sharp families

For the negative family give each of $n$ sources an outgoing private
chain and each of $n$ targets an incoming private chain. The first
source and last target each have $n$ edges, and all other chains
have one. The chains are mutually disjoint. Any feasible allocation
must exhaust every role of at least one shore. Otherwise an unexhausted
source and target contradict the required negative proof. One shore
costs $(2n+1) + 3(n-1) = 5n-2$.

After matching, the first row consumes the shorter columns and meets
the last one. That column consumes all remaining rows. The last
decision exhausts both roles. Thus the plan uses $2n-1$ explicit
negatives, exactly the forest bound, and $10n-4$ events, exactly
twice the optimum. The immutable grouped plan has $n^2$ explicit
negative cells. The counts refer to the specified order of chain
endpoints.

For a positive obstruction use the common internal path
$s_i \to A \to H \to B \to t_j$. No first pair meets, since $A$
and $B$ differ. All $n^2$ cells are true. Exhaustion cannot rescue
the plan. Before the final end of a search all opposite endpoints
are already discovered, so it will never advance that far. The
optimum is $6n$. Each disjoint matching pair requires at least six
events to cross the four-edge path, and three events per role to
$H$ attain that bound. The same lower and upper bounds hold with
private $A_i,B_j$ on each arm. The shorter delayed case
$s_i \to A_i \to H \to t_j$ has optimum $4n$ by the analogous
three-edge calculation.

## Native diagnostic

The [complete report](../bench/results/crj-contact/retire/report.md)
compares forced `contact-groups` and `contact-retire` on the same
release of each worker at `bfaf463ef6dc7391bfb2133a8b10a65e05154656`.
Both plans used a private V6 base with shared POS enabled, a 128 MiB
query budget and a two-second request deadline. Each of 32 generated
graphs ran through both row and column controls, embedded Rust and
local HTTP, with an initial and a repeated request in each session.
The overlapping-hub case adds a separate projected-reader control.
The harness alternated plan order by reader, sweep and surface.
Bases were built and checked before querying. No page-cache flush
was performed. These are local Apple arm64 diagnostics. The largest
graph has 294,910 triples. A billion refers to implicit endpoint
pairs, specifically $32{,}768^2$, in this experiment.

| Case | Grouped explicit | Retirement explicit | Private events | OPT |
| --- | --- | --- | --- | --- |
| One disconnected source, $n=32{,}768$ | 32,768 | 1 | 65,540 | 65,538 |
| Seven separated columns, $n=32{,}768$ | 229,376 | 7 | 65,564 | 65,550 |
| Private chains, $n=1{,}200$ | 1,440,000 | 2,399 | 11,996 | 5,998 |
| Private chains, $n=32{,}768$ | timed out | 65,535 | 327,676 | 163,838 |
| Bridge, $n=1{,}200$ | 1,440,000 | 1,440,000 | 11,996 | 7,200 |

Of 264 paired attempts, 232 completed on both plans with equal event,
edge, seek, frame-advance and reservation counters. The same 160
full-budget grouped controls from the earlier pressure experiment
also reproduced their logical work. Retirement alone completed eight
more attempts, all on the largest private-chain graph. This is the
case where the forest and competitive bounds are both tight.
At $n=1{,}200$ the private-chain peak charge rose from 1,031,872 to
1,055,876 bytes. Charges are for the operator and exclude process
RSS. The largest three deep positive families timed out in both
plans on all 24 matched requests. The preserved deadline observations
are censored and do not justify an uncapped latency estimate.

The weighted block fixture exercises partial payments. Source $i$
uses group $1+(i\bmod 3)$ with mass $1+(i\bmod 5)$. The 48 targets
have masses $1+(j\bmod 7)$ and form eight consecutive runs of six
with labels $2,1,2,0,2,3,1,3$, where zero has no incoming edge.
The expected count is the sum of the three matching mass products,
7,753. The row and column sweeps issued 80 and 74 explicit visits.
They prepaid 317 and 282 future pairs, of which full row replacement
superseded 293 and 240 respectively. A stale singleton or treating
the replacement as incremental can corrupt this scalar.

### Rejected first capture

The initial driver sent `TL_CRJ=paired` for the retirement label.
Every such rectangle plan declined. A general paired fallback
answered 128 requests and hit 136 memory limits. Its companion grouped
arm completed 232 and timed out 32 times. The checker rejected the
run because it lacked the required factor receipt. All 528 attempts
are in [wrong-mode.json.gz](../bench/results/crj-contact/retire/wrong-mode.json.gz).
The driver now requires an explicit mapping for each control. The
corrected run retook the entire panel under `TL_CRJ=meeting` using
identical executables. Only that complete recapture enters the table.

## Reproduction

Apply the [binary build instructions](crj-contact.md#reproduction)
with `bfaf463ef6dc7391bfb2133a8b10a65e05154656` as the detached
source. From the evidence checkout, use the resulting `$B` and `$W`
with the commands below. The deliberate wrong-mode experiment takes
`--paired-control` on each of `capture`, `pack` and `verify`.
The tests independently reconstruct reachability on the small graphs
and ensure that a wrong-mode run fails the main verifier.

```sh
d=bench/vldb/crj
p=bench/results/crj-contact/retire
python3 -B "$d/contact_retire.py" capture "$B" "$W/retirement"
python3 -B "$d/contact_retire.py" pack "$W/retirement" "$W/retirement.json.gz"
python3 -B "$d/contact_retire.py" verify "$W/retirement.json.gz"
python3 -B "$d/contact_retire.py" verify "$p/wrong-mode.json.gz" --paired-control
python3 -B "$d/contact_retire_report.py" "$p/ledger.json.gz" | cmp - "$p/report.md"
python3 -B -m unittest discover -s "$d" -p 'test_contact*.py'
```
