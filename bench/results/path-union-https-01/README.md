# Positive-return searches with strict HTTPS identifiers

These three fresh synthetic crossovers test how a path search can skip successors that cannot change whether a vertex returns to itself. The largest gains occurred on dense graphs with many redundant edges. On the ordinary panel, every candidate lost **at least half** its query, interface and pass comparisons. The experimental selector remains **off by default**.

HTTPS identifies RDF terms. The server measurements use loopback HTTP. The earlier [K/G](../path-union-gabow-01/README.md) and [G/H and G/E](../path-union-age-01/README.md) sessions used short URNs in the fan and nested graphs. [Strict Jena rejected those graphs](../path-union-strict-01/README.md). The [revised registrations](../path-union-https-trial-01/README.md) preserve graph structure while changing graph, query and result bytes. All profiles ran afresh. No earlier timing contributes to these estimates.

![Time ratios for targeted graphs beside ordinary latency changes](overview.svg)

| Pair | Registered change | Targeted losses | Ordinary losses | Evidence |
|---|---|---:|---:|---|
| K/G | Lowlink stack to paged Gabow search | 0/32 fan | 25/44 | [Cases](KG/cases.tsv), [strata](KG/strata.tsv), [failures](KG/failures.tsv) |
| G/H | Check older slots for root slots up to eight | 9/72 nested | 25/44 | [Cases](GH/cases.tsv), [strata](GH/strata.tsv), [failures](GH/failures.tsv) |
| G/E | Check active ages at every root slot | 0/72 nested | 22/44 | [Cases](GE/cases.tsv), [strata](GE/strata.tsv), [failures](GE/failures.tsv) |

The [full results](RESULTS.md) keep the three sessions separate. Each ratio divides reference time by candidate time. G/H and G/E used different runs of G and cannot establish a head-to-head ranking of H and E.

## Where the gains came from

* With 1,024 fan vertices and p first, [K/G](KG/probes.tsv) reduced successor seeks from 1,048,578 to 5,114. All 32 fan diagnoses matched the physical work and traversal-shape predictions.
* With nine ancestors, 256 children and p first, [G/H](GH/diagnostics.tsv) reduced seeks from 66,085 to 66,069. H lost all four aggregate comparisons on that stratum. In its own [G/E session](GE/diagnostics.tsv), E reduced 66,085 seeks to 1,297. The cutoff concerns the active root slot.
* Both [G/H](GH/forecasts.tsv) and [G/E](GE/forecasts.tsv) preserve eight original prediction misses out of 168 nested diagnoses. The model undercounted one endpoint check per shortcut case. A [separate calculation](../path-union-age-trial-01/endpoint/README.md) explains all eight in each session. The registered scores stay unchanged.

## Answer evidence

Of **8,176** native assignments, **8,126** returned verified answers. The [K/G](KG/references.tsv), [G/H](GH/references.tsv) and [G/E](GE/references.tsv) ledgers link native body hashes, call counts and exact Jena body hashes. Both interfaces use the same pinned queries. Repeated calls share their external reference.

* **8,092** successes have direct strict Jena evidence. These include **48** slices with another legal bag. LIMIT 2 OFFSET 1 without ORDER BY allows any two distinct elements of the five-element domain here. The other 3,888 sequence differences preserved unordered bags. Blank-node incidence counts and named term multiplicities must match. An explicit ORDER BY requires the exact sequence.
* **34** successes rely on the independent graph model. Jena cancelled `cap65535`, `cap65536` and `wide40960` at the 60-second limit. Their recorded hashes identify partial bytes. The checker gives them no Jena answer credit.
* **50** native requests hit the 1 MiB pressure limit. Disabled controls account for 48. K hit the slot ceiling on `cap65536` and its fallback reached the memory limit on both interfaces. All pressure requests were diagnostic only.

## Measurement limits

The three sessions each ran 116 serial workers on a local macOS machine. U and W leave the selector unset in the left and right binaries respectively. Enabled arms set `TL_PATH_UNION=sparse`. Every block, interface and arm gets a fresh process. First and repeat mean two passes through the same order in that process. Setup verifies each shared snapshot. There was no OS cache flush. Background CPU readings in [the results](RESULTS.md) include roughly one core for `fseventsd`. Disabled build ratios reached 1.083× in G/E. Treat small differences as exploratory.

Embedded Rust measures execution through consumption of IDs before typed export. HTTP includes connection and body receipt. Native estimates sum request nanoseconds within each of eight paired blocks, then take the geometric mean of block ratios. Time change is 100 × (1 / ratio − 1) percent. Case losses use exact products before rounding. The benchmark records worker peak RSS, nearest-rank latencies and serial rates per summed service second. Query memory is 64 MiB outside pressure, with 32 MiB cache and one Rayon worker.

## Offline replay

Keep this folder beside the [HTTPS driver](../path-union-https-trial-01/README.md), earlier measurement packets, [age trial](../path-union-age-trial-01/README.md), [strict references](../path-union-strict-01/README.md) and both [Gabow](../path-union-gabow-source-01/README.md) and [age](../path-union-age-source-01/README.md) source packets. From here run the following with standard-library CPython 3.12 or 3.14.

```sh
PYTHON=python3.12 bash verify.sh
```

Use `--results DIR` for a different sibling root, `--kits DIR` for restored drivers or `--emit NEW` to expand readings, exact reports and tables under KG, GH and GE. Replay authenticates the drivers and source bindings, regenerates all plans, rechecks answers and traces, recomputes the reports and runs mutation tests. Exact report digests stay fixed. Recomputed geometric means allow relative tolerance 4 × 10⁻¹⁵ for differences between math libraries.

Each subdirectory holds a portable record and compressed readings with response bytes and relative clocks. The verifier reuses [pinned](pins.json) checks and arithmetic from the earlier studies. Source identity alone cannot attest the host or compiler execution. A custodian with the sealed inputs can repeat extraction using `python3.12 -IBS -Werror redact.py KG --work "$WORK" --before "$BEFORE" --after "$AFTER"` with that session’s operator samples. Substitute GH or GE and its own inputs for the other sessions.
