# One skipped block can cause three later misses

With an eight-entry swap memo and one decoded block per shared shard, **one omission can add three shared misses across two passes**. One of the misses falls on a retained block. The omitted block itself misses twice. The preparation saved one miss, so the combined count rises by two.

Use block ID modulo 16 to choose the shard. Both runs begin empty.

```text
Full preparation A      1 2 3 16 20 21 22 32 48
Filtered preparation F  1 2 3 16 20 21 22 32
Target B, twice         1 2   16          32 48
```

After $A$ neither target pass incurs a shared miss. After $F$ the first four target hits in the memo move 16 to its oldest slot. Loading 48 evicts 16 from the memo and 32 from shard zero. On the second pass, the hit on 1 moves 48 to the oldest memo slot. Loading 16 now removes 48 from both levels, so 48 misses again.

## What the numbers mean

Use the [ordered two-level model](../merge-cache-deletions-01/README.md). Both levels start empty in each run. The full preparation $A$ lists distinct blocks. Both $F$ and $B$ are subsequences of $A$. Each run then makes $p$ complete, identical passes over $B$. A memo hit swaps the requested block with the newest entry and bypasses the shared cache. A memo miss consults the shared cache, discards the oldest memo entry and inserts at the newest end. Every shared miss admits one block and counts as one unit. No other calls intervene.

Let $d$ count target blocks omitted from preparation, and $D$ count all omissions. Write $\Delta$ for target shared misses after $F$ minus those after $A$, summed over all passes. Each shared shard has at least $k\ge1$ slots, fixed across the comparison. The score is **surplus** $\Delta-d$. Its maximum ranges over layouts, scan lengths and allowed capacities for fixed $p,k,d$.

## Exact maxima

For **one pass** the maximum surplus is one if $1\le d\le6$ and either $k\le d$ or both $d\ge2$ and $k\le4$. Otherwise it is zero.

For **any fixed $p\ge2$** the maximum is given below. If $d=0$, the maximum is always zero.

| Slot lower bound $k$ | $d=1$ | 2 | 3 | 4 | 5 | 6 | $\ge7$ |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 2 | 2 | 2 | 2 | 2 | 1 | 0 |
| 2 | 1 | 1 | 2 | 2 | 1 | 1 | 0 |
| 3 | 1 | 1 | 1 | 2 | 1 | 1 | 0 |
| 4–6 | 1 | 1 | 1 | 1 | 1 | 1 | 0 |
| 7 or more | 0 | 0 | 0 | 0 | 0 | 0 | 0 |

For the **combined** cost including preparation, subtract $D-d$ from the applicable maximum. In particular, skipping at least two blocks outside the target precludes a combined increase. If only $D$ is known, the sharp maximum for $\Delta-D$ is the entry for $d=D$.

The [proof](PROOF.md) uses a finite computation over 24,309 memo projections for the repeated-pass upper bound. Concrete layouts attain the bounds, with separate checks for one pass and repetitions.

**If capacities are fixed in advance**, take $k$ to be the smallest shard size and $C$ the sum of all 16 shard sizes. The same results hold through $d=C$. Beyond that, the [fixed-capacity calculation](PROOF.md#fixed-capacities) gives maximum $\Delta=C-k$ for prescribed $d>C$, or $\Delta=C$ when only $D>C$ is prescribed.

## A third pass can still matter

For targets of at most eight blocks, the memo can send requests to the shared cache for up to **three** passes. Take one slot per shard again. Use $A=(16,17,18,19,32,35,36,48,64)$, omit 64 and repeat $B=(16,17,18,32,48,64)$.

| Target pass | Missed IDs after $A$ | Missed IDs after $F$ | Cumulative difference including preparation |
| --- | --- | --- | ---: |
| 1 | 16 | 64 | −1 |
| 2 | none | 32, 64 | +1 |
| 3 | none | 16 | +2 |

The first pass alone makes filtering look beneficial. This layout reaches the worst surplus on the third pass, even though the opening example already reaches it on the second. Larger targets can keep missing, but their surplus cannot be positive under these assumptions.

## Scope and prior work

The counts hold for FIFO, LRU and insertion-marked CLOCK. Only the verification of victim order depends on the shared policy. [CAR, Section II.B](https://sorav.compiler.ai/pubs/fast04.pdf#page=3) describes a second-chance variant with the bit **clear** on admission. Its victim order can differ.

* [On the Smoothness of Paging Algorithms, Theorem 6 proof](https://arxiv.org/pdf/1510.03362#page=8) considers deleting a request for page $p$ under LRU alone. “Only the next request to p may turn from a hit into a miss.”
* [Paging with Dynamic Memory Capacity, Theorem 8](https://drops.dagstuhl.de/storage/00lipics/lipics-vol126-stacs2019/LIPIcs.STACS.2019.56/LIPIcs.STACS.2019.56.pdf#page=9) gives a fitting-set fault bound for dynamically conservative policies, including CLOCK.
* [The Multi-Queue Replacement Algorithm for Second Level Buffer Caches](https://static.usenix.org/event/usenix01/full_papers/zhou/zhou_html/index.html) studies how an upper cache filters the lower cache's traffic. Here a single upstream deletion can change several downstream accesses.

[RDF-3X](https://www.cs.albany.edu/~jhh/courses/readings/neumann.sigmod09.join.pdf#page=7) uses join information to skip index ranges. Such skipping motivates these constructed sequences. Applying the result to TripleLight requires the [serial cached route](../merge-cache-deletions-01/TRANSFER.md), including one index, thread and epoch. Logical ordering alone does not establish distinct ordered physical calls. Warm state, other-index traffic, concurrent reads or changed targets require separate analysis. The results concern unit miss counts. They imply no measured latency or physical I/O estimate. We make no priority claim.

## Offline verification

Run either command from this directory with Bash, `cmp` and standard-library Python. Both check the complete manifest, run [the verifier](verify.py) and compare its output with [the recorded counts](expected.txt).

```sh
PYTHON=python3.12 bash verify.sh
PYTHON=python3.14 bash verify.sh
```
