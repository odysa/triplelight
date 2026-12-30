# Adding a joint-degree table to HDT ingestion

All four assigned builds completed. The control A consumed the approved HDT over the pipe and emitted the dictionary and TLCRS001. The fused writer B also emitted TLJDM001. Both B runs produced the same table and diagnostic rows. In both arms every byte commitment for the dictionary and the numeric relation matched the historical controls. The experiment used 1,253,567,798 triples and 8,604 predicate frames.

| Pair in control / fused order | A seconds | B seconds | B minus A seconds | B / A |
|---|---:|---:|---:|---:|
| 0-A / 1-B | 654.781208 | 660.674787 | +5.893579 | 1.009001 |
| 3-A / 2-B | 651.770120 | 659.940637 | +8.170517 | 1.012536 |
| Mean over the two runs | 653.275664 | 660.307712 | +7.032048 | 1.010764 |

A ratio above one is a slowdown. The final ratio divides the two mean wall times. Construction includes the feeder, importer, writer, flushes and monitor. Post-run authentication and reclamation are separate. ABBA balances an additive linear slot drift. Curvature, carryover, file-cache state and unrelated host activity remain possible. There are two paired observations. They describe this run and cannot establish a population effect.

The logical products require **7,901,117,180 bytes** for A and **7,953,677,096 bytes** for B. The increment is 52,559,916 bytes (0.6652% of the control). These sizes exclude the source HDT, map receipt, diagnostic and temporary space. The original payloads were removed after admission.

B recorded 3,276,390 occupied cells. Reconstructing a pivot row from known column masses or resolving a single-column frame avoided 777,864,006 explicit degree-pair lookups and left 475,703,792 lookups. All input triples still pass through the writer. The counter describes the additional histogram computation. It cannot estimate physical I/O.

## Evidence

* [Each assignment](phases.tsv), [worker resources](processes.tsv) and [sampled peaks](storage.tsv) retain chronological order. Importer and producer overlap. The preflight clock is nested in the code handoff.
* [Signed differences](crossed.tsv) include both directions. [Linear fit and residuals](residuals.tsv) retain the exact scaled integers for all four slots. The [method](../incidence-joint-intake-source-01/METHODS.md) gives the equations and limits.
* [Frame accounting](incidence.tsv) groups both treatments' identical [diagnostic file](stats.tsv.gz). The [receipt projection](records.json) and original numeric traces reconstruct the closed commitment. [Summary](summary.json) includes all source and build anchors. The [failed development builds](../incidence-joint-intake-source-01/history/attempts.json) precede the campaign.
* Compare the [earlier numeric verification](../incidence-coarse-01/README.md), [original pipe experiment](../incidence-intake-01/README.md) and [source and replay instructions](../incidence-joint-intake-source-01/README.md). Those experiments had different questions. No prior timing is used as a control here.

## Verify

Use a trusted SHA-256 of this directory's SHA256SUMS as PPIN. Run from the source sibling with CPython 3.12 or 3.14.

~~~sh
python3.12 -IBS -Werror release.py --pin ee5138a2e995ad41cc0dd54d38431bef682971333adfcf3a1f16e52a7c2f740c replay ../incidence-joint-intake-01 "$PPIN"
~~~

The private plan commitment is `757022565be2e3c6b7718129c321d77c6502d33d671fed581fd911a786cb298e` and the private close commitment is `f05e5159a4ceef32a50e7d36aca3cd76b69b13e1b346af8f0acf42cad8ff0ce9`. Independently retain both. Public replay reconstructs the exact private close bytes and repeats the sample, work and summary checks. Host paths and inode data stay private. An optional independently held TLJDM001 supports a fresh cell and pivot audit. Authenticating the removed files again requires another build.
