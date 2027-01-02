# Retaining row positions through a multi-predicate merge

The [directed overlap experiment](../embedded-directed-overlap-01/)
left one of eight generated queries above two seconds in every
rotation. The P570/P27/Q6256/P30 query makes 1,600,454 logical bridge
requests and returns 1,361,001 rows. Enlarging its cache from 1,024 to
65,536 slots increased the tracked query peak from 54,024 to 828,168
bytes and still took 6.44 seconds. Even consuming only the bridge
ranks in a diagnostic run took 4.10 seconds.

## Where the work went

The two-predicate intersection returned a generic cursor after
checking each degree. This discarded the compressed row location.
Our first attempt built a projected target stream but recorded zero
hits because merge never returned a physical row. We kept that
failed experiment in [logs/trace](logs/trace/).

For each **matched** center, the revised merge retains the physical
edge offset if the requested direction matches the stored row order
and degree is at most 32. Longer or reverse lists keep their existing
cursor. Rejected centers still require no output ranks. The original
order of the intersection and all multiplicities are unchanged.

The second optimization replaces repeated target recovery with an
optional immutable column. For a physical predicate with U distinct
targets and E edges, enumerate the target keys once by degree class
and within-class rank. For each edge store its ordinal in that
dictionary using b = max(1, ceil(log2 U)) bits. A read at offset j
uses bits [jb,(j+1)b) and expands the corresponding typed key.
The mapping uses the same class and rank as the original reader.
No approximate key comparison or independent row directory is needed.

This copies target information. It does not reduce on-disk index
size. The vectors use 4U + 8(ceil(Eb/64)+1) bytes per selected
predicate plus column descriptors. Construction also needs a
temporary class directory. The experimental 16 MiB vector budget
is additional to the graph cache and query budget. Selection here
was manual and retrospective. P27 uses 13 bits and P570 uses 18.
The two columns retain 13,242,076 bytes per reader with a reported
build peak of 13,244,552 vector bytes. Existing reader structures,
allocator overhead, stack and process RSS are separate.

## Validation boundary

The first build widened Merge from 624 to 632 bytes. Its size test
failed (551 passed, 1 failed, 7 ignored). The correction reuses the
search policy field and passes it into merge. The existing test and
limit are unchanged. The first and corrected rotations are separate.
The [reproduction instructions](reproduce.md) identify both builds.

All arms share the same binary within each comparison, directed
routing, 16 MiB tracked query budget, 128 MiB reader budget, separate
266,240-byte overlap table and 1,024-row delivery batches. The input
is the same 1,253,567,798-edge Wikidata graph. The eight queries
are generated and already known from the preceding study. They
cannot estimate WDBench-wide, HTTP or cold-cache performance.

## Corrected build results

| Policy | Completed within 2 s | Completions/s | p50 / p95 ms | Mean / max tracked request peak B |
| --- | ---: | ---: | ---: | ---: |
| General cursor | 21/24 | 2.040 | 7.76 / 2000.14 | 34,940 / 73,160 |
| Retain short rows | 21/24 | 2.157 | 8.74 / 2000.12 | 37,332 / 73,160 |
| Retain rows and pack both predicates | 24/24 | 2.997 | 6.19 / 1384.97 | 32,548 / 54,024 |

The three additional completions are **one repeated query**. Its
packed times were 1.355, 1.385 and 1.482 seconds. In the separate
relaxed pass the same query took 6.617, 3.383 and 1.331 seconds for
the three policies. The other seven queries together took 4.295,
3.734 and 3.788 seconds over the timed passes. The projection did
not improve on row retention alone in that subset. The relaxed
P2048/P27/Q35657 case took 98.9 ms with both columns after 2–5 ms
in timed passes. We have no attribution for this outlier.

**Startup reverses the throughput ranking.** The projected readers
spent 4.868 seconds building columns across three launches. Adding
that incremental work to 8.009 seconds of requests yields 1.864
completions/s, below the cursor's 2.040. This calculation still
excludes common reader startup. Peak measured process RSS rose
from 240.6 to 254.1 MB across timed runs despite smaller tracked
request peaks. The initial build also completed 24/24 but had a
higher median than its baseline (7.35 vs 4.34 ms). No default change
is warranted. Prebuilding, sharing or admitting columns by reuse
requires separate measurements.

The corrected private build is edaf1a371c1ec0f4f5613a21a3a7edf8050aea7b.
The storage suite passed 552 tests with seven ignored. Clippy and
the structural check passed with the existing structural baseline.
All 24 relaxed executions per build completed. Every full execution
matched the previous directed ordered and bag digests and independent
HDT row count. This does not independently certify each binding.
See the [report](report.txt) for all attempts and process peaks.

## How much reuse paid for construction?

In a [separate experiment](reuse/plan.md) each reader processed
three consecutive passes. Three independent rotations generated
216 attempts. The columns cost 4.993 s to build across three readers.
The following cumulative rates include that incremental cost once
per reader and exclude common process and reader startup.

| Requests per reader | General cursor | Short rows | Both columns |
| ---: | ---: | ---: | ---: |
| 8 | 2.039 | 2.110 | 1.753 |
| 16 | 2.055 | 2.108 | 2.230 |
| 24 | 2.068 | 2.105 | 2.441 |

The projected readers completed 72/72 versus 63/72 for each control.
The crossover in **completions per second** was visible at the
second pass. At that point aggregate projected time including builds
was still longer (21.53 vs 20.44 s for the cursor). Only at the third
pass did projected time fall below both controls (29.49 vs 30.46 and
29.93 s). Timeouts truncate control work. This is a repeated,
known workload, not a general threshold for admission.
