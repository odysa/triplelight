# WDBench under a 1 GiB query budget

On 11 selected Linux WDBench cases, the baseline policy **P matched 0**, the six-switch policy
**X matched 8**, and **X with loop guards matched 9**. The ninth answer was empty.
X and its extension each matched five nonempty answers totaling 18,807 rows per
interface. Two queries hit the engine memory limit under every setting.

The panel was selected from cases that hit the memory limit in an earlier embedded ID
run and had V3 reference answers of at most 100,000 rows. The design has one pass per
setting and interface, no held-out cases and no diagnostic timings.
It cannot establish a corpus-wide recovery rate, speedup or deployment default.

![Preflight and diagnostic calls, matches per interface and cases affected by each switch](flow.svg)

## Replay the arithmetic

Use Python 3.10 or newer in this directory. All inputs are local and require only the standard library.

```sh
python3 -IB replay.py
python3 -IB test_replay.py
python3 -IB replay.py --samples
```

The first command checks the pinned [projection](observations.json.gz), schedule, controls,
caps, recorded grades, worker boundaries and trace structure, then compares all four tables
and the figure byte for byte. The last prints 390 attempts as TSV with plan,
batch and proof markers. A blank `typed_rows` field means unavailable. A zero is a complete
empty answer. Use `--write` to regenerate the tables and figure.

The projection retains answer lengths and the original V3 and cross-interface grades.
It omits query text, answer terms, fingerprints, machine identifiers and times. Replay
trusts those grades. It checks lengths and recomputes counts. Regenerating answers and
verifying the original comparison require separate inputs. A match means the collector
reported a complete typed answer matching the V3 reference fingerprint under the
`isolated-v1` blank-node check. Incomplete observations remain in the denominators.

## Admission and diagnostic calls

The [32 sessions](sessions.tsv) used Linux worker revision
`ca204fa03acc0bff5975853b8c6246611ddd4445` and the `derived-55-v1` mapping
with 1,253,567,798 expected triples. Cardinality alone cannot certify graph identity.
The historical `guards` entry point used `--case-list reference-limits --trace-plan`.

| Phase | Interface | Attempts | V3 matches | Memory limit | Row cap | Byte cap | Restarts |
|---|---|---:|---:|---:|---:|---:|---:|
| Preflight | Embedded IDs | 30 | 13 | 8 | 9 | 0 | 0 |
| Preflight | HTTP | 30 | 13 | 8 | 2 | 7 | 7 |
| Diagnostic | Embedded IDs | 165 | 65 | 100 | 0 | 0 | 0 |
| Diagnostic | HTTP | 165 | 65 | 100 | 0 | 0 | 0 |

Preflight used no physical overrides. V3 covered 14 of its 30 cases. Admission required
13 matches outside `multiple_bgps/171` per interface and no reference or complete-pair
disagreement. That one overlapping case hit the memory limit in both preflights.
Other preflight labels are ordinals. All 13 complete pairs agreed. The other 17 were
incomplete, including seven HTTP byte-cap aborts that restarted the worker.
All session launchers returned zero. Worker exit −15 records SIGTERM after completion
or a byte-cap abort.

The diagnostic used the same 11 cases in fixed order in each fresh session. Embedded IDs
advanced through the 15 settings in [declared order](records.py), alternating with HTTP
in reverse setting order. The two interfaces recorded identical statuses and trace counters.
All 65 complete pairs agreed, including 25 empty answers. The 100 other pairs were
incomplete. These are paired observations of the same cases.

## Which switches changed completion?

P requested `--chain paid-pivots --product anchors --sip auto --anchor frontier --crj meeting`.
X added `--support bits --bridge bits --closed components --crj-select bound --path-factor both --disjoint 1`.
A plus adds one option to P. A minus omits one from X. The extra setting `X-combined`
replaced `--disjoint 1` with `--disjoint star-loop-guards`, retaining the star proof.

| Switch | Matches with P plus one | Matches with X minus one | Cases gained on addition and lost on omission |
|---|---:|---:|---|
| support | 3 | 5 | c2rpqs/273, c2rpqs/6, c2rpqs/152 |
| bridge | 1 | 7 | c2rpqs/217 |
| closed | 1 | 7 | paths/201 |
| crj-select | 1 | 7 | c2rpqs/176 |
| path-factor | 1 | 7 | c2rpqs/464 |
| disjoint | 1 | 7 | multiple_bgps/171 |

The [14 directed comparisons per interface](contrasts.tsv) distinguish cases that matched
on both sides, gains, losses and joint failures. No addition lost a match. The six gain sets
were disjoint. For each case and switch, let `M` equal 1 for a match and 0 otherwise.
The [interaction check](interactions.tsv) computes
`[M(X) − M(X−switch)] − [M(P+switch) − M(P)]`.
All 66 differences per interface were zero. This compares two backgrounds only.
The study observed 14 of the 64 switch subsets, plus the combined proof setting.
It did not isolate a loop-only treatment.

## What the counters show

* `X-combined` added the empty answer on `multiple_bgps/139`. Its loop marker recorded
  `Exhausted`, 2,807,145 rows examined, zero hits, skips or seeks and 98,328 bytes in
  the loop counter. Each interface also recorded eight empty-star proofs on
  `multiple_bgps/171`.
  `c2rpqs/462` and `paths/128` stayed over budget in all 15 settings.
* Of 165 traces per interface, 117 had no plan marker. All 24 matches among those
  were on the three support cases. The [marker totals](markers.tsv) count emitted
  records. An absent marker leaves the mechanism unconfirmed.
* Each interface recorded 30 CRJ batches. The 15 `fixed` records came from eight
  matches on `c2rpqs/176` and seven refusals on `c2rpqs/217`. All 15 `unbound`
  records came from refusals on `paths/128`. No batch was eligible, showed traversal
  events or fell back. There were no handoffs. The `crj-select` contrast shows a
  completion change without evidence of a meeting traversal.
* The worker used four Rayon threads, a 6 GiB cache, statistics off, a 60 s deadline
  with 2 s grace, a 300 s startup allowance and output caps of 100,000 rows and 32 MiB.
  Targeted advice left zero resident pages in six monitored files before each session.
  Startup and earlier requests could warm them.
* The worker cgroup had a separate 12 GiB limit, zero swap allowance and group OOM
  handling. Maximum diagnostic peaks were 9,598,648,320 bytes for IDs and
  9,604,358,144 bytes for HTTP, both under `X-bridge`. These lifetime peaks include
  charged file cache. They cannot measure per-query allocations. No worker reported a
  cgroup maximum event or OOM kill. Read-byte counters were unavailable. HTTP memory
  refusals carried status 503.

## Are these the same failures as in the earlier study?

The [empty-proof study](../wd-guards-01/README.md) used these same eleven queries.
Its W5 star setting and this study's X minus `crj-select` matched the same seven cases.
For both star alone and the combined proof, X and X-combined respectively matched one
more case than the corresponding W5 settings, `c2rpqs/176` with 1,134 rows.

The earlier experimental J71 build also matched `c2rpqs/462` with 21 rows and
`paths/128` with 276 rows. J71 had separate code-structure failures and remained
experimental. Neither case completed on this build under any of the 15 settings.
The overlap rules out treating these panels as independent samples. The builds,
collectors and requested policies differ, so this comparison cannot isolate a cause.

From this directory in the repository, run `python3 -IB test_panel.py` to check
the case sets and successful row counts for each interface across both public archives.
The comparison uses the original grades and checks no answer terms.
