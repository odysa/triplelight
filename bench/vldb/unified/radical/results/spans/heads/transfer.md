# Weighted path transfer to unfamiliar requests

[Protocol](../../../study/fixtures/head_pairs/transfer.md) at
`9375f1a3dc7c59a0fbfd3603bf43f9268edcc36a`, worker at
`47f4df06b8cae3ebbe48f45f51f857b3bc6ef28a`. The
[raw ledger](transfer.jsonl) records the checked binary, source and
image digests, every logical request and every measured outcome.
The [table](transfer.tsv) has one row per eligible schedule plus the
ineligible lane, with scalar and proof results side by side.

```text
Known graph → exclude original anchors → same predicate, new roots
                                      ↘ different predicate, new roots
Original edges → reverse BFS plus path membership checks
Reopened grammar → six schedules × scalar and shortest paths
```

These are request transfers on four *known* graphs. Compact and
expanded YAGO are related. Each eligible lane uses all 17×17
occurrences, including repeated endpoints. Sources and targets exclude
the previous packet's terms. Paths may use them internally. Graph
edges are unchanged. The citations graph has a single predicate,
so the eighth lane is ineligible. No substitution was made.

## Coverage and common charges

All 84 eligible executions completed within the same 256 MiB query
allowance. All 2,023 occurrence pairs agreed with an independent raw
reverse BFS in every schedule. There are 372 positive occurrences,
weighted count 1,880, and 15,720 bytes of path IDs per complete
product panel. The distinct ID and signature products match on every
lane. Repeated occurrences explain the reduction to 1,760 distinct
requests. There is no further signature coalescing here.

| Graph | Image B | Checked decode B | Checked validation B | Build process peak B |
|---|---:|---:|---:|---:|
| Compact | 4,083,325 | 6,218,616 | 64,415,352 | 50,266,112 |
| Expanded | 16,421,757 | 21,279,672 | 214,823,232 | 153,878,528 |
| GO | 550,309 | 1,202,456 | 13,420,944 | 12,648,448 |
| Citations | 1,279,381 | 7,634,336 | 26,507,760 | 40,566,784 |

The input is already sorted. The image is built once per graph.
The decode and validation counters describe logical access in each
fresh checked process. Add setup S for predicate bounds and signatures
to each expansion amount W to obtain query packed reads. Keep the
image, checked opening, query, and independent oracle costs separate.

| Graph | Transfer | Anchor pool | Distinct requests | Positive | Weighted | Path ID B | S (B) |
|---|---|---:|---:|---:|---:|---:|---:|
| Compact | roots | 9,931 | 240 | 22 | 110 | 352 | 407,952 |
| Compact | predicate | 165,826 | 256 | 19 | 94 | 304 | 118,840 |
| Expanded | roots | 9,931 | 240 | 23 | 98 | 368 | 515,184 |
| Expanded | predicate | 360,172 | 256 | 19 | 94 | 304 | 244,224 |
| GO | roots | 57,154 | 256 | 20 | 96 | 352 | 182,368 |
| GO | predicate | 6,262 | 256 | 22 | 110 | 408 | 84,488 |
| Citations | roots | 350,287 | 256 | 247 | 1,278 | 13,632 | 947,424 |
| Citations | predicate | 0 | — | — | — | — | — |

## Expansion work

All entries are W in bytes. The last two columns bound the optimal
cost for the identical ordered contacts and list completions of the
two resumable streams. L is the greater of the sliced and funded
service bounds. U is the least feasible W in that row. The
[funding argument](../../../study/fixtures/head_pairs/funded.md)
does not cover arbitrary graph algorithms.

| Graph | Transfer | Forward | Reverse | Paired | Credit | Sliced | Funded | L | U |
|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Compact | roots | 552,152 | 297,448 | 578,176 | 627,928 | 600,256 | 594,888 | 297,448 | 297,448 |
| Compact | predicate | 2,069,632 | 471,584 | 2,359,776 | 965,280 | 945,344 | 943,160 | 471,584 | 471,584 |
| Expanded | roots | 511,512 | 341,376 | 533,232 | 697,696 | 690,864 | 682,744 | 341,376 | 341,376 |
| Expanded | predicate | 192,464 | 1,200 | 193,664 | 192,464 | 3,040 | 2,392 | 1,200 | 1,200 |
| GO | roots | 1,405,992 | 771,152 | 1,592,320 | 1,551,728 | 1,545,952 | 1,542,304 | 771,152 | 771,152 |
| GO | predicate | 324,736 | 172,584 | 397,464 | 360,528 | 351,704 | 345,168 | 172,584 | 172,584 |
| Citations | roots | 14,560,418,280 | 1,290,183,664 | 2,931,684,568 | 1,111,775,152 | 1,113,271,184 | 1,113,278,408 | 556,639,280 | 1,111,775,152 |

For the six YAGO and GO lanes, reverse alone attains the lower bound.
Funding proves the optimum yet consumes nearly or exactly twice it.
It saves expansion bytes over sliced on all six lanes. Against paired
it loses on both YAGO root transfers and improves on the other four.
Against forward it improves only on the two YAGO predicate transfers.
Setup can dwarf expansion. The expanded predicate transfer spends
244,224 bytes before the first of the 1,200 optimal expansion bytes.

On citations, funding beats all three fixed schedules, saving
176,905,256 bytes versus reverse. It spends 1,503,256 more than
whole-head credit and 7,224 more than sliced. The tightest lower bound
still leaves a factor close to two. Funding needs 63,968,842 polls
there, versus 4,793,854 sliced units. No wall-time ordering follows.

| Graph | Transfer | Funded expanded heads | Polls | Assigned unspent B | Scalar reserve B | Proof reserve B |
|---|---|---:|---:|---:|---:|---:|
| Compact | roots | 793 | 31,016 | 8 | 987,480 | 1,025,064 |
| Compact | predicate | 693 | 50,664 | 8 | 861,184 | 896,112 |
| Expanded | roots | 931 | 35,897 | 8 | 1,015,464 | 1,052,280 |
| Expanded | predicate | 18 | 149 | 8 | 111,152 | 116,256 |
| GO | roots | 1,487 | 96,546 | 0 | 869,808 | 955,296 |
| GO | predicate | 331 | 21,475 | 0 | 292,192 | 312,080 |
| Citations | roots | 122,846 | 63,968,842 | 152 | 11,151,688 | 18,219,576 |

The flat table includes all seven lanes' signed funded differences
against each comparator, logical head counts, per-mode reserves,
observed child RSS and cache-model diagnostics. Each product also emits
two occurrence ordinals per positive answer. A paid but unexecuted
lookup is accounted as pending service. It creates no read or hit.

## Replay

One low-priority arm64 Darwin worker ran 2026-12-21 23:35:10–23:37:25
UTC. No timing comparison was made. The complete input-backed
verification re-derived both pools on each graph, all selected terms,
all distance matrices and checked every distinct witness edge. The
ledger SHA-256 is
`cf089ea30be2b8226e1151c8e564c8b385b58e9d40ac71a996513cc8ca4c0902`.

From this directory, the first two checks need only committed files.
The last additionally requires the four original sorted inputs.

```sh
driver=../../../study/fixtures/head_pairs
python3 -B "$driver/transfer.py" transfer.jsonl
python3 -B "$driver/transfer_table.py" transfer.jsonl | cmp - transfer.tsv
python3 -B "$driver/transfer.py" transfer.jsonl --sources "$INPUT_ROOT"
```
