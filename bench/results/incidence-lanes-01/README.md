# When batching compressed inverse lookups pays

**Switching two predicates to a packed reader with batched inverse lookups accounted for 99.86% of the hybrid policy’s kernel savings over simple routing.** They comprised 41.30% of the selected edges. The hybrid with 2,048 slots per lane reduced total pass time by **35.45%**. The controlled ablation also exposed a reversal. Forcing that width on every eligible predicate saved **38.51%** overall against the same packed backend, yet increased kernel time by **7.43%** on the 2,403 other predicates that actually allocated a stage.

The experiment evaluates one exact, three-edge SPARQL bag count on WDBench `derived-55-v1`. It selects all 4,339 inverse-mode predicates from the [existing Coarse image](../incidence-coarse-01/README.md), covering 937,257,820 of 1,253,567,798 triples. The reader groups outstanding inverse lookups by source block using temporary arrays. The image and answer semantics stay fixed. Earlier measurements on these same predicates informed the routing rule. This is an exploratory result with no default change.

[Methods and diagram](METHODS.md) · [Source and reproduction](../incidence-lanes-source-01/README.md) · [All paired results](data/pairs.csv) · [Every pass](data/passes.csv) · [Per-process resources](data/resources.csv)

## The routing comparison

Guard uses the scalar reader. Simple selects the packed reader when the distinct object count exceeds one quarter of the predicate's triple count. It uses guard otherwise. Hybrid changes simple only on two large, low-object-count predicates. There it selects the packed reader and batches inverse lookups in lanes of width 256 or 2,048. The [frozen routing test](METHODS.md#routing-and-contrasts) uses sizes and encoding geometry, with no predicate IDs in the rule.

Each comparison pairs four positions, matching first and repeat passes separately in forward and reverse process order. Both kernel and whole-pass totals decreased at all four positions in each comparison below. Reductions use the sum of four pass clocks. The separately computed medians show baseline time, candidate time and the median of four paired differences, each rounded to milliseconds.

| Baseline → candidate | Median baseline (s) | Median candidate (s) | Median paired Δ (s) | Total reduction | Slower frame comparisons |
|---|---:|---:|---:|---:|---:|
| Guard → simple | 28.229 | 26.450 | −1.836 | 6.62% | 1,316 |
| Simple → hybrid256 | 26.450 | 20.218 | −6.190 | 23.55% | 8,332 |
| Simple → hybrid2048 | 26.450 | 17.045 | −9.335 | 35.45% | 8,670 |
| Hybrid256 → hybrid2048 | 20.218 | 17.045 | −3.134 | 15.56% | 8,738 |

Each row contains 17,356 frame comparisons. The two hybrid2048 target predicates each ran faster in all four positions against simple. Across four passes their combined kernel time went from 78.047 to 40.635 seconds. The other 4,337 predicates followed the same route under both policies. Their total changed by just −52.731 ms, including **203.631 ms of gross slowdowns**. All 8,670 slower comparisons came from these unchanged routes. Of those predicates, 303 were slower at all four positions. The median per-predicate four-pass change across the complete set was **+84 ns**. Small individual changes can reflect clock granularity or run variation.

The descriptive comparison across all selected predicates, guard to hybrid2048, reduced four-pass time from 113.176 to 68.219 seconds (39.72%). That combines routing, packed reads and batching. It cannot identify the contribution of batching alone.

## Holding the packed reader fixed

A second schedule compared joint, the packed reader with immediate lookups, against the same reader with forced batching. The two schedules have separate baselines. Compare arms within each schedule.

| Baseline → candidate | Median baseline (s) | Median candidate (s) | Median paired Δ (s) | Total reduction | Slower frame comparisons |
|---|---:|---:|---:|---:|---:|
| Joint → stage256 | 28.054 | 20.498 | −7.474 | 26.84% | 13,268 |
| Joint → stage2048 | 28.054 | 17.218 | −10.681 | 38.51% | 13,237 |
| Stage256 → stage2048 | 20.498 | 17.218 | −3.262 | 15.96% | 8,873 |

For stage2048 versus joint, the [disjoint groups](data/cohorts.csv) explain the overall gain. Times below sum **kernel** clocks across all four positions. The median column uses the four paired group deltas.

| Predicate group | Predicates | Joint (s) | Stage2048 (s) | Change (s) | Median paired Δ (s) |
|---|---:|---:|---:|---:|---:|
| Selected pair | 2 | 85.774 | 40.696 | −45.078 | −11.195 |
| Other predicates with stage allocation | 2,403 | 26.023 | 27.955 | +1.933 | +0.487 |
| Whole-frame shortcuts | 1,934 | 0.189 | 0.190 | +0.001 | +0.000091 |

The two selected predicates saved more time than the net gain. Removing them reverses the result in **all four positions**. Among the 2,403 other staged predicates, 2,174 ran slower in every position. Across all predicates the median four-pass kernel delta was **+8.001 µs**. A single total would conceal this regression. The data support testing selective routing on an unseen graph before considering a default.

## The price of changing lookup order

Joint and both forced widths read exactly the same 595,727,113 inverse fields with the same 168,485,295 inverse word fetches. Their source-level fetch charge was 3,399,415,792 bytes each. Stage2048 added 209,477,632 bytes of initialization and 7,401,891,944 bytes of slot transfers per pass. The wider stage reduced drains from 3,615,403 to 455,552 relative to stage256. It still performed extra logical work. Locality is a plausible explanation for faster execution on the selected pair. We have no direct hardware-counter evidence for it.

The peak modeled scratch plus receipts rose from 66,306,312 to 74,195,208 bytes for both stage2048 and hybrid2048 relative to their immediate controls. Hybrid2048 allocated only on the [selected pair](data/heavy.csv), with 189,003 drains and 3,096,599,560 transfer bytes per pass. The maximum live allocation remained set by the larger predicate. The [full work table](data/work.csv) separates these charges from physical traffic and process RSS.

## Audit and limitations

All 160,543 full-image trace and timing rows matched the [independent original-SEG oracle](../incidence-packed-source-01/oracle/README.md). One pass counts 9,728,704,402,469 compatible bindings without emitting them. The synthetic pilot checked another 21,294 rows and retained [all twelve expected refusals](receipts/mini/refusals.csv). The recorded acquisitions have no unexpected worker failures. Each original exit, timeout flag, resource record and worker output digest remains verifiable.

The complete positive-delta ledgers cover the [pilot](receipts/mini/losses.csv.gz), [full trace](receipts/trace/losses.csv.gz), [routing schedule](receipts/time/losses.csv.gz) and [forced schedule](receipts/stages/losses.csv.gz). The two timing ledgers contain 29,844 and 35,378 slower comparisons respectively across all registered pairs, including one-nanosecond losses. These counts can overlap within a predicate or process. Pair IDs restart at zero per schedule. [Medians](data/medians.csv) and [the largest losses](data/largest.csv) are summaries.

From this directory run either supported interpreter or both.

```sh
python3.12 -IBS -Werror audit.py
python3.14 -IBS -Werror audit.py
```

Add `--sources` to check the neighboring source, acquisition, previous trace and Coarse plan manifests in a full checkout. The standalone audit checks the closed package inventory, registrations and stage seals, reconstructs worker TSVs byte for byte from the compressed CSVs, compares selected answers and all four historical control traces, verifies routing and scratch charges, and recomputes every table and ordered loss ledger. See [checks.csv](data/checks.csv).

The [extraction script](extract.py) can regenerate the receipt archive from the sealed original campaign and [preceding trace manifest](../incidence-packed-01/seals/trace.sha256).

```sh
python3.12 -IBS -Werror extract.py "$CAMPAIGN" \
  ../incidence-packed-01/seals/trace.sha256 "$FRESH_DESTINATION"
```

The archive omits graph data, the raw sampled object endpoints, synthetic binary images and executables. The original collector checked 28 sampled frames covering 82,815 labels. The offline audit authenticates that receipt. Rechecking those endpoints or recounting the input requires [the source procedure](../incidence-lanes-source-01/README.md) and the verified image. Four paired positions on one host with uncontrolled caches establish no general latency distribution. No query service or ingestion path was timed.
