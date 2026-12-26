# What do the recorded CRJ postings determine?

This offline check asks how much the minimum certificate price could vary across graphs that produce the **same ordered operator observations**. A small frame can give sharper bounds than its paid cursor lengths alone. It can also admit two graphs with different exact optima.

## Reproduce locally

Supply one or both registered diagnostic folders and the corresponding private v1 event files. Run from the repository root.

```sh
python3 -B -m bench.vldb.crj.prefixes.visible \
  --paired "$PAIRED" "$PAIRED_TAPE" --meeting "$MEETING" "$MEETING_TAPE"

python3 -B -m bench.vldb.crj.prefixes.visible \
  --paired "$PAIRED" "$PAIRED_TAPE" --meeting "$MEETING" "$MEETING_TAPE" \
  --pool-source "$WDBENCH"

python3 -B -m unittest bench.vldb.crj.prefixes.visible.test_audit \
  bench.vldb.crj.prefixes.visible.test_bounds
```

The first command treats each request independently. The second validates the registered query bytes from `$WDBENCH/Queries/` and pools observations by predicate and immutable store across the supplied arms. Pooling gives the inspector more information. Every price still starts with an empty purchase set for each request. The tests use synthetic graphs and require no private inputs.

The CLI emits aggregate JSON only. Keep the folders, source, frames and any local diagnostics private. There is no graph reader or engine invocation.

## Evidence and scope

* `typed_answers` and `typed_rows` count complete results matching the pinned independent typed bags, including zero-row successes. Dispositions retain omissions, changed or declined frames and censored coverage separately from historical prices.
* `historical` reuses [the ledger check](../subset.md) and [price catalog](../prices.md). It requires the matching query, strategy, exact frame digest, counters and model. `matched` includes operator evidence for an incomplete answer. `typed_matches` requires both. `full_panel` is null unless every request passes both checks. Byte-identical records in different requests retain their own multiplicities and reference answers.
* `digest_only` covers matched records beyond 4 MiB, 4,096 distinct pairs or 65,536 events. All bytes pass the existing streaming check. These requests receive historical transfer only.
* `visible` covers the remaining matched frames. `visible_typed` restricts the same proof to complete answer matches. The inspector uses the tape, grouping and fixed schedule semantics to compute the bounds. It checks historical cuts afterwards. Agreement with an old optimum alone never proves an endpoint.
* `fixed` counts equal lower and upper bounds. `lower_witness` means the forced graph attains the lower sum. `upper_witness` means the forced graph or the block construction below attains the upper sum. False means the particular witness was unavailable. The bounds remain valid. For paid work A and optimum in [L,H], the ratio lies in [A/H,A/L]. Sum the per-request work and prices before dividing.
* `extra_predecessor` counts the requests on which a single additional edge was tried and the resulting change in forced-graph event optimum. An absent or unsuccessful example does not prove uniqueness.

### Trust boundary

Admission assumes honest, immutable collection, a stable ID assignment and the existing pinned references. Hash checks detect disagreement with those references. They do not authenticate a malicious collector. Grouping requires an immutable relation and a common neighbor ordering. The posted bytes omit predicate identity, so pooling requires the additional query registration.

The possible graphs are simple directed relations over unsigned 64-bit labels with ascending neighbor order, charged list ends and width-one resumes. The projection keeps the ordered distinct demands, decisions and posting observations. It deliberately discards the graph manifest as a source of graph structure, degrees, block metadata, the exact active dictionary, other operators and the SELECT output. A constructed alternative graph need only explain the operator tapes. The model makes no assertion that it reproduces the same store digest, full query plan or answer bag.

Only known direct predicates with paid demands are supported. The replay checks paired and meeting semantics, including the second delivery after a decisive first one. Free decisions, inverse paths and other schedulers require separate treatment. Unsupported inputs or exceeded inspection limits stop the check without a partial report.

## Why the bounds hold

Let W be the number of paid deliveries on one tape. E charges each neighbor or list end separately at every role and root. U pays once per distinct (role, vertex, previous neighbor) probe within one request. The catalog also checks E + λU at λ in {1,4,16}.

### 1. Force the observed edges

Recover each posting from the event sequence and its root's FIFO queue. Every emitted arc forces the corresponding incidence in the transpose. Let G contain exactly those arcs and all demand endpoints. Replay each tape on G and require identical events and decisions. Adding other incidences before an observed neighbor or after a recorded end would change the tape. For each root advance through shared, already observed probes until the first unknown key. This gives a visible prefix of length p common to every completion.

### 2. Bound a purchase

An exhaustion in any completion expands every vertex reachable in G from that root. It must pay each forced outgoing incidence there and an end for every such list. This bounds both the delivery count and the union of mandatory posting purchases.

For a positive arrival at t, let r be its first positive-length event rank in G, and d the distance from t in the transpose of G to the first unclosed posting. Use infinity for a missing rank or boundary. The arrival rank in every completion is at least **min(r, 2d + 1)**.

* If the discovery walk contains an additional edge, the last such edge enters a vertex with an open transpose posting. Its remaining suffix is forced and has length at least d. The walk needs at least d+1 neighbor deliveries and d completed lists before its final delivery.
* Otherwise the walk to the predecessor of the final edge is already the first shortest path in G under the neighbor order. Ordered FIFO BFS processes vertices by distance and then lexicographic path order. Extra arcs can only improve each existing vertex's key. This predecessor's key stayed the same, so all earlier forced vertices still precede it. Their lists cannot shrink. The final list still contains every earlier forced neighbor. Thus the arrival costs at least r. This argument includes the first nonempty return to the root.

The pending FIFO queue gives another lower bound. Before a possible direct hit, all forced remaining items and ends of earlier pending lists must be consumed. The opposite posting can rule out an arc by a recorded end or sorted cutoff. For a meeting keep exact known interior arrivals, lower-bound a missing side when the other is known, and allow the optimistic next-rank pair when both sides remain open. Endpoints are covered by direct hits.

### 3. Charge only guaranteed shared slots

Beyond a visible prefix, the first open posting has m forced remaining neighbors and its end. Every completion therefore has at least m+1 remaining slots. Assign the first m+1 actual slots the corresponding **ordinal** labels from G. These names predict no values. All roots seeing this posting agree on its observed prefix and on this numbering. A buyer advancing j more deliveries must buy at least the first min(j,m+1) slots. An exhaustive buyer buys them all, along with every other forced reachable posting.

The [posting cut](../../postings/cut.py) takes nested streams of labels. Charge each guaranteed slot once and add private weighted tokens for the increase in each root's E threshold. Clip optimistic open positive thresholds to the forced exhaustion length for this projection. Place a negative exhaustion after them with the full forced purchase set. These choices only relax the true requirements. The [event cut](../../oracle/cut.py) can use the lower ranks directly. Recompute the exact costs on G to check lower attainment. The forced graph can cost strictly more than this relaxation.

### 4. Restrict the upper purchase

Permit only hits, meetings and exhaustions already visible. A feasible purchase using just these witnesses remains feasible in every completion. One root consuming more than W probes cannot improve the recorded purchase even for pure U, since one root never repeats a width-one probe. This justifies the prohibitive upper sentinel.

To witness the upper bound simultaneously, let B be one more than the maximum W in the group. Before the next forced neighbor at every first unknown posting, reserve B unused integer labels after the recorded prefix. The verifier conservatively requires each gap to have space for all old labels plus the entire group allocation, which suffices for disjoint greedy reservations. Introduce these labels as new sink-only neighbors in the forward direction and new source-only predecessors in reverse. Distinct fresh labels cannot hit old endpoints or meet across directions. They cannot change reachability among old vertices. Any certificate relying on a later delivery must first buy a whole block. This costs at least B on both axes. Hence a minimum uses only visible witnesses. Tight integer gaps can prevent this construction.

### Small counterexample

Take loops on a and c, isolated b and d, and the ordered positive-length demands (a,c), (a,b), (b,c), (c,c). The first demand exhausts the forward cursor at a and the reverse cursor at c in two paired rounds. These cursors answer the rest. Buying the reverse exhaustion at c and the empty reverse list at b costs three. Add d→b. The same four online deliveries and decisions remain valid, yet the optimum rises to four on both axes. Pooling a second tape containing only (a,b) on the original graph reveals the empty reverse list and closes the interval at three.

## Relation to earlier checks and limitations

The [prefix inspector](../refine.py) already brackets event optima and reads extra graph prefixes to close gaps. [Posting refinement](../../postings/refine.py) names an unseen key and checks closed lists. [Observed negative closure](../../postings/closure.py) already exploits mandatory work from visible edges. This tool combines those ideas with a transpose-distance bound, shared ordinal slots and explicit completion witnesses. It reuses the existing cuts, simulator and receipt code. The tests check those reductions against literal prefix vectors. No priority claim is made for BFS, closure, min-cut or the general idea of bounding a partially observed graph.

The method can repeatedly scan a forced component per root and per target, and keeps forced profiles in memory. It is intended for small evidence. Standard reference inspection and solver limits still apply. A failed witness gives no hardness result. These offline charges establish neither execution times nor a competitive guarantee for a bounded cache, storage representation or production workload.
