# Deferring a selected delivery at a paid tie

This note concerns the opt-in common-endpoint operator. Its input order, allowed proofs, cursor semantics and comparison class are those of [the weighted cutoff oracle](MODEL.md). A batch has one persistent opposite FIFO R. The selected FIFO F belongs to a single pivot and is discarded once that pivot is discharged. Scores use fixed positive integer weights p and q and K = p + q. Reversing the roles exchanges the directions throughout. Correctness assumes immutable adjacency with strictly increasing IDs, a single successful reservation regime, and no certificate eviction. A rejected execution yields no partial answer.

## Scheduling decision

Let F count physical selected deliveries, U their distinct posting cells and R paid opposite deliveries. A posting cell is (vertex, predecessor), including START and the predecessor of the terminal delivery. The [control](MODEL.md) uses a clock based on its own counts F* and U*.

    g = p F* + q U* − K R,    −K < g < K.

The gap bound holds at proposal boundaries. A physical midpoint can reach K before the second leg or −K before the debit. Classify each cell against the control prefix. A repeat in this prefix can be the first physical delivery of a pending cell.

The next selected increment is p on a repeat and K on a first touch. Below threshold the control buys F. At equality it buys F followed by R unconditionally. Above threshold it buys R and can cancel F if that settles the pivot.

Two tests eliminate deliveries. They reuse the same opposite proof test already required on a threshold crossing.

* **Repeat ties.** At g = q the next increment lands on the threshold or exceeds it. Either way R is due. Buy R first. If it settles the pivot, inspect the canceled key without advancing it. For a repeat keep a virtual p debit. The control bought both legs. For a new key do nothing extra. The control canceled it too. If R does not settle, classify and deliver F normally. On a START that settles, the lookup distinguishes a canceled first touch from a skipped repeat. Otherwise reuse the ordinary open. Fusing the control quote and open would change the lookup comparison.
* **First-touch ties.** At g = 0 the control always classifies F. Use the result of this same classification before either delivery. Only a new key requires R here. Buy R first for that case. On settlement preserve the classification and post a virtual K debit without opening or resuming the selected cursor. Otherwise deliver F. The repeated-key case stays F-only.

In all other cases execute the original rule. The repeat-only policy omits the second test. The both-ties policy uses both. No neighbor of the skipped cell is inspected. No individual action assumes the result of the next R step.

## Why the shadow clock is enough

Induct on completed proposals. At entry the persistent FIFO state, selected prefix for the active pivot, visible negative certificates, claimed posting prefixes and shadow clock agree with the control. When both deliveries occur their private FIFO transitions commute. The proof test after the first R considers all prior arrivals. The test after F also considers the new R arrival. In particular a same-proposal meeting cannot be missed. Short-circuiting after R skips only a selected delivery from a pivot whose answer R has proved. The selected state is discarded and cannot affect any later pivot.

There is one terminal qualification. A simultaneous negative proof may have caused the control to publish a selected closure. If R alone proves that negative result, the persistent opposite search is exhausted. No later pivot requires another paid step. Earlier direct and meeting proofs are positive and cannot coexist with a sound negative publication. Proof priority, certificate owner labels and trace order need not match. Ordered output rows, including duplicate solutions, remain the same. An unfinished selected prefix is never published as a negative closure. The ledger argument applies to completed proposals up to any rejection. A reservation failure may occur at a different place and must discard the whole speculative result.

## Counting distinct deliveries without keeping a tape

Every admitted selected visit starts at the beginning of a posting and moves in order. Thus the union of physical visits to a posting is a prefix. The union of control visits is also a prefix. A first-touch omission can affect only the last cell of the control prefix. Before another visit can extend the same posting it has to traverse this cell. Shorter revisits preserve the pending claim. A canceled repeat leaves it unchanged. A real delivery at its predecessor clears it. Hence a single bit per posting suffices.

Use the stable insertion ordinal in the posting directory. Rehashing only changes the probing array. The bitmap grows by powers of two and charges old and new allocations together until the old buffer is released. Term IDs remain intact, including the maximal predecessor. This argument relies on a single active selected visit, no arbitrary suffix seek, and stable ordinals. A scheme that evicts or renumbers posting records must account for those changes separately.

Let A count skipped first touches, B skipped repeats, C subsequently delivered pending keys and L = A − C. Each claim reconciles at most once. The completed-proposal identities are

    F* = F + A + B,    U* = U + L,    R* = R,
    W* − W = p(A+B) + qL,    W = pF + qU + KR.

This is pointwise dominance in the stated work measure. The number of pivots with a physical selected delivery can likewise differ from the number charged in the control. A skipped first touch is classified and may require a table entry. A repeat omitted at g = q is never classified as a new key. The identity does not charge hash probes, bitmap allocation, priority tests or wall time. A physical speedup needs independent measurement.

Since the control has W* ≤ 2 OPT at completion against the fixed-order weighted cutoff oracle, the same is true of W. This does not use an oracle that changes demand order, shares arbitrary interior arrivals, sees future neighbors or chooses prices in hindsight. In particular it does not compare against unrestricted graph algorithms.

## Tight savings and limits

Write d = gcd(p,q), α = p/d, β = q/d, κ = α+β. Let D = F − U. The shadow repeat count is N = F* − U* = D + B + C. Immediately after an omitted repeat g is zero, so K divides pN. The repeat counter has just increased. Therefore every omitted repeat lands on a different positive multiple of κ and (κ−1)B ≤ D+C. In particular pB ≤ q(D+C). For repeat-only schedules this gives pB ≤ qD. Combining −K < g < K with the two inequalities on N at completed proposals gives

    U + L + αB ≤ R ≤ F + A − (β−1)B.

Indeed R − (U+L) differs from αN/κ by less than one. Likewise (F+A+B) − R differs from βN/κ by less than one. Both left sides are integers. With only repeat omissions U ≤ R ≤ F. With both types, R may exceed F even after all outstanding claims have been paid.

A directed star with edges from n distinct pivots to the common goal in incoming posting order attains the largest possible one-half reduction on completed ties. Each initial R delivery answers the current pivot. The control pays K for each selected delivery and K for R. The new policy pays K for R and no physical selected delivery. For an upper bound each omission has its own opposite delivery and saves at most K. Therefore the total saving is bounded by both the control selected charge and the control opposite charge. These observations concern weighted delivery work only.

## Interruptions

A mid-proposal cancellation differs from a completed pivot. The both-ties rule can spend K at zero gap before advancing F at all. With a first R that does not settle the pivot, the obligation to reproduce the completed pivots and current selected prefix is still empty. The work is K and the partial comparison cost is zero. Thus the earlier additive K−d allowance does not carry over to every interruption. Preserve this counterexample even when all completed answers pass. A stricter rule can wait for accumulated savings of at least d before switching a zero-gap first touch. The posted rules do not use this guard. Even the repeat-only rule can spend an extra p on an unresolved R-first action at g = q before any prior credit, since K − q = p. An improvement at completion need not improve the worst interruption on the same input.

## Controls

The tests compare outputs with transitive closure, then compare the selected, opposite and distinct work counts with the control clock. Directed vertices have fixed numeric labels, self-loops are included, the common goal is the highest label and each pivot occurs once per enumeration. Testing every root order does not enumerate every possible order of every posting or every possible goal. Prices are (1,4), (1,1) and (2,1). Direct and same-pivot meeting proofs are separate cases. The ordinary regression tests also include repeated pivots, opposite direction, inverse predicates, negative closures and a bitmap spanning multiple machine words.

The [paired release capture](../../../results/crj-deferred-01/README.md) includes the event streams, costs, limitations and reproduction commands. These are finite checks of a restricted scheduling result. They do not establish a timing improvement or justify changing defaults.

## Storage of deferred first touches

The [packed pending experiment](../../../results/crj-packed-01/README.md) keeps the all-tie policy fixed and relocates its pending bits into the posting directory. The experiment includes fresh executions without event recording and preserves peak increases against the original composite control. Use `TL_CRJ_PENDING=packed` only in a separate process with the all-tie policy.
