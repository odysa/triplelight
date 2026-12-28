# Grouped SELECT queries on synthetic write-ahead log snapshots

On the prespecified upper-1024 workload, bounded successor search (D) took **0.003697 times** the warm query time of the original search (A) by median paired ratio. Lower-1024 returned identical answers but its ratio was **0.967496**. Performance depended heavily on update history.

D combines an upper bound from the next addition, fewer base counts when checking deletions, a full-key shortcut and fixed-size scratch space. This experiment measures their combined effect.

## Results

Sum query durations per arm and block, then divide D by A. Smaller is faster. Arm columns show separate medians of those sums. Median and geometric mean (GM) summarize the 12 paired ratios.

| Warm query selection | A ms | D ms | Median ratio | GM | Faster blocks |
|---|---:|---:|---:|---:|---:|
| Upper-1024, three object queries | 1509.642 | 5.569 | 0.003697 | 0.003692 | 12 |
| Lower-1024, same questions | 5.568 | 5.400 | 0.967496 | 0.967797 | 10 |
| All four queries, 30 cases | 3722.642 | 57.230 | 0.015377 | 0.015366 | 12 |
| All four queries, excluding upper-1024 | 2213.566 | 51.763 | 0.023414 | 0.023314 | 12 |
| Subject controls, all cases | 2.677 | 1.806 | 0.683654 | 0.686149 | 12 |
| Excluding upper, zip and tie shapes | 34.568 | 31.840 | 0.919021 | 0.921278 | 12 |

The screen required all answers to match, primary median ≤ 0.5, at least 11 primary wins, and GM ≤ 1.05 both outside upper-1024 and on subject controls. All passed. Primary warm ratios ranged from 0.003609 to 0.003793. Including serialization gave a median of 0.003805. First-pass query time gave 0.003770. Process wall medians were 5.71 s for A and 0.19 s for D.

**Weighting.** Upper, zip and tie consumed 99.07% of A's warm query time. The last row is a post hoc sensitivity check. Weighting the 30 cases equally gave GM 0.191557 and median case GM 0.836793. Equal weight per case–query combination gave GM 0.248658. Equal weight per logical input class gave 0.271047. Each unit first averages block ratios geometrically. Logical classes then average their member cases geometrically.

**Tails and regressions.** Across 240 warm calls per arm per block the median p50, p95 and p99 ratios were 0.489400, 0.007740 and 0.004670. Arm p99 medians were 251.977 and 1.177 ms. With only six primary calls per block, both p95 and p99 select the maximum. D was faster on 2,513 warm pairs, tied on 8 and slower on 359. Nine of 120 case–query GMs exceeded 1. The largest was pristine-128 set at 1.109392. Pristine-128 also regressed across all queries at 1.047050.

First-pass subject controls had GM **1.058464**, outside the warm screen. Blocks 3 and 11 opened with a subject control taking 7.942 and 8.336 ms on D versus 0.247 and 0.143 ms on A. Both ran A first. Control GM on this pass was 1.421949 for AD and 0.787895 for DA. Order and first input varied together, limiting attribution.

## Replay

Run from this directory using Python 3.12 and its standard library.

    shasum -a 256 -c SHA256SUMS
    python3.12 -IBS replay.py
    python3.12 -IBS test_replay.py

Replay checks the manifest and regenerates `report.json` and `breakdown.tsv` byte for byte. Use `--show report` or `--show breakdown` to emit either analysis to stdout. Tests perturb scheduling, durations, qualification records, commitments, ordered RDF terms and gate boundaries.

## Evidence and definitions

- `plan.json` records the fixed order, six blocks each way. One fresh single-worker process per arm opened the same 30 read-only snapshots in matched order. Each ran the four supplied SELECTs once per snapshot followed by two warm passes. Ordered counts rows by object, set counts distinct objects, bag counts distinct subjects by object, and full counts rows by subject. Each grouped answer has an explicit string order.
- `calls.tsv.gz` retains all 720 qualification calls from two separate processes and 8,640 measured calls from 24 processes. Indices start at zero. In block b at step t the case index is (t+7b) mod 30 for even blocks and (29−t+7b) mod 30 for odd blocks. The query index is (slot+pass+b+t) mod 4. Qualification is excluded from all estimates.
- Query ns surround the native call with a snapshot and query string. Encoding is timed separately. Admission repeats on 12 rows and is counted once per opening. `sessions.tsv` gives elapsed centiseconds and peak resident bytes. Process wall includes startup, admission, queries, encoding and writes.
- `references.tsv` indexes 120 Jena results with 26,700 bindings. Twelve further validation jobs were outside this panel. Reference graph digests defined nine logical input classes. `jena.json.gz` preserves one original result string per distinct digest. Ordered and bag share nine answer classes, set has six and full has nine, totaling 24.
- `evidence.py` models object i at width N as identifier N+2i for 0 ≤ i < N. Its subjects are numbered from zero. Flat cases have degree one. Skew residues 0 and 9 modulo 64 have degrees 257 and 16, with one elsewhere. The replay checks Jena against the exact ordered terms and headers, serializes the model as compact native JSON and checks every recorded byte count and SHA-256. The bindings digest links each call to its original grade. All 9,360 outputs matched. The packet keeps commitments in place of repeated native bodies.
- `breakdown.tsv` reports both periods with and without encoding. Cases include all queries, objects exclude full, cells select one query and case, and shapes pool sizes. Pools main, rest and other_shapes correspond to table rows 1, 4 and 6. The n column counts calls per arm per block. Durations are ns. Wins and losses count blocks unless prefixed by call. Quantiles use one-based rank ceil(p n) in each arm before division. Low and high denote ratio extrema. AD and DA split process order. Display ratios round to nine decimals. Gate decisions use exact arithmetic.

These synthetic histories had already been inspected during development. Calls within blocks are correlated. First pass does not imply cold storage. The results support a workload-specific screen only. Source, fixture construction and reacquisition are separate.
