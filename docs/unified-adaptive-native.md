# Two streaming strip layouts under one ordered comparator

The experimental [native reader](../bench/vldb/unified/adaptive/diagnostics/pipe.rs)
consumes physical little-endian triples on standard input. This transfers
the fixed-grid and [shared occurrence](unified-adaptive.md) builders to the
same source and makes complete readback possible in each order.

```mermaid
flowchart LR
    subgraph Before
        A[Raw SPO file] --> B[File builder]
        B --> C[Compare SPO]
    end
    subgraph After
        F[Native SPO producer] --> G{Known row count}
        G --> H[Anchor grid]
        G --> I[Occurrence leaves and strict shared pages]
        H --> J[One private file]
        I --> J
        J --> K[Bounded leaf buffers and ordered merge]
        L[Independent permutations] --> M[Physical key comparison and strict EOF]
        K --> M
    end
```

Supply sorted, distinct SPO to either builder with a known row count.
The width is 256. The `build` control uses the grid and anchor strategy.
`occurstrict256` runs the deferred occurrence strategy with the strict
page rule, pricing a shared page against each member with zero
additional price per call. Both flush, sync and verify the complete
sum of byte categories. A failed build can leave a private partial file.

For each scan, supply the independent reference in physical field order.
For example the first word of PSO is the predicate. Compare every
decoded triple against that stream and check strict increase, the
declared count, the final complete row and EOF. Charge directory,
leaf, repeated, internal decode and ordering work separately. Shared
page reads are part of directory bytes. A full traversal must charge
exactly the image length plus repeated reads. Each leaf has bounded
buffer space. The merge can hold many leaves at once, so this is no
bound on the memory of an entire query.

## Reproduction

```sh
cd bench/vldb/unified
rustc +1.100.0 --edition=2021 -O -Dwarnings adaptive/panel.rs -o "$out/tile"
python3 -B adaptive/diagnostics/native_check.py "$out/tile" | cmp - adaptive/evidence/pipe-v42.jsonl
```

The synthetic fixture includes both extremes of the unsigned 64-bit
domain, 26,184 distinct edges and two long adjacency lists.
For each layout the file and pipe builds agreed byte for byte.
Independent Python sorting checked twelve complete comparisons.
On every order, each reader rejected an incomplete last record, a
missing final row, a trailing byte, an extra row and a duplicated
leading row. The [receipt](../bench/vldb/unified/adaptive/evidence/pipe-v42.jsonl)
omits time.

| Charge | Grid | Strict occurrences |
|---|---:|---:|
| Payload B | 36,864 | 17,227 |
| Navigation B | 15,896 | 5,900 |
| Framing B | 15,364 | 6,533 |
| Replicas B | 0 | 0 |
| Total B | 68,124 | 29,660 |
| Internal SPO read B | 1,567,039 | 930,623 |
| SPO sorted rows | 24,092 | 24,972 |
| OSP peak queue B | 104,448 | 104,592 |

The strict image costs fewer bytes and increases the sorted count
by 880 in each order. Both object-led orders have a larger peak
queue. Neither figure includes the term dictionary. The storage
difference includes changes to the leaf layout and framing. A single
32-byte shared page occurs on this example. No isolated effect of the
page rule or elapsed benefit can be inferred.

To run a separate comparison, retain the exit status of both sides
of each pipe and create a fresh destination. Use a separate process
for each order.

```sh
"$out/tile" "$image" native occurstrict256 "$rows" < "$spo"
for order in spo pos pso osp sop ops
do
  "$out/tile" "$image" native "$order" "$rows" < "$feeds/$order"
done
```
