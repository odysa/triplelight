# Reproducible source for joint-degree SPARQL controls

The [paired evidence](../incidence-joint-controls-01/README.md) separates
two questions. Can a stock TripleLight worker execute the specified scalar
queries correctly? How often does the structure of an original WDBench
pattern justify a count using the same predicate's joint degree table?

This source package restores three historical kits exactly. The input
graph for the controls is synthetic. It is regenerated deterministically
along with the SPARQL texts, integer oracle, frame metadata and score
vectors. The original benchmark files, executable binaries, live service
addresses and private receipts are excluded.

| Restored kit | Role |
| --- | --- |
| `jointqueries1298` | Frozen oracle used by both APIs. The historical census summary command failed after writing the files. |
| `jointqueries1314` | Changes one reporting keyword in `verify.py` and preserves every other source and fixture byte. Use this version for the census. |
| `jointapi1312` | Collector and offline verifier for 159 controls per API. Its oracle remains the original 1298 inventory. |

The historical source snapshots in [oracle](oracle/) and [api](api/)
retain their original documentation. Their entry points expect restored
directories. Use the commands below first. Python 3.12 or later and its
standard library suffice for reconstruction. Supply a new directory under
an existing private parent and keep output outside this source package.

```bash
python3.12 -IBS -Werror release.py check
python3.12 -IBS -Werror release.py restore "$KITS"
python3.12 -IBS -Werror release.py verify "$KITS"
```

The optional `--pin "$SOURCE_PIN"` before the command checks an externally
held SHA-256 of this folder's `SHA256SUMS`. The restoration also checks
the three independent historical digests below.

| Kit | SHA-256 of restored SHA256SUMS |
| --- | --- |
| 1298 | `3f407eabf46913994dee6df688cc58bd2cf29538c390392af5645f3f94a33ccd` |
| 1314 | `40375442385edae3ab5b0d81652c5e5c906b589339d14e2eacd98df01c251039` |
| 1312 | `d3152a2903e4ef456fd5112ff3387c8076d92baa9207e30e02f1ed56d1140cd8` |

Run all three offline checks from the restored root.

```bash
cd "$KITS"
old=3f407eabf46913994dee6df688cc58bd2cf29538c390392af5645f3f94a33ccd
fixed=40375442385edae3ab5b0d81652c5e5c906b589339d14e2eacd98df01c251039
api=d3152a2903e4ef456fd5112ff3387c8076d92baa9207e30e02f1ed56d1140cd8
python3.12 -IBS -Werror jointqueries1298/verify.py --pin "$old" check
python3.12 -IBS -Werror jointqueries1314/verify.py --pin "$fixed" check
python3.12 -IBS -Werror jointapi1312/driver.py --kit "$api" check
```

## Historical failure and rerun

On the census command only, the original report already contained a
`files` field for the input manifests. The final stdout formatter supplied
a second `files` argument for the output count. Python raised a TypeError
after the committed artifacts had been written. The corrected formatter
uses `output_files` for that count. No structural classifier, query,
weight, integer or API control changed. The original nonzero exit remains
a failed attempt even if its emitted files are byte-identical to the retry.

For an independent rerun, supply the five pinned original pattern files
under `QUERIES`, then run the corrected command from the restored root.

```bash
python3.12 -IBS -Werror jointqueries1314/verify.py --pin "$fixed" census "$QUERIES" "$NEW_CENSUS"
python3.12 -IBS -Werror jointqueries1314/verify.py --pin "$fixed" replay-census "$QUERIES" "$NEW_CENSUS" "$CENSUS_PIN"
```

Use the printed manifest digest as CENSUS_PIN. The older command can be
reproduced in its own fresh location by replacing both the script and its
corresponding pin. Keep its stderr and exit status. A live API reacquisition
additionally needs independently verified stock binaries as described in the
[collector instructions](api/README.md). That experiment uses a new local
synthetic snapshot. It does not access WDBench or time a histogram operator.
