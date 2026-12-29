# Do two prices capture the cost of reuse?

A search can pay for each cursor event or once per shared posting cell. A cache can also charge the first two uses and make later hits free. Does a plan protected against both extremes automatically handle that middle case?

**One WDBench batch requires a mixture of three plans for the best guarantee.** The increase in the factor is small on that batch. The mathematical separation can grow without bound even on oriented trees with one path per requested pair.

[All 20 cases](games.tsv) · [Why two plans fail](MINIMUM.md) · [Sharp ratio](RATIO.md) · [Optimization and checking](GAME.md)

## Question and scope

Fix the graph, traversal orders and proof rule. A plan buys one retained prefix per root and direction. Charge one event per neighbor or list end delivered. Searches sharing an oriented posting cell use the same address, described by role, vertex and previous neighbor. Each search visits a cell at most once.

For a cell visited by $m$ searches, a cap price $k$ charges $\min(k,m)$. Summing over cells gives $C_k$. If $r$ bounds the number of roots per role, the two endpoint prices are distinct cells $U=C_1$ and deliveries $E=C_r$. Compare two offline games.

- In the endpoint game a plan is drawn before learning the nonnegative weights of $U$ and $E$.
- In the full game it is drawn before learning a common nondecreasing concave price for every cell, zero for an unused cell.

The adversary fixes the price independently of the draw. Divide the expected cost by the optimum for that price and minimize the worst such ratio. Let the two values be $\lambda$ and $\mu$. They are measures of logical work. We do not model wall time, replacement, prefetch, tuple materialization, borrowing another root's proof or changes in traversal order. The optimizer is offline. It changes no query plan in TripleLight.

## What happened on WDBench

We use every case from the [frozen offline cohort](../crj-posting-oracle/wdbench.jsonl) on 1,253,567,798 mapped triples. Ten named queries each have two proof rules. Paired accepts a one-sided arrival or exhaustion. Meeting additionally accepts a compatible common arrival for the same demand. Queries 125 and 132 repeat both the demand and trace within each rule. The twenty cases therefore include dependent observations. We report no full-corpus timings here.

| Query | Rule | Endpoint ratio | All concave prices | Fewest plans needed for all prices |
|---|---|---:|---:|---:|
| 234 | Either | 1 | 1 | 1 |
| 133 | Meeting | 1.271518 | 1.271518 | 2 |
| 143 | Paired | 1.194011 | 1.195427 | 3 |
| 143 | Meeting | 1.195187 | 1.196572 | 3 |

The [complete table](games.tsv) contains both factors as exact fractions. In 18 cases $\lambda>1$. Query 143 is the only query with $\mu>\lambda$, under both rules. Its 413,014 demands involve 16,096 roots per role. A price on distinct cells, second uses and total deliveries forces **three** plans even if the optimizer may use plans never found by our solver. [The integer argument](MINIMUM.md) excludes every pair.

On query 133 with meetings, the [earlier three sampled prices](../crj-price-uncertainty-01/prices.tsv) proved a lower bound of $6167/4923$. The new cut gives $\min(14E+99U)=60139$. Choose $(E,U)=(2351,275)$ with probability $1643/94594$ and $(2747,219)$ otherwise. Their expected coordinate ratios both equal $60139/47297$. The same mixture covers every concave charge.

The 20 primary cases completed with 318 distinct objective requests counted within batches, 651 flow solves including refinements and 888,383 extra inspected events. Both 143 cases needed 21 single-cap optima each. Interpolation verified another 383 support breakpoints in paired mode and 449 in meeting mode. Every other cap follows from the same linear intervals. This counts evaluations by this solver, without claiming a minimum number of cuts.

**Verification scope.** All 20 cases closed exactly and passed both public arithmetic replays. A second run of the 18 cases outside query 143, using the Python flow implementation and the packaged driver, reproduced their records byte for byte. These solvers share the graph construction. Query 143 used the checked native flow path. Its two large runs completed within the 10 GiB service limit. Neither is a second independent engine evaluation. An initial local transfer check for the Python rerun looked for the checker in an absent staging directory. After correcting the import path, both interpreters verified the same sealed download.

In the table, `support_lo` and `support_hi` are a proof lower bound and the exhibited number of plans. They coincide in every case. The denominator refers to the target vector on positive dual coordinates. `caps` counts single-cap objectives, `chord` counts support breakpoints certified by interpolation alone and `cuts` includes incomplete refinement steps. The paired and meeting rows appear separately throughout.

## Why a small gap matters

The [earlier bounds](../crj-price-uncertainty-01/README.md) gave the same sharp worst-case constant for each game separately. That leaves open what happens when both games are played on the **same batch**.

- [A three-source tree](tree/README.md) has endpoint factor one and full factor 57/55. No smaller maximum root count can have a gap. The subdivided version includes an early meeting.
- [An all-positive family](positive/README.md) approaches 9/8 under either proof rule. [A singleton bound](WIDTH.md) makes the inequality strict on any finite, nonfree three-root DAG.
- [The sharp ratio for arbitrary root counts](RATIO.md) is 16/11 at sixteen roots and grows as the cube root of the number of roots divided by three. [A second derivation and finite checks](bounds/README.md) show the role of integer caps and preserve a failed bound for padding the construction.

These results concern the geometry of the attainable prefix costs. A price distribution is a proof device. Choosing an online schedule from production observations remains a separate problem.

## What the replay establishes

1. A private run reads the frozen event transcript and a separate ordered relation. It checks the demand, policy, event counts and every selected plan's Boolean verdicts. Optimistic cuts buy the actual address of the next unread event. A cut buying any unread position triggers more inspection. Only a fully inspected plan closes the bound.
2. The native flow kernel proposes edge flows. Python independently checks capacities, conservation, absence of an augmenting path and equality of flow and cut values. A Python flow path handles wide integer capacities.
3. The public [ledger](evidence.jsonl) keeps the selected plans' multiplicity histograms, prefix commitments and optimization histories. It excludes raw graph IDs, query text, traces and answer bindings.
4. [verify.py](verify.py) ties each case to the published digests and separate optima, checks the three older mixed prices, replays both games with rational arithmetic and compares the endpoint result to direct enumeration of pairs among the returned plans. An independent [arithmetic audit](audit_price.py) checks each upper and lower bound. The [support check](support.py) can exclude mixtures of two plans using integrality alone.

**The public checks are conditional on the recorded cut optima.** The ledger does not contain the flow networks. Recomputing those requires the pinned graph, ID mapping and private traces. The independent reference for the preserved input is the [earlier HDT comparison](../crj-reference/independent-v1.json). This experiment runs no new SPARQL answers or engine timings.

## Offline reproduction

Run at the repository root with Python 3.12 or later. No solver package, network access or RDF files are needed.

~~~sh
set -eo pipefail
sha256sum -c bench/results/crj-price-game-01/SOURCES
cd bench/results/crj-price-game-01
sha256sum -c SHA256SUMS
python3 -IBS -Werror verify.py | cmp - games.tsv
python3 -IBS -Werror test_certificates.py
python3 -IBS -Werror test.py
python3 -IBS -Werror brute.py | cmp - brute.jsonl
python3 -IBS -Werror vertices.py | cmp - vertices.json
python3 -IBS -Werror exercise.py | cmp - exercise.json
(cd bounds && python3 -IBS -Werror verify.py | cmp - report.json)
for example in tree positive; do
  (cd "$example" && python3 -IBS -Werror check.py | cmp - report.json)
done
~~~

On macOS substitute `shasum -a 256` for `sha256sum`. The checks include 600 histogram games, direct enumeration of 275,208 prefix vectors for generated constraints, separate BFS enumeration of 1,137,476 vectors, 240 independent rational basis solutions and deliberate receipt mutations. The [tree checks](bounds/report.json) distinguish built graphs from large formula evaluations.

## Rerunning the cuts with the original inputs

Follow [the prefix inspection instructions](../../../docs/crj-prefix-inspection.md) for the frozen query directory, mapped store, two recorder builds and private trace directories. Only query 143 uses the expanded capture. Both captures must match the pinned demand, trace and typed answer digests. The reader needs exactly the original adjacency order. The source inventory in [SOURCES](SOURCES) also pins the checked flow kernel. From the repository root with those inputs and binaries prepared, run

~~~sh
set -euo pipefail
umask 077
export RAYON_NUM_THREADS=1
game=bench/results/crj-price-game-01
python3 -IBS -Werror "$game/study.py" \
  --queries "$SOURCE" --store "$STORE" --reader "$reader" \
  --traces "$PRIVATE" --flow "$PRIVATE/flow" > "$PRIVATE/game.jsonl"
python3 -IBS -Werror "$game/verify.py" "$PRIVATE/game.jsonl" | cmp - "$game/games.tsv"
cmp "$PRIVATE/game.jsonl" "$game/evidence.jsonl"
~~~

Omit `--flow` for the Python solver. Append case names such as `133-meeting 143-paired` for a partial run. The roster check deliberately rejects a partial file. Each game allows 256 different prices. Each price may take up to 96 refinement rounds. Each batch allows 4,000,000 extra positions and 500,000,000 potential interior probes. Exceeding a limit fails the experiment. The probe counter adds the size of the shorter arrival map for each pair in each rebuilt meeting network, including pairs whose direct thresholds make an intersection unnecessary.
