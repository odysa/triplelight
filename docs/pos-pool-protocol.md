# Sharing a bounded output buffer across POS runs

The [first buffered experiment](pos-buffer-results.md) partitions a
256 KiB output buffer into equally sized slots. The lower bounds there
assume the same fixed per-slot capacity. Here an open prefix may grow
from free pages. A finished prefix still costs exactly one positional
body request and one directory request.

The existing six graphs are development controls. An offline pilot
compared dedicated unequal slots, an extra contiguous staging area and
an in-place page pool. The first two arrangements leave bytes idle.
The third has a lower forecast on these graphs and is the next
candidate. This comparison motivated the design and is not held out.

## Model and mechanism

Use 496 pages of 512 bytes, reserving the remaining 8 KiB for up to
96 open runs, page links, the physical permutation and its inverse,
an offset histogram and accounting. Give every run two linked lists,
one for its body, another for its directory entries. The number of
pages occupied by a prefix of r frames with total payload b is exactly

```text
ceil(b / 512) + ceil(36 r / 512).
```

At each frame completion, extend the corresponding retained logical
predecessor when possible. Only ascending completion adjacencies can
be joined. A new terminal frame can be written directly. If a prefix
cannot accommodate its successor even in an empty pool, close the
prefix. On other space or run-count violations evict a largest
resident prefix, breaking ties by the latest successor ordinal.
Recheck pressure after each eviction, including when the victim
was the arriving frame's own predecessor. Flush at every chain end.
The forecast needs lengths and completion ordinals only. It must
agree with the actual output.

This objective is related to
[reordering buffer management](https://arxiv.org/abs/1202.4504).
A switch between colors there incurs a cost. Here each contiguous
write incurs a cost even if the preceding batch has the same
predicate. Items have variable widths, two coupled streams and
a hard increasing-rank condition. Existing approximation results
do not directly cover these rules. No global optimality claim is
made for the pressure policy.

## In-place materialization

A retiring span contains m logical pages. They must be written in
link order to a contiguous memory interval. For each page at physical
position p and link offset j, vote for destination start p−j when
the entire span would fit there. Choose a start with maximum votes.
If the list already occupies a consecutive interval, that interval
is chosen and no page moves.

For each destination in turn, exchange its desired page with the
current occupant and maintain both directions of the physical
permutation. Earlier destinations cannot be disturbed because their
logical pages are distinct. Every exchange fixes another destination.
Pages of unrelated live spans can move, but their logical links
and contents are unchanged. Return the retired pages to the free
list only when they cannot be touched before the write completes.

For a fixed destination, draw a directed edge from each desired
page's current position to its required position. A component is
a cycle or an open path. A nontrivial cycle of h edges needs h−1
exchanges and a path of h edges needs h. Closing the path by
returning the displaced page to its start yields a cycle of length
h+1. Any other completion joining distinct paths can only reduce
the cycle count of the resulting permutation. Since a transposition
can increase that count by at most one, processing the destinations
as above is optimal in exchanges **for that start**. Maximizing votes
bounds the number moved. It need not minimize exchanges over starts.

Let A count pages granted over the whole replay, S exchanges, U the
bytes copied into pages, and J the number of buffered runs.
Each page is retired once, and a destination needs at most one
exchange. Each span wastes at most 511 bytes. Therefore

```text
S ≤ A
512 A ≤ U + 2 × 511 J
U + 1024 S ≤ 3 U + 2044 J.
```

The last line counts logical bytes written into the pool, including
both sides of every exchange. It excludes initial zeroing, stack
temporaries, metadata updates, page cache, kernel traffic and the
encoder's own output. It is independent of input interleaving.
A logical-volume bound does not imply a wall-time win.

## Planned controls

Freeze the Rust implementation before collecting measurements. Keep
`TL_POS_BUFFERS=auto` unchanged. Compare the earlier original,
automatic equal-slot writer, forced `pool` and `mixed`. Mixed compares
the previous grid and the pool by predicted paired writes, preferring
the earlier winner on a tie. Preserve the whole-plan pricing veto.
Check all six earlier physical snapshots under inline, full sharing
and both positive-call prices. Record every produced file's digest,
application writes and bytes, logical insertions, swaps, live runs,
page pressure, metadata bytes, peak RSS, timings and failures. Treat
the shared Darwin host as functional evidence only.

Require direct tests of nonmoving runs, individually large frames,
a run longer than the pool, slot overflow, page exhaustion with a
live predecessor, all rigid ties and a disconnected permutation.
Use independent rank-level replay in addition to file-byte equality.
Any billion-row effort based on the [anonymous journal](pos-buffer-audit.md)
is a forecast on a checked order, with no physical POS writes.
