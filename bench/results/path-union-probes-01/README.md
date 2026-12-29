# Does skipping path probes pay off?

On the nested graph, **J** reduced native time by **8.45–12.70%** across the four registered Rust and HTTP comparisons. Every paired block improved in those four comparisons. **M3** cut edge seeks by **27.2%** in the nested diagnostics. Its repeated HTTP pass took **5.57% longer** on the timed subset. These two independent synthetic experiments each compared one candidate with E on a single macOS host. Neither candidate was enabled by default. The studies cannot rank J against M3 or measure the combination.

![Native time changes and losses](overview.svg)

The [full tables](RESULTS.md) show control drift and which cases most affected time. Losses below count slower case × interface × pass comparisons.

| Study | Change from E | Nested losses | Ordinary losses | Evidence |
|---|---|---:|---:|---|
| E/J | Skip directory entries while the active prefix satisfies `rank[i] = tree_root + i` | 16/72 | 16/44 | [Cases](EJ/cases.tsv), [strata](EJ/strata.tsv), [markers](EJ/probes.tsv) |
| E/M3 | Remember which predicate alternatives actually ran out of edges for this subject | 34/72 | 19/44 | [Cases](EM/cases.tsv), [strata](EM/strata.tsv), [markers](EM/probes.tsv) |

## What changed in the search?

Both experiments start from E's exact active-age check for nonempty return paths. The [trial packet](../path-union-probes-trial-01/README.md) identifies the measured M3 build as `M` in files. U and W have the selector unset in the E and candidate builds respectively. Enabled arms set `TL_PATH_UNION=sparse`.

* J's maximum bucket comparisons fell on all 42 nested queries per interface, reaching zero on 36. The four permuted cases remained at 63 and the two slot traps at 3. All recorded seek totals stayed equal. A peak gives no cumulative count of comparisons. The [J diagnostics](EJ/diagnostics.tsv) matched 168 numeric forecasts and 20 stress admission checks. No numeric forecast was registered for ordinary queries or stress.
* M3 preserves finite losing successors across child returns. It reduced diagnostic edge seeks from 37,095 to 26,995 per interface on nested queries. The joined chain `cap65536` stayed at 196,608 seeks for both arms. Among the 424 [M3 diagnostics](EM/diagnostics.tsv), 264 numeric forecasts, 144 absent markers and 16 predicted refusals matched. The last two classes give no direct evidence of a mask saving work. These fixtures fit the eight-arm and 24-bit slot limits. The wider fallback remains untested here.
* The paired gate checked matching verdicts, marker presence, admission, counters and memory charges, allowing only a reduction in J's bucket peak or M3's edge seeks. These observations cannot identify individual seeks. Both forecast sets incorporated the [endpoint correction](../path-union-age-trial-01/endpoint/) before acquisition. The previous study retains its original misses.

## Coverage in each experiment

All **2,984** requests ran exactly once across 116 workers, including **424 diagnostics** and **2,560 timed calls**. Both reports record 2,968 verified successes, 16 memory failures, zero unverified answers and zero native timeouts.

* **2,956** successes per study have direct strict Jena 5.4.0 evidence. This includes 16 legal different slices. Without ORDER BY, LIMIT 2 OFFSET 1 permits any two distinct values of this five-value answer. A further 1,296 unordered responses differed in sequence while preserving the bag. Named terms, multiplicities and the blank-node frequency partition must agree. ORDER BY requires sequence equality. The registered engine-specific checks also apply.
* **12** successes per study rely on the independent graph model. Jena reached its 60-second limit on `cap65535`, `cap65536` and `wide40960`. Incomplete bytes have no answer credit. The [E/J](EJ/references.tsv) and [E/M3](EM/references.tsv) ledgers bind native body counts and digests to the [strict reference runs](../path-union-strict-01/README.md). Each reconstructs the same [original score](arq60.json). Longer runs are outside this comparison.
* **16** calls per study hit the 1 MiB query limit. All were U/W pressure diagnostics on both interfaces. The [E/J](EJ/failures.tsv) and [E/M3](EM/failures.tsv) ledgers preserve the failures and HTTP 503 response hashes. There were no retries.

## Measurement boundaries

| Graph | Triples | Diagnostic cases | Timed cases | Programs | Query MiB |
|---|---:|---:|---:|---|---:|
| Stress | 184,852 | 5 | 0 | E, candidate, U, W | 1 |
| Nested | 799,930 | 42 | 18 | E, candidate | 64 |
| Ordinary | 6,547 | 27 | 11 | E, candidate, U, W | 64 |

The nested panel was primary. Ordinary was a regression check. Each graph shared a verified E-built snapshot within its study. Tracing ran separately. The eight timed blocks mirrored request and program order, reversing program precedence between APIs. Each program, API and block used a new process. First and repeat reused that worker with the same sequence. There was no OS cache flush. Settings were one Rayon thread, 32 MiB store cache, 10 s query timeout plus 3 s grace, 30 s startup, 100,000 rows and 32 MiB per response.

Rust measures ID consumption before typed export. HTTP includes a fresh loopback connection and full response. The wall clock covers the exchange before grading. For each interface and pass, sum native times per block, then take the geometric mean of the eight E/candidate ratios. Time change is 100 × (1 / ratio − 1) percent. Losses compare exact products before rounding. The clock tables use nearest ranks over requests and serial throughput per summed service second. At eight observations p95 and p99 are maxima.

Host load varied. The 27 busiest processes totaled 220.2% → 237.5% around E/J and 250.2% → 436% around E/M3, with 100% representing one core. These were endpoint snapshots only. Disabled HTTP repeat time increased by 3.19% and 4.62% respectively across builds. Small shifts and latency tails deserve a controlled rerun.

## Offline replay

Keep the [probe trial](../path-union-probes-trial-01/), [strict](../path-union-strict-01/), [age](../path-union-age-01/), [HTTPS](../path-union-https-01/) and their trial dependencies beside this packet. The check uses only CPython 3.12 or 3.14 and its standard library.

```sh
PYTHON=python3.12 bash verify.sh
```

Use `--results DIR` for an alternate parent of sibling folders, `--kits DIR` for pre-restored drivers or `--emit NEW` to write expanded readings, tables and the original report per study. Each interpreter checks the inventory, driver, source and executable commitments, regenerates the fixtures and assignments, replays every call, tests corruptions and compares the chart and tables. Recomputed geometric means allow 4 × 10⁻¹⁵ relative tolerance. Archived report bytes are exact.

The portable archives retain synthetic bodies, trace markers, durations and elapsed offsets from zero. The [custodial extractor](redact.py) rechecks private originals using the frozen driver. Native executables, paths, logs and absolute clocks stay private. Public replay verifies the projected data and commitments. Compilation, machine state and extraction from the originals require separate evidence.
