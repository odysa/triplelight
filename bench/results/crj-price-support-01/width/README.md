# How many reachability plans suffice at finite width?

A system may know which pairs need reachability proofs before it knows how much repeated access to the same posting will cost. It can precompute a distribution over search plans, then execute one draw. How many different plans must it keep to stay close to the best such distribution?

A cell read by $m$ roots costs $\min(k,m)$ at cap $k$. Increasing $k$ by one charges only cells whose multiplicity reaches the new cap. Thus the slopes of a plan's cost curve count cells, and each bend records a multiplicity. This connects two parts of the answer. The upper bounds preserve a small set of important features of these curves. The lower examples force each missing plan to erase a specific bend.

## Model and order of choices

Let $D\subseteq F\times R$ be a finite, fixed set of distinct demands, with forward roots $F$ and reverse roots $R$. Width is $\max(|F|,|R|)$ and $r\ge1$ is an integer upper bound on width. Hence $|D|\le r^2$. We take worst cases over demand sets and graph sizes at this width. The results do not fix $|D|$ separately.

* Each root has a fixed finite BFS trace over ordered lists of distinct neighbors. Reverse searches follow incoming edges. A posting address includes the role, vertex and previous neighbor, using a start symbol for the first read. A read returns one neighbor or the list end. All roots in one role use the same order for a given list and read an address at most once per trace.
* A plan $P$ retains one prefix per root, shared across all demands incident to it. A pair uses only its own two prefixes. Under the direct rule, a positive answer needs discovery of the other endpoint and a negative answer needs exhaustion of one search. The meeting rule additionally permits a positive answer by concatenating two discovered paths at a common vertex. Identity under reflexive closure can be resolved for free. Either full trace suffices, and extending the prefixes cannot destroy a certificate. The upper proofs need only these last two properties and the stated cell model.
* For cell $c$ let $m_c(P)$ count the roots retaining a read there. All cells use one common nonzero nondecreasing concave price $f$ on $\{0,\ldots,r\}$, with $f(0)=0$. Define $C_f(P)=\sum_c f(m_c(P))$ and $b_f=\min_P C_f(P)$ over feasible plans. Exclude free instances, equivalently assume every feasible plan reads at least one cell.
* First commit to a distribution $p$ over feasible plans. The adversary knows $p$ and fixes $f$ before one plan is drawn. The objective is the worst expected ratio $\sup_f\mathbb E_p C_f/b_f$. The denominator is optimized separately for each price. The probabilities can be arbitrary real numbers. Support counts distinct prefix vectors with positive probability.

For integers $1\le k\le r$ write
$$
 C_k(P)=\sum_c\min(k,m_c(P)),\qquad b_k=\min_P C_k(P).
$$
For integer $s\ge1$ let
$$
 V_s=\min_{|\operatorname{supp}p|\le s}\max_{1\le k\le r}
        \frac{\mathbb E_p C_k}{b_k},
 \qquad V=V_\infty.
$$
This cap formula is exact for the price objective. Write $d_i=f(i)-f(i-1)$ and $d_{r+1}=0$. Then $f(m)=\sum_{k=1}^r(d_k-d_{k+1})\min(k,m)$, with all coefficients nonnegative. A bound on all expected cap costs also bounds every expected price cost because the minimum of a weighted sum is at least the weighted sum of minima. Each individual cap is an allowed price. The argument depends on using the same distribution throughout.

## Results

For each target, take the supremum over the finite nonfree instances above of the **least positive integer** $s$ satisfying the target. The constants in the orders below are absolute, uniform in width and tolerance. Write $\log^+ x=\max(0,\log x)$.

| Target | Worst required support |
|---|---|
| $V_s=V$ | $r$ |
| $V_s\le(1+\eta)V$, $0<\eta\le1$ | $\Theta\!\left(\min\{r,\eta^{-1},\sqrt{(1+\log^+(r\sqrt\eta))/\eta}\}\right)$ |
| $V_s\le V+\epsilon$, $\epsilon>0$ | $\Theta\!\left(\max\{1,\min(r,r^{1/4}/\sqrt\epsilon)\}\right)$ |

At fixed relative tolerance the worst support is bounded independently of width. At fixed positive additive tolerance it grows as $r^{1/4}$. The distinction is possible because the best worst-price ratio $V$ itself can grow as $\sqrt r$.

**Truth values and graph class.** The upper bounds allow mixed answers. For $r\ge2$ all three worst-case statements hold even when restricted separately to either of the following classes.

* Connected orientations of trees of maximum undirected degree three with every **requested** pair true by a unique nonempty path.
* Connected orientations of trees of the same degree bound with every requested pair false and every edge visible to a rooted traversal.

The two tree families use demand subsets. Every pair being requested is a further condition. The same lower bounds also hold on weakly connected DAGs of maximum undirected degree three with $D=F\times R$ and all answers true. The added demands there can have multiple paths. For exact optimality the tree examples need only a matching of $r$ demands. The positive-error lower bounds allow general demand subsets. These graph results work with positive or reflexive closure and with either certificate rule, under every fixed adjacency order. The optimal probabilities themselves can depend on the order. At width one a single cap and one plan suffice.

## Proof guide

1. [Upper bounds](UPPER.md) reduce two-prefix certificates to a bipartite conflict graph. A single threshold couples all root decisions. For relative error, match marked cap costs and threshold-bin masses, then reoptimize on the resulting support. For additive error, label the two ends of a maximum-flow path by their cap indices. Bounding the contribution of each pair of scales makes it possible to reserve approximation error before selecting interpolation points. The proof gives $V_{\min(r,\lceil750q\rceil)}\le V+(7/8)\sqrt r/q^2$ for $q\ge1$. Both upper constructions use polynomial-size rational programs for rational tolerances and explicit traces.
2. [Transfer to posting graphs](GRAPHS.md) turns nested or disjoint owner sets into unweighted, bounded-degree graphs. Strict BFS depth forces every relevant list end to be charged before a positive crossing. Projection and completion give simultaneous bounds for every support size.
3. [Relative lower bound](RELATIVE.md) uses one ordered split across several widely separated scales. A second-difference test detects missing splits after a bounded correction for auxiliary choices.
4. [Additive lower bound](ADDITIVE.md) puts the varying bends near the largest caps. A single extra row makes the optimum large while keeping all the relevant split costs tied under one exposing price.
5. [Exact support](EXACT.md) gives a matching whose optimal split law has positive mass on all $r$ rows. Small positive error can still permit much smaller support.

The [companion grid note](../grid/README.md) treats the sharp unrestricted-width supremum $1+1/s$ and the separate constraint of uniform tickets. No result in this note requires a bound on the common denominator of probabilities.

## A fully enumerated two-demand example

For width two the graph verifier builds the [matching construction](EXACT.md) and applies [finite transfer](GRAPHS.md) at scale $W=1001$. The following are actual event counts, including ends. Each row $(x,y)$ gives its cap-one and cap-two costs. The table uses increasing neighbor IDs.

| Graph and certificate rule | Vertices | Nondominated cost rows | $V_1$ | $V$ |
|---|---:|---|---:|---:|
| False tree, either rule | 1,025 | $(465,476),(468,468)$ | $156/155$ | $429/427$ |
| True tree, direct | 1,065 | $(556,662),(660,660)$ | $331/330$ | $8745/8719$ |
| True tree, meetings allowed | 1,065 | $(554,653),(651,651)$ | $653/651$ | $64449/64255$ |

For example, give the first row of the false tree probability $p$. The two ratios are $1+(1-p)/155$ and $1+2p/117$. They are equal at $p=117/427$, giving the value in the table. Exhaustion of either endpoint suffices for each negative demand. For a true pair the verifier enumerates arrival times and, when allowed, the two discovery times at every common vertex. A dominated prefix-length pair can only cost more. The matching permits direct enumeration of the remaining combinations. The rank bound allows at most two rows at width two. On each such segment the maximum of two affine normalized costs is minimized at an endpoint or at their intersection.

**Failures and limits retained in the checks**

* At $W=11$ and $101$ the false tree and the direct positive tree have $V_1=V=1$. These small realizations lose the strict auxiliary gap. With meetings the two posting orders even disagree on whether there is a gap at these scales.
* Removing the central delays in a separate positive example leaves 884 resource events after a crossing, summed across roots and both orders. The projection proof would overcharge a crossing root.
* For relative compression, one cell has occupancy 17 on the first of 32 equal threshold intervals and one elsewhere. With only cap one marked and four equal bins, sampling the first interval of each bin gives cap-17 cost 5 against the target $17/6$. The selected support allows reweighting.
* For the additive tangent bound, take a single cell of multiplicity one with probability $99/100$ and 17 otherwise. In $[16,32)$ the two-interval quantile construction has interior knot $2504/107$. At cap 23 the rare row has excess 6 against its individual allowance 4. The proof uses the allowance in expectation. These last two controls test approximation steps on cost arrays.

This model studies offline prefix certificates. Choosing a plan after seeing the price, choosing a price after seeing the sampled plan, arbitrary cross-pair inference, and physical cache replacement are different problems. No execution-time, memory or workload improvement is implied. The explicit graph-size bounds are existence estimates.

## Background and contribution

[Goel and Estrin](https://web.stanford.edu/~ashishg/papers/aggregate.pdf#page=3) distinguish the worst expected ratio from the expected worst ratio under concave costs. [Goel and Post](https://arxiv.org/pdf/0908.3740#page=4) give an oblivious distribution over routing trees, and their [later paper](https://www.theoryofcomputing.org/articles/v008a015/v008a015.pdf#page=4) uses the slope-difference decomposition into caps. [Lipton and Young](https://arxiv.org/pdf/cs/0205035#page=3) and [Klein and Young](https://www.cs.ucr.edu/~neal/publication/Klein15Number.pdf#page=11) study small supports in zero-sum games. [Afiouni and colleagues](https://arxiv.org/pdf/2412.14337#page=3) study commitment with sparse strategies. [Selected references](references.bib) give publication details.

Cap expansion, finite minimax, basic LP solutions, threshold representations of monotone choices, the top-$k$ convex formula and max-flow/min-cut are established tools. The statements developed here concern the dependence on width and precision in the two-prefix posting model. The cap-labelled flow bound, the two finite compression arguments, and the matching lower constructions explain why this particular matrix family has these rates. These comparisons do not establish literature priority.

## Offline checks

Use Python 3.12 with its standard library. From this directory run the following commands.

~~~sh
python3.12 -IBS -Werror check.py
shasum -a 256 -c SHA256SUMS
~~~

The reader checks the manifest, recomputes three reports and compares their bytes. For an individual check, run for example `python3.12 -IBS -Werror graphs.py | cmp - graphs.json`.

| Program | Archived report | What is checked |
|---|---|---|
| [upper.py](upper.py) | [upper.json](upper.json) | 1,068 priced networks, 30,934 selected cell-cap budgets, 5,760 scalar clipping tests, repeated knots, frozen tangent bounds and failure cases |
| [profiles.py](profiles.py) | [profiles.json](profiles.json) | Six multiscale and six high-cap auxiliary games at their breakpoints, including prices, curvature, penalties and missing-bend identities |
| [graphs.py](graphs.py) | [graphs.json](graphs.json) | Matching laws at widths 2 through 9, 27 finite graphs through width four, both posting orders, 7,614 completion-cap comparisons and exact width-two frontiers |

The graph examples are fully generated in memory. Large widths in the profile report use symbolic owner counts. The checks exercise finite identities and examples. The asymptotic bounds and support-preserving maps are proved in the accompanying notes.
