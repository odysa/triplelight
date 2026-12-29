# Which path optimization explains the gain?

**Skipping aligned directory entries gave the most consistent reduction in nested query time.** Its main effect ranged from 5.05% to 15.75% less time across both APIs, both passes and all three measurement windows. Remembering exhausted alternatives removed 27.2% of the nested diagnostic edge seeks. That second change alone produced a mixed timing result.

![Signed time changes in three windows](interaction.svg)

On the nested panel the combination N took 4.68–14.82% less time than E in all 12 comparisons. Every comparison still favored N after omitting any one mirrored block pair. Against J alone, N was faster in seven comparisons and slower in five. Only the first HTTP pass on nested queries had an interaction greater than 2% in the same direction in all windows. Combined time was 3.51–6.42% below the multiplicative prediction in those three measurements.

**The improvement did not extend to every case.** On ordinary queries the third window's first HTTP pass took 5.75% longer under N than E. Seven of 11 cases regressed, including a 33.31% increase on `skew`. The [window tables](RESULTS.md) retain the worst case and sensitivity for every N/E comparison.

| Candidate / reference | Nested slower panels | Nested slower cases | Ordinary slower panels | Ordinary slower cases |
|---|---:|---:|---:|---:|
| N/E | 0/12 | 24/216 | 1/12 | 40/132 |
| N/J | 5/12 | 79/216 | 2/12 | 49/132 |
| N/M | 0/12 | 30/216 | 2/12 | 54/132 |
| J/E | 0/12 | 35/216 | 3/12 | 58/132 |
| M/E | 6/12 | 96/216 | 3/12 | 58/132 |

Panel denominators count window × interface × pass. Case counts split each panel by query. These are repeated observations on synthetic graphs. This evidence supports neither a default change nor a Wikidata performance claim.

## Design

The treatments test positive property paths whose endpoints bind the same variable. One executable per API handled all arms. Each worker read `TL_PATH_UNION` at launch.

| Arm | Selector | Search |
|---|---|---|
| E | `age` | Paged Gabow search with exact active-age checks |
| J | `age-prefix` | E plus arithmetic rank lookup while the prefix satisfies `rank[i] = tree_root + i` |
| M | `age-empty` | E plus the M3 mask. Remember alternatives that returned no remaining edge for this subject |
| N | `age-both` | Both changes |
| K | `sparse` | Separate lowlink control with 16-bit slots |
| U | unset | Ordinary execution on stress and ordinary queries |

E, J, M and N form the factorial comparison. K and U provide controls. J still pays for alignment checks on unfavorable permutations. M preserves finite losing successors. The fixtures fit the eight-arm and 24-bit mask limits. Wider fallback remains untested here. No experimental arm is enabled by default.

The [follow-up plan](repeated-442.md) was written after observing W1. W2 and W3 repeated the program and request order. They have the same registration seal and distinct acquisition receipts. This measures repeatability under a fixed schedule.

| Panel | Triples | Cases | Timed cases | Blocks | Arms | Calls per window |
|---|---:|---:|---:|---:|---|---:|
| Stress | 184,852 | 5 | 0 | 0 | All | 60 |
| Nested | 799,930 | 42 | 18 | 10 | All except U | 4,020 |
| Ordinary | 6,547 | 27 | 11 | 12 | All | 3,492 |

Each window used 278 serial workers across three verified snapshots. Diagnostics with tracing preceded timings on each panel. Each block, API and arm used a fresh process. First and repeat ran the same queries in the same order in that worker. Consecutive mirror blocks reversed query order. The schedule balanced program positions and adjacent predecessors within blocks. There was no OS cache flush. The shared local macOS host had background activity and no core isolation. The [load readings](RESULTS.md) describe endpoints only.

Query budgets were 64 MiB, reduced to 1 MiB for stress, with one Rayon thread, 32 MiB store cache, 10 s timeout plus 3 s grace, 100,000 rows and 32 MiB per response. Rust measures ID consumption before typed export. HTTP includes a fresh loopback connection and complete response. Wall time covers exchange before grading. [Resources](resources.tsv) retain nearest-rank latencies over requests in each cell, serial rates per summed service second and maximum recorded worker RSS. Both passes share the worker peak. Per-case p95 and p99 are maxima at these block counts.

## Answer and mechanism checks

All **22,716 requests** ran once. **22,686** returned verified answers. The [30 memory refusals](failures.tsv) occurred on the diagnostic stress panel. U failed on four chains per API per window. K reached its slot ceiling at `cap65536` and the fallback exceeded memory. No calls timed out, remained unverified or were blocked.

* Each window reproduced the same [strict ARQ tally](arq.json). Of 7,562 successful answers, 7,534 have direct evidence at 60 seconds and 28 use the [longer Jena control](../path-union-https-jena-01/README.md). These are shared references. In each window, 24 unordered slices returned a different legal subset. LIMIT 2 OFFSET 1 without ORDER BY permits any two distinct members of the five-element domain here. The checker also compares named terms, blank-node incidence counts, required order, registered engine behavior and Rust row counts.
* All 804 forecasts per window matched. There were 658 direct admissions, two correctly predicted K declines and 144 absent markers. Only an accepted route with a verified result gives direct mechanism evidence. [Markers](markers.tsv) list each profile, arm and case once after checking equality across both APIs and all windows.
* On the 42 nested diagnostics per API, E and J each issued 37,095 edge seeks. M and N issued 26,995. On the same cases J and N lowered peak bucket comparisons relative to E and M. The paired gates kept E/J/M/N stack and memory charges equal. These markers establish totals and peaks only. Diagnostic work covers a wider case set than timings.

## Reading the ratios

Sum native nanoseconds for identical cases within each paired block. For each API, pass and panel separately, take the geometric mean of candidate/reference block ratios. Negative percentage means less time. The original driver uses reciprocal speed ratios. Replay checks that conversion. Slower-case classifications use exact products. The [stability table](stability.tsv) marks only changes strictly beyond 2% in the same direction in every window, before rounding.

The prefix time ratio is √(JN/EM). The exhaustion time ratio is √(MN/EJ). Interaction is NE/(JM). A value below one means observed combined time falls below the prediction obtained by multiplying standalone relative times. The range from omitting one adjacent mirror pair measures sensitivity. The 2% threshold is descriptive. There is no adjustment for multiple comparisons.

[Effects](effects.tsv.xz) retain every panel and subgroup estimate, number of slower blocks, mirror-pair range, slower-case count and names, and worst case. [Case results](cases.tsv.xz) retain all regressions and improvements. For an interaction, a loss means an estimate above one. The original reports preserve block totals, wall-clock contrasts and registered precision.

## Offline reproduction

Keep the sibling [Jena supplement](../path-union-https-jena-01/), [strict references](../path-union-strict-01/), [Jena source](../path-union-series-01/jena/), [probe responses](../path-union-probes-01/), [age adapters](../path-union-age-01/), [Gabow driver](../path-union-gabow-01/kit/), [integrated source](../path-union-wd-01/) and [source checker](../path-union-source-01/). Standard-library CPython 3.12 and 3.14 suffice. Run from this folder.

```sh
PYTHON=python3.12 bash verify.sh
```

Use `--results DIR` for an alternate sibling root. Add `--history REPO` to check the 20 selected baseline files at the exact local commit. Use `--emit NEW` for expanded observations, full original reports and readable TSV tables. A custodian can pass `--original DIR` to recheck retained acquisition inventories. Public observations retain elapsed offsets, typed response digests and markers. Absolute clocks, private launch paths and executables stay outside this release. Identical synthetic bodies resolve by SHA-256 from the earlier archive. Prior observations never enter timing comparisons.

The three original reports are pinned byte-for-byte. Recomputed floating estimates allow relative tolerance 8 × 10⁻¹⁵ or absolute tolerance 2 × 10⁻¹⁶. The independent time tables take roots of integer products. To recover the original calibrated driver and the two patch representations, choose a fresh output directory.

```sh
PYTHON=python3.12 bash verify.sh --restore KIT
(cd KIT/kit && python3.12 -IBS -Werror study.py calibrate)
```

The input patch applies to commit `266f6f927afbfea2b918d85f82c35abbbf8e372b`. Apply `KIT/factorial.diff` once to a fresh checkout. The intake diff records the same edits in a different order with longer blob identifiers. Replay applies six edits in memory, verifies the 21-file output inventory and reverses them. [Commitments](identity.json) bind binaries, driver, checks and observations. They cannot establish compiler execution or machine state. The restored kit README describes fresh acquisition. New observations need separate receipts.
