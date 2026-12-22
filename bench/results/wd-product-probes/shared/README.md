# Shared-factor certificates and a controlled SPARQL rewrite

The [model and proofs](../../../../docs/vldb/injection/shared/README.md)
give an exact offline optimum and a hard online decision even with
only two uncertain factors. On the WDBench measurements this model
allows saving just **one of 1,916 distinct factor exposures**. There
is no reduction in exposures in either of our priced path replays.
Combining this scheduling rule with ordinary scalar inference gives
a higher recorded price than stable label order in both. These are
negative results for this particular model of reuse.

The independent RDF panel has a different result. Reordering a
mandatory positive join to bind both path endpoints preserved all
typed results and moved **780 path records per native interface**
from unbound to eligible for paired CRJ. The trial did not measure
a controlled time improvement.

## Frozen trace

[Analysis schedule](../../../../docs/vldb/injection/shared/plan.md),
local commit `f116a00f5d08e72bc79a233d8d693636af55ff26`, and
[recorded scores](scores.json). The schedule followed earlier work
on the same responses. This is a retrospective comparison. It uses
the original [grammar and pricing](../README.md). We disclose which
requests succeeded before each comparison and preserve all failed
attempts as fixed costs. The [mandatory-label study](../mandatory.md)
additionally considered undisclosed failures.

A request touches every factor in its product. We count each
distinct new factor once in the reuse model. Earlier observations
expose their factors for free. The separate scalar ledger charges
each complete query at its own recorded price even when all its
factors have already appeared. In the first panel these scalar
prices are one. The second and third panels use one plus searches
and visits for each successful request.

Compare four procedures with opening the full catalog.

* **Oracle** sees the answers and successful prices for choosing
  a cheapest sufficient subset, then must reconstruct every answer
  from the subset and earlier observations.
* **Stable** visits labels in increasing order. It skips answers
  implied by observed zeros or the positive exponent span.
* **Closure** opens every request whose factors are protected on
  every compatible completion. This includes requests using only
  previously exposed factors. It repeats in waves.
* **Trimmed** follows the same within-wave order as closure and
  skips individually inferable scalars as in stable order. It may
  reconstruct a skipped answer before considering the next wave.

The planned stable-order suffix after a stall was never needed on
these three inputs. Closure finished all groups. The observations
certify its behavior on the measured lengths only. They do not
prove that the same catalog would resolve on every possible input.

### Earlier 2,377 exact lengths

The fixed input predates later independent additions. Of the
original 2,658, 281 have no exact length here and 423 exact answers
lie outside the one-term product grammar. The remaining 1,954
products split into 1,377 disjoint groups.

| Procedure | Complete scalar purchases | Distinct factors charged |
| --- | ---: | ---: |
| Full | 1,954 | 1,916 |
| Oracle | 1,836 | 1,915 |
| Stable | 1,837 | 1,916 |
| Closure | 1,953 | 1,915 |
| Trimmed | 1,836 | 1,915 |

Closure purchased 1,605, 332 and 16 labels in three waves, exposing
1,583, 318 and 14 new factors. The single untouched factor had no
effect on the other 1,953 labels. The extra 117 savings in complete
probes from trimming show how little the factor objective alone says
about the number of expensive request executions.

### Successful path measurements

Use all 408 successes from the [1,280 MiB diagnostic](../../wd-cardinality-paths/RESULTS.md).
Its earlier 768 MiB failure remains separate. All 150 unsuccessful
attempts in the larger run cost 1,501,141,892 units. Include all
24 paid controls and 43 other successes outside the grammar.
Together these fixed charges total 1,781,406,606 units in each arm.
The first arm treats just the 19 in-grammar controls as prior
observations for selection. The second also discloses the earlier
2,003 results. Seven additional priced targets then have answers
already. Purchases and new factors exclude fixed controls and prior
observations. Total scalar price includes all fixed charges.

| Procedure | Controls, probes | New factors | Total scalar price | With earlier, probes | New factors | Total scalar price |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Full | 341 | 350 | 3,699,088,569 | 334 | 293 | 3,690,292,086 |
| Oracle | 327 | 350 | 3,625,506,288 | 288 | 293 | 3,469,564,238 |
| Stable | 327 | 350 | 3,643,701,956 | 288 | 293 | 3,493,091,454 |
| Closure | 341 | 350 | 3,699,088,569 | 334 | 293 | 3,690,292,086 |
| Trimmed | 327 | 350 | 3,645,153,855 | 288 | 293 | 3,494,338,929 |

Closure exposed 286, 62 and two new factors in the first arm,
259 and 34 in the second. The trimmed order incurred 1,451,899
and 1,247,475 more units than stable order. All observed scalar
reconstructions were exact. We observed no activation budget failures
in the three replays. None of these procedures changed a query status
or measured the price of a new execution schedule.

## Independent finite checks

[Grid receipt](finite.json) and [exhaustive verifier](../../../../docs/vldb/injection/shared/finite.py).
For each catalog, enumerate every binary factor assignment, merge
identical response vectors, and classify every subset of observed
rows. Enumerate certificates directly by uniqueness of the response
vector in a transcript class. Check that their exposure intersection
is attained, agrees with the formula, and identifies exactly the
unavoidable factors across remaining completions. A separate recursion
tries safe informative probes and all their possible outcomes to
test universal solvability.

| Family | Catalogs | Signatures summed | Transcripts | Unexposed factor checks | Solved signatures | Solvable catalogs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| All nonempty subsets of all supports on three factors | 127 | 668 | 8,385 | 2,520 | 668 | 127 |
| All nonempty simple pair graphs on four | 63 | 424 | 3,191 | 1,708 | 388 | 51 |
| Five factors, sampled one to six supports with replacement | 144 | 938 | 13,857 | 8,499 | 912 | 137 |

The [twin reduction](../../../../docs/vldb/injection/shared/twins.py)
agreed with direct Boolean enumeration on 17 formulas including three
contradictions. It also checked 866 activations of individual
center-free edges. The `free_centers` field counts such edges.

The [first generic pass](generic-interrupted.json) was stopped
manually during those activations to keep the host available for
the typed trial. It emitted no final receipt and receives no credit.
The traceback uses relative filenames. Some displayed source lines
reflect edits made after the running interpreter loaded its module.
The [original source patch](generic-first.patch.gz) reproduces the
loaded code. A separate complete rerun used the pair-neighborhood
test and excluded neighbors during activation search. All three
finite families and all Boolean checks above come from this rerun.

## Paired CRJ on parity-switch RDF inputs

Use the [RDF generator](../../../../docs/vldb/injection/shared/parity.py)
with two small clause patterns. One has 10 sites, 28 product rows and
70 triples. The other has 12 sites, 35 product rows and 84 triples.
In each family three variants change latent activations while keeping
the graph size and every one- and two-position prefix count identical.
Each graph contributes one full graph check and four questions per
product, producing 762 questions per order. All are synthetic controls.
The full graph checks are independent of the purchase policies.

The [original](parity.json.gz) results first place the path between
the endpoint producers. After observing no eligibility we ran the
[reordered control](bind-first.json.gz), placing both producers before
the path in each component. The queries contain only mandatory
positive patterns, with disjoint variable names between components.
For example the first factor can be written in either order.

```sparql
<urn:proof:0:s0> <urn:proof:0:p0> ?x0 .
?x0 <urn:proof:walk>+ ?y0 .
?y0 <urn:proof:tag> "accepted"@en .
```

```sparql
<urn:proof:0:s0> <urn:proof:0:p0> ?x0 .
?y0 <urn:proof:tag> "accepted"@en .
?x0 <urn:proof:walk>+ ?y0 .
```

The other variants use a two-step sequence, inverse positive path,
and `COUNT(*)` on the positive path. Both orders agree with the
expected binding for every active pair and every empty result. Direct
bag enumeration also agrees with the formula.

TripleLight came from local ARM debug build
`a3403f6b4903e1339634ddc3fd6027254005ea1d`, identical binaries to
the [earlier corrected study](../README.md). Limits per worker were
8 MiB cache, 128 MiB query memory, five seconds plus three seconds
grace, 100,000 rows and 8 MiB output. The experimental arm sets
`TL_CRJ=paired TL_CRJ_FACTOR=two_matched TL_CRJ_SELECT=bound TL_CRJ_SWEEP=auto`.
For external checks we used ARQ 4.3.2 both in memory and on separately
generated tiny HDT files. No existing large graph was read.

| Surface | Original matched / assigned | Both endpoints first |
| --- | ---: | ---: |
| TripleLight HTTP, default | 762 / 762 | 762 / 762 |
| Embedded IDs, default | 762 / 762 | 762 / 762 |
| Embedded owned, default | 762 / 762 | 762 / 762 |
| TripleLight HTTP, paired | 762 / 762 | 762 / 762 |
| Embedded IDs, paired | 762 / 762 | 762 / 762 |
| Embedded owned, paired | 762 / 762 | 762 / 762 |
| ARQ in memory | 762 / 762 | 762 / 762 |
| ARQ mapped HDT | 762 / 762 | 762 / 762 |

[Complete paired traces](trace.json.gz) and [summary](trace.json).
Each paired interface logged 1,134 path records. We align by ordinal
within the same graph and interface. These records have no query
identifier, so the comparison is at the stream level. The two orders
have 354 empty records in identical positions. The other 780 change
from unbound to eligible. The new eligible records report 4,248
events and seeks, 2,124 rounds, 1,836 edge visits, a maximum reported
peak of 2,952 bytes, and no fallback. Non-time structural fields are
identical across the three interfaces.

Eligible-record scheduler diagnostics use nearest-rank nanoseconds.

| Interface | p50 | p95 | p99 |
| --- | ---: | ---: | ---: |
| HTTP | 10,668 | 31,749 | 40,335 |
| Embedded IDs | 9,291 | 30,835 | 70,623 |
| Embedded owned | 8,832 | 29,709 | 48,876 |

A shared host, debug code, tracing overhead, fixed trial order and
tiny synthetic graphs preclude a comparative latency claim. Binding
both endpoints first can also materialize a much larger product in
another workload. Eligibility alone does not justify a default rewrite.

## Reproduction

Use Python 3.14. Set `UPSTREAM` to the hash-pinned checkout from the
[earlier replay](../README.md). Its only use is in the final
WDBench scoring command. The packet verifies the digests of successful
typed bags. Raw successful bodies are omitted. A live replay regenerates
the answers.

```sh
p=docs.vldb.injection.shared
r=bench/results/wd-product-probes/shared
python3 -B -m unittest "$p.test_shared"
python3 -B -m "$p.finite" | cmp - "$r/finite.json"
python3 -B -m "$p.trial"
python3 -B -m "$p.trial" --bind-first
python3 -B -m "$p.telemetry" | cmp - "$r/trace.json"
python3 -B -m "$p.replay" "$UPSTREAM" | cmp - "$r/scores.json"
```

To regenerate the interrupted code, use a disposable checkout of
this release and run `gzip -dc "$r/generic-first.patch.gz" | git apply`.
Verify the SHA-256 of `docs/vldb/injection/shared/core.py` against
`grid01-core.py` in the interrupted receipt and run the same
`finite` command. No deterministic stopping point is claimed for
the earlier interruption.

For live checks use the native release layout from the
[term control instructions](../../../../docs/vldb/cardinality/term_identity.md)
with the revision above. The Java tool directory must match the
[pinned 32 dependencies](../../wdbench-hdt-tail/registration.json).
Use fresh output directories and absolute paths.

```sh
python3 -B -m "$p.trial" --capture "$native" "$tool" "$work/original" "$work/original.json.gz"
python3 -B -m "$p.trial" --bind-first --capture "$native" "$tool" "$work/reordered" "$work/reordered.json.gz"
python3 -B -m "$p.telemetry" --capture "$work/original" "$work/reordered" "$work/events.json.gz"
```
