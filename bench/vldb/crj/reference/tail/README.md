# A second reference evaluator for the WDBench path queries

The frozen supplement consists of every completed paired query from the initial HTTP and embedded ID runs that still lacked an independent typed answer. Selection used completion and reference availability. No TripleLight binding, plan, dictionary, row count or digest enters this evaluator. The queries are a retrospective correctness study. Comparing their latency as an independent performance test would introduce selection bias.

See the [public receipts](../../../../results/wdbench-hdt-tail/) for coverage and failed attempts. The underlying query files, HDT, projected relations, term tables and answer rows stay outside the repository.

## Reproduce

With Python 3.11 or later and the pinned Rust toolchain, start at repository root.

```sh
d=bench/vldb/crj/reference/tail
python3 -B "$d/history.py"
python3 -B -m unittest discover -s "$d"
```

These offline checks verify the solver and projection source hashes, the link between registration and slice, the roles of all 158 cases, all 18 Jena controls and the development ledger. They run 12 expressions on each of the 512 directed graphs with three possible vertices, comparing integer bags with separate Python constructions. They cannot regenerate private graph answers.

For full regeneration prepare `src`, `hdt`, `tool` and `work/foq` from the [WDBench instructions](../../../wdbench/README.md), including the optional reverse index. Choose a fresh output directory. Use a little-endian machine with a JDK, 64-bit Rust and at least several GiB of additional scratch space. The extracted pair files alone occupy 1,957,352,856 bytes.

```sh
python3 -B "$d/replay.py" replay "$hdt" "$work/tail-rerun" \
  --source "$src" --tool "$tool" --index "$work/foq" --heap-mb 3072
cmp "$work/tail-rerun/dictionary/answers.json" bench/results/wdbench-hdt-tail/answers.json
```

The default limit of 3,600 seconds applies separately to each long-running child. The heap flag applies to Java. The solver and decoder have their own process footprints. A failed replay leaves partial files in the chosen directory. Changes to query identities, the HDT view, projection bytes, compiled plan, dictionary projection or typed answer bags stop the replay.

## Data flow and proof obligations

```mermaid
flowchart LR
  HDT --> Check[Validate HDT and 55 replacements]
  Check --> P[Full sequential projection]
  Queries --> Q[Restricted parser]
  Q --> Program
  P --> Tables[Complete edge tables]
  Tables --> Solver[Independent bag evaluator]
  Program --> Solver
  Solver --> IDs[Projected integer rows]
  IDs --> Resolve[Resolve distinct IDs]
  Check --> Resolve
  Resolve --> Canonical[Sort typed rows with duplicates]
  Canonical --> Answers[Answer digests]
  Jena[Jena controls] --> Compare
  Answers --> Compare
```

1. `Projection.java` validates the injective graph mapping. Replaced spellings occur in the object-only dictionary. Their integer incidence and equality classes therefore survive the mapping, and no constant in the registered requests names a replacement. Assign distinct ranges to subject-only and object-only IDs, preserving shared IDs. A constant absent from the graph gets a fresh ID with no incident edge. Anchored zero-length paths may still return it.
2. Read the full graph once for extraction. Write every edge of the 63 requested predicates. The only predicate-variable atom has a fixed object and its predicate variable occurs nowhere else. The extra 277 pairs bind the subject and predicate of every edge into that object. This specialized table would be invalid if the variable could also bind an endpoint in another atom.
3. `compile_paths.py` expands finite alternatives into multiset branches. Inverting a sequence reverses its links. An internal sequence variable is fresh, so two distinct witnesses that project to the same tuple retain their separate contributions. Within repetition, the visited set belongs to the endpoint relation. A cycle can include the source in a positive-length result. The materialized diagonal of a single positive link closure consists of nontrivial strongly connected components and explicit self-loops.
4. `solve.rs` enumerates each surviving combination. A group of simple links with the same free key and bound other ends is an intersection of sets because each edge occurs once. Folding them preserves every binding and its weight. The closed-walk specialization splits a cycle with distinct hidden variables and meets the half walks at their common vertex. Each complete assignment has exactly one split. Multiplying equal-key run lengths thus retains all witnesses. OPTIONAL retains the input exactly once if the right side emits no compatible row.
5. `Resolve.java` applies the checked dictionary spellings. `decode.py` serializes RDF terms under the shared comparison convention. Hash the sorted variable list and then every sorted typed row with a leading newline. Equal rows repeat. A single distinct blank has only one possible renaming to `b0`. Multiple distinct blanks are rejected. The one case with a blank has its own answer schema and stays outside ordinary typed coverage.

The intended semantics are the [SPARQL 1.1 algebra and path evaluation rules](https://www.w3.org/TR/sparql11-query/#evaluation). This implementation is restricted to the pinned `SELECT *` programs, their one optional group where present, and the link and repetition forms admitted by the parser. It depends on HDT and Jena for dictionary interpretation. A shared data error can escape both checks. No completeness claim extends to arbitrary SPARQL, unregistered expressions, the remaining resource failures or cross-engine performance.
