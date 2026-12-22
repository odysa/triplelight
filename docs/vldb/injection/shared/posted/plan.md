# Pair-product exposure schedule

This is a local retrospective schedule, written after seeing the
earlier [shared-factor results](../../../../../bench/results/wd-product-probes/shared/README.md).
No corpus or measurement is fresh. We freeze the choices here
before computing scores for the posted-price algorithms.

## Scope

* Use the earlier 2,377 exact WDBench lengths, as compiled by
  `factor_products.measured()`. Restrict to a single monomial
  with one or two distinct factors. Divide each measured length
  by its exact branch coefficient. Preserve repeated factors as
  powers. Report all exclusions. Split disconnected factor sets.
* Separately use the 408 complete answers of the 1,280 MiB
  diagnostic path run. Keep the earlier 768 MiB failure untouched.
  Charge all failures, all 24 controls, and every success outside
  the grammar at their recorded price. Compare only the remaining
  successful requests. Withhold even the fixed controls as
  observations from **every** selection policy. This permits
  reusing the no-prior proof. It also means this panel can be
  more expensive than a checker reusing the paid controls.
* Each graph has two exogenous posted price schemes, all ones
  and the number of distinct atoms in each canonical factor
  (count an active-domain sentinel as one). Neither scheme
  measures native latency. A separate scalar price uses one per
  probe in the first panel and one plus recorded searches and
  visits per successful probe in the second. These scalar debits
  are hidden from the new online policies.

## Methods

Compare buying everything, the earlier exact scalar certificate,
stable-order scalar inference and the hidden-price closure followed
by a stable-order suffix after a stall. Freeze the first of each
graph's tied choices by increasing factor index and the first edge
by sorted endpoints. Include the deterministic smallest-group-price
method of [Theorem 1](README.md) and three randomized methods.
Use $p=1$, $p=2$, and a rational implementation of $p=2\gamma$
tuned independently on each connected graph. For the latter round
$p$ to the nearest multiple of $1/64$ with ties upward, then
round each inverse rate $d^p$ upward on a $2^{-16}$ grid.
All rates and transitions in replay have exact rational arithmetic.
Do not trim group purchases for scalar inference. Open every
covered label, even when individually redundant.

Sum exact expectations over distinct observable paid sets.
Stop a group's new-policy replay on 100,000 distinct states or
more than 512 outside vertices. Report every refusal and preserve
its contribution separately, without replacing it by a success.
Record complete probe counts, distinct exposures, first-use
prices and separate scalar debit. Require exact reconstruction of
each measured scalar on every completed branch. Hash material
decisions and scores without publishing source queries or terms.

Include a separate exhaustive binary panel with small graphs,
independent enumeration of sufficient disclosures, overlapping
neighborhoods and a complete hidden-edge lower family. Retain
every discrepancy. No live graph access, native optimization,
timing comparison or change in benchmark status is involved.
