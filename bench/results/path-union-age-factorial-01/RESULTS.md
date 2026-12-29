# Measured time changes by window

![Time and interaction by panel and window](interaction.svg)

## Repeated comparisons

The three values in each cell are W1, W2 and W3. Negative means less native time. Bold requires a change strictly beyond 2% with the same sign in all three windows. Classification uses exact integer products before rounding.

| Panel | Interface | Pass | N/E | N/J | N/M | J/E | M/E |
|---|---|---|---:|---:|---:|---:|---:|
| nested | Rust IDs | first | **-12.89 / -11.95 / -14.63** | -2.73 / +0.60 / +1.44 | **-20.75 / -9.63 / -8.33** | **-10.44 / -12.48 / -15.84** | +9.92 / -2.57 / -6.87 |
| nested | Rust IDs | repeat | **-13.95 / -14.82 / -13.73** | -2.68 / -1.32 / -7.28 | **-10.49 / -14.49 / -18.05** | **-11.58 / -13.68 / -6.96** | -3.86 / -0.39 / +5.26 |
| nested | HTTP | first | **-4.68 / -11.82 / -5.78** | +1.10 / -4.08 / -4.01 | **-9.57 / -11.29 / -8.15** | -5.71 / -8.07 / -1.85 | +5.41 / -0.59 / +2.58 |
| nested | HTTP | repeat | **-8.29 / -10.40 / -10.05** | +1.72 / -1.51 / +1.57 | **-10.49 / -10.90 / -8.21** | **-9.84 / -9.03 / -11.44** | +2.47 / +0.56 / -2.01 |
| ordinary | Rust IDs | first | -5.69 / -6.45 / -1.29 | -2.17 / -2.35 / +2.39 | -4.83 / -1.96 / +0.64 | **-3.60 / -4.20 / -3.59** | -0.90 / -4.58 / -1.91 |
| ordinary | Rust IDs | repeat | **-10.27 / -9.79 / -6.84** | -7.00 / -1.73 / -5.23 | **-11.36 / -5.30 / -4.75** | -3.51 / -8.20 / -1.70 | +1.24 / -4.74 / -2.19 |
| ordinary | HTTP | first | -5.58 / -2.82 / +5.75 | -6.79 / -1.62 / +0.25 | -3.52 / -1.72 / +0.78 | +1.30 / -1.21 / +5.48 | -2.13 / -1.11 / +4.93 |
| ordinary | HTTP | repeat | -7.63 / -1.51 / -2.08 | **-6.96 / -5.59 / -2.02** | -3.35 / -3.23 / -1.13 | -0.73 / +4.31 / -0.07 | -4.43 / +1.77 / -0.96 |

## Both main effects and the interaction

The prefix column combines J/E with N/M. Exhaustion combines M/E with N/J. Each uses a geometric mean. Interaction is NE/(JM), expressed as percent change from one. The same descriptive threshold applies.

| Panel | Interface | Pass | Prefix | Exhaustion | Interaction |
|---|---|---|---:|---:|---:|
| nested | Rust IDs | first | **-15.75 / -11.07 / -12.16** | +3.40 / -0.99 / -2.81 | -11.51 / +3.25 / +8.93 |
| nested | Rust IDs | repeat | **-11.04 / -14.08 / -12.68** | -3.27 / -0.85 / -1.21 | +1.23 / -0.94 / -11.91 |
| nested | HTTP | first | **-7.66 / -9.69 / -5.05** | +3.23 / -2.35 / -0.77 | **-4.10 / -3.51 / -6.42** |
| nested | HTTP | repeat | **-10.17 / -9.97 / -9.84** | +2.09 / -0.48 / -0.24 | -0.73 / -2.06 / +3.65 |
| ordinary | Rust IDs | first | -4.22 / -3.08 / -1.50 | -1.54 / -3.47 / +0.21 | -1.28 / +2.33 / +4.39 |
| ordinary | Rust IDs | repeat | **-7.52 / -6.76 / -3.24** | **-2.97 / -3.25 / -3.72** | -8.14 / +3.16 / -3.11 |
| ordinary | HTTP | first | -1.14 / -1.47 / +3.11 | -4.49 / -1.37 / +2.56 | -4.76 / -0.52 / -4.46 |
| ordinary | HTTP | repeat | -2.05 / +0.47 / -0.60 | -5.70 / -1.98 / -1.49 | -2.64 / -7.23 / -1.07 |

## N/E sensitivity and losses

Each omission drops both blocks of one mirror pair. The range shows the minimum and maximum time change among those omissions. The worst case is the largest candidate-time ratio, which can be below one when every case is faster.

| Window | Panel | Interface | Pass | Change | Omit one pair | Slower blocks | Slower cases | Worst | Change |
|---|---|---|---|---:|---:|---:|---:|---|---:|
| W1 | nested | Rust IDs | first | -12.89% | -14.16% to -11.50% | 0/10 | 1/18 | `reverse` | +3.94% |
| W1 | nested | Rust IDs | repeat | -13.95% | -15.02% to -11.93% | 0/10 | 1/18 | `reverse_swapped` | +14.19% |
| W1 | nested | HTTP | first | -4.68% | -6.25% to -3.63% | 3/10 | 6/18 | `nested0032` | +18.07% |
| W1 | nested | HTTP | repeat | -8.29% | -9.45% to -7.49% | 2/10 | 3/18 | `reverse_swapped` | +22.09% |
| W1 | ordinary | Rust IDs | first | -5.69% | -6.69% to -4.51% | 1/12 | 3/11 | `no_candidates` | +16.07% |
| W1 | ordinary | Rust IDs | repeat | -10.27% | -11.52% to -9.60% | 0/12 | 4/11 | `swapped` | +16.46% |
| W1 | ordinary | HTTP | first | -5.58% | -7.11% to -4.41% | 4/12 | 3/11 | `base` | +16.98% |
| W1 | ordinary | HTTP | repeat | -7.63% | -10.50% to -3.52% | 3/12 | 2/11 | `acyclic` | +10.42% |
| W2 | nested | Rust IDs | first | -11.95% | -13.88% to -10.73% | 0/10 | 3/18 | `closed` | +6.87% |
| W2 | nested | Rust IDs | repeat | -14.82% | -17.04% to -13.17% | 0/10 | 0/18 | `nested0032_swapped` | -0.68% |
| W2 | nested | HTTP | first | -11.82% | -12.98% to -10.90% | 0/10 | 2/18 | `reverse` | +6.67% |
| W2 | nested | HTTP | repeat | -10.40% | -11.20% to -9.96% | 0/10 | 0/18 | `reverse` | -0.26% |
| W2 | ordinary | Rust IDs | first | -6.45% | -6.89% to -5.75% | 0/12 | 3/11 | `blank_mixed` | +12.66% |
| W2 | ordinary | Rust IDs | repeat | -9.79% | -11.12% to -7.83% | 1/12 | 4/11 | `swapped` | +22.43% |
| W2 | ordinary | HTTP | first | -2.82% | -4.34% to -2.03% | 2/12 | 2/11 | `dense` | +2.31% |
| W2 | ordinary | HTTP | repeat | -1.51% | -2.80% to -0.10% | 5/12 | 3/11 | `acyclic` | +1.79% |
| W3 | nested | Rust IDs | first | -14.63% | -15.63% to -13.74% | 0/10 | 0/18 | `reverse` | -3.72% |
| W3 | nested | Rust IDs | repeat | -13.73% | -16.60% to -12.13% | 0/10 | 2/18 | `reverse` | +3.56% |
| W3 | nested | HTTP | first | -5.78% | -7.28% to -4.42% | 1/10 | 3/18 | `nested0032_swapped` | +18.81% |
| W3 | nested | HTTP | repeat | -10.05% | -11.83% to -8.17% | 1/10 | 3/18 | `reverse` | +6.94% |
| W3 | ordinary | Rust IDs | first | -1.29% | -6.99% to +0.96% | 2/12 | 4/11 | `no_candidates` | +46.40% |
| W3 | ordinary | Rust IDs | repeat | -6.84% | -7.83% to -5.89% | 3/12 | 3/11 | `no_candidates` | +32.03% |
| W3 | ordinary | HTTP | first | +5.75% | +3.79% to +8.68% | 7/12 | 7/11 | `skew` | +33.31% |
| W3 | ordinary | HTTP | repeat | -2.08% | -8.08% to +1.73% | 5/12 | 2/11 | `mixed` | +14.77% |

## Background activity

These are CPU percentages immediately before and after each session. 100% represents one core. The snapshots do not measure contention within each block.

| Window | fseventsd | WindowServer | 27 busiest processes |
|---|---:|---:|---:|
| W1 | 175.1 → 100.4 | 73.2 → 79.8 | 342.4 → 242 |
| W2 | 170.0 → 100.0 | 73.8 → 78.9 | 314.1 → 232.4 |
| W3 | 100.0 → 105.2 | 71.2 → 76.1 | 223.1 → 245.2 |
