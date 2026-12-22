# Independent typed checks for short answers behind memory refusals

The [independent path counter](../cardinality/paths.md) found three
previously unverified answers with at most 2,048 rows among the
memory refusals. This follow-up explicitly enumerates the projected
bindings. The three assignments are a retrospective set selected by
length and prior status. A successful check can validate an answer
with the same full multiset. It cannot measure general success rates.

## Before and after

```mermaid
flowchart LR
  subgraph Before
    A[Anchored paths on mapped HDT] --> B[Count every witness]
    B --> C[Exact numerical lengths]
  end
  subgraph After
    D[Original query with visible columns] --> E[Parse branches and recover projection slots]
    A --> F[Walk anchored branches]
    E --> F
    F --> G[One typed row per full witness]
    G --> H[Compare 16 prior Jena bags]
    C --> I[Verify every new complete length]
    H --> I
  end
```

## Frozen cohort

The [packet](packet.py) intersects the two archived meeting memory
refusal lists with all accepted positive path lengths up to 2,048
from the 1,280 MiB diagnostic. Exclude every earlier ordinary typed
answer. Preserve input order. Among the 1,199 path-family assignments,
three survive. Their independent lengths are 21, 276 and 1,134.
No literal, endpoint, query text or partial TripleLight answer is
sent to the verifier in addition to the original query and its sorted
projection names.

Select a separate 16 prior Jena answers with 1 to 2,048 rows. Take
the first four eligible records in each of four disjoint groups in
source order. Assign alternatives first, then sequences with hidden
variables, then multi-atom conjunctions, then the remaining single
atoms. Submit these groups in alphabetic order followed by the three
targets. Every branch must be reachable from constants through fixed
predicates. Restrict repeats to a single link or its inverse. Each
query has at most 16 projected variables, and each branch has at most
32 atoms including its projection markers. The
[registration](../../../bench/results/wd-anchors/bindings-plan.json)
pins the job order, wire payload, shapes, graph and dependency hashes.
Two registrations with different Python hash seeds agree.

## Independent from native execution

Use the original [HDT](https://doi.org/10.5281/zenodo.13741626)
with its checked reverse index and the complete verified 55-object
mapping. Read the existing inputs and check file identity, size and
modification time at exit. Reuse the numerical counter's ARQ parser,
HDT boundary checks and Boolean reachability code. The reference
therefore shares some error sources with that counter. The native
engine, its optimizer and its stored orders do not participate.

[AnchorPlan](../../../bench/vldb/crj/reference/anchors/AnchorPlan.java)
recovers projection slots with a second syntax-only parse. Appending
one marker triple per visible variable must leave every original atom,
direction, branch and hidden slot unchanged. Each marker must point
to an existing slot, with all markers distinct and identical across
branches. No marker is evaluated. The parser rejects modifiers and
nested algebra. A greedy order starts each disconnected component
at a constant and only uses edges with at least one bound endpoint.

[HdtBindings](../../../bench/vldb/crj/reference/anchors/HdtBindings.java)
explicitly binds every variable. Once a pair is fixed, a single direct
link or a closure contributes zero or one. Alternative branches add
their witnesses, including equal branches. Hidden sequence variables
stay bound through the full branch. Two witnesses with the same visible
columns produce two output rows. Endpoint identity under zero length
follows the [SPARQL path rules](https://www.w3.org/TR/sparql11-query/#evalPP).
In particular, an absent explicit constant may yield an identity. A
two-variable path over that absent value has no active node for the
zero-length match.

[Typed comparison](terms.py) uses the shared sorted-multiset digest.
Keep lexical values, term kinds, languages and datatypes. A blank
node appearing in a row with a different blank node causes an
explicit refusal of typed comparison. Otherwise collect each blank's
entire multiset of rows with a placeholder in the blank positions.
Sort these signatures and assign consecutive labels. If two signatures
are equal, interchanging their labels exchanges two identical groups
of rows. Keep renamed results separate from ordinary typed answers.
The [generated checks](fixture.py) cover a cycle, a two-star sequence,
repeated alternatives, products, isolated blanks, a language tag,
equal integers with distinct lexical forms, an absent constant, a
row refusal and a successful query after refusal.

## Cutoffs and admission

Use one JVM processor and a 1,280 MiB heap. Retain every refusal,
late job and failed control. Stop a query at 12 seconds, 2,048 rows
or 8 MiB of encoded row data. The numerical traversal limits of
20 million searches, 150 million visits, 150 million discoveries
and 2²⁶ live queue positions still apply. The query phase receives
300 seconds. The full verifier process has a 360-second timeout.
Reserve 300 seconds for input verification and an additional
60-second margin. The free-space floor is 15 GiB plus 64 MiB.
No elapsed times are compared.

A missing or unequal control blocks all additions. A contradictory
target length also blocks additions. Admit a successful target
only when its entire typed result was received. A resource failure
at one target has no weight in the answer comparison. Preserve
each raw transcript and any failed run privately. Report only
hashes, row counts, aggregate evidence and work counters.

## Reproduction

Use fresh private directories, the pinned query source checkout,
the verified Java tool directory containing `lib/`, the original
HDT and the existing reverse index folder. Set `STOP` in UTC with
the format `YYYY-MM-DDTHH:MM:SS`. The [executor](verification.py)
checks the graph and dependency hashes before the measured pass.

```sh
P=bench/results/wd-anchors
python3 -B -m unittest docs.vldb.anchors.test_bindings
python3 -B -m docs.vldb.anchors.fixture "$TOOL" "$OUT/tiny" "$OUT/tiny.json"
cmp "$OUT/tiny.json" "$P/bindings-fixture.json"
python3 -B -m docs.vldb.anchors.verification register "$CHECKOUT" "$OUT/prep" "$OUT/plan.json" --tool "$TOOL"
cmp "$OUT/plan.json" "$P/bindings-plan.json"
python3 -B -m docs.vldb.anchors.verification acquire "$CHECKOUT" "$OUT/pass" "$OUT/answers.json" \
  --tool "$TOOL" --store "$HDT" --index "$INDEX" --stop "$STOP"
python3 -B -m docs.vldb.anchors.verification review "$CHECKOUT" "$OUT/pass" "$OUT/review.json"
cmp "$OUT/answers.json" "$OUT/review.json"
```
