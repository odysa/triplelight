# What does a traversal have to learn?

## The recorded events

Fix a finite sorted candidate set $D$. A physical arm $a$ has an immutable sorted set of targets for each subject $x$. Its sole observation is the inclusive successor $S_a(x,t)$, the first actual target at least $t$ or $\infty$ if none. Any integer lower bound is allowed. The $k\ge1$ arms are distinct and independent. An outside target can interrupt a seek. In the base model $D$ stays fixed on changes to the rows. There are no support, degree, overlap, reverse-index or other hints.

Run path-based DFS on the induced union. Visit roots and targets in increasing ID order. The active stack includes vertices that have returned but whose components are unresolved. The root stack divides it into contiguous segments. At subject $x$, with last segment starting at slot $c$, a target is **relevant** when it is

* fresh, so an edge discovers it,
* active at a slot strictly below $c$, so an edge pops later root boundaries through the target's segment, or
* $x$ itself while its segment is a singleton with an undecided loop.

Record the kind, subject and **exact target** of each relevant hit. Finish each child before resuming above it. Close a segment when its root finishes. For example, on $0\to1,1\to0,0\to2,2\to1$, vertex 1 has returned when 2 reaches it. The last edge still merges segments. A recorded loop counts even if its vertex merges later. Seeing a self edge after a merge may set an internal bit but records no event.

Imagine inspecting every projected pair. The relevant misses $N_x$ and hits $P_x$ encountered on this fixed input determine its transcript. All decisions depend on previous relevant bits, so agreeing on those bits suffices by induction. Conversely, at the first changed relevant bit one run records an event the other cannot record later. Each subject-target pair is inspected at most once. Thus **agreement on this conjunction of bits is necessary and sufficient**, even for simultaneous edits.

## Exact forward certificate

A certificate is a collection of actual replies forcing the transcript on all legal completions. The optimizer sees the input. Its choice of probe addresses conveys no evidence. Every zero-error online algorithm must have a certificate on completion.

For each $r\in N_x$ put one obligation on **every** arm. Group these by $(x,a,S_a(x,r))$. Call the number of occupied groups $G$. Count each point $(x,y)$ with $y\in P_x$ once in $H$ unless some group on $x$ ends at $y$. Then the minimum physical cost is

$$
Q=G+H.
$$

Inserting $r$ on arm $a$ changes the transcript. Only a reply on this row and arm with bound $t\le r$ and endpoint $y=S_a(x,r)>r$ detects the insertion. One reply covers obligations in at most one group. Deleting a required hit from all supplying arms also changes the transcript. Only a reply ending there detects that edit. Each hit counted in $H$ therefore needs a separate reply. To attain the bound, seek at the least required absence in each group, then directly query one supplier of each remaining hit.

With free prior actual replies, first remove the individual absence obligations covered on their arm by observed intervals $[t,y)$. Credit finite endpoints as witnesses too. Recompute groups and remaining hits. The same proof works since the unpaid edits preserve every prior observation.

### The exact filter

At the least remaining relevant bound $r$, compute $y=\min_a S_a(x,r)$. A **direct hit** has $y=r$. Otherwise this step is a **miss**, even if $y$ itself triggers a later event. Skip the empty interval, reclassify the actual target, then resume strictly beyond it. Exhaustion ends the row. If no bound remains, issue no probe. This process preserves the dense trace. Relevance cannot change during a skipped empty interval.

Return to independent rows **without prior replies**. Let $U$ be the number of such union steps. Each direct hit requires a reply ending at its target. Each miss requires a reply ending at $y$ on a minimizing arm, including exhaustion. These endpoints strictly increase per subject. Consequently $U\le Q\le kU$, with equality $U=Q$ for one arm. Treating the union as one physical oracle gives the same exact one-arm result.

The root-only comparison uses this same path-based DFS. It skips visited targets when $c=0$ beyond the DFS root. Before the next event it tests a superset of the exact bounds. For any exact probe $r\mapsto y$, the first root-only probe whose endpoint reaches $r$ starts at or below $r$ and returns $y$. Otherwise it would have skipped a still relevant $r$. Earlier consumed endpoints cannot pay twice. Thus exact probes inject in order into root-only probes. In the same fixed arm order, exact-bound early stopping can only become cheaper under this mapping. This argument excludes the cost of finding the next bound.

For a strict separation on $n\ge3$ candidates, take $0\to1$, row 1 reaching ranks 2 through $n-1$, $2\to1$, and each row $i\ge3$ reaching ranks 2 through $i-1$. The children merge through slot 1, so root-only skipping misses the opportunity. Both filters spend one probe at 0 and $n-2$ at 1. Root-only spends two at 2 and $i-1$ at each later row. The exact filter spends two per child except one at the last. Totals are $(n^2-n+2)/2$ and $3n-6$ union probes.

### Transferring the probe count

Compare three filters on a completed traversal with identical ranks and arm order. Call their physical probe counts $C_E,C_J,C_{M3}$. Each seek tests arms in order until the first **exact** hit. A tie strictly above the bound still requires checking the other arms.

* **E** finds the least eligible rank. To find an older active target, store the smallest active stack slot for each bucket of ranks. A minimum below $c$ justifies inspecting the bucket. Check the actual ranks within the permitted range, since a smaller slot may lie outside it. Recheck a returned target when it differs from the bound.
* **J** uses the same rule, with a shortcut. If the current tree starts at rank $r$ and the first $p$ active slots have ranks $r,r+1,\ldots,r+p-1$, then every rank in $[r,r+\min(p,c))$ is an older slot. Subtracting $r$ gives its slot exactly. Check remaining older slots normally, including after an overshoot. A mismatch can disappear only on a suffix pop. This changes neither bounds nor probes.
* **M3** remembers which arms in the current row have actually returned exhaustion. Keep these bits across child calls. Bounds increase, so a later probe on that arm would also return exhaustion. Deleting those later calls from E's stream preserves all union successors and the first exact hit. An untested arm or a finite reply gives no exhaustion bit. When the mask is unavailable, use E.

Consequently $U\le Q\le C_{M3}\le C_J=C_E$ in the independent model. Remembering exhaustion can help. With ranks 1 and 2, lists $\varnothing,\{1,2\}$ at 1 and $\{1\},\varnothing$ at 2, the second probe of the empty list at 1 disappears. Five calls become four.

**Why an exhaustion bit does not give the randomized bound.** Take six projected IDs $1,3,5,7,9,11$. At each, the lists are $\{2,4,6,8,10,12\}$ and $\{14\}$. An outside source 13 can point to all six IDs to realize this projection. Each isolated root scans its remaining suffix. The first list contributes one distinct gap per suffix position, the second one gap per row. There are no productive hits. Thus $U=6+5+4+3+2+1=21$, $Q=21+6=27$. Every reply is finite. Both arm orders cost 42 probes, exceeding $3Q/2$. A policy retaining the larger minimum across steps needs only 27. The comparison uses independent rows after fixing the projection.

## One random order for the whole traversal

Take an input fixed before any random choice. Count physical probes on successful executions with no free replies. Write $\rho=(k+1)/2$. Use one fixed order of the arms or its reversal. Always honor a known direct hit first. Otherwise scan unknown arms until equality or completion. Do not overwrite pending state during direct hits. Preserve it across child visits. Scratch during a step is separate from retained information.

### Literal evidence

Resolve the exact filter's steps in order with no lookahead. Between steps of an unfinished row allow only $b<k$ labeled arm replies to carry evidence for that row. Each miss must be justified on each arm by a valid retained reply or a fresh probe. Exclude aggregate bounds, saved future verdicts and encoding discarded answers through the choice of retained entries. At each miss exclude **one** minimizing arm and keep **any** $b$ other distinct replies, including still valid old ones. Write $q=k-b$. For each hit in $H$ choose a supplier independently of the order. For either realized order,

$$
C\le qG + \sum_{H}\operatorname{position}(\text{supplier}).
$$

At each miss count the arms whose successor will differ at the next miss. At the last miss count them all. Each occupied group expires once, since skipped relevant negatives within a step have identical arm successors. The excluded winner expires. Let $s$ other expired arms be retained and $u$ unretained. Hence $d=1+s+u$ groups expire and $u\le q-1$.

At least $b-s$ replies remain usable through the next miss, which costs at most $q+s$. Charge the first miss to the last interval, where $s=b$. Until the next miss or row end each paid direct hit outside $H$ must end a gap from the preceding miss. A retained endpoint would give a free hit. The consumed winner is unavailable. Thus at most $u$ distinct such hits cost at most $q+s$ each. The total charge is bounded by

$$
(q+s)(1+u)\le q(1+s+u)=qd.
$$

Every hit in $H$ must be direct. Its cost is bounded by its supplier's position. This also covers a row with no misses. Summing proves the inequality, even with adversarial loser selection. A single fair order choice gives $\mathbb E C\le qG+\rho H$ because complementary positions sum to $k+1$.

### One group summary

When aggregate evidence is allowed, split arms into two fixed balanced groups. Omit an empty group. After a miss retain only the larger group minimum and its group tag if the minima differ. A retained minimum at least the next bound remains exact for that entire group. A direct hit preserves old state. The policy needs one tagged minimum per unfinished row, hence $O(h)$ words at DFS depth $h$.

Charge each newly scanned group on a miss to the occupied gap of a minimizing arm in the group. The cost is at most $\lceil k/2\rceil$. That minimum remains available until consumed or passed, so the gap cannot pay again. A paid direct hit charges its extra witness in $H$, or a fixed gap ending at that hit. Such a gap could never have paid for a prior group scan, since its endpoint would then be pending or already consumed. No later miss can use it. The complete minima and the decision to pay for a direct hit are independent of orientation. Complementary positions therefore give $\mathbb E C\le\rho Q$ with the same single fair bit.

A tagged group minimum proves absences on several arms. It falls outside the literal restriction. It also loses the finer guarantee for $b=k-1$. On arms $\{1\},\{2\},\{3\},\{4\}$ at required coordinates $0,3,4$, grouping alternating arms gives costs 11 and 7, averaging 9. Here $G=4,H=0$.

### Sharp factors and entropy

A hidden singleton loop costs one certificate probe. On the loop-free input every zero-error algorithm must test each arm effectively. Couple this run to a loop hidden on one uniformly chosen arm. The mean first effective test position is at least $\rho$. Thus some fixed input costs at least $\rho$ in expectation, even without a memory restriction. A deterministic algorithm can be forced to pay $k$, as can a revealed random order against an adversary who sees it before choosing the loop.

For the literal lower bound take $m$ even-numbered candidates $0,2,\ldots,2m-2$ in the first row. One arm has the intervening odd targets through $2m-1$, the others have just $2m+1$. Every step misses. Here $G=m+k-1$, $H=0$ and at least $k+(m-1)q$ probes are necessary. To realize the limiting **whole-traversal** lower bound, give each later isolated DFS root an independent row with identical target lists. Each scans its suffix with $m-i$ misses starting at root $2i$. Summing gives a ratio tending to $q$.

For $k>1$ the optimal literal factor is $\alpha=\max(q,\rho)$. With summaries use $\alpha=\rho$. Choose forward with probability $\lambda=(\alpha-1)/(k-1)$ and reverse otherwise. The expected position of any supplier is at most $\lambda k+1-\lambda=\alpha$. To see the necessary randomness, let $p_i$ be the probability that arm $i$ is effectively tested last on the absent singleton. A loop only there costs at least $1+(k-1)p_i$ in expectation. Thus $p_i\le\lambda$. Since $\lambda\ge1/2$, the smallest Shannon entropy under this cap is the binary entropy of $\lambda$, by concentrating mass first at $\lambda$, then at $1-\lambda$. Last-arm entropy lower-bounds the entropy of the chosen deterministic policy. The two orders attain it with deterministic retention. This concerns policy entropy. Sampling an exact biased choice can require multiple fair bits. The finer $qG+\rho H$ guarantee forces $p_i\le1/2$ even when $q>\rho$. One fair bit suffices for either guarantee. For $k=1$ no random choice is necessary.
