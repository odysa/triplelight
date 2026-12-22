# Executing one cycle-orientation plan

This is a separate opt-in worker for the [same-boundary closure](turn-closure.md).
It measures **slot mapping requests** in the all-point image. These
are the two primitives that the order scans use. It accepts a known
finite trace, including repeated requests, and executes it in the
supplied order. It covers neither acquisition of an unknown future
workload nor an online policy.

```text
Before    predefined direction → private transition → probes → restore

Now       trace → slot multiplicities → per-group quotes → shared-line cut
           │                                    ↓               ↓
           └→ same ordered trace → apply one assignment → restore canonical
                                           ↓
                              check targets and serialized bytes
```

## Cost and traversal order

A request has a source slot, an independently supplied target slot
and a direction. Outgoing applies the logical mapping π. Incoming
applies π⁻¹. A positive repeat count means repeat the **whole trace**
in order. Only the optimizer aggregates multiplicities. Every
application checks every answer, even for repeated requests.
The optimizer checks reference bounds and never uses target values
to predict charge.

The [quote](../../incidence/cycle/orientation/placement/quote.rs)
obtains actual packed access prices for each group's ordered source
fields, mark words and terminal shortcut. For a gap of length k,
a backward walk takes the k outgoing fields, the mark suffix of
the path starting at the target and the terminal jump. An incoming
query at the terminal itself has only the last mark and jump beyond
those fields. A reversed walk uses the corresponding physical path.
The endpoint cases and unmarked cycles follow the [direction proof](turn-points.md).
In mixed mode a direction lookup costs eight bytes. An unmarked
unchanged backward request pays the first mark probe again. Initial
owner discovery on restoration uses the path in its selected order.

The quote includes both complete transitions. For k>2 the extra
fields cost twice the sum of the k packed field probes and 32 bytes
per changed word fragment, counting store and dirty-map test in both
directions. New tags cost a zero fill plus one word read and write per
reversed slot. Each group also costs one eight-byte selector probe on
entry to a tagged assignment. Price one invalidated payload or tag
line at 64 bytes, so the shared line penalty for two moves is 144
including two first-touch bitmap stores. Skip nonpositive private
gains. Force any gain strictly larger than all its own line charges.
Adding such a group to any selection strictly improves the objective.
Remove each already paid line charge before solving the remaining
[closure](../../incidence/cycle/orientation/placement/network.rs).

The residual network uses integral capacities. Shortest augmenting
paths use a FIFO queue, scanning adjacency in reverse insertion order.
Groups arrive by increasing smallest source slot. Lines close in
increasing index order. A previous breadth-first search clears only
the reached predecessor entries. Charge every arc and vector access.
The final residual reachability gives the inclusion-minimal optimum.
Every augmentation pays at least one unit out of at most 144L, where
L is the payload line count. The simple solver therefore has an
O((144L+1)(N+L)) upper bound in addition to the linear-size input,
fixed-stride quote construction and replay. There is no solver pass
if all positive groups were forced.

Each mode still runs this planner for audit. Posting makes no move.
Subject reverses all groups and restores. Independent applies only
individually profitable groups. Tagged applies the exact least cut.
Best chooses the cheapest of Posting, Subject and Tagged, resolving
ties in that order. The planner includes no default selectivity or
learned coefficient. Its cost is additional to the service price.
The code rejects any mismatch between the selected service quote
and the realized probes, transitions and invalidations. The final
streaming comparison checks canonical restoration byte by byte.
A reference failure also triggers restoration in private memory.

## Memory and costs of obtaining the answer

N is the row ceiling, Q the number of trace records before repetition,
W = ceil(N/64), L = ceil(N ceil(log₂ N)/512) and D = ceil(L/64).
N, Q and the total visits fit u32 in this executable. The trace
occupies 12Q vector bytes. The optimizer preflights the following
additional storage on 64-bit systems.

| Component | Bytes |
|---|---:|
| Frequencies | 8N |
| Visited slots and global orientation dirty lines | 8(W+D) |
| Heads, paths and queue, including source and sink | 24(N+L+2) |
| Arc storage, including reverse arcs | 48(3N+L) |
| Final selection and contracted lines | 8W+L |

One slot touches at most two lines. Thus the network includes at
most N positive-gain arcs, 2N implications and L line charges.
The table conservatively reserves them all. It dominates the later
live maximum of 8(3W+D) for selection, tags, visited and dirty maps.
Opening, planning and applying are sequential. Add image bytes,
16 MiB reserve and the trace once. Stack arrays, allocation overhead
and process memory remain outside this vector model. A separate
worker peak is measured. At N=1,253,567,798 even Q=0 and the prior
21,750,296,393-byte image ceiling would require 248,258,557,262
bytes by this policy. The **advisor is unsuitable at that scale**.
The ordinary frozen point worker remains independent of the advisor.

Use `planner_reads` for packed input during planning and
`planner_vectors` for nominal touches to allocated workspace, including
frequency updates, initialization and complete queue and arc entries.
Unused reserved elements are capacity only. Sum these as P. The
application price includes all packed mapping and orientation costs.
It excludes the common trace traffic of 9Q input bytes, 12Q initial
vector writes and 12 bytes per executed request. Opening and the
final streaming image check are separate, shared validation charges.
No cost here models CPU arithmetic, elapsed time or physical caches.

Compare to the cheaper **uniform** service price without planning.
Define G as that price minus Best service. Report the net debit P−G.
For G>0, the first strict saving under hypothetical reuse of the same
plan is floor(P/G)+1 identical intervals with each move and restoration
paid anew. For G=0 there is no break-even point. The worker evaluates
one interval. Cross-interval reuse is an analytical projection only.

## Registration and reproduction

```sh
rustc +1.100.0 --edition=2021 -D warnings -C overflow-checks=on -O \
  --cfg 'feature="orientation"' --cfg 'feature="placement"' \
  --cfg 'feature="footprint"' study/points.rs -o "$OUT/place"
python3 -B study/fixtures/place_points.py "$OUT/structured.jsonl" --worker "$OUT/place"
python3 -B study/fixtures/place_points.py "$OUT/fresh.jsonl" --worker "$OUT/place" --hidden
```

The direct CLI is `place IMAGE N S P Q REPEATS LIMIT MODE`.
Supply Q tightly packed little-endian records on stdin, each
containing two u32 slots (source then expected) and a direction
byte, zero for outgoing and one for incoming.

The [frozen design](place_design.py) contains 12 constructed controls
plus eight unused synthetic graphs with fixed private PRNG seeds,
including repeated subjects, repeated PO labels and full-width IDs.
No real transfer, external graph or web holdout is used. Freeze the
same four forced arms and Best, exactly one build and five independent
worker processes per graph, before running either panel. Keep all
failures. Use a single low-priority worker, 15 GiB free-volume guard,
16 MiB file limit, two GiB observed RSS guard and 180 s child timeout.
No timing comparison. Require exact and one-byte-short admission,
truncated, excess and invalid directions on the earlier `all-gaps`
smoke fixture. The [driver](place_points.py) checks every mode against
an [independent raw-cycle oracle](place_oracle.py) with unrestricted
flow and exhaustive subsets for up to twelve groups. Report both
the individual gains and any loss from paying for the planner. No
adjustment of the objective or policy from panel results.
