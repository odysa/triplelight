# Prospective test of aggregate workspace thresholds

The earlier 468 generated OPTIONAL requests revealed 348,667 to 349,617 B
of role-specific scratch whenever the selective filter ran. Here we freeze
a prediction at seven **new cache sizes** plus a repeated check at 32 MiB.
Graph, questions, isolated worker processes, build and configuration are
the same. The outcome is a transfer across cache sizes on these cases.
This test cannot establish speed, a cold-filesystem benefit, performance
on a different graph, or thresholds for other ABIs.

* Worker `cf750de224ce0d6e8a247a8ba2ee5eea54ba96da`,
  executable SHA-256 `b525238a570b28e29054272c47db8e84c023ab15fa736bd2a473174068b57e58`.
* [Prespecified assignments and predictions](../bench/vldb/packed_study/role_transfer.py)
  have canonical JSON SHA-256
  `e127656ebdad6c43c89cbd6797da4238ad570e29a19186e9088b580790c862c8`.
  The assignment pairs alone hash to
  `d43e2e9e4e50c87bd2b02b50694fe853d17e4bb57acd6cfdcab4105a6a4f399b`.
* Keep all 208 requests in question-major order. Each of the 13 questions
  runs with hybrid and fence readers at each of the eight policy points.
  Compare the PSO guard, route, requested scratch, lender count and rolled
  back bytes per request. Report every mismatch or failed attempt. Verify
  typed COUNT answers and pool transactions independently.

For cache M MiB, the worker divides bytes by seven on SPO, POS and
OSP and by eight on PSO. Each order dedicates one group per 16 cache
groups up to a 32 MiB ceiling, inactive here. One group is 16 shards
times 256 rows times 24 bytes. On this build each pool retains 640 B
for its directory. Its usable capacity at divisor d therefore equals

```text
max(0, 98304 × floor(2M / (3d)) − 640).
```

The snapshot checks for a PSO pool before starting any packed operation.
At 11 MiB that order has zero groups. Predict all 26 requests bypass
the packed reader, including the eight hybrid cases otherwise serviceable
without large scratch. At 12 MiB the four pools sum to 390,656 B and
all eligible role-specific requests fit when split. At 31 MiB they sum
to 783,872 B. The 13 fixed-size split attempts must roll back exactly
10,190,336 B in aggregate. At 32 MiB 11 groups suffice. For local
admission the owners use divisor seven and first reach four groups at
42 MiB and eleven groups at 116 MiB.

| MiB pair | Policy | Expected accepted hybrid | Expected accepted fence |
|---|---|---:|---:|
| 11 → 12 | Sized and split | 0 → 12 | 0 → 12 |
| 31 → 32 | Fixed and split | 8 → 12 | 3 → 12 |
| 41 → 42 | Sized and local | 8 → 12 | 3 → 12 |
| 115 → 116 | Fixed and local | 8 → 12 | 3 → 12 |

A 31-row source stays below the configured floor. Each upper point
includes three successful empty intersections per reader. Missing the
packed path should always preserve the logical count via ordinary seeks.

```sh
python3 -B bench/vldb/packed_study/role_transfer.py "$PINNED_SOURCE"
python3 -B bench/vldb/packed_study/role_transfer.py "$PINNED_SOURCE" \
    --capture "$LOADER" "$WORKER" "$OUT"
```

The first command prints hashes only. For a rebuild on another machine
pass `--rebuilt` to the second command and retain the new binary hashes.
A rebuild must use the same source commit.
