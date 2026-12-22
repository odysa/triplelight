# Independent audit of the four guard policies

The [forecast](role-fold.md) precedes the measured release. All four
arms run the same 46 panels and both path forms, with 24 jobs per
panel and path form. The [checker](role_fold_native.py) authenticates
the campaign against the G14 image and request inventory before
reading its results. It reconstructs every request from the original
weighted formula. Synthetic input images are bound to the independent
[build archive](role-guard-replay.md), including endianness, predicate,
partition and ordered selection.

```text
Before      one measured guard -> compare with ordered logical forecast
After       ordered forecast -> literal suffix and memory replay
            4 measured arms -> compare with every replay field
                             -> compare non-timing fields between arms
```

## Accepted differences

The four arms agree on mass, directional event counts, rounds, starts,
ends, meetings and identity credit. No attempt is dropped for failing
a limit. A failure rejects this complete campaign. The checker also
requires identical non-timing fields across the arms, with these
exceptions.

* The policy name and the explicit `fold` record identify the chosen
  rules. Check every registered field and require no overflow fallback.
* Narrowing can reduce the logical high-water mark and peak occupied
  or usable payload bytes for the direct and discovery tables.
* Folding can reduce explicit paying tests, total tests and tests that
  cost no advances. Every omitted test must come from reuse.
  Skipped identities never counted as tests.
* The number of literal membership probes can vary across processes
  in Meeting. Record each change by arm, input and slot. All other
  policies must report zero. The bound below is an additional
  physical diagnostic and was not preregistered.

All allowed changes to logical records, visits and fold counters must
match the exact independent forecast, including repeated owner probes.
The two table byte changes are checked only for direction. These are
payload charges and exclude hash metadata and allocator effects.
The time fields `ns`, `open_ns` and `prepare.ns` are not compared.
Event totals cannot prove equality of each actual event in order.

### Randomized table iteration

The initial audit at `d0defb12b` required all unregistered physical
fields outside the listed selection and table costs to agree. That
extra check failed for `narrow/star/role-citations/18`. Membership
probes increased from 128,570 to 128,779. The search event counts,
peaks and all preregistered counters agreed. No forecast changed.

On worker `19ea09492`, `Discovery::overlaps` in
`bench/vldb/unified/hybrid/reach/witness.rs` iterates the smaller
literal hash set until the first common member. Order can differ
across processes. For smaller size $s$ with $k>0$ common labels,
the scan needs between one and $s-k+1$ probes. An unsuccessful
scan always needs $s$. Within a paid round, fresh literal probes
use the same forward then reverse order regardless of table order.

The following conservative aggregate test needs only the frozen
prices. For a run with peak $P$ logical records, both sets coexist
at any initial overlap check, so $s\le\lfloor P/2\rfloor$. There is
at most one such scan per explicit test and one fresh probe per
paid event. The number of meeting certificates lower-bounds probes.
Only a successful initial scan can introduce an order discrepancy,
and those scans form a subset of meeting certificates. For two
arms with $M$ unchanged meeting certificates and smaller peak $P$,
the absolute probe difference is at most
$M\max(0,\lfloor P/2\rfloor-1)$. Both limits apply to a stable
traversal and payload counts that charge each stored literal.
The report preserves the two observed values in `probe_changes`
instead of attributing a favorable or unfavorable change to an arm.

## Complete replay

The [index](../../bench/results/role-recovery-v9/index.json) covers
368 compressed panels and 44,528 original files. All 8,832 attempts
completed. The [audit](../../bench/results/role-prefix-panels/fold-audit.json)
from the archive matched the independent replay of the original files
byte for byte. Each peak column counts jobs whose logical high-water
mark decreased from Selected. Fold jobs used at least one closed suffix.

| Inputs | Arm | Jobs | Explicit tests | Fold jobs | Lower peaks | More probes | Fewer probes |
|---|---|---:|---:|---:|---:|---:|---:|
| Ordinary | Selected | 1,248 | 305,616 | 0 | 0 | 0 | 0 |
| Ordinary | Narrow | 1,248 | 305,616 | 0 | 1,128 | 29 | 19 |
| Ordinary | Fold | 1,248 | 195,212 | 780 | 0 | 29 | 19 |
| Ordinary | Combined | 1,248 | 154,200 | 856 | 1,128 | 22 | 26 |
| Additional | Selected | 960 | 338,028 | 0 | 0 | 0 | 0 |
| Additional | Narrow | 960 | 338,028 | 0 | 456 | 0 | 0 |
| Additional | Fold | 960 | 331,847 | 41 | 0 | 0 | 0 |
| Additional | Combined | 960 | 328,799 | 41 | 456 | 0 | 0 |

Projection and folding interact. Projection alone removed no explicit
tests. With folding active it removed another 41,012 ordinary and 3,048
additional tests by reducing the cost of inspecting a closed horizon.
On the additional inputs the combined arm covered 9,241 suffix slots,
of which 12 were skipped identities. Subtracting all slots from the
control would overstate the reduction.

The ordinary and additional cohorts paid 859,395,126 and 11,222,217
traversal events **per arm**. Both projected arms additionally tested
780,994,170 and 9,045,280 arrivals against demand. In particular, a
smaller number of pair tests alone is weak evidence about CPU time.
All 80 probe increases and 64 decreases remain in the audit. This
comparison supplies no justification for changing a default.

## Replay

The pinned forecast is `b9d2f05bf247f6e7f0f9724b6732d2b3828281b6`.
The worker source is `19ea09492d0bc2d21b74e728a04e0c09177d0d57`
and the binary SHA-256 is
`0cab90bee1bfbeca2bfe914ec526bbcabff0cb6f7640c97e6e49aa78cd9b2899`.
From the repository root, replay the published index and compare the report.

```sh
python3 -B -m unittest docs.vldb.test_role_fold docs.vldb.test_role_fold_native
archive=bench/results/role-recovery-v9
index=5a17c40c1feeb1096d84d35b179329934796197329ad416417524ecb2eec322d
python3 -B -m docs.vldb.role_fold_native "$archive" --manifest "$index" | cmp - bench/results/role-prefix-panels/fold-audit.json
```

For a local copy of the original folders omit `--manifest` and its
argument. This checks the original binary and both launch scripts by
content. Use `--builds-file` with a copy of `guard-builds.json.gz` if
the G14 build archive is elsewhere. The `--partial` option reports
completed jobs on an incomplete local snapshot. It never marks the
8,832-attempt comparison as complete.
