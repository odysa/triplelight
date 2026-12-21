# Retiring a search clock after the last partner

Registered 2026-12-21 at 23:07 UTC, after the [paged
control](../../../results/spans/heads/paged.md) and before running
this variant on the 10M image. Two fixed policies and two modes
give four calls. Keep all failures and compare every success to
both prior controls. This is a memory and correctness diagnostic
on known synthetic data. There is no wall-time or transfer claim.

```text
Earlier   all left cursors × all right cursors → all retained predecessor chains

Serial    grouped input → one active FIFO × fixed opposite signatures
                               ↓ after last partner
                          expired rank table → retained ancestor union
                               ↓ clear touched positions
                          same arena → next class → ordered hit restoration
```

## Exact scope

[The serial mode](../../../reach/ordered/paired/sweep.rs) admits
only one-sided schedules on images with H ≤ 2^32−1 and 2H below
the largest machine index. Keep increasing class order on the
active side. Visit the passive classes in increasing order for each
active clock. Targets stay passive in forward search and sources
stay passive in reverse. Preserve each positive weighted occurrence,
including duplicate IDs. Enumerate only positive paths. An active
zero-transition meeting still forms one real RDF edge. The default
and the independent [funded](funded.md) policy retain their original
scheduling.

Project the original source-major order onto a single active clock.
In both orientations it sees the passive classes in the same sequence.
The other active clocks never change its discovery queue, the graph
or any passive seed list. Thus the new schedule is a permutation of
independent state machines. Induct on each clock's projected demands.
Equal prefixes restore the same seed and discovery ranks, meeting
order, shortest lengths, tie breaks and expansion decisions. Passive
lists never advance. This gives identical cumulative packed work,
including setup, misses of absent subjects, physical reader lookups
and all jumps. Forward also preserves the overall address sequence.
Reverse can change global address order, hence its cache misses may
change. Compare them without requiring equality. A stable output
contract needs only a final in-place sort of the distinct positive
class-pair keys in reverse proof mode. Charge every sorted rectangle.
All arithmetic is nonnegative with checked products and totals.
Overflow can arise at a different prefix. No answer is published on
overflow or failed allocation. These equivalences concern successful
calls. They cannot justify commuting two active endpoints, since
reordering would then change the state of a later partner.

## Recovering just the used ancestry

A [retired clock](../../../reach/ordered/paired/cursor/retire.rs)
has Q visits and an immutable predecessor forest. Original parent
ranks decrease strictly toward seed roots. All positive-depth heads
have occupied entries in the sparse position table. Their old
contents are below Q. Once the last meeting is final, those entries
may encode `Q + compact rank`. The domains are disjoint. A single
synthetic root can stand for every seed in that class because seeds
store no bridge ID. A direct win needs no retained step.

For each nonseed win walk its predecessors. Reuse a rank if it was
already exported. Otherwise consume a new rank, install the alias
and copy the unchanged bridge ID. When the parent is new, its rank
is exactly the next append. When already retained, use the known
rank. A seed parent uses the synthetic root. A compact link may
point either forward or backward in memory. In both cases following
it decreases the associated *original* rank. Thus there is no cycle,
and induction on the original rank preserves every bridge ID and
its order. A partially built output is private until success. Every
selected nonseed is exported once. The number of compact records is
at most Q because every nonempty forest had a seed. All retained
ranks and aliases fit in the stated widths.

Only after translating all wins can the cursor clear its occupied
position entries. Every such key still occurs exactly once in the
original FIFO, including those whose values were overwritten by
aliases. Its pages, predecessor pages and position directories remain
allocated. Resetting lengths and clearing those keys suffices to
restore the original empty state. Sorted seeds may immediately claim
an existing position directory. A retained empty lookup table and a
fresh lazy table give the same membership answers.

[The independent topology check](union.py) tries every parent array
with roots or strictly earlier parents on one through six positions.
It tests every subset in both directions, repeating each selected
rank. All 100,724 cases preserved every path and exactly the required
union, totaling 205,984 nonseed copies. In Rust, tests over every
three-vertex directed graph compare all materialized chains to the
earlier solver and compare lengths with raw BFS. Other tests include
alternate physical layouts, positive self-cycles crossing several
pages, direct-only certificates, allocation boundaries and checked
overflow. A failed first pointer-directory allocation leaves the page
initialization charge intact.

## Bounds and counterexample

Write A for active class count, B for passive classes, Q for largest
active discovery length, S for the number of passive seed visits and U
for the sum of retained nonseed ancestors. Excluding input grouping
and the ordered hit list, the space is

```text
one sparse position table over H heads
+ active pages to Q
+ passive pages for S seeds
+ predecessor union of U links and at most A roots
+ page tails and directories for A + B classes
```

At fixed page size this is O(H + S + U + A + B). Scalar calls need
no ancestor storage. The exact discovery payload in occupied slots
is `8(Q+S)` bytes in scalar mode and `20(Q+S)+12(U+roots)` for
proof. The latter includes the reusable live trace as well as all
returned ancestor forests. Charge full pages, historical pointer
growth, allocator allowances, grouping, the complete output and all
fixed reserves as [before](paged.md). The cumulative initialization
and append bill additionally counts updates to the alias table and
cleared entries. Representative probes number positive rectangles
plus retained nonseed links. Clearing costs at most one visit per
active discovery. Reverse proof additionally sorts its positive
rectangles in O(R log R) comparisons for R rectangles.

This can lose when little is retired. A singleton 1,025-head cycle
with duplicated demand at one endpoint requires a shortest positive
return through every head. All 1,024 nonseed links survive and the
ordinary trace is still live while the union is copied. In either
direction the current Rust test measures 121,368 bytes of admitted
paged requests and 136,904 with retirement, for the same weighted
count 25 and identical paths. The new page descriptor records its
occupied prefix and is wider than in the original frozen binary.
Tiny frontiers and many direct-only classes must still pay for
signatures, pages and any final ordering.

## Frozen predictions

Use [the original grouping counts](../../../results/spans/heads/paged.md)
and charge one active set of positions and pages at H, plus up to H
retained records per active class. The [preflight](retirement.py)
removes the previous bank of active cursor headers and charges
all passive state. These sufficient bounds include the full longest
possible path buffer. They predict query admission in all four cases.

| Mode | Forward upper B | Reverse upper B |
|---|---:|---:|
| Scalar | 12,277,000 | 9,704,200 |
| Proof | 132,031,384 | 125,656,984 |

The old ordered witnesses give a second prediction. For one active
class, a fixed visited head has a single assigned prefix of bridge
IDs. Distinct nonempty bridge prefixes thus count a lower bound on
its exported nonseed heads. In the other direction each raw edge
belongs to a unique physical head, since the incidence rectangles
partition the RDF triples. The next oriented edge after each bridge
therefore identifies its visited head. Counting distinct such edges
per active class bounds exported heads from above. Reverse the path
before applying both arguments to reverse search. Sum these per-class
bounds, including one synthetic seed for each nonempty union only
when calculating its page count.

| Proof | Nonseed lower | Nonseed upper | Roots | Compact pages |
|---|---:|---:|---:|---:|
| Forward | 608 | 744 | 16 | 16 |
| Reverse | 615 | 760 | 16 | 16 |

The 16-page result follows by rounding the two bounds separately
per active class. To verify the measured count, let P be total
discovery pages and D their bytes. For a proof let q count queue
pages including passive seeds and u count compact output pages.
The live predecessor log has one page per queue page. Consequently
`P=2q+u`, `D=5120q+3072u`. Both counts can be recovered from the
independent aggregate fields.

## Replay

One nice worker on the frozen 10M SPO and reverse-runs image.
Recompute raw distances, pin both parent ledgers and run forward
scalar, forward proof, reverse scalar, reverse proof. Every child
reopens and validates the image. Retain the 256 MiB logical cap, 15
GiB free guard and separate 2 GiB [resident observation](resident.py).
Apply 180 seconds per child within eleven minutes. The scheduled
window is 2026-12-22 00:07–00:20 UTC. Verify every returned path edge
against the full raw stream. Require exact packed work, witness
contents and contact counts. Permit only registered differences in
storage, buffered writes, reverse proof sorting and reverse cache
misses. No replacement run on failure.

The measured executable digest is `2658fbbef8ee415f621721987090263ec3aa56ac7bcd301122adb510be6d1cef`.
From the radical directory use the original oracle, source root,
image and a fresh output directory. Rebuilds record their own digest.

```sh
rustc +1.100.0 --edition=2021 -O -D warnings -C overflow-checks=on \
    --cfg 'feature="footprint"' study/paired.rs -o "$EXE"
cd study/fixtures/head_pairs
HEAD_EXE="$EXE" HEAD_ORACLE="$ORACLE" python3 -B -m unittest test_serial.py
nice -n19 python3 -B serial.py "$OUT/serial.jsonl" --exe-sha256 "$HASH" \
    --exe "$EXE" --oracle "$ORACLE" --sources "$SOURCE" --image "$IMAGE"
python3 -B serial.py "$OUT/serial.jsonl" --exe-sha256 "$HASH"
```
