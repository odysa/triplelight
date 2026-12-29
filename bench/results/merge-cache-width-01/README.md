# How much can skipping blocks cost as the memo grows?

In a cold ordered scan, skipping a block saves one shared-cache miss.
It can also change which blocks later reach that cache. **With 16
one-slot shards, the worst net loss is two misses at memo width eight
and five misses at width 18.** Wider memos cannot raise it above five
for this configuration.

If one shard stays small while the others and the memo can grow, there
is no constant bound. The number of deletions must grow too. Skipping
a single block costs at most two extra misses after its saving is
deducted. These are sharp counts in a serial model.

## A six-slot example

Route even block IDs to a one-slot shard and odd IDs to a four-slot
shard. Use a six-entry memo. Compare these two preparations and run
the same target twice after each.

```text
Full A       0  2  5  7  9  10  12  15  16
Filtered F   0  2  5        10  12  15  16
Target B     0     5  7  9  10      15
```

| Preparation | Preparation misses | Missed IDs on pass one | Missed IDs on pass two | Total misses |
| --- | ---: | --- | --- | ---: |
| Full | 9 | 0, 10 | none | 11 |
| Filtered | 7 | 0, 7, 9, 10 | 0, 10 | 13 |

After filtering, the first request for 0 misses. The hit on 5 swaps 0
into the oldest memo slot. Fetching 7 then removes 0 from the memo, and
9 removes 10. The miss on 10 and hit on 15 leave 10 in the oldest
slot. On pass two, fetching 0 evicts 10 at both levels. Skipping two
blocks added four later misses, for a **net loss of two**.

## Model and notation

Each run starts with both levels empty. The full preparation $A$ lists
distinct block IDs in order. Both the filtered preparation $F$ and the
target list $B$ are subsequences of $A$. After preparation both runs issue
$p$ identical complete passes over $B$. No other calls intervene.

The $h$-entry memo swaps a hit with its newest entry, bypassing shared
storage. A memo miss calls the block's fixed shared shard, drops the oldest
memo slot and inserts the block as newest. Shards use FIFO, LRU or CLOCK
with the reference bit set on insertion and hit. A CLOCK variant with
the bit [clear on insertion](https://sorav.compiler.ai/pubs/fast04.pdf#page=3)
can have a different victim order. Each shared miss admits one block.
Only shared misses count.

| Symbol | Meaning |
| --- | --- |
| $m$ | Number of target IDs |
| $k_i$ | Capacity of shard $i$ in slots, fixed and positive |
| $k$ | Smallest capacity $\min_i k_i$ |
| $C$ | **Total** capacity $\sum_i k_i$ |
| $L=C-k$ | Slots outside one smallest shard |
| $d$ | Number of target IDs omitted from preparation |
| $D$ | Total preparation deletions, including $d$ |
| $\Delta$ | Shared misses during the target passes after $F$ minus those after $A$ |
| $\sigma=\Delta-d$ | Surplus after crediting omitted targets |
| $\Delta-D$ | Combined change, including every preparation saving |

## Exact maximum

Fix the capacities, memo width and any pass count $p\ge2$. Maximize
over the three lists, including the deletion count. The upper bound
holds for every fixed routing. Attainment assumes the required ordered
IDs are available, as with unbounded integers routed modulo the shard
count. The maximum is the same for $\sigma$ and $\Delta-D$ since all
attaining examples omit only targets.

$$
N=\max\left(0,\min\left(
\left\lfloor\frac{h+2}{4}\right\rfloor,
\left\lfloor\frac{h-k+1}{3}\right\rfloor,
\left\lfloor\frac{L+2}{3}\right\rfloor
\right)\right).
$$

**The maximum is $N$**, raised to at least two if $k=1$, $h\ge5$
and $L\ge2$ all hold. With just one pass the maximum is one if
$h\ge k+2$ and $L>0$, and zero otherwise.

| Memo width | One shard of size 1 | Sizes 1 and 1 | Sizes 1 and 2 | 16 shards of size 1 | Minimum 1, other sizes unrestricted |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 0 | 1 | 1 | 1 | 1 |
| 5 | 0 | 1 | 2 | 2 | 2 |
| 8 | 0 | 1 | 2 | 2 | 2 |
| 10 | 0 | 1 | 2 | 3 | 3 |
| 18 | 0 | 1 | 2 | 5 | 5 |
| 22 | 0 | 1 | 2 | 5 | 6 |

The table uses at least two passes. The width-18 witness for 16 one-slot
shards [uses the ordinary family](PROOF.md#ordinary-family) with $n=5$.
Preparation drops from 27 misses to 19, but target misses rise from
5 to 18. The combined count rises from 32 to 37.

For 16 equal shards of size $k$, the third term is $5k$, attained
once $h\ge20k-2$. If $k$ is only a
lower bound, maximize over capacity choices with at least two shards.
For $h\ge4k+2$ the result is $\lfloor(h+2)/4\rfloor$, attainable even
with two shards by giving the second enough slots. This maximization
allows the layout to change. It does not imply monotonicity in cache
size on any particular trace.

On a given trace the combined change equals $\sigma-(D-d)$.
If $D-d$ is at least the applicable maximum, the combined miss count
cannot increase.

The [proof](PROOF.md) explains each constraint. A net increase of $n$ misses
in the ordinary case requires all three of the following.

* At least $4n-2$ memo slots. Each loss uses a pair of ranks and
  consecutive losses require two intervening omissions.
* At least $k+3n-1$ memo slots. Repeated shared misses need enough
  intervening requests to displace a block.
* At least $3n-2$ slots outside a smallest shard. The other shards
  must preserve enough baseline hits for the net loss to reach $n$.

The exception comes from the first swap moving a later target into a
vulnerable slot. It can expose the same block twice with just one
intervening shared call.

Two passes attain the maximum. A particular trace can still add misses
on pass three. For $1\le m\le h$, the latest possible pass with a memo
miss, maximizing over $m$ and the lists, is
$\min(3,\lfloor(h+1)/2\rfloor)$. When $m>h$, misses can persist, but
surplus is nonpositive.

## Related results and scope

* The [per-block bound](../merge-cache-deletions-01/README.md) applies
  when every targeted shard has at least $\max(1,h-1)$ slots. It
  supports unequal fixed prices per block. The exact maximum above uses
  unit misses.
* The [width-eight analysis](../merge-cache-eight-01/README.md) fixes
  the number of omissions. Maximizing its repeated-pass table over $d$
  yields $2,2,2,1,1,1,0$ for $k=1,\ldots,7$, agreeing with this formula.
  The [deletion-count bounds](PROOF.md#prescribed-deletions) here cover
  one deletion and a sharp regime for many deletions.
* The [TripleLight source correspondence](../merge-cache-deletions-01/TRANSFER.md)
  describes the eight-entry memo, 16 shards and cached decoded blocks.
  Other widths are model parameters. Ordered query results do not by
  themselves imply distinct, ordered block calls. Warm caches, different
  later queries, bypasses, other threads and other-index traffic can
  invalidate the assumptions. The result predicts neither elapsed time
  nor physical reads.

[Reineke and Salinger's proof of Theorem 6](https://arxiv.org/pdf/1510.03362#page=8)
analyzes deletion under LRU. [Peserico's Theorem 8](https://drops.dagstuhl.de/storage/00lipics/lipics-vol126-stacs2019/LIPIcs.STACS.2019.56/LIPIcs.STACS.2019.56.pdf#page=9)
covers fitting sets under dynamically conservative policies, including
CLOCK. [Multi-Queue](https://static.usenix.org/event/usenix01/full_papers/zhou/zhou_html/index.html)
studies how an upper cache changes the traffic seen by a lower cache.
[RDF-3X](https://www.cs.albany.edu/~jhh/courses/readings/neumann.sigmod09.join.pdf#page=7)
uses join information to skip index ranges. We make no priority claim
for these ideas or for cache analysis.

## Offline replay

Use Bash, `cmp` and standard-library CPython. Each invocation checks
the local [manifest](SHA256SUMS) and compares the entire output with
[the recorded counts](expected.txt).

```sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.14 bash verify.sh
```

[Rank checks](ranks.py) exhaust 33,089 filtered memo projections for
$1\le m\le h\le8$. They check the ordered call lists and the three-pass
bound. The 24,309 projections at width eight include 284 that still
call shared on pass three.

[Concrete checks](verify.py) use a separate simulator with routed IDs.
They exhaust 38,800 CLOCK comparisons for preparations of length one
through four, every pair of subsequences, widths one through four and
capacity vectors $(1)$, $(1,1)$ and $(2,1)$. The attaining families run
under all three policies. Panels can overlap. These checks supplement the
proof and do not run the storage engine.
