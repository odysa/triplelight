# First six Q3 requests

Elapsed milliseconds average two processes per arm. The four ratios are geometric means of two within-block ratios. Parentheses list each block in which the denominator took longer. S is stock, O the changed binary with its selector absent, J forced projection and A adaptive.

| Scale | API | Start | S ms | O ms | J ms | A ms | S/A | O/A | J/A | S/O |
|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | Rust IDs | fresh | 144.29 | 127.62 | 154.50 | 132.77 | 1.0807 (3) | 0.9612 (1,3) | 1.1635 | 1.1243 (3) |
| 1 | Rust IDs | reopen | 126.90 | 127.60 | 156.46 | 131.26 | 0.9668 (2,4) | 0.9714 (2,4) | 1.1921 | 0.9953 (2) |
| 1 | HTTP | fresh | 130.93 | 136.08 | 213.33 | 148.10 | 0.8879 (1,3) | 0.9229 (3) | 1.3978 | 0.9620 (1,3) |
| 1 | HTTP | reopen | 132.85 | 130.90 | 169.93 | 131.20 | 1.0134 (4) | 0.9985 (4) | 1.2962 | 1.0150 |
| 11 | Rust IDs | fresh | 7,759.73 | 7,911.50 | 2,336.76 | 2,373.70 | 3.2678 | 3.3338 | 0.9832 (3) | 0.9802 (3) |
| 11 | Rust IDs | reopen | 7,620.28 | 7,614.00 | 2,287.75 | 2,098.45 | 3.6350 | 3.6320 | 1.0799 (4) | 1.0008 (4) |
| 11 | HTTP | fresh | 8,009.01 | 8,831.58 | 2,392.93 | 2,374.08 | 3.3660 | 3.6769 | 1.0078 (1) | 0.9154 (3) |
| 11 | HTTP | reopen | 8,334.62 | 7,720.89 | 2,301.49 | 2,272.42 | 3.6710 | 3.4009 | 1.0133 (2) | 1.0794 |

## Horizon and opening sensitivity

Each number is a control-to-adaptive ratio. The last column includes the Q3 repeat after Q1 and Q4, with both controls excluded from the sum. [Every block and window](sensitivity.tsv) also gives the ratio of sums. [All registered comparisons](effects.tsv) retain all eligible contrasts, including Q1 and the losses for each block.

| Scale | API | Start | Control | First | Second | First two | Median 3–6 | Ready + six | Repeat | All 12 |
|---|---|---|---|---:|---:|---:|---:|---:|---:|---:|
| 1 | Rust IDs | fresh | S | 1.050 (3) | 1.194 | 1.084 (3) | 0.992 (3) | 1.070 (3) | 0.954 (3) | 1.072 (3) |
| 1 | Rust IDs | fresh | O | 0.937 (1,3) | 1.027 | 0.958 (1,3) | 1.015 (1) | 0.981 (1,3) | 1.008 (3) | 0.964 (1,3) |
| 1 | Rust IDs | fresh | J | 0.979 (3) | 1.727 | 1.154 | 1.355 | 1.052 | 1.338 | 1.175 |
| 1 | Rust IDs | reopen | S | 0.965 (2,4) | 0.977 (2) | 0.968 (2,4) | 0.921 (2,4) | 0.960 (2,4) | 0.984 (2,4) | 0.968 (2,4) |
| 1 | Rust IDs | reopen | O | 0.965 (4) | 0.997 (2) | 0.973 (2,4) | 0.907 (2,4) | 0.967 (4) | 0.950 (4) | 0.970 (2,4) |
| 1 | Rust IDs | reopen | J | 1.032 (2) | 1.651 | 1.188 | 1.178 | 1.150 | 1.325 | 1.201 |
| 1 | HTTP | fresh | S | 0.860 (1,3) | 0.933 (1,3) | 0.877 (1,3) | 1.053 | 0.958 (3) | 0.937 (1,3) | 0.892 (1,3) |
| 1 | HTTP | fresh | O | 0.915 (3) | 0.923 (1,3) | 0.917 (3) | 1.015 (3) | 0.969 (3) | 0.944 (1,3) | 0.925 (3) |
| 1 | HTTP | fresh | J | 1.240 (1) | 1.845 | 1.391 | 1.451 | 1.317 | 1.292 | 1.392 |
| 1 | HTTP | reopen | S | 1.021 (4) | 0.990 (4) | 1.013 (4) | 0.997 (2) | 0.978 (2,4) | 0.937 (2) | 1.006 (4) |
| 1 | HTTP | reopen | O | 0.987 (4) | 1.024 (4) | 0.997 (4) | 1.034 | 0.979 (2,4) | 0.976 (2,4) | 0.996 (4) |
| 1 | HTTP | reopen | J | 1.078 | 1.903 | 1.287 | 1.402 | 1.162 | 1.239 | 1.290 |
| 11 | Rust IDs | fresh | S | 0.971 (3) | 2.192 | 1.392 | 83.432 | 1.759 | 89.692 | 6.186 |
| 11 | Rust IDs | fresh | O | 1.022 (1) | 2.214 | 1.431 | 84.608 | 1.925 | 87.962 | 6.190 |
| 11 | Rust IDs | fresh | J | 0.952 (3) | 1.037 | 0.981 (3) | 1.057 | 0.942 (1,3) | 0.993 (1) | 0.983 (3) |
| 11 | Rust IDs | reopen | S | 0.994 (4) | 2.438 | 1.493 | 80.190 | 3.539 | 81.878 | 6.739 |
| 11 | Rust IDs | reopen | O | 0.990 (4) | 2.227 | 1.417 | 84.095 | 3.535 | 86.028 | 6.902 |
| 11 | Rust IDs | reopen | J | 0.996 (4) | 1.216 (4) | 1.082 (4) | 1.000 (2) | 1.077 (4) | 1.005 (2) | 1.077 (4) |
| 11 | HTTP | fresh | S | 0.898 (1,3) | 2.305 | 1.369 | 70.521 | 2.080 | 74.245 | 6.271 |
| 11 | HTTP | fresh | O | 1.202 (1) | 3.103 | 1.841 | 64.359 | 1.985 | 71.486 | 6.462 |
| 11 | HTTP | fresh | J | 0.969 (1,3) | 1.086 | 1.008 (1) | 0.985 (3) | 0.966 (1,3) | 0.997 (1) | 1.007 (1) |
| 11 | HTTP | reopen | S | 1.088 | 2.664 | 1.659 | 68.949 | 2.168 | 69.440 | 6.505 |
| 11 | HTTP | reopen | O | 1.095 | 2.173 | 1.478 | 65.524 | 2.165 | 78.218 | 6.629 |
| 11 | HTTP | reopen | J | 1.042 (2) | 0.964 (2) | 1.015 (2) | 0.969 (2,4) | 1.115 | 0.980 (2,4) | 1.012 (2) |
