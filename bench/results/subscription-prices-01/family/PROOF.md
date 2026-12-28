# A contiguous family separating one-gap and mixed-gap pricing

## Model and claim

Fix an even K = 2 + 2m and n ≥ 1. One edition starts empty. An event naming a column produces one Boolean per row in increasing order. There are 65 rows, giving word a for rows 0 through 63 and b for row 64. Partition the event stream into consecutive batches of at most 512 occurrences. Coalesce equal word requests in each batch. An individual miss costs 2, a whole column costs 3, and a word row costs width + 1. Minimize joint service. Admitting a requested miss costs 1, retaining a hit costs zero, and disposal is free. There is no prefetch. Read before writing. K words can survive each gap between batches.

Draw a binary stay from each request to the next request for that word. It consumes one slot on every gap from the start batch through the gap before the end batch. Evicting earlier saves no future miss, so such a stay can instead be omitted. These binary choices describe all useful retention schedules.

The ordinary priced minimum, the strengthened relaxation in Section 4 and the feasible integer minimum have values

    ordinary = strengthened = 28.5n + 5m
    integer                 = 29n   + 5m.

The difference after a single global ceiling is floor(n/2). Repeating the edition with all words dirty doubles both values, since no stay can cross. Full dirty masks are possible, for example by flipping one bit of each word. The one-edition result stands alone.

## 1. Actual event sequence

There are n blocks. Block i has distinct fresh columns R, P, X, Y with subscript i suppressed. D occurs in every block. A bank visits each of m shared filler columns F in a fixed order twice consecutively, one 65-occurrence batch per visit. Place a bank before the first block, between consecutive blocks and after the last. A bank is empty for m = 0.

Each block uses the events R R D Y R P X P Y Y X and consecutive batch lengths 65, 194, 195, 130, 131. Concatenation expands exactly. A bare column in this table requests both words.

| Local time | Requests after coalescing |
|---:|---|
| 0 | R |
| 1 | R, D, Ya |
| 2 | Yb, R, P, Xa |
| 3 | Xb, P, Ya |
| 4 | Yb, Ya, X |

The Yb that starts batch 4 is requested again by a complete Y event in the same batch. It is served once. The earlier Ya at time 1 is essential to making the splitting order legal. Its extra stay cannot be ignored.

The width is 4n + 1 + m. No word row ever has more than three requests in one batch, so paying for its misses singly costs at most 6 ≤ width + 1. Row offers are redundant even when only some requests miss. Every column is used. With no retention each block costs 3 + 8 + 10 + 7 + 6 = 34. Each bank costs 6m. The total empty cost is 34n + 6m(n+1).

The stay interaction graph has an edge for a shared gap or joint gain term. The initial R stays and second R stays interact through consecutive hits. The extra Ya stay joins gaps 1 and 2. Long X and Y stays join gaps 2 and 3. A D stay from time 1 to time 1 in the next block overlaps gap 1 here and gap 0 there, including for the final block. Each filler chain links banks through the blocks. Thus the graph is connected even when m = 0. This claim concerns the original interaction graph before optimization or fixing variables.

## 2. Gains and ordinary pricing

Subtract service and writes from empty cost to obtain gain. At a singleton request a hit saves 2. At a two-word request the saving is h_a + h_b + h_a h_b for incoming stay bits h. Charging one write for each selected stay cancels the linear part of the paired saving and leaves one unit at singleton hits. Add back one for consecutive selected stays of the same word, since no new write was needed. Thus all gain terms are singleton incoming bits, products for joint hits, and products for consecutive stays.

Use gap prices in local order

    λ₀ = 0,   λ₁ = 3/2,   λ₂ = 1/2,   λ₃ = 1/4.

All other prices are zero. The ordinary relaxation minimizes cost plus ∑ λ_t(load_t − K) over the binary choices without enforcing capacities. Equivalently, maximize gain less the load charges and add K∑λ_t to bound feasible gain. Write p for the product of P's two stay bits, and s for the sum of the final X and Y joint-hit products.

- R has a first pair u and a second pair r. Its gain is u_a u_b + r_a r_b + u_a r_a + u_b r_b. Subtracting 1.5 per r leaves at most 1, attained by all four stays.
- P's pair costs 0.5 per stay. Each X or Y final pair has one long stay costing 0.75 and one short costing 0.25. Their product gains never exceed these charges. The extra Ya stay y from time 1 to time 3 gains y + yh, where h is the short final Ya stay. Its charge is 2y.
- D's bridges cost 2.25 per word. Joint hits and chain terms together contribute at most 1.5 per selected word, so omitting all D stays is optimal.
- Each filler alternates short stays within a bank and long stays over blocks. Both short stays in each bank are free and can be taken. A long pair with bits a,b then adds 2(a+b)+ab, from two neighboring chain terms per word and a paired hit. Subtracting 2.25(a+b) leaves at most 0.5, attained with both. Each filler earns n+1 short pair gains and n half-units after pricing.

Hence feasible gain is at most

    2.25Kn + n + m(n+1) + 0.5mn = 5.5n + (6n+1)m.

This gives cost at least 28.5n + 5m. The packet also witnesses this same number via the original service and start prices. Its p lies between 0 and 16, its q between 0 and 8, with q zero at terminal requests. Neither scan budget is exceeded, and every stay i→j satisfies

    p_j + q_j ≤ q_i + ∑ z_t

over its spanned gaps, where z = 8λ. All box corrections vanish. The unscaled lower bound is (∑p − K∑z)/8.

## 3. Two couplings

Always take all R and filler stays, no D stay and no extra Ya stay. Vary only which final pairs are taken.

| Schedule | Taken pairs | Load on early gap 2 | Load on late gap 3 |
|---|---|---:|---:|
| A | P | K | K−2 |
| B | X,Y | K | K+2 |
| U | P,X | K+1 | K |
| V | Y | K−1 | K |

Every other gap has equal load at most K in all four. Each schedule attains the same ordinary priced minimum. A is feasible with cost 29n + 5m. B costs 28n + 5m and violates late capacities. Their half mixture has expected load at most K everywhere with cost 28.5n + 5m. The U,V mixture has exactly the same distribution of **complete stay histories for each individual column**.

## 4. What the mixture defeats

Let H range over the product of all local history choices before enforcing capacities. Write L_t(H) for occupancy. Allow a joint probability distribution on these choices with the following requirements.

1. Every expected load is at most K.
2. For each gap t the vector of column history marginals lies in the convex hull of marginals of integral schedules satisfying just L_t ≤ K. This allows any inequality additive over columns and valid when only that gap is constrained. It allows arbitrary functions of a single column's history.
3. For each integer-valued b(H) bounded for every unrestricted history by β + ∑ α_t L_t(H), with nonnegative half-integral capacity weights α_t, enforce E b ≤ floor(β + K∑α_t). This includes first-round half-integral capacity combinations across multiple gaps. For example, on one gap twice the sum of disjoint selected-pair products and selected singleton bits is at most that load plus the number of singleton terms.

Condition 2 holds for the half A,B mixture. At any gap except a late one, A and B both fit. At a late gap U and V both fit and reproduce those same column marginals. Different gaps may need different couplings.

For condition 3 write μ = (L(A)+L(B))/2. Each coordinate of L(A)−μ and L(B)−μ is an even integer. Multiplication by α shifts β + α·μ by opposite integers. Taking floors on each support and averaging gives at most floor(β + α·μ), which is at most floor(β + K∑α). This works simultaneously for every such inequality, including ones involving multiple gaps.

The mixture attains the ordinary lower bound while satisfying all three conditions. Pricing any finite collection of these constraints cannot do better. This claim excludes richer hulls preserving a common cross-column joint assignment, iterated rounding and unrestricted rational capacity multipliers. It is an additive separation. There is no claim of a new class of rounding algorithms.

## 5. A two-gap repair that preserves binary minimum cuts

In each block let f count selected long filler words across that block. Let d_a,d_b be the selected D bridges leaving that block, zero at the end. Write F_a,F_b for each filler's long bits. All products below are joint hits on one paired request.

Use three valid rows with multiplier one each.

1. The actual load on gap 1 is at most K.
2. Parity on gap 1 gives r_a r_b + y + ∑ F_a F_b + d_a d_b ≤ 1+m. Twice its left side is bounded by the load plus one.
3. The mixed row is p + s + f ≤ 1+2m. Gap 2 gives 2p+s+f ≤ K. Gap 3 gives 2s+f ≤ K. Combine these with weights 1/2 and 1/4 and add f ≤ 2m with weight 1/4. Rounding down gives the result. Equivalently, halve the gap 3 row together with f ≤ 2m and round to s+f ≤ 1+2m. Halve this result with the gap 2 row and round again. The row is thus available in two half-integral rounds.

The original mixture has mixed-row values 1+2m and 2+2m on its two supports, a mean violation of 1/2 in **every block**.

Subtract the three left sides from gain. The first R product contributes at most 1 per block. The two R chain terms are covered by the gap 1 charges, and its second product is canceled by parity. Both y terms are covered. All P, X, Y final products disappear. Each D bridge word covers at most one subsequent chain contribution, and parity cancels its pair product. For each filler, parity cancels the long product, and the two linear charges per long word cover both adjacent chain terms. Only the n+1 short product gains remain per filler. The resulting gain upper bound is

    n(K + 1+m + 1+2m) + n + (n+1)m = 5n + (6n+1)m.

A attains it. The new lower bound on cost is therefore 29n + 5m.

For minimization all original quadratic coefficients were nonpositive. The repair adds one only to distinct paired hits with coefficient −1. Each becomes zero. Thus the priced objective is still binary submodular. A remaining term −uv can be written u(1−v) − u, represented by a directed cut arc and a unary term. Signed unary terms need only terminal arcs and a constant. The checker verifies these cancellations and independently minimizes by local enumeration.
