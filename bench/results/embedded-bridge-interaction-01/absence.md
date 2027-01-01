# What does an emptiness test actually need?

For a bridge list B(s) and a right predicate with degree d(v), a center
can be discarded if and only if every v in B(s) has d(v) = 0. This
requires a mandatory inner join and the exact predicate pair. It would
be unsound for a left outer join. The driver already guarantees that
B(s) is nonempty.

The control records the exact sum of degrees whenever that sum differs
from the bridge degree. The alternative stops probing at the first
positive degree and stores only centers where the entire list was
checked and every degree was zero. A missing record leaves the original
join intact. The type exposed to this filter can only reject a center.
It cannot provide a count from a partial traversal.

| Bridge and right predicate | Control records | Empty records | Control bytes | Empty bytes | Skipped probes / edges |
|---|---:|---:|---:|---:|---:|
| P106 → P31 | 4,460,243 | 3,196 | 9,057,579 | 10,274 | 2,058,980 / 8,531,447 |
| P19 → P625 | 92,420 | 33,258 | 236,951 | 91,020 | 12,519 / 2,807,145 |

Together the two tables retained 101,294 bytes versus 9,294,530.
This measures compressed vector and directory capacity after
shrinkage. It excludes build scratch and the rest of the store.
A skipped probe need not save a physical read because ranks can be
decoded in blocks. The single builds took 13.789 and 14.459 seconds
respectively, in fixed control-first order. P19 → P625 got slower
to build (5.695 to 6.045 seconds). There is no replicated build
speed comparison here.

Both methods used 1,024 four-value slots, zero pruning, a 57,192-byte
peak query reservation and the same release binary. Two rotated passes
gave the following medians. All eight requests matched their audits.

| Query | Rejected / candidates | Control s | Empty-only s |
|---|---:|---:|---:|
| /151 | 2,917 / 6,446,811 | 12.820 | 12.158 |
| /435 | 32,379 / 2,789,336 | 21.087 | 21.948 |

Four requests per arm took 67.8145 and 68.2121 seconds excluding
construction. Process RSS reached 238,764,032 and 239,927,296 bytes.
The auxiliary data shrank by 98.91% with no observed reduction in
process peak or total query time. Neither arm tests skipping the
index altogether. See the [earlier filter ablation](../embedded-bridge-layout-01/).
