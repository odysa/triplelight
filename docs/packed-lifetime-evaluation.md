# When to release a resident compressed interval

Giving a single resident slot its exact charge only while it holds
data changes the [static result](packed-core-evaluation.md). At a
32 KiB ceiling the registered one-slot schedule saves **at least
590,454 source bytes with at most 219 grouped reads**. Holding the
whole 32 KiB permanently cannot meet the original 220-call budget in
this comparison.

At 128 KiB, six disjoint lifetimes save at least **1,250,085 B**
under that strict call budget. This is within 3,447 B of an
optimistic upper bound allowing arbitrary contiguous placements.
The maximum simultaneous slot debit in this witness is 110,051 B.
The sum across its six independent reservations is 351,982 B.
The payload saving amounts to at least 6.37% of the upper estimate
of 19,612,484 source bytes. This percentage excludes target reads,
discovery and unrelated operators.

These are offline bounds for the [registered](packed-lifetime-protocol.md)
stream of 170 complete mandatory group scans on the immutable
1,253,567,798-triple geometry. The optimizer knows which sources
will repeat and when. No production reader, active store, HTTP
request or timing comparison is involved. The result measures
opportunity under the assumed physical plan.

## One-slot model

```mermaid
flowchart LR
    subgraph Before
        A[Charge slot before workload] --> B[Reduce every owner's grouping budget]
        B --> C[Release after workload]
    end
    subgraph Scheduled
        D[Idle slot costs zero] --> E[Prepay exact bytes before first scan]
        E --> F[Copy checked frames during scan]
        F --> G[Serve hits and charge unrelated requests]
        G --> H[Refund after last use]
        H --> D
    end
```

The 30 repeated sources occupy 105 of the 170 request positions.
For every pair of occurrences of a key consider a lifetime from
the first through the second, inclusive. This gives 268 possible
lifetimes. A lifetime can serve intermediate occurrences of the same
key. All intervening requests see the reduced local balance. There
is no borrowing. Distinct selected lifetimes cannot share a request,
even at a boundary.

A fragment is a complete-frame prefix or suffix of the first
request's compulsory enclosing span `E`, including `E` itself.
Charge exact physical width plus the same modeled 176 B entry
allowance as the prior study. Every candidate fits in the designated
slot. The first scan acquires no benefit and pays before reading.
Each later scan of the same key can skip only the physical intersection
of the resident and its own demand. Boundary frames still need full
validation and row clipping. The [previous correctness requirements](packed-core-evaluation.md#correctness-and-uncertainty)
apply unchanged. Accounting assumes successful completed reads,
a single immutable generation and no extra copy buffers.

The guaranteed call price uses the full posting `U` and the smallest
affordable cap. Savings use only `E`. For each possible lifetime
and amount, the unaffected positions contribute their usual charge
under the new balance. The two uncovered residuals on each hit
contribute separate greedy counts. Prefix and suffix counts can be
read from forward and reverse segment boundaries, including with
different frame widths. Grouping cost as a function of held credit
is nondecreasing at each untouched position. The pricing program
locates changes by bisection and sums them across those positions.

## Ablations

The following table maximizes guaranteed payload savings in bytes
with a strict ceiling of 219 source reads in corpus order. A dash
means no schedule in that arm certifies the budget. The final column
is an upper bound for the arbitrary-interval model.

| Slot ceiling B | Prepaid | Epoch | Whole | Next | Actual | Upper bound |
|---:|---:|---:|---:|---:|---:|---:|
| 0 | — | — | — | — | — | — |
| 4,096 | 21,101 | 21,101 | 3,793 | 14,768 | 21,101 | 23,393 |
| 8,192 | 161,403 | 161,403 | 13,429 | 115,941 | 161,403 | 166,146 |
| 16,384 | 282,593 | 325,512 | 70,093 | 234,108 | 327,405 | 330,185 |
| 24,576 | — | 417,088 | 86,158 | 335,905 | 481,174 | 495,816 |
| 32,768 | — | 547,031 | 183,127 | 427,340 | 590,454 | 609,611 |
| 65,536 | — | 1,126,097 | 997,070 | 722,872 | 1,132,410 | 1,134,477 |
| 131,072 | — | 882,670 | 1,058,655 | 829,094 | 1,250,085 | 1,253,532 |
| 196,608 | — | 581,604 | 1,058,655 | 841,034 | 1,250,085 | 1,253,532 |
| 234,717 | — | — | 1,058,655 | 841,034 | 1,250,085 | 1,253,532 |

* Prepaid charges the ceiling at all times. At every tested ceiling
  from 24 KiB onward it cannot certify even 220 calls.
* Epoch charges the whole ceiling while occupied. It loses ground
  after 64 KiB. At 234,717 B it can certify 220 calls only by
  selecting no positive saving.
* Whole keeps an entire compulsory span. Next may choose a smaller
  prefix or suffix but has to end at the very next reuse.
* Actual allows any registered end, prepaying only the actual entry
  charge. It can keep an earlier solution when given a larger ceiling.
  The count tie at 220 increases the 128 KiB saving to 1,274,806 B.

Reversing the sequence changes the predicted gain. Actual at 32 KiB
then saves at least 621,255 B under 219 calls. At 128 KiB the reverse
schedule saves 1,285,724 B through eight lifetimes against a bound
of 1,294,466 B. The reversed control uses the same inputs and merits
no independent workload claim.

## Optimality and uncertainty

For a candidate interval spanning request positions `[i,j]`, let
`d` denote its signed change in calls, `v` its saved payload. Except
in Prepaid, differences are relative to the original no-slot plan.
In Prepaid the baseline already includes the ceiling at all positions.
Outside a selected lifetime neither charge nor savings from that
entry persist. Hence differences add exactly for disjoint lifetimes.

Let `F(j,r)` be the greatest certified saving at the first `j`
positions with overall projected call count `r`, starting from
the chosen baseline for the full workload. Each state either
omits position `j` or ends one lifetime there. Using one-based
positions gives the recurrence

```text
F(j,r) = max(F(j−1,r), max over [i,j],d,v of F(i−1,r−d)+v).
```

Induction covers every legal selection. More calls for no greater
saving cannot help a future extension. Future lifetimes can recover
at most the whole baseline, so the finite search may also discard
states beyond the call budget plus baseline. The tie order favors
fewer calls, then fewer lifetimes, then a smaller sum of entry
charges. This is resource-constrained weighted interval scheduling.
The additional work here derives the signed cost and two-sided
bounds for compressed intervals under the same live memory limit.

For the upper bound, allow any contiguous fragment inside the first
`E`. Partition possible entry charges into bins of at most 1,024 B.
At the cheap endpoint use the largest possible read cap and minimum
demand. These lower-bound the unaffected scans. On a hit, residuals
outside the first `E` are unavoidable. Another lower bound is the
remaining compulsory byte volume divided by the largest cap and
rounded up. Use the larger of those two bounds. At the expensive
endpoint allow removal of up to its payload limit on each later
overlap with `U`. The common fragment constraint can only reduce
these savings. Every realizable placement has one such relaxed
alternative with weakly lower call requirement and weakly higher
savings. Optimizing the same disjoint schedule over these offers
therefore bounds the unrestricted optimum from above.

This guarantee applies to a **terminal** call budget. The six selected
lifetimes at 128 KiB have signed call estimates of −1, −1, −4, +7,
+1 and −3 in order. The estimated cumulative cost temporarily exceeds
the baseline by two calls before the last lifetime. An online reader
cannot assume that later offset. Explicit history constraints,
prediction error, charge contention, copy traffic and cancellation
deserve separate tests.

## Evidence and regeneration

Source `255fc36c0e16960c57314ed92bb674f6b89ca35c` was published
before the transfer. A single low-priority Python 3.14.5 process on
shared arm64 Darwin used the same cached geometry evidence. The
corpus and reverse orders evaluated 69,906 and 69,926 candidate
fragments respectively, both below the two-million cap. The run
completed without a timeout.

The [archive](../bench/results/vldb-packed-source-fences/lifetimes.json.gz)
contains 102 deduplicated schedules of alternatives, including 71,667
signed offers after pruning. Endpoints encode relative order among
participating occurrences. No key, physical rank or corpus identifier
is required for replay. A backward optimizer checks all 120 cells
and both budgets against the original forward dynamic program.
The separate geometry check recovers legal endpoint spans from
their charged lengths and walks the original scans by reverse
grouping. It verified all 266 selected lifetimes across 38 feasible
Actual witnesses and their 4,552 billed request positions.

```sh
p=bench/vldb/wdbench
a=bench/results/vldb-packed-source-fences/lifetimes.json.gz
shasum -a 256 "$a"
python3 -B "$p/lifetime_replay.py" "$a" > lifetime-report.json
shasum -a 256 lifetime-report.json
python3 -B -m unittest discover -s "$p" -p 'test_lifetime*.py'
```

* Archive SHA-256 `5d68b89df824c57eb8956ed1840aa72813e15bc558063fa054d6ee5e6d057934`
* Report SHA-256 `1b01b62b524feebecd826cfb9444a273ed7a0b30b09256613865612dcf411ded`

For reconstruction from the [original inputs](../bench/results/wd-native-routing/README.md),
set `WDBENCH` and `WDSTORE` as documented there.

```sh
python3 -B "$p/lifetime_study.py" "$WDBENCH" "$WDSTORE" new-lifetimes.json.gz
python3 -B "$p/lifetime_check.py" "$WDBENCH" "$WDSTORE" new-lifetimes.json.gz
python3 -B "$p/lifetime_replay.py" new-lifetimes.json.gz > new-report.json
cmp lifetime-report.json new-report.json
```
