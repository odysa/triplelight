# How much does knowing the endpoint sets buy?

Let $X,Y$ be the exact subject and object supports of the union. The projection $D=X\cap Y$ has $n\ge2$ vertices. Supply only $X,Y$ for free. Outside sources and sinks are allowed. Compare the [independent optimum](PROOFS.md) $Q=G+H$ with the minimum physical certificate $S$ for the same trace under this promise. Start with **no prior replies**. For $k\ge1$ arms the maximum over such inputs is

$$
\max Q/S=1+\max\left\{\frac{n}{k(n-1)},\frac{2n-3}{k(n-1)+1}\right\}
\le 1+2/k.
$$

The second construction uses an outside sink. The formula makes no sharpness claim for closed graphs alone.

## Upper bound

Every required negative insertion is legal, so all $G$ probes remain necessary. Among the $H$ extra hits, let $L$ be those unwitnessed by an optimal support certificate. Every other such hit needs its own probe. Hence $Q-S\le L$.

A cell of $X\times Y$ remains possible if some arm has no observed empty interval ruling it out. For each omission either its row has no alternative destination or its column has no alternative source. Otherwise remove all copies of that edge and insert an alternative on each side. The edits preserve the replies and both supports but change a required bit. This is impossible by the transcript characterization.

Classify a row omission first, then a column omission otherwise.

* Row omissions have distinct sources. Each must point at $a=\min Y$, which in this case is the first candidate. Its sole destination is unwitnessed, so on a supplying arm any smaller object would remain possible. Each such row needs at least $k$ probes to exclude another candidate on all arms.
* Column omissions have distinct targets. One from $u$ requires a probe on every arm of every other projected source. Hence $S\ge t=k(n-1)$. Without column omissions, $S\ge kL$.

If every candidate row or every candidate column has only one actual neighbor on its respective side, then $L\le n$. Otherwise at most $n-1$ rows and $n-1$ columns have only one neighbor. Thus $L\le2n-2$.

**When $S=t$, $L\le n$.** A column omission from $u$ leaves $u$ completely unqueried. Every column omission must then come from $u$, which could supply any column. Suppose there are $m>0$ row omissions elsewhere. They point only to $a$ and must occur during the DFS rooted there. Vertex $u$ cannot open in that DFS. Its first target would be $a$, a relevant earlier slot or protected self. This bit is optional in its unqueried row because $a$ already has incoming support and $u$ has other possible destinations. Thus all $m$ rows close before $u$ opens. At most $n-m$ targets remain relevant there. With no row or no column omissions the bound is immediate.

**When $n\ge3$, $Q-S\le2n-3$.** Only $L=2n-2$ needs checking. Then $n-1$ rows point solely to $a$, giving it multiple incoming neighbors. The $n-1$ omitted columns must be all other candidates, supplied by the remaining projected row $u$. If $u\ne a$, then $a$ has only its loop and immediately closes. Another row omission pointing there would be irrelevant. Therefore $u=a$. Its children are discovered in order and each immediately merges into the root. The last child has one relevant hit on $a$ and no relevant misses. No fresh target remains and the stack forms one segment. Yet the row omission needs at least $k$ probes that paid for neither gaps nor witnessed hits. Hence $Q-S\le L-k$.

Below $t$ apply the row bound, at $t$ use the first sharpening, and above $t$ use integrality with the second sharpening. For $n=2$ use $L\le2$ above $t$.

## Attainment and limits

Use ranks $0$ through $n-1$. Any nonempty set of arms may carry each listed edge.

1. Row 1 reaches ranks 1 through $n-1$. Every other row points solely to 0. All rows except 1 have a relevant miss above 0. The $n$ hits in rows 0 and 1 are extra. Seek from 1 on every arm of every row except 1. Exhaustion forces those rows to point to 0. Object support forces the required hits in row 1. Its optional edge to 0 is inert. Thus $S=t$, $Q=t+n$.
2. For $n\ge3$, row 0 reaches every candidate. Rows 1 through $n-2$ point solely to 0. The last row points solely to a higher outside sink. Each intermediate child still has a fresh higher target to exclude. The last child misses every candidate. This gives $G=t$ and $H=2n-2$. Seek from 1 on each intermediate row and from 0 on the last, on every arm. Support now forces every required hit except the loop at 0. Deleting this loop preserves supports, so one further witness is necessary and sufficient. Thus $S=t+1$.

At $n=1$, singleton supports can force a loop without a probe. Prior observations also break the ratio. On two isolated loops, free exhaustions from 1 in row 0 already force both loops under support, while independent rows still need two witnesses. The finite sharpening uses DFS order. For arbitrary prescribed bits take row 0 reaching every other vertex and each other row pointing only to 0. Require these $2n-2$ hits and only a miss at 1 on each nonzero row. The $t$ gap probes force all hits by support, attaining $1+2/k$ even at $n>2$.

## Computing the support optimum

[The offline solver](support_dp.py) chooses which columns to force. Eligible columns are targets of extra hits with a unique actual source, their **owner**. For a chosen set $C$, add every selected target as a required absence on each source except its owner, including outside sources. Pay for occupied gaps under these enlarged sets. Their endpoints witness hits. Support forces all selected columns.

A special row has an extra hit as its sole actual edge to the least object. If it now has negative obligations, start all its gap probes at the second object. Exhaustion forces its hit at no extra cost. Without negative obligations, forcing a row costs at least a direct witness. A special hit is therefore saved if its original row has negatives or any column is selected, including its own. Pay directly for remaining hits. Conversely, choose the omitted hits forced by columns in an optimal certificate. Their enlarged negatives are mandatory, and every remaining saving is covered by the row rule or a gap endpoint. Thus minimizing this cost is exact.

Process eligible targets in order, skipping or selecting each. Charge each previously unoccupied arm gap once on the first selected target strictly inside it whose owner differs from the row. Save one probe per nonspecial extra hit when a new gap witnesses it or its own column is selected. All potential gap witnesses end at that hit, so their union is one interval with one excluded owner. Track the latest selected target and the latest earlier one of different owner. These suffice to find the latest eligible prior target for every interval and test whether it already fired. The first selection also triggers remaining special savings. With $m$ eligible columns this gives $O(m^2)$ states per layer and $O(m^3)$ transitions. The reference scans events per transition and keeps a selection mask to reconstruct actual probes.
