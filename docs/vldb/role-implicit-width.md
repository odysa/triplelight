# The hub controls through both lane boundaries

A separate [registered experiment](https://github.com/odysa/triplelight/blob/b88e0e6ea761bfd8bb99bca6ab2f1139bd490c7a/docs/vldb/role-implicit-trial.md)
fills the missing widths in the [46-product forecast](role-implicit.md).
The two denominators remain separate. This companion derives
the hub prices from the graph and schedules. The derivation was
prepared after registration and collection but before inspecting
the answers. It does not change the pre-run packet.

```text
Before   selected one-way traversals -> pair the two guards
After    graph + factor order -> closed forms -> check each response
         original request and graph files ----> check every input
         matching slots -----> compare remaining non-clock fields
```

Use $n$ from 7, 16, 17, 31, 32, 33, 63, 64, 65, 127, 128
and 129. For each width, cross two image types, two one-way
directions and two guards. This gives 96 requests and 48
comparisons. Sources $1,\ldots,n$ each point to themselves
and to 300. Targets $500,\ldots,499+n$ each point to
themselves and have 300 as their other predecessor.
All edges have predicate zero. Both bags have descending ID
order, with unit source weights and target weights two.
Every demand is positive, so mass is $2n^2$. All neighborhoods
are distinct on each side. Neither grouping nor marking discards
any neighbor. Both images therefore have the same logical lists.

## A single cursor pays the whole row

The first target on each forward row is the largest. Its source
cursor pays two neighbors, its own list end, then all $n$ targets
in ascending order from the hub. The search stops on the last
target without charging a hub end. The remaining $n-1$ targets
have already arrived. Reverse swaps the roles, again asking
for the largest source first. Each cursor retires immediately
after its final product slot. In total there are $n$ starts,
$n(n+3)$ events, $n$ ends, $n(n+2)$ delivered positions,
$2n$ list seeks, $n^2$ paid pairs and $n(n-1)$ event-free
reuses. The hub list remains the current generation for all
$n$ demands. The one-way loop tests a successful direct witness
twice, once to exit and once to return, giving $2n^2$ literal
comparisons. The forward fold checks once per row after the
first advancing pivot. The cursor is still open. No slots fold.

For $n\le128$, inserting each new smallest key into $i$
sorted keys takes $\lfloor\log_2 i\rfloor+1$ comparisons for
$i\ge1$. Sum from 1 to $n-1$ and double for the two axes.
The two permutations cost $2(2n+n(n-1)/2)=n(n+3)$ writes.
Every delivered target at the hub takes exactly one boundary
comparison and issues a fresh owner. On each forward root
the two non-target arrivals fall below the first requested
minimum, costing one comparison each. On a reverse root 300
exceeds the largest requested source. Two comparisons exclude
every remaining source on this list. The self arrival then
issues an empty probe. The end resets the boundary. Both
directions thus use $n(n+2)$ ID comparisons after setup.
Forward has $2n$ exterior probes. Reverse has $n$ exterior
and $n$ empty probes. At 129 owners all ordered fields are
zero and the hash control takes over.

## Aligned payload

There are $8n$ factor and choice records. At the largest cut
one active cursor keeps $n+2$ discovery keys, $n$ queued roots,
the current hub list, $n$ marks and $n$ direct arrivals.
Including the active cursor itself, the logical peak is
$12n+4$. The cut occurs on the final arrival of the first
query in each row. No earlier root list has more entries.

Let $V$ be the least power of two at least $n$ and $C$ the
[measured hash capacity curve](role-rank-replay.md#joint-peaks).
Put $d=n$ for hash and zero for an inline mask. The occupied
table costs $B=16(n+2+d)$ and usable table payload is
$K=16(C(n+2)+C(d))$. No overlap history is allocated in a
one-way search. The selection terms and groups occupy $80n$
bytes with $80V$ usable bytes. Growing the final array of
16-byte candidates temporarily retains the previous $8V$
bytes. Growing the final array of 24-byte groups occurs first
and costs at most $84V$. With $V\ge8$ the single header $s$
of at most 48 bytes is smaller than $8V$. The selection peak
is therefore $88V$ for both guards. Because $K\ge8V$, the
aligned peak pair in bytes is

$$
 (80n+B+s,\quad80V+K+s).
$$

## Replay

```sh
python3 -B -m unittest docs.vldb.test_role_implicit_width
python3 -B -m docs.vldb.role_implicit_width "$ARCHIVE"
```

The [checker](role_implicit_width.py) accepts the archive or
a raw directory. It checks graph inputs and requests in raw
mode, then the formulas and remaining non-clock pair differences.
All 96 answers agree. Each guard accumulates 520,896 weighted
units across its 48 separate attempts. The captured canonical
map of answer-file hashes has SHA-256
`883dc8ee26d448a7d5d2fa8ebc9eea85035e46d4d25706762b9394e41ac8b393`.
This identifies the original files with clocks. It is distinct
from an answer bag hash. These numbers price the stated counters
on this family. They give no latency or host-memory comparison.

Each gzip member payload in the single-file archive is a sorted
compact JSON object mapping complete `.answer` basenames to the
parsed responses. Encode with one terminal newline and retain
every measured field. To reproduce the release from its original
raw folder, run

```sh
python3 -B -m docs.vldb.role_implicit_width "$WIDTH_ROOT" --pack "$NEW_ARCHIVE"
```

The packer refuses a nonidentical original digest, a lossy
round-trip or an existing output. The checker requires all
registered basenames and the exact reconstructed digest.
For the first release the compressed SHA-256 is
`38cfd995cb1fefb2e92d13f7e48933e666ff8260ad5a77613899c72db97ca2e4`
and the expanded SHA-256 is
`1460137369b7d44d8595e97b8aa9249cea5c48acf8541afb61c8d44df0790300`.
New independent runs have different clocks. Pass the new raw
folder without `--pack` to verify the structural predictions.
