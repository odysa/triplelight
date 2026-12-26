# Repricing an unchanged CRJ schedule

Use the [subset collector](subset.md) after timing, once per strategy
and result protocol. These commands run offline from a full checkout.
The first two use only public receipts and small synthetic graphs.

```sh
python3 -B -m bench.vldb.crj.prefixes.prices history
python3 -B -m unittest bench.vldb.crj.prefixes.test_prices
python3 -B -m bench.vldb.crj.prefixes.prices check "$OUT" --private "$OUT.private/events.trace"
```

`history` joins 20 [prefix receipts](../../../results/crj-prefixes)
with 20 [cell cuts](../../../results/crj-posting-oracle/wdbench.jsonl)
and 60 [mixed-price cuts](../../../results/crj-posting-oracle/mixed/wdbench.jsonl).
It checks pinned bytes, schedule counts, case identity, ordered demand
and event digests, exact cut status and arithmetic. This mode does not
inspect the private graph or reproduce a flow. The two additional JSONL
files total 83,039 bytes. The tests run under existing prefix test discovery.

`check` first runs the complete [W2 audit](subset.py) with mandatory
private bytes. The sanitized trace signature covers plans, batches,
handoffs and optional physical stages. The separate tape digest covers
one newline-terminated v1 event record. For exact historical matches,
the checker rereads the bounded record, recomputes the ordered demand
digest and reconstructs distinct cells from the events. The demand
digest covers path flags and ordered distinct pairs. It omits input
multiplicities, query text and answers. In both strategies, cases 125
and 132 have identical tapes yet different input row counts and typed
bags of 209 and 198 rows. Each remains a separate request.

A lookup uses the registered case on the pinned graph and its own
strategy. Paired prices use endpoint arrival or exhaustion. Meeting
prices additionally admit compatible positive interior arrivals. Both
charge both steps of each unresolved round. A graph with one demand
s to t, edges s to v to t and n extra dead neighbors on each side
illustrates why the denominators differ. Put v first in both postings.
Meeting costs two events. The paired schedule costs 2(n+3) against
its own optimum of n+3. Using the meeting denominator would give an
unbounded ratio.

A cell is the triple of role, current vertex and previous neighbor.
Each role-root retains its own BFS queue. An end retires the current
vertex and resets the previous neighbor, including on an empty list.
The hypothetical cache pays once per distinct cell **within a request**.
It preserves every delivery, demand and round. The checker compares
the reconstructed counts with the archived `memo` schedule. It makes no
claim about actual cache hits, physical reads, elapsed time or a different
scheduler. See the [posting model](../../../../docs/crj-posting-oracle.md)
and [price analysis](../corpus_price_range.py).

## Reading the report

The following figures are historical sums of costs and exact optima.
Each price uses its own cut. The mixed numerator charges one per event
and four per distinct cell.

| Historical requests | Events | Distinct cells | Mixed |
| --- | ---: | ---: | ---: |
| Paired, all ten | 668034 / 410929 | 218097 / 38149 | 1540422 / 652060 |
| Meeting, all ten | 666578 / 409593 | 217989 / 38149 | 1538534 / 650838 |
| Paired, excluding 143 | 19780 / 12179 | 2681 / 1359 | 30504 / 20081 |
| Meeting, excluding 143 | 19420 / 11835 | 2680 / 1359 | 30140 / 19785 |

For a fixed cohort and unchanged schedule, `worst_common_price_ratio`
is exact over nonnegative prices common to all requests, with at least
one positive price. Every feasible mixed purchase costs at least the
weighted sum of the separate event and cell optima. The schedule's
mixed ratio is therefore at most the larger pure ratio. Charging only
the worse component attains it. This explains why the nine-request
subset stays below two at every such price, while the full panel exceeds
five for cells alone. These are finite observations under fixed search
orders. The two-event competitive proof applies to the event objective.

In `check`, `counterfactual.full_panel` requires all ten exact matches.
`matched` includes completed operator transcripts even after a result
cap. `matched_with_verified_answer` additionally requires the complete
typed HDT bag. Keep all dispositions, including ineligible batches,
fallbacks, anchor work and omitted records. They receive no price.
A changed tape requires a new graph replay and matching posting cuts.
A prefix cut alone cannot authorize any posting denominator.

The private pass holds at most one matched record of at most 128 MiB
in serialized form at a time. Decoded JSON, cursor state and the cell
dictionary take additional memory proportional to record size. Keep the
stream private. Digests bind trusted collection artifacts and cannot
authenticate a fabricated run or reconstruct the upstream join.
