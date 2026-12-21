# Reusing mandatory join weights across OPTIONAL corrections

`TL_OPTIONAL_MASS=joined` extends the [merged posting schedule](factor_union.md)
to components with at least two mandatory patterns. The [existing proof](optional_mass.md)
requires private leaves, a certainly bound root, independent
components and global bag COUNT. Projection, DISTINCT, filters,
nullable roots and shared leaves remain outside this proof.
All previous schedules stay independently selectable.

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Mandatory source scan] --> B[Join weight per root]
        B --> C[Mandatory total]
        D[Exception owners] --> E[Recompute mandatory weights]
        E --> F[Add excess copies]
        C --> F
    end
    subgraph After
        G[Same mandatory scan] --> H[Live root and weight]
        I[Distinct OPTIONAL heads] --> J[Aligned degrees at this root]
        H --> J
        J --> K[Pad each group then multiply]
        H --> L[Add weighted copies once]
        K --> L
    end
```

The forced exception schedule computes a mandatory baseline and
then scans every potentially repeating OPTIONAL occurrence. Each
repeated degree needs a mandatory weight lookup, even when that
root has already contributed to the baseline. With several
mandatory patterns, obtaining the baseline already requires a scan.
Keep the live weight for the duration of each scan step. Seek
lagging OPTIONAL heads to the current live root. Hold any larger
keys unchanged. The [same head representation](factor_union.md)
shares directed postings across independent occurrences while
preserving all their factors in the group product.

For root k let w(k) be the product of its mandatory degrees and
F(k) the product over OPTIONAL groups of the larger of one and
the group's degree product. Its contribution is

```text
w(k) + w(k) (F(k) − 1).
```

Every group keeps its own independent variables. A zero inside
a group removes all partial choices from that group and leaves
one padded result. Reaching a missing sibling after a large
intermediate multiplication still produces exactly that result.
A correction requires a live key and at least one degree greater
than one. A pending head above the current key proves zero for
its posting there. A consumed head advances only at the next
live key. These two facts account for every correction exactly once
through the final representable key. Exhausted heads remain empty
and the mandatory scan still completes. A group containing only
unary guards cannot add a copy.

The descriptor and head reservation rules are unchanged. The
syntactic upper bound now includes every pattern on the optional
side of each multi-pattern base with at least one binary OPTIONAL.
Refusal selects the existing two-cursor policy before dictionary
or graph access. A failed ordinary descriptor reservation declines
the whole optimization. No root map or witness rows are materialized.
A held weight is a scalar. In addition to the earlier fields the
plan records the number of activated joined components, surviving
distinct roots and their complete mandatory probe cost, including
unsuccessful roots. Unary-only arms need no heads and use the
baseline. Single mandatory postings keep the earlier schedules.

## Logical work

Compare three successful complete schedules on one fixed snapshot.
D and E force direct counting and exception ownership respectively.
W uses the joined schedule. As in the [race model](factor_race.md)
a logical probe is one seek or count. The model excludes backend
work within a probe, dictionary lookups, scalar arithmetic and
head inspections. The mandatory access order is identical across
these schedules. B includes all mandatory totals, source seeks
and degrees, early exits on failed joins and the terminal seek if
needed. For n ≥ 2 mandatory patterns let d count surviving roots.
Then B ≥ nd, since each survivor requires a source seek and the
other n − 1 lookups. A binary source also requires a degree.
When d is zero all three methods stop after B.

Let m count resolved binary OPTIONAL occurrences, q the number
of distinct directed postings and g the number of resolved
unary guards. Missing dictionary terms contribute zero without a
count call. For each distinct posting i, pᵢ is its root count,
tᵢ indicates a terminal seek when fully scanned and aᵢ counts
its roots shared with the surviving mandatory domain. Let z
count live roots where any OPTIONAL degree exceeds one.
For d > 0 the executor satisfies

```text
D = B + (m + g)d
B + Σᵢ(max(1,aᵢ) + aᵢ) + gz ≤ W
W ≤ B + Σᵢ(min(d,pᵢ + tᵢ) + aᵢ) + gz
W ≤ min(E, max(1,(n + 2q)/(n + m)) D).
```

Each distinct resolved posting pays a first seek even when empty.
Each aligned key has its own successful seek and one degree.
Successful seeks return strictly increasing keys. Each posting
pays at most one seek per live root and at most one per possible
result plus its terminal seek. If the posting ends at the largest
identifier the cursor can never seek beyond it. This proves both
sides of the interval including the case where every head is
aligned. Every root with a repeated degree pays all g guard
checks, even when a grouped conjunction fails.

For the exception comparison, sum P and T over the m occurrences
including duplicates, counting respectively roots and terminal
seeks. The exception route pays

```text
E ≥ L = B + 2P + T + (n + g)z.
```

It counts every visited binary degree. The first repeating owner
of each of the z live roots also pays all mandatory and guard
lookups. Later owners can stop at an earlier repeated spoke.
The interval's upper endpoint is at most L because aᵢ ≤ pᵢ.
The same endpoint is at most B + (2q + g)d. Combining this with
B ≥ nd and the formula for D gives the ratio. The coefficient is
tight in the limit when n mandatory unary supports and q distinct
binary OPTIONAL supports coincide densely, m = q and g = 0.
Repeated directed predicates with 2q ≤ m guarantee W ≤ D.
Component bounds add through a common first zero. The separate
single-mandatory schedules retain their own bounds.

## Independent checks

The [reference model](factor_joined.py) constructs the expected
bag contribution directly for every live key and walks an
independent set of posting positions. It checks the two-sided
interval including the optional maximum key. A fixed unary and
a binary mandatory vector each have positive total with possible
empty intersection. Optional degrees range from zero through two.
The [aggregate evidence](../../results/optional-joined/reference.json)
crosses group boundaries, an alternating optional guard and the
possible terminal key over 355,184 assignments.

| Binary occurrences | Keys | Assignments | Above D | Below D and L |
| --- | ---: | ---: | ---: | ---: |
| None | 3 | 728 | 0 | 0 |
| A | 3 | 19,656 | 8,352 | 2,688 |
| A B | 2 | 15,552 | 10,000 | 728 |
| A A | 3 | 39,312 | 0 | 19,296 |
| A B C | 2 | 279,936 | 209,376 | 5,584 |

The static WDBench census finds 84 additional COUNT rewrites,
including 20 with earlier SELECT resource failures. Of 64 known
SELECT lengths, 36 have matching archived Jena bag lengths
totaling 92,199 rows. Six appear in the earlier selected screen.
Together with the 207 single-mandatory cases, this accounts for
291 of the 459 eligible rewrites. Another three have only guards
and 165 are mandatory products. This is syntactic applicability.
The remaining unknown counts stay unresolved.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-joined
python3 -B "$B/factor_joined.py" --pinned "$QUERIES" > "$OUT/reference.json"
cmp "$P/reference.json" "$OUT/reference.json"
```

## Diagnostic design fixed before capture

Keep all 18 [previous cases](factor_union.md), the same two graphs,
loader, memory limits and measurement protocol. Add six cases for
dense alignment, duplicate domains, a failed grouped owner, a
binary source, a disjoint mandatory join and a guard-only arm.
The earlier joined-base case and the five new cases with binary
OPTIONAL postings form the active set at each scale. Keep all
other cases as controls. Force direct, exceptions, race and joined
in four rotations with paired plain and traced workers, each
issuing an initial and a repeat request. The 1,536 worker starts
cover 3,072 requests. Preserve every scheduled outcome.

Check prior graph and store hashes, forced probe totals and
the unmodified single-posting and merged schedules. For each
joined case derive B, d, z, individual support overlaps, all
degrees, corrected roots and the exact forced counts from the
synthetic RDF set. Check both sides of the probe interval, every
degree charge and the remaining seek count. Record lower medians
over four observations per mode and phase, comparing with the
paired race and the cheaper forced arm per metric. Retain ties,
zero denominators, negative results and the cost of tracing.
This diagnostic uses one low-priority worker on a shared host.

## Paired diagnostic

The [capture](../../results/optional-joined/trials.jsonl.gz) contains
3,072 matching typed counts. The [reduced record](../../results/optional-joined/report.json)
retains all controls and both graph scales. The earlier probe
counts, graph hashes and store hashes matched. Explicit mapping
enumeration on the new cases also produced the construction counts.

At each scale the six active cases all used fewer probes than
race. Against the better forced method two used fewer, two tied
and two used more. The lower median ratio was one at both scales.

| Roots | Direct probes | Exception probes | Race probes | Joined probes | Maximum vs cheaper forced |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 1,024 | 18,514 | 32,106 | 29,412 | 16,642 | 1.49963 |
| 16,384 | 294,994 | 508,266 | 459,491 | 262,402 | 1.49998 |

On the larger graph the disjoint mandatory join had zero live
roots and took exactly 32,771 probes under both forced modes
and the joined operator. Its paired race needed 65,539 probes.
The fully aligned case paid 98,211 probes, exactly the lower
and upper bound, against 65,475 direct. Two independent uses
of one dense posting instead tied direct at 65,539 probes.
The case with a failed group paid 32,883 against 32,965
exception probes and 81,923 direct.

All active initial queries read as many index bytes as the
cheaper forced method for that metric. The large failed group
read 118,433 bytes against 124,093 for race. All other active
initials tied race. Repeats needed no additional index bytes.
The OS attributed zero disk reads and page-ins throughout.

Each cell below shows the lower median and maximum paired ratios
over the six cases. The first two columns of ratios use the
cheaper forced method per metric. All times use plain workers.

| Roots | Request | CPU | Elapsed | CPU vs race |
| ---: | --- | ---: | ---: | ---: |
| 1,024 | Initial | 1.032 / 1.062 | 0.994 / 1.131 | 0.736 / 1.033 |
| 1,024 | Repeat | 1.229 / 1.565 | 1.224 / 1.562 | 0.598 / 1.408 |
| 16,384 | Initial | 0.938 / 1.568 | 0.941 / 1.619 | 0.514 / 1.084 |
| 16,384 | Repeat | 1.048 / 1.637 | 1.005 / 1.664 | 0.495 / 1.445 |

Large aligned repeat CPU was 10,785,500 ns against 6,590,459 ns
direct. The binary source with only 32 live roots lost to the
race on repeated CPU at both scales despite using 163 probes
against 260 for race. Transport CPU medians were 9,167 and
11,667 ns. Median tracing CPU ratios over the 24 arm and case
pairs were 1.249 and 1.279 for the small initial and repeated
requests, then 1.035 and 1.006 on the large graph. The largest
traced-to-plain elapsed ratio was 109.296 on a small repeat.
Timing and trace overhead on this shared host remain confounded.
The negative comparisons are retained and the mode stays opt-in.

## Reproduction

Build worker revision `9e751d7edd3b94842631a9883f112c8fd2cf88f4`
using the [race panel recipe](factor_race.md) and its loader.
Replay the archive in an empty output folder.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-joined
python3 -B "$B/factor_race_report.py" --joined "$P/trials.jsonl.gz" "$OUT/report.json"
cmp "$P/report.json" "$OUT/report.json"
python3 -B -m unittest discover -s "$B" -p test_factor_joined.py
```

For a fresh diagnostic on Darwin, use another empty output folder.

```sh
nice -n 10 python3 -B "$B/factor_race.py" --joined "$NEW/trials.jsonl.gz" \
  "$LOADER" "$WORKER" "$(cat "$WORKER/revision")"
python3 -B "$B/factor_race_report.py" --joined "$NEW/trials.jsonl.gz" "$NEW/report.json"
```
