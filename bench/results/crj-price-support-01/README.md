# Choosing a small set of reachability plans under uncertain reuse

Suppose two searches encounter the same posting. The second visit can require another decode, or the reader can reuse the first answer. A plan that saves cursor steps may touch more distinct postings. The [earlier game](../crj-price-game-01/README.md) asks how well one can hedge this choice. Here we ask **how many plans must a planner keep, and how accurately must it choose among them?**

On the paired version of WDBench query 143, a one-slot table has to choose a single plan. One of the archived alternatives adds 146 distinct reads and 82 charges at cap two but saves 703 deliveries. It beats every single choice from the optimal unrestricted mixture. A planner with few slots can benefit from revisiting candidates it had discarded.

## Two different limits

Let $r$ be the larger number of forward and reverse roots. For a plan, a posting read $m$ times contributes $\min(k,m)$ at cap $k$. At each cap, divide expected work by the minimum work for that cap. The adversary knows the distribution and chooses the price before the draw. A nonnegative linear combination of these caps covers every common nondecreasing concave price that vanishes at zero. The distribution that minimizes the maximum ratio has value $V$. Only instances with positive cost enter the ratios.

An implementation can store at most $s$ distinct plans. With arbitrary probabilities write the best ratio as $V_s$. A second limit arises when the random draw has only $M$ equally likely outcomes. Assign each outcome to a plan, with repetitions allowed, and call the optimum $V_{s,M}$. A distribution with two plans of probabilities $1/3$ and $2/3$ needs only two stored plans but requires a multiple of three equal slots to represent it exactly.

| Question | Result | Proof and checks |
| --- | --- | --- |
| How much can a fixed menu lose? | Over unrestricted width the supremum of $V_s/V$ is $1+1/s$. For $V_{s,M}/V$ it is $1+\lceil M/s\rceil/M$. Every finite nonfree instance lies strictly below each bound. | [Rounding and sharp tree examples](grid/README.md) |
| Does finite width change the answer? | Some optimal mixture uses at most $r$ plans. At fixed positive relative tolerance a bounded number suffices for all widths. At fixed positive additive tolerance the worst requirement grows as $r^{1/4}$. | [Matching upper and lower bounds](width/README.md) |
| Can all $r$ choices be necessary? | Yes, even on $r$ matched demands. An explicit degree-three DAG uses a cubic number of vertices. The separate tree transfers also force support $r$ on sufficiently large finite instances. | [Exact unweighted graph](exact/README.md) and [tree construction](width/EXACT.md) |
| Can rounding the unrestricted mixture miss a better table? | The full recorded candidate pool wins in 88 of 180 comparisons across 20 games and nine budgets. Only 22 values are certified across all feasible plans by the integer lower bound. | [Exact finite search and certificates](tickets/README.md) |

For instance, with three plans and eight slots the worst loss factor is strictly below $1+3/8$. Spending a ninth slot improves that bound to $1+1/3$. This describes a price guarantee over logical posting work. It gives no bound on elapsed time, working memory or answer delivery. The graph constructions describe possibilities across inputs. The measured plan pools give separate evidence on fixed inputs.

## Replay

Run `PYTHON=python3.12 bash verify.sh` here in the repository. The checks use the Python standard library and the adjacent game archive. Each subdirectory lists its own proofs and verification scope. The finite checks exercise examples and recompute certificates. The mathematical bounds for arbitrary width use the proofs.

The [prior work discussion](width/README.md) distinguishes the expected price objective from a price chosen after the draw. The menu and equal-slot results concern fixed offline distributions over certified search prefixes. Online scheduling has a different information model.
