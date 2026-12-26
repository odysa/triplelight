# Complete reports under a copy budget

This diagnostic measures weighted visits to payload pages. It compares
a lower bound, a tiny exact layout optimizer and constructions that
attain the bound. It is separate from the engine.

Read [the proof and tight layouts](MODEL.md) first. The
[older two-channel certificate](CHANNELS.md) is a control for the
contribution of the new per-item score. An occurrence can serve three
keys on a single page, or a copied item can answer different keys on
different pages. For example, `(s,p,o)` can serve `(s,p,?)` in one
index and `(?,p,o)` in another.

## Replay

Use CPython 3.10 or newer from the repository root.

```sh
d=bench/vldb/unified/page_support
python3 -IB -W error "$d/check.py" | cmp - "$d/quick.json"
python3 -IB -W error "$d/check.py" --full | cmp - "$d/full.json"
```

The quick test uses every nonempty subset of at most three triples
from a binary cube. The full test goes up to four triples. For each
relation the checker varies page capacity from one to relation size
and tests three workloads. These give uniform requests, unequal counts
and a pattern with zero weights. For $n$ items, the budgets cover every
integer from zero through $2n$ additional occurrences.

The [oracle](oracle.py) partitions all $3n$ obligations into pages. A
block is legal when it contains at most $B$ distinct items. Its cost
is the weight of its distinct keys, counting each once. Any feasible
layout and routing induce such a partition by choosing one occurrence
per obligation and dropping unassigned copies. Conversely, write each
block's distinct items once on its page and route by those assignments.
The two optima agree. The dynamic program fixes the first remaining
obligation and tries every feasible block containing it. It keeps
the cheapest continuation for each total number of occurrences, then
takes cumulative minima. It imports no bound implementation.

## Full replay results

The full run covers 162 relations, 1536 exact curves and 12000
budget points. Allowing copies strictly improves the exact optimum
over zero extra copies in 2268 of those points. These are counts
under the specified enumeration. They do not estimate workload frequencies.

| Cumulative variant | Improved over previous | Exact | Total residual gap |
| --- | ---: | ---: | ---: |
| Per-key capacity | — | 11569 | 1641 |
| Best two-channel proposal | 225 | 11663 | 1048 |
| Joint per-item score | 163 | 11753 | 746 |
| Add forest rule at small capacities | 102 | 11800 | 609 |
| Also take the independent threshold bound | 186 | 11970 | 92 |

The last column sums the exact optimum minus the bound, in weighted
visits. The price proposals are fixed in [bound.py](bound.py). The
joint test reuses their total active budgets, discarding the division
into two channels. Each is checked separately, including a further
uneven split excluded from the table. The new checker uses integer
prices, integer roots and one final ceiling. Price optimization is
outside the trusted calculation.

The [layout generator](tilings.py) separately verifies three dense
grids at 129 budgets each using repeated small blocks. These use
integral dimensions and known page capacity. Sparse data can leave a
gap. Results for the invalid per-key and integer-rectangle proposals
are preserved in both receipts. A complete report may read different
numbers of payload pages even on layouts with equal byte sizes.
Measure actual storage, directory traffic and latency separately.
