# Axial training registration

Locked before any axial worker reads the four training inputs. The
[grammar and proof](axial.md) specify the five choices, including
strict tie handling and direct prefix behavior. The source commit is
`eb7c0abff55192e4e0f967a8fbcdae5b07be26ea`. The local release binary
has SHA-256
`75f2e8bcef9c3423257c08e88bf087b8d33cf44781a22344a2dcde4248f76994`.
A 15-case synthetic smoke check of the scripts used 3, 70 and 3,000
distinct points, including a sparse fallback. It did not read any
new graph.

```text
Earlier   SPO + POS sources → native all-point migration → six replays

Now       SPO source → build → separate open → separate all-order check
                    ↘  compare independent TLAR decoding with raw SPO
```

Use the same four [training dumps and historical counters](../../results/staircase/point-transfer.md)
in ontology, citations, compact and expanded order. The historical
ledger digest and each source digest must match. Run literal, posting,
single, universal and scheduled in that order on each. That gives
20 primary outcomes. On completion each pays a fresh build, persistence,
opening, and a separate second process for reserialization, all six
full traversals and longest-tail checks. The Rust check requires
elementwise agreement with an independent full sort. In addition the
[Python decoder](axial_wire.py) reads the entire payload, checks the
directory and saved-byte identities and compares the sorted result
to the entire raw source. Keep all failed, refused and incomplete
calls. No retry replaces a primary observation.

Compare each image to the earlier all-point image on identical input.
Document RSS of the standalone build, standalone open and verification
process separately. The verification process includes the sorted
reference and a second image buffer. Keep all six per-order work
receipts and totals. The historical native reader counts repeated
packed accesses. The new worker counts the index fields inspected
and reports buffering and sorting separately. Both sets of counts
exclude actual hardware traffic. There is no equivalence between their
working memory models, source requirements or time costs.
Also compare the five current policies, holding the tiles, fixed
page boundaries, framing and grouping kernel constant. Universal
must preserve or improve single-axis storage. Scheduled may accept
additional local disorder. Smaller byte counts alone do not prove
faster execution.

The unit of admission is one policy on one graph. Run only one
low-priority worker. Each of three Rust calls has the existing
180-second timeout, 32,000,000-byte per-file cap and peak RSS guard
below 2 GiB. Driver peak RSS is recorded cumulatively and has the
same check. Start with at least 16 GiB free and check for 15 GiB
plus the file cap before every worker. Delete only disposable
images after recording hashes. These are shared-host training
checks without timing claims. They cannot replace a full scale
proof, and cannot guide changes to the frozen axial implementation.

From `bench/vldb/unified/radical`, compile as in [the format
notes](axial.md#reproduction), then run the following. The source
root contains `l4-pilot-{ontology,citations,compact,expanded}/rows.bin`.

```sh
nice -n 19 python3 -B study/fixtures/axial_panel.py "$OUT/check.jsonl" \
    --worker "$OUT/axial" --sources "$DUMPS" > "$OUT/check.txt"
python3 -B study/fixtures/axial_panel.py "$OUT/check.jsonl" | cmp - "$OUT/check.txt"
```

The replay command checks recorded counters, historical identities,
script digests, completeness and ordering. Reproducing the traversal
comparison itself needs the four input dumps and the worker.
