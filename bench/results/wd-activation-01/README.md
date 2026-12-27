# WDBench reachability activation

**All ten selected queries produced eligible reachability batches under each policy and interface.** Six executing policies showed traversal work on all ten, including one query whose answer could never be verified in this run. The observer measured candidate demand and left evaluation to the usual path. None of the 154 records reported a fallback.

This is an instrumented pass over ten historical candidates from the 2,658-query corpus. It is separate from the uninstrumented direction comparison. No event tape, traversal oracle or query latency accompanies these records. This sample cannot estimate the overall activation frequency, the speedup of a timing pass or an offline competitive ratio.

## Outcomes

The embedded Rust worker (`ids`) and the HTTP worker each ran seven sweeps of the same ordered ten WDBench cases. Each sweep has ten eligible batches and one additional `fixed` rejection on `c2rpqs/125`. That rejection retains 257 input rows and no traversal events. Its fixed endpoint prevented this two-column operation. An eligibility rejection and a fallback after admission are separate outcomes.

Of 140 assignments, 126 yielded complete typed matches under the isolated blank-node protocol. Nine distinct cases matched in every sweep, including the valid empty answer for `c2rpqs/124`. The remaining 14 assignments were all `c2rpqs/143`.

* The two observer attempts timed out. The HTTP sample reported status 503.
* Six embedded attempts reported 709,993 rows, above the 100,000-row cap. Six HTTP attempts reached the 32 MiB response cap and aborted. A new HTTP worker handled the remaining four requests in each affected sweep.
* These 12 incomplete executing attempts have recorded CRJ work. No incomplete assignment contributes a verified answer. All 14 sweep processes returned success because the runner recorded the assigned outcomes. There were no malformed traces or recorded out-of-memory kills.

## Sensitivity to the incomplete case

Each sweep has 27,227,058 eligible input rows and 416,443 distinct endpoint pairs counted within batches. The incomplete case contributes 413,014 pairs. With it included, heuristic made fewer traversal events than forward. With it excluded, forward made fewer. Heuristic also issued 41,740 degree-count calls including this case and 848 without it.

The two interfaces agree exactly on all non-clock batch fields. The work columns below therefore show counts **per interface**. The four share columns give the percentage of instrumented internal nanoseconds outside probe intervals. They are calculated from sums. A dash means there is no measured traversal denominator.

| Policy | Events, all | Edges, all | Events, nine | Edges, nine | Rust %, all | HTTP %, all | Rust %, nine | HTTP %, nine |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| observe | 0 | 0 | 0 | 0 | — | — | — | — |
| forward | 685798 | 388321 | 19408 | 11186 | 34.40 | 37.65 | 11.52 | 11.76 |
| reverse | 16727432 | 8757473 | 10715124 | 5697998 | 63.65 | 62.95 | 64.27 | 63.87 |
| heuristic | 607655 | 340681 | 25593 | 14525 | 29.64 | 29.43 | 10.25 | 9.85 |
| independent | 16763884 | 10849924 | 289444 | 183784 | 26.50 | 27.33 | 14.22 | 13.54 |
| paired | 668034 | 414635 | 19780 | 11290 | 30.74 | 32.43 | 7.64 | 8.75 |
| meeting | 666578 | 413589 | 19420 | 11067 | 32.05 | 33.83 | 9.20 | 10.24 |

On the nine matches, meeting reported 19,420 events and 11,067 edges, compared with 19,408 events and 11,186 edges for forward. The ranking changes with the unit of work. An edge count alone misses end-of-list probes, degree counts, scheduling and other execution costs.

## Read or reproduce

The [query table](tables/queries.tsv) retains all 140 outcomes. The [batch table](tables/batches.tsv) gives every retained batch counter and flag, including the 14 fixed rejections. The [totals](tables/totals.tsv) provide the full panel, the nine cases excluding `/143` and `/143` alone for every policy and mode. These scopes overlap. [Worker segments](tables/workers.tsv) and [page observations](tables/pages.tsv) provide separate resource evidence.

Run offline with Python 3.11 or later and its standard library. Verify the manifest with an independent release digest first. The SHA-256 of [the redacted ledger](observations.jsonl) is `64138c552c81c9f6921bc74c04d3cf7c30bd21594c97d4b8b24d54f9fc78d01b`.

```sh
shasum -a 256 -c SHA256SUMS
python3 -IB -W error replay.py
python3 -IB -W error test_replay.py -v
python3 -IB replay.py --view totals
python3 -IB replay.py --export fresh-tables
diff -ru tables fresh-tables
```

The export destination must be new. Replay checks the assignment order, terminal outcomes, controls, independent worker segments, batch shapes and agreement of the two interfaces on non-clock fields. It recreates all five tables byte for byte. The [measurement notes](MEASUREMENT.md) define each unit and the limits of the evidence.

The private exporter checked the 131-file inventory, launch receipts and the producer's per-worker summaries. It compared complete typed results across all policies and interfaces before redaction. The public archive omits original queries, operands, answer material and fingerprints, machine identification and launch paths. It can reproduce the arithmetic and validate the projected assignments. It cannot independently establish the graph contents or regrade the answers.
