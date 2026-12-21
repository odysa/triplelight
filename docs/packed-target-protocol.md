# When should a reader retain checked target ranks?

The experiment follows the same-boot multi-input regression on
`31-reorder`. The original GCP evidence pins are `dad8f8e1` and
`e7e42a6c`. This protocol fixes a follow-up before collecting new
operator measurements. The workloads are development workloads.

## Changes under test

1. Allow the progressive reader to publish validated masks from
   adaptive and shared layouts. Keep the existing V5-only policy as
   the default for progressive execution.
2. Compare immediate admission with waiting for another nonempty
   first batch from the same prefix, and with additionally requiring
   that the previous first rank appears in the new batch. The history
   has eight entries per immutable index. It records demand only.
   It cannot answer a query or bypass validation.
3. Independently collapse identical input restrictions in the
   multi-input filter, preserving the first occurrence. Equality must
   include index identity and both prefix terms. Keep bag witnesses,
   nonidentical restrictions and unrelated operators unchanged.

## Controls and observations

Use the arithmetic fixture with needles, 262,144 items and 1,402,467
triples, under independent and POS-sharing V5 and V6. Use the same
binary, graph, dictionary and typed answer oracle for each policy.
Check complete permanent inventories and operating-system boot
identity around the local campaign. Each new worker starts with an
empty application cache. OS residency is uncontrolled. The shared
Darwin host supports logical work and equivalence checks only.

Retain adaptive and original progressive controls, immediate,
second-demand and previous-rank admission. Cross each multi-input
strategy with duplicate collapse off and on. Retain an ordinary
cursor control. Use the same complete posting layout and checked
reader settings across enabled arms. Test both embedded IDs and
HTTP and a separate instrumented pass. Keep controls that dispatch
the same route. Preserve every failed attempt and signed work change.

Replay isolated `31-reorder`, `20-scattered`, `34-eight` and both
unprimed orders of the eleven multi-input shapes. Include the same
group after seven priming queries and the pairs group. Include the
shared-reference intersections from the gap study. Test first and
repeated cycles. Record target visits, reuses, direct frames,
observed admission outcomes, permanent charges and physical work
where reported. A visit count is not an I/O count.

Report any repeated target reductions separately from first-cycle
overhead and compare both to adaptive, which can use existing full
postings. Report the two duplicate occurrences against their exact
set answers. No combined result can isolate either change. Preserve
memory and dispatch regressions even when all answers agree. Do not
enable any new policy by default.
