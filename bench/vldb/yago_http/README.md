# Positive YAGO operations over SPARQL HTTP

This is a local, single-client diagnostic on a shared host. The graph,
ID operation, RDF answer and HTTP response are checked at different layers.

```mermaid
flowchart LR
  subgraph Before
    C[Native coded rows] --> I[Unified ID packet and folded answer]
    G[YAGO graph] --> P[Path and language suite]
  end
  subgraph After
    N[Canonical YAGO triples] --> R[Reconstruct every sorted u64 row]
    I --> R
    R --> F[Project all slots to typed SELECT or COUNT]
    P --> F
    F --> A[Separate ARQ and Oxigraph reference runs]
    F --> S[One frozen HTTP schedule]
    S --> T[One store at a time and fresh server per arm]
    T --> B[Bounded client and complete bodies]
    B --> V[Two independent canonicalizers]
    A --> L[Outcome ledger]
    V --> L
  end
```

## Registration

Use the [two pinned YAGO 4.5.0.2 subsets](../yago/README.md) from the YAGO
team at Télécom Paris. These projections share a biased prefix, typed
values, language tags and taxonomy. Both the source and the adapted
YAGO data in this packet are under [CC BY-SA 3.0](https://creativecommons.org/licenses/by-sa/3.0/).
Please cite [Suchanek et al., SIGIR 2024](https://doi.org/10.1145/3626772.3657876).
The original source and complete RDF graphs stay outside the checkout.

[The translator](positive_packets.py) reconstructs the numerical input
of the frozen positive suite at `eb1ddff2ed296c3f36eed0e2a2fcb300b2926926`.
For these exact canonical files only, sort all distinct serialized terms
together in byte order. Use a zero-based ordinal and tag the high nibble
1 for an IRI or 3 for a literal. Sort the triples and feed their little-endian
u64 serialization into SHA-256. Require both original row-file hashes.
The projection fails closed on a different assignment.

Answer intersections by sets of posting tails. Evaluate the proper-witness
join by range lookups in the sorted relation. Require the exact row count,
ordered digest, fold, and scalar of every one of the 106 original slots on
each graph. Turn each pair into full enumeration and COUNT(*) with no
DISTINCT. Keep both variables in a triangle even when two witnesses
share the same endpoint. Compare HTTP rows as unordered RDF bags.

Append the 74 published compact [v2](../../results/system-yago-v2/)
and [v3](../../results/system-yago-v3/) probes and 12 fixed
[v1 controls](../../results/system-yago-v1/) per graph including
predicate counts, duplicate and cyclic witnesses, labels and literals.
Assign every query separately to Jena ARQ 5.4.0 and PyOxigraph 0.5.13
for independent reference checks under the [existing protocol](../yago/yago_reference.py).
Require agreement between the direct answer and at least one reference.
Keep both original journals, including all failures.

## Local experiment contract

* Build each subject once per graph. Reverse subject and candidate-arm
  order for expanded. Run one server at a time. Use fresh connections
  for every request, with no `Connection` directive or retry. Require
  explicit Content-Length or valid chunking and a complete JSON body.
  The deliberate [transport check](../../results/system-yago-v5/framing/)
  retains an earlier Fuseki framing failure on a synthetic 40-row graph.
* Time one `id-000` on the new process, then check default-graph cardinality
  and run the entire suite forwards once. Time three further passes
  in reverse, forward and reverse order. The first request measures
  process opening effects after server startup. Prior file reads and
  builds can warm the operating system. The first pass can warm shared
  lists within that pass. There is no page-cache eviction and no claim
  of a device-cold run. QLever clears and checks its result cache
  outside each service timer, including the first request.
* The clock covers loopback form POST through the final body byte. The
  transport deadline is 30 s with a 32 MiB bound. The engine deadline
  is set to 8 s. A client deadline or cache reset failure blocks
  further requests to that process. Log all assigned slots, including
  blocked work, failed launches and answer errors. Confirm strict typed
  answers including duplicates, lexical spellings and language tags.
  Report `xsd:int` with an equal nonnegative COUNT as a representation
  mismatch. Never include it as a strict success.
* One worker is requested where possible. Native TripleLight uses
  `6970eab1` with default build and query settings. The integrated
  `b936ea84` uses [compact storage and three query policies](policy.json)
  from `7767067d`. Each reads that store with no builder switches.
  The external sort budget is 256 MiB. The per-server cache and per-query
  budget are each 128 MiB, with startup statistics disabled.
  Fuseki uses a sequential TDB2 loader, statistics, one advertised JVM
  processor and a 1,536 MiB heap. QLever is a local ARM64 container with
  one CPU, a 1,536 MiB cgroup limit and 512 MB engine setting.
  These are different memory controls. Thread counts, container overhead
  and host contention prevent a hardware-normalized ranking.
* Time fresh builds and the separate statistics step. Measure physical
  store allocations and logical lengths, including sparse files. Sample
  total workspace and dedicated temporary allocations every 50 ms.
  Count each regular inode once per snapshot. Include index growth in
  the total workspace high-water mark. Short peaks, unlinked files and
  container-internal scratch can be missed. Use `wait4` peak RSS per
  native process, and cgroup peak including cache for QLever. The Docker
  client RSS is separate. Admit a build only above the 15 GiB reserve
  plus 1.5 GiB. Stop on observed free space below reserve plus 512 MiB.
  Sampling cannot bound unrelated host activity.
* For warm estimates, require an exact first pass and three exact
  subsequent responses per label. Require the store's graph count and
  predicate histogram by numeric value as guards. Report their strict
  representation status separately. Use a median of three per label,
  matched per-query ratios and their geometric mean on each common set.
  Show gains and losses for every paired cohort and report excluded
  observations. Report nearest-rank service quantiles and sequential
  service QPS over exact eligible requests. No independent-trial
  uncertainty or concurrency claims follow from this schedule.
