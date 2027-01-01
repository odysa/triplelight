# Exact terminal numeric folds

The input is the complete predicate slice in POS order, for one pattern
`?s <p> ?v` with distinct variables. The only consumer is an ungrouped
non-DISTINCT terminal SUM, AVG, MIN or MAX over ?v. The optional filter
is a conjunction comparing ?v with encodable integer constants.
Use simple entailment, the plain default graph and the existing opt-in
range, numeric range and count switches. The normal store declines
the POS capability. Unsupported forms retain ordinary evaluation.

## Range and multiplicity

Intersect cuts before or after each integer, separately on the canonical
integer tag and signed decimal tag. Each tag is ordered by value. A
half-open interval contains all the lexical peers of each included value.
The complementary ID ranges are residuals. Evaluate the original filter
on each residual object unless both the parsed value and the bounds are
integers, in which case the same cuts decide it. A passing object run of
length n represents n different subjects. The input snapshot has already
removed duplicate triples. The filter has no free subject occurrence.
All n contributions are identical.

## SUM and AVG

Invert each decimal prefix rank into a signed coefficient and scale without
allocating a lexical term. Multiply by the run length. Maintain a signed
total and a sum of absolute contributions at the greatest scale seen,
using checked i128 operations. For any prefix of any ordering, the
absolute value of its coefficient at that common scale cannot exceed
the absolute mass by the triangle inequality. Require mass strictly below
2^96, which implies every such decimal addition is exactly representable.
Separately require the absolute mass of integer inputs to fit positive
i64, since some prefix could precede the first decimal promotion. These
are sufficient conditions. They intentionally reject some safe inputs.

With those certificates the evaluator cannot observe a different intermediate
overflow. Every addition is exact, so reassociation by run and tag preserves
the final sum. Use the ordinary normalized decimal rendering and AVG division
including the evaluator's precision policy. An empty group returns integer
zero for both operations. Reject float/double inputs that pass the filter,
unparseable aggregate arguments and unsafe sums before publishing anything.
The original evaluator handles each rejected query from the beginning.

## MIN and MAX

For each tagged interval, seek through the equal-valued runs at the
relevant boundary. No interior value can win. Residual runs compete by
their exact numeric value as well. In ordinary single-pattern execution
`choose_perm([None, Some(p), None])` selects PSO. On the embedded snapshot
there is no order-changing alternative range index for this pattern.
Filtering preserves producer order. MIN picks the first tied term and
MAX the last. For each tied POS run its first and last subjects are already
available. Taking the smallest or largest (subject ID, object ID) pair
across runs therefore recovers the same witness as the PSO scan. The
original object ID preserves datatype, sign and fractional width. Empty
extrema return an unbound slot. Without an explicit PSO order guarantee,
ties cause ordinary evaluation. This is a same-snapshot guarantee.
Different layouts can assign different IDs to objects on the same subject.

## Resources and boundaries

The accumulator, extrema witness and interval cursors have fixed size.
Each distinct run uses at most logarithmic comparisons in the predicate
length. SUM/AVG visit every qualifying tagged run, MIN/MAX visit boundary
runs, and all operations inspect the residuals. Long loops poll cancellation.
The output reserves one ID. Mixed slices reserve one reusable residual row.
These are operator charges, excluding stack, query parsing, temporary values,
scratch terms and the index. The process peak includes construction.
An unsafe decline can repeat work. No claim is made about disk snapshots,
grouped aggregates, arbitrary paths, HTTP, or broad workload performance.
