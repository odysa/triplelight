# Wave 58. Reuse prior OPTIONAL output when complete bindings repeat

A Cartesian prefix can present the same sequence of keys repeatedly with different payloads. A global memo table would duplicate potentially large right-side results. This implementation keeps a bounded ring of offsets into already emitted output. It proposes a stride using the first repeated binding. **Every reuse requires equality on all input slots read by the right BGP**, including hidden and unbound slots. An irregular sequence simply resumes normal evaluation for that row.

The operator handles unfiltered, triple-term-free basic graph patterns in the correlated branch after the [ordered star](perf-vldb-wave57.md) declines. Before consuming a left row, it compares the future row one stride ahead and records the verdict with the current result start. A miss contributes exactly one unchanged row. A hit copies only right-side columns onto each new left payload. The next range start bounds the previous range, including stride one. The offset ring costs at most 1 MiB and at most 1/128 of the remaining query budget when one is set. Every additional row still requires expansion space.

```mermaid
flowchart LR
  subgraph Before
    B[Repeated left keys] --> E[Evaluate every right group]
  end
  subgraph After
    C[Check candidate stride] --> T[Compare every right input slot]
    T -->|Equal| R[Replay charged range on current left payload]
    T -->|Different| N[Evaluate right group]
    C -->|No usable stride| N
  end
```

## Results

The comparison is `9d1127a2` to `b713b896` with the same [ABBA protocol and host](perf-vldb-wave57.md). The [fixture](../bench/vldb/optional_replay.py) has 17,552 triples. It includes 128 tags paired with 64 keys, independent groups, filtered and irregular controls and 8,192 distinct left keys. All ten typed bags agree in all three APIs. Times are sums of per-case mean process medians in ms, with faster cases in parentheses.

| Rayon workers | HTTP | Owned Rust | Embedded IDs |
|---:|---:|---:|---:|
| 1 | 245.549 → 122.223 (7/10) | 258.966 → 123.629 (7/10) | 216.083 → 89.373 (7/10) |
| 4 | 241.934 → 118.375 (7/10) | 242.768 → 108.456 (8/10) | 219.133 → 89.828 (8/10) |

At four workers, the payload case with 14,336 rows moved from 37.889 to 4.688 ms over HTTP. The unique-key control moved from 24.007 to 24.631 ms. The filtered and partial controls also slowed down over HTTP. The benefit depends on repetition in the projected bindings and enough work to amortize looking for it.

All 48 separate attempts to expand 65,536 results under 1 MiB refused with HTTP 503 and passed the follow-up answer check. At four workers median refusal across both orders moved from 5.734 to 2.883 ms. Both maximum server high-water marks were 25.05 MiB.

The [reports](../bench/results/vldb-wave58/) and [reproduction commands](perf-vldb-wave57.md#checks-and-reproduction) use `optional_replay.py`. Run `python3 bench/vldb/check_optional_runs.py bench/results` to rebuild both independent oracles, check the common binary and boot, recalculate all four paired tables and audit all 96 refusals.
