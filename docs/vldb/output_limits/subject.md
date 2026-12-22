# How the independent subject scan changes the delivery ceiling

This supplement uses the [mapped HDT subject scan](../cardinality/hdt.md).
The original comparison remains 1,211 successful typed cases out
of 2,658. The [updated ledger](../../../bench/results/wd-output-limits/subject.json)
counts which delivery failures already follow from the number of
solutions, regardless of the query plan.

## Before and after

```mermaid
flowchart LR
    subgraph Before
        A[Prior exact answers and thresholds] --> B[954 independent exclusions]
        B --> C[1064 including native witnesses]
    end
    subgraph After
        D[1148 subject-scan counts] --> E[715 above the row limit]
        E --> F[549 already independent]
        E --> G[76 prior native witnesses]
        E --> H[90 formerly unresolved]
        B --> I[1120 independent exclusions]
        G --> I
        H --> I
        I --> J[1154 including 34 remaining native witnesses]
    end
```

## Reference scope

The [primary protocol](../../../bench/results/wd-cardinality-hdt/PRIMARY.md)
assigned 1,459 non-path queries to the scan. The six supported
typed controls all matched. It returned 1,148 exact lengths and
refused 311 unsupported shapes. A separate ordered extension
timed out on one of its thirteen supported typed controls. The
[first diagnostic](../../../bench/results/wd-cardinality-hdt/DIAGNOSTIC.md)
also left a control incomplete. The original and supplemental
joint gates both remain failed. This narrower **post-primary**
analysis admits only the scan after checking its six controls,
assignment order, prior agreement and overlap checks. It
uses no size reported only by the ordered extension or a
later diagnostic. A timeout supplies no answer.

The reference used the same 1,253,567,798-triple mapped
graph as the earlier receipts. It is independent of native
execution. Shared HDT parsing, graph mapping and earlier
reference software can still introduce correlated errors.
Each accepted number is the size of the original SELECT
bag. Cardinality alone cannot establish RDF term identities,
multiplicities of particular rows, blank-node equivalence,
response delivery or runtime.

## Reconciliation

Start from the [branch-witness union](injection.md). Check the
full predecessor digest and every original assignment. Each new
number must agree with any earlier exact count, exceed any
established row threshold and dominate the strongest weighted
diagonal or injection bound for its target. Apply the same
consistency check to every overlapping native index witness.
No conflicts were found. Preserve integer precision beyond 64
bits. The largest scan answer requires 93 bits.

| Previous independent status | Newly measured lengths |
|---|---:|
| Already exact | 432 |
| Threshold only | 549 |
| Unknown | 167 |
| Total | 1,148 |

The subject scan found 66 zeros, 367 positive lengths within
100,000 rows and 715 larger bags. Of those 715, 549 were
already independently excluded, 76 had native witnesses and
90 were unresolved. Deduplicating therefore adds 166 independent
exclusions and 90 to the count including native witnesses. Of
the 76 earlier native witnesses, 74 came from the joint memory
refusals and two from controls.

| Scope across all 2,658 cases | Over the row limit | Delivery ceiling | Ordinary comparison ceiling |
|---|---:|---:|---:|
| Independent | 1,120 | 1,538 | 1,509 |
| Including native arithmetic | 1,154 | 1,504 | 1,475 |

The ordinary comparison also excludes 29 small cases with blank
terms under the historical comparison convention. Each ceiling
allows every other limitation to disappear. It cannot predict
an attainable number of comparisons.

The independent evidence now gives 1,969 exact sizes, 399
remaining thresholds and 290 with neither. Applying the earlier
[output floors](README.md) separately to each assignment,
668 necessarily exceed the 32 MiB JSON ceiling and 438 exceed
1 GiB under the complete row-buffer model. Including native
witnesses raises these counts to 744 and 495. Each of these
cases already exceeds 100,000 rows. These numbers use a maximum
of applicable lower bounds per assignment. The buffer model
assumes one materialized row for each solution. A streaming
or factorized plan can have lower internal memory use.

## What the memory refusals mean

For **each** archived meeting run, 555 of the 752 memory
refusals exceed 100,000 rows by independent evidence, another
34 have native witnesses and 154 remain unresolved. Eight
have ordinary lengths within the cap and one has an under-cap
blank term. The additional small result is independently empty.
Its archived index lower bound was zero with an incomplete
proof. No statement of emptiness followed from that lower
bound alone.

A memory refusal and an inevitable delivery failure can occur
on the same query. Establishing a row exclusion identifies
neither the first observed failure nor the resources that an
efficient plan would have used. In the archived ID meeting
run, 99 native sizes remain without numeric verification or
a sufficient exclusion. Of these 82 are above the row cap.
Their lengths receive no independent credit.

## Reproduction

The [subject consumer](subject_union.py) reads the published
stage records and a pinned private query checkout. It does not
open the native store or raw HDT graph. Two hash seeds gave
SHA-256 `fa7dbefcf743fcba75965ac2445819429d071f115de6a9ece08b9252bc99b202`.

```sh
P=bench/results/wd-output-limits
python3 -B -m unittest docs.vldb.output_limits.test_output_extension
python3 -B -m docs.vldb.output_limits.subject_union "$CHECKOUT" "$OUT/subject.json"
cmp "$P/subject.json" "$OUT/subject.json"
```
