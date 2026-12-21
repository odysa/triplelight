# Segmented frontier registration

The [serial component check](runtime-component.md) and
[batched extension](runtime-flow-physical-plan.md) retain each visited
non-anchor ID twice. Their segmented construction caps memory and avoids
resizing copies. A miss must search every existing segment. In a previous
depth-4096 control the 65,536-unit budget expired at 3,924 vertices with
53,626 slot probes. Can one logical hash table recover the proof with
fewer bytes, including split work, while preserving safe fallback?

## Architecture

```text
Original opt-in

reverse traversal → FIFO of bounded tiers
                      each tier → 2c open-addressed slots + c queued IDs

Independent opt-in

reverse traversal → one FIFO interface → tiered control
                                      ↘ segmented linear table
                                         immutable FIFO ordinals
                                         one bucket head per ordinal
                                         one link per ID
                                         incremental in-place split
                            work stop → discard speculative index
                            success   → retain FIFO order
          ordinary SELECT ← any witness or incomplete proof
             empty result ← successful witness-free exhaustion
```

After configuring `with_component_guard` or `with_component_flow`,
apply `MemoryBudget::with_component_linear_frontier()`. The extra
switch cannot enable eligibility and has no effect on an unconfigured
budget. All modes remain disabled by default. There is no process
switch, storage change, planner rewrite or graph mutation.

An anchor stays separate, including its zero-length match and self loops.
The first grant holds up to eight non-anchor IDs. Each later grant can
at most double current capacity. Vertex and available-byte checks clip
each grant. The linear arm reserves 16 bytes per slot before trying to
allocate, checks exact reported capacity and never grows an existing
segment. An entry holds one 64-bit ID, one 32-bit bucket head and one
32-bit next link. Links encode ordinal plus one. The vertex cap is
at most 2²⁰. The fixed directory holds eighteen segment descriptors.
It uses binary search on segment starts, including clipped grants. Any
further growth request after directory exhaustion fails closed.

Let t be the number of active non-anchor IDs and buckets. For t>0 let
B be the greatest power of two at most t. Compute h by multiplying
the term ID by `0x9e3779b97f4a7c15` modulo 2⁶⁴ then reversing its
bits. Take h modulo B, increasing the modulus to 2B for buckets below
t−B. Every distinct arrival first looks up the pre-growth bucket,
even at the vertex cap. Duplicates have no effect. For a new ID, append
its entry and split old bucket t−B into buckets t−B and t, then link
the new ID. For t=0 just append and link. The split reads each old
next link before overwriting it. All other buckets retain their exact
members by the modulus rule. A split can change chain order, but ID
locations, FIFO order and cursor order remain fixed.

Each lookup head, candidate equality test, new entry, split head and
old entry relink is a charged probe. Every inspected old entry is
relinked, including those remaining in the old bucket. Migrations
to the new bucket are a subset. Cancellation and work checks precede
these steps. A work cutoff during destructive relinking invalidates
the entire private index before returning. A failed reservation,
allocation, vertex bound or partial proof always returns control to
the original evaluator after grants drop. Cancellation and storage
errors still propagate. Nothing is published before full exhaustion.
The tiered control charges slot probes plus one initialization unit
per up to 64 empty words. The linear arm initializes entries on append.
Neither prices arithmetic, directory probes or cache traffic.

At capacity S the reported frontier is 16S bytes in the linear arm
and 24S in the control. Each configured batch lane contributes another
16 overlapping bytes in either arm. Dictionary lookup strings have
temporary charges before traversal. The ledger excludes fixed stack
state, allocator metadata, unreported allocator rounding, storage,
result transport and test harness. It is a reservation bound.
It cannot certify a process RSS limit.

## Frozen panel

The [generator](../bench/vldb/component_flow/linear_inputs.py) and
[registration](../bench/results/runtime-accounting/flow/linear-plan.json)
fix a single synthetic query, all graph hashes, ticket order, budgets
and a Python counter model before execution. Each graph has a cyclic
reverse closure with a self-loop, an unreachable but otherwise valid
center, a single potential witness at the last ID, and an independent
four-row component. The expected typed bag is empty on a miss and
exactly four distinct projected IRI rows on a hit.

* Chains and fans have 16, 17, 4,096 and 4,097 vertices including the
  anchor. The four chain misses must match the earlier depth controls
  byte for byte. A chain repeatedly drains a partially filled segment.
  A fan fills the queue before the first non-anchor batch.
* The low and high layouts preseed unrelated reflexive triples in a
  serial `MemorySnapshot`. The 64, 256 or 384 non-anchor IDs agree
  respectively in all-zero or all-one low bits of h up through the
  next power of two. This deliberately forces quadratic candidate
  comparisons for unsuccessful lookups. It also concentrates the top
  bits used by the tiered control. No random hash assumption applies.
* Both answers on each shape give 28 graphs. Each uses a fresh
  non-spilling query budget and either raw IDs followed by decoding
  or owned terms. Each tests disabled, serial count, serial aligned
  and eight-lane aligned singleton groups. The three active schedules
  each have independent tiered and linear arms.
* Normal uses 32 MiB, 4,096 vertices and 65,536 work units. Tiny uses
  32 MiB, 16 vertices and 64 work units. Expanded uses 32 MiB, the
  exact vertex count and 2²² work units. Eight further cells keep the
  expanded allowances and test exactly one byte below and at each of
  16n, 16n+128, 24n, 24n+128 bytes for n non-anchor IDs. Keep every
  cell even when two thresholds happen to coincide.

The total is 28 × 11 × 2 × 7 = 4,312 calls. Every successful call
requires exact typed bag equality. Every incomplete proof must match
the disabled arm's outcome and materialization count under the same
budget. A memory refusal remains a refusal. Every empty proof must
materialize zero rows. Each query must respect its quota, reconcile
work and probe subsets and end with no live reservation or spill.
The [independent model](../bench/vldb/component_flow/linear_model.py)
uses Python lists of chains, exact emulation of tiered vacant slots,
and graph-specific traversal recurrences. It predicts every reported
guard counter and cutoff, including partial splits, separately from
the ordinary evaluator. Keep all mismatches and failed runs. Retain
all ticket-level data and sum paired outcomes by policy, displaying
IDs separately to avoid double counting modes. No elapsed-time,
cold-cache, production or WDBench performance inference is planned.

For a specific prior check the model predicts that the 4,096-vertex
chain miss under normal limits moves from work exhaustion to a
complete proof with 33,135 units and 65,520 serial frontier bytes.
The next depth should still fall back at the vertex limit. Collision
panels and small capacities can erase a structural work advantage.

## Commands

From a clean checkout containing this registration, a fresh directory
and a build of the matching ignored integration test are required.
Leave at least 15 GiB plus 256 MiB free for the guarded runner.

```sh
python3 -B -m bench.vldb.component_flow.linear plan > /tmp/linear-plan.json
cmp /tmp/linear-plan.json bench/results/runtime-accounting/flow/linear-plan.json
cargo test --locked -p triplelight --test spill --no-run --message-format=json > /tmp/linear-build.jsonl
binary=$(python3 -B - <<'PY'
import json
records = [v["executable"] for v in map(json.loads, open("/tmp/linear-build.jsonl"))
           if v.get("executable") and v["target"]["name"] == "spill"]
assert len(records) == 1
print(records[0])
PY
)
python3 -B -m bench.vldb.component_flow.linear run "$binary" /tmp/linear-fresh
```

The raw trace, worker stamp, worker log, compressed output and summary
stay in the requested directory. The worker strips inherited experiment
flags before execution and uses one test thread. The public replay
command requires only the Python standard library and the checked-in
evidence.
