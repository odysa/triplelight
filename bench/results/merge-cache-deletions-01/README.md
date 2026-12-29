# Can a skipped block cost two misses later?

**Yes, even after a cold start.** Skipping one preparation read can cost two extra shared-cache misses later. In the serial model of TripleLight's eight-entry thread memo, **seven slots per shared shard suffice** to prevent such amplification on repeated, ordered scans. With six slots, one omission can cause a miss on the first pass and another on the second. A common global order matters. Keeping only each shard's order can fail even with seven slots.

This is a result about block request sequences. The examples are constructed. They give no latency prediction. See [the source correspondence](TRANSFER.md) for the cache routes and assumptions.

## What the theorem counts

Suppose a join can skip reads of whole index blocks using bounds on the keys it needs. Compare two cold runs. One prepares the cache by reading a list $A$ of distinct blocks in order. The other reads a subsequence $F$, omitting $O=A\setminus F$. Both then issue one or more complete passes over the same target list $B=(b_1,\ldots,b_m)$, also a subsequence of $A$. A target can be absent from $F$. Rank blocks by their position in $A$. No physical contiguity is needed.

A front memo of $h\ge1$ slots swaps a hit with the newest slot. A miss calls the shared tier, discards the oldest slot and appends the requested block as newest. Each block has a fixed shared shard. Shards operate independently, using FIFO, LRU or insertion-marked second-chance CLOCK. Cold means both levels start empty. Every shared miss inserts. All accesses are serial, with no interference or bypass. Only **shared misses** are charged.

Let $H$ be the targets that avoid a shared miss on the first pass after $A$, including memo hits. Let $M_A(x)$ and $M_F(x)$ count shared misses on block $x$ over all target passes after the indicated preparations.

**Theorem.** If each targeted shard has at least $\max(1,h-1)$ slots, then for every target

$$
M_F(x)\le M_A(x)+\mathbf{1}\{x\in O\cap H\}.
$$

Total extra target misses are at most $|O\cap H|$. The preparation saved $|O|$ misses, so the combined count cannot increase. This also holds with fixed nonnegative miss prices per block, including unequal prices, because the charge is per ID. Prices change neither slot occupancy nor replacement. If preparation and target prices differ, preparation savings and avoided later costs must cover added later costs and filter overhead. A block costing one to prepare and 100 to reload can leave a loss of 99.

The capacity threshold is sharp as a uniform guarantee over input sizes, deletion counts and shard assignments allowing at least two shards. Particular traces can be safe with smaller shards. For $m>h$, even one slot per shard suffices for these identical passes. The [proof](PROOF.md) explains why and gives a sharper bound for one pass.

## Six slots versus seven

Use $h=8$, routing by block ID modulo 16, and $k$ shared slots per shard. The preparation omits just the final block.

```text
A = 1 2 16 32 48 64 80 96 112
F = 1 2 16 32 48 64 80 96
B = 1   16             96 112
```

After $A$, only 1 reaches the shared tier and hits. After $F$, the first three memo hits move 16 into the oldest slot. Requesting 112 removes 16 from the memo. With six slots, 112 also removes 16 from shard zero. The second pass pays for 16. With seven slots the second shared request hits.

| Shared slots per shard | Preparation misses | First pass | Second pass | Total |
| --- | ---: | ---: | ---: | ---: |
| 6 or 7, full | 9 | 0 | 0 | 9 |
| 6, filtered | 8 | 1 | 1 | 10 |
| 7, filtered | 8 | 1 | 0 | 9 |

The same miss counts hold for all three policies. A different family [shows sharpness in one pass](PROOF.md#sharpness) using more omissions. [Counterexamples](PROOF.md#counterexamples) cover warm state, extra targets, changed order, and nonidentical later queries.

## Prior work

* Neumann and Weikum's [RDF-3X join work, SIGMOD 2009](https://www.cs.albany.edu/~jhh/courses/readings/neumann.sigmod09.join.pdf#page=7) describes sideways information passing and leaf-page-aware range skips. This motivates a deletion model. Actual query plans need not satisfy it.
* The LRU reuse-distance rule is textbook. [Reineke and Salinger, Theorem 6](https://arxiv.org/pdf/1510.03362#page=8) explicitly analyze deletion in their proof of LRU smoothness. In isolation, only the next request to the deleted page can lose a hit.
* [Peserico, STACS 2019, Definitions 5–7 and Theorem 8](https://drops.dagstuhl.de/storage/00lipics/lipics-vol126-stacs2019/LIPIcs.STACS.2019.56/LIPIcs.STACS.2019.56.pdf#page=9) covers CLOCK conservativeness. A contiguous sequence confined to $m$ distinct pages fitting in the cache incurs at most $m$ misses. Here we track which IDs can miss and how swapping in the thread memo changes the requests seen by the shards.

We make no priority claim for page skipping, replacement policies or cache analysis.

## Replay

Use Bash, `cmp` and standard-library CPython 3.12 or 3.14. The first command runs the small checks for CI. The second expands the finite panels. Both verify the packet manifest and compare the complete output.

```sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.12 bash verify.sh --extended
```

[The main checker](verify.py) exercises the [queue model](cache.py), small deletion and target subsets, every reference-bit pattern on small CLOCK queues, memo budgets and rank inequalities. [An independent implementation](independent.py) uses physical CLOCK slots and a mirrored memo to reproduce the sharp families. [Core](expected.txt) and [extended](extended.txt) counts include distinct policies and overlapping panels. These checks supplement the proof. They do not run the database.
