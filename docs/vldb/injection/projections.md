# Query projections as cardinality certificates

Can another query's exact answer size cap the number of choices for
some variables of a path query? A bound on *all* variables can be rare
while useful bounds on small subsets still exist. We combine them and
check whether the upper bound meets an existing witness lower bound.

This is a secondary analysis of the [481-question panel](../cardinality/paths.md).
It leaves the registered HDT path algorithm, ordering, gates and outcomes
unchanged. The [evaluation](projection_report.py) uses the earlier independent
references, [calibrated direct counts](../../../bench/results/wd-cardinality-hdt/RESULTS.md)
and graph dimensions. It uses the same assignment list, which depends on
historical statuses. It never uses a TripleLight length as a premise. No
HDT **path** answers enter the estimates.

```mermaid
flowchart TD
    subgraph Earlier
       A[Known exact sizes and lower bounds] --> I[Inject full witnesses]
       I --> L[Lower bound on target bag size]
    end
    subgraph Extension
       S[Known exact sizes only] --> H[Map mandatory atoms into target facts]
       H --> P[Bound distinct projections of full target witnesses]
       P --> C[Minimize onefold and twofold weighted covers]
       C --> B[Sum upper bounds of tagged branches]
       L --> M[Compare integer bounds]
       B --> M
       M --> E[Equal gives an exact length]
       M --> U[Otherwise keep the interval]
    end
```

## Scope

The [two syntax readers](README.md) must agree on the frozen `SELECT *`
workload. Keep the tagged branches of every ordinary path alternative.
A sequence introduces a fresh hidden variable. Inverses exchange
endpoints. Under `*`, `+` or `?` admit only a union of directed links
and keep set semantics on the endpoint pair. The projection arguments
below operate **before** discarding any of these variables. Ordinary
SPARQL projection preserves bag mass. The proof would fail on a
`DISTINCT` result.

For the upper bound, decline targets containing `OPTIONAL`, opaque path
bodies or unsafe mixtures of identity domains. Decline the whole query
if any branch is structurally unsupported or has more than 12 variables.
Legitimate unbound columns arising from *other* arms of a union contribute
nothing extra within a branch. An anchor used for an upper bound can have
trailing positive `OPTIONAL` groups. Keep only its mandatory pattern,
which must pass the same path safety check. These rules rely on the
restricted grammar. They do not handle filters, assignment errors, graph
changes, initial bindings or solution modifiers. All claims require
both queries to be about the same RDF graph with full RDF term identity.

## Why a partial image has a valid bound

Let $T$ be the set of full assignments for one target branch. Its
cardinality is the branch mass. Every mandatory atom is Boolean on one
assignment. This includes a triple with a variable predicate, since the
predicate is among the assigned variables. Two assignments that differ
only on a hidden intermediate vertex count twice. Alternative branches
are added separately even if they yield the same visible mapping.

Choose **one** branch from an earlier query with exact bag size $n$.
Map every mandatory variable of the chosen branch consistently to a
target variable or a fixed RDF term. Require each resulting atom to be
implied by the target facts. Use the same [local proof rules](embedding.py)
as for the earlier injections. They include endpoint orientation, witnessed
transitive paths and the distinction between identity on active nodes
and identity at an explicit constant. Let $U$ consist solely of target
variables appearing as images of mandatory variables under this map.

Every distinct assignment in $\pi_U T$ determines a mandatory witness
for the earlier branch. If two projections differ, some image of a
mandatory variable differs. Hence the chosen witnesses differ. A trailing
left join extends each witness at least once, possibly by retaining it
unchanged. Repeating this argument handles nested and successive optional
groups in the admitted grammar. The earlier branch's contribution survives
projection with multiplicity, giving

$$
|\pi_U T| \le n .
$$

Variables used merely to **prove** a transitive path need not occur in
the earlier witness. Counting them in $U$ would be unsound. For example,
if two different intermediates support `:a :p/:p :b`, then
`:a :p+ :b` still has just one witness. The middle variable belongs
only to the first pattern. An initial attempted counterexample used free
endpoints, which lets two separate one-edge projections cover the middle
variable. We retain [both versions as tests](test_projection.py).

If $n=0$, a single such witness implication proves $T$ empty, including
when $U$ is empty. If $T$ has no variables, the empty cover otherwise
gives its natural upper bound of one assignment.

## Covering all dimensions

Given projected upper bounds $(U_i,n_i)$, choose a multiset in which
each target variable occurs at least $d$ times. We evaluate $d=1,2$.
For nonempty $T$, take a uniformly distributed assignment $X$ in $T$.
Use the same variable order in every chain-rule expansion of
$H(X_{U_i})$. Conditioning on all preceding variables can only reduce
each entropy term. Each term of $H(X)$ then appears at least $d$ times
after summation. Thus

$$
d \log |T| \le \sum_i H(X_{U_i}) \le \sum_i \log n_i.
$$

The bound is $\lfloor(\prod_i n_i)^{1/d}\rfloor$. This is the standard
[AGM fractional-cover argument via Shearer's lemma](https://www.cs.upc.edu/~atserias/papers/joins/queries-revised.pdf#page=6).
The implementation specializes it to independently counted projections
of SPARQL witnesses. We claim no new fractional-cover theorem or general
completeness of the mapping search.

The [optimizer](upper.py) keeps the cheapest certificate per projection.
A no-more-expensive superset can replace a subset. After resolving zero
costs, each remaining size is at least one, so more than $d$ copies of
a given offer cannot improve a cover. A state records each variable's
coverage clipped at $d$. For each offer, extend each previous state by
zero through $d$ copies and retain its least product. By induction two
states with identical clipped coverage admit the same futures. Thus the
algorithm is exact for the generated offers at the two indicated depths.
There are at most $(d+1)^v$ states on $v$ variables. We do not solve
an arbitrary fractional program. Products use unbounded integers, and
the square root uses integer arithmetic. A separate checker replays
each mandatory implication, the covered coordinates and the final
arithmetic without trusting the optimizer's state transitions.

Sum the upper bounds over all tagged branches. Failure to cover any
branch leaves the total upper bound unspecified. Independently compute
the `combined` lower bound of the [original audit](transfer.py), including
its disjoint variable cells and independent components. Equality
certifies the number of answer occurrences. A conflict blocks admission.
Matching a number cannot establish the RDF terms, multiplicities of
particular bindings, response framing or completion of a failed query.
