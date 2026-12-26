# Numeric FILTER cuts over inline term IDs

The functions in [promotion.rs](../crates/triplelight-core/src/value_id/number/promotion.rs) compute candidate boundaries. The caller supplies an endpoint, a **target column tag**, and whether the first acceptable value is strictly larger. They do not change any reader, writer, or default policy. A consumer must implement the same numeric conversion in its scalar predicate. Unsupported tags and lookup failures require residual evaluation.

## What is ordered

An integer payload indexes a signed lattice at spacing 1. A decimal payload indexes a signed lattice at spacing 10⁻⁶. Each uses coordinates from −2⁵⁹ to 2⁵⁹−1 with bias 2⁵⁹. A double payload represents zero or a finite value with unbiased exponent from −63 through 63. Both signs of every such exponent are covered. There is one spelling for each admitted value. Other spellings remain distinct RDF terms outside these domains.

For `x >= a`, seek the first key returned by `cut(a, target, false)`. For `x < a`, stop just before the same key. Use `true` for the first key of `x > a` and the exclusive end of `x <= a`. One call may return the start of the next tag as the exclusive end. Restrict the scan to the target domain. This is a per-conjunct proof and does not justify removing other filters. A same-term test continues to use RDF identity.

## Fixed-point comparison

Let the stored value be k/u and the bound b/v, with u and v each 1 or 10⁶. For an inclusive cut solve k ≥ bu/v with the ceiling. For strict comparison solve k > bu/v by adding 1 to the floor. Euclidean remainder handles negative endpoints. The intermediate product fits in 80 signed bits. Clamp k to the closed interval [−2⁵⁹, 2⁵⁹] **after** rounding. The right endpoint is a sentinel.

## Promotion to binary64

This path addresses comparisons that convert one operand to double using a single round to nearest with ties to even. It says nothing about the order of aggregation, float promotion, NaN, or an alternative conversion that rounds an intermediate.

A bounded nonzero decimal N/10ˢ with |N| < 2⁹⁶ and 0 ≤ s ≤ 28 is in the normal binary64 range. When both operands fit exactly in the binary significand, one division suffices. Otherwise normalize the positive magnitude as 2ᵉ times A/B with 1 ≤ A/B < 2. The exponent initially comes from the difference of the two integer log floors. This places A/B in (1/2,2). Double A and decrement e once if necessary. The aligned denominator fits in 96 bits.

Start with the leading 1 and remainder A−B. Twice multiply the remainder by 2²⁶, append its quotient by B and retain its remainder. The dividend now fits in 122 bits. After two iterations all 52 fraction bits are known. Remainder comparison with half the denominator determines the final increment. At equality increment only an odd significand. Carry into the exponent and restore the sign. This also applies when the target is an inline double and the endpoint is a fixed number. Every nonzero supported fixed value rounds inside the admitted exponent range.

## Inverting a rounding plateau

For a positive valid binary64 endpoint y = M × 2ᵉ⁻⁵², let M include the leading bit. To find the inclusive start, compare the actual lattice value to the midpoint between y and its predecessor. To find the strict start, compare to the midpoint between y and its successor. Measure midpoints in quarter ULPs of y.

| Boundary | Quarter ULPs | Accept an exact midpoint when |
| --- | ---: | --- |
| Lower, y a power of two | 4M−1 | M is even |
| Other lower | 4M−2 | M is even |
| Upper | 4M+2 | M is odd |

The first row follows because the preceding bin has half the spacing. Equality at the lower boundary belongs to y if y wins the tie. Equality at the upper boundary belongs to the next value if y loses the tie. Multiply the midpoint by the target units u and by 2ᵉ⁻⁵⁴. Floor and account for strictness and any fractional remainder. No rounded midpoint is used. For the eligible exponent range the largest denominator is 2¹¹⁷ and the scaled numerator needs at most 84 bits.

For negative y, rounding is odd under reflection. The reflected lower bound becomes an upper bound with the opposite endpoint convention. With f the first acceptable coordinate before clamping, f(−y, strict) = 1 − f(y, !strict). At zero the boundaries are 0 and 1 because the smallest nonzero fixed magnitude is 10⁻⁶. Clamp only after reflection.

At 2⁵⁸ the integers that round to the bound run from 2⁵⁸−16 through 2⁵⁸+32 inclusive. Casting the bound back to an integer and adding one would lose matching terms. The tests include this example, all exponent transitions, precision ties, sign symmetry, malformed payloads, lattice boundaries and direct decimal parsing checks.

## Verification

```sh
cargo +1.100.0 test --locked -p triplelight-core --lib value_id::
cargo +1.100.0 test --locked -p triplelight-core --lib --features rdf-12 value_id::
```

The [Rust numeric cast reference](https://doc.rust-lang.org/reference/expressions/operator-expr.html#numeric-cast) specifies integer-to-float rounding. [SPARQL numeric operators](https://www.w3.org/TR/sparql11-query/#OperatorMapping) require numeric promotion. Integration must check mixed comparisons and distinguish unsupported lexical forms and unordered updates. Core tests do not establish end-to-end speed or complete RDF coverage.
