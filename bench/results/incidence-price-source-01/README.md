# Exact prices for fixed adjacency probes

Which entire lists must a count read? Consider one simple binary relation with known labeled row and column degrees. Assign each list an additive nonnegative price, fixed independently of the unknown cells. Choose all probes before any replies. They must determine the answer for **every** filling of these margins. The optimization covers list charges. Acquiring the margins, planning and reducing the answers are additional work.

* [Scalar proof](margin1261/PROOF.md). One integer product per edge admits four plan types per free piece. In the high-corner family with $t\ge3$, reading both directions costs four entries while either direction alone costs at least $t+3$. The [low-corner example](../incidence-margin-source-01/marginaudit1262/REVIEW.md) gives $20t$ versus $4t^2+10t-1$ with forced exterior entries charged.
* [Matrix and batch proof](multiplan1282/PROOF.md). In a piece with a possible hidden interchange, the unread scores must split into a row term plus a column term. A pivot and a bipartite minimum cut optimize that choice. Exceptional high and low corners still compete. Separate product counts can share one purchase. For each coordinate a different side may be constant, and each piece may choose differently.
* [Independent answer oracle](multiaudit1277/oracle.py). Enumerate all simple fillings, group them by the purchased replies and reject any mask with two answers in one group. This test uses neither interchange feasibility nor the planner's candidates.

A subject and an object with the same term ID occupy distinct roles. An edge can serve multiple triple patterns in a binding. Lists overlapping on an edge incur both charges, and the edge contributes once to the aggregate. Adaptive probes, partial-list access, shared decoding discounts and additional incidence information change this model. The packet contains synthetic checks only. It makes no engine latency or priority claim.

## Run the checks

Use a clean, trusted checkout with LF line endings. Keep [incidence-margin-source-01](../incidence-margin-source-01/README.md) alongside this directory. Run here with CPython 3.12 or 3.14 and the standard library. The default small CI check combines the `static` and `batch` suites. Each can also run separately. The batch suite needs only this packet.

~~~sh
python3.12 -IBS -Werror tests.py
~~~

The runner compares local files against [SHA256SUMS](SHA256SUMS). If independently supplied, pass its trusted digest as `--pin DIGEST`. Authenticate the runner before executing code from an untrusted copy. For the scalar check, `--margin PATH` selects a relocated source packet. Its inventory must hash to `489a8931d42adaee22d3b00502078e517948a4aba006cc7a0fa52c83da6a1e87`. The runner checks the four scalar files and ten independent audit files against that inventory. It clears `MARGIN_REVISION` to select the current planner. Keep generated files outside the source directories.

The small run checks 601 scalar graphs with two message choices, five input refusals, the low example and every grid through $2\times2$. It executes 475 answers on 95 small relations, checks 38 plans on 17 targeted cases and verifies all 256 masks across the four canonical free $3\times3$ margin pairs.

Run the two longer suites separately offline.

~~~sh
python3.12 -IBS -Werror tests.py static-full
python3.12 -IBS -Werror tests.py batch-full
~~~

**Static.** [Scalar tests](../incidence-margin-source-01/margin1261/tests.py) enumerate through $4\times4$ on the specified grids, add 8,192 deterministic samples with seed 1261, and exercise two complementary families. The [independent audit](../incidence-margin-source-01/marginaudit1262/README.md) covers all grids with each axis at most four, plus $2\times5$, $3\times5$ and their transposes. It checks observation masks, tie partitions, signed messages, binary tariffs and reconstruction. Named checks retain all fillings for the high family at $t=2,3,4,5$. Additional compressed tests use $10^{35}$ and $10^{45}+1$.

**Batch.** [Execution tests](multiplan1282/tests.py) compare five reductions per relation on 4,703 relations, including every binary $3\times4$ matrix and both corner modes. The [plan audit](multiaudit1277/crosscheck.py) compares the matrix planner and all three batch engines to answer projections. The [certificate check](multiaudit1277/certificates.py) separately verifies piece prices, paid axes, actual variable cells and additive or one-defect conditions.

| Projection suite | Cases | Fillings across cases | Purchase masks | Sufficient masks | Plan checks |
| --- | ---: | ---: | ---: | ---: | ---: |
| core | 17 | 105 | 3,168 | 1,861 | 38 |
| synthetic | 100 | 1,970 | 19,040 | 11,241 | 250 |
| binary | 4,548 | 25,014 | 291,072 | 242,166 | 12,048 |

The binary suite takes every binary score matrix and every pair of ordered rank-one equality patterns for each of the four canonical free $3\times3$ margin pairs. The [symbolic check](multiaudit1277/symbolic.py) compares indistinguishable fillings. In a score difference, equal margins cancel the pivot row and column. A single remaining interior contrast has coefficient $+1$ or $-1$ and must vanish, even in a group with torsion. Repeat until no unknown contrasts remain. Across 65 canonical free margin pairs it checks 13,744 masks. The 8,026 thin cases and 126 other uniquely determined cases need no contrast. The remaining 5,592 masks force all 13,145 tested contrasts. This finite check complements the general proof.

## Interfaces and limits

* [plan.py](../incidence-margin-source-01/margin1261/plan.py) accepts runs of `Band(degree, message, price, count)`. The [scalar reducer](../incidence-margin-source-01/margin1261/execute.py) takes one band per vertex. The [historical histogram adapter](../incidence-margin-source-01/margin1261/solve.py) fixes message and price to degree. Its CLI requires 8,604 frames and 1,253,567,798 edges, with positive degree and frequency below $2^{32}$. These constants belong to that adapter. Its measured workload remains separate from the new solvers.
* [priced.py](multiplan1282/priced.py) returns zero-based purchased lists in input order and their total integer price. `matrix` accepts integers or integer vectors. `batch` accepts equal-width integer labels and returns a plan for separate product answers. The `splits` engine searches $2^d$ coordinate assignments. The `cuts` engine uses a node per coordinate per pivot. Each conflict capacity is one plus the sum of piece prices. For a piece of $m$ rows and $n$ columns, `auto` selects cuts if `d > (m*n).bit_length() + 2`. This is an implementation heuristic, and both engines must achieve the same optimum.
* [reconstruct.py](multiplan1282/reconstruct.py) expects a matching trusted graph, plan and score object. Its reader takes `("R", i)` or `("C", j)` and yields the complete original opposite-axis IDs. Use one-element tuples for scalar cells with `Explicit`. `Batch` sums a full corner via products of sums. Python integer arithmetic is exact.
* [Scope controls](multiaudit1277/controls.py) cover cancellations, zero prices, empty axes, and a composite modulus. Products of nonzero differences can vanish modulo four. A scalar sum can cancel varying coordinates. Use the actual matrix criterion in those cases. The code implements integer planning. The proof extends the matrix criterion to arbitrary abelian groups.

## Earlier results and scope

The [scalar proof's literature discussion](margin1261/PROOF.md#relationship-to-earlier-work) relates this problem to degree moments, FAQ, prescribed-margin matrices, structure entries, priced views and disclosure control. The degree product is also the [s-metric](https://doyle.caltech.edu/images/doyle/1/1d/InternetMath06.pdf) of the role-separated graph.

For a whole unprobed component, [Brualdi and Ross](https://doi.org/10.1090/S0002-9939-1980-0587961-2) treat invariant rectangle sums, and [Brualdi and Liu, Theorem 1](https://combinatorialpress.com/article/ars/Volume%20031/volume-31-paper-20.pdf) give a lattice result implying the zero-margin difference span in an invariant-free component. [Cavenagh and Ramadurai](https://researchcommons.waikato.ac.nz/bitstreams/224d2670-ee69-4548-8df4-4d74186ffff0/download) study unique completion of individual matrices. Here the same paid lists must determine an aggregate across all fillings, including when the residual matrix can vary. [Minesweeper](https://arxiv.org/abs/1302.0914) concerns instance-specific comparison certificates and [Ring](https://doi.org/10.1145/3448016.3457256) concerns compact indexing across six orders. Physical storage and list pricing are separate questions.
