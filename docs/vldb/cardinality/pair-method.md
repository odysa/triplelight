# Independent cardinalities from role-correct scans

The [registration](../../../bench/results/wd-cardinality-pairs/README.md)
pins four original mandatory `SELECT *` queries and preserves the earlier
[direct trial](../../../bench/results/wd-cardinality-hdt/RESULTS.md).
This method returns one exact integer per completed question. It has no
operator in the native query engine.

## Scope and interfaces

The syntax check begins with [the prior direct parser](../../../bench/vldb/crj/reference/sizes/SizeShape.java).
A second [shape checker](../../../bench/vldb/crj/reference/pairs/PairPlan.java)
enforces the direction of every position, variable versus IRI status,
equality of repeated symbols, distinctness of all other symbols and
absence of optional groups. A separate Python parser checks the original
numbered-variable form against the same incidence signatures. This scope
admits no projection, property path, additional expression, blank label
or graph-variable ambiguity.

Assume a fixed RDF set graph. A repeated graph-pattern variable is
one RDF term in a solution. [RDF literal identity](https://www.w3.org/TR/rdf11-concepts/#section-Graph-Literal)
can distinguish lexical forms with equal value.
[SPARQL basic graph pattern matching](https://www.w3.org/TR/sparql11-query/#BasicGraphPatterns)
uses the same assignment in all positions. Each of our integer features
denotes one term in the pinned HDT dictionary view. All comparisons of two
object features occur within that role. A subject ID equal to an object
ID denotes the same term **only** within the HDT shared range. Subject
and object codes above that range are local to their respective roles.
Predicate codes are used solely for tests on predicates.

```mermaid
flowchart LR
  subgraph Earlier
    O[Original direct questions] --> C[Subject-local checks]
    C --> R[Joined leaves require residual evaluation]
    R --> B[Prefix search with bounded cache]
  end
  subgraph Supplemental
    P[Four pinned questions] --> S[Check full incidence]
    G[Verified mapped graph] --> T[Strict subject pass]
    S --> T
    T --> D[Unary guards and true diagonal]
    T --> F[Feature-pair frequencies]
    T --> A[Seal endpoint support]
    G --> U[Fresh subject pass]
    A --> U
    U --> L[Later incoming-edge products]
    F -->|capacity refusal only| X[Two complete key partitions]
    D --> Z[Separate audited integer receipts]
    F --> Z
    X --> Z
    L --> Z
  end
```

Every [scan](../../../bench/vldb/crj/reference/pairs/StrictSpo.java)
checks strictly increasing numeric SPO, consecutive active subjects,
the active object and predicate cardinalities, and the total triple
count. Auxiliary counts are accepted only after a complete terminal
record. The supplementary pass rechecks the eligible shared endpoint
for every subject against the sealed bitmap.

## A repeated variable and an independent guard

Write $C$ for subjects satisfying three fixed conditions, $D$
for the relation with a repeated endpoint and $P$ for the companion
relation. The required occurrences are exactly

$$
|C|\sum_{t:(t,t)\in D} |P(t)|.
$$

For each qualifying $t$, the loop predicate contributes a single
fact even if $D(t)$ contains additional objects. The companion
contributes every object. The disconnected guard variable is
independent, including when two of the three roles coincide. Thus
[the component checker](../../../bench/vldb/crj/reference/pairs/LoopProduct.java)
counts the two factors independently and multiplies at the end.

We also record all three single-condition support sizes, both
predicate cardinalities, the distinct subject and object supports
of $D$, the distinct companion subjects, the common subject count,
the number of genuine loops, the number also supporting $P$, and
coincident numeric codes outside the shared range. A guard can
be satisfiable even when the independent component is empty.

## Two ordered member roles with a joint key

For a class $C$ and properties $P,Q$ define
$S_{xy}=\{s\in C:(s,x)\in P,\ (s,y)\in Q\}$ and $d_{xy}=|S_{xy}|$.
The number of consumed member-feature occurrences $F$ and the
requested cardinality $N$ obey

$$
F=\sum_{s\in C}|P(s)|\,|Q(s)|=\sum_{x,y} d_{xy},
\qquad N=\sum_{x,y}d_{xy}^2.
$$

Fix a joint key. Each member in $S_{xy}$ supports exactly one
assignment of the first role for these values. The second role has
the same set of choices and is independent. Order and self-pairs
both matter, yielding the square. Different keys produce disjoint
assignments because the features remain projected.

[Subject processing](../../../bench/vldb/crj/reference/pairs/SharedValues.java)
retains two bounded lists for the current subject. A class test
and both complete lists can appear in any predicate order.
Incrementing a frequency from $d$ to $d+1$ adds $2d+1$ to the
running cardinality. A complete table replay independently sums all
cells and their squares. The number of consumed pairs must agree
with the sum of degree products. A nonmember or a subject with an
empty side contributes zero even if one list exceeds its width cap.

### An exact compact counter

Let $O$ be the largest object code. For $1\le x,y\le O$ the mixed
radix key $k=(x-1)O+y$ lies in $[1,O^2]$ and is injective by Euclidean
division of $k-1$. Widen before multiplying. The earlier HDT census
has $O=305{,}877{,}616$, so $2^{56}<O^2<2^{57}$. The
[table](../../../bench/vldb/crj/reference/pairs/PairTable.java)
retains all 57 key bits in a 64-bit cell. Seven high bits store
$d-1$ for $1\le d\le127$. Code 127 marks an exact count in a
secondary table, keyed by primary slot plus one. A zero word
denotes an unused cell, since no legitimate key can be zero.

Both tables linearly probe, compare full keys and refuse above
seven-eighths occupancy. Primary slots never move during a pass.
Promoting a key inserts a count of 128 and later increments find
that exact slot. A zero high code is a singleton. The marker never
represents a numeric count on its own. These conditions make every
completed insertion equivalent to incrementing a mathematical map.
A refusal abandons the primary cardinality. Earlier work and the
reason remain visible.

**Capacity lemma.** For $2^p$ primary slots and $2^{p-7}$ secondary
slots, $p\ge 10$, let $L=7\cdot 2^{p-3}$. If $F\le L$, neither table
can exceed its load bound. In particular $N\le L$ suffices.

*Proof.* Every distinct key has at least one occurrence. At any
prefix there are at most $F$ distinct keys. Every promoted key has
at least 128 occurrences. Thus there are at most
$\lfloor F/128\rfloor$ promotions. Those two bounds match the
respective maximum loads $L$ and $L/128$. Finally $N\ge F$ because
$d^2\ge d$ for all nonnegative integers. This bound covers storage
capacity only. A probe ceiling, a subject width, a factor-work ceiling
or a deadline can separately prevent completion.

Under sufficient object and member domains, both occupancy bounds
as functions of $F$ are attained. One member with one first value
and $F$ second values needs $F$ distinct keys. A set of 128 members
having one identical first value and the same $r$ second values
needs $r=F/128$ promoted keys. The second construction, with no
duplicate facts, needs all $128r$ occurrences. If $N$ alone is
available, the further bound on promotions is
$\lfloor N/128^2\rfloor$. This arithmetic describes a particular
two-table design. It does not prove an information-theoretic minimum.

At $p=25$ the table payload is 258 MiB including both secondary
arrays. A 64-bit full key and separate 32-bit count at every primary
slot would use 384 MiB at the same capacity. The 126 MiB difference
is exact array arithmetic, excluding Java headers and runtime state.
The seven-bit tag costs no key space needed for this object domain.
Larger dictionaries can violate the 57-bit prerequisite and are
rejected.

An unsuccessful primary pass caused by slots, promotions or probes
permits a separate two-pass diagnostic. The high bit of a fixed
64-bit mix of $k$ assigns the entire key to one pass. Both tables
are cleared before each pass. All occurrences of the key are
assigned together, so its square appears once. Arbitrary splitting
of occurrences could lose the cross term $2d_0d_1$. If both parts
complete, the total occurrence count must match $F$. A failed
part prevents a combined result, even when the other succeeds.
There is no worst-case balance guarantee, and these passes cannot
replace the recorded primary refusal.

### Bounds and costs

The registered ceiling $F\le2^{28}$ on a complete pass implies
$N\le F^2\le2^{56}$. An individual $d$ is at most the number of
distinct subjects. The class degree product is widened to a Java
`long`. The accumulated size and replayed squares use checked
arithmetic. A successful prefix cannot overflow these ranges.
The two-component products use arbitrary precision.

For $T$ triples and $Z$ total hash probes, the primary work is
$O(T+F+Z+2^p)$, including allocation and validation. A severe
collision pattern can make $Z$ large. This is a logical operation
bound for the registered reader, with no latency implication.
A partition diagnostic rereads all triples twice. Each additional
pass rebuilds the same per-subject lists and charges its own probes.

## Held-out incoming edges

The two later assignments use an independent root satisfying a
fixed conjunction $L$, an incoming edge $(u,t)$ with predicate $R$,
and a target $t$ satisfying condition $A$. One assignment uses the
same class check for $L$ and $A$. The other has two tests for $L$.
Both counts equal

$$
|\{s:L(s)\}|\sum_{(u,t)\in R} [A(t)].
$$

For each qualifying edge, any qualifying independent root is a
valid solution. In the first pass, collect the left cardinality
and seal one bit per eligible shared-role target. Subject-only
targets cannot occur as edge objects. In a fresh second pass,
[count every incoming edge](../../../bench/vldb/crj/reference/pairs/SupportedEdges.java)
that reaches a bit set by the first pass. Rechecking membership on
the second pass verifies the support identity. Distinct incoming
subjects and reached targets are diagnostics. Replacing edge
multiplicity with either support size can change the count.

## Limitations

The second-moment and incoming-edge formulas depend on particular
incidence and projection patterns. More general bags, optional
fallbacks and numeric filters require separate proofs. The pass
reads the full SPO sequence and incurs its actual work even if a
single missing fact would prove zero using a selective index.
The objective here is an independently checked count. Output
bytes, term serialization, typed equality on actual benchmark bags
and response times all require separate measurements.
