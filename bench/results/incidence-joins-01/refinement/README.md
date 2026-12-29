# Choosing which wedges to skip on a four-part support

One orientation bit per nonzero edge determines how many two-edge products a counting kernel inspects. At a vertex each wedge pairs an edge from the preceding part with an edge to the next. The kernel skips wedges with both arrows pointing out of the middle vertex. **For any integer $h\ge1$, this planner returns at most $1+1/h$ times the minimum number of retained wedges over all arrow choices on the same support.** A separate checker verifies that guarantee from the input, returned bits and one scaled integer per edge. No search trace or optimizer is needed to check the certificate.

| Planner | Proven round cap | Technique |
|---|---:|---|
| `trim` | $64h^3$ | Freeze costly alternatives, project from cheap choices |
| `zero` | $8h^2$ | Account for both directions of motion |
| `shifted` | $2h^2$ | Change the initial coordinates and the distance measure |
| `accelerated` | $\le 3h+1$ | Smooth the pair costs, restrict the shared threshold, accelerate on an integer grid |

The [accelerated proof](PROOF.md) gives $O(m\log(m+2)\,h)$ comparison-based word operations for m support edges and $O(m)$ words. Sorted neighbor lists and moving windows avoid explicitly building any of the potentially quadratic set of wedges. The [simpler projected proof](PROJECTED.md) gives the other three variants and their correction certificates. The [strict example](STRESS.md) shows why cheap choices plus both fixed parity orientations can still cost twice the optimum in the limit, even on supports that stay connected after one vertex deletion.

This research reference makes no claim about observed latency or net planning benefit. The target is a structural count. Arrow choices do not alter predicate directions or the desired answer. Any practical decision must account for the cost of constructing the support, grouping incoming and outgoing neighbors, planning, and traversing the selected wedges.

## Reproduce

Use standard-library CPython from this directory. The output path must be new.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror checks.py
python3.14 -IBS -Werror checks.py --generate | cmp - expected.json
python3.12 -IBS -Werror near.py example.json 16 reproduced.json --method accelerated
cmp reproduced.json example-proof.json
python3.14 -IBS -Werror verify.py example.json reproduced.json 16
```

* [Input](example.json) is a lexicographically sorted, duplicate-free JSON array of `[part, key, next_key]` rows. Part is 0 through 3. Keys are nonnegative integers below $2^{64}$. Each row connects the specified part to its successor modulo four. Keys are local to a part. Coalesce parallel contributions first and provide exactly one row per nonzero. Weights are irrelevant to this score.
* [Output](example-proof.json) uses the input edge order. An `even_head` bit of one points toward the even endpoint. The lower bound is the sum of `charge` divided by `scale`. The support digest covers the compact JSON encoding with commas, no whitespace and no trailing newline. The verifier [verify.py](verify.py) checks the support identity, integral score, lower-bound inequalities and requested ratio independently. Its schedule checks do not prove how a result was obtained.
* [The solver](near.py) accepts any of the four method names via `--method`. Initially it tries the cheaper head on each edge, plus both constant head parities. It keeps the least score and the strongest lower bound seen, which can originate in different rounds. It stops early once this pair certifies the requested ratio. `--full` runs all scheduled rounds and checks the stronger terminal inequalities even if the initial policies already qualify.

## Evidence and limitations

The small example was selected to demonstrate a strict improvement. The three starting choices have minimum score 11. At $h=16$ the accelerated method returns 10 after 11 of 47 rounds and a lower bound $11{,}355/1{,}200=9.4625$. Since OPT is an integer, this certifies exact optimality. The shifted and zero-start projections also return 10, after 50 of 512 and 231 of 2,048 rounds respectively. At $h=4$ the shifted method can certify its requested tolerance while retaining score 11. None of these round counts measures elapsed time or predicts prevalence.

[The checks](checks.py) exhaust all support subsets of two labelled domains with part sizes (1,2,1,2) and (1,2,2,1). These overlapping domains give 768 support assignments, 26,244 brute-force orientation scores and 3,072 forced optimization runs covering 97,536 rounds. Other checks compare exact Huber values and gradients to explicit typed wedges, exercise freeze boundaries, validate 60,186 scalar motion inequalities, and reject malformed inputs, tampered certificates and a grid that exceeds its joint capacity. [Deterministic results](expected.json) retain the strict examples, early stops and the unchanged control.

### Why cyclic arrows require an owner

For an exact weighted count, choose one root part on each diagonal. From its roots, combine two retained wedges that meet at the same opposite vertex, multiplying the path weights. A four-cycle with a source has all its sources on one diagonal since adjacent vertices cannot both point out along their shared edge. It contributes exactly once from that diagonal's roots. A cycle with no source is directed around the ring and would otherwise be counted on both diagonals. On the secondary diagonal alone omit pairs of paths where one follows both arrows and the other traverses both in reverse. These are precisely the directed cycles. This rule works for any orientation. The packet implements the planning and certificate stages only.

### Relation to established methods

The model uses standard techniques. The unsmoothed objective is a sum of submodular binary costs covered by [Kolmogorov and Zabih's graph-cut characterization](https://www.robots.ox.ac.uk/~cvrg/trinity2005/kolmogorov_zabih_pami04.pdf). Common-threshold rounding and sorted subgradients belong to the theory of the [Lovász extension](https://www.di.ens.fr/~fbach/submodular_fot.pdf). [Nesterov's smoothing framework](https://doi.org/10.1007/s10107-004-0552-5) gives the general acceleration principle. [ESCAPE, Theorem 6](https://www.cs.cornell.edu/courses/cs6241/2019sp/readings/Pinar-2017-ESCAPE.pdf#page=6) uses wedge patterns under an acyclic orientation for four-cycle counting.

The specific results to evaluate here are the relative bound without an additive term proportional to all possible wedges, the implicit window passes, and a finite-precision certificate surviving acceleration and integer rounding. This is a targeted comparison. It establishes no priority or best-known complexity claim.
