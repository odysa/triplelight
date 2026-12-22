# WDBench path counts with a preserved warm cache

**Finding.** Of 3,699,088,569 recorded units of logical work,
the inferred removable part is **175,018,615–175,153,280**
(4.7314%–4.7351%) when starting from 2,003 earlier exact sizes.
Without earlier sizes it is 27,307,868–27,307,884 (0.7382%).
Both intervals include every original intercept and failure in
the price denominator. This is an arithmetic intervention in a
recorded trace. The JVM comparisons on generated RDF below are
the direct execution evidence for this study.

The [algorithm and proof](../../../../docs/vldb/injection/hydration/README.md)
show how replacing one already proved input to a product can
reproduce a real cache fill. The original
[chronological comparison](../README.md) instead compared
whole-query probes at fixed prices. It reported 218,907,069
potential savings with prior lengths. Of those 53 removed
commands, 51 had cache writes. Without prior lengths 13 of
14 commands wrote to the cache. Their removal can change later
work. We retain both comparisons separately.

## Accounting

[Schedule](../../../../docs/vldb/injection/hydration/plan.md),
stored locally as `09acd00d0eb55ea61a8b904f732e656cc6506249`,
after observing those 51 commands. The earlier study also
exposed every recorded answer and counter. All refinements
are retrospective. They hold fixed the
[1,280 MiB diagnostic](../../wd-cardinality-paths/RESULTS.md)
with the earlier 768 MiB failure separate. The 481 distinct
commands produced 558 attempts. All 150 failures remain charged
at 1,501,141,892 units, including failed attempts on subsequently
successful inputs.

From the 481 distinct syntaxes, 413 pass the stricter plan check.
The others have multiple branches (42), unsupported grammar (18),
cycles (3), no eligible seed (3), or unsupported nesting (2).
The actual interventions require successful positivity and exact
component evidence as well. Keep all 24 controls unchanged. A
hint is computed before opening the status. With earlier sizes
there were 67 attempts with at least one hint. Eight failed and
one had total zero, so none of these nine receives credit.
Without earlier sizes there were 16 hints and all passed.

| Refinement | Without prior sizes | With prior sizes |
| --- | ---: | ---: |
| [Simple atom floors](initial.json) | 26,334,919–34,503,896 | 158,217,798–207,982,524 |
| [First possible root lookup](first-use.json) | 26,334,919–34,503,894 | 164,863,943–206,473,790 |
| [Counter conservation](conservation.json) | 27,307,868–27,307,884 | 175,018,615–175,153,280 |

The first stage uses aggregate hits and deletes the exact graph
charge on full substitutions. The second also checks the chosen
head atom of every accepted seed, distinguishes 437 possible
root keys across the original roster, and bounds retained work
from the actual product. The third rejects cache hit patterns
inconsistent with observed traversals, discoveries, searches and
visits. It disallows 48 of 121 candidate root hit patterns
summed over the 58 interventions with earlier lengths. The final
intervals collapse to a point on 43 commands. Without prior
lengths 18 of 43 candidate masks are rejected and 9 of 16
commands are exact. No case exceeded the mask budget.

### Effect of allowing partial substitutions

The rows split the final savings into disjoint sets of attempts.
A previously inferable answer could still require an expensive
nested component to preserve the trace. Conversely a retained
unknown answer can have an expensive known input.

| Scope | Attempts alone | Removed units alone | Attempts with prior | Removed units with prior |
| --- | ---: | ---: | ---: | ---: |
| Every component replaced | 2 | 129,756 | 10 | 84,006,678 |
| Some replaced, whole answer inferable | 5 | 966,945–966,955 | 26 | 37,992,716–38,127,367 |
| Some replaced, whole answer unknown | 9 | 26,211,167–26,211,173 | 22 | 53,019,221–53,019,235 |

With prior results, the last row accounts for about 1.43%
of the entire logical debit. It was unavailable to the earlier
whole-answer policy. These figures do not include solving for
component sizes, proof verification, runtime dictionary and
cache operations, memory allocation, graph I/O, or wall time.
Cache lookups and writes still take place. Under this intervention
we retain all attempted commands and their unit intercepts.
Execution failures have fixed stop points from the archived run.
In a live comparison different timeout boundaries alone could
change subsequent cache states and eligibility.

## Direct JVM controls on generated RDF

[First packet](tiny.json). Use ten distinct triples including
a directed cycle, a self-loop, a language-tagged literal and the
distinct lexical forms `1` and `01` as integer objects. Test
28 requests on the registered $2^{21}$-slot cache and repeat
on a deliberately forced one-slot cache. The latter uses the
same modified capacity for both arms. A repeated request after
an intervening key demonstrates the collision. A separate
negative control omits an earlier positive path entirely.
Its next occurrence then incurs four searches and five visits
instead of a hit and zero graph work. Replacing its size with
the normal root fill preserves that hit.

[Mixed packet](mixed.json). Repeat those requests and add 80
mixed direct and closure-join commands in both seed orders.
The [generator](../../../../docs/vldb/injection/hydration/verify.py)
enumerates endpoints on the tiny graph for the added answers.
Each of 108 commands per capacity matched its expected length.
The original and modified counters matched every slot key and
value, compiled rule, signature ID, endpoint dictionary entry,
and cache lookup, hit and write count at every query boundary.
A separate attempted substitution inside a nested cache is
explicitly rejected.

| Cache | Checked substitutions | Exact intervals | Inferred removal | Measured removal |
| --- | ---: | ---: | ---: | ---: |
| Registered | 102 | 100 | 170–178 | 170 |
| One slot | 102 | 70 | 376–504 | 380 |

The other six commands per run are unmodified controls.
Every measured difference lies in its individual interval.
Preserve both [ordinary](mixed-pin.out.gz) and
[collision](mixed-stress.out.gz) raw receipts. Test hints
are known answers on synthetic components, independent of
the WDBench prefix analysis.

## Replay

Use the [pinned WDBench source and jars](../../wd-cardinality-paths/README.md)
under `$UPSTREAM` and `$TOOL`. The latter contains the 32 checked
JARs under `lib/`. The JDK version must match the path input
registration. Use a new private directory for every run. The
audit stages revalidate their predecessors. No benchmark graph
file or live service is opened. The fixture commands build
only the generated ten-triple graph.

```sh
set -euo pipefail
umask 077
p=docs.vldb.injection.hydration
r=bench/results/wd-product-probes/hydration
d=$(mktemp -d)
python3 -B -m unittest "$p.test_hydration"
python3 -B -m "$p.report" "$UPSTREAM" "$TOOL" "$d/base" | cmp - "$r/initial.json"
python3 -B -m "$p.audit" "$UPSTREAM" "$TOOL" "$d/keys" | cmp - "$r/first-use.json"
python3 -B -m "$p.audit" "$UPSTREAM" "$TOOL" "$d/final" --conservation | cmp - "$r/conservation.json"
python3 -B -m "$p.fixtures" "$TOOL" "$d/tiny" | cmp - "$r/tiny.json"
python3 -B -m "$p.verify" "$TOOL" "$d/mixed" | cmp - "$r/mixed.json"
for size in pin stress
do
  gzip -dc "$r/mixed-$size.out.gz" | cmp - "$d/mixed/$size/trace.out"
done
```
