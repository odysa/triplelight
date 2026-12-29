# When an ordered page outgrows its occurrence mask

On one synthetic graph, grouping reachable endpoints let the engine answer small ordered pages even when 216–4,096 inner witnesses exceeded a 128-bit mask. **Recovery beat the earlier selector in all 576 primary matches.** On first HTTP passes the median dropped from 28.04 ms to 1.28 ms. The same twelve pages recur across processes, APIs and sweeps. These results measure a deliberately enriched workload on one Mac.

[All matched clocks](tables/matrix.tsv) · [Answers and offsets](tables/references.tsv) · [All slower calls](tables/losses.tsv) · [Methods](METHODS.md) · [Source and execution diagram](../source/README.md)

## Replay without an engine

Run from this `panel` directory with CPython 3.12 or 3.14 and its standard library. Keep assertions enabled. The earlier [guarded fixtures](../../ordered-groups-05/guarded/source/README.md) regenerate the graph and supply two independent RDF evaluators.

```sh
python3.12 -IBS -Werror replay.py
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror ../source/verify.py --panel . --guarded ../../ordered-groups-05/guarded/source
```

Use `--guarded DIR` on each command if those fixtures moved. By default the checks are read-only. To export all eighteen tables, including full diagnostic and timed rows, all pairwise actions and all blocks, run `python3.12 -IBS -Werror replay.py --out replay-tables` with a new directory name. The [fresh-run guide](../source/driver/README.md) covers building, direct ARQ execution and acquisition separately.

## What changed

All four arms used one candidate build, the same six-file snapshot, one serial caller, one requested Rayon thread and a 128 MiB cache setting. The first pass followed open and statistics in a new process. The repeat used the same process. OS file residency was uncontrolled.

| Arm | Behavior |
|---|---|
| A | Ordinary limited ordering and slicing with selectors unset |
| R | `page-rank` counts by inner occurrence and falls back to ordinary evaluation when the mask overflows |
| C | `page-recover` preserves the narrow path and attempts endpoint-group counting on overflow |
| S | Independent repetition of C in another fresh process with identical settings |

R, C and S enable the same `bits-few` bridge and ordered projection. C/R compares selectors within this build. C/A includes the producer and the selected execution path. R/A includes any failed speculation. S/R repeats the treatment comparison. S/C measures variation between identical selectors. Numeric slots concealed sham labels from the executable. Analysts knew the assignments. There was no separately built main arm or competitor.

## Primary comparison

The `fresh` panel is the twelve new page texts. **Fresh describes the panel.** Both the first and repeat sweeps include it. Each cell contains twelve blocks of twelve matched calls per arm. Ratios divide elapsed time in the first arm by the second. Lower favors the numerator. GM is the geometric mean of matched ratios, while sum divides pooled nanoseconds.

| API | Sweep | C/R GM | C/R sum | C/A GM | R/A GM | S/R GM | S/C GM | C/R GM omitting one mirror pair |
|---|---|---:|---:|---:|---:|---:|---:|---|
| Rust IDs | First | 0.023094 | 0.019261 | 0.023595 | 1.021691 | 0.023087 | 0.999690 | 0.022980–0.023356 |
| Rust IDs | Repeat | 0.022509 | 0.018519 | 0.022757 | 1.011019 | 0.022205 | 0.986507 | 0.022339–0.022780 |
| HTTP | First | 0.037062 | 0.028345 | 0.037985 | 1.024912 | 0.036872 | 0.994894 | 0.036714–0.037383 |
| HTTP | Repeat | 0.034072 | 0.025727 | 0.034260 | 1.005514 | 0.034203 | 1.003832 | 0.033711–0.034396 |

All four [registered](intent.json) C/R GMs were below 0.90. Every earlier/later, forward/reverse and leave-one-mirror-pair split was below one. All four S/R GMs were below one. This satisfies the directional rule. The study supplies no significance test or evidence for general workload prevalence. R was slower than A in aggregate on all four primary cells. See [all 96 contrasts](tables/ratios.tsv) and [individual shapes](tables/keys.tsv).

| API and sweep | R p50 / p95 / p99 (ms) | C p50 / p95 / p99 (ms) | R / C serial queries per second |
|---|---|---|---|
| IDs first | 27.43 / 214.22 / 223.56 | 0.98 / 1.72 / 1.98 | 22.26 / 1,155.77 |
| IDs repeat | 24.67 / 209.54 / 217.09 | 0.55 / 1.51 / 1.57 | 23.01 / 1,242.36 |
| HTTP first | 28.04 / 213.42 / 221.69 | 1.28 / 2.32 / 2.59 | 21.72 / 766.18 |
| HTTP repeat | 27.11 / 208.90 / 218.77 | 0.87 / 1.89 / 2.02 | 22.40 / 870.75 |

[Latency and throughput](tables/latency.tsv) use query timers only. Rust timed `query_ids` through full row traversal and excluded export and destruction. HTTP timed a new loopback POST connection through receipt of the complete JSON body. Peak resident bytes across all timed workers were 1,612,251,136 for A, 1,053,097,984 for R, 15,155,200 for C and 15,220,736 for S. Each [worker](tables/workers.tsv) spans **all four panels and both passes**. Its peak cannot be attributed to one page. See [paired wall time and RSS](tables/worker_ratios.tsv).

## Matched answers and unchanged controls

On `cross`, swapping the leading order fields of `stress` preserved every page's start, row sequence and exact bytes. Eleven orders changed from narrow to wide. A twelfth was already wide. On those eleven, R took 25.26–45.88 times as long on cross as stress. The corresponding C ratios ranged from 0.995 to 1.027 and A ratios from 1.002 to 1.019. See [matched-output contrasts](tables/matched.tsv). The key swap can also change ordinary sort work.

The historical `random` and `stress` panels retain all 24 old page texts, including both expensive 129-inner declines. They were remeasured in this campaign. No timings from the earlier run enter these tables.

| API and sweep | C/R GM random | C/R GM stress | C/R GM cross | C/R GM old declines | C/R GM old narrow | Narrow losses / 264 |
|---|---:|---:|---:|---:|---:|---:|
| IDs first | 0.664968 | 0.669083 | 0.020957 | 0.022364 | 0.908226 | 57 |
| IDs repeat | 0.666192 | 0.653802 | 0.020001 | 0.022233 | 0.898231 | 59 |
| HTTP first | 0.637101 | 0.638640 | 0.032969 | 0.030902 | 0.839953 | 34 |
| HTTP repeat | 0.597315 | 0.612597 | 0.030734 | 0.027764 | 0.800469 | 14 |

**Every unchanged narrow C/R cell moved more than 5%.** The [prior strata](tables/prior.tsv) therefore caution against attributing every gain to a faster page kernel. A post hoc [history check](tables/history.tsv) matched narrow queries across reversed blocks when the preceding request changed width. R ran 14–18% slower after a wide request than after a narrow request. C moved between −1.4% and +3.3%. The comparison covers 62 mirror matches across 19 narrow texts per API and sweep. The predecessor, query position and worker history can all differ. This is evidence of an association. An isolated narrow-only run would help distinguish causes.

## Negative results and scope

* All 1,088 diagnostic and 9,216 timed responses passed the ordered answer checks. All 104 workers completed. Independent Jena ARQ 5.4.0 directly answered **68/68 pages and 14,925 rows**, including diagnostic controls. See the [status ledger](arq/status.tsv).
* C lost 164 of 2,304 matches against R, all on narrow pages. Its largest loss was 1.553242 on `random-foldok` in the ID repeat. The 2,198 [slower calls](tables/losses.tsv) include 145 S/R, 769 R/A and 1,120 S/C losses alongside those 164. Neither C/A nor S/A lost a call. The 157 [slower blocks](tables/block_losses.tsv) comprise 68 R/A and 89 S/C losses. Comparisons reuse requests.
* No panel S/C GM moved beyond 5%. Yet **HTTP first-pass fresh S/C p99 rose 18.96%** despite identical code, from 2.594 ms to 3.086 ms. The corresponding [leave-one-mirror-out p99 ratios](tables/sensitivity.tsv) span 1.119–1.207. The largest single S/C ratio was 6.363711 on `cross-foldok` in the HTTP repeat.
* The [separate QA history](../source/README.md) retains a failed Clippy attempt with a missing test fixture. Clippy passed with the fixture present. All five W3C configurations failed `cast/cast-decimal`.
* Only diagnostics establish route activation. The benchmark uses synthetic, fully bound IRI orders and a bounded source-group producer. There is no evidence here about cold OS pages, concurrent service, decoded Rust execution, billion-scale performance or changing a default.
