# When a hidden order lane can be dropped

A qualifying endpoint pair contributes the product of its two witness counts. In the four-lane layout the outer side supplies `g,h` and the inner side supplies `a,b`. The requested order is `g,a,h,b`. The projection omits `h` and retains `b`. Here letters name roles. In fold the endpoint `x` itself supplies the hidden role.

## Exact test on the observed support

Within each fixed `(g,a)` block consider **only pairs that join**. Compare keys in the requested directions. Replacing `h,b` order by `b` order preserves the projected sequence exactly if there are no two hits with strictly increasing `h` and strictly decreasing `b`.

For necessity, such hits occur in that order under the complete sort, so the visible `b` sequence has an inversion. A sort by `b` alone cannot reproduce it. For sufficiency, each equal-`h` run already sorts by `b`. Without a strict crossing the largest value of any earlier run is at most the smallest of every later run. Concatenating these runs gives a sorted sequence with exactly the same multiplicities as the `b` sort. Ties preserve the projected terms. Distinct `(g,a)` blocks retain their lengths and order, including when either prefix field is hidden.

This equivalence applies to complete ordered bags in this layout with the stated bound IRI keys. A window can hide a discrepancy elsewhere. The study keeps pages outside this route. Other guards for capacity, rank aliases, unsupported keys and exposed values still apply. A general SPARQL ordering can have ties with different visible bindings. The proof requires equal visible terms on each remaining tie.

## Assess many positions in one word

The inner side has at most 128 active occurrences. Sort those positions by `(a,b)` and mark starts and ends of each tier `a` and each pair `(a,b)`. Within a `g` scan levels in reverse order of the requested `h`. At the start of a level the accumulated bits mark the inner occurrences reached at strictly higher levels. Equal-`h` entries all use the same forbidden mask. Clear the accumulated word at a new `g`.

For a current hit, a crossing exists if its tier has a higher-level hit with strictly smaller `b`. Mark the end of every touched `(a,b)` segment, shift those ends one step, clear new-tier starts and bits outside the domain, then fill the suffix within each tier from each seed. The resulting mask forbids exactly those larger `b` values. Advancing past the entire equal-`b` segment prevents false rejection at ties. An inactive position cannot seed a suffix.

For segment starts `S`, ends `E` and hits `H`, let `G = H | E`. The Rust implementation computes the suffixes with the following 128-bit expression.

```text
H | !(G ^ (G - S))
```

Each end guard guarantees that subtracting the corresponding start bit stops inside the segment. The XOR marks the bits from the start through the first set bit. Complementing and restoring the hits yields the suffix including the first hit. A segment containing only the guard contributes nothing. The consumer masks unused high bits. This also covers a real hit at the last position.

[segments.py](segments.py) checks the word formula against an independently computed minimum hit per tier on 18,662 combinations of boundary patterns and hit sets of lengths one through six, plus 1,179 cases at width 128. It checks the 23 targeted panel decisions from RDF. [tests.py](tests.py) separately enumerates 18,396 weighted three-by-three support, tie and direction combinations.

## What the paired comparison holds fixed

Each late variant exchanges two edges in the final tier of the last group. The construction preserves endpoint degrees, witness counts, hit count, individual lane marginals, projected bag, response length and the **number** of distinct full keys. It removes two full keys and introduces two different ones. The ordered responses differ.

| Pair | Candidate witnesses | Hit cells | Rows | Distinct full keys | First incorrect row if the hidden key is dropped |
|---|---:|---:|---:|---:|---:|
| Ridge | 131,072 | 1,024 | 16,384 | 1,024 | 16,352 |
| Fold | 131,072 | 512 | 8,192 | 512 | 8,132 |
| Dense | 27,648 | 6,784 | 20,352 | 1,024 | 20,346 |

Row numbers start at zero. An error late in the result can be detected early in a physical scan. The `ok` queries have no strict inversion. Each `late` has exactly one. All six have 128 active inner occurrences and 1,024 potential emission positions across eight mixed prefix classes.

## Why the packed baseline also changes

F emits one goal block at a time. On these cases the smaller endpoint set fits one propagation word. Goals appear in ID order, and reached roots appear in increasing ordinal order within each goal. A cell has one complete key even when it has repeated witnesses. Merging adjacent identical complete keys preserves every decision about whether a stable distribution pass is necessary.

F visits lanes from least to most significant, `b,h,a,g`, and skips scattering an already monotone lane. After all lower lanes have been visited, suffix classes are contiguous and sorted. If the maximum current-lane value in one class exceeds the minimum in the next, some inversion is unavoidable under any order within the two classes. [pairs.py](pairs.py) checks these inequalities from the graph. They force both `a` and `g` on all six queries, and `h` on each late query.

- **Ridge and dense.** Each goal `y` has a single `b` that the exchange leaves unchanged. The first scatter decision therefore agrees on the two variants under a common dictionary. In the legal case each `b` determines one `h`, and these values are nondecreasing. The late exchange forces an `h` inversion across the last two `b` values. F always performs one additional scatter.
- **Fold.** Every late traversal has two separate `x` goal blocks that both contain the last two `b` values. Whichever block appears first, its larger value precedes a smaller one in the other block. This forces the first scatter. The suffix argument forces the remaining three. Legal fold may require two, three or four passes, depending on the order of `x` IDs.

The set of possible counts below allows arbitrary endpoint ID permutations shared by the two variants. The checker exhibits an order for every claimed pair. It makes no claim that a particular loader realizes all these permutations. All four historical F diagnostics per query agree across APIs and sweeps.

| Profile | Possible passes (legal, late) | Observed passes (legal, late) | Observed packed runs on both |
|---|---|---|---:|
| Ridge | (2,3), (3,4) | (3,4) | 1,024 |
| Fold | (2,4), (3,4), (4,4) | (2,4) | 512 |
| Dense | (2,3), (3,4) | (3,4) | 6,784 |

The support check, fallback work and packed scatter count can all change together. Interpret legal-to-late ratios as comparisons of complete strategies. They cannot identify the isolated cost of detecting an inversion. The historical counts come from traced diagnostics only. The earliest or latest timed invocation of a route is unknown.
