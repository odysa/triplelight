# Durable POS successor study

This packet replays all 1,590 accepted assignments from one synthetic storage-operator study. Start with [the generated summary](SUMMARY.md) for the two primary comparisons, the complete control matrix and adverse outcomes. The public material supports analysis of the retained observations. It cannot authenticate the original executions or measure the operator again.

## Run the replay

Use Python 3.12 or later with the standard library. Run these commands in the packet directory. The first command checks the relative file digests. Each invocation of the replay also checks the packet and regenerates the summary byte for byte.

```sh
shasum -a 256 -c SHA256SUMS
python3 -IBS -Werror replay.py --self-test
python3 -IBS -Werror replay.py --markdown
python3 -IBS -Werror replay.py --json
python3 -IBS -Werror replay.py --pairs
```

All output goes to standard output. The self-test also challenges altered counters, an impossible clock, a missing or duplicated assignment, incorrect status and decision boundaries in memory. The JSON report contains all 1,050 endpoint summaries. The pair output contains 2,520 JSON lines, one per fixture × block × contrast. It lists job numbers, ratios and every endpoint on which the numerator was higher. Values in numerator_x2 and denominator_x2 use twice the natural unit to preserve half-nanosecond endpoints. Exact equality indicates a tie. The six comparisons with later changes in the numerator are supplemented by A/B as the reciprocal of B/A. They share observations.

## What was measured

A read-only disk snapshot combines an immutable base and a write-ahead log (WAL). Each walk fixes a predicate, traverses the visible object ranks in predicate-object-subject (POS) order, and includes the unsuccessful terminal request. Every walk starts a fresh probe and writes all n returned IDs to a preallocated vector. Full result checking is outside that timer.

* A uses the original eager search.
* B moves the temporary prefix to stack storage.
* C also bounds the base scan by the next insertion. It can stop at a tie.
* D also skips a base count when the group has no deletion.

Each timing assignment starts a fresh process after a sequential preload of the database files. Open includes WAL replay. Dictionary preparation precedes the first walk. The next 20 walks in the same process are repeated observations. File residency and physical device reads are unverified. The first walk must not be interpreted as a cold-storage result.

### Inputs and mechanism

For n visible ranks the target object at position i is n + 2i, starting at i = 0. A second predicate seeds all ranks and 258 additional subjects. A third contributes n other rows. The base has 6n + 258 rows plus the retained tails described below. Each replacement generates one deletion and one insertion.

| Family | Original target group or update |
|---|---|
| upper | Rank 3n + i, replaced by the lower target rank |
| lower | Rank i, replaced by the higher target rank |
| zip | Target rank plus one |
| tie | Same rank, different subject |
| pristine | No update |
| unrelated | Upper replacement on the third predicate only |
| sparse | In every 32 positions, rank plus one at residue 7 and different subject at 19 |
| skew | In every 64 positions, 256 and 15 retained subjects plus one replacement at residues 0 and 9 respectively, and rank plus one at 15 and 39 |

The replay derives the projected base, surviving, inserted and deleted groups from these rules. For each request it counts hidden base ranks before the next survivor. C and D stop earlier if an insertion intervenes. Each examined hidden rank costs one additional seek and one count. A survivor before the stopping bound costs one count unless D can exclude it. Pristine reads directly and unrelated bypasses the changed inner search. This model checks all 120 instrumented diagnostic checks independently of the timing observations.

## Files and units

The tab-separated files use one row per process, in assignment order. Every row gives an ordinal, family, scale n, arm, block, slot and recorded status. Blocks and slots start at zero. The build and diagnostic rows use block −1. The only accepted status here is ok. The checker rejects omissions, substitutions, reordering and duplicate rows.

* build.tsv covers the 30 baseline builds and their base row and update cardinalities.
* check.tsv covers 120 separately instrumented checks. It gives output cardinality and logical, direct, merged, unaffected-prefix, base seek and base count totals. The five POS cache trace columns are hits, misses, reads, bytes and evictions. The last three preserve directory trace counters in their original order. These traces are observations, excluded from timing and the model test.
* timing.tsv covers 1,440 fresh readers. It preserves exact integer ns for open, first and all 20 repeats. In total there are 30,240 walk clocks.

All rows retain whole-process elapsed ns, user and system CPU ns, maximum resident bytes, minor and major faults, input and output block counters and prelaunch preload ns and bytes. Process wall time includes launch and exit. It excludes the separate file preload. Block counters do not establish byte volumes. Build and diagnostic process counters are kept separate from the timing endpoints.

## Pairing and decision

There are twelve four-arm blocks per cell. Each four-block cycle uses each cyclic shift of A B D C exactly once. A fixed digest order shuffles cells per block and shifts per cell per cycle. The replay reconstructs this order, verifies every arm occupied each slot three times and every ordered adjacent pair occurred three times. Each direction appears first in six pairs.

The first walk and the midpoint of the 10th and 11th sorted repeats are separate process endpoints. Ratios compare paired processes within blocks. The central ratio is the geometric mean of the middle two. The code compares exact rational squares before any display rounding. Absolute medians are calculated separately. A walk has n + 1 requests. Process RSS, open and elapsed wall time each use the same pairing.

The registered screen compares D with A. The upper-1024 warm central ratio must be strictly below 0.5, every one of its 12 warm pairs must favor D, and every other warm central ratio must be at most 1.05. The second primary, sparse-1024, is included among those 29 limits. A successful replay establishes that the registered arithmetic follows from the released records. Passing the screen alone cannot justify enabling a change by default.

The interval uses the second and eleventh ordered ratios. Its sign coverage is 4070/4096 under independent continuous sampling with a common median. Ties, serial dependence and the number of comparisons limit interpretation. The order splits, four-block cycles, individual block omissions, interval crossings and retrospective grouping by changes in diagnostic base calls are descriptive diagnostics. They do not change the decision rule.

## Evidence boundary

The original gate checked full ordered output agreement across arms, generated-set and backward-seek tests, image stability and assignment closure. The public subset preserves their recorded success and numerical observations. It omits actual answers, executable and input identities, private commitments, machine identifiers, absolute clock readings and environment records. Those original checks and when the plan was fixed cannot be independently established from this subset. The included digests protect the public bytes given a trusted copy of the manifest. No measured worker or external service is needed for replay.
