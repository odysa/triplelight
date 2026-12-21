# When do fewer target reads pay?

This is a post hoc analysis of the [same-boot GCP runs](packed-same-boot.md).
It uses all queries in the original comparisons. All ratios divide
candidate time by control time. Values above one are slower.

## Sensitivity to execution order

Each cell pairs one query, interface, phase, panel and turn. Take its
median within a worker. Let $c_i,b_i$ be candidate and baseline times
for the two turns. The integrated protocol used
$\operatorname{med}(c_i)/\operatorname{med}(b_i)$.
The progressive protocol used $\operatorname{med}(c_i/b_i)$.
With two observations and the arithmetic midpoint convention these
are respectively a baseline-time weighted and an equally weighted
mean of the two ratios. They can lie on different sides of one.

The [audit](../bench/vldb/packed_study/arm_order.py) also checks that
the candidate actually ran earlier in one turn and later in the
other. It reports each order separately. The original comparisons
include inverse contrasts and shared control calls. Their counts
describe sensitivity to order. They cannot be used as independent
observations or as a win rate.

| Study | Both faster | Both slower | Sign changes with order | Sign changes with averaging |
|---|---:|---:|---:|---:|
| Layout and execution | 399 | 157 | 156 | 4 |
| Progressive coverage | 3,904 | 3,209 | 1,539 | 45 |

These same-binary warm comparisons use the first protocol's ratio,
then the median across the queries in each component panel. Counts
give queries faster / order reversal / slower across the two turns.
Component effects are conditional on the earlier choices.

| Transition | IDs ratio | IDs counts | HTTP ratio | HTTP counts |
|---|---:|---:|---:|---:|
| Decoded to direct stream | 0.483 | 4 / 0 / 0 | 0.693 | 4 / 0 / 0 |
| Stream to retention | 0.324 | 4 / 0 / 0 | 0.628 | 4 / 0 / 0 |
| Retention to resident probes | 1.188 | 0 / 2 / 2 | 1.016 | 0 / 3 / 1 |
| Resident probes to adaptive seed | 0.929 | 3 / 0 / 0 | 0.926 | 3 / 0 / 0 |
| Adaptive seed to pair order | 0.994 | 1 / 2 / 0 | 0.994 | 1 / 2 / 0 |
| Stream to fence filtering | 0.867 | 2 / 0 / 2 | 0.833 | 2 / 0 / 2 |
| Fence to boundary carry | 1.020 | 0 / 2 / 2 | 1.023 | 1 / 2 / 1 |
| Resume to gallop | 0.971 | 3 / 1 / 0 | 0.971 | 0 / 3 / 1 |
| Gallop to exact grouping | 0.978 | 2 / 1 / 1 | 1.063 | 1 / 0 / 3 |
| Exact to twice the payload | 0.998 | 1 / 1 / 2 | 0.997 | 2 / 1 / 1 |

## The smallest store regresses on individual queries

In the joint panel, shared V6 with the integrated operator produced
these ratios against frozen main. The brackets on warm HTTP give
the two observed ratios, with the candidate earlier and later.

| Query | IDs first | IDs warm | HTTP first | HTTP warm |
|---|---:|---:|---:|---:|
| 01-dense | 0.427 | 0.010 | 0.507 | 0.082 [0.078, 0.086] |
| 20-scattered | 1.683 | 0.427 | 1.402 | 1.063 [1.209, 0.939] |
| 31-reorder | 0.709 | 2.542 | 0.722 | 1.841 [1.891, 1.793] |
| 35-emit | 0.665 | 0.975 | 0.744 | 1.169 [1.195, 1.144] |
| seed-hidden | 1.611 | 0.814 | 1.098 | 0.527 [0.511, 0.544] |

**31-reorder.** The [query generator](../bench/vldb/packed_multi.py)
uses the sparse restriction twice, plus the even and universal sets.
Its fresh embedded probe processed 5,578 source rows, five batches,
9,967 directory words and 22,773 comparisons for each enabled layout.
Every layout recorded zero resident targets, 1,559 target blocks and
1,566 target visits. Independent V5 delivered 1,583 direct frames
including source work. The three other layouts delivered zero. The
[measured adaptive filter](https://github.com/odysa/triplelight/blob/dad8f8e1d377169cbc193a1fb2bf33f8d47a625f/crates/triplelight-storage/src/disk_index/packed/filter.rs)
can reuse a previously complete target. Its fresh selective multi-input
route does not populate that cache.

First reads in the table are cumulative Linux `read_bytes` through the
first query, including startup. Repeat times are the two separate
within-worker medians. HWM is the larger high-water value in MiB.

| Embedded policy | First reads KiB per turn | Repeat ms by turn | Repeat HWM |
|---|---:|---:|---:|
| Main | 1,700 | 2.085 / 1.898 | 31.3 |
| V5 enabled | 1,608 | 0.914 / 0.950 | 21.3 |
| Shared V5 enabled | 2,168 | 5.234 / 5.114 | 21.3 |
| V6 enabled | 1,232 | 4.148 / 4.178 | 21.3 |
| Shared V6 off | 1,264 | 2.147 / 2.016 | 31.3 |
| Shared V6 enabled | 1,264 | 5.097 / 5.028 | 21.3 |

All repeats here added zero measured physical read bytes. On the
same shared V6 binary, enabling execution cut first ID time to 0.587
of disabled and raised warm ID time to 2.432. Both HTTP effects agree
in direction, at 0.587 and 1.766. Repeated fallback work over warm
pages is consistent with these measurements. The traces do not
measure CPU attribution, system call counts or HTTP dispatch directly.

**Cold HTTP maximum.** This came from `seed-hidden` in the joint
panel. It binds two independent leaf witnesses but projects only one.
A separate embedded probe built sparse tails of 4,947 and 5,578 rows,
retaining 106 seeds on each enabled layout. Main's cold HTTP calls took
38.091 and 37.651 ms. Shared V6 needed 43.280 and 39.903 ms with the
operator and 48.166 and 36.133 ms without it. Enabling the operator on
the same store changed the pooled ratio to 0.987 with opposite signs
by turn. Both shared V6 settings recorded 1,932 KiB through the first
call, below main's 2,232 KiB. The tail observation survives disabling
the kernel. A blanket operator fallback does not follow. Finer
request counts, queueing and CPU samples would help isolate this cost.

## Independent progressive experiment

This second candidate tested V5 only. Complete postings can already be
resident. Otherwise progressive admission retains checked masks for
selected target ranks. Both policies see the same request order within
each workload. Each row holds repeat p50 / p95 / p99 in milliseconds,
then serial calls/s and process HWM in MiB.

| Panel and policy | Embedded IDs | HTTP |
|---|---:|---:|
| Ascending adaptive | 0.741 / 1.394 / 1.418 · 1,319 · 29.3 | 1.213 / 1.915 / 1.963 · 796 · 58.0 |
| Ascending progressive | 0.233 / 0.410 / 0.502 · 4,370 · 29.3 | 0.697 / 0.878 / 1.267 · 1,422 · 57.8 |
| Descending adaptive | 0.756 / 1.419 / 1.485 · 1,310 · 29.3 | 1.279 / 1.974 / 2.071 · 783 · 56.0 |
| Descending progressive | 0.216 / 0.378 / 0.395 · 4,635 · 29.3 | 0.719 / 0.908 / 1.230 · 1,393 · 54.0 |
| Primed adaptive | 0.134 / 0.236 / 0.255 · 7,234 · 27.2 | 0.591 / 0.786 / 1.116 · 1,650 · 56.0 |
| Primed progressive | 0.144 / 0.243 / 0.265 · 6,716 · 27.3 | 0.617 / 0.820 / 1.047 · 1,566 · 55.8 |
| Pairs adaptive | 0.043 / 0.115 / 0.136 · 18,865 · 21.2 | 0.499 / 0.629 / 0.908 · 1,953 · 41.9 |
| Pairs progressive | 0.053 / 0.196 / 0.227 · 12,726 · 23.2 | 0.533 / 0.722 / 0.761 · 1,823 · 47.6 |

In a separate two-cycle diagnostic the unprimed ascending and descending
workloads each incurred 7,529 target visits per cycle under adaptive
execution. Progressive cut these to 3,073 and then 97. Its reported
reuse counts were exactly 4,456 and 7,432. In the primed workload both
policies already found 35 resident inputs per cycle. Neither visited a
target frame. The pair panel had 2,778 reuse events on cycle 1 against
fence filtering. Adaptive complete posting reuse also reached zero
target visits, and was faster overall. All 68 eligible matched probes
reconciled against their prescribed controls.

For each observed cycle $k$ from zero to seven, sum query times through
that cycle, including the prologue where present. The first stable lead
is the smallest $k$ for which progressive has a strictly smaller sum
in both temporal orders at $k$ and **every** subsequent observed cycle.
A dash means this never occurred. Terminal entries list cumulative
ratios at cycle seven with the candidate earlier and later.

| Workload | IDs first lead | IDs terminal | HTTP first lead | HTTP terminal |
|---|---:|---:|---:|---:|
| 20-scattered | — | 1.354 / 1.175 | — | 1.138 / 1.174 |
| 21-clustered | 0 | 0.956 / 0.816 | — | 0.996 / 1.054 |
| 26-scatter | 0 | 0.589 / 0.589 | 1 | 0.831 / 0.844 |
| 30-early-empty | 2 | 0.580 / 0.585 | 2 | 0.770 / 0.733 |
| 31-reorder | 2 | 0.680 / 0.680 | 1 | 0.790 / 0.762 |
| 34-eight | 1 | 0.636 / 0.660 | 1 | 0.681 / 0.745 |
| Pairs | — | 1.109 / 1.108 | — | 1.076 / 1.032 |
| Ascending | 0 | 0.421 / 0.426 | 0 | 0.661 / 0.677 |
| Descending | 0 | 0.419 / 0.426 | 0 | 0.678 / 0.637 |
| Primed | — | 1.071 / 1.004 | — | 1.036 / 1.042 |

For isolated `31-reorder`, adaptive probes recorded 1,566 target
visits on both cycles. Progressive recorded 1,558 then 22 with 1,544
reused on the second cycle. The first embedded request was slower
in both turns. Cumulative execution crossed over only after two
repetitions. This V5 observation motivates a test on V6. It cannot
establish the counterfactual outcome on shared V6.

## Implications for admission

The two measured extremes support keeping complete postings when
already present and avoiding unconditional mask allocation. A future
experiment could use previous validated target visits and per-target
workspace prices to admit only repeated, uncovered work. One-shot
queries could then avoid paying for reuse. Waiting also risks losing
within-query savings, particularly in the first unprimed cycle.
A proof of break-even would need bounds on the cost of the alternate
kernel, including publication and lost cache space. These traces provide
neither such a bound nor an independent test of a learned threshold.

All post hoc comparisons are specific to this fixture. The execution
order reversal counts, two repeats of ingestion, single boot, absent
hardware-counter decomposition and warm shared input limit causal
claims. No policy was enabled by this experiment.
