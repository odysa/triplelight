# Why two passes suffice for the worst case

Use the [model and notation](README.md). Unless stated otherwise, miss counts exclude preparation. Let $m$ be the number of targets, $m_i$ the number in shard $i$, and $k_i\ge k$ the slots there. A shard **fits** if $m_i\le k_i$. Capacities count equal slots. Block IDs can have gaps.

## Facts from the two-level proof

We use [Sections 1–4 of the companion proof](../merge-cache-deletions-01/PROOF.md).

* Order a shard by its victims on consecutive fresh misses, vacancies first. A miss drops the head and appends the new resident. A hit can move only its own page later, preserving all other relative order. For FIFO and LRU this is immediate. For CLOCK, both insertion and hit set the reference bit. List unmarked residents before marked residents, each group in hand order. Clearing and rotating the leading marked run on replacement gives the same two rules. Thus a resident can move at most one position toward eviction per request.
* After the full preparation, a prefix of the first target pass reaches the shared cache. In a fitting shard, every retained shared hit from that prefix remains protected after filtering. Also each target can miss at most once in that shard over any future confined to its targets. In an oversized shard every full-run prefix request misses.
* For $m>8$, the memo forwards every full-run target request. The companion bound gives $\Delta\le d$ for every $k$. For $m\le8$ the full-run memo holds every target after one pass. From any filtered memo state there can be at most $m$ subsequent shared calls in total, by the memo count bound.

Take $1\le m\le8$ below. Number targets from 0 in request order. Let $n(x)$ count preparation nontargets after target $x$ in $A$. Its initial one-based memo position from oldest is

$$
\max(0,8-(m-1-x)-n(x)),
$$

where zero means absent. Before the first memo hit, each request drops one slot. A hit leaves all later targets resident. Hence $x$ reaches the shared cache after $A$ exactly when $n(x)>8-m$. This test also applies to $F$ if $d=0$. Then the filtered prefix can only shrink, and no retained shared hit can be lost. This proves $\Delta\le0$ for $d=0$.

## One pass

By the [one-pass argument](../merge-cache-deletions-01/PROOF.md#one-pass-with-smaller-shards), a retained full-run memo hit stays in the memo until requested except possibly the final block $z$ of $F$. Only the first swap can displace an untouched key. A retained full-run shared hit cannot add a miss either. Each omitted target is requested only once. Thus surplus is at most one.

Equality requires every omitted target to add a miss and $z$ to lose a memo hit and miss in the shared cache. The first filtered target must hit the memo and displace $z$, so at least two targets are retained and $d\le6$. Before the target begins, $z$ is last in its shard’s victim order. Eviction before its request needs at least $k_i$ earlier calls to that shard. This makes the shard oversized.

If $k>d$, at least one such call is for a retained target $y$. It precedes $z$. Since only $z$ can newly reach the shared cache among retained full-run memo hits, $y$ also reached that cache after $A$. Thus $y$ and every earlier target belong to the full-run shared prefix.

All later retained targets were resident when the first filtered target hit. Apart from $z$ they began strictly newer than that first target. After the first swap, further swaps involve only already requested keys. Consequently the first insertion cannot evict an untouched retained target other than $z$. The first two insertions needed to expose $y$ must both be omissions. Both precede $y$ and must hit in the shared cache after $A$, since each adds a miss. Neither can be in the oversized shard of $z$. Excluding those two requests, the first hit and $z$ itself leaves at most four earlier calls to that shard. Hence $d\ge2$ and $k\le4$. This proves the claimed upper bound.

## Repeated passes

### Project the memo

Keep the target ranks in the filtered memo from oldest to newest, replacing every other entry and vacancy with a common blank. The surviving ranks increase. Blanks are never requested, so this projection determines the future shared calls before routing. With $s$ surviving ranks there are $\binom{m}{s}\binom{8}{s}$ rows. Summing over $s$ gives $\binom{8+m}{m}$. Summing over $m=1,\ldots,8$ gives **24,309**. No preparation length bound is used.

Simulate until a complete pass issues no shared calls. Such a pass occurs by pass nine because at most eight calls are possible. It leaves every target resident. Using all calls bounds any shorter positive number of passes, since only the filtered run can miss beyond pass one.

The checker finds that every projected row is quiet by pass four. Exactly 284 rows send calls during the third pass. These counts describe projections, with no distributional assumption about real requests. The delayed example in the [overview](README.md#a-third-pass-can-still-matter) shows that an actual third-pass miss is possible.

### Lower-bound the cost already paid

Let $P$ be the shortest target prefix containing every present rank with more than $8-m$ blanks to its right. Those blanks are preparation nontargets, since vacancies precede residents. After $A$ all of $P$ must reach the shared cache by the $n(x)$ test. An absent rank was either omitted or displaced by at least eight later filtered blocks. A displaced rank must reach the shared cache after $A$.

Write $a$ for the number absent and $t$ for the smallest present rank, taking $t=m$ if none is present. Any absent rank above $t$ was omitted because a retained newer key would still be present. Thus $a-t\le d\le a$. If $d=a$ every absent rank was omitted.

For each rank $x$ define a credit $c_x$.

1. Give one unit if $x$ belongs to $P$ or is absent.
2. Give another unit if $x$ belongs to $P$, is absent and is known omitted by the preceding test.

In an oversized shard, this credit lower-bounds the sum of full-run misses on $x$ and its omission indicator. In a fitting shard it can overstate that cost. However, there the filtered run can miss at most once on $x$, and retained shared hits are protected. Only a retained full-run memo hit could contribute positive surplus. Every such hit is present in the filtered row and outside $P$, hence has zero credit.

### Upper-bound the filtered misses

Index the filtered shared calls from zero before routing. For a present $x$ with $L$ slots to its right, exactly $L$ filtered preparation blocks follow it. Its initial shared position is at least $k-L$ whenever positive. A first miss requires an index of at least $\max(0,k-L)$. Use zero for an absent key. Successive misses on the same key must differ in index by at least $k+1$, since admission starts it last. Counting all calls across shards only relaxes these restrictions.

For each key greedily take the first occurrence meeting its initial threshold, then the first at least $k+1$ positions later, and repeat. By induction the $j$-th selected index is no later than the $j$-th actual miss, if that miss exists. Let $u_x$ count selected occurrences. The two shard cases above give

$$
\Delta-d\le\sum_x \max(0,u_x-c_x).
$$

[The verifier](verify.py) maximizes this upper bound over projected rows for each admissible positive $d$ and $k=1,\ldots,8$. The bound for $k=7$ already covers every larger capacity. No monotonicity of CLOCK in cache size is assumed.

## Matching the bounds

For the lower bounds the verifier independently tests concrete increasing IDs routed modulo 16 with all shard sizes exactly $k$. It uses a newest-first memo. Within each shard the checked layouts have a sequence of misses followed only by hits. The verifier rejects a miss following a hit in that shard. Before the first hit, the cold miss rule determines the queue. Subsequent hits preserve membership, so all three policies agree. In every layout in the lower-bound search, the memo holds all targets by the end of pass two. Thus the repeated value is attained for every fixed pass count of at least two, even though other layouts can take longer to settle.

The maximum among these layouts matches each upper bound for $1\le k,d\le8$, separately for one pass and repetitions. Zero surplus is always attainable. Take $A=B$ of length $d$ routed to one shard, $F$ empty and capacities at least $\max(k,d)$, or $F=A$ for $d=0$. This covers larger parameters where the upper bound is zero. Sharpness for very large $d$ allows capacities above the given lower bound.

## Counting every omission

Write $T(k,d)$ for the maximum at the chosen pass count. Preparation saves exactly $D$ misses. Thus the combined difference is at most $T(k,d)-(D-d)$. This is sharp for every prescribed $D\ge d$. Each attaining construction above leaves at least one shard unused. Prepend $D-d$ fresh nontargets routed there to $A$ alone. Shift all original IDs by a common multiple of 16 to make room. Any new blocks still in the memo occupy otherwise vacant slots and behave like blanks. Target shard states are unaffected. This argument allows arbitrary gaps in abstract block IDs.

Finally $d+T(k,d)$ is nondecreasing in $d$ by the displayed values. If only $D$ is fixed, taking $d=D$ gives the largest possible combined increase.

## Fixed capacities

Fix all 16 positive capacities. Put $k=\min_i k_i$ and $C=\sum_i k_i$. For $d\le8$ the same maxima hold. The verifier checks that every lower-bound layout uses each nonzero residue at most once in $A$. Add a constant to every ID to move residue zero onto a smallest shard. No other shard can evict anything. This preserves the costs for any such vector. For $k>8$ a fitting layout suffices.

If $d>8$, then $m>8$. Only fitting shards can add misses, at most one per omitted target in them. When $d>C$ some shard must be oversized, leaving at most $C-k$ slots in fitting shards. Therefore

$$
\max\Delta =
\begin{cases}
d & 8<d\le C,\\
C-k & d>C.
\end{cases}
$$

Take $A=B$ of length $d$ and $F$ empty. Choose distinct IDs so every shard fits if possible. Otherwise fill each shard and route all overflow to one smallest shard. Fitting shards incur one extra miss per ID. The oversized shard misses equally in both runs on every pass. Extra omitted nontargets can precede $A$ in any shard here. They leave all fitting targets resident after the full preparation and do not alter the oversized all-miss scan.

If only $D>C$ is fixed, choose $d=C$ to attain $\Delta=C$. A larger value is impossible by the bounds through and beyond $C$. The verifier includes an example crossing this threshold.

## Why the repetition order matters

With one slot per shard, take $A=(1,2,3,4,5,6,7,16,32)$, omit 32, scan $B=(1,2,3,4,5,6,16,32)$ and then request $(16,1,6,32,2,16,3,32,4,16,5,32,16)$ in both runs. The full run has no target misses. The filtered run misses on $(32,16,32,16,32,16)$. This continuation uses only target keys but breaks the order required by the repeated-pass table.
