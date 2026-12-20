# External build pressure inputs

These deterministic N-Triples cases isolate ID translation spill and hint
collisions. They exercise extreme distributions outside the named benchmark
suites. The full inputs use 374,933,340 bytes. Use a fresh scratch directory
with space for the inputs, two stores per case and temporary sort runs.

Set `A` and `B` to two absolute executable paths. Generate the inputs once
and run four builds and four verifications per input in ABBA order. The
driver compares every output file and records shard traces, peak RSS,
CPU time, wall time and sampled disk usage. With no interval the driver
omits disk sampling. Add `--smoke` to the generator for 7,300 rows in
total. This exercises the commands without forcing the spill or the
full-size hint tables.

```bash
set -eu
work=$(mktemp -d)
echo "$work"
python3 bench/vldb/build_pressure.py "$work/in" > "$work/inputs.sha256"
cat "$work/inputs.sha256"
python3 bench/vldb/storage.py "$A" "$B" "$work/in" "$work/report.json" \
    --pressure --sample-space-ms 50
```

The top-level environment records the parent process. Each `pressure`
entry overrides its Rayon thread count, sets `TRIPLELIGHT_DEDUP_TRACE=1`
and clears `TRIPLELIGHT_DEDUP_TERMS`. It sets `TRIPLELIGHT_DEDUP_MAP_MB`
only for an explicit `hint_mib`. The flags in each entry record the
requested parser count and memory. To use the ordinary ABBA protocol on
just one scale, supply a single `.nt` file in place of the directory and
omit `--pressure`.

The full cases use the following settings and checks.

* **Spill** has 4.3 million distinct subject-object pairs and one predicate.
  Its 8.6 million distinct endpoints require more than the 8,519,680 eight-byte
  translations that fit in 65 MiB. This forces the external assignment sort.
  Two parser shards fit at this budget even though four workers were requested.
* **Seeded** has two identical halves. Each half starts with 400,000 rows
  containing 1.2 million unique terms, then 500,000 rows cycling over six
  terms sharing primary slot 26,824 in a 262,144-slot table. Sum `local_ids`
  across the two shards. The ideal total is 2,400,012. Replacing the same
  slot on every lookup can push it to 5,400,000.
* **Auto** cycles over two rows 600,000 times. The six terms share primary
  slot 2,013,011 in the automatic 8 MiB table with 2,097,152 slots per shard.
  Eight evenly split shards need only 48 local IDs if they retain all six
  terms. Repeated eviction can require 3.6 million IDs.

The colliding IRIs were selected using the little-endian hash in
`external_build/intern.rs` at `52203826`. For each table size, enumerate
`<urn:collision-N>` from zero, padding N to six digits for seeded and seven
for auto. Keep the first six IRIs that share a primary index. The generator
freezes those strings across revisions. A different hash, host byte order,
table size or shard count may change the collision behavior.

| Full input | SHA-256 |
|---|---|
| high-cardinality.nt | `81a5a602566f3da50a295649a47f5f43ad4052ef40403abb16cfd045b57fff5a` |
| seeded.nt | `b499efe19899459419846f55d81bab5642ecaa32258fd6ab409c91c71d191985` |
| auto.nt | `66b408105db0e47320b9997b1b8727f545b237ff126bdcd078f9e1f0bf7ae288` |
