# Profile-derived memory cutoffs

These are constructed completion examples chosen **after** the
[matching-complement panel](clock-tests.md), using its 64-bit Darwin
reservations. They do not estimate performance on new inputs. This
design records both explored permutations before running them in Rust.
All arithmetic concerns the nominal reservation model in
[the profile accounting](clock-tests.md).

```text
Profiles    two straight orders and their best strip word
                ↓ select explicit cutoff, including one byte below a peak
Controls    independent weighted bags + fixed cutoff + one requested order
                ↓ one fresh funded replay
            budget failure or full mass, with every proof path checked
```

For source i in 0..n and target j+n with j in 0..n, use the single
predicate 17 and include exactly edges j≠π(i). Axes are disjoint.
Source weight is 1+(i mod 3), target weight 1+(j mod 5). Every
reachable pair has exactly one path, namely its edge. The weighted
sum is the product of the two weight sums less the omitted diagonal
under π. Compute independently by sums and by scanning raw rows.
Require the exact count, n(n−1) distinct positive pairs and all
corresponding paths, in increasing lexicographic order, in proof
mode. No paths are requested in scalar mode.

| n | π in source order | Mode | Allowance | Expected mass |
|---:|---|---|---:|---:|
| 32 | identity | scalar | 384 KiB | 5,674 |
| 32 | identity | scalar | 338,317 bytes | 5,674 |
| 32 | identity | proof | 640 KiB | 5,674 |
| 4 | 2,3,1,0 | scalar | 110 KiB | 52 |
| 8 | 0,1,2,5,7,6,4,3 | scalar | 128 KiB | 275 |

Compare row, column, online, external and a supplied optimum strip
word. The last comparator has advance information. Price a separate
prior row replay under the 16 MiB ceiling, including its full packed
reads and retained profile, plus the workspace for solving on it.
Do not use that replay's result as the candidate's answer. Show
the additional setup/solve peak for the offline comparator while its
input is live. Report an over-limit call as a refusal with the first
failing bound. Any other error is a failed case.

## Selection

The n=32 word below occurs for both modes in the earlier table.
At 338,317 bytes the cap is one byte below the earlier scalar
peak of both online orders. At 384 KiB and 640 KiB the intended
separation is between straight and mixed orders.

For n=4 and n=8, the permutation was chosen on a simplified
*logical* scalar profile. Each clock starts at 2,192 and gains
5,440 when first missing its corresponding partner. Assume the
unchanged fixed charges 71,014 and 78,958, respectively, from
the earlier identity profiles. The smaller two permutations are
chosen for predicted differences between the two online orders.
The 8×8 candidate was selected after enumerating 8! logical
permutations. Grammar formation or lookup prices can break this
assumption. Keep any discrepancies. No new physical selection
or adjustment of these caps follows.

```text
n=32  RRCCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRCRC
n=4   CCCRRR
n=8   RRCCRCRCCCRRRC
```

Use the precomputed words above. Separately compare each to the
exact profile-dependent mixed-strip optimum. If a word is suboptimal
report that gap. If either orientation fails at the measurement cap,
still obtain its uncapped reservation under the larger profile
ceiling for diagnosis. Retained traces are paid in proof mode even
on the direct-only relation.
