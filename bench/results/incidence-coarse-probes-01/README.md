# What smaller storage costs on point and range probes

The [coarse numeric image](../incidence-coarse-01/README.md) reduced the file from 8,004,449,712 to 4,814,939,928 bytes. **Selective reads regressed.** On 1,154 paired requests, the coarse reader fetched 22.93 times as many logical bytes as the byte-tight SEG control. It fetched more bytes on 1,115 requests and in the aggregate on 61 of 62 predicate frames. The historical [receipt](evidence/receipt.json) records exact three-way agreement on all 1,154 answers, including 248 negative cases. This comparison concerns file access by two Python readers. It cannot establish physical I/O, elapsed time or production query performance.

## Where amplification appeared

Every operation starts from the footer on a shared descriptor. Logical bytes and `pread` calls include repeated fetches. Each aligned page counts once within one request, even if fetched repeatedly. The table sums these per-request counts. A page touched in two requests counts twice. Paired ratios divide coarse by SEG. The pooled ratio divides sums. p50 and p95 are nearest ranks of per-request ratios.

| Metric | SEG | Coarse | Pooled | p50 | p95 | Worst | Coarse smaller / equal / larger |
|---|---:|---:|---:|---:|---:|---:|---:|
| Requested bytes | 1,105,978 | 25,364,967 | 22.934× | 3.332× | 105.016× | 851.882× | 15 / 24 / 1,115 |
| `pread` calls | 61,728 | 68,666 | 1.112× | 1.071× | 2.483× | 4.846× | 427 / 77 / 650 |
| Distinct 4 KiB pages | 20,610 | 24,829 | 1.205× | 1.000× | 2.294× | 11.667× | 442 / 293 / 419 |
| Distinct 16 KiB pages | 15,453 | 15,874 | 1.027× | 1.000× | 1.474× | 5.000× | 548 / 295 / 311 |

The [region breakdown](evidence/regions.tsv) attributes 18,313,306 coarse bytes to the main residual alone. In inverse mode a forward PSO point loads a local permutation block to find its slot. Frame 998, request 2, consumed **598,021 bytes versus 702**. Of those, 589,824 bytes were the 262,144 local slots at 18 bits each. The largest page counts occurred elsewhere. Frame 1749 reached 179 distinct 4 KiB pages on a PSO point and 77 distinct 16 KiB pages on a membership hit. Frame 452 required 370 calls for a self-star answer. The maxima for a cost and for its paired ratio can refer to different requests.

| Chosen representation | Frames | Requests | Pooled byte ratio | PSO point ratio | POS point ratio |
|---|---:|---:|---:|---:|---:|
| F, forward labels | 19 | 351 | 29.447× | 1.017× | 62.058× |
| H, hot tags and cold tail | 22 | 412 | 14.377× | 2.644× | 30.250× |
| I, local inverse slots | 21 | 391 | 26.685× | 124.123× | 4.524× |

These are distinct sets of predicates chosen by the [frozen planner](../incidence-coarse-source-01/METHODS.md). The table identifies which direction was costly within each group. The experiment does not compare multiple forced layouts on the same predicate. F and H can inspect a residual block for a POS occurrence. I can inspect a block for a PSO slot. This is a concrete reason to test bounded block reuse or more selective positioning before adopting this format for random access.

**Negative cases.** The [additional contrasts](evidence/contrasts.tsv) separate 62 absent object IDs, 62 absent subject–object pairs with existing keys, 62 nonempty windows with zero target occurrences and 62 past-end self-star ranks. Across these cases bytes increased from 335,102 to 3,184,674, a 9.504× ratio. At the same time calls fell from 23,998 to 23,455 and 4 KiB page counts fell from 5,951 to 5,812. A globally absent object cost 1.040× in pooled bytes. A missing pair of existing terms cost 7.106×. The type of miss matters.

## What was sampled

The historical [schedule](archive/schedule.py) splits each physical mode into five size tiers with inclusive upper bounds of 512, 16,384, 262,144 and 4,194,304 triples, then the open upper tier. It takes up to four smallest deterministic SHA-256 keys per cell. The base sample has 59 frames. Including the largest frames, frames with a high structural group bound and two nominated partners adds only three distinct frames after deduplication. Frame 452 is the additional group case. Frames 66 and 1690 form the partner pair.

The 1,095 base requests gave a 21.575× pooled byte ratio. The 59 additional requests gave 44.091×. Those stress cases amplify a regression already present in the base sample. The enclosing frames hold 704,455,475 of 1,253,567,798 triples, but only sparse positions were inspected. The panel is neither a uniform sample of triples nor a replay of user query frequencies. The two cross-predicate requests cannot support a general join claim.

[Probe generation](archive/probes.py) uses only the original SEG and the schedule. Each frame gets first, last and hashed positions in both PSO and POS, with two extra PSO positions around the final internal block cut when applicable. Duplicates within an order are removed. The result is 286 PSO points and 184 POS points. Further probes check rank on either side of a sampled hit, inverse select, the middle occurrence of a hashed label, membership, counts over at most 127 outer slots and incoming stars at a **fixed** object. A star count multiplies the outer interval count by the partner posting degree. Ordinal division and remainder identify the two occurrences. Diagonal self-pairs are allowed. Unknown-center search is outside the experiment.

[The source decoder](archive/source.py) has two roles. The oracle uses the earlier word-based decoder, checks inverse and rank witnesses, tests incoming membership and inspects the short outer window literally. The measured SEG arm fetches just the bytes covering a field and uses the stored inverse or implicit identity, posting runs and forward binary searches. Both use the same SEG frame parser. The [coarse reader](../incidence-coarse-source-01/core/access/README.md) uses its own axis and navigation code. Both measured arms use the same fixed-center star arithmetic and the same file-read meter. These are implementation-specific controls. Each probe charges headers, directory lookup and selected bytes afresh. The meter rejects reads over 8 MiB or totals above 32 MiB or 65,536 calls per operation. OS caching, prefetching, device traffic and CPU work are unobserved. Admission hashes, 457,384 bytes for source-only preparation and the oracle's own reads are separate from the two measured arms.

## Verify the public evidence

Run from this directory with standard Python 3.12 or 3.14. Keep the sibling [acquisition source](../incidence-coarse-source-01/README.md) and [public result](../incidence-coarse-01/README.md), or specify `--source PATH --results PATH`. Generated files belong outside all three releases.

```sh
PYTHON=python3.12 ./verify.sh
PYTHON=python3.14 ./verify.sh
```

[The replay](replay.py) checks the closed file list and both upstream commitments, regenerates the exact historical panel from the public plan, and audits [3,524 cost records](evidence/costs.tsv). There are 62 preparation entries at request −1 and three records per probe. Frame and request numbers are zero-based. [Projection checks](projection.py) include footer search depth, per-arm header sizes, charged components, page-count inequalities, read budgets and main-array geometry for PSO points. [Fourteen mutations](tests.py) exercise missing and extra rows, swapped roles, altered operations, impossible meters, component transfers, mismatched status and invalid table digests.

[Independent arithmetic](totals.py) reproduces [footprints](evidence/footprints.tsv), [regions](evidence/regions.tsv) and the original per-frame table against their historical SHA-256 commitments. The [published frame table](evidence/by_frame.tsv) drops predicate IDs. The original column is reconstructed in memory from the sibling plan. `larger_bytes` counts requests with a byte regression. `*` pools operations or modes. Worst requests use the first maximum in acquisition order. [Contrasts](evidence/contrasts.tsv) are additional summaries of the same measurements.

This release omits graph rows, term IDs, request arguments and literal answers. The public arithmetic checks the recorded success conditions, counts and costs. It cannot recreate the original answers or recover the private ledger digest from a projection. For independent validation of the original answer checks and the projection, a holder can supply the complete original results directory.

```sh
PYTHON=python3.12 ./verify.sh --holder "$ORIGINAL_PROBE_RESULTS"
```

## Reproduce the probes on immutable images

Use a 64-bit Unix host. The [acquisition instructions](../incidence-coarse-source-01/README.md) produce the native fixture, `image.coarse` and `verified.json`. Supply the exact original `TLSEG001` snapshot as `STOCK_SEG`, the successful native run directory as `COARSE_RUN` and its separately recorded `verified.json` digest as `VERIFIED_SHA`. The point study hashes both images sequentially for admission, reading 12,819,389,640 bytes before the probes. Reserve 16 MiB free disk for a fresh probe result. Keep the full ledger and all failed attempts private. No database server is needed.

```sh
set -eu
export PYTHON=python3.12
work=$(mktemp -d)
./verify.sh --stage "$work/tools"
"$work/tools/probes/verify.sh" "$NATIVE_BUILD/tests" "$work/tiny"
"$PYTHON" -IBS -Werror "$work/tools/probes/study.py" run \
  "$STOCK_SEG" "$COARSE_RUN" "$VERIFIED_SHA" "$work/probes"
```

The last command prints a receipt digest. Record it separately as `PROBE_SHA` and require both audits to succeed.

```sh
"$PYTHON" -IBS -Werror "$work/tools/probes/study.py" audit "$work/probes" "$PROBE_SHA"
./verify.sh --holder "$work/probes" --seal "$PROBE_SHA"
```

[Staging](bundle.py) restores all eleven original files byte-for-byte. It supplies the miniature plan and point reader from the public sibling and regenerates `panel.tsv` instead of shipping IDs here. The adjacent directory `coarse1079` preserves the historical reader import name. The [archive inventory](archive/SHA256SUMS) applies to the restored `probes` directory. The root [inventory](SHA256SUMS) applies to this distribution. A fresh upstream receipt can differ due to the original worker's executable and memory observations. The holder check still requires the same input image hashes, panel, complete private ledger digest, every answer comparison and all cost tables.

| Historical commitment | SHA-256 |
|---|---|
| Probe source inventory | `d6991f9929974c7b999abc0348fbe2cb1163d6b341a13b91b06239c496fc8fdb` |
| Panel including original predicate IDs | `7ad0b4f86c18e000802b3a0dde2a53be0c3b864ca6165011e9140cb4aed7ad16` |
| Private ledger | `245675f174630a124cec575e5cdefa8486f5ea9aef4a16b473ce86a70e337d15` |
| Original probe receipt | `440523bad3a7cab2fc3a26f5c468ecd369014d6cc16a128e76b5003ff378ed85` |
