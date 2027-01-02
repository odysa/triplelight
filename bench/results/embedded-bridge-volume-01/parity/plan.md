Revision after the 1/16 rule incorrectly reversed P131 cases in the
first pass. Freeze a parity rule. Require original guarded probe count
to exceed the smaller of the two unguarded predicate edge counts,
with the same 2..512 and 1 MiB gates. Count using degree-only traversal
and stop as soon as the bound is crossed. This compares counts; it is
not an estimate of nanoseconds, output size or a guarantee of gain.
Revisit all 16 tuning cases + 168 and a separate second grid over
P569/P577, P27/P495, Q6256/Q35657 and P37 (eight new combinations).
Include empties. Use three rotations normal, repeat, parity. Same
2s, 16MiB, warm-state uncontrolled. Run a relaxed 240s pass over
the new grid only, use previous relaxed controls for grid one.
Verify binding bag, order within orientation and independent HDT
counts. Report differences by grid. No threshold search after this
second panel. Retain all negative results.
