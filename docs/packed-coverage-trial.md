# Repeated join study with selective frame coverage

The [coverage bound](../bench/vldb/packed_progressive.md) counts logical
frame validations under fixed demand and continuous residence. The
experiment asks when those saved validations repay mask allocation,
directory work, atomics, extra paging and a smaller complete posting pool.
All candidate policies stay opt-in.

```mermaid
flowchart LR
  subgraph Before
    A[Fresh worker] --> B[Single query and repeats]
  end
  subgraph Ordered_workloads
    C[One immutable graph and boot] --> D[File eviction and observed residency]
    D --> E[Fresh worker]
    E --> F[Optional seven-query priming sequence]
    F --> G[First cycle in fixed order]
    G --> H[Seven repeated cycles]
    F & G & H --> I[Independent typed result checks]
    C --> J[Separate embedded trace replay]
    J --> K[Rank savings and changed dispatch]
    J --> I
  end
```

## Controls

Build and verify main and candidate V5 once each on the deterministic
1,402,467-triple graph used by the [integrated trial](packed-integrated.md).
Require byte-identical stores and rehash them after use. The two builds
record bytes per triple, wall and CPU time, ingestion rate, peak RSS and
sampled scratch use as deployment controls. One build per arm gives no
estimate of variance.

Use the [frozen schedule](../bench/vldb/packed_study/progress_plan.py).
For each interface and workload, rotate the order of eight arms then run
the reverse order. The queries within a workload always stay in the
specified order. Both individual requests and sequences matter.

* Six isolated requests cover scatter, clustering, early elimination,
  reordering and eight-way intersection. Each worker repeats one request.
* A sequence of nine uneven pairs exercises overlap between distinct
  sources and the same target.
* The same eleven multi-input requests run in ascending and descending
  query-number order in different workers. A third worker gets seven
  priming requests before ascending order. Record all prologue costs
  separately. A primed speedup alone does not establish an overall gain.

The baseline is main. The candidate first runs with all switches off,
then with complete adaptive postings only. Hold the posting policy fixed
for the remaining arms. Compare adaptive filter selection, fence and
feedback, one retained boundary, selective coverage, and coverage with
galloping directory search. The last comparison isolates search. Compare
coverage against fence for pairs and adaptive for multi-input joins to
keep complete-target reuse fixed wherever possible.

A run contains 320 fresh workers and 12,512 calls. A separate embedded
run produces 515 individual diagnostics. The checker compares every
answer against independently enumerated typed bindings including
multiplicity. It checks that galloping changes directory work only,
compares avoided validations against reported reuse whenever dispatch
aligns, and preserves the list of changed dispatches. Trace timings do
not enter the measured sample. Embedded dispatch is evidence about
that worker alone.

## Interpretation and replay

The Linux protocol evicts only the six disposable store files before
starting a worker. Label its first request cold only when no resident
file pages were observed before startup. Keep first requests with
residual residency separate. Startup reads can warm pages. The first
cycle of a multi-query workload includes later requests, so it cannot
be labeled cold. Development hosts may use `--no-evict`, with residency
explicitly uncontrolled. HTTP timings include local transfer and full
response consumption. Rust ID timings measure numeric result consumption.
Wall time and serial calls per second for both are reported separately.

Per-query time ratios are the median of two ratios, each dividing the
median of one arm's calls by its same-turn control median. Values above
one are losses. Compute nearest-rank percentiles over individual calls
within one interface, workload, policy and phase. Two turns share the
host and calls share workers, so the tails are descriptive. Report
timeouts and missing observations separately. Any failure prevents a
completion seal and the checker rejects incomplete campaigns. Retain
their raw logs before retrying.

Build isolated `BASE` and `CANDIDATE` executables as in the integrated
trial. Use fresh paths for `WORK` and `OUTPUT`.

```sh
p=bench/vldb/packed_study
RAYON_NUM_THREADS=4 python3 -B "$p/progress_trial.py" \
  "$BASE/target/release" "$CANDIDATE/target/release" "$WORK" "$OUTPUT" \
  "$(git -C "$BASE" rev-parse HEAD)" "$(git -C "$CANDIDATE" rev-parse HEAD)"
python3 -B "$p/check_progress.py" "$OUTPUT"
python3 -B -m unittest discover -s "$p"
```
