# One avoidable memory refusal among six repeated-endpoint SELECTs

The [registered screen](diagonal.md) retained all six qualifying
original bodies out of 681 multiple-pattern WDBench cases.
Three have historical empty bags, one has an independent HDT
size of zero and two have independently verified counts above
the row cap. The zero size determines the complete empty bag
when the projected variable set is supplied by the query.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    P[Mandatory repeated endpoint] --> M[Ordinary or minimal execution]
    M --> L[Memory limit on one empty query]
  end
  subgraph After
    P --> E[Inspect the shortest applicable predicate slice]
    E -->|No self-loop| Z[Emit empty SELECT with its complete projected header]
    E -->|Possible witness| J[Evaluate unchanged query]
    J --> R[Retain both oversized results]
  end
```

## Native results

Every scheduled attempt ran. The [native report](../../bench/results/wd-diagonal/report.json)
keeps all 24 statuses and separates verified empty bags from
length-only checks. Use the same offline four-order graph and
the pinned worker `02309a293e3cb770042326ea66431a370a9707e8`.
Each attempt used one fresh embedded ID process with 1 GiB of
query reservations, a 64 MiB cache and a ten-second query
limit. The operating system file cache remained shared.

| Setting | Verified empty bags | Oversized lengths matched | Memory limits | Rows inspected by the extra rule |
| --- | ---: | ---: | ---: | ---: |
| Off | 3 | 2 | 1 | 0 |
| Minimal | 3 | 2 | 1 | 0 |
| Loop | 4 | 2 | 0 | 25,950,768 |
| Loop with guards | 4 | 2 | 0 | 25,950,768 |

Both loop modes recovered the same single case. It had also
hit the memory limit under both ordinary and minimal settings
in this run. The loop check counted one predicate slice,
loaded and inspected all 2,807,145 rows and found no equal
endpoints. Both empty answers match the independent zero
length, projected variable names and canonical empty bag.
A start with a matching subject and object would only have
identified a candidate for further evaluation.

For the recovered query each extra scan reserved a peak of
98,328 bytes. Its sampled process RSS reached 1,102,594,048
bytes for loop and 1,102,528,512 bytes for loop with guards.
The two unsuccessful controls both reported zero reserved
peak and zero reservation refusals in their ledgers. A
`memory_limit` status does not by itself establish an attempted
reservation. A preflight can stop before any charge. We make
no causal memory or latency comparison from these samples.

## Cost on the five controls

Per loop mode the three already successful historical empties
required another 22,523,087 row checks. On the two oversized
controls a total of 622,592 rows were loaded and 620,536
examined before the first viable candidate in each query.
Those two queries retained their prior delivery barrier.
Neither the length comparison nor this local recovery changes
the historical scores. Neither mode issued companion seeks
on this panel. These data provide no evidence of an advantage
for enabling the extra guards.

Both repetitions of the [disk fixture](../../bench/results/wd-diagonal/fixture.json)
matched all 64 explicit typed bags, including duplicates,
blank witnesses and unbound variables. Rebuild and replay
according to the [protocol](diagonal.md). Two reductions using
distinct Python hash seeds reproduced the same native report.
The public checks reconstruct all generated expectations and
verify that the three evidence groups add to the full panel.

```sh
python3 -B -m unittest docs.vldb.test_diagonal_selection docs.vldb.test_diagonal_results
```
