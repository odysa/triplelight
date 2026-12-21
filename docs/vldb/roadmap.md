# Research roadmap and experiment registration

The paper asks whether a shared physical representation can reduce total
storage, construction and query work at the same time. Measurements
of each mechanism and its regressions must precede any default change.

## Three claims to test

1. Shared and adaptive storage can remove redundant permutations while
   preserving ordered scans and seeks. Test the amount actually saved
   after dictionary, directories, reference descriptors and metadata.
2. Compressed execution and weighted factors can reduce decoding and
   intermediate rows. Test the cost of deciding eligibility, building
   masks, fetching donor blocks, preserving multiplicities and writing
   complete results.
3. CRJ can reuse search across implicit endpoint demands. Measure event
   work against the matching oracle, alongside physical accesses,
   certificate maintenance and replay. The [static guarantee](../crj-theory.md)
   relies on retained deterministic progress. A hard cap on live events
   uses [a different comparator](../crj-eviction.md).

## Open work and ownership

| Workstream | Deliverable and next independent check |
|---|---|
| Shared permutations | PSO and POS access through ordered shared OSP frames. Check all boundary descriptors and a full-miss traffic model. |
| Compression and ingestion | Adaptive frames, remapped source codes and external runs. Separate format changes from byte-compatible speedups. |
| Compressed execution | Intersections with count and ordered emission. Measure decoded, direct, cached and mixed-format paths. |
| Factorized execution | Weighted star and tree factors. Test private witnesses, empty groups, optional rows and overflow. |
| Physical optimization | Explainable representation stats and choice. Compare with best forced strategy, counting mispredictions and fallback. |
| CRJ execution | Resumable forward and reverse roles, explicit and implicit demand, meeting groups and memory controls. |
| Verification | Compare exhaustive prefix vectors, cuts, live certificates and dynamic eviction oracles. Pin counterexamples. |
| Runtime | Instrument operator reservations, process memory, shared-cache exposure, cancellation and spill. |
| Experiments | Frozen controls, same-boot mirrored trials, full workload, separate concurrency and comparator runs. |
| Synthesis | One manuscript, claim-specific prior art, limitations and independent replay links. |

## Registration for the integrated comparison

Use the [running example](architecture.md), its unweighted reduction,
fixed-object intersection, independent star count and explicit SELECT.
Keep ordinary shortcuts enabled on the control. Record actual plans.
A missing dispatch, a declined optimization and a completed optimized
attempt are three different outcomes. Never assign a causal speedup to
a mechanism that did not run.

| Arm | Change from the reference system | Purpose |
|---|---|---|
| A0 | Latest upstream main pinned before compilation | External baseline for this wave |
| A1 | Same candidate binary as treatment, optional switches off | Framework cost |
| A2 | Candidate storage, kernels and factors with CRJ off | Cost of the regular path evaluator and active non-path shortcuts |
| A3 | Integrated candidate with CRJ and frozen selector | End-to-end result |
| A4 | A3 with independent permutations | Shared representation effect |
| A5 | A3 with ordinary decoding | Direct kernel effect |
| A6 | A3 with explicit demands and unchanged search when eligible | Factorization effect |
| A7 | A3 with each applicable plan forced | Regret and operator interactions |

If A2 or A6 cannot consume a factor, report the changed producer, compare
the corresponding explicit path and record a separate non-path control.
Cross independent and shared layouts with decoded and direct kernels at
each encoding. For ingestion include independent sort, transpose only,
transpose with references, adaptive without references and combined.
A four-order store is compared with another four-order store. The
cost of auxiliary files belongs to its owner.

CRJ controls cover one-direction sharing, direction heuristics,
independent bidirectional search, minimum-cardinality root cover,
paired search, shared meeting, label retirement, matching-first,
bounded cursors and replay. Record native execution separately from
simulation. A minimum-cardinality root cover is distinct from the
minimum-cost prefix allocation. State the comparison family and cap
for each ratio. Unknown optima remain unknown.

## Execution contract

* Freeze compiler, revisions, binaries, dataset, workload order,
  per-worker limits and selector coefficients before the held split.
  Never fit on a previously inspected benchmark and label it unseen.
  Historical WDBench results make that corpus an external validation
  and regression workload. Reserve new generated families and seeds
  for a separate held-out experiment.
* Use one active timed job or build per n2-highmem-4 VM, preserving the
  boot within an A/B comparison. Repeat mirrored orders with independent
  starts. Treat an ordered full sweep as coverage. Use fresh process
  blocks for timing and treat starts as the independent replication
  units for uncertainty, showing raw blocks when replication is low.
* Verify cold residency after eviction, retain mixed starts separately
  and record the immediate repeat. A new process does not prove a cold
  page cache. Separate client-concurrent throughput from serial latency
  and include all failed client requests.
* Preserve all 2,658 WDBench IDs on the 1,253,567,798-triple
  `derived-55-v1` store. Report the full denominator and active,
  fallback and verified subsets. Stratify official LUBM, WatDiv,
  BSBM workloads separately from derivatives and synthetic tests.
  Include source mapping, distribution and skew.
* Use separate clocks for embedded IDs, embedded owned terms and
  complete HTTP bodies. Track CPU, I/O, temporary allocated bytes,
  p50, p95, p99, completions, restarts, throughput, memory, caps,
  errors, timeouts, unsupported results and OOMs. Record unfinished
  attempts even if a replacement later succeeds.
* Compare only shared verified completions under identical limits.
  Check full typed solution bags, including multiplicity and missing
  bindings, against a separate evaluator where available. With ordered
  results respect ties. Preserve unsupported blank-node cases separately.
  A count-only match is insufficient to validate a SELECT bag.
* Refresh QLever, Oxigraph, Virtuoso and Jena/Fuseki comparisons where
  feasible, with any specialized index measured at its actual API
  boundary. A kernel-only result cannot substitute for system latency.

## Aspirations and decision rule

The joint research targets are at most 12 B/triple, at least 40% smaller
storage at equivalent functionality, at least one million triples/s,
at most 8 GiB peak ingestion RSS and temporary allocation at most the
final store size. On eligible and full-workload intersections, report
geometric mean ratios relative to the pinned control alongside goals
of 2× embedded, 1.5× HTTP and a 40% p99 reduction. Keep both embedded
interfaces separate. No verified correctness regressions are acceptable.

Publish an evidence table with denominators, a Pareto analysis and
a regression breakdown. A favorable subset or an isolated microbenchmark
does not justify changing a default. Retain all negative evidence and
retest a redesigned policy on independent data.
