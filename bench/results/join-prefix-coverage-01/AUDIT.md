# Checking the census from an observed filling

The [original classifier](study/src/bands.rs) receives row lengths, object frequencies, object order and degree pairs. It finds tight cuts of the sorted frequencies. The [second classifier](audit/exchange.rs) instead receives the actual rows of each block and constructs directed exchanges. It does not consume any original class labels, tight cuts, summary values or expected witness offsets.

## Scope

Each block contains complete subject rows of one predicate. Each object can occur at most once in any row. The block margins identify row lengths and the count of each labeled object. All labels are eligible in all rows. Object order is fixed. A legal exchange preserves the full graph's per-predicate object frequencies, even when the same predicate serves as both outer and inner. Consequently each object's weight, the number of matching inner triples, stays fixed during comparisons.

The sorted sequence of weights is fixed exactly when every prefix sum is fixed, by differencing adjacent sums. This is a statement about how much the margins determine. It does not supply the actual object identity, an inverse index or an order promised by SPARQL.

## Direct exchange test

Build one vertex for each subject row and each active label. Draw a row-to-label arc for a present cell and a label-to-row arc for an absent cell. A directed cycle flips to another legal filling. Conversely the symmetric difference between any two fillings is a union of alternating cycles, since each row and column keeps its degree. An incidence can change exactly when its endpoints belong to the same strongly connected component.

For this complete rectangular domain, the following facts give an independent classification.

1. **Movable labels.** Write N(x) for the rows containing x. Labels x and y with incomparable sets N(x) and N(y) support a direct four-cycle swap. Choose one row in each set difference. This forces equal weights if every row sum is to remain fixed.
2. **Connectedness.** Join incomparable labels by undirected edges. Between different connected components every pair of sets is comparable. A strict inclusion has the same direction along an incomparability edge in the other component, since a reversal would imply comparability by transitivity. Equal sets in different components can only be isolated copies, as equal sets have identical incomparable neighbors. Thus different components are ordered by inclusion, allowing ties between isolated copies. A two-arc directed step between labels in different components can only go toward a strict superset. Such a step cannot return. Within each component, four-cycles permit travel in both directions. Hence these connected components are exactly the label parts of the directed strongly connected components.
3. **Row sums.** Unequal weights within one movable component imply a swap changing some row sum. Otherwise each row always selects the same number of component labels, and their common weight fixes the row sum. An incidence outside the component is fixed. In addition, all its rows have the same fixed neighbors. A label adjacent in opposite directions to two component rows would itself belong to the component.
4. **Order within the row.** Consider a fixed neighbor strictly between the least and greatest movable object in a component. An incomparability path between these two extremes has a swap crossing that neighbor. In an affected row the ordered weight segment changes from a movable weight followed by the intervening weights to those same intervening weights followed by the movable weight. These words agree exactly when all intervening weights equal the movable weight. Thus an interior fixed neighbor of unequal weight can change a prefix while every row sum stays fixed. Conversely, if every interior fixed neighbor has the common movable weight, all positions within the span have that weight. The other positions are fixed.

With no movable component the placement is unique. The scalar and vector cases use the same equality checks. These arguments require full domains. The [general certificate](../join-prefix-proof-01/) handles additional information and restricted intervals. Arbitrary eligibility holes cannot be dropped into this census algorithm.

## Implementation and checks

The [native replay](audit/main.rs) derives the ordered object axes and paired inner degrees directly from the strict numeric SPO stream. It groups complete rows before applying each target. At the first crossing it chooses the smaller absolute deviation, preferring the earlier boundary on a tie. A row as long as the target or longer stands alone. The final partial block is included.

The graph stores only occupied incidences in both directions. Each of two depth-first passes uses a successor set over unseen vertices to visit unoccupied intervals without materializing absent edges. Each block has at most 1,536 slots in this implementation. The largest observed block has 1,029. Each mobile component contributes one object span and a count of its mandatory interior labels. The replay reconstructs all three residual sizes from these component supports using the [same code format](study/PRICE.md). This tests the calculation, not the access cost or existence of a serialized compressed index.

Two native classifiers independently generate a 210-row census. Full replay compares each byte with the [registered table](study/evidence/census.tsv), including row counts, positive slots, mass, bridge counts, residual bits and maximum sizes. The separate [arithmetic check](check.py) subtracts rejection classes, tests every displayed rate against an exact fraction, recomputes directory and padding bytes, and checks the aligned baseline costs. The historical [table renderer](study/tables.py) regenerates the Markdown.

For small cases the Python oracle enumerates feasible binary matrices directly. The second native classifier constructs a realization greedily from the margins by serving the largest remaining column demands first. Both native results must match the oracle's classes and costs, including examples that keep every row sum fixed while changing a prefix.

### A check requiring no graph

The [witness list](displacements.tsv) records all 57 observed joint-profile displacements in the target-four subset with two rows of degree two and three labels. The start is a zero-based slot after filtering by the outer predicate. The four digits name the two ordered rows over locally sorted labels 0, 1 and 2. The following columns contain their paired inner degrees. No raw RDF terms or subjects are needed.

The [Python checker](witnesses.py) enumerates the nine possible pairs of ordered, distinct two-label rows and retains the two with the specified column counts. For every disclosed displacement the first and third cuts differ while the second and fourth agree. This establishes the logical counterexample offline. The locations, selection denominator and degree pairs are established separately when the native and Python scans regenerate that exact list from the registered SPO stream. This subset does not exhaust all shapes of displaced blocks.
