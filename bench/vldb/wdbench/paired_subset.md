# Registered WDBench diagnostics

`paired_subset.py` uses the same SELECTs, workers, result checks, resource
options and optional reference as `run.py`. Each invocation uses a fresh
output directory. Receipts use suite `subset` with a distinct panel name.
No subset contributes to gate or full coverage.

| Case list | IDs | Prior criterion |
|---|---:|---|
| `anchors` | 182 | Projected edge followed by a single reverse star |
| `anchors-forced` | 10 | Initial walk must stop given resolved links and at least 32 MiB available |
| `crj` | 10 | Earlier full observer recorded an eligible CRJ batch |
| `bindings` | 3 | `c2rpqs/462`, `paths/128`, `c2rpqs/176` |
| `memory` | 1 | Separate basic graph pattern control `multiple_bgps/139` |
| `reference-limits` | 11 | Reproduced stock IDs memory limit and a V3 typed reference of at most 100,000 rows |
| `ids-tail` | 13 | POSTHOC signed native time extremes and newly verified matches in the W1 A/P IDs pair |

The first two follow the [eligibility audit](gap_audit.md) and the CRJ list
uses the [observer census](../../../docs/vldb/wd-funnel/README.md).
None guarantees activation in a new run. The forced list is a subset of
the 182. The CRJ cases were selected on a different operator. All four
named targets in `bindings` and `memory` hit the memory limit in each of
the ten earlier schedules. That observation does not establish which
physical operators will run in a new build.

## Paid pivots under a query budget

Use `--chain paid-pivots` for the historical physical request. For the
experimental arm add `--memory-chain paid-pivots` to that same request.
Both subset entry points clear inherited policy variables. Only the latter
arm sends `TL_MEMORY_CHAIN=paid-pivots` to the worker, so this comparison
keeps the `TL_PHYSICAL` setting constant. Missing and conflicting chain
settings are rejected. Use a worker revision supporting the new control.

The receipt records `memory_chain` on the experimental arm. The summary
binds it under `requested_modifiers`. A recorded request alone cannot
establish activation. Check the diagnostic trace for a metered chain event
with mode `paid-pivots`, its outcome and its work counters. A width-only
`anchored-chain` marker may come from the bridge. Even a complete metered
chain does not identify the internal representation used for its contacts.
Compare typed bags on both interfaces and keep refused attempts in the
denominator. Run untraced timings separately.

The [four-arm diagnostic](../../results/wd-paid-01/README.md) includes the
two metered recoveries, the width-only control and all admission failures.
Its [paired slots](../../results/wd-paid-01/assignments.tsv) retain both
interfaces and separate recorded row counts from verified answers.

Add `--verify-chain-budget` to both `paired_guards.py` arms to reject
metered attempts in the control and require well-formed root events
within the work and row caps. Activating the budget also enables these
checks on traced subset runs. A query can still return an answer without
entering a chain. Check the actual outcome and output count on each
eligible target.

The native check `python3 -IB probe_chain.py TRIPLELIGHT WDBENCH_IDS`
uses two disjoint cycles. It checks a complete 27-row bag, fallback
at 100,000 staged rows on a 103,823-row answer and the 27-row bag
again on the same worker. Supply a CLI built with the server feature.

## Package and run

From `bench/vldb/wdbench`, regenerate the ID files using the frozen
checkout and compare every byte with the bundled files.

```sh
python3 -B paired_cases.py "$SOURCE" "$FRESH_LISTS"
diff -r paired_cases "$FRESH_LISTS"
WDBENCH="$SOURCE" python3 -B -m unittest test_paired_subset
```

Only regeneration needs the repository and prior audit. The runtime accepts
a bundled name or a byte-identical file with `--case-list`. It checks the
file digest, all five source files, the full query manifest, then every
selected query hash in canonical order. The minimal package layout is

```text
cgroup_v2.py   run_queries.py
wdbench/
  paired_subset.py  paired_trace.py  paired_cases.py
  run.py  worker.py  dispatch.py  prepare.py  framed.py  variant.json
  paired_cases/{anchors,anchors-forced,crj,bindings,memory,reference-limits,ids-tail}.json
```

The runner uses the private query checkout and a bare immutable disk store
provided separately. Pass one or both worker flags. Match the thread,
cgroup, memory, cache, timeout and result settings across arms.

```sh
python3 -B paired_subset.py "$SOURCE" "$STORE" "$OUT/forced-early" \
  --case-list anchors-forced --anchor early --http "$HTTP" --ids "$IDS" \
  --reference "$REFERENCE"
python3 -B paired_subset.py "$SOURCE" "$STORE" "$OUT/crj-meeting" \
  --case-list crj --crj meeting --ids "$IDS" --reference "$REFERENCE"
```

Use `--anchor baseline` or omit it to disable handoff. The other policies
are `resume`, `early` and `frontier`. `--crj` is independent and optional.
Use `--isolated-bnodes` only with the corresponding reference protocol.
Without a reference, complete answers remain unverified.

## Fixed-width bids for two-way search

These six experiments operate on a bag of already bound endpoints for one
positive or nullable predicate closure, including its inverse. Pass the
complete name to `--crj`, or set `TL_CRJ` to that name with a native worker.
Omitting the option retains the default. None of the six changes the store.

| Cost rule | Direct arrival or exhaustion | Also allow a meeting |
|---|---|---|
| Equal price for every step | `calibrated0-paired` | `calibrated0-meeting` |
| Two endpoint prices | `endpoint-paired` | `endpoint-meeting` |
| Common subadditive price | `calibrated-paired` | `calibrated-meeting` |

**What is shared?** Each root owns a private FIFO traversal. One position in
a posting list is identified by the current vertex and previous neighbor.
The graph snapshot, predicate and orientation are fixed within a directory.
A successful first read publishes the neighbor or end marker. Another root
at this position can reuse that read. It must still deliver the result to
its own traversal. No discovery by one root alone can answer a demand on
another root.

Let `n` be the larger of the distinct source and target counts, at least
one. All roots are registered before the first bid. A root expands each
vertex at most once, even after a positive cycle back to the root, so this
bounds the number of private occurrences of every oriented position.
The clock approximates the cost of `k > 0` deliveries by `p*k + c`. The
private price is `p` and the common price is `c`. Only their ratio matters.

| Rule | n = 1 | n = 2 | n ≥ 3 |
|---|---|---|---|
| Equal | (1, 0) | (1, 0) | (1, 0) |
| Endpoint | (1, 0) | (4, √17 − 1) | (2, √(4n − 3) − 1) |
| Subadditive | (1, 0) | (4, √17 − 1) | (1, √(n − 2)) |

The endpoint rule targets two extremes, charging all deliveries or
only distinct positions. The subadditive rule targets a wider class of
bills. Neither estimates time. The zero-surcharge control uses the same
cache and grouping as the other two. Compare it to ordinary paired or
meeting search to observe the cost of introducing these structures.

A round quotes both next positions, advances credit by the smaller quote,
and serves both heads on equality. Charges pay the private part first,
then the common balance. A losing head retains its credit through the
next demand. A different root can cover the remaining common balance
while that head is parked, making its next delivery free. Comparisons
use integer coefficients and sign-aware squaring. Overflow, a failed
reservation or an unsupported shape cannot commit a partial row filter.
Replaying the original bag preserves duplicate bindings and input order.
The clock requires the complete demand census. It does not convert an
implicit product to a table of pairs.

**Reading a diagnostic.** `events` counts private deliveries, including
list ends, and `items` counts their distinct oriented positions.
`edge_items` excludes ends. `events = items + reused`. A completed schedule
also satisfies `events = rounds + ties`. The `free_rounds` counter can
overlap ties. The final `bid_cells` count includes any open common balances
as well as paid cells. Every unpaid entry has a stationary head, so
`items ≤ bid_cells ≤ items + sources + targets`. The `bid_bytes` field
counts the reserved vector and directory payload just before release.
The batch peak already includes those allocations. No final ledger is
reported on refusal. The diagnostic keeps scheduler and probe clocks
outside its stable signature. Use a separate `--timing` session for latency.

### Concave prices with a finite clock

See the [finite clock proof, controls and limits](../../results/crj-ticks-01/README.md).
The diagnostic reasons `clock_overflow`, `clock_limit` and `clock_invariant` mark
clock refusals. They must carry a fallback flag and omit the final ledger.

Two additional settings use the same input census, posting cache and evidence
permissions. Use `--crj concave-paired` for direct arrivals and exhaustion, or
`--crj concave-meeting` to admit meetings too. Both require complete materialized
rows. Omit `--crj` for the default. No option changes stored data.

For these settings the clock uses 65,536 integer ticks per unit. Each posting
position has a shared initial balance. Two opposite heads can spend from
their respective balances together. A record of that overlap can later
reduce private work at one position. Cursors keep their own partially paid
heads when parked. On resumption each cursor recomputes what is due.
An immediately available reply still counts as a delivery. Both heads
receive their postings on a tie before the operator checks for a proof.

Read these fields only on completed eligible batches. They are included in
the diagnostic signature. The wall clocks remain separate.

| Field | Interpretation |
|---|---|
| `bid_activations` | Positions crossing the private-payment threshold, including cases with no discount |
| `bid_steps` | Clock transitions, including zero-duration deliveries |
| `bid_ticks` | Sum of step durations on one side of the paired clock |

Every round ends in a delivery. Every preceding step drains at least one
initial balance or reaches a threshold. Thus `rounds ≤ bid_steps ≤ rounds +
bid_cells + bid_activations`. Each positive round takes one to 65,536
ticks. A zero-duration round counts once in `free_rounds`, including ties.
The comparison concerns logical postings. Run the untraced arm separately
to measure latency, and retain the whole request on a budget refusal.

### Prices that stop increasing

The [saturation experiment](../../results/crj-ticks-01/plateau/saturation.md) keeps
the two proof policies above. Append `-paired` or `-meeting` to a price
name, for example `--crj plateau2-meeting`. With *n* the larger of the two
distinct oriented root counts, the width *m* is

| Name | Width |
|---|---|
| `saturated` | *n* |
| `plateau4` | min(4, *n*) |
| `plateau2` | min(2, *n*) |

At most one root per role uses the linear clock. A smaller width changes
the price assumption. Every live root can still visit a position. In
particular, a proof about prices that are flat after two copies says
nothing about a unit charge for **every** delivery beyond two.

A position can reach its spending limit while another cursor holds a
partially paid head there. At the limit the current head gets its reply.
The operator must read the posting if no cursor has received it yet.
That reply may be a neighbor or the end of a list. Later heads at the
same position get the stored reply when selected. A parked head still has
to resume. Its earlier work remains charged.

These settings report the three clock fields above and five more counters
on a completed schedule. On the single-root fast path the five are zero.

| Field | Count |
|---|---|
| `bid_saturations` | Positions that reached their spending limit |
| `bid_saturated_first` | Positions that needed the first posting read at that transition |
| `bid_saturated_deliveries` | All replies at the limit, including the transition |
| `bid_untouched` | Delivered heads that received zero ticks over their entire lifetime |
| `bid_excess` | Deliveries beyond *m* at each position, summed across the batch, including list ends |

The cutoff counts actual deliveries. An earlier payment by a parked head
can exhaust the budget before the cutoff is reached. A zero-duration
final round can serve a head that paid in a previous
round. A free tie can also deliver two untouched heads. Every delivery
after saturation is free, so the count of such repeats is at most
`free_rounds + min(free_rounds, ties)`.
A failed attempt never certifies a ledger. Keep its refusal and the
outcome of fallback in the denominator.

## Private replay files

Keep one request in flight per pair of diagnostic files. The aggregate
and a private record are separate appends. A lock protects each private
append, but cannot pair records from concurrent requests or guarantee
a final dispatch if a process is killed. Use separate paths in a private
directory and preserve incomplete captures as failures.

On Unix the private file must be a regular, single-link file with no group
or other permissions. Use mode `0600` when creating one. Use separate files
for decision records, factors and every aggregate log. An ordinary tape
and an expanded tape both reserve an 8 KiB buffer while their events remain
charged. A denied buffer or failed append omits the tape. An interrupted
write attempts to restore the last complete record. If rollback fails,
discard the affected range from analysis. Retain the original evidence.

The serialized reader requires exactly one newline-terminated private record
per non-omitted dispatch. A refused batch must omit the tape. Legacy runs
that wrote a prefix on refusal cannot support a complete replay claim.
Use the timing arms separately with all diagnostic output disabled.

## Reading the observations

```text
pinned list + verified source -> ordered requests -> typed checks and coverage
  default diagnostic pass     -> private stderr and CRJ log -> sanitized events
  separate --timing pass      -> native request clocks      -> paired_metrics.py
```

* `receipt.json` records requested settings. `samples.jsonl` records
  attempts, including failures. In diagnostics, `trace.handoffs` counts
  actual `anchor-reuse` markers. Early and frontier counters distinguish
  their implementations. A common refusal before either resume or frontier
  can be identified is recorded as `preflight`. Absence of a marker only
  means no marker was observed, especially after interruption.
* `trace.batches` retains CRJ reasons, strategies, edges, seeks and
  fallbacks. Anchor `proof_steps` and CRJ edge counts have different units.
  Each signature hashes the sanitized routes, markers and batches without
  clocks, bindings, plan text or query text. Startup output is excluded
  after each restart. Malformed or oversized traces (over 8 MiB per
  channel per case) and policy conflicts produce an error and exit 2.
* `summary.json` groups observations by interface and worker start, with
  hashes of the underlying receipts. `coverage.json` keeps unattempted
  cases even after interruption. `cgroups.jsonl` is available with a
  delegated worker budget. A typed mismatch exits 1 in a clean trace.
  Store cardinality and worker digests alone cannot prove graph identity.
* To compare latencies, rerun each arm with `--timing` in a fresh
  directory. This disables diagnostic logs and observer policies.
  [The paired analyzer](paired_metrics.md) accepts matching timed subsets
  on the same boot and rejects diagnostic samples and mixed panels.


## Physical controls and observed work

```sh
python3 -B paired_subset.py "$SOURCE" "$STORE" "$OUT/bindings" \
  --case-list bindings --chain paid-pivots --product anchors --sip auto \
  --ids "$IDS" --http "$HTTP" --reference "$REFERENCE"
```

The [shared flags](paired_metrics.md#physical-policies) select policies for
diagnosis. With at least one physical axis requested, `trace.physical`
lists observed events. An empty list carries no evidence of activation.
A policy conflict fails the diagnostic pass. The summary groups events
by axis and worker. Cardinality bit widths and SIP thresholds use maxima.
Other counters sum the observed fields.

* A metered `anchored-chain` includes a mode, outcome, work, seeks,
  probes, seeds, arrivals, transfers and staged rows. A width-only route
  with the same strategy label remains a generic plan observation.
* `anchor-product` records the consumer, admission or refusal and
  counters for components, leaves, passes, keys, links, witnesses, counts,
  leaf IDs, cells and output cardinality bits.
* SIP events record the requested policy, observed decision, fallback
  reason and available block and frame counts. Declined triangle scans
  and failed grouped reads use `physical_trace` and contribute no executed
  plan count. A requested automatic policy can admit a bitmap scan.

A refusal can leave work counters and staged rows even when the final
answer uses a different operator. Verify the final typed answer separately.

### Empty-result control

The registered `memory` panel also accepts `--disjoint loop` or
`--disjoint loop-guards`. These set the historical `TL_CRJ_DISJOINT` guard
independently of chain and product controls. Omission keeps the stock path.
The timing ledger binds the requested guard. A separate diagnostic can
confirm a completed proof only when it records the matching disjoint strategy
and an exhausted search or the absence of a successor. Missing counters do
not establish that an attempt was made. A successful proof still needs an
independent typed reference match.

## Post-selected memory-limit cases

The [reference-limits registration](paired_cases/reference-limits.json)
was selected **after** observing the full stock IDs run `Full-Ai-c01`.
It records the exact samples, coverage and isolated V3 reference digests.
The selection intersects the baseline's `memory_limit` rows with
independently typed answers of at most 100,000 rows, including zero.
Four of the eleven references are empty. This panel overlaps `bindings`
and `memory`. It provides no held-out estimate of general coverage.
The reference row cap alone gives no guarantee about serialized bytes.

To reproduce the selection from original files, add the following option
to registration export in a full checkout. The baseline directory must
contain the original `samples.jsonl` and `coverage.json`.

```sh
python3 -B paired_cases.py "$SOURCE" "$FRESH_LISTS" --verify-limits "$BASELINE" "$REF_V3"
diff -r paired_cases "$FRESH_LISTS"
```

Registered IDs and hashes suffice for a new diagnostic. Give the isolated
V3 reference to check returned typed bags. Omitting the reference leaves
complete answers unverified. Each worker below receives all eleven IDs.

```sh
run_limits() {
  local label="$1"
  shift
  python3 -B paired_subset.py "$SOURCE" "$STORE" "$OUT/$label" \
    --case-list reference-limits --ids "$IDS" --isolated-bnodes --reference "$REF_V3" "$@"
}
run_limits stock
run_limits star --disjoint 1
run_limits bound --crj-select bound
run_limits factor --crj-select bound --path-factor both
run_limits meeting --crj meeting
run_limits bridge --crj meeting --bridge bits
run_limits support --crj meeting --support bits
run_limits closed --crj meeting --closed components
```

For delegated Linux measurements invoke the same flags via
`bash bench/vldb/wdbench/delegated.sh subset` from the repository root,
including `--cgroup-memory-mb 12288`. Use distinct directories and
`--timing` for paired clocks. The diagnostic markers, typed answers and
timed samples remain separate. These controls cannot accompany
`--crj-tape`.

| Subset switch | Choices | Receipt field |
|---|---|---|
| `--support` | `bits`, `scalar` | `crj_support` |
| `--bridge` | `bits`, `scalar` | `crj_bridge` |
| `--closed` | `components`, `vertices`, `domain`, `count` | `crj_closed` |
| `--path-factor` | `bag`, `point`, `tail`, `both` | `path_factor` |
| `--crj-select` | `bound` | `crj_select` |
| `--disjoint` | `1`, `loop`, `loop-guards` | `crj_disjoint` |

The first three require `--crj meeting` or `--crj auto`. The last three
work independently. The paired timing analyzer checks requested settings
against the summary and across modes of each arm.

* The legacy `TL_CRJ_DISJOINT=1` control targets `multiple_bgps/171`.
  Only `disjoint-star` with zero output certifies the empty-star stage.
  It emits no seek or edge counters. This setting is independent of the
  physical chain, product and SIP policies.
* `TL_FACTOR_PATH` and `TL_CRJ_SELECT` exercise the
  [unary path controls](../crj/unary_factors.md) for `c2rpqs/464`.
  The diagnostic retains `path-factor` and `path-factor-decline` markers.
* The bridge targets `c2rpqs/217`. A width-only `anchored-chain` marker
  can come from support or bridge and cannot disambiguate them.
  Closed policies can emit `closed-domain`, `closed-vertices`,
  `closed-components` or `closed-count`. The requested switch alone
  never establishes a successful path or a correct answer.


## POSTHOC W3 IDs tail

The [ids-tail registration](paired_cases/ids-tail.json) was selected after
the W1 A and P IDs runs. On each of the 1,236 queries with a verified typed
match on both arms, compute P `ids_ns` minus A `ids_ns`. Take the six
largest differences and the four smallest, breaking ties in both directions
by ascending lexical case ID. Include **all** three matches in P absent
from A separately. The registration lists each group in lexical order.
The 13 query hashes follow the frozen full schedule. There is no ratio
threshold, absolute value or latency assigned to a failed attempt.

The selection is an exploratory diagnostic. It conditions on earlier
outcomes and extreme measurements, so it cannot estimate held-out
performance or establish a causal explanation. W2 and its panels remain
unchanged. The W3 collector accepts `--case-list ids-tail` for either
subset phase and [thermal timing](paired_thermal.md). For answer checks
use `--isolated-bnodes --reference "$REF_V3"`.

From `bench/vldb/wdbench`, replay the selection with either the public
full IDs archives or the original run directories and isolated V3 export.
Both paths pin each receipt, samples and coverage digest. They recompute
verified matches before ranking and check every group against the registration.
The second command also regenerates the query hashes from the pinned source.

```sh
python3 -B paired_cases.py --verify-ids-tail-packs "$A_IDS_PACK" "$P_IDS_PACK"
python3 -B paired_cases.py "$SOURCE" "$FRESH_LISTS" --verify-ids-tail "$A_IDS" "$P_IDS" "$REF_V3"
diff -r paired_cases "$FRESH_LISTS"
```
