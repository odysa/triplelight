# From the first split to a physical edge

The physical source tree partitions role ordinals by degree. It is a
stable partition, so ranks **within** the left child are in source order.
The driver cursor is tied to one predicate, side and snapshot. The new
route requires a streamed free driver with at least 8,192 role entries,
short-row access, physical orientation, a nonleaf root, and a left child
that is exactly the first degree class with degree one. The checked band
directory places that class at edge zero. The root's zero population
must equal the number of rows in the class.

Let B be the root bitvector. For a driver ordinal i, let a be i rounded
down to a multiple of 64, c the number of one bits strictly before a,
and W the next up to 64 bits beginning at a in low-to-high bit order.

* If B[i] is one, the degree is unresolved. Use ordinary tree descent.
* Otherwise the physical row starts at
  `i - c - popcount(W & ((1 << (i - a)) - 1))` and has length one.

The expression is the number of zeros strictly before i. Each such
zero consumes exactly one edge before this row, and no other class
precedes it. The membership test uses the bit at i, excluded from the
prefix. This preserves the original edge ID for binding delivery as well
as the degree for aggregation. A repeated free relation still contributes
one factor per independent variable. Fixed guards are proved before
opening any free row. No guard or candidate is skipped by this shortcut.

The existing dense and Elias–Fano plane readers provide rank and bits.
A new word replaces the last one when the aligned ordinal changes.
Neither contiguous hits nor retained page references are required.
For monotone ordinal traversal each touched word is loaded at most once.
Per-driver state is three machine words, with no heap allocation. The
driver enum and its alignment increase the reserved Search size by eight
bytes on the measured build, even for the off arm. This matters at exact
budget boundaries. Peak reservations are checked before opening the
search. No changes to the disk layout, semantic ordering or public
callback are required.

This describes a physical specialization of rank on a wavelet tree.
The contribution under test is using one existing split to serve both
degree and position after filtering, with an exact fallback. The experiment
does not establish that wavelet rank or bit-parallel access is novel.
