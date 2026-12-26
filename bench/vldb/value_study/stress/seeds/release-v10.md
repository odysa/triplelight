# V10 seed replay

This retrospective scorecard covers 90 generated SELECTs on the
[eleven-triple fixture](README.md). The release revision was
`8e9283fdc2571c551fc48c4220d1bd93688b3203`. Its executable SHA-256
was `6e928cd1317be745b334f6dd985845d23b30bdacb4108e4c58de3ada6f7ed234`.
The frozen main control used `e7110ab72614d89283e0318f4a3519232be670b6`.

| Layout | Explicit matches / 76 | Equal to main on 12 additional folds | Differences | Inconclusive |
| --- | ---: | ---: | ---: | ---: |
| main legacy | 76 | control | 0 | 2 |
| V8 source | 64 | 0 | 24 | 2 |
| V9 source | 76 | 6 | 6 | 2 |
| V9a source | 76 | 2 | 10 | 2 |
| V10 source | 76 | 12 | 0 | 2 |
| Each of V8, V9, V9a and V10 legacy | 76 | 12 | 0 | 2 |

The 810 calls across nine layouts yielded 90 distinct stdout bodies.
No call was incomplete. On the source layout, V8 to V9 recovered 18
cases and retained six differences. V9a added four differences.
V10 recovered all ten V9a differences and retained the 78 accepted
results. Neither valid unordered LIMIT probe earns a match. Each
must select exactly seven rows from the available multiset without
exceeding any multiplicity.

## Negative results and limits

* V8 had 12 differences on the explicit encounter checks and 12 on
  the baseline folds. V9 still differed on two overlapping prebound
  targets and one mixed-alias fold per numeric family. The first target
  position yields 20 rows, the middle position 35 and the aliases 45.
* V9a retained those six outcomes and changed both numeric families'
  filtered folds. The irregular shape has four witnesses per object
  with different identities, totaling 24 rows. The short shape removes
  one witness only for the selected value, leaving 28 rows. Counts
  and witness pairs agreed. Double SUM and DISTINCT SUM changed from
  20 and 5 to zero. The integer DISTINCT sum changed from the signed
  64-bit maximum to unbound. The ordinary integer sum stayed unbound.
* All 28 projected bags and 28 witness correlations matched in every
  arm. The differing outputs above concern the order-sensitive folds.
  The [scorecard](scorecard.md) uses each check's stated criterion.
  Equality to a legacy fold does not establish mathematical accuracy,
  a required SPARQL addition order or performance. The graph, query
  shapes and single-thread settings bound the observation.

## Portable evidence

The artifact is kept separately from the source tree. The canonical ZIP
contains exact synthetic inputs, stdout bodies keyed by digest, the
receipts, typed classifications, transition lists, verifier and tests.
The optional gzip transport contains exactly that ZIP. It uses Python
`gzip.GzipFile` with an empty filename, level 9 and modification time
zero. Verify the uncompressed ZIP digest independently of the compressor.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| `seed-scorecard-v10.zip` | 763482 | `fa468f02215ff819d3cac3cde2a1346fa4eb49ffd614f567e95c47aec3630acd` |
| `seed-scorecard-v10.zip.gz` | 64775 | `8d9182e38be3713b1a8a9efc420aa106cdc367539b83ce3c7be800aaf94b53c3` |

Use Python 3.11+ from this source directory. To verify directly from
the compact transport without writing to disk, set `evidence` to
the directory containing the file and run the following commands.

```bash
python3 -B - "$evidence/seed-scorecard-v10.zip.gz" <<'PY'
from pathlib import Path
import gzip, sys
from seed_bundle import digest, require, verify

raw = Path(sys.argv[1]).read_bytes()
require(digest(raw) == "8d9182e38be3713b1a8a9efc420aa106cdc367539b83ce3c7be800aaf94b53c3", "transport")
result = verify(gzip.decompress(raw), "fa468f02215ff819d3cac3cde2a1346fa4eb49ffd614f567e95c47aec3630acd")
print(result["transitions"]["V9a/source -> V10/source"]["counts"])
PY
python3 -B -m unittest discover -s . -p 'test*.py'
```

The exact combined and V10 report pins are respectively
`0ebf4439c48d0c4b4bd3abef7459017f3f39e1c13406c0372b86d7b8c0f48c38`
and `5dc0dab476fb114eb84848fcf3739e0cc463a62a7e77302db9fc1964f09869a0`.
The V10 verifier reconstructs the combined report before evaluating
the extension. The original capture check returns 1 after reporting
the retained historical differences. Archive verification succeeds
when those differences and all other classifications reproduce.
It cannot confirm an executable's build ancestry or inspect the
original images. The collector checked their contents at capture and
the exporter rechecked the image digests. No executable, image or
timing data is required for offline verification.

## Integration

The five commits below add only files in
`bench/vldb/value_study/stress/seeds/`. Apply them in order to a
checkout without that directory. This path uses only the Python
standard library and does not import the surrounding stress tools.
The containing branch also has unrelated stress history that can
be left out. The first two commits supply the original probes and
runner, the next two supply the extended checker, and the final one
supplies the portable package and tests.

```bash
git cherry-pick 663702e0c 04f40f917 bb4c13ee7 793796d31 06d5a2baa
```

This separate release note is optional. The verifier checks the exact
source versions in the archive. Use the corresponding sources when
replaying an older archive after later code changes.
