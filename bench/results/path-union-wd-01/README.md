# Which vertices can return to themselves?

Consider a query asking which starting vertices occur again after one or
more steps along either of two predicates.

```sparql
SELECT ?x WHERE { ?x (<urn:p>|<urn:q>)+ ?x }
```

For a two-edge cycle with one edge of each kind, neither predicate has
a cycle of its own. The union does. Constructing the full relation of
reachable pairs can exhaust the query budget even when only a few vertices
return. TripleLight can instead compute the diagonal of that relation.

On **one selected WDBench query** over 1,253,567,798 mapped Wikidata
triples, two experimental evaluators each delivered the same 235 answers
on 16 of 16 timed calls. Stock and the patched engine with the selector
unset each hit the 1 GiB query limit in 16 of 16 calls. The [Linux study](acquisition/README.md)
covers four blocks, two interfaces and two passes. A refusal supplies no
time for a speedup ratio. Some unrelated requests got slower. For example,
on D the cold HTTP geometric mean for packed search was 12.85% above the
unset control. See [every result and paired loss](acquisition/RESULTS.md).

![Completion on the selected query and the two principal query memory charges](acquisition/completion.svg)

## What the query observes

A nonempty closed walk uses vertices that occur both as a subject and as
an object of the selected relations. Intersect those two sorted domains
**after** taking the union on each side. Restrict the outgoing searches
to that intersection. The restriction cannot remove any witness to a
return. Within this induced graph a vertex qualifies precisely when its
strongly connected component has at least two vertices or it has a loop
to itself. Multiple walks between the same endpoints give one path match.

The operator uses ordered seeks for this search. It restores the order of
first occurrences across the arms, suppressing subsequent occurrences.
It accepts only an unbound input row and a repeated endpoint for a positive
closure of forward predicates. An outer inverse can swap equal endpoints.
An inverse inside the step, a different path expression, a failed reservation
or an unsupported shape leaves the query to ordinary evaluation. A private
attempt must finish before returning rows. General evaluation may also
exhaust its budget.

```mermaid
flowchart TD
    Q[Repeated endpoint] --> G{Enabled and eligible}
    G -->|no| O[Ordinary path evaluation]
    G -->|yes| D[Merge and intersect endpoint domains]
    D --> S[Seek successors within candidate ranks]
    S --> M[Keep components with a return]
    M --> R[Restore first occurrences]
    R --> A[Publish the complete row set]
    D -->|refusal| O
    S -->|refusal| O
    R -->|refusal| O
```

## Which implementation was measured?

All selectors are experimental and off by default. Set `TL_PATH_UNION`
before launching a new process. The measured Linux executables correspond
to the **real** revision of the [source history](../path-union-source-01/README.md).
They used the stock snapshot, a 12 GiB worker limit and a separate 1 GiB
query allowance. Later strategies and the integrated checkout have no
timing claim from this study.

| Selector | Representation and scope |
|---|---|
| unset | Ordinary path evaluation. Also the control within the treatment executable. |
| `packed`, `compact` | Two passes over the candidate domain. The two strategies use 28 and 20 bytes of reserved component state per candidate respectively, plus 8 bytes for its ID. |
| `single`, `adaptive` | Alternative collection and reservation policies for the same membership test. |
| `plain`, `bits`, `span` | Controls for the representation of candidates and the search for an unvisited rank. |
| `route`, `survey` | Separate estimating which arm may contain an edge from using that estimate. |
| `sparse` | Record inverse positions only for active vertices. A stack can fill at 65,535 active vertices even if further memory is available. |

The [sparse experiment](../path-union-sparse-01/README.md) uses a separate
synthetic panel. With a 1 MiB allowance, sparse search answered four of
five challenges on each API, compared with two for direct membership over
compressed IDs. It lost 52 of the 88 ordinary query, API and pass comparisons.
A single redirected edge exposed the 65,535-slot limit without changing
the answer.

A component reservation excludes the output, shared cache and other
allocations in the process. A small result does not imply a shallow search.
`TL_PATH_UNION_TRACE=1` enables separate diagnostics. Match the strategy
and the decision before attributing a speed change to this code.

## Independent checks

* A [separate HDT traversal](source/README.md) supplied the typed reference
  answers for the target and all three singleton controls. All 192 timed
  control responses matched.
* [Degree peeling and Apache Jena](peel/README.md) checked the four answer
  sets again. On T, the reduced graph retained 1,094 vertices and 2,213
  labeled triples. Of these vertices 859 had no return. Jena ran on the
  **reduced graph** outside the measured services.
* The [source packet](../path-union-source-01/README.md) reconstructs five
  cumulative patches. The [frozen integration inputs](integration.json.xz)
  preserve the 20 files used as its decoding dictionary so replay works
  after changes to the engine. They are UTF-8 source texts in a compressed
  JSON object.

## Replay

From this directory, run `PYTHON=python3.12 bash verify.sh` or use Python
3.14. The scripts require the standard library, Bash and temporary space.
They verify the released inputs, regenerate tables, compare the independent
checks and test rejection of altered evidence. To check an exact integration
checkout and both original Git trees, also run the following from this
directory using a clone with full history.

```sh
root=$(git rev-parse --show-toplevel)
python3.12 -IBS -Werror ../path-union-source-01/verify.py \
  --final "$root" --history "$root" --bind real=source
```

This second command requires the exact 20 integrated files. To use the
frozen files against a later clone, add `--history "$root"` to the first replay command. Replaying the captured observations does not remeasure
execution or reconstruct private inputs.
