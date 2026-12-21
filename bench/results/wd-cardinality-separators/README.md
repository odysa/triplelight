# Conditional residual cardinality registration

Use the frozen [direct roster](../wd-cardinality-hdt/README.md) and
[preexisting reference classification](../wd-cardinality/README.md).
Selection does not inspect results of the new interpreter. This extension
was designed after the earlier residual interpreter, so it is a separate
diagnostic. There is no exposure of benchmark answers to either Java arm.

## Assignment

Start from the 1,459 direct forms. Keep those outside the original
55-case residual extension with a star-scan syntax rejection, no prior
known exact length and no earlier Jena row threshold. The prior
classification is the same version used to prepare that registration.
Newer independently developed bounds and native pressure indicators
do not remove cases. This yields **165** focused controls. Include all
55 original residual questions to compare overlapping evidence. The
220 assignments retain the historical corpus rank order, with neither
success nor syntax filtering after assignment.

| Cohort | Assigned | Accepted syntax | Nested rejection |
|---|---:|---:|---:|
| Focus, multiple BGP | 36 | 36 | 0 |
| Focus, OPTIONAL | 129 | 128 | 1 |
| Earlier extension plus 14 typed controls | 55 | 54 | 1 |
| All | 220 | 218 | 2 |

The same two evaluation arms are executed on alternating positions.
At even zero-based positions the unsplit arm executes first, then the
separated arm. At odd positions this order reverses. Each gets an
independent 2.5 s cooperative deadline and equal work caps. Parsing and planning run separately for each arm with empty memo tables. The graph mapping and JVM
are shared. Do not use this comparison for latency or throughput claims.
A single 1,300 s wall guard covers 1,100 s of nominal cell budgets,
startup, checks and output. Graph hashing and compilation are additional
before the guarded JVM. No retries replace refusals.

The [method and proof](../../../docs/vldb/cardinality/separators.md) distinguish
a connected residual with a bound separator from an arbitrary optional arm.
Both interpreters are independent of TripleLight's engine. They share
an ARQ syntax reader, dictionary mapping and interpreter primitives with
each other. Agreement between the two is a differential check of the
factorization step. Independently typed control counts, prior thresholds
and overlaps with the earlier subject and suffix checks are reported
separately.

## Adversarial controls

The tiny graph and 410 explicit bag generators are inherited from the
first study. Append 3,000 ordered patterns. Each of 1,000 triples of
atoms gives three optional arms, a compound and a simple arm, or a
required second atom followed by two arms. Further controls force a
wide `4^32` product, fallback over a disconnected member and explicit
syntax and width refusals. Admitted tiny answers are checked against a
direct Python mapping enumerator or the exact wide product. A second
JVM forces every one- and two-value memoized state through one slot.

A two-atom optional with a four-way first match and a failing second
member retains one unchanged row. Splitting those atoms into two
left joins gives four. Appending an additional arm on a name from the
failed block can make both variants produce six rows with different
bindings. Changing only the predicate of that last arm gives six and
seven. Equal cardinalities cannot establish full query equivalence.

## Calibration disclosure

The original [direct gate](../wd-cardinality-hdt/PRIMARY.md) and its
[extended-limit repeat](../wd-cardinality-hdt/DIAGNOSTIC.md) remain
failed. The [separate order-only diagnostic](../wd-cardinality-hdt/RESULTS.md)
yielded one independent check for the missing control. Those readings
retain their original limits and statuses.

For this new **post-calibrated supplemental** comparison we retain the
strict outcome covering all thirteen supported typed controls in each
arm, and disclose a separately selected low-work rule. We identified
eleven previously typed controls with a successful original residual
reading consuming fewer than 100,000 HDT hits. Both arms must match
all eleven, including exact zeros. Selection used observed prior work.
It cannot provide an unselected estimate of control completion. The
remaining two high-work controls stay assigned. Any completed reading
on either must match its independently typed count. Any cross-method,
prior exact or row-threshold contradiction blocks acceptance. All failed
cells and consumed work remain visible.

| Higher-work control | Earlier typed rows | Primary searches | Primary consumed hits | Primary outcome | New per-arm deadline |
|---|---:|---:|---:|---|---:|
| multiple_bgps/17 | 65 | 11,890,688 | 21,914,895 | 20 s timeout | 2.5 s |
| multiple_bgps/35 | 0 | 43,973 | 5,278,073 | Exact | 2.5 s |

The high-work comparison records both new arms side by side with the
historical reading. The remaining typed control, opts/439, contains a
nested optional and must keep its syntax refusal in each arm.
The earlier comparison cohort contains both controls and non-controls.
Earlier evidence adds independent checks only where such evidence exists.
A missing reference is never treated as an empty answer.

## Tiny graph results before WDBench acquisition

Two complete setup runs reproduced the final registration and fixture
receipt byte for byte. The registration SHA-256 is
`bb46e084c194a9fa4b6a657d28db3e3be527082043f86272df9bdc9bb3a56f89`.
The fixture SHA-256 is
`62df7793ba1e8f269949a46a011821ed51cf7426c831ad2375f9cd641b95c48a`.
An earlier preparation without the two compiler-limit challenges had
fixture SHA-256
`5acfb9f2c43f470db1367eec74b4df96f47b84faa85a8510111ce1c4742a063e`.
Both original synthetic streams remain byte-identical.

All 3,420 supported sizes agree for both arms with both memo capacities,
for 13,680 exact observations. In each run twelve intentionally
unsupported shapes remain refused, including three algebra, four
variable-predicate and one each of projection, property path, blank
pattern label, empty optional and width. The ordinary synthetic work
table excludes the two additional compiler-limit challenges.

| Normal memo, lower is less work | Unsplit | Split |
|---|---:|---:|
| Consumed hits, 3,432 cases | 266,020 | 49,392 |
| Searches including estimates | 122,719 | 35,818 |
| Recursive calls | 315,945 | 86,513 |
| Compiled nodes | 30,909 | 34,023 |
| Hits outside seven constructed widths | 58,264 | 49,077 |
| Searches outside those widths | 38,813 | 35,636 |
| Calls outside those widths | 75,384 | 86,093 |
| Compiled nodes outside those widths | 29,413 | 33,820 |

The large aggregate reduction is concentrated in the planted delayed
reuse family. Excluding it, the separated arm makes more recursive
calls and builds more plan nodes, despite fewer consumed hits. These
quantities measure different operations. No timing advantage follows.

| Delayed pairs | Exact mappings | Unsplit / split plan nodes | Unsplit / split hits |
|---:|---:|---:|---:|
| 1 | 8 | 8 / 8 | 12 / 12 |
| 4 | 4,096 | 92 / 29 | 1,272 / 45 |
| 7 | 2,097,152 | 764 / 50 | 165,240 / 78 |
| 11 | `2^33` | refused at 8,192 / 78 | unfinished / 122 |
| 30 | `2^90` | refused at 8,192 / 211 | unfinished / 331 |

At widths 11 and 30 the unsplit compiler reaches its limit before
operator evaluation and emits no answer. This is a refusal, never an
empty answer or a faster evaluation. With only one reusable memo slot,
the separated evaluator still consumes 78 hits at width 7 while the
unsplit evaluator consumes 222,549. The compiler counts are unchanged.
The [state-count proof](../../../docs/vldb/cardinality/separators.md)
specifies the compiler-visible branches required for these formulas.

## Replay

Set `WDBENCH` to the pinned private source checkout, `TOOL` to the
registered Java dependency directory, and `SCRATCH` to a fresh private
folder. Run these from the repository root. The first block opens no
benchmark graph and creates only the tiny synthetic store.

```bash
set -euo pipefail
umask 077
r=bench/results/wd-cardinality-separators
shasum -a 256 -c "$r/SHA256SUMS"
python3 -B -m unittest docs.vldb.cardinality.test_separator
nice -n 10 python3 -B -m docs.vldb.cardinality.separator_plan \
  "$WDBENCH" "$TOOL" "$SCRATCH/plan" --match "$r/registration.json" | cmp - "$r/registration.json"
nice -n 10 python3 -B -m docs.vldb.cardinality.separator_fixture \
  "$TOOL" "$SCRATCH/tiny" | cmp - "$r/fixtures.json"
```

For an authorized read-only graph replay set `HDT` and `INDEX` to the
same files as in the direct protocol. Keep the result folder and all
errors private because diagnostics may mention local paths or text.
Compare the new stream to the public direct record. Different cooperative
cutoffs can change coverage.

```bash
nice -n 10 python3 -B -m docs.vldb.cardinality.separator_trial \
  "$WDBENCH" "$TOOL" "$HDT" "$INDEX" "$SCRATCH/measured"
python3 -B -m docs.vldb.cardinality.separator_comparison \
  "$SCRATCH/measured" bench/results/wd-cardinality-hdt > "$SCRATCH/summary.json"
```

A truncated stream, receipt mismatch, changed cohort or syntax drift
invalidates acquisition. Afterward, compare all available count pairs and
earlier independent evidence. Preserve the strict all-thirteen outcome separately. Both arms must
match every low-observed-work control. Every completed higher-work
control must match its reference and the nested control must retain
its syntax refusal. Refused measurements contribute neither a zero nor a verified
size. When one arm returns an exact result and the other refuses, report
the asymmetric outcome and retain that size separately from common
successes.
