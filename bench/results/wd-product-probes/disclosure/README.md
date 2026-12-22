# Limits of work attribution from WDBench counters

[Proof and diagram](../../../../docs/vldb/injection/disclosure/README.md) ·
[Earlier intervals](../hydration/README.md) ·
[Separate cache-state registration](../intervention/README.md)

**Retrospective scope.** We saw the previous interval widths before
designing these restrictions. Reuse the exact 558 original HDT attempts,
including all retries and refusals, and the earlier 58 eligible positive
commands. Count graph work in searches plus visited triples. The source
capture still has only 408 complete numerical answers and 24 successful
typed-control length checks. This study adds no new WDBench measurements
and changes no exported answer status.

| Bounds over all 58 selected attempts | Lower | Upper | Width | Individually exact |
| --- | ---: | ---: | ---: | ---: |
| Earlier source and conservation checks | 175,018,615 | 175,153,280 | 134,665 | 43 |
| Additional role and repeated-root restrictions | 175,075,479 | 175,107,378 | 31,899 | 45 |

Width fell by 102,766 units. Only three attempts contributed. Thirteen
costs are still unresolved. These shifts in the uncertainty of a
model do not measure a latency improvement. The estimates can compare
different observations anywhere in the authenticated tape.

### Attempts responsible for the change

The positions below use zero-based ordinal in the captured attempt
stream. They include retries. Each of these three refinements uses only
the target and any indicated earlier occurrences.

* **385, $dD$.** No hit occurred. The direct chain has 666,738 first-step
  endpoints. Its 806,730 extensions and first-step visits exhaust all
  1,473,468 visits. It consumes 666,739 of 666,740 searches. The sibling's
  cost is one, previously in $[0,2]$.
* **532, $Dsd$.** This and attempt 423 each made 25,100 lookups and
  25,088 star discoveries. Ten middle traversals account for all ten
  first-edge values. The chain's multiplicity is 18,830. Direct
  siblings have sizes 276,206 and 46,339. The observed visit difference
  $320804-90937=229867$ lies within 18,830 of only the two-miss
  difference. This fixes the second sibling's cost at 46,340 despite
  the 231 total hits in that attempt.
* **538, $sdD$.** Attempts 235 and 548 give $U=219$ and $174\le A\le192$.
  Thus the plus sibling here uses 10,524 to 10,587 searches. The middle
  emits $32535-2-219=32314$ visits. After at least 218 visits by the
  weighted root closure, at most 55,765 of 88,297 total visits remain.
  The plus sibling alone needs 23,955. The resulting interval
  $[34479,66352]$ improves $[23956,112253]$ but contributes 31,873
  of the remaining 31,899 units of uncertainty.

### Physical and mathematical controls

* `collision.json` records two generated HDTs with 2,876 triples each.
  Both use the unchanged 2,097,152-slot hash and all four original
  counter vectors agree. The last request returns 64 mappings in both.
  Replaying the same specified substitution preserves each post-command
  state independently within its own graph. It removes nine graph
  operations in the first graph and none in the second. Both warmups
  include an interruption immediately after the second anchor's write.
* `geometry.json` checks nine generated commands in the ordinary cache
  and a separate single-slot stress cache. The ordinary cache retains
  useful roots. Its only eligible additional transfer saves one event.
  In the stress setting the three measured savings are 1, 4 and 6.
  The 4 was already exact. The last bound shrinks from $[6,15]$
  to $[6,9]$. The instrumentation compares full small-cache and
  full-size arrays, status, answer and counters on both sides.
* `estimates.json` includes 39,984 finite arithmetic controls. They cover
  the stated inequalities, including combinations that need not occur
  together on any single RDF graph. A separate check constructs baseline
  placement witnesses for all 1,099 labelled simple graphs on one to
  five vertices, and explicit alternate witnesses for 1,032 that are
  three-colorable. The remaining 67 are excluded by exhaustive input
  coloring and the reduction. Additional checks cover the reset,
  collision and terminal constraints separately. This is a theorem
  about hidden assignments to five abstract slots. Only the two-HDT
  control makes a claim about indistinguishability under the actual hash.

### Reproduce

Use the [registration's checkout and jars](../intervention/README.md).
`W` points to WDBench, `T` to the pinned Java tool directory and `D` to
an empty private directory. The three commands below need neither the
subject HDT nor a running database. Only the third needs the licensed
query texts.

```sh
set -eo pipefail
umask 077
P=docs.vldb.injection.disclosure
R=bench/results/wd-product-probes/disclosure
python3 -B -m unittest "$P.test_disclosure"
python3 -B -m "$P.collision" "$T" "$D/layout" | cmp - "$R/collision.json"
python3 -B -m "$P.geometry" "$T" "$D/chains" | cmp - "$R/geometry.json"
python3 -B -m "$P.report" "$W" "$T" "$D/scan" | cmp - "$R/estimates.json"
shasum -a 256 -c "$R/SHA256SUMS"
```

To check a completed intervention, invoke `report` with a fresh build
directory and `--intervention DIRECTORY` pointing to its initial receipt.
This optional check revalidates the recorded comparison, applies the same
rules to that baseline and rejects any measured delta outside the
refined range. It never combines the two epochs into one estimate.
