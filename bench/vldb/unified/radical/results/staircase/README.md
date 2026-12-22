# Every ordered cover on small graphs

The [staircase grammar](../../study/fixtures/staircase.md) uses one
order for disjoint chains seen from either axis. Minimum chain count
need not minimize space or reads. This experiment compares the exact
chain builder and a faster seed against every ordered partition.

```text
Planner   cell links → matching → common order → packed image
Oracle    subsets → feasible next chain on both axes → packed image
                                               ↓ reopen
                                    count and intersect both ways
```

Consider the 265 subsets of the three-by-three grid with all three
rows and columns occupied. Bit 3x+y of mask includes (x,7,y). The
[independent enumerator](../../stair/enumerate.rs) branches on each
possible first chain. For each unit-step prefix it may commit that
chain exactly when its points precede every remaining point on each
shared row and follow them on each shared column. This is necessary
for the first chain. Recursing on the remainder makes it sufficient,
since cross-chain constraints only compare pairs. The recursion
finds each legal ordered partition once. This includes all ways of
ordering unrelated chains, under the stated joint-order restriction.
This is an exponential oracle.

For each of the 24,599 ordered partitions build both Scan and Sweep.
Serialize, reopen and check 49,198 candidates. For x∈{0,1,2}, count
the SP tail (x,7) and the OP tail (x,7). Intersect each with the
corresponding tail for every y>x in the same direction. Add the
logical packed reads over six prefix counts and six intersection
counts. Count the spans appended to the left interval buffers as a
separate diagnostic. Check all answers against the grid itself and
require zero full triple decodes.

**First outcome.** The [space and read frontier](tiny-pair.tsv)
has a single point per graph. Every winner uses Scan and only
singleton chains. All occupy 235 bytes including 203 bytes of
framing. A single packed word suffices for each tiny anchor array
and no transitions need encoding. Only two graphs have a selected
builder exactly attain the frontier. Thus the chain-count proof alone
is particularly misleading at this scale.

**Additional objective.** After observing that result, the
[three-objective frontier](tiny-buffer.tsv) also minimizes the
number of appended intervals. It keeps 694 points on the same 265
graphs. The numbers of graphs having one through five points are
30, 108, 69, 49 and 9. In 92 graphs at least one point has a
minimum-chain witness. In 47 graphs the two selected Scan builders
attain a frontier point. No Sweep image is nondominated on these tiny
inputs. At mask 511 the nine-singleton choice costs 235 bytes,
5,688 read bytes and 18 buffered intervals. Both three-chain
builders attain 243, 7,088 and 12. A four-chain partition instead
achieves 259, 7,792 and 11. Buffer appends measure work and are
distinct from allocation capacity or peak resident bytes.

In both tables variants counts tested images and minimum counts the
minimum feasible chains. For equal cost vectors prefer fewer chains
then Scan. The builders mask flags equal-cost Pair Scan, Pair Sweep,
Exact Scan or Exact Sweep, respectively bits 0 through 3, regardless
of ties in physical construction. The second table adds buffered as
the last column.

## Reproduction

Run these commands inside the radical directory. Use a fresh output
directory. The common validator tests 262 datasets including every
Boolean two-by-two-by-two graph, duplicate triples, both u64
extremes, ordered ranges and triangle multiplicities. The standalone
suite also checks both methods with both query directories on all
512 three-by-three masks including empty axes.

```sh
rustc +1.100.0 --edition=2021 -D warnings -O -C overflow-checks=on \
  --cfg 'feature="footprint"' --cfg 'feature="stair-frontier"' \
  study/stairs.rs -o "$OUT/stairs"
"$OUT/stairs" verify
"$OUT/stairs" frontier | cmp - results/staircase/tiny-pair.tsv
"$OUT/stairs" frontier-buffer | cmp - results/staircase/tiny-buffer.tsv
rustc +1.100.0 --edition=2021 -D warnings -O -C overflow-checks=on \
  --cfg 'feature="footprint"' --cfg 'feature="stair-frontier"' \
  --test study/stairs.rs -o "$OUT/stairs-test"
"$OUT/stairs-test" --test-threads=1
```

The initial enumerator also created index instances. A standalone
structure check found a dependency cycle. The independent coordinate
oracle now emits ordered paths to the index constructor. Both original
tables were retained and reproduced byte for byte.

[The comparative panel](panel.md) adds seven synthetic inputs and four training projections.
