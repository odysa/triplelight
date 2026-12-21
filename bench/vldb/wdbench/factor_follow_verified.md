# Independent checks of speculative OPTIONAL degree reads

The [previous diagnostic](factor_verified.md) found a common
loss against direct counting. The ordered `joined` mode issued
more probes on 43 of 77 primary cases and 10 of 11 supplemental
cases. Primary total probes fell by 5.5 percent. Supplemental
total probes rose by 21.9 percent. This follow-up tests whether
the [point-read rule](factor_follow.md) changes those losses.
These queries have informed the design and remain diagnostic.

## Evidence before and after

```mermaid
flowchart LR
    subgraph Before
        A[Complete Jena SELECT lengths] --> B[Rotated direct and joined controls]
        B --> C[Losses and wins by group]
    end
    subgraph After
        D[Same independent lengths] --> E[Fresh direct, joined and follow]
        E --> F[Verify typed scalar and budget]
        F --> G[Match seeks and counts exactly]
        G --> H[Paired losses and transitions by group]
    end
```

## Frozen protocol

Keep the two groups in the [original assignment](factor_verified.md).
The 77 primary inputs have independently matched typed SELECT bags
with 159,010 rows in total. The 11 supplemental inputs have complete
Jena SELECT lengths totaling 284,565 rows. Blank node labels prevented
full bag comparisons there. These lengths establish the expected
cardinality only. Each COUNT mirror keeps the entire query body.

The [registration](../../results/optional-follow-verified/schedule.json)
fixes 264 requests. Keep the original ascending rank order. Split
zero-based ranks by residue modulo three, preserving increasing
order within a partition. Rotate direct, joined and follow left
by the partition number. The resulting partition sizes are 30,
29 and 29. Every arm sees every input once. Start each arm and
partition with a new process. Preserve any failure and continue
at the next request without replacement. The fixed schedule digest
is `93b5662cb46dd2dce7a401de96b8deb66d6b6f29a6cd7e406bdc8fc86d17a32b`.
The registration file SHA-256 is
`275d5425ef60349855e3251bf6819d4551230ea98c9afd851116dbc6732e7d83`.

Use the earlier one-worker, one-thread, read-only protocol, with
a 64 MiB cache, 128 MiB query budget, 64 MiB scratch monitor,
three-second engine limit and two seconds of grace. Preserve
every unstarted assignment if the 15 GiB free-space guard plus
scratch or the 90-second window guard triggers. Record no public
timings. Retain private scalar results, traces and ledgers for
independent replay. Check the full typed integer response, all
recorded memory ledgers and the exact assignment hash. The public
record includes aggregate counters and digests only.

Compare available traced, successful pairs against each comparator
and count unavailable comparisons separately. On complete triples
require the exact seek and count equalities and the [direct bound](factor_follow.md).
For joined bases, check every point read has a possible earlier
alignment and the probe increase stays within the ordered bound.
For single bases, check misses are paid from issued credits and
saved seeks. Keep cases without an active intersection. Report
losses even when an aggregate improves. Retain the earlier
four-arm study, including the four exception timeouts, separately.
There is no new exception arm here.

## Reproduction

Build the ID worker with revision
`b5abbe41f6eb871dcf5391640e591e7d81d79e49` following the
[original recipe](factor_verified.md). At the evidence revision
use the same pinned queries, four-order graph, private empty
output directory and UTC window. First verify the new registration.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-follow-verified
R=bench/results/vldb-wave75
python3 -B "$B/factor_follow_verified.py" register "$QUERIES" "$R" "$OUT/schedule.json"
cmp "$P/schedule.json" "$OUT/schedule.json"
nice -n 10 python3 -B "$B/factor_follow_verified.py" capture "$QUERIES" "$R" "$OUT/schedule.json" \
  --worker "$WORKER" --store "$STORE" --private "$OUT/private" --stop "$STOP"
python3 -B "$B/factor_follow_verified.py" reduce "$QUERIES" "$R" "$OUT/report.json" --private "$OUT/private"
python3 -B -m unittest discover -s "$B" -p test_factor_follow_verified.py
```

The same private files reproduce the aggregate report byte for
byte. New captures can have different outcomes and archive hashes.
The original SELECT completion rates are unchanged.

## Outcomes

All [264 requests](../../results/optional-follow-verified/report.json)
returned the expected typed integer. The original 77 matched bags
and the 11 independently known lengths remain separate. Every
request produced a trace and a valid reservation report.
Point reads activated on 56 primary and all 11 supplemental
inputs. Nine primary inputs had no active intersection.

| Group | Direct probes | Ordered probes | Point-read probes | Point hits | Point misses |
| --- | ---: | ---: | ---: | ---: | ---: |
| Primary 77 | 2,843,939 | 2,687,614 | 2,650,148 | 71,562 | 34,096 |
| Supplemental 11 | 1,675,869 | 2,043,061 | 1,714,984 | 443,856 | 115,779 |

The point reads saved exactly one seek per hit and paid one
extra count per miss. Against ordered execution the resulting
totals fell by 1.39 percent and 16.06 percent. Against direct
execution, primary probes fell by 6.81 percent in aggregate
while supplemental probes rose by 2.33 percent.

| Candidate and control | Primary fewer / tied / more | Supplemental fewer / tied / more |
| --- | ---: | ---: |
| Ordered vs direct | 13 / 21 / 43 | 1 / 0 / 10 |
| Point reads vs ordered | 40 / 21 / 16 | 10 / 0 / 1 |
| Point reads vs direct | 16 / 19 / 42 | 4 / 0 / 7 |

The original ordered schedule regressed on most primary cases
and ten of eleven supplemental cases. Point reads left 42 of
77 and seven of eleven worse than direct. Among the primary
cases, six ordered losses became wins, one loss became a tie,
three wins became losses and three ties became losses.
For supplemental cases three ordered losses became wins.

The primary reductions relative to ordered came from the 36
joined cases. They saved 45,026 probes. Multiple-posting and
single-posting cases paid 7,547 and 13 extra probes. All three
supplemental strata used fewer total probes than ordered.
No arm reported a memory refusal, flat rows or spills. Every
arm reported three materialized rows per request in aggregate.
The largest query reservation was 448 bytes direct and 640
bytes for either ordered schedule on the primary set. For the
supplemental set these figures were 288 and 400 bytes.

## Additional control audit

The [retrospective audit](../../results/optional-follow-verified/audit.json)
pairs all 88 inputs with the earlier four-mode experiment.
The direct and ordered controls reproduced every status,
abort indicator, response and typed digest, plan counter and
summarized memory field, despite different worker partitions.
The digests cover those fields keyed by request hash.

As a sensitivity check after seeing the data, remove the case
with the largest direct probe count from each group. Resolve
ties by the earlier rank. The omitted cases accounted for 54.95
and 44.58 percent of their respective direct totals. Primary
point reads still used 14.64 percent fewer probes than direct.
Supplemental point reads still used 1.53 percent more.
The largest per-input point-to-direct ratios were 1.500 and
1.139. The primary ratios omit one zero denominator, which
remains in the totals and tie counts. These are logical work
measurements. They neither establish a speedup nor alter
explicit answer completion.

With both private captures retained, reproduce the additional
audit using the same paths as above. `PREVIOUS` names the
private directory of the earlier four-mode capture.

```sh
python3 -B "$B/factor_follow_audit.py" "$QUERIES" "$R" \
  "$PREVIOUS" "$OUT/private" "$OUT/audit.json"
cmp "$P/audit.json" "$OUT/audit.json"
```
