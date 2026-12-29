# When does a merge join benefit from skipping blocks?

Two queries each joined 44,000 products to their makers on a 101,277,080-triple graph. They had opposite outcomes. With clustered keys, a fence filter could omit **2,352 of 3,443 logical block visits**. Requesting it reduced measured query time by 1.96–2.75% across six API and pass combinations. With dispersed keys, the reader declined every batch. Requesting it increased query time by 7.13–15.46%. The data also show a timing shift on a query that used no merge at all.

These are three **derived synthetic controls** over generated scale-11 BI data. All 1,008 answers matched the independent generator oracle. The result leaves the policy opt-in. Nominal block savings and request costs alone cannot establish the benefit for a general workload.

![Paired elapsed time by Rust IDs, Rust owned and HTTP. The admitted case improves slightly, the declined case slows and the no-merge control shifts too.](modes.svg)

## What the experiment separates

A merge join already knows which products it needs. Sideways information passing (SIP) shares those sorted keys with the predicate–subject–object (PSO) reader before decoding a batch. The reader checks the upper keys of existing 256-row blocks. A block may contain relevant rows even if the previous block ends with the requested subject. A key equal to a fence therefore retains all continuing blocks through the first strictly greater fence. The merge still verifies each returned subject.

```mermaid
flowchart LR
    A[Ordered product keys] --> B{Merge eligible}
    B -->|No| C[Other execution path]
    B -->|Yes| D{Fence requested}
    D -->|Off| E[Ordinary positioned scan]
    D -->|On| F[Check directory before payload reads]
    F -->|Decline| E
    F -->|Admit| G[Read selected blocks]
    E --> H[Exact merge]
    G --> H
    H --> I[Group products and distinct makers by country]
    C --> I
```

The [earlier placement study](../merge-placement-01/README.md) varied synthetic block layouts. This experiment uses the existing fence reader on a much larger graph. Its [candidate patch](source/candidate.patch.gz) adds an explicit execution policy, an observation of the route taken by ordinary execution, and corresponding worker and server controls. One process used one setting for both passes. The study does not test switching settings between consecutive HTTP requests.

| Arm | Source | Setting | Comparison |
|---|---|---|---|
| S | Stock #795 | omitted | Release baseline before #797 |
| U | Candidate | omitted | U/S measures build and default-path drift |
| O | Candidate | `--merge-sip=off` | O/U measures explicit-off overhead |
| F | Candidate | `--merge-sip=fence` | F/O isolates requesting the filter in the same binary |

The launcher excluded ambient policy variables. O and F used the same executable per API. Only separate diagnostics enabled merge tracing. The figures below divide trial by control, so values above one are losses. Each value is a geometric mean of twelve matched blocks, followed by the number of slower trials in parentheses.

| API and pass | Admitted F/O | Declined F/O | No merge F/O | Admitted F/S |
|---|---:|---:|---:|---:|
| Rust IDs, first | 0.9777 (0) | 1.0713 (8) | 0.9886 (4) | 0.9710 (1) |
| Rust IDs, repeat | 0.9803 (1) | 1.1323 (9) | 0.9713 (2) | 0.9667 (1) |
| Rust owned, first | 0.9765 (1) | 1.0990 (7) | 0.9937 (6) | 0.9651 (0) |
| Rust owned, repeat | 0.9773 (2) | 1.1457 (9) | 0.9778 (3) | 0.9893 (3) |
| HTTP, first | 0.9725 (0) | 1.1520 (10) | 0.9913 (4) | 0.9693 (0) |
| HTTP, repeat | 0.9773 (3) | 1.1546 (8) | 0.9872 (4) | 0.9668 (1) |

* [types4](acquire/queries/types4.rq) reached one PSO merge with six accepted batches per traced F evaluation. The 1,091 selected visits include conservative boundary handling with 176 fence hits. F lost 7 of 72 comparisons against O. The matched median savings ranged from 6.410 to 8.876 ms.
* [feature7](acquire/queries/feature7.rq) reached one PSO merge with six declines. The modeled selection covered every block in each span. The reader reverted to the ordinary scan. F lost 51 of 72 comparisons, with one ratio as high as 1.553. Median extra time ranged from 0.672 to 3.888 ms. The relative loss is larger on this shorter query.
* [types3](acquire/queries/types3.rq) supplied only 33,000 rows. The 880,000-row producer range exceeded the merge threshold of twenty rows per input. Diagnostics saw zero merges. F/O still favored F in 49 of 72 comparisons. That warns against crediting every timing difference to skipped blocks.

The recorded U/S ratios on types4 ranged from 0.9898 to 1.0087. Repeat Rust owned lost 10 of 12 U/S comparisons. The [full results](RESULTS.md) retain all six contrasts, worst cases, p50, p95, p99, direction splits, throughput and resource measurements. For the mixed six-query worker lifetime, elapsed throughput for O and F respectively was 4.544 and 4.614 queries/s on IDs, 4.530 and 4.589 on owned, and 4.388 and 4.428 on HTTP. Across twelve timed starts per arm and API, the maximum process RSS for O and F lay between 374.05 and 377.77 MiB. Their summed user plus kernel CPU times per cell ranged from 15.354 to 15.656 seconds.

## Query order matters

An exploratory [first-pass split](RESULTS.md#did-types4-already-run) compares the other two queries before and after types4 in the same process. Each side contains three mirrored pairs per API.

| Query | Relative position | Rust IDs F/O | Rust owned F/O | HTTP F/O |
|---|---|---:|---:|---:|
| types3 | Before types4 | 1.0000 | 1.0058 | 1.0014 |
| types3 | After types4 | 0.9773 | 0.9818 | 0.9813 |
| feature7 | Before types4 | 1.0062 | 1.0211 | 1.0652 |
| feature7 | After types4 | 1.1406 | 1.1829 | 1.2459 |

The no-merge shift emerges mainly after the admitted query. The declined query also slows more in that order. A scan that skips pages could change what the next query finds cached. The experiment did not observe cache residency or isolate that mechanism. Ordering also changes the position of the query and the block in which it executes. In a separate sensitivity check, dividing the admitted F/O by the no-merge F/O yields 1.0093 for repeat Rust IDs and 0.9995 for repeat Rust owned. Neither control is an exact counterfactual.

A useful follow-up would independently vary the preceding query's policy and the current query's policy while holding their positions fixed. Include a worker with no predecessor and record cache and decode counters in separate diagnostics. That would distinguish the cost of a declined request from work left for the next query.

## Scope and verification

Earlier probes on the usual BI queries did not reach a PSO merge. Their [34 outcomes](evidence/prior.json) include six Q4 term or multiplicity failures. Those failures remain separate. These derived queries target specific routes and have no Jena references. They cannot establish prevalence, correctness for general SPARQL, or performance on official BSBM, WDBench, concurrent clients or cold OS caches.

One Mac boot ran 24 diagnostic workers and 144 timed workers. All 144 diagnostic and 864 timed workload calls passed, plus 56 separate HTTP startup counts. There were no timeouts, retries, replacement workers or missing slots. A blocked or failed worker would invalidate timing credit across the study. The two passes shared a process. Traces bracket the timed section and establish activation in diagnostic executions only.

```sh
python3.12 -IBS -Werror verify.py --tests
```

This offline replay checks the [call ledger](calls.tsv), [1,296 matched comparisons](pairs.tsv), [worker records](workers.tsv), exact ordered answers, route counts and figure. The [method and reproduction guide](METHOD.md) covers byte-exact source recovery, verification and a separate acquisition procedure. Nothing here changes the shipped engine.
