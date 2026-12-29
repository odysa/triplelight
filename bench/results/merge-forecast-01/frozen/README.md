# A frozen forecast of PSO cache carry-over

**Before crossover acquisition.** This is an executable prediction for the BI11 supplier experiment 454. It uses generator arithmetic, code, the planned schedule and evidence from the earlier 441 experiment. It reads no graph, snapshot, worker, clock or new result. The integer forecasts concern the engine's shared decoded PSO cache. Latency, system calls beyond the traced read attempts, device traffic and compressed byte totals are outside scope.

## What would falsify the model?

At 256 MiB, asking for a fence on the earlier `types4` should save **2,353 shared misses there and add 2,353 on the first `feature7`**. The model predicts zero net misses saved across those requests. It predicts **no effect of asking on `feature7` itself**, even on a fresh worker. At 128 MiB, changing the prior choice should reverse the direction. At 384 MiB a warm-up should remove the target contrast. These capacity and history conditions distinguish a cache mechanism from an invariant extra cost per refusal.

O explicitly disables the fence. F requests it. In OO, OF, FF, FO the first letter controls the prior, the second controls both target and repeat. Each cell starts a fresh persistent IDs process. The active panel runs 4 → 7 → 7. Prewarm inserts 7(O) before that sequence. Bypass substitutes 3 for 4. Fresh runs only 7 → 7. Here 4, 3 and 7 denote `types4`, `types3` and `feature7`.

**Predicted first 7 after the prior.** Each count pair gives shared hits / misses. FO−OO is predicted to equal FF−OF. The last column sums misses across prior and target before differencing, excluding warm-up and repeat.

| MiB | Panel | OO, OF | FO, FF | Δ target misses | Δ prior misses | Δ pair misses |
|---:|---|---:|---:|---:|---:|---:|
|128|active|33 / 3,481|888 / 2,626|−855|−2,353|−3,208|
|128|prewarm|33 / 3,481|762 / 2,752|−729|−2,353|−3,082|
|256|active|3,514 / 0|1,161 / 2,353|+2,353|−2,353|0|
|256|prewarm|3,514 / 0|1,162 / 2,352|+2,352|−2,858|−506|
|384|active|3,514 / 0|1,162 / 2,352|+2,352|−2,352|0|
|384|prewarm|3,514 / 0|3,514 / 0|0|0|0|

All four arms should agree in the controls. Bypass targets should miss 2,673, 2,417 and 2,416 times in ascending capacity order. Fresh targets and warm-up calls should miss 3,485, 3,483 and 3,483 times. Every repeat should have zero policy contrast, with 3,481 misses at 128 MiB (3,483 in fresh) and zero at 256 or 384 MiB.

[Predictions](predictions.tsv) freeze all four arms and six additive contrasts, including zeros, for both diagnostic sweeps identically. The primary comparison is the exact hit and miss count in each individual request. Report all differences. Sign with zero as its own class is a secondary description of contrasts. Reads and evictions are separate predictions. An error of one still fails exact equality. No refitting, tolerance or selection of a better sweep. Counter forecasts are independent of the experiment's response correctness and timing gates. The diagnostic workers and timed workers are separate.

## How a fuller cache can produce more misses

Each 7 produces 3,514 shared accesses to 3,483 distinct keys under the modeled route. At 128 MiB, after 4(O), 2,720 target keys are already present. The advancing scan still misses 2,718 of them at least once, plus the 763 absent keys. After 4(F), only 1,131 are present, but just 274 of these incur a miss. The result is 855 fewer misses even with fewer useful keys initially resident.

At 256 MiB, after 4(F), 2,352 producer keys are initially missing. A further country block is lost during the request. With prewarming the same arm initially lacks only 1,464 keys but loses 888 additional producer keys. At 384 MiB the prewarmed union fits. [Handoff accounting](handoff.tsv) partitions misses into initially absent keys, initially resident keys missed at least once, and additional misses on the same key. The split is a mechanism prediction. Aggregate counters alone cannot identify individual victims or prove that exact replacement history.

## Reconstructed stream and assumptions

1. The BI11 generator gives 101,277,080 triples. Canonical typed token order puts digit extensions before the terminating angle bracket. PSO zero-based offsets are 35,200,000 for type, 36,080,080 for country and 53,801,080 for producer. Two review predicates precede type. Country contains 11,000 producers then 110,000 reviewers. Two offer predicates precede producer after country. Product class is floor(p/1,000) mod 80. Class sets {0,20,40,60} and {0,20,40} give 44,000 and 33,000 products. Feature 7 occurs on residues 7 and 12 mod 40 after deduplication. The maker is (7p+1) mod 11,000.
2. Assume a full 880,080-row PSO type scan on 4 and 3. The POS seed for 7 flushes the caller's eight-entry triple memo with other-index frames. Planning and admission counts probe predicate boundaries, including the block containing the first row after the run. Repeated counts touching the same two endpoints have no extra shared effect. Bound subject estimates use SPO. The 1 GiB request budget excludes the unbudgeted functional-column path. No pushed range, auxiliary index or retained posting pool is assumed.
3. A producer span of 880,000 rows passes the 20× merge gate on 4 and 7. On 3 it fails, giving cursor probes. For each 8,192-key merge morsel, model the first subject lookup, predicate bounds and ordinary 4,096-row batches from the exact lower row through the batch containing the first row above the inclusive high key, clipped to the predicate. On 4(F), the projected masks instead read 1,091 blocks across six morsels, 1,086 distinct. Equality at a fence includes possible continuation. On 7(F), all six masks decline before payload and the ordinary path runs. The independent rank calculation agrees with all twelve registered windows.
4. Maker order has 682 descents on 4, 536 on 3 and 5,382 on 7. The unsorted cursor accepts at most floor(n/64), respectively 687, 515 and 687. Only 4 keeps input order. Model 1,024-row probe morsels, adjacent-key runs, continuation probes on exact end fences and cursor retention. [Geometry](geometry.json) hashes normalized block lists as decimal IDs with line feeds. Its visit counts are before memo suppression, collapsing adjacent redundant cursor loads.
5. One synchronous caller and one Rayon worker with ascending morsels have separate triple memos. A fixed instance and epoch allow PSO block IDs as keys. Memo hits swap the key with slot zero and bypass shared counters and reference bits. Misses insert at slot zero, shifting seven entries down. No shared-cache clear occurs. Startup counts SPO only. Each process begins with an empty PSO cache.
6. PSO uses four kept orders plus three dictionary shares plus one divisor increment for functional columns. Capacity per shard is floor(MiB × 2²⁰ / (8 × 16 × 256 × 24)), giving 170, 341, 512 decoded blocks. Each absolute block goes to its ID mod 16. On a shared hit set the reference bit. On a full-shard miss, clear and move referenced heads to the tail until an unreferenced victim is found. Insert a referenced frame. Assume one complete traced read per miss with no interruption or short read.

The generator and registered placement recover logical block positions under standard RDFIDX05. The checks on the source store sample a header and eight directory keys. They do not give every compressed length or physical offset. We cannot recover exact byte totals from them. Operator choice, actual scheduling, other-index pollution and any unmodeled warm-up are testable assumptions. The engine has no per-key trace in this protocol.

[Stress deltas](stress.tsv) are deviations from the primary forecast only where a value changes. Merging caller and worker memos (`single_tls`) changes some hit counts but no miss counts. Simulating two additional SPO frames per bound estimate (`spo_pressure`) leaves every scored value unchanged. Removing all type traffic while keeping the same selected products (`skip_type`) eliminates the 256 MiB prewarmed target contrast. These alternatives cannot replace the primary prediction.

## Reproduction

Run from the directory containing this file. Python 3.12 and 3.14 require only the standard library.

```sh
shasum -a 256 -c SHA256SUMS
python3.12 -IBS -Werror tests.py
python3.12 -IBS -Werror forecast.py
```

Supply `--placement FILE` for the optional registration check. To regenerate artifacts elsewhere use `--emit EMPTY_DIRECTORY`. After a valid and independently closed acquisition, score the capacity join or one complete diagnostic pair of sweeps. Supply the matching SHA-256 externally. Each command prints a JSON report preserving all deviations. Disagreement is a scientific result, so the exit status reflects input validation only.

```sh
python3.12 -IBS -Werror score.py counters.tsv --sha256 "$COUNTERS_SHA"
python3.12 -IBS -Werror score.py diagnostics.tsv --diagnostic-mib 256 --sha256 "$DIAGNOSTICS_SHA"
```

The full scorer requires 450 joined rows, retaining before and after, all panels, roles, arms and five metrics. It checks all supplied contrasts, combined counts and sweep flags. It scores 288 individual raw counts per predicted metric plus derived sums and contrasts separately. A single-capacity check requires all 120 diagnostic rows and scores 96 raw counts per metric. It cannot establish cross-run enrollment. See [provenance](PROVENANCE.md) for the evidence boundary.
