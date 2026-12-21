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

## Results

All [16,128 attempts](../../results/optional-source/trials.jsonl.gz)
returned their exact typed counts. The [report](../../results/optional-source/report.json)
and [paired audit](../../results/optional-source/consumers.json)
retain all 28 cases across both scales. Every one of the 448
overlapping case, phase, scale and arm combinations reproduced
the prior probe, index read, index byte and dictionary byte
medians. The twelve eligible cases per scale give these sums.

| Roots | Source | Direct probes | Ordered probes | Point probes | Initial index reads | Initial index bytes |
|---:|---|---:|---:|---:|---:|---:|
| 1,024 | Scalar | 32,789 | 37,944 | 32,353 | 188 | 94,964 |
| 1,024 | Packed | 13,419 | 18,574 | 12,983 | 161 | 124,660 |
| 16,384 | Scalar | 525,749 | 608,184 | 517,633 | 2,467 | 1,119,789 |
| 16,384 | Packed | 214,539 | 296,974 | 206,423 | 1,360 | 1,192,229 |

At either size and under every source choice, ordered used fewer
probes than direct on one eligible case, tied on two, and lost
on nine. Point reads won two, tied on one and lost on nine.
At the larger size their two wins saved 16,367 probes on
duplicate OPTIONAL groups and 16,337 on a sparse inverse
posting with three mandatory constraints. Alternation cost
16,386 extra probes and mixed density cost 8,194 extra.
The net saving of 8,116 survives a common change of source.
The nine losses remain. A mandatory-source comparison alone
would obscure this distribution.

For each fixed policy every corresponding index-byte comparison
across consumers tied, as did the number of index reads.
Each consumer's forced packed choice increased initial index
bytes on all ten accepted cases at each size and tied on two
pre-output declines. The earlier two consumers therefore keep
all forty increases and eight initial ties across both scales.
Their forty-eight repeat comparisons still tie at zero.
The direct arm independently shows the same pattern. An empty
accepted intersection still added 20,497 bytes at the larger
size. Matching the mandatory source attributes the observed
index-byte difference here to root production. It gives no
general invariance of decoder or cache costs.

At 16,384 roots, the initial sums of case-median process CPU
for direct, ordered and point reads were 58.47, 65.84 and
59.03 ms with scalar roots, then 33.22, 40.89 and 33.55 ms
with forced packed roots. Point reads exceeded direct CPU on
ten of twelve initial packed cases. Median traced-to-plain
CPU ratios ranged from 1.11 to 2.28 over the four scale and
phase panels. The process meter recorded only ten intervals
with disk bytes across all requests and no page-in intervals.
Neither the shared cache nor concurrent host activity was
isolated. These timings describe the local diagnostic only.

## Reproduction

Use the [probe recipe](factor_race.md) at
`5739663cebc2b787786e4e22a2614def688db1cf` for a fresh run.
The loader remains the same four-order native release. Use
separate empty output directories for replay and collection.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-source
python3 -B "$B/factor_compressed_report.py" --direct "$P/trials.jsonl.gz" "$OUT/report.json"
python3 -B "$B/factor_source.py" "$OUT/report.json" "$OUT/consumers.json"
cmp "$P/report.json" "$OUT/report.json"
cmp "$P/consumers.json" "$OUT/consumers.json"
python3 -B -m unittest discover -s "$B" -p test_factor_source.py
nice -n 10 python3 -B "$B/factor_compressed.py" --direct "$NEW/trials.jsonl.gz" \
  "$LOADER" "$WORKER" "$(cat "$WORKER/revision")"
```
