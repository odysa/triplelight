## Exact owner and inner ordinal at a single rank

A bracket can be wide even if one requested address is fixed. Add P·b(W) bits for one scalar per merged ambiguity interval. During the violation sweep, at each first uncertain cut j store

    μ(j) = minimum endpoint weight over violated records starting at j.

This is exactly the minimum possible weight in the jth slot. The same argument identifies the entire set of possible scalar weights in that slot.

**Proof.** Let G(x) contain all equality pairs active at cut x, including pairs whose two values happen to agree. Let S consist of every label that can occupy slot j. For every hypothetical weight assignment, simultaneous certainty of W(j−1) and W(j) is equivalent to certainty of W(j−1) together with one common weight on S, by subtraction. Hence these two graphs have identical component partitions.

* G(j−1) ∪ G(j)
* G(j−1) plus a clique on S

Indeed, two different equivalence partitions can be distinguished by a binary coloring constant on one partition. Now contract G(j−1). The only nontrivial component of the union consists precisely of the classes meeting S. For the actual target, each contracted class is monochromatic because W(j−1) is certain. W(j) is uncertain, so the classes meeting S are not all the same color. Each color there touches a violated edge along a path to a different color. Every violated edge lies in this component and must begin at j because j−1 was certain. Thus the weights of endpoints of the violated records starting here are exactly the weights possible at the next slot. The labels themselves need not coincide.

For requested rank p, take [a,b) and t=p−W(a) from the bracket search. If b=a+1, return (a,t). Otherwise j=a+1 is the first uncertain cut. Return (a,t) exactly when t<μ(j). On failure, the **pair** varies among completions. To prove necessity, if some owner i and inner ordinal v were fixed, W(i)=p−v would be certain. Every later cut has mass above p in every completion. Thus i must be the greatest certain cut of mass ≤p, namely a. Its weight must exceed t in every completion.

The result applies to any model with universal equality constraints on cuts. It is specific to the owner together with its ordinal. Owner alone, object identity and a fully decoded row are separate questions.

Run `python3 -BS entry.py` here. The extra audit covers all 64 binary 2×3 matrices grouped by margins with four weight profiles. It checked 1,134 ranks, including 12 fixed pairs inside wider brackets.
