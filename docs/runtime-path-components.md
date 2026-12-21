# An empty component before an expensive product

[Receipt reconciliation](runtime-path-pressure.md) left 33 unsupported
numeric outcomes in a 74-request historical path cohort. Of the 33,
20 contained disconnected mandatory components. The most frequent
unresolved shape with a single path site occurs 13 times. Can we
disprove the existence of any solution on that component before the
ordinary engine materializes the others?

## Freeze before touching graph data

This [script](../bench/vldb/spill/path_component.py) checks the five
pinned source files and applies a narrow surface grammar to **all
2,658 queries**. It asserts that every lexical candidate belongs to
the 1,199 path requests and has exactly one static fixed-endpoint
star. The [public receipt](../bench/results/runtime-accounting/stream/path-components.json)
groups the path population. The first exclusion reason is recorded
for every noncandidate. The 443 requests outside the static site
class are grouped first. The script also commits to all ordered
classifications and the sorted multiset of selected query digests.

```text
Historical audit                     Independent syntax study
  74 paired memory refusals            2,658 whole SELECT requests
    └─ 33 unresolved                     └─ 1,199 path-family requests
       └─ 20 disconnected                   └─ 20 lexical candidates
                       ↘                    ↙
                       13 shared requests
```

The two groups of twenty differ. The syntax study includes controls
outside the historical refusal cohort. All twenty lexical candidates
are C2RPQs.

| Historical evidence | Requests |
|---|---:|
| Both memory limits, unresolved | 13 |
| Both memory limits, index proof above row cap | 4 |
| IDs exceeded row cap, HTTP exceeded byte cap | 1 |
| Both interfaces reported a blank-node issue | 1 |
| Both returned typed answers | 1 |

Seven of the 13 unresolved requests have an oversized witness factor
multiplied by a **zero lower bound** in the archived proof ledger.
That product is inconclusive. This study does not read the graph,
classify any new answer as empty or infer which operator ran.

## Surface rule and runtime checks

Use an unmodified `SELECT *` whose final atom points from a variable
center to a constant IRI by a single-predicate star or a single edge
followed by such a star. Require 3–16 ordinary triples after lowering
the leading edge, constant predicate IRIs, and IRI or variable
endpoints. Require at least one additional center spoke and at least
one independent triple with a variable. No self spoke is allowed.
Each free spoke leaf must occur only once in the ordinary triples.
The independent triples may share variables with one another.

Nineteen cases use an edge before the star, including 12 of the 13
unresolved. Eleven have one companion spoke, six have two, one has
three and two have four. Ten have at least one constant companion
endpoint. Eighteen have one independent triple and two have two.
All twenty reuse a variable in the lowered ordinary pattern.

The existing [product selector](../crates/triplelight-exec/src/path/product.rs)
requires disjoint ordinary slots. The [two-edge star](../crates/triplelight-exec/src/path/star.rs)
and [unary factor](../crates/triplelight-exec/src/path/sequence/unary/mod.rs)
selectors require at most two ordinary triples. The [two-variable
demand selector](../crates/triplelight-exec/src/path/source/factors.rs)
requires two variable path endpoints. These are specific exclusions
at the whole-pattern boundary. Subplans can still benefit from other
execution paths.

A separate experimental guard must independently validate the
**parsed algebra** and active graph scope before any graph reads.
A sequence can introduce a hidden connector between a leading triple
and the star. A rewrite must check every occurrence of this connector,
all visible variables and the full mandatory join. Wrappers, optional
or alternative branches, named graphs and non-simple entailment need
separate reasoning and are excluded. Compare the parser's candidate
digest against the lexical one before evaluating any real graph.
Keep any differences, including extra admissions, explicit.

```text
Ordinary fallback
    evaluate mandatory BGP → apply fixed star → project

Proposed opt-in
    verify whole scope → reverse closure, including the anchor
                       → leading edge if present → check all spokes
         exhausted without witness → empty typed result
         any witness or incomplete proof → ordinary fallback
         cancellation or storage error → propagate
```

The proposed proof uses mandatory nonexistence only. A witness says
nothing about the independent triples. It cannot justify emitting
a row or changing multiplicity. The budget must limit both live state
and observation work. Retain the unmodified execution, refusals,
positive controls and counterexamples in later experiments. Path
closure, semijoin reduction and early empty-result checks are
established techniques. Their use here alone supports no novelty or
timing claim.

## Reproduction

Set `WDBENCH` to a checkout containing `Queries/` at the revision
pinned in [prepare.py](../bench/vldb/wdbench/prepare.py). The syntax
pass reads the original bytes and the published historical receipts.
The tests use only the public summary and small synthetic controls.

```sh
set -eo pipefail
python3 -B -m unittest bench.vldb.spill.test_path_component
python3 -B -m bench.vldb.spill.path_component "$WDBENCH" |
    cmp - bench/results/runtime-accounting/stream/path-components.json
```
