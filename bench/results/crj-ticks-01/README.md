# Competitive reachability joins under a hidden posting price

Reading the same RDF posting for two search roots may cost less than reading two unrelated postings. A scheduler rarely knows how much less. This experiment races two FIFO searches, keeping both a shared reserve at each posting and private progress for each root. The reserve pays once across all roots that touch that posting. The private payments limit duplicate work when sharing is cheap.

The [proof](proof.md) compares a completed run to an offline choice of prefixes on the **same** cursors with the **same** witness rule. For any common normalized nondecreasing discretely concave price the bill is at most $1+\sqrt n+1/Q$ times the optimum, given a valid cap $n\ge2$ on the number of private occurrences of a position. The price can be unknown during execution. At width one the factor is two. This bounds logical purchases. Scheduler time, elapsed time and memory are separate experimental questions.

The [price-split study](../crj-price-split-01/README.md) asks what happens when
different postings have different price curves. It also gives a lower bound
for a hidden common price when a key can have arbitrarily many visitors.
The number of charged copies and the number of possible visitors play
different roles in those bounds.

## Opt-in Rust implementation

Set `TL_CRJ=concave-paired` to use direct arrival and exhaustion, or `TL_CRJ=concave-meeting` to accept a shared positive interior vertex too. These experiments apply to eligible materialized row filters. They leave the default executor and factorized counts unchanged. The cap is the larger of the two oriented root counts, including roots that will never touch the posting. For both modes $Q=65536$, adding about $0.00001526$ to the bound.

```mermaid
flowchart LR
    R[All distinct pairs] --> F[Register both root sets]
    F --> P[Select undecided pair]
    P --> H[Expose or resume two heads]
    H --> K[Reserve and private payments]
    K --> D[Commit all ready deliveries]
    D --> V{Cached?}
    V -->|yes| C[Apply reply to its own FIFO]
    V -->|no| A[Read and remember neighbor or end]
    A --> C
    C --> W[Check proofs after both deliveries]
    W -->|pending| H
    W -->|next| P
    W -->|complete| S[Replay staged row decisions]
```

A paid list end can be reused. A parked occurrence can acquire a zero quote and lose it before its turn. A zero-time delivery still consumes a posting. A reserve overlap has one owner, stored using a forest with one outgoing edge per position and an incoming sum. There is no per-pair service timeline in the Rust kernel. See [implementation and arithmetic](bounds.md) for what is retained and charged.

Successful records include ties, zero-time rounds, retained cells and bytes, activations, virtual steps and ticks. A memory refusal and a clock fault both cancel the staged attempt. The reasons `clock_limit`, `clock_overflow` and `clock_invariant` distinguish invalid clock runs from `capacity`. A fallback has no completed ledger. Never count one as a successful clock run merely because the normal evaluator recovered the answers.

## A price with a known flat part

A charge for repeat deliveries can stop growing after a known width $m$.
The [saturation proof](plateau/saturation-proof.md) gives a bound of
$1+\sqrt m+1/Q$ for this smaller price family even if more than $m$
roots visit a posting. A charge increasing on every later delivery
lies outside that family when $m<n$.

The [graph experiments](plateau/saturation.md) separate the spending
limit from the first read of a reply. One deliberately faulty cache
satisfies the arithmetic checks and loses answers. The [worker
checks](../../vldb/wdbench/paired_subset.md#prices-that-stop-increasing)
also verify typed answers and the selected schedule. The default stays
unchanged.

```mermaid
flowchart TB
    B[Registered FIFO heads] --> M[Shared position and parked payment]
    M --> C[Cumulative price]
    M --> S[Price flat after a known width]
    C --> D[Selected heads]
    S --> D
    D --> R{Reply already read}
    R -->|No| F[Fetch edge or list end]
    R -->|Yes| A[Reuse the recorded reply]
    F --> P[Advance each selected cursor]
    A --> P
    P --> V[Check proof and replay rows]
```

Use `TL_CRJ=saturated-meeting` for $m=n$, `plateau4-meeting` for
$m=\min(4,n)$ and `plateau2-meeting` for $m=\min(2,n)$. Replace
`-meeting` with `-paired` to disable interior meetings. With one
root per side both implementations take the same unit-price path.

## Reproduce

Run from the repository root with Python 3.12 or newer, Node with BigInt and ES modules, and the project Rust toolchain. The arithmetic checks use no external data.

```sh
t=bench/results/crj-ticks-01
k=crates/triplelight-exec/src/path/crj/search/postings/calibrated/deferred
python3 -IB "$t/check.py" -v
python3 -IB "$t/compact.py" | cmp - "$k/compact.txt"
python3 -IB "$t/fan.py" | cmp - "$t/fan.txt"
node --single-threaded "$t/replay.mjs" | cmp - "$t/replay.json"
s="$t/plateau"
node --single-threaded "$s/saturation.mjs" | cmp - "$s/saturation.json"
node --single-threaded "$s/saturation.mjs" --trace | cmp - "$s/saturation.tsv"
python3 -IB -W error "$s/saturation_oracle.py" | cmp - "$s/saturation_oracle.json"
cmp "$s/saturation.tsv" "$k/saturation.tsv"
cargo test --locked -p triplelight-exec --lib path::crj
```

Exercise the native HTTP and embedded ID workers on generated graphs in a shared target directory.

```sh
export CARGO_TARGET_DIR="$(mktemp -d)"
cargo build --locked --features server,async --bin triplelight
cargo build --locked --manifest-path bench/vldb/wdbench/Cargo.toml --features owned --bin wdbench-ids
python3 -IB bench/vldb/wdbench/probe_concave.py "$CARGO_TARGET_DIR/debug/triplelight" "$CARGO_TARGET_DIR/debug/wdbench-ids"
python3 -IB bench/vldb/wdbench/probe_plateau.py "$CARGO_TARGET_DIR/debug/triplelight" "$CARGO_TARGET_DIR/debug/wdbench-ids"
python3 -IB bench/vldb/wdbench/probe_rollback.py "$CARGO_TARGET_DIR/debug/triplelight" "$CARGO_TARGET_DIR/debug/wdbench-ids"
```

For a separate verifier, add `--jena-classpath "$JENA_CP"` to any of the three probes.
Use an installed Apache Jena distribution with the CLI classes on the classpath.
The cumulative probe evaluates both predicate orientations of a negative fan, a cycle and
a nullable path. The saturation probe exercises first reads and repeated aliases on a
separate graph, including repeated input rows. Both check projected variable names, IRI
types and bag multiplicities against explicit expectations before starting either
worker. The development check used Jena 5.4.0. The native checks are also runnable
without Java.

The rollback probe builds a separate 25,330-triple graph. It sends 160
requests across both APIs, both directions and all eight cumulative or flat
price policies. With 64 MiB, the easy and hard variants both complete under
the requested policy. With 1 MiB, the hard variant must decline during the
sixth demand. The fallback must reproduce the five-row answer, including a
later duplicate. An easy request on either side of the refusal checks
recovery in the same worker. The probe uses explicit RDF terms, per-step
clock controls and both full answer bags. It measures no speedup.

Private decision and factor traces require different destinations. Keep
both separate from every aggregate log, including the memory and
representation logs. On Unix use an owner-only regular file with a single
link. A conflicting destination omits the private record. These checks
assume stable paths and a serialized client for each set of files.

## Scope of checks

| Check | Coverage |
|---|---|
| `check.py` | Ten tests, including a 2,048-child forest, exact radical guard branches, square-cap recurrences, invalid input, stale zero quotes, ties, clipping and changed allocation |
| `compact.py` | 420 canonical nonempty two-root, two-key histories of lengths one to six, checked transition by transition in Rust |
| `replay.mjs` prefixes | 1,640 seeded schedules across caps 2–10, 6,461 overlaps, 579 simultaneous activations, 1,242,170 comparator masks and 8,509,982 intermediate-cap inequalities |
| `replay.mjs` fully exercised histories | 640 seeded schedules across caps 2–8, 2,982 overlaps, 395,222 comparator masks and 1,973,518 intermediate-cap inequalities |
| Cross-language | Identical event digest on 224 separate synthetic schedules and 4,474 transitions, covering post-step accounting and ownership |
| Reciprocal arithmetic | 17,442 BigInt input pairs, including 557 exact divisions, checked against integer square inequalities |

The two JS suites contain both the general clock and the cap-two fixed-quota control. They exercise finite schedules and may overlap. Each comparator mask also gets both endpoint-law checks. The JS replay retains a chronological tape solely to independently verify every forest claim and evaluate retrospective dual rates. Its floating square root guesses must pass exact integer witnesses before use. The live references retain no timeline. The Python and JS trajectory checks expect SHA-256 `735bf77002d56a60b79437febcf230680c829c17208b368f4c000672fa4a9905`.

## Calling convention

`Clock.expose(role, key)` creates one new private occurrence with role 0 or 1. The caller supplies a stable full position identity, including the predecessor or explicit start marker. Retain the returned `Head` while parked. Call `advance(left, right)` only on a still-unresolved pair satisfying the comparator condition. The returned bit mask identifies **all** deliveries, with bit zero for the first role. Buy every ready copy including ties. A virtual step on its own yields no posting reply. The caller owns search, prefix identity, cap enforcement, settlement and retirement. `step` exposes an individual transition for diagnostics. Reserve–reserve steps must continue through the first drain.

## Preserved negatives

* The initial V8 draft called the nonnegative ceiling helper on $(k-1)Q+F$ before checking $k=0$. It stopped with `Error: sqrt` on the fourth fully exercised history, cap two, $Q=65$, fixed-quota policy. The corrected checker guards the delivery lower bound at $k=0$ and still checks every zero-delivery comparator mask. All 640 histories were replayed from the original seed.
* Without heavy-share clipping, the nine-selection cap-two control gives scaled local slack $-99+70\sqrt2<0$. Restoring clipping gives $-99+76\sqrt2>0$. The former is a failure of this local certificate.
* The binary64 recurrence produces a false tie at step 29 and reversed order at 30. In the cap-three parked-copy fixture the provisional quote changes from nine to zero and back to nine. The cap-four exact-grid fixture shows a different first delivery under the new allocation.
