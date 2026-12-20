# Wave 75. Independent full-corpus answer checks at one billion triples

TripleLight's embedded and HTTP workers both completed **1,211 of 2,658**
WDBench queries under the standard output and execution limits. Both
matched **all 1,065 complete Apache Jena answers** on the same mapped
graph, covering 8,201,720 rows and 100 empty bags. The two TripleLight
workers agreed with one another on all 1,211 complete answers. Agreement
between interfaces is a weaker test because they share the executor.

[Five full sweeps](../bench/results/vldb-wave75/coverage.md) ·
[Clock distributions](../bench/results/vldb-wave75/latencies.md) ·
[Per-query evidence](../bench/results/vldb-wave75/) ·
[Audit contract](../bench/vldb/wdbench/audit.md)

```mermaid
flowchart LR
  subgraph Before
    H[Source HDT] --> G[Jena gate]
    D[Mapped store] --> I[Earlier full ID worker]
  end
  subgraph After
    H --> O[Jena original full]
    H --> M[Jena mapped full]
    D --> R[Rust ID worker]
    D --> W[HTTP worker]
    R --> A[Compare typed bags]
    W --> A
    M --> A
    O --> X[Separate mapping check]
    M --> X
    I --> C[Track earlier failures]
    R --> C
    R --> T[Align clocks to complete answers]
    W --> T
  end
```

## Study design

The [query manifest and HDT](../bench/vldb/wdbench/README.md) are frozen.
The [mapping](../bench/vldb/wdbench/variant.json) substitutes 55 object
terms on 56 triples. The four-order store has 1,253,567,798 triples and
manifest SHA-256 `6dba55f253a8fb23b1c81c0dde2050990ecae31d50756dab6e30b28be495d202`.
The primary comparison applies the same mapping to Jena's HDT reader.
The original graph is a sensitivity check. The [scope argument](perf-vldb-wave64.md)
covers 2,573 query patterns, leaving 85 undecided.

The TripleLight release under test is [fe5f68e8](https://github.com/odysa/triplelight/commit/fe5f68e8355b34469de5bdfe2dcbd95b23197988),
called `sweep7`. Its predecessor is the [Wave 68](perf-vldb-wave68.md)
`wdoptional` build. This historical comparison predates the competitive
reachability scheduler. The [meeting study](crj-corpus-meeting.md)
reports that separate intervention.

Each sweep submitted all five query families in source order. Queries
ran individually with a 60 s deadline and 2 s client grace. A successful
result must fit 100,000 rows and 32 MiB, with a complete typed SELECT bag.
The comparison retains multiplicity, empty results and projection names.
An unsupported blank-node comparison, partial body or count alone does
not pass. See the [earlier failure transitions](../bench/results/vldb-wave75/coverage.md#earlier-failure-outcomes)
and the per-input sidecars for observed result sizes beyond this boundary.

TripleLight used the same GCP n2-highmem-4 boot, four Rayon threads,
6,144 MiB index cache, 1,024 MiB query budget, a 12 GiB worker cgroup
and no swap. Statistics were disabled. Embedded ran first, then HTTP.
No system cache eviction separated the runs. The independent runs used
Apache Jena ARQ 4.3.2 with hdt-jena 3.0.10, OpenJDK 21.0.11 and a
1,536 MiB heap on an arm64 Mac. The pinned Java harness revisions were
`4e1f2f0e` for the original and `3ea8e287` for the derived graph. Java
heap, worker cgroup and charged query memory measure different things.
The separate host and resource policies rule out a Jena speed ranking.

## Coverage and losses

| Disjoint outcome | Jena mapped | Embedded Rust | HTTP |
|---|---:|---:|---:|
| Complete typed bag | 1,065 | 1,211 | 1,211 |
| Query memory refusal | 0 | 750 | 750 |
| Row cap | 816 | 645 | 116 |
| Byte cap | 429 | 1 | 533 |
| Timeout or client timeout | 319 | 7 | 4 |
| Blank-node check unavailable | 28 | 44 | 44 |
| Transport failure | 1 | 0 | 0 |
| Total | 2,658 | 2,658 | 2,658 |

There are 146 TripleLight-only complete results under the same-graph
comparison. The two workers agree on those 678,327 rows, but this Jena
run cannot independently certify them. Neither engine supplied a complete
typed bag for the other 1,447 patterns. The reported 45.56% TripleLight
coverage thus leaves most of the workload unresolved under these limits.
Changing a cap can expose a different failure. HTTP may abandon a large
body before observing its full row count. Embedded execution checks the
row count before serializing terms.

Against the earlier embedded baseline, all 1,142 earlier completions
were preserved. Of 69 newly complete cases, 57 previously reported a
memory refusal, seven lost the worker to OOM and five timed out. Of
67 earlier worker OOMs, 54 still hit the query memory limit, five hit
an output cap and one timed out. This is why disappearing worker deaths
alone are a poor measure of recovered answers.

The two Jena runs each completed 1,065 queries but overlapped on 1,063.
For `multiple_bgps/17` and `c2rpqs/130` only the mapped Jena run completed.
For `paths/123` and `c2rpqs/131` only the original Jena run completed.
Every missing case in these four was a timeout. All common Jena bags
agreed. The two additional cross-graph matches do not change the primary
same-graph count.

## Latency and serial throughput

One observation per query gives workload quantiles, not repeated-trial
confidence intervals. Nearest-rank percentiles below use the same 1,211
typed answers on both sides. The Rust ID timer spans query execution and
a walk over the ID rows. It stops before serialization. HTTP covers the
request through the response body. Both exclude answer verification and
worker launch. The [campaign windows](../bench/results/vldb-wave75/campaigns.json)
include all starts, refusals, timeouts and validation, at one-second
resolution. The workload was serial, without an offered-load sweep.

| Interface | p50 ms | p95 ms | p99 ms | Job seconds | Attempts/s | Typed/s | Starts |
|---|---:|---:|---:|---:|---:|---:|---:|
| Embedded | 2.615 | 680.146 | 6,401.806 | 3,100 | 0.8574 | 0.3906 | 1 |
| HTTP | 13.811 | 707.784 | 3,651.157 | 5,447 | 0.4880 | 0.2223 | 534 |

The higher embedded p99 coincides with materially different I/O.
The embedded lifetime peaked at 12,884,901,888 cgroup bytes and recorded
61,428,584,448 read bytes. The maximum HTTP lifetime reached 8,117,792,768
bytes and all HTTP lifetimes together recorded 6,513,958,912 read bytes.
Cgroup peaks include charged cache pages. Neither worker recorded an OOM
kill. Read volume and cold process restarts confound the timer comparison.
A lower HTTP p99 here does not imply a lower intrinsic protocol cost.

## A transport failure that changes with stack size

Both full Jena passes reported a transport failure on `paths/67`. The
[isolated diagnostics](../bench/results/vldb-wave75/paths67.json) preserve
the original mapped sample and every retry separately. Two fresh processes
also failed. Capturing Java stderr exposed `StackOverflowError` and 988
recorded `PathEngineSPARQL.ALP_1` frames. A 16 MiB Java stack let the
worker reach the row cap after 42.1 seconds. Repeating through the
published standalone harness reproduced the default overflow and timed
out with the larger stack. The two TripleLight workers exceeded the row
cap. None of these attempts supplies a complete answer.

## Reproduction

Use the [pinned build and campaign instructions](../bench/vldb/wdbench/README.md)
with the HDT, FOQ and Java artifacts kept private. Use
[the audit commands](../bench/vldb/wdbench/audit.md) to project each
campaign. Recreate latency sidecars using `latency.py extract PACK ROOT OUTPUT`
where `ROOT` contains the private receipt and attempt ledger. The
[standalone diagnostic](../bench/vldb/wdbench/isolated_path.py) only
launches the isolated case. It creates fresh output directories and
keeps JVM diagnostics separate from the full sweeps.

```sh
w=bench/vldb/wdbench
s=bench/results/vldb-wave68
r=bench/results/vldb-wave75
python3 -B "$w/test_latency.py"
for label in original derived sweep7-ids sweep7-http; do
  python3 -B "$w/counts.py" check "$r/$label.json" "$r/$label-counts.json"
done
python3 -B "$w/latency.py" report \
  --run "$r/sweep7-ids.json" "$r/sweep7-ids-time.json" \
  --run "$r/sweep7-http.json" "$r/sweep7-http-time.json" | cmp - "$r/latencies.md"
python3 -B "$w/report.py" fresh-coverage.md --scope "$s/scope.json" \
  --original "$r/original.json" --derived "$r/derived.json" \
  --candidate wdoptional "$s/full/wdoptional-ids.json" \
  --candidate sweep7 "$r/sweep7-ids.json" --candidate sweep7 "$r/sweep7-http.json" \
  --baseline wdoptional
cmp fresh-coverage.md "$r/coverage.md"

# Private reproduction of the fresh process diagnostics
python3 -B "$w/isolated_path.py" "$SOURCE" "$HDT" fresh-default --tool "$TOOL" --index "$INDEX"
python3 -B "$w/isolated_path.py" "$SOURCE" "$HDT" fresh-raised --tool "$TOOL" --index "$INDEX" --stack-mib 16
```

The public checks verify internal consistency and the committed digests.
Independent regeneration requires the pinned input bytes, workers and
resource controls.
