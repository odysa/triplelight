# Two longer sampling intervals save 96 MB and increase lookup work

A single numeric representation can recover **PSO and POS in 4,718,697,808 bytes** on the WDBench derived-55-v1 snapshot. That is 3.764214 bytes per triple for 1,253,567,798 triples. This is the exact length of a **streamed reconstruction**. The experiment wrote two replacement frames and hashed the resulting whole-image byte stream. It did not persist a second complete image.

The improvement over the [physical coarse archive](../incidence-coarse-01/README.md) is 96,242,120 bytes, or 2.00%. It comes from removing intermediate samples in two predicates without changing a single edge residual. In return, **184 of 192** matched probes requested more bytes. Eight tied and none improved. Keep this setting experimental.

[Historical receipt](evidence/finished.json) · [Original design](evidence/design.json) · [Retry registration](evidence/registration.json) · [Probe costs](costs.tsv) · [Reproduction](REPRODUCE.md)

## What fits below one order?

| Numeric representation | Bytes | Scope |
|---|---:|---|
| V5 PSO + POS | 10,418,465,663 | Two physical indexes |
| V5 POS | 4,723,253,938 | One physical index |
| A, original coarse | 4,814,939,928 | One physical file read in both orders |
| B, two longer strides | 4,718,697,808 | Exact virtual file with both orders checked by substitution |

B is 54.71% smaller than the [two V5 indexes](../incidence-extents-01/all.json) together. Its margin below POS alone is only **4,556,130 bytes (0.09646%)**. One order alone provides different access coverage. The comparison counts numeric data and its on-file navigation, excluding the common dictionary, role maps, extra routing or authentication, caches and build workspace. This margin could disappear with additional metadata. The comparison establishes no general dominance or equivalence of query service.

The two changes were chosen after examining A to cross the POS threshold. The plan and probes were fixed before acquisition on B. The original planner's conservative histogram budget would still allow 4,918,029,072 bytes after these changes. The smaller number depends on this snapshot's actual encoded histograms.

## What changed?

Only two of 8,604 predicates change. Both use local inverse slots (I) with PSO blocks of 2¹⁸ rows. Predicate numbers are zero-based directory positions. R is the number of object labels between samples.

| Predicate | Rows | Labels | Blocks | R in A → B | Frame bytes A | Frame bytes B |
|---|---:|---:|---:|---:|---:|---:|
| 998 | 134,668,904 | 23,208,788 | 514 | 1,024 → 4,096 | 598,099,264 | 577,212,976 |
| 1749 | 252,406,041 | 19,212,198 | 963 | 512 → 4,096 | 1,063,862,688 | 988,506,856 |

### Why removing samples preserves both orders

For one object label x, write Cₓ(j) for the number of its occurrences before block j. The [coarse histogram](../incidence-coarse-source-01/METHODS.md) recovers Cₓ(j) and Cₓ(j+1) from either a sorted list of occupied block ordinals with repetitions or interior cumulative counts. Their difference is the number of slots for x in block j. The block's residual positions are sorted by label, then by local slot.

For a POS occurrence k of x, its block is the unique j with Cₓ(j) ≤ k < Cₓ(j+1). The occurrence's offset in the residual block equals the sum of preceding labels' counts plus k−Cₓ(j). The residual returns its PSO slot. In the other direction, find the PSO slot in that block's residuals. Accumulating label counts until the first exclusive end beyond the position returns x. Equal consecutive cuts represent empty groups and must be skipped. Neither mapping depends on R.

A sample at boundary rR stores the histogram bit offset and, for each block, the sum for labels strictly below rR. When the stride increases from R to kR, boundary r in B equals boundary kr in A. The histogram and residuals stay fixed. Keep every kth offset and corresponding **entire** block-count tuple, then repack those tuples across word boundaries. Walk the intervening label counts at query time. The [independent projection](splice.py) performs exactly this operation and compares every resulting frame byte to the native encoding.

With g labels, q blocks and b local slot bits, there are m = floor((g−1)/R) interior samples. Their offsets occupy 8m bytes. Their tuples occupy 8 ceil((b+1)qm/64) bytes. Round once for the entire tuple plane. The two changes save 20,886,288 and 75,355,832 bytes respectively.

## Reconstruction and verification

~~~text
Original SEG ── native pack ── two selected frames ── native audit ── PSO and POS
                                    │
Original A ── keep every kth sample ┴─ exact byte comparison
            ├─ unchanged 8,602 frame bodies
            └─ two replacements + regenerated directory → SHA-256 of virtual B
~~~

The retained two-frame archive occupies 1,565,719,928 bytes, including a local 96-byte directory. The isolated retry re-encoded and independently reopened each frame with its own 64-byte directory. Both bodies matched the earlier pair byte for byte. The full virtual file replaces those local directories with one recomputed 275,360-byte directory and footer. All offsets after a smaller frame are rebased.

| Contribution to B | Bytes |
|---|---:|
| 8,602 unchanged frame bodies | 3,152,702,616 |
| Two replacement bodies | 1,565,719,832 |
| Full directory and footer | 275,360 |
| **Virtual image** | **4,718,697,808** |

The native auditor emitted **387,074,945 triples per order** from fresh files. It has no SEG input or reference digest table. The supervisor checked framing, exact lengths, each predicate's two hashes against the [independent ordered references](../incidence-reversible-01/evidence/digests.tsv), and concatenated the actual selected triple bytes separately per order. The remaining 866,492,853 rows per order inherit equality from byte-identical bodies in the [verified A image](../incidence-coarse-01/evidence/verified.json). Decoding is frame-local and the predicate order is unchanged. Concatenation therefore preserves both full orders.

The verifier substitutes the newly observed hashes into the per-predicate ledger and compares all 8,604 rows to the original table. Its table digest is distinct from a digest over triple bytes. A fresh full PSO or POS readback of B was not performed. The SHA-256 over the **numeric image bytes** of virtual B, including its rebuilt directory, is `a078346c3d73071507556a97d54fd08f3080e49813508d31e67ba828d86dfbaa`.

## Navigation cost

Each cell contains 24 paired probes. The table reports the ratio of requested byte sums, B divided by A, and the count of individual increases. All 192 answer digests agreed.

| Predicate | Probe | A bytes | B bytes | Ratio | B larger |
|---|---|---:|---:|---:|---:|
| 998 | PSO ordinal | 13,996,027 | 14,473,929 | 1.03× | 24 |
| 998 | POS ordinal | 152,303 | 541,989 | 3.56× | 22 |
| 998 | Select | 128,163 | 487,216 | 3.80× | 22 |
| 998 | Rank | 124,677 | 473,632 | 3.80× | 21 |
| 1749 | PSO ordinal | 14,283,278 | 15,852,422 | 1.11× | 24 |
| 1749 | POS ordinal | 178,328 | 1,230,019 | 6.90× | 24 |
| 1749 | Select | 111,010 | 841,530 | 7.58× | 24 |
| 1749 | Rank | 108,350 | 824,900 | 7.61× | 23 |

PSO dominates the pooled byte sum because the [reference reader](../incidence-coarse-source-01/core/access/access.py) fetches a full local residual block. For rank and select the larger histogram group dominates instead. Across the panel logical requested bytes rose from 29,082,136 to 34,725,637, calls from 10,216 to 28,812 and the sum of distinct 4 KiB pages per probe at image alignment from 10,771 to 11,983. Two probes touched fewer pages at this alignment. With each frame rebased to zero, no probe touched fewer pages.

The [schedule](probes.py) uses eight boundary cases and sixteen deterministic draws in each stratum. It probes these two selected frames only. Every probe begins with its extent known, charges headers and axis reads, and counts repeated requests. It excludes directory lookup. Its [raw ledger](evidence/full.jsonl) records ordinal inputs, answer hashes, calls, bytes by region and two page alignments. [Costs](costs.tsv) include separate nearest-rank p50, p95, maxima and paired B−A differences. The panel estimates neither a workload distribution nor physical I/O, CPU cost or latency. In particular, do not pool it with a panel that also charges for directory lookups.

## The original run failed its memory gate

The [first acquisition](evidence/failed.json) produced the pair and completed the checks but exceeded its exclusive 2,500,000,000-byte memory gate. Its conservative parent-plus-child high-water sum was 3,178,790,912 bytes. The child field alone was 3,010,740,224 bytes. No per-command peak was collected for this run, so neither the responsible phase nor allocator behavior is known.

The [separate retry](evidence/registration.json) used fresh serial encoder and auditor processes for each frame. It retained the same gate and also checked every direct child's peak. The largest child was the audit of 1749 at 2,001,403,904 bytes. Adding the 183,549,952-byte parent peak gives **2,184,953,856 bytes**. The gate sums high-water marks that can occur at different times. This success applies to the split protocol. It does not erase the original failure.

The largest sampled retry workspace was 998,686,720 bytes. That incremental figure excludes the submitted SEG, A and the retained pair. Including the pair and the largest transient file alone requires 2,554,226,848 bytes. Samples cannot capture every compiler or filesystem allocation. Neither run establishes ingestion throughput, SPARQL correctness, HTTP or embedded performance.
