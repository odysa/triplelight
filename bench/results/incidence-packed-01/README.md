# Packed reads in a three-edge count

The combined decoder reduced the source-level word fetch tally by **80.52%** and the distinct payload span by **4.40%** against a guarded scalar baseline. The four paired passes together took **0.90% less time**. The difference depended on the shape of the relation. On the 105 predicates with few distinct objects relative to their size, the combined decoder spent **5.66% more kernel time**. Two predicates accounted for 96.45% of the gross time lost.

This experiment uses one exact bag count per predicate on the immutable [Coarse image](../incidence-coarse-01/README.md) of WDBench `derived-55-v1`. The fixed layout plan selects all 4,339 predicates stored with inverse positions. They contain 937,257,820 of 1,253,567,798 triples (74.77%). Other encodings fall outside this kernel. The image, logical question and answers stayed fixed. The experiment changes no default.

[Methods and verification](METHODS.md) · [Worker and oracle sources](../incidence-packed-source-01/README.md) · [Timing receipts](seals/time-report.json) · [Work receipts](seals/trace-report.json) · [All slower pairs](data/losses.csv)

## Which join is counted?

Substitute one predicate for `ex:P` throughout.

```sparql
PREFIX ex: <urn:example:>
SELECT (COUNT(*) AS ?count)
WHERE {
  ?x ex:P ?a .
  ?x ex:P ?y .
  ?b ex:P ?y .
}
```

Fixing the middle edge (x,y) gives d(x) possible first edges and e(y) possible last edges, where d and e are subject and object degrees for that predicate. The choices are independent and can include the middle edge itself. Summing d(x)e(y) over the middle edges gives the count. The 4,339 answers sum to **9,728,704,402,469** compatible bindings. The workers compute scalar counts without enumerating those bindings.

The guard starts with the sum of d(x)². Each middle edge then needs only the correction d(x)(e(y)−1). A degree-one object has zero correction. Uniform degrees or complete blocks can also certify a group's contribution without looking up the individual inverse positions. The packed variants keep these decisions and change the cost of finding the remaining information.

## What work disappeared?

The earlier [scan and guard trace](data/prior.csv) shows the effect of factoring the count. The four fresh [packed traces](data/trace.csv) use the same guarded kernel as the control. Columns give bytes per pass, excluding 1,932,656 catalog bytes common to each pass. Tile probes are a separate modeled count of accesses to temporary degree data.

| Trial and arm | Inverse fields | Distinct payload span | Payload fetch tally | Degree tile probes in bytes |
|---|---:|---:|---:|---:|
| Earlier scan | 937,257,820 | 3,663,469,896 | 18,134,511,072 | 9,076,441,376 |
| Earlier guard | 595,727,113 | 3,074,317,352 | 17,455,025,952 | 6,247,739,416 |
| Fresh guard | 595,727,113 | 3,074,317,352 | 17,455,025,952 | 6,247,739,416 |
| Stream | 595,727,113 | 3,074,317,352 | 3,534,495,448 | 6,247,739,416 |
| Anchors | 595,727,113 | 2,939,179,760 | 16,214,311,216 | 6,247,739,416 |
| Joint | 595,727,113 | 2,939,179,760 | 3,399,415,792 | 6,247,739,416 |

* **Stream** retains packed subject, posting-end and histogram words across successive requests. It leaves the covered word span unchanged.
* **Anchors** uses sampled positions already stored in the image to jump over runs of singleton objects. It removes 140,639,347 histogram values. Its charge includes 935,875 distinct auxiliary words and 944,414 auxiliary fetches.
* **Joint** combines the changes. The anchors save 1,240,714,736 modeled fetch bytes on the scalar path and only 135,079,656 on the streaming path. The two savings overlap by 1,105,635,080 bytes. Adding their separate effects would overstate the reduction.

The guard alone already removes 36.44% of the scan's inverse field lookups. All four fresh arms still read 168,485,295 inverse words and have identical tile-probe counts. Joint lowers the modeled fetch tally for every selected predicate. Its span shrinks on 1,943 predicates and ties on 2,396. These are source-level counts under a stated reuse model. They measure neither hardware traffic nor elapsed time.

## What happened on the clock?

Four fresh processes ran in guard, joint, joint, guard order. Each ran the full selected set twice, with work counters off. The image had been hashed. Cache state was uncontrolled. Each pair compares corresponding pass positions in one leg. The two passes within a process share a mapping.

| Leg and position | Guard pass (s) | Joint pass (s) | Joint − guard (ms) | Faster frames | Ties | Slower frames |
|---|---:|---:|---:|---:|---:|---:|
| 0 first | 28.052866 | 27.756177 | −296.688 | 4,009 | 2 | 328 |
| 0 repeat | 27.620189 | 27.410988 | −209.201 | 4,019 | 7 | 313 |
| 1 first | 28.079319 | 27.851037 | −228.282 | 4,033 | 0 | 306 |
| 1 repeat | 27.787177 | 27.518274 | −268.903 | 4,004 | 9 | 326 |

The combined decoder lowered both the sum of kernel times and the whole-pass time at all four positions. The [clock ledger](data/clocks.csv) separates frame kernels from other pass work and process overhead. Across the four passes per arm, kernel sums decreased by 1.001919374 s, total passes by 1.003074125 s and external process times by 1.018438208 s. These clocks are nested. Adding the savings would count the same work repeatedly.

[Nearest-rank frame percentiles](data/timing.csv) count each predicate once per pass. Here are the first paired passes in leg 0.

| Arm | p50 (µs) | p95 (ms) | p99 (ms) | All kernels (s) |
|---|---:|---:|---:|---:|
| Guard | 26.250 | 2.481625 | 30.285541 | 28.042596 |
| Joint | 17.833 | 1.620958 | 25.345041 | 27.746904 |

## Why the median and total disagree

The table sums kernel times over four paired positions. Predicates and input rows count once. Let n be the number of triples and g the number of distinct objects in a predicate. The first three groups partition by g/n. The last two partition the same inputs by size.

| Group | Predicates | Input rows | Guard (s) | Joint (s) | Change |
|---|---:|---:|---:|---:|---:|
| g/n ≤ 0.25 | 105 | 608,320,867 | 92.282 | 97.507 | +5.66% |
| 0.25 < g/n < 0.90 | 420 | 27,672,275 | 2.076 | 2.026 | −2.43% |
| g/n ≥ 0.90 | 3,814 | 301,264,678 | 17.156 | 10.981 | −36.00% |
| n ≥ 1 million | 77 | 831,558,384 | 105.441 | 106.425 | +0.93% |
| n < 1 million | 4,262 | 105,699,436 | 6.073 | 4.088 | −32.70% |
| All | 4,339 | 937,257,820 | 111.515 | 110.513 | −0.90% |

The high-g/n group contains 99.33% of the skipped singleton columns. It still looks up inverse positions for 2.22% of its triples. The low-g/n group looks them up for 94.71%. This distribution helps explain where the opportunity lies. Determining the separate runtime effects of the decoder and the jumps would require timing the two individual arms.

Of 17,356 paired frame observations, 1,273 got slower. The [gross savings](data/cohorts.csv) of 7.948783893 s were offset by 6.946864519 s of gross losses. [148 predicates](data/recurrence.csv) slowed down at every position. The [two largest regressions](data/largest.csv) added 4.857945124 s and 1.842460082 s. Both slowed down four times. The joint path skipped just 632 singleton columns across their 387,074,945 triples.

These results support a follow-up test of a layout-based choice between the two decoders on a separate workload. They do not establish a generally faster policy. This is one kernel on one machine with four correlated pairings. It supplies no controlled cold-cache measurement, estimate of query-result reuse, HTTP or embedded-engine latency, throughput for a query corpus, ingestion result or competitor comparison.
