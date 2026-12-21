# Separating mandatory posting work from OPTIONAL degree work

The [eight-arm experiment](factor_compressed.md) varied the root
source for two ways of finding repeated OPTIONAL values. The
direct control used its own mandatory scan. That left a question
open. If all three consumers use the same root source, does
ordered access itself reduce the work?

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Mandatory scan] --> B[Direct degrees]
        C[Posting intersection or scan] --> D[Ordered or point degrees]
    end
    subgraph After
        E[Same mandatory totals] --> F{Source policy}
        F --> G[Scan and compute weights]
        F --> H[Ordered unary intersection]
        H -->|pre-output decline| G
        G --> I[Distinct live keys and weights]
        H -->|accepted| I
        I --> J[Direct degrees]
        I --> K[Ordered degrees]
        I --> L[Point reads after matches]
    end
```

Opt into the additional control with `TL_OPTIONAL_MASS=direct`
and `TL_OPTIONAL_ROOTS=packed`. The ordinary direct mode retains
its original scan. The shared [live-key source](../../../crates/triplelight-exec/src/agg/count/mass/live.rs)
takes the same positive prefix totals. It keeps the
[existing eligibility rules](factor_compressed.md) and only
retries a refusal before delivery. A partial refusal, nonascending
or unbound key, incorrect reported cardinality, read error or
cancellation discards the partial total. Direct uses the original
descriptor charge without ordered heads. The reader's posting pool
accounts for its own workspace and resident postings.

At a live key with mandatory weight w, direct adds w times the
product of the padded OPTIONAL group sizes. A group size is the
product of its occurrence degrees, with a zero product replaced
by one. Independent leaves on the same posting therefore keep
all choices. Any zero degree in a group annihilates an earlier
saturated product before padding. The [SPARQL LeftJoin rule](https://www.w3.org/TR/sparql11-query/#defn_algLeftJoin)
applies because the recognizer requires a bound root and private
leaf variables. Correlation, filters and arbitrary expressions
stay with ordinary evaluation. Positive contributions can be
added before or after the base copy because addition with a
common overflow sentinel is associative on nonnegative values.
Overflow is checked on the completed product.

## What the scalar counters can explain

Consider a successful component with n mandatory unary lists,
d live keys, m resolved repeatable OPTIONAL occurrences on q
distinct directed postings and g resolved unary guards. Assume
m is positive and head reservations succeed. Let B be ordinary
mandatory probes, and b equal B after a scan or n after an
accepted intersection. A probe is a scalar seek or count. It
excludes the internal costs of producing the intersection.
Let X count alignments of directed OPTIONAL postings and live
keys, K count ordered OPTIONAL seeks, and z count live keys with
a repeated degree. Let F and H be misses and hits of point reads.

```text
D(b) = b + (m+g)d
W(b) = b + K + X + gz
A(b) = W(b) + F − H
```

Every pairwise difference is independent of b. A change of
source can scale ratios but cannot reverse the order in this
metric. Each posting makes at most one ordered seek per live
key, and F ≤ qd − X because a miss cannot coincide with a match.
Consequently W(b) and A(b) each cost at most
max(1, (2q+g)/(m+g)) times D(b). The [former bound](factor_follow.md)
used B ≥ nd. An accepted intersection removes that premise.

The factor two is sharp for a single optional posting without
guards. Let n be fixed, d even and the mandatory intersection
have keys 4i and 4i+2 for i from 1 to d/2. If every key matches,
W(n) = n + 2d. For A instead put OPTIONAL keys at 4i and 4i+3.
At each 4i the previous held key is stale. The seek finds a
match and the degree read costs a second probe. At each 4i+2
the point read misses and the seek lands on 4i+3. Hence
K = d, X = F = d/2 and H = 0, so A(n) = n + 2d. Both ratios
to n + d approach two. These are logical constructions for a
successful intersection. They make no claim about decoder bytes,
memory residency or elapsed time.

## Diagnostic design

Retain the [same graphs and cases](factor_compressed_cases.py),
including all losses and two ineligible controls. Cross direct,
ordered and point reads with scalar, forced cursor, forced packed
and automatic source choices. Keep the original scoring rule,
the 512-row build floor, 16-to-1 length limit, full posting mode,
adaptive layout and all-source access. Run twelve cyclic start
positions and alternate which of plain and traced runs first.
Each of 8,064 fresh workers serves an initial and repeated query.
Use one low-priority worker at a time. The shared operating-system
file cache persists. The machine also runs unrelated work.
[Process CPU and elapsed time](factor_race.md) are diagnostic only.

The [reducer](factor_compressed_report.py) verifies typed scalars
and every traced logical and physical receipt. Direct degree work
uses the number of OPTIONAL occurrences, including guards and
aliases, on the generated fixtures where all terms resolve. Clear
inherited switches and validate source decisions independently.
Compare lower medians across twelve starts with all zero cases and
ties present. The [paired audit](factor_source.py) checks every
difference identity, compares all earlier counter values on
identical graph files and preserves the complete transition table
for earlier packed versus scalar index-byte comparisons. Keep
projection payload separate from whole-query index bytes.
