# Local inversion within four numeric bytes per graph triple

Removing a posting column saves space but can turn a reverse lookup into a scan. On the [coarse WDBench image](../incidence-coarse-01/README.md), two auxiliary indexes each supported inversion with **at most 14 checked residual fields**. Adding the adaptive index raised the numeric length from 3.8410 to **3.9947 bytes per triple**. This budget includes both numeric files and excludes the dictionary.

The worker reconstructed the inverse of every one of **937,257,820 positions** in each alternative and checked each against direct scatter. A separate logical page calculation shows the trade-off. With 16 KiB pages, 37.78% of positions lie in blocks where adaptive inversion loses on residual pages alone.

[Reproduction kit](../incidence-inverse-source-01/README.md) · [Construction and prior methods](../incidence-inverse-source-01/METHODS.md) · [First-hit comparison and bounds](PREFIX.md) · [Weave receipt](evidence/weave01/verified.json) · [Adaptive receipt](evidence/adaptive01/verified.json)

## What was built and measured

The graph has 1,253,567,798 triples. For 4,339 predicates, the I format stores a permutation of subject-order slots in each object-ordered block. Call such a block a lane. This experiment covers all 30,673 I lanes, equivalent to 74.77% of graph triples. An inversion translates a local slot to its ordinal in that lane. It still takes a histogram lookup and axis decoding to recover an RDF object. F and H frames remain unchanged. In particular, [P106 and P279 use H](../incidence-inverse-source-01/core/THEORY.md), so this experiment gives no speed result for the two incoming stars involving those predicates.

| [Recorded costs](costs.tsv) | Weave | Adaptive |
|---|---:|---:|
| Base numeric file, bytes | 4,814,939,928 | 4,814,939,928 |
| Additional index, bytes | 198,513,992 | 192,675,000 |
| Combined numeric bytes | 5,013,453,920 | 5,007,614,928 |
| Numeric bytes per graph triple | 3.999348 | 3.994690 |
| Headroom below four bytes per triple | 817,272 | 6,656,264 |
| Lanes with rotated pivots | 29,728 | 10 |
| Markers | 66,803,533 | 78,326,644 |
| Pivots | 189,157 | 39 |

The two builds are alternatives over one immutable file. Adding the shared 3,086,177,252-byte dictionary once gives 6.4613 and 6.4566 B/triple respectively. Application caches, verification workspace and additional serving structures are outside this comparison.

Weave joins long permutation cycles using matched pivots, then marks intervals of at most 14 edges. Adaptive first tries strides 1 through 14 on separate cycles, in order, accepting the first that fits the lane budget. It retains weaving as a fallback. The [stride histogram](strides.tsv) puts 97.44% of adaptive slots at stride 12. Adaptive used more markers and saved 5,838,992 bytes overall. Only ten lanes used pivot rotation. The aggregate receipts omit the component lengths for each actual lane, so they cannot isolate the causal contribution of individual arrays.

The [size model](../incidence-inverse-source-01/core/budget.json) gives a **198,931,080-byte ceiling** for either index on this geometry, including 191,664 directory and header bytes. The ceiling leaves 400,184 bytes of headroom. Rounding each cycle independently at stride 14 admits a 316,156,080-byte worst-case figure under the same marker coding. No such third file was built.

## What the validator did

A fresh validation process reopened each index, checked its directory and recovered every inverse pair by walking disjoint segments. Each segment traversal returned all its inverse pairs. Together those traversals consumed one checked field per slot. A raw scatter supplied the full comparison vector. The validator also checked **1,037,034 deterministic point calls per index** in both checked and trusted modes, including possible repeated endpoints. The mean checked reads in that sample were 13.799 and 10.775. The sample includes each lane’s midpoint and final slot, so the sample mean can differ from the mean across all positions. Build and validation share canonical encoding logic. The comparison scatter is separate.

The [source worker](../incidence-inverse-source-01/core/main.rs) received whole lanes. The next table instead counts one separate inverse request at every possible slot. For a segment of length `d` and stride `t`, those requests contribute `d²` checked fields and `d × min(d,t−1)` trusted fields. The trusted variant infers a final answer only after a validated, immutable pairing of both files. Neither variant is a corruption detector.

| All-slot model | First-hit scan | Weave | Adaptive |
|---|---:|---:|---:|
| Total checked residual fields | 68,290,418,771,692 | 13,095,324,738 | 11,190,006,812 |
| Mean per independent target | 72,861.935 | 13.972 | 11.939 |
| Mean with trusted inference | — | 12.974 | 10.941 |

These counts describe packed fields. They omit index accesses. They also describe different work from the grouped comparison above. They do not measure latency, physical transfers or a SPARQL join.

## Where pages reverse the comparison

![Charged page totals compared with scans and the proportion of slots in losing lanes](pages.svg)

[Page counts](pages.tsv) assume one independent request per target and no reuse between requests. The baseline reads from the beginning through the first matching field. It can stop very early. Residual counts use the actual packed field offsets, count page crossings and deduplicate within one target. The index allowance charges every page spanned by that lane's auxiliary bytes. The last comparison adds two directory pages per request with the header pinned. These are upper charges. A total above the scan count leaves the ordering unresolved.

| Page size and arm | Slots in losing lanes | Residual pages alone | With full lane charge | Also charge two directory pages |
|---|---:|---:|---:|---:|
| 4 KiB Weave | 237,027,037 | 28.01% | 50.12% | 55.12% |
| 4 KiB Adaptive | 188,277,442 | 24.59% | 46.27% | 51.27% |
| 16 KiB Weave | 508,194,416 | 76.62% | 103.87% | 122.27% |
| 16 KiB Adaptive | 354,124,867 | 69.06% | 95.93% | 114.32% |

Each percentage in this table uses the first-hit scan page total at the same page size as denominator. A lane loses if its **sum** of shortcut residual pages strictly exceeds its sum for the first-hit scan. The slot counts include every target in those lanes. The receipts contain neither their individual identities nor a count of losing point calls.

**Directory sensitivity.** With 16 KiB pages the adaptive residual and complete lane charge leave 415,154,497 page charges below the scan total. Counting two more pages per request raises the upper charge to 1,459,361,143 above it. No directory cache was measured.

**Post hoc routing calculation.** [The derivation](PREFIX.md) uses the first-hit cost of each lane and the recorded stride distribution. It picks one method for a whole lane. With both directory charges, the adaptive lower bounds on uniform census savings round to 49.71% at 4 KiB and 0.98% at 16 KiB. At 16 KiB the fixed-stride rule picks no lanes. These bounds apply to a uniform census of targets on the recorded layouts. The selector has not run inside an engine. Hot keys and batched inversions change the comparison.

## Replay and handoff

Use a checkout with the [base evidence](../incidence-coarse-01/evidence/verified.json) and [inverse sources](../incidence-inverse-source-01/README.md) in adjacent directories. Run from here with CPython 3.12 or 3.14 and a SHA-256 utility.

~~~sh
PYTHON=python3.12 sh verify.sh
PYTHON=python3.14 sh verify.sh
python3.12 -IBS -Werror audit.py --print pages.svg | cmp - pages.svg
~~~

[Replay](audit.py) checks both pinned receipts, native-source commitments, the [synthetic controls](evidence/fixture.json) and counter constraints. [The model](model.py) reconstructs the lane offsets and reproduces the budget, independent-cycle controls, first-hit totals and sample counts. Five tables and [the diagram](chart.py) must match byte for byte. [Tests](tests.py) independently enumerate tiny page sets, cycle partitions and stride controls and reject altered observations. For staging, supply `--base` pointing to the coarse evidence directory and `--core` pointing to the inverse kit's core directory.

| Captured verified.json | SHA-256 |
|---|---|
| [Weave](evidence/weave01/verified.json) | `97bc96b4111ad4db4b44cd8515ba0d2ce58dfcf9c334d4a27802378367d50954` |
| [Adaptive](evidence/adaptive01/verified.json) | `bc165995d73c46322eff80fc4154de8062c12f8f663475bfc3bf720e38abb6d6` |

The small public records omit the numeric files, binary and individual lane traces. The [historical build](evidence/build.sha256) and [test manifest](evidence/gate.sha256) contain original digests. The two Python gates produced byte-identical text and fixture receipts. Both record exit 101 for a rejected synthetic index. The full-run error channels were empty. Public replay establishes accounting consistency. Recounting permutation-dependent work and authenticating the actual files require the [full acquisition](../incidence-inverse-source-01/README.md).

For a fresh acquisition, retain each new receipt digest separately. Point `RUNS` at the directory containing `weave01` and `adaptive01`.

~~~sh
PYTHON=python3.12 sh verify.sh --runs "$RUNS" \
  --weave-seal "$WEAVE_SHA" --adaptive-seal "$ADAPTIVE_SHA"
~~~

That option compares compact receipts, allowing a changed worker digest common to both builds. Use the source kit to rehash the actual files. A production decision still requires authenticated sparse reads, skewed and batched traffic, cancellation and memory tests, answer checks and separate embedded and HTTP measurements. No default behavior changed.
