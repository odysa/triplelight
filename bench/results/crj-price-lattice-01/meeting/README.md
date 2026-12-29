# Meeting 143 needs fewer than three fair bits on average

For `c2rpqs/143` in the meeting model the minimum over **all optimal plan lotteries** is
$$
2.9848624453877619642476008 < L_* < 2.9848624453877619642476009.
$$
The archived three-plan law with a Knuth–Yao sampler attains this minimum. Its tail probability is minimal at every depth. The archived **interval sampler** averages exactly three bits. That is sharp for contiguous intervals on the minimum slot grid. A fourth recorded plan lowers the interval mean to $3057/1024$ on a larger grid.

The key missing implication is already certified by a second price in the public ledger. These results are conditional on the recorded optima, plans and residual chain, in the same sense as the price-lattice calculation. No private replay or additional residual query is needed.

## Which plan probabilities are forced?

Fix the archived orders and proof rule. At cap $k$ a plan pays $C_k=\sum_c\min(k,m_c)$ for the oriented posting addresses with purchase counts $m_c$. Write $b_k$ for the minimum feasible payment. A law is optimal when its largest ratio $\mathbb E C_k/b_k$ equals the game value $\mu$.

For meeting 143 the positively weighted coordinates are $k=(1,2,16096)$. In this order the recorded minima, dual price and minimum weighted payment are
$$
 b=(36790,46648,397758),\quad w=(118442,44534,27409),
 \qquad \min w\cdot C=20745032991=\mu\,w\cdot b,
 \qquad \mu=\frac{20745032991}{17337052234}.
$$
Every optimal law has mean payment exactly $\mu b$ on these coordinates and puts probability one on minimizers of $w\cdot C$. Both conclusions follow by equality in the weighted bound.

Use the chain result in `crj-price-lattice-01/proof/README.md`. On the minimum-cut family each paid cap is modular. Indeed, union and intersection preserve minimum cuts. Every cap is submodular there because a cell has one orientation and its count is capped. The positive weighted sum is constant, forcing each paid submodularity inequality to be an equality. Hence each component's increment along a maximal chain is also its increment in every permitted context. Source membership gives a sum of selected increments from the minimum source set. The delivery cap has positive price, so trimming an unnecessary purchase would strictly lower the price. The final face inspection reports no unfinished purchase possible on any minimizer.

The recorded chain in `raw/faces.jsonl` has 2,692 free components containing purchases. Exactly 2,690 have zero paid increment. The two other increments occur once each. Thus every paid vector on this face has the form
$$
 C=a+i x+j y,\qquad i,j\in\{0,1\},\qquad
 a=(43768,55211,478029),\quad x=(371,952,-3150),\quad y=(502,771,-3422).
$$
The increment histogram alone does not tell us which pairs are legal.

**A second price rules out $01$.** In `crj-price-game-01/evidence.jsonl`, take `cuts[22]` in the same meeting record, counting from zero. Its final step has zero pending searches and certifies for every feasible plan
$$
 g\cdot C\ge 52049908960=g\cdot a,\qquad g=(297131,111763,68771).
$$
Since $g\cdot x=5327$ and $g\cdot y=-5327$, the bound gives $i\ge j$. In particular the putative point $(44270,55982,474607)$ falls short by 5,327. Cuts 16, 18 and 19 also exclude it. This argument uses the same coordinates, family and instance at both prices.

The remaining three vectors all occur in `sample/laws.json`. Their projected probabilities are unique because $371\cdot771-502\cdot952=-191863\ne0$. Solving for the mean $\mu b$ gives the following masses in archive order, with $D=60679682819$.

| Label | $(i,j)$ | Paid vector | $n_\ell=Dp_\ell$ |
| --- | --- | --- | ---: |
| A | 00 | $(43768,55211,478029)$ | 26265629244 |
| B | 11 | $(44641,56934,471457)$ | 5255381649 |
| C | 10 | $(44139,56163,474879)$ | 29158671926 |

Thus every optimal law projects to $p=(p_A,p_B,p_C)$. Different plans can have the same label. The archived law shows one feasible lift, including every unpaid cap. Its minimum support is three in the sense that no optimal law can have smaller support. The least common multiple of the reduced denominators of $p$ is $D$, so every equal-slot implementation of any optimum uses a multiple of $D$ slots. The archive attains $D$. Slots allow repetitions.

## The global bit minimum

Count independent unbiased bits for a single draw of a plan, with no saved state. A tree may have unbounded depth and must terminate almost surely. It need never output a slot index. Relabel any output by its paid vector. By depth $t$, including descendants of earlier leaves, at most $\lfloor 2^t p_\ell\rfloor$ binary strings can be resolved to label $\ell$. At least
$$
 F_t=2^t-\sum_{\ell=A,B,C}\lfloor 2^t p_\ell\rfloor
$$
strings remain unresolved. Knuth and Yao's generating tree attains all these bounds at once. At depth $t+1$, assign each label $\lfloor 2^{t+1}p_\ell\rfloor-2\lfloor 2^t p_\ell\rfloor$ new leaves. These counts fit the available children since they sum to $2F_t-F_{t+1}$. As $F_t\le2$, the tail goes to zero. Assign each label its archived plan. Therefore
$$
 \Pr(T_{\mathrm{bits}}>t)_{\min}=F_t/2^t,\qquad
 L_*=L_D=\sum_{t\ge0}F_t2^{-t},\qquad D_*=D.
$$
Here $L_D$ restricts the optimal law to $D$ equal slots and $D_*$ is the least slot count representing a bit-minimizing optimum. These statements allow every optimal law, including irrational ones for $L_*$. The proof requires only a forced projection and one feasible lift with a single plan per projected point.

All three masses are non-dyadic. We have $F_0=1$, $F_1=\cdots=F_6=2$, $F_7=\cdots=F_{11}=1$. The sequence stays in $\{1,2\}$ and has a period $P=1019826600$ since $2^P\equiv1\pmod D$. An exact expression is $\sum_{t=0}^{P-1}2^{P-t}F_t/(2^P-1)$. There is no need to expand it. With $S$ the first 96 terms, the tail is strictly between $2/2^{96}$ and $4/2^{96}$ since both counts recur. These bounds give the displayed decimal enclosure and reproduce `sample/costs.tsv`.

The same projection argument settles 18 more archive records. Two have a single plan and need zero bits. Sixteen have one nonzero paid increment occurring once and both endpoint labels represented with non-dyadic masses. Each needs exactly two bits on average. For **paired** 143 the putative fourth point $(44123,56148,475448)$ passes every recorded bound using just its paid coordinates in that row. This test leaves its feasibility and the global bit minimum open.

## Replay and scope

The arithmetic checks in [verify.py](verify.py) bind four public inputs by [SHA-256](SOURCES). They compare final weighted payments against commitment-associated histograms, link the single-cap floors and the projected supports, and test the archived upper bounds at all 35,504 integer cap positions across twenty records. Between known floors, the chord is a lower bound by concavity of the minimum of concave curves. The code does not reconstruct prefixes, verify private flows or execute searches. Plan identifiers commit to sorted role, root and prefix-length triples via `inspect_price.commitment`, also called by `raw/moves.py`. All claims concern these logical plans. There is no timing inference.

See [the slot and interval refinements](SLOTS.md) for a sharp interval threshold and the rigidity of the minimum slot grid. The definitions and tree method follow the CRJ price-game, price-lattice and fixed-law sampler notes and Knuth and Yao, *The Complexity of Nonuniform Random Number Generation* (1976).

Run from this directory with `LATTICE` and `GAME` set to the local result directories `crj-price-lattice-01` and `crj-price-game-01`.

~~~sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror verify.py "$LATTICE" "$GAME" | cmp - report.json
python3.14 -IBS -Werror verify.py "$LATTICE" "$GAME" | cmp - report.json
~~~
