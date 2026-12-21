# Intersecting mandatory roots with the union of private OPTIONAL supports

`TL_OPTIONAL_MASS=union` adds a schedule for one mandatory posting
and two or more potentially repeating OPTIONAL postings. It uses
the existing [private-star proof](optional_mass.md), including its
requirement that every leaf variable is private across the entire
query. The [single-posting intersection](factor_intersection.md)
still handles exactly one repeatable OPTIONAL. Other components
retain their earlier behavior. All experimental routes are opt-in.

## Execution before and after

```mermaid
flowchart LR
    subgraph Before
        A[Several repeatable OPTIONALs] --> B[Race two complete accumulators]
        B --> C[First complete total]
    end
    subgraph After
        D[Reserve descriptors and posting heads] --> E[Distinct directed postings]
        E --> F[Hold each next root or degree]
        F --> G[Minimum pending root]
        M[Mandatory cursor] --> H[Alternate seeks]
        G --> H
        H -->|meet| I[Pad each OPTIONAL group after multiplying its degrees]
        I --> J[Add excess copies to the mandatory total]
        D -->|no room for heads| B
    end
```

Consider two independent private variables using the same predicate
and direction at a root of degree d. Their combined multiplier is
max(1,d) squared. Reading one degree suffices, but both occurrences
must enter the product. In a grouped right side a missing sibling
can make the entire group fail. The left binding then survives
exactly once for that group, even when another sibling has many
matches. Other groups still supply their own multipliers.

### State and access

One charged entry per optional atom holds an unresolved next key,
an exhausted marker, a scalar degree, a unary guard or a reference
to the first identical directed posting. The reference shares
physical access only. Inverse and forward occurrences of the same
predicate remain distinct. Equality of observed degrees or equal
terms in leaf positions never licenses sharing.

For a seek target, advance only the distinct postings whose pending
key is too low or whose degree was just consumed. Keep all larger
keys. The minimum pending key gives the next root of the union.
Use strict alternation with the mandatory cursor, starting on the
mandatory side and continuing the alternating turns after a match.
At a meeting read the degrees of all aligned physical postings.
Every other repeatable posting has degree zero at this root. If
the maximum aligned degree is one, the mandatory baseline already
accounts for this key. Otherwise evaluate the groups in their
original order, looking up the unary guards and any needed
mandatory degree. Add the checked excess once per matched root.

The first pending key on each posting certifies absence up to that
key. Advancing the mandatory cursor past a pending key discharges
the whole intervening gap. A consumed root cannot be revisited.
Every nonzero correction requires at least one degree above one
and mandatory membership, so the ordered intersection covers it.
Exhausting either side leaves only zero corrections. Equality at
the maximum key ends the walk without incrementing it.

The syntax proof bounds the largest optional width among components
with one mandatory and at least two binary optional spokes. Reserve
that many entries in addition to the ordinary descriptor reservation,
before compiling constants. The width includes aliases and guards.
The entry size on the diagnostic machine is 16 bytes. Only one
component's head vector is live. A head refusal selects the earlier
two-cursor schedule before accessing data. A failed descriptor
reservation instead declines the entire factorized opportunity.
Cancellation and storage errors abort both routes. Backend cursor
state, tracing, stack variables and caches are outside the descriptor
ledger. Work includes all snapshot seeks and degree calls.
Each union seek inspects at most 15 heads, including retained ones.
Those inspections affect CPU without issuing logical probes.

Plans record `heads_bytes` and `heads_refused` with the existing
descriptor fields. A union contributes one to `unions` and
`intersections`. The `sources` and `aliases` totals split repeated
posting occurrences into distinct accesses and additional uses.
The `repeated` counter counts observed nonunit physical degrees at
meetings. A positive group product correction counts once per root.

## Probe bound with repeated directed postings

As in the [race proof](factor_race.md), one logical probe is a
cursor or snapshot seek or count, including terminal seeks. The
graph is fixed and the comparison concerns successful complete
executions on a single component. The result concerns work at this
interface. Wall time, memory traffic and bytes read can differ.

Let D denote forced direct work, E the forced exception work and W
the union schedule. Empty mandatory input ends at the common setup.
For positive input, d counts distinct mandatory roots, t indicates
its terminal seek, and b indicates a binary mandatory posting.
There are m ≥ 2 resolved repeatable optional occurrences, q ≤ m
distinct directed postings among them and g other resolved unary
guards. Missing constants incur no degree call. Across all m
occurrences including duplicates, P sums distinct roots per posting,
T counts terminal seeks and Z counts roots with degree above one
per posting. Let z count distinct mandatory roots with at least
one nonunit positive optional degree.

```text
D = 1 + (1 + m + b + g)d + t
E ≥ L = 1 + 2P + T + Z + gz
W ≤ min(1 + (1 + 2q + b + g)d + t, 3L/2)
W ≤ min(max(1,(1 + 2q)/(1 + m))D, 3E/2).
```

For the lower bound L, the exception route reads each optional
root and degree separately for every occurrence, including aliases.
Every repeated occurrence pays for mandatory membership. At each
of the z keys the first repeated owner checks all unary guards.
Its group can later fail. Early termination after encountering
a previous owner affects only later occurrences. A resolved empty
posting pays for its terminal seek.

For the direct comparison, each union turn follows a different
successful mandatory seek. At most q posting seeks occur on that
turn. The d mandatory keys allow at most q degree reads apiece,
plus b + g remaining probes. This gives the first upper bound
on W. Dividing by D and accounting for the common positive setup
gives the second. In particular, 2q ≤ m implies W ≤ D.

For the exception comparison, there are at most P + 1 mandatory
seeks. After the first, each follows a distinct successful union
root. Physical optional seeks total at most P + T, and degree
reads at most P. Additional mandatory calls occur only at the z
keys and cost at most Z. Guard calls cost at most gz. Thus

```text
W ≤ 2 + 3P + T + Z + gz.
```

This is at most 3L/2 if T + Z + gz ≥ 1. Otherwise every posting
ends at the maximum key and has no repeated degree. With at least
two occurrences, the union has at most P − 1 distinct roots because
all include that last key. This saves one mandatory seek and gives
the inequality also in this last case.

For m distinct densely aligned postings over unary mandatory
roots with no guards, the ratio to D approaches (1 + 2m)/(1 + m).
The method can therefore perform substantially more work than
direct. Charges and the corresponding component bounds add over
independent stars up to a common first zero. Components falling back
to the race retain that schedule's separate guarantee.

## Logical checks

The [model](factor_union.py) checks 380,160 assignments.
Use unary or binary mandatory degrees, optional degrees from zero
through two, every boundary between groups, and an optional pair of
guards with one alternating between match and miss. Cross these
choices with a possible final maximum key. The model computes the
answer directly from the Cartesian multiplicities and separately
walks the held posting positions. The [aggregate record](../../results/optional-union/reference.json)
includes every family.

| Ordered postings | Keys | Assignments | Above direct | Above min(D,L) |
| --- | ---: | ---: | ---: | ---: |
| A B | 3 | 204,120 | 110,404 | 143,506 |
| A B C | 2 | 151,632 | 98,924 | 112,972 |
| A A | 3 | 7,560 | 0 | 0 |
| A B A | 2 | 16,848 | 4,264 | 4,824 |

The final column uses an analytical lower bound on E and cannot
establish a measured loss against E. The 3L/2 comparison attained
equality in 440 assignments. The executor tests exercise storage
errors after a prefix, cancellation, a refused scratch reservation
one byte below the requirement, exact fit, high identifiers,
overflow, opposite orientations, failed earlier groups and repeated
domains from width three through sixteen.

The static scan of the pinned WDBench source finds 94 COUNT mirrors
with at least one multi-posting component. Two also have a
single-posting component. Together the two rules cover 207 of the
459 previously eligible rewrites. Three of the 94 have repeated
directed posting domains. Earlier SELECT lengths are available
for 77 and the archived Jena bags confirm 19 lengths totaling
52,967 rows. One query occurs in the earlier selected screen.
This analysis uses query text and receipts only and leaves all
unavailable SELECT counts unresolved.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-union
python3 -B "$B/factor_union.py" --pinned "$QUERIES" > "$OUT/reference.json"
cmp "$P/reference.json" "$OUT/reference.json"
```

## Diagnostic design fixed before native capture

Keep both synthetic graph files and all twelve earlier cases.
Add six queries using the same triples to test fully aligned
supports, a grouped conjunction, a failed group followed by an
independent copy, a binary base with overlapping degrees, fifteen
copies of a single directed posting and two copies of a concentrated
spike. There are nine multi-posting, seven single-posting and two
other controls at each scale. Compare direct, exceptions, race and
union in four rotations. Use the same loader, fresh single-process
workers, paired plain and traced observations, budgets, initial
and repeated requests and lower medians of four as the
[previous protocol](factor_intersection.md). The 1,152 workers
account for 2,304 requests. Preserve all scheduled failures.

Verify the old control probe totals and store file hashes. Rebuild
the synthetic root degrees directly from the generated RDF set.
Check every active count, meeting, physical repetition, correction,
guard, alias and charged head size. Reconstruct D, E, L and both
upper bounds independently. On the nine multi-posting cases
contrast the candidate against the paired race and the better
forced arm per metric. Keep zero denominators and the other nine
cases as controls. The experiment is diagnostic on a shared host.

## Paired diagnostic

Every one of the 2,304 scalar requests in the [capture](../../results/optional-union/trials.jsonl.gz)
returned the constructed typed count. The [reduced record](../../results/optional-union/report.json)
contains both scales and all controls. Store hashes and the earlier
control probe counts matched. The nine multi-posting cases at each
scale used fewer probes than their own paired races. Six also beat
both forced methods, while the other three lost to one of them.

| Roots | Direct probes | Exception probes | Race probes | Union probes | Median vs cheaper forced | Maximum vs cheaper forced |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1,024 | 44,050 | 94,073 | 54,614 | 15,006 | 0.865 | 1.66623 |
| 16,384 | 704,530 | 1,491,833 | 853,343 | 230,046 | 0.865 | 1.66664 |

Totals sum the nine cases. Ratios compare within each case. The
double spike took six probes against eleven for exceptions and
twenty for race. On the larger graph, sharing fifteen occurrences
took 49,154 probes against 262,146 direct and 1,196,048 exception
probes. Two distinct aligned postings instead needed 81,922
probes against 49,154 direct, close to the 5/3 limit.

The following ratios use the cheaper forced method per case and
metric. Each cell gives the lower median and maximum over the
nine active cases. CPU wins count strictly lower paired CPU
medians. There were no CPU ties. All timings use plain workers.

| Roots | Request | CPU | Elapsed | CPU wins vs cheaper forced | CPU wins vs race |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1,024 | Initial | 1.019 / 1.227 | 1.027 / 1.321 | 3 | 5 |
| 1,024 | Repeat | 0.994 / 1.609 | 0.994 / 1.656 | 5 | 8 |
| 16,384 | Initial | 1.006 / 1.635 | 1.004 / 1.645 | 4 | 6 |
| 16,384 | Repeat | 0.988 / 1.838 | 1.079 / 1.851 | 5 | 8 |

On dense aligned postings at the larger scale, repeated union
CPU was 6,451,458 ns against 3,510,834 ns direct. For binary
overlap on that graph, the union used 148 probes against 147 for
exceptions but read 22,474 index bytes against 14,086. Overall,
initial index bytes tied the better forced arm in all nine
small cases and five large ones. Four large cases read more.
All active repeats read zero additional index bytes. The OS
attributed 4,096 disk bytes in each of four traced initial
requests at the smaller scale, including three controls. Every
other request had zero attributed reads. None incurred page-ins.

Transport CPU lower medians were 7,000 and 8,000 ns. Over the
36 active arm and case pairs per scale, median tracing CPU
ratios were 1.176 initial and 1.097 repeated on the smaller
graph, then 1.033 initial and 1.035 repeated on the larger.
The largest ratios were 1.786 for CPU and 1.999 for elapsed
time. Host contention and tracing overhead remain confounded.
This shared-host study supports the logical comparison and
shows its limits as a predictor of storage reads and CPU.

## Reproduction

The measured source revision is
`31b671b57574ee4898f886c9a3fcf35efbf18bb7`.
Use the [race panel](factor_race.md) build recipe and loader at
this new worker revision. Replay the archive in an empty output
folder, keeping the original evidence intact.

```sh
B=bench/vldb/wdbench
P=bench/results/optional-union
python3 -B "$B/factor_race_report.py" --union "$P/trials.jsonl.gz" "$OUT/report.json"
cmp "$P/report.json" "$OUT/report.json"
python3 -B -m unittest discover -s "$B" -p test_factor_union.py
```

For a fresh diagnostic on Darwin, set `NEW` to another empty folder.

```sh
nice -n 10 python3 -B "$B/factor_race.py" --union "$NEW/trials.jsonl.gz" \
  "$LOADER" "$WORKER" "$(cat "$WORKER/revision")"
python3 -B "$B/factor_race_report.py" --union "$NEW/trials.jsonl.gz" "$NEW/report.json"
```
