# A suffix can skip comparisons without rebalancing the tree

Freeze one opt-in comparison arm on the same 46 images as the
[ordered-probe experiment](role-ordered-probes.md). This registration
follows the G17 observations and precedes the G23 image sweep. The
original counterexample below was used in development.

```mermaid
flowchart LR
  subgraph Previous
    D[Unseen ranks] --> T[Original binary search]
    D --> F[Live suffix] --> R[Recentered binary search]
  end
  subgraph Clipped
    M[Unseen ranks] --> I[Original interior tree]
    M --> L[Live suffix] --> E[Check live endpoints]
    E --> I
    I --> B[Skip every pivot at or below the live minimum]
  end
```

## Comparison guarantee

Within one strictly increasing list, let `U` contain the still unissued
ranks in the ordered roster. Let `V` be the suffix of `U` that the next
concrete arrival can still meet. The upper endpoints agree whenever
`V` is nonempty. A concrete arrival can never equal a member of `U`
strictly below the suffix. An alias consults neither tree and changes
only the last literal. At a list boundary reset the suffix and retain
the issued bits.

Dynamic checks the ends of `U` and then binary searches between their
ranks, including any already issued holes. Finger does the same on
`V`. Both stop before binary search if no more than two candidates
remain. Clipped checks the ends of `V` but keeps the interior tree
of Dynamic. Whenever that tree would probe a rank less than or equal
to the lower endpoint of `V`, take its right branch without inspecting
an ID.

**Claim.** For every valid arrival, Clipped returns the same owner
and next cut as Finger, using at most Dynamic's number of roster ID
comparisons. This includes the two boundary checks. It covers the
direct mask case at widths through 128. The hash fallback is unchanged.

**Proof.** An empty suffix costs zero. Otherwise put `a = min U`,
`c = min V` and `b = max V`. On the first comparison, termination at
or below `c` costs one. If the second comparison is needed then
`a ≤ c < b` and the literal exceeds `c`, so Dynamic must also make
a second comparison. A boundary or gap exit spends at most those
checks. To reach the interior there must be at least three live
ranks and the literal must lie strictly between the IDs at `c` and
`b`. Dynamic therefore reaches that same interior tree. Every skipped
branch is forced. All other comparisons have Dynamic's outcomes,
including an exact match on a hole. Both interior searches find the
same insertion cut or the same exact rank, with a rank issued only if
still live. Finger's and Clipped's endpoints agree, so every earlier
exit also leaves an identical cut. Induction over arrivals and list
ends completes the claim.

On roster `1,3,5,7,9` consider two arrivals starting with `2`. Dynamic
and Clipped then find `5` in three comparisons against Finger's four.
Changing just the second arrival to `7` reverses the local advantage.
When both boundary comparisons are fixed, a single third comparison
cannot test both interior keys. No bound against the better of both
policies follows from the claim.

## Measurement

Pair against the [frozen G17 archive](../../bench/results/role-recovery-v11/index.json).
Hold the physical inputs, order, positions, retirement and charged steps
fixed. Measure both `+` and `*`, four schedules (Forward, Reverse,
Paired and Meeting) and six projections (Marks, Stream, Cells, Coalesced,
Group and Raw). Preserve all 2,208 outcomes and any changes in charges,
including refusals. Require equal weighted mass, registration count,
steps and edge visits for paired successes. Report random hash-dependent
Meeting probes separately. Test the bound on ID comparisons, report
the change against Finger in both directions and isolate high skew.
Arithmetic to skip a pivot still takes time. The experiment makes no
wall-clock claim. Run the opt-in `clipped` guard in the locked
`relation-trial` release build with `fiber` and Rust 1.100.0 on
aarch64 Darwin. The first line is the source revision. The remaining
lines give SHA-256 digests.

```text
c064d93759eee6afca801d9645ad3b6d979e4704  worker revision
c7fb18b9713644153d6bdc8be46a1836fed0efb806e855b730b48b5fee5d3270  source
d8b24d2db4f1c96e73fd106a9a696a8b89e630e0d805441d4a9491979835647c  launch
0964ec87e0da2bc7ded4aada815102c951dfed63d754d5be9834987ee0efbff5  roles.py
6577595c546cbdf92565be1b6d1c66997bd2c3eb83a2253f0a657955a6d94bc6  resources.py
b7083271b94f0f8e258e98f5008fb39cc9e85c62c166859556b985523f297d15  schedule
aeade0b80646b1da357e6e318f6b9a734fb558ce703abac02741fc905673a674  role-recovery-v11/index.json
```
