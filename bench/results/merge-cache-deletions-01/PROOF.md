# Why one fewer shared slot suffices

Use the [model and theorem](README.md). Positions start at one. A target is an ID from $B$. Write $m_i$ for the number of targets in shard $i$ and $k_i$ for its capacity. Count cumulative shared misses per ID, excluding preparation. The empty target is immediate.

## 1. Order the potential victims

For a cache of $c$ slots list the victims of hypothetical consecutive fresh misses, including vacancies first. The shared policies have two properties.

1. A miss removes the first slot and appends the new page last.
2. A hit moves only that page later, possibly leaving it in place. All other relative order is preserved.

These follow from the queues for FIFO and LRU. For CLOCK set the reference bit on insertion and hit. On a full miss rotate marked heads to the back, clearing their marks, until removing an unmarked head. The victim list consists of vacancies, then unmarked and then marked residents, each group in cyclic hand order. When the leading marked run rotates, those entries follow all previously unmarked survivors and precede the remaining marked ones in the list. If all were marked the sweep clears all before removing the head. A hit marks its page, moving it no earlier. This proves both properties. An untouched resident advances at most one slot towards eviction per request.

The memo also satisfies property 1 in oldest-to-newest order. Its swaps can violate property 2. We will use a count bound for the memo.

## 2. The cut and the count

Consider any starting state and future requests restricted to $t\le c$ allowed pages. Suppose $s$ of these are absent. If $s=0$, set $W=0$. Otherwise cut the list just after its $s$-th nontarget and call that position $W$. Vacancies count as nontargets. There are $c-t+s$ such slots. If $u$ targets precede the cut, then $W=s+u\le t$. The $t-W$ target residents beyond the cut have at most $c-t$ nontargets after them. This property characterizes them.

A target miss reduces $W$ by one. Removing a nontarget head reduces $s$ by one. Removing a target leaves $s$ unchanged. Either way, the shortened list and newly appended target give the claimed change, including the transition to $s=0$. A hit never moves a nontarget later. Even in the memo the newest slot either contains another target or a nontarget that moves earlier. Thus at most $W$ misses can occur in either model.

The maximum is attainable. Request the $s$ absent pages, then the $u$ initial target residents before the cut in their original order. The $a$-th such resident started at position at most $s+a-1$. That many preceding misses have already removed it. This argument needs only property 1.

In a shared shard the targets beyond the cut remain **protected**. A hit cannot move any of them across a nontarget towards eviction. Every newly admitted target lands in the protected suffix. Hence a target misses at most once. The memo lacks this individual guarantee. For memo order $(0,9,1)$ and allowed pages $\{0,1,2\}$, the cut follows 9. The stream $(0,2,1)$ swaps 1 to the head and then loses it. The count bound still holds.

## 3. Cold preparation and direct access

After a distinct cold scan each tier holds its last $c$ requests, with vacancies first if needed. A resident's initial position is $c$ minus the number of later preparation requests at that tier.

First take a single shard receiving a direct ordered target scan of length $t$. Its $a$-th target hits after the full preparation exactly when the initial position is at least $a$. Treat absent pages as position zero. Before the first qualifying target all requests miss by induction, dropping one head at a time. Once a target qualifies, so do all later ones by the common order. They survive by the one-slot movement bound.

For $t\le c$, a qualifying target has at most $c-t$ later preparation nontargets since $t-a$ later targets follow it. This is precisely protection by the cut. Deletion cannot increase that nontarget count. A retained qualifying ID also stays resident, since there are at most $t-1$ other targets. The filtered run can therefore miss only on omitted hits or original misses, at most once apiece, even with subsequent references confined to the target set.

For $t>c$ the full preparation is followed by an all-miss pass. Repeating the same order keeps missing on every request. There is no room for additional misses.

For **LRU alone**, the textbook distinct-reference test gives an exact count. At retained ID $b_j$, the intervening count is $|\{f\in F:f>b_j\}|+j-1$. The two sets are disjoint by order. Even with a common arbitrary prior history and common arbitrary future, deleting a reference can harm only that page's next request. Subsequent reuse distances for that page agree. Distances for other pages can only decrease or stay fixed. A warm deletion need not save an initial miss.

## 4. Two levels

The full preparation sends a prefix of $B$ through the memo to shared on the first pass. Initial misses shift the list one position each. After the first memo hit, all later targets are resident and swaps alone evict nothing. Thus the initial memo position of a hit $b_j$ was at least $j$.

**When $m>h$**, every baseline pass reaches shared in full. Apply Section 3 shard by shard. In a fitting shard the protected-page guarantee allows even an arbitrary subsequence of visits after filtering. In an oversized shard all baseline requests miss. No capacity condition beyond one is needed.

**When $m\le h$**, the baseline memo holds all targets after one pass. The entire initial miss prefix fits, and no insertions follow it. Let $W$ now denote the cut position immediately after the filtered preparation, in the memo of width $h$. The entire filtered target stream can generate at most $W\le h$ shared requests. This has three consequences when each targeted shard has $k_i\ge\max(1,h-1)$.

* No ID can miss twice at shared. A newly inserted ID starts in slot $k_i$. Eviction needs at least $k_i$ intervening requests. Including the two misses would need $k_i+2>h$ requests.
* A retained baseline **shared hit** was preceded by every earlier target of its shard because the memo sent a prefix. This is a qualifying hit of Section 3, impossible in an oversized shard and protected in a fitting shard.
* Consider a retained baseline **memo hit** $y=b_j$. Let $R$ count omitted targets after $y$. At most $h-m$ nontargets follow $y$ in $A$ because its initial memo position was at least $j$. Thus $y$ and all later retained targets are initially after the filtered memo cut. There are $m-j+1-R$ of them. Since there are $m-W$ target residents after that cut, $W\le j-1+R$.

At most $(h-m)+(m-j-R)=h-j-R$ keys follow this $y$ in $F$, even before projecting to its shard. Its initial shared position, or zero if absent, satisfies

$$
p_i(y)\ \ge\ k_i-(h-j-R)\ \ge\ j-1+R\ \ge\ W.
$$

If $W=0$ no shared request occurs. Otherwise $y$ is present and faces at most $W-1$ earlier shared calls before any visit. It cannot miss. This step uses only the **number** of memo calls. A memo swap may expose this ID to shared.

Together these cases prove the per-ID bound. When $m\le h$ the filtered continuation may even use any order and repetition over $B$ against the baseline's complete first pass.

### One pass with smaller shards

On one pass only the last retained ID $x$ can add a shared miss among retained targets. A retained baseline shared hit is safe because earlier filtered requests to its shard form a subsequence of the earlier baseline requests. A retained baseline memo hit $b_j$ starts at position at least $j$ after filtering. Misses can advance it only one slot apiece. A swap can displace an untouched page only on the first request, since thereafter the newest page is the preceding request. That first swap can displace only $x$. Thus one pass adds at most $|O\cap H|+1$ misses.

With a single omission, a first filtered memo hit implies every later retained target was also initially resident, more recent than that first hit. Until $x$ is reached, one omitted target can cause at most one insertion and only $x$ can be lost. With two or more slots per shard this cannot evict $x$ from shared, where it started last. This refinement is for one pass only.

## Sharpness

For any $h\ge3$ and $1\le k\le h-2$, take $h-1$ initial IDs followed by a list $T$ of $k+1$ IDs ending in $x$. Call the first initial ID $z$. Route $z$ alone to one shard and $T$ to another. Fillers can share the latter shard. Use equal capacity $k$. Keep the initial IDs and $x$ in $F$. Request $B=(z)$ followed by $T$.

In the baseline memo $z$ misses and displaces a filler. Its shared request hits, and all of $T$ hits in the memo. In the filtered run $z$ hits the oldest memo slot and swaps $x$ there. The first omitted target evicts $x$ from the memo. The $k$ omitted targets all miss at shared and displace $x$ from that shard. Thus $k$ deletions cause $k+1$ target misses. The difference survives repeated passes because both memos now contain $B$. Only the shared miss rule matters for this construction.

For $h=8$ and $k=1,\ldots,6$, use initial IDs $1,\ldots,7$ and $T=(16,32,\ldots,16(k+1))$ with modulo-16 routing. For $h=1,2$ the stated threshold is already the minimum positive capacity. A single target prepared then omitted gives equality in the one-miss charge at any positive capacity.

## Counterexamples

The first four examples use a single cache without a memo.

* **Warm LRU.** Capacity two, prior accesses $(1,2)$, preparation $(1,3)$, target $(1)$. Omitting 1 saves no initial miss and costs a later hit.
* **Warm CLOCK.** Capacity three, prior accesses $(9,2,0,3,2)$, preparation and target both $(1,2,3,4)$. Omit 1. Misses change from $2+1$ to $1+4$.
* **Cold CLOCK without containment.** At capacity $k\ge2$, take $A=(0,2,3,\ldots,k)$ and $B=(0,1,\ldots,k)$. Omit 0. Baseline misses only 1. After filtering, 0 fills the vacancy, 1 evicts 2 and the chain misses through $k$. One deletion costs $k$ extra misses.
* **Changing later scans.** Capacity two, $A=(1,2,3,4)$, omit 3. Next request $(2)$, then repeat $(1,2,3)$. CLOCK misses on the singleton only in the baseline. Every pair of following passes costs three baseline and six filtered misses. The states repeat from the end of the first pair onward. The cumulative excess is unbounded.

The next two examples use the eight-slot memo and modulo-16 CLOCK shards.

* **Different interleavings.** With seven slots per shard, use $A=(0,16,32,33,48,64,80,96,112,128)$. Omit 33. Target $(33,0,16,48)$ preserves each shard's order but changes the global order. Misses rise from two to four.
* **Repeating the one-pass surplus.** With one to three slots per shard, take $A=(1,2,3,16,32,36,48,64,80,96,112,128)$, omit $2,3,96,112$, and issue $B=(1,2,3,16,36,96,112,128)$ twice. Shared misses rise from one to seven. Four deletions cost six extra misses. The single-pass allowance of one beyond the omission count does not extend to repetitions.
