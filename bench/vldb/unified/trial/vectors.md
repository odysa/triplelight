# Discovery storage for competitive reachability on quotient relations

For a live expansion class `k` the traversal stores its least positive
arrival `(id, opposite)`. The former is the actual RDF term and the latter
is its owner in the opposite role. The queue already knows its root.
A queue entry alone supplies no positive witness. Empty continuation
classes still cost one logical record. A return via a different member
of the root class is a real arrival and pays its first record on delivery.

```mermaid
flowchart LR
 subgraph Before
 A[Positive arrival] --> B[Minimum per class in a hash table]
 B --> C[Verify opposite literal]
 end
 subgraph After
 D[Positive arrival] --> E{First for class}
 E -->|Yes| F[One word at left or three words at right]
 E -->|No| G[Decrease an existing triple in place]
 F -->|Above cut| H[Single table per cursor]
 F --> I[Verify opposite literal]
 G --> I
 H --> I
 end
```

## Two runs sharing all free words

The key is the smallest possible member of its class. A first witness
with `id = opposite = k` uses one word for life. Every other first witness
occupies three words for life, even if a decrease could shorten it.
This second condition matters for roles sharing an ID but having
different owners. All first and later witnesses still pass through
the ordinary literal equality check. Direct credits are registered
before discovery so an arrival cannot pay for itself twice.

Each cursor starts empty. Insert one-word keys at the left and triples
at the right. Both runs are in ascending key order in memory. A new
one-word key shifts exactly the greater one-word keys. A triple shifts
exactly three times the number of smaller triple keys. Lookups cost at
most two binary searches. A decrease changes the two values, preserving
both sort orders. A new key above the chosen cut moves the existing keys
once to a hash table sized for the incoming key as well. Joint classes
and identity projection allow a hash set of owners. Other modes use
a single map of triples. The test labels `min8`, `min64` and `minall`
keep explicit direct credit. Replace `min` with `epoch` for epoch credit.
The `all` arm has no conversion and may take quadratic time.

Let n be positive discoveries in a cursor, e the number assigned triples.
At growth demand d = n + 2e words. Allocate the smaller of the next power
of two covering d and 3C(n), with C the pinned toolchain's append-only
usable capacity at n keys (3, 7, then successive doublings). Both cover d.
The usable space is at most that of the wide G12 late table by induction
on insertions. Converting reserves C(n) keys with the same or a smaller
record width. With a finite cut h, at most 3(h−1)n/2 words can shift,
by summing the first min(h,n) insertion bounds. The admission threshold
in **logical records** is unchanged from late discovery. A bound on
logical records does not limit resident bytes.

The worker records both discovery-only and combined direct plus discovery
peaks. It also charges simultaneous old and new leaf storage during growth
or conversion, at the post-arrival capacity of direct keys. Those transients
can exceed the wide table. These counters exclude hash control bytes, hash
resize scratch, allocator rounding, cursor headers, the image and FIFO.
They are separate from measured process RSS. The movement counters omit
zero-fill, probes, bucket rehashes and comparisons.

## Reproduction

Use the G13 worker with the forecaster at
`c40815b7facc47a36085d84ad3cc410b968a6fe4`. Its rank-based replay
counts displacements using an order-statistics tree before inspecting
the physical worker. Run the following from `bench/vldb/unified/trial`,
with `ORACLE` pointing to the root of that revision and `OUT` an empty
private output directory.

```sh
cargo +1.100.0 build --release --locked --features fiber
PYTHONPATH="$ORACLE" python3 -B seed_cut.py "$OUT/cuts" vector
for graph in early end support separation; do
    python3 -B cut_panel.py vector "$OUT/cuts/$graph" \
      target/release/relation-trial "$OUT/$graph"
done
```

Each of the four stress inputs has both quotients, six projections,
two families and three cut choices, under both the exact predicted
record budget and one fewer. Preserve every refusal and failed prediction.
A matching mass on its own does not validate the execution cost model.
