# WDBench path solution counts

The [protocol and proof](../../../docs/vldb/cardinality/paths.md)
separate exact bag **lengths** from [tiny typed differential
tests](tiny/README.md). The [direct count registration](../wd-cardinality-hdt/)
pins the Java dependencies and graph identity. No large-graph result is
part of this syntax registration.

| Cohort | Assigned | Admitted | Declined |
|---|---:|---:|---:|
| All path and C2RPQ syntax | 1,199 | 1,174 | 25 |
| Historical typed controls | 24 | 24 | 0 |
| Historical count-only focus | 306 | 306 | 0 |
| Secondary without a count | 151 | 143 | 8 |

The accepted syntax is an upper bound on what this worker can verify.
The complete registration preserves 19 cyclic, 3 nested and 3 seedless
refusals. Each numeric count has to survive the independent control checks
and all runtime limits.

## Revision before graph access

The [first registration](precursor/registration.json) admitted 1,167
of 1,199 syntax cases and 304 of the 306 focus cases. The two-state
extension admits exactly seven additional cases. The query text,
controls, selection, slot order, deadlines and graph identity are unchanged.
The remaining refusals and all original receipts are retained. The
[precursor checksums](precursor/original-checksums.txt) describe the
repository at revision `4c7850dd5c4680e2ce2923c35bd219ff8f7e9e3e`.
They are historical, separate from the current verification command.

## Reproduction

Use the repository root. `$source` is the pinned WDBench checkout,
`$tool/lib` the 32 pinned jars, `$hdt` the original raw HDT and `$index`
the read-only directory containing `receipt.json` and `reverse.foq`.
See the [input preparation](../../../docs/vldb/cardinality/hdt.md).
Use a fresh private scratch location. No network is needed once input
and dependencies are provisioned. The syntax and offline tests do not
require opening either large graph file.

```bash
set -euo pipefail
umask 077
evidence=bench/results/wd-cardinality-paths
module=docs.vldb.cardinality
shasum -a 256 -c "$evidence/SHA256SUMS"
python3 -B -m unittest "$module.test_volume"
python3 -B -m "$module.volume_plan" "$source" "$tool" "$out/syntax" \
    --match "$evidence/registration.json" > "$out/registration.json"
cmp "$out/registration.json" "$evidence/registration.json"
python3 -B -m "$module.volume_acquire" "$source" "$tool" "$hdt" "$index" "$out/live"
python3 -B -m "$module.volume_comparison" "$out/live" > "$out/verified.json"
```

The last two commands perform a new acquisition and score the resulting
records. Allow 32 minutes for cold initialization and serial execution.
The early exit and retry sets can vary by machine. Numerical answers and
status records must be compared individually. Keep `private.jsonl`,
all stderr and stdout including failed stages. An unverified stage has no
admissible counts. To merge counts with a completed direct ledger, add
`--direct` and the verified direct directory to the comparison command.
