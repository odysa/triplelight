# Batched mandatory-component checks

## Opt-in implementation and registration

The [original support gate](runtime-component.md) processes reverse
closure vertices serially. Here the eligible sequence form can take
up to 16 already-discovered vertices in FIFO order. It asks whether
**any** of their leading postings has a center with all required
spokes. It never projects a row, drops a multiplicity, changes the
ordinary evaluation order or bypasses an unexamined closure vertex.
The default remains disabled. This series is separate from the
[frozen component panel](runtime-component-results.md).

```text
Original opt-in

SELECT gate → admitted star → one reverse vertex
                             → one leading cursor
                             → count or reset at first gap
                             → discover predecessors → FIFO

Batched opt-in

SELECT gate → shape + dictionary resolver → traversal
                                             ├→ bounded visited FIFO
                                             └→ one charged batch
                                                 ├→ minimum of live heads
                                                 ├→ cyclic fixed groups
                                                 │  or conditional probes
                                                 └→ remaining free spokes
                                   no support → expand every batch member
                           failure or support → ordinary evaluation
                 full exhaustion without support → empty answer
```

Use the hidden experiment entry
`MemoryBudget::with_component_flow(vertices, work, batch, mode)`.
The new modes are `ComponentFlow::Scalar { width }`,
`Aligned { width }`, `Omit` and `Calibrated { seed }`. The cyclic
group width clamps to 1 through the number of fixed spokes. No
fixed spokes means an immediate free-spoke check. Batch size clamps
to 1 through 16 and cannot exceed the vertex allowance. The original
zero-vertex refusal remains in force. A direct closure without a
leading edge uses the original scalar support rule. No environment
variable selects a production mode.

### Safety and lifetime

The eligibility check, including its exclusions of hidden correlations,
OPTIONAL, UNION, nontrivial projection, graph scopes and query modifiers,
is unchanged. Only the full SELECT fallback can use this proof. The
anchor is always considered first for zero-length closure. A batch
contains already visited distinct vertices. When it empties the ready
FIFO, later expansion may still append to its newest partially filled
tier. The queue reader therefore advances past a tier only after a
successor tier exists. A chain ending in a late positive witness
tests this boundary.

Taking the minimum active leading head merges sorted sources without
materializing their union. Fixed predicates and endpoints do not
depend on the closure vertex. A count miss rejects only the current
center. A successor y > c certifies that every key in `[c,y)` fails
the same fixed spoke. For every head below y one lower-bound seek
finds its first surviving key. An exhausted posting excludes all
remaining centers in **this batch**, never future batches. A missing
free leaf also rejects only its current key. The maximum representable
ID terminates a one-key rejection without wrapping. Once no batch
member can supply a supported center, the traversal expands every
member and resumes the FIFO. Success requires ordinary execution,
even if several owners shared the supporting center. Thus coalescing
duplicates cannot alter the answer bag. Only complete witness-free
exhaustion yields an empty answer.

The batched scan charges a vector of two `TermId` values per configured
lane before allocation. It checks the exact reported capacity, uses
no reallocation and retains the grant through all frontier growth.
On this target each lane adds 16 bytes, up to 256 bytes. With S
visited-FIFO slots and b configured lanes, overlapping recorded payload
is `24S+16b` bytes. Dictionary copies are temporary before the walk.
These reservations exclude allocator metadata, unreported allocator
rounding, stack, code, underlying indexes and serialization. A denied
scratch reservation, a partial vertex or work allowance or failed
allocation discards the entire speculation. Storage errors and
cancellation still propagate. The vector drops before its grant.
There is no scratch file, partial publication or unmetered retry.

The diagnostic report adds scratch bytes, batch count and actual
omissions. The original work definition still charges lookup, count,
seek, slot probe and 64-word initialization units. Local scans of at
most 16 lanes per center, grouping arithmetic and coin generation
are not independently priced. The [seek model](runtime-flow.md)
concerns only the leading and fixed requests. FIFO, lookups, closure
expansion, free leaves and fallback are separate costs.

### Policy details

A group pointer persists within each batch and starts at posting
zero on a new batch. Each visited group charges all its members,
including on an infinite miss. The farther successor wins a group,
with ties resolved by smaller posting index. Conditional probing
uses the same rule and eligibility as the
[constant-probability analysis](runtime-flow-minimax.md). If an
advance consumed at least two distinct old keys, the next probe can
skip its winning posting **only** when another posting already misses.
The decision never suppresses a possible positive answer.

The calibrated mode uses the actual batch occupancy and fixed count.
A deterministic 64-bit state is carried through the query. At each
eligible decision update it to `6364136223846793005 × state +
1442695040888963407` modulo `2⁶⁴` and omit when the new state divided
by `2⁶⁴` is strictly below the [registered rational p](runtime-flow-minimax.md).
Integer arithmetic avoids floating-point threshold drift. The seed
stream is a reproducible implementation control. It does not meet
the theorem's independent-coin assumption and no empirical expected
ratio is claimed. The exact theorem calculations and the fixed-seed
realizations are separate experiments.

## Frozen physical protocol

[Registration](../bench/results/runtime-accounting/flow/physical-plan.json)
commits the numeric fixtures, predictions, arms, pairings and output
schema before the Rust diagnostic runs. This is a structural replay
on synthetic RDF snapshots. The V20/V21 logical inputs were already
studied. These are implementation checks, with no independent
performance generalization.

* Include all 210 [adversarial instances](runtime-flow-minimax-plan.md)
  at lengths 2, 16 and 64, without filtering by outcome. Include all
  384 V20 sampled sparse, mixed, dense and full-support fixtures.
* Construct one in-memory snapshot per instance. Intern center IRIs
  in numeric order. One reverse anchor has a self-loop and n incoming
  predecessors. Each primary set leads to one predecessor. Alternate
  outgoing and incoming fixed spokes. A free spoke has exactly one
  value for every center. A disjoint pattern has two bindings. All
  dictionary constants exist, including in empty postings.
* Compare 13 arms in fixed order. Include ordinary evaluation, serial
  source-order count and first miss, cyclic counts and seeks at width
  one, two and all, always omitting when eligible, and calibrated
  seeds 0, 1 and `2⁶⁴−1`. Repeated settings for small k remain
  distinct tickets. Every arm uses fresh 32 MiB nonspilling memory.
  Enabled checks use n+1 vertices and `2²²` work. Batched arms
  request n lanes.
* Run both raw IDs with decoding for verification and fully owned
  embedded Rust execution. The full 594 × 13 × 2 denominator is
  15,444 calls. Compare the exact typed bag to direct enumeration of
  each primary occurrence present in every fixed posting and both
  disconnected bindings. Retain all attempted outcomes in order.
  Query failures and mismatches fail the check.
* Independently predict leading, fixed, dynamic and closure calls,
  dictionary lookups, vertices, batch count, omissions, initialization
  blocks, scratch and frontier bytes from the input lists. Check
  arithmetic of the full work report and require identical membership
  probe counts on the same frontier. For empty proofs verify exact
  recorded peak overlap and zero materialization. Verify the guard
  counters are identical across delivery paths, the ledger is clean
  and no refusal or spill occurred.
* The primary comparisons pool **one** IDs invocation per fixture and
  arm. Record pairwise lower, equal and higher work and reservation
  peaks, plus all exact per-ticket counters in both modes. These
  compare logical work and capacity, without elapsed-time inference.
  No HTTP, WDBench, process-memory or default-enablement conclusion
  is in scope.

## Reproduction

From a clean checkout of the worker revision in the resulting
receipt, choose an empty private output path. One ignored Rust test
performs the entire diagnostic. The controller strips inherited
tuning and private source environment variables, sends only numeric
fixture lists and uses one test thread. A failure preserves the
flushed prefix and log in that directory. Use another directory for
a subsequent attempt.

```sh
export CARGO_BUILD_JOBS=1 CARGO_INCREMENTAL=0 CARGO_PROFILE_TEST_DEBUG=0
export RAYON_NUM_THREADS=1 RUST_TEST_THREADS=1
m=bench.vldb.component_flow.physical
a=bench/results/runtime-accounting/flow
python3 -B -m "$m" plan | cmp - "$a/physical-plan.json"
cargo +1.100.0 test --locked -p triplelight --test spill --no-run --message-format=json > "$PRIVATE/build.jsonl"
binary=$(python3 - "$PRIVATE/build.jsonl" <<'PY'
import json, sys
found = [v["executable"] for v in map(json.loads,open(sys.argv[1]))
         if v.get("executable") and v["target"]["name"] == "spill"]
assert len(found) == 1
print(found[0])
PY
)
python3 -B -m "$m" run "$binary" "$PRIVATE/flow"
```

Compare the canonical uncompressed stream digests from separate
runs. Toolchain and executable hashes can be machine dependent.
