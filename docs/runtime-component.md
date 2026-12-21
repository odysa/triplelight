# Negative support before a disconnected product

The [source population](https://github.com/odysa/triplelight/blob/0e765d6cbff1f2059f6d94543e2ba12caa6afdc0/docs/runtime-path-components.md) contains 20
lexical candidates. Use the whole-query check below only through
the hidden `MemoryBudget::with_component_guard(vertices, work, align)`
builder. The default remains unchanged. Nothing is sent to the caller
while a certificate is being sought.

```text
Ordinary SELECT
  flat and path fast paths → eval the whole algebra → project

Optional check, after the same fast paths decline
  scope and shape admission
    ├─ ineligible → ordinary eval
    └─ anchor-first reverse star
         ├─ direct center or leading POS seek
         │    ├─ fixed companion counts or aligned seeks
         │    └─ free leaf existence counts
         ├─ storage error or interruption → query error
         ├─ incomplete proof or any support → release, ordinary eval
         └─ complete and unsupported → empty result with original columns
```

## Exact admission

The [input gate](../crates/triplelight-exec/src/lib.rs) admits only a
plain snapshot with simple entailment, no supplied dataset, substituted
view or registered functions and no forced wide-table plan. The
[operator](../crates/triplelight-exec/src/join/support_guard.rs)
excludes stores reporting RDF 1.2 terms. It validates the entire
parsed projection, including all columns exactly once in any order.
There must be one mandatory join of a 3–16 triple basic graph
pattern and a simple zero-or-more path to a constant IRI. Ordinary
predicates are fixed IRIs. Endpoints are variables or IRIs with
one possible exception described below. All other algebra including
LIMIT, ORDER, OPTIONAL, UNION, MINUS, FILTER, nondeterministic
expressions, VALUES, GRAPH, hidden columns and child projections is
excluded. An eligible child is never substituted on its own.

Write the path as `x q* t`. The center `c` either equals the visible
variable `x` or occurs in a single leading edge `c p x` with `x`
an existential blank. The latter is how the parser lowers
`c p/q* t`. A user-written blank in exactly the same role is
also safe. No other blank occurrence is allowed in the basic graph
pattern. The center has at least one other incident spoke. Each
spoke has exactly one occurrence of the center and either a constant
endpoint or a fresh variable used nowhere else. At least one
other triple must contain a variable and must share no variable
with this component. These passive triples may constrain each other.

## Safety

For an immutable snapshot, let `R` contain the anchor `t` and every
predecessor reachable by zero or more reverse `q` edges. The anchor
is considered even without any such edges. This includes the entire
zero-length case. A successful BGP witness binds `x` to an endpoint
of an actual triple through either the leading edge or a companion.
Thus the proof does not depend on counting an identity over missing
active-domain terms. A missing dictionary constant, even a missing
`q`, causes fallback.

Consider any complete solution. Its value of `x` must occur in `R`.
In the direct case test that term as the center. In the sequence
case enumerate the sorted POS tail under the leading predicate and
that value of `x`. A valid center must occur in this tail. Every
incident spoke imposes a necessary positive count. An outgoing
spoke uses the PSO prefix predicate and center, plus the fixed
object if present. An incoming spoke uses the analogous POS
prefix. All companion checks are exact. Fresh free leaves require
only existence, irrespective of the number of possible bindings.

The reverse walk visits the anchor first. For each vertex `x` it
enumerates the complete POS tail under `(q,x)` by exact lower-bound
seek, skipping duplicates already in the queue or its retained
prefix. A nonadvancing or unbound storage response is an error.
A maximum unsigned ID ends the range without wraparound. Induction
on shortest reverse distance shows that queue exhaustion implies
all of `R` was considered. If no tested value has support, there is
no whole solution. The empty bag has exactly the original projected
columns. Any support causes ordinary evaluation with the same
operands as before. It makes no positive claim about passive triples,
multiplicity, or the number of different intermediates.

Every issued storage failure propagates. As with other plans that
skip provably irrelevant work, an error on an unvisited input may
be unobserved. A deadline, external cancellation or error during
the proof cannot publish an empty result. The executor checks before
and after graph calls and once before committing the decision.
Failure to allocate, a work or vertex limit, and unsupported forms
leave the original query responsible for results and errors.

## Fixed-spoke alignment

In a sequence, both arms test fixed companions first in stable source
order, then the free leaves. The scalar arm checks every leading
center by ordinary prefix counts. In the aligned arm, a fixed
outgoing spoke `c r o` uses the POS posting under `(r,o)` and an
incoming spoke `s r c` uses the PSO posting under `(r,s)`. Seek
the first matching center at least `c`. A miss to `y>c` excludes
the entire half-open interval `[c,y)` because that mandatory posting
contains no point in the interval. Restart the leading cursor at
`y`. A missing successor excludes the entire suffix. A direct
star has no leading cursor and uses identical counts in both arms.

**Pointwise work guarantee.** Assume stable successful primitive
operations, equal unit prices for seeks and counts, no interruptions
and the same allocation outcomes. In a given leading tail the
aligned centers form a subsequence of scalar centers. At each common
center the first failing fixed predicate is the same, or both reach
the same free-leaf checks. Aligned uses one seek per fixed count.
Skipped scalar centers perform nonnegative work. There is at most
one leading seek per tested center plus a possible final unsuccessful
seek. A terminal seek in the aligned traversal also occurs in the
scalar traversal, since a maximum ID cannot be jumped over by a
finite target. An infinite gap can terminate the aligned traversal
earlier. Both reach the same first witness if there is one.

Consequently, whenever the scalar arm completes the component
test, alignment completes it with no more metered units, the same
closure visits and identical queue capacity. This applies to the
test alone. A supported component still needs ordinary evaluation.
If the scalar arm runs out of work, the aligned arm can run farther,
allocate more and encounter new errors. A seek need not cost the
same time or I/O as a count. Changing the scalar order can also
invalidate the comparison. A free leaf tested first can disprove
one center with a single count even if that center matches many
fixed predicates.

## Explicit limits

The [work meter](../crates/triplelight-exec/src/limits/component.rs)
counts one unit for each dictionary lookup, exact prefix count,
leading, closure or fixed-spoke seek, visited-slot probe or block of
up to 64 initialized slots. It tests the bound before incrementing.
This does not measure comparisons inside storage, IRI bytes, cache
misses, entry into the planner or wall time. A strict lookup term
copy reserves its byte length before allocation. Excess capacity
or a failed reservation causes decline.

The [frontier](../crates/triplelight-exec/src/join/support_guard/frontier.rs)
keeps the anchor on the stack. Each heap tier of capacity `C` is
one charged vector with space for `C` queued IDs and `2C` hash
slots. At most half of the latter are occupied. Linear probing
checks equality on collisions and every step consumes work.
The queue retains consumed IDs until the attempt ends.
A tier freezes when full and remains searchable. A duplicate at
the vertex cap needs no new slot. The first tier requests eight positions.
Each later tier requests
the current total capacity, clipped to remaining vertex and byte
limits. With no clipping this gives 8, 8, 16, 32,
and so on. Eighteen tiers suffice through the hard cap of 2^20
vertices including the anchor. Exhausting the directory under
unusual partial allocations causes a safe decline.

With `V` allowed vertices, reserved queue payload is bounded by
`24(V−1)` bytes for `V≥1` and is absent before the first distinct
predecessor. For `v≥1` stored non-anchor vertices, capacity at
successful insertions is at most `max(8,2v−2)` positions. There is
no rehash overlap. Dictionary copies and the frontier live in
separate phases. Every successful tier allocates exactly the
charged logical vector capacity. Allocator metadata, rounding beyond
that capacity, the fixed stack directory and rule, policy/report
storage, parser, result conversion, shared storage buffers, page
cache and ordinary fallback are outside this payload figure.
A Rust allocation that fails or yields excess capacity is abandoned
before use. Use process measurements for RSS.

The guard records the last attempted check on the budget.
Use a fresh budget per query. A missing report means no accepted
attempt on that fresh budget. The component report is separate
from ordinary memory accounting. Cancellation and storage errors
during an accepted attempt leave an aborted report. The final
report excludes all subsequent fallback work.

## Checks and limits of the evidence

The [syntactic preregistration](https://github.com/odysa/triplelight/blob/0e765d6cbff1f2059f6d94543e2ba12caa6afdc0/bench/results/runtime-accounting/stream/path-components.json)
is independent of this code. The [parser test](../crates/triplelight-exec/src/join/support_guard/tests.rs)
parses all 2,658 SELECTs. It hashes the sorted multiset of all input
SHA-256 strings and the sorted multiset of selected strings separately.
The latter agrees exactly with the earlier lexical check on **20**
requests, including 19 sequences. This verifies agreement on corpus
syntax only. A fast path may prevent the check from running. The
active graph, dictionary, quotas and actual support can all affect
its outcome.

* The unit tests enumerate 47,952 assignments of four variable labels,
  an IRI and an illegal blank to the ordinary endpoint slots. They
  independently check dependencies and simulate adversarial collisions,
  a full queue, partial allocation and short work allowances.
* The [tiny-graph oracle](../tests/spill/component/oracle.rs)
  covers all 16 two-node closure relations, all 16 leading relations,
  four fixed-spoke subsets and both direct and sequence forms. This
  gives 2,048 logical cases with an unchanged reference and both arms.
  The expected bags include every intermediate path separately and
  two independent passive bindings. Each typed bag and the operation
  inequalities are checked. Additional controls include opposing
  fixed directions and free incoming leaves.
* [Whole-query tests](../tests/spill/component/scope.rs) include
  projection order, optional and alternative scopes, named graphs,
  repeated variables, legal and illegal blanks, correlated expressions
  and nondeterministic BIND. [Limit tests](../tests/spill/component.rs)
  sweep every smaller work allowance and every smaller vertex cap on
  positive and negative chains. [Fault injection](../tests/spill/component/faults.rs)
  includes an interruption at the very last negative seek, an expired
  deadline, storage errors, invalid IDs and the maximum representable
  seek target. The first local build failed because a digest array
  lacked hexadecimal formatting. The verifier now converts each byte
  explicitly. The failure preceded all test executions. An initial
  lint check requested fixed-size chunks in the enumerator. The first
  structure check also flagged queue code reaching into tier storage.
  The tier now owns insertion, duplicate detection and FIFO reads.
  Neither fix adds an exception to the structure gate.

The key mechanisms are ordinary semijoin reduction, graph traversal
and sorted-posting alignment. This experiment asks whether their
limited, negative-only composition can be useful without risking
partial results when interrupted. It establishes no general runtime
or memory advantage.

From the repository root, set `WDBENCH` to the checkout containing
`Queries/` at commit `6767ee2612ad0cde510c3e2791f4ad7acf7794ab` for
the optional syntax test. The other checks use only synthetic data.
With `WDBENCH_COMPONENT_KEYS` set to a new private path, the ignored
test can additionally save the 20 selected hashes after verifying
both commitments. No hash roster is written by default.

```sh
cargo test --locked -p triplelight-exec --lib join::support_guard
cargo test --locked --test spill component::
cargo test --locked -p triplelight-exec --lib registered_component_eligibility \
    -- --ignored --nocapture
```
