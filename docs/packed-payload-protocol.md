# Registered controls for compressed boundary reuse

This protocol freezes the primary 546 logical requests before running the
new worker. Its input is the [existing generated panel](packed-role-evaluation.md).
All policies are opt-in. Every run is a local, serial, instrumented Darwin
diagnostic on a shared machine. Cold means a new TripleLight process, with
no claim about OS page residency. Warm means exactly one immediate repeat
inside that process. CPU, RSS samples and device counters are diagnostics,
never grounds for a latency or throughput claim here.

## Question and design

The earlier minimum-size admission experiment eliminated scalar probes on
several skewed conjunctions. Its traces counted direct work. They could not
tell if the direct read revisited a frame already fetched by ordinary range
discovery, or if a scalar lookup would have used fewer bytes. We will test
the sum of requested compressed bytes across SPO and POS as the primary
physical endpoint. The joined mandatory inputs use these two orders. The
OPTIONAL branch uses PSO, whose counters and dictionary slots remain
separate in the receipt. We also retain call counts, ordinary cache misses,
mask and decode work, source cardinality, all planner outcomes, transient
and retained pool balances at every emitted root, query reservations,
typed integer COUNT answers and all attempts including failures.

```mermaid
flowchart LR
    A[Prior joined COUNT] --> B{PSO pool}
    B -->|missing| C[Scalar cursor]
    B -->|present| D[Postings or filter]
    D --> E[Fixed target span cap]
    E --> F[Read raw frames]
    F --> G[Optional witness products]
```

```mermaid
flowchart LR
    A[Joined COUNT] --> B{PSO or all requested owners}
    B -->|missing| C[Scalar cursor]
    B -->|present| D[Postings or filter]
    D --> E[Clip ordinary target extent and prepay]
    E -->|refused before output| C
    E -->|admitted| F{Resident prefix edge}
    F -->|yes| H[Consume checked decoded rows]
    F -->|no| I[Read and verify frames]
    I --> G[Optional witness products]
    H --> G
```

Three independent interventions are under test.

* `TL_PACKED_GUARD=owners` allows a request through the missing PSO shortcut
  only when every requested physical order has a pool. At 11 MiB the
  four-order setup has SPO, POS and OSP pools only. At 12 MiB all four
  orders have pools. Missing any actual required owner causes an early
  refusal. A configured PSO retains the existing behavior.
* `TL_PACKED_TARGET_LIMIT=span` clips ordinary contiguous target buffers to
  the checked enclosing encoded extent. The reservation and reader use
  the same cap. Nonmonotone references and grouped fetch keep the large
  bound. This changes neither index format nor the default.
* `TL_PACKED_BOUNDARY=edges` consults resident verified first and last prefix
  blocks, including complete edges. It rechecks availability on demand and
  performs no extra wait or speculative I/O. It holds no cache mutex across
  a consumer callback. The earlier `partial` control sees a smaller memo of
  clipped boundaries. The raw control uses neither optimization.

## Registration

From the repository root run

```sh
p=bench/vldb/packed_study
python3 -B "$p/role_payload_plan.py" | shasum -a 256
python3 -B "$p/role_payload_plan.py" --summary
python3 -B -m unittest discover -s "$p" -p test_role_cost.py
```

The primary digest must be
`17129baf42591c8c1034d777d459788677d6c9b8069e2e43921b9a41b34158ec`.
The registration pins the full ordered schedule and forecasts separately.
Worker `d6920b4dbf7aa929c262112a81eac01c50e86b69` layers the three controls
on `36305654ce0178f9163f8d2719743f060f8b3d37`, with a test-only OPTIONAL
consumer, serial pool log and per-order deltas around `query_with`.
Inputs and worker settings come from
`cf750de224ce0d6e8a247a8ba2ee5eea54ba96da`. The exact 38,497-triple RDF
generator, the external four-order V5 loader and all file digests stay
fixed. Each attempted query in the original 13 is evaluated twice per
process per arm. All 21 arms use role-sized scratch with borrowing off.

| Cache MiB | Reader | Variations | Arms |
|---:|---|---|---:|
| 11 and 12 | Cursor | Forced planner fallback | 2 |
| 11 | Hybrid and fence | Raw, owner test and span clipping independently on or off | 8 |
| 11 | Hybrid and fence | Owners and clipping on, partial or edges | 4 |
| 11 | Complete postings | Owners on, raw or partial or edges | 3 |
| 12 | Hybrid and fence | Raw, existing PSO test, span clipping on or off | 4 |

All arms have a three-second per-request deadline, 128 MiB separate query
budget and a 15 GiB floor for host free space. Use one active process.
No policy, cost threshold or query order may be tuned after exposure.
A trace or answer mismatch must be retained even when the validator
requires a correction. Warm observations require a successful first
response in the identical process. A failure before warm-up records the
second assignment as unobserved.

## Prospective costs

`role_layout.py` constructs the RDF triples independently, assigns sorted
IRI IDs, generates V5 headers, deltas and packed payloads, verifies block
CRCs and reconstructs directory digests for all four complete index files.
`role_cost.py` uses those lengths to count payload, rank windows and calls.
It matches every raw direct frame count and byte count in the prior
256 MiB generated runs. The new forecast additionally includes ordinary
misses and examines retained state. It assumes no eviction, one mask
batch per selective request, no grouped reads, no active cache sharing by
other clients, no borrowed credit and no partial IO errors. The entire
index in each order is under one 256 KiB input cap. For `partial` the model
prices optimistic memo reuse and a raw ceiling. Other predictions are
point estimates. A model error is distinct from an answer error.

| 11 MiB arm with owners and clipped selective reads | Cold mandatory bytes | Cold requests | Warm mandatory bytes | Warm requests |
|---|---:|---:|---:|---:|
| Cursor | 137,261 | 427 | 0 | 0 |
| Full raw | 144,711 | 309 | 0 | 0 |
| Full edges | 137,261 | 309 | 0 | 0 |
| Hybrid raw | 156,371 | 94 | 31,269 | 14 |
| Hybrid edges | 132,984 | 86 | 19,282 | 6 |
| Fence raw | 150,149 | 98 | 117,524 | 31 |
| Fence edges | 128,456 | 91 | 95,831 | 24 |

These are totals across 13 questions and predicted payload calls, before
any new measurement. The full arm has no selective reader. The expected
warm regression is material. A second stream still needs interior data
that the decoded cursor can reuse. We will retain both cold and warm
results regardless of sign. No survey of other datasets follows from
these predictions.

## What a candidate word can overread

For a fixed ordered pair prefix, each ID has at most one possible rank
block, the first whose last key is at least the candidate tuple. A clipped
last block containing a later prefix remains a legitimate owner of every
larger ID. A candidate beyond the entire prefix has no owner when the
prefix ends exactly on a fence or at end of file.

Let `O` be the union of these owner blocks for individual set bits. Let `W`
be the union of all clamped intervals between the first and last set bit
of each 64-ID mask, as used by the fence kernel. Always `O ⊆ W`. Consider
an included block that owns neither endpoint of a word. An intermediate
block would contain 256 distinct increasing tail IDs of this prefix between
the two 64-ID endpoints, which is impossible. The only remaining case is a
high endpoint with no owner. An extra block can then be the final physical
block of a file. If its length is `m` and the prior fence ID is `f`, then
the low bit `x ≤ f` and the high bit `y ≥ f + m + 1` must satisfy
`y − x ≤ 63`. Therefore `m ≤ 62`. There is at most one extra rank. A
nonterminal full block cannot cause it. Equality occurs on consecutive IDs
1 through 318 for candidates 256 and 319.

An exact scalar count uses an upper-bound search too. At `m = 62` the
low bit must equal the prior fence. A scalar upper-bound seek then reads
the last frame anyway. Excess over both scalar seeks requires `m ≤ 61`.
IDs 2 through 318 and candidates 256 and 319 attain this second bound.
The terminal SPO prefix of this generated graph ends on a 97-row block,
so no such exception applies. The proof requires strictly increasing
unique tails. It does not apply to arbitrary duplicate sequences.

To see the cold comparison for one selective pair, let `D` be the ordinary
range-discovery blocks, `S` the source blocks and `X` any additional
upper-bound successor blocks. With these ranks resident throughout the
call, edges eliminate direct re-reads of the discovered boundary ranks.
When any overlap across the inputs lies on their edges, each block in
`D ∪ S ∪ W` is then fetched once. Its byte weight is at most that of the
scalar union `D ∪ S ∪ O ∪ X`, apart from the sharp terminal exception.
A hybrid decision that reads the source's last ID for costing can add
a discovery block already in `S`. Dense target materialization has no such
bound. Several targets can change predicate order and the surviving keys.
The cold pair argument does not justify a claim about those plans.

For several sorted batches, the first target owner of a later batch is
never below the last rank reached in the previous nonempty batch. A
saved whole checked last block thus suffices to eliminate seam rereads.
Without that carry, a single rank can be charged repeatedly. Grouped
overreads, evictions, storage corruption and partial prior results require
separate accounting. `test_role_cost.py` checks both tight short-frame
families, every physical offset, mixed and terminal ends, high unsigned
IDs, empty words and sliced batches.
