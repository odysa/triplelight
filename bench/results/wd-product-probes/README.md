# Probe selection for independent WDBench component counts

**Finding.** A lower-bound-aware choice of probes did not reduce the
request count over a simple fixed order on the selected WDBench
products. Its measured-work proxy was slightly worse on one panel.
A different mechanism, checking an earlier length or an exact product
identity **before** each request, would have removed 53 completed count
calls out of 408 in a replay. Keeping every original unsuccessful attempt,
this represents 5.918% of a logical work proxy. It is a post hoc
counterfactual. It does not measure elapsed time, save a timeout or
establish a new answer length.

Read the [oracle and proofs](../../../docs/vldb/injection/product_probes.md)
for the allowed observations. The experiments cover three different
questions. An exhaustive check tests the mathematics. A retrospective
study tests its scope on recorded lengths. A small live SPARQL study
checks whether the hidden-answer constructions survive RDF encoding.

## 1. Small exhaustive check

[Independent enumeration](exhaustive.json) considered all 127 nonempty
catalogs on the seven squarefree terms over three symbols, eight truth
assignments each and 17,488 candidate paid subsets. It enumerated
the four-value grid described in the proof instead of using rank for
its minimum oracle. All weighted and unit minima agreed. The largest
deterministic and expected ratios on these small catalogs were
3/2 and 5/4. Exact rational recursion over all adaptive choices in the
center-and-leaves family attains the unrestricted randomized guarantee
for sizes 2 through 10. For complete uniform catalogs through eight
symbols and widths 2 through 4, hiding the sole positive last forced
the deterministic priority to buy all rows whenever the width was
strictly below the symbol count. These checks support the proofs
within their finite domains.

## 2. Ordered WDBench replay

The [path reference](../wd-cardinality-paths/RESULTS.md) assigned
481 original requests and emitted 558 attempts including retries.
There were 408 numeric answers and 150 unsuccessful attempts,
including 141 timeouts. We price each attempt at
`1 + visits + searches`, giving 3,699,088,569 units total. The unit
intercept retains even a refusal before a graph access. These are
the interpreter's counters. This sum can double-charge related work,
has no calibrated time conversion and omits solver, JVM, I/O, caching,
launch, ingestion and memory costs. It is separate from engine timings.

The [replay](../../../docs/vldb/injection/product_timeline.py)
keeps every control, every unsupported query and **every unsuccessful
attempt**, including failures on later-successful IDs, at the original
price. It considers each key in recorded order, preserving the
primary, retry and secondary phases. Before opening the stored answer
or status, the policy checks a previous measurement or an exact
deduction from already revealed positive products and zero supports.
Only a verified prediction on a successful answer can reduce the
account. All other attempts keep their full price. Since the roster
and retry opportunities come from the old experiment, this simulates
avoiding some counts with fixed costs. It does not predict how the
scheduler, graph cache or deadlines would have changed.

| Input to the ordered policy | Counts known earlier | Counts deduced | Logical debit | Reduction |
| --- | ---: | ---: | ---: | ---: |
| No previous measurements | 0 | 14 | 3,635,468,897 | 1.720% |
| 2,003 earlier lengths | 7 | 46 | 3,480,181,500 | 5.918% |
| Cheapest certificate on completed eligible labels with earlier lengths | 7 | 46 | 3,469,564,238 | 6.205% |

The final row selects a subset with advance knowledge of all successful
answers and prices, still paying all failed attempts. An optimal choice
saves another 10,617,262 logical units. Of the 408 completed requests,
24 controls and 43 other ineligible cases stay paid. Earlier lengths
cover seven more cases directly. The 334 remaining targets are all
positive under the single-term grammar. Their residual linear rank is
288. Any order avoiding dependent purchases can match the request
count. The weighted oracle can choose a cheaper basis.

The [timeline](timeline.json) reports both raw and simplified
component naming, which give the same debits. Before each unsuccessful
attempt the simplified earlier-length policy already had ten answers
available. Five matched later successful counts and two had earlier
measurements. Two matched the prior [projection identities](../wd-path-projections/CHECKS.md)
and one the [signed products](../wd-path-projections/EQUATIONS.md).
These last three are arithmetic agreements sharing inputs. They are
not independent measured controls. The raw grammar found one fewer
projection identity. No inferred failure is reclassified.

### What changed in the accounting

The [first projection](first.json) selects complete products after
seeing statuses. The [extended projection](scores.json) adds a
conditional order-free analysis with earlier lengths. Its initial
whole-request pricing charged every selected request's retries but
removed failed attempts on skipped labels. The 138 fixed labels include
all 24 controls. Of nine reused labels, **two were terminal failures**
with earlier measurements and a total debit of two. That model gives
3,441,484,828 units for deterministic policies and 3,399,451,237 for
the priced oracle. These are optimistic. We retain those figures
and use the corrected [per-attempt study](timeline.json) above. It
fixes all 1,501,141,892 units of unsuccessful attempts and 280,264,714
more for controls and ineligible successes. Under this accounting,
the same three deterministic policies with the completed-eligible
roster each cost 3,493,091,454. Chronological processing chooses
a slightly cheaper basis than these reordered policies.

## 3. Choice ablations on complete products

The source corpus spans 2,658 original `SELECT *` queries. We use 2,377
distinct exact numeric references available at the frozen
[component study](../wd-path-projections/EQUATIONS.md), excluding
symbolic-only results and later additions. Of these, 374 are outside
the grammar and 49 have multiple positive summands. The remaining
1,954 single-product rows contain 1,858 positive results. There are
1,414 unary supports, 491 of width two, 46 of width three and three
of width four. Simplified component naming produces 1,377 disjoint
groups, the largest with 456 rows. A disjoint packing makes polynomial
priority construction unnecessary except in 61 groups covering 154
rows.

| Policy | Raw requests | Simplified requests | Simplified diagnostic requests | Diagnostic debit |
| --- | ---: | ---: | ---: | ---: |
| All | 1,954 | 1,954 | 360 | 2,284,149,115 |
| Fixed label order | 1,838 | 1,837 | 345 | 2,228,762,501 |
| Inclusion-minimal residual | 1,838 | 1,837 | 345 | 2,228,762,501 |
| Polynomial priority | 1,838 | 1,837 | 345 | 2,229,773,031 |
| Uniform minimal class, mean | 1,837.5625 | 1,836.375 | 345 | 2,220,957,166.75 |
| Unit minimum with fixed label ties | 1,837 | 1,836 | 345 | 2,228,762,501 |
| Price minimum | 1,837 | 1,836 | 345 | 2,192,060,458 |

The final two columns select only 360 single products of the 408
successful path cases, 350 positive, excluding 32 sums and 16 grammar
refusals. They price all attempts for every selected label. Controls
are ordinary requests **only in this ablation**. This deliberately
changes the denominator compared with the ordered replay.

The uniform policy uses Python's `Random` with seeds 0 through 15.
The raw range is 1,837–1,838 and the simplified range is 1,836–1,837.
The 360-row debit varies from 2,219,972,835 to 2,221,395,942. We report
the sample range without treating seeds as new workloads. Simpler
naming saves just one request in the full fixed-order comparison.
Polynomial priority spends **1,010,530 more units** than fixed order on
the 360-row panel. There is little uncertainty in the number of
necessary purchases on these predominantly positive catalogs.
A competitive worst-case guarantee alone does not justify a default
policy change.

## 4. Live typed controls

The [generator](../../../docs/vldb/injection/product_rdf.py)
realizes the hidden-leaf lower bound with five requests and the
complete width-two lower bound on four symbols with six requests.
It checks equal degree signatures across ten leaf graphs and seven
pair graphs. Each graph has 24 or 40 triples including eight static
term controls. We execute the two families' 92 product instances as
direct joins, `p+`, inverse `^p+` and aggregate COUNT, yielding 368
requests per arm. We add nine controls per graph. These cover term
identity, aliases with percent spelling, two equal integer values
with different spellings, language tags, a custom datatype, duplicates
in an alternative, set semantics under closure, expression aliases
and an unbound OPTIONAL.

The [pilot](pilot.json.gz) on `leaf-hit-0` was followed by all 17
graphs on the [same original workers](all.json.gz) at `3637012a8`.
Its complete per-graph result and dispatch signature reproduced.
The [fresh source control](before.json.gz) is `2176211f3` and the
[corrected debug build](after.json.gz) is `a3403f6b4`. The receipt
for each run specifies exact source revision, binary hashes,
expected bags, startup configuration, typed response digests and
all differing bodies in hexadecimal. Each arm accepted all 17 full
graph scans. No request was refused, malformed or interrupted.

| Arm, repeated separately for each graph | Product matches | Control matches | Total |
| --- | ---: | ---: | ---: |
| Original and fresh source, each native policy and interface | 368 | 136 | 504 / 521 |
| Corrected, each native policy and interface | 368 | 153 | 521 / 521 |
| ARQ 4.3.2 in memory | 368 | 136 | 504 / 521 |
| ARQ 4.3.2 over HDT | 368 | 153 | 521 / 521 |

The original native failures are all `rename`. Projecting `?v`
as `?alias` converted the integer spelling `"01"` to `"1"`.
The engine fix preserves projected term IDs. The ARQ memory
configuration differs on `lexical` only, returning two copies
of `"01"` under direct sameTerm. The HDT backend distinguishes
both terms. The [separate two-triple diagnosis](../../../docs/vldb/cardinality/term_identity.md)
covers both behaviors. No claim about other versions follows.

Native modes are HTTP, embedded IDs and owned Rust. Policies are
default and a diagnostic run with `TL_CRJ=paired`,
`TL_CRJ_FACTOR=two_matched`, `TL_CRJ_SELECT=bound` and
`TL_CRJ_SWEEP=auto`. Every full native diagnostic arm recorded
869 decisions, **zero eligible**, zero charged CRJ events and no
search rounds. Reasons were unbound 645, empty 207 and fixed 17.
A decision record can cover part of a query. These receipts verify
a scalar lower-bound realization. They cannot establish a path
scheduler speedup.

The read-only native query limits were 128 MiB memory and 8 MiB cache
with five seconds per request, three seconds grace, 100,000 rows and
8 MiB response. Builds used a single Rayon worker and 256 MiB setting.
Java used a single active processor, serial GC, 768 MiB heap and
five-second query timeout. The local shared host provides no isolated
latency, memory or throughput comparison.

## 5. Reproduction

Run from repository root on Python 3.14. The offline replay uses only
the committed receipts for theory and typed checks. For original
case selection and exact pricing, supply the [pinned WDBench source
checkout](../wd-cardinality-paths/README.md). That second check
does not open the large graph. It rejects changes in the trusted HDT
and parser receipts. Only aggregate results and hashes are included.

```sh
p=docs.vldb.injection
r=bench/results/wd-product-probes
python3 -B -m unittest "$p.test_product_probes"
python3 -B -m "$p.product_receipts"
python3 -B -m "$p.product_receipts" --source "$source"
python3 -B -m "$p.product_exhaust" | cmp - "$r/exhaustive.json"
python3 -B -m "$p.product_ledger" "$source" | cmp - "$r/scores.json"
python3 -B -m "$p.product_timeline" "$source" | cmp - "$r/timeline.json"
```

For live execution prepare each native directory with `revision`,
`checksums`, `triplelight`, `wdbench-ids` and `wdbench-owned`
following the [term control instructions](../../../docs/vldb/cardinality/term_identity.md).
The [pinned 32 jar list](../wdbench-hdt-tail/registration.json)
is checked before Java compilation. Set `native`, `tool` and
`work` to absolute paths and choose a fresh `work` directory.

```sh
python3 -B -m docs.vldb.injection.product_trial "$native" "$tool" "$work" > local.json
```

Add `--name leaf-hit-0` to run only the pilot. The static verifier
recovers the expected typed digest for every reported match and
recomputes nonmatching digests from the bodies. Successful raw bodies
are omitted from the aggregate archives. Validate those outcomes by
running the workers. The separate two-triple control publishes every
expanded response.
