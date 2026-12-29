# How much does a failed order check cost?

A reachability join can return the same visible binding many times. A variable
that the query omits from its output can still change the answer sequence.
Both studies test how to exploit input order while preserving the complete
ordered bag, including typed terms and duplicates.

**Which order is sufficient?** The [first study](observed/README.md)
tests for crossings on the endpoint pairs that actually matched.
It admits twelve more cases than a check on the visible keys alone.
One late crossing is enough to reject the shortcut.
See the [proof and counterexamples](observed/source/PROOF.md).

**What should survive a rejection?** The
[second study](guarded/README.md) retains the hits for a packed sort.
When all witness pairs for a hit have the same complete sort key,
one entry can carry the full multiplicity.
The [proof](guarded/source/PROOF.md) specifies the required equality
and the boundary of recoverable refusals.

## Results

The ratios below compare matched block totals by geometric mean. A ratio
below one favors the first policy. The two studies have different graphs,
binaries and cases. The letter S denotes a different control in each.

| Policy ratio and panel | Rust first | Rust repeat | HTTP first | HTTP repeat |
|---|---:|---:|---:|---:|
| Observed check / visible check, three safe cases | 0.061921 | 0.053017 | 0.220977 | 0.208865 |
| Observed check / packed, same cases | 0.942491 | 0.948745 | 1.027740 | 1.110606 |
| Observed check / packed, three crossings | 16.210349 | 17.758704 | 4.966800 | 5.203175 |
| Weighted / packed, six new cases | 0.995823 | 0.986546 | 0.984951 | 1.003873 |
| Guarded recovery / restart, same six | 0.060457 | 0.068455 | 0.128626 | 0.153161 |
| Guarded recovery / weighted, same six | 1.000048 | 1.017341 | 1.002110 | 1.029714 |

The choice of fallback dominates the comparison. Discovering a crossing
can cost over 17 times as much as direct packed execution. Retaining the
hits removes most of this penalty. It offers no clear advantage over going
straight to weighted packing. On the second panel, repeated HTTP p99 rose
from 4.391 to 8.928 ms with the additional check. Weighting removed 53.28% of
pushes on the new cases while leaving the number of sorted runs unchanged.
Some time differences are comparable to the variation between identical
packed controls. All policies remain experimental.

## Coverage and limits

| Study | Synthetic triples | Jena cases | Timed calls | Separate diagnostics | Wrong, missing, timeout or error |
|---|---:|---:|---:|---:|---:|
| [Observed order](observed/TABLES.md) | 25,047 | 36 | 2,304 | 576 | 0 |
| [Recovery and weights](guarded/TABLES.md) | 73,976 | 12 | 14,400 | 240 | 0 |

The controller balanced fresh processes on one boot per study. Each first
pass could benefit from pages already in the OS cache. The
[observed protocol](observed/METHOD.md) and
[recovery protocol](guarded/METHOD.md) document background CPU activity,
exclusions and the meaning of the memory readings. These small experiments
do not establish an effect on WDBench. A separate
[history](guarded/source/history/README.md) preserves the rejected build
and the decimal-cast W3C failure.

## Reproduce offline

From this directory on Linux with Python 3.12 run the following checks.
The replay regenerates the inputs, checks historical answer commitments
and diagnostic decisions, and recomputes the tables including losses.
Fresh Java executions and reapplication to a full source checkout are
described in the [observed](observed/source/README.md) and
[guarded](guarded/source/README.md) source kits.

```sh
sha256sum -c SHA256SUMS
bash verify.sh
```
