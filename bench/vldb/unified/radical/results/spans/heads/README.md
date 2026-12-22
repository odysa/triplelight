# Weighted shortest paths on the original 17×17 requests

The [primary registration](../../../study/fixtures/head_pairs/README.md)
compares three fixed schedules. The
[second registration](../../../study/fixtures/head_pairs/credit.md)
adds two schedules based on completed read charges. Both use the
earlier [raw reverse-BFS registry](../registry/README.md). These are
structural checks on training inputs, on a shared machine. The two
YAGO projections are related and are reported separately. The new
[funded reader](../../../study/fixtures/head_pairs/funded.md) is
excluded from both ledgers. Its [transfer results](transfer.md) have a separate registration.

```text
Earlier   raw SPO → sorted weighted requests → one-way search and witnesses

Here      same requests and image → fixed forward, reverse, paired
                                  → complete credit, sliced credit
          independent raw edges → every cell, distance and path edge
```

## Audit trail

- The [primary ledger](primary.jsonl) uses revision
  `64fab9500f832d57762955d511cfdfacdd0d7919`.
- The [supplement](extra.jsonl) uses revision
  `bf6e403bb62b9272e26933c2bd33ddaf195f76ca`.
  The supplemental header binds the primary digest.
- Both headers include binary hashes, source hashes and flags.
  The Rust workers ran at low priority, one process at a time.
  Each fresh invocation paid for its own checked opening.
  Fixture preparation, reverse-BFS checks and edge scans are additional.
  RSS is a diagnostic per child. No wall-clock inference is intended.

```sh
cd study/fixtures/head_pairs
R=../../../results/spans/heads
python3 -B outcomes.py "$R/primary.jsonl" "$R/extra.jsonl" --higher "$R/larger.jsonl"
```

Run from the radical directory. The last command regenerates a
tab-separated table with integer read, output, exploration, memory
and trace totals for every schedule. Use the pinned source and
input hashes to repeat physical comparisons. Parsing the receipt
alone cannot recheck that a path edge occurs in the source.

## Refusals and supplemental admission

Of 30 primary invocations, 28 completed. On 10M the reverse scalar
and product requested 271,375,104 and 268,436,384 bytes under a
268,435,456-byte cumulative allocation limit. They refused after
3,249,640,632 and 1,496,286,704 nominal packed reads respectively.
These are partial byte counts. Neither emitted an answer.
The original verifier expected a result for every arm and exited
with a missing-result error. The [original receipt](primary.jsonl)
retains that failure. A [separate coverage pass](partial.json) compared
all 782 distinct edges of the completed forward and paired paths on
10M against the physical source.

The original cross-ledger precondition therefore could not hold. With
the refusal preserved, the supplement ran via the same registered
`campaign.run` on **all five graphs**, same two schedules, same
binary, 256 MiB cap and quantum. Its own checks passed 20/20 calls.
[The combined audit](../../../study/fixtures/head_pairs/outcomes.py)
matches the four fully successful primary groups and independently
checks the remaining group including its two refusals. The original
per-graph pass rate is 4/5 and the combined call rate is 48/50.
The two related small projections should stay separate in this count.
Add `--sources "$SOURCE"` for a fresh raw edge comparison.

A [separate escalation](../../../study/fixtures/head_pairs/larger.md)
was registered at `571efa86647235d4fa46f0aaf71c03579f170336`
before running. [All 10 calls](larger.jsonl) succeeded on the same
10M input at 1,536 MiB. The eight earlier successes reproduced every
result, counter, rectangle and chain. The independent raw comparison
checked all 900 distinct witness edges. Reverse reached 7,248,919
heads across 16 target cursors, with 2,409,505 expansions.
Its scalar and product requested 338,483,968 and 606,965,744 bytes.
The distinction from the observed 269,746,176-byte product RSS matters.
The query bound charges superseded capacities, and the RSS includes
the image and other process data.

## Mandatory work

All runs use 289 occurrence pairs. Distinct-ID products were 224, 224,
256, 256 and 256. The signature classes had **exactly the same**
products on this selection. Compression here comes from repeated
occurrences. This panel supplies no evidence for additional endpoint
coalescing by grammar signatures. Every completed schedule and output
mode agreed with the independent distances and weighted answers.

| Graph | Image B | Decode B | Validate B | Setup B | Positive pairs | Rectangles | Weight | Path ID B |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Compact | 4,083,325 | 6,218,616 | 64,415,352 | 441,928 | 42 | 20 | 222 | 768 |
| Expanded | 16,421,757 | 21,279,672 | 214,823,232 | 514,680 | 42 | 20 | 222 | 768 |
| GO | 550,309 | 1,202,456 | 13,420,944 | 126,104 | 20 | 17 | 97 | 360 |
| Citations | 1,279,381 | 7,634,336 | 26,507,760 | 416,840 | 245 | 215 | 1,306 | 13,960 |
| 10M | 42,515,517 | 182,925,384 | 744,732,000 | 7,284,408 | 289 | 256 | 1,504 | 11,856 |

Decode and validation are separate instrumented logical access counts
in bytes during one checked opening. The image size counts the file
itself. Setup includes predicate selection and both endpoint signatures.
A product emits two additional ordinals per positive answer that can
be represented in two bytes here. The scalar emits a checked u128.
The tabular export gives retained vector bytes, buffer capacity,
expanded heads, jumps, probes, improved contacts, repeated checks,
interior steps, swaps and both cache-model outcomes per schedule.

## Expansion charges W

All columns are nominal repeated packed reads in bytes, excluding
the common setup and opening. The 10M reverse entry is from the
higher-budget comparison only. Percentages compare sliced with the
least W over **forward, reverse and paired** at a common budget.
The last row uses the complete five-schedule higher-budget comparison.

| Graph | Forward | Reverse | Paired | Credit | Sliced | Sliced change |
|---|---:|---:|---:|---:|---:|---:|
| Compact | 636,600 | 1,084,040 | 957,192 | 939,608 | 981,640 | +54.20% |
| Expanded | 915,096 | 1,068,584 | 1,236,208 | 1,259,192 | 1,365,584 | +49.23% |
| GO | 1,018,256 | 812,176 | 1,169,248 | 1,659,000 | 1,634,000 | +101.19% |
| Citations | 12,374,168,776 | 1,219,967,232 | 2,226,299,600 | 1,012,571,152 | 1,008,678,712 | −17.32% |
| 10M | 295,973,120 | 7,033,153,528 | 161,874,232 | 115,385,520 | 109,515,320 | −32.35% |

On GO, sliced exceeds twice the feasible reverse charge by 9,648
bytes. Its service is 811,584 with 10,832 residual bytes. The
optimal sliced prefix price thus lies in [811,584, 812,176], showing
why the earlier residual term cannot be dropped. On citations, 113
forward pairs improved their initial contacts. Stopping at the first
contact would not certify the same shortest answers.

The eight-way 32 KiB model illustrates an independent limitation.
On citations sliced causes 10,070,067 misses against reverse's
4,048,541, despite reading fewer nominal bytes. At 2 MiB those
counts are 19,293 and 15,548. On 10M sliced incurs 1,785,312 and
640,161, below paired's 2,290,309 and 950,637. These traces include
setup, omit query workspace access and start empty. Neither byte
ordering nor modeled miss ordering implies a wall-time ranking.


## Paged replay

[The 256 MiB follow-up](paged.md) verified all ten 10M calls against the
higher allowance and the raw source. The reverse proof admitted under
the query cap, with a slightly larger physical process peak.

## Ordered clock lifetimes

[The profile examples](completion.md) compare five partner-preserving
orders with a charged advance-information comparator. They use
synthetic matching complements separately from this panel.

[One active clock and retained ancestry](serial.md) covers four separately registered one-sided 10M calls.
