# Native point migration on earlier training graphs

The [registered check](../../study/fixtures/point-transfer.md) at
`d4fc281993b9c54c86e17af73879b4526e3872bd` used the metered executable
from `ac5b37e530b54b30217545d0b83427135597aecd`. All 44 stages passed
between 01:41:32 and 01:41:51 UTC on 2026-12-22. The four images were
byte-identical to separate in-memory construction. Every replay matched
every independently sorted reference tuple in sequence and reached
exact EOF. There were no omissions or retries. The
[ledger](point-transfer.jsonl) has SHA-256
`05e0a94a3f3f17a637f91a9026eff842540464154e08542abac252eac82763b0`.
These are repeated, shared-host structural diagnostics. No elapsed-time
or full-scale result follows from them.

| Input | Rows | Image B | Extra O writes B | OP merge read B | Build peak RSS B | Open peak RSS B | Highest replay peak RSS B |
|---|---:|---:|---:|---:|---:|---:|---:|
| Ontology | 71,496 | 298,569 | 48,504 | 48,536 | 3,325,952 | 2,785,280 | 3,375,104 |
| Citations | 352,807 | 1,178,719 | 43,464 | 43,464 | 4,702,208 | 4,407,296 | 4,849,664 |
| Compact | 299,694 | 2,582,425 | 1,096,144 | 1,097,040 | 6,455,296 | 5,832,704 | 8,093,696 |
| Expanded | 1,001,790 | 11,965,409 | 6,444,432 | 6,445,328 | 9,322,496 | 15,319,040 | 17,596,416 |

Relocation also reads the extra O bytes once. The two construction and
six reference feeds comprise 192 bytes per distinct triple, excluding
separate oracle and integrity passes. The largest independent sorted
builder used 120,733,696 resident bytes. The Python driver high-water
mark was 482,951,168 bytes including reference generation. Raw external
sorting costs are separate from the bounded writer. All four inputs
had enough locality in their subject-ID domains for zero packed
subject-lookup reads during migration. Dense rank-table memory remains
charged. These runs give no direct measurement of the sparse fallback.

## Traversal tradeoffs

The table compares packed scan reads with the earlier
[general all-point visitor](slots.md) on the same bytes. The general
visitor can materialize and sort large groups. The new native replay
streams the results under the [explicit ceilings](../../study/fixtures/native-points.md).
Include all repeated reads. Construction, startup, streams, heap
comparisons, CPU and physical traffic are separate. The
[absolute table](point-transfer.txt) sums only the six scan charges.
Opening uses the cycle walk and direct slot proof in place of rebuilding
the sample links.

| Input | Open | SPO | SOP | PSO | POS | OSP | OPS | Six scans |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Ontology | −10.24% | −27.63% | +5.74% | +320.83% | −64.25% | +3.21% | 0% | +17.37% |
| Citations | −15.27% | −6.41% | +80.30% | +457.37% | −31.78% | +1.56% | 0% | +55.60% |
| Compact | −8.31% | −29.35% | +8.01% | +185.78% | −70.66% | +7.71% | 0% | +8.31% |
| Expanded | −6.93% | −12.51% | +62.43% | +14.72% | −80.12% | +7.44% | 0% | −0.75% |

The two sequential drives benefit from walking each boundary word once.
The subject heap for PSO pays repeated inverse and predicate probes.
For citations there is just one predicate, so PSO is already SPO.
That special case still pays the heap in this revision. SOP likewise
revisits local slots while finding runs, then merges them. Expanded is
the only graph with fewer packed bytes over all six native scans. These
costs motivate an independent PSO navigation test.

```sh
python3 -B study/fixtures/transfer_points.py results/staircase/point-transfer.jsonl |
    cmp - results/staircase/point-transfer.txt
```
