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

### Evidence available on 21 December 2026

The following are development results. They narrow the questions in
the registration below without changing its comparators or promoting
an inspected fixture to a held-out test.

| Completed check | Remaining test |
|---|---|
| [Five POS choices](attribution.md) hold the other three indexes and dictionary fixed. On BSBM-like, filtering saves space and raises first HTTP time in both mirrored passes. | Capture dispatched references and byte ranges on the same requests. A [separate trace](https://github.com/odysa/triplelight/blob/151475bde5b78cebd4bbd275b4a405e680f42c8c/docs/packed-gap-results.md) found a cold regression even with zero donor reads. Include the count and physical separation of local frames. |
| [Native readers](https://github.com/odysa/triplelight/blob/a3a0aa9308cd59fe0849cca5f1d2e7b24c0f3ce7/bench/vldb/unified/production/README.md) expose actual four-order, six-order and shared controls. [Adaptive strips](https://github.com/odysa/triplelight/blob/36c5312c6440bf9d7d14c88726c1491b5e4d47bb/docs/unified-adaptive.md) lower two-key traffic and raise exact-hit traffic on the skew fixture. | Use common input streams, measure seeks at each prefix length, record the actual reference count and charge for synthesized orders. |
| [Class grouping](role-components.md) and term packing pass the twelve-byte target on expanded YAGO and miss it on compact. Forty sorted-input builds reproduce their expected images. | Include parsing, dictionary construction, spills, reopen, resident state and peak scratch. Keep the native dictionary control when attributing savings to class grouping. |
| [Weighted products](role-refinement.md) have independently checked positive distances and exact prefix prices. [Retirement](role-retirement.md) admits twelve previously refused reverse configurations. | Form the actual weights from the registered query and record operator selection. Vary alias locality and degree independently. Compare with a row-producing plan and charge the entire response. |
| [Embedded native snapshots](https://github.com/odysa/triplelight/blob/71e1a41d1e7567f2569d7a20c9f98ba5ddb75388/bench/results/system-yago-v7/README.md) give opposite time ratios for IDs and owned terms on expanded YAGO. No packed intersection was logged on that graph. | Repeat with single changes, matched clocks and actual dispatch. Count a rejected plan as a separate outcome and price planning before fallback. |
| [OPTIONAL mass](https://github.com/odysa/triplelight/blob/478c4ab91697eb95afcd7853bd8549a4c2b663b1/bench/vldb/wdbench/optional_mass.md) covers a restricted family of COUNT rewrites. [Wide path replay](https://github.com/odysa/triplelight/blob/6178647dce6993ab8e6a47678ee02f2952796d75/bench/vldb/crj/bounded_replay.md) restores duplicate rows in `c2rpqs/526`. | Validate typed SELECT bags and COUNT mirrors independently, preserving the original full-sweep outcomes and caps. Keep blank-node scope explicit. |

## Registration for the integrated comparison

The [native count trials](example/README.md) have now measured
the exact weighted fixture and its reductions from SPARQL text
to a verified scalar. The [mirrored campaigns](attribution.md#the-integrated-held-out-comparison)
also cross layout, access and traversal on eleven generated
inputs. Within the candidate release the primary weighted count
responds most strongly to cell versus product execution on
both held-out graphs. The direct packed contrast changes sign.
The [class controls](role-worker.md) and [forecast](role-vector.md)
test search state with weights supplied. Joining the same SPARQL
producer to that reader still needs fresh evidence.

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

## Level 4 registration for bidirectional storage

The storage experiment changes the physical relation itself.
The question is whether one edge payload can support six useful
orders and both traversal directions while lowering the cost of
building and querying the store. Keep the existing layout, factor,
kernel, runtime and CRJ studies active. The first three candidate
designs were developed independently.
Preserve their initial specifications and separate results when
testing a combination on a fresh split.

### Comparators

These letters name physical stores. A0–A7 above name plan controls
and can be crossed with a store where execution adapters exist.

| Store | Hypothesis or reference | Critical test |
|---|---|---|
| A | Current production TripleLight pinned at build time | Observe native orders, existing shortcuts and any synthesized access |
| B | Independent compressed permutations | Record four physical orders for parity with current storage and price six separately where implemented |
| C | Current shared permutations | Same requested orders, with every donor and descriptor charged |
| D | [Weighted transposition](../unified-succinct.md) | Does access to one object stream compensate for rank, select and group boundaries? |
| E | [Local edge ownership](../unified-adaptive.md) | Does selective replication pay for itself on both high and low degree lists? |
| F | [Shared stars](../unified-radical.md) | Does neighborhood reuse survive a private predicate per subject and nearly random edges? |
| G | [Endpoint classes](role-classes.md) | Can class operations pay for the ID maps, cross-role overlaps and ordered expansion? |

Track exact, synthesized, declined, unsupported, wrong and
resource-limited operations separately. Charge synthesis. A native
four-order footprint cannot serve as the measured cost of six
materialized orders. Compare end-to-end results at equivalent
capabilities.

For G, compare no merging, either axis alone, a joint partition
and both role maps separately. Cross grouped and interleaved IDs
with identical class sizes. Include the six-ID example with fixed
minima, 18 versus 36 reachable pairs and six versus four loops.
Check independent witnesses and ordered output under unequal
weights. Compare the same underlying navigation with and without
the maps to isolate any gain from sharing.

### Interpreting partial deployment

For each graph and query population, count syntactically eligible
texts, plans entering the dispatch hook, accepted operators and
completed verified answers separately. Keep the denominator fixed
when a producer runs out of memory before the hook. Record the
coverage of timed and diagnostic passes independently. A call count
can exceed a query count, and a first-pass decision may change on
repeat. Do not infer activation from a change in latency.

For a fixed job, report the elapsed fraction spent on the relevant
requests, with and without unsuccessful attempts. The [existing
WDBench comparison](attribution.md) illustrates the limit of reducing
only those intervals while keeping every other clock fixed.
Changing the producer or freeing a worker earlier can alter
reachability of the hook and cache history. Such a change requires
a fresh end-to-end trial.

### Sequence of experiments

1. **Specification and correctness.** State the representation
   invariant and a reconstruction algorithm. Give space in bits,
   asymptotic operation costs and a construction model including
   simultaneous scratch and resident data. Use an independent sorted
   set to compare every logical order, prefix, lower bound, range,
   stop position, neighbor list, intersection and count on tiny
   graphs. Include empty, singleton, dense, diagonal, repeated and
   missing keys, opaque IDs at both limits, duplicates and reopen.
   Validate one decoded graph hash in canonical order and each
   ordered answer stream. Compare counted results with full output.
2. **Scale and adversaries.** Advance through 1M, 10M and 100M triples
   and the 1,253,567,798-triple WDBench graph. Use larger inputs only
   within available resources and budget. Cross skewed predicates,
   hubs, few predicates, low and high density, random relations and
   repeated neighborhoods with independent ID orders. Preserve the
   same graph, dictionary where applicable, machine and limits.
   Account for all remapping and permutations of IDs. Include full
   public generators and real graphs. The [SP²Bench panel](https://github.com/odysa/triplelight/blob/e0e2d4098b5511db57ba9f94057676599452c35b/bench/results/system-sp2-v1/README.md)
   measures the existing four-order stores at three scales. Its queries
   lack variable-length paths. Treat these observations as training.
   Retain the inequality and malformed-literal controls from the
   corrective study when comparing new engines. The
   [projection protocol](https://github.com/odysa/triplelight/blob/5a11acbd898072132d5ee0f8239a651b5ff9ea0f/docs/vldb/unified.md#additional-graph-workloads)
   fixes Gene Ontology terms and relations, SNAP high-energy citations
   and a separate Stanford web graph for tests after policy selection.
   Preserve the Stanford split until the choice is frozen.
   Distinguish native RDF
   from a graph mapped into a single relation and record its mapping.
3. **Construction and access.** Measure sorted-ID construction,
   complete ingestion, reopen and first use separately. Include
   resident rebuilds, dictionary, navigation and redundant data.
   Evaluate random successful and absent lookups, prefix lengths,
   scan rates, stop after one, seek, forward and reverse throughput
   by degree, wildcard predicates, both output modes for intersections
   and multiway joins. Report read amplification alongside page
   residency, I/O and CPU. Repeat each access mix after eviction and
   on warm pages. Use equal cache allowances, label mixed starts and
   rotate order. Check the [accounting contract](architecture.md).
4. **Plan interactions.** For each working adapter, cross decoded
   versus direct kernels, materialized versus weighted producers and
   ordinary paths versus retained and bounded CRJ. Replay identical
   demands and traversal order where possible. Report event purchases,
   deliveries, decoded bytes, peak state and all output work. Separate
   static and dynamic oracles and reprice changed orders. Estimate an
   interaction on shared verified queries via the ratio of the direct
   kernel speedup on a candidate to the same speedup on B. A ratio
   below one means weaker relative benefit there. Apply the same
   paired comparison to factors and path execution. Show absolute
   latencies and lost coverage beside these ratios. The
   [registered runner](https://github.com/odysa/triplelight/blob/8471646f502a2a25e7f1ed7c4736acff13c027a1/bench/vldb/system/experiment.md#registration)
   includes nine SELECT shapes. On four count shapes it crosses
   control and compact storage, cursor and packed intersection,
   and weighted cells and product certificates. Registration gives
   no measured effect.
5. **System evaluation.** A mature reader needs the complete 2,658-ID
   WDBench sweep at the same resource limits and separate embedded
   Rust and HTTP timings. Apply the execution contract above. Check
   RDF terms, distinctness, bag multiplicity, optional misses, cycles
   and aggregate behavior wherever supported. A typed evaluator and
   the ID-only prototype have different correctness domains.
6. **Review and iteration.** Preserve the first failing input,
   negative comparisons, failed builds, rejected layouts and any
   regression after a change. Before revising a design identify its
   largest charge and an expected falsifiable effect. Review omitted
   fees, overfitting, cache state and differences in work. Compare all
   complete variants on total and index-only bytes, construction time,
   peak memory, temporary disk, throughput, successful p50/p95/p99,
   completion and answer equivalence. Publish the multidimensional
   Pareto frontier and uncertainty per dataset, with incomplete arms
   in a separate table. Use held-out seeds or graphs for redesigns.

### Targets and rejection evidence

For suitable billion-triple inputs also explore 8–12 total B/triple,
40–60% smaller total stores, at least twice the ingestion rate with
matched inputs, fewer external sorts, lower peak construction memory
and temporary disk, near-native forward and reverse access, and
faster compressed joins. Report both directions as ratios to the
matched independent orders, with no invented cutoff for near-native.
No correctness regression is acceptable. The [historical budgets](experiments.md)
are conditional arithmetic. A fresh comparison needs a measured
current control. The [directory bounds](navigation.md) give cases
where vanishing metadata cannot coexist with a given access guarantee.
They allow a negative result without mistaking an implementation
bottleneck for a universal storage limit.

### What would change the storage decision?

The upper bound in the [directory study](directory-joint.md) assumes
an input of ranked columns. Its decoder may scan many tags on a miss.
To use such a decoder in the general study, charge its rank conversion,
all tables, the directory actually read, sequential throughput and
sorting or replication for every missing order. Compare it on both
uniform and skewed data against the [stronger packed controls](directory-shifts.md).
A directory-rate improvement alone does not establish an end-to-end gain.

The [SP²Bench attribution](https://github.com/odysa/triplelight/blob/e0e2d4098b5511db57ba9f94057676599452c35b/bench/results/system-sp2-v1/README.md#exact-storage-interactions)
suggests a separate intervention on the current format. Compare a
shared reference against the cheapest admitted **local** encoding,
including the adaptive alternatives. Keep candidates, physical block
order and call prices fixed. Repeat on another graph and report lost
coverage, donor requests, all six file sizes and first and repeated
latency on the same requests. A result on that experiment would test
the writer's cost model independently of a new relation layout.

## Bounded discovery in the relation worker

The [four archived discovery studies](role-worker.md#sealed-worker-panels)
separate pending endpoint hits, first returns to a seed and the cost
of packing witnesses. A smaller steady table can have a larger
replacement peak or much higher insertion work. Retain cap refusals,
direct probes and shifted words when comparing candidate policies.
The next experiment must exercise distinct terms that share a role
including the zero-length identity case. Verify the ordered arrival
of demand within each source and target class before inferring any
new bound on certificate reuse.
