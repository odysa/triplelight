# Probe experiments on positive paths

Each study compares its candidate with E on one host. All times here use the registered native clock. Ratios above one favor the candidate. Positive changes mean longer times. Case, request and block losses use different denominators. See the [methods](README.md).

![Paired time changes and slower cases](overview.svg)

## Paired timings

| Candidate | Panel | Interface | Pass | E/candidate | Change | Case losses | Request losses | Block losses |
|---|---|---|---|---:|---:|---:|---:|---:|
| J | nested | Rust IDs | first | 1.1455× | -12.70% | 3/18 | 35/144 | 0/8 |
| J | nested | Rust IDs | repeat | 1.1324× | -11.69% | 4/18 | 37/144 | 0/8 |
| J | nested | HTTP | first | 1.0922× | -8.45% | 5/18 | 52/144 | 0/8 |
| J | nested | HTTP | repeat | 1.0977× | -8.90% | 4/18 | 34/144 | 0/8 |
| J | ordinary | Rust IDs | first | 1.0498× | -4.74% | 1/11 | 43/88 | 0/8 |
| J | ordinary | Rust IDs | repeat | 1.0614× | -5.78% | 5/11 | 36/88 | 1/8 |
| J | ordinary | HTTP | first | 1.1634× | -14.05% | 3/11 | 31/88 | 0/8 |
| J | ordinary | HTTP | repeat | 0.9640× | +3.74% | 7/11 | 49/88 | 6/8 |
| M3 | nested | Rust IDs | first | 1.0824× | -7.62% | 5/18 | 47/144 | 3/8 |
| M3 | nested | Rust IDs | repeat | 1.0480× | -4.58% | 9/18 | 77/144 | 2/8 |
| M3 | nested | HTTP | first | 1.0079× | -0.79% | 10/18 | 80/144 | 3/8 |
| M3 | nested | HTTP | repeat | 0.9472× | +5.57% | 10/18 | 78/144 | 5/8 |
| M3 | ordinary | Rust IDs | first | 1.0071× | -0.71% | 5/11 | 44/88 | 3/8 |
| M3 | ordinary | Rust IDs | repeat | 1.0551× | -5.22% | 4/11 | 35/88 | 2/8 |
| M3 | ordinary | HTTP | first | 0.9992× | +0.08% | 5/11 | 43/88 | 6/8 |
| M3 | ordinary | HTTP | repeat | 0.9882× | +1.19% | 5/11 | 38/88 | 3/8 |

## Ordinary controls

U and W disable the selector in the E and candidate builds respectively. U/E and W/candidate compare disabled with enabled within the same binary. U/W measures disabled drift across binaries. It cannot correct for background load or build effects.

| Candidate | Interface | Pass | U/E | W/candidate | U/W | W time change vs U |
|---|---|---|---:|---:|---:|---:|
| J | Rust IDs | first | 6.6497× | 7.0438× | 0.9910× | +0.91% |
| J | Rust IDs | repeat | 7.5864× | 8.0658× | 0.9983× | +0.17% |
| J | HTTP | first | 2.2204× | 2.6749× | 0.9657× | +3.55% |
| J | HTTP | repeat | 2.6924× | 2.6784× | 0.9690× | +3.19% |
| M3 | Rust IDs | first | 6.6391× | 6.6877× | 0.9998× | +0.02% |
| M3 | Rust IDs | repeat | 7.4501× | 7.9005× | 0.9949× | +0.51% |
| M3 | HTTP | first | 2.4874× | 2.5319× | 0.9816× | +1.87% |
| M3 | HTTP | repeat | 2.6800× | 2.7706× | 0.9559× | +4.62% |

## Mechanism checks

One diagnostic pass per interface. Both interfaces returned identical marker counts. Reduced counts refer to peak bucket traversal for J and edge seeks for M3. A peak of zero can occur in E too. Each edge total includes every matched direct pair, including untimed cases.

| Candidate | Panel | Direct pairs | Reduced | Zero candidate peaks | Max peak E | Max peak candidate | E edge seeks | Candidate edge seeks |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| J | nested | 42 | 42 | 36 | 64 | 63 | 37,095 | 37,095 |
| J | ordinary | 19 | 16 | 19 | 28 | 0 | 16,029 | 16,029 |
| J | stress | 5 | 5 | 5 | 64 | 0 | 2,730,407 | 2,730,407 |
| M3 | nested | 42 | 40 | 0 | 64 | 64 | 37,095 | 26,995 |
| M3 | ordinary | 19 | 13 | 3 | 28 | 28 | 16,029 | 12,872 |
| M3 | stress | 5 | 4 | 0 | 64 | 64 | 2,730,407 | 1,892,553 |

## Which cases moved the totals?

These descriptive differences sum the eight native measurements per case in nanoseconds, candidate minus E. Extreme contributions use differences of sums. The registered paired ratios use geometric means and can disagree in sign.

| Candidate | Panel | Interface | Pass | Net ns | Largest increase | Δ ns | Largest decrease | Δ ns |
|---|---|---|---|---:|---|---:|---|---:|
| J | nested | Rust IDs | first | -26,965,996 | `closed_swapped` | +287,165 | `nested1024` | -10,761,623 |
| J | nested | Rust IDs | repeat | -22,774,124 | `reverse_swapped` | +233,959 | `nested1024` | -8,375,085 |
| J | nested | HTTP | first | -25,513,712 | `reverse_swapped` | +341,501 | `nested1024_swapped` | -8,305,627 |
| J | nested | HTTP | repeat | -24,557,630 | `closed_swapped` | +424,917 | `nested1024` | -6,430,500 |
| J | ordinary | Rust IDs | first | -693,828 | `swapped` | +57,335 | `mixed_reverse` | -226,832 |
| J | ordinary | Rust IDs | repeat | -699,041 | `eight` | +89,792 | `dense` | -278,289 |
| J | ordinary | HTTP | first | -10,248,248 | `skew` | +681,249 | `mixed` | -6,795,751 |
| J | ordinary | HTTP | repeat | +2,318,051 | `mixed_reverse` | +2,729,627 | `eight` | -1,150,128 |
| M3 | nested | Rust IDs | first | -21,812,290 | `cut09` | +2,441,334 | `nested1024_swapped` | -7,662,792 |
| M3 | nested | Rust IDs | repeat | -9,861,037 | `closed` | +2,289,167 | `nested1024_swapped` | -6,034,919 |
| M3 | nested | HTTP | first | -1,577,121 | `nested1024` | +1,913,750 | `nested0512_swapped` | -2,005,917 |
| M3 | nested | HTTP | repeat | +18,031,496 | `nested1024_swapped` | +11,614,001 | `gapped_swapped` | -759,043 |
| M3 | ordinary | Rust IDs | first | -94,666 | `blank_mixed` | +116,292 | `mixed` | -302,870 |
| M3 | ordinary | Rust IDs | repeat | -629,372 | `base` | +141,333 | `mixed_reverse` | -230,793 |
| M3 | ordinary | HTTP | first | -174,202 | `duplicate` | +349,376 | `acyclic` | -499,081 |
| M3 | ordinary | HTTP | repeat | +761,709 | `no_candidates` | +1,026,374 | `mixed_reverse` | -410,792 |
