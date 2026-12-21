# Bounded search for feasible forward writes on the six controls

The [simultaneous pricing experiment](pos-page-cut-results.md)
leaves a gap of 61 pairs between 713 certified and 774 feasible on
30 distinct placements. Can we close any of it with explicit plans?
Use exactly the same six journals, all 42 labels and both direct
and staged service. A matched plan may group labels only when their
chosen descriptor ranks coincide. The Linux capture and generated
96-chain case are excluded. This is an offline control study.

## Fixed optimization problem

Minimize contiguous ascending runs under the same 496-page separate
payload and directory cap. Singletons bypass the pool. The number of
ascending chains must be at most 64, so the 96-slot constraint
automatically holds. A cut deletes one adjacency within a chain and
costs one additional pair. Request fragmentation, CPU, materialization
and system calls remain distinct physical questions.

Start every arm with the same 774-pair staged comparator, replaying
the largest waiting prefix rule with latest next use as its tie.
The comparator is also feasible for direct terminals. Use the
verified exact-page lower bound for each placement as a common stop
when a witness attains it.

At the earliest overloaded event, branch only on the newest useful
break of each active prefix. For the staged incoming prefix with at
least two members, break just before the incoming member. A new
incoming singleton may instead bypass. Use three arms.

| Arm | Conditional bounds | Branch order |
|---|---|---|
| Capacity | Individual interval minima | Largest immediate relief first |
| Future | Capacity plus exact prices of remaining events | Same relief first |
| Ordered | Same future prices | Lowest conditional dual first, then relief |

Use later next use and logical break rank for deterministic ties.
For future prices use the frozen sparse `pages` witness. Do not
adjust prices inside search. Report the initial count, all returned
counts, lower bounds, visited nodes, first overloaded events, prune
counts, branch status, price-table size and independent feasibility
checks. Retain all capped trees. A censored run can contribute a
feasible upper witness. Its unvisited choices prevent a search
optimality claim unless an independent lower bound matches.

## Resource limits and verification

* One low-priority offline worker at a time. Keep 15 GiB free locally.
* At most 8,192 frames, 64 chains and 3,000,000 stored suffix prices
  per input. Use signed 128-bit objective arithmetic.
* Per arm stop at 32,768 entered nodes, 12,000,000 chronological event
  checks, 1,000,000 inspected alternatives or a depth of 64 deletions.
  Log each visited branch in deterministic depth-first order with
  its stopping reason.
* Per placement and terminal mode allow 90 seconds wall time for all
  three arms, and at most 30 minutes for the entire search campaign.
  Preserve any refusal or timeout.
* Independently enumerate small instances with and without rounded
  terminal staging, including first-frame bypass. Check that the
  restricted branches suffice for exact minima. Verify the future
  price lower bound against the corresponding unrestricted interval
  objective at the root.
* Replay the complete returned cut sets against all event capacities
  outside the search implementation. Count all censored cases and
  compare each arm separately before summarizing the best. Freeze
  the worker and driver before measuring the new controls.
