# Independent reference scope for two product panels

The [terminal](terminal-product.md) and [guarded](guarded-product.md)
arms derive COUNT queries from 333 distinct mandatory SELECTs.
The syntax rules and assignment orders were fixed separately.
The [reference registration](../../bench/results/wd-product-reference/registration.json)
was prepared after independent lengths became available and
before opening the native product panels. It changes neither
schedule. No native reply enters this registration.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[227 independent patterns] --> B[Exact native posting products]
        C[106 guarded products] --> D[Native lower bounds and one exact size]
        E[Older external lengths] --> F[25 exact scalar references]
    end
    subgraph After
        G[Independent subject scan] --> H[Reconcile lengths with older references]
        F --> H
        H --> I[330 independent COUNT checks]
        H --> J[3 unresolved scalar answers]
        B --> K[Check native witnesses against lengths]
        D --> K
        I --> K
        J --> L[Keep output barriers separate]
    end
```

## Evidence and width

The [subject scan](output_limits/subject.md) covered 329 of
these assignments and agreed on all 24 overlaps with the
earlier exact answers. Retain its own six-control check and
the two failed broader gates. The original ledgers and the
registration both retain earlier row thresholds separately.
The code checks every available witness using unbounded integer
arithmetic. An unequal exact input or a bound exceeding the
reference blocks the comparison. No branch reads an engine
result to choose a reference.

| Cohort | Cases | Prior exact only | Both | Scan only | Unresolved |
| --- | ---: | ---: | ---: | ---: | ---: |
| Independent patterns | 227 | 0 | 14 | 213 | 0 |
| Guarded stars | 106 | 1 | 10 | 92 | 3 |
| Total | 333 | 1 | 24 | 305 | 3 |

All 227 independent pattern products equal the scan lengths.
Nine are zero, five are positive within the 100,000-row cap,
211 exceed the cap while fitting a signed 64-bit integer, one
requires 64 unsigned bits and one requires 81 bits.

For guarded stars the one previously exact value is zero. All
102 other available independent lengths strictly exceed the
previous native lower bounds. Ten positive answers fit within
the row cap and 92 exceed it. The two largest need 75 and 93
bits. The corresponding lower bounds have bit lengths zero and
82. Here a zero lower bound says nothing about emptiness. Of the
66 guarded zero lower bounds, 53 correspond to lengths above the
cap, ten to smaller positive lengths, one to an empty input and
two to missing exact references.

## What the native comparison can establish

For the original replay retain the historical sources, the
registered arms, every timeout or refusal, and the width classes
computed from the original evidence. Separately recheck the same
private responses against this frozen reference table. Report
exact independent width classes, including both wide guarded
answers. An engine answer without an independent size remains
unverified by this comparison even if both arms agree.

Each product query asks for one exact xsd:integer. Its
multiplicity-aware [COUNT](https://www.w3.org/TR/sparql11-query/#defn_aggCount)
is checked against the independent length of the unmodified
SELECT bag. This scalar test cannot check the RDF cell contents
of that bag or deliver it. Among the 276 cases in the historical
joint memory-refusal stratum, 273 have an independently measured
length over 100,000. Two more have an independent threshold
witness. The final case has an above-cap native lower bound in
this ledger. These facts concern delivery of the original
SELECTs. No result here changes the 2,658 original assignments.

## Reproduction

Use the same hash-pinned WDBench checkout as the original
[scope census](terminal-product.md). The [registration
script](product_reference.py) reads previously published
evidence and the local query checkout. It needs no graph
or native worker.

```sh
python3 -B -m docs.vldb.product_reference "$CHECKOUT" "$OUT/registration.json"
cmp bench/results/wd-product-reference/registration.json "$OUT/registration.json"
python3 -B -m unittest docs.vldb.test_product_reference
```

## Rechecking the original captures

The [separate scorer](product_review.py) first reconstructs this
reference registration. It repeats the two original reductions
using only their historical references and requires byte-for-byte
agreement with both original reports. It checks the ordering and
digest of every normalized attempt again before adding the
supplementary counts. A returned integer must come from one
canonical typed binding and a complete process shutdown.

For each arm, group by historical stratum, independently confirmed
width and whether an exact reference was previously available.
Report failed attempts under their actual status. A valid scalar
without a reference is unverified. The comparison between the
two workers is independent of the answer check, since two wrong
integers may agree. Preserve raw operator activation separately
from all three outcomes. No attempt is repeated by the scorer.

Set the three private archive paths and two existing report paths
from the original replay. The following command reads only the
sealed records, reference evidence and pinned checkout.

```sh
P=bench/results/wd-product-reference
python3 -B -m unittest docs.vldb.test_product_review
python3 -B -m docs.vldb.product_review "$CHECKOUT" "$P/registration.json" \
    "$TERMINAL" "$REMATCH" "$GUARDED" "$TERMINAL_REPORT" "$GUARDED_REPORT" \
    "$OUT/checks.json"
```
