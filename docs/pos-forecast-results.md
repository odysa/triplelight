# Forecasting bounded POS output from anonymous frame journals

A standalone Rust extension reproduces six [physical
journals](pos-buffer-audit.md) and projects additional output
policies without a source store. It also completed an artificial
4,896,750-frame stress case in about 30 seconds on a shared
Darwin ARM64 host, peaking at 93,388,800 bytes of child RSS.
**No billion-row source store was read in this study.** All large
numbers below refer to the [synthetic
geometry](pos-forecast-protocol.md#resource-probe).

```mermaid
flowchart TB
    subgraph Before
      J[Eight-byte frame records] --> P[Six price checks]
      P --> E[Equal-slot forecasts]
    end
    subgraph After
      A[Same records] --> V[Reconstruct all 73 earlier checks]
      V --> W[Inline and six proposal widths]
      W --> C[Uniform retention certificate]
      W --> Q[Independent rank-indexed queue]
      Q --> G[In-place page permutation]
      Q --> S[Free stacks and aligned trees]
      G --> M[Writer counts and copies]
      S --> M
      M --> R[Compare prior measurements]
      C --> R
    end
```

## Verification and scope

At the original six journal digests, all 438 earlier verification
lines still match. The additional 420 lines cover seven placements
per graph. An independent Python model reconstructs every admission
decision, fixed-slot winner, grant count, pressure split, in-place
movement, vector length and vector submission forecast, including
rejected proposals. The price bound uses the
[uniform-price proof](pos-forecast-proof.md).

The previous [physical trial](pos-dyadic-results.md) covers four
of these settings. The forecasts agree with the requests and copy
counts of all 168 admitted workers, their vector view and largest
span counts where applicable, and 24 vetoes. The three other
settings have no output-worker measurements here. Actual short
writes, interruptions and fallback can increase the counts. Any
new deployment needs separate verification.

| Admitted controls | Cases | Equal-slot pairs | Capacity lower | Capacity and uniform lower | Pool pairs |
|---|---:|---:|---:|---:|---:|
| Original measured settings | 21 | 1,035 | 388 | 417 | 521 |
| Additional prices | 12 | 614 | 217 | 238 | 302 |

The original 21 cases have a stronger
[variable-price lower bound](pos-pool-bound.md) of 472. A uniform
price trades certificate strength for bounded evaluator space.
For the additional three rejected settings in the original panel,
the counterfactual pool would use 57 pairs. The six additional
vetoes would use 134 pairs. Those nine proposals were rejected
by the whole-plan price rule.

## Artificial pressure case

The synthetic generator streams 39,174,000 bytes through a pipe
in completion order. Each of 96 ascending chains has at most
51,008 records. A record carries a 512-byte body and 36-byte
directory entry. All records are independent, so the seven
scenarios have the same lengths. The positive sharing prices
veto the proposals on equality.

| Quantity | Synthetic result |
|---|---:|
| Original paired requests | 4,896,750 |
| Equal-slot winner at 32 slots | 3,305,326 |
| Capacity-only lower bound | 10,272 |
| Uniform retention lower bound | 446,674 |
| Pooled paired requests | 526,558 |
| Pooled pressure cuts | 526,462 |
| Peak simultaneous prefixes | 96 |
| Peak pages | 496 |
| Equal-slot logical copies | 1,000,892,452 B |
| Gathered logical copies | 6,982,870,580 B |
| Vector logical copies | 2,683,414,068 B |

The pool forecasts fewer output pairs and **more logical copy
bytes** than equal slots even with vector emission. The equal-slot
policy often writes a singleton directly in this interleaving.
The pooled writer stages almost all frames. All six vector modes
fit every span into a single submission in this stress case.
The longest span of adjacent views is only 13. These outcomes
depend on the synthetic interleaving.

The [raw probe](../bench/results/vldb-pos-forecast-v1/synthetic-96x512.json)
records 30.28 seconds elapsed including input generation and
piping, 28.47 child user seconds and 0.09 system seconds.
No source files, posting data or POS output are present in the
worker. Its memory includes an order array, one decoded metadata
record and one active width per rank. The bounded scheduler,
page labels and lower-envelope workspace are separate. This
probe measures the forecast tool, with no inference about a
loader, HTTP server or embedded query executor.

## Replay

Use [de2c4e92](https://github.com/odysa/triplelight/commit/de2c4e92c1524e687f3e2e972fb4a3cfc1c92279)
for the standalone worker and runner. Keep the
`writer_forecast.rs` file and `writer_forecast/` submodules beside
`buffer_replay.rs`. The default transcript has not changed.
Use fresh output paths. Select a journal directory from the
[existing captures](../bench/results/vldb-pos-journal-v1/)
or a separately acquired complete receipt directory.

```sh
P=bench/vldb/packed_study
rustc +1.100.0 --edition 2024 -O -D warnings "$P/buffer_replay.rs" -o "$REPLAY"
python3 -B "$P/writer_replay.py" "$REPLAY" "$OUT" --journal "$JOURNAL"
python3 -B "$P/writer_replay.py" "$REPLAY" "$STRESS" --synthetic
```

For receipt-level checks run at the evidence revision.

```sh
python3 -B -m unittest discover -s bench/vldb/packed_study -p test_writer_replay.py
```

This validates deterministic forecasts against the earlier
[forecast receipts](../bench/results/vldb-pos-forecast-v1/) and
their recorded digests. The full synthetic stress replay is
explicit and excluded from ordinary tests.
