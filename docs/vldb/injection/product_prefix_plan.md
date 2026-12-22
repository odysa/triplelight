# Retrospective protocol for mandatory count requests

This schedule is a local pre-analysis record for additional offline
scoring of the [481-question reference ledger](../../../bench/results/wd-cardinality-paths/RESULTS.md).
Earlier work on [reported prices](../../../bench/results/wd-product-probes/README.md)
and [width-two labels](../../../bench/results/wd-product-probes/pairs.md)
already inspected the same data. We know aggregate cost, control
status, old baselines and preliminary mandatory counts. These
results are exploratory. No new graph measurements are involved.

## Questions

1. How much work is necessary before a checker has to choose among
   labels that can each be omitted on *some* assignment?
2. Does paying for a mandatory label yield enough information to
   require another or infer it without acquiring it?
3. Can a price forecast from mandatory probes improve on stable label
   order when the remaining work is ambiguous?

A label is necessary if **each** completion consistent with the
transcript requires it in **every** sufficient set of labels, under
the same nonnegative-real relaxation as [the original study](product_probes.md).
The checker sees the full product shapes. It cannot inspect a requested
length, success status or logical cost before purchase. Paid successes
enter the observation set. Retire failures without learning a scalar.
Eliminate labels implied by the observed lengths. Repeat to closure
in simultaneous waves of necessary labels. For implementation checks
also reverse label order within each wave.

Use the simplified single-monomial forms, including repeated powers,
and divide out known positive branch weights. Report the complete
2,658-question syntax scope and the unresolved product subset when all
earlier measured answers, including the path diagnostic, are disclosed.
Do not issue a new large-graph request or promote any inferred status.

## Charging

Run two counterfactual ledgers, one with just 24 paid controls and
one also disclosing 2,003 earlier exact lengths for free. Keep every
unsuccessful attempt fully charged, including earlier failures of
later successes. Keep all controls and successes outside the grammar
charged. Use `1 + visits + searches` per original attempt. One chosen
label opens the final recorded scalar if one exists. Treat the
primary, retry and secondary schedule, status and operation counters
as fixed. Acquisitions may change order across phases. This protocol
has no latency interpretation, no deadline simulation and no claim
that the recorded availability would persist under a new schedule.

## Residual policies

After closure use each of the following fixed orders independently.
Before each proposed purchase check whether the earlier responses
already imply it. Resolve ties with lexical label order throughout.

* Stable label order.
* First occurrence in the original attempt stream.
* Increasing parsed atom count, summed over original branches.
* Increasing estimated component rows. Solve for each factor length
  uniquely determined by the initial, control and compulsory answers,
  using the same exact positive span and zeros as for products.
  Use the lower median of positive determined lengths across the
  planned and known product catalog for every undetermined factor.
  Use one if no such median exists.
* Increasing estimated component work. Train only on controls and
  successfully purchased mandatory labels that are positive products.
  Split each successful attempt price equally over all factor occurrences
  and branch copies. Use the lower median of those per-occurrence
  observations for each factor. Back off to the global lower median
  over all such observations and then to one if empty.

For both estimates score a label by the sum over occurrences times
the known branch multiplicity. Freeze estimates after the prefix.
Neither proxy accounts for graph cache behavior, hidden sharing,
early exits, query rewrites or changed access order.

Compare with an oracle choosing the cheapest certificate in hindsight
over successful responses. It knows all prices and outcomes but must
keep the same fixed charges and give a verifiable proof from selected
observations. Report every policy even if it loses. Check all
reconstructed successful answers, show unverified predictions on failed
labels separately and retain any mismatch.

## Structural controls

Use all squarefree nonempty catalogs on three variables with unary
and pair rows, then four variables with pair rows. Enumerate known
subsets and compatible response signatures on coordinates in
$\{0,2\}$. Compare inference and conditional necessity with the direct
value grid $\{0,1,2,4\}$. Include the all-input structural test over
four variables with optional unaries. Separately check the
forbidden-pair construction against brute Boolean assignments. The
first 35 formulas include only one unsatisfiable instance. Include
a second deliberate contradiction series and preserve both.
