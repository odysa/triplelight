# Merged path-reduction study

**Accepted.** The diagnostic had 72 matches in 72 assignments, with all 12 required admissions. The timed ledger contains 864 observed matches, 864 typed results and 0 unissued positions among 864 assignments.

## Main divided by all

The targets are the three requests selected for historically high cost. The controls are three prespecified shorter requests. A ratio above one favors all. The omission interval drops each of six blocks once.

| API | Pass | Target ratio | Target omission | Target blocks won | Control ratio | Control omission | Controls slower | Over 1.5× slower |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ids | cold | 39.552036 | 38.233477–41.137012 | 6/6 | 0.958634 | 0.948335–0.967467 | 13/18 | 4/18 |
| ids | repeat | 66.511264 | 65.880757–67.307171 | 6/6 | 1.079090 | 1.044696–1.113525 | 6/18 | 0/18 |
| http | cold | 34.313466 | 33.205593–35.355295 | 6/6 | 0.951050 | 0.927424–0.973172 | 12/18 | 2/18 |
| http | repeat | 65.802355 | 65.522303–66.039271 | 6/6 | 1.126242 | 1.095229–1.171904 | 4/18 | 0/18 |

## Each control under main versus all

Each row covers six matched block pairs. The last column gives the largest signed increase in nanoseconds. A negative maximum means every pair got faster.

| API | Pass | Control | Ratio | Slower | Over 1.5× slower | Largest change (ns) |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| ids | cold | multiple_bgps/677 | 0.970581 | 5/6 | 0/6 | +1510813 |
| ids | cold | paths/10 | 0.523069 | 6/6 | 4/6 | +4883141 |
| ids | cold | c2rpqs/117 | 1.036985 | 2/6 | 0/6 | +3121973 |
| ids | repeat | multiple_bgps/677 | 1.009903 | 3/6 | 0/6 | +738079 |
| ids | repeat | paths/10 | 2.235324 | 0/6 | 0/6 | -190617 |
| ids | repeat | c2rpqs/117 | 0.969654 | 3/6 | 0/6 | +392177 |
| http | cold | multiple_bgps/677 | 0.980075 | 3/6 | 0/6 | +6012849 |
| http | cold | paths/10 | 0.806542 | 4/6 | 2/6 | +6547948 |
| http | cold | c2rpqs/117 | 0.971195 | 5/6 | 0/6 | +5712021 |
| http | repeat | multiple_bgps/677 | 1.052586 | 2/6 | 0/6 | +250097 |
| http | repeat | paths/10 | 1.363714 | 1/6 | 0/6 | +40692 |
| http | repeat | c2rpqs/117 | 1.133249 | 1/6 | 0/6 | +496780 |

## Within-trial and build comparisons

Single-operator columns compare unset against that setting on its designated target. The other columns use the named three-case subset.

| API | Pass | Chain | Power | Group | Main/unset targets | Unset/all targets | Unset/all controls |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| ids | cold | 2643.567212 | 45.012781 | 16.888728 | 0.989741 | 39.962006 | 1.004938 |
| ids | repeat | 4195.818599 | 96.149190 | 21.180148 | 0.996461 | 66.747513 | 1.153401 |
| http | cold | 1251.699522 | 34.443358 | 15.352363 | 0.985451 | 34.820058 | 1.006678 |
| http | repeat | 3667.525241 | 86.841422 | 21.810455 | 0.990208 | 66.453070 | 1.133186 |

Across the 1,728 paired comparisons, 604 were slower, including 39 over 1.5× slower. These comparisons reuse observations. The regression table retains every loss on targets and controls, including all nonprimary arm pairs.
