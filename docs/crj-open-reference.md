# Independent oracle for unbound stars before open edges

WDBench `paths/143`, `paths/144` and `paths/155` have the form
`SELECT * WHERE { ?s :p*/:q ?y }`. Each generated intermediate key
is private to its sequence. A fixed endpoint pair can occur several
times after projection when different private keys witness it.

The [oracle](../bench/vldb/crj/reference/open/HdtOpen.java) checks each
query using Jena's SPARQL parser, then counts the exact result on the
pinned HDT file using one SPO scan followed by reverse BFS. It uses
neither the TripleLight dictionary nor the execution plans under test.

## Count proof

For each distinct triple $(k,q,y)$, emit every distinct start $s$ in
the reverse $p$ closure of $k$, including $k$ itself. The triple
certifies that $k$ belongs to the graph domain, even if no $p$ edge
touches it. Different routes from $s$ to $k$ add no multiplicity. The
triple and the source determine exactly one binding of all three slots.
Writing $d_q(k)$ for the suffix outdegree gives

$$
N=|q|+\sum_{k\in O_p\cap S_q}d_q(k)(|R_p^-(k)|-1).
$$

Here $O_p$ is the set of step objects, $S_q$ the set of suffix subjects,
and $R_p^-(k)$ the reflexive reverse closure. Every strictly positive
walk ends in a step object. An empty intersection therefore certifies
that the suffix alone, with $s=k$, gives the complete bag.

The [numeric evidence](../bench/results/crj-open/independent.json)
includes the following counts on 1,253,567,798 triples. The one-step
column counts `p/q` before removing self-loops. It cannot simply be
added to the suffix count.

| Query | Step triples | Suffix triples | Suffix subjects | Shared keys | One-step rows | Exact rows |
|---|---:|---:|---:|---:|---:|---:|
| `paths/143` | 700 | 39,251 | 23,995 | 0 | 0 | 39,251 |
| `paths/144` | 13,997,088 | 13,997,088 | 13,789,505 | 1,758 | 13,653,630 | 28,205,549 |
| `paths/155` | 3,127,958 | 5,023 | 4,517 | 1,254 | 12,556 | 654,777 |

HDT subject-only IDs can coincide numerically with unrelated object-only
IDs. Only the shared-role dictionary interval can continue a reverse walk.
A reached subject-only ID still contributes its solution. The source
mapping and reverse index are checked in a separate JVM. The
`derived-55-v1` aliases change 55 object-only lexical forms and preserve
numeric identity. For the one materialized bag, the checker additionally
requires every output object to be outside this alias set. The larger
two bags exceed the 100,000-row cap. Only cardinality is checked for them.

## Blank-node equality

For `paths/143` all source terms are IRIs. There are 39,152 IRI pairs
and 99 rows whose second terms are 99 distinct blank nodes. The official
checker retains its `unsupported_bnode` outcome. A separate
[signature](../bench/vldb/crj/reference/open/open_check.py) handles
exactly this two-column shape. It sorts the IRI pairs and, for each blank
node, the multiset of IRI sources. It sorts the resulting list of blank
neighborhoods, preserving repeated neighborhoods and duplicate sources.

Renaming blank nodes leaves both lists unchanged. Conversely, equal
lists let us pair the blank nodes within each equal neighborhood class.
This defines a bijection preserving the entire bag. The checker compares
SHA-256 digests of these canonical lists. It declines blank sources or
literal targets. This argument does not cover general RDF graph
isomorphism.

## Expanded validation

The separate [expanded receipt](../bench/results/crj-open/independent-700k.json)
raises the materialization threshold to 700,000 rows. The original
100,000-row receipt and its source hashes are preserved from revision
`6586cf2e761210e557ef0119bf6929c230d061ab`. The expanded run reproduced
all original counts and the `paths/143` signature, and yielded all
654,777 named pairs for `paths/155`. It leaves `paths/144` count-only.
Pass `--wide` to the command below and choose a fresh output file to
replay this separate run. The expanded check cannot change any official
completion or limit status. The checker used a 768 MiB Java heap.
The command's maximum resident set included the mapped HDT and index
files and reached 7,513,686,016 bytes on the local host.

## Replay and failed attempts

Use the [pinned WDBench inputs](../bench/vldb/wdbench) with an unused
output path. The heap limit excludes mapped files.

```bash
python3 -B bench/vldb/crj/reference/open/open_check.py "$hdt" "$out.json" \
    --heap-mb 768 --tool "$java_tool" --index "$reverse_index" --source "$wdbench"
python3 -B -m unittest discover -s bench/vldb/crj/reference/open
```

The initial combined indexed and numeric process exited with status
3 and gave no count. Splitting it into two JVMs still failed at 768 MiB
while allocating a byte per subject alongside dense offsets. The retained
version uses a bit per visited subject and offsets only for shared
objects of the step predicate. It stores the selected relations in small
chunks and succeeded at the same heap limit.
