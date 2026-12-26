# What the source supports

This is a source audit and offline Python replay. [The source list](sources.sha256)
pins the files reviewed. It is neither a dependency closure nor a binary pin.
Line numbers refer to that snapshot. No Rust binary is required for the
standalone checks. All synthetic labels are stable integer IDs chosen before
a graph is selected.

## Eligibility and evidence

Under `crates/triplelight-exec/src/path/` the following paths implement the
relevant contracts.

| Source | Relevance |
| --- | --- |
| `crj/rows/mod.rs` 16–106 | Materialized rows, distinct bound endpoint columns, known recursive walk, common goal and capacity check. A one-demand test still needs both columns. A constant endpoint expression or an enabled strip plan can decline the experiment. |
| `crj.rs` 426–438 | Verdict retention for a distinct pair. |
| `crj/search.rs` 98–111, 208–217, 262–311 | The selected key uses posting head and previous neighbor. Step returns one neighbor or END. A maximal ID can produce a synthetic END. Nonempty self-returns count as arrivals without a second expansion. |
| `crj/search.rs` 604–630, 677–731, 794–864 | Storage orientation accounts for inverse predicates. Rolling resets the selected side, preserves one opposite goal, checks direct arrivals and exhaustion, and only composes eligible negative closures. |
| `crj/protocol.rs` 113–139, 241–276 | Opt-in composite, rebate and opposite-tie modes expose (p,q)=(1,4),(1,1),(2,1). Both directions and both proof rules exist. The arbitrary integer proof prices are broader. |
| `crj/search/composite.rs` 91–251 | Gap and quote logic, equality purchases, strict opposite-first waiver and actual-arrival meetings. Both tied events are committed on the strict path. |
| `crj/search/watermark.rs` 105–171 and `crj/search/deferred.rs` | Watermarks classify posting predecessors. A classified pending cell in an experimental shadow schedule can be unpaid. A classified predecessor does not automatically provide the previously returned payload. |
| `crj/telemetry/mod.rs` 540–566 and `crj/frames.rs` 132–163 | Neighbor delivery can use a frame continuation or strict seek. A logical event is not a count of physical seeks. |

The shared-positive constructions never trigger a settling opposite event. Their
payable histories therefore coincide under the three reviewed policies, despite
differences in tie order, quotes or bookkeeping. The optional comparator
reconstructs both orientations, inverse flags and each proof mode. It checks
two cut evaluators and three policy predictions on 408 requests with three
price pairs. The 216 repeated-work replays all reach equality. This comparison
uses the original shared positive path and single-root cycle families.
Another 192 challenges compare the strict scheduler and every cutoff on the
private-terminal and paired adversarial examples. Across both panels the
independent prices match at all 12,744 cutoffs. The whole-batch waiver and
its new arrival tests are implemented only in the standalone Python model.

## Hidden information is a restriction on the scheduler

The scheduling code evaluated here reasons over arrivals and paid keys. In
`crates/triplelight-core/src/storage.rs` lines 107–148, the wider Probe interface
also has count, arbitrary seek, in-frame membership, visit, collection and
intersection operations. A planner using those to reveal unseen neighbors is a
different information model. Internal prefetch, frame counters or elapsed
probe time might also convey information. They are excluded as policy signals.

Under `crates/triplelight-storage/src/disk_index/`, `mod.rs` 34–61 gives the
256-row block size and version-specific checksums. `reader.rs` 54–111 and
262–293 describe additional directory state including encoded offsets and
last keys. The checker compares only the specified labelled degree and row
fences. Equal fences are **insufficient** to assert equal block lengths,
checksums, term dictionaries, component labels, snapshot identities or bytes.
The spacing argument applies to a single sorted relation starting at row
zero. Multiple predicates, quad indexes, relabelling during ingestion and
other physical layouts need separate validation.

## Explicit failure controls

* With a=1 and unspaced global 256-row blocks, H=51 and a single candidate
  length 51, every per-posting fence agrees. Yet the second subject-major
  block ends with (511,612) in the reference, (511,561) in the shortened
  opposite graph and (511,409) in the positive graph. The inert spacer fixes
  this specific leakage and is verified across both sort orders.
* One additional center ID from x's incoming list suffices to choose the
  correct side on these cycles. The original predecessor f_(M−1) signals an
  opposite short arm, a shortened predecessor identifies the selected arm,
  and g signals the positive switch. Free arbitrary inspection therefore
  permits a ratio of one with ordinary certificates. A membership test of
  g→x alone also reveals the sign if free inference is permitted.
* Transferring a prior positive suffix changes the comparator. In the small
  shared example the first root costs eight, then x₂→y costs two before using
  cached y→g. The resulting plan costs ten or less. The committed work of
  28 exceeds twice that broader optimum. This is why the two positive
  constructions have distinct roles.
* For a=0 and candidate lengths 1,2,3,4,20, charging just the last prefix
  gives 4157/2636, below the true 125/76 supplied by prefix four.
* In the auxiliary rank game D=(1,2), denominators (2,2), own bills (1,2),
  identity charging gives at most 5/4. Charging both levels to the second
  target gives the actual 3/2. This example is an abstract rank game.
* With inference, a=5, H=1 and meetings, the negative-world bound against
  ordinary FIFO denominators is 9/22. The positive world costs 12/29 of
  its FIFO OPT and therefore controls the mixed value.

## Related models

These antecedents are referenced by the existing repository notes. They
limit what can be claimed from the new checks.

* `bench/vldb/crj/composite/MODEL.md` relates price coverage to
  [Koufogiannakis and Young](https://arxiv.org/abs/0807.0644). The generic
  sparse-cover factor is established background. Here we use the additional
  FIFO order, endpoint arrivals and commitment rule to analyze equality.
* `bench/vldb/crj/composite/DEFERRED.md` omits individual selected events
  while carrying a shadow clock into later pivots. Our waiver stops the
  **entire** batch or commits both events at a tie. The two policies may
  save different amounts. Guarantees here concern completed inputs only.
* `bench/vldb/crj/hidden_gates/README.md` and `PROBES.md` already use fixed
  distributions for randomized lower bounds and paid observations.
  [Yao's principle](https://doi.org/10.1109/SFCS.1977.24) and
  [scheduling polyhedra](https://doi.org/10.1007/BF01581271) are relevant
  to the averaging and rank inequalities. The finite game in this package
  compares opposite stopping ranks under a fixed price.
* `bench/vldb/crj/dual_cost/README.md` discusses
  [bidirectional search with adjacency access](https://arxiv.org/abs/2410.14638).
  Multiple ordered demands, mandatory END events, negative closures and the
  shared-key bill change the comparison here.

We make no claim of priority, general graph-search optimality, speedup or
storage reduction. The pinned source list covers the engine review and
optional cross-check. The literature pointers provide context.
