# Registered point migration transfer

Use the [bounded point](native-points.md) metered worker from
`ac5b37e530b54b30217545d0b83427135597aecd`. Use a fresh process for
each stage, one low-priority worker, a 15 GiB free-volume floor, a
16 MiB individual file limit, a 180-second child timeout and a 2 GiB
resident guard. These are repeated training graphs, in order ontology,
citations, YAGO compact and YAGO expanded. Require the four original
input hashes and the [prior point ledger](../../results/staircase/slots.jsonl).
No timing, held-data, or competition claims.

```text
Reference   SPO → sort labels and slots in memory → ordinary point image
Transfer    SPO + independent POS sort → bounded point file → compare every byte
                                                   ↓
                        structural checks + six independent reference streams
```

The [driver](transfer_points.py) reads each trusted input and counts
distinct terms. Give the worker these actual upper limits. Check the
independent vector and disk formulas at the resulting exact dimensions.
Feed the constructor the original SPO file and a native POS pipe
produced by lexicographically sorting permuted tuples in Python. Verify
that the result equals the in-memory [reference](reference_points.rs)
byte for byte. This controls for changes to construction. Both use the
same serializer and cycle machinery. Independent reference orderings
control for shared logic mistakes.

Retain 44 stages including failures, with eleven requested per input.
They are plan, reference, build, gate, open, and SPO, SOP, PSO, POS,
OSP, OPS. Recreate a separate native reference stream for each full
comparison. Each measured replay fully reopens the image first.
Require the same opening charge on every comparison for the graph,
the same slot-order certificate as the prior point arm, strict equality
of every output and exact end-of-stream. Keep all six scan costs,
including regressions. Report packed reads and heap submissions, image
size, extra O traffic and peak resident bytes, separately for worker
and reference processes. The Python driver high-water mark is cumulative.
The independently sorted feeds and in-memory reference are expensive
test machinery. This transfer neither discovers orders in a raw source
without sorting nor measures production ingest work.

```sh
rustc +1.100.0 --edition=2021 -D warnings -O -C overflow-checks=on \
    --cfg 'feature="footprint"' study/points.rs -o "$OUT/points"
rustc +1.100.0 --edition=2021 -D warnings -O -C overflow-checks=on \
    study/fixtures/reference_points.rs -o "$OUT/reference"
nice -n 19 python3 -B study/fixtures/transfer_points.py "$OUT/transfer.jsonl" \
    --worker "$OUT/points" --oracle "$OUT/reference" --sources "$ROOT"
python3 -B study/fixtures/transfer_points.py "$OUT/transfer.jsonl"
```

Inputs live at `$ROOT/l4-pilot-{ontology,citations,compact,expanded}/rows.bin`.
Use fresh paths and preserve private failures without later replacement.
