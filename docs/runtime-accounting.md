# Per-query memory and spill accounting

An operator that emits a small answer may hold a large intermediate result, abandon
an in-memory attempt or leave a partial run on disk. The experimental observer
records those costs at the same places that grant reservations and own files.
Its scope is one `MemoryBudget` shared across all participating query workers.

## Structure

Before this change, admission, materialization, and scratch lifetime had separate views.

```text
operators ── reserve ──> MemoryBudget.used ── drop ──> release
Ctx.eval  ── fits ─────> available()
sort / group / join ──> Spill ── successful run ──> phase counters
```

After this change, reservation and fit decisions share a checked bound. The optional
observer receives completed row batches and file events independently of the decision.

```text
operators ── try_charge / grow ──> MemoryBudget ── drop ──> release
Ctx.eval  ── check_fit ──────────>      │
                                       ▼
Ctx.eval, flat BGP ── batches ──> optional ledger ──> report after join
                                       ▲
sort / group / join ──> Spill ──> tracked write / finish / cleanup
```

The budget now checks `requested <= limit - used` before adding. For a limit of
`u64::MAX` and one byte held, saturating addition previously allowed a second
request for `u64::MAX` bytes. Releasing that reservation could wrap the counter.
The fix applies even when diagnostics are disabled. The ledger does not change
admission or select a plan. With accounting disabled it allocates no counters.
It still costs optional branches in the instrumented paths.

## Embedded usage

```rust
use triplelight::exec::{MemoryBudget, Options, query_with};

let budget = MemoryBudget::spilling(64 << 20).with_accounting();
let options = Options { memory_budget: Some(&budget), ..Options::default() };
let answer = query_with(&snapshot, query, &options);
let report = budget.report().unwrap();
assert_eq!(report.reserved_bytes, 0);
assert_eq!(report.live_spill_bytes, 0);
assert_eq!(report.cleanup_failures, 0);
// Inspect the report even on an error before propagating the query result.
```

Use a fresh budget for each query. Read the report once the query has returned
and all workers have joined. Individual counters are atomic. A concurrent
snapshot can mix several moments. A saturated report cannot support an exact
comparison.

| Observation | Interpretation |
| --- | --- |
| Admitted, live, peak reserved bytes | Sum of granted increments, outstanding reservations, and maximum concurrent reservation total. Fit-only checks reserve nothing. |
| Refusals and refused bytes | Number and requested sizes of denied increments and fit checks. One query can incur several refusals, then succeed. |
| Unwound bytes | Reservations dropped during panic unwinding, including speculative retries. Normal releases on a failing request do not enter this count. |
| Materialized rows and bytes | Rows returned from completed graph-pattern operators before their final fit checks. Each row is estimated at 24 bytes plus 8 bytes per variable. Rows crossing several boundaries count several times. |
| Flat rows and bytes | Separate counters for completed flat basic graph pattern buffers and their used term bytes. They can overlap later row materializations. |
| Spill, live, peak spill bytes | Bytes accepted by run files below buffering, including partial writes. Runs count as live until directory removal succeeds. A failed cleanup leaves a conservative charge and increments the failure counter. |
| Aborted spill bytes | Runs abandoned before finalization or dropped during unwinding. Already removed runs on a later failing query do not count. |

## Coverage audit

* CRJ charges its search workspace against the query budget. When growing a
  table, both old and replacement allocations coexist. Input row capacity and
  per-row term capacities contribute to its local estimate. An abandoned
  traversal can release reservations and retry. A single query report cannot
  attribute those bytes to a particular strategy without a dispatch log.
* A fit check on an output vector is instantaneous. Retained child maps in a
  factorized count can outlive local builder reservations. Materialization
  counters expose completed batches but cannot reconstruct those lifetimes.
* A decoded block held by an index reader can outlive cache eviction. Shared
  storage pools have their own capacity and leases. Cache residency, scratch
  outside the reservation API, allocator metadata, response buffers, process
  RSS and filesystem block allocation require separate measurements.
* A cancelled write may leave bytes accepted by a file even if no successful
  run was published. Unit tests interrupt a write alongside a completed run
  and check that live charges and files disappear. A killed process cannot
  emit a final sample. The verifier rejects missing samples and dirty cleanup.

## Planted validation

[Receipt](../bench/results/runtime-accounting/receipt.json) and
[summary](../bench/results/runtime-accounting/summary.json) cover 30 requests on
a local debug build. This is a failure and accounting test. It supports no
latency, throughput or RSS claim.

A deterministic 44,096-triple graph has 40,000 values and 4,096 sample edges
in 16 groups. Each of six fresh embedded workers executes a point lookup,
a descending sort, grouped counts, a wide `GROUP_CONCAT`, and the same lookup
again. The verifier constructs expected RDF terms in Python from the planted
graph, preserving multiplicity and checking the complete ordered sort. The
failed wide requests must be followed by successful lookups on the same worker.

| Limit (MiB) | Instrumentation | Successes | Memory limits | Peak reserved (B) | Run writes (B) | Aborted runs (B) |
| ---: | --- | ---: | ---: | ---: | ---: | ---: |
| 3 | disabled | 4 | 1 | — | — | — |
| 3 | observed | 4 | 1 | 3,114,792 | 1,600,000 | 1,600,000 |
| 3 | observed, forced spill above 100 rows | 4 | 1 | 3,124,648 | 1,698,304 | 1,600,000 |
| 64 | disabled | 5 | 0 | — | — | — |
| 64 | observed | 5 | 0 | 6,488,064 | 0 | 0 |
| 64 | observed, forced spill above 100 rows | 5 | 0 | 4,323,528 | 1,698,304 | 0 |

The wide group writes `40,000 × (1 + 4) × 8 = 1,600,000` bytes when spilled.
The forced sort adds `4,096 × (1 + 2) × 8 = 98,304` bytes. Each record includes
a sequence number. Count pushdown avoids a run in both forced arms. All 27
successful results matched their independently generated signatures. Across
the 20 observed requests, every worker released all reservations and cleaned
up every run. The small cap still failed the wide query after a full spill.
A spill alone cannot guarantee completion.

A [second 30-request run](../bench/results/runtime-accounting/repeat.jsonl)
closed the pipe with EOF and waited for the diagnostic worker to exit before
reading its log. This prevents termination racing the final sidecar write.
All statuses, signatures, row counts and spill sizes repeated. The two
runs differed in admitted and peak reservation bytes on spilled wide groups.
The group operator uses a freshly seeded hash for partition assignment.
In the observed 3 MiB arm, the peak changed from 3,114,792 to 3,126,904 bytes.
Exact peak repetition is therefore a poor criterion even with identical
binaries and graph manifests.

## Reproduction

Run from the repository root in a clean checkout. Use the receipt revision for
the two binaries and the current harness for the capture and checks.

```sh
export CARGO_TARGET_DIR="$(mktemp -d)" CARGO_INCREMENTAL=0 CARGO_PROFILE_DEV_DEBUG=0
private="$(mktemp -d)"
revision=$(python3 -c 'import json; print(json.load(open("bench/results/runtime-accounting/receipt.json"))["revision"])')
git worktree add --detach "$private/build" "$revision"
(
    cd "$private/build"
    cargo +1.100.0 build --locked --features server,async --bin triplelight
    cargo +1.100.0 build --locked --manifest-path bench/vldb/wdbench/Cargo.toml \
        --features runtime-probe --bin wdbench-ids
)
git worktree remove "$private/build"
python3 -B bench/vldb/wdbench/runtime_probe.py capture \
    "$CARGO_TARGET_DIR/debug/triplelight" "$CARGO_TARGET_DIR/debug/wdbench-ids" \
    "$private/experiment" --revision "$revision"
python3 -B bench/vldb/wdbench/runtime_probe.py report "$private/experiment/receipt.json"
python3 -B -m unittest discover -s bench/vldb/wdbench -p test_runtime_probe.py
python3 -B bench/vldb/wdbench/runtime_probe.py report bench/results/runtime-accounting/receipt.json \
    | cmp - bench/results/runtime-accounting/summary.json
```

The diagnostic harness precreates a private `TL_MEMORY_LOG` for each observed
worker. A fresh budget emits one record per completed request in wire order.
`TL_MEMORY_SPILL_ROWS` is explicit and diagnostic only. Both require the
`runtime-probe` worker feature. Read logs after worker exit and discard a
comparison on restart, missing reports, saturation or residual live bytes.
The benchmark harness strips inherited memory, factor, CRJ, representation and
trace controls. Keep diagnostics out of timed trials. Compiled binary hashes
and reservation high-water marks can vary across hosts and builds.
