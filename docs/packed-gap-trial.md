# Controlled layout and reader comparison

This experiment crosses POS sharing and adaptive coding with increasingly
direct query kernels. It tests the [ordered lane reader](../bench/vldb/packed_access.md)
and the [gap mask kernel](../bench/vldb/packed_gap_mask.md). Every reader
is opt-in. The campaign keeps each physical store unchanged throughout
all query ablations.

```mermaid
flowchart LR
  subgraph Before
    A[Fixed graph] --> B[V5 or experimental layout]
    B --> C[V5 direct masks or decoded triples]
  end
  subgraph Crossed_study
    D[Same graph and one boot] --> E[Main and four candidate layouts]
    E --> F[Checksums, graph verification and decoder samples]
    E --> G[Mirrored worker order per query]
    G --> H[Decoded vs V5 stream vs checked lane]
    H --> I[Direct short gaps vs lane]
    I --> J[Retained projection vs stream]
    E --> K[Separate first and repeat diagnostics]
    K --> L[Logical demand, retries and delivered rows]
    J & K --> M[Arithmetic and enumerated typed answers]
  end
```

## Matrix

All stores contain the same 1,402,467 triples. Build main V5 first,
then candidate V5, candidate V5 with OSP references, candidate V6
and candidate V6 with references. Repeat in reverse. Each query uses
the first verified store of its kind. Repeat builds must be byte-identical.
The V5 control must also match main. Record ingestion throughput, CPU,
peak RSS, bytes per triple and temporary allocated disk blocks sampled
every 10 ms. Sampling may miss short peaks. Independently compare two
adjacent logical frames at each of 64 stratified ranks per permutation
against main after timing. Sampling complements whole-file verification.

The [plan](../bench/vldb/packed_study/gap_plan.py) fixes the following
nested controls. The off arm measures the unmodified query path in
the candidate. All other arms hold layout selection, fence filtering
for uneven pairs and feedback for uneven multi-input filters fixed.

| Layout | Controls in addition to disabled execution |
| --- | --- |
| V5 | decoded, stream, reuse |
| V5 with OSP references | decoded, stream, lane, reuse |
| V6 | decoded, stream, lane, words, reuse |
| V6 with OSP references | decoded, stream, local, shared, lane, words, reuse |

* Decoded reads checked triples before building transient postings.
  Stream activates the existing unshared V5 kernels. A V6 stream is
  a negative control for accidental V5 dispatch.
* Lane enables one-column projection on eligible local and OSP-backed
  frames. On V6 with sharing, local-only and shared-only isolate each
  source. Word masks are enabled for eligible local V6 gap streams in
  the words arm.
* Reuse retains complete postings from the most direct enabled kernel on
  each layout. Its first call includes the build and admission cost.
  Inputs rejected by the chosen kernel still pay ordinary fallback costs.
  Reuse has no progressively filled targets in this experiment.

The cross panel applies main and all 23 candidate settings to six
queries. These cover dense, three-way, sparse, purely shared and mixed
intersections, plus explicit three-way output. The sensitivity panel
selects twelve settings for irregular gaps, a scattered input, eight
lists and selective output. The last panel has fewer controls and
cannot identify all interactions. In total the driver uses 768 fresh
workers, 6,144 measured requests and 292 additional diagnostic calls.
Each query is verified by enumeration of typed graph bindings and an
independent arithmetic expression. The three new cases use both fixed
leaf values, a local/donor conjunction, and an output every 60th ID.

## Measurement

Both local HTTP and embedded Rust ID calls use two mirrored passes.
Rotate the first arm by query and interface. Start each worker after
evicting only the disposable store files on Linux. `mincore` must
observe no resident file pages immediately before startup for the first
request to enter the cold bucket. Keep other first calls separate.
Startup can warm pages. Seven immediate repetitions in the same worker
form the warm bucket. A local development pilot with `--no-evict` labels
all first calls uncontrolled. It supplies no cold estimates.

Report nearest-rank p50, p95 and p99 over calls within a panel, mode,
phase and arm. Serial rates divide call count by summed measured
latency. HTTP wall latency includes draining the response. Embedded ID
latency ends at numeric result consumption. The secondary ID wall clock
includes transport and rendering. These are single-client rates.
Compare per-query medians across two turns only when both methods
have data from each turn in the same phase. Each ratio divides the
median of two arm medians by the analogous baseline statistic.
Above one means slower. Include the slowest losses alongside totals.
Within-process repeats and same-boot passes are dependent.

Two untimed embedded diagnostics per enabled cell exercise fresh and
retained state. Their work measurements cover successful folds.
Report delivered triples in logical bytes at 24 per triple, including
fully decoded donors, and delivered ID lanes at 8 bytes per ID. These
exclude transient register traffic, mixed-prefix speculative decoding
and repacking buffers. Count compressed payload bytes including donor
rereads separately from process reads. A posting's reported allocation
is its charged size. A repeated hit cost is a lookup of those existing
bytes. Candidate counts cover dispatched filters only. Report any
changes in logical demand before attributing time to a reader. The
checker rejects incomplete records, unexpected combinations of layout
and kernel, missing dispatch and incompatible answer digests. Failed
runs retain their output and lack a completion seal.

## Interactions fixed before measuring

For two binary changes with query medians T₀₀, T₁₀, T₀₁ and T₁₁,
compute (T₁₁ / T₁₀) / (T₀₁ / T₀₀). Below one means the joint time
is lower than the multiplicative prediction. Above one means the joint
time is higher. Either direction can occur even when the joint arm
loses to main. Compare absolute paired times alongside these ratios.

[The contrasts](../bench/vldb/packed_study/gap_effects.py) hold the
encoding or sharing choice fixed when comparing layout changes with a
switch from decoded to direct execution. Each layout uses its supported
direct reader, so this contrast measures layout-specific execution.
A second contrast fixes the V6 shared store and switches only local and
donor projection separately. The three-way ratio divides the sharing
and reader interaction under V6 by the same interaction under V5.
A common main denominator cancels. Require both passes and common
cache phase for each arm and main. Missing matches stay null. Report
the unweighted geometric mean only over paired queries and include
the matched denominator. No variance or independence assumption enters
these descriptive comparisons.

## Reproduction

Use the build commands in the [integrated comparison](packed-integrated.md)
in separate clean main and candidate checkouts. Select fresh disposable
paths for `WORK` and `OUTPUT`.

```sh
p=bench/vldb/packed_study
RAYON_NUM_THREADS=4 python3 -B "$p/gap_trial.py" \
  "$BASE/target/release" "$CANDIDATE/target/release" "$WORK" "$OUTPUT" \
  "$(git -C "$BASE" rev-parse HEAD)" "$(git -C "$CANDIDATE" rev-parse HEAD)"
python3 -B "$p/check_gap.py" "$OUTPUT"
python3 -B -m unittest discover -s "$p"
```
