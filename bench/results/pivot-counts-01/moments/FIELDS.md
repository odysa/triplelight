# Reading the aggregate record

All leaf values are nonnegative integers. Counts are unweighted unless the field explicitly counts occurrences. Ordered vectors use the conventions below.

| Field | Order or definition |
| --- | --- |
| `controls.local` | Development passes in order. Each row records the attempted prefix of format, focused tests, lint, RDF check, structural check and build. A nonzero exit stops that pass. |
| `controls.format_control`, `controls.final` | Base formatting exit, then separate acquisition-side test, lint and build exits. |
| `acquisition.attempt_rc`, `measured_children` | Original attempt followed by retry. |
| `acquisition.limits` | Cgroup bytes, swap bytes, allowed CPU count, Rayon workers, cache target MiB, wall budget seconds and nominal poll period ms. |
| `acquisition.snapshots` | Initial, after build, after screen, final. Memory events follow low, high, max, OOM, OOM kill and group kill. Peaks are bytes. |
| `build`, `query` | The second child runs the pair screen. Trace times are cumulative in report order. Blocks are input and output. User and system microseconds are rounded from child usage. |
| Sample fields | Current min, current max and sampled directory maximum use bytes. Near max includes at least 99% of the memory limit. Largest gap includes the initial and terminal partial intervals. |
| Receipt fields | Present bytes equal preexisting logical file sizes plus stdout, stderr, sample log and any newly published sidecar. The next stage also sees the prior receipt and file metadata. |
| `screen.families`, `totals` | Report row order. Columns count requests, requests with a free pair, occurrences and whole requests. |
| `screen.directions` | Outgoing stars, mixed direction and incoming stars. |
| `screen.reference_sources` | Primary alone, HDT scan alone, HDT join alone, scan plus primary, join plus primary and threshold only. The `checks` vector separates exact and threshold-only comparisons. |
| `layers` | Prefix lengths zero through six. Each `whole` vector gives certified within, certified above, points among exact references and width sum over those exact references. |
| `hist` | Three decision rows in order within, above and unresolved. Each row counts points, open zero shifted, open zero other, positive open shifted and positive open other. |
| `width`, `narrowed` | Width sums upper minus lower over pairs. Narrowed counts strict inclusions against the previous prefix, or improvements from the named ablation to the full method. |
| `exploration.subsets` | Increasing binary masks from zero through all six flags. The low bit denotes the first flag. Columns count occupied cells, nonempty directional entries, within, above, points, open zero, shifted, width sum and intervals strictly wider than the full method. |
| `synthetic.successful` | Graph import, verification, summary build and screen. |
| `synthetic.refused` | Publication, configuration, input, corruption and foreign snapshot controls. |
| `synthetic.by_mask` | Bits, builds, interval rows, repeated arms and points. Fixture mixes vary between rows. Each build supports one projection per prefix including zero and the original depth. |

For `r` retained predicates and `b` flags there are `c = 3 × 2^b` allocated cells. Each cell has two directional columns per retained predicate and two residual columns. The observed slot representation takes `48 × c × 2 × (r + 1)` bytes. With `z` nonempty entries, file accounting is `53 + 16r + 8c + 4 + 24z + 32` bytes for the header, retained predicates, populations, entry count, records and checksum.

For the exploratory diminishing-returns check, let `f(S)` count settled pairs using flag subset `S`. For each unordered pair of distinct flags outside `S`, compare the gain from adding the first flag before and after the second. A strictly larger gain after the second violates submodularity. Six flags yield `15 × 16` elementary comparisons.

## Interval semantics

Two constant-predicate patterns share one pivot variable and have distinct free leaves. Bag cardinality sums the products of directional degrees over pivots. Leaves may bind equal terms. A local pair gives no general bound on the surrounding expression. A whole case consists solely of the eligible pair in one group.

Within means upper endpoint at most 100,000. Above means lower endpoint greater than 100,000. Otherwise the decision remains open. A point has equal endpoints. Open zero means a zero lower bound and positive upper bound. Shifted means `1 + U <= 4(1 + L)`, a factor-two envelope for the geometric midpoint on counts plus one. This measures uncertainty. It gives no empirical estimate of prediction error.

Each pivot has a subject-only, object-only or shared role. The flags are outbound and inbound for each of the two most frequent predicates, then outbound for the third and fourth. Within a role, remove a flag by combining cells with identical remaining flags. Add populations, supports, totals and square sums and take the larger maximum.

For each cell, packing compares concentrated degree sequences in matching and opposite order. The centered bound uses integer Cauchy–Schwarz with nonnegative and total-product limits. The prototype intersects those intervals before summing. Every ablation uses the square sum for a repeated tracked arm and preserves known absence.
