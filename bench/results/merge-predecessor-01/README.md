# Did the previous query change the cost of the next one?

In a [three-query experiment on 101,277,080 synthetic triples](../merge-request-01/README.md), the storage reader declined to filter blocks on `feature7`. The original comparisons recorded a **7.13–15.46% slowdown** when filtering was requested. The immediate predecessor helps explain why attributing that entire slowdown to the refusal would be misleading.

* After `types4`, the request for filtering lost all 30 matched comparisons on `feature7`. The geometric mean time ratio was **1.312**.
* After `types3`, it lost 15 of 30. The ratio was **1.000**.
* In the first workload call of a process, it lost 6 of 12. The ratio was **1.032**. The two builds with the policy omitted also varied substantially in this small stratum.

This is a **post hoc analysis of the same observations**. We examined the previous request after seeing the timing regressions. The previous study also split the first pass by whether `types4` had run earlier. Here we require immediate adjacency and include the second pass. The original comparison remains the primary result. No new data were collected.

![Matched times by interface and immediate predecessor. Every feature7 comparison following types4 is slower under fence. The no-merge query types3 usually improves following types4.](history.svg)

## What the numbers mean

F requests the fence filter on a predicate–subject–object merge. O explicitly disables it in the same executable. S is stock. U is the candidate with no request. An F/O ratio below one means faster under F. Separate diagnostics observed admitted filtering on `types4`, refusals on `feature7` and no merge on `types3`. The timed requests had no route instrumentation.

| API | F/O on the preceding types4 | F/O on the following feature7 | F/O on both requests | Slower pairs |
|---|---:|---:|---:|---:|
| Rust IDs | 0.9761 | 1.2659 | 0.9909 | 4/10 |
| Rust owned terms | 0.9767 | 1.3346 | 0.9953 | 3/10 |
| HTTP | 0.9729 | 1.3355 | 0.9925 | 2/10 |

Each row uses the same ten windows for all three columns. For a window, add both API durations under F, divide by their sum under O and take the geometric mean of matched ratios. This retains the cost of the second request. Across all 30 windows it consumed 159.728 of the 229.724 milliseconds saved on the first, or **69.5%**. These totals weight the three interfaces by their observed durations and have no assumed production mix. The six windows that cross a pass boundary had a combined ratio of **1.00285**, slightly slower under F. The [replay tables](RESULTS.md) retain all 30 windows, reversals, controls and individual joint losses.

For an alternative measure without overlapping windows, sum all six calls in each process once. The resulting F/O ratios were 0.9832 for IDs, 0.9856 for owned terms and 0.9874 for HTTP. These are API times. Rust stops after collecting IDs or owned terms. HTTP includes the full response. Startup and teardown are excluded.

## Chronology and limitations

One Mac ran workers serially with one Rayon thread per worker. Each API and arm had a fresh worker in each of 12 blocks. A worker ran one permutation twice on the same snapshot. For example, 7–3–4 followed by 7–3–4 contributes a first workload call and one 4 → 7 window across passes. HTTP workers had a startup count. There was no cold-cache guarantee. No predecessor is taken from another worker.

The 30 observations per directed transition involve 18 matched worker pairs in nine API-specific mirrored block pairs. Repeated requests share process state. All 24 within-pass and all six cross-pass comparisons on 7 after 4 were slower under F. Both launch orders lost 15 of 15. Query permutations, run sequence and earlier requests can still vary together, and adjacent windows overlap. These counts are descriptive. They cannot establish independent replications or population error bounds.

The [matched-position breakdown](RESULTS.md#matched-positions-for-feature7) compares 7 after 4 with 7 after 3 at the same ordinal and interface across different blocks. The latency ratio was 0.731 for S, 0.729 for U, 0.753 for O and 0.988 for F. This pattern suggests a benefit to O after 4. The no-merge query 3 ran faster after 4 under F in 28 of 30 comparisons. The sign depends on the next query.

One possibility is that the ordinary scan warms blocks later needed by 7, while filtering preserves other blocks useful to 3. The timing records contain no block-cache measurements. Since policy was fixed for a worker, previous and current policy changed together. Separating direct cost from carry-over would require varying these choices independently on the same read view. These results alone support no change to the default.

## Offline replay

Run from the repository root with CPython 3.12 or 3.14. The first command verifies the source experiment, including independent answer checks. The second verifies this panel and exercises rejection cases.

```sh
python3.12 -IBS -Werror bench/results/merge-request-01/verify.py --tests
python3.12 -IBS -Werror bench/results/merge-predecessor-01/verify.py --tests
```

The [panel verifier](verify.py) binds the sibling [ordered calls](../merge-request-01/calls.tsv), [paired observations](../merge-request-01/pairs.tsv) and [audit report](../merge-request-01/evidence/report.json) by SHA-256. It verifies the 168-worker schedule, response commitments, diagnostic routes, credit and pairing of all 864 timed calls, and all 1,296 original comparisons. It regenerates the chart and tables in memory. Rejection tests cover paths, links, changed data, chronology, missing calls, answer drift, route mismatches and reversed losses. It does not launch workers or parse RDF bodies.
