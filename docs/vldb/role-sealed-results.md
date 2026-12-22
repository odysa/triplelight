# Releasing exhausted cursor bodies

The [Sealed reader](role-sealed-trial.md) can forget a finished
traversal and answer later requests using its complete terminal
certificate. The [meter](role-terminal.md) predicts the occupied,
usable and growth costs separately.

```mermaid
flowchart LR
 subgraph Earlier
   Pair[Key and inline state] --> Full[Retain body until retirement]
 end
 subgraph Sealed
   Cell[Key and completed certificates] --> Body[Optional live body]
   Body --> End[Last paid list end with empty queue]
   End --> Free[Return traversal credits]
   Cell --> Later[Resolve later positives and negatives]
 end
```

## Paired observations

The [full replay](../../bench/results/role-prefix-panels/sealed-audit.json)
covers 46 images, two path forms, four policies and six projections.
All 2,208 paired jobs completed, agreed on mass and ordinary search
work, and matched the forecast for usable map capacity. Every row
below is a within-job change relative to Borrowed.

| Group | Quantity | Lower | Tied | Higher | Sum before | Sum after |
|---|---|---:|---:|---:|---:|---:|
| Ordinary | Peak records | 464 | 784 | 0 | 30,661,254 | 30,643,584 |
| Ordinary | Occupied bytes | 380 | 40 | 828 | 312,541,680 | 311,419,952 |
| Ordinary | Reserved bytes | 1,248 | 0 | 0 | 446,200,192 | 442,992,896 |
| Supplemental | Peak records | 70 | 890 | 0 | 3,551,585 | 2,366,721 |
| Supplemental | Occupied bytes | 93 | 64 | 803 | 43,016,920 | 25,232,200 |
| Supplemental | Reserved bytes | 896 | 64 | 0 | 73,228,400 | 40,141,856 |

The sums weight each attempt once, including repeated paths. They
do not represent a simultaneous allocation. The byte peaks include
the metered discovery tables and selected factor buffers. Empty
capacity in a map with smaller inline values now costs less. With
few early completions, indirection and the separate live body can
cost more occupied space. All 1,631 increases are retained. Neither
measure is process RSS. No allocator headers or latency claims
enter this analysis.

In the [boundary controls](../../bench/results/role-prefix-panels/sealed-width-audit.json),
12 successful admissions and 12 refusals matched the [signed limits](role-terminal-replay.md).
All 48 width pairs matched with zero refunds. Paying for indirection
is not justified by this panel alone.

## Why 47 Meeting probe counts changed

[Unordered intersections](../../bench/vldb/unified/hybrid/reach/witness/history.rs)
iterate the smaller hash set and stop at the first common literal.
Of the 48 Meeting cases on citations and skew, 47 differed between
the two binaries. The Sealed count was lower in 22 and higher in 25.
The largest change was 7,867 probes. All 2,160 other cases tied.

The [fixed-order registration](https://github.com/odysa/triplelight/blob/fd15e867f239abefa605f3a8fa1b1c8ee6fe2988/docs/vldb/role-sealed-order.md)
retains all 48 cases. Under both restart directions, the
[additional 192 attempts](../../bench/results/role-sealed-order/index.json)
matched in all 96 pairs including history, search and compressed work.
The Sealed counters still reported returned records in 24 of 48
cases per direction. This is evidence for iteration order as an
explanation. The diagnostic also uses a common binary and adds
storage, so it cannot recover the original hash seeds.

The [replayed totals](../../bench/results/role-prefix-panels/sealed-order.json)
are 4,878,148 probes oldest first and 4,447,728 newest first, against
4,659,785 in the unordered Sealed control. Of the two fixed orders
each wins 24 times. Newest saves 491,668 on citations but adds 61,248
on skew. Peak extra history demand reached 43,617 records,
348,936 occupied bytes and 508,928 capacity bytes. The separate
history relocation bound reached 529,408 bytes. These maxima need
not coincide. Preserve the unordered control.

Run the [primary audit](role-terminal-replay.md) and then run
`python3 -B -m docs.vldb.role_terminal_order` from the repository
root. CI compares both reports byte for byte.
