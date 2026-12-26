# Embedded controls on eight RDF workloads

TripleLight V10 matched the strict reference on **40 of 40 Rust calls and 336 of 336 Python calls**. All five implementations and layouts together returned 752 strict answers, 32 different answers and four execution errors. Four warm slots were blocked after the first call failed. There were no recorded timeouts, memory-limit events, unsupported cases or missing references. All 792 assignments remain in the [receipt](receipt.json).

This measures a frozen opt-in build at `8e9283fdc2571c551fc48c4220d1bd93688b3203`. The [internal comparison](../value-ids-local-01/README.md) covers different binaries and arms and retains the BI11 Q4 failures there. This release adds no default change. It supports no overall speed ranking.

## Reproduce the arithmetic

Run in this directory with Python 3.12 or later. The external receipt digest commits to the schedule, physical artifacts, private audit and comparison outcomes. Use the published value even when testing modified files.

```sh
python3 -IB replay.py receipt.json \
  --sha256 82fed6feeaec82ea21c18409f5ac8c5d6ff2124158f0e7aa919b7ef283325914 \
  --check summary.json
python3 -IB -m unittest discover -s . -p test_replay.py
```

The checker rejects changes to the pinned receipt and regenerates [summary.json](summary.json) byte for byte. This is a complete, **negative** result. The audit and artifact checks pass, while `all_strict` is false. See the per-panel calls, paired strict p50/p95/p99, sums and build metrics in the summary.

## Who ran what

Generated BSBM, BI11, WatDiv and LUBM contribute 10 query labels. Four captured suites contribute another 74. Each arm has two trials with a process-first and warm call per label. The generated schedules rotate arm order by query and reverse it on the second trial. Their owned Rust exporter, Python iterator and SQL layouts do different work. The captured schedules compare Python bindings that materialize JSON. The HTTP track falls outside this release.

| Suite group | Arm | Assigned | Strict | Wrong | Error | Blocked |
|---|---|---:|---:|---:|---:|---:|
| Generated | TripleLight Rust | 40 | 40 | 0 | 0 | 0 |
| Generated | TripleLight Python | 40 | 40 | 0 | 0 | 0 |
| Generated | PyOxigraph | 40 | 24 | 16 | 0 | 0 |
| Generated | DuckDB triples | 40 | 24 | 8 | 4 | 4 |
| Generated | DuckDB wide | 40 | 32 | 8 | 0 | 0 |
| Captured | TripleLight Python JSON | 296 | 296 | 0 | 0 | 0 |
| Captured | PyOxigraph JSON | 296 | 296 | 0 | 0 | 0 |
| All | All | 792 | 752 | 32 | 4 | 4 |

The generated arms passed together on six of ten labels, yielding 24 common strict calls per arm. Pairwise comparisons can have different denominators. The captured arms passed together on all 74 labels.

## What differed

An offline check of the saved generated answers compared ordered bindings, keyed term values and multiplicity against the accepted controls. Strict grading retains term spelling, datatype and required ordering. The additional exact-numeric check recovered 20 of the 32 different answers. None was reclassified as strict or used to enlarge a timing cohort.

| Observation | Calls | Diagnostic |
|---|---:|---|
| PyOxigraph Q3 at both BI scales | 8 | Float spellings differed, including `2` versus `2.0`. |
| PyOxigraph LUBM department average | 4 | Decimal spellings differed, including `450` versus `450.0`. |
| Both DuckDB layouts on the same average | 8 | Values agreed numerically. DuckDB returned double where the reference expected decimal. |
| PyOxigraph and both DuckDB layouts on BI11 Q4 | 12 | All ten feature identities survived. Every keyed average differed and ranks 3 and 4 swapped. The differences survived conversion to binary32. |

The BI11 result concerns 120 keyed values. It cannot establish a unique accumulation order. The DuckDB triples Q3 workers exited on conversion of an empty string to a timestamp in both trials at both scales. The four corresponding warm calls never ran. Those attributions rely on the retained private bodies and stderr. The public receipt supports the counts and sensitivity flags.

## Conditions

The Mac host was an Apple M1 Max with 10 reported CPUs and 64 GiB RAM, running Darwin 27.0.0 arm64. The generated worker plans record one boot, Python 3.12.12, TripleLight 0.1.0, PyOxigraph 0.5.14 and DuckDB 1.5.3. They request four threads, a 4,096 MiB build budget, the source and stratified flags, 6,144 MiB for the Rust cache and the Python cache defaults. The configured timeouts are 600 s per worker and 3,600 s per batch. A configured budget does not establish a common memory ceiling. These settings do not attest actual thread counts. The host ran ordinary background services.

The two bindings in the captured schedules have separate build observations. The same staged release was requested. The public projection does not independently attest the captured workers' environments. A first call in a fresh process may use resident filesystem pages. Store bytes include the files reported by the build. Scratch sampling can miss peaks.


## Build and query observations

Each row uses the TripleLight arm that owns the build. The table gives logical bytes per distinct triple, millions of distinct triples per second of observed build wall time, process build RSS and sampled scratch in MiB. A dash marks missing sampling. Quantiles use strict calls, in milliseconds. The last column counts observations per phase. These are individual builds with small within-suite samples. The other arms and their failures remain in the linked summary.

| Suite | API | Triples | B/triple | M/s | RSS | Scratch | First p50 | Warm p50 | Warm p95 | Warm p99 | n |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| bsbm | Rust | 9,207,080 | 9.706 | 4.555 | 630.6 | 319.8 | 25.285 | 30.338 | 38.276 | 38.276 | 6 |
| bi11 | Rust | 101,277,080 | 10.799 | 3.081 | 888.4 | 6162.8 | 324.172 | 293.998 | 1608.617 | 1608.617 | 6 |
| lubm | Rust | 9,720,000 | 9.574 | 3.678 | 750.9 | 525.8 | 50.865 | 21.878 | 77.948 | 77.948 | 6 |
| watdiv | Rust | 4,291,667 | 9.937 | 3.951 | 380.3 | 206.6 | 42.362 | 17.378 | 18.458 | 18.458 | 2 |
| bsbm-pc28500 | Python | 10,102,032 | 35.398 | 2.115 | 940.8 | – | 5.645 | 0.180 | 1.659 | 2.253 | 40 |
| bsbm100m | Python | 100,000,748 | 36.220 | 1.707 | 1152.4 | – | 11.035 | 0.231 | 5.159 | 7.852 | 40 |
| lubm100 | Python | 13,409,395 | 14.512 | 3.909 | 809.1 | – | 2.576 | 0.099 | 25.056 | 31.348 | 28 |
| watdiv-sf100 | Python | 10,914,314 | 19.241 | 3.000 | 1133.8 | – | 3.572 | 0.150 | 1.394 | 9.654 | 40 |

## Reading the evidence

* Each panel corresponds to one track, suite and peer roster. Generated embedded panels cover owned Rust rows, Python iteration, PyOxigraph and the two query-specific DuckDB SQL layouts. Captured embedded suites use two Python bindings with fully materialized JSON. Native HTTP tests each peer separately. Guest HTTP uses six arms including separate QLever cache-clear and replay cases. Do not combine their clocks.
* Full registration contains 84 labels and 40 panels. It assigns 792 embedded, 6,048 guest and 6,048 native requests. The chosen scope can be smaller. The out_of_scope list identifies exclusions. Within scope, assigned equals audited plus invalid, unissued and missing. Audited includes failures and blocked calls. One smoke pass has 12 unscored calls. Pooled and per-suite counters count each scheduled call once, including each separate native baseline. They do not sum pair denominators. No workload speed or throughput ratio is reported.
* Each arm has arrays per phase. In each array, positions advance by trial 0 then 1, sorted label index, then ordinal. Embedded has one first and one warm result per label and trial. HTTP has first, second and four warm ordinals. The four fields are outcome, answer duration in ns if available, optional sensitivity verdict, and failed HTTP elapsed ns when present. A duration alone does not imply a correct completion. Labels that repeat a query remain distinct. The label commitment covers sorted label and query-hash pairs.
* Strict completed observations supply nearest-rank p50, p95 and p99 and integer sums. A paired row joins the same trial, label, phase and ordinal. Requested equals common plus TL-only plus peer-only plus neither. Only strict common slots enter paired timing. Two starts and repeated calls sharing cache state support descriptive summaries only.
* Strict outcomes remain unchanged when a diagnostic rule succeeds. Exact numeric comparison applies to generated BSBM and LUBM. Ignoring order applies to captured BSBM and still checks bag equality. Each rule has its own coverage in the applicable embedded panels and the pooled sensitivity counters. Diagnostic completions count strict completions plus recovered wrong answers. No relaxed-rule time or ratio is reported.
* Build metrics belong to individual builds. Embedded generated Rust and Python share one store, recorded with Rust. Captured Python has separate builds and exposes a build frame within the supervised wall interval. Generated wall time measures the child process. Native HTTP builds expose producer-specific clocks, including summed sequential Oxigraph steps. Guest phases measure worker wall time to work completion when available. Server and client intervals overlap. Do not sum them. Resource summaries give count, minimum and maximum when observed, with individual values in the receipt. Failed stages remain represented.
* Logical store bytes, allocated bytes, sampled directory and scratch peaks, process RSS, sampled server RSS and cgroup memory peaks have distinct meanings. Directory visibility and dot-prefixed scratch samples are lower bounds. Missing metrics stay absent. A zero sample counter cannot establish zero consumption. Guest memory can include page cache. First observation does not establish file-cold storage. No lifecycle here measures WAL or compaction tails.

## Provenance boundary

The public data bind the upstream audit, checker, producer inventory, software artifacts, fixture and packet digests. They omit raw bodies, query text, private paths, logs, boot identities and timestamps. This replay does not authenticate capture, reconstruct original answers, independently check the machine, prove that executable bytes came from a given source tree, or determine whether clocks were isolated. The private producer checks are required for those claims they support. HTTP success bodies survive as digests in the original collection and cannot be independently reparsed. Native HTTP has no positive server-exit proof. Captured Python defaults do not establish the Rust store policy. A clean summary records strict calls and recorded stages within its scope only. Inspect audit_valid, artifacts_pinned, all_strict and out_of_scope separately.
