# Finite clocks for an unknown common concave price

**Finite cumulative service.** Fix an integer copy cap $n\ge2$, an integer clock resolution $Q\ge64$, and $r=\sqrt n$. The integer rule below has deterministic factor
$$
1+r+1/Q
$$
for every unknown common normalized nondecreasing discretely concave price. At cap two this includes all normalized nondecreasing subadditive prices. At larger caps the nonconcave jump price is outside the claim. The rule changes the allocation of private service. It does not reproduce the transitions of the exact irrational clock.

## Assumptions

Fix a query batch, snapshot, graph, predicate and total neighbor order. Forward and reverse roots have independent FIFO cursors. Each purchase advances one list by a neighbor (including an already seen neighbor) or an explicit end, including an empty list. Identify the position by orientation, expanded vertex and preceding neighbor or a separate start marker. A copy belongs to an oriented cursor. Distinct roots may buy copies of one position. Opposite orientations never share a key. An answer or end can be served from cache, but only a purchased occurrence advances that cursor. Positive arrivals, including positive cycles back to the seed, are distinct from queue insertion.

Fix one monotone witness condition per pair. A direct arrival or an exhausted cursor suffices. Optionally a vertex reached by positive walks on both sides also suffices. Both the online procedure and its comparator use the same witness conditions. The comparator can see everything and choose independent prefix lengths on all cursors. For each pair still unresolved it must contain at least one next occurrence, since otherwise both its prefixes are contained in the prefixes already observed. Monotonicity would then have resolved that pair already. The comparator can reuse each prefix across the batch. It cannot transfer a negative closure between different cursors for free.

A cursor must purchase its own occurrences in order. A position key is exposed before its posting answer. A cursor consumes any position once at most. No more than $n$ private copies of a position can be used, counting possible unfinished or abandoned copies. Both selected heads of a still-unresolved request may be advanced at equal speed until delivery. Every feasible comparator contains at least one of those two occurrences. This condition must hold on every positive interval. The argument requires neither graph lengths nor a price oracle.

For a fixed comparator let $b$ count *all* its occurrences at a position, including those without positive online service. Let $k$ count online deliveries. A single price $g$ applies throughout, with $g(0)=0,\ g(1)=1$. Every delivery, including a zero-tick delivery, buys its posting and counts in $k$. Virtual work alone yields no answer. The comparison is on $\sum g(k)$. It applies to completed batches with retained state. A fallback, a cap that silently omits possible copies, or a different witness rule invalidates this comparison. It does not bound elapsed time or process memory.

**Width one.** At most one root in each role makes every position fresh. A round buys one occurrence from each side. Every such round buys a new comparator occurrence, so the ratio is at most two, including ties. Only the first marginal is ever used. Empty batches require no purchases.

## Claim ownership without a timeline

During a positive overlap of two reserves, both clocks spend exactly the smaller reserve remainder. At least one reserve drains, since neither head can deliver or activate earlier. Insert a directed edge of this duration from a drained position to the other position. On a tie choose the first role as child. Each vertex has at most one outgoing edge. Drain time increases along edges except on a tie, whose parent drains at that same event with no outgoing edge. Thus the graph is a forest, even if the same two roles meet again later.

Store each child's parent and outgoing weight. A parent's incoming sum holds the weights of children that have yet to activate while the parent is inactive. On activating a position take that sum, then add the outgoing weight if its parent exists and remains inactive. In that case subtract the outgoing weight from the parent's incoming sum. Mark the current position active. On simultaneous activations apply this procedure in fixed role order.

For each edge whose child activates first, the child takes the edge and removes it from its parent's sum. If the parent activates first, it takes the edge in its sum, and the child later skips it. No edges can be added at an active position because its reserve drained before activation. This proves equivalence to first-claim ownership with constant arithmetic work at each transition. A single bit per child recording whether it claimed its outgoing weight suffices for subsequent ownership reconstruction given the parent activation flags. The live rule needs no per-child list, history traversal, or such bit.

## Integer transitions

All uppercase amounts and individual shares in this section are integer ticks. Store a position's remaining reserve, initially $Q$. Each selected head spends on the reserve until it drains. Denote a copy's accumulated contribution by $e_i$. At depletion the shares sum to $Q$. New arrivals have $e_i=0$. No private work happens before depletion.

Normally assign adjusted mass $m_i=Q-e_i$. If any share exceeds $Q-7$, assign that unique copy mass zero and every other copy mass $Q$. A single flag suffices because each copy knows its own share. For every subset $D$ of copies after depletion,
$$
 (|D|-1)Q\le\sum_{i\in D}m_i\le |D|Q .
$$
In fact the complementary adjusted shares are nonnegative and sum to $Q$ across the whole position. For any set containing all reserve contributors, including all known copies, the lower bound is an equality.

For each position $P$ is total private payment so far, $C$ is private payment of delivered copies, and $M$ is their adjusted mass. Each pending copy has its own private payment $p_i$. All start at zero. Put
$$
 A=\lceil Qr\rceil-Q,\qquad F=0\text{ before activation}.
$$
When $P$ reaches $A$, activate once and set $F$ to the integer duration claimed by the forest rule. A position may activate with $F=0$. Distinguish this from the inactive state.

A selected private head's distance to delivery is
$$
 L_i=\max(0,\lceil(M+m_i+F)/r\rceil-F-C-p_i).
$$
For an inactive position cap its next step at $A-P$. For a reserve head use its remaining reserve. Take the smaller of the two heads' next steps and charge both. Add each private payment to $P$ and $p_i$. Record a positive reserve overlap before applying the activations. Process both activations in fixed order before awarding every ready delivery, including both on ties. A copy is ready exactly when its reserve is empty and its recomputed $L_i$ is zero. Add $m_i,p_i$ to $M,C$ on delivery. Resume the same pair until at least one head delivers. Park all unfinished heads with their payments intact. Recompute their quotes on selection. A temporarily free parked head has no irrevocable right to a future zero quote.

For each selection, every positive step ends at a reserve depletion, an activation or a delivery. At activation the new quote cannot exceed the old one since $\lceil x+F/r\rceil-F\le\lceil x\rceil$ for $F\ge0$ integer and $r\ge1$. Zero steps deliver at least one copy. This gives finite progress on finite traversals.

## Local payment invariants

Write $d=1-1/r$. After reserve depletion the following hold.
$$
 C\ge M/r-dF,\qquad P\le\lceil(n-1)Q/r-dF\rceil,\qquad
 p_i\le\frac{1+1/r}{2}(Q-e_i).
$$
In the last inequality use the final payment for delivered copies.

* The first inequality holds at depletion. Increasing $F$ preserves it. Delivery requires $C+p_i\ge\lceil(M+m_i)/r-dF\rceil$, which proves it after each delivery.
* Every unfinished copy has $p_i\le\lfloor m_i/r\rfloor$. Indeed, the first inequality bounds the total payment its current quote can request by $\lceil m_i/r\rceil$. When a copy pays and remains unfinished it falls strictly short of its target. Reaching the old target always forces immediate delivery, even at activation. A parked payment cannot increase. This argument also gives $p_i\le\lceil m_i/r\rceil$ for completed copies.
* Immediately after any positive private payment on copy $i$, before possible activation or delivery, $C+p_i\le\lceil(M+m_i)/r-dF\rceil$. Each other unfinished copy contributes at most its mass divided by $r$. All known masses sum to at most $(n-1)Q$. This proves the bound on $P$. Activation changes the right side but occurs at $P=A$, and $(n-1)Q/r-dF\ge(r-1)Q$. Later zero-work deliveries leave $P$ unchanged.
* Without clipping, $Q-e_i\ge7$, and $7(1-1/\sqrt2)/2>1$ absorbs the upward rounding. With clipping the heavy contributor pays zero privately. Every other copy has $Q-e_i\ge Q-6$, and $Q/r+1\le(1+1/r)(Q-6)/2$ for $Q\ge64,\ r\ge\sqrt2$. This proves the individual bound. In particular every occurrence gets at most one total unit of service.

## Bill comparison

Use normalized time in units of $Q$ ticks. Put $f=F/Q,\ R=1+r,\ \epsilon=1/Q$. For each positive interval each outside occurrence earns its own rate. Each occurrence in the comparator pays the opposite rate. Their sum is nonpositive by the comparator condition. At a position let $Z$ denote the resulting signed credit. We show $g(k)\le(R+\epsilon)g(b)+Z$. The retrospective rates differ by cap. A unit of time at the first occurrence contributes its own rate if outside the comparator and minus the opposite rate if inside. The opposite occurrence obeys the symmetric rule. When exactly one is inside, the sum is zero. When both are inside, it is nonpositive.

**Distinct positions.** Give rate $1/r$ everywhere except the reserve of a never-activated position, which gets one. If $b=0$ and a delivery occurs, the reserve earns one if inactive. An active position earns at least $(1+A/Q)/r\ge1$. If $b>0$, discard all earnings. Inactive liability is below or equal to $r$, since an inactive private payment total is strictly below the integer threshold. For an active position, all reserve intervals facing an inactive reserve were claimed by this position. Its reserve liability is at most $1/r+df$. Its private liability is at most $(n-1)/r-df+\epsilon$. This totals at most $r+\epsilon$.

**Individual deliveries.** Give rate $r$ to private work and to a position's own claimed reserve intervals. Other reserves have rate one. If $k=0$ each inside copy incurs at most $r$ liability. Otherwise the reserve drained. Write $x$ for the comparator copies' total true reserve share in units of $Q$. Then $x\le b$. Reserve credit is at least $1-(1+r)x+(r-1)f$. Each claim either earns the bonus on outside work or ensures the opposite reserve has rate one on inside work. Total private payment is at least $C/Q\ge(k-1)/r-df$. The inside portion costs at most $(1+1/r)(b-x)/2$ units of private work. Thus
$$
 Z\ge1-(1+r)x+(r-1)f+r[(k-1)/r-df-(1+1/r)(b-x)]
 =k-Rb .
$$
Here the delivery bound needs no rounding allowance.

**Intermediate caps.** Put $g_j(k)=\min(k,j)$ for $2\le j<n$, and let $S$ be total work at a position. We have $S\le r+1-1/r+\epsilon$.

* If $j>r+1$, the delivery rates already suffice when $b<j$. Otherwise liability is at most $rS\le(r+\epsilon)j$.
* If $2\le j\le r+1$, use constant rate $p=jr/(r+j-1)$. Then $pS\ge g_j(k)$. For inactive positions with deliveries, $S\ge1+(k-1)/r$ and the required ratio is highest at $k=j$. For active positions $S\ge r\ge1+(j-1)/r$. The last inequality follows from $r\ge2$ for $n\ge4$, while $n=3$ has only $j=2$. When $b<j$, $Z\ge pS-2pb$ and $2p\le R$. When $b\ge j$, liability is bounded by $pS\le p(r+j-1+\epsilon)\le(r+\epsilon)j$.

Finally write the price as a nonnegative combination of $g_j$, including the two endpoint cases. The coefficient at $j$ is the drop of marginal price after $j$, taking the final marginal beyond $n$ as zero. Apply the estimates against the same comparator throughout, then sum over positions. This proves the stated factor.

## Three checks on the scheduling details

In the first example each two-letter word selects a left and a right position. Lowercase means that position's first copy and uppercase its second. The two roles have independent position namespaces. Each selection runs until a delivery. These controls test the accounting rules, without claiming a lower bound for a complete graph execution.

**Dropping the heavy-share adjustment breaks this certificate.** For $n=2,Q=103$, use `cb bc CB BB Ba aA Aa aC AC`. Without adjustment the two left copies at `a` have reserve shares $(100,3)$ and private payments $(3,70)$. Take the first as the sole comparator copy there. It faces the opposite rate $r$ on all its work, including a 90-tick overlap claimed on the right. The second earns three reserve ticks and 70 private ticks. Thus $QZ=3-33r$. Even allowing the additive tick, the scaled delivery slack is
$$
 Q[(R+1/Q)b-k+Z]=-99+70\sqrt2<0
$$
since $9800<9801$. With adjustment the payments are $(0,73)$, giving positive slack $-99+76\sqrt2$. This shows why a proof cannot simply drop the adjustment and keep those local rates.

**A parked zero quote is provisional.** For $n=3,Q=94$ label positions by lower case and copies by indices starting at zero. Select $(a_0,b_0),(b_0,b_1),(b_1,a_0),(b_0,b_2),(b_2,a_1)$. The first left copy of $b$ parks after 55 reserve ticks and 14 private ticks. During the last pair its quote falls from nine to zero at activation, then returns to nine after another copy closes. It never received a posting or additional work in that interval.

**The allocation rule changes execution even on an exact grid.** Choose $n=4$, $Q=64$ or $2^{30}$, and select $(b_0,b_0),(a_0,b_1),(a_1,c_0),(a_2,c_1),(a_3,b_2)$. After the first four selections, left $a$ has two deliveries with total private service $3/4$, and its first copy is parked with half the reserve contribution. In the last selection another quarter unit activates $a$ and claims a half-unit overlap. First-exposure allocation would give the entire quarter-unit discount to the parked copy. Each selected head would still owe a quarter. The cumulative rule instead delivers $a_3$ immediately and leaves $a_0$ owing a quarter. Forest ownership was identical up to this transition. The difference comes entirely from private allocation.

## One graph that approaches both worst cases

Give $n\ge 2$ distinct sources one edge each into the same directed chain. Choose an odd $X$ for the number of replies on this suffix, including its final end. Each forward proof buys two private replies for its entrance, then $X$ shared positions. Pair every source with one target at the end of a disjoint directed chain. All demands are negative. No interior meeting exists. Put
$$
 h=\lceil Q\sqrt n\rceil,\qquad Y=2n+\lfloor Xh/Q\rfloor .
$$
Give the reverse cursor the least odd length $Z>Y$ in replies. Any such length is realizable by $(Z-1)/2$ edges. The first source can be any member of the batch.

First let the reverse chain continue indefinitely. Every reverse reply is new and costs a full unit. During the first forward traversal each reserve drains against a fresh reverse reserve. The reverse positions never activate, so a forward suffix position claims its full reserve overlap when it activates. The first copy at that position paid the full reserve and no private work. As copies arrive one at a time, there is no unfinished private service at that position when the next copy starts. Its $n$ deliveries require at least $h-Q$ private ticks in total by the delivered-mass inequality, even with the maximum claim. This forces activation. Total private service is also at most $h-Q$ by the upper payment bound with $F=Q$. Hence the last forward exhaustion comes at exactly $2nQ+Xh$ ticks. The reverse cursor has bought $Y$ replies, including any tie. Closing it at $Z$ is consistent.

Any feasible solution either exhausts the reverse cursor or exhausts all forward cursors. For every truncation $g_j(k)=\min(k,j)$ with $1\le j\le n$ the online and optimal bills are therefore
$$
 B_j=2n+jX+Y,\qquad O_j=\min(2n+jX,Z).
$$
At $j=1$ and $j=n$, the respective ratios tend to $1+h/Q$ and $1+nQ/h$ as $X$ grows. When $n$ is a square both tend to $1+\sqrt n$ on the same inputs. With nonsquare $n$, the distinct-position bound really needs a rounding allowance for this clock. For example at $n=2$, $Q=64$, the limiting distinct ratio is $1+91/64$. This lower example concerns this schedule. An impossibility result for all schedules requires a separate adversary.

The [executable check](fan.py) uses $X=41$ and the native tick resolution for the fixture. It checks more chain lengths and smaller resolutions independently of the emitted table.
