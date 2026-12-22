# Preregistered component diagnostics

This experiment targets the [whole-SELECT absence check](runtime-component.md).
The core revision is `11d983764c0f31d64792dbde529f3e0802fa3b43`.
The feature-gated worker, controller, source commitments and analysis
belong to a separate revision. Freeze [the plan](../bench/results/runtime-accounting/component/plan.json)
before either measured panel. Only the parser and synthetic correctness
tests ran during preparation. The original graph has no role in preparing
the roster.

```text
Historical cohort and private source          Synthetic graph definitions
        ↓                                                     ↓
verified AST multiset → 20 requests      22 independent in-memory snapshots
        ↓                                                     ↓
        └──── fixed protocol → raw IDs or owned SELECT ──────┘
                     unchanged | scalar | aligned | tiny
                                    ↓
                    fresh query budget and guard report
                                    ↓
                     typed bag verification + ledger
                      ↙                           ↘
          pooled real outcomes              synthetic row replay
```

## Admission and outcomes

[The lexical study](https://github.com/odysa/triplelight/blob/0e765d6cbff1f2059f6d94543e2ba12caa6afdc0/docs/runtime-path-components.md)
identified twenty candidates among 2,658 SELECTs. The independent
algebra validator parsed all 2,658 and admitted the same multiset of
twenty requests. Hashing the sorted JSON array of unmodified SELECT
digests with no whitespace gives
`52ec15536a2b6ce9fa4acdb5b92dc10337628f334e2c765ab5f67702ecbc4532`.
Nineteen have a leading edge before the fixed star. The
[generator](../bench/vldb/wdbench/component_plan.py) uses the source
revision, five raw input hashes, aggregate query digest, and aggregate
selection digest. The private keys export contains only the selected
query hashes. Keep that file outside the checkout.

The real panel includes every selected query in three **historical**
strata. These labels stay frozen even if other studies establish new
answer sizes.

| Earlier outcome | Cases | Attempts |
|---|---:|---:|
| IDs and HTTP memory limits, no conclusive archived lower bound | 13 | 104 |
| IDs and HTTP memory limits, archived star witness above the row cap | 4 | 32 |
| Other controls | 3 | 24 |

The controls had one complete typed answer, one blank-node issue and
one oversized response with different row and byte statuses.
Historical outcomes were collected under different resource limits.
They cannot serve as the paired control for the new experiment.

The worker opens one read-only snapshot with a 1,024 MiB storage
cache and a single Rayon thread. The supervisor verifies the store
manifest before launch and after exit. The worker verifies the
1,253,567,798-triple count on every startup. The 20 source requests
are sorted by SELECT digest. Each receives two embedded result
interfaces, raw IDs serialized after execution and fully owned RDF
terms. The 22 synthetic fixtures use one in-memory snapshot per
fixture instead, retained for both passes. The first pass can warm
the second. No cache reset, cold-start latency, HTTP, elapsed-time,
throughput or GCP claim follows.

| Policy | Component check | Vertices | Work units |
|---|---|---:|---:|
| off | ordinary engine | — | — |
| scalar | exact companion prefix counts | 4,096 | 65,536 |
| aligned | fixed-spoke gap seeks | 4,096 | 65,536 |
| tiny | same alignment under tighter limits | 16 | 64 |

All calls have a fresh **32 MiB nonspilling** query budget, an eight
second engine timeout and a ten second supervisor deadline. This
deliberate pressure probe differs from the historical 1,024 MiB
completion protocol. An answer must fit 100,000 rows and 32 MiB of
serialized JSON. The owned serializer creates the string before
checking its size. The raw ID writer stops at the byte cap. Resource
measurements include a reservation ledger and process-wide peak
RSS and faults from `wait4` per worker. The latter include startup,
cache, verification on the worker side, allocation overhead and
serialization. Peak RSS units follow the host API. They cannot be
assigned to an individual request or compared across arms sharing a
process.

The schedule rotates policy and delivery order deterministically.
The second synthetic pass reverses policy order and swaps which
delivery goes first. Keep every timeout, abnormal process exit,
unsupported answer, error, malformed frame and stopped ticket.
The [controller](../bench/vldb/wdbench/component_driver.py) keeps a
private append-only event journal. A hard request deadline or invalid
exchange may force a worker restart for a later ticket. The failed
ticket is never retried. A startup failure stops further work.
Launch only within an assigned interval. Stop if fewer than 15 GiB
of disk space remain. Each unstarted ticket still belongs in the
denominator.

## Synthetic controls

Each fixture includes one or more detached centers that satisfy
all ordinary probes. They can create a large mandatory product with
the independent variable even though their intermediate does not
reach the anchor. The two size settings use either 1 detached center
and 4 passive bindings or 768 detached centers and 1,024 passive
bindings. Exact typed answers are derived separately from the
generated edge sets and checked as multisets. The tests parse the
generated graph and independently compute reverse reachability and
the join. No successful answer can replace an unverified or failed
ticket.

* Sixteen fixtures cross those two size settings with eight patterns.
  `gap` has one long missing fixed interval. `fragmented` puts a
  one-step miss before the long gap and `reversed` swaps those
  companion clauses. The first-miss order can force an aligned
  traversal to examine every candidate. `free` has dense fixed
  matches and a missing free leaf. Source-order free-first checks
  can reject each key in one count in this case. Both registered
  sequence arms perform the same fixed-first testing order to isolate
  the jump, and both can pay more than that free-first alternative.
* `first` and `last` expose an actual supported center. `duplicate`
  reaches the same output through two different leading intermediates.
  The unchanged evaluator must preserve each copy. `direct` has no
  leading cursor.
* Four extra fixtures use reverse cycles with 16, 17, 4,096 and
  4,097 vertices. Two dense fixtures have 16,380 and 16,384 leading
  centers with missing free leaves, straddling the larger work bound.
  A probe can exhaust work before its vertex limit. Retain the
  observed reason.

The 22 fixtures, two passes, two interfaces and four arms give
352 calls. Report query status, gate outcome, logical work,
resident frontier bytes, materialized rows, reservation peak and
all cleanup violations. The operation inequality in the proof
applies only to paired completed checks under its assumptions.
An unchanged API failure after a witness remains a failure. Look
for regressions even when logical work decreases.

## Verification and privacy

[The diagnostic binary](../bench/vldb/wdbench/src/bin/wdbench-component.rs)
is gated by the `component` Cargo feature. It rejects inherited
`TL_*` and `TRIPLELIGHT_*` variables. The supervisor removes those
variables and private source paths from the launch environment.
Only the control and one query are sent on each frame. The worker
returns explicit outcome, ledger and work fields with the typed
body on success. No profiler, origin backtrace or plan dump runs.
The only guard state is allocated with the fresh budget and dropped
after the reply. Snapshot caches and process-wide allocator state
can persist until the worker exits.

[Receipt inspection](../bench/vldb/wdbench/component_report.py)
separates schema failures, accounting or answer disagreements,
unsupported comparisons and observed resource refusals. The real
publication pools the historical groups, shows status and decision
counts, suppresses all case peaks and suppresses a numeric total
unless at least three positive observations contribute. A retained
real total is rounded **down to a power of two**. Synthetic totals
are exact. Process statistics apply to whole workers. The real
publication includes sorted SHA-256 commitments to detailed private
records with independent 32-byte random openings. Researchers can
check the pooled counts immediately, or rerun from the source and
open a private run against its own publication. Keep the openings,
queries, terms, private paths and raw logs out of the repository.

Only a typed, independent comparison can establish a new answer.
A witnessed empty result, structural eligibility, a matching result
on the same snapshot, a lower refusal rate and a verified recovery
are distinct observations. Independent references acquired after
this registration must be labeled separately.

## Reproduction

From the repository root use a clean checkout, set `PRIVATE` to a
fresh protected scratch directory and `WDBENCH` to the pinned
checkout containing `Queries/`. Use `WORKER` for the full measured
revision. `CARGO_TARGET_DIR` must point outside the source tree.

```sh
set -eo pipefail
w=bench/vldb/wdbench
a=bench/results/runtime-accounting/component
python3 -B "$w/test_component.py"
python3 -B "$w/component_plan.py" | cmp - "$a/plan.json"
cargo test --locked --manifest-path "$w/Cargo.toml" --bin wdbench-component --features component
cargo build --release --locked --manifest-path "$w/Cargo.toml" --bin wdbench-component --features component
binary="$CARGO_TARGET_DIR/release/wdbench-component"
python3 -B "$w/component_driver.py" "$binary" "$PRIVATE/synthetic" --worker "$WORKER"
python3 -B "$w/component_verify.py" publish-synthetic "$PRIVATE/synthetic/private.json.gz" \
  --output "$PRIVATE/synthetic.json"
python3 -B "$w/component_verify.py" derive "$PRIVATE/synthetic.json" > "$PRIVATE/summary.json"
python3 -B "$w/component_verify.py" replay "$PRIVATE/synthetic.json" --output "$PRIVATE/summary.json"
```

For an explicitly scheduled real run, set `STORE` to the frozen
read-only snapshot and `STOP` to the latest allowed Unix timestamp.

```sh
keys="$PRIVATE/keys.json"
WDBENCH_COMPONENT_KEYS="$keys" WDBENCH="$WDBENCH" \
  cargo test --locked -p triplelight-exec --lib registered_component_eligibility -- --ignored
python3 -B "$w/component_plan.py" --roster "$WDBENCH" "$keys" | cmp - "$a/plan.json"
python3 -B "$w/component_driver.py" "$binary" "$PRIVATE/real" --worker "$WORKER" \
  --store "$STORE" --source "$WDBENCH" --keys "$keys" --stop "$STOP"
python3 -B "$w/component_verify.py" derive "$PRIVATE/real/private.json.gz" \
  --roster "$WDBENCH" "$keys" > "$PRIVATE/pooled.json"
python3 -B "$w/component_verify.py" verify "$PRIVATE/pooled.json"
python3 -B "$w/component_verify.py" replay "$PRIVATE/real/private.json.gz" \
  --roster "$WDBENCH" "$keys" --output "$PRIVATE/pooled.json"
```
