# Can a capped HTTP result leave its worker available?

The standard HTTP sweep started 532 processes for 2,658 requests. Each
of the 531 byte-cap failures caused a restart. This experiment tests
whether finishing a short excess transfer can avoid some restarts while
keeping the original answer limit. The default remains unchanged.
There is no full-corpus performance result for the experimental policy.

## Recovery protocol

```mermaid
flowchart TD
    F[First frame declared above remaining cap] --> A[Standard worker]
    A --> S[Record byte cap and restart]
    F --> B[Opt-in drain]
    B --> C[Record cap time and release buffered prefix]
    C --> D{Terminal frame within both budgets?}
    D -->|No| S
    D -->|Yes| E{Process alive and clean cgroup?}
    E -->|No| R[Reap worker and check for OOM]
    E -->|Yes| K[Record byte cap and retain process]
    S --> N[Next request on a new connection]
    R --> N
    K --> N
```

`--http-drain` applies only to HTTP. On the real corpus it requires
the same worker cgroup controls as the comparison. The first oversized
frame still makes the answer incomplete. The standard parser detects
the crossing before reading any payload from that frame. The opt-in
reader releases the buffered prefix and discards at most 32 MiB of
additional payload in blocks of at most 256 KiB. The crossing frame
counts against this new limit in full. A single oversized Content-Length
that exceeds the discard budget is refused immediately.

A 500 ms timer bounds the discard phase within the original wall deadline.
Only a complete frame stream on an HTTP 200 SPARQL JSON response qualifies.
Malformed framing, premature EOF, an exhausted budget, worker exit or
memory pressure forces a restart. A cgroup OOM kill still takes precedence
over the byte-cap status. The next request uses a fresh connection.
The worker can retain process state only after a complete transfer.
Merely closing a connection and issuing a readiness query could let a
different request thread answer before the previous producer finishes.

Each discard record contains the cap-crossing time, time spent after
the crossing, payload bytes returned by completed reads and disposition.
A blocked read interrupted by the deadline can consume bytes before
reporting them. The total clock includes the discard. The checker never
treats a discarded body as an answer. Late server-side serialization
errors may remain hidden after the cap, just as they can after immediate
disconnection. The ordinary campaign packer rejects experimental receipts.

## Byte-fit estimate

[Redacted observations](../bench/results/crj-http-drain/observed.json.gz) ·
[Estimate and candidate case IDs](../bench/results/crj-http-drain/estimate.json)

Of 531 oversized HTTP requests, 530 have embedded cardinalities.
`opts/373` is missing one. At least 31 cases would exceed 64 MiB even
if every binding were an empty JSON object. Conditional median body
size suggests **85 potential fits** within the additional 32 MiB.
These include 42 `paths`, 13 `single_bgps`, 11 `c2rpqs`, 10 `opts` and
9 `multiple_bgps` cases.

The model uses 580 complete HTTP bodies with at least 1,000 rows.
For every training case it divides body bytes by rows times projected
width. It first pools examples by family and width, falls back to width,
then to the whole sample until at least eight examples are available.
It estimates the target size from the target row count and projected
width and keeps only estimates above the already observed cap.
The model uses the median remaining size. Projection width includes
unbound slots. Calibration below hides every body above a smaller cutoff
and checks whether the median predicts a fit within twice that cutoff.

| Simulated cap | Training bodies | Predicted fits | Actual fits | Correct fits | False positives | Missed fits |
|---|---:|---:|---:|---:|---:|---:|
| 4 MiB | 357 | 90 | 80 | 77 | 13 | 3 |
| 8 MiB | 437 | 64 | 65 | 61 | 3 | 4 |
| 16 MiB | 502 | 74 | 78 | 71 | 3 | 7 |

The model extrapolates beyond observed sizes, ignores the exact crossing
frame boundary and assumes successful serialization to the end. A second
sensitivity calculation divides possible tail sizes by whole-request
transfer rates from the training cases. Summing within-budget fractions
per target gives about 29 potential fits after imposing the timer.
The training clock includes query execution and is a weak proxy for tail
delivery. Neither number predicts a measured throughput improvement.

If $k$ restarts are avoided, the average saving per avoided restart must
exceed $D/k$ to offset $D$ seconds of extra draining with all other costs
fixed. At the nominal worst-case $D=531 \times 0.5$ seconds, this is
3.12 seconds for 85 recoveries and 9.16 seconds for 29. The residual
between whole-job and request wall clocks includes checking and other
overhead, so it cannot identify mean restart cost.

## Reproduction

```sh
w=bench/vldb/wdbench
r=bench/results/crj-http-drain
python3 -B "$w/http_drain_estimate.py" report "$r/observed.json.gz" --verify "$r/estimate.json"
WDBENCH_HTTP="$server" python3 -B -m unittest discover -s "$w" -p 'test_http_drain*.py'
```

The optional real-server test uses 4,096 synthetic triples. A capped scan
followed by an independently checked sentinel used two processes by default
and one under recovery in local testing. Fault tests cover exact limits,
truncation, malformed separators, deadlines, worker exit and OOM reporting.
A Linux corpus run is still needed to measure actual cgroup behavior.

Given the private standard and experimental directories, the following
commands regenerate the size evidence and compare the recovery receipts.

```sh
python3 -B "$w/http_drain_estimate.py" extract "$ids" "$http" "$out/observed.json.gz"
python3 -B "$w/http_drain_report.py" "$http" "$experimental"
```

Run the [ordinary HTTP protocol](../bench/vldb/wdbench/README.md) first
and add `--http-drain` only for the second arm, keeping the same server,
boot, query order, caps and budgets. For a gate with an in-run Jena
reference, pass its audited pack to the reporter with `--reference`.
Preserve whole-job start and finish times for both arms. The report
lists client exchanges and recovery costs, while the outer interval
also covers starts, shutdown, checking and cleanup.
