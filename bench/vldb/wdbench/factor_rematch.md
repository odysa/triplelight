# Follow-up on three skipped SELECTs and three incomplete COUNT panels

This is a separate diagnostic on two disjoint cohorts. Keep
all [three window skips](factor_hdt_blank.md) and all
[25 original timeouts](factor_defer_verified.md) in the
earlier reports. No later answer alters the 752-trial score
or the historical WDBench result.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[Three original blank-node SELECTs] --> B[No time to start]
        C[47 derived counts times 16 controls] --> D[25 timeouts among three counts]
    end
    subgraph After
        E[454 product assignments] --> F{Every request attempted}
        F -->|no| G[Retain 51 unopened requests]
        F -->|yes| H[Three blank-node SELECT controls]
        H --> I[Three full 16-control panels]
        H --> J[Independent HDT bag comparison]
        I --> K[Independent HDT exact counts]
        I --> L[Compare 23 earlier completions]
    end
```

## Registration

Freeze the [sequence](../../results/optional-rematch/schedule.json)
before opening the store. Validate the complete earlier archive
against the published SHA-256 of its report, every raw file,
each assignment, every replayed record and the total number
of starts. The independent answers are used at scoring only.
The public receipt hashes assignments in their original order.
It contains no graph terms or query text.

First require the closed schedule and all 454 receipt headers
from the separate [product trial](../../../docs/vldb/terminal-product.md).
A primary timeout, refusal or mismatch counts as an attempt.
A pressure stop that prevents a primary launch propagates
through both later cohorts. Preserve every skipped assignment
and perform no further graph open in this case.

If that guard passes, apply the original blank-node schedule
and all its [limits and comparison rules](factor_hdt_blank.md).
Reserve more than 450 seconds before starting any of the
three. Compare the full typed bags up to a consistent renaming
of blank nodes, requiring both the isolated-label algorithm
and the independent exhaustive permutation check to succeed.

Select every derived count with a timeout under any of the 16
matched policies in the original run. All three affected
counts came from the earlier native-length tier. Keep their
whole panels in source order. Rotate the controls by the
zero-based index of the query in this subset. This includes
25 timed-out assignments and 23 completed ones. The selection
depends on previous outcomes. It cannot estimate the incidence
of timeouts on a fresh workload.

Use the original `09689f67fdbb7281f0d06e391067beb90e9215e9`
embedded worker and the same source and consumer switches.
Give these scalar requests a 10 second query limit and the
earlier 2 second grace. Preserve the 60 second startup limit,
128 MiB query budget, 64 MiB cache, 64 MiB scratch cap and
all earlier pressure guards. Record the remaining requests
as skipped once fewer than 15 GiB plus scratch remain or the
cutoff is within 90 seconds. A skipped blank-node cohort can
leave enough time for scalar attempts under their own guard.

Start a fresh process per query. Use one low-priority worker
with a shared operating-system file cache. Apply the same
telemetry and snapshot checks as in the 752-trial report.
Preserve unconfirmed traces, missing memory readings, invalid
answers, failures and skips. Compare completed scalar answers
with the independent HDT counts after capture. Separately
compare earlier completions for source, logical probe and
physical projection stability. A matching number alone cannot
establish a matched source. There is no elapsed-time claim.

## Reproduction

Use the earlier private archive as `EARLIER`, the independent
HDT archive as `HDT` and the 454-trial private directory as
`PRIMARY`. Keep the original worker for the two supplements
in `WORKER`. Use `STOP` in UTC as `YYYY-MM-DDTHH:MM:SS`. All
live requests must share one dedicated read-only store window
with the primary trial in the specified order.

```sh
B=bench/vldb/wdbench
R=bench/results/vldb-wave75
P=bench/results/optional-rematch
S="$B/factor_rematch.py"
python3 -B -m unittest discover -s "$B" -p test_factor_rematch.py
python3 -B "$S" register "$CHECKOUT" "$R" "$EARLIER" "$OUT/schedule.json"
cmp "$P/schedule.json" "$OUT/schedule.json"
nice -n 10 python3 -B "$S" capture "$CHECKOUT" "$R" "$EARLIER" "$OUT/schedule.json" \
    --primary "$PRIMARY" --worker "$WORKER" --store "$STORE" \
    --private "$OUT/private" --stop "$STOP"
python3 -B "$S" reduce "$CHECKOUT" "$R" "$EARLIER" "$OUT/report.json" \
    --primary "$PRIMARY" --hdt "$HDT" --private "$OUT/private"
```
