# Price POS placement separately from OSP references

The experimental builder can preserve logical POS order on disk while
borrowing exactly the same OSP intervals as immediate scatter. A second
switch prices a candidate using one cold scan of every distinct
(predicate, object) key. No default changes.

## Placement

OSP is ordered by object, subject and predicate. Restricting it to a
predicate preserves (object, subject) order. PSO counts give that
predicate's destination range. While reading OSP, assign its rows to
consecutive ranks within those ranges, possibly completing POS frames
out of rank order. An eligible contiguous interval still uses a checked
22-byte descriptor for one or two consecutive OSP frames.

```mermaid
flowchart LR
    subgraph Before
        A[PSO boundaries] --> B[Route OSP rows]
        B --> C[Emit complete POS frames immediately]
        C --> D[Physical directory plus logical rank]
    end
    subgraph After
        E[Same routing and eligibility] --> F[Measure local and donor bytes]
        F --> G[Logical rank plan and bounded payload buffer]
        G --> H[Price independent, scatter and ordered scans]
        H --> I[Independent sort on refusal]
        H --> J[Sequential staged output]
        H --> K[Replay OSP at planned offsets on overflow]
        J --> L[Same projection format and checks]
        K --> L
    end
```

The [earlier grouping experiment](shared-layout-study.md) buffered up
to 64 KiB per predicate. Here the ordered plan resolves mixed boundary
frames and arbitrarily long ranges. For ranks i with selected encoded
lengths sᵢ, placement is at offset 24 plus the sum of all earlier
lengths. These intervals partition the payload exactly. A planned
scatter control uses completion offsets instead. Both reproduce the
same bytes within every logical frame.

For B frames and P predicates this planner charges 104B + 16,384P +
655,360 bytes before staging. Each logical rank takes 64 bytes and
coexists with 40 bytes of OSP directory state. The predicate allowance
covers unfinished blocks and routing tables including the replay copy.
There are two 256 KiB I/O buffers and a 128 KiB fixed scratch allowance.
The planned stage is capped at the remaining budget, a configured limit
and 6,171B bytes. It is dropped on overflow or failed reservation. Replay
validates OSP again, checks the planned output length, last key and
CRC-32C, and uses positional writes. It uses no temporary file. It can
perform a write per block. A second pass can cost more than a sort.

This is a workspace admission calculation. It excludes allocator
overheads, other stages of external construction, runtime caches and
opening the initial source directories. Existing source-directory
allocations precede this check. The builder refuses before creating
POS if the fixed plan exceeds the budget. Once output begins, I/O
and integrity errors propagate.

## Cost and guarantee

Consider separate scans of each nonempty (P,O) key, reading precisely
the overlapping POS frames with a 256 KiB adjacent-read cap. Every
reference requests its complete donor interval once per such scan.
Use the following units.

* q counts scans per key per thousand copies of the stored relation.
* c values one positional read in bytes.
* mᵢ counts distinct keys inside frame i. A key spanning a boundary is
  counted on each side. Lᵢ is the exact local encoded size, dᵢ the OSP
  bytes for the reference and sᵢ the selected POS payload size.
* A counts coalesced POS requests. A descriptor costs one additional
  request for each of its mᵢ scans. For an inline frame set dᵢ to zero.

The common directory, headers, footer and other files cancel. The
remaining integer objective is

```text
1000 Σ sᵢ + q [Σ mᵢ (sᵢ + dᵢ) + c (A + Σ mᵢ [dᵢ > 0])].
```

Compute A in one rank-order pass. At a boundary only the first key of
the new frame can equal the previous last key. Charge mᵢ primary
requests, subtracting one exactly when this key continues, physical
offsets are adjacent and the previous open request can accommodate
sᵢ. If mᵢ exceeds one, the new last key necessarily starts a new request
with sᵢ bytes. Otherwise extend the open request on a merge or reset
to sᵢ on a break. This proves the recurrence by induction for each key.
The same pass prices the independent file and both placements for the
same selected reference set.

Select a reference only when

```text
(1000 + q mᵢ) (Lᵢ − 22) > q mᵢ (dᵢ + c).
```

This strictly improves the separable part of the objective. In logical
order, replacing a local frame by a shorter one leaves every formerly
feasible partition into contiguous capped requests feasible. Greedy
maximal-prefix reads minimize their count by induction on the remaining
suffix. Thus ordered A cannot increase against independent POS. The
ordered layout strictly improves modeled cost whenever any reference
passes. Scatter can add boundaries. Either placement is vetoed unless
the **complete** objective strictly improves on independent POS.
The existing independent build then runs, paying for the rejected
planning work.

The model prices primary uncached streams, excluding prefix lookup,
mixed-lane projection retries, smaller read caps, page alignment,
prefetch, caching, donor carry and startup. Real query distributions
can differ. The guarantee covers the defined objective only. The
selector ignores gains from crossing the read cap. An offline optimum
can do better by accepting locally unattractive frames to save calls.

## Experimental controls

Use an external four-order build with `TL_SHARED_POS=share` and
`TL_POS_OUTPUT=ordered` or `scatter`. Without `TL_POS_OUTPUT` the
existing immediate path applies. Without `TL_POS_WEIGHT` the planner
retains all eligible references and never vetoes a feasible plan.
Set `TL_POS_WEIGHT` and `TL_POS_CALL_BYTES` to nonnegative 32-bit
integers for the cost test. Call cost defaults to zero. Set
`TL_POS_OUTPUT_TRACE=1` for exact cost counters. Set
`TL_POS_STAGE_KIB=0` to force replay. Using `TL_SHARED_POS=transpose`
instead of `share` inhibits references in either order.

Before measuring the physical files, fix these comparisons.

* Build independent POS, immediate scatter, both planned placements,
  local-only controls in both placements and a forced ordered replay.
  Compare actual files and every selected payload. Cross the two
  placements with (q,c) equal to (100,256) and (1000,64).
* Use V5 and V6 on the 1,402,467-triple intersection fixture. Include
  V6 on the SP², citations, ontology and compact relation fixtures
  with unchanged source hashes. These graphs have informed previous
  studies. Treat them as development workloads.
* Check native verification, decode all POS frames independently and
  compare every ordered row. Require unmodified dictionary, SPO, PSO
  and OSP bytes. Reconcile primary bytes, overlap, donor charges,
  projected and independent outputs, and cap effects.
* Reuse the six crossed and four sensitivity queries for HTTP and
  embedded IDs on the synthetic graph. Preserve each failure. A shared
  Darwin run supports equivalence and counter checks only. Controlled
  latency and ingestion claims require a dedicated machine.
