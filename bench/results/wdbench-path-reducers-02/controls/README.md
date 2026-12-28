# Cold paths/10 on the merged six-case panel

**The paths/10 penalty persists within build #766 and concentrates after costly earlier requests.** On the first pass, enabling `all` in that build added 2.715 ms on average for embedded IDs and 2.193 ms for HTTP. The corresponding changes between the two builds with the flag absent were +0.285 and +0.311 ms. A binary-layout explanation alone cannot account for the within-build observations. The evidence supports investigating differences in preceding work. It cannot establish cache residency, a direct execution cost of the flag, or a specific compiler or layout mechanism.

The aggregate of the three controls behaves differently. The build comparison accounts arithmetically for the small **aggregate** cold loss, while the within-build improvements on the two other controls offset the paths/10 penalty. Keep the individual losses in view.

[Prospective crossover](CROSSOVER.md) freezes a new, unrun test at a fixed query position. [Block observations](tables/paths10.tsv) retain chronological order. [All contrasts](tables/summary.tsv) include the single-operator arms.

## Scope and matching

The sealed parent manifest digest is `a88c63201df729e9ef3bf7250e761466501f445c5918a6ee7edf6fee21f73e6d`. All 18 files matched. The 72 diagnostic calls and 864 timing calls were accepted. Twelve target admissions appeared in the diagnostic, with **zero events on the three controls**. Timed requests were untraced. This review checks the public projection, including its answer grades, without consulting the original store, binaries or responses.

Each contrast has **six matched blocks per API and pass**. Match one case across two fresh sessions at the same query position and with the same preceding case labels. Within a session, both passes use the same worker. The six label orders vary across blocks. The APIs reverse the planned orders and share one boot. No call, block, order stratum or contrast is counted as an independent project or additional replicate.

- M is main, merged #765. U is unset, merged #766. Both omit the flag. A is `all` on #766. W, C and G are `power`, `chain` and `group` on #766.
- Ratios are geometric means of **baseline divided by candidate** native durations. Above one favors the candidate. For the three controls together, sum those three durations inside each arm and block before dividing. Signed differences are arithmetic means of candidate minus baseline. Positive means slower.
- For each block, M/A = (M/U) × (U/A) and A − M = (U − M) + (A − U). These identities carry through to geometric ratios and arithmetic differences respectively. They are accounting identities. They do not identify causal shares.
- The first pass follows verified store-page eviction before the session. Startup and earlier queries can warm it. Repeat follows the full first pass. Embedded IDs end after ID visitation. HTTP ends at the last response byte. Surrounding wall time and worker CPU charge are separate clocks.

## All controls

Each cell gives the ratio and the number of candidate losses out of six. The last column gives mean A − M in milliseconds. The comparisons reuse the same observations.

| API | Pass | Case | M/A · losses | M/U · losses | U/A · losses | A − M ms |
|---|---|---|---:|---:|---:|---:|
| ids | cold | multiple_bgps/677 | 0.9706 · 5 | 0.8375 · 6 | 1.1589 · 1 | +0.336 |
| ids | cold | paths/10 | 0.5231 · 6 | 0.9437 · 4 | 0.5543 · 5 | +3.000 |
| ids | cold | c2rpqs/117 | 1.0370 · 2 | 0.9896 · 3 | 1.0479 · 3 | −1.239 |
| ids | repeat | multiple_bgps/677 | 1.0099 · 3 | 0.8970 · 5 | 1.1259 · 3 | +0.016 |
| ids | repeat | paths/10 | 2.2353 · 0 | 1.1097 · 0 | 2.0144 · 0 | −0.386 |
| ids | repeat | c2rpqs/117 | 0.9697 · 3 | 0.9290 · 4 | 1.0438 · 1 | +0.054 |
| http | cold | multiple_bgps/677 | 0.9801 · 3 | 0.9083 · 5 | 1.0790 · 1 | +0.809 |
| http | cold | paths/10 | 0.8065 · 4 | 0.9758 · 3 | 0.8266 · 4 | +2.505 |
| http | cold | c2rpqs/117 | 0.9712 · 5 | 0.9558 · 4 | 1.0161 · 2 | +1.649 |
| http | repeat | multiple_bgps/677 | 1.0526 · 2 | 0.9827 · 5 | 1.0711 · 2 | −0.216 |
| http | repeat | paths/10 | 1.3637 · 1 | 0.9442 · 4 | 1.4444 · 1 | −0.389 |
| http | repeat | c2rpqs/117 | 1.1332 · 1 | 1.0391 · 3 | 1.0906 · 1 | −0.334 |

| Three-control sum | M/A | M/U | U/A | U − M ms | A − U ms | A − M ms |
|---|---:|---:|---:|---:|---:|---:|
| ids cold | 0.9586 | 0.9539 | 1.0049 | +2.312 | −0.216 | +2.096 |
| ids repeat | 1.0791 | 0.9356 | 1.1534 | +0.320 | −0.637 | −0.316 |
| http cold | 0.9510 | 0.9447 | 1.0067 | +5.684 | −0.722 | +4.962 |
| http repeat | 1.1262 | 0.9939 | 1.1332 | +0.041 | −0.980 | −0.939 |

Rounding can affect sums. On cold multiple_bgps/677 the M/U build comparison loses 6/6 IDs and 5/6 HTTP. U/A improves 5/6 in each API. On cold c2rpqs/117 U/A is mixed. A universal cold improvement would misrepresent both controls.

A exceeded 1.5 times M on four cold IDs and two cold HTTP requests, **all paths/10**. A exceeded 1.5 times U on four cold IDs and one cold HTTP, also all paths/10. No M/U control crossed that threshold. Across all twelve reused arm comparisons, 404 of 864 matched control pairs were slower and 38 exceeded 1.5 times baseline. Of those 38, 32 were cold paths/10. Six other losses over the threshold remain in [pairs](tables/pairs.tsv), including repeat results. The parent packet also has one such comparison on a target.

## Where paths/10 slows

Within #766, the first two positions had no costly target before paths/10. Every later position had at least one. Only one block per API issued paths/10 as the very first request. A preceding P (c2rpqs/222) occurred exactly in positions 4, 5 and 6. Position 3 had only C (paths/216) and G (paths/213) before the probe. Thus earlier-target presence, query position and precise history cannot be independently estimated here.

| API | Prior target | Blocks | U first / A first | U mean ms | A mean ms | U/A | A losses | A > 1.5 U |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| ids | none | 2 | 1 / 1 | 8.262 | 8.167 | 1.0147 | 1 | 0 |
| ids | at least one | 4 | 2 / 2 | 3.140 | 7.260 | 0.4097 | 4 | 4 |
| http | none | 2 | 1 / 1 | 16.282 | 14.635 | 1.1124 | 0 | 0 |
| http | at least one | 4 | 2 / 2 | 10.555 | 14.669 | 0.7125 | 4 | 1 |

The absolute gap widened by 4.215 ms on IDs and 5.761 ms on HTTP across those two strata. In the four later blocks the mean native time of **all preceding requests** was 102.313 s under U and 2.752 s under A for IDs, and 102.877 s versus 3.130 s for HTTP. Much of the relative penalty comes from a shorter subsequent probe under U. No targeted page-residency or fault measurements are available.

The power-only comparison gives a more specific lead. Before P, U/W was 1.0885 on IDs and 0.9928 on HTTP. After P it was 0.4574 and 0.7564. Each group contains **three blocks** per API. W lost all three after P in both APIs. U/A also fell below one after just C and G, to 0.5965 and 0.8849 in one block each. These observations do not isolate a single operator.

On repeat U/A rose to 2.0144 on IDs and 1.4444 on HTTP. Five cold losses became wins on IDs. Three became wins on HTTP, where one repeat loss of 3,383 ns remained. The within-block relative cost of A versus U was lower on repeat in each of the six blocks per API. Prior requests, pass and worker state change together.

## Order and clocks

Every arm occupies each of the six session positions once in its API. For each comparison the baseline ran earlier in three blocks and later in three. These are small splits. Dropping one block at a time gives six descriptive estimates.

| Cold paths/10 | Ratio | Baseline earlier | Candidate earlier | Omit-one range | Wall ratio | CPU ratio |
|---|---:|---:|---:|---:|---:|---:|
| ids M/A | 0.5231 | 0.4986 | 0.5488 | 0.4635–0.5859 | 0.7560 | 0.8219 |
| ids U/A | 0.5543 | 0.5613 | 0.5474 | 0.4836–0.6297 | 0.8276 | 0.8930 |
| http M/A | 0.8065 | 0.8072 | 0.8059 | 0.7512–0.8629 | 0.8079 | 0.9319 |
| http U/A | 0.8266 | 0.8232 | 0.8299 | 0.7764–0.8841 | 0.8289 | 0.9877 |

The direction persists under both relative orders and every single-block omission. For U/A the relative increase after any costly target versus none also appears in both order strata. Each stratum has just one early case and two later cases. This weakens a simple first-versus-second explanation. Session history and order interactions remain plausible.

The [order sensitivity](tables/order.tsv) tracks the actual preceding API and arm across block boundaries, with a gate marker at timing start. Under a multiplicative nuisance model with maximum factor ratio c, w unmatched exposures permit a shift by c raised to w/6 in either direction. The joint category combines position in the twelve-session block and preceding session. With c = 1.25 the U/A interval is 0.4434–0.6929 on IDs and 0.6613–1.0332 on HTTP. HTTP can reach parity under this hypothetical cap. The cap is an assumption. These are sensitivity bounds without confidence coverage.

## Reproduction

Use Python 3.12 and only the sealed public packet. The default input is `../records` relative to the scripts. An optional last argument to `analyse.py` or `freeze.py check` selects a relocated copy. Use a new output name for replay. All operation is offline.

```sh
umask 077
shasum -a 256 -c SHA256SUMS
nice -n 18 python3.12 -IBS -Werror analyse.py check
diff -qr tables check
nice -n 18 python3.12 -IBS -Werror freeze.py check frozen
nice -n 18 python3.12 -IBS -Werror score.py --self-test
```

The reader verifies the original schedule, recorded outcome fields and public digests before pairing. It reconciles all 192 short-control and three-control summaries, including losses, ties, threshold counts and omission and relative-order splits, and every positive control delta against the parent tables. No parent code is executed. [Crossover instructions](CROSSOVER.md) describe registration and scoring.

| Table | Contents |
|---|---|
| observations.tsv | 432 control calls, exact within-process prefix, session predecessor and clocks |
| pairs.tsv | 864 matched control contrasts, all signed deltas and strict thresholds |
| summary.tsv | 192 six-block summaries, including the three-control sum |
| decomposition.tsv | Matched M/A, M/U and U/A accounting |
| paths10.tsv | Chronological cold and repeat observations, earlier native work and peak charges for each arm |
| history.tsv | First-pass strata, means, support and relative-order counts |
| interaction.tsv | Descriptive changes in the candidate penalty between history strata and by order |
| switch.tsv | Paired cold and repeat outcomes in the same sessions |
| order.tsv | Multiplicative order and predecessor sensitivity |
| budget_proxy.tsv | Historical costs reweighted to the proposed crossover |

Query-order codes are C for paths/216, P for c2rpqs/222, G for paths/213, B for multiple_bgps/677, X for paths/10 and R for c2rpqs/117. A dash denotes no prefix or no observed blocks. NA denotes unavailable support. Session peak charges include file pages and give no allocation or page-residency breakdown.
