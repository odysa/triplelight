# WDBench producer and integrated subgroup protocol

[Results](crj-corpus-extensions-results.md) ·
[Recomputed tables](../bench/results/crj-corpus/extensions/tables.md)

This extension preserves the earlier [28-query audit and ten-query
cohort](crj-corpus-cohorts.md). It has separate receipts, denominators,
worker identities and analysis. The schedule below specifies expected
attempts. Execution requires transferred receipts. Test fixtures supply
no performance evidence.

## Inputs

The [original census](crj-corpus.md) selected ten queries with eligible
bound demand batches. Add the five independently checked candidates
that lacked eligible batches in that run. The preparation command
reconstructs the ordered 15, the ordered five and the merged reference.
Their SHA-256 digests are [pinned with the worker controls](../bench/vldb/crj/corpus_controls.py).
All four independent evaluations use the same pinned HDT and mapping.

| Source | IDs | Typed rows if fully completed |
|---|---|---:|
| [Bound links](../bench/results/crj-reference/independent-v1.json) | Ten in the original census order | 732,075 |
| [Support propagation](../bench/results/crj-support/independent.json) | `c2rpqs/6`, `c2rpqs/273`, `c2rpqs/152` | 1,445 |
| [Closed walks](../bench/results/crj-closed/independent.json) | `paths/201` | 92 |
| [Anchored chain](../bench/results/crj-bridge/independent.json) | `c2rpqs/217` | 183 |

These are independent validation targets. In particular the 183-row
target for `c2rpqs/217` supplies no evidence that this build implements
the later anchored-chain optimization. A timeout, memory failure or cap
remains a failure under that protocol even when a different run produces
the reference bag. The verifier checks every successful attempt against
the exact reference row count and typed multiset SHA-256. Agreement among
all tested workers cannot override a conflicting independent answer.

```mermaid
flowchart TD
    subgraph Before
      C[Complete eligibility census] --> A[28-case dispatch audit]
      C --> O[Ten link cases]
      O --> P[Exact traversal prefix optima]
    end
    subgraph After
      O --> F[Freeze fifteen IDs]
      H[Three extra HDT evaluations] --> F
      H --> X[Freeze five extra IDs]
      F --> B[Expanded diagnostics and ordinary mirrored timing]
      X --> D[Producer diagnostics and within-family timing]
      G[Matching gates and boot] --> V[Strict receipt verifier]
      D --> V
      B --> V
      V --> R[Raw samples and channels]
      V --> N[Separate paired summaries and normalized work]
      F --> Z[Interrupted HTTP prefix]
      Z --> E[Separate recovery ledger]
      H --> E
    end
```

## Schedule

Both interfaces use the same 1,253,567,798-triple derived-55-v1 disk
base. The frozen control `198e5420` and candidate `ec899a32` must match
the [producer campaign](../bench/results/crj-producers/campaign.json)
and their own earlier gates. The control arm is called `main`. The
`disabled` arm runs the candidate with all policy controls unset.
`auto` selects a CRJ policy. `integrated` adds bitset support and
component filtering. Both individual producer families use `meeting`
for the remaining ordinary traversal.

| Phase | IDs | Policies in driver order | Attempts per interface |
|---|---:|---|---:|
| additional | 5 | main, disabled, support-scalar, support-bits, closed-domain, closed-vertices, closed-components, integrated | 40 |
| answers | 15 | main, auto, integrated | 45 |
| timing | 15 | main, disabled, auto, integrated | 240 |
| filtered | 5 | support-scalar, support-bits, closed-domain, closed-vertices, closed-components | 100 |

The planned total is 850 attempts. First run `additional` through
embedded Rust and HTTP. For each interface in that same order, run
`answers`, `timing`, then `filtered`. Each diagnostic policy receives
one fresh worker. Each timed block executes the policy order and its
reverse. The second block rotates the order by one before mirroring.
Each position starts a fresh worker with zero warmups and one attempt
per ID. Aborts can force additional starts. Every slot, worker start,
cgroup and dispatch log must reconcile. A common boot and separated
time windows guard against overlapping jobs. This does not ensure
identical page-cache residency.

The regular budgets are 100,000 rows, 32 MiB of output and a 60 s
deadline. Only `answers` expands to 1,000,000 rows, 512 MiB and 180 s.
All arms use four threads, a 6,144 MiB cache, 1,024 MiB query memory,
2 s grace and a 12,288 MiB cgroup with swap disabled. Both diagnostic
phases retain scheduler and probe times in their receipts. They are
excluded from paired latency analysis.

### Interrupted HTTP schedule

The first attempt at `timing-crj6-crj9-http` started at
`2026-12-20T20:53:20Z`. The connection ended before the normal completion
receipt. The remote recovery archive held a manifest, sample log and
cgroup log. Its SHA-256 was
`cf731328e2b2a23f1e64bf098f14246c0ab75a823eb729a33f63288df612f87b`.
The [recovery check](../bench/vldb/crj/corpus_interrupted.py) pins all
three files, their exact membership, the original schedule and boot,
and the independent answer for every observed success.

The [preserved prefix](../bench/results/crj-corpus/extensions/interrupted/)
has 13 of 16 scheduled sessions and 19 process lifetimes. Of 195
observations, 129 matched HDT, 53 hit the query memory limit, seven
timed out and six hit the byte limit. There were no cgroup OOM kills.
The last three sessions in block 1, integrated, auto and disabled,
contain 45 unobserved assignments. The missing dispositions and the
outer completion time remain unknown. The complete rerun started
from the first assignment. Its [reconciliation with the partial
attempt](../bench/results/crj-corpus/extensions/interrupted/summary.json)
matches by session, query, block, arm and repetition. No observation
from the prefix enters any timing denominator or the 850 complete
trial assignments.


## Normalization and scope

* The public packs retain the original sample, manifest, cgroup and
  diagnostic files and the original file-digest receipt. Only known
  numerical meters, strategy names, IDs and approved metadata pass the
  projection. The private transfer archive and the prepared input files
  are checked before packing.
* Corresponding interface slots match on worker index, block, arm,
  repetition and query. The report keeps the status of each side and
  counts a bag match only when both typed results agree with HDT.
  Matched row totals include repeated invocations. Neither interface
  contributes to the other's clock.
* Cross-interface work comparisons remove elapsed times, scheduler and
  probe times, byte peaks and support allocation sizes. All other
  counters and their order stay intact. Traverse, support, closed-walk
  and factor streams remain separate. Missing producer exposure is
  reported explicitly. A query routed to a different producer has no
  implied zero-cost reachability certificate. No prefix optimum is
  transferred to that different cost model.
* `timing` reports one all-policy completion intersection and four
  separate policy pairs. `filtered` has no `main` control. Its support
  comparison uses the three supported IDs. Its closed-walk comparisons
  use `paths/201` only. The three comparisons cover domain against
  vertices, vertices against components, and domain against components.
  All other attempts, including `c2rpqs/217`, stay in the status and
  failure ledgers.
* Within a pair, a query enters the latency denominator only if every
  assigned attempt in both arms completed successfully. The transition
  matrix still counts every assigned slot. For each block and query
  take the median over mirrored starts. Divide control by treatment
  and take the geometric mean across the common query IDs. A ratio above
  one favors the treatment. Report each block separately. The time delta
  is the treatment median of block medians minus the control median.
  Each paired loss remains individually addressable.
* For sensitivity, keep one entire launch per arm in a block. Report all
  four choices over the same common queries. Separately omit each query
  in turn from the primary ratio when at least two queries are common.
  For query $q$ with control clocks $x$ and treatment clocks $y$, its
  primary factor is $(x_{1q}+x_{2q})/(y_{1q}+y_{2q})$. Keeping launches
  $(i,j)$ replaces this with $x_{iq}/y_{jq}$ for **all** $q$. Compare
  products exactly and round the geometric means down to millionths.
  These are deterministic perturbations. The launch range can exclude
  the primary ratio, and neither range is a confidence interval.
* Typed clock percentiles use nearest ranks on that same completion
  intersection. Typed exchange rate divides completed attempts by their
  summed request wall time, excluding worker starts. The separate job
  rate divides all submissions or all typed answers by the outer
  whole-second duration, which includes restarts and collection.
  Neither metric measures concurrent throughput. One closed-walk query
  and two mirrored blocks cannot support broad workload claims.
* For an [assigned slot](../bench/vldb/crj/corpus_trial_exposure.py)
  let $d_i$ be treatment request wall time minus control request wall
  time. Partition the sum by the ordered status pair and separately
  by query. The two sums must agree. This preserves the cost of a
  timeout followed by a capped response on the other arm. It cannot
  turn that pair into a completed latency observation. The process
  generation and request position are reconstructed before selecting
  any subgroup. Changed histories retain the two worker indices,
  generations, positions and wall-time difference.
* The external job duration minus all request wall times includes setup,
  teardown, response checks and archival work. The timestamp resolution
  places this residual within one second of its nominal value. It is
  impossible to assign the whole residual to worker initialization.
  Missing read samples propagate to an unknown byte total.

### Completion under uncertain launch costs

The [all-assignment calculation](crj-corpus-completion.md) gives
each failure the full horizon $H$ (the protocol timeout). Charge
$\min(w_i,H)$ to a typed response with request wall time $w_i$.
For a pair let $\Delta$ be the total treatment charge minus the
control charge. A timeout changing to a cap adds zero to this
difference. A memory failure changing to an answer before $H$
reduces it by $H-w_i$. This differs from both actual elapsed
time and latency conditional on success.

One outside-request budget $B$ covers the **entire** job, including
the other policies, with one second added for clock resolution.
Allow nonnegative overheads summing to at most $B$ on first requests
following a restart. In a second model include initial launches too.
Identify recipients before selecting IDs. In arm $a$, let $S_a$
sum $\max(0,H-w_i)$ over typed recipients. The attainable bounds are

$$
[\Delta-\min(B,S_{\rm control}),\
 \Delta+\min(B,S_{\rm treatment})].
$$

Each nanosecond of overhead can increase one successful request's
charge by one nanosecond until its slack runs out. Spending only on
control recipients reaches the lower endpoint. Spending only on
treatment recipients reaches the upper. The two endpoints need
different allocations, and different pairs can require different
allocations. Neither model observes readiness latency. The report
also retains the exact integer counts by horizon under each model.

### Which shorter deadlines change the conclusion?

This exploratory sensitivity calculation uses the same observations.
For every integer deadline \(h\) from 1 ns through \(H\), hold the
observed order and outcomes fixed. Charge a failure \(h\). This
reweights the observed waits. A real rerun with earlier cancellation
could change later cache contents, launched processes and answers.

Write \(A_a(h)=\sum_{i\in T_a}(h-w_i)_+\), summing over the typed
slots of arm \(a\). Write \(S_a(h)\) for the same sum restricted to
overhead recipients. Both arms have the same number of assignments,
so the wait difference is \(D(h)=A_c(h)-A_t(h)\). The sign favors
treatment for every overhead allocation exactly when

\[
D(h)+\min\{B,S_t(h)\}<0.
\]

For a robust control win, require \(-D(h)+\min\{B,S_c(h)\}<0\).
The upper and lower bounds are pointwise sharp by the allocation
argument above. The universal test also applies if a single
allocation must work for the whole interval. A single deadline
and one feasible allocation suffice to refute it.

The [sweep](../bench/vldb/crj/corpus_trial_deadlines.py) evaluates
these inequalities at the typed waits and the endpoints of the
range. Each \(S_a\) is nondecreasing. If it reaches \(B>0\), add
the first integer deadline at or above the crossing and the preceding
integer. There are no further slope changes between successive
knots containing an interior integer. Solve the strict affine
inequalities on these pieces by integer division. Join adjacent
pieces. This yields all maximal inclusive deadline intervals of
strict advantage. The [test](../bench/vldb/crj/test_corpus_trial_deadlines.py)
enumerates all 1,280 two-slot panels and budgets in its finite
grid, every allowed overhead allocation and all six deadlines,
and separately checks an off-grid crossing beyond double precision.

The appendix shows the last uninterrupted interval through \(H\)
when one exists, allowing overhead at every initial or restarted
process. Earlier reversals and the narrower restart model remain in
`strict_advantage_ns`. Equal bounds include ties. No statistical
confidence level is implied.


## Replay

Run public preparation from the repository root. Choose a new directory
for `inputs`. The three files contain IDs and digests only.

```bash
c=bench/vldb/crj
b=bench/results/crj-corpus
python3 -B "$c/corpus_extended.py" "$b" --write-inputs "$inputs"
python3 -B -m unittest discover -s "$c" -p 'test_corpus*.py'
```

To project the raw transfers, set `raw` to the private campaign directory
used by [the full corpus packer](crj-corpus.md). The directory contains
the transfer receipts, job logs, complete extracted archives, install
proofs and observer. Preserve the original inputs alongside
`extended.ready`. Pack verified completed tags individually as they
arrive. The commands below show the final complete set.

The two producer gates live under `extensions/gates/`. This keeps the
full-sweep pack set frozen. The verifier requires exactly these two
additional identities, checks any duplicate tag against the full-sweep
hash, and includes the earlier worker-age jobs in its chronology.

```bash
mkdir -p "$b/extensions"
python3 -B "$c/corpus_pack.py" "$raw" "$b/extensions/gates" gate-crj6-both-base gate-crj9-both-integrated
for phase in additional answers timing filtered; do
  python3 -B "$c/corpus_cohort_pack.py" "$raw" "$b" \
    "$phase-crj6-crj9-ids" "$phase-crj6-crj9-http"
done
python3 -B "$c/corpus_interrupted.py" "$b" --capture "$raw"
python3 -B "$c/corpus_interrupted.py" "$b" > "$b/extensions/interrupted/summary.json"
python3 -B "$c/corpus_extended.py" "$b" --complete > "$b/extensions/summary.json"
python3 -B "$c/corpus_trial_tables.py" "$b/extensions/summary.json" > "$b/extensions/tables.md"
python3 -B "$c/corpus_interrupted.py" "$b" --verify "$b/extensions/interrupted/summary.json"
python3 -B "$c/corpus_extended.py" "$b" --complete --verify "$b/extensions/summary.json"
python3 -B "$c/corpus_trial_tables.py" "$b/extensions/summary.json" --verify "$b/extensions/tables.md"
```

The final three verification commands run from public receipts alone.
Omit `--complete` from the report command to inspect an interim report
and its explicit pending tags. The table renderer requires a finished
report. Without `--verify` it prints the complete Markdown appendix.
The verifier rejects missing measurements within a tag, altered controls,
cross-revision comparisons, unrecognized fields, wrong independent answers
and overlapping windows. Private failed or partial transfers remain
outside the set of verified packs.
