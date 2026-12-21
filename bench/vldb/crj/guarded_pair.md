# Guarding a two-pattern stream under a memory budget

The [initial two-step kernel](pair_selection.md) saved a large prefix
on `paths/213` and raised the minimum budget on a singleton query.
A returned scan batch can be larger than a small flat input. Its
capacity can also change between calls. This revision keeps the same
`TL_CRJ_SELECT=bound` switch, shape checks, first pattern choice and
second-edge probe order.

```mermaid
flowchart LR
  subgraph Before
    A[Take the predicate] --> B[Fetch and charge each batch]
    B -->|Admitted| C[Probe in order]
    B -->|Refusal| F[Memory limit]
  end
  subgraph After
    N[Exact prefix count under budget] --> G{Template and first batch smaller}
    G -->|No| U[Ordinary two-step execution]
    G -->|Yes| T[Take the predicate]
    T --> D{Current batch smaller and admitted}
    D -->|Yes| E[Probe whole batch]
    E -->|Next nonempty batch| D
    D -->|No| S[Drop scan and remember first unvisited pair]
    S --> R[Seek the remaining pairs in PSO order]
    R --> O[Use the same test and output writer]
    E --> O
  end
```

## Admission and continuation

With a finite query budget, let $N$ be the exact PSO count for the
first predicate and $w$ the mapping width. The existing second step
charges $L = 8Nw$ bytes for live input IDs. Let $T$ be the capacity
of the reusable row in bytes. Decline if $T$ reaches $L$. Skip empty
scan batches. For each nonempty batch compute $B$ as the sum of the
actual capacities of its three ID columns in bytes. Before taking the
test, decline if $B$ reaches $L-T$ or the template reservation fails.
All input bindings, order and test state then remain intact.

During each admitted batch the producer holds $T+B<L$ bytes of input
capacity. Every batch must satisfy its own comparison and reservation.
If a later capacity reaches the allowance, or a batch reservation
fails after taking the test, record the first unvisited subject and
object, discard the batch and scan, and continue by cursor. Even a
refused first batch can switch to cursors when the template fits.
During continuation the input charge is $T$. The unchanged output
writer and membership proof hold their own reservations. Their
growth can still end a query. This bound addresses the live first
input only. It does not constrain storage's internal scratch,
the interval before a returned batch is charged, total query peak,
RSS or elapsed time.

The first cursor seek is inclusive on the recorded pair. Within the
subject, advance to the strict successor object. At exhaustion,
seek the next distinct subject under the predicate and start its
object list at the smallest valid ID. Checked successor arithmetic
handles a maximum-valued object or subject without wrapping. A set of
triples ordered by predicate, subject and object has exactly this
decomposition into runs. The resumed sequence is therefore exactly
the previously unvisited suffix, including a boundary within a run.
A repeated middle ID in different triples still produces one probe
per prefix. A wrong start key, a missing run, a backwards seek, a
changed total prefix count or a storage error aborts the query.
Cancellation also discards all partial output.

For $R$ resumed triples under $D$ distinct subjects this continuation
uses at most $R+D$ object seeks and $D$ successor-subject seeks.
Physical cost per seek is storage-dependent. Without a budget, the
ordered kernel keeps its original scan and makes no extra count
request. The `selection_resumed` trace counter reports $R$. Only
charged batches used for probing contribute to the maximum batch
counter on budgeted runs.

## Adversarial checks

* The singleton query now succeeds at 72 B in every switch arm.
  It fails at 71 B. The earlier enabled boundary was 144 B.
* A seven-prefix reader inserts empty pages between data pages and
  varies one page's unused capacity. A 95 B budget is one byte
  short of the 24 B template plus a 72 B first batch. All seven
  prefixes resume by cursor. A 143 B budget is one byte short after
  the first survivor when the second batch has 96 B capacity. The
  remaining six prefixes resume. A third batch of 144 B ties the
  input allowance, so five prefixes resume without a failed charge.
  Tests compare all callback values and complete bindings, including
  both subject and object IDs equal to the maximum unsigned 64-bit ID.
* With 97 repeated middle IDs and 43 matching endpoints, the ordinary
  and fused producers each make 4,171 calls in identical order.
  Keeping all matches or rejecting all matches gives the same result
  as ordinary execution. At a 1 MiB query budget, the peak reservation
  difference is 2,280 B in either case, exactly 95 three-ID rows.
* The [earlier three-pattern preview](bound_selection.md) moves the
  predicate ahead of joins. Its call counts can change. With an
  always-true predicate, a suffix that leaves one of 97 roots raises
  calls from one to 97. A suffix that replicates each root 43 times
  reduces calls from 4,171 to 97. These examples agree on the ordered
  result inside each pair of runs. Selectivity of the predicate alone
  cannot predict the cost of moving it.

## Fixed diagnostic plan

Repeat the full [120-worker panel](pair_selection.md) with the guarded
candidate replacing the initial two-step worker. Keep both baseline
and enabled preview binaries, the candidate unset arm and the same
caps, schedule, inputs and independent references. Preserve every
failure and compare the new panel with the earlier two-step ledger.
In particular, check both path counts, all ordered reply digests and
the number of prefixes resumed under each successful budget.

## Guarded results

The [guarded ledger](../../results/vldb-bound-selection/guarded.jsonl)
uses `23cdb04fc103c86fd17ffeadd99615b7b14eb433`. Its two new header
values identify the changed source and candidate binary. After removing
the added continuation counter, all 120 attempt records match the
[previous two-step ledger](../../results/vldb-bound-selection/pair.jsonl)
field for field. This includes the 78 independently verified replies,
42 memory limits, serialized reply digests, orders and budget reports.
All eight successful fused attempts report zero resumed prefixes.
These real cases check that the admission rule retains the earlier
behavior. The controlled readers above exercise actual recovery.

The guarded worker answered `paths/213` twice at each of 1,024, 256,
8 and 2 MiB with peak reservations of 1,863,192 B. Both 1 MiB attempts
failed when the path proof requested 192 more bytes. The guard can
recover from a refused scan batch. Membership and output allocations
still have to fit. In the other 40 limit cases across the three control
arms, direct size checks stopped execution before any reservation.
Those historical ledgers count only failed reservation attempts and
show zero refusals.

A separate replay of the one-row query using the release library
reproduced the original outcome and reservation counters at all 13
budgets in `singleton_budget`.

For a fresh run follow the [reproduction instructions](pair_selection.md#reproduction)
with the guarded worker as `PAIR` and this revision in `--revision`.
The following offline checks validate the archived data against the
independent references and compare the two full panels.

```sh
D=bench/results/vldb-bound-selection
python3 -B -m bench.vldb.crj.bound_selection pair "$D/preview.jsonl" "$D/guarded.jsonl"
python3 -B -m unittest bench.vldb.crj.test_bound_selection
```
