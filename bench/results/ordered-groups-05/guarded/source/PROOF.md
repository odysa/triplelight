# What a counted hit preserves

## Equal full keys

Consider one successful endpoint pair with nonempty witness bags A and B in a fixed partition. A positive path is a Boolean relation on endpoints. Multiple graph walks do not duplicate the pair. The SPARQL joins still produce every pair of compatible witnesses. Here the two sides share only bindings fixed by the seed.

The packed producer F visits the Cartesian product in a fixed order. The word for a witness includes every ordering field it supplies, including hidden fields. A shared bound field has the same value on both sides. When the words on A are constant and the words on B are constant, every product contributes the same complete tuple K. F feeds `|A| × |B|` adjacent copies of K to a run coalescer. T calls the same coalescer once with that count. An adjacent previous run with key K gains exactly the same count. Otherwise both start the same run. This step preserves total rows, the run list and which columns vary.

If either word varies, T performs the same ordered expansion as F. Induction over hits gives equal coalesced input for the same hit and witness order. Sorting and projection then produce the same visible bag in the same order. This proof assumes the same lexical ranks and compatible unbound representation. The implementation checks logical row limits before packing, uses checked products and clears per-endpoint uniformity caches at partition boundaries. A large multiplicity still consumes the logical row budget.

For hit i let `nᵢ` be the witness product size and `uᵢ` indicate uniformity on both sides. The push counts are

$$
P_F = \sum_i n_i,\qquad
P_T = \sum_i \left(u_i + (1-u_i)n_i\right).
$$

Uniformity checks cost work too. When all products are singletons, both counts are identical. A push count is distinct from the resulting number of runs. It is also distinct from the size of a serialized response.

## Why checking only projected fields fails

Take two hits in the same visible `g,a` block. One contributes `(h,b)=(0,0),(2,0)`. The second contributes `(1,1)`. Both hits individually appear uniform on visible fields. Sorting by `h,b` produces `b=0,1,0`. Collapsing the first hit at its first hidden level gives `0,0,1`. The projected bags agree even though the ordered answers differ. [tests.py](tests.py) checks this counterexample.

## Direct output or repacking

The tested order is `g,a,h,b` with `h` hidden. Fold uses endpoint `x` as the hidden field. Within fixed `g,a`, ordering only by `b` gives the same visible sequence exactly when no two supported pairs obey `h₁ < h₂` and `b₁ > b₂`. Equal hidden levels already sort by `b`. Without an inversion the full sorted sequence has nondecreasing `b`. With an inversion it contains a larger value before a smaller one. This argument covers the specified ascending, fully bound IRI layout.

X checks the support of actual hits. Z uses the same direct test but retains the incident bits and both witness bags. On a recoverable decline it enumerates each recorded bit once, reuses the code table, and applies the weighted rule. The number of reconstructed hits and logical rows must agree. If the source ordinal or partition no longer fits the bit matrix, the implementation converts earlier hits once and appends the new hit to the packed builder. The 129-inner-occurrence request exercises an emission capacity limit. It does not test that separate producer transition. Other hard failures may still reach ordinary fallback.

## Interpreting the controls

Each late case swaps two edges, preserving endpoint degrees, weighted margins, visible bag, rows, serialized length, hit count and T push count. Each creates one strict support inversion. Ignoring the hidden level changes the first visible row at zero-based position 16,068 in stridelate and 12,106 in fringelate. Fringe has 960 and 962 distinct full keys. The other four pairs preserve that cardinality. The keys themselves can still differ.

| Profile | F runs on each form | F scatter passes, legal | F scatter passes, late |
|---|---:|---:|---:|
| Stride | 5,536 | 4 | 4 |
| Fringe | 7,040 | 4 | 4 |
| Ridge | 1,024 | 3 | 4 |
| Fold | 512 | 2 | 4 |
| Dense | 6,784 | 3 | 4 |

These are traced counts on the historical snapshot. [effects.py](effects.py) reconstructs them separately by API and pass. The F/S and F/T packed counts matched in all 48 pairs each. Z’s 24 repacks matched F. X’s ordinary fallback matched F on runs and passes in 4 of 24 pairs. For example, tightwide produced 16,377 fallback runs versus 513 F runs. Thus Z/X includes the cost of changing fallback behavior. Use T/F to isolate weighting on the same request and Z/T to include the cost of checking for direct emission. A legal versus late comparison can include a change in baseline sorting work. Timed calls have tracing disabled.
