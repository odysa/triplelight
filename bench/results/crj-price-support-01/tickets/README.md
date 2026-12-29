# Which plans belong in a small lottery?

Suppose a planner can draw one of 256 equally likely slots and must choose a search plan before it knows how much reuse will pay. A natural implementation rounds the probabilities in the optimal lottery. Even if we optimize those slot counts exactly, a **plan with zero probability in the continuous optimum can help**.

Across 20 archived games and nine slot budgets, allowing all recorded plans improves **88 of 180** best tables on the original support. This happens in 14 games and at all nine budgets for both variants of query 143. Just two plans chosen from the larger pool already beat the original support in 35 cases. These are exact statements about logical costs on a fixed collection of plans. They do not predict elapsed time.

[Proof and counterexamples](PROOF.md) · [All recorded plans](visible.tsv) · [Original support](budget.tsv) · [Verification report](report.json)

## One choice, three prices

In the [archived game](../../crj-price-game-01/README.md), a plan selects retained prefixes of rooted searches. A posting cell visited by $m$ searches costs $\min(k,m)$ at cap $k$. Cap 1 counts distinct oriented cells, cap 2 charges for the first two visits, and the largest cap counts deliveries. For every cap divide the lottery's expected cost by the cheapest plan at that cap. Minimize the largest resulting ratio. The price is fixed before the random draw.

On query 143 with paired proofs, a single available slot forces a deterministic choice. The best plan on the continuous support is cut 20. Cut 16 trades 146 more distinct cells and 82 more cap-2 charges for 703 fewer deliveries. Deliveries determine the worst ratio in both cases.

| Zero-based cut | Distinct cells | Cap 2 | Deliveries | Worst ratio |
|---|---:|---:|---:|---:|
| 20 | 43,760 | 55,202 | 478,527 | 1.200068 |
| 16 | 43,906 | 55,284 | 477,824 | 1.198305 |

Cut 16 costs 27,500 more at the supporting weighted price. It cannot occur in an optimal continuous lottery. With just one slot, its better balance matters more. The meeting variant also favors cut 16 at one slot. Its worst ratio falls from 159343/132586 on the original support to 477379/397758.

## What is optimal here?

Each row fixes one batch, one proof rule and one slot count $M\in\{1,2,4,8,16,32,64,128,256\}$. The 20 games share ten WDBench batches. Each compares multiple choices on the same archived instance. They are not independent samples from a workload distribution.

| Allowed plans | Result | Scope |
|---|---|---|
| Published continuous support | [budget.tsv](budget.tsv) | Best allocation on those one to three plans. Nearest cumulative rounding attains this optimum in 144 rows. |
| Any two recorded histograms | [pairs.tsv](pairs.tsv) | Best allocation with at most two distinct histograms from the same record. |
| All recorded histograms | [visible.tsv](visible.tsv) | Best allocation among all histograms in that record's cuts. It beats both smaller pools on 69 rows. |
| All feasible plans, including unseen ones | [budget.tsv](budget.tsv), column `integer_floor` | A necessary lower bound. The visible optimum reaches it in 22 rows. |

The 22 global matches comprise all 18 rows of query 234 with ratio one, query 126 paired at 128 and 256 slots, and query 127 in both families at 32 slots. **The other 158 rows have a gap between this lower bound and the best recorded allocation.** This packet leaves those unrestricted optima open. A separate study of unseen ties can strengthen particular conclusions without changing these comparisons.

| Query 143 | Necessary multiple $q$ | Sufficient slots $N$ | Best recorded ratio at 256 slots | Absolute excess over continuous optimum |
|---|---:|---:|---:|---:|
| Meeting | 8,668,526,117 | 60,679,682,819 | 121842215/101826048 | 6.835 × 10⁻⁸ |
| Paired | 48,386,723 | 48,386,723 | 122029203/102080000 | 2.759 × 10⁻⁷ |

The largest excess over the continuous optimum among these 20 games was 0.054368 at both one and two slots. It fell below 0.001 at 64 slots, stayed unchanged at 128, then reached 0.000232 at 256. The [report](report.json) gives all nine maxima as exact fractions. This is a description of the recorded cases only.

### Support, slots and fair bits

* **Support** counts distinct plans with positive probability. [Three are necessary and sufficient](../../crj-price-game-01/MINIMUM.md) for the continuous optimum on 143.
* **Slots** have equal probability $1/M$. A plan assigned $n$ slots gets probability $n/M$. The [denominator table](uniform.tsv) gives a necessary multiple $q$ for any exact table and a witness $N$ using only the recorded plans. The evidence proves that $N$ is minimal within that pool, and globally when $q=N$. For 143 meeting the two numbers differ by sevenfold. A cumulative-count implementation stores interval boundaries without allocating $N$ entries.
* **Fair bits** give a different constraint. A sampler using at most $B$ independent fair bits has probabilities that are multiples of $2^{-B}$, even with early stopping. Every nonunit game here requires an odd factor in $M$. A variable-length rejection sampler can still sample uniformly from $N$ slots. These results give no lower bound on expected random bits.

## Read the evidence

The source is the pinned [public ledger](../../crj-price-game-01/evidence.jsonl). A cut index is zero-based within the matching record. In `cuts_zero_based`, `15*2,16*1` assigns two slots to cut 15 and one to cut 16. `allocation` in the original support table instead lists counts in the order of `concave.support`. The permutation in `uniform.tsv` is one-based.

* `integer_floor` applies to all plans. `restricted_lower` and `witness_upper` agree on all 180 rows for the original support. `rounded_upper` uses a fixed cumulative rounding order. `excess` is an absolute ratio difference.
* `known=0` means no direct single-cap receipt. Every one of the 94 such critical caps lies on an exactly determined plateau and ties a directly measured cap.
* [geometry.tsv](geometry.tsv) checks when just the supporting caps suffice for every mixture. Query 143 provides counterexamples when the pool grows.
* [initial.tsv](initial.tsv) preserves the first search. Its 12,000-visit limit left seven rows unresolved. The later search combines repeated cost differences and allows 85,000 visits. All rows closed. The largest observed visit count was 12,644. Visits count recursive calls, not elapsed time. The independent checker needs neither search.

## Reproduce

Use Python 3.12 or later with the standard library. Start at the repository root. On macOS, substitute `shasum -a 256` for `sha256sum`.

~~~sh
sha256sum -c bench/results/crj-price-support-01/tickets/SOURCES
cd bench/results/crj-price-support-01/tickets
sha256sum -c SHA256SUMS
python3 -IBS -Werror verify.py | cmp - report.json
python3 -IBS -Werror test.py
~~~

The verifier checks the archived witnesses and excludes every better recorded allocation. It trusts the ledger's cut minima and feasibility. The [original study](../../crj-price-game-01/README.md) describes the additional inputs needed to reconstruct graph cuts.

Optional commands check every integer cap, expand all equivalent count splits, and reproduce each search. Run them from the same directory.

~~~sh
python3 -IBS -Werror verify.py --dense | cmp - report.json
python3 -IBS -Werror tickets.py ../../crj-price-game-01 --summary | cmp - uniform.tsv
python3 -IBS -Werror tickets.py ../../crj-price-game-01 | cmp - budget.tsv
for pool in pairs initial visible; do
  python3 -IBS -Werror search.py "$pool" | cmp - "$pool.tsv"
done
~~~
